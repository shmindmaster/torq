# Requirements: reconciliation drift view

> STUB, to be completed in Kiro. Only the introduction and the user stories below are written. Generate the acceptance criteria refinements,
> `design.md` and `tasks.md` in Kiro, then implement the tasks with Kiro. Do not hand-write design.md or tasks.md.

## Introduction
After Torq executes proposals, operators need one place to confirm that SAP and Maximo still agree. The drift view compares SAP and Maximo
balances per material and plant (storage location / storeroom), flags every mismatch above `reconcile_tolerance` in `config/policy.json`, and links each
row to the audit entries that touched that material. It is read-only: it never posts, and any fix goes through the existing `reconciliation_drift` proposal.

## Requirement 1: compare balances after execution
**User story:** As a plant controller, I want to see SAP and Maximo quantities side by side for every mapped material and location, so that I can trust the books after the agent moves stock.
1. WHEN the drift view is opened THEN the system SHALL read live balances from both systems through the existing clients and show, per material and location, the SAP quantity, the Maximo quantity and the difference.

## Requirement 2: flag mismatches
**User story:** As a maintenance manager, I want mismatches flagged, so that I do not approve moves against wrong numbers.
1. WHEN the absolute difference is greater than `reconcile_tolerance` THEN the system SHALL flag the row as drift.

## Requirement 3: link to evidence
**User story:** As an auditor, I want each row linked to the audit entries for that material, so that I can see which execution caused a difference.
1. WHEN a row is shown THEN the system SHALL link it to the audit entries (`runtime/audit.jsonl`) and proposals that touched that material.

## Constraints (from steering)
- Read-only; works on the mocks offline; mocks are the default.
- A GET route in `console/server.py`, documented in `docs/API.md` (enforced by `tests/test_api_routes.py`).
- A page in `web/app/(app)/` that renders only what the API returns.
- Tests in `tests/`; `python3 -I tests/test_e2e.py` must still pass.
