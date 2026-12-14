#!/usr/bin/env python3
"""Research-only GBIF accepted reptile species intake; no dietary inference."""
import argparse
import http.client
import time
import urllib.error
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

def fetch(path, params, opener=urllib.request.urlopen, sleep=time.sleep):
    url = "https://api.gbif.org/v1/" + path + "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "GeobukbapResearch/1.0"})
            with opener(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
        except (http.client.IncompleteRead, urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
            if attempt == 4:
                raise
        sleep(min(30, 2 ** (attempt + 1)))

def collect(get):
    groups = ("Crocodylia", "Squamata", "Testudines", "Sphenodontia")
    rows, names, rejected, keys = {}, {}, [], {}
    for group in groups:
        match = get("species/match", {"name": group, "kingdom": "Animalia"})
        if match.get("canonicalName") != group or match.get("matchType") != "EXACT" or match.get("status") != "ACCEPTED" or match.get("rank") not in ("CLASS", "ORDER") or not isinstance(match.get("usageKey"), int):
            raise ValueError("Unresolved reptile group: " + json.dumps(match))
        key = match["usageKey"]
        if key in keys.values():
            raise ValueError("Duplicate group key")
        keys[group] = key
        offset = 0
        while True:
            page = get("species/search", {"higherTaxonKey": key, "rank": "SPECIES", "status": "ACCEPTED", "datasetKey": "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c", "limit": 250, "offset": offset})
            print(f"GBIF {group} offset={offset}", flush=True)
            results = page["results"]
            if not isinstance(results, list) or not isinstance(page.get("endOfRecords"), bool):
                raise ValueError("Malformed GBIF page")
            for item in results:
                name, ident = item.get("canonicalName", ""), item.get("key")
                if item.get("rank") != "SPECIES" or item.get("taxonomicStatus") != "ACCEPTED" or key not in (item.get("classKey"), item.get("orderKey")) or not isinstance(ident, int) or not re.fullmatch(r"[A-Z][a-z-]+ [a-z][a-z-]+", name):
                    rejected.append({"key": ident, "name": name, "group": group, "reason": "identity_or_scope"})
                    continue
                if ident in rows or name.casefold() in names:
                    raise ValueError("Duplicate species identity; inspect pagination or taxonomy")
                names[name.casefold()] = ident
                rows[ident] = {"scientific_name": name, "taxon_id": "gbif:" + str(ident), "source_url": "https://www.gbif.org/species/" + str(ident), "reptile_group": group, "order": item.get("order"), "family": item.get("family"), "identity_status": "taxonomy_candidate", "diet_categories": [], "feeding_verdict": None}
            if page["endOfRecords"]:
                break
            if not results:
                raise ValueError("Unexpected empty intermediate page")
            offset += len(results)
            if offset >= 100000:
                raise ValueError("Pagination safety bound exceeded")
    if not rows:
        raise ValueError("No reptile species returned")
    return {"scope": "research_only_taxonomy_not_feeding_evidence", "source": "GBIF Backbone Taxonomy", "group_keys": keys, "record_count": len(rows), "rejected": rejected, "records": sorted(rows.values(), key=lambda r: r["scientific_name"])}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    report = collect(fetch)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"record_count": report["record_count"], "rejected": len(report["rejected"])}))
