import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "scripts/resolve_gbif_evidence_queue.py"
SPEC = importlib.util.spec_from_file_location("resolve_gbif_evidence_queue", PATH)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

def row(name):
    return {"row": 1, "reported_name": name, "method": "DO", "reported_parts": ["leaf"]}

def fake(name, **changes):
    match = {"usageKey": 123, "canonicalName": name, "rank": "SPECIES",
             "status": "ACCEPTED", "kingdom": "Plantae", "confidence": 100, "matchType": "EXACT"}
    match.update(changes)
    detail = {"key": 123, "canonicalName": name, "rank": "SPECIES",
              "taxonomicStatus": "ACCEPTED", "kingdom": "Plantae", "family": "Testaceae",
              "order": "Testales", "genus": name.split()[0]}
    return lambda path, params=None: match if path == "match" else detail

class ResolverTest(unittest.TestCase):
    def test_exact_is_only_a_proposal(self):
        result = mod.resolve(row("Pteris semipinnata"), fake("Pteris semipinnata"))
        self.assertEqual(result["status"], "exact_accepted_candidate")
        self.assertFalse(result["public_eligible"])

    def test_no_genus_inference(self):
        def no_request(*args):
            self.fail("genus-only report should not query for a species")
        self.assertEqual(mod.resolve(row("Ficus sp."), no_request)["status"], "held")

    def test_reject_ambiguous_fuzzy_synonym_and_confidence(self):
        for changes in ({"matchType": "FUZZY"}, {"status": "SYNONYM"},
                        {"confidence": 90}, {"alternatives": [{"rank": "SPECIES", "canonicalName": "Pteris semipinnata", "usageKey": 999}]}):
            self.assertEqual(mod.resolve(row("Pteris semipinnata"), fake("Pteris semipinnata", **changes))["status"], "held")

    def test_spelling_and_homonym_always_held(self):
        for reported, candidate in mod.REVIEW_CANDIDATES.items():
            self.assertEqual(mod.resolve(row(reported), fake(candidate))["status"], "held")

    def test_detail_mismatch_fails_closed(self):
        real = fake("Pteris semipinnata")
        def wrong(path, params=None):
            data = real(path, params)
            if path != "match":
                data["canonicalName"] = "Pteris dispar"
            return data
        self.assertEqual(mod.resolve(row("Pteris semipinnata"), wrong)["status"], "held")
