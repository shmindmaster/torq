"""The assistant's tool registry: names, JSON schemas (what the LLM mode is offered), and one `run` that validates arguments, resolves "the proposal for this item"
and calls the tool. The offline router and the LLM mode both go through here, so they can only do what these nine functions do: six reads and three drafts."""
from dataclasses import dataclass
from typing import Any, Optional

from . import workspace as ws
from .drafts import DraftError, Drafts
from .models import ToolError
from .tools import Tools

PLANT = {"type": "string", "description": "SAP plant: 1710 (Pasadena Works) or 1720 (Geismar Works)"}
PROPOSAL_ID = {"type": "string", "description": "Proposal id such as P-995BFE70"}
ITEM = {"type": "string", "description": "Maximo item number such as SEAL-3300"}
ASSET = {"type": "string", "description": "Asset tag such as P-207A"}


def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


SPECS = {
    "find_proposals": ("List proposals, filtered. status may be waiting, approved, open, executed, rejected, blocked, failed or compensated.",
                       _obj({"plant": PLANT, "criticality": {"type": "string", "enum": ["A", "B", "C"]}, "type": {"type": "string", "enum": ["transfer", "requisition", "duplicate_item", "eo_review", "reconciliation_drift"]},
                             "status": {"type": "string"}, "approver": {"type": "string", "description": "Full name of the person policy expects to decide"},
                             "decided_by": {"type": "string", "description": "Full name of a person who approved or rejected"}, "item": ITEM, "query": {"type": "string"},
                             "since": {"type": "string", "description": "ISO date"}, "until": {"type": "string", "description": "ISO date"}})),
    "explain_proposal": ("Explain one proposal: evidence, the policy rule that routed it, the approver and where it stands. Give a proposal id, or an item or asset.",
                         _obj({"proposal_id": PROPOSAL_ID, "item": ITEM, "asset": ASSET})),
    "lookup_material": ("Look up a material across SAP and Maximo: stock by plant and storage location, open reservations, duplicates and interchange.",
                        _obj({"itemnum": ITEM, "asset": ASSET, "query": {"type": "string", "description": "Words or part numbers, e.g. 6205 bearings"}, "plant": PLANT,
                              "focus": {"type": "string", "enum": ["overview", "stock", "reservations", "duplicates"]}})),
    "trace_execution": ("Trace what was posted for a proposal: SAP and Maximo documents, reconciliation and audit entries. Give a proposal id, item or asset.",
                        _obj({"proposal_id": PROPOSAL_ID, "item": ITEM, "asset": ASSET, "query": {"type": "string"}})),
    "value_record": ("The value record: executed and reconciled outcomes versus recommended, optionally for one receiving plant and a window of execution dates.",
                     _obj({"plant": PLANT, "since": {"type": "string", "description": "ISO date"}, "until": {"type": "string", "description": "ISO date"}})),
    "connection_health": ("Health of the SAP and Maximo connections.", _obj({})),
    "draft_approve": ("Prepare an approval with an optional comment for a person to submit. Changes nothing until they do.", _obj({"proposal_id": PROPOSAL_ID, "item": ITEM, "comment": {"type": "string"}})),
    "draft_reject": ("Prepare a rejection with a reason for a person to submit. Changes nothing until they do.", _obj({"proposal_id": PROPOSAL_ID, "item": ITEM, "reason": {"type": "string"}}, ["reason"])),
    "draft_scan": ("Prepare a scan of both systems for a person to submit. Changes nothing until they do.", _obj({})),
}
DRAFT_TOOLS = ("draft_approve", "draft_reject", "draft_scan")
READS = ("find_proposals", "explain_proposal", "lookup_material", "trace_execution", "value_record", "connection_health")


class BadArguments(ValueError):
    """An argument of the wrong type or outside its enum. The caller (a person over HTTP, or the model) gets the message and can correct it."""


def check_args(name, args):
    """Every argument must match its schema: text where text is expected, one of the listed values where there is an enum. Lists and objects never pass for text."""
    props = SPECS[name][1]["properties"]
    for k, v in args.items():
        spec = props[k]
        if spec.get("type") == "string" and not isinstance(v, str):
            raise BadArguments(f"{k} must be text, not {type(v).__name__}.")
        if "enum" in spec and v not in spec["enum"]:
            raise BadArguments(f"{k} must be one of {', '.join(spec['enum'])}.")


class OutOfScope(Exception):
    """A draft call outside the action and proposal the person asked for in this question."""


class Ambiguous(Exception):
    def __init__(self, candidates):
        super().__init__("more than one open proposal")
        self.candidates = candidates


@dataclass
class Outcome:
    name: str
    args: dict
    result: Any = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    candidates: Optional[list] = None


def openai_tools():
    return [{"type": "function", "function": {"name": n, "description": d, "parameters": schema}} for n, (d, schema) in SPECS.items()]


class Toolbox:
    def __init__(self, orch, workspace=None, question="", drafts=None):
        self.ws = workspace or ws.Workspace(orch)
        self.tools = Tools(orch, self.ws)
        self.drafts = drafts or Drafts(orch, self.ws)
        self.question = question
        self.calls = []
        self.draft_scope = None    # None: unrestricted (the offline path runs exactly the plan). The LLM path sets (tool, proposal id): only that draft, once
        self.drafts_made = 0

    # ------------------------------------------------------------------ resolving "the proposal for this item"
    def resolve_proposal(self, args, purpose):
        if args.get("proposal_id"):
            return args["proposal_id"]
        if args.get("item"):
            items = [args["item"]]
        elif args.get("asset"):
            items = self.ws.asset_items(args["asset"], args.get("query") or "")
        else:
            raise ToolError("Name a proposal id, an item number or an asset tag.")
        cands = [p for p in self.ws.proposals_for_items(items) if p["type"] != "rebook" and (not args.get("type") or p["type"] == args["type"])]
        if purpose == "draft":
            cands = [p for p in cands if p.get("actionable") and p["status"] not in ("executed", "rejected")]
        if not cands:
            raise ToolError(f"No {'open ' if purpose == 'draft' else ''}proposal involves {args.get('item') or args.get('asset')}.")
        cands.sort(key=lambda p: (not p.get("actionable"), p["status"] not in ws.WAITING, -p["risk"]["score"], p["type"]))
        if purpose == "draft" and len(cands) > 1 and not args.get("type"):
            raise Ambiguous([self.tools.row(p) for p in cands])
        return cands[0]["id"]

    def scope_drafts(self, tool, proposal_id=None):
        """Allow exactly one draft this turn: `tool` (a draft tool name; any other name allows none) on `proposal_id` (None for a scan, or when the target is unknown)."""
        self.draft_scope, self.drafts_made = (tool, proposal_id), 0

    def _allow_kind(self, name):
        """Refuse a wrong kind before anything is looked up."""
        if self.draft_scope is not None and name != self.draft_scope[0]:
            raise OutOfScope("That draft was not asked for. Drafts are only prepared for the action and the proposal the person named in their question.")

    def _allow_draft(self, name, pid):
        """Raise OutOfScope unless this is the one draft the person asked for this turn. `pid` is the resolved proposal (None for a scan)."""
        if self.draft_scope is None:
            return
        tool, target = self.draft_scope
        if name != tool or (name != "draft_scan" and (target is None or pid != target)):
            raise OutOfScope("That draft was not asked for. Drafts are only prepared for the action and the proposal the person named in their question.")
        if self.drafts_made >= 1:
            raise OutOfScope("Only one draft can be prepared per question.")

    # ------------------------------------------------------------------ run one tool
    def run(self, name, args):
        if name not in SPECS:
            return self._record(Outcome(name, args, error=f"Unknown tool {name}.", error_code="bad_tool"))
        allowed = SPECS[name][1]["properties"]
        args = {k: v for k, v in (args or {}).items() if k in allowed and v not in (None, "")}
        out = Outcome(name, args)
        try:
            check_args(name, args)
            if name == "explain_proposal":
                out.result = self.tools.explain_proposal(self.resolve_proposal(args, "explain"))
            elif name == "trace_execution":
                out.result = self.tools.trace_execution(**args)
            elif name == "draft_approve":
                self._allow_kind(name)
                pid = self.resolve_proposal(args, "draft")
                self._allow_draft(name, pid)
                out.result = self.drafts.draft_approve(pid, args.get("comment"), self.question)
                self.drafts_made += 1
            elif name == "draft_reject":
                self._allow_kind(name)
                pid = self.resolve_proposal(args, "draft")
                self._allow_draft(name, pid)
                out.result = self.drafts.draft_reject(pid, args.get("reason"), self.question)
                self.drafts_made += 1
            elif name == "draft_scan":
                self._allow_kind(name)
                self._allow_draft(name, None)
                out.result = self.drafts.draft_scan(self.question)
                self.drafts_made += 1
            else:
                out.result = getattr(self.tools, name)(**args)
        except BadArguments as e:
            out.error, out.error_code = str(e), "bad_args"
        except OutOfScope as e:
            out.error, out.error_code = str(e), "not_asked"
        except Ambiguous as e:
            out.error, out.error_code, out.candidates = "more than one open proposal matches", "ambiguous", e.candidates
        except (ToolError, DraftError) as e:
            out.error, out.error_code = str(e), "not_found" if isinstance(e, ToolError) else "draft_error"
        except TypeError as e:
            out.error, out.error_code = f"Bad arguments for {name}: {e}", "bad_args"
        except Exception as e:  # noqa: BLE001  a system that cannot be read must not crash the chat
            out.error, out.error_code = f"Could not read the systems: {type(e).__name__}: {str(e)[:160]}", "unavailable"
        return self._record(out)

    def _record(self, out):
        self.calls.append(out)
        return out
