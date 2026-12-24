import tempfile
import unittest
from pathlib import Path

from scripts.collect_reptile_taxonomy import GROUPS, collect, checkpointed_get, merge_reports


def mock_group(group, index):
    def get(path, params):
        if path == "species/match":
            assert params["name"] == group
            return {"canonicalName": group, "matchType": "EXACT", "status": "ACCEPTED", "rank": "ORDER", "usageKey": index + 100}
        return {"results": [{"canonicalName": "Genus " + ("alpha","beta","gamma","delta")[index],
                             "key": index + 10, "rank": "SPECIES", "taxonomicStatus": "ACCEPTED",
                             "orderKey": index + 100}], "endOfRecords": True}
    return collect(get, (group,))


class ResumeTests(unittest.TestCase):
    def test_resume_exact_page_only(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            calls = []
            def fail_second(path, params):
                calls.append(params["offset"])
                if params["offset"] == 250:
                    raise TimeoutError("upstream unavailable")
                return {"results": [{"key": 1}], "endOfRecords": False}
            get = checkpointed_get(directory, fail_second)
            self.assertFalse(get("species/search", {"offset": 0})["endOfRecords"])
            with self.assertRaises(TimeoutError):
                get("species/search", {"offset": 250})
            self.assertEqual(len(list(directory.glob("*.json"))), 1)
            calls.clear()
            def recover(path, params):
                calls.append(params["offset"])
                return {"results": [{"key": 2}], "endOfRecords": True}
            retry = checkpointed_get(directory, recover)
            self.assertEqual(retry("species/search", {"offset": 0})["results"], [{"key": 1}])
            self.assertEqual(retry("species/search", {"offset": 250})["results"], [{"key": 2}])
            self.assertEqual(calls, [250])

    def test_deadline_prevents_new_network_but_allows_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            get = checkpointed_get(directory, lambda *_: {"results": [], "endOfRecords": True})
            get("species/search", {"offset": 0})
            expired = checkpointed_get(directory, lambda *_: self.fail("network called"), deadline=1, now=lambda: 2)
            self.assertTrue(expired("species/search", {"offset": 0})["endOfRecords"])
            with self.assertRaises(TimeoutError):
                expired("species/search", {"offset": 250})

    def test_invalid_page_not_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            get = checkpointed_get(directory, lambda *_: {"results": [], "endOfRecords": False})
            with self.assertRaises(ValueError):
                get("species/search", {"offset": 0})
            self.assertFalse(list(directory.glob("*.json")))

    def test_merge_all_groups_and_enforce_no_verdict(self):
        reports = [mock_group(group, index) for index, group in enumerate(GROUPS)]
        result = merge_reports(reports)
        self.assertEqual(result["record_count"], 4)
        self.assertEqual(set(result["group_keys"]), set(GROUPS))
        self.assertTrue(all(row["feeding_verdict"] is None for row in result["records"]))
        reports[0]["records"][0]["feeding_verdict"] = "safe"
        with self.assertRaises(ValueError):
            merge_reports(reports)

    def test_incomplete_and_cross_group_collisions_rejected(self):
        reports = [mock_group(group, index) for index, group in enumerate(GROUPS)]
        with self.assertRaisesRegex(ValueError, "All four"):
            merge_reports(reports[:3])
        reports[-1]["records"][0]["scientific_name"] = reports[0]["records"][0]["scientific_name"]
        with self.assertRaisesRegex(ValueError, "Cross-group"):
            merge_reports(reports)
