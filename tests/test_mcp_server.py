"""MCP server (mcp_server/server.py): JSON-RPC 2.0 over stdio per the Model Context Protocol, spoken to as a real subprocess against the mocks.
The server exposes read tools and one gated write tool, request_scan, which only queues a scan.

Run:  python -I -m pytest tests/test_mcp_server.py -q
"""
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from connectors_env import APIKEY, LAB, Lab  # noqa: E402

from connectors.scan_queue import ScanQueue, default_path  # noqa: E402

READ_TOOLS = ["list_proposals", "get_proposal", "material_lookup", "execution_trace", "value_summary", "connection_health"]


class Client:
    """Speaks newline-delimited JSON-RPC to a server subprocess, as an MCP client does."""

    def __init__(self, lab, extra_env=None):
        env = {**os.environ, "LAB_RUNTIME": lab.cfg.runtime_dir, "SAP_BASE_URL": lab.cfg.sap_base, "MAXIMO_BASE_URL": lab.cfg.maximo_base, "MAXIMO_APIKEY": APIKEY,
               "SUPPLIER_CATALOG_URL": "http://127.0.0.1:9", **(extra_env or {})}
        self.proc = subprocess.Popen([sys.executable, "-I", os.path.join(LAB, "mcp_server", "server.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env, text=True, encoding="utf-8", cwd=lab.tmp)
        self.next_id = 0
        self.lines = []

    def send_raw(self, text):
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()

    def read(self):
        line = self.proc.stdout.readline()
        self.lines.append(line)
        return json.loads(line)

    def request(self, method, params=None):
        self.next_id += 1
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.send_raw(json.dumps(msg))
        reply = self.read()
        assert reply["id"] == self.next_id, reply
        return reply

    def notify(self, method, params=None):
        self.send_raw(json.dumps({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})}))

    def call(self, name, **arguments):
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)
        err = self.proc.stderr.read()
        self.proc.stdout.close()
        self.proc.stderr.close()
        return err


class McpServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = Lab().start()
        props = cls.lab.orch.scan("test")["proposals"]
        cls.executed = next(p for p in props if p["type"] == "transfer" and p.get("actionable") and p.get("scope") == "intra_plant")
        cls.lab.orch.approve(cls.executed["id"], "planner.demo", "mcp test", execute=True, dry_run=False)
        cls.open = next(p for p in cls.lab.orch.proposals()["proposals"] if p["status"] in ("proposed", "auto_approvable") and p["id"] != cls.executed["id"])
        cls.c = Client(cls.lab)
        cls.init = cls.c.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "testclient", "version": "1.0"}})
        cls.c.notify("notifications/initialized")

    @classmethod
    def tearDownClass(cls):
        cls.err = cls.c.close()
        cls.lab.stop()

    def result(self, reply):
        self.assertNotIn("error", reply, reply)
        return reply["result"]

    def tool(self, name, **args):
        r = self.result(self.c.call(name, **args))
        self.assertFalse(r.get("isError"), r)
        self.assertEqual(json.loads(r["content"][0]["text"]), r["structuredContent"])
        return r["structuredContent"]

    # ---- protocol
    def test_initialize_negotiates_version_and_declares_tools(self):
        r = self.result(self.init)
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r["capabilities"])
        self.assertEqual(r["serverInfo"]["name"], "mro-parts-agent")
        self.assertIn("never approves", r["instructions"])
        self.assertEqual(self.init["jsonrpc"], "2.0")

    def test_unsupported_protocol_version_gets_the_servers_latest(self):
        c = Client(self.lab)
        try:
            r = self.result(c.request("initialize", {"protocolVersion": "1999-01-01", "capabilities": {}, "clientInfo": {"name": "old", "version": "0"}}))
            self.assertEqual(r["protocolVersion"], "2025-06-18")
        finally:
            c.close()

    def test_tools_list_is_the_read_tools_plus_the_one_gated_write(self):
        tools = self.result(self.c.request("tools/list"))["tools"]
        self.assertEqual([t["name"] for t in tools], READ_TOOLS + ["request_scan"])
        for t in tools:
            self.assertEqual(t["inputSchema"]["type"], "object", t["name"])
            self.assertTrue(t["description"], t["name"])
            self.assertIs(t["annotations"]["readOnlyHint"], t["name"] != "request_scan", t["name"])
        scan = next(t for t in tools if t["name"] == "request_scan")
        self.assertIs(scan["annotations"]["destructiveHint"], False)
        self.assertEqual(sorted(scan["inputSchema"]["required"]), ["confirm", "items", "reason"])
        for forbidden in ("approve", "reject", "execute"):
            self.assertFalse([t["name"] for t in tools if forbidden in t["name"]], forbidden)

    def test_ping(self):
        self.assertEqual(self.result(self.c.request("ping")), {})

    def test_unknown_method_is_32601(self):
        self.assertEqual(self.c.request("resources/subscribe")["error"]["code"], -32601)

    def test_malformed_json_is_32700_with_null_id(self):
        self.c.send_raw("{not json")
        reply = self.c.read()
        self.assertEqual((reply["error"]["code"], reply["id"]), (-32700, None))

    def test_non_request_is_32600(self):
        self.c.send_raw(json.dumps([1, 2]))
        self.assertEqual(self.c.read()["error"]["code"], -32600)
        self.c.send_raw(json.dumps({"jsonrpc": "2.0", "id": 77}))
        reply = self.c.read()
        self.assertEqual((reply["error"]["code"], reply["id"]), (-32600, 77))

    def test_notification_gets_no_reply(self):
        self.c.notify("notifications/initialized")
        self.assertEqual(self.result(self.c.request("ping")), {}, "the next reply is the ping's: the notification produced none")

    def test_tools_call_without_a_name_or_with_an_unknown_tool_is_32602(self):
        self.assertEqual(self.c.request("tools/call", {})["error"]["code"], -32602)
        self.assertEqual(self.c.request("tools/call", {"name": "approve_proposal", "arguments": {}})["error"]["code"], -32602)

    # ---- read tools
    def test_list_proposals_with_filters(self):
        d = self.tool("list_proposals")
        self.assertGreaterEqual(d["counts"]["total"], 2)
        row = next(p for p in d["proposals"] if p["id"] == self.executed["id"])
        self.assertEqual((row["status"], row["type"], row["item"]), ("executed", "transfer", self.executed["item"]))
        self.assertNotIn("execution", row, "list rows are summaries")
        only = self.tool("list_proposals", status="executed")["proposals"]
        self.assertTrue(only and all(p["status"] == "executed" for p in only))
        self.assertEqual(len(self.tool("list_proposals", limit=1)["proposals"]), 1)

    def test_get_proposal_and_unknown_proposal(self):
        d = self.tool("get_proposal", proposal_id=self.open["id"])
        self.assertEqual(d["proposal"]["id"], self.open["id"])
        self.assertIn("approval", d["proposal"])
        r = self.result(self.c.call("get_proposal", proposal_id="P-NOPE0000"))
        self.assertTrue(r["isError"])
        self.assertIn("Unknown proposal", r["content"][0]["text"])

    def test_material_lookup_by_text_returns_balances_stock_and_proposals(self):
        d = self.tool("material_lookup", query="6205 SKF")
        item = next(m for m in d["matches"] if m["itemnum"] == "BRG-6205")
        self.assertEqual(item["manufacturer"], "SKF")
        self.assertTrue(item["maximo_balances"])
        self.assertIn("storeroom", item["maximo_balances"][0])
        self.assertTrue(item["sap_stock"])
        self.assertLessEqual(len(d["matches"]), 10)
        self.assertEqual(self.tool("material_lookup", query="zzzz-no-such-part")["matches"], [])

    def test_execution_trace_has_steps_documents_and_audit_without_http_noise(self):
        d = self.tool("execution_trace", proposal_id=self.executed["id"])
        self.assertEqual(d["status"], "executed")
        steps = {s["step"] for s in d["steps"]}
        self.assertIn("SAP_311", steps)
        self.assertTrue(any(s.get("doc") and s["doc"].get("number") for s in d["steps"]))
        events = {e["event"] for e in d["audit"]}
        self.assertTrue({"execution_started", "execution_finished"} <= events)
        self.assertNotIn("http", events)
        with_http = self.tool("execution_trace", proposal_id=self.executed["id"], include_http=True)
        self.assertIn("http", {e["event"] for e in with_http["audit"]})
        self.assertNotIn(APIKEY, json.dumps(with_http))

    def test_value_summary(self):
        d = self.tool("value_summary")
        self.assertIn("categories", d)

    def test_connection_health_reports_every_connector_with_latency(self):
        d = self.tool("connection_health")
        rows = {c["name"]: c for c in d["connectors"]}
        self.assertTrue(rows["maximo_rest"]["healthy"] and rows["sap_odata"]["healthy"])
        self.assertFalse(rows["supplier_catalog"]["healthy"], "the catalog mock is not running in this test")
        self.assertIsInstance(rows["maximo_rest"]["latency_ms"], int)
        self.assertNotIn(APIKEY, json.dumps(d))

    # ---- the gated write
    def snapshot(self):
        rt = self.lab.cfg.runtime_dir
        return {f: open(os.path.join(rt, f), "rb").read() for f in ("proposals.json", "ledger.jsonl") if os.path.exists(os.path.join(rt, f))}

    def test_request_scan_requires_explicit_confirmation(self):
        r = self.result(self.c.call("request_scan", items=["BRG-6205"], reason="check bearings", confirm=False))
        self.assertTrue(r["isError"])
        self.assertIn("confirm", r["content"][0]["text"])
        r = self.result(self.c.call("request_scan", items=["BRG-6205"], reason="check bearings"))
        self.assertTrue(r["isError"])

    def test_request_scan_only_queues_and_is_idempotent_and_audited(self):
        before = self.snapshot()
        d = self.tool("request_scan", items=["brg-6205", "BLT-B68"], reason="Shutdown planning for D-110", confirm=True)
        self.assertEqual(d["scan"]["status"], "queued")
        self.assertEqual(d["scan"]["items"], ["BRG-6205", "BLT-B68"])
        self.assertEqual(d["scan"]["requested_by"], "mcp:testclient")
        self.assertIn("nothing was scanned", d["note"])
        again = self.tool("request_scan", items=["BRG-6205", "BLT-B68"], reason="Shutdown planning for D-110", confirm=True)
        self.assertEqual(again["scan"]["id"], d["scan"]["id"])
        self.assertTrue(again["scan"]["deduplicated"])
        queue = ScanQueue(default_path(self.lab.cfg.runtime_dir))
        self.assertIn(d["scan"]["id"], [e["id"] for e in queue.pending()])
        self.assertEqual(self.snapshot(), before, "queueing must not touch proposals or the ledger")
        audit = [e for e in self.lab.orch.audit.read(1000, event="scan_requested")]
        self.assertTrue(audit and audit[-1]["actor"] == "mcp:testclient" and audit[-1]["scan"] == d["scan"]["id"])

    def test_request_scan_after_a_drain_queues_again_and_is_audited_again(self):
        first = self.tool("request_scan", items=["FUS-30A"], reason="before the drain", confirm=True)["scan"]
        queue = ScanQueue(default_path(self.lab.cfg.runtime_dir))
        queue.drain(self.lab.orch, actor="test-worker")
        self.assertEqual(next(e for e in queue.all() if e["id"] == first["id"])["status"], "done")
        second = self.tool("request_scan", items=["FUS-30A"], reason="after the drain", confirm=True)["scan"]
        self.assertNotEqual(second["id"], first["id"])
        self.assertNotIn("deduplicated", second)
        rows = [e for e in self.lab.orch.audit.read(1000, event="scan_requested") if e["scan"] in (first["id"], second["id"])]
        self.assertEqual(len(rows), 2)

    def test_request_scan_validates_items(self):
        for items in ([], ["bad item!!"], "BRG-6205"):
            r = self.result(self.c.call("request_scan", items=items, reason="r", confirm=True))
            self.assertTrue(r["isError"], items)

    def test_read_only_mode_disables_request_scan(self):
        c = Client(self.lab, {"MRO_MCP_READ_ONLY": "1"})
        try:
            c.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "ro", "version": "1"}})
            self.assertNotIn("request_scan", [t["name"] for t in c.request("tools/list")["result"]["tools"]])
            self.assertEqual(c.call("request_scan", items=["A"], reason="r", confirm=True)["error"]["code"], -32602)
        finally:
            c.close()

    def test_stdout_carries_only_json_rpc(self):
        for line in self.c.lines:
            msg = json.loads(line)
            self.assertEqual(msg["jsonrpc"], "2.0")


if __name__ == "__main__":
    unittest.main()
