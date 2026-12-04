"""Draft actions: the assistant prepares an approval, a rejection or a scan; a named person submits it.

Drafting changes nothing in the workspace. Submitting goes through the same Orchestrator methods the console's own APIs call (approve, reject, scan), so the
approval gate, the policy checks and the audit trail are the ones everything else uses, and the decision is recorded under the person who submitted it. The
audit also records "Drafted by assistant, submitted by <person>". The assistant itself and policy actors can never submit."""
import hashlib
import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from typing import Optional

from agent import clock
from agent.orchestrator import AgentError

from . import workspace as ws

SUFFIX = "[drafted by assistant]"
FINAL = ("executed", "rejected")
MAX_TEXT = 2000                                # longest comment or reason a draft will take


class DraftError(Exception):
    """A draft that cannot be made or submitted; the message is safe to show to the person."""


class DraftNotFound(DraftError):
    pass


class DraftStale(DraftError):
    """The proposal was decided or changed after the draft was made, so submitting it would act on something the person never saw."""


@dataclass
class Draft:
    id: str
    kind: str                                  # approve | reject | scan
    status: str                                # draft | submitted | discarded
    proposal_id: Optional[str]
    item: Optional[str]
    title: str
    comment: Optional[str] = None              # approve: the person's comment
    reason: Optional[str] = None               # reject: the reason
    recorded_text: str = ""                    # exactly what the decision will say in the audit
    question: str = ""
    suggested_approver: Optional[dict] = None
    notes: list = field(default_factory=list)
    created_at: str = ""
    drafted_by: str = "assistant"
    submitted_by: Optional[str] = None
    submitted_at: Optional[str] = None
    last_error: Optional[str] = None
    result: Optional[dict] = None
    base_status: Optional[str] = None          # the proposal's status and decision count when the draft was made
    base_decisions: Optional[int] = None
    base_hash: Optional[str] = None            # fingerprint of the proposal's status, qty, items, from/to, value and decisions when the draft was made

    def to_dict(self):
        return asdict(self)


def fingerprint(p):
    """A hash of what a person decides on: a rescan that re-derives the proposal, or an edit to it, changes this even when the id stays."""
    keys = {k: p.get(k) for k in ("status", "qty", "items", "from", "to", "value")}
    keys["decisions"] = len(p.get("decisions") or [])
    return hashlib.sha256(json.dumps(keys, sort_keys=True, default=str).encode()).hexdigest()


class Drafts:
    def __init__(self, orch, workspace=None):
        self.orch = orch
        self.ws = workspace or ws.Workspace(orch)
        self.path = os.path.join(orch.cfg.runtime_dir, "assistant_drafts.json")
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ storage
    def _load(self):
        if not os.path.exists(self.path):
            return {}
        with open(self.path, encoding="utf-8") as f:
            return {k: Draft(**v) for k, v in json.load(f).items()}

    def _save(self, drafts):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: v.to_dict() for k, v in drafts.items()}, f, indent=1, default=str)
        os.replace(tmp, self.path)

    def _put(self, draft):
        with self._lock:
            d = self._load()
            d[draft.id] = draft
            self._save(d)
        return draft

    def get(self, draft_id):
        with self._lock:
            d = self._load().get(draft_id)
        if not d:
            raise DraftNotFound(f"There is no draft {draft_id}.")
        return d

    def list(self, status=None):
        with self._lock:
            rows = list(self._load().values())
        rows = [d for d in rows if not status or d.status == status]
        rows.sort(key=lambda d: d.created_at, reverse=True)
        return sorted(rows, key=lambda d: d.status != "draft")  # open drafts first, newest first within each group

    # ------------------------------------------------------------------ drafting
    @staticmethod
    def _text(value, label, limit=MAX_TEXT):
        """A free-text field: a string (or nothing), trimmed, within the limit. Anything else is the caller's mistake, not a crash."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise DraftError(f"{label} must be text.")
        value = value.strip()
        if len(value) > limit:
            raise DraftError(f"{label} is too long: {len(value)} characters, the limit is {limit}.")
        return value

    def _open_proposal(self, pid):
        pid = self._text(pid, "The proposal id", 64)
        p = self.ws.proposal(pid) if pid else None
        if not p:
            raise DraftError(f"There is no proposal {pid}." if pid else "Name the proposal to draft an action for.")
        if not p.get("actionable"):
            raise DraftError(f"{pid} is informational ({p['type'].replace('_', ' ')}): there is nothing to approve or reject.")
        if p["status"] in FINAL:
            raise DraftError(f"{pid} is already {p['status']}.")
        return p

    def _notes(self, p):
        ap = (p.get("approval") or {}).get("approver")
        notes = []
        if ap and (p["approval"].get("required") or p["type"] == "duplicate_item"):
            why = "; ".join(p["approval"].get("reasons") or [])
            notes.append(f"Policy expects {ap['name']} ({ap['title']}) to decide this: {why}")
        elif (p.get("approval") or {}).get("auto_approvable"):
            notes.append("Auto-approvable under policy; a person can still approve it here.")
        notes.append("Approving only records the decision. Executing is a separate step on the proposal page, dry run first.")
        return notes, ({"name": ap["name"], "title": ap["title"]} if ap else None)

    def _create(self, **kw):
        pid = kw.get("proposal_id")
        base = self.orch.get(pid) if pid else None
        if base:
            kw.update(base_status=base["status"], base_decisions=len(base.get("decisions") or []), base_hash=fingerprint(base))
        d = Draft(id="D-" + uuid.uuid4().hex[:8].upper(), status="draft", created_at=clock.iso(), **kw)
        self._put(d)
        self.orch.audit.log("assistant_draft_created", actor="assistant", draft=d.id, action=d.kind, proposal=d.proposal_id, question=d.question[:300],
                            message="Drafted by assistant, waiting for a person to submit")
        return d

    def draft_approve(self, proposal_id, comment=None, question=""):
        p = self._open_proposal(proposal_id)
        comment = self._text(comment, "The comment") or None
        notes, sugg = self._notes(p)
        return self._create(kind="approve", proposal_id=p["id"], item=p["item"], title=f"Approve {p['id']} ({p['item']}, {p['type'].replace('_', ' ')})", comment=comment,
                            recorded_text=f"{comment or 'approved'} {SUFFIX}", question=question, suggested_approver=sugg, notes=notes)

    def draft_reject(self, proposal_id, reason, question=""):
        p = self._open_proposal(proposal_id)
        reason = self._text(reason, "The reason")
        if not reason:
            raise DraftError("A rejection needs a reason: say why, for example \"reject P-1234ABCD because the crib recount is pending\".")
        notes, sugg = self._notes(p)
        return self._create(kind="reject", proposal_id=p["id"], item=p["item"], title=f"Reject {p['id']} ({p['item']}, {p['type'].replace('_', ' ')})", reason=reason,
                            recorded_text=f"{reason} {SUFFIX}", question=question, suggested_approver=sugg, notes=notes[:-1])

    def draft_scan(self, question=""):
        return self._create(kind="scan", proposal_id=None, item=None, title="Run a scan of both systems", question=question, recorded_text=SUFFIX,
                            notes=["A scan reads SAP and Maximo, re-derives open proposals and keeps everything already decided. It posts nothing."])

    # ------------------------------------------------------------------ submitting
    @staticmethod
    def _person(who):
        if not isinstance(who, str):
            raise DraftError("A person has to submit a draft: give your name as text.")
        who = who.strip()
        if not who or who.lower() == "assistant" or who.lower().startswith("policy:"):
            raise DraftError("A person has to submit a draft: give your name. The assistant and policy actors cannot submit.")
        return who

    def _check_fresh(self, d):
        """Refuse when the proposal moved on since the draft was made: gone (a rescan dropped its id), another decision, a different status or edited details."""
        if not d.proposal_id or d.base_status is None:
            return
        try:
            now = self.orch.get(d.proposal_id)
        except AgentError:
            d.last_error = f"{d.proposal_id} no longer exists (a rescan may have re-derived it). Discard this draft and draft again from the current proposals."
            self._put(d)
            raise DraftStale(d.last_error)
        decisions = len(now.get("decisions") or [])
        if now["status"] == d.base_status and decisions == d.base_decisions and (d.base_hash is None or fingerprint(now) == d.base_hash):
            return
        d.last_error = (f"{d.proposal_id} has changed since this draft was made (it was {d.base_status} with {d.base_decisions} decision(s); "
                        f"it is now {now['status']} with {decisions}, or its quantity, items, route or value changed). Discard this draft and draft again from the current state.")
        self._put(d)
        raise DraftStale(d.last_error)

    def submit(self, draft_id, submitted_by):
        who = self._person(submitted_by)
        with self._lock:
            d = self.get(draft_id)
            if d.status != "draft":
                raise DraftError(f"Draft {d.id} was already {d.status}.")
            self._check_fresh(d)
            try:
                if d.kind == "approve":
                    p = self.orch.approve(d.proposal_id, who, d.recorded_text, execute=False)
                    d.result = {"proposal": p["id"], "status": p["status"]}
                elif d.kind == "reject":
                    p = self.orch.reject(d.proposal_id, who, d.recorded_text)
                    d.result = {"proposal": p["id"], "status": p["status"]}
                else:
                    res = self.orch.scan(who)
                    d.result = {"proposals": res["counts"]["total"], "by_status": res["counts"]["by_status"]}
            except AgentError as e:
                d.last_error = str(e)
                self._put(d)
                raise DraftError(str(e))
            d.status, d.submitted_by, d.submitted_at, d.last_error = "submitted", who, clock.iso(), None
            self._put(d)
            self.orch.audit.log("assistant_draft_submitted", actor=who, draft=d.id, action=d.kind, proposal=d.proposal_id, drafted_by="assistant", submitted_by=who,
                                message=f"Drafted by assistant, submitted by {who}")
            self.ws.invalidate()
            return d

    def discard(self, draft_id, discarded_by):
        who = self._person(discarded_by)
        with self._lock:
            d = self.get(draft_id)
            if d.status != "draft":
                raise DraftError(f"Draft {d.id} was already {d.status}.")
            d.status = "discarded"
            self._put(d)
            self.orch.audit.log("assistant_draft_discarded", actor=who, draft=d.id, action=d.kind, proposal=d.proposal_id, drafted_by="assistant", discarded_by=who,
                                message=f"Drafted by assistant, discarded by {who}")
            return d
