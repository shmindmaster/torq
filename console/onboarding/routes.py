"""Routes of the site onboarding wizard.

  GET  /onboarding                          the six-step wizard
  GET  /api/onboarding/state                running connections (no credentials), mapping, policy, approvers, people, last saved record
  POST /api/onboarding/test-sap             {base_url, client, mode, user?, password?}  -> services found
  POST /api/onboarding/test-maximo          {base_url, apikey?}       -> sites, storerooms, counts
  POST /api/onboarding/mapping/suggest      {connections?}            -> suggested plant/sloc per storeroom with confidence and signals
  POST /api/onboarding/materials/match      {connections?, import?}   -> match-rate report and the proposed material map
  POST /api/onboarding/policy/validate      {policy}                  -> normalised policy, errors by key, changes, approvers
  POST /api/onboarding/first-scan           draft                     -> dry-run findings and projected value (writes nothing)
  POST /api/onboarding/save                 draft + approver (+ confirm_policy when policy changes)  -> writes config, one audit entry

Credentials: the environment's SAP_USER / SAP_PASSWORD / MAXIMO_APIKEY are used only for the configured SAP_BASE_URL / MAXIMO_BASE_URL. For any other URL the
request must carry its own (user and password, apikey; inside `connections` for the draft routes); they are never stored or echoed. Targets are checked by
agent/onboarding/netguard.py. Every body is shape-checked: a wrong type is 400, a failing remote system is 502, neither carries exception text.

A draft is {connections, mapping, policy, material_map, match_rate}; see agent/onboarding/draft.py. The server's `config_dir` attribute (default
agent.config.CONFIG_DIR) is where Save writes."""
import json
import os

from agent.config import CONFIG_DIR
from agent.onboarding import connect, draft as draft_rules, mapping, materials, netguard, policy, probe, save, scan

from .. import shell
from .page import BODY, CSS, SCRIPT

PREFIX = "/api/onboarding/"


def _config_dir(h):
    return getattr(h.server, "config_dir", None) or CONFIG_DIR


def _last_saved(config_dir):
    path = os.path.join(config_dir, "site_onboarding.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def state(o, config_dir):
    c = o.cfg
    return {"connections": draft_rules.connections(c, {}), "storerooms": c.storerooms, "policy": c.policy, "approvers": policy.approvers(c.profile),
            "people": [{"name": p["name"], "title": p["title"], "role": p["role"], "site": p["site"]} for p in c.profile.people],
            "customer": c.profile.customer["name"], "material_entries": len(c.material_map), "last_saved": _last_saved(config_dir),
            "maximo_mode": c.mode("maximo"), "sap_mode_env": c.sap_mode or "mock"}


def _systems(o, body):
    cfg = draft_rules.build_config(o.cfg, {"connections": body.get("connections")})
    return cfg, *probe.clients(cfg)


def _configured(o):
    return (o.cfg.sap_base, o.cfg.maximo_base)


def suggest_mapping(o, body):
    cfg, sap, mx = _systems(o, body)
    locations = mapping.sap_locations(sap)
    rows = mapping.suggest(mapping.maximo_storerooms(mx), locations, cfg.profile, o.cfg.storerooms, cfg.material)
    return {"rows": rows, "locations": [{"plant": p, "sloc": s, "label": cfg.profile.place(p, s), "materials": len(m)} for (p, s), m in sorted(locations.items())]}


def match_materials(o, body):
    cfg, sap, mx = _systems(o, body)
    imported, errors = materials.parse_import(body.get("import") or "")
    items = [{"itemnum": i["itemnum"], "description": i.get("description", "")} for i in mx.query("mxapiitem", select="itemnum,description")]
    sap_materials = {r["Material"] for r in sap.stock()}
    known = {i["itemnum"] for i in items}
    errors += [f"{item} is not a Maximo item: row ignored" for item in imported if item not in known]
    result = materials.match(items, sap_materials, o.cfg.material_map, {k: v for k, v in imported.items() if k in known})
    return {**result, "import_errors": errors, "imported": len(imported), "sap_materials": len(sap_materials)}


def handle(h, o, method, path, q):
    if method == "GET" and path == "/onboarding":
        h.send(200, shell.page("Site Onboarding", "/onboarding", BODY, SCRIPT, CSS, shell.mode_pill(o)), "text/html; charset=utf-8")
        return True
    if not path.startswith(PREFIX):
        return False
    route = path[len(PREFIX):]
    cfg_dir = _config_dir(h)
    try:
        if method == "GET" and route == "state":
            h.jsend(200, state(o, cfg_dir))
        elif method == "POST" and route in ROUTES:
            b = draft_rules.check_shape(h.body())
            h.jsend(200, ROUTES[route](o, b, cfg_dir))
        else:
            return False
    except draft_rules.DraftError as e:
        body = {"error": str(e), "errors": e.errors}
        if isinstance(e, save.PolicyConfirmationRequired):
            body["policy_diff"] = e.diff
        h.jsend(400, body)
    except netguard.TargetRefused as e:
        h.jsend(400, {"error": str(e)})
    except probe.UPSTREAM + (probe.MalformedAnswer,) as e:
        h.jsend(502, {"error": probe.generic(e)})
    return True


def _test_sap(o, b, cfg_dir):
    same = draft_rules.same_url(b.get("base_url"), o.cfg.sap_base)
    user, password = (o.cfg.sap_user, o.cfg.sap_password) if same else (b.get("user"), b.get("password"))
    return connect.test_sap(b.get("base_url"), b.get("client"), b.get("mode"), o.cfg.runtime_dir, user, password, _configured(o))


def _test_maximo(o, b, cfg_dir):
    same = draft_rules.same_url(b.get("base_url"), o.cfg.maximo_base)
    return connect.test_maximo(b.get("base_url"), o.cfg.runtime_dir, o.cfg.maximo_apikey if same else b.get("apikey"), _configured(o))


def _validate_policy(o, b, cfg_dir):
    return policy.validate(o.cfg.policy, b.get("policy") or {}, o.cfg.profile)


def _remote(read):
    """A read of a remote system's data: an answer that is not shaped as expected is the remote's fault (502, generic message), not ours (500)."""
    def run(o, b, d):
        try:
            return read(o, b)
        except (draft_rules.DraftError, netguard.TargetRefused, *probe.UPSTREAM):
            raise
        except (KeyError, IndexError, TypeError, AttributeError, ValueError):
            raise probe.MalformedAnswer from None
    return run


ROUTES = {"test-sap": _test_sap, "test-maximo": _test_maximo, "mapping/suggest": _remote(suggest_mapping),
          "materials/match": _remote(match_materials), "policy/validate": _validate_policy,
          "first-scan": lambda o, b, d: scan.first_scan(o, b, b.get("approver")),
          "save": lambda o, b, d: save.save(o, d, b, b.get("approver"), b.get("confirm_policy"))}
