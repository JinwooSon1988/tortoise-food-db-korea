import csv
import hashlib
import json
import unittest
from pathlib import Path
from scripts.resolve_reptile_food_taxonomy import resolve_name, check_col_xr

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "research/evidence-queue/reptile_exact_mentions_20261224_full.csv"
BATCH = ROOT / "research/evidence-queue/terrestrial_tortoise_source_review_20261224.json"
GENERA = set("Testudo Gopherus Chelonoidis Centrochelys Stigmochelys Geochelone Aldabrachelys Astrochelys Malacochersus Kinixys Pyxis Homopus Psammobates Chersina Indotestudo Manouria Chersobius Agrionemys".split())


class ResolverTests(unittest.TestCase):
    def mock(self, status="ACCEPTED", rank="SPECIES", match_type="EXACT", ambiguous=False):
        calls = []
        def fetch(path, params):
            calls.append(path)
            if path == "species/match":
                return {"matchType": match_type, "confidence": 100, "rank": rank, "kingdom": "Animalia",
                        "usageKey": 1, "acceptedUsageKey": 1 if status == "ACCEPTED" else 2,
                        "alternatives": [{"matchType": "EXACT", "confidence": 100, "rank": rank, "kingdom": "Animalia", "usageKey": 99}] if ambiguous else []}
            if path == "species/1":
                return {"key": 1, "canonicalName": "Bufo crucifer" if rank == "SPECIES" else "Bufo",
                        "rank": rank, "kingdom": "Animalia", "taxonomicStatus": status, "acceptedKey": 2}
            if path == "species/2":
                return {"key": 2, "canonicalName": "Rhinella crucifer", "rank": "SPECIES", "kingdom": "Animalia", "taxonomicStatus": "ACCEPTED"}
            raise AssertionError(path)
        return fetch, calls

    def test_synonym_provenance(self):
        fetch, calls = self.mock(status="SYNONYM")
        r = resolve_name("Bufo crucifer", "species", fetch)
        self.assertEqual(r["status"], "exact_synonym")
        self.assertEqual(r["accepted_name"], "Rhinella crucifer")
        self.assertEqual(r["matched_gbif_key"], 1)
        self.assertEqual(r["accepted_gbif_key"], 2)
        self.assertEqual(calls, ["species/match","species/1","species/2"])
        self.assertIsNone(r["feeding_verdict"])
        self.assertFalse(r["public_eligible"])

    def test_exact_and_rank(self):
        fetch, _ = self.mock()
        self.assertEqual(resolve_name("Bufo crucifer", "species", fetch)["status"], "exact_accepted")
        fetch, _ = self.mock(rank="GENUS")
        r = resolve_name("Bufo sp.", "genus", fetch)
        self.assertEqual(r["status"], "exact_accepted")
        self.assertEqual(r["accepted_name"], "Bufo")
        self.assertEqual(r["source_rank"], "genus")
        self.assertEqual(resolve_name("Bufo crucifer", "species", fetch)["status"], "unresolved")

    def test_fuzzy_and_ambiguity(self):
        for kwargs in ({"match_type":"FUZZY"}, {"ambiguous":True}):
            fetch, _ = self.mock(**kwargs)
            r = resolve_name("Bufo crucifer","species",fetch)
            self.assertEqual(r["status"],"unresolved")
            self.assertIsNone(r["accepted_gbif_key"])

    def test_common_name_not_inferred(self):
        def forbidden(*args):
            self.fail("Common name sent to matching service")
        self.assertEqual(resolve_name("banana leaves", "common_or_composite", forbidden)["status"], "non_taxonomic_or_common_name")

    def test_col_xr_agreement_and_difference(self):
        row = {"source_rank": "species", "query": "Bufo crucifer", "accepted_name": "Rhinella crucifer"}
        def fetch(path, params):
            self.assertEqual(path, "v2/species/match")
            return {"usage":{"canonicalName":"Bufo crucifer","rank":"SPECIES","status":"SYNONYM","key":"old"},
                    "acceptedUsage":{"canonicalName":"Rhinella crucifer","rank":"SPECIES","status":"ACCEPTED","key":"new"},
                    "synonym": True, "diagnostics":{"matchType":"EXACT","confidence":100},
                    "classification":[{"rank":"KINGDOM","name":"Animalia"},{"rank":"SPECIES","name":"Rhinella crucifer","key":"new"}]}
        self.assertEqual(check_col_xr(row, fetch)["status"], "agrees_with_backbone")
        def equivalent(path, params):
            raw = fetch(path, params)
            raw["acceptedUsage"].pop("status")
            raw["diagnostics"]["alternatives"] = [{"diagnostics":{"matchType":"EXACT","confidence":100},
                "usage":{"rank":"SPECIES","status":"SYNONYM","key":"alt"},
                "acceptedUsage":{"key":"new"}}]
            return raw
        self.assertEqual(check_col_xr(row, equivalent)["status"], "agrees_with_backbone")
        def competing(path, params):
            raw = equivalent(path, params)
            raw["diagnostics"]["alternatives"][0]["acceptedUsage"]["key"] = "different"
            return raw
        self.assertEqual(check_col_xr(row, competing)["status"], "needs_manual_review")
        row["accepted_name"] = "Other name"
        self.assertEqual(check_col_xr(row, fetch)["status"], "different_or_unresolved_backbone")

    def test_api_failure_distinct_from_no_match(self):
        def fail(*args):
            raise TimeoutError()
        self.assertEqual(resolve_name("Bufo crucifer", "species", fail)["status"], "request_error")


class TerrestrialBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = json.loads(BATCH.read_text(encoding="utf-8"))
        with QUEUE.open(newline="", encoding="utf-8") as f:
            cls.queue = list(csv.DictReader(f))

    def test_review_coverage_unique_source_and_pair(self):
        b = self.b
        self.assertEqual(hashlib.sha256(QUEUE.read_bytes()).hexdigest(), b["source_queue_sha256"])
        expected = {(r["source_database"],r["source_record_id"],r["mentioned_taxon_id"]) for r in self.queue if r["mentioned_scientific_name"].split()[0] in GENERA}
        actual = {(r["source_database"],r["source_record_id"],t["taxon_id"]) for r in b["reviews"] for t in r["matched_taxa"]}
        self.assertEqual(expected, actual)
        self.assertEqual(len(actual), b["selected_pair_count"])
        self.assertEqual(len(b["reviews"]), len({(r["source_database"],r["source_record_id"]) for r in b["reviews"]}))
        self.assertEqual(len(b["reviews"]), b["unique_publication_count"])
        self.assertEqual(len(b["observations"]), b["observation_count"])

    def test_no_reversed_role_or_unjustified_scope(self):
        b = self.b
        sources = {(r["source_database"],r["source_record_id"]):r for r in b["reviews"]}
        self.assertFalse(b["public_eligible"])
        self.assertFalse(b["feeding_verdict_use"])
        self.assertEqual(sources[("MED","36284169")]["disposition"],"reversed_predator_prey")
        for o in b["observations"]:
            r = sources[(o["source_database"],o["source_record_id"])]
            self.assertEqual(o["source_url"],r["source_url"])
            self.assertEqual(o["doi"],r["doi"])
            self.assertTrue(set(x["taxon_id"] for x in o["consumers"]) <= set(x["taxon_id"] for x in r["matched_taxa"]))
            self.assertFalse(o["public_eligible"])
            self.assertIsNone(o["feeding_verdict"])
            self.assertIsNone(o["food_taxon_id"])
            self.assertNotEqual(o["source_record_id"],"36284169")
            if o["observation_type"] == "shared_documented_provision":
                self.assertIn(len(o["consumers"]), (2,7))
                self.assertEqual(o["food_rank_as_reported"],"common_or_composite")
        self.assertEqual(len({o["observation_id"] for o in b["observations"]}),len(b["observations"]))

    def test_preference_not_toxicity_and_feces_not_prey(self):
        o = self.b["observations"]
        self.assertEqual({r["food_name_as_reported"] for r in o if r["observation_type"]=="reported_nonpreferred_plant"}, {"Fimbristylis cymosa","Polypremum procumbens"})
        scat = [r for r in o if r["observation_type"]=="coprophagy_behavior"]
        self.assertEqual(len(scat),1)
        self.assertEqual(scat[0]["food_rank_as_reported"],"common_or_composite")
        self.assertIn("not prey",scat[0]["limitation"])


class RemainingWorklistTests(unittest.TestCase):
    def test_exact_partition_and_publication_dedup(self):
        from collections import Counter
        path = ROOT / "research/evidence-queue/reptile_remaining_publication_worklist_20261224.json"
        b = json.loads(path.read_text(encoding="utf-8"))
        with QUEUE.open(newline="",encoding="utf-8") as f:
            all_pairs = {(r["source_database"],r["source_record_id"],r["mentioned_taxon_id"]) for r in csv.DictReader(f)}
        first=ROOT/"research/evidence-queue/reptile_priority_source_review_20261224.json"
        a=json.loads(first.read_text())
        d=json.loads(BATCH.read_text())
        reviewed={(r["source_database"],r["source_record_id"],r["taxon_id"]) for r in a["reviews"]}
        reviewed|={(r["source_database"],r["source_record_id"],t["taxon_id"]) for r in d["reviews"] for t in r["matched_taxa"]}
        self.assertEqual(b["review_batch_sha256"],{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (first,BATCH)})
        self.assertEqual(b["source_queue_sha256"],hashlib.sha256(QUEUE.read_bytes()).hexdigest())
        work=b["work_items"]
        pending=[(r["source_database"],r["source_record_id"],p["taxon_id"]) for r in work for p in r["pending_pairs"]]
        self.assertEqual(len(pending),len(set(pending)))
        self.assertEqual(set(pending),all_pairs-reviewed)
        self.assertEqual(len(work),len({(r["source_database"],r["source_record_id"]) for r in work}))
        self.assertEqual(len(work),b["pending_publication_count"])
        self.assertEqual(len(pending),b["pending_pair_count"])
        self.assertEqual(len(reviewed),b["reviewed_pair_count"])
        self.assertEqual(dict(Counter(r["access_bucket"] for r in work)),b["bucket_counts"])
        self.assertEqual(sum(r["reviewed_source_other_pair"] for r in work),b["previously_reviewed_source_count"])
        self.assertEqual(sum(bool(r["pmcid"]) for r in work),b["pmcid_locator_count"])
        self.assertFalse(b["feeding_verdict_use"])
        self.assertTrue(all(r["public_eligible"] is False and r["feeding_verdict"] is None for r in work))
