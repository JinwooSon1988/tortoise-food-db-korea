#!/usr/bin/env python3
"""Build one work item per publication; preserve every unresolved taxon/source pair."""
import argparse
import csv
import hashlib
import json
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

def build(queue, first, terrestrial, artifact, output):
    raw_queue = queue.read_bytes()
    source_batches = [json.loads(first.read_text()), json.loads(terrestrial.read_text())]
    digest = hashlib.sha256(raw_queue).hexdigest()
    if any(b["source_queue_sha256"] != digest or b["public_eligible"] is not False for b in source_batches):
        raise ValueError("Review batch provenance mismatch")
    with queue.open(newline="",encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    reviewed1 = {(r["source_database"],r["source_record_id"],r["taxon_id"]) for r in source_batches[0]["reviews"]}
    reviewed2 = {(r["source_database"],r["source_record_id"],t["taxon_id"]) for r in source_batches[1]["reviews"] for t in r["matched_taxa"]}
    if reviewed1 & reviewed2:
        raise ValueError("Duplicate review coverage")
    reviewed = reviewed1 | reviewed2
    by = defaultdict(list)
    all_pairs = {(r["source_database"],r["source_record_id"],r["mentioned_taxon_id"]) for r in rows}
    if len(all_pairs)!=len(rows) or not reviewed <= all_pairs:
        raise ValueError("Duplicate or unknown queue pair")
    for r in rows:
        pair = (r["source_database"],r["source_record_id"],r["mentioned_taxon_id"])
        if pair not in reviewed:
            by[pair[:2]].append(r)
    prior = {r[:2] for r in reviewed}
    art_hash=hashlib.sha256(artifact.read_bytes()).hexdigest()
    if source_batches[0]["literature_artifact"]["sha256"]!=art_hash:
        raise ValueError("Artifact SHA mismatch")
    with zipfile.ZipFile(artifact) as z:
        if z.testzip() is not None: raise ValueError("Artifact CRC failure")
        records = [json.loads(l) for l in z.read("reptile-leads.jsonl").splitlines()]
    leads = {(r["source_database"],r["source_record_id"]):r for r in records}
    if len(leads)!=len(records) or not set(by)<=set(leads): raise ValueError("Missing or duplicate literature metadata")
    work=[]
    for key, pairs in sorted(by.items()):
        lead=leads[key]
        if lead.get("feeding_verdict") is not None:
            raise ValueError("Unexpected verdict")
        # Priority is logistical only. Unknown/extinct flags are never evidence of living status.
        eligible = [r for r in pairs if r["review_priority"]=="review_topic_mention"]
        bucket=("reopen_reviewed_source" if key in prior else
                "topic_pmc_locator" if eligible and lead.get("pmcid") else
                "topic_other_locator" if eligible else
                "remaining_pmc_locator" if lead.get("pmcid") else "remaining_other_locator")
        work.append({"source_database":key[0],"source_record_id":key[1],"doi":lead.get("doi"),
            "pmcid":lead.get("pmcid"),"publication_url":lead["source_url"],
            "has_abstract":bool(lead.get("abstract_text")),"reviewed_source_other_pair":key in prior,
            "preprint_discovery_record":key[0]=="PPR","access_bucket":bucket,
            "pending_pairs":[{"taxon_id":r["mentioned_taxon_id"],"scientific_name":r["mentioned_scientific_name"],
                "gbif_extinct_flag":r["gbif_extinct_flag"],"review_priority":r["review_priority"]} for r in pairs],
            "public_eligible":False,"feeding_verdict":None})
    order={"reopen_reviewed_source":0,"topic_pmc_locator":1,"topic_other_locator":2,"remaining_pmc_locator":3,"remaining_other_locator":4}
    work.sort(key=lambda r:(order[r["access_bucket"]],r["source_database"],r["source_record_id"]))
    report={"scope":"research_only_publication_worklist","feeding_verdict_use":False,
        "source_queue_sha256":digest,"literature_artifact_sha256":art_hash,
        "review_batch_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [first,terrestrial]},
        "total_pairs":len(rows),"reviewed_pair_count":len(reviewed),"pending_pair_count":len(all_pairs-reviewed),
        "pending_publication_count":len(work),"previously_reviewed_source_count":len(set(by)&prior),
        "new_publication_count":len(set(by)-prior),"pmcid_locator_count":sum(bool(r["pmcid"]) for r in work),
        "abstract_present_count":sum(r["has_abstract"] for r in work),
        "bucket_counts":dict(Counter(r["access_bucket"] for r in work)),
        "note":"PMC identifier is a locator, not verified free full text. Extinction flags need validation. Source records grouped, not necessarily unique works across versions. No new evidence verdict.",
        "work_items":work}
    if output.exists():raise ValueError("Unused output required")
    head={k:v for k,v in report.items() if k!="work_items"}
    output.write_text(json.dumps(head,indent=2)[:-2]+',\n  "work_items": [\n'+',\n'.join("    "+json.dumps(r,separators=(",",":")) for r in work)+"\n  ]\n}\n")
    return report

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    for name in ("queue","first","terrestrial","artifact","output"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    r=build(a.queue,a.first,a.terrestrial,a.artifact,a.output)
    print(json.dumps({k:v for k,v in r.items() if k!="work_items"},indent=2))
