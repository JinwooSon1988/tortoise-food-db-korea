#!/usr/bin/env python3
"""Persist an auditable compact snapshot of a previously verified taxonomy artifact."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

ARTIFACT_ID = 17751363864
RUN_ID = 51548814556
RAW_SHA256 = "5f69de0589746f435642cf1b8b63ec48fd6ec14d54c3bf8b63351259c0f7c257"
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

ARTIFACT_PROFILES = {
    "5d45a3c39b26cbab4b3e8d72261cdc1dd41abeb8d951db19b495baa7f37c38cf": (52112652435, 17977168209, 363),
    RAW_SHA256: (RUN_ID, ARTIFACT_ID, 56),
    "df07d195921d5772bfdc43f82d013401d17221f53c4005eb4f5991b2035127aa": (52109062609, 17975528755, 150),
    "2130a77b761a2b7502c8e167dd598fe81bf6f13bde0770f376f1bd7c75d18804": (52111074130, 17976783107, 222),
    "e96a0bd5b8200f55c1337997a6f9cafcf3c38f5bd8092e649834048bba82641e": (51779112159, 17846466008, 97),
}
def compact(raw, inputs):
    raw_hash = sha(raw)
    if raw_hash not in ARTIFACT_PROFILES:
        raise ValueError("Unexpected original artifact checksum")
    run_id, artifact_id, expected_count = ARTIFACT_PROFILES[raw_hash]
    source = json.loads(raw.read_text())
    if source["observation_count"] != expected_count:
        raise ValueError("Artifact count mismatch")
    if source["public_eligible"] is not False or source["feeding_verdict_use"] is not False:
        raise ValueError("Unsafe source")
    if {p.name:sha(p) for p in inputs} != source["inputs"]:
        raise ValueError("Source review checksums differ")
    lookup = {}
    for p in inputs:
        for o in json.loads(p.read_text())["observations"]:
            lookup[(p.name,o["observation_id"])] = (o["food_name_as_reported"],o["food_rank_as_reported"])
    rows, seen, labels = [], set(), set()
    for r in source["rows"]:
        label = (r["source_name"],r["source_rank"])
        if label in labels or r["public_eligible"] is not False or r["feeding_verdict"] is not None:
            raise ValueError("Duplicate or unsafe label")
        labels.add(label)
        for o in r["observations"]:
            key = (o["batch"],o["observation_id"])
            if key in seen or lookup.get(key) != label:
                raise ValueError("Missing, duplicate or mismatched observation")
            seen.add(key)
        col = r["col_xr"]
        if col["status"] == "agrees_with_backbone":
            if not r["accepted_gbif_key"] or not col["accepted_col_xr_key"] or r["accepted_name"] != col["accepted_name"]:
                raise ValueError("Agreement missing accepted identifiers")
        row = {k:v for k,v in r.items() if k not in {"raw","col_xr"}}
        row["col_xr"] = {k:v for k,v in col.items() if k != "raw"}
        row["taxonomy_disposition"] = ("dual_source_agreement" if col["status"]=="agrees_with_backbone" else
            "not_applicable" if col["status"]=="not_applicable" else "manual_review_required")
        rows.append(row)
    if seen != set(lookup) or len(rows)!=source["unique_source_labels"] or len(seen)!=source["observation_count"]:
        raise ValueError("Incomplete snapshot")
    return {**{k:v for k,v in source.items() if k!="rows"},
        "raw_artifact":{"run_id":run_id,"artifact_id":artifact_id,"sha256":raw_hash,
          "url":f"https://github.com/JinwooSon1988/tortoise-food-db-korea/actions/runs/{run_id}/artifacts/{artifact_id}"},
        "snapshot_note":f"Compact archived decisions for {expected_count} observations only. Raw API responses excluded; crosswalk is not updated or independently re-resolved.",
        "taxonomy_disposition_counts":dict(Counter(r["taxonomy_disposition"] for r in rows)),
        "rows":rows}
if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--raw",type=Path,required=True)
    p.add_argument("--inputs",type=Path,nargs="+",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    r=compact(a.raw,a.inputs)
    with a.output.open("x",encoding="utf-8") as f: json.dump(r,f,indent=2);f.write("\n")
    print(r["taxonomy_disposition_counts"])
