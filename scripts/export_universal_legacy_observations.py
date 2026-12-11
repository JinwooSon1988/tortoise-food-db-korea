"""Convert legacy observations into research-only candidates; never publish verdicts."""
import json
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def convert(ledger):
    if ledger["feeding_verdict_use"] is not False:
        raise ValueError("Expected observation-only ledger")
    sources = {s["source_id"]: s for s in ledger["sources"]}
    if len(sources) != len(ledger["sources"]):
        raise ValueError("Duplicate source IDs")
    records, blocked, seen = [], [], set()
    for obs in ledger["observations"]:
        source = sources[obs["source_id"]]
        key = (obs["source_id"], obs["source_plant"])
        if key in seen:
            raise ValueError("Duplicate observation")
        seen.add(key)
        if not source.get("url"):
            blocked.append({"observation": obs, "reason": "missing_source_url"})
            continue
        ranks = {"genus":"genus", "genus_not_currently_mapped":"genus", "exact_species":"species", "exact_species_not_in_current_master_mapping":"species"}
        if obs["directness"] != "exact_subspecies_wild_observation" or source["taxon"] != "Testudo graeca ibera":
            raise ValueError("Unexpected consumer scope")
        name = obs["source_plant"].removesuffix(" sp.")
        record = {
            "record_id": "legacy-" + hashlib.sha256(json.dumps(key).encode()).hexdigest(),
            "consumer": {"scientific_name":source["taxon"], "rank":"subspecies", "identifier":None},
            "food":{"kind":"organism","label":obs["source_plant"],"taxon":{"scientific_name":name,"rank":ranks[obs["identity_scope"]],"identifier":None},"part":obs["observed_part"]},
            "event":"observed_ingestion","setting":"wild",
            "source":{"source_id":source["source_id"],"url":source["url"],"doi":source.get("doi"),"locator":None,"license":None},
            "review_status":"candidate","safety_verdict":None,
            "notes":json.dumps({"legacy_observation":obs,"location":source["location"],"study_period":source["study_period"],"does_not_support":source["does_not_support"]},ensure_ascii=False)
        }
        records.append(record)
    return {"records":records,"blocked":blocked,"feeding_verdict_use":False}

if __name__ == "__main__":
    ledger = json.loads((ROOT / "data/ibera_direct_feeding_evidence_v56.json").read_text(encoding="utf-8"))
    print(json.dumps(convert(ledger), ensure_ascii=False, indent=2))
