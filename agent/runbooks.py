"""Runbooks (config/runbooks/*.json): one deterministic procedure per kind of proposal, with preconditions, ordered steps (the SAP/Maximo call each makes), the reversal
and the approval rule. The executor labels every step it records with its runbook step, so the timeline reads like the procedure."""
import fnmatch
import json
import os

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "runbooks")


def load():
    out = {}
    for f in sorted(os.listdir(DIR)):
        if f.endswith(".json"):
            with open(os.path.join(DIR, f), encoding="utf-8") as fh:
                d = json.load(fh)
            out[d["id"]] = d
    return out


def select(p, rbs=None):
    """The runbook for a proposal: E&O redeploys and cross-plant/intra-plant transfers by scope, then by type."""
    rbs = rbs or load()
    best, score = None, -1
    for rb in rbs.values():
        a = rb["applies_to"]
        if a.get("type") != p.get("type"):
            continue
        if "scope" in a and a["scope"] != p.get("scope"):
            continue
        if "flags" in a and not set(a["flags"]) <= set(p.get("flags") or []):
            continue
        sc = len(a) + (1 if "flags" in a else 0)  # a flag-specific runbook beats the plain one for the same type
        if sc > score:
            best, score = rb, sc
    return best


def label(rb, code):
    """Where a recorded step sits in the runbook: {"runbook", "step": "3 of 6" | "reversal", "n", "title"} or None."""
    for s in rb["steps"]:
        if any(fnmatch.fnmatchcase(code, pat) for pat in s["codes"]):
            return {"runbook": rb["id"], "step": f"{s['n']} of {len(rb['steps'])}", "n": s["n"], "title": s["title"]}
    for r in rb["reversal"]:
        if any(fnmatch.fnmatchcase(code, pat) for pat in r["codes"]):
            return {"runbook": rb["id"], "step": "reversal", "n": None, "title": r["title"]}
    return None
