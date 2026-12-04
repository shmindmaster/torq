"""Email/Teams notification connector in draft-only mode, with its mock Graph mailbox.

Run:  python -I -m pytest tests/test_connectors_notifications.py -q
"""
import inspect
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from email import message_from_string

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
import requests  # noqa: E402

from agent.profile import Profile  # noqa: E402
from connectors import notifications  # noqa: E402
from connectors.base import ConnectorError  # noqa: E402
from connectors.mocks import graph_drafts  # noqa: E402
from connectors.notifications import NotificationConnector  # noqa: E402

TOKEN = "graph-draft-token-6H1V"
PROPOSAL = {"id": "P-1A2B3C4D", "type": "transfer", "scope": "cross_plant", "item": "BRG-6205", "description": "BRG 6205 2RS SKF FEED PUMP", "qty": 4.0, "uom": "EA",
            "value": 56.8, "criticality": "A", "status": "executed",
            "from": {"site": "BEDFORD", "plant": "1710", "sloc": "171A", "storeroom": "CENTRAL"}, "to": {"site": "NASHUA", "plant": "1720", "sloc": "172A", "storeroom": "NASH-MAIN"},
            "risk": {"wonum": "WO-10231", "level": "high"},
            "execution": {"steps": [{"step": "SAP_PO_CREATE", "status": "ok", "doc": {"number": "4500000017"}}, {"step": "SAP_GR_101", "status": "ok", "doc": {"number": "4900000004", "year": "2026"}},
                                    {"step": "MX_INVUSE_COMPLETE", "status": "ok", "doc": {"number": "1042"}}]}}


class Notifications(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="lab_notify_")
        cls.graph = graph_drafts.make_server(0, token=TOKEN)
        threading.Thread(target=cls.graph.serve_forever, daemon=True).start()
        cls.graph_url = f"http://127.0.0.1:{cls.graph.server_address[1]}"
        cls.http = requests.Session()
        cls.http.trust_env = False

    @classmethod
    def tearDownClass(cls):
        cls.graph.shutdown()
        cls.graph.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def make(self, graph=False):
        d = tempfile.mkdtemp(dir=self.tmp)
        return NotificationConnector(Profile(), d, proposal_lookup=lambda pid: PROPOSAL if pid == PROPOSAL["id"] else None,
                                     graph_url=self.graph_url if graph else None, graph_token=TOKEN if graph else None)

    def test_contract_and_there_is_no_send_operation(self):
        c = self.make()
        self.assertEqual(c.validate(), [])
        names = {o["name"] for g in c.capabilities().values() for o in g}
        self.assertEqual(names, {"preview_draft", "list_drafts", "get_draft", "save_draft", "discard_draft"})
        self.assertFalse([n for n in names if "send" in n])
        src = inspect.getsource(notifications)
        for forbidden in ("smtplib", "sendMail", "/send", "socket"):
            self.assertNotIn(forbidden, src)
        self.assertTrue(c.health().healthy)

    def test_proposal_awaiting_approval_goes_to_the_policy_approver(self):
        d = self.make().call("preview_draft", {"template": "proposal_awaiting_approval", "proposal": PROPOSAL["id"]}).data
        email, teams = d["email"], d["teams"]
        self.assertIn("Marcus Bell", email["to"][0])  # criticality A goes to the maintenance manager
        self.assertTrue(email["to"][0].endswith("@ostrander-chem.example>"))
        self.assertIn("P-1A2B3C4D", email["subject"])
        self.assertIn("BRG-6205", email["body"])
        self.assertIn("Pasadena Works", email["body"])
        self.assertFalse(email["sent"] or teams["sent"])
        self.assertEqual(teams["card"]["type"], "AdaptiveCard")
        self.assertIn("P-1A2B3C4D", json.dumps(teams["card"]))
        self.assertEqual(email["status"], "draft")

    def test_transfer_executed_lists_document_numbers(self):
        d = self.make().call("preview_draft", {"template": "transfer_executed", "proposal": PROPOSAL["id"], "channel": "email"}).data
        self.assertNotIn("teams", d)
        for doc in ("4500000017", "4900000004", "1042"):
            self.assertIn(doc, d["email"]["body"])
        self.assertGreaterEqual(len(d["recipients"]), 2)

    def test_work_order_alert_from_context(self):
        ctx = {"wonum": "WO-10231", "site": "BEDFORD", "items": ["BRG-6205"], "scan": "SQ-1A2B3C4D"}
        d = self.make().call("preview_draft", {"template": "work_order_alert", "context": ctx}).data
        self.assertIn("WO-10231", d["email"]["subject"])
        self.assertIn("SQ-1A2B3C4D", d["email"]["body"])

    def test_unknown_template_and_unknown_proposal_are_bad_params(self):
        c = self.make()
        for params in ({"template": "nope", "proposal": "P-1A2B3C4D"}, {"template": "transfer_executed", "proposal": "P-MISSING"}, {"template": "transfer_executed"}):
            with self.assertRaises(ConnectorError) as cm:
                c.call("preview_draft", params)
            self.assertEqual(cm.exception.message_class, "CONNECTOR")

    def test_save_draft_writes_json_and_unsent_eml_and_can_be_discarded(self):
        c = self.make()
        saved = c.call("save_draft", {"template": "proposal_awaiting_approval", "proposal": PROPOSAL["id"]}, allow_write=True).data
        did = saved["draft_id"]
        self.assertRegex(did, r"^ND-[0-9A-F]{8}$")
        eml = message_from_string(open(os.path.join(c.drafts_dir, f"{did}.eml"), encoding="utf-8").read())
        self.assertEqual(eml["X-Unsent"], "1")
        self.assertEqual(eml["X-Lab-Draft"], "DRAFT - NOT SENT")
        self.assertEqual([d["id"] for d in c.call("list_drafts").data["drafts"]], [did])
        got = c.call("get_draft", {"draft_id": did}).data["draft"]
        self.assertEqual((got["sent"], got["status"]), (False, "draft"))
        c.call("discard_draft", {"draft_id": did}, allow_write=True)
        self.assertEqual(c.call("list_drafts").data["drafts"], [])
        with self.assertRaises(ConnectorError):
            c.call("get_draft", {"draft_id": did})

    def test_draft_id_cannot_escape_the_drafts_folder(self):
        with self.assertRaises(ConnectorError):
            self.make().call("get_draft", {"draft_id": "../../etc/passwd"})

    def test_graph_mailbox_receives_a_draft_and_refuses_to_send(self):
        c = self.make(graph=True)
        saved = c.call("save_draft", {"template": "transfer_executed", "proposal": PROPOSAL["id"], "channel": "email"}, allow_write=True).data
        self.assertTrue(saved["mailbox_draft_id"])
        box = self.http.get(self.graph_url + "/v1.0/me/mailFolders/drafts/messages", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10).json()["value"]
        self.assertEqual(len(box), 1)
        self.assertTrue(box[0]["isDraft"])
        self.assertIn("4900000004", box[0]["body"]["content"])
        for path in ("/v1.0/me/sendMail", f"/v1.0/me/messages/{box[0]['id']}/send"):
            r = self.http.post(self.graph_url + path, json={}, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10)
            self.assertEqual(r.status_code, 403, path)
        self.assertIn("draft-only", r.json()["error"]["message"])
        self.assertEqual(c.call("discard_draft", {"draft_id": saved["draft_id"]}, allow_write=True).data["mailbox_deleted"], True)
        self.assertEqual(self.http.get(self.graph_url + "/v1.0/me/mailFolders/drafts/messages", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10).json()["value"], [])

    def test_graph_failure_keeps_the_local_draft_and_reports_it(self):
        bad = NotificationConnector(Profile(), tempfile.mkdtemp(dir=self.tmp), proposal_lookup=lambda pid: PROPOSAL, graph_url=self.graph_url, graph_token="wrong")
        saved = bad.call("save_draft", {"template": "transfer_executed", "proposal": PROPOSAL["id"]}, allow_write=True).data
        self.assertIsNone(saved["mailbox_draft_id"])
        self.assertIn("401", saved["mailbox_error"])
        self.assertTrue(bad.call("list_drafts").data["drafts"])


if __name__ == "__main__":
    unittest.main()
