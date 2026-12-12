"""Shared fixture for the onboarding, EAM and live tests: both mocks and the console run in-process on ephemeral ports.
No real SAP or Maximo is contacted and no Docker is needed.

Usage:  lab = ConnectorLab(); lab.start(); ...; lab.stop()   (setUpClass / tearDownClass)"""
import importlib.util
import os
import shutil
import sys
import tempfile
import threading

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)
import requests  # noqa: E402

from agent.config import Config  # noqa: E402
from agent.orchestrator import Orchestrator  # noqa: E402

APIKEY = "mock-lab-apikey-4H9K"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ConnectorLab:
    def __init__(self, with_console=True):
        self.with_console = with_console

    def start(self):
        self.tmp = tempfile.mkdtemp(prefix="lab_mockfix_")
        data = os.path.join(self.tmp, "data")
        mx_mod, sap_mod = _load("connector_lab_maximo", "maximo_connector/server.py"), _load("connector_lab_sap", "sap_connector/server.py")
        self.mx = mx_mod.make_server(0, os.path.join(self.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        self.sap = sap_mod.make_server(0, os.path.join(self.tmp, "sap.json"), data, reset=True)
        self.servers = [self.mx, self.sap]
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.mx_url = f"http://127.0.0.1:{self.mx.server_address[1]}"
        self.sap_url = f"http://127.0.0.1:{self.sap.server_address[1]}"
        self.config_dir = os.path.join(self.tmp, "config")
        shutil.copytree(os.path.join(LAB, "config"), self.config_dir)
        self.cfg = Config(sap_base=self.sap_url, maximo_base=self.mx_url, maximo_apikey=APIKEY, runtime_dir=os.path.join(self.tmp, "rt"))
        self.orch = Orchestrator(self.cfg)
        self.http = requests.Session()
        self.http.trust_env = False
        self.console = None
        if self.with_console:
            console_mod = _load("connector_lab_console", "console/server.py")
            self.console = console_mod.make_server(0, self.orch)
            self.console.config_dir = self.config_dir  # Save writes the lab's temp copy, never the repository's config/
            self.servers.append(self.console)
            threading.Thread(target=self.console.serve_forever, daemon=True).start()
            self.base = f"http://127.0.0.1:{self.console.server_address[1]}"
        return self

    def stop(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- helpers
    def get(self, path, **kw):
        return self.http.get(self.base + path, timeout=60, **kw)

    def post(self, path, body=None):
        return self.http.post(self.base + path, json=body or {}, timeout=120)

    def inject(self, system, op, count=1):
        url = self.mx_url if system == "maximo" else self.sap_url
        self.http.post(url + "/_admin/fail_next", json={"op": op, "count": count}, timeout=30)

    def scan(self):
        return self.orch.scan("tester")["proposals"]
