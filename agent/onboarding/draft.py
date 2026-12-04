"""The wizard's draft: what the browser holds between steps. Validation shared by the dry-run scan and Save, so a draft that scans also saves.

A draft is {connections:{sap:{base_url,client,mode}, maximo:{base_url}}, mapping:[{site,storeroom,plant,sloc}], policy:{edits}, material_map:{item: material}}.
Every key is optional; what is missing falls back to the running configuration.

Credentials are never part of a draft and are never saved or echoed. The running configuration's credentials (from the environment) are used only for
the configured SAP and Maximo URLs. For any other URL a request may carry its own: connections.sap.user and .password, connections.maximo.apikey. They
live in the Config built for that one request and nowhere else."""
import copy

from ..config import Config
from . import netguard
from . import policy as policy_rules


class DraftError(ValueError):
    def __init__(self, message, errors=None):
        super().__init__(message)
        self.errors = errors or []


class CredentialsRequired(DraftError):
    pass


SAP_MISSING = ("SAP credentials are missing: send user and password with this request. SAP_USER and SAP_PASSWORD from the environment are used only for "
               "the configured SAP_BASE_URL.")
MAXIMO_MISSING = ("The Maximo API key is missing: send apikey with this request. MAXIMO_APIKEY from the environment is used only for the configured "
                  "MAXIMO_BASE_URL.")


def _obj(value, name):
    if value is not None and not isinstance(value, dict):
        raise DraftError(f"{name} must be an object")
    return value or {}


def _text(value, name, allow_int=False):
    if value is not None and (isinstance(value, bool) or not isinstance(value, (str, int) if allow_int else str)):
        raise DraftError(f"{name} must be text")


def check_shape(body):
    """Reject a request body of the wrong shape with a clean message. Every field the onboarding routes read is checked for its type here, so no
    route needs to handle a TypeError. Returns the body."""
    if not isinstance(body, dict):
        raise DraftError("The request body must be a JSON object")
    conn = _obj(body.get("connections"), "connections")
    sap, mx = _obj(conn.get("sap"), "connections.sap"), _obj(conn.get("maximo"), "connections.maximo")
    for src, label, keys in ((sap, "connections.sap", ("base_url", "mode", "user", "password")), (mx, "connections.maximo", ("base_url", "apikey")),
                             (body, "", ("base_url", "mode", "user", "password", "apikey", "approver", "import"))):
        for k in keys:
            _text(src.get(k), f"{label + '.' if label else ''}{k}")
    _text(sap.get("client"), "connections.sap.client", True)
    _text(body.get("client"), "client", True)
    _obj(body.get("policy"), "policy")
    mapping = body.get("mapping")
    if mapping is not None and (not isinstance(mapping, list) or not all(isinstance(r, dict) for r in mapping)):
        raise DraftError("mapping must be a list of objects")
    mm = body.get("material_map")
    if mm is not None and (not isinstance(mm, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in mm.items())):
        raise DraftError("material_map must be an object of text values")
    if "confirm_policy" in body and not isinstance(body["confirm_policy"], bool):
        raise DraftError("confirm_policy must be true or false")
    return body


def same_url(a, b):
    return str(a or "").rstrip("/").lower() == str(b or "").rstrip("/").lower()


def merged_policy(cfg, draft):
    r = policy_rules.validate(cfg.policy, draft.get("policy") or {}, cfg.profile)
    if r["errors"]:
        raise DraftError("Policy: " + "; ".join(e["message"] for e in r["errors"]), r["errors"])
    return r["policy"], r["changes"]


def merged_mapping(cfg, draft):
    """The mapping dict with the draft's storerooms; every other key of config/mapping.json is kept."""
    rows = draft.get("mapping")
    if rows is None:
        return copy.deepcopy(cfg.mapping)
    if not isinstance(rows, list) or not rows:
        raise DraftError("Mapping: at least one storeroom must be mapped")
    clean, rooms, locs = [], set(), set()
    for r in rows:
        entry = {k: str((r or {}).get(k) or "").strip() for k in ("site", "storeroom", "plant", "sloc")}
        blank = [k for k, v in entry.items() if not v]
        if blank:
            raise DraftError(f"Mapping: {', '.join(blank)} is empty for {entry['storeroom'] or 'a storeroom'}")
        if (entry["site"], entry["storeroom"]) in rooms:
            raise DraftError(f"Mapping: storeroom {entry['storeroom']} at {entry['site']} is mapped twice")
        if (entry["plant"], entry["sloc"]) in locs:
            raise DraftError(f"Mapping: storage location {entry['plant']}/{entry['sloc']} is mapped to two storerooms")
        rooms.add((entry["site"], entry["storeroom"]))
        locs.add((entry["plant"], entry["sloc"]))
        clean.append(entry)
    out = copy.deepcopy(cfg.mapping)
    out["storerooms"] = clean
    return out


def material_map(cfg, draft):
    mm = draft.get("material_map")
    if mm is None:
        return dict(cfg.material_map)
    if not isinstance(mm, dict) or not all(isinstance(k, str) and isinstance(v, str) and k and v for k, v in mm.items()):
        raise DraftError("Material map: expected {item: material} with non-empty text values")
    return dict(mm)


def connections(cfg, draft):
    c = draft.get("connections") or {}
    sap, mx = c.get("sap") or {}, c.get("maximo") or {}
    out = {"sap": {"base_url": str(sap.get("base_url") or cfg.sap_base).rstrip("/"), "client": str(sap.get("client") or cfg.sap_client),
                   "mode": sap.get("mode") or ("real" if cfg.sap_mode == "real" else "mock")},
           "maximo": {"base_url": str(mx.get("base_url") or cfg.maximo_base).rstrip("/")}}
    for system in ("sap", "maximo"):
        if netguard.has_userinfo(out[system]["base_url"]):  # these URLs are saved and shown: a secret in one would be stored and echoed
            raise DraftError(f"The {system.upper() if system == 'sap' else 'Maximo'} URL must not contain credentials: send them as user and password (SAP) or apikey (Maximo)")
    return out


def build_config(base, draft):
    """A Config that applies the draft (mapping, policy, material map, connections) on top of the running one. The running configuration's credentials
    are reused only for the same base URL. A different URL is checked by netguard and gets only the credentials the request carried (never the
    environment); without them this raises CredentialsRequired. Raises netguard.TargetRefused for a URL that may not be used."""
    check_shape(draft)
    conn = connections(base, draft)
    c = draft.get("connections") or {}
    sap_in, mx_in = c.get("sap") or {}, c.get("maximo") or {}
    same_sap, same_mx = same_url(conn["sap"]["base_url"], base.sap_base), same_url(conn["maximo"]["base_url"], base.maximo_base)
    for same, url in ((same_sap, conn["sap"]["base_url"]), (same_mx, conn["maximo"]["base_url"])):
        if not same:
            netguard.check(url, allowed_hosts=(base.sap_base, base.maximo_base))
    pol, _ = merged_policy(base, draft)
    kw = {"mapping": merged_mapping(base, draft), "policy": pol, "material_map": material_map(base, draft), "runtime_dir": base.runtime_dir,
          "sap_base": conn["sap"]["base_url"], "sap_client": conn["sap"]["client"], "sap_mode": conn["sap"]["mode"],
          "maximo_base": conn["maximo"]["base_url"], "today": base._today, "posting_date": base._posting, "sap_po_wrapper_fm": base.sap_po_wrapper_fm,
          "profile": base.profile}
    cfg = Config(**kw)
    # Config falls back to the environment for anything not passed; set every credential explicitly so a URL other than the configured one never gets them
    if same_sap:
        cfg.sap_user, cfg.sap_password, cfg.verify_tls = base.sap_user, base.sap_password, base.verify_tls
    else:
        cfg.sap_user, cfg.sap_password = str(sap_in.get("user") or ""), str(sap_in.get("password") or "")
        cfg.verify_tls = True
        if not (cfg.sap_user and cfg.sap_password):
            raise CredentialsRequired(SAP_MISSING)
    cfg.maximo_apikey = base.maximo_apikey if same_mx else str(mx_in.get("apikey") or "")
    if not cfg.maximo_apikey:
        raise CredentialsRequired(MAXIMO_MISSING)
    return cfg
