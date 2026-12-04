"""Guardrails: the few policy.json values an operator may change, with validation, a what-if comparison and a runtime override.
config/policy.json stays the shipped default; a saved change is written to <runtime>/policy_override.json (and audited), so a reset returns to the default."""
import copy
import json
import os

OVERRIDE = "policy_override.json"
CRIT = ["A", "B", "C"]
TYPES = ["transfer", "requisition"]
SCOPES = ["intra_plant", "cross_plant"]

FIELDS = [
    {"key": "approval_value_threshold", "label": "Approval value threshold (USD)", "kind": "number", "help": "Anything worth more than this always needs a human."},
    {"key": "always_approve_criticality", "label": "Criticality that always needs a human", "kind": "criticality", "help": "Items in these classes are never auto-approved."},
    {"key": "auto_approve.enabled", "label": "Auto-approve enabled", "kind": "bool", "help": "Master switch for policy auto-approval (still dry-run unless executed)."},
    {"key": "auto_approve.criticality", "label": "Auto-approve criticality", "kind": "criticality", "help": "Only these classes may be auto-approved."},
    {"key": "auto_approve.max_value", "label": "Auto-approve maximum value (USD)", "kind": "number", "help": "Auto-approval stops above this value."},
    {"key": "auto_approve.types", "label": "Auto-approve proposal types", "kind": "types", "help": "Merges and drift adjustments are always human decisions."},
    {"key": "auto_approve.scopes", "label": "Auto-approve scopes", "kind": "scopes", "help": "intra_plant stays inside one plant; cross_plant crosses a plant boundary."},
    {"key": "eo_idle_months", "label": "Excess and obsolete idle months", "kind": "number", "help": "Stock with no issue for this long is flagged as excess and obsolete."},
]


def _number(v, key, minimum, strict=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{key} must be a number")
    if v < minimum or (strict and v == minimum):
        raise ValueError(f"{key} must be {'above' if strict else 'at least'} {minimum:g}")
    return v


def _subset(v, key, allowed):
    if not isinstance(v, list) or any(x not in allowed for x in v):
        raise ValueError(f"{key} must be a list drawn from {', '.join(allowed)}")
    return sorted(set(v), key=allowed.index)


def merged(policy, changes):
    """The policy with `changes` applied, or AgentError. Only the guardrail keys are accepted."""
    if not isinstance(changes, dict) or not changes:
        raise ValueError("No changes given")
    pol = copy.deepcopy(policy)
    for k, v in changes.items():
        if k == "approval_value_threshold":
            pol[k] = _number(v, k, 0)
        elif k == "eo_idle_months":
            pol[k] = _number(v, k, 0, strict=True)
        elif k == "always_approve_criticality":
            pol[k] = _subset(v, k, CRIT)
        elif k == "auto_approve":
            if not isinstance(v, dict):
                raise ValueError("auto_approve must be an object")
            ap = pol["auto_approve"]
            for ak, av in v.items():
                if ak == "enabled":
                    if not isinstance(av, bool):
                        raise ValueError("auto_approve.enabled must be true or false")
                    ap[ak] = av
                elif ak == "max_value":
                    ap[ak] = _number(av, "auto_approve.max_value", 0)
                elif ak == "criticality":
                    ap[ak] = _subset(av, "auto_approve.criticality", CRIT)
                elif ak == "types":
                    ap[ak] = _subset(av, "auto_approve.types", TYPES)
                elif ak == "scopes":
                    ap[ak] = _subset(av, "auto_approve.scopes", SCOPES)
                else:
                    raise ValueError(f"Unknown guardrail auto_approve.{ak}")
        else:
            raise ValueError(f"Unknown guardrail {k}")
    return pol


def values(policy):
    return {"approval_value_threshold": policy["approval_value_threshold"], "always_approve_criticality": policy["always_approve_criticality"],
            "auto_approve": dict(policy["auto_approve"]), "eo_idle_months": policy["eo_idle_months"]}


def route(p):
    """Where a proposal goes under the policy: the label the what-if compares."""
    a = p.get("approval") or {}
    if not p.get("actionable", True) or not a.get("required", True) and not a.get("auto_approvable"):
        return "informational"
    if a.get("auto_approvable"):
        return "auto-approve"
    if (a.get("reasons") or [""])[0].startswith("Default human"):
        return "human approval (default review)"
    return "human approval (mandatory)"


def compare(base, alt):
    """What-if: two analyses of the same snapshot, keyed by proposal id."""
    b, a = {p["id"]: p for p in base}, {p["id"]: p for p in alt}
    brief = lambda p: {"id": p["id"], "item": p["item"], "type": p["type"], "scope": p.get("scope"), "value": p.get("value"), "criticality": p.get("criticality")}  # noqa: E731
    changes, unchanged = [], 0
    for pid in b.keys() & a.keys():
        r0, r1 = route(b[pid]), route(a[pid])
        if r0 == r1:
            unchanged += 1
        else:
            changes.append({**brief(a[pid]), "from": r0, "to": r1, "reasons_before": b[pid]["approval"]["reasons"], "reasons_after": a[pid]["approval"]["reasons"]})
    order = lambda x: (x["item"], x["type"])  # noqa: E731
    return {"changes": sorted(changes, key=order), "gone": sorted((brief(b[i]) | {"route": route(b[i])} for i in b.keys() - a.keys()), key=order),
            "new": sorted((brief(a[i]) | {"route": route(a[i])} for i in a.keys() - b.keys()), key=order), "unchanged": unchanged,
            "routes_before": _tally(base), "routes_after": _tally(alt)}


def _tally(props):
    out = {}
    for p in props:
        r = route(p)
        out[r] = out.get(r, 0) + 1
    return out


def load_override(runtime_dir):
    path = os.path.join(runtime_dir, OVERRIDE)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_override(runtime_dir, pol):
    with open(os.path.join(runtime_dir, OVERRIDE), "w", encoding="utf-8") as f:
        json.dump(values(pol), f, indent=1)
