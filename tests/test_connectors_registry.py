"""Registry: builds every connector from an Orchestrator, reports capabilities with masked samples, runs health checks and read-only test calls.

Run:  python -I -m pytest tests/test_connectors_registry.py -q
"""
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from connectors_env import APIKEY, Lab  # noqa: E402

from connectors import masking  # noqa: E402
from connectors.base import ConnectorError  # noqa: E402
from connectors.mocks import maximo_events, supplier_catalog  # noqa: E402
from connectors.registry import build  # noqa: E402

CATALOG_KEY = "registry-catalog-key-8R2N"
WEBHOOK_SECRET = "registry-webhook-secret-3L9D"


class Masking(unittest.TestCase):
    def test_header_and_body_secrets_are_masked_to_the_last_four(self):
        out = masking.mask({"headers": {"X-Api-Key": "supersecretvalue1234", "Authorization": "Basic dXNlcjpwYXNzd29yZA==", "X-Maximo-Signature": "sha256=abcdef0123456789",
                                        "Accept": "application/json"}, "body": {"password": "hunter2hunter2", "material": "BLT-B68"}})
        self.assertEqual(out["headers"]["X-Api-Key"], "••••1234")
        self.assertEqual(out["headers"]["Authorization"], "Basic ****")
        self.assertTrue(out["headers"]["X-Maximo-Signature"].startswith("••••"))
        self.assertEqual(out["headers"]["Accept"], "application/json")
        self.assertEqual(out["body"], {"password": "••••ter2", "material": "BLT-B68"})

    def test_raw_text_credentials_are_masked(self):
        self.assertNotIn("abcdef987654", masking.mask("call with apikey=abcdef987654 now"))


class MaskingReview(unittest.TestCase):
    def test_basic_credentials_show_no_characters_at_all(self):
        out = masking.mask({"Authorization": "Basic dXNlcjpwYXNzd29yZA=="})
        self.assertEqual(out["Authorization"], "Basic ****")
        text = masking.mask("curl -H 'Authorization: Basic dXNlcjpwYXNzd29yZA==' http://x")
        self.assertNotIn("ZA==", text)
        self.assertNotIn("dXNl", text)
        self.assertIn("Basic ****", text)

    def test_hosts_and_ips_are_scrubbed_from_error_and_health_text(self):
        from connectors.base import ConnectorError, scrub
        raw = "HTTPConnectionPool(host='sap.internal.example', port=44301): Max retries exceeded with url: /sap/x (Caused by NewConnectionError('10.20.30.40'))"
        out = scrub(raw)
        for leak in ("sap.internal.example", "10.20.30.40"):
            self.assertNotIn(leak, out)
        self.assertIn("port=44301", out)
        self.assertNotIn("127.0.0.1", scrub("GET https://127.0.0.1:8702/sap failed"))
        self.assertNotIn("maximo.example.test", ConnectorError("MAXIMO", "NETWORK", "UNREACHABLE", "cannot reach https://maximo.example.test/maximo/api").message)

    def test_unreachable_system_error_and_health_text_carry_no_host(self):
        from agent.clients import Maximo
        from agent.config import Config
        from agent.store import Audit
        from connectors.maximo import MaximoRestConnector
        import tempfile
        rt = tempfile.mkdtemp()
        dead = Maximo(Config(maximo_base="http://127.0.0.1:9", maximo_apikey="k", runtime_dir=rt), Audit(os.path.join(rt, "a.jsonl")))
        h = MaximoRestConnector(dead).health()
        self.assertFalse(h.healthy)
        self.assertNotIn("127.0.0.1", json.dumps(h.as_dict()))
        self.assertEqual(h.last_error["message_number"], "UNREACHABLE")


class WebhookSecret(unittest.TestCase):
    """The webhook secret fails closed: the public mock secret is used only when Maximo itself is the mock."""

    @staticmethod
    def stub(maximo_mode):
        import types
        cfg = types.SimpleNamespace(runtime_dir=tempfile_dir(), profile=None, mode=lambda system: maximo_mode if system == "maximo" else "mock")
        return types.SimpleNamespace(cfg=cfg, maximo=None, sap=None, store=None)

    def test_maximo_connector_may_use_the_mock_secret(self):
        reg = build(self.stub("mock"), env={})
        self.assertEqual(reg.webhook.secret, maximo_events.MOCK_SECRET)

    def test_real_maximo_without_a_secret_has_none_and_refuses_events(self):
        reg = build(self.stub("real"), env={})
        self.assertIsNone(reg.webhook.secret)
        body = json.dumps(maximo_events.build_event("WO-1", materials=["A"])).encode()
        self.assertEqual(reg.webhook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(maximo_events.MOCK_SECRET, body)}, body)[0], 503)

    def test_real_maximo_with_a_secret_uses_it(self):
        self.assertEqual(build(self.stub("real"), env={"MAXIMO_WEBHOOK_SECRET": "s3cret-value"}).webhook.secret, "s3cret-value")


def tempfile_dir():
    import tempfile
    return tempfile.mkdtemp(prefix="lab_secret_")


class Registry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = Lab().start()
        cls.catalog = supplier_catalog.make_server(0, api_key=CATALOG_KEY)
        threading.Thread(target=cls.catalog.serve_forever, daemon=True).start()
        env = {"SUPPLIER_CATALOG_URL": f"http://127.0.0.1:{cls.catalog.server_address[1]}", "SUPPLIER_CATALOG_APIKEY": CATALOG_KEY, "MAXIMO_WEBHOOK_SECRET": WEBHOOK_SECRET}
        cls.reg = build(cls.lab.orch, env=env)

    @classmethod
    def tearDownClass(cls):
        cls.catalog.shutdown()
        cls.catalog.server_close()
        cls.lab.stop()

    def test_every_connector_is_registered_and_meets_the_contract(self):
        self.assertEqual(self.reg.names(), ["sap_odata", "sap_rfc", "maximo_rest", "supplier_catalog", "maximo_webhook", "notifications"])
        for name in self.reg.names():
            self.assertEqual(self.reg.get(name).validate(), [], name)

    def test_describe_lists_capability_groups_and_samples_for_every_operation(self):
        rows = {c["name"]: c for c in self.reg.describe()}
        self.assertEqual(set(rows["maximo_rest"]["capabilities"]), {"triggers", "reads", "writes", "reversals"})
        for c in rows.values():
            for group, ops in c["capabilities"].items():
                for op in ops:
                    self.assertIn("request", c["samples"][op["name"]], f"{c['name']}.{op['name']} has no sample")
                    self.assertIn("response", c["samples"][op["name"]])

    def test_no_credential_survives_in_the_described_samples(self):
        blob = json.dumps(self.reg.describe(), ensure_ascii=False)
        cfg = self.lab.cfg
        for secret in (APIKEY, CATALOG_KEY, WEBHOOK_SECRET):  # the mock SAP password is the word "mock", checked below through its Basic header
            self.assertNotIn(secret, blob)
        import base64
        self.assertNotIn(base64.b64encode(f"{cfg.sap_user}:{cfg.sap_password}".encode()).decode(), blob)
        self.assertIn("••••" + APIKEY[-4:], blob, "the masked form keeps the last four characters")

    def test_health_all_has_latency_and_structured_errors(self):
        h = self.reg.health_all()
        self.assertEqual(set(h), set(self.reg.names()))
        self.assertTrue(all(v["healthy"] for v in h.values()), {k: v["detail"] for k, v in h.items() if not v["healthy"]})
        self.assertTrue(all(isinstance(v["latency_ms"], int) for v in h.values()))

    def test_unreachable_catalog_shows_in_health_with_a_retryable_error(self):
        reg = build(self.lab.orch, env={"SUPPLIER_CATALOG_URL": "http://127.0.0.1:9", "SUPPLIER_CATALOG_APIKEY": "x", "MAXIMO_WEBHOOK_SECRET": WEBHOOK_SECRET})
        h = reg.health_all()["supplier_catalog"]
        self.assertFalse(h["healthy"])
        self.assertTrue(h["last_error"]["retryable"])

    def test_test_call_runs_reads_only_and_returns_request_response_and_latency(self):
        r = self.reg.test_call("supplier_catalog", "price_availability", {"mpn": "6205-2RSH", "qty": 2})
        self.assertTrue(r["ok"])
        self.assertEqual(r["response"]["mpn"], "6205-2RSH")
        self.assertIsInstance(r["latency_ms"], int)
        self.assertEqual(r["request"]["operation"], "price_availability")
        for name, op in (("maximo_rest", "create_invuse_transfer"), ("sap_odata", "post_transfer_311"), ("maximo_webhook", "workorder_approved"), ("notifications", "save_draft")):
            with self.assertRaises(ConnectorError) as cm:
                self.reg.test_call(name, op, {})
            self.assertEqual(cm.exception.message_number, "READ_ONLY", f"{name}.{op}")

    def test_test_call_error_is_returned_structured_not_raised(self):
        r = self.reg.test_call("maximo_rest", "query_records", {"object_structure": "nothing"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"]["message_class"], "BMXAA")

    def test_test_call_masks_the_response_too(self):
        r = self.reg.test_call("maximo_rest", "query_records", {"object_structure": "mxapiitem", "where": 'itemnum="BLT-B68"'})
        self.assertTrue(r["ok"])
        self.assertNotIn(APIKEY, json.dumps(r))


if __name__ == "__main__":
    unittest.main()
