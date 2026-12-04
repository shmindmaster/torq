"""The assistant: question in, structured answer out. Offline by default (rule router + deterministic tools + composer); with ASSISTANT_LLM=1 an LLM may pick
the tools and phrase the answer, but the tools, the citations and every write path stay the same.

`ask` returns a JSON-ready dict:
  question, intent, mode ("rules" | "llm"), plan {intent, args}, tools [{name, args, ok, error}], title, text, blocks, citations, drafts, suggestions, context, error
"""
import dataclasses
import datetime as dt
import os

from . import compose, router
from .models import Citation
from .drafts import Drafts
from .toolbox import Toolbox
from .workspace import Workspace

MAX_QUESTION = 2000
TITLES = {"find_proposals": "Proposals", "explain_proposal": "Proposal explained", "lookup_material": "Material", "trace_execution": "Execution trace", "value_record": "Value record",
          "connection_health": "Connections", "draft_approve": "Draft approval", "draft_reject": "Draft rejection", "draft_scan": "Draft scan", "help": "Help", "unknown": "Not sure"}
DEFAULT_SUGGESTIONS = ["What is waiting for approval?", "Why is SEAL-3300 waiting on Marcus?", "What did we post for the P-207A seal?", "Show duplicates of 6205 bearings",
                       "How much did we avoid buying this week at Geismar?", "Are there open reservations on BLT-B68?", "Is SAP up?", "Start a scan"]
DRAFTS = ("draft_approve", "draft_reject", "draft_scan")


def llm_enabled(env=None):
    return str((env if env is not None else os.environ).get("ASSISTANT_LLM", "")).strip() == "1"


class Assistant:
    def __init__(self, orch, llm=None, env=None):
        """llm: False forces the offline path; None follows ASSISTANT_LLM; an object with .answer(...) is used as the LLM client (tests inject a fake)."""
        self.orch = orch
        self.ws = Workspace(orch)
        self.drafts = Drafts(orch, self.ws)
        self._llm = llm
        self.env = env

    # ------------------------------------------------------------------ mode
    def _llm_client(self):
        if self._llm is False:
            return None
        if self._llm is not None:
            return self._llm
        if llm_enabled(self.env):
            from .llm import AzureChat
            return AzureChat.from_env(self.env)
        return None

    @property
    def mode(self):
        return "llm" if self._llm_client() else "rules"

    def status(self):
        from .llm import configured
        c = self._llm_client()
        return {"mode": "llm" if c else "rules", "llm_requested": self._llm is not False and (self._llm is not None or llm_enabled(self.env)),
                "llm_configured": bool(c) or configured(self.env), "writes": "never: drafts only, a named person submits"}

    # ------------------------------------------------------------------ suggestions
    def suggestions(self, context=None):
        ctx = context or {}
        return (["Why is this waiting?", "What was posted for this?", "Draft an approval for this with a comment"] if ctx.get("proposal") else []) + DEFAULT_SUGGESTIONS

    # ------------------------------------------------------------------ ask
    def ask(self, question, context=None):
        q = str(question or "").strip()
        ctx = {k: v for k, v in (context or {}).items() if k in ("proposal", "item") and isinstance(v, str)}
        base = {"question": q[:MAX_QUESTION], "intent": "unknown", "mode": "rules", "plan": {"intent": "unknown", "args": {}}, "tools": [], "title": "", "text": "", "blocks": [],
                "citations": [], "drafts": [], "suggestions": [], "context": ctx, "error": None}
        if not q:
            return {**base, "text": "Ask a question about proposals, parts, executions, value or connections.", "error": "empty", "suggestions": self.suggestions(ctx)}
        if len(q) > MAX_QUESTION:
            return {**base, "question": q[:200], "text": f"That is too long: keep it under {MAX_QUESTION} characters.", "error": "too_long", "suggestions": self.suggestions(ctx)}
        box = Toolbox(self.orch, self.ws, q, self.drafts)
        try:
            catalog = self.ws.catalog()
        except Exception:  # noqa: BLE001  Maximo unreachable: ids, assets and plants still resolve
            from .catalog import Catalog
            catalog = Catalog.from_parts([], self.orch.cfg.profile, self.orch.cfg.storerooms)
        plan = router.route(q, catalog, ctx, self.ws.today)
        llm = self._llm_client()
        if llm:
            box.scope_drafts(plan.intent, self._draft_target(box, plan))
            ans = self._ask_llm(llm, q, ctx, box, base)
            if ans:
                return ans
            base["llm_fallback"] = True
            box = Toolbox(self.orch, self.ws, q, self.drafts)
        return self._ask_rules(q, plan, ctx, box, base)

    @staticmethod
    def _draft_target(box, plan):
        """The proposal the person's question names, for a draft question. None when it is not a draft question, names no proposal, or the name is ambiguous."""
        if plan.intent not in ("draft_approve", "draft_reject"):
            return None
        try:
            return box.resolve_proposal(plan.args, "draft")
        except Exception:  # noqa: BLE001  not found or ambiguous: no draft is allowed, the offline answer asks which one
            return None

    # ------------------------------------------------------------------ offline path
    def _call_args(self, plan):
        a = dict(plan.args)
        i = plan.intent
        if i == "lookup_material":
            a["itemnum"] = a.pop("item", None)
        if i == "draft_reject" and "reason" not in a:
            a["reason"] = ""
        return a

    def _ask_rules(self, q, plan, ctx, box, base):
        out = {**base, "intent": plan.intent, "plan": {"intent": plan.intent, "args": plan.args}, "title": TITLES[plan.intent]}
        if plan.intent == "unknown":
            return self._finish(out, compose.unknown(), box, [], ctx)
        if plan.intent == "help":
            return self._finish(out, compose.help_answer(), box, [], ctx)
        outcome = box.run(plan.intent, self._call_args(plan))
        return self._finish(out, self._compose_outcome(outcome, plan.args), box, [outcome], ctx)

    # ------------------------------------------------------------------ composing
    def _compose_outcome(self, o, plan_args):
        if o.error:
            if o.error_code == "ambiguous":
                rows = [[compose.proposal_cell(r.id), r.type.replace("_", " "), r.status, r.summary] for r in o.candidates]
                return {"text": f"There is more than one open proposal for {o.args.get('item') or o.args.get('asset')}: " + "; ".join(f"{r.id} ({r.type.replace('_', ' ')})" for r in o.candidates)
                        + ". Say which one, or add the type, for example \"approve the merge\".",
                        "blocks": [{"type": "table", "title": "Which one?", "columns": ["Proposal", "Type", "Status", "Summary"], "rows": rows}],
                        "suggestions": [f"{o.name.replace('draft_', '')} {r.id}" for r in o.candidates]}
            return {"text": o.error, "blocks": [{"type": "notice", "text": o.error}]}
        r, n = o.result, o.name
        if n == "find_proposals":
            return compose.find_proposals(r, o.args)
        if n == "explain_proposal":
            return compose.explain(r, plan_args.get("person"))
        if n == "lookup_material":
            pn = self.orch.cfg.profile.plant_name(o.args["plant"]) if o.args.get("plant") else None
            return compose.lookup(r, pn)
        if n == "trace_execution":
            return compose.trace(r)
        if n == "value_record":
            if plan_args.get("window"):
                r = dataclasses.replace(r, window=plan_args["window"])
            return compose.value(r)
        if n == "connection_health":
            return compose.health(r)
        return compose.draft(r)

    def _finish(self, out, composed, box, outcomes, ctx, text=None):
        """Attach citations, drafts, tool calls, follow-up suggestions and the context for the next question."""
        cites, drafts = [], []
        for o in outcomes:
            r = o.result
            if r is not None and not o.error:
                cites += [c.to_dict() if isinstance(c, Citation) else c for c in getattr(r, "citations", [])]
                if o.name in DRAFTS:
                    drafts.append(r.to_dict())
        seen, uniq = set(), []
        for c in cites:
            if (c["kind"], c["id"]) not in seen:
                seen.add((c["kind"], c["id"]))
                uniq.append(c)
        err = next((o.error_code for o in outcomes if o.error), None)
        pid = next((c["id"] for c in uniq if c["kind"] == "proposal"), None) if out["intent"] in ("explain_proposal", "trace_execution") or drafts else None
        pid = pid or next((d["proposal_id"] for d in drafts if d.get("proposal_id")), None)
        context = {**ctx, **({"proposal": pid} if pid else {})}
        out.update(text=text or composed["text"], blocks=composed["blocks"], citations=uniq, drafts=drafts, error=err, context=context,
                   tools=[{"name": o.name, "args": o.args, "ok": not o.error, "error": o.error} for o in outcomes],
                   suggestions=composed.get("suggestions") or self._follow_ups(out["intent"], context))
        return out

    def _follow_ups(self, intent, ctx):
        if ctx.get("proposal") and intent in ("explain_proposal", "trace_execution", "find_proposals"):
            return ["What was posted for this?", "Why is this waiting?", "Draft an approval for this with a comment"][:3]
        return self.suggestions(ctx)[:4]

    # ------------------------------------------------------------------ LLM path (agent/assistant/llm.py)
    def _ask_llm(self, llm, q, ctx, box, base):
        """The model may only call the nine tools and phrase what they returned. Any failure falls back to the offline answer."""
        try:
            reply = llm.answer(q, ctx, box)
        except Exception as e:  # noqa: BLE001  never print the key or the request; the type is enough
            base["llm_error"] = type(e).__name__
            return None
        outcomes = box.calls
        first = next((o for o in outcomes if not o.error), None)
        if not first or not reply or not reply.get("text"):
            return None
        out = {**base, "mode": "llm", "intent": first.name, "plan": {"intent": first.name, "args": first.args}, "title": TITLES.get(first.name, "Answer")}
        blocks, texts = [], []
        for o in outcomes:
            c = self._compose_outcome(o, {})
            blocks += c["blocks"]
            texts.append(c["text"])
        composed = {"text": "\n".join(texts), "blocks": blocks}
        return self._finish(out, composed, box, outcomes, ctx, text=reply["text"])
