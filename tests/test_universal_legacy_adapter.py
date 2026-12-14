import json
import sys
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_universal_legacy_observations import convert

class AdapterTests(unittest.TestCase):
    def test_complete_accounting_and_schema(self):
        ledger = json.loads((ROOT / "data/ibera_direct_feeding_evidence_v56.json").read_text(encoding="utf-8"))
        schema = json.loads((ROOT / "data/universal_feeding_observation.schema.json").read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        result = convert(ledger)
        self.assertEqual(len(result["records"]) + len(result["blocked"]), len(ledger["observations"]))
        self.assertEqual(len(result["records"]), sum(bool(next(s for s in ledger["sources"] if s["source_id"] == o["source_id"]).get("url")) for o in ledger["observations"]))
        self.assertEqual(len(result["blocked"]), len(ledger["observations"]) - len(result["records"]))
        self.assertEqual(result, convert(ledger))
        self.assertEqual(len({r["record_id"] for r in result["records"]}), len(result["records"]))
        for record in result["records"]:
            validator.validate(record)
            self.assertIn(record["food"]["taxon"]["rank"], ("genus", "species"))
            self.assertEqual(record["review_status"], "candidate")
            self.assertIsNone(record["safety_verdict"])
        for blocked in result["blocked"]:
            self.assertEqual(blocked["reason"], "missing_source_url")

    def test_duplicate_observation_rejected(self):
        ledger = json.loads((ROOT / "data/ibera_direct_feeding_evidence_v56.json").read_text(encoding="utf-8"))
        ledger["observations"].append(ledger["observations"][0].copy())
        with self.assertRaisesRegex(ValueError, "Duplicate observation"):
            convert(ledger)

    def test_verdict_enabled_ledger_rejected(self):
        ledger = json.loads((ROOT / "data/ibera_direct_feeding_evidence_v56.json").read_text(encoding="utf-8"))
        ledger["feeding_verdict_use"] = True
        with self.assertRaisesRegex(ValueError, "observation-only"):
            convert(ledger)

    def test_duplicate_source_rejected(self):
        ledger = json.loads((ROOT / "data/ibera_direct_feeding_evidence_v56.json").read_text(encoding="utf-8"))
        ledger["sources"].append(ledger["sources"][0].copy())
        with self.assertRaisesRegex(ValueError, "Duplicate source IDs"):
            convert(ledger)

if __name__ == "__main__":
    unittest.main()
