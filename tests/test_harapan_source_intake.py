"""Regression checks for the Harapan Sundaic giant tortoise source intake."""
import json
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
DOI = "10.1111/1749-4877.12965"
SOURCE = "harapan_2025_sundaic"

def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))

class HarapanSourceIntake(TestCase):
    def test_evidence_context_and_identity(self):
        queue = load("research/evidence-queue/reviewed-2026-12-31/harapan-sundaic-table1.json")
        rows = queue["table_1"]
        self.assertEqual(len(rows), 40)
        self.assertEqual(sum(x["method"] == "DO" for x in rows), 15)
        self.assertEqual(sum(x["method"] == "LEK" for x in rows), 25)
        self.assertTrue(all(x["status"] == "held_interview_classification" for x in rows if x["method"] == "LEK"))
        self.assertEqual(sum(x["status"] == "held_genus_only" for x in rows), 3)
        expected = {
            "gbif:2984566": ("Artocarpus integer", {"wild", "captive"}),
            "gbif:5361904": ("Ficus racemosa", {"wild"}),
            "gbif:3152230": ("Durio zibethinus", {"captive"}),
        }
        for ident, (name, contexts) in expected.items():
            shard = load(f"data/plant-catalog/taxa-{int(ident.split(':')[1]) % 40:02}.json")
            taxon = next(r for r in shard["records"] if r["id"] == ident)
            self.assertEqual(taxon["scientific"], name)
            self.assertEqual(taxon["feeding_safety_status"], "unassessed")
            self.assertIsNone(taxon["safety_grade"])
            evidence = [e for e in taxon["feeding_evidence"] if e["study"] == SOURCE]
            self.assertEqual(len(evidence), len(contexts))
            self.assertEqual({e["context"] for e in evidence}, contexts)
            for e in evidence:
                self.assertEqual(e["reported_name"], name)
                self.assertEqual(e["tortoise"], "Manouria emys emys")
                self.assertEqual(e["url"], "https://doi.org/" + DOI)
                self.assertEqual(e["type"], "wild_feeding_observation" if e["context"] == "wild" else "captive_feeding_record")
                self.assertIn("Table 1" if e["context"] == "wild" else "Discussion", e["locator"])
                self.assertTrue(e["method"]["ko"] and e["method"]["en"])
        all_linked = []
        for p in (ROOT / "data/plant-catalog").glob("taxa-*.json"):
            for r in json.loads(p.read_text(encoding="utf-8"))["records"]:
                all_linked.extend((r["id"], e["context"]) for e in r["feeding_evidence"] if e["study"] == SOURCE)
        self.assertEqual(set(all_linked), {(k, c) for k, (_, cs) in expected.items() for c in cs})
        self.assertEqual(len(all_linked), 4)
