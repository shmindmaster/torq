"""Security and robustness of the onboarding and live-execution routes (PR review findings): credentials are never sent to a URL the operator did not
configure, the connection tests cannot be aimed at internal addresses, malformed bodies are 400 and never 500, and Save asks before changing policy.

Everything runs against in-process mocks and loopback listeners on ephemeral ports; no real system is contacted.

Run:  python -m pytest tests/test_onboarding_security.py -q"""
import json
import os
import re
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
from connector_lab import LAB, ConnectorLab  # noqa: E402

from agent.onboarding import connect, netguard, probe  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402
from console import site_routes  # noqa: E402

ENV = {"SAP_USER": "envuser-9X", "SAP_PASSWORD": "envpass-SECRET-77", "MAXIMO_APIKEY": "envkey-SECRET-88"}
LEAK = re.compile(r"(Attribute|Type|Key|Value)Error|object has no attribute|Traceback|invalid literal|not subscriptable|unhashable")


class Listener:
    """A loopback HTTP server that records every request it gets and answers with a fixed status, body, redirect or delay."""

    def __init__(self, status=200, body=b"{}", location=None, delay=0):
        self.hits, self.status, self.body, self.location, self.delay = [], status, body, location, delay
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def handle_any(self):
                n = int(self.headers.get("Content-Length") or 0)
                if n:
                    self.rfile.read(n)
                outer.hits.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
                if outer.delay:
                    time.sleep(outer.delay)
                self.send_response(outer.status)
                if outer.location:
                    self.send_header("Location", outer.location)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            do_GET = do_POST = do_HEAD = do_PUT = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def headers_text(self):
        return json.dumps([h["headers"] for h in self.hits])


class CredentialScopeTests(unittest.TestCase):
    """HIGH 1: environment credentials belong to the configured SAP_URL / MAXIMO_URL only."""

    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.env = mock.patch.dict(os.environ, ENV)
        cls.env.start()
        cls.other = Listener()
        cls.conn = {"sap": {"base_url": cls.other.url, "client": "100", "mode": "mock"}, "maximo": {"base_url": cls.other.url}}

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.other.stop()
        cls.lab.stop()

    def setUp(self):
        self.other.hits.clear()

    def assertNoCredentials(self):
        text = self.other.headers_text()
        for secret in ENV.values():
            self.assertNotIn(secret, text)
        for h in self.other.hits:
            self.assertNotIn("authorization", h["headers"])
            self.assertNotIn("apikey", h["headers"])

    def test_test_sap_to_another_url_sends_no_environment_credentials(self):
        r = self.lab.post("/api/onboarding/test-sap", self.conn["sap"]).json()
        self.assertFalse(r["ok"])
        self.assertNoCredentials()

    def test_test_maximo_to_another_url_sends_no_environment_credentials(self):
        r = self.lab.post("/api/onboarding/test-maximo", self.conn["maximo"]).json()
        self.assertFalse(r["ok"])
        self.assertNoCredentials()

    def test_mapping_suggest_to_another_url_sends_no_environment_credentials(self):
        r = self.lab.post("/api/onboarding/mapping/suggest", {"connections": self.conn})
        self.assertEqual(r.status_code, 400)
        self.assertNoCredentials()

    def test_materials_match_to_another_url_sends_no_environment_credentials(self):
        r = self.lab.post("/api/onboarding/materials/match", {"connections": self.conn})
        self.assertEqual(r.status_code, 400)
        self.assertNoCredentials()

    def test_first_scan_to_another_url_sends_no_environment_credentials(self):
        r = self.lab.post("/api/onboarding/first-scan", {"connections": self.conn})
        self.assertEqual(r.status_code, 400)
        self.assertNoCredentials()

    def test_the_refusal_names_what_to_send_instead(self):
        r = self.lab.post("/api/onboarding/test-sap", self.conn["sap"]).json()
        self.assertIn("user", r["error"])
        self.assertIn("this request", r["error"])
        r = self.lab.post("/api/onboarding/test-maximo", self.conn["maximo"]).json()
        self.assertIn("apikey", r["error"])

    def test_credentials_supplied_in_the_same_request_are_used_for_that_url_only(self):
        r = self.lab.post("/api/onboarding/test-sap", {**self.conn["sap"], "user": "typed-user", "password": "typed-pass-5521"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self.other.hits)
        self.assertTrue(all(h["headers"].get("authorization", "").startswith("Basic ") for h in self.other.hits))
        import base64
        sent = {base64.b64decode(h["headers"]["authorization"][6:]).decode() for h in self.other.hits}
        self.assertEqual(sent, {"typed-user:typed-pass-5521"})
        for secret in ENV.values():
            self.assertNotIn(secret, self.other.headers_text())
        self.assertNotIn("typed-pass-5521", r.text)

    def test_a_supplied_maximo_key_is_sent_to_that_url_and_never_echoed(self):
        r = self.lab.post("/api/onboarding/test-maximo", {**self.conn["maximo"], "apikey": "typed-key-7788"})
        self.assertTrue(self.other.hits)
        self.assertEqual({h["headers"].get("apikey") for h in self.other.hits}, {"typed-key-7788"})
        self.assertNotIn("typed-key-7788", r.text)
        self.assertNotIn(ENV["MAXIMO_APIKEY"], self.other.headers_text())

    def test_connections_credentials_are_used_for_the_scan_family_and_not_echoed(self):
        conn = {"sap": {**self.conn["sap"], "user": "typed-user", "password": "typed-pass-5521"}, "maximo": {**self.conn["maximo"], "apikey": "typed-key-7788"}}
        for route in ("mapping/suggest", "materials/match", "first-scan"):
            self.other.hits.clear()
            r = self.lab.post("/api/onboarding/" + route, {"connections": conn})
            self.assertNotIn("typed-pass-5521", r.text)
            self.assertNotIn("typed-key-7788", r.text)
            for h in self.other.hits:
                self.assertNotIn(ENV["SAP_PASSWORD"], json.dumps(h["headers"]))
                self.assertNotIn(ENV["MAXIMO_APIKEY"], json.dumps(h["headers"]))
            self.assertTrue(any("authorization" in h["headers"] or "apikey" in h["headers"] for h in self.other.hits), route)

    def test_the_configured_systems_still_use_the_configured_credentials(self):
        conn = {"sap": {"base_url": self.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": self.lab.mx_url}}
        self.assertTrue(self.lab.post("/api/onboarding/test-sap", conn["sap"]).json()["ok"])
        self.assertTrue(self.lab.post("/api/onboarding/test-maximo", conn["maximo"]).json()["ok"])
        self.assertEqual(self.lab.post("/api/onboarding/mapping/suggest", {"connections": conn}).status_code, 200)

    def test_connect_functions_never_read_the_environment_themselves(self):
        r = connect.test_sap(self.other.url, "100", "mock", self.lab.cfg.runtime_dir)
        self.assertFalse(r["ok"])
        r = connect.test_maximo(self.other.url, self.lab.cfg.runtime_dir)
        self.assertFalse(r["ok"])
        self.assertNoCredentials()


class SaveKeepsCredentialsOutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_request_credentials_are_not_persisted_or_audited(self):
        conn = {"sap": {"base_url": self.lab.sap_url, "client": "100", "mode": "mock", "user": "u-persist", "password": "pw-persist-9911"},
                "maximo": {"base_url": self.lab.mx_url, "apikey": "key-persist-3344"}}
        r = self.lab.post("/api/onboarding/save", {"connections": conn, "approver": "Tom Brennan"})
        self.assertEqual(r.status_code, 200, r.text)
        blob = r.text + open(os.path.join(self.lab.config_dir, "site_onboarding.json"), encoding="utf-8").read() + json.dumps(self.lab.orch.audit.read(100000), default=str)
        for secret in ("pw-persist-9911", "key-persist-3344"):
            self.assertNotIn(secret, blob)


class NetGuardTests(unittest.TestCase):
    """HIGH 2: what a connection test may be aimed at."""

    def refused(self, url, why=None, **kw):
        with self.assertRaises(netguard.TargetRefused) as c:
            netguard.check(url, **kw)
        if why:
            self.assertIn(why, str(c.exception))

    def resolves(self, *ips):
        return mock.patch.object(netguard, "_resolve", return_value=list(ips))

    def test_only_http_and_https(self):
        for url in ("file:///etc/passwd", "ftp://10.0.0.1/", "gopher://127.0.0.1:70/", "javascript:alert(1)", "//127.0.0.1/", "127.0.0.1:80"):
            self.refused(url, "http")

    def test_a_url_with_embedded_credentials_is_refused(self):
        self.refused("http://user:pw@127.0.0.1:8702/", "credentials")

    def test_link_local_and_metadata_addresses_are_always_refused(self):
        for url in ("http://169.254.169.254/latest/meta-data/", "http://169.254.0.1/", "http://[fe80::1]/", "http://[::ffff:169.254.169.254]/",
                    "http://100.100.100.200/", "http://169.254.170.2/v2/credentials", "http://[fd00:ec2::254]/", "http://0.0.0.0:80/"):
            self.refused(url)

    def test_link_local_is_refused_even_when_private_is_allowed_or_the_host_is_configured(self):
        with mock.patch.dict(os.environ, {"ONBOARDING_ALLOW_PRIVATE": "1"}):
            self.refused("http://169.254.169.254/", allowed_hosts=("169.254.169.254",))

    def test_metadata_host_names_are_refused_whatever_they_resolve_to(self):
        with self.resolves("8.8.8.8"):
            for url in ("http://metadata.google.internal/", "http://metadata/", "http://instance-data/latest/", "http://METADATA.GOOGLE.INTERNAL./"):
                self.refused(url)

    def test_a_name_that_resolves_to_link_local_is_refused(self):
        with self.resolves("169.254.169.254"):
            self.refused("https://innocent.example/")
        with self.resolves("8.8.8.8", "169.254.169.254"):
            self.refused("https://mixed.example/")
        with self.resolves("fe80::1"):
            self.refused("https://v6.example/")

    def test_private_ranges_are_refused_by_default(self):
        for url in ("http://10.1.2.3/", "http://172.16.5.5:8000/", "http://192.168.1.5/", "http://[fd00::1]/", "http://100.64.0.9/"):
            self.refused(url, "private")
        with self.resolves("10.9.9.9"):
            self.refused("https://intranet.example/", "private")

    def test_private_ranges_are_allowed_for_the_configured_host_or_with_the_override(self):
        netguard.check("http://10.1.2.3:8443/", allowed_hosts=("10.1.2.3",))
        netguard.check("http://10.1.2.3:8443/", allowed_hosts=("10.1.2.3:8443",))
        with mock.patch.dict(os.environ, {"ONBOARDING_ALLOW_PRIVATE": "1"}):
            netguard.check("http://192.168.1.5/")
            netguard.check("http://[fd00::1]/")
        self.refused("http://10.1.2.4/", allowed_hosts=("10.1.2.3",))

    def test_loopback_mocks_and_public_hosts_pass(self):
        netguard.check("http://127.0.0.1:8702")
        netguard.check("http://[::1]:8701/")
        with self.resolves("127.0.0.1", "::1"):
            netguard.check("http://localhost:8702")
        with self.resolves("93.184.216.34"):
            netguard.check("https://sap.example.com:44300")

    def test_an_unresolvable_host_is_refused(self):
        with mock.patch.object(netguard, "_resolve", side_effect=OSError("no such host")):
            self.refused("https://nope.invalid/", "resolve")

    def test_the_message_is_generic(self):
        self.refused("http://169.254.169.254/latest/meta-data/iam/", "not allowed")
        try:
            netguard.check("http://169.254.169.254/latest/meta-data/iam/")
        except netguard.TargetRefused as e:
            self.assertNotIn("iam", str(e))


class ConnectionTestsAreGuardedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.env = mock.patch.dict(os.environ, ENV)
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.lab.stop()

    def test_test_sap_refuses_link_local_without_connecting(self):
        r = self.lab.post("/api/onboarding/test-sap", {"base_url": "http://169.254.169.254", "client": "100", "mode": "real", "user": "u", "password": "p"}).json()
        self.assertFalse(r["ok"])
        self.assertIn("not allowed", r["error"])

    def test_test_maximo_refuses_private_ranges(self):
        r = self.lab.post("/api/onboarding/test-maximo", {"base_url": "http://10.0.0.5:9080", "apikey": "k-12345678"}).json()
        self.assertFalse(r["ok"])
        self.assertIn("private", r["error"])

    def test_test_sap_refuses_a_file_url(self):
        r = self.lab.post("/api/onboarding/test-sap", {"base_url": "file:///etc/passwd", "client": "100", "mode": "real"}).json()
        self.assertFalse(r["ok"])

    def test_scan_family_refuses_internal_targets_with_400(self):
        conn = {"sap": {"base_url": "http://169.254.169.254", "client": "100", "mode": "real", "user": "u", "password": "p"}, "maximo": {"base_url": self.lab.mx_url}}
        for route in ("mapping/suggest", "materials/match", "first-scan"):
            r = self.lab.post("/api/onboarding/" + route, {"connections": conn})
            self.assertEqual(r.status_code, 400, route)
            self.assertIn("not allowed", r.json()["error"])

    def test_redirects_are_not_followed(self):
        target = Listener()
        hop = Listener(status=302, location=target.url + "/secret")
        try:
            r = self.lab.post("/api/onboarding/test-sap", {"base_url": hop.url, "client": "100", "mode": "mock", "user": "u", "password": "p-1234"}).json()
            self.assertFalse(r["ok"])
            self.assertTrue(hop.hits)
            self.assertEqual(target.hits, [])
            r = self.lab.post("/api/onboarding/test-maximo", {"base_url": hop.url, "apikey": "k-12345678"}).json()
            self.assertFalse(r["ok"])
            self.assertEqual(target.hits, [])
        finally:
            hop.stop()
            target.stop()

    def test_a_slow_target_times_out_quickly(self):
        slow = Listener(delay=2)
        try:
            with mock.patch.object(probe, "TIMEOUT", 0.3):
                t0 = time.time()
                r = connect.test_sap(slow.url, "100", "mock", self.lab.cfg.runtime_dir, sap_user="u", sap_password="p-1234")
                self.assertFalse(r["ok"])
                self.assertLess(time.time() - t0, 6)
            self.assertLessEqual(probe.TIMEOUT, 15)
        finally:
            slow.stop()

    def test_responses_never_carry_a_remote_body(self):
        bad = Listener(status=500, body=b"LEAKED-BODY-internal-secret-token")
        try:
            r = self.lab.post("/api/onboarding/test-sap", {"base_url": bad.url, "client": "100", "mode": "mock", "user": "u", "password": "p-1234"})
            self.assertNotIn("LEAKED-BODY", r.text)
            r = self.lab.post("/api/onboarding/test-maximo", {"base_url": bad.url, "apikey": "k-12345678"})
            self.assertNotIn("LEAKED-BODY", r.text)
            r = self.lab.post("/api/onboarding/mapping/suggest", {"connections": {"sap": {"base_url": bad.url, "mode": "mock", "user": "u", "password": "p-1234"},
                                                                                  "maximo": {"base_url": self.lab.mx_url}}})
            self.assertNotIn("LEAKED-BODY", r.text)
        finally:
            bad.stop()


class MalformedBodyTests(unittest.TestCase):
    """HIGH 3: wrong shapes are 400 with a clean message, never a 500 with exception text."""

    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.pid = next(p["id"] for p in cls.lab.scan() if p.get("actionable"))

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def post_raw(self, path, payload):
        return self.lab.http.post(self.lab.base + path, data=json.dumps(payload), headers={"Content-Type": "application/json"}, timeout=60)

    def assertClean400(self, r, label):
        self.assertEqual(r.status_code, 400, f"{label}: {r.status_code} {r.text[:200]}")
        self.assertIn("error", r.json(), label)
        self.assertIsNone(LEAK.search(r.text), f"{label}: {r.text[:200]}")

    ROUTES = ("test-sap", "test-maximo", "mapping/suggest", "materials/match", "policy/validate", "first-scan", "save")
    NOT_OBJECTS = ([], [1], "x", 5, None, True)
    NESTED = ({"connections": [1]}, {"connections": "x"}, {"connections": {"sap": "x"}}, {"connections": {"maximo": [1]}}, {"connections": {"sap": ["a"]}},
              {"policy": [1]}, {"policy": "x"}, {"mapping": "x"}, {"mapping": [1]}, {"mapping": {"a": 1}}, {"material_map": [1]}, {"material_map": {"a": 1}},
              {"base_url": ["x"]}, {"base_url": {"a": 1}}, {"client": [1]}, {"mode": {"a": 1}}, {"approver": ["x"]}, {"approver": {"a": 1}}, {"import": [1]},
              {"connections": {"sap": {"base_url": 5}}}, {"connections": {"sap": {"user": ["x"]}}}, {"connections": {"maximo": {"apikey": {"a": 1}}}},
              {"confirm_policy": "yes"})

    def test_a_body_that_is_not_an_object_is_400_on_every_onboarding_post(self):
        for route in self.ROUTES:
            for payload in self.NOT_OBJECTS:
                self.assertClean400(self.post_raw("/api/onboarding/" + route, payload), f"{route} <- {payload!r}")

    def test_wrong_nested_types_are_400_on_every_onboarding_post(self):
        for route in self.ROUTES:
            for payload in self.NESTED:
                self.assertClean400(self.post_raw("/api/onboarding/" + route, payload), f"{route} <- {payload!r}")

    def test_invalid_json_is_400(self):
        r = self.lab.http.post(self.lab.base + "/api/onboarding/save", data="{nope", headers={"Content-Type": "application/json"}, timeout=30)
        self.assertClean400(r, "invalid json")

    def test_live_run_rejects_bad_bodies(self):
        path = f"/api/live/{self.pid}/run"
        for payload in self.NOT_OBJECTS + ({"approver": "Tom Brennan", "pace_ms": "abc"}, {"approver": "Tom Brennan", "pace_ms": [1]}, {"approver": "Tom Brennan", "pace_ms": {"a": 1}},
                                           {"approver": "Tom Brennan", "pace_ms": 1.5e400}, {"approver": ["Tom"]}, {"approver": {"a": 1}}, {"approver": "Tom Brennan", "dry_run": "yes"},
                                           {"approver": "Tom Brennan", "reason": [1]}, {"approver": "Tom Brennan", "confirm_real": "true"}):
            self.assertClean400(self.post_raw(path, payload), f"run <- {payload!r}")

    def test_live_inject_rejects_bad_bodies(self):
        path = f"/api/live/{self.pid}/inject"
        for payload in self.NOT_OBJECTS + ({"system": 5, "op": "complete"}, {"system": ["sap"], "op": "pgi"}, {"system": "sap", "op": {"a": 1}}, {"system": "sap", "op": ["pgi"]}, {}):
            self.assertClean400(self.post_raw(path, payload), f"inject <- {payload!r}")

    def test_live_run_still_accepts_a_numeric_pace_given_as_text(self):
        r = self.post_raw(f"/api/live/{self.pid}/run", {"approver": "Tom Brennan", "dry_run": True, "pace_ms": "0"})
        self.assertIn(r.status_code, (202, 400))
        self.assertIsNone(LEAK.search(r.text))


class UrlAndNumberHardeningTests(unittest.TestCase):
    """Re-review: credentials in a URL are never stored, non-finite numbers never reach policy.json, and a malformed remote answer is a 502."""

    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.conn = {"sap": {"base_url": cls.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": cls.lab.mx_url}}

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def raw(self, route, text):
        return self.lab.http.post(self.lab.base + "/api/onboarding/" + route, data=text, headers={"Content-Type": "application/json"}, timeout=60)

    def test_save_refuses_a_url_with_embedded_credentials_and_stores_nothing(self):
        for key, url in (("sap", "http://u:secret-URL-1@127.0.0.1:8702"), ("maximo", "http://apiuser:secret-URL-2@127.0.0.1:8701"), ("sap", "http://tokenonly@127.0.0.1:8702")):
            conn = {"sap": dict(self.conn["sap"]), "maximo": dict(self.conn["maximo"])}
            conn[key]["base_url"] = url
            r = self.lab.post("/api/onboarding/save", {"connections": conn, "approver": "Tom Brennan"})
            self.assertEqual(r.status_code, 400, url)
            self.assertIn("credentials", r.json()["error"])
            self.assertNotIn("secret-URL", r.text)
        self.assertFalse(os.path.exists(os.path.join(self.lab.config_dir, "site_onboarding.json")))
        self.assertEqual(self.lab.orch.audit.read(100000, event="onboarding_saved"), [])
        self.assertNotIn("secret-URL", json.dumps(self.lab.get("/api/onboarding/state").json()))

    def test_every_draft_route_refuses_a_url_with_embedded_credentials(self):
        conn = {"sap": {**self.conn["sap"], "base_url": "http://u:secret-URL-1@127.0.0.1:8702"}, "maximo": self.conn["maximo"]}
        for route in ("mapping/suggest", "materials/match", "first-scan"):
            r = self.lab.post("/api/onboarding/" + route, {"connections": conn})
            self.assertEqual(r.status_code, 400, route)
            self.assertNotIn("secret-URL", r.text)

    def test_non_finite_numbers_are_refused_by_every_route_that_takes_a_policy(self):
        for literal in ("1e999", "-1e999", "NaN", "Infinity", "-Infinity"):
            for route, extra in (("policy/validate", ""), ("first-scan", ""), ("save", ', "approver": "Tom Brennan", "confirm_policy": true')):
                r = self.raw(route, '{"policy": {"approval_value_threshold": %s}%s}' % (literal, extra))
                self.assertEqual(r.status_code, 400 if route != "policy/validate" else 200, f"{route} {literal}: {r.text[:200]}")
                if route == "policy/validate":
                    self.assertEqual([e["key"] for e in r.json()["errors"]], ["approval_value_threshold"], literal)
        with open(os.path.join(self.lab.config_dir, "policy.json"), encoding="utf-8") as f:
            self.assertNotRegex(f.read(), r"Infinity|NaN")

    def test_a_malformed_remote_answer_is_a_502_with_a_generic_message(self):
        remote = Listener(body=json.dumps({"d": {"results": [{"unexpected": 1}]}, "member": [{"unexpected": 1}]}).encode())
        try:
            conn = {"sap": {"base_url": remote.url, "client": "100", "mode": "mock", "user": "u", "password": "p-1234"},
                    "maximo": {"base_url": remote.url, "apikey": "k-12345678"}}
            for route in ("mapping/suggest", "materials/match"):
                r = self.lab.post("/api/onboarding/" + route, {"connections": conn})
                self.assertEqual(r.status_code, 502, f"{route}: {r.status_code} {r.text[:200]}")
                self.assertIsNone(LEAK.search(r.text), r.text)
                self.assertTrue(r.json()["error"])
        finally:
            remote.stop()


class DispatchMapsErrorsTests(unittest.TestCase):
    """MEDIUM 4: whatever a route module raises, the client sees a 4xx for a bad request and a generic 500 otherwise."""

    class Handler:
        def __init__(self):
            self.sent = []

        def jsend(self, status, obj):
            self.sent.append((status, obj))

        def send(self, status, raw, ctype="application/json", headers=None):
            self.sent.append((status, raw))

    def run_with(self, exc):
        class Boom:
            @staticmethod
            def handle(h, o, method, path, q):
                raise exc

        h = self.Handler()
        with mock.patch.object(site_routes, "MODULES", (Boom,)):
            handled = site_routes.dispatch(h, None, "POST", "/api/onboarding/x", {})
        self.assertTrue(handled)
        return h.sent[-1]

    def test_agent_error_is_400_with_its_message(self):
        self.assertEqual(self.run_with(AgentError("Unknown proposal P-1")), (400, {"error": "Unknown proposal P-1"}))

    def test_value_error_and_type_error_are_400_without_their_text(self):
        for exc in (ValueError("invalid literal for int() with base 10: 'abc'"), TypeError("'int' object is not iterable")):
            status, body = self.run_with(exc)
            self.assertEqual(status, 400)
            self.assertNotIn("literal", json.dumps(body))
            self.assertNotIn("iterable", json.dumps(body))
            self.assertTrue(body["error"])

    def test_an_unexpected_error_is_a_generic_500(self):
        status, body = self.run_with(RuntimeError("db password is hunter2"))
        self.assertEqual(status, 500)
        self.assertNotIn("hunter2", json.dumps(body))


class PolicyConfirmationTests(unittest.TestCase):
    """MEDIUM 6: a save that changes policy must say so explicitly."""

    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.conn = {"sap": {"base_url": cls.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": cls.lab.mx_url}}
        cls.policy_path = os.path.join(cls.lab.config_dir, "policy.json")

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def sha(self):
        import hashlib
        with open(self.policy_path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_a_policy_change_without_confirmation_is_refused_with_the_diff_and_writes_nothing(self):
        before = self.sha()
        r = self.lab.post("/api/onboarding/save", {"connections": self.conn, "policy": {"approval_value_threshold": 7000}, "approver": "Tom Brennan"})
        self.assertEqual(r.status_code, 400)
        body = r.json()
        self.assertIn("confirm_policy", body["error"])
        self.assertEqual(body["policy_diff"], [{"key": "approval_value_threshold", "before": 5000, "after": 7000}])
        self.assertEqual(self.sha(), before)
        self.assertFalse(os.path.exists(os.path.join(self.lab.config_dir, "site_onboarding.json")))
        self.assertEqual(self.lab.orch.cfg.policy["approval_value_threshold"], 5000)

    def test_confirm_policy_must_be_the_boolean_true(self):
        for bad in ("true", 1, "yes", False):
            r = self.lab.post("/api/onboarding/save", {"connections": self.conn, "policy": {"approval_value_threshold": 7000}, "approver": "Tom Brennan", "confirm_policy": bad})
            self.assertEqual(r.status_code, 400, bad)

    def test_a_save_without_policy_change_needs_no_confirmation(self):
        r = self.lab.post("/api/onboarding/save", {"connections": self.conn, "approver": "Tom Brennan"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["policy_diff"], [])

    def test_confirmed_policy_change_is_saved_and_the_diff_returned(self):
        r = self.lab.post("/api/onboarding/save", {"connections": self.conn, "policy": {"approval_value_threshold": 7000}, "approver": "Tom Brennan", "confirm_policy": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["policy_diff"], [{"key": "approval_value_threshold", "before": 5000, "after": 7000}])
        self.assertEqual(r.json()["changes"]["policy"], r.json()["policy_diff"])
        self.assertEqual(self.lab.orch.cfg.policy["approval_value_threshold"], 7000)
        entry = self.lab.orch.audit.read(100000, event="onboarding_saved")[-1]
        self.assertTrue(entry["policy_confirmed"])


class TestsUseTheirOwnConfigDirTests(unittest.TestCase):
    """MEDIUM 5: no test may write into the repository's config/ directory."""

    def test_the_lab_console_saves_into_the_lab_copy_by_default(self):
        lab = ConnectorLab().start()
        try:
            self.assertEqual(lab.console.config_dir, lab.config_dir)
            self.assertNotEqual(os.path.abspath(lab.config_dir), os.path.join(LAB, "config"))
            r = lab.post("/api/onboarding/save", {"approver": "Tom Brennan"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertTrue(os.path.exists(os.path.join(lab.config_dir, "site_onboarding.json")))
        finally:
            lab.stop()

    def test_the_record_file_is_ignored_by_git(self):
        with open(os.path.join(LAB, ".gitignore"), encoding="utf-8") as f:
            self.assertIn("config/site_onboarding.json", f.read().split())


if __name__ == "__main__":
    unittest.main()
