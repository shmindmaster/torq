"""Fixture shared by the persona workspace tests: both mocks in-process on ephemeral ports, a real Orchestrator, a scan, optional console server.
No real SAP or Maximo is contacted. Each test class builds its own lab in setUpClass so tests that post documents do not disturb each other."""
import datetime as dt
import importlib.util
import os
import shutil
import sys
import tempfile
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)
import requests  # noqa: E402

from agent import clock  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.orchestrator import Orchestrator  # noqa: E402


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MX = load("persona_maximo_connector", "maximo_connector/server.py")
SAPM = load("persona_sap_connector", "sap_connector/server.py")
CONSOLE = load("persona_console", "console/server.py")
APIKEY = "persona-test-key"
TODAY = "2026-12-02"  # the day the mock data was generated for (data/meta.json as_of)
NOW = dt.datetime(2026, 12, 2, 9, 0, tzinfo=dt.timezone.utc)  # the agent clock is frozen to the same day, so timestamps do not depend on the day the tests run


class PersonaLab(unittest.TestCase):
    serve_console = False
    fresh = False  # True: a new lab for every test (for tests that post documents or change proposals); the subclass must not define setUp or tearDown

    @classmethod
    def setUpClass(cls):
        if not cls.fresh:
            cls.build()

    @classmethod
    def tearDownClass(cls):
        if not cls.fresh:
            cls.teardown()

    def setUp(self):
        if self.fresh:
            self.build()

    def tearDown(self):
        if self.fresh:
            self.teardown()

    @classmethod
    def build(cls):
        clock.freeze(NOW)
        cls._prev_lab_today = os.environ.get("LAB_TODAY")
        os.environ["LAB_TODAY"] = TODAY  # the mock servers regenerate their data for this day, not the machine's (UTC sandboxes run a day ahead)
        cls.tmp = tempfile.mkdtemp(prefix="persona_lab_")
        data = os.path.join(cls.tmp, "data")
        cls.mx = MX.make_server(0, os.path.join(cls.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        cls.sapsrv = SAPM.make_server(0, os.path.join(cls.tmp, "sap.json"), data, reset=True)
        cls.servers = [cls.mx, cls.sapsrv]
        for s in cls.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cfg = Config(sap_base=f"http://127.0.0.1:{cls.sapsrv.server_address[1]}", maximo_base=f"http://127.0.0.1:{cls.mx.server_address[1]}", maximo_apikey=APIKEY,
                     runtime_dir=os.path.join(cls.tmp, "rt"), today=TODAY)
        cls.o = Orchestrator(cfg)
        cls.props = cls.o.scan("persona.test")["proposals"]
        cls.http = requests.Session()
        cls.http.trust_env = False
        if cls.serve_console:
            cls.console = CONSOLE.make_server(0, cls.o)
            cls.servers.append(cls.console)
            threading.Thread(target=cls.console.serve_forever, daemon=True).start()
            cls.base = f"http://127.0.0.1:{cls.console.server_address[1]}"

    @classmethod
    def teardown(cls):
        clock.thaw()
        if cls._prev_lab_today is None:
            os.environ.pop("LAB_TODAY", None)
        else:
            os.environ["LAB_TODAY"] = cls._prev_lab_today
        for s in cls.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- helpers
    @classmethod
    def find(cls, item, type_="transfer", **kw):
        hits = [p for p in cls.o.proposals()["proposals"] if p["item"] == item and p["type"] == type_ and all(p.get(k) == v for k, v in kw.items())]
        assert hits, f"no {type_} proposal for {item}"
        return hits[0]

    def proposal(self, item, type_="transfer", **kw):
        return self.find(item, type_, **kw)

    def get(self, path, **params):
        r = self.http.get(self.base + path, params=params, timeout=60)
        return r

    def post(self, path, body=None):
        return self.http.post(self.base + path, json=body or {}, timeout=60)
