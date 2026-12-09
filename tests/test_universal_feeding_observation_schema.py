import copy
import json
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "data/universal_feeding_observation.schema.json").read_text(encoding="utf-8"))

class UniversalFeedingSchemaTests(unittest.TestCase):
    def setUp(self):
        self.validator = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
        self.record = {"record_id":"synthetic-test","consumer":{"scientific_name":"Testudo graeca","rank":"species","identifier":None},"food":{"kind":"organism","label":"synthetic fixture","taxon":None,"part":None},"event":"offered_only","setting":"captive","source":{"source_id":"fixture","url":"https://example.org/fixture","locator":None,"license":None},"review_status":"candidate","safety_verdict":None}

    def test_schema_valid(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_consumer_taxa(self):
        for name in ("Testudo graeca", "Iguana iguana", "Python regius", "Homo sapiens", "Gallus gallus", "Mus musculus"):
            with self.subTest(name=name):
                record = copy.deepcopy(self.record)
                record["consumer"]["scientific_name"] = name
                self.validator.validate(record)

    def test_no_safety_inference(self):
        for verdict in ("safe", "toxic", True, 1):
            record = copy.deepcopy(self.record)
            record["safety_verdict"] = verdict
            self.assertFalse(self.validator.is_valid(record))

    def test_verified_requires_locator(self):
        self.record["review_status"] = "source_verified"
        self.assertFalse(self.validator.is_valid(self.record))
        self.record["source"]["locator"] = "synthetic page 1"
        self.validator.validate(self.record)

    def test_invalid_source_url(self):
        self.record["source"]["url"] = "not a URL"
        self.assertFalse(self.validator.is_valid(self.record))

if __name__ == "__main__":
    unittest.main()
