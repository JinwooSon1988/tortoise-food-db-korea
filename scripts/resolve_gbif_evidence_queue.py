#!/usr/bin/env python3
"""Resolve queued plant names against the official GBIF Backbone API.

Research-only: never writes plant-catalog data, assigns a feeding grade, or
promotes evidence. The emitted proposals require source and taxonomic review.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.gbif.org/v1/species/"
ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "research/evidence-queue/reviewed-2026-12-31/harapan-sundaic-table1.json"
# Explicit source spellings remain in the report. These are candidates, not
# automatic equivalences. The author-less Cyrtandra homonym also requires review.
REVIEW_CANDIDATES = {
    "Alocasia macrorrhiza": "Alocasia macrorrhizos",
    "Rhapidophora korthalsii": "Rhaphidophora korthalsii",
    "Walsura. pinnata": "Walsura pinnata",
    "Cyrtandra pendula": "Cyrtandra pendula Blume",
}

def get_json(path, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "Geobukbap-research/1.0 (read-only taxonomy validation)",
    })
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError) as exc:
            if isinstance(exc, urllib.error.HTTPError) and 400 <= exc.code < 500 and exc.code != 429:
                raise
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def compact_match(match):
    fields = ("usageKey", "acceptedUsageKey", "canonicalName", "scientificName",
              "rank", "status", "matchType", "confidence", "kingdom", "family",
              "order", "genus", "note")
    return {k: match[k] for k in fields if k in match}

def compact_detail(detail):
    fields = ("key", "canonicalName", "scientificName", "authorship", "rank",
              "taxonomicStatus", "kingdom", "family", "order", "genus",
              "acceptedKey", "speciesKey", "datasetKey")
    return {k: detail[k] for k in fields if k in detail}

def exact_accepted(name, match, detail):
    if not isinstance(match.get("usageKey"), int) or match["usageKey"] <= 0:
        return False
    return (
        match.get("matchType") == "EXACT"
        and match.get("confidence", 0) >= 95
        and match.get("rank") == "SPECIES"
        and match.get("status") == "ACCEPTED"
        and match.get("kingdom") == "Plantae"
        and match.get("canonicalName") == name
        and detail.get("key") == match["usageKey"]
        and detail.get("rank") == "SPECIES"
        and detail.get("taxonomicStatus") == "ACCEPTED"
        and detail.get("kingdom") == "Plantae"
        and detail.get("canonicalName") == name
        and bool(detail.get("family") and detail.get("genus") and detail.get("order"))
    )

def resolve(row, fetch=get_json):
    reported = row["reported_name"]
    result = {"row": row["row"], "reported_name": reported, "method": row["method"],
              "source_parts": row["reported_parts"], "status": "held",
              "public_eligible": False}
    if reported.endswith(" sp."):
        return {**result, "reason": "species unspecified in original"}
    query = REVIEW_CANDIDATES.get(reported, reported)
    result["query_name"] = query
    try:
        match = fetch("match", {"name": query, "kingdom": "Plantae", "strict": "true", "verbose": "true"})
        result["match"] = compact_match(match)
        alt = [compact_match(a) for a in match.get("alternatives", [])
               if a.get("rank") == "SPECIES" and a.get("canonicalName") == match.get("canonicalName")]
        result["same_name_alternatives"] = alt
        key = match.get("acceptedUsageKey") or match.get("usageKey")
        if isinstance(key, int) and key > 0:
            detail = fetch(str(key))
            result["detail"] = compact_detail(detail)
            result["official_api"] = API + str(key)
            result["official_species_url"] = "https://www.gbif.org/species/" + str(key)
            # Authorship and name ambiguity remain explicit, irrespective of API confidence.
            if reported in REVIEW_CANDIDATES:
                result["reason"] = "source spelling or homonym requires manual taxonomic review"
            elif any(a.get("usageKey") != match.get("usageKey") and
                     (a.get("acceptedUsageKey") or a.get("usageKey")) != key for a in alt):
                result["reason"] = "competing same-name species match"
            elif exact_accepted(reported, match, detail):
                result["status"] = "exact_accepted_candidate"
                result["reason"] = "exact accepted species proposal; source and existing catalog overlap still require review"
            else:
                result["reason"] = "not an exact accepted species with matching GBIF detail"
        else:
            result["reason"] = "no numeric GBIF usage key"
    except (ValueError, OSError, urllib.error.URLError) as exc:
        result["status"] = "request_failed"
        result["reason"] = str(exc)[:300]
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", type=Path, default=QUEUE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 9))
    args = parser.parse_args()
    intake = json.loads(args.queue.read_text(encoding="utf-8"))
    rows = [row for row in intake["table_1"] if row["status"].startswith("held")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(resolve, rows))
    output = {"schema_version": "1.0", "source_url": intake["source_url"],
              "doi": intake["doi"], "taxonomy_api": API, "scope": "research-only; never feeding safety",
              "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for result in results:
        print("GBIF_RESULT " + json.dumps(result, ensure_ascii=False, separators=(",", ":")), flush=True)
    print("GBIF_SUMMARY " + json.dumps({s: sum(r["status"] == s for r in results)
             for s in sorted({r["status"] for r in results})}), flush=True)

if __name__ == "__main__":
    main()
