"""Shared fixture for the operator assistant tests: both mocks in-process on ephemeral ports, a scan, and a small working history made with the real
orchestrator (an executed STO, an executed 311, a rejected transfer), so the assistant has something to explain and trace. Never touches a real system."""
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

from agent.config import Config  # noqa: E402
from agent.orchestrator import Orchestrator  # noqa: E402

APIKEY = "assistant-test-apikey"


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MX = load("lab_maximo_connector_a", "maximo_connector/server.py")
SAPM = load("lab_sap_connector_a", "sap_connector/server.py")
CONSOLE = load("lab_console_a", "console/server.py")


class Lab:
    """One isolated lab: mocks, orchestrator, optional console. `close()` removes everything it created."""

    def __init__(self, history=True, console=False):
        self.tmp = tempfile.mkdtemp(prefix="lab_assistant_")
        data = os.path.join(self.tmp, "data")
        self.mx = MX.make_server(0, os.path.join(self.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        self.sap = SAPM.make_server(0, os.path.join(self.tmp, "sap.json"), data, reset=True)
        self.servers = [self.mx, self.sap]
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.cfg = Config(sap_base=f"http://127.0.0.1:{self.sap.server_address[1]}", maximo_base=f"http://127.0.0.1:{self.mx.server_address[1]}",
                          maximo_apikey=APIKEY, runtime_dir=os.path.join(self.tmp, "rt"))
        self.o = Orchestrator(self.cfg)
        self.props = self.o.scan("agent-nightly")["proposals"]
        self.base = None
        if history:
            self.make_history()
        if console:
            self.console = CONSOLE.make_server(0, self.o)
            threading.Thread(target=self.console.serve_forever, daemon=True).start()
            self.servers.append(self.console)
            self.base = f"http://127.0.0.1:{self.console.server_address[1]}"
        self.http = requests.Session()
        self.http.trust_env = False

    def pick(self, item, type_="transfer"):
        return next(p for p in self.o.proposals()["proposals"] if p["item"] == item and p["type"] == type_)

    def make_history(self):
        self.sto = self.pick("SEAL-3300")                  # criticality A, cross-plant STO into Geismar
        self.o.approve(self.sto["id"], "Marcus Bell", "Approved: P-207A is down Thursday", execute=True, dry_run=False)
        self.t311 = self.pick("BRG-6205")                  # intra-plant 311
        self.o.approve(self.t311["id"], "Luis Ortega", "Approved, D-110 blower job", execute=True, dry_run=False)
        self.rejected = self.pick("VFD-ACS580-15")
        self.o.reject(self.rejected["id"], "Marcus Bell", "Too expensive: use the spare drive in the crib")
        self.open_req = self.pick("PLC-1756-IB16", "requisition")   # open: waiting on the buyer
        self.open_merge = self.pick("BRG-6310-SKF", "duplicate_item")  # open: waiting on the steward
        self.open_belt = self.pick("BLT-B68")              # open: waiting on the storeroom lead

    def close(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class AssistantCase(unittest.TestCase):
    """Read-only tests share one lab for the whole class."""
    history = True
    console = False

    @classmethod
    def setUpClass(cls):
        cls.lab = Lab(history=cls.history, console=cls.console)
        cls.o = cls.lab.o

    @classmethod
    def tearDownClass(cls):
        cls.lab.close()
