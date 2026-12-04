# Requirements Document

Feature: reconciliation drift view

## Introduction
After Torq executes proposals, operators need one place to confirm that SAP and Maximo still agree. The drift view compares SAP and Maximo
balances per material and plant (storage location / storeroom), flags every mismatch above `reconcile_tolerance` in `config/policy.json`, and links each
row to the audit entries that touched that material. It is read-only: it never posts, and any fix goes through the existing `reconciliation_drift` proposal.

## Glossary

- **system**: The Torq console API (`console/server.py`) together with the Next.js product UI in `web/`; criteria that name the web UI refer to the UI only.
- **web UI**: The Next.js product UI in `web/` that calls the console API.
- **drift view**: The read-only comparison of SAP and Maximo balances described in this document.
- **row**: One drift view entry for one Maximo inventory record (`itemnum` at one `storeroom`).
- **Maximo quantity**: `curbaltotal` plus the in-transit quantity, the same basis the scan uses to detect drift.
- **SAP quantity**: The summed SAP stock of the mapped material at the plant and storage location of the row.
- **difference**: SAP quantity minus Maximo quantity (the `delta` of a `reconciliation_drift` proposal).
- **drift**: A row whose absolute difference is greater than `reconcile_tolerance`.
- **evidence**: The audit entries and proposals linked to a row.

## Requirements

### Requirement 1: compare balances after execution
**User Story:** As a plant controller, I want to see SAP and Maximo quantities side by side for every mapped material and location, so that I can trust the books after the agent moves stock.

#### Acceptance Criteria

1. WHEN the drift view is opened THEN the system SHALL read live balances from both systems through the existing clients and show, per material and location, the SAP quantity, the Maximo quantity and the difference.
2. WHEN the drift view is requested THEN the system SHALL return one row for every Maximo inventory record at a storeroom listed in `config/mapping.json`, identified by `itemnum`, the SAP material number, `site`, `storeroom`, `plant` and `sloc`.
3. WHEN a row is built THEN the system SHALL set the Maximo quantity to the Maximo `curbaltotal` plus the quantity of that item in `SHIPPED` inventory usages bound for that storeroom (in transit), and SHALL report `curbaltotal` and the in-transit quantity as separate fields.
4. WHEN a row is built THEN the system SHALL set the SAP quantity to the sum of `MatlWrhsStkQtyInMatBaseUnit` over the SAP stock rows of the mapped material at the row's plant and storage location.
5. WHEN a row is built THEN the system SHALL set the difference to the SAP quantity minus the Maximo quantity, using the same quantities and sign that the `reconciliation_drift` proposal records as `delta`.
6. IF SAP returns no stock row for a mapped material at a location where Maximo has an inventory record, THEN the system SHALL show the SAP quantity as absent (null) and SHALL NOT report a difference or a drift flag for that row.
7. THE system SHALL read both systems through the same snapshot of one request, so that every row of one response reflects the same instant.
8. WHILE the console runs against the mock systems with no environment variables set, THE system SHALL return the drift view from the mock SAP and mock Maximo without any network access beyond the local mocks.
9. IF either system cannot be read, THEN THE system SHALL respond with an error body of the form `{"error": "<message>"}` and an HTTP error status, and SHALL NOT return partial rows.
10. THE system SHALL expose the drift view as a GET route on the console, listed in `docs/API.md` with a trimmed sample response.
11. WHEN the drift view is requested THEN the system SHALL NOT write to SAP, to Maximo, to `runtime/audit.jsonl`, to the proposal store or to the idempotency ledger, except for the `http` audit entries that the existing clients write for each read call.
12. WHEN the same request is repeated against unchanged systems THEN the system SHALL return identical rows and totals.

### Requirement 2: flag mismatches
**User Story:** As a maintenance manager, I want mismatches flagged, so that I do not approve moves against wrong numbers.

#### Acceptance Criteria

1. WHEN the absolute difference is greater than `reconcile_tolerance` THEN the system SHALL flag the row as drift.
2. WHEN the absolute difference is less than or equal to `reconcile_tolerance` THEN the system SHALL mark the row as in agreement and SHALL NOT flag it.
3. THE system SHALL read `reconcile_tolerance` from the policy configuration at request time and SHALL return the value used in the response, so that a reader can see the threshold behind each flag.
4. WHEN `reconcile_tolerance` is 0, as in the shipped `config/policy.json`, THEN the system SHALL flag every row whose SAP and Maximo quantities are not equal.
5. THE system SHALL flag a row as drift under the same rule that the scan uses to create a `reconciliation_drift` proposal, so that the drift view and the proposal inbox never disagree about which records drift.
6. WHEN a row is flagged as drift THEN the system SHALL include the id and status of the open `reconciliation_drift` proposal for that item and location, or null if none exists.
7. THE system SHALL return summary counts: rows compared, rows in agreement, rows flagged as drift and rows with an absent SAP quantity, such that the first equals the sum of the other three.
8. WHEN drift rows exist THEN the system SHALL list them before rows in agreement, ordered by the absolute difference from largest to smallest and then by `itemnum`.
9. WHEN the planted E9 drift is present in the mock data (VLV-BALL-2 at CENTRAL, Maximo 2 higher than SAP) THEN the system SHALL flag that row with a difference of -2, and WHEN the E9 reconcile has executed THEN the system SHALL show that row in agreement.
10. WHEN an operator opens the drift page THEN the web UI SHALL show the tolerance, the summary counts and, for every row, a visible drift or in-agreement indicator that does not rely on colour alone.

### Requirement 3: link to evidence
**User Story:** As an auditor, I want each row linked to the audit entries for that material, so that I can see which execution caused a difference.

#### Acceptance Criteria

1. WHEN a row is shown THEN the system SHALL link it to the audit entries (`runtime/audit.jsonl`) and proposals that touched that material.
2. WHEN a row is built THEN the system SHALL select the proposals whose `item` equals the row's `itemnum` and whose `to` or `from` location equals the row's storeroom, and SHALL return for each its `id`, `type`, `status` and `execution.finished_at`.
3. WHEN a row is built THEN the system SHALL select the audit entries whose `proposal` field is the id of one of the selected proposals, plus entries that carry the row's `item` directly, and SHALL return for each its `ts`, `event`, `actor`, `proposal` and `run`.
4. THE system SHALL leave out audit entries with `event` equal to `http` from the row links and SHALL omit their `request` and `response` bodies, so that credentials and payloads stay out of the drift view.
5. THE system SHALL order the linked audit entries of each row by `ts`, newest first, and SHALL cap them at a documented limit with a count of entries omitted.
6. IF no audit entry or proposal touched a material, THEN THE system SHALL return empty lists for that row, and the web UI SHALL show an explicit "no recorded activity" message in place of the links.
7. IF `runtime/audit.jsonl` does not exist, THEN THE system SHALL return empty evidence lists for every row and SHALL still return the balances.
8. WHEN a linked entry is shown in the web UI THEN the web UI SHALL link it to the existing audit page and, for a proposal, to the existing proposal page, using only ids that the API returned.
9. THE web UI SHALL render the drift page at `web/app/(app)/drift/page.tsx` through a typed client in `web/lib/api/drift.ts`, and SHALL show only values returned by the API, without computing quantities, differences or flags in the browser.
10. IF the API returns an error, THEN THE web UI SHALL show the returned `error` message and no rows.
11. THE web UI SHALL provide no control on the drift page that posts, approves, executes or creates a proposal; any fix remains the existing `reconciliation_drift` proposal reached through its link.
12. THE system SHALL cover the drift view with tests in `tests/test_drift.py` that run offline against the mocks and verify: balances per row, the tolerance boundary (difference equal to and above `reconcile_tolerance`), a SAP-absent row, the E9 planted drift and its disappearance after reconcile, empty evidence, an unreadable system, and unchanged audit, proposal and system state after a request.

## Constraints (from steering)
- Read-only; works on the mocks offline; mocks are the default.
- A GET route in `console/server.py`, documented in `docs/API.md` (enforced by `tests/test_api_routes.py`).
- A page in `web/app/(app)/` that renders only what the API returns.
- Tests in `tests/`; `python3 -I tests/test_e2e.py` must still pass.
