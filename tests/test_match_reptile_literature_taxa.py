import unittest
from scripts.match_reptile_literature_taxa import exact_matches, match


class ExactNameTests(unittest.TestCase):
    def setUp(self):
        self.key = "gbif:1"
        self.names = {"testudo graeca": self.key}
        self.taxa = {self.key: {"scientific_name": "Testudo graeca", "reptile_group": "Testudines",
                               "source_url": "https://www.gbif.org/species/1", "gbif_extinct_flag": "false"}}

    def row(self, title, abstract=""):
        return {"title": title, "abstract_text": abstract, "source_database": "MED",
                "source_record_id": "1", "source_url": "https://europepmc.org/article/MED/1"}

    def test_markup_and_name_boundary(self):
        self.assertEqual(exact_matches("Diet of &lt;i&gt;Testudo graeca&lt;/i&gt;", self.names), {self.key})
        self.assertEqual(exact_matches("Testudo graecana, Testudo, T. graeca", self.names), set())
        self.assertEqual(exact_matches("Testudo, graeca", self.names), set())

    def test_title_priority_without_verdict(self):
        result = match([self.row("Diet of Testudo graeca", "Testudo graeca is studied")], self.taxa, self.names)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["mention_scope"], "title_and_abstract")
        self.assertEqual(result[0]["review_priority"], "first_review_title_topic")
        self.assertEqual(result[0]["review_status"], "unverified_exact_name_mention")
        self.assertNotIn("feeding_verdict", result[0])

    def test_extinct_or_unknown_separated(self):
        for flag, expected in (("true", "archive_extinct_flag"), ("unknown", "verify_extinction_status")):
            self.taxa[self.key]["gbif_extinct_flag"] = flag
            result = match([self.row("Feeding in Testudo graeca")], self.taxa, self.names)
            self.assertEqual(result[0]["review_priority"], expected)

    def test_query_relevance_is_not_evidence(self):
        row = self.row("Unrelated study")
        row["matching_queries"] = ["Testudo graeca diet"]
        self.assertEqual(match([row], self.taxa, self.names), [])


class PublishedResearchQueueTests(unittest.TestCase):
    def test_partial_queue_integrity(self):
        self.check_queue("partial", ["Squamata"])

    def test_full_queue_integrity(self):
        self.check_queue("full", [])

    def check_queue(self, batch, missing):
        import csv
        import hashlib
        import json
        from pathlib import Path
        from collections import Counter
        from scripts.match_reptile_literature_taxa import FIELDS
        root = Path(__file__).resolve().parents[1]
        path = root / f"research/evidence-queue/reptile_exact_mentions_20261224_{batch}.csv"
        report = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), report["csv_sha256"])
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(tuple(reader.fieldnames), FIELDS)
            rows = list(reader)
        self.assertFalse(report["feeding_verdict_use"])
        self.assertEqual(report["missing_groups"], missing)
        self.assertEqual(set(report["taxonomy_groups"]), {"Crocodylia", "Sphenodontia", "Squamata", "Testudines"} - set(missing))
        self.assertEqual(len(rows), report["mention_pairs"])
        self.assertEqual(len({(r["mentioned_taxon_id"], r["source_database"], r["source_record_id"]) for r in rows}), len(rows))
        self.assertEqual(len({r["mentioned_taxon_id"] for r in rows}), report["distinct_matched_taxa"])
        self.assertEqual(len({(r["source_database"], r["source_record_id"]) for r in rows}), report["publication_records_with_match"])
        self.assertEqual(dict(Counter(r["gbif_extinct_flag"] for r in rows)), report["mention_flags"])
        self.assertEqual(dict(Counter(r["review_priority"] for r in rows)), report["priority_counts"])
        for row in rows:
            self.assertEqual(row["review_status"], "unverified_exact_name_mention")
            self.assertIn(row["reptile_group"], report["taxonomy_groups"])
            self.assertIn(row["gbif_extinct_flag"], ("true", "false", "unknown"))
            self.assertTrue(row["taxon_source_url"].startswith("https://www.gbif.org/species/"))
            self.assertTrue(row["publication_url"].startswith("https://europepmc.org/article/"))
            self.assertFalse(any(v.startswith(("=", "+", "-", "@", "\t", "\r")) for v in row.values()))
            if row["gbif_extinct_flag"] == "true":
                self.assertEqual(row["review_priority"], "archive_extinct_flag")
            if row["gbif_extinct_flag"] == "unknown":
                self.assertEqual(row["review_priority"], "verify_extinction_status")
