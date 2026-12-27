#!/usr/bin/env python3
"""Regression for source-reviewed plant intake: taxonomy, evidence, exclusions and catalog surfaces."""
import hashlib
import json
import unittest
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))

class DirectTableCatalogIntake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = read("research/evidence-queue/reviewed-2026-12-28/approved-feeding-records.json")
        cls.crosswalk = read("research/evidence-queue/reptile_food_taxonomy_snapshot_20261227_direct_tables.json")
        cls.cross = {(r["source_name"], r["source_rank"]): r for r in cls.crosswalk["rows"]}
        cls.source = read("research/evidence-queue/terrestrial_tortoise_source_review_20261227_direct_tables.json")
        cls.observations = {o["observation_id"]: o for o in cls.source["observations"]}
        cls.index = read("data/plant-catalog/index.json")
        cls.catalog = {r["id"]: r for s in cls.index["shards"]
                       for r in read("data/plant-catalog/" + s["file"])["records"]}
        cls.search = {r[0]: r for r in read("data/plant-catalog/search.json")["rows"]}
        cls.sitemap = (ROOT / "sitemap-taxa.xml").read_text(encoding="utf-8")
        cls.batch = read("data/catalog-evidence/reviewed-records.json")
        cls.sources = {r["source_key"]: r for r in cls.batch["sources"]}

    def test_scope_and_intake(self):
        rs = self.audit["records"]
        self.assertEqual(len(rs), 30)
        self.assertEqual(len({r["source_observation_id"] for r in rs}), 30)
        self.assertEqual(len({r["catalog_taxon_id"] for r in rs}), 30)
        self.assertEqual(sum(r["intake_status"] == "new_catalog_candidate" for r in rs), 29)
        self.assertEqual({r["scientific"] for r in self.audit["held_not_published"]},
                         {"Lycium tenue", "Felicia australis", "Sutera pedunculosa"})
        self.assertEqual(len(self.catalog), self.index["count"])
        self.assertEqual(sum(bool(r["feeding_evidence"]) for r in self.catalog.values()),
                         self.index["counts"]["with_feeding_evidence"])

    def test_provenance_and_exact_identity(self):
        for a in self.audit["records"]:
            with self.subTest(name=a["scientific"]):
                self.assertIs(a["reviewed"], True)
                self.assertIs(a["original_inspected"], True)
                self.assertEqual(a["evidence_basis"], "original_study")
                o = self.observations[a["source_observation_id"]]
                self.assertEqual(o["food_name_as_reported"], a["scientific"])
                self.assertEqual(o["food_rank_as_reported"], "species")
                self.assertEqual(o["food_kingdom_as_reported"], "Plantae")
                self.assertEqual(o["consumers"][0]["name"], a["tortoise"])
                self.assertEqual(o["doi"], a["source_url"].split("doi.org/")[1])
                x = self.cross[(a["scientific"], "species")]
                t = a["taxonomy_evidence"]
                self.assertEqual(t["archive_sha256"], self.crosswalk["raw_artifact"]["sha256"])
                self.assertEqual(x["taxonomy_disposition"], "dual_source_agreement")
                self.assertEqual(x["accepted_name"], a["accepted_scientific"])
                self.assertEqual(a["catalog_taxon_id"], f"gbif:{x['accepted_gbif_key']}")
                self.assertEqual(x["col_xr"]["accepted_col_xr_key"], a["col_xr_key"])
                self.assertEqual(t["gbif_accepted"]["canonicalName"], a["accepted_scientific"])
                self.assertEqual(t["gbif_accepted"]["rank"], "SPECIES")
                self.assertEqual(t["gbif_accepted"]["kingdom"], "Plantae")
                self.assertEqual(t["gbif_accepted"]["taxonomicStatus"], "ACCEPTED")
                self.assertTrue(t["third_source"]["url"].startswith("https://"))
                self.assertIn(t["third_source"]["basis"], {"accepted_name_agreement", "explicit taxonomic synonym under alternate accepted combination"})

    def test_public_record_matches_review(self):
        for a in self.audit["records"]:
            with self.subTest(name=a["scientific"]):
                r = self.catalog[a["catalog_taxon_id"]]
                self.assertEqual(r["scientific"], a["accepted_scientific"])
                self.assertEqual(r["taxonomy"]["taxon_key"], a["taxonomy_evidence"]["gbif_accepted"]["key"])
                self.assertEqual(r["family"], a["taxonomy_evidence"]["gbif_accepted"]["family"])
                self.assertEqual(r["feeding_safety_status"], "unassessed")
                self.assertIsNone(r["safety_grade"])
                self.assertEqual(r["feeding_evidence_status"], "linked")
                self.assertEqual(r["research"]["status"], "evidence_checked_in_full_text")
                key = "reviewed_" + hashlib.sha256(a["source_url"].encode()).hexdigest()[:16]
                c = [e for e in r["feeding_evidence"] if e["url"] == a["source_url"]
                     and e["reported_name"] == a["scientific"] and e["locator"] == a["locator"]]
                self.assertEqual(len(c), 1)
                e = c[0]
                self.assertEqual(e["verification"], "reviewed_source_record")
                self.assertEqual(e["study"], a["study_id"])
                self.assertEqual(e["type"], "wild_feeding_observation")
                self.assertEqual(e["tortoise"], a["tortoise"])
                self.assertEqual(e["context"], "wild")
                for field in ("method", "plant_part", "finding"):
                    self.assertEqual(e[field], a[field])
                    self.assertTrue(all(a[field][lang] for lang in ("ko", "en")))
                if a["scientific"] != r["scientific"]:
                    self.assertEqual(e["name_resolution"]["basis"], "gbif_synonym")
                    self.assertEqual(e["name_resolution"]["accepted"], r["scientific"])
                    self.assertEqual(e["name_resolution"]["reported"], a["scientific"])
                matches = [b for b in self.batch["records"] if b["source_key"] == key
                           and b["reported_name"] == a["scientific"] and b["locator"] == a["locator"]]
                self.assertEqual(len(matches), 1)
                for field in ("method", "plant_part", "finding"):
                    self.assertEqual(matches[0][field], a[field])
                self.assertEqual(self.sources[key]["url"], a["source_url"])
                self.assertEqual(self.search[r["id"]][5], 1)
                self.assertIn("?id=" + quote(r["id"], safe=""), self.sitemap)
                if a["intake_status"] == "new_catalog_candidate":
                    self.assertEqual(r["batch"], "direct-table-evidence-20261228")
                    self.assertIsNone(r["image"])

    def test_held_source_rows_not_published(self):
        for h in self.audit["held_not_published"]:
            with self.subTest(name=h["scientific"]):
                self.assertIs(h["public_eligible"], False)
                self.assertIsNone(h["feeding_verdict"])
                self.assertTrue(h["references"])
                self.assertNotIn(h["catalog_candidate"], self.catalog)
                self.assertFalse(any(e["reported_name"] == h["scientific"] and
                                     self.sources[e["source_key"]]["url"] == h["source_url"]
                                     for e in self.batch["records"]))

if __name__ == "__main__":
    unittest.main()
