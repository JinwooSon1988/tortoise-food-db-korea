import json
import tempfile
import unittest
from pathlib import Path

from scripts.collect_reptile_literature_epmc import load_queries, run, query_checkpoint
from scripts.collect_tortoise_literature_epmc import request_json_with_retry


def article(ident="1", title="Study", source="MED"):
    return {"source": source, "id": ident, "title": title, "doi": "10.1234/example",
            "pmcid": "PMC123", "abstractText": "Research candidate"}


class ReptileDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.checkpoints = self.root / "checkpoints"

    def collect(self, fetcher, suffix="1", queries=("A", "B", "C"), **kwargs):
        return run(queries, self.root / f"leads{suffix}.jsonl", self.root / f"report{suffix}.json",
                   self.checkpoints, fetcher=fetcher, **kwargs)

    def test_real_matrix_has_60_unique_queries(self):
        queries = load_queries(Path("data/reptile_literature_query_matrix_v1.json"))
        self.assertEqual(len(set(queries)), 60)

    def test_failed_query_keeps_success_and_retry_only_missing(self):
        def first(query, *_):
            if query == "B":
                raise TimeoutError("temporary")
            return [] if query == "C" else [article()]
        report, ok = self.collect(first)
        self.assertFalse(ok)
        self.assertEqual(report["completed_queries"], 2)
        self.assertEqual(report["failed_queries"], 1)
        self.assertEqual(report["zero_hit_queries"], 1)
        self.assertEqual(report["status"], "incomplete_research_batch")
        self.assertEqual(len(list(self.checkpoints.glob("*.json"))), 2)
        partial = json.loads((self.root / "leads1.jsonl").read_text())
        self.assertIsNone(partial["feeding_verdict"])
        calls = []
        def second(query, *_):
            calls.append(query)
            return [article()]
        report, ok = self.collect(second, "2")
        self.assertTrue(ok)
        self.assertEqual(calls, ["B"])
        row = json.loads((self.root / "leads2.jsonl").read_text())
        self.assertEqual(row["matching_queries"], ["A", "B"])
        self.assertFalse(report["feeding_verdict_use"])

    def test_settings_change_does_not_reuse_stale_checkpoint(self):
        calls = []
        def fetcher(*args):
            calls.append(args)
            return []
        query_checkpoint(self.checkpoints, "A", 100, 2, fetcher)
        query_checkpoint(self.checkpoints, "A", 100, 3, fetcher)
        self.assertEqual(len(calls), 2)

    def test_conflicting_identity_retains_raw_but_not_normalized_file(self):
        report, ok = self.collect(lambda q, *_: [article(title=q)], queries=("A", "B"))
        self.assertFalse(ok)
        self.assertIn("normalization_error", report)
        self.assertFalse((self.root / "leads1.jsonl").exists())
        self.assertEqual(len(list(self.checkpoints.glob("*.json"))), 2)

    def test_zero_hits_are_not_fabricated(self):
        report, ok = self.collect(lambda *_: [])
        self.assertFalse(ok)
        self.assertEqual(report["zero_hit_queries"], 3)
        self.assertNotIn("unique_source_records", report)
        self.assertFalse((self.root / "leads1.jsonl").exists())

    def test_cross_database_duplicates_reported_without_auto_merge(self):
        report, ok = self.collect(lambda q, *_: [article(source=q)], queries=("MED", "PMC"))
        self.assertTrue(ok)
        self.assertEqual(report["unique_source_records"], 2)
        self.assertEqual(report["metadata_audit"]["cross_record_doi_collisions"], {"10.1234/example": 2})

    def test_cap_and_unusable_record_reported(self):
        report, ok = self.collect(lambda *_: [article(), {"id": "missing-title"}], queries=("A",), page_size=1, max_pages=2)
        self.assertTrue(ok)
        self.assertEqual(report["possibly_page_capped_queries"], 1)
        self.assertEqual(report["unusable_hits"], 1)
        self.assertEqual(report["unique_source_records"], 1)

    def test_bounded_retry_budget(self):
        calls, waits = [], []
        def opener(req, timeout):
            calls.append(timeout)
            raise TimeoutError("busy")
        with self.assertRaises(TimeoutError):
            request_json_with_retry(None, opener=opener, sleeper=waits.append, attempts=3, timeout=20)
        self.assertEqual(calls, [20, 20, 20])
        self.assertEqual(waits, [0.5, 1.0])
