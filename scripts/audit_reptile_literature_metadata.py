"""Audit research-only publication leads without inferring feeding evidence."""
import argparse
import json
from collections import Counter
from pathlib import Path

def audit(rows):
    identities = set()
    dois, pmcs, queries = Counter(), Counter(), Counter()
    count = 0
    for row in rows:
        if row.get("review_status") != "unmatched_literature_lead" or "feeding_verdict" not in row or row["feeding_verdict"] is not None:
            raise ValueError("Unexpected evidence or verdict state")
        key = (row["source_database"], row["source_record_id"])
        if not all(isinstance(x, str) and x.strip() for x in key) or key in identities:
            raise ValueError("Invalid or duplicate source identity")
        identities.add(key)
        count += 1
        if row.get("doi"):
            doi = row["doi"].strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")
            dois[doi] += 1
        if row.get("pmcid"):
            pmcs[row["pmcid"]] += 1
        for query in set(row["matching_queries"]):
            queries[query] += 1
    if not count:
        raise ValueError("Empty literature input")
    return {"records": count, "distinct_dois": len(dois), "distinct_pmcids": len(pmcs),
            "cross_record_doi_collisions": {k:v for k,v in dois.items() if v>1},
            "cross_record_pmcid_collisions": {k:v for k,v in pmcs.items() if v>1},
            "query_coverage": dict(sorted(queries.items())), "feeding_verdict_use": False}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    with args.input.open(encoding="utf-8") as stream:
        report = audit(json.loads(line) for line in stream if line.strip())
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
