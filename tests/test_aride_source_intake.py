"""Regression gate for the original-text Aride Island evidence intake."""
import json
from pathlib import Path
from collections import Counter
ROOT = Path(__file__).resolve().parents[1]
def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))
audit = read("research/evidence-queue/reviewed-2026-12-29/aride-approved-evidence.json")
approved = audit["approved"]
held = audit["held"]
assert len(approved) == 6 and len(held) == 4
assert sum(len(x["source_candidate_ids"]) for x in approved) == 7
ids = [v for x in approved for v in x["source_candidate_ids"]] + [x["candidate_id"] for x in held]
assert len(ids) == len(set(ids)) == 11
assert all(x["public_eligible"] and x["feeding_grade"] is None for x in approved)
assert all(not x["public_eligible"] for x in held)
assert "Table S4 unavailable" in audit["source"]["supplement_status"]
source_url = audit["source"]["url"]
catalog = [r for p in (ROOT / "data/plant-catalog").glob("taxa-*.json") for r in json.loads(p.read_text(encoding="utf-8"))["records"]]
matched = [(r, e) for r in catalog for e in r.get("feeding_evidence", []) if e.get("url") == source_url]
assert Counter(r["id"] for r,e in matched) == Counter(x["catalog_taxon_id"] for x in approved)
search = {r[0]: r for r in read("data/plant-catalog/search.json")["rows"]}
sitemap = (ROOT / "sitemap-taxa.xml").read_text(encoding="utf-8")
for item in approved:
    r, e = next((r,e) for r,e in matched if r["id"] == item["catalog_taxon_id"])
    assert r["scientific"] == item["scientific"]
    assert r["feeding_evidence_status"] == "linked"
    assert e["tortoise"] == "Aldabrachelys gigantea" and e["context"] == "wild"
    assert e["verification"] == "reviewed_source_record"
    assert e["plant_part"] == item["plant_part"] and e["finding"] == item["finding"]
    assert e["method"] == item["method"]
    assert "does not separate" in e["finding"]["en"]
    assert "did not establish captive feeding" in e["finding"]["en"]
    assert search[r["id"]][5] > 0
    assert r["id"].replace(":", "%3A") in sitemap or r["id"] in sitemap
    if item["new_catalog_entry"]:
        assert r["safety_grade"] is None and r["feeding_safety_status"] == "unassessed"
records = read("data/catalog-evidence/reviewed-records.json")
key = "reviewed_f031dec89aa29cc8"
assert len([s for s in records["sources"] if s["source_key"] == key and s["url"] == source_url]) == 1
assert Counter(r["reported_name"] for r in records["records"] if r["source_key"] == key) == Counter(x["scientific"] for x in approved)
print("Aride: 6 exact species, 7 process claims, 4 held, no duplicate source, bilingual limitations verified.")
