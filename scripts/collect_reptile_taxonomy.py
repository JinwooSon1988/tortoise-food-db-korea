#!/usr/bin/env python3
"""Research-only GBIF accepted reptile species intake; no dietary inference."""
import argparse
import http.client
import hashlib
import os
import tempfile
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

GROUPS = ("Crocodylia", "Squamata", "Testudines", "Sphenodontia")
SCOPE = "research_only_taxonomy_not_feeding_evidence"
SOURCE = "GBIF Backbone Taxonomy"


def collect(get, groups=GROUPS):
    groups = tuple(groups)
    if not groups or len(set(groups)) != len(groups) or any(group not in GROUPS for group in groups):
        raise ValueError("Invalid group selection")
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
    return {"scope": SCOPE, "source": SOURCE, "group_keys": keys, "record_count": len(rows), "rejected": rejected, "records": sorted(rows.values(), key=lambda r: r["scientific_name"])}

def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
            stream.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def checkpointed_get(directory, upstream=fetch, deadline=None, now=time.monotonic):
    """Cache exact completed responses within a single workflow run only."""
    def get(path, params):
        identity = {"version": 1, "source": SOURCE, "path": path, "params": params}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        target = directory / (digest + ".json")
        if target.exists():
            saved = json.loads(target.read_text(encoding="utf-8"))
            if saved.get("identity") != identity or not isinstance(saved.get("response"), dict):
                raise ValueError("Invalid checkpoint identity or response")
            print(f"GBIF checkpoint reused {path} offset={params.get('offset', '-')}", flush=True)
            return saved["response"]
        if deadline is not None and now() >= deadline:
            raise TimeoutError("Soft collection deadline reached; preserve checkpoints and rerun failed group")
        payload = upstream(path, params)
        if not isinstance(payload, dict):
            raise ValueError("Invalid GBIF payload")
        # Do not cache malformed pages or failed taxon matches.
        if path == "species/search":
            if not isinstance(payload.get("results"), list) or not isinstance(payload.get("endOfRecords"), bool):
                raise ValueError("Malformed GBIF page")
            if not payload["results"] and not payload["endOfRecords"]:
                raise ValueError("Unexpected empty intermediate page")
        elif path == "species/match":
            if (payload.get("canonicalName") != params.get("name") or payload.get("matchType") != "EXACT"
                    or payload.get("status") != "ACCEPTED" or payload.get("rank") not in ("CLASS", "ORDER")
                    or not isinstance(payload.get("usageKey"), int)):
                raise ValueError("Unresolved GBIF group")
        atomic_json(target, {"identity": identity, "response": payload})
        return payload
    return get


def merge_reports(reports):
    rows, names, keys, rejected = {}, set(), {}, []
    for report in reports:
        if report.get("scope") != SCOPE or report.get("source") != SOURCE:
            raise ValueError("Unexpected taxonomy report scope")
        group_keys = report.get("group_keys")
        if not isinstance(group_keys, dict) or len(group_keys) != 1:
            raise ValueError("Expected one completed group per report")
        group, key = next(iter(group_keys.items()))
        if group not in GROUPS or group in keys or key in keys.values() or type(key) is not int:
            raise ValueError("Invalid or duplicate group")
        keys[group] = key
        records = report.get("records")
        if not isinstance(records, list) or not records or report.get("record_count") != len(records):
            raise ValueError("Invalid group record count")
        problems = report.get("rejected")
        if not isinstance(problems, list) or any(not isinstance(item, dict) or item.get("group") != group for item in problems):
            raise ValueError("Invalid quarantine records")
        rejected.extend(problems)
        for row in records:
            name, ident = row.get("scientific_name"), row.get("taxon_id")
            if (not isinstance(name, str) or not re.fullmatch(r"[A-Z][a-z-]+ [a-z][a-z-]+", name)
                    or not isinstance(ident, str) or not re.fullmatch(r"gbif:[0-9]+", ident)
                    or row.get("source_url") != "https://www.gbif.org/species/" + ident[5:]
                    or row.get("reptile_group") != group or row.get("identity_status") != "taxonomy_candidate"
                    or row.get("diet_categories") != [] or "feeding_verdict" not in row or row["feeding_verdict"] is not None):
                raise ValueError("Invalid research-only taxon record")
            if ident in rows or name.casefold() in names:
                raise ValueError("Cross-group taxonomic identity conflict")
            rows[ident] = row
            names.add(name.casefold())
    if set(keys) != set(GROUPS):
        raise ValueError("All four complete groups are required")
    return {"scope": SCOPE, "source": SOURCE, "group_keys": keys, "record_count": len(rows),
            "records": sorted(rows.values(), key=lambda row: row["scientific_name"]),
            "rejected": rejected}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--group", choices=GROUPS)
    p.add_argument("--checkpoints", type=Path)
    p.add_argument("--soft-time-limit", type=int, default=0, help="Seconds before stopping at the next uncached request")
    p.add_argument("--merge-inputs", type=Path, nargs=4)
    args = p.parse_args()
    if args.output.exists():
        p.error("Output must be a new path")
    if args.soft_time_limit < 0 or (args.soft_time_limit and not args.checkpoints):
        p.error("Soft deadline requires checkpoints")
    if args.merge_inputs:
        if args.group or args.checkpoints:
            p.error("Merge mode cannot collect")
        report = merge_reports(json.loads(path.read_text(encoding="utf-8")) for path in args.merge_inputs)
    else:
        get = fetch
        if args.checkpoints:
            deadline = time.monotonic() + args.soft_time_limit if args.soft_time_limit else None
            get = checkpointed_get(args.checkpoints, deadline=deadline)
        report = collect(get, (args.group,) if args.group else GROUPS)
    atomic_json(args.output, report)
    print(json.dumps({"record_count": report["record_count"], "rejected": len(report["rejected"]),
                      "groups": list(report["group_keys"])}))


if __name__ == "__main__":
    main()
