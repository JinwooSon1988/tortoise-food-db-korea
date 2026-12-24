"""Build exact-name research candidates from verified intake artifacts.

No diet recommendation, taxon inference from queries, or full abstract export.
Taxonomy flags are GBIF source labels, not independently verified extant status.
"""
import argparse
import csv
import html
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

GROUPS = {"Crocodylia", "Squamata", "Testudines", "Sphenodontia"}
TAX_SCOPE = "research_only_taxonomy_not_feeding_evidence"
LIT_SCOPE = "research_only_literature_discovery"
BINOMIAL = re.compile(r"(?<![\w-])(?=([A-Za-z][A-Za-z-]+)\s+([A-Za-z][A-Za-z-]+)(?![\w-]))")
TOPIC = re.compile(r"\b(?:diets?|dietary|feeding|feeds?|food|forag\w*|prey|nutrition\w*|nutrient\w*|ingestion|consumption|herbivor\w*|carnivor\w*|omnivor\w*)\b", re.I)
FIELDS = ("mentioned_scientific_name", "mentioned_taxon_id", "reptile_group", "gbif_extinct_flag",
          "taxon_source_url", "source_database", "source_record_id", "doi", "pmcid",
          "publication_url", "mention_scope", "topic_signal", "review_priority",
          "review_status")


def plain(value):
    if not isinstance(value, str):
        return ""
    value = html.unescape(html.unescape(value))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", value)).strip()


def exact_matches(value, names):
    return {names[key] for match in BINOMIAL.finditer(plain(value))
            if (key := " ".join(match.groups()).casefold()) in names}


def load_taxonomy(paths):
    taxa, names, groups = {}, {}, set()
    for path in paths:
        with zipfile.ZipFile(path) as archive:
            report = json.loads(archive.read("reptile-taxonomy.json"))
            if report.get("scope") != TAX_SCOPE or report.get("source") != "GBIF Backbone Taxonomy":
                raise ValueError("Unexpected taxonomy artifact scope")
            if len(report["group_keys"]) != 1:
                raise ValueError("Expected individual completed group artifact")
            group, group_key = next(iter(report["group_keys"].items()))
            if group not in GROUPS or group in groups:
                raise ValueError("Duplicate or invalid group")
            groups.add(group)
            originals = {}
            for filename in archive.namelist():
                if not filename.startswith("checkpoints/") or not filename.endswith(".json"):
                    continue
                checkpoint = json.loads(archive.read(filename))
                identity = checkpoint["identity"]
                if identity.get("source") != "GBIF Backbone Taxonomy" or identity.get("path") != "species/search":
                    continue
                if identity["params"].get("higherTaxonKey") != group_key:
                    raise ValueError("GBIF checkpoint group mismatch")
                for record in checkpoint["response"]["results"]:
                    key = "gbif:" + str(record.get("key"))
                    if key in originals:
                        raise ValueError("Duplicate raw GBIF record")
                    originals[key] = record
            if report["record_count"] != len(report["records"]) or not report["records"]:
                raise ValueError("Invalid group count")
            for record in report["records"]:
                key, name = record["taxon_id"], record["scientific_name"]
                origin = originals.get(key)
                if (not origin or origin.get("canonicalName") != name or origin.get("rank") != "SPECIES"
                        or origin.get("taxonomicStatus") != "ACCEPTED"
                        or group_key not in (origin.get("orderKey"), origin.get("classKey"))
                        or record.get("reptile_group") != group or record.get("feeding_verdict") is not None
                        or record.get("diet_categories") != [] or key in taxa or name.casefold() in names
                        or record.get("source_url") != "https://www.gbif.org/species/" + key.removeprefix("gbif:")):
                    raise ValueError("Unverified or conflicting taxonomy record")
                flag = origin.get("extinct")
                flag_label = "true" if flag is True else "false" if flag is False else "unknown"
                taxa[key] = {**record, "gbif_extinct_flag": flag_label}
                names[name.casefold()] = key
    if not taxa:
        raise ValueError("No completed taxonomy groups")
    return taxa, names, groups


def load_literature(path):
    with zipfile.ZipFile(path) as archive:
        report = json.loads(archive.read("reptile-report.json"))
        rows = [json.loads(line) for line in archive.read("reptile-leads.jsonl").splitlines()]
    if (report.get("scope") != LIT_SCOPE or report.get("feeding_verdict_use") is not False
            or report.get("status") != "bounded_batch_complete"
            or report.get("failed_queries") != 0 or report.get("unique_source_records") != len(rows)):
        raise ValueError("Unverified or incomplete literature batch")
    identities = set()
    for row in rows:
        key = (row["source_database"], row["source_record_id"])
        if key in identities or row["review_status"] != "unmatched_literature_lead" or row["feeding_verdict"] is not None:
            raise ValueError("Unexpected publication identity or verdict")
        identities.add(key)
    return rows, report


def match(rows, taxa, names):
    output = []
    for row in rows:
        title, abstract = plain(row.get("title")), plain(row.get("abstract_text"))
        in_title, in_abstract = exact_matches(title, names), exact_matches(abstract, names)
        title_topic, abstract_topic = bool(TOPIC.search(title)), bool(TOPIC.search(abstract))
        for key in sorted(in_title | in_abstract):
            tax = taxa[key]
            flag = tax["gbif_extinct_flag"]
            scope = "title_and_abstract" if key in in_title and key in in_abstract else "title" if key in in_title else "abstract"
            signal = "title" if title_topic else "abstract" if abstract_topic else "none"
            # Relevance sorting only; never treat co-occurrence as a direct feeding observation.
            if flag == "true":
                priority = "archive_extinct_flag"
            elif flag == "unknown":
                priority = "verify_extinction_status"
            elif key in in_title and title_topic:
                priority = "first_review_title_topic"
            elif title_topic or abstract_topic:
                priority = "review_topic_mention"
            else:
                priority = "low_priority_mention"
            output.append(dict(mentioned_scientific_name=tax["scientific_name"], mentioned_taxon_id=key,
                               reptile_group=tax["reptile_group"], gbif_extinct_flag=flag,
                               taxon_source_url=tax["source_url"], source_database=row["source_database"],
                               source_record_id=row["source_record_id"], doi=row.get("doi"), pmcid=row.get("pmcid"),
                               publication_url=row["source_url"], mention_scope=scope, topic_signal=signal,
                               review_priority=priority, review_status="unverified_exact_name_mention"))
    order = {"first_review_title_topic": 0, "review_topic_mention": 1, "low_priority_mention": 2,
             "verify_extinction_status": 3, "archive_extinct_flag": 4}
    return sorted(output, key=lambda row: (order[row["review_priority"]], row["mentioned_scientific_name"],
                                           row["source_database"], row["source_record_id"]))


def build(literature, taxonomy, output, report_path):
    rows, literature_report = load_literature(literature)
    taxa, names, groups = load_taxonomy(taxonomy)
    result = match(rows, taxa, names)
    report = {"scope": "research_only_exact_name_mentions", "feeding_verdict_use": False,
              "taxonomy_groups": sorted(groups), "missing_groups": sorted(GROUPS - groups),
              "taxonomy_records": len(taxa), "publications_screened": len(rows),
              "publication_records_with_match": len({(r["source_database"], r["source_record_id"]) for r in result}),
              "distinct_matched_taxa": len({r["mentioned_taxon_id"] for r in result}),
              "mention_pairs": len(result),
              "taxonomy_flags": dict(Counter(r["gbif_extinct_flag"] for r in taxa.values())),
              "mention_flags": dict(Counter(r["gbif_extinct_flag"] for r in result)),
              "matched_taxa_by_flag": dict(Counter(taxa[k]["gbif_extinct_flag"] for k in {r["mentioned_taxon_id"] for r in result})),
              "priority_counts": dict(Counter(r["review_priority"] for r in result)),
              "literature_queries_completed": literature_report["completed_queries"],
              "literature_queries_possibly_capped": literature_report["possibly_page_capped_queries"],
              "note": "Exact accepted binomial in title/abstract only. No synonym expansion, feeding-event inference, or safety assessment. GBIF extinct flag unverified independently.",
              "input_artifacts": {"literature": literature.name, "taxonomy": [p.name for p in taxonomy]}}
    if output.exists() or report_path.exists() or output.resolve() == report_path.resolve():
        raise ValueError("Distinct unused output paths required")
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(result)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--literature", type=Path, required=True)
    p.add_argument("--taxonomy", type=Path, nargs="+", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(build(args.literature, args.taxonomy, args.output, args.report), ensure_ascii=False))
