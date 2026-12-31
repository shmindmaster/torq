# Console JSON API

The console (`python -I console/server.py`, default `http://127.0.0.1:8765`) serves one JSON API over the same Orchestrator the CLI uses. The separate product UI (Next.js) calls it from a local dev origin: CORS allows `http://localhost:<port>` and `http://127.0.0.1:<port>` only, with `GET, POST, OPTIONS`.

Conventions

- Bodies are JSON. Errors are `{"error": "message"}` with status 400 (the request or the state refused it), 404 (no such route or file) or 500.
- A `POST` carrying an `Origin` that is neither local nor the console's own is refused with 403 (the hosted demo excepted).
- When the console was started with `--allow-real-execute`, points at a real SAP or Maximo, or is bound beyond loopback, every `POST` except the signed webhook needs this run's token, or it is refused with 401. Send it as `X-Console-Token`, or open the printed sign-in link (`/?token=...`) once so the browser keeps it in a cookie.
- `approver` in a POST body is the acting person (default `console-user`). Names that match `data/customer_profile.json` get their role recorded in decisions and the audit log.
- Executions are dry runs unless `dry_run` is `false`. A console pointed at a real SAP or Maximo refuses real execution unless it was started with `--allow-real-execute`.
- Samples are trimmed (`"..."` marks removed items) and come from the mock systems with the synthetic data set.

## Inbox, proposals, execution

### GET /api/overview
Heat map data: storerooms, one row per item with a cell per storeroom, and summary counts.
```json
{"as_of": "2026-12-02", "storerooms": [{"site": "BEDFORD", "storeroom": "CENTRAL", "plant": "1710", "sloc": "171A", "label": "Pasadena Works / Main Stores"}],
 "rows": [{"itemnum": "BLT-A42", "description": "V-BELT A42", "criticality": "C", "unit_cost": 9.28, "flags": [], "cells": {"...": "..."}}],
 "summary": {"items": 44, "short": 22, "proposals": 30, "open_exceptions": 24}}
```

### POST /api/scan
Re-reads Maximo and SAP, detects, proposes, applies policy. Returns the same body as `GET /api/proposals`.

### GET /api/proposals
All proposals, highest risk first, with counts.
```json
{"proposals": [{"id": "P-995BFE70", "type": "transfer", "scope": "cross_plant", "actionable": true, "status": "executed", "item": "SEAL-3300",
                "criticality": "A", "qty": 4, "value": 2560.0, "from": {"plant": "1710", "sloc": "171A"}, "to": {"plant": "1720", "sloc": "172A"},
                "approval": {"required": true, "auto_approvable": false, "reasons": ["..."], "approver": {"name": "Marcus Bell", "title": "Maintenance Manager"}},
                "risk": {"score": 15, "level": "high"}, "decisions": [], "execution": {"status": "completed", "steps": ["..."]}}],
 "counts": {"total": 30, "by_status": {"executed": 1, "proposed": 21}, "by_type": {"transfer": 16, "requisition": 5}}}
```
Proposal `type`: `transfer`, `requisition`, `duplicate_item`, `reconciliation_drift`, `eo_review`, `covered_by_in_transit`, `rebook`. `status`: `proposed`, `auto_approvable`, `approved`, `dry_run_done`, `executed`, `rejected`, `compensated`, `blocked`, `info`.

### GET /api/proposals/{id}
One proposal plus its derived job view (`job`: `turn` one-line status, state `counts`, and ordered `steps` with `owner_type` in `torq_agent`, `planner`, `storeroom`, `purchasing`, `technician`, `state` in `done`, `now`, `waiting`, `failed`, `undone`, `left_open`, and recorded audit `ts`/`person`; unrecorded steps stay waiting and not recorded in Torq — `storeroom_release` unless the storeroom lead started a successful live run, `purchasing` after an executed requisition, and `physical_issue` which is omitted on rejected, failed or compensated proposals — the `turn` line also names any document an earlier live run left open; and `job` is `null` if building the view fails so proposal, approve, reject and execute responses are never broken), its transfer chain strip (`chain`), fulfilment pack (`fulfilment`), `documents` (printable delivery note and label), `valuation`, `merge_valuation` for merges, and `execution.notifications`.

### POST /api/proposals/{id}/approve
Body `{"approver": "Marcus Bell", "reason": "outage window", "execute": true, "dry_run": true}`. Records the decision and, with `execute`, runs it. Returns the proposal.

### POST /api/proposals/{id}/reject
Body `{"approver": "Luis Ortega", "reason": "hold for MOC review"}`. A reason is expected. Returns the proposal.

### POST /api/proposals/{id}/execute
Body `{"approver": "...", "dry_run": true}`. Executes an already approved proposal. Returns the proposal.

### GET /api/proposals/{id}/trace
Run detail: the latest execution attempt, each step with the calls it made, masked.
```json
{"proposal": "P-995BFE70", "item": "SEAL-3300", "type": "transfer", "runbook": {"id": "cross_plant_sto", "title": "Cross-plant stock transport order (two-step)"}, "attempt": 1,
 "steps": [{"n": 2, "step": "SAP_PO_CREATE", "system": "SAP", "status": "ok", "doc": {"type": "PurchaseOrder", "number": "4500000102"},
            "runbook_step": {"runbook": "cross_plant_sto", "step": "2 of 7", "n": 2, "title": "Create the stock transport order"},
            "calls": [{"protocol": "SOAP-RFC", "name": "BAPI_PO_CREATE1", "method": "POST", "status": 200, "ms": 12, "xblnr": "995BFE703674-1",
                       "message": {"type": "S", "id": "06", "number": "017", "text": "..."}, "request_raw": "<soap...>", "response_raw": "<soap...>"}]}],
 "unattached": []}
```
`protocol` is `SOAP-RFC`, `OData v2` or `Maximo REST`. `request_raw` masks passwords, API keys and tokens to their last four characters.

### GET /api/docs/{id}/{file}
Printable HTML written at execution, `delivery_note.html` or `label.html` (`text/html`). 404 if none.

### GET /api/fulfilment/{id}/{file}
Fulfilment pack files: `label.pdf`, `email_*.eml` drafts (never sent), `documentation.txt`, `pack.json`.

## Audit and connections

### GET /api/audit
Query `proposal`, `event`, `limit` (default 200), `http=1` (include HTTP-level events), `full=1` (include request and response bodies, masked).
```json
{"events": [{"ts": "2026-12-03T03:01:30.224+00:00", "run": "159d381e92", "actor": "Marcus Bell", "event": "decision", "proposal": "P-995BFE70", "decision": "approve", "reason": "outage", "role": "Maintenance Manager"}]}
```

### GET /api/connections
```json
{"systems": [{"name": "SAP S/4HANA", "mode": "mock", "base_url": "http://127.0.0.1:8702", "healthy": true, "latency_ms": 0, "detail": "stock service reachable, CSRF token issued"}], "execute_allowed_real": false}
```

### GET /api/policy
The effective `config/policy.json` (the shipped file with any saved guardrails on top).

### GET /api/kpis
`data/kpis.json`, the business-case numbers.

### GET /api/profile
The fictional customer: `customer`, `plants` (with storage locations), `people` (name, role, title, email), `approvers` (which role approves what), `crews`, `assets`.

## Value and master data

### GET /api/value
Executed and reconciled outcomes against what was recommended, in four categories (`purchases_avoided`, `working_capital_released`, `duplicate_value_consolidated`, `critical_stockouts_prevented`), each with `recommended`, `executed`, `pending`, `rejected` and the linked proposals, plus `totals` and `basis`.

### GET /api/harmonize
Duplicate clusters with evidence, stock, survivor and linked merge proposal.
```json
{"as_of": "2026-12-02", "clusters": [{"id": "C-B1F8454F", "kind": "confirmed", "survivor": "BRG-6310-SKF", "members": ["..."], "evidence": ["..."], "confidence": 0.95,
  "on_hand": 27, "value": 1085.5, "duplicate_value": 380.0, "retire": ["BRG-6310"], "review": []}], "merged": [], "summary": {"clusters": 2, "duplicate_items": 4, "duplicate_value": 541.0}}
```

### GET /api/drift
Read-only reconciliation drift view: one row per Maximo inventory record at a mapped storeroom, with the SAP quantity, the Maximo quantity (`curbal` plus `in_transit`) and `difference` (SAP minus Maximo, the `delta` of a `reconciliation_drift` proposal). A row is `drift` when `abs(difference)` is greater than `tolerance` (`reconcile_tolerance` in `config/policy.json`, read at request time); a row with no SAP stock row has `sap_qty` and `difference` null and is never flagged. Drift rows come first (largest absolute difference, then `itemnum`), then the rest by `itemnum`. `open_proposal` is the non-terminal `reconciliation_drift` proposal for that item and storeroom, or null. `evidence` lists the proposals touching the item at the storeroom and the linked audit entries (never `http` events, no request or response bodies), newest first, at most 20 (`EVIDENCE_LIMIT`); `omitted` counts the rest. If either system cannot be read the response is `{"error": "..."}` with an error status and no rows.
```json
{"as_of": "2026-12-02", "tolerance": 0,
 "rows": [
  {"itemnum": "VLV-BALL-2", "description": "...", "site": "ST1", "storeroom": "CENTRAL", "plant": "1710", "sloc": "171A",
   "maximo": {"curbal": 5, "in_transit": 0, "total": 5}, "sap_qty": 3, "difference": -2, "drift": true,
   "open_proposal": {"id": "P-1A2B3C4D", "status": "proposed"},
   "evidence": {"proposals": [{"id": "P-1A2B3C4D", "type": "reconciliation_drift", "status": "proposed", "finished_at": null}],
                "audit": [{"ts": "2026-12-02T09:00:00.000Z", "event": "proposal_created", "actor": "agent", "proposal": "P-1A2B3C4D", "run": "a1b2c3d4e5"}], "omitted": 0}},
  {"itemnum": "BRG-6205", "storeroom": "CENTRAL", "maximo": {"curbal": 25, "in_transit": 0, "total": 25}, "sap_qty": 25, "difference": 0, "drift": false,
   "open_proposal": null, "evidence": {"proposals": [], "audit": [], "omitted": 0}},
  {"itemnum": "GSK-NEW-1", "storeroom": "SATELLITE", "maximo": {"curbal": 4, "in_transit": 0, "total": 4}, "sap_qty": null, "difference": null, "drift": false,
   "open_proposal": null, "evidence": {"proposals": [], "audit": [], "omitted": 0}}],
 "summary": {"compared": 3, "in_agreement": 1, "drift": 1, "sap_absent": 1}}
```

### POST /api/materials/check
Create gate. Body is a new material request, for example `{"description": "BEARING 25X52X15 2RS", "manufacturer": "", "mpn": ""}`.
```json
{"decision": "block", "reasons": ["Duplicate of BRG-6205 ..."], "matches": [{"itemnum": "BRG-6205", "score": 0.75, "evidence": ["..."], "on_hand": 25}], "use_instead": "BRG-6205",
 "parsed": {"class": "bearing", "designation": "6205", "dims": "25x52x15", "sealing": "sealed_both"}}
```
`decision` is `block`, `warn` or `allow`.

## Runbooks, guardrails, exceptions

### GET /api/runbooks
`{"runbooks": [...]}`: one per kind of proposal.

### GET /api/runbooks/{id}
```json
{"id": "merge_309", "title": "Master-data merge (309)", "applies_to": {"type": "duplicate_item"}, "preconditions": ["..."],
 "steps": [{"n": 1, "system": "AGENT", "title": "Pre-check live balances", "call": "Re-read Maximo inventory ...", "codes": ["PRECHECK"]}],
 "reversal": [{"title": "...", "codes": ["..."]}], "approval_rule": "..."}
```
Ids: `intra_plant_311`, `cross_plant_sto`, `eo_redeploy`, `requisition`, `merge_309`, `drift_reconcile`. 404 if unknown.

### GET /api/exceptions
Everything the agent could not simply move, one group per primary reason (`execution_failed`, `rejected`, `drift`, `duplicate_held`, `lead_time`, `no_surplus`, `covered_in_transit`, `eo_no_home`, `blocked`), each item with `why`, `facts` and `evidence` links.
```json
{"groups": [{"reason": "lead_time", "title": "Lead time exceeds the due date", "explain": "...", "count": 3,
  "items": [{"id": "P-3CB0F584", "item": "SEAL-3310", "type": "requisition", "status": "proposed", "value": 8607.96, "criticality": "A",
             "why": "Supplier lead time 21 d exceeds the 7 d to the work order: expedite or reschedule.", "facts": ["WO-10473 (APPR) due 2026-12-09, 7 days away, needs 1 at CENTRAL."],
             "evidence": [{"label": "Proposal", "href": "#/proposal/P-3CB0F584"}, {"label": "Audit trail", "href": "#/audit/P-3CB0F584"}], "also": ["NO_SURPLUS_IN_NETWORK"]}]}], "total": 12}
```
`href` values are hash routes of the bundled console; map them to the Next.js routes (`/proposals/{id}`, `/audit?proposal={id}`, `/executions/{id}`).

### GET /api/guardrails
```json
{"values": {"approval_value_threshold": 5000, "always_approve_criticality": ["A"], "auto_approve": {"enabled": true, "criticality": ["C"], "max_value": 500, "types": ["transfer"], "scopes": ["intra_plant"]}, "eo_idle_months": 18},
 "fields": [{"key": "approval_value_threshold", "label": "Approval value threshold (USD)", "kind": "number", "help": "..."}], "defaults": {"...": "..."}, "overridden": false}
```
`kind` is `number`, `bool`, `criticality` (subset of A, B, C), `types` or `scopes`.

### POST /api/guardrails/preview
What-if. Body `{"changes": {"auto_approve": {"criticality": ["B", "C"]}}}`; only the guardrail keys are accepted, nested `auto_approve` keys merge. Analyses the live snapshot under the current and the changed policy and compares where each proposal goes. Stores nothing.
```json
{"changes": [{"id": "P-42BD53E9", "item": "BLT-B68", "type": "transfer", "scope": "intra_plant", "value": 66.0, "criticality": "B",
              "from": "human approval (default review)", "to": "auto-approve", "reasons_before": ["..."], "reasons_after": ["..."]}],
 "gone": [], "new": [], "unchanged": 22,
 "routes_before": {"human approval (mandatory)": 9, "human approval (default review)": 12, "auto-approve": 2, "informational": 5},
 "routes_after": {"human approval (mandatory)": 9, "auto-approve": 8, "human approval (default review)": 6, "informational": 5},
 "values_before": {"...": "..."}, "values_after": {"...": "..."}}
```
Routes: `auto-approve`, `human approval (mandatory)`, `human approval (default review)`, `informational`. `gone` and `new` are proposals that exist only under one policy (for example when `eo_idle_months` changes).

### POST /api/guardrails
Saves. Body `{"changes": {...}, "approver": "Marcus Bell", "reason": "required"}`. Writes an audit event `guardrails_saved` (who, role, reason, before, after), stores the change in `runtime/policy_override.json` (the shipped `config/policy.json` is untouched), and re-scans. `POST /api/reset` or an episode reset on the mock returns to the shipped policy. Returns `{"changed": ["approval_value_threshold"], ...}` plus the `GET /api/guardrails` body.

## Episodes, Batch Test, demo controls

### GET /api/episodes
Episode picker E1 to E11.
```json
{"episodes": [{"id": "E4", "name": "Critical-A cross-plant two-step STO", "case": "...", "items": ["SEAL-3300"], "sap_transactions": ["ME23N", "VL03N", "MB51", "MMBE"], "movements": ["641", "101"],
               "route": "#/episodes/E4", "proof": "...", "materials": {"SEAL-3300": "SP005"},
               "proposals": [{"id": "P-995BFE70", "item": "SEAL-3300", "type": "transfer", "status": "proposed", "value": 2560.0, "actionable": true, "approver": {"name": "Marcus Bell", "title": "Maintenance Manager"}, "summary": "..."}],
               "ready": true}],
 "mode": {"sap": "mock", "maximo": "mock"}}
```
`materials` are the real SAP material numbers (real mode map). `ready` is true when an open, actionable proposal exists.

### POST /api/episodes/{id}/reset
Back to the episode's start state. Mock: resets the whole demo data set (episodes share it) and rescans; returns `{"episode": "E2", "mode": "mock", "reset": true}`. Real SAP: returns the 561/562 plan that aligns SAP to Maximo for this episode, a dry run:
`{"episode": "E4", "mode": "real", "reset": false, "dry_run": true, "plan": {"diffs": ["..."], "unalignable": ["..."]}, "posted": [], "command": "python -I sap_align.py --episode E4"}`.
Body `{"execute": true}` posts them, and only when the console was started with `--allow-real-execute` (otherwise 400). 400 for an unknown episode.

### POST /api/reset
Mock only: resets Maximo and SAP data, proposals, ledger, generated documents and saved guardrails. `{"ok": true}`.

### POST /api/suite/run
Batch Test: resets and runs every episode (or `{"ids": ["E2", "E4"]}`) end to end on the mock systems, comparing expected with actual. 400 when the console points at a real system (use the pre-check).
```json
{"mode": "mock", "episodes": [{"id": "E2", "name": "...", "passed": true, "steps": [{"name": "transfer BRG-6205", "op": "run", "ok": true, "expected": {"status": "executed"}, "actual": {"status": "executed"}}],
  "documents": ["MaterialDocument 311 4900000007"], "reconcile_ok": true, "seconds": 0.4}], "passed": 11, "failed": 0, "seconds": 9.8}
```

### POST /api/suite/precheck
Real-mode pre-check: dry runs only, posts and resets nothing. Optional `{"ids": [...]}`. Same shape with `"mode": "precheck (dry runs only, nothing posted)"` and `"dry_run": true` per episode.

### GET /api/demo/fault
```json
{"armed": null, "label": "", "ops": {"create": "create the INVUSE", "complete": "complete the INVUSE", "adjust": "adjust a balance", "item_status": "change an item status"}}
```

### POST /api/demo/fault
DEMO FAULT, mock Maximo only: the next real execution's Maximo write of this kind fails once, so the compensation can be shown. Body `{"op": "complete"}`. Returns the status with `"armed": {"op": "complete", "armed_at": "...", "by": "..."}` and `"label": "DEMO FAULT: the next Maximo INVUSE complete call fails"`. 400 against a real Maximo or for an unknown op. Show the label wherever the toggle is.

### POST /api/demo/week
Mock only: seeds a working week of named decisions, comments and executed transfers over several days, leaving the hero proposals open.

## Integration views (read only)

### GET /api/interfaces
Query `source` (`console`, `live_sap`, `align`, `mock_sample`), `reads=1`. Every integration call from the audit logs grouped by proposal and leg, with a data dictionary (`ddic`).

### GET /api/datamap
SAP, canonical and Maximo objects generated from `config/*.json` and the agent source.

### GET /api/approaches
Which integration methods are used live, proven on mocks only, or deliberately not used.

### GET /api/gotchas
Known Maximo-SAP integration failure modes and how the lab handles each.
