import sys
import io
import http.client
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from collect_reptile_taxonomy import collect, fetch

def species(key, name, **extra):
    return dict(key=key, canonicalName=name, rank="SPECIES", taxonomicStatus="ACCEPTED", classKey=358, **extra)

class IntakeTests(unittest.TestCase):
    def run_pages(self, pages):
        def get(path, params):
            if path == "species/match":
                group = params["name"]
                return dict(rank="CLASS", canonicalName=group, status="ACCEPTED", matchType="EXACT", usageKey={"Crocodylia": 357, "Squamata": 359, "Testudines": 358, "Sphenodontia": 360}[group])
            if params["higherTaxonKey"] != 358:
                return dict(results=[], endOfRecords=True)
            return pages[params["offset"]]
        return collect(get)
    def test_pagination_and_no_inference(self):
        result = self.run_pages({0: dict(results=[species(1,"Testudo graeca")],endOfRecords=False),1:dict(results=[species(2,"Python regius")],endOfRecords=True)})
        self.assertEqual(result["record_count"],2)
        self.assertTrue(all(r["feeding_verdict"] is None and not r["diet_categories"] for r in result["records"]))
    def test_interrupted_response_retried(self):
        calls, waits = [], []
        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                raise http.client.IncompleteRead(b"partial")
            return io.BytesIO(b'{"results":[]}')
        self.assertEqual(fetch("species/search", {}, opener, waits.append), {"results":[]})
        self.assertEqual(len(calls), 2)
        self.assertEqual(waits, [2])
    def test_duplicate_fails(self):
        with self.assertRaises(ValueError):
            self.run_pages({0:dict(results=[species(1,"Testudo graeca"),species(1,"Testudo graeca")],endOfRecords=True)})
    def test_empty_intermediate_fails(self):
        with self.assertRaises(ValueError):
            self.run_pages({0:dict(results=[],endOfRecords=False)})
    def test_out_of_scope_quarantined(self):
        wrong=species(2,"Homo sapiens")
        wrong["classKey"]=359
        result=self.run_pages({0:dict(results=[species(1,"Testudo graeca"),wrong],endOfRecords=True)})
        self.assertEqual(result["record_count"],1)
        self.assertEqual(len(result["rejected"]),1)

if __name__ == "__main__":
    unittest.main()
