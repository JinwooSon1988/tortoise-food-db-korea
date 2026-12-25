import copy
import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts.advance_reptile_review_worklist import advance

ROOT=Path(__file__).resolve().parents[1]/"research/evidence-queue"
PRIOR=ROOT/"reptile_remaining_publication_worklist_20261224.json"
BATCH=ROOT/"reptile_publication_review_20261225.json"
NEXT=ROOT/"reptile_remaining_publication_worklist_20261225.json"
SNAPSHOT=ROOT/"reptile_food_taxonomy_snapshot_20261224.json"
def read(p):return json.loads(p.read_text())

class PublicationBatchTest(unittest.TestCase):
    def setUp(self):
        self.batch=read(BATCH)
        self.prior=read(PRIOR)

    def test_reproduce_worklist_and_partition(self):
        result=advance(PRIOR,BATCH)
        self.assertEqual(result,read(NEXT))
        self.assertEqual((89,496,346),(result["reviewed_pair_count"],result["pending_pair_count"],result["pending_publication_count"]))
        self.assertEqual(result["total_pairs"],585)

    def test_coverage_and_levels(self):
        self.assertEqual(len(self.batch["reviews"]),29)
        self.assertEqual(sum(len(r["matched_taxa"]) for r in self.batch["reviews"]),37)
        self.assertEqual(Counter(r["review_level"] for r in self.batch["reviews"]),
            {"abstract":14,"fulltext":14,"published_fulltext":1})
        self.assertEqual(len(self.batch["observations"]),41)
        self.assertEqual(len({o["source_record_id"] for o in self.batch["observations"]}),13)

    def test_no_duplicate_prior_pairs_or_observations(self):
        a=read(ROOT/"reptile_priority_source_review_20261224.json")
        b=read(ROOT/"terrestrial_tortoise_source_review_20261224.json")
        key=lambda r,t:(r["source_database"],r["source_record_id"],t)
        prior={key(r,r["taxon_id"]) for r in a["reviews"]}|{key(r,t["taxon_id"]) for r in b["reviews"] for t in r["matched_taxa"]}
        current={key(r,t["taxon_id"]) for r in self.batch["reviews"] for t in r["matched_taxa"]}
        self.assertFalse(prior&current)
        ids=[o["observation_id"] for x in (a,b,self.batch) for o in x["observations"]]
        self.assertEqual(len(ids),97)
        self.assertEqual(len(ids),len(set(ids)))

    def test_reverse_predation_and_comparators(self):
        self.assertTrue(all(t["role"]=="prey_dna_signal_not_consumer" for r in self.batch["reviews"] if r["source_record_id"]=="PPR1196264" for t in r["matched_taxa"]))
        fish=[o for o in self.batch["observations"] if o["source_record_id"]=="33674397"]
        self.assertEqual({o["consumers"][0]["name"] for o in fish},{"Nerodia clarkii","Nerodia fasciata"})
        self.assertNotIn("Nerodia taxispilota",{o["consumers"][0]["name"] for o in self.batch["observations"]})
        self.assertFalse(any(o["source_record_id"]=="36277837" for o in self.batch["observations"]))

    def test_dna_group_and_composite_kept_distinct(self):
        e=[o for o in self.batch["observations"] if o["source_record_id"]=="40809832"]
        self.assertEqual(len(e),12)
        self.assertTrue(all(o["observation_type"]=="dna_detection_only" for o in e))
        self.assertIn("family",{o["food_rank_as_reported"] for o in e})
        self.assertFalse(any("gastropod" in o["food_name_as_reported"].lower() for o in e))
        p=[o for o in self.batch["observations"] if o["source_record_id"]=="42510587"]
        self.assertTrue(all(o["food_rank_as_reported"]=="common_or_composite" for o in p))
        self.assertEqual(p[0]["observation_type"],"conditional_adverse_ingestion")

    def test_safety_gate_and_corrupt_pair(self):
        for mutation in ("verdict","consumer","duplicate","hash"):
            b=copy.deepcopy(self.batch)
            if mutation=="verdict":b["observations"][0]["feeding_verdict"]="safe"
            elif mutation=="consumer":b["observations"][0]["consumers"][0]["name"]="invented"
            elif mutation=="duplicate":b["reviews"].append(b["reviews"][0])
            else:b["source_worklist_sha256"]="0"*64
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/BATCH.name;p.write_text(json.dumps(b))
                with self.assertRaises(ValueError):advance(PRIOR,p)

    def test_new_batch_resolver_contract(self):
        from scripts.resolve_reptile_food_taxonomy import build
        def no_match(*args):
            return {}
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/"crosswalk.json"
            paths=[ROOT/"reptile_priority_source_review_20261224.json",ROOT/"terrestrial_tortoise_source_review_20261224.json",BATCH]
            result=build(paths,output,fetch=no_match)
            self.assertEqual(result["observation_count"],97)
            family=[r for r in result["rows"] if r["source_rank"]=="family"]
            self.assertEqual(len(family),1)
            self.assertEqual(family[0]["status"],"higher_rank_not_resolved")
            self.assertIsNone(family[0]["accepted_gbif_key"])
            with self.assertRaises(ValueError):build(paths+[BATCH],Path(d)/"duplicate.json",fetch=no_match)

    def test_persisted_taxonomy_snapshot(self):
        data=read(SNAPSHOT)
        self.assertEqual(data["raw_artifact"]["artifact_id"],17751363864)
        self.assertEqual(data["taxonomy_disposition_counts"],{"dual_source_agreement":28,"manual_review_required":10,"not_applicable":16})
        self.assertEqual(len(data["rows"]),54)
        seen=set()
        expected={}
        for name,digest in data["inputs"].items():
            path=ROOT/name
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),digest)
            for o in read(path)["observations"]:
                expected[(name,o["observation_id"])]=(o["food_name_as_reported"],o["food_rank_as_reported"])
        for r in data["rows"]:
            self.assertIs(r["public_eligible"],False)
            self.assertIsNone(r["feeding_verdict"])
            self.assertNotIn("raw",r)
            for o in r["observations"]:
                key=(o["batch"],o["observation_id"])
                self.assertNotIn(key,seen)
                seen.add(key)
                self.assertEqual(expected[key],(r["source_name"],r["source_rank"]))
            if r["taxonomy_disposition"]=="dual_source_agreement":
                self.assertEqual(r["accepted_name"],r["col_xr"]["accepted_name"])
                self.assertTrue(r["accepted_gbif_key"])
                self.assertTrue(r["col_xr"]["accepted_col_xr_key"])
        self.assertEqual(seen,set(expected))
        self.assertEqual(len(seen),56)

if __name__=="__main__":unittest.main()
