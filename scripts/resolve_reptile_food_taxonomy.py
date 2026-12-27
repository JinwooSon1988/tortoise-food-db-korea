#!/usr/bin/env python3
"""Conservative GBIF Backbone food-name reconciliation; never grants feeding verdicts."""
import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

API = "https://api.gbif.org/v1/"
PLANTS = {"Lactuca sativa", "Cucumis sativus", "Capsicum annuum", "Hydrilla verticillata",
          "Lemna valdiviana", "Heliotropium polyphyllum", "Fimbristylis cymosa", "Polypremum procumbens",
          "Annona", "Chrysobalanus", "Nymphaea", "Desmondium scorpiurus",
          "Ficus", "Rubus", "Musa", "Schinus terebinthifolius",
          "Phoenix dactylifera", "Ficus carica", "Ziziphus spina-christi", "Medicago polymorpha", "Centaurea", "Taraxacum", "Bromus", "Prosopis juliflora", "Cucumis melo", "Triticum aestivum", "Hordeum vulgare", "Dactyloctenium", "Heliotropium", "Euphorbia", "Aerva", "Crithmum maritimum", "Helicodiceros muscivorus", "Capparis spinosa"}
# Direct tortoise table source labels; historical spellings retained for strict lookup.
PLANTS.update({
    "Achyranthes aspera",
    "Aizoon canariense",
    "Albuca",
    "Albuca acuminata",
    "Allaudia comosa",
    "Alternanthera pungens",
    "Ananas ananassoides",
    "Antizoma miersiana",
    "Aspargus madecarnus",
    "Attalea maripa",
    "Bauhinia grandidieri",
    "Blepharis stuhlmanii",
    "Boerhavia diffusa",
    "Brosimum lactescens",
    "Castilla ulei",
    "Cecropia",
    "Celtis",
    "Chadtia grevei",
    "Chloris pycnothrix",
    "Cissus quadrangularis",
    "Cissus rotundifolia",
    "Clarisia ilicifolia",
    "Clerodendrum perrieri",
    "Combretum grandidierii",
    "Commelina africana",
    "Commelina benghalensis",
    "Commelina foskalaei",
    "Commelina latifolia",
    "Commelina lyallii",
    "Commelina petersii",
    "Commiphora",
    "Corchorus trilocularis",
    "Cotula laxa",
    "Crassula humbertii",
    "Crossandra subcaulis",
    "Crotalaria",
    "Croton arenicola",
    "Croton boiteaui",
    "Cucumis hirsutus",
    "Cucurbita maxima",
    "Cynodon dactylon",
    "Cyperus rotundus",
    "Cyphostemma serpens",
    "Dactyloctenium aegyptium",
    "Diascia namaquensis",
    "Digitaria milanjiana",
    "Diospyros nyriophylla",
    "Duellia albopurpurea",
    "Duroia",
    "Dyschoriste radicans",
    "Ecobolium linneanum",
    "Ehrharta",
    "Eragrostis ciliaris",
    "Eragrostis congesta",
    "Eugenia",
    "Euphorbia",
    "Euphorbia hirta",
    "Euphorbia prostrata",
    "Euphorbia stenoclada",
    "Felicia",
    "Felicia australis",
    "Felicia merxmuelleri",
    "Fernando madagascariensis",
    "Fingerhuthia africana",
    "Galenia africana",
    "Genipa americana",
    "Geophila cordifolia",
    "Glinus latoides",
    "Grielum humifusum",
    "Guettarda",
    "Helicostylis tomentosa",
    "Heliophila variabilis",
    "Hermannia",
    "Hermannia althaefolia",
    "Heteropogon contortus",
    "Hyobanche sanguinea",
    "Indigofera schimperi",
    "Inga",
    "Ipomoea mombassana",
    "Jacaratia spinosa",
    "Justicia anselliana",
    "Kalanchoe lanceolata",
    "Lachenalia carnosa",
    "Lebeckia sericea",
    "Leysera tenella",
    "Lycium tenue",
    "Mouriri",
    "Operculicarya pachypus",
    "Opuntia",
    "Opuntia vulgaris",
    "Osteospermum hyoseroides",
    "Oxalis",
    "Oxalis pes-caprae",
    "Panicum atrosanguineum",
    "Panicum massaiense",
    "Panicum maximum",
    "Pentenisia ouranogyne",
    "Phaseolus vulgaris",
    "Phyllanthus nummulariifolius",
    "Polygala erioptera",
    "Portulaca grandiflora",
    "Portulaca quadrifida",
    "Poupartia caffra",
    "Pourouma",
    "Pourouma guianensis",
    "Pouteria macrophylla",
    "Protium",
    "Pseudoruellia perrieri",
    "Psidium",
    "Pteronia divaricata",
    "Quiina paraensis",
    "Ruellia",
    "Ruellia poissonii",
    "Salsola kali",
    "Senecio cardaminefolius",
    "Sida ovata",
    "Solanum burchelli",
    "Sorocea",
    "Spondias mombin",
    "Stipagrostis",
    "Sutera pedunculosa",
    "Tephrosia pumila",
    "Tetragastris altissima",
    "Tetragonia rosea",
    "Themeda triandra",
    "Tragus berteronianus",
    "Tribulus terrestris",
    "Urochloa brachyura",
    "Urochloa pullulans",
    "Xylopia amazônica",
    "Zygophyllum depauperatum",
    "Zygophyllum madecassum",
})
SCOPES = {"research_only_source_review", "research_only_terrestrial_tortoise_review",
          "research_only_publication_review_batch"}


def get(path, params=None):
    url = ("https://api.gbif.org/" + path if path.startswith("v2/") else API + path) + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "GeobukbapResearch/1.0"})
            with urllib.request.urlopen(req, timeout=18) as response:
                return json.load(response)
        except (OSError, ValueError, urllib.error.HTTPError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def key_ok(key):
    return type(key) is int and key > 0


def resolve_name(name, rank, fetch=get):
    query = re.sub(r"\s+spp?\.$", "", name) if rank == "genus" else name
    base = {"source_name": name, "source_rank": rank, "query": query,
            "accepted_name": None, "accepted_gbif_key": None, "matched_gbif_key": None,
            "source_url": None, "public_eligible": False, "feeding_verdict": None}
    if rank in {"family", "order", "class", "phylum", "kingdom"}:
        return {**base, "status": "higher_rank_not_resolved", "reason": "Source rank retained; resolver does not promote higher-rank labels"}
    if rank not in {"species", "genus"}:
        return {**base, "status": "non_taxonomic_or_common_name", "reason": "No taxon inferred"}
    required = r"[A-Z][a-z]+" + (r" [a-z][a-z-]+" if rank == "species" else "")
    if not re.fullmatch(required, query):
        return {**base, "status": "unresolved", "reason": "Invalid source name or rank"}
    kingdom = "Plantae" if query in PLANTS else "Animalia"
    params = {"name": query, "kingdom": kingdom, "rank": rank.upper(), "strict": "true", "verbose": "true"}
    raw = {"match_request": params}
    def stop(reason):
        return {**base, "status": "unresolved", "reason": reason, "raw": raw}
    try:
        m = raw["match"] = fetch("species/match", params)
        if (m.get("matchType") != "EXACT" or m.get("confidence", 0) < 95
                or m.get("rank") != rank.upper() or m.get("kingdom") != kingdom
                or not key_ok(m.get("usageKey"))):
            return stop("Match not exact, confident, rank-specific and kingdom-consistent")
        key = m["usageKey"]
        original = raw["matched_usage"] = fetch(f"species/{key}", None)
        if (original.get("key") != key or original.get("canonicalName", "").casefold() != query.casefold()
                or original.get("rank") != rank.upper() or original.get("kingdom") != kingdom):
            return stop("Original name usage does not verify exact source name/rank/kingdom")
        status = original.get("taxonomicStatus")
        accepted_key = key if status == "ACCEPTED" else original.get("acceptedKey")
        if status != "ACCEPTED" and status not in {"SYNONYM", "HOMOTYPIC_SYNONYM", "HETEROTYPIC_SYNONYM"}:
            return stop("Name usage status not accepted or recognized synonym")
        if not key_ok(accepted_key):
            return stop("Accepted key absent")
        if m.get("acceptedUsageKey") not in (None, accepted_key):
            return stop("Match and usage disagree about accepted identity")
        for a in m.get("alternatives", []):
            if (a.get("matchType") == "EXACT" and a.get("confidence", 0) >= 95
                    and a.get("rank") == rank.upper() and a.get("kingdom") == kingdom
                    and a.get("acceptedUsageKey", a.get("usageKey")) != accepted_key):
                return stop("Competing exact same-rank name match")
        accepted = original if accepted_key == key else fetch(f"species/{accepted_key}", None)
        raw["accepted_usage"] = accepted
        if (accepted.get("key") != accepted_key or accepted.get("taxonomicStatus") != "ACCEPTED"
                or accepted.get("rank") != rank.upper() or accepted.get("kingdom") != kingdom
                or not accepted.get("canonicalName")):
            return stop("Accepted name usage did not verify")
        return {**base, "status": "exact_accepted" if key == accepted_key else "exact_synonym",
                "matched_gbif_key": key, "accepted_gbif_key": accepted_key,
                "accepted_name": accepted["canonicalName"], "source_url": f"https://www.gbif.org/species/{accepted_key}",
                "reason": "GBIF source identity only; source rank preserved, historical usage still requires context", "raw": raw}
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        return {**base, "status": "request_error", "reason": type(exc).__name__, "raw": raw}


COL_XR = "7ddf754f-d193-4cc9-b351-99906754a03b"

def assess_col_xr(row, raw, params):
    """Use only exact, rank-specific hits. Alternatives resolving to same key are not conflicts."""
    q, rank = row["query"], row["source_rank"].upper()
    kingdom = params["kingdom"]
    diag, usage = raw.get("diagnostics", {}), raw.get("usage", {})
    synonym = raw.get("synonym") is True
    accepted = raw.get("acceptedUsage") if synonym else usage
    result = {"status": "needs_manual_review", "params": params, "raw": raw,
              "accepted_name": None, "accepted_col_xr_key": None}
    synonym_status = {"SYNONYM", "HOMOTYPIC_SYNONYM", "HETEROTYPIC_SYNONYM"}
    classification = raw.get("classification", [])
    if (diag.get("matchType") != "EXACT" or diag.get("confidence", 0) < 95
            or usage.get("rank") != rank or usage.get("canonicalName", "").casefold() != q.casefold()
            or not accepted or accepted.get("rank") != rank
            or (synonym and (usage.get("status") not in synonym_status or accepted.get("status") not in (None, "ACCEPTED")))
            or (not synonym and usage.get("status") != "ACCEPTED")
            or not accepted.get("key") or not accepted.get("canonicalName")
            or not any(x.get("rank") == "KINGDOM" and x.get("name") == kingdom for x in classification)
            or not classification
            or classification[-1].get("key") != accepted["key"]
            or classification[-1].get("name") != accepted["canonicalName"]
            or classification[-1].get("rank") != rank):
        return result
    # v2 acceptedUsage may omit status. Terminal accepted classification is required above,
    # and any high-confidence exact alternative at same rank must resolve to that same key.
    for alt in diag.get("alternatives", []) or raw.get("alternatives", []):
        ad, au = alt.get("diagnostics", {}), alt.get("usage", {})
        if ad.get("matchType") != "EXACT" or ad.get("confidence", 0) < 95 or au.get("rank") != rank:
            continue
        aa = alt.get("acceptedUsage") if au.get("status") in synonym_status else au if au.get("status") == "ACCEPTED" else {}
        if not aa or aa.get("key") != accepted["key"]:
            return result
    result.update(accepted_name=accepted["canonicalName"], accepted_col_xr_key=str(accepted["key"]))
    result["status"] = ("agrees_with_backbone" if row["accepted_name"] == accepted["canonicalName"]
                        else "different_or_unresolved_backbone")
    return result


def check_col_xr(row, fetch=get):
    if row["source_rank"] not in {"species", "genus"}:
        return {"status": "not_applicable"}
    q, rank = row["query"], row["source_rank"].upper()
    kingdom = "Plantae" if q in PLANTS else "Animalia"
    params = {"scientificName": q, "taxonRank": rank, "kingdom": kingdom,
              "checklistKey": COL_XR, "strict": "true", "verbose": "true"}
    try:
        return assess_col_xr(row, fetch("v2/species/match", params), params)
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:
        return {"status": "request_error", "params": params, "reason": type(exc).__name__}


def build(paths, output, fetch=get):
    names = {}
    inputs = {}
    observation_ids = set()
    for p in paths:
        data = p.read_bytes()
        inputs[p.name] = hashlib.sha256(data).hexdigest()
        batch = json.loads(data)
        if (batch.get("scope") not in SCOPES or batch.get("public_eligible") is not False
                or batch.get("feeding_verdict_use") is not False):
            raise ValueError("Unexpected source scope")
        for o in batch["observations"]:
            if o.get("public_eligible") is not False or o.get("feeding_verdict") is not None:
                raise ValueError("Unexpected feeding verdict or public eligibility")
            if o["observation_id"] in observation_ids:
                raise ValueError("Duplicate observation ID across review inputs")
            observation_ids.add(o["observation_id"])
            k = (o["food_name_as_reported"], o["food_rank_as_reported"])
            kingdom_hint = o.get("food_kingdom_as_reported")
            if kingdom_hint is not None:
                if kingdom_hint not in {"Animalia", "Plantae"}:
                    raise ValueError("Unknown source kingdom")
                if k[1] in {"species", "genus"}:
                    q = re.sub(r"\s+spp?\.$", "", k[0]) if k[1] == "genus" else k[0]
                    if kingdom_hint != ("Plantae" if q in PLANTS else "Animalia"):
                        raise ValueError("Source kingdom differs from explicit resolver mapping")
            names.setdefault(k, []).append({"batch": p.name, "observation_id": o["observation_id"]})
    keys = sorted(names)
    with ThreadPoolExecutor(max_workers=4) as pool:
        resolved = list(pool.map(lambda k: resolve_name(*k, fetch=fetch), keys))
        current = list(pool.map(lambda r: check_col_xr(r, fetch=fetch), resolved))
    rows = [{**r, "col_xr": x, "observations": names[k]} for k, r, x in zip(keys, resolved, current)]
    report = {"scope": "research_only_food_taxonomy_crosswalk", "feeding_verdict_use": False,
              "public_eligible": False, "source": "GBIF legacy Backbone v1 and current COL XR v2 (separate, not independent sources)",
              "inputs": inputs, "unique_source_labels": len(rows),
              "observation_count": sum(len(r["observations"]) for r in rows),
              "status_counts": dict(Counter(r["status"] for r in rows)),
              "rank_counts": dict(Counter(r["source_rank"] for r in rows)),
              "col_xr_status_counts": dict(Counter(r["col_xr"]["status"] for r in rows)),
              "note": "Taxonomy is not ingestion, safety, nutrition, or endorsement. Common names, foods and unresolved identities remain unmapped; genus does not imply species.",
              "rows": rows}
    if output.exists():
        raise ValueError("Unused output required")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", nargs="+", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    report = build(a.input, a.output)
    print(json.dumps({k:v for k,v in report.items() if k != "rows"}, indent=2))
    if report["status_counts"].get("request_error", 0) or report["col_xr_status_counts"].get("request_error", 0):
        raise SystemExit(1)
