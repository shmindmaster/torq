"""Checks an LLM answer against what the tools actually returned, beyond the ids llm.py already checks.

Tool results carry text that other people and systems wrote: material descriptions from SAP and Maximo, approval comments and reasons, audit summaries. A
planted "approved by X" or "total $999,999" in that text must not become a fact in the answer. So the facts are collected only from structured fields (JSON
numbers, ids, names, statuses, the agent's own composed sentences) and never from the free-text keys in UNTRUSTED. The answer is rejected when it states
  - a number or dollar amount the structured fields do not contain (or the person's question),
  - "approved by X" / "rejected by X" for someone who did not make that decision,
  - "submitted/decided/waiting on X" for a name the structured fields do not contain,
  - an "is approved / is executed ..." status the record does not show.
A rejected answer falls back to the rule-composed one, which is built from the same structured fields."""
import re

# Keys whose values are free text written by people or by the connected systems.
UNTRUSTED = frozenset({"description", "summary", "message", "comment", "reason", "detail", "note", "notes", "text", "recorded_text", "question", "last_error", "long_description"})

NUMBER = re.compile(r"(?<![\w.])(\$?)(\d[\d,]*(?:\.\d+)?)(\s?[kKmM])?(?![\w])")
NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
                "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100, "thousand": 1000}
NAME = r"([A-Z][\w'-]*(?:\s[A-Z][\w'-]*){0,2})"
DECISION_CLAIM = re.compile(r"\b(approved|rejected)\s+by\s+" + NAME)
PERSON_CLAIM = re.compile(r"\b(?:submitted|decided|drafted|discarded|owned|assigned|routed)\s+(?:by|to)\s+" + NAME + r"|\bwaiting\s+(?:on|for)\s+" + NAME)
STATUS_CLAIM = re.compile(r"\b(?:is|are|was|were|been|now|already|currently)\s+(?:now\s+|already\s+|currently\s+)?(proposed|approved|executed|rejected|blocked|failed|compensated|waiting)\b", re.I)
VERB = {"approve": "approved", "approved": "approved", "reject": "rejected", "rejected": "rejected"}
IMPLIED = {"proposed": {"waiting"}, "auto_approvable": {"waiting"}, "executed": {"approved"}, "approved": {"approved"}}


class Facts:
    def __init__(self):
        self.strings = []        # structured text: ids, names, statuses, composed sentences
        self.numbers = set()
        self.decisions = set()   # (approved|rejected, name)
        self.statuses = set()

    def number(self, v):
        self.numbers.add(round(float(v), 4))


def _verb_pair(text):
    m = re.match(r"\s*(approve|reject)\w*\s+by\s+(.+?)\s*(?:\(|$)", text or "")
    return (VERB[m.group(1)], m.group(2).strip()) if m else None


def _walk(o, f):
    if isinstance(o, dict):
        if "who" in o and isinstance(o.get("decision"), str) and isinstance(o["who"], str) and o["decision"] in VERB:
            f.decisions.add((VERB[o["decision"]], o["who"]))
        if o.get("event") == "decision" and isinstance(o.get("summary"), str):
            head = o["summary"].split(":", 1)[0]          # "approve by NAME (role)": what is before the first colon is the system's, the rest is the person's comment
            f.strings.append(head)
            if _verb_pair(head):
                f.decisions.add(_verb_pair(head))
        for k, v in o.items():
            if k in UNTRUSTED:
                continue
            if k == "status" and isinstance(v, str):
                f.statuses.add(v.lower())
            if k == "by_status" and isinstance(v, dict):
                f.statuses.update(str(x).lower() for x in v)
            _walk(v, f)
    elif isinstance(o, (list, tuple)):
        f.number(len(o))
        for v in o:
            _walk(v, f)
    elif isinstance(o, bool) or o is None:
        return
    elif isinstance(o, (int, float)):
        f.number(o)
        f.strings.append(str(o))
    elif isinstance(o, str):
        f.strings.append(o)
    elif hasattr(o, "to_dict"):
        _walk(o.to_dict(), f)


def collect(outcomes):
    """Facts from the tool outcomes the model saw: results and the arguments the tool was called with."""
    f = Facts()
    for o in outcomes:
        if o.error:
            continue
        _walk(o.result.to_dict() if hasattr(o.result, "to_dict") else o.result, f)
        _walk(o.args, f)
    blob = " ".join(f.strings)
    for m in NUMBER.finditer(blob):
        f.number(m.group(2).replace(",", ""))
    for verb, name in DECISION_CLAIM.findall(blob):       # the agent's own sentences, e.g. "Approved by Marcus Bell, executed on ..."
        f.decisions.add((verb.lower(), name))
    for s in list(f.statuses):
        f.statuses.update(IMPLIED.get(s, ()))
    f.blob = blob
    return f


def _words(text):
    return set(re.findall(r"[a-z_]+", text.lower()))


def _amounts_ok(text, facts, question_numbers):
    known = facts.numbers | question_numbers
    for m in NUMBER.finditer(text):
        v = float(m.group(2).replace(",", ""))
        suffix = (m.group(3) or "").strip().lower()
        if suffix:
            v *= 1000 if suffix == "k" else 1_000_000
            if not any(abs(v - n) <= 0.05 * max(n, 1) for n in known):   # "$2.6k" for 2,560
                return f"{m.group(0).strip()} is not in the tool results"
        elif not any(abs(v - n) < 1e-6 or abs(round(v) - n) < 1e-6 for n in known):
            return f"{m.group(0).strip()} is not in the tool results"
    for w in re.findall(r"\b[a-z]+\b", text.lower()):
        if w in NUMBER_WORDS and NUMBER_WORDS[w] not in known:
            return f"'{w}' is not in the tool results"
    return None


def _names_ok(text, facts, question):
    for verb, name in DECISION_CLAIM.findall(text):
        toks = set(name.split())
        if not any(v == verb.lower() and toks <= set(who.split()) for v, who in facts.decisions):
            return f"{verb} by {name} is not a recorded decision"
    for groups in PERSON_CLAIM.findall(text):
        name = next(g for g in groups if g)
        if name not in facts.blob and name not in question:
            return f"{name} is not in the tool results"
    return None


def _statuses_ok(text, facts, question):
    allowed = facts.statuses | _words(question)
    for m in STATUS_CLAIM.finditer(text):
        if m.group(1).lower() not in allowed:
            return f"status '{m.group(1).lower()}' is not in the tool results"
    return None


def problem(text, question, outcomes):
    """None when the answer's numbers, names and statuses are backed by the structured tool results; otherwise a short reason."""
    facts = collect(outcomes)
    qn = {float(m.group(2).replace(",", "")) for m in NUMBER.finditer(question)}
    return _amounts_ok(text, facts, qn) or _names_ok(text, facts, question) or _statuses_ok(text, facts, question)
