"""Supplier Catalog connector against its stdlib mock (connectors/mocks/supplier_catalog.py) on an ephemeral port.

Run:  python -I -m pytest tests/test_connectors_supplier.py -q
"""
import os
import sys
import threading
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
import requests  # noqa: E402

from connectors.base import ConnectorError  # noqa: E402
from connectors.mocks import supplier_catalog as mock  # noqa: E402
from connectors.supplier import SupplierCatalogConnector  # noqa: E402

KEY = "catalog-test-key-4D7P"


class SupplierCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = mock.make_server(0, api_key=KEY)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.conn = SupplierCatalogConnector(cls.base, KEY)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_contract_and_health(self):
        self.assertEqual(self.conn.validate(), [])
        caps = self.conn.capabilities()
        self.assertEqual([o["name"] for o in caps["reads"]], ["price_availability", "interchange", "buy_evidence"])
        self.assertEqual((caps["writes"], caps["reversals"], caps["triggers"]), ([], [], []))
        h = self.conn.health()
        self.assertTrue(h.healthy, h.detail)
        self.assertEqual((self.conn.system, self.conn.auth_mode), ("SUPPLIER", "apikey"))

    def test_price_and_availability_by_mpn(self):
        d = self.conn.call("price_availability", {"mpn": "6205-2RSH", "qty": 4}).data
        self.assertEqual(d["mpn"], "6205-2RSH")
        self.assertGreaterEqual(len(d["offers"]), 2)
        for o in d["offers"]:
            self.assertEqual(set(o) >= {"distributor", "unit_price", "currency", "in_stock", "lead_time_days"}, True)
            self.assertGreater(o["unit_price"], 0)
        self.assertEqual(d["offers"], sorted(d["offers"], key=lambda o: o["unit_price"]))

    def test_lookup_ignores_case_spaces_and_dashes(self):
        a = self.conn.call("price_availability", {"mpn": "6310-2RS1"}).data["offers"]
        b = self.conn.call("price_availability", {"mpn": "6310 2rs1"}).data["offers"]
        self.assertEqual(a, b)

    def test_catalog_is_deterministic(self):
        self.assertEqual(self.conn.call("price_availability", {"mpn": "B68"}).data, self.conn.call("price_availability", {"mpn": "B68"}).data)

    def test_interchange_lists_manufacturer_cross_references(self):
        d = self.conn.call("interchange", {"mpn": "6205-2RSH"}).data
        mfrs = {e["manufacturer"]: e["mpn"] for e in d["equivalents"]}
        self.assertEqual(mfrs["FAG"], "6205-2RSR")
        self.assertEqual(mfrs["NSK"], "6205DDU")
        self.assertNotIn("6205-2RSH", [e["mpn"] for e in d["equivalents"]], "the part itself is not its own equivalent")
        self.assertEqual(d["manufacturer"], "SKF")

    def test_discontinued_part_reports_successor(self):
        d = self.conn.call("interchange", {"mpn": "1769-IF8-L"}).data
        self.assertEqual(d["lifecycle"], "DISCONTINUED")
        self.assertEqual(d["successor_mpn"], "1769-IF8")

    def test_unknown_mpn_is_a_structured_non_retryable_error(self):
        with self.assertRaises(ConnectorError) as cm:
            self.conn.call("price_availability", {"mpn": "NO-SUCH-PART"})
        e = cm.exception
        self.assertEqual((e.system, e.message_class, e.message_number, e.status), ("SUPPLIER", "CAT", "404", 404))
        self.assertFalse(e.retryable)

    def test_bad_key_is_401(self):
        with self.assertRaises(ConnectorError) as cm:
            SupplierCatalogConnector(self.base, "wrong").call("interchange", {"mpn": "B68"})
        self.assertEqual(cm.exception.message_number, "401")

    def test_injected_503_is_retryable(self):
        requests.post(self.base + "/_admin/fail_next", json={"status": 503, "count": 1}, timeout=10)
        with self.assertRaises(ConnectorError) as cm:
            self.conn.call("price_availability", {"mpn": "B68"})
        self.assertTrue(cm.exception.retryable)
        self.assertTrue(self.conn.call("price_availability", {"mpn": "B68"}).ok)

    def test_buy_evidence_compares_cheapest_covering_offer_with_a_transfer(self):
        d = self.conn.call("buy_evidence", {"mpn": "6205-2RSH", "qty": 4, "transfer_cost": 15.0, "transfer_days": 0}).data
        offer = d["cheapest_covering_offer"]
        self.assertGreaterEqual(offer["in_stock"], 4)
        self.assertAlmostEqual(d["buy_cost"], round(offer["unit_price"] * 4, 2), places=2)
        self.assertAlmostEqual(d["buy_minus_transfer"], round(d["buy_cost"] - 15.0, 2), places=2)
        self.assertEqual(d["days_saved_by_transfer"], offer["lead_time_days"])
        self.assertNotIn("recommendation", d, "evidence only: the decision stays in the agent's rules")

    def test_buy_evidence_with_no_offer_that_covers_the_quantity(self):
        d = self.conn.call("buy_evidence", {"mpn": "6205-2RSH", "qty": 10 ** 6, "transfer_cost": 15.0, "transfer_days": 0}).data
        self.assertIsNone(d["cheapest_covering_offer"])
        self.assertIsNone(d["buy_cost"])

    def test_samples_carry_the_key_header_for_the_console_to_mask(self):
        for op in ("price_availability", "interchange", "buy_evidence"):
            s = self.conn.sample(op)
            self.assertIn("X-Api-Key", s["request"]["headers"], op)
            self.assertIn("status", s["response"])


if __name__ == "__main__":
    unittest.main()
