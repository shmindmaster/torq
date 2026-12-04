"""R2: printable delivery note and shipping label (HTML), three unsent notification drafts stored with the run, and the valuation impact of a transfer.

Run:  python -I tests/test_documents.py"""
import os
import re
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
import test_fulfilment as TF  # noqa: E402
from test_e2e import CONSOLE  # noqa: E402

from agent import documents, fulfilment  # noqa: E402


class TestHtmlDocuments(unittest.TestCase):
    D = {"proposal": "P-1", "sto": "4500000101", "delivery": "80000001", "gi_doc": "4900000001", "gi_year": "2026", "gr_doc": "4900000002", "gr_year": "2026",
         "material": "SP005", "item": "SEAL-3300", "description": "SEAL <b>&\"X\"", "qty": 4.0, "uom": "EA", "from_plant": "1710", "from_sloc": "171A", "to_plant": "1720",
         "to_sloc": "172A", "from_name": "BEDFORD CENTRAL", "to_name": "NASHUA NASH-MAIN", "date": "2026-12-02", "wo": "WO-1", "barcode_value": "4500000101", "cross": True,
         "from_site": "BEDFORD", "to_site": "NASHUA", "mx_invuse": "INV-1"}

    def test_user_text_is_html_escaped(self):
        for html in (documents.delivery_note_html(self.D, {"decisions": []}, None), documents.label_html(self.D)):
            self.assertNotIn("<b>&", html)
            self.assertIn("SEAL &lt;b&gt;&amp;&quot;X&quot;", html)

    def test_label_barcode_is_an_inline_svg_that_decodes_to_the_sto_number(self):
        html = documents.label_html(self.D)
        self.assertIn("<svg", html)
        self.assertNotIn("http", html.replace("http://www.w3.org/2000/svg", ""))  # self-contained: no external fonts, scripts or images
        widths = [int(x) for x in re.search(r'data-widths="(\d+)"', html).group(1)]
        text, ok = TF.decode128(widths)
        self.assertEqual((text, ok), ("4500000101", True))
        bars = re.findall(r"<rect ", html.split("<svg", 1)[1])
        self.assertEqual(len(bars), (len(widths) + 1) // 2)

    def test_delivery_note_lists_every_document_in_the_chain_and_has_signature_lines(self):
        html = documents.delivery_note_html(self.D, {"decisions": [{"decision": "approve", "who": "bob", "ts": "2026-12-02T10:00:00", "reason": "WO down"}]}, None)
        for needle in ("4500000101", "80000001", "4900000001", "4900000002", "INV-1", "WO-1", "SEAL-3300", "BEDFORD CENTRAL", "NASHUA NASH-MAIN", "Approved by bob", "Received by"):
            self.assertIn(needle, html)
        self.assertIn("@media print", html)


class TestExecutionDocuments(TF.FulfilmentCase):
    def test_sto_execution_writes_both_documents_under_runtime_docs_and_lists_them(self):
        r = self.run_sto()
        d = os.path.join(self.cfg.runtime_dir, "docs", r["id"])
        self.assertEqual(sorted(os.listdir(d)), ["delivery_note.html", "label.html"])
        by = {x["name"]: x for x in r["documents"]}
        self.assertEqual(by["delivery_note"]["url"], f"/api/docs/{r['id']}/delivery_note.html")
        self.assertEqual(by["label"]["url"], f"/api/docs/{r['id']}/label.html")
        steps = {s["step"]: s["doc"]["number"] for s in r["execution"]["steps"] if s.get("doc")}
        note = open(os.path.join(d, "delivery_note.html"), encoding="utf-8").read()
        for k in ("SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101"):
            self.assertIn(steps[k], note, k)
        self.assertIn(steps["SAP_PO_CREATE"], open(os.path.join(d, "label.html"), encoding="utf-8").read())

    def test_dry_run_writes_no_documents(self):
        r = self.run_sto(dry_run=True)
        self.assertNotIn("documents", r)
        self.assertFalse(os.path.exists(os.path.join(self.cfg.runtime_dir, "docs")))

    def test_three_role_notifications_are_stored_with_the_run_and_never_sent(self):
        r = self.run_sto()
        n = r["execution"]["notifications"]
        self.assertEqual([x["role"] for x in n], ["origin_warehouse", "destination_planner", "maintenance_requester"])
        self.assertTrue(all(x["status"] == "draft - not sent" and x["subject"] and x["body"] for x in n))
        self.assertIn(r["fulfilment"]["emails"][0]["subject"], n[0]["subject"])
        self.assertEqual(self.audit(event="fulfilment_pack", proposal=r["id"])[0]["emails_sent"], 0)

    def test_valuation_impact_uses_the_price_at_each_plant(self):
        self.cfg.mapping["valuation_factor"] = {"1720": 1.1}
        r = self.run_sto()
        v = r["valuation"]
        unit = r["unit_cost"]
        self.assertEqual((v["from"]["plant"], v["to"]["plant"], v["qty"]), ("1710", "1720", 4.0))
        self.assertAlmostEqual(v["from"]["price"], unit)
        self.assertAlmostEqual(v["to"]["price"], round(unit * 1.1, 4))
        self.assertAlmostEqual(v["value_out"], round(unit * 4, 2))
        self.assertAlmostEqual(v["value_in"], round(unit * 1.1 * 4, 2))
        self.assertAlmostEqual(v["price_difference"], round(unit * 1.1 * 4 - unit * 4, 2))
        self.assertIn("mapping", v["source"])  # the mock has no valuation table: the figure says where it came from

    def test_same_plant_transfer_has_no_price_difference(self):
        p = self.pick(self.scan(), "BRG-6205")
        r = self.o.approve(p["id"], "bob", "", execute=True, dry_run=False)
        self.assertEqual(r["valuation"]["price_difference"], 0)
        self.assertEqual(r["valuation"]["from"]["plant"], r["valuation"]["to"]["plant"])

    def test_documentation_failure_never_undoes_the_posting(self):
        orig = documents.write
        documents.write = lambda *a, **k: 1 / 0
        try:
            r = self.run_sto()
        finally:
            documents.write = orig
        self.assertEqual((r["status"], r["execution"]["status"]), ("executed", "completed"))
        self.assertIn("ZeroDivisionError", r["fulfilment"]["error"])


class TestConsoleServesDocuments(TF.FulfilmentCase):
    def setUp(self):
        super().setUp()
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"

    def test_documents_are_served_as_html_and_traversal_is_refused(self):
        r = self.run_sto()
        res = self.http.get(self.base + r["documents"][0]["url"])
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.headers["Content-Type"].startswith("text/html"))
        self.assertIn("Content-Security-Policy", res.headers)
        self.assertEqual(self.http.get(self.base + f"/api/docs/{r['id']}/nothing.html").status_code, 404)
        self.assertEqual(self.http.get(self.base + f"/api/docs/{r['id']}/..%2F..%2Fproposals.json").status_code, 404)
        self.assertEqual(self.http.get(self.base + "/api/docs/P-NOPE/label.html").status_code, 404)

    def test_proposal_payload_carries_documents_notifications_and_valuation(self):
        r = self.run_sto()
        d = self.http.get(self.base + f"/api/proposals/{r['id']}").json()
        self.assertEqual({x["name"] for x in d["documents"]}, {"delivery_note", "label"})
        self.assertEqual(len(d["execution"]["notifications"]), 3)
        self.assertIn("price_difference", d["valuation"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
