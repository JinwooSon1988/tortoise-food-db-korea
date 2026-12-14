import unittest
from scripts.audit_reptile_literature_metadata import audit

def row(identifier, source="MED"):
    return dict(source_database=source, source_record_id=identifier, doi="10.1234/example",
                pmcid="PMC123", matching_queries=["reptile diet"],
                review_status="unmatched_literature_lead", feeding_verdict=None)

class MetadataTests(unittest.TestCase):
    def test_cross_database_collision(self):
        result = audit([row("1"), row("2", "PMC")])
        self.assertEqual(result["records"], 2)
        self.assertEqual(result["cross_record_doi_collisions"], {"10.1234/example": 2})
        self.assertEqual(result["cross_record_pmcid_collisions"], {"PMC123": 2})
    def test_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            audit([row("1"), row("1")])
    def test_verdict_rejected(self):
        r = row("1")
        r["feeding_verdict"] = "safe"
        with self.assertRaises(ValueError):
            audit([r])
    def test_empty_rejected(self):
        with self.assertRaises(ValueError):
            audit([])
