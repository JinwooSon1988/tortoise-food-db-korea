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

class Dec27BatchTest(unittest.TestCase):
    def setUp(self):
        self.batch_path=ROOT/"reptile_publication_review_20261227.json"
        self.batch=read(self.batch_path)
        self.work=read(NEXT)

    def test_complete_topic_priority_partition(self):
        result=advance(NEXT,self.batch_path)
        self.assertEqual(result,read(ROOT/"reptile_remaining_publication_worklist_20261227.json"))
        self.assertEqual((200,385,277),(result["reviewed_pair_count"],result["pending_pair_count"],result["pending_publication_count"]))
        self.assertEqual(result["reviewed_pair_count"]+result["pending_pair_count"],585)
        source=lambda r:(r["source_database"],r["source_record_id"])
        expected={source(r) for r in self.work["work_items"] if r["access_bucket"].startswith("topic_")}
        self.assertEqual({source(r) for r in self.batch["reviews"]},expected)
        self.assertEqual(len(expected),69)
        self.assertEqual(self.batch["selected_pair_count"],111)
        self.assertEqual(Counter(r["review_level"] for r in self.batch["reviews"]),{"abstract":63,"fulltext":5,"published_fulltext":1})
        self.assertEqual(len(self.batch["observations"]),53)

    def test_role_and_version_boundaries(self):
        obs=self.batch["observations"]
        self.assertFalse(any(o["source_record_id"]=="PPR1039929" for o in obs))
        anole=[o for o in obs if o["source_record_id"]=="IND605752255"]
        self.assertEqual({c["name"] for o in anole for c in o["consumers"]},{"Anolis sagrei"})
        self.assertTrue(all(o["observation_type"]=="wild_stomach_contents" for o in anole))
        self.assertEqual(len(anole),31)
        gecko=[o for o in obs if o["source_record_id"]=="PPR1057781"]
        self.assertEqual({o["doi"] for o in gecko},{"10.7717/peerj.21014"})
        self.assertEqual({o["food_name_as_reported"] for o in gecko},{"Acheta domesticus","cockroaches"})
        self.assertFalse(any(o["source_record_id"] in {"40230175","41673091","PPR619702"} for o in obs))

    def test_plant_evidence_and_exclusions(self):
        obs=self.batch["observations"]
        turtle=[o for o in obs if o["source_record_id"]=="22458235"]
        self.assertEqual({o["food_name_as_reported"]:o["observation_type"] for o in turtle},
            {"Annona sp.":"wild_fecal_remains","Chrysobalanus sp.":"wild_fecal_remains","Nymphaea sp.":"local_report_only"})
        self.assertTrue(all(o["food_rank_as_reported"]=="genus" for o in turtle))
        agama=[o for o in obs if o["source_record_id"]=="42420376"]
        self.assertEqual(len(agama),15)
        self.assertTrue(all(o["observation_type"]=="dna_detection_only" for o in agama))
        self.assertFalse(any(o["food_name_as_reported"] in {"Pycnoscelus surinamensis","Agama picticauda","Nematoda"} for o in agama))
        self.assertEqual({o["food_name_as_reported"] for o in agama if o["food_kingdom_as_reported"]=="Plantae"},
            {"Unidentified Solanaceae","Unidentified Fabaceae","Desmondium scorpiurus","Ficus sp.","Rubus sp.","Musa sp.","Schinus terebinthifolius"})

    def test_new_resolver_kingdom_gate_and_safe_counts(self):
        from scripts.resolve_reptile_food_taxonomy import build
        paths=[ROOT/"reptile_priority_source_review_20261224.json",ROOT/"terrestrial_tortoise_source_review_20261224.json",BATCH,self.batch_path]
        calls=[]
        def empty(path,params):
            calls.append((path,params))
            return {}
        with tempfile.TemporaryDirectory() as d:
            r=build(paths,Path(d)/"crosswalk.json",fetch=empty)
            self.assertEqual(r["observation_count"],150)
            self.assertFalse(r["public_eligible"])
            for name in ("Annona","Chrysobalanus","Nymphaea","Desmondium scorpiurus","Ficus","Rubus","Musa","Schinus terebinthifolius"):
                self.assertTrue(any(p and p.get("kingdom")=="Plantae" and name in (p.get("name"),p.get("scientificName")) for _,p in calls),name)
            b=copy.deepcopy(self.batch)
            o=next(o for o in b["observations"] if o["food_name_as_reported"]=="Annona sp.")
            o["food_kingdom_as_reported"]="Animalia"
            bad=Path(d)/"bad.json";bad.write_text(json.dumps(b))
            with self.assertRaises(ValueError):build(paths[:-1]+[bad],Path(d)/"bad-out.json",fetch=empty)

    def test_new_archived_snapshot(self):
        snapshot=read(ROOT/"reptile_food_taxonomy_snapshot_20261225.json")
        self.assertEqual(snapshot["raw_artifact"]["artifact_id"],17846466008)
        self.assertEqual(snapshot["raw_artifact"]["sha256"],"e96a0bd5b8200f55c1337997a6f9cafcf3c38f5bd8092e649834048bba82641e")
        self.assertEqual(snapshot["taxonomy_disposition_counts"],{"dual_source_agreement":42,"manual_review_required":15,"not_applicable":34})
        self.assertEqual(snapshot["observation_count"],97)
        self.assertEqual(len(snapshot["rows"]),91)
        expected={}
        for name,sha in snapshot["inputs"].items():
            path=ROOT/name
            self.assertEqual(sha,hashlib.sha256(path.read_bytes()).hexdigest())
            for o in read(path)["observations"]:
                expected[(name,o["observation_id"])]=(o["food_name_as_reported"],o["food_rank_as_reported"])
        seen=set()
        for row in snapshot["rows"]:
            self.assertFalse(row["public_eligible"])
            self.assertIsNone(row["feeding_verdict"])
            self.assertNotIn("raw",row)
            for o in row["observations"]:
                k=(o["batch"],o["observation_id"])
                self.assertNotIn(k,seen);seen.add(k)
                self.assertEqual(expected[k],(row["source_name"],row["source_rank"]))
        self.assertEqual(seen,set(expected))


class Dec27Batch2Test(unittest.TestCase):
    def setUp(self):
        self.prior=ROOT/"reptile_remaining_publication_worklist_20261227.json"
        self.path=ROOT/"reptile_publication_review_20261227_batch2.json"
        self.batch=read(self.path)

    def test_exact_partition_and_research_safety(self):
        result=advance(self.prior,self.path)
        self.assertEqual(result,read(ROOT/"reptile_remaining_publication_worklist_20261227_batch2.json"))
        self.assertEqual((result["reviewed_pair_count"],result["pending_pair_count"],result["pending_publication_count"]),(210,375,267))
        self.assertEqual(result["reviewed_pair_count"]+result["pending_pair_count"],585)
        self.assertEqual(self.batch["unique_publication_count"],10)
        self.assertEqual(self.batch["observation_count"],72)
        self.assertEqual(Counter(r["review_level"] for r in self.batch["reviews"]),{"fulltext":10})
        self.assertEqual(len(self.batch["followup_source_record_ids"]),4)
        for o in self.batch["observations"]:
            self.assertFalse(o["public_eligible"])
            self.assertIsNone(o["feeding_verdict"])
            self.assertIsNone(o["food_taxon_id"])

    def test_source_rank_method_and_original_boundaries(self):
        obs=self.batch["observations"]
        self.assertEqual(sum(o.get("food_kingdom_as_reported")=="Plantae" for o in obs),25)
        iran=[o for o in obs if o["source_record_id"]=="36744080"]
        self.assertEqual(len(iran),30)
        self.assertTrue(all(o["observation_type"]=="wild_fecal_remains" for o in iran))
        self.assertEqual(next(o["source_metrics"] for o in iran if o["food_name_as_reported"]=="Poaceae"),{"frequency_of_occurrence_percent":56.4,"seed_count":315})
        self.assertEqual(next(o["food_rank_as_reported"] for o in iran if o["food_name_as_reported"]=="Poaceae"),"family")
        desert=[o for o in obs if o["source_record_id"]=="41788176" and o.get("food_kingdom_as_reported")=="Plantae"]
        self.assertEqual({o["food_name_as_reported"] for o in desert},{"Dactyloctenium sp.","Heliotropium sp.","Euphorbia sp.","Aerva sp."})
        self.assertTrue(all(o["food_rank_as_reported"]=="genus" for o in desert))
        molecular=[o for o in obs if o["source_record_id"]=="37122773"]
        self.assertEqual(len(molecular),12)
        self.assertTrue(all(o["observation_type"]=="dna_detection_only" for o in molecular))
        self.assertNotIn("Polylepis",{o["food_name_as_reported"] for o in obs})
        self.assertNotIn("Asparagus horridus",{o["food_name_as_reported"] for o in obs})
        grape=[o for o in obs if o["food_name_as_reported"]=="grapes"]
        self.assertEqual(len(grape),1)
        self.assertEqual(grape[0]["food_rank_as_reported"],"common_or_composite")
        self.assertEqual(grape[0]["observation_type"],"controlled_diet_provision")

    def test_archived_crosswalk_and_new_plant_kingdom_check(self):
        from scripts.resolve_reptile_food_taxonomy import build
        snap=read(ROOT/"reptile_food_taxonomy_snapshot_20261227.json")
        self.assertEqual(snap["raw_artifact"]["artifact_id"],17975528755)
        self.assertEqual(snap["raw_artifact"]["sha256"],"df07d195921d5772bfdc43f82d013401d17221f53c4005eb4f5991b2035127aa")
        self.assertEqual(snap["taxonomy_disposition_counts"],{"dual_source_agreement":55,"manual_review_required":22,"not_applicable":66})
        self.assertEqual(len(snap["rows"]),143)
        expected={}
        for name,sha in snap["inputs"].items():
            p=ROOT/name
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),sha)
            expected.update({(name,o["observation_id"]):(o["food_name_as_reported"],o["food_rank_as_reported"]) for o in read(p)["observations"]})
        seen=set()
        for row in snap["rows"]:
            self.assertFalse(row["public_eligible"])
            self.assertIsNone(row["feeding_verdict"])
            self.assertNotIn("raw",row)
            for o in row["observations"]:
                k=(o["batch"],o["observation_id"])
                self.assertNotIn(k,seen)
                seen.add(k)
                self.assertEqual(expected[k],(row["source_name"],row["source_rank"]))
        self.assertEqual(seen,set(expected))
        self.assertEqual(len(seen),150)
        calls=[]
        def empty(path,params):
            calls.append((path,params))
            return {}
        paths=[ROOT/name for name in snap["inputs"]]+[self.path]
        with tempfile.TemporaryDirectory() as d:
            r=build(paths,Path(d)/"crosswalk.json",fetch=empty)
            self.assertEqual(r["observation_count"],222)
            self.assertFalse(r["public_eligible"])
            names={o["food_name_as_reported"].removesuffix(" sp.") for o in self.batch["observations"] if o.get("food_kingdom_as_reported")=="Plantae" and o["food_rank_as_reported"] in {"species","genus"}}
            for name in names:
                self.assertTrue(any(p and p.get("kingdom")=="Plantae" and name in (p.get("name"),p.get("scientificName")) for _,p in calls),name)
            self.assertTrue(all(not row["public_eligible"] and row["feeding_verdict"] is None for row in r["rows"]))

class DirectTortoiseTablesTest(unittest.TestCase):
    def setUp(self):
        self.path=ROOT/"terrestrial_tortoise_source_review_20261227_direct_tables.json"
        self.batch=read(self.path)
        self.obs=self.batch["observations"]
        self.snap=read(ROOT/"reptile_food_taxonomy_snapshot_20261227_batch2.json")

    def test_source_integrity(self):
        self.assertEqual((4,141),(len(self.batch["reviews"]),len(self.obs)))
        self.assertEqual(Counter(o["source_id"] for o in self.obs),
            {"leuteritz_2003":29,"kabigumila_2001":47,"loehr_2002":33,"jerozolimski_2009":32})
        self.assertEqual(Counter(o["food_rank_as_reported"] for o in self.obs),
            {"species":112,"genus":22,"family":3,"common_or_composite":1,
             "infraspecific_unspecified":1,"genus_morphotype":2})
        sources={r["source_id"]:r for r in self.batch["reviews"]}
        self.assertEqual(len({o["observation_id"] for o in self.obs}),141)
        self.assertEqual(len({r["doi"] for r in sources.values()}),4)
        self.assertFalse(self.batch["public_eligible"])
        self.assertFalse(self.batch["feeding_verdict_use"])
        for o in self.obs:
            r=sources[o["source_id"]]
            self.assertEqual(o["doi"],r["doi"])
            self.assertEqual(o["source_url"],r["source_url"])
            self.assertTrue(o["source_locator"] and o["limitation"])
            self.assertEqual(o["food_kingdom_as_reported"],"Plantae")
            self.assertFalse(o["public_eligible"])
            self.assertIsNone(o["feeding_verdict"])
            self.assertIsNone(o["food_taxon_id"])
        prior_dois={o.get("doi",o.get("source_record_id","")).lower() for name in self.snap["inputs"]
                    for o in read(ROOT/name)["observations"] if o.get("doi",o.get("source_record_id"))}
        self.assertFalse(prior_dois & {r["doi"].lower() for r in sources.values()})

    def test_methods_and_taxonomic_scope(self):
        groups={key:[o for o in self.obs if o["source_id"]==key] for key in
                ("leuteritz_2003","kabigumila_2001","loehr_2002","jerozolimski_2009")}
        self.assertTrue(all(o["plant_parts_as_reported"] and o["observation_type"]=="wild_direct_feeding_observation"
                            for o in groups["leuteritz_2003"]))
        leopard=groups["kabigumila_2001"]
        self.assertTrue(all(not o["plant_parts_as_reported"] and o["source_metrics"]["feeding_item_denominator"]==136
                            for o in leopard))
        c=next(o for o in leopard if o["food_name_as_reported"]=="Cissus rotundifolia")
        self.assertEqual((23.5,6.2),(c["source_metrics"]["feeding_item_occurrence_percent"],
                                    c["source_metrics"]["vegetation_relative_frequency_percent"]))
        dwarf=groups["loehr_2002"]
        self.assertTrue(all(o["consumers"][0]["taxon_id"] is None and
                            o["consumers"][0]["consumer_name_as_reported"]=="Homopus signatus signatus" for o in dwarf))
        self.assertEqual(Counter(o["observation_type"] for o in dwarf),
                         {"wild_focal_or_fecal_mixed":31,"wild_focal_confirmed_plus_combined_counts":2})
        self.assertNotIn("Euphorbia sp.",{o["food_name_as_reported"] for o in dwarf})
        forest=groups["jerozolimski_2009"]
        self.assertEqual(Counter(o["observation_type"] for o in forest),
                         {"wild_fecal_remains":29,"controlled_ingestion":3})
        self.assertTrue(all(o["plant_parts_as_reported"]==["seed"] for o in forest if o["observation_type"]=="wild_fecal_remains"))
        self.assertEqual({o["food_name_as_reported"] for o in forest if o["food_rank_as_reported"]=="genus_morphotype"},
                         {"Ficus sp. 1","Ficus sp. 2"})
        self.assertEqual([o["observation_type"] for o in forest if o["food_name_as_reported"]=="Duroia sp."],
                         ["controlled_ingestion"])

    def test_archived_snapshot_and_extended_resolver(self):
        import re
        from scripts.resolve_reptile_food_taxonomy import build, PLANTS
        s=self.snap
        self.assertEqual((222,206),(s["observation_count"],s["unique_source_labels"]))
        self.assertEqual(s["taxonomy_disposition_counts"],{"dual_source_agreement":84,"manual_review_required":32,"not_applicable":90})
        self.assertEqual(s["raw_artifact"]["sha256"],"2130a77b761a2b7502c8e167dd598fe81bf6f13bde0770f376f1bd7c75d18804")
        expected={}
        for name,sha in s["inputs"].items():
            p=ROOT/name
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),sha)
            expected.update({(name,o["observation_id"]):(o["food_name_as_reported"],o["food_rank_as_reported"]) for o in read(p)["observations"]})
        archived={}
        for r in s["rows"]:
            self.assertFalse(r["public_eligible"])
            self.assertIsNone(r["feeding_verdict"])
            for o in r["observations"]:
                key=(o["batch"],o["observation_id"])
                self.assertNotIn(key,archived)
                archived[key]=(r["source_name"],r["source_rank"])
        self.assertEqual(archived,expected)
        calls=[]
        def empty(path,params):
            calls.append((path,params))
            return {}
        with tempfile.TemporaryDirectory() as d:
            paths=[ROOT/name for name in s["inputs"]]+[self.path]
            out=build(paths,Path(d)/"crosswalk.json",fetch=empty)
            self.assertEqual(out["observation_count"],363)
            self.assertFalse(out["public_eligible"])
            rows={(r["source_name"],r["source_rank"]):r for r in out["rows"]}
            for o in self.obs:
                name,rank=o["food_name_as_reported"],o["food_rank_as_reported"]
                r=rows[name,rank]
                self.assertFalse(r["public_eligible"])
                self.assertIsNone(r["feeding_verdict"])
                if rank not in {"species","genus"}:
                    self.assertIsNone(r["accepted_gbif_key"])
                    continue
                q=re.sub(r"\s+spp?\.$","",name) if rank=="genus" else name
                self.assertIn(q,PLANTS)
                if re.fullmatch(r"[A-Z][a-z]+(?: [a-z][a-z-]+)?" ,q):
                    self.assertTrue(any(p and p.get("kingdom")=="Plantae" and q in (p.get("name"),p.get("scientificName")) for _,p in calls),q)
            bad=copy.deepcopy(self.batch)
            bad["observations"][0]["public_eligible"]=True
            tmp=Path(d)/"bad.json"
            tmp.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                build([tmp],Path(d)/"badout.json",fetch=empty)

class DirectCatalogPromotionTest(unittest.TestCase):
    def test_snapshot_and_author_overlap(self):
        snap=read(ROOT/"reptile_food_taxonomy_snapshot_20261227_direct_tables.json")
        self.assertEqual((363,344),(snap["observation_count"],snap["unique_source_labels"]))
        self.assertEqual(snap["taxonomy_disposition_counts"],{"dual_source_agreement":166,"manual_review_required":81,"not_applicable":97})
        seen=set()
        for name,sha in snap["inputs"].items():
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),sha)
        for r in snap["rows"]:
            self.assertFalse(r["public_eligible"])
            self.assertIsNone(r["feeding_verdict"])
            for o in r["observations"]:
                self.assertNotIn(o["observation_id"],seen)
                seen.add(o["observation_id"])
        self.assertEqual(len(seen),363)
        audit=read(ROOT/"terrestrial_tortoise_kabigumila_author_overlap_20261227.json")
        self.assertEqual((47,0),(audit["duplicate_existing_catalog_source_records"],audit["new_source_records"]))
        self.assertEqual(audit["overlap_counts"],{"same_table_same_record":46,"same_table_orthography_difference":1})
        self.assertEqual(audit["author_validation_counts"]["source_author_disambiguated_candidate"],10)
        self.assertTrue(all(not r["public_eligible"] and r["feeding_verdict"] is None for r in audit["rows"]))
        base=ROOT.parents[1]
        old=read(base/"data/catalog-evidence/batch-002-20261021.json")
        self.assertEqual(hashlib.sha256((base/"data/catalog-evidence/batch-002-20261021.json").read_bytes()).hexdigest(),
                         audit["input_checksums"]["data/catalog-evidence/batch-002-20261021.json"])
        self.assertEqual({r["catalog_reported_name"] for r in audit["rows"]},
                         {r["reported_name"] for r in old["records"] if r["source_key"]=="kabigumila2001_pardalis_afrjecol"})

    def test_approved_primary_records_match_catalog_and_search(self):
        src=read(ROOT/"terrestrial_tortoise_source_review_20261227_direct_tables.json")
        obs={o["observation_id"]:o for o in src["observations"]}
        snap=read(ROOT/"reptile_food_taxonomy_snapshot_20261227_direct_tables.json")
        rows={o["observation_id"]:r for r in snap["rows"] for o in r["observations"]}
        a=read(ROOT/"reviewed-2026-12-27/approved-feeding-records.json")["records"]
        self.assertEqual((8,6),(len(a),len({r["catalog_taxon_id"] for r in a})))
        self.assertEqual(Counter(r["type"] for r in a),{"wild_feeding_observation":6,"captive_feeding_record":2})
        base=ROOT.parents[1]
        catalog=base/"data/plant-catalog"
        search={r[0]:r for r in read(catalog/"search.json")["rows"]}
        idx=read(catalog/"index.json")
        self.assertGreaterEqual(idx["counts"]["with_feeding_evidence"],954)
        reviewed=read(base/"data/catalog-evidence/reviewed-records.json")
        source_keys={s["source_key"] for s in reviewed["sources"] if s["url"]=="https://doi.org/10.1007/s00442-009-1396-8"}
        self.assertEqual(len(source_keys),1)
        self.assertEqual(len([r for r in reviewed["records"] if r["source_key"] in source_keys]),8)
        for r in a:
            o=obs[r["source_observation_id"]]
            tax=rows[r["source_observation_id"]]
            self.assertEqual(o["food_name_as_reported"],r["scientific"])
            self.assertEqual(tax["taxonomy_disposition"],"dual_source_agreement")
            self.assertEqual(tax["accepted_gbif_key"],int(r["catalog_taxon_id"].split(":")[1]))
            self.assertEqual(tax["accepted_name"],r["scientific"])
            self.assertTrue(r["reviewed"] and r["original_inspected"])
            self.assertIn("ChatGPT",r["reviewer"])
            self.assertEqual(r["context"],"wild" if o["observation_type"]=="wild_fecal_remains" else "captive")
            self.assertTrue(r["method"]["ko"] and r["method"]["en"])
            key=int(r["catalog_taxon_id"].split(":")[1]);name=f"taxa-{key%40:02d}.json"
            file=catalog/name
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),idx["shards"][key%40]["sha256"])
            taxon=next(t for t in read(file)["records"] if t["id"]==r["catalog_taxon_id"])
            self.assertEqual((taxon["scientific"],taxon["feeding_safety_status"],taxon["safety_grade"]),(r["scientific"],"unassessed",None))
            items=[e for e in taxon["feeding_evidence"] if e["url"]==r["source_url"] and e["type"]==r["type"]]
            self.assertEqual(len(items),1)
            e=items[0]
            self.assertEqual(e["verification"],"reviewed_source_record")
            for field in ("method","finding","context","plant_part","locator"):
                self.assertEqual(e[field],r[field])
            self.assertEqual(search[taxon["id"]][5],1)
            self.assertIn(taxon["id"].replace(":","%3A"),(base/"sitemap-taxa.xml").read_text())

if __name__=="__main__":unittest.main()
