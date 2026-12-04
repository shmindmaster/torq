"""Configuration: mapping, policy, material map and system connections. No secrets in code:
credentials come from env vars (SAP_BASE_URL, SAP_USER, SAP_PASSWORD, SAP_CLIENT, SAP_TLS_VERIFY (0 = emergency override, skip certificate check),
MAXIMO_BASE_URL, MAXIMO_APIKEY). Defaults point at the local mocks and use clearly fake mock credentials."""
import datetime as dt
import json
import os
from urllib.parse import urlparse

from .profile import Profile

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(LAB, "config")
MOCK_SAP_URL = "http://127.0.0.1:8702"
MOCK_MAXIMO_URL = "http://127.0.0.1:8701"


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def is_loopback(url):
    return (urlparse(url).hostname or "") in ("127.0.0.1", "localhost", "::1")


class Config:
    def __init__(self, **o):
        env = os.environ
        self.mapping = o.get("mapping") or load_json(os.path.join(CONFIG_DIR, "mapping.json"))
        self.policy = o.get("policy") or load_json(os.path.join(CONFIG_DIR, "policy.json"))
        mm_path = os.path.join(CONFIG_DIR, "material_map.json")
        # SAP_MODE=real uses real_map (synthetic Maximo item -> real S/4 material number); mock mode uses map (identity when empty)
        mm_key = "real_map" if str(o.get("sap_mode") or env.get("SAP_MODE", "")).lower() == "real" else "map"
        self.material_map = o.get("material_map") if o.get("material_map") is not None else (load_json(mm_path).get(mm_key, {}) if os.path.exists(mm_path) else {})
        self.runtime_dir = o.get("runtime_dir") or env.get("LAB_RUNTIME") or os.path.join(LAB, "runtime")
        os.makedirs(self.runtime_dir, exist_ok=True)
        if not o.get("policy"):  # a policy saved from the console's Guardrails page (runtime/policy_override.json) sits on top of the shipped default
            from . import guardrails
            saved = guardrails.load_override(self.runtime_dir)
            if saved:
                self.policy = guardrails.merged(self.policy, saved)
        # SAP_MODE=real: an S/4HANA system over SOAP RFC. There are no real-system defaults: SAP_BASE_URL, SAP_USER and SAP_PASSWORD
        # must all come from the environment (a real URL with no credentials is an error at connect time). Mocks are the only default.
        self.sap_mode = str(o.get("sap_mode") or env.get("SAP_MODE", "")).lower()
        real = self.sap_mode == "real"
        self.sap_base = (o.get("sap_base") or env.get("SAP_BASE_URL") or MOCK_SAP_URL).rstrip("/")
        self.sap_client = o.get("sap_client") or env.get("SAP_CLIENT", "100")
        # TLS verification is on for every SAP host; SAP_TLS_VERIFY=0 is the emergency override only.
        self.verify_tls = str(o.get("verify_tls", env.get("SAP_TLS_VERIFY", "true"))).lower() not in ("false", "0", "no")
        self.maximo_base = (o.get("maximo_base") or env.get("MAXIMO_BASE_URL") or MOCK_MAXIMO_URL).rstrip("/")
        # mock-only placeholders, used only for a loopback URL; a real URL with no env credentials is an error at connect time
        self.sap_user = o.get("sap_user") or env.get("SAP_USER") or ("MOCKUSER" if is_loopback(self.sap_base) else "")
        self.sap_password = o.get("sap_password") or env.get("SAP_PASSWORD") or ("mock" if is_loopback(self.sap_base) else "")
        self.maximo_apikey = o.get("maximo_apikey") or env.get("MAXIMO_APIKEY") or ("lab-mock-apikey" if is_loopback(self.maximo_base) else "")
        # business date (due dates, ageing) is today; SAP posting date is separate (SAP_POSTING_DATE) because a real system may only have some MM periods open
        self._today = o.get("today") or env.get("LAB_TODAY")
        self._posting = o.get("posting_date") or env.get("SAP_POSTING_DATE") or None
        self.sap_po_wrapper_fm = o.get("sap_po_wrapper_fm") or env.get("SAP_PO_WRAPPER_FM", "")
        self.storerooms = self.mapping["storerooms"]
        self.scope_to_map = bool(o.get("scope_to_map", self.sap_mode == "real"))  # only scan materials the real SAP knows (material_map)
        self.profile = o.get("profile") or Profile()  # the fictional customer: names, addresses, people by role
        self.by_sr = {s["storeroom"]: s for s in self.storerooms}

    @property
    def today(self):
        return dt.date.fromisoformat(str(self._today)) if self._today else dt.date.today()

    @property
    def posting_date(self):
        return dt.date.fromisoformat(str(self._posting)) if self._posting else self.today

    def mode(self, system):
        return "mock" if is_loopback(self.sap_base if system == "sap" else self.maximo_base) else "real"

    def material(self, item):
        v = self.material_map.get(item)
        return (v.get("material") if isinstance(v, dict) else v) or item

    def uom(self, item):
        v = self.material_map.get(item)
        return (v.get("uom") if isinstance(v, dict) else None) or "EA"

    def item_of(self, material):
        for k, v in self.material_map.items():
            if (v.get("material") if isinstance(v, dict) else v) == material:
                return k
        return material

    def loc(self, storeroom):
        s = self.by_sr[storeroom]
        return {"site": s["site"], "storeroom": storeroom, "plant": s["plant"], "sloc": s["sloc"]}

    @property
    def sites(self):
        return sorted({s["site"] for s in self.storerooms})
