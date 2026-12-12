"""Shared fixture for the connector, MCP and console tests: both mocks in-process on ephemeral ports, a Config pointing at them with a temp
runtime folder, and optionally an Orchestrator and a console server. No real SAP or Maximo is contacted."""
import importlib.util
import os
import shutil
import sys
import tempfile
import threading

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)

from agent.config import Config  # noqa: E402

APIKEY = "lab-env-apikey-9T3Q"


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Lab:
    """with Lab() as lab: lab.cfg, lab.orch, lab.console_url ..."""

    def __init__(self, console=False):
        self.want_console = console
        self.servers = []

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def start(self):
        from agent.orchestrator import Orchestrator
        self.tmp = tempfile.mkdtemp(prefix="lab_connectors_")
        data = os.path.join(self.tmp, "data")
        mx = load("lab_env_maximo_connector", "maximo_connector/server.py").make_server(0, os.path.join(self.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        sap = load("lab_env_sap_connector", "sap_connector/server.py").make_server(0, os.path.join(self.tmp, "sap.json"), data, reset=True)
        self.servers = [mx, sap]
        self.cfg = Config(sap_base=f"http://127.0.0.1:{sap.server_address[1]}", maximo_base=f"http://127.0.0.1:{mx.server_address[1]}", maximo_apikey=APIKEY,
                          runtime_dir=os.path.join(self.tmp, "rt"))
        self.orch = Orchestrator(self.cfg)
        if self.want_console:
            console = load("lab_env_console", "console/server.py").make_server(0, self.orch)
            self.servers.append(console)
            self.console_url = f"http://127.0.0.1:{console.server_address[1]}"
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        return self

    def stop(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)
