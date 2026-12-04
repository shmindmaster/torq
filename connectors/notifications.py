"""Email and Teams notification connector, DRAFT-ONLY. It renders notification drafts from deterministic templates and stores them; nothing
in this module can deliver a message. There is no send operation, no mail transport and no chat webhook here, by design.

  email   an RFC 5322 draft with X-Unsent: 1 (Outlook opens it as an editable draft), optionally also created in a Graph mailbox Drafts folder
  teams   an Adaptive Card JSON document, kept locally (Graph has no Teams draft); a person pastes or forwards it

Recipients come from the fictional customer profile by role (data/customer_profile.json). A person reviews and sends."""
import datetime as dt
import json
import os
import re
import uuid
from email.message import EmailMessage

import requests

from .base import Connector, ConnectorError, Operation, network_error

DRAFT_ID = re.compile(r"^ND-[0-9A-F]{8}$")
TEMPLATES = ("proposal_awaiting_approval", "transfer_executed", "work_order_alert")
CHANNELS = ("email", "teams", "both")
SENDER = "Torq <parts-agent@ostrander-chem.example>"
SIGN = "Torq (draft, not sent)"


def _bad(msg):
    return ConnectorError("NOTIFY", "CONNECTOR", "BAD_PARAMS", msg)


class NotificationConnector(Connector):
    name = "notifications"
    system = "NOTIFY"
    description = "Email and Teams notification drafts, draft-only: renders and stores drafts, never sends"

    def __init__(self, profile, drafts_dir, proposal_lookup=None, graph_url=None, graph_token=None, timeout=10):
        self.profile, self.drafts_dir, self.lookup = profile, drafts_dir, proposal_lookup or (lambda pid: None)
        self.graph_url, self.graph_token, self.timeout = (graph_url or "").rstrip("/"), graph_token, timeout
        self.auth_mode = "oauth2-bearer (drafts only)" if self.graph_url else "none (local drafts)"
        os.makedirs(drafts_dir, exist_ok=True)
        self.session = requests.Session()
        self.session.trust_env = False
        super().__init__()

    def operations(self):
        tp = {"template": "one of " + ", ".join(TEMPLATES), "proposal": "proposal id (templates about a proposal)", "context": "values for work_order_alert: wonum, site, items, scan",
              "channel": "email, teams or both (default both)"}
        sample = lambda status, extra=None: lambda: {"request": {"method": "GET", "path": "/api/connectors/notifications/preview", "params": {"template": "proposal_awaiting_approval", "proposal": "P-1A2B3C4D"}},  # noqa: E731
                                                     "response": {"status": status, "body": extra or {"email": {"to": ["Marcus Bell (Maintenance Manager) <marcus.bell@ostrander-chem.example>"], "subject": "Approval needed: transfer P-1A2B3C4D", "status": "draft", "sent": False}}}}
        graph = lambda: {"request": {"method": "POST", "path": "/v1.0/me/messages", "headers": {"Authorization": f"Bearer {self.graph_token or 'graph-mock-token'}", "Content-Type": "application/json"},
                                     "body": {"subject": "Approval needed: transfer P-1A2B3C4D", "body": {"contentType": "Text", "content": "..."}, "toRecipients": [{"emailAddress": {"address": "marcus.bell@ostrander-chem.example"}}]}},
                         "response": {"status": 201, "body": {"id": "AAMk-draft-0001", "isDraft": True}}}
        return [
            Operation("preview_draft", "reads", "Render the email and Teams drafts for a template without storing anything", self._preview, params=tp, required=("template",), sample=sample(200),
                      example={"template": "work_order_alert", "context": {"wonum": "WO-10231", "site": "BEDFORD", "items": ["BRG-6205"], "scan": "SQ-DEMO0001"}}),
            Operation("list_drafts", "reads", "Stored drafts, newest first", self._list, params={"limit": "rows (default 50)"}, example={"limit": 10}, sample=sample(200, {"drafts": [{"id": "ND-1A2B3C4D", "template": "transfer_executed", "sent": False}]})),
            Operation("get_draft", "reads", "One stored draft", self._get, params={"draft_id": "ND-XXXXXXXX"}, required=("draft_id",), example={"draft_id": "ND-00000000"}, sample=sample(200, {"draft": {"id": "ND-1A2B3C4D", "status": "draft", "sent": False}})),
            Operation("save_draft", "writes", "Store the rendered drafts (JSON and an unsent .eml) and create the email draft in the Graph mailbox Drafts folder when one is configured", self._save,
                      params=tp, required=("template",), reversal="discard_draft", sample=graph),
            Operation("discard_draft", "reversals", "Delete a stored draft and its mailbox copy", self._discard, params={"draft_id": "ND-XXXXXXXX"}, required=("draft_id",), reverses="save_draft",
                      sample=lambda: {"request": {"method": "DELETE", "path": "/v1.0/me/messages/AAMk-draft-0001", "headers": {"Authorization": f"Bearer {self.graph_token or 'graph-mock-token'}"}}, "response": {"status": 204}}),
        ]

    def translate(self, exc):
        return network_error(self.system, exc) or super().translate(exc)

    def _probe(self):
        probe = os.path.join(self.drafts_dir, ".write-check")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        if self.graph_url:
            self.session.get(self.graph_url + "/health", timeout=self.timeout).raise_for_status()
            return "drafts folder writable, Graph draft mailbox reachable (send disabled)"
        return "drafts folder writable (local drafts only)"

    # ---- rendering
    def _person(self, role, site=None):
        p = self.profile.person(role, site)
        return {"name": p["name"], "title": p["title"], "email": self.profile.email(p)} if p else None

    @staticmethod
    def _addr(p):
        return f"{p['name']} ({p['title']}) <{p['email']}>"

    def _facts(self, template, proposal, context):
        if template == "work_order_alert":
            ctx = context or {}
            for need in ("wonum", "site", "items"):
                if not ctx.get(need):
                    raise _bad(f"work_order_alert needs context.{need}")
            who = self._person("maintenance_planner", ctx["site"])
            lines = [f"Work order {ctx['wonum']} was approved at {ctx['site']}.", f"A targeted scan was queued for its reserved items: {', '.join(ctx['items'])}.",
                     f"Scan request: {ctx.get('scan', 'n/a')}. Open the console to review any proposals once the scan has run."]
            return {"to": [who], "cc": [], "subject": f"Work order {ctx['wonum']} approved: parts scan queued", "lines": lines, "title": f"Work order {ctx['wonum']} approved",
                    "facts": [("Work order", ctx["wonum"]), ("Site", ctx["site"]), ("Items", ", ".join(ctx["items"])), ("Scan request", ctx.get("scan", "n/a"))]}
        if not proposal:
            raise _bad(f"{template} needs a proposal id")
        p = self.lookup(proposal)
        if not p:
            raise _bad(f"Unknown proposal {proposal}")
        f, t = p.get("from") or {}, p.get("to") or {}
        route = f"{self.profile.place(f.get('plant'), f.get('sloc'))} to {self.profile.place(t.get('plant'), t.get('sloc'))}" if f and t else "n/a"
        what = f"{p['qty']:g} {p.get('uom', 'EA')} of {p['item']} ({p.get('description', '')})"
        base = [("Proposal", p["id"]), ("Item", p["item"]), ("Quantity", f"{p['qty']:g} {p.get('uom', 'EA')}"), ("Route", route), ("Value", f"${float(p.get('value') or 0):,.2f}")]
        if (p.get("risk") or {}).get("wonum"):
            base.append(("Work order", p["risk"]["wonum"]))
        if template == "proposal_awaiting_approval":
            who = self.profile.approver_for(p)
            who = {"name": who["name"], "title": who["title"], "email": self.profile.email(who)} if who else self._person("storeroom_lead", f.get("site"))
            lines = [f"The agent proposes a {p['type']} of {what}: {route}.", f"Criticality {p.get('criticality', '-')}, value ${float(p.get('value') or 0):,.2f}.",
                     "Nothing has been posted in SAP or Maximo. Please review and decide in the console."]
            return {"to": [who], "cc": [], "subject": f"Approval needed: {p['type']} {p['id']} ({p['item']})", "lines": lines, "title": f"Approval needed: {p['id']}", "facts": base}
        docs = [(s["step"], s["doc"]["number"]) for s in (p.get("execution") or {}).get("steps", []) if s.get("status") == "ok" and (s.get("doc") or {}).get("number")]
        lines = [f"{what} was transferred: {route}.", "Documents: " + (", ".join(f"{k} {v}" for k, v in docs) or "none recorded"), "This note is a draft for you to review and send."]
        to = [x for x in (self._person("storeroom_lead", f.get("site")), self._person("maintenance_planner", t.get("site"))) if x]
        return {"to": to, "cc": [], "subject": f"Transferred: {what} ({p['id']})", "lines": lines, "title": f"Transferred: {p['id']}", "facts": base + [(k, v) for k, v in docs]}

    def _render(self, template, proposal=None, context=None, channel="both"):
        if template not in TEMPLATES:
            raise _bad(f"Unknown template {template!r}; expected one of {', '.join(TEMPLATES)}")
        if channel not in CHANNELS:
            raise _bad(f"Unknown channel {channel!r}; expected one of {', '.join(CHANNELS)}")
        fx = self._facts(template, proposal, context)
        recipients = [self._addr(p) for p in fx["to"] if p]
        body = f"Hello {fx['to'][0]['name'].split()[0] if fx['to'] and fx['to'][0] else 'team'},\n\n" + "\n".join(fx["lines"]) + f"\n\nThank you,\n{SIGN}\n"
        out = {"template": template, "recipients": recipients}
        if channel in ("email", "both"):
            out["email"] = {"channel": "email", "to": recipients, "from": SENDER, "subject": fx["subject"], "body": body, "status": "draft", "sent": False}
        if channel in ("teams", "both"):
            out["teams"] = {"channel": "teams", "to": recipients, "status": "draft", "sent": False, "card": {
                "type": "AdaptiveCard", "version": "1.4", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "body": [{"type": "TextBlock", "size": "Medium", "weight": "Bolder", "text": fx["title"]}, {"type": "TextBlock", "wrap": True, "text": " ".join(fx["lines"][:1])},
                         {"type": "FactSet", "facts": [{"title": k, "value": str(v)} for k, v in fx["facts"]]}, {"type": "TextBlock", "isSubtle": True, "text": SIGN}]}}
        return out

    def _preview(self, template, proposal=None, context=None, channel="both"):
        return self._render(template, proposal, context, channel)

    # ---- storage
    def _paths(self, draft_id):
        if not DRAFT_ID.match(str(draft_id)):
            raise _bad(f"Not a draft id: {str(draft_id)[:40]!r}")
        return os.path.join(self.drafts_dir, f"{draft_id}.json"), os.path.join(self.drafts_dir, f"{draft_id}.eml")

    def _save(self, template, proposal=None, context=None, channel="both"):
        rendered = self._render(template, proposal, context, channel)
        did = "ND-" + uuid.uuid4().hex[:8].upper()
        rec = {"id": did, "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "proposal": proposal, "status": "draft", "sent": False, "mailbox_draft_id": None, **rendered}
        mailbox_error = None
        if "email" in rendered:
            m = rendered["email"]
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = m["from"], ", ".join(m["to"]), m["subject"]
            msg["X-Unsent"], msg["X-Lab-Draft"] = "1", "DRAFT - NOT SENT"
            msg.set_content(m["body"])
            with open(self._paths(did)[1], "w", encoding="utf-8") as f:
                f.write(msg.as_string())
            if self.graph_url:
                try:
                    rec["mailbox_draft_id"] = self._graph_create(m)
                except ConnectorError as e:  # the local draft stands; the mailbox copy is an extra
                    mailbox_error = f"HTTP {e.status}: {e.message}" if e.status else e.message
        with open(self._paths(did)[0], "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
        return {"draft_id": did, "files": [os.path.basename(p) for p in self._paths(did) if os.path.exists(p)], "mailbox_draft_id": rec["mailbox_draft_id"], "mailbox_error": mailbox_error}

    def _graph(self, method, path, **kw):
        try:
            r = self.session.request(method, self.graph_url + path, headers={"Authorization": f"Bearer {self.graph_token}"}, timeout=self.timeout, **kw)
        except requests.RequestException as e:
            raise network_error(self.system, e) or e
        if r.status_code >= 400:
            msg = r.json().get("error", {}).get("message", r.text[:200]) if r.headers.get("Content-Type", "").startswith("application/json") else r.text[:200]
            raise ConnectorError("NOTIFY", "GRAPH", str(r.status_code), msg, retryable=r.status_code in (429, 500, 502, 503, 504), status=r.status_code)
        return r

    def _graph_create(self, m):
        body = {"subject": m["subject"], "body": {"contentType": "Text", "content": m["body"]},
                "toRecipients": [{"emailAddress": {"address": re.search(r"<([^>]+)>", a).group(1) if "<" in a else a}} for a in m["to"]]}
        return self._graph("POST", "/v1.0/me/messages", json=body).json()["id"]

    def _load(self, draft_id):
        path = self._paths(draft_id)[0]
        if not os.path.exists(path):
            raise _bad(f"No draft {draft_id}")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def _list(self, limit=50):
        rows = []
        for name in os.listdir(self.drafts_dir):
            if name.endswith(".json"):
                with open(os.path.join(self.drafts_dir, name), encoding="utf-8") as f:
                    rows.append(json.load(f))
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        return {"drafts": [{k: r.get(k) for k in ("id", "template", "proposal", "created_at", "status", "sent", "recipients")} for r in rows[:int(limit)]]}

    def _get(self, draft_id):
        return {"draft": self._load(draft_id)}

    def _discard(self, draft_id):
        rec = self._load(draft_id)
        deleted = False
        if rec.get("mailbox_draft_id") and self.graph_url:
            self._graph("DELETE", f"/v1.0/me/messages/{rec['mailbox_draft_id']}")
            deleted = True
        for p in self._paths(draft_id):
            if os.path.exists(p):
                os.remove(p)
        return {"discarded": draft_id, "mailbox_deleted": deleted}
