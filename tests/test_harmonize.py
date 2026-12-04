"""R1 harmonization, pure logic (no servers): manufacturer and MPN normalizer, rule-based description parser, interchange table,
pairwise scoring thresholds, clusters with evidence, the create gate and the optional LLM hook.

Run:  python -I tests/test_harmonize.py"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)

from agent import harmonize as hz  # noqa: E402

IX = hz.load_interchange()
POL = {"merge_min": 0.9, "block_min": 0.75, "warn_text_min": 0.5}


def item(num, desc, mfr="", mpn="", status="ACTIVE", commodity=""):
    return {"itemnum": num, "description": desc, "manufacturer": mfr, "mpn": mpn, "status": status, "commodity": commodity}


def pos(num, sr, qty, cost, site="BEDFORD", plant="1710", sloc="171A"):
    return {"itemnum": num, "storeroom": sr, "site": site, "plant": plant, "sloc": sloc, "qty": qty, "unit_cost": cost, "sap_qty": qty}


# one physical part (SKF 6205 sealed deep groove) as it exists under several names
S = item("BRG-6205", "BRG 6205 2RS SKF FEED PUMP", "SKF", "6205-2RSH", commodity="31171500")
M1 = item("BRG-6205-B", "SKF 6205 2RS1 DEEP GROOVE BALL BEARING 25X52X15 SEALED", "S.K.F.", "6205 2RS1", commodity="31171500")
M2 = item("BRG-6205-FAG", "FAG 6205 BRG DEEP GROOVE", "FAG", "6205-2RSR", commodity="31171500")
M3 = item("BRG-6205-NSK", "NSK BALL BRG 25X52X15", "NSK Ltd.", "6205DDU", commodity="31171500")
M4 = item("BRG-6205-GEN", "BEARING 25X52X15 2RS", "", "", commodity="31171500")
OTHER = item("BRG-6206", "6206-2RS BRG SKF", "SKF", "6206-2RSH", commodity="31171500")
STOCK = {"BRG-6205": [pos("BRG-6205", "CENTRAL", 18, 14.2), pos("BRG-6205", "SATELLITE", 1, 14.2, sloc="171B"), pos("BRG-6205", "NASH-MAIN", 6, 14.2, "NASHUA", "1720", "172A")],
         "BRG-6205-B": [pos("BRG-6205-B", "CENTRAL", 4, 13.9)],
         "BRG-6205-FAG": [pos("BRG-6205-FAG", "CENTRAL", 3, 15.8), pos("BRG-6205-FAG", "NASH-MAIN", 2, 15.8, "NASHUA", "1720", "172A")],
         "BRG-6205-NSK": [pos("BRG-6205-NSK", "SATELLITE", 2, 13.2, sloc="171B")],
         "BRG-6205-GEN": [pos("BRG-6205-GEN", "NASH-MAIN", 3, 12.0, "NASHUA", "1720", "172A")],
         "BRG-6206": [pos("BRG-6206", "CENTRAL", 9, 16.0)]}
ITEMS = [S, M1, M2, M3, M4, OTHER]


class TestNormalize(unittest.TestCase):
    def test_manufacturer_aliases_collapse_to_one_canonical_name(self):
        for raw in ("SKF", "SKF USA", "S.K.F.", "skf  ", "Skf Group"):
            self.assertEqual(hz.canon_manufacturer(raw, IX), "SKF", raw)
        self.assertEqual(hz.canon_manufacturer("NSK Ltd.", IX), "NSK")
        self.assertEqual(hz.canon_manufacturer("Schaeffler FAG", IX), "FAG")

    def test_unknown_manufacturer_loses_punctuation_and_legal_suffix_only(self):
        self.assertEqual(hz.canon_manufacturer("Acme Bearings, Inc.", IX), "ACME BEARINGS")
        self.assertEqual(hz.canon_manufacturer("", IX), "")

    def test_mpn_case_punctuation_and_spacing_are_ignored(self):
        self.assertEqual(hz.normalize_mpn("t21-1.750"), hz.normalize_mpn("T21 1.750"))
        self.assertEqual(hz.normalize_mpn("6205.2RSR", "FAG", IX), hz.normalize_mpn("6205 - 2rsr", "FAG", IX))

    def test_known_suffix_family_folds_within_the_manufacturer(self):
        a, b, c = (hz.normalize_mpn(x, "SKF", IX) for x in ("6205-2RSH", "6205 2rs1", "6205-2RS"))
        self.assertEqual(a, b)
        self.assertEqual(b, c)
        self.assertNotEqual(a, hz.normalize_mpn("6205-2Z", "SKF", IX))   # shielded is a different part
        self.assertNotEqual(a, hz.normalize_mpn("6206-2RSH", "SKF", IX))  # different size
        # the family belongs to SKF: for an unknown maker the suffix stays as typed
        self.assertNotEqual(hz.normalize_mpn("6205-2RSH", "ACME", IX), hz.normalize_mpn("6205-2RS1", "ACME", IX))


class TestParser(unittest.TestCase):
    def test_designation_in_text_gives_class_dimensions_sealing_and_the_rule_that_fired(self):
        p = hz.parse_description("BRG 6205 2RS SKF FEED PUMP", ix=IX)
        self.assertEqual((p["class"], p["subclass"], p["designation"], p["dims"], p["sealing"], p["unspsc"]),
                         ("bearing", "deep_groove", "6205", "25x52x15", "sealed_both", "31171500"))
        self.assertEqual((p["rule"], p["source"], p["parsed"]), ("bearing.deep_groove.designation", "rule", True))
        self.assertEqual(p["fingerprint"], "bearing|deep_groove|6205|sealed_both")

    def test_dimensions_alone_resolve_the_designation_through_the_size_table(self):
        p = hz.parse_description("BEARING 25X52X15 2RS", ix=IX)
        self.assertEqual((p["designation"], p["rule"]), ("6205", "bearing.deep_groove.dimensions"))
        self.assertEqual(p["fingerprint"], "bearing|deep_groove|6205|sealed_both")

    def test_sealing_can_come_from_the_part_number(self):
        p = hz.parse_description("NSK BALL BRG 25X52X15", mpn="6205DDU", ix=IX)
        self.assertEqual((p["designation"], p["sealing"]), ("6205", "sealed_both"))
        self.assertEqual(hz.parse_description("FAG 6205 BRG DEEP GROOVE", mpn="6205-2RSR", ix=IX)["sealing"], "sealed_both")
        self.assertEqual(hz.parse_description("BEARING 6205 2Z", ix=IX)["sealing"], "shielded_both")

    def test_unknown_sealing_gives_no_fingerprint_so_it_can_never_match_on_attributes(self):
        p = hz.parse_description("BEARING 6205", ix=IX)
        self.assertEqual((p["sealing"], p["fingerprint"]), ("unspecified", None))

    def test_a_class_without_a_fingerprint_is_still_classified(self):
        p = hz.parse_description("V BELT B68 GATES", ix=IX)
        self.assertEqual((p["class"], p["rule"], p["fingerprint"], p["unspsc"]), ("belt", "class.keyword.belt", None, "31151500"))

    def test_no_rule_means_not_parsed(self):
        p = hz.parse_description("WIDGET XYZ-9", ix=IX)
        self.assertEqual((p["parsed"], p["rule"], p["class"], p["source"]), (False, None, None, None))


class TestLlmHook(unittest.TestCase):
    GOOD = {"class": "bearing", "subclass": "deep_groove", "designation": "6205", "sealing": "sealed_both", "unspsc": "31171500"}

    def setUp(self):
        self.calls = []
        os.environ.pop("HARMONIZE_LLM", None)

    tearDown = setUp

    def extractor(self, out):
        def fn(description):
            self.calls.append(description)
            return out
        return fn

    def test_hook_is_off_by_default_and_never_called(self):
        p = hz.parse_description("WIDGET XYZ-9", ix=IX, extractor=self.extractor(self.GOOD))
        self.assertEqual((self.calls, p["parsed"]), ([], False))

    def test_default_extractor_is_a_stub_that_returns_none_even_when_enabled(self):
        os.environ["HARMONIZE_LLM"] = "1"
        self.assertIsNone(hz.llm_extract("anything"))
        self.assertFalse(hz.parse_description("WIDGET XYZ-9", ix=IX)["parsed"])

    def test_enabled_hook_runs_only_when_no_rule_fired_and_is_recorded_as_llm(self):
        os.environ["HARMONIZE_LLM"] = "1"
        p = hz.parse_description("WIDGET XYZ-9", ix=IX, extractor=self.extractor(self.GOOD))
        self.assertEqual((self.calls, p["parsed"], p["source"], p["rule"], p["designation"]), (["WIDGET XYZ-9"], True, "llm", "llm", "6205"))
        self.assertEqual(p["fingerprint"], "bearing|deep_groove|6205|sealed_both")
        self.calls.clear()
        hz.parse_description("BRG 6205 2RS", ix=IX, extractor=self.extractor(self.GOOD))
        self.assertEqual(self.calls, [])  # a rule fired, so the model is not asked

    def test_output_is_validated_against_the_attribute_schema(self):
        os.environ["HARMONIZE_LLM"] = "1"
        for bad in ({"class": "bearing", "sealing": "mostly sealed"}, {"class": 7}, {"designation": "6205"}, "not a dict", {"class": "bearing", "price": 3}):
            p = hz.parse_description("WIDGET XYZ-9", ix=IX, extractor=self.extractor(bad))
            self.assertEqual((p["parsed"], p["source"]), (False, None), bad)
            self.assertIn("rejected", p.get("llm", ""), bad)
        with self.assertRaises(ValueError):
            hz.validate_attributes({"class": "bearing", "sealing": "mostly sealed"})
        self.assertEqual(hz.validate_attributes(self.GOOD)["designation"], "6205")


class TestInterchange(unittest.TestCase):
    def test_table_comes_from_config_and_cites_its_source(self):
        self.assertTrue(IX["equivalents"] and all(g.get("source") for g in IX["equivalents"]))

    def test_cross_manufacturer_equivalents_share_one_group(self):
        g = hz.interchange_group
        ids = {g("SKF", "6205-2RSH", IX), g("FAG", "6205-2RSR", IX), g("NSK", "6205DDU", IX), g("S.K.F.", "6205 2RS1", IX)}
        self.assertEqual(len(ids), 1)
        self.assertIsNotNone(ids.pop())
        self.assertNotEqual(g("SKF", "6310-2RS1", IX), g("SKF", "6205-2RSH", IX))
        self.assertIsNone(g("ACME", "6205-2RSH", IX))


class TestScoring(unittest.TestCase):
    def best(self, a, b):
        r = hz.score_pair(a, b, IX)
        return r["score"], [e["type"] for e in r["evidence"]]

    def test_exact_manufacturer_and_mpn_scores_1(self):
        a = item("A", "BRG 6310", "SKF", "6310-2RS1")
        b = item("B", "something else entirely", "SKF USA", "6310-2rs1")
        self.assertEqual(self.best(a, b)[0], 1.0)
        self.assertEqual(self.best(a, b)[1][0], "exact_mpn")

    def test_normalized_mpn_scores_095(self):
        self.assertEqual(self.best(S, M1)[0], 0.95)
        self.assertEqual(self.best(S, M1)[1][0], "normalized_mpn")

    def test_interchange_scores_09(self):
        self.assertEqual(self.best(S, M2)[0], 0.9)
        self.assertEqual(self.best(S, M2)[1][0], "interchange")
        self.assertEqual(self.best(M2, M3)[0], 0.9)

    def test_attribute_fingerprint_plus_unspsc_scores_075(self):
        score, types = self.best(S, M4)
        self.assertEqual((score, types[0]), (0.75, "attributes"))
        det = hz.score_pair(S, M4, IX)["evidence"][0]
        self.assertIn("6205", det["detail"])
        self.assertIn("31171500", det["detail"])

    def test_attributes_need_the_same_unspsc_and_the_same_fingerprint(self):
        other_class = dict(M4, commodity="99999999")
        self.assertLess(self.best(S, other_class)[0], 0.75)
        self.assertLess(self.best(S, item("X", "BEARING 6206 2RS", commodity="31171500"))[0], 0.75)  # different size
        self.assertLess(self.best(S, item("X", "BEARING 6205 2Z", commodity="31171500"))[0], 0.75)   # shielded, not sealed

    def test_same_mpn_text_from_different_makers_is_not_evidence(self):
        a = item("A", "WIDGET A", "ACME", "XK-100")
        b = item("B", "WIDGET B", "OTHERCO", "XK-100")
        self.assertLess(self.best(a, b)[0], 0.75)

    def test_punctuation_only_mpns_do_not_match(self):
        existing = item("A", "Solenoid actuator", "ACME", "---")
        for mpn in ("---", "..."):
            with self.subTest(mpn=mpn):
                new = item("B", "Rubber gasket", "ACME", mpn)
                self.assertEqual(self.best(existing, new), (0.0, []))
                self.assertEqual(hz.build_clusters([existing, new], {}, IX, POL), [])
                self.assertEqual(hz.check_new_material(new, [existing], {}, IX, POL)["decision"], "allow")

    def test_fuzzy_text_alone_never_reaches_the_merge_threshold(self):
        a = item("A", "SEAL MECH JC T21 1.75 PUMP", "John Crane", "T21-1.750")
        b = item("B", "SEAL MECH JC T21 1.75 PUMP CRITICAL", "Other Seals", "ZZ-9")
        score, types = self.best(a, b)
        self.assertEqual(types, ["fuzzy_text"])
        self.assertLess(score, POL["merge_min"])
        self.assertLess(score, POL["block_min"])

    def test_unrelated_items_have_no_evidence(self):
        self.assertEqual(self.best(S, item("Z", "GASKET SPIRAL 1.5 150# 316", "Flexitallic", "CG-1.5")), (0.0, []))


class TestClusters(unittest.TestCase):
    def clusters(self, items=None, stock=None):
        return hz.build_clusters(items or ITEMS, stock or STOCK, IX, POL)

    def test_one_cluster_for_the_one_part_with_the_unrelated_bearing_left_alone(self):
        cl = self.clusters()
        self.assertEqual(len(cl), 1)
        c = cl[0]
        self.assertEqual(c["kind"], "confirmed")
        self.assertEqual({m["itemnum"] for m in c["members"] if m["role"] != "review"}, {"BRG-6205", "BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK"})
        self.assertNotIn("BRG-6206", {m["itemnum"] for m in c["members"]})

    def test_survivor_is_the_member_with_the_most_stock_and_the_others_are_duplicates(self):
        c = self.clusters()[0]
        self.assertEqual(c["survivor"], "BRG-6205")
        roles = {m["itemnum"]: m["role"] for m in c["members"]}
        self.assertEqual(roles, {"BRG-6205": "survivor", "BRG-6205-B": "duplicate", "BRG-6205-FAG": "duplicate", "BRG-6205-NSK": "duplicate", "BRG-6205-GEN": "review"})

    def test_attribute_only_member_is_listed_for_review_and_not_merged(self):
        c = self.clusters()[0]
        gen = next(m for m in c["members"] if m["itemnum"] == "BRG-6205-GEN")
        self.assertEqual((gen["role"], gen["evidence"][0]["type"], gen["evidence"][0]["score"]), ("review", "attributes", 0.75))
        self.assertNotIn("BRG-6205-GEN", [d["from_item"] for d in c["merge_lines"]])

    def test_each_member_carries_its_evidence_stock_and_value(self):
        c = self.clusters()[0]
        fag = next(m for m in c["members"] if m["itemnum"] == "BRG-6205-FAG")
        self.assertEqual((fag["evidence"][0]["type"], fag["evidence"][0]["score"]), ("interchange", 0.9))
        self.assertEqual((fag["on_hand"], fag["value"]), (5, 79.0))
        self.assertEqual([(s["storeroom"], s["qty"]) for s in fag["stock"]], [("CENTRAL", 3), ("NASH-MAIN", 2)])
        self.assertEqual(c["on_hand"], 36)  # confirmed members only: 25 + 4 + 5 + 2; the review candidate is not counted
        self.assertEqual(c["duplicate_value"], round(4 * 13.9 + 3 * 15.8 + 2 * 15.8 + 2 * 13.2, 2))

    def test_merge_lines_are_per_storeroom_and_never_cross_a_plant(self):
        c = self.clusters()[0]
        lines = {(l["from_item"], l["storeroom"]): l for l in c["merge_lines"]}
        self.assertEqual(set(lines), {("BRG-6205-B", "CENTRAL"), ("BRG-6205-FAG", "CENTRAL"), ("BRG-6205-FAG", "NASH-MAIN"), ("BRG-6205-NSK", "SATELLITE")})
        self.assertTrue(all(l["to_item"] == "BRG-6205" for l in lines.values()))
        self.assertEqual((lines[("BRG-6205-FAG", "NASH-MAIN")]["plant"], lines[("BRG-6205-FAG", "NASH-MAIN")]["sloc"], lines[("BRG-6205-FAG", "NASH-MAIN")]["qty"]), ("1720", "172A", 2))

    def test_cluster_id_is_stable_and_confidence_is_the_weakest_confirmed_link(self):
        a, b = self.clusters()[0], self.clusters()[0]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["confidence"], 0.9)

    def test_fuzzy_text_alone_never_forms_a_cluster(self):
        a = item("A", "SEAL MECH JC T21 1.75 PUMP", "John Crane", "T21-1.750")
        b = item("B", "SEAL MECH JC T21 1.75 PUMP CRITICAL", "Other Seals", "ZZ-9")
        self.assertEqual(hz.build_clusters([a, b], {"A": [pos("A", "CENTRAL", 5, 600)], "B": [pos("B", "CENTRAL", 5, 600)]}, IX, POL), [])

    def test_attribute_only_pair_is_a_review_cluster_with_no_merge_lines(self):
        a = item("A", "BRG 6206 2RS", "", "", commodity="31171500")
        b = item("B", "BEARING 30X62X16 2RS", "", "", commodity="31171500")
        cl = hz.build_clusters([a, b], {"A": [pos("A", "CENTRAL", 5, 10)], "B": [pos("B", "CENTRAL", 2, 10)]}, IX, POL)
        self.assertEqual([(c["kind"], c["merge_lines"]) for c in cl], [("review", [])])

    def test_inactive_items_are_not_clustered(self):
        pend = dict(M1, status="PENDOBS")
        c = self.clusters([S, pend, M2, M3, M4, OTHER])[0]
        self.assertNotIn("BRG-6205-B", {m["itemnum"] for m in c["members"]})

    def test_drifted_positions_are_not_merged(self):
        stock = {k: [dict(p) for p in v] for k, v in STOCK.items()}
        stock["BRG-6205-B"][0]["sap_qty"] = 1  # SAP disagrees with Maximo
        c = hz.build_clusters(ITEMS, stock, IX, POL)[0]
        self.assertNotIn("BRG-6205-B", [l["from_item"] for l in c["merge_lines"]])
        self.assertTrue(any("BRG-6205-B" in w for w in c["warnings"]))


class TestCreateGate(unittest.TestCase):
    def check(self, **new):
        return hz.check_new_material(new, ITEMS, STOCK, IX, POL)

    def test_same_manufacturer_part_number_is_blocked_with_the_existing_number(self):
        r = self.check(description="NEW SEALED BEARING", manufacturer="SKF", mpn="6205 2rsh")
        self.assertEqual(r["decision"], "block")
        self.assertEqual(r["use_instead"], "BRG-6205")
        self.assertEqual(r["matches"][0]["itemnum"], "BRG-6205")
        self.assertIn("BRG-6205", " ".join(r["reasons"]))

    def test_interchangeable_part_from_another_maker_is_blocked(self):
        r = self.check(description="Bearing", manufacturer="FAG", mpn="6205.2RSR")
        self.assertEqual(r["decision"], "block")
        skf = next(m for m in r["matches"] if m["itemnum"] == "BRG-6205")  # the SKF item is reached through the interchange table
        self.assertEqual(skf["evidence"][0]["type"], "interchange")
        self.assertEqual(r["use_instead"], "BRG-6205")  # the survivor, even though the FAG member matched first

    def test_description_only_request_with_the_same_attributes_is_blocked(self):
        r = self.check(description="BEARING 25X52X15 2RS")
        self.assertEqual(r["decision"], "block")
        self.assertEqual(r["matches"][0]["evidence"][0]["type"], "attributes")
        self.assertEqual(r["use_instead"], "BRG-6205")  # redirected to the cluster survivor, not just any member
        self.assertEqual(r["parsed"]["designation"], "6205")

    def test_similar_text_alone_only_warns_and_never_blocks(self):
        items = ITEMS + [item("SEAL-3300", "SEAL MECH JC T21 1.75 (CRITICAL) PMP207", "John Crane", "T21-1.750")]
        r = hz.check_new_material({"description": "SEAL MECH JC T21 1.75 PUMP"}, items, STOCK, IX, POL)
        self.assertEqual(r["decision"], "warn")
        self.assertEqual(r["matches"][0]["itemnum"], "SEAL-3300")
        self.assertIn("needs review", " ".join(r["reasons"]).lower())

    def test_an_unrelated_request_is_allowed(self):
        r = self.check(description="Hydraulic hose 1/2in 3000psi", manufacturer="Gates", mpn="G2-8")
        self.assertEqual((r["decision"], r["matches"]), ("allow", []))
        self.assertTrue(r["reasons"])

    def test_description_is_required(self):
        with self.assertRaises(ValueError):
            self.check(description="  ")

    def test_items_pending_obsolete_do_not_block(self):
        items = [dict(i, status="PENDOBS") if i["itemnum"] == "BRG-6205" else i for i in ITEMS]
        r = hz.check_new_material({"description": "BEARING 6205", "manufacturer": "SKF", "mpn": "6205-2RSH"}, items, STOCK, IX, POL)
        self.assertNotIn("BRG-6205", [m["itemnum"] for m in r["matches"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
