"""Regression guard for reviewed source rows and exact GBIF promotion."""
import json
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "harapan_2025_sundaic"
DOI = "https://doi.org/10.1111/1749-4877.12965"
QUEUE = ROOT / "research/evidence-queue/reviewed-2026-12-31"

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

class HarapanSourceIntake(TestCase):
    def test_evidence_context_and_identity(self):
        queue = load(QUEUE / "harapan-sundaic-table1.json")
        audit = load(QUEUE / "harapan-gbif-resolution-20261231.json")
        followup = load(ROOT / queue["taxonomy_resolution"]["followup"]["audit"])
        resolved = {r["row"]: r for r in followup["resolved"]}
        self.assertEqual(set(resolved), {3, 6, 19, 20, 25, 30})
        rows = queue["table_1"]
        self.assertEqual(len(rows), 40)
        self.assertEqual(sum(x["method"] == "DO" for x in rows), 15)
        self.assertEqual(sum(x["method"] == "LEK" for x in rows), 25)
        self.assertEqual(sum(x["status"] == "linked_direct_observation" for x in rows), 12)
        self.assertEqual(sum(x["status"] == "linked_interview_report" for x in rows), 25)
        self.assertEqual(sum(x["status"] == "held_genus_only" for x in rows), 3)
        self.assertEqual(sum(x["status"].startswith("held") for x in rows), 3)
        published = {r["row"]:r for r in audit["results"] if r["status"] == "exact_accepted_candidate"}
        self.assertEqual(len(published), 29)
        self.assertEqual(len(audit["review_disposition"]["new_taxa"]), 28)
        expected = []
        for r in rows:
            if r["status"].startswith("held"):
                self.assertIsNone(r["taxon_id"])
                continue
            expected.append((r["taxon_id"], r["reported_name"], "wild" if r["method"] == "DO" else "interview"))
            if r["row"] in resolved:
                a = resolved[r["row"]]
                self.assertEqual(r["taxon_id"], "gbif:" + str(a["taxon_key"]))
                self.assertEqual(r["reported_name"], a["reported_name"])
                self.assertEqual(r["identity_review"]["note"], a["note"])
            if r["row"] in published:
                p = published[r["row"]]
                self.assertEqual(r["taxon_id"], "gbif:" + str(p["detail"]["key"]))
                self.assertEqual(p["detail"]["canonicalName"], r["reported_name"])
                self.assertEqual(p["detail"]["taxonomicStatus"], "ACCEPTED")
                self.assertEqual(p["detail"]["rank"], "SPECIES")
                self.assertEqual(p["detail"]["kingdom"], "Plantae")
        for r in queue["additional_captive_trials"]:
            expected.append((r["taxon_id"], r["reported_name"], "captive"))
        actual = []
        types = {"wild": "wild_feeding_observation", "captive": "captive_feeding_record", "interview": "local_ecological_knowledge"}
        for path in (ROOT / "data/plant-catalog").glob("taxa-*.json"):
            for taxon in load(path)["records"]:
                for e in taxon["feeding_evidence"]:
                    if e["study"] != SOURCE:
                        continue
                    actual.append((taxon["id"], e["reported_name"], e["context"]))
                    self.assertEqual(taxon["feeding_safety_status"], "unassessed")
                    self.assertIsNone(taxon["safety_grade"])
                    if e.get("identity_review"):
                        a = resolved[e["identity_review"]["row"]]
                        self.assertEqual(a["accepted"], taxon["scientific"])
                        self.assertEqual(a["authorship"], taxon["authorship"])
                        self.assertEqual(a["reported_name"], e["reported_name"])
                        self.assertEqual(a["note"], e["identity_review"]["note"])
                        if a["reported_name"] != a["accepted"]:
                            self.assertEqual(e["name_resolution"]["basis"], "reviewed_source_spelling")
                    else:
                        self.assertEqual(e["reported_name"], taxon["scientific"])
                    self.assertEqual(e["tortoise"], "Manouria emys emys")
                    self.assertEqual(e["url"], DOI)
                    self.assertEqual(e["type"], types[e["context"]])
                    self.assertTrue(e["method"]["ko"] and e["method"]["en"])
                    if e["context"] == "interview":
                        self.assertEqual(taxon["research"]["status"], "interview_report_in_full_text")
                        self.assertIn("LEK", e["locator"])
                        self.assertIn("not a direct observation", e["finding"]["en"])
                        self.assertFalse(taxon["feeding_pending"])
        self.assertEqual(sorted(actual), sorted(expected))
        self.assertEqual(len(actual), 39)
