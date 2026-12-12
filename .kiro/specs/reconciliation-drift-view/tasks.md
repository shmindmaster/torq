# Implementation Plan: Reconciliation Drift View

## Overview

Build the read-only drift view in the order the steering prescribes for new read-only views: the pure builder `agent/drift.py` with its tests, the `Orchestrator.drift()` method, the `GET /api/drift` console route with `docs/API.md` and the route list in `tests/test_api_routes.py`, then the web client, components, page and nav entry. The last two tasks run the e2e script and the full unittest suite.

Conventions for every task: Python standard library plus `requests` only, stdlib `unittest`, tests offline, ASCII only in code and docs, README untouched. On this Windows host use `python` where the commands below say `python3`.

## Tasks

- [ ] 1. Build the pure drift builder `agent/drift.py` with tests
  - [ ] 1.1 Create `agent/drift.py` with `EVIDENCE_LIMIT = 20` and the per-row builder
    - Add `_row(...)` that reads one `snap.inv` entry and returns `itemnum`, `description`, `site`, `storeroom`, `plant`, `sloc`, `maximo` (`curbal`, `in_transit`, `total`), `sap_qty`, `difference`, `drift`
    - `difference = sap_qty - maximo.total`, or `None` when `sap_qty is None`; `drift = sap_qty is not None and abs(difference) > tol` (same predicate as `agent/analysis.py` drift detection)
    - Pure: no I/O, no calls to SAP or Maximo
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 2.4, 2.5_

  - [ ] 1.2 Add the evidence-matching helper to `agent/drift.py`
    - Select proposals whose `item` equals the row `itemnum` and whose `to` or `from` storeroom equals the row storeroom; return `id`, `type`, `status`, `finished_at` (from `execution.finished_at`, else `None`)
    - Select audit rows whose `proposal` is a selected proposal id or whose `item` equals the row `itemnum`; drop `event == "http"`; return only `ts`, `event`, `actor`, `proposal`, `run`
    - Order by `ts` descending, cap at `EVIDENCE_LIMIT`, return `omitted` as the count left out
    - Empty inputs give empty lists and `omitted == 0`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [ ] 1.3 Add `build(snap, cfg, proposals, audit_rows)` to `agent/drift.py`
    - Read `reconcile_tolerance` from the policy at call time and return it as `tolerance`
    - Build one row per `snap.inv` entry, attach `open_proposal` (`id`, `status` of the non-terminal `reconciliation_drift` proposal for the item and storeroom, else `None`) and `evidence`
    - Sort drift rows first by `abs(difference)` descending then `itemnum`; the other rows by `itemnum`
    - Return `as_of`, `tolerance`, `rows`, `summary` (`compared`, `in_agreement`, `drift`, `sap_absent`); each row falls in exactly one bucket
    - _Requirements: 1.1, 1.2, 1.12, 2.2, 2.3, 2.6, 2.7, 2.8, 3.1_

  - [ ] 1.4 Create `tests/test_drift.py` with example tests of the pure builder
    - Use small in-memory snapshot, proposal and audit structures (no servers, no files)
    - Cover: quantities and difference per row, tolerance boundary (difference equal to tolerance is not drift, one quarter above is), tolerance 0 flags any inequality, SAP-absent row (`sap_qty` and `difference` are `None`, no flag), summary partition, drift-first ordering, open proposal id and status, empty evidence lists, `http` events excluded without `request`/`response` bodies, cap with `omitted` count, repeated call gives identical output
    - _Requirements: 1.5, 1.6, 1.12, 2.1, 2.2, 2.4, 2.6, 2.7, 2.8, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.12_

  - [ ]* 1.5 Write property tests for the row arithmetic and flag
    - In `tests/test_drift.py`, seeded `random.Random(SEED)` with `SEED = 20260101`, `CASES = 200`, each case in `self.subTest`; quantities drawn as multiples of 0.25
    - **Property 1: Difference equals SAP minus Maximo, with the proposal's own sign convention**
    - **Property 2: Absent SAP quantity never flags and never reports a difference**
    - **Property 3: The drift flag matches the tolerance predicate exactly, at and around the boundary**
    - Tag each with `# Feature: reconciliation-drift-view, Property N: ...`
    - **Validates: Requirements 1.5, 1.6, 2.1, 2.2, 2.4**

  - [ ]* 1.6 Write property tests for summary and ordering
    - **Property 4: Summary counts partition the rows exactly once**
    - **Property 5: Drift rows sort before in-agreement rows, by descending absolute difference then itemnum**
    - Generate 0 to 30 rows with forced ties on `abs(difference)` and some `sap_qty = None`
    - **Validates: Requirements 2.7, 2.8**

  - [ ]* 1.7 Write property tests for evidence matching
    - **Property 6: Evidence excludes `http` audit events and is capped with an accurate omitted count**
    - **Property 7: Evidence proposal matching is exact on item and location, in either direction**
    - **Property 8: No evidence yields empty lists, not errors**
    - Include more than `EVIDENCE_LIMIT` linked entries mixed with `http` entries, `None` storerooms and empty lists
    - **Validates: Requirements 3.2, 3.4, 3.5, 3.6, 3.7**

- [ ] 2. Checkpoint - Ensure all tests pass
  - Run `python -I tests/test_drift.py`; ensure all tests pass, ask the user if questions arise.

- [ ] 3. Add the Orchestrator method
  - [ ] 3.1 Add `Orchestrator.drift()` in `agent/orchestrator.py`, next to `clusters()` and `value()`
    - Build one `self.snapshot()`, load `list(self.store.load().values())` and `self.audit.read(100000)`, call `agent.drift.build(...)`
    - Take no lock and write nothing; let client exceptions propagate so no partial rows are built
    - _Requirements: 1.1, 1.7, 1.9, 1.11_

  - [ ] 3.2 Add mock-lab tests to `tests/test_drift.py` using `tests/connector_lab.py`
    - Balances per row match values read from the mocks (curbal plus in-transit, SAP sum), and rows exist for every mapped storeroom inventory record
    - E9: VLV-BALL-2 at CENTRAL is flagged with difference -2 before reconcile and is in agreement after the `reconciliation_drift` proposal executes
    - Missing `runtime/audit.jsonl` still returns balances with empty evidence
    - Unreachable system: `Orchestrator.drift()` raises and no rows are returned
    - After two calls, `runtime/proposals.json`, the idempotency ledger, the mock system state and the non-`http` audit entries are unchanged
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.7, 1.8, 1.9, 1.11, 1.12, 2.9, 3.7, 3.12_

- [ ] 4. Add the console route and documentation
  - [ ] 4.1 Wire `GET /api/drift` in `console/server.py`
    - Add `if u.path == "/api/drift": return self.jsend(200, o.drift())` next to `/api/harmonize`; add the route to the module docstring route list
    - Errors flow through the existing `except Exception` handler as `{"error": ...}` with a 500 status
    - _Requirements: 1.9, 1.10_

  - [ ] 4.2 Document the route in `docs/API.md`
    - Add `### GET /api/drift` under "Value and master data" with a trimmed sample response: `tolerance`, `summary`, a drift row, an in-agreement row, a SAP-absent row, one evidence entry, and the documented `EVIDENCE_LIMIT` of 20
    - ASCII only
    - _Requirements: 1.10, 3.5_

  - [ ] 4.3 Add `("GET", "/api/drift")` to the hard-coded route list in `tests/test_api_routes.py` and add an HTTP test
    - In `tests/test_drift.py`, call `/api/drift` through the console on a free port against the mocks: status 200, `rows`, `summary` and `tolerance` present, body contains no `request` or `response` keys inside `evidence.audit`
    - Error case: an unreadable system returns an error status and a body `{"error": "..."}` with no `rows`
    - _Requirements: 1.8, 1.9, 1.10, 2.3, 3.4, 3.12_

- [ ] 5. Checkpoint - Ensure all tests pass
  - Run `python -I tests/test_drift.py` and `python -I tests/test_api_routes.py`; ensure all tests pass, ask the user if questions arise.

- [ ] 6. Build the web UI
  - [ ] 6.1 Create the typed client `web/lib/api/drift.ts`
    - Read `web/AGENTS.md` first; follow `web/lib/api/harmonize.ts` (`loose`, `useApiQuery`)
    - Schemas `driftRow` and `driftResponse` as in the design; export `useDrift()` calling `/drift`
    - _Requirements: 3.9, 3.10_

  - [ ] 6.2 Create the drift components in `web/components/drift/`
    - `drift-evidence.tsx`: link proposals and audit entries with the existing `proposalHref()` and `auditHref()` helpers using only returned ids; show "no recorded activity" when both lists are empty; show the `omitted` count
    - `drift-table.tsx`: SAP qty, Maximo qty (curbal plus in-transit shown from API fields), difference, an indicator with an icon and a text label ("Drift" or "In agreement"), a distinct label for absent SAP quantity, and the open proposal link
    - `drift-view.tsx`: `useDrift()`, tolerance, summary counts, `DriftTable`; errors through `ErrorPanel` showing the API `error` message and no rows
    - No `useApiMutation`, no post, approve, execute or create controls; no quantity, difference or flag computed in the browser
    - _Requirements: 2.10, 3.6, 3.8, 3.9, 3.10, 3.11_

  - [ ] 6.3 Add the page and the nav entry
    - Create `web/app/(app)/drift/page.tsx` rendering `DriftView`
    - Add a "Drift" entry to `NAV` in `web/lib/domain.ts` under "Operate" next to "Harmonize" and map its icon in `web/components/shell/nav-icons.tsx`
    - Run the web type check and lint scripts from `web/package.json` and fix any errors in the new files
    - _Requirements: 3.8, 3.9, 3.11_

- [ ] 7. Run the end-to-end script
  - Run `python3 -I tests/test_e2e.py` (use `python` on this Windows host); it must pass with no changes to its expectations
  - _Requirements: 1.8, 1.11, 2.9_

- [ ] 8. Run the full unittest suite
  - Run `python3 -I -m unittest discover -s tests -p "test_*.py"` (use `python` on this Windows host); every test must pass, including `tests/test_drift.py` and `tests/test_api_routes.py`
  - _Requirements: 1.10, 3.12_

## Notes

- Tasks marked with `*` are optional property tests and can be skipped for a faster MVP; the unit and mock-lab tests in tasks 1.4, 3.2 and 4.3 are required.
- Property tests are seeded stdlib `unittest` cases, per the design; no property-testing library is added.
- Tasks 7 and 8 are required final checks.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["1.3"] },
    { "id": 3, "tasks": ["1.4", "3.1", "6.1"] },
    { "id": 4, "tasks": ["1.5", "4.1", "6.2"] },
    { "id": 5, "tasks": ["1.6", "4.2", "6.3"] },
    { "id": 6, "tasks": ["1.7"] },
    { "id": 7, "tasks": ["3.2"] },
    { "id": 8, "tasks": ["4.3"] },
    { "id": 9, "tasks": ["2"] },
    { "id": 10, "tasks": ["5"] },
    { "id": 11, "tasks": ["7"] },
    { "id": 12, "tasks": ["8"] }
  ]
}
```
