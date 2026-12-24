import csv
import hashlib
import json
import re
import unittest
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT / "research/evidence-queue/reptile_priority_source_review_20261224.json"
REVIEW_LEVELS = {"abstract", "fulltext", "published_fulltext"}
OBSERVATION_TYPES = {"pathological_ingestion", "documented_provision", "controlled_ingestion",
    "conditional_adverse_ingestion", "assisted_ingestion", "gut_content", "observed_ingestion",
    "gut_or_faecal_remains", "dna_detection_only"}


class PriorityReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch = json.loads(BATCH.read_text(encoding="utf-8"))
        cls.reviews = cls.batch["reviews"]
        cls.obs = cls.batch["observations"]

    def test_scope_and_complete_priority_queue(self):
        b = self.batch
        self.assertEqual(b["scope"], "research_only_source_review")
        self.assertIs(b["feeding_verdict_use"], False)
        self.assertIs(b["public_eligible"], False)
        queue = ROOT / b["source_queue"]
        self.assertEqual(hashlib.sha256(queue.read_bytes()).hexdigest(), b["source_queue_sha256"])
        with queue.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        expected = {(r["mentioned_taxon_id"], r["source_database"], r["source_record_id"]): r
                    for r in rows if r["review_priority"] == "first_review_title_topic"}
        actual = {(r["taxon_id"], r["source_database"], r["source_record_id"]): r for r in self.reviews}
        self.assertEqual(len(actual), len(self.reviews))
        self.assertEqual(set(actual), set(expected))
        self.assertEqual(len(actual), 24)
        for key, review in actual.items():
            self.assertEqual(review["taxon_name"], expected[key]["mentioned_scientific_name"])
            self.assertEqual(review["discovery_url"], expected[key]["publication_url"])
            self.assertEqual(review["discovery_doi"], expected[key]["doi"] or None)
            self.assertIn(review["review_level"], REVIEW_LEVELS)
            self.assertIs(review["feeding_verdict"], None)
            self.assertIs(review["public_eligible"], False)

    def test_review_and_observation_counts(self):
        b = self.batch
        self.assertEqual(b["review_count"], len(self.reviews))
        self.assertEqual(b["review_level_counts"], dict(Counter(r["review_level"] for r in self.reviews)))
        self.assertEqual(b["disposition_counts"], dict(Counter(r["disposition"] for r in self.reviews)))
        self.assertEqual(b["observation_count"], len(self.obs))
        self.assertEqual(b["observation_source_count"], len({(o["source_database"], o["source_record_id"]) for o in self.obs}))
        self.assertEqual(b["observation_type_counts"], dict(Counter(o["observation_type"] for o in self.obs)))
        self.assertEqual(b["observation_rank_counts"], dict(Counter(o["food_rank_as_reported"] for o in self.obs)))
        self.assertEqual(len({o["observation_id"] for o in self.obs}), len(self.obs))
        self.assertEqual(len({(o["consumer_taxon_id"], o["source_record_id"], o["food_name_as_reported"], o["observation_type"], o["context"]) for o in self.obs}), len(self.obs))

    def test_fulltext_lineage_and_no_promotion(self):
        reviews = {(r["taxon_id"], r["source_database"], r["source_record_id"]): r for r in self.reviews}
        for o in self.obs:
            r = reviews[(o["consumer_taxon_id"], o["source_database"], o["source_record_id"])]
            self.assertIn(r["review_level"], {"fulltext", "published_fulltext"})
            self.assertEqual(o["source_url"], r["reviewed_url"])
            self.assertEqual(o["reviewed_doi"], r["reviewed_doi"])
            self.assertEqual(o["consumer_name"], r["taxon_name"])
            self.assertEqual(urlparse(o["source_url"]).scheme, "https")
            self.assertTrue(o["source_locator"].strip())
            self.assertTrue(o["context"].strip())
            self.assertTrue(o["limitation"].strip())
            self.assertIn(o["observation_type"], OBSERVATION_TYPES)
            self.assertIn(o["food_rank_as_reported"], {"species", "genus", "non_taxonomic"})
            self.assertEqual(o["food_taxonomy_status"], "unresolved_source_name")
            self.assertIsNone(o["food_taxon_id"])
            self.assertIsNone(o["feeding_verdict"])
            self.assertIs(o["public_eligible"], False)
            if o["food_rank_as_reported"] == "species":
                self.assertRegex(o["food_name_as_reported"], r"^[A-Z][a-z]+ [a-z][a-z-]+$")

    def test_contaminated_hydrilla_not_intrinsic_toxicity(self):
        hydrilla = [o for o in self.obs if o["food_name_as_reported"] == "Hydrilla verticillata"]
        self.assertEqual({o["observation_type"] for o in hydrilla}, {"controlled_ingestion", "conditional_adverse_ingestion"})
        self.assertEqual(len(hydrilla), 2)
        adverse = next(o for o in hydrilla if o["observation_type"] == "conditional_adverse_ingestion")
        self.assertIn("cyanobacterial colonization", adverse["limitation"])
        self.assertIn("not evidence of intrinsic toxicity", adverse["limitation"])

    def test_published_successor_not_preprint_duplication(self):
        source = next(r for r in self.reviews if r["source_record_id"] == "PPR1196264")
        self.assertEqual(source["publication_version"], "published_successor")
        self.assertNotEqual(source["reviewed_doi"], source["discovery_doi"])
        self.assertEqual(source["reviewed_doi"], "10.1002/wlb3.01412")
        signals = [o for o in self.obs if o["source_record_id"] == "PPR1196264"]
        self.assertEqual(Counter(o["observation_type"] for o in signals), {"gut_or_faecal_remains": 3, "dna_detection_only": 5})
        self.assertNotIn("Coronella austriaca", {o["food_name_as_reported"] for o in signals})

    def test_mock_reference_and_provision_not_confirmed_consumption(self):
        emys = [o for o in self.obs if o["source_record_id"] == "33047508"]
        self.assertEqual({o["food_name_as_reported"] for o in emys},
                         {"Esox lucius", "Oncorhynchus mykiss", "Mus musculus",
                          "Chironomus salinarius", "Gammarus pulex"})
        rehab = [o for o in self.obs if o["source_record_id"] == "31940380"]
        self.assertEqual(len(rehab), 7)
        self.assertEqual({o["observation_type"] for o in rehab}, {"documented_provision"})
        self.assertEqual({o["food_name_as_reported"] for o in self.obs if o["source_record_id"] == "26230087"}, {"Acheta domesticus"})
        self.assertEqual({o["observation_type"] for o in self.obs if o["source_record_id"] == "26230087"}, {"assisted_ingestion"})


if __name__ == "__main__":
    unittest.main()
