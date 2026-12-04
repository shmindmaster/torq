"""Shared read helpers for the persona workspaces. Read-only: everything here derives from the proposal store, the audit log, the live Maximo and SAP
snapshot and the customer profile. Nothing in agent/personas writes except through the existing Orchestrator methods (approve, reject, execute)."""
import datetime as dt
import json
import os

from ..orchestrator import AgentError

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data")

# role in data/customer_profile.json -> (workspace path, what the person works in)
WORKSPACES = {
    "maintenance_planner": ("/workspace/planner", "Planner workspace"),
    "maintenance_manager": ("/m/approvals", "Approvals on the phone"),
    "storeroom_lead": ("/workspace/storeroom", "Storeroom workspace"),
    "master_data_steward": ("/workspace/steward", "Master data workbench"),
    "plant_controller": ("/workspace/controller", "Controller view"),
}
DONE_STATUSES = ("executed", "rejected", "failed", "compensated")
OPEN_STATUSES = ("proposed", "auto_approvable")
PENDING_EXECUTION = ("approved", "dry_run_done")


def personas(profile):
    """People who have a workspace, in the order of the profile, with the path of their screen."""
    out = []
    for p in profile.people:
        if p["role"] in WORKSPACES:
            path, what = WORKSPACES[p["role"]]
            out.append({"id": p["id"], "name": p["name"], "title": p["title"], "role": p["role"], "site": p["site"], "plant": p["plant"],
                        "place": profile.plant_name(p["plant"]), "path": path, "workspace": what, "mobile": path.startswith("/m/")})
    return out


def text(value, name, required=False):
    """A request field as a stripped string. None counts as absent ("" ); anything else that is not a string is a client error, not a crash."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise AgentError(f"{name} must be a string")
    value = value.strip()
    if required and not value:
        raise AgentError(f"{name} is required")
    return value


def get_person(profile, ref, role=None):
    """Person record by name, id or first name. With role, the reference must belong to someone in that role (a storeroom view is for a storeroom lead)."""
    ref = text(ref, "person")
    person = profile.who(ref)
    if not person:
        raise AgentError(f"Unknown person: {ref!r}")
    if role and person["role"] != role:
        raise AgentError(f"{person['name']} is a {person['title']}: this workspace is for the {role.replace('_', ' ')} role")
    return person


def default_person(profile, role):
    p = profile.person(role)
    if not p:
        raise AgentError(f"The customer profile has nobody in role {role}")
    return p


def proposals(orch):
    return list(orch.store.load().values())


def to_date(text):
    return dt.date.fromisoformat(str(text)[:10]) if text else None


def parse_ts(text):
    """ISO timestamp (with or without zone) to an aware UTC datetime."""
    t = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def step_docs(p):
    """Document numbers the executor stored, by step code: SAP_PO_CREATE, SAP_DELIVERY, SAP_GI_641, SAP_GR_101, SAP_311, MX_INVUSE_COMPLETE, SAP_PR_CREATE, SAP_309..."""
    out = {}
    for s in (p.get("execution") or {}).get("steps", []):
        if s.get("doc") and s.get("status") == "ok":
            out[s["step"]] = s["doc"]
    return out


def doc_numbers(p):
    """The document chain of an executed proposal as plain numbers, for display next to a system badge."""
    d = step_docs(p)

    def num(step):
        return (d.get(step) or {}).get("number")

    def year(step):
        return (d.get(step) or {}).get("year")
    return {"sto": num("SAP_PO_CREATE"), "delivery": num("SAP_DELIVERY"), "gi_641": num("SAP_GI_641"), "gi_year": year("SAP_GI_641"),
            "gr_101": num("SAP_GR_101"), "gr_year": year("SAP_GR_101"), "mat_311": num("SAP_311"), "mat_311_year": year("SAP_311"),
            "pr": num("SAP_PR_CREATE"), "invuse": num("MX_INVUSE_COMPLETE") or num("MX_INVUSE_CREATE")}


def executed_on(p):
    """Date the real (not dry-run) execution finished, or None."""
    ex = p.get("execution") or {}
    return to_date(ex.get("finished_at")) if p.get("status") == "executed" and not ex.get("dry_run") else None


def reference_rows(name):
    """Rows of a generator file under data/ (read-only). The mock Maximo does not carry crews or shipment ETAs, so work-order crews and in-transit ETAs come from here."""
    try:
        with open(os.path.join(DATA_DIR, name + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def place(profile, loc):
    """'Pasadena Works / Main Stores' for a proposal location dict, or the storeroom name when it is unknown."""
    return profile.place(loc["plant"], loc.get("sloc")) if loc else ""


def approver_of(p):
    return ((p.get("approval") or {}).get("approver") or {}).get("name")


def maximo_where_in(field, values):
    return f"{field} in [" + ",".join(f'"{v}"' for v in values) + "]"


def storeroom_bins(orch, storerooms):
    """(itemnum, storeroom) -> bin number from the Maximo inventory balances, for the storerooms asked for."""
    rows = orch.maximo.query("mxapiinventory", where=maximo_where_in("location", sorted(storerooms)), select="itemnum,siteid,location,invbalances{binnum,curbal}")
    out = {}
    for r in rows:
        bins = [b for b in r.get("invbalances", []) if b.get("binnum")]
        if bins:
            out[(r["itemnum"], r["location"])] = max(bins, key=lambda b: float(b.get("curbal", 0)))["binnum"]
    return out
