"""Alert rules, the evaluator and the event history.

Rules live in config/alerts.json (editable on the Alerts page). The evaluator is a pure function of the rules, the proposals and the audit rows: it
returns events with a severity, a link to the evidence and a drafted notification to the right role from data/customer_profile.json. Events are
deterministic (same inputs, same ids), so recording them twice adds nothing. Nothing here sends a message: every notification is a draft with sent = False.

Rule types
  unapproved_age  params criticality[], hours      an actionable proposal waits for a human decision for longer than `hours`
  error_rate      params system, threshold_pct, window_minutes, min_calls   share of audited calls that failed in a window (HTTP 4xx/5xx or BAPI RETURN E)
  drift           params criticality[]             stock drift between Maximo and SAP, or a failed post-execution reconciliation
  compensation    params criticality[] (empty = any)   an execution was unwound by reversals"""
import collections
import datetime as dt
import hashlib
import json
import math
import os
import re
import threading

from .. import clock
from ..onboarding.netguard import refuse_demo_write
from . import metrics, stats
from . import runs as runs_mod
from .operations import classify

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "config", "alerts.json")
TYPES = ("unapproved_age", "error_rate", "drift", "compensation")
SEVERITIES = ("critical", "high", "medium", "low")
SYSTEMS = ("SAP", "MAXIMO")
_lock = threading.RLock()


# ----------------------------------------------------------------------------------------------------------------- config
def load_config(path=None):
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg, path=None):
    path = path or CONFIG_PATH
    with _lock:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)


class RuleNotFound(LookupError):
    """No rule has this id. Deliberately not a KeyError, so an internal KeyError is never reported as 'no such rule'."""


RULE_FIELDS = ("id", "name", "type", "enabled", "severity", "notify_role", "params")
PARAM_FIELDS = {"unapproved_age": ("criticality", "hours"), "error_rate": ("system", "threshold_pct", "window_minutes", "min_calls"),
                "drift": ("criticality",), "compensation": ("criticality",)}


def _number(params, key, lo, hi, whole=False, lo_open=False):
    """A finite number in [lo, hi] (or (lo, hi] when lo_open); bool, NaN and infinity are not numbers here."""
    v = params.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{key} must be a finite number")
    if v < lo or v > hi or (lo_open and v == lo) or (whole and int(v) != v):
        raise ValueError(f"{key} must be {'above' if lo_open else 'at least'} {lo} and at most {hi}" + (" and a whole number" if whole else ""))


def _text(rule, key):
    if not isinstance(rule.get(key), str):
        raise ValueError(f"{key} must be text")
    return rule[key]


def _known_fields(rule):
    unknown = sorted(str(k) for k in rule if k not in RULE_FIELDS)
    if unknown:
        raise ValueError("Unknown rule field(s): " + ", ".join(unknown) + ". Allowed: " + ", ".join(RULE_FIELDS))


def validate_rule(rule, profile=None):
    """Raises ValueError with a message for the person editing the rule. Only the known fields are accepted, with the right types."""
    if not isinstance(rule, dict):
        raise ValueError("A rule must be a JSON object")
    _known_fields(rule)
    if not re.fullmatch(r"[a-z0-9_]{2,40}", _text(rule, "id")):
        raise ValueError("id must be 2 to 40 characters: lower-case letters, digits and underscores")
    if _text(rule, "type") not in TYPES:
        raise ValueError(f"type must be one of {', '.join(TYPES)}")
    if _text(rule, "severity") not in SEVERITIES:
        raise ValueError(f"severity must be one of {', '.join(SEVERITIES)}")
    if not _text(rule, "name").strip() or len(rule["name"]) > 120:
        raise ValueError("name is required (at most 120 characters)")
    if "enabled" in rule and not isinstance(rule["enabled"], bool):
        raise ValueError("enabled must be true or false")
    role = _text(rule, "notify_role")
    if profile is not None and role not in {p["role"] for p in profile.people}:
        raise ValueError("notify_role must be a role in the customer profile: " + ", ".join(sorted({p["role"] for p in profile.people})))
    params = rule.get("params", {})
    if not isinstance(params, dict):
        raise ValueError("params must be a JSON object")
    t = rule["type"]
    extra = sorted(str(k) for k in params if k not in PARAM_FIELDS[t])
    if extra:
        raise ValueError(f"Unknown parameter(s) for {t}: " + ", ".join(extra) + ". Allowed: " + ", ".join(PARAM_FIELDS[t]))
    if t == "unapproved_age":
        _number(params, "hours", 0, 8760, lo_open=True)
    if t == "error_rate":
        if params.get("system") not in SYSTEMS:
            raise ValueError("system must be SAP or MAXIMO")
        _number(params, "threshold_pct", 0, 100)
        _number(params, "window_minutes", 1, 1440, whole=True)
        _number(params, "min_calls", 1, 100000, whole=True)
    if t in ("unapproved_age", "drift", "compensation"):
        crit = params.get("criticality", [])
        if not isinstance(crit, list) or any(not isinstance(c, str) or c not in ("A", "B", "C") for c in crit):
            raise ValueError("criticality must be a list of A, B or C")
        if t != "compensation" and not crit:
            raise ValueError("criticality needs at least one of A, B, C")
    return rule


def upsert_rule(change, profile=None, path=None):
    """Create a rule (full definition) or change one (any subset of the known fields; params are merged). Returns the saved rule."""
    refuse_demo_write("alert rules")
    if not isinstance(change, dict):
        raise ValueError("A rule must be a JSON object")
    _known_fields(change)
    if "params" in change and not isinstance(change["params"], dict):
        raise ValueError("params must be a JSON object")
    with _lock:
        cfg = load_config(path)
        cur = next((r for r in cfg["rules"] if r["id"] == change.get("id")), None)
        if cur is None:
            new = {"enabled": True, "params": {}, **change}
            validate_rule(new, profile)
            cfg["rules"].append(new)
            rule = new
        else:
            rule = {**cur, **{k: v for k, v in change.items() if k != "params"}, "params": {**cur.get("params", {}), **(change.get("params") or {})}}
            validate_rule(rule, profile)
            cfg["rules"][cfg["rules"].index(cur)] = rule
        save_config(cfg, path)
        return rule


def delete_rule(rule_id, path=None):
    refuse_demo_write("alert rules")
    with _lock:
        cfg = load_config(path)
        keep = [r for r in cfg["rules"] if r["id"] != rule_id]
        if len(keep) == len(cfg["rules"]):
            raise RuleNotFound(rule_id)
        cfg["rules"] = keep
        save_config(cfg, path)


# ----------------------------------------------------------------------------------------------------------------- notification draft
def draft_notification(profile, rule, event, site=None):
    """A drafted message to the rule's role. Drafts only: `sent` is always False and nothing in this package has a way to send."""
    person = profile.person(rule["notify_role"], site)
    to = {"role": rule["notify_role"], "name": person["name"] if person else None, "title": person["title"] if person else rule["notify_role"].replace("_", " ").title(),
          "email": profile.email(person) if person else None}
    greeting = f"Hello {person['name'].split()[0]}," if person else "Hello,"
    body = "\n".join([greeting, "", f"{event['title']}.", "", event["detail"], "", f"Evidence: {event['evidence_link']}", f"Rule: {rule['name']} ({event['severity']})", "",
                      "Torq (draft, not sent)"])
    return {"drafted": True, "sent": False, "to": to, "subject": f"[Draft] {event['severity'].upper()}: {event['title']}", "body": body}


# ----------------------------------------------------------------------------------------------------------------- evaluation
def _event(rule, key, ts, title, detail, subject, link, profile, site=None, evidence=None):
    ev = {"id": "A-" + hashlib.sha256(f"{rule['id']}|{key}".encode()).hexdigest()[:10].upper(), "rule_id": rule["id"], "rule_name": rule["name"], "severity": rule["severity"],
          "ts": ts, "title": title, "detail": detail, "subject": subject, "evidence_link": link, "evidence": evidence or {}}
    ev["notification"] = draft_notification(profile, rule, ev, site)
    return ev


def _site(p):
    return ((p or {}).get("to") or (p or {}).get("from") or {}).get("site")


def _place(profile, p):
    side = (p.get("to") or p.get("from") or {}) if p else {}
    return profile.place(side.get("plant"), side.get("sloc")) if side.get("plant") else "the network"


def _unapproved(rule, props, profile, now):
    prm, out = rule["params"], []
    for p in props:
        created = stats.parse_ts(p.get("created_at"))
        if not (p.get("actionable", True) and p["status"] in metrics.AWAITING_STATUSES and (p.get("approval") or {}).get("required", True)
                and (p.get("criticality") or "C") in prm["criticality"] and created):
            continue
        due = created + dt.timedelta(hours=prm["hours"])
        if now < due:
            continue
        age = (now - created).total_seconds() / 3600.0
        out.append(_event(rule, p["id"], due.isoformat(timespec="seconds"), f"Criticality {p.get('criticality') or 'C'} {p['item']} unapproved for {stats.human_hours(age)}",
                          f"{p['type'].replace('_', ' ').title()} of {p.get('qty')} for {_place(profile, p)} (value ${float(p.get('value') or 0):,.2f}) has waited {stats.human_hours(age)} "
                          f"for a decision; the rule allows {stats.human_hours(prm['hours'])}.",
                          {"proposal": p["id"], "run": None, "item": p.get("item"), "criticality": p.get("criticality")}, f"/#/proposal/{p['id']}", profile, _site(p),
                          {"age_h": round(age, 2), "limit_h": prm["hours"]}))
    return out


def _run_for(runs, proposal, ts):
    mine = [r for r in runs if r["proposal"] == proposal]
    t = stats.parse_ts(ts)
    for r in mine:
        a, b = stats.parse_ts(r["started_at"]), stats.parse_ts(r["finished_at"])
        if t and a and a <= t and (b is None or t <= b):
            return r
    return mine[-1] if mine else None


def _error_rate(rule, audit_rows, runs, props, profile, now):
    prm, out = rule["params"], []
    window = prm["window_minutes"] * 60
    buckets = collections.defaultdict(list)
    for e in audit_rows:
        t = stats.parse_ts(e.get("ts")) if e.get("event") == "http" else None
        if t and (e.get("system") or "").upper() == prm["system"]:
            buckets[int(t.timestamp()) // window * window].append({**e, "_c": classify(e)})
    by_id = {p["id"]: p for p in props}
    for start, evs in sorted(buckets.items()):
        errors = [e for e in evs if e["_c"]["error"]]
        rate = round(100.0 * len(errors) / len(evs), 1)
        if len(evs) < prm["min_calls"] or rate <= prm["threshold_pct"]:
            continue
        end = min(dt.datetime.fromtimestamp(start + window, dt.timezone.utc), now)
        ops = collections.Counter(e["_c"]["operation"] for e in errors)
        first = next((e for e in errors if e.get("proposal")), None)
        run = _run_for(runs, first["proposal"], first["ts"]) if first else None
        out.append(_event(rule, f"{prm['system']}|{start}", end.isoformat(timespec="seconds"), f"{prm['system']} error rate {rate}% ({len(errors)} of {len(evs)} calls)",
                          f"{len(errors)} of {len(evs)} {prm['system']} calls failed between {dt.datetime.fromtimestamp(start, dt.timezone.utc):%Y-%m-%d %H:%M} and "
                          f"{dt.datetime.fromtimestamp(start + window, dt.timezone.utc):%H:%M} UTC; the rule allows {prm['threshold_pct']}%. Worst: "
                          + ", ".join(f"{o} x{n}" for o, n in ops.most_common(3)) + ".",
                          {"proposal": run["proposal"] if run else None, "run": run["id"] if run else None, "item": run["item"] if run else None, "criticality": None},
                          f"/analyze/runs?run={run['id']}" if run else "/interfaces", profile, _site(by_id.get(run["proposal"])) if run else None,
                          {"calls": len(evs), "errors": len(errors), "error_rate_pct": rate, "window_minutes": prm["window_minutes"], "system": prm["system"],
                           "top_operations": [{"operation": o, "errors": n} for o, n in ops.most_common(5)]}))
    return out


def _drift(rule, incidents, by_id, profile):
    out = []
    for i in incidents["drift"]:
        if (i["criticality"] or "C") not in rule["params"]["criticality"]:
            continue
        link = f"/analyze/runs?run={i['run']}" if i["run"] else f"/#/proposal/{i['proposal']}"
        out.append(_event(rule, f"{i['proposal']}|{i['kind']}|{i['run']}", i["ts"], f"{i['kind'].capitalize()} on criticality {i['criticality']} item {i['item']}", i["detail"],
                          {"proposal": i["proposal"], "run": i["run"], "item": i["item"], "criticality": i["criticality"]}, link, profile, _site(by_id.get(i["proposal"])),
                          {"kind": i["kind"]}))
    return out


def _compensation(rule, incidents, by_id, profile):
    out, crit = [], rule["params"].get("criticality") or []
    for c in incidents["compensations"]:
        if crit and (c["criticality"] or "C") not in crit:
            continue
        out.append(_event(rule, c["run"], c["ts"], f"Compensation fired on {c['item']}", f"Run {c['run']} failed and was unwound by: {', '.join(c['steps']) or 'no steps recorded'}.",
                          {"proposal": c["proposal"], "run": c["run"], "item": c["item"], "criticality": c["criticality"]}, f"/analyze/runs?run={c['run']}", profile,
                          _site(by_id.get(c["proposal"])), {"steps": c["steps"]}))
    return out


def evaluate(rules, proposals, audit_rows, profile, now=None):
    """Events for every enabled rule, oldest first. Pure: does not record anything."""
    now = now or clock.now()
    props = list(proposals)
    runs = runs_mod.build_runs(audit_rows, props)
    incidents = metrics._incidents(props, runs)
    by_id = {p["id"]: p for p in props}
    events = []
    for r in rules:
        if not r.get("enabled", True):
            continue
        if r["type"] == "unapproved_age":
            events += _unapproved(r, props, profile, now)
        elif r["type"] == "error_rate":
            events += _error_rate(r, audit_rows, runs, props, profile, now)
        elif r["type"] == "drift":
            events += _drift(r, incidents, by_id, profile)
        elif r["type"] == "compensation":
            events += _compensation(r, incidents, by_id, profile)
    return sorted(events, key=lambda e: (e["ts"], e["id"]))


# ----------------------------------------------------------------------------------------------------------------- history
class EventLog:
    """Append-only JSONL of alert events. Recording is idempotent on the event id."""

    def __init__(self, path):
        self.path = path

    def _rows(self):
        if not os.path.exists(self.path):
            return []
        with _lock, open(self.path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def record(self, events):
        with _lock:
            known = {r["id"] for r in self._rows()}
            fresh = [{**e, "recorded_at": clock.iso()} for e in events if e["id"] not in known]
            if fresh:
                with open(self.path, "a", encoding="utf-8") as f:
                    for e in fresh:
                        f.write(json.dumps(e, default=str) + "\n")
            return fresh

    def history(self, limit=None):
        rows = sorted(self._rows(), key=lambda e: (e["ts"], e["id"]), reverse=True)
        return rows[:limit] if limit else rows
