#!/usr/bin/env python3
"""Research-only GBIF accepted reptile species intake; no dietary inference."""
import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

def fetch(path, params):
    url = "https://api.gbif.org/v1/" + path + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as response:
        return json.load(response)

def collect(get):
    match = get("species/match", {"name": "Reptilia", "rank": "CLASS", "kingdom": "Animalia"})
    if match.get("rank") != "CLASS" or match.get("canonicalName") != "Reptilia" or match.get("matchType") != "EXACT" or not isinstance(match.get("usageKey"), int):
        raise ValueError("Unresolved reptile class")
    key = match["usageKey"]
    rows, names, rejected = {}, {}, []
    offset = 0
    while True:
        page = get("species/search", {"higherTaxonKey": key, "rank": "SPECIES", "status": "ACCEPTED", "datasetKey": "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c", "limit": 1000, "offset": offset})
        results = page["results"]
        if not isinstance(results, list) or not isinstance(page.get("endOfRecords"), bool):
            raise ValueError("Malformed GBIF page")
        for item in results:
            name, ident = item.get("canonicalName", ""), item.get("key")
            if item.get("rank") != "SPECIES" or item.get("taxonomicStatus") != "ACCEPTED" or item.get("classKey") != key or not isinstance(ident, int) or not re.fullmatch(r"[A-Z][a-z-]+ [a-z][a-z-]+", name):
                rejected.append({"key": ident, "name": name, "reason": "identity_or_scope"})
                continue
            if ident in rows or name.casefold() in names:
                raise ValueError("Duplicate species identity; inspect pagination or taxonomy")
            names[name.casefold()] = ident
            rows[ident] = {"scientific_name": name, "taxon_id": "gbif:" + str(ident), "source_url": "https://www.gbif.org/species/" + str(ident), "order": item.get("order"), "family": item.get("family"), "identity_status": "taxonomy_candidate", "diet_categories": [], "feeding_verdict": None}
        if page["endOfRecords"]:
            break
        if not results:
            raise ValueError("Unexpected empty intermediate page")
        offset += len(results)
        if offset >= 100000:
            raise ValueError("Pagination safety bound exceeded")
    if not rows:
        raise ValueError("No reptile species returned")
    return {"scope": "research_only_taxonomy_not_feeding_evidence", "source": "GBIF Backbone Taxonomy", "class_key": key, "record_count": len(rows), "rejected": rejected, "records": sorted(rows.values(), key=lambda r: r["scientific_name"])}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    report = collect(fetch)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"record_count": report["record_count"], "rejected": len(report["rejected"])}))
