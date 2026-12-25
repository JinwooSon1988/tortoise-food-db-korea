#!/usr/bin/env python3
"""Advance a historical research worklist using reviewed pairs, never inferred verdicts."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def safe(row):
    return row.get("public_eligible") is False and "feeding_verdict" in row and row["feeding_verdict"] is None

def advance(worklist, review):
    work = json.loads(worklist.read_text())
    batch = json.loads(review.read_text())
    if (batch["public_eligible"] is not False or batch["feeding_verdict_use"] is not False
            or work["feeding_verdict_use"] is not False
            or batch["source_queue_sha256"] != work["source_queue_sha256"]
            or batch["literature_artifact_sha256"] != work["literature_artifact_sha256"]
            or Path(batch["source_worklist"]).name != worklist.name
            or batch["source_worklist_sha256"] != digest(worklist)):
        raise ValueError("Review provenance or safety mismatch")
    source_key = lambda r: (r["source_database"], r["source_record_id"])
    pair_key = lambda r,t: (*source_key(r), t["taxon_id"])
    original = {pair_key(r,t):t for r in work["work_items"] for t in r["pending_pairs"]}
    if len(original) != work["pending_pair_count"] or len(original) != sum(len(r["pending_pairs"]) for r in work["work_items"]):
        raise ValueError("Queue coverage mismatch")
    published = {}
    reviewed = {}
    for r in batch["reviews"]:
        if not safe(r) or source_key(r) in published:
            raise ValueError("Unsafe or repeated source review")
        published[source_key(r)] = r
        for t in r["matched_taxa"]:
            k = pair_key(r,t)
            if not safe(t) or k in reviewed or k not in original:
                raise ValueError("Unsafe, duplicate or unknown review pair")
            # Preserve exact discovery metadata including unresolved extinction flags.
            if any(t.get(f) != original[k][f] for f in ("scientific_name","gbif_extinct_flag","review_priority")):
                raise ValueError("Discovery identity changed")
            reviewed[k] = t
    if len(reviewed) != batch["selected_pair_count"] or len(published) != batch["unique_publication_count"]:
        raise ValueError("Review coverage mismatch")
    ids = set()
    for o in batch["observations"]:
        key = source_key(o)
        if not safe(o) or o.get("food_taxon_id") is not None or key not in published or o["observation_id"] in ids:
            raise ValueError("Invalid or unsafe observation")
        ids.add(o["observation_id"])
        if o["review_level"] != published[key]["review_level"] or o["source_url"] != published[key]["source_url"]:
            raise ValueError("Observation source mismatch")
        for c in o["consumers"]:
            p = reviewed.get(pair_key(o,c))
            if not p or p["scientific_name"] != c["name"] or p["role"] != "study_subject_or_diet_context":
                raise ValueError("Consumer relation or role mismatch")
    if len(ids) != batch["observation_count"] or len({source_key(o) for o in batch["observations"]}) != batch["source_count_with_observations"]:
        raise ValueError("Observation count mismatch")
    remaining = []
    for r in work["work_items"]:
        if not safe(r):
            raise ValueError("Unsafe prior work item")
        pending = [t for t in r["pending_pairs"] if pair_key(r,t) not in reviewed]
        if not pending:
            continue
        row = {**r, "pending_pairs": pending}
        row["reviewed_source_other_pair"] = r["reviewed_source_other_pair"] or source_key(r) in published
        topic = any(t["review_priority"] == "review_topic_mention" for t in pending)
        row["access_bucket"] = ("reopen_reviewed_source" if row["reviewed_source_other_pair"] else
                                "topic_pmc_locator" if topic and row["pmcid"] else
                                "topic_other_locator" if topic else
                                "remaining_pmc_locator" if row["pmcid"] else "remaining_other_locator")
        remaining.append(row)
    order = {k:i for i,k in enumerate(("reopen_reviewed_source","topic_pmc_locator","topic_other_locator","remaining_pmc_locator","remaining_other_locator"))}
    remaining.sort(key=lambda r:(order[r["access_bucket"]], *source_key(r)))
    count = sum(len(r["pending_pairs"]) for r in remaining)
    if count + len(reviewed) != len(original) or work["total_pairs"] != work["reviewed_pair_count"] + len(original):
        raise ValueError("Partition mismatch")
    return {**work,
        "prior_worklist_sha256": digest(worklist),
        "review_batch_sha256": {**work["review_batch_sha256"], review.name:digest(review)},
        "reviewed_pair_count":work["reviewed_pair_count"]+len(reviewed),
        "pending_pair_count":count,
        "pending_publication_count":len(remaining),
        "previously_reviewed_source_count":sum(r["reviewed_source_other_pair"] for r in remaining),
        "new_publication_count":sum(not r["reviewed_source_other_pair"] for r in remaining),
        "pmcid_locator_count":sum(bool(r["pmcid"]) for r in remaining),
        "abstract_present_count":sum(r["has_abstract"] for r in remaining),
        "bucket_counts":dict(Counter(r["access_bucket"] for r in remaining)),
        "work_items":remaining}

def write_compact(result, path):
    head = {k:v for k,v in result.items() if k!="work_items"}
    data = json.dumps(head,indent=2)[:-2]+',\n  "work_items": [\n'+',\n'.join("    "+json.dumps(r,separators=(",",":")) for r in result["work_items"])+"\n  ]\n}\n"
    with path.open("x",encoding="utf-8") as f:
        f.write(data)

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    for name in ("worklist","review","output"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    result=advance(a.worklist,a.review)
    write_compact(result,a.output)
    print(json.dumps({k:v for k,v in result.items() if k!="work_items"},indent=2))
