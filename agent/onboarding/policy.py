"""Wizard step 5: validate the policy a site wants and show who approves what, from the customer profile.

Only the thresholds a forward-deployed engineer tunes per site are editable here. Risk weights and the rest of config/policy.json are shown
unchanged and stay editable by hand. A bad value is reported by key and the current policy is returned unchanged."""
import copy
import math

CRITICALITY = ("A", "B", "C")
STO_MODES = ("one_step", "two_step")
APPROVAL_LABELS = {"critical": "Criticality A items", "over_threshold": "Over the value threshold", "merge": "Master-data merges",
                   "requisition": "Purchase requisitions", "default": "Everything else"}


def _num(v, lo=0.0, hi=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("must be a number")
    if not math.isfinite(v):
        raise ValueError("must be a finite number")
    if v < lo or (hi is not None and v > hi):
        raise ValueError(f"must be between {lo:g} and {hi:g}" if hi is not None else f"must be {lo:g} or more")
    return v


def _int(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError("must be a whole number")
    return int(_num(v, lo, hi))


def _crit(v):
    if not isinstance(v, list) or not all(c in CRITICALITY for c in v):
        raise ValueError("must be a list of A, B or C")
    return sorted(set(v))


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


def _mode(v):
    if v not in STO_MODES:
        raise ValueError("must be one_step or two_step")
    return v


EDITABLE = {
    "approval_value_threshold": lambda v: _num(v, 0),
    "always_approve_criticality": _crit,
    "requisition_requires_approval": _bool,
    "eo_idle_months": lambda v: _int(v, 1, 120),
    "reconcile_tolerance": lambda v: _num(v, 0),
    "sto_mode": _mode,
}
EDITABLE_NESTED = {
    "auto_approve": {"enabled": _bool, "criticality": _crit, "max_value": lambda v: _num(v, 0)},
    "harmonize": {"merge_min": lambda v: _num(v, 0, 1), "block_min": lambda v: _num(v, 0, 1), "warn_text_min": lambda v: _num(v, 0, 1)},
}


def approvers(profile):
    """Who decides each kind of proposal: category, role, person and title from data/customer_profile.json."""
    out = []
    for cat, role in profile.d["approvers"].items():
        person = profile.person(role)
        out.append({"category": cat, "label": APPROVAL_LABELS.get(cat, cat), "role": role, "person": person["name"] if person else None,
                    "title": person["title"] if person else None, "email": profile.email(person) if person else None})
    return out


def validate(current, incoming, profile):
    """Returns {policy, errors:[{key, message}], changes:[{key, before, after}], approvers}."""
    new, errors, changes = copy.deepcopy(current), [], []

    def apply(key, check, value, target, name):
        try:
            clean = check(value)
        except ValueError as e:
            errors.append({"key": key, "message": f"{name} {e}"})
            return
        if target.get(name) != clean:
            changes.append({"key": key, "before": target.get(name), "after": clean})
            target[name] = clean
    for name, value in (incoming or {}).items():
        if name in EDITABLE:
            apply(name, EDITABLE[name], value, new, name)
        elif name in EDITABLE_NESTED:
            if not isinstance(value, dict):
                errors.append({"key": name, "message": f"{name} must be an object"})
                continue
            new.setdefault(name, {})
            for sub, v in value.items():
                if sub in EDITABLE_NESTED[name]:
                    apply(f"{name}.{sub}", EDITABLE_NESTED[name][sub], v, new[name], sub)
                else:
                    errors.append({"key": f"{name}.{sub}", "message": f"{name}.{sub} is not an editable setting"})
        else:
            errors.append({"key": name, "message": f"{name} is not an editable setting"})
    h = new.get("harmonize") or {}
    if "merge_min" in h and "block_min" in h and h["merge_min"] < h["block_min"]:
        errors.append({"key": "harmonize.merge_min", "message": "harmonize.merge_min must not be below block_min"})
    if errors:
        return {"policy": copy.deepcopy(current), "errors": errors, "changes": [], "approvers": approvers(profile)}
    return {"policy": new, "errors": [], "changes": changes, "approvers": approvers(profile)}
