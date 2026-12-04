"""Offline intent router: keyword rules plus the entities found in the question. No model, no network, same answer every time.

Each rule adds its weight to one intent when its pattern matches. The highest score at or above MIN_SCORE wins, ties go to the earlier intent in
ORDER. Anything that would change a record (draft_*) needs an imperative at the start of the question ("approve ...", "start a scan"), so a question
can never turn into an action by accident. Context carries the proposal on screen so "who needs to approve this?" works."""
import re
from dataclasses import dataclass, field

from . import entities

MIN_SCORE = 4
ORDER = ["draft_scan", "draft_approve", "draft_reject", "trace_execution", "explain_proposal", "value_record", "connection_health", "lookup_material",
         "find_proposals", "help"]

_LEAD = r"^\s*(?:please\s+|can you\s+|could you\s+|would you\s+|go ahead and\s+|let'?s\s+|i(?:'d| would) like to\s+|i want to\s+|i need to\s+)*"
RULES = [
    ("draft_scan", _LEAD + r"(?:start|run|kick off|trigger|launch|begin|do)\s+(?:a |an |the |another )?(?:new |fresh )?(?:re-?)?scan\b", 12),
    ("draft_scan", _LEAD + r"(?:re-?scan|scan now|scan again)\b", 12),
    ("draft_scan", r"\b(?:draft|prepare|queue up|set up)\s+(?:a |an |the )?(?:new )?scan\b", 12),
    ("draft_approve", _LEAD + r"approve\b", 12),
    ("draft_approve", r"\b(?:draft|prepare|write up|queue up|put together)\b.*\bapprov\w*", 12),
    ("draft_reject", _LEAD + r"(?:reject|decline|deny|turn down)\b", 12),
    ("draft_reject", r"\b(?:draft|prepare|write up|queue up|put together)\b.*\b(?:reject\w*|declin\w*)", 12),

    ("trace_execution", r"\bwhat did we (?:post|book|execute|do)\b", 9),
    ("trace_execution", r"\b(?:posted|posting|postings|booked)\b", 6),
    ("trace_execution", r"\b(?:documents?|docs?|doc numbers?|mat(?:erial)? docs?|invuse|deliver(?:y|ies)|goods (?:issue|receipt)|po numbers?|purchase orders?)\b", 5),
    ("trace_execution", r"\btrace\b|\baudit(?: trail| log| entries| history)?\b", 7),
    ("trace_execution", r"\bwhat happened\b", 8),
    ("trace_execution", r"\bdid (?:it|that|this|the .+?|\S+) (?:execute|go through|post|run|complete|succeed|work|reconcile)\b", 8),
    ("trace_execution", r"\b(?:execution|reconcil\w*|compensat\w*|reversal|reversed)\b", 3),

    ("explain_proposal", r"\bwhy\b", 6),
    ("explain_proposal", r"\bexplain\b|\bwalk me through\b|\btell me (?:more )?about\b|\bdetails? (?:of|on|for)\b", 6),
    ("explain_proposal", r"\bwaiting (?:on|for)\b|\bawaiting\b.*\b(?:from|on)\b", 4),
    ("explain_proposal", r"\bwho (?:needs?|has|must|should|will|is|are|can)\b.*\b(?:approv\w*|decid\w*|sign\w*)", 7),
    ("explain_proposal", r"\b(?:blocking|holding up|stuck)\b", 6),
    ("explain_proposal", r"\b(?:routed|routing|policy|rule|threshold|evidence|rationale|reasoning|reason|logic)\b", 4),
    ("explain_proposal", r"\bapprover\b|\bapproval chain\b", 3),

    ("value_record", r"\bhow much\b.*\b(?:sav\w*|avoid\w*|release\w*|consolidat\w*|prevent\w*|worth)\b", 9),
    ("value_record", r"\b(?:value record|roi|savings?|saved|purchases? avoided|working capital|stockouts? prevented|duplicate value|business case)\b", 8),
    ("value_record", r"\bavoid(?:ed|ing)?\b", 6),
    ("value_record", r"\bhow much\b", 3),

    ("connection_health", r"\bis (?:sap|maximo|the (?:sap|maximo))\b.*\b(?:up|down|ok|okay|working|reachable|online|connected|healthy|alive|available)\b", 9),
    ("connection_health", r"\b(?:connections?|connectivity|health|healthy|latency|reachable|online|offline|heartbeat)\b", 6),
    ("connection_health", r"\b(?:sap|maximo)\b.*\b(?:down|status)\b", 4),

    ("lookup_material", r"\b(?:duplicates?(?!\s+proposals?)|dupes?|interchang\w+|alternates?|alternatives?|substitutes?|equivalents?|cross[- ]?ref\w*|same part|twins?)\b", 8),
    ("lookup_material", r"\breserv\w*|\bwork orders?\b|\bwos?\b|\ballocated\b", 6),
    ("lookup_material", r"\b(?:stock|on[- ]hand|in stock|balances?|inventory|how many|available|availability)\b", 5),
    ("lookup_material", r"\bwhere (?:is|are|can i find)\b|\blook ?up\b|\bfind (?:the )?(?:part|item|material)\b|\bwhat do we have\b", 5),

    ("find_proposals", r"\b(?:list|show|find|which|what|give me|any)\b.*\b(?:proposals?|transfers?|requisitions?|merges?|exceptions?|approvals?)\b", 6),
    ("find_proposals", r"\b(?:duplicate|merge) proposals?\b", 8),
    ("find_proposals", r"\bwhat (?:did|has|have) \w+ (?:approved?|rejected?|decided|signed off)\b|\bwho (?:approved|rejected|decided)\b", 8),
    ("find_proposals", r"\bwhich\b.*\b(?:are|is)\b.*\b(?:critical|waiting|pending|open|rejected|blocked)\b", 6),
    ("find_proposals", r"\b(?:waiting|pending|awaiting|open|outstanding|unapproved|rejected|blocked)\b", 3),
    ("find_proposals", r"\b(?:inbox|queue|backlog|work ?list)\b", 5),
    ("find_proposals", r"\bwhat needs\b|\bneeds? (?:my |our )?(?:approval|attention|review|decision)\b|\bto approve\b", 6),
    ("find_proposals", r"\bwhat(?:'s| is) (?:waiting|pending|open|outstanding|blocked)\b", 6),

    ("help", r"\bwhat can you do\b|\bhelp\b|\bhow do (?:i|you)\b|\bwhat (?:are|can) you\b|^\s*(?:hi|hello|hey)\b|\bcapabilities\b", 8),
]
DECIDED_BY = re.compile(r"\bwhat (?:did|has|have) \w+ (?:approved?|rejected?|decided|signed off)\b", re.I)
COMPILED = [(intent, re.compile(rx, re.I), w) for intent, rx, w in RULES]


@dataclass
class Plan:
    intent: str
    args: dict = field(default_factory=dict)
    score: float = 0.0
    matched: list = field(default_factory=list)


def _focus(q):
    t = q.lower()
    if re.search(r"\bduplicates?\b|\bdupes?\b|interchang|alternates?|alternatives?|substitutes?|equivalents?|cross[- ]?ref|same part|twins?", t):
        return "duplicates"
    if re.search(r"reserv|work orders?|\bwos?\b|allocated", t):
        return "reservations"
    if re.search(r"\bstock\b|on[- ]hand|balances?|inventory|how many|available|availability", t):
        return "stock"
    return "overview"


def _window_args(ent):
    w = ent.window
    return {"days": w["days"], "since": w["since"], "until": w["until"], "window": w["label"]} if w else {}


def route(question, catalog, context=None, today=None):
    q = str(question or "").strip()
    ctx = context or {}
    ent = entities.extract(q, catalog, today)
    scores, matched = {}, {}
    for intent, rx, w in COMPILED:
        if rx.search(q):
            scores[intent] = scores.get(intent, 0) + w
            matched.setdefault(intent, []).append(rx.pattern[:40])
    pid = ent.proposal_ids[0] if ent.proposal_ids else None
    subject = bool(pid or ent.items or ent.assets)
    if pid:
        for k in ("explain_proposal", "trace_execution"):
            if k in scores:
                scores[k] += 2
    best = max(((s, -ORDER.index(i), i) for i, s in scores.items()), default=(0, 0, "unknown"))
    score, _, intent = best
    if score < MIN_SCORE:
        if pid:  # a bare proposal id, part number or asset tag gets the obvious answer
            return Plan("explain_proposal", {"proposal_id": pid}, 1.0, ["bare id"])
        if ent.items or ent.assets:
            args = {"focus": "overview"}
            args["item" if ent.items else "asset"] = (ent.items or ent.assets)[0]
            return Plan("lookup_material", args, 1.0, ["bare part"])
        return Plan("unknown", {}, score)
    args = {}
    if pid:
        args["proposal_id"] = pid
    if ent.items:
        args["item"] = ent.items[0]
    if ent.assets:
        args["asset"] = ent.assets[0]
    if intent == "explain_proposal" and not subject and not ctx.get("proposal"):
        intent = "find_proposals"  # "who needs to approve?" with nothing named: list what is waiting
        args.setdefault("status", "waiting")
    if intent in ("explain_proposal", "trace_execution", "draft_approve", "draft_reject") and not subject and ctx.get("proposal"):
        args["proposal_id"] = ctx["proposal"]
    if intent in ("lookup_material",) and not subject and ctx.get("item"):
        args["item"] = ctx["item"]
    if ent.plants:
        args["plant"] = ent.plants[0]
    if ent.storerooms:
        args["storeroom"] = ent.storerooms[0]
    if ent.people:
        args["person"] = ent.people[0]
    if intent == "find_proposals":
        if ent.people and DECIDED_BY.search(q):
            args["decided_by"] = ent.people[0]
            args.pop("person", None)
        elif ent.people:
            args["approver"] = ent.people[0]
            args.setdefault("status", "waiting")
        if ent.free_text:
            args["query"] = ent.free_text
        for k, v in (("criticality", ent.criticality), ("type", ent.type), ("status", ent.status)):
            if v:
                args[k] = v
        args.update(_window_args(ent))
    elif intent == "value_record":
        args.update(_window_args(ent))
    elif intent == "lookup_material":
        args["focus"] = _focus(q)
        if ent.free_text:
            args["query"] = ent.free_text
    elif intent in ("draft_approve", "draft_reject"):
        text = ent.quoted
        args["comment" if intent == "draft_approve" else "reason"] = text
        if ent.type:
            args["type"] = ent.type
    elif intent == "trace_execution":
        if ent.free_text and not (pid or ent.items):
            args["query"] = ent.free_text
    elif intent == "explain_proposal" and ent.type:
        args["type"] = ent.type
    if intent in ("draft_scan", "help", "connection_health"):
        args = {k: v for k, v in args.items() if k in ()}
    return Plan(intent, {k: v for k, v in args.items() if v is not None}, float(score), matched.get(intent, []))
