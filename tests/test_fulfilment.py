"""Fulfilment pack tests (mock SAP + mock Maximo, offline): label PDF + barcode, three unsent email drafts, accounting view, 311 rebook proposal
through the same approval gate, and the ten-step chain strip.

Run:  python -I -m unittest discover -s lab/tests"""
import email
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import fulfilment  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402


def decode128(widths):
    """Reverse of fulfilment.code128_widths: returns (text, checksum_ok)."""
    pats = {p: i for i, p in enumerate(fulfilment._C128)}
    s = "".join(str(w) for w in widths)
    assert s.endswith("2331112")
    s = s[:-7]
    vals = [pats[s[i:i + 6]] for i in range(0, len(s), 6)]
    start, data, chk = vals[0], vals[1:-1], vals[-1]
    return "".join(chr(v + 32) for v in data), start == 104 and chk == (104 + sum(i * v for i, v in enumerate(data, 1))) % 103


class FulfilmentCase(Lab):
    def run_sto(self, dry_run=False):
        p = self.pick(self.scan(), "SEAL-3300")
        return self.o.approve(p["id"], "bob", "WO-20418 pump down", execute=True, dry_run=dry_run)

    def pack_file(self, p, name):
        return os.path.join(self.cfg.runtime_dir, "fulfilment", p["id"], name)


class TestBarcode(unittest.TestCase):
    def test_code128_round_trip_and_checksum(self):
        for text in ("4500002223", "P-995BFE70", "A1~ z"):
            got, ok = decode128(fulfilment.code128_widths(text))
            self.assertEqual((got, ok), (text, True))
        with self.assertRaises(ValueError):
            fulfilment.code128_widths("café")


class TestPack(FulfilmentCase):
    def test_executed_sto_produces_label_drafts_accounting_and_documentation(self):
        r = self.run_sto()
        self.assertEqual(r["execution"]["status"], "completed")
        fl = r["fulfilment"]
        self.assertNotIn("error", fl)
        docs = {s["step"]: s["doc"]["number"] for s in r["execution"]["steps"] if s.get("doc")}
        # label: real PDF carrying the STO number, material, quantity and both plants
        pdf = open(self.pack_file(r, "label.pdf"), "rb").read()
        self.assertTrue(pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF"))
        for needle in (docs["SAP_PO_CREATE"], docs["SAP_DELIVERY"], docs["SAP_GI_641"], docs["SAP_GR_101"], "SEAL-3300", "1710", "1720", "172A"):
            self.assertIn(needle.encode(), pdf, needle)
        self.assertEqual(fl["label"]["barcode_value"], docs["SAP_PO_CREATE"])
        # three drafts, never sent
        self.assertEqual([e["role"] for e in fl["emails"]], ["origin_warehouse", "destination_planner", "maintenance_requester"])
        for e in fl["emails"]:
            m = email.message_from_bytes(open(self.pack_file(r, e["file"]), "rb").read())
            self.assertEqual(m["X-Unsent"], "1")
            self.assertIn("DRAFT", m["X-Lab-Draft"])
            self.assertTrue(m["To"].endswith("@ostrander-chem.example>"))
            self.assertIn(docs["SAP_PO_CREATE"], m.get_payload(decode=True).decode())
            self.assertEqual(e["status"], "draft - not sent")
        self.assertNotIn("smtp", open(fulfilment.__file__, encoding="utf-8").read().lower().replace("no smtp", ""))
        self.assertTrue(fl["drafts_only"])
        ev = self.audit(event="fulfilment_pack", proposal=r["id"])
        self.assertEqual((len(ev), ev[0]["emails_sent"]), (1, 0))
        # documentation
        self.assertIn(docs["SAP_GR_101"], open(self.pack_file(r, "documentation.txt"), encoding="utf-8").read())
        # accounting: mock SAP has no table read path, so the numbers are computed and say so
        a = fl["accounting"]
        self.assertEqual(a["fi_documents"], [])
        self.assertTrue(a["computed"]["source"].startswith("computed"))
        self.assertAlmostEqual(a["computed"]["value_moved"], round(r["unit_cost"] * 4, 2))
        self.assertEqual(a["computed"]["stock_in_transit_after_101"], 0.0)

    def test_dry_run_writes_no_pack(self):
        r = self.run_sto(dry_run=True)
        self.assertNotIn("fulfilment", r)
        self.assertFalse(os.path.exists(os.path.join(self.cfg.runtime_dir, "fulfilment")))

    def test_pack_failure_never_undoes_the_posting(self):
        orig = fulfilment.accounting
        fulfilment.accounting = lambda *a, **k: 1 / 0
        try:
            r = self.run_sto()
        finally:
            fulfilment.accounting = orig
        self.assertEqual((r["status"], r["execution"]["status"]), ("executed", "completed"))
        self.assertIn("ZeroDivisionError", r["fulfilment"]["error"])
        self.assertEqual(self.o.ledger.status(r["key"]), "done")
        self.assertTrue(self.audit(event="fulfilment_failed", proposal=r["id"]))


class TestRebook(FulfilmentCase):
    def test_single_sloc_destination_needs_no_rebook(self):
        n = len(self.scan())
        r = self.run_sto()
        rb = self.o.get(r["fulfilment"]["rebook"]["id"])
        self.assertEqual((rb["type"], rb["status"], rb["actionable"]), ("rebook", "blocked", False))
        self.assertIn("NO_SECOND_SLOC", rb["flags"])
        self.assertEqual(len(self.o.proposals()["proposals"]), n + 1)
        with self.assertRaises(AgentError):
            self.o.approve(rb["id"], "bob", "", execute=True, dry_run=False)
        ch = self.o.chain(self.o.get(r["id"]))
        self.assertEqual([c["state"] for c in ch], ["done"] * 10)
        self.assertIn("not needed", ch[8]["note"])

    def with_second_sloc(self):
        self.cfg.mapping["putaway"] = {"1720": "172B"}
        self.sapsrv.state.d["plants"]["1720"].append("172B")

    def test_311_rebook_is_proposed_and_goes_through_the_same_approval_gate(self):
        self.with_second_sloc()
        r = self.run_sto()
        rbid = r["fulfilment"]["rebook"]["id"]
        rb = self.o.get(rbid)
        self.assertEqual((rb["type"], rb["status"], rb["actionable"], rb["parent"]), ("rebook", "proposed", True, r["id"]))
        self.assertEqual((rb["from"]["sloc"], rb["to"]["sloc"], rb["qty"]), ("172A", "172B", 4))
        self.assertTrue(rb["approval"]["required"] and not rb["approval"]["auto_approvable"])
        # nothing posted: only the STO's 641 and 101 exist in SAP
        mv = lambda: [i["GoodsMovementType"] for d in self.sapsrv.state.d["matdocs"] for i in d["items"]]  # noqa: E731
        self.assertEqual(mv(), ["641", "101"])
        # a fresh scan keeps the open rebook proposal
        self.o.scan("tester")
        self.assertEqual(self.o.get(rbid)["status"], "proposed")
        # the strip waits for the approval
        ch = self.o.chain(self.o.get(r["id"]))
        self.assertEqual((ch[8]["state"], [c["state"] for c in ch].count("done")), ("held", 9))
        # execute without approval is refused; policy cannot auto-approve it
        with self.assertRaises(AgentError):
            self.o.execute(rbid, "bob", dry_run=False)
        with self.assertRaises(AgentError):
            self.o.approve(rbid, "policy:auto-approve", "x", execute=True, dry_run=False)
        # dry run posts nothing
        d = self.o.approve(rbid, "bob", "check", execute=True, dry_run=True)
        self.assertEqual(d["execution"]["status"], "dry_run")
        self.assertEqual(mv(), ["641", "101"])
        # approved and executed: 311 172A -> 172B, SAP reconciles, strip complete, no duplicate
        e = self.o.approve(rbid, "bob", "put away", execute=True, dry_run=False)
        self.assertEqual((e["status"], e["execution"]["status"]), ("executed", "completed"), e["execution"]["steps"][-2:])
        self.assertEqual(mv(), ["641", "101", "311"])
        self.assertEqual((self.sap_cur("SEAL-3300", "1720", "172A"), self.sap_cur("SEAL-3300", "1720", "172B")), (0, 4))
        self.assertTrue(e["execution"]["reconcile"]["ok"])
        self.assertEqual([s["step"] for s in e["execution"]["steps"]], ["PRECHECK", "SAP_311", "RECONCILE"])
        with self.assertRaises(AgentError):
            self.o.execute(rbid, "bob", dry_run=False)
        self.assertEqual([c["state"] for c in self.o.chain(self.o.get(r["id"]))], ["done"] * 10)
        self.assertTrue(self.audit(event="decision", proposal=rbid, decision="approve"))

    def test_reset_clears_packs(self):
        self.run_sto()
        self.assertTrue(os.path.isdir(os.path.join(self.cfg.runtime_dir, "fulfilment")))
        self.o.reset_demo("t")
        self.assertFalse(os.path.exists(os.path.join(self.cfg.runtime_dir, "fulfilment")))


class TestChain(FulfilmentCase):
    def test_strip_has_ten_steps_and_lights_up_during_the_run(self):
        p = self.pick(self.scan(), "SEAL-3300")
        ch = self.o.chain(p)
        self.assertEqual(len(ch), 10)
        self.assertEqual([c["state"] for c in ch], ["done", "done"] + ["pending"] * 8)
        seen = []
        orig = self.o._save_one

        def spy(x):
            if x["id"] == p["id"]:
                seen.append([c["state"] for c in fulfilment.chain(x)])
            return orig(x)
        self.o.executor.on_update = spy
        self.o.approve(p["id"], "bob", "", execute=True, dry_run=False)
        counts = [s.count("done") for s in seen]
        self.assertEqual(counts, sorted(counts))          # only ever lights up, never goes dark
        self.assertIn("active", [x for s in seen for x in s])
        self.assertEqual(seen[-1].count("done"), 10 - (1 if seen[-1][8] != "done" else 0))

    def test_console_serves_chain_and_pack_files_and_refuses_traversal(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        self.scan()
        pid = self.pick(self.o.proposals()["proposals"], "SEAL-3300")["id"]
        self.assertEqual(len(self.http.get(f"{base}/api/proposals/{pid}").json()["chain"]), 10)
        r = self.http.post(f"{base}/api/proposals/{pid}/approve", json={"approver": "carol", "reason": "go", "execute": True, "dry_run": False}).json()
        self.assertEqual(len(r["chain"]), 10)
        g = self.http.get(f"{base}/api/fulfilment/{pid}/label.pdf")
        self.assertEqual((g.status_code, g.headers["Content-Type"], g.content[:5]), (200, "application/pdf", b"%PDF-"))
        self.assertEqual(self.http.get(f"{base}/api/fulfilment/{pid}/email_origin_warehouse.eml").status_code, 200)
        self.assertEqual(self.http.get(f"{base}/api/fulfilment/{pid}/nope.pdf").status_code, 404)
        self.assertEqual(self.http.get(f"{base}/api/fulfilment/..%2f..%2fproposals.json").status_code, 404)
        html = self.http.get(base + "/").text
        self.assertIn("chain-strip", html)


if __name__ == "__main__":
    unittest.main()
