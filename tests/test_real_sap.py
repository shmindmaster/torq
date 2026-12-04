"""Live tests against the real SAP appliance. Skipped unless SAP_MODE=real (so the mock suite stays offline).
Run:  $env:SAP_MODE = "real"; python -I tests\test_real_sap.py
Every posting is reversed in the same test (net stock change zero). Synthetic spare part SP001, plant 1710, posting date 2026-04-30."""
import os
import sys
import tempfile
import time
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
REAL = os.environ.get("SAP_MODE", "").lower() == "real"


class _Audit:
    def log(self, *a, **k):
        pass


@unittest.skipUnless(REAL, "set SAP_MODE=real to run against the live SAP appliance")
class RealSap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.clients import Sap
        from agent.config import Config
        from agent.sap_real import SapReal
        cls.cfg = Config(runtime_dir=tempfile.mkdtemp(prefix="lab_real_"))
        cls.sap = Sap(cls.cfg, _Audit())
        cls.SapReal = SapReal

    def stock(self, sloc, mat="SP001", plant="1710"):
        return sum(float(r["MatlWrhsStkQtyInMatBaseUnit"]) for r in self.sap.stock(mat, plant, sloc))

    def test_factory_returns_real_adapter(self):
        self.assertIsInstance(self.sap, self.SapReal)
        self.assertEqual(self.cfg.posting_date.isoformat(), "2026-04-30")

    def test_health_and_stock_read(self):
        self.assertTrue(self.sap.health()["healthy"])
        self.assertGreater(self.stock("171B"), 0)

    def test_311_then_reversal_is_net_zero(self):
        a0, b0 = self.stock("171A"), self.stock("171B")
        if a0 < 1:
            self.skipTest("171A has no SP001 stock to move")
        ref = f"T{int(time.time()) % 10**9}"
        num, year = self.sap.post_matdoc("04", "311", "SP001", "1710", "171A", 1, "EA", ref, "unit test 311", to_sloc="171B")
        self.assertTrue(num.startswith("49"))
        self.assertEqual((self.stock("171A"), self.stock("171B")), (a0 - 1, b0 + 1))
        items = self.sap.matdoc_items(num, year)
        self.assertEqual({r["BWART"] for r in items}, {"311"})
        self.assertEqual(self.sap.matdoc_by_ref(ref, year)["MaterialDocument"], num)
        rnum, _ = self.sap.cancel_matdoc(num, year)
        self.assertNotEqual(rnum, num)
        self.assertEqual((self.stock("171A"), self.stock("171B")), (a0, b0))
        self.assertEqual({r["BWART"] for r in self.sap.matdoc_items(rnum, year)}, {"312"})

    def test_sto_po_testrun_validates_without_posting(self):
        r = self.sap.sto_test("SP005", 4, "1720", "172A", "1710", "TEST-STO", self.cfg.posting_date, supp_sloc="171B")
        self.assertEqual(r["errors"], [], r["message"])

    def test_negative_stock_is_rejected_by_sap(self):
        from agent.clients import SapError
        before = self.stock("171A")
        with self.assertRaises(SapError):
            self.sap.post_matdoc("04", "311", "SP001", "1710", "171A", before + 10000, "EA", "TEST-NEG", "unit test neg", to_sloc="171B")
        self.assertEqual(self.stock("171A"), before)


if __name__ == "__main__":
    unittest.main()
