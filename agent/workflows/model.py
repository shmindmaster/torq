"""Workflow files (config/workflows/*.json): load, validate-and-save, and route a proposal to the workflow whose selector matches it."""
import json
import os
import re
import tempfile

from ..onboarding.netguard import refuse_demo_write
from . import validator

LAB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DIR = os.path.join(LAB, "config", "workflows")
ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
RESERVED_IDS = ("meta", "validate", "simulate", "replay", "save")  # /api/workflows/<name> routes
WINDOWS_DEVICES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class WorkflowError(Exception):
    pass


class UnknownWorkflow(WorkflowError):
    pass


def matches(selector, proposal):
    """applies_to selector: types, scopes (both optional lists), flags_any (at least one flag present), flags_none (no flag present)."""
    sel = selector or {}
    flags = set(proposal.get("flags") or [])
    if sel.get("types") and proposal.get("type") not in sel["types"]:
        return False
    if sel.get("scopes") and proposal.get("scope") not in sel["scopes"]:
        return False
    if sel.get("flags_any") and not flags & set(sel["flags_any"]):
        return False
    return not (sel.get("flags_none") and flags & set(sel["flags_none"]))


def route(workflows, proposal):
    """The first workflow (already in priority order) whose selector matches, or None."""
    return next((w for w in workflows if matches(w.get("applies_to"), proposal)), None)


def order(workflows):
    return sorted(workflows, key=lambda w: (w.get("priority", 100), w.get("id", "")))


class WorkflowStore:
    def __init__(self, directory=None, roles=None):
        self.dir = directory or DEFAULT_DIR
        self.roles = roles
        self.problems = []  # files the last all() skipped: [{"file", "error"}]

    def _path(self, wid):
        if not isinstance(wid, str) or not ID_RE.fullmatch(wid) or wid in WINDOWS_DEVICES:
            raise UnknownWorkflow(f"Workflow id must be lower-case letters, digits and underscores, and not a reserved device name (got {wid!r})")
        return os.path.join(self.dir, wid + ".json")

    def all(self):
        """Every loadable workflow in priority order. A file that is not valid JSON, is not a well-shaped workflow, or whose id differs from its file name is
        skipped and listed in self.problems, so one bad file never breaks the others."""
        out, self.problems = [], []
        if os.path.isdir(self.dir):
            for name in sorted(os.listdir(self.dir)):
                if not name.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                        wf = json.load(f)
                except (OSError, ValueError) as e:
                    self.problems.append({"file": name, "error": f"not readable JSON: {e}"})
                    continue
                shape = validator.shape_errors(wf)
                if shape:
                    self.problems.append({"file": name, "error": "; ".join(f"{e['code']}: {e['message']}" for e in shape)})
                elif wf["id"] + ".json" != name:
                    self.problems.append({"file": name, "error": f"id '{wf['id']}' does not match the file name"})
                else:
                    out.append(wf)
        return order(out)

    def get(self, wid):
        path = self._path(wid)
        if not os.path.isfile(path):
            raise UnknownWorkflow(f"Unknown workflow {wid}")
        try:
            with open(path, encoding="utf-8") as f:
                wf = json.load(f)
        except ValueError as e:
            raise WorkflowError(f"{wid}.json is not valid JSON: {e}")
        shape = validator.shape_errors(wf)
        if shape:
            raise WorkflowError(f"{wid}.json is not a well-formed workflow: " + "; ".join(e["code"] for e in shape))
        return wf

    def save(self, workflow):
        """Validates first; an invalid workflow is refused and nothing is written."""
        refuse_demo_write("workflows", WorkflowError)
        wid = workflow.get("id") if isinstance(workflow, dict) else None
        if wid in RESERVED_IDS:
            raise WorkflowError(f"'{wid}' is the name of an API route and cannot be a workflow id")
        path = self._path(wid)
        result = validator.validate(workflow, self.roles)
        if not result["valid"]:
            raise WorkflowError("Not saved, the workflow has errors: " + "; ".join(f"{e['code']} ({e.get('node')})" for e in result["errors"]))
        os.makedirs(self.dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=wid + ".", suffix=".tmp", dir=self.dir)  # unique name: concurrent saves never share a temp file
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                json.dump(workflow, f, indent=2)
                f.write("\n")
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        return result
