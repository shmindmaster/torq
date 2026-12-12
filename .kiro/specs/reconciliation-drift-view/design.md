# Design Document

Feature: reconciliation drift view

## Overview

The drift view is a new read-only comparison of SAP and Maximo balances, added as one more "view" alongside `/api/harmonize` and `/api/value`.
It follows the steering's "new read-only views" pattern exactly:

- a pure builder `agent/drift.py` that takes an `agent.analysis.Snapshot` (already built fresh from both systems) plus the loaded audit rows and proposal store, and returns the JSON body;
- a GET route `/api/drift` wired into `console/server.py`'s existing dispatch chain and documented in `docs/API.md`;
- a typed client `web/lib/api/drift.ts`;
- a page `web/app/(app)/drift/page.tsx` with presentational components under `web/components/drift/`;
- tests in `tests/test_drift.py`, offline, against `tests/connector_lab.py`.

No new route module, no new dependency, no write path. The route only reads: `Orchestrator.snapshot()`, `Orchestrator.store.load()` and `Orchestrator.audit.read()`, all of which already exist and are already used read-only by `/api/overview`, `/api/harmonize` and `/api/value`.

**Open items this design decides:**

- **Route path**: `GET /api/drift`. It matches the one-word-noun convention of the sibling read views (`/api/overview`, `/api/harmonize`, `/api/value`) and the web route `web/app/(app)/drift/page.tsx` the requirements already name (Requirement 3.9).
- **Evidence cap (Requirement 3.5)**: **20** linked audit entries per row, newest first, with `omitted` set to the count left out. 20 matches the console's existing per-proposal trace granularity (a transfer typically produces well under 20 `step`/`decision`/`proposal_created` events) while keeping the response small when a long-lived item has many historical proposals. The exact number is a documented constant (`agent/drift.py:EVIDENCE_LIMIT`), not a policy value, because it bounds payload size rather than expressing a business rule.

## Architecture

```mermaid
flowchart LR
    subgraph Console["console/server.py"]
        R["GET /api/drift"]
    end
    subgraph Agent["agent/"]
        SNAP["analysis.Snapshot(cfg, maximo, sap)"]
        BUILD["drift.build(snap, cfg, proposals, audit_rows)"]
    end
    subgraph Store["agent/store.py"]
        AUDIT["Audit.read()"]
        PROP["ProposalStore.load()"]
    end
    R --> SNAP
    SNAP --> BUILD
    AUDIT --> BUILD
    PROP --> BUILD
    BUILD --> R
```

`Snapshot.__init__` already reads Maximo inventory (`curbal`, `in_transit`) and SAP stock (`sap_qty`) for every mapped `(item, storeroom)` pair in one pass (`agent/analysis.py` lines 29-84), and `agent/analysis.py`'s own drift detection (`govern`'s sibling code, lines 246-247: `tol = pol["reconcile_tolerance"]; drift = {... abs(v["sap_qty"] - (v["curbal"] + v["in_transit"])) > tol}`) already expresses the exact flag rule Requirement 2.5 asks the drift view to share. `agent/drift.py` reuses `Snapshot` as-is and reuses the same comparison so the drift view and the proposal inbox can never disagree (Requirement 2.5).

Because the whole computation happens over one `Snapshot` built from one pair of HTTP read passes, Requirement 1.7 ("same snapshot of one request") is satisfied structurally: the route builds exactly one `Snapshot`, and `drift.build` never calls SAP or Maximo again.

### Request flow

1. `console/server.py` route dispatch (`Handler.route`, GET branch) adds `if u.path == "/api/drift": return self.jsend(200, o.drift())` next to the other one-liner view calls (`/api/harmonize`, `/api/value`), following the existing `if u.path == "/api/xxx":` chain — no new regex, no new module registration needed in the dispatcher itself.
2. `Orchestrator.drift(self)` (new method in `agent/orchestrator.py`, next to `clusters()` and `value()`) builds one `Snapshot`, loads proposals and audit rows, and calls `drift.build(...)`.
3. `agent/drift.py:build()` is a pure function: given a snapshot, config, proposal list and audit rows, it returns the response dict. No I/O inside it.
4. Any exception from the SAP or Maximo clients (both already raise `SapError`/`MaximoError`, which are not `AgentError`) propagates up through `route()`'s existing `except Exception as e: self.jsend(500, {"error": ...})` handler — satisfying Requirement 1.9 (error body, error status, no partial rows) with no new error handling code. A `SapError`/`MaximoError` raised while building the snapshot aborts before any row is constructed, so nothing partial is ever serialized.

## Components and Interfaces

### `agent/drift.py` (new)

```python
EVIDENCE_LIMIT = 20  # audit entries kept per row (Requirement 3.5); "omitted" carries the rest

def build(snap, cfg, proposals, audit_rows):
    """Pure. snap: analysis.Snapshot. proposals: list of stored proposal dicts (Orchestrator.store.load().values()).
    audit_rows: list of audit dicts (Orchestrator.audit.read(limit=big)). Returns the /api/drift response body."""

def _row(item, storeroom, snap, cfg, tol, proposals_by_item_loc, audit_by_item):
    """One row: quantities, difference, drift flag, linked proposal id/status, evidence (capped)."""
```

- Iterates `snap.inv` (every Maximo inventory record at a mapped storeroom — this is exactly the set `Snapshot.__init__` already restricts to `cfg.by_sr`, i.e. "every Maximo inventory record at a storeroom listed in `config/mapping.json`", satisfying Requirement 1.2 for free).
- Maximo quantity = `v["curbal"] + v["in_transit"]` (already computed in `Snapshot.inv`, Requirement 1.3), reported as `curbal` and `in_transit` as separate fields plus the combined `maximo_qty`.
- SAP quantity = `v["sap_qty"]` (already the sum of `MatlWrhsStkQtyInMatBaseUnit` over the mapped material at the row's plant/sloc — `Snapshot.__init__` lines 61-66 — Requirement 1.4), `None` when SAP had no stock row (Requirement 1.6).
- Difference = `sap_qty - maximo_qty` when `sap_qty is not None`, else `None`; this is the same sign `analysis.py` line 368 (`d = v["sap_qty"] - (v["curbal"] + v["in_transit"])`) uses for `evidence["drift"]["delta"]` on a `reconciliation_drift` proposal (Requirement 1.5).
- Drift flag = `sap_qty is not None and abs(difference) > tol`, the same predicate `analysis.py` line 247 uses to decide which `(item, storeroom)` pairs become `reconciliation_drift` proposals (Requirement 2.1, 2.2, 2.5). A `None` SAP quantity never flags and never reports a difference (Requirement 1.6).
- Evidence: for each row, scan `proposals` for `p["item"] == itemnum and (p["to"] or {}).get("storeroom") == storeroom or (p["from"] or {}).get("storeroom") == storeroom` (Requirement 3.2) and `audit_rows` for `r.get("proposal") in {matched proposal ids} or r.get("item") == itemnum` (Requirement 3.3), excluding `event == "http"` (Requirement 3.4), sorted by `ts` descending, capped at `EVIDENCE_LIMIT` with `"omitted": max(0, total - EVIDENCE_LIMIT)` (Requirement 3.5).
- Linked open `reconciliation_drift` proposal: among the matched proposals, the one with `type == "reconciliation_drift"` and `status` not a terminal state (`executed`, `rejected`); its `id` and `status`, or `None` (Requirement 2.6).
- Sort: drift rows first, by `abs(difference)` descending then `itemnum` ascending; in-agreement rows after, by `itemnum` ascending (ordering only matters where the requirement specifies it — Requirement 2.8 only orders drift rows explicitly, so in-agreement rows get a stable secondary order by `itemnum` for determinism, satisfying Requirement 1.12).
- Summary counts: `compared`, `in_agreement`, `drift`, `sap_absent`, with `compared == in_agreement + drift + sap_absent` by construction (each row falls into exactly one bucket) (Requirement 2.7).

### `agent/orchestrator.py` (modified)

```python
def drift(self):
    """Reconciliation drift view (R: reconciliation-drift-view). Read-only: one snapshot, no writes."""
    from . import drift as drift_mod
    snap = self.snapshot()
    proposals = list(self.store.load().values())
    audit_rows = self.audit.read(100000)
    return drift_mod.build(snap, self.cfg, proposals, audit_rows)
```

Placed next to `clusters()` and `value()`. `self.snapshot()` is the existing one-liner (`Snapshot(self.cfg, self.maximo, self.sap)`) already used by `scan()`, `overview()` and `clusters()`; it performs the two read passes and nothing else, so no lock is needed around it (the existing read-only views `clusters()` and `value()` do not take `self.lock` either, since a snapshot read never mutates `self.store` or `self.audit`). `self.audit.read(100000)` mirrors the existing `/api/audit` route's own call (`console/server.py` line 142: `o.audit.read(100000, ...)`).

### `console/server.py` (modified)

One line added to the existing `if method == "GET":` chain, next to `/api/harmonize`:

```python
if u.path == "/api/drift":
    return self.jsend(200, o.drift())
```

Also update the module docstring's route list (the comment block at the top enumerating `GET` routes) to mention `/api/drift`, matching the existing documentation convention in that file.

### `docs/API.md` (modified)

New `### GET /api/drift` entry under "Value and master data" (next to `/api/harmonize`), with a trimmed sample response covering a drift row, an in-agreement row, a SAP-absent row, the `tolerance`, `summary`, and one evidence entry — satisfying Requirement 1.10. `tests/test_api_routes.py`'s `documented` set check does not need touching for *this* feature (that set is maintained by hand for every route the console serves; it is extended here by adding `("GET", "/api/drift")` to its list alongside the others, otherwise `test_api_doc_lists_every_route_the_console_serves` would still pass trivially since it only asserts the documented routes are a *subset* check per listed route — concretely: the test asserts every route *in its own hard-coded list* is documented, so the list in that test file must also gain `("GET", "/api/drift")` or the route simply goes unchecked, not failing; adding it keeps the new route under the same discipline as every other route). README is not touched.

### `web/lib/api/drift.ts` (new)

Typed client with zod schemas, following `web/lib/api/harmonize.ts`'s shape:

```typescript
export const driftRow = loose({
  itemnum: z.string(), description: z.string().nullish(), site: z.string().nullish(), storeroom: z.string().nullish(),
  plant: z.string().nullish(), sloc: z.string().nullish(),
  maximo: loose({ curbal: z.number(), in_transit: z.number(), total: z.number() }),
  sap_qty: z.number().nullable(),
  difference: z.number().nullable(),
  drift: z.boolean(),
  open_proposal: loose({ id: z.string(), status: z.string() }).nullable(),
  evidence: loose({
    proposals: z.array(loose({ id: z.string(), type: z.string(), status: z.string(), finished_at: z.string().nullable() })),
    audit: z.array(loose({ ts: z.string(), event: z.string(), actor: z.string().nullish(), proposal: z.string().nullish(), run: z.string().nullish() })),
    omitted: z.number(),
  }),
})
export const driftResponse = loose({
  as_of: z.string().nullish(),
  tolerance: z.number(),
  rows: z.array(driftRow),
  summary: loose({ compared: z.number(), in_agreement: z.number(), drift: z.number(), sap_absent: z.number() }),
})
export function useDrift() { return useApiQuery("/drift", driftResponse) }
```

`loose(...)` (re-exported `z.looseObject` from `web/lib/api/core.ts`) is used throughout so additive server fields never break the client, matching every other `web/lib/api/*.ts` file. `useApiQuery` is the existing hook from `web/lib/api/hooks.ts` (TanStack Query); no new data-fetching abstraction.

### `web/app/(app)/drift/page.tsx` and `web/components/drift/` (new)

```
web/app/(app)/drift/page.tsx          -> export default function DriftPage() { return <DriftView /> }
web/components/drift/drift-view.tsx   -> fetches useDrift(), renders Page header, tolerance + summary counts, DriftTable
web/components/drift/drift-table.tsx  -> one row per DriftRow: SAP qty, Maximo qty (curbal + in-transit), difference, drift/in-agreement indicator, evidence links
web/components/drift/drift-evidence.tsx -> renders evidence.proposals / evidence.audit as links via proposalHref()/auditHref() (web/lib/links.ts), or "no recorded activity" when both are empty
```

Following `web/components/harmonize/harmonize-view.tsx`'s pattern: `Page` header (`web/components/shared/page-header.tsx`), `Query` wrapper for loading/error/empty states (`web/components/shared/states.tsx`), `ErrorPanel` showing the API's own `error` message on failure (Requirement 3.10), `StatusBadge`-style indicator for drift/in-agreement that is not colour-only — an icon plus text label (e.g. "Drift" with a triangle icon, "In agreement" with a check icon), satisfying Requirement 2.10's "does not rely on colour alone". The page computes nothing: every displayed value (quantities, difference, flag, counts) comes straight from the API response (Requirement 3.9). No action buttons, no mutation hook is imported — the component tree contains no `useApiMutation` call, which is how Requirement 3.11 ("no control that posts, approves, executes or creates a proposal") is structurally enforced. `web/lib/domain.ts`'s `NAV` gets one new entry (`{ title: "Drift", href: "/drift", icon: "..." }`) under the "Operate" group, next to "Harmonize", so the page is reachable from the sidebar; `web/components/shell/nav-icons.tsx` gets one new icon mapping (e.g. `"scale"` → `ScaleIcon`, available in `lucide-react`, already a dependency).

## Data Models

### Drift row (API shape, returned by `agent/drift.py:build`)

| Field | Type | Source |
|---|---|---|
| `itemnum` | string | `snap.inv` key |
| `description` | string | `snap.items[itemnum]["description"]` |
| `site`, `storeroom`, `plant`, `sloc` | string | `cfg.loc(storeroom)` |
| `maximo.curbal` | number | `snap.inv[...]["curbal"]` |
| `maximo.in_transit` | number | `snap.inv[...]["in_transit"]` |
| `maximo.total` | number | `curbal + in_transit` |
| `sap_qty` | number \| null | `snap.inv[...]["sap_qty"]` |
| `difference` | number \| null | `sap_qty - maximo.total`, or `null` when `sap_qty` is `null` |
| `drift` | bool | `sap_qty is not None and abs(difference) > tolerance` |
| `open_proposal` | `{id, status}` \| null | the row's open `reconciliation_drift` proposal, if any |
| `evidence.proposals[]` | `{id, type, status, finished_at}` | proposals touching this item/storeroom |
| `evidence.audit[]` | `{ts, event, actor, proposal, run}` | non-`http` audit rows linked to those proposals, or carrying `item == itemnum` |
| `evidence.omitted` | number | count of linked audit entries beyond `EVIDENCE_LIMIT` |

### Response envelope

```json
{"as_of": "2026-12-02", "tolerance": 0,
 "rows": [ { "...": "drift row, see above" } ],
 "summary": {"compared": 44, "in_agreement": 40, "drift": 3, "sap_absent": 1}}
```

This mirrors the shape of `/api/overview` (`as_of`, rows, `summary`) and `/api/harmonize` (`as_of`, rows, `summary`), so the web client's existing patterns for rendering a summarized, row-based read view apply unchanged.

No new persisted data model: the drift view reads `Snapshot` (in-memory, rebuilt per request), `ProposalStore` (`runtime/proposals.json`) and `Audit` (`runtime/audit.jsonl`), all unchanged by this feature.

## Correctness Properties

This feature is a read-only aggregation/reporting view over existing data (SAP stock, Maximo inventory, proposals, audit log) assembled into rows with simple arithmetic (subtraction), a threshold comparison, and a sort/filter/cap. It is not a parser or serializer, but `agent/drift.py:build` is a pure function with a well-defined input (a `Snapshot`, a policy tolerance, a list of proposals, a list of audit rows) and output (the response dict), and its behavior varies meaningfully across the input space (different quantity combinations, different tolerance values, different proposal/audit linkages, different row counts). Property-style testing is applicable to this pure core, implemented with stdlib `unittest` and a seeded `random.Random` (see Testing Strategy); the HTTP route wiring and the UI rendering are not (those get example-based/integration tests).

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Difference equals SAP minus Maximo, with the proposal's own sign convention

For any row where the SAP quantity is not absent, the reported `difference` equals `sap_qty - (curbal + in_transit)`.

**Validates: Requirements 1.5**

### Property 2: Absent SAP quantity never flags and never reports a difference

For any row where SAP has no stock row for the mapped material at the row's plant/sloc, `sap_qty` is `null`, `difference` is `null`, and `drift` is `false`, regardless of the Maximo quantity or the tolerance.

**Validates: Requirements 1.6**

### Property 3: The drift flag matches the tolerance predicate exactly, at and around the boundary

For any row with a non-absent SAP quantity and any non-negative tolerance, `drift` is `true` if and only if `abs(difference) > tolerance`; in particular a row whose absolute difference equals the tolerance exactly is never flagged, and a row whose absolute difference exceeds the tolerance by any positive amount is always flagged.

**Validates: Requirements 2.1, 2.2, 2.4**

### Property 4: Summary counts partition the rows exactly once

For any set of rows, `summary.compared` equals `summary.in_agreement + summary.drift + summary.sap_absent`, and every row contributes to exactly one of the three (a `sap_absent` row is never also counted as `drift` or `in_agreement`).

**Validates: Requirements 2.7**

### Property 5: Drift rows sort before in-agreement rows, by descending absolute difference then itemnum

For any set of rows, every row flagged as drift appears before every row not flagged as drift, the drift rows are ordered by `abs(difference)` descending and then by `itemnum` ascending among ties.

**Validates: Requirements 2.8**

### Property 6: Evidence excludes `http` audit events and is capped with an accurate omitted count

For any row and any set of audit rows linked to it, the returned `evidence.audit` list never contains an entry with `event == "http"`, never exceeds `EVIDENCE_LIMIT` entries, is ordered by `ts` descending, and `evidence.omitted` equals the number of linked non-`http` entries beyond the first `EVIDENCE_LIMIT`.

**Validates: Requirements 3.4, 3.5**

### Property 7: Evidence proposal matching is exact on item and location, in either direction

For any row and any set of proposals, a proposal appears in `evidence.proposals` if and only if its `item` equals the row's `itemnum` and its `to` or `from` location's `storeroom` equals the row's storeroom; no proposal for a different item or a different storeroom is ever included.

**Validates: Requirements 3.2**

### Property 8: No evidence yields empty lists, not errors

For any row with no matching proposals and no matching audit rows, `evidence.proposals` and `evidence.audit` are both empty lists and `evidence.omitted` is `0`.

**Validates: Requirements 3.6, 3.7**

## Property Reflection

- A property stating "a row's `drift` flag matches whether it appears before the tolerance-equal boundary" is subsumed by Property 3 (the exact `>` predicate at the boundary already forces this).
- A property that difference sign matches "SAP higher => positive" is the same statement as Property 1 (subtraction order), not a separate property.
- A property that `maximo.total == curbal + in_transit` was considered but dropped: it restates a field computation already guaranteed by `Snapshot` (tested in `tests/test_analysis.py`, out of scope for this feature's new code) rather than a drift-view-specific behavior; Property 1 already exercises the combined total implicitly since `difference` depends on it.
- Properties 4 and 5 both operate over "the whole row set" rather than one row; they are kept separate because one is a counting invariant (partition) and the other is an ordering invariant — neither implies the other (a correctly partitioned set can still be sorted wrong, and a correctly sorted set could still double-count).
- Property 7 (proposal matching) and Property 6 (audit matching/cap) are kept separate because they test different predicates (item+location equality vs. `event != "http"` plus cap/order) over different inputs (proposals vs. audit rows); collapsing them would hide which one failed.

## Error Handling

- **Either system unreachable or errors while building the `Snapshot`** (`SapError`, `MaximoError`, `requests` exceptions): not caught specially by the new route; they propagate to `Handler.route`'s existing `except Exception as e: self.jsend(500, {"error": f"{type(e).__name__}: {e}"})`, producing the `{"error": "..."}` body and a 500 status before any row is built — satisfying Requirement 1.9 ("SHALL NOT return partial rows") by construction, since `drift.build` is never called.
- **`runtime/audit.jsonl` does not exist**: `Audit.read()` already returns `[]` in that case (`agent/store.py` lines 32-33: `if not os.path.exists(self.path): return []`); `agent/drift.py:build` treats an empty audit list as "no entries match any row", producing empty `evidence.audit` for every row while `rows` and `summary` are still returned in full — satisfying Requirement 3.7.
- **No proposals or audit rows touch a given material**: handled as the normal, non-error case of empty evidence lists (Requirement 3.6); the web UI shows "no recorded activity" instead of treating it as a fetch error.
- **Malformed query parameters**: the route takes no query parameters, so there is nothing to validate; any future parameter is out of scope.
- **Web UI fetch failure**: `web/lib/api/core.ts`'s existing `ApiError` / `request()` machinery already turns a non-2xx response into a thrown `ApiError` carrying the server's `error` message; `DriftView` renders it through the existing `ErrorPanel` component, unchanged from every other page (Requirement 3.10).

## Testing Strategy

### Unit and integration tests (`tests/test_drift.py`, stdlib `unittest`, offline via `tests/connector_lab.py`)

Example-based tests cover the specific scenarios the requirements name directly (Requirement 3.12):

- `test_drift_row_reports_both_quantities_and_difference` — one row's `sap_qty`, `maximo.curbal`, `maximo.in_transit` and `difference` match values read directly from the mocks.
- `test_tolerance_boundary_equal_is_not_drift_and_above_is` — sets `reconcile_tolerance` via the lab's policy override, asserts a row at exactly the tolerance is not flagged and one unit above is.
- `test_sap_absent_row_has_null_quantity_and_no_flag` — a mapped item/storeroom pair with no SAP stock row returns `sap_qty: null`, `difference: null`, `drift: false`.
- `test_e9_planted_drift_is_flagged_and_clears_after_reconcile` — `VLV-BALL-2` at `CENTRAL` (the planted E9 scenario already used by `tests/test_e2e.py` line 138) is flagged with `difference == -2` before the reconcile proposal executes, and shows `in_agreement` after (mirrors the existing `self.pick(props, "VLV-BALL-2", "reconciliation_drift")` assertion pattern).
- `test_rows_with_no_history_return_empty_evidence_lists` — an item with no proposals or audit entries gets `evidence.proposals == []`, `evidence.audit == []`, `omitted == 0`.
- `test_missing_audit_file_still_returns_full_balances` — call `/api/drift` against a lab whose `runtime/audit.jsonl` was never created; balances and summary are still complete, every row's evidence is empty.
- `test_unreachable_system_returns_error_and_no_rows` — point the lab's `Config` at a closed port (or use `lab.inject`/a stopped mock) and assert a 5xx JSON `{"error": ...}` body with no `rows` key, rather than a partial list.
- `test_drift_route_does_not_write_anything` — snapshot `runtime/proposals.json`, `runtime/audit.jsonl` (mtimes and content) and the mock systems' state before and after calling `GET /api/drift` twice; assert byte-for-byte equality (Requirement 1.11, 1.12).
- `test_evidence_excludes_http_events_and_caps_with_omitted_count` — seed more than `EVIDENCE_LIMIT` linked audit rows (mixed `http` and non-`http`) for one item and assert the cap, order and `omitted` count.
- `test_route_is_documented` is already covered by the existing `tests/test_api_routes.py`; this feature adds `("GET", "/api/drift")` to that file's hard-coded list rather than duplicating the check in `tests/test_drift.py`.

### Property tests with seeded `random` (stdlib `unittest`, no new dependency)

The steering allows only the standard library plus `requests`, and tests must pass offline, so the properties above are implemented without a property-testing library. Each property is one `unittest.TestCase` method in `tests/test_drift.py` that draws generated cases from `random.Random(SEED)`, where `SEED` is a fixed module constant (for example `SEED = 20260101`). A fixed seed makes every run deterministic and reproducible, so a failure always reproduces from the same inputs. The generators are small helpers in the test module and add no code outside `tests/`.

Rules for every property test:

- It runs `CASES = 200` generated cases (above the 100-case minimum), each wrapped in `with self.subTest(case=i, ...)`, so one failing case is reported with its index and inputs and the remaining cases still run.
- It creates its own `random.Random(SEED)` inside the method (not the global `random` module), so test order and other tests cannot change the sequence.
- It carries a tag comment in the form `# Feature: reconciliation-drift-view, Property N: <property text>`.
- It calls the pure functions in `agent/drift.py` (`_row`, the summarizing and sorting step of `build`, and the evidence-matching helper) with small in-memory structures that mimic the subset of `Snapshot`, proposal and audit-row shape the builder reads. No mock servers, sockets or files are involved, so these tests are fast and offline. Whole-`Snapshot` behavior against live mocks is covered by the example tests above.
- Generators deliberately include the edge cases the properties name: quantities that are integers, fractions and zero; `sap_qty = None`; `tolerance = 0` and positive tolerances; differences exactly equal to, one step below and one step above the tolerance; empty proposal and audit lists; and audit lists with more than `EVIDENCE_LIMIT` linked entries mixed with `http` entries. Quantities are drawn as multiples of 0.25 (or as integers) so sums and differences are exact in binary floating point and boundary comparisons are not distorted by rounding.

```python
import random
import unittest

from agent import drift

SEED = 20260101
CASES = 200

class DriftPropertyTests(unittest.TestCase):
    def test_property_1_difference_equals_sap_minus_maximo(self):
        # Feature: reconciliation-drift-view, Property 1: For any row where the SAP quantity is not absent,
        # the reported difference equals sap_qty - (curbal + in_transit)
        rng = random.Random(SEED)
        for i in range(CASES):
            curbal, in_transit, sap_qty = (rng.randint(0, 400) / 4 for _ in range(3))
            with self.subTest(case=i, curbal=curbal, in_transit=in_transit, sap_qty=sap_qty):
                row = build_one_row(curbal=curbal, in_transit=in_transit, sap_qty=sap_qty, tolerance=0)
                self.assertEqual(row["difference"], sap_qty - (curbal + in_transit))
```

`build_one_row`, `make_rows`, `make_proposals` and `make_audit` are test-module helpers that assemble the in-memory inputs and call the pure builder; they are not part of the production code.

- **Property 1, 2, 3** (per-row arithmetic and flag): draw `curbal`, `in_transit`, `sap_qty` (with `None` for a share of the cases) and `tolerance` (>= 0), and check the stated relationship against `agent/drift.py`'s row-building helper. For Property 3, a share of the cases sets `sap_qty` so that `abs(difference)` is exactly `tolerance`, `tolerance` plus one quarter, and `tolerance` minus one quarter (when non-negative).
- **Property 4, 5** (set-level counting and ordering): draw lists of 0 to 30 synthetic rows (random quantities, some with `sap_qty=None`, repeated `itemnum` prefixes to force ties on `abs(difference)`) and a tolerance, run them through `build`'s summarizing and sorting step, and check the partition and ordering invariants.
- **Property 6, 7, 8** (evidence matching): draw lists of synthetic proposals (random `item`, `to` and `from` storeroom including `None`, `type`, `status`) and audit rows (random `event` including `http`, `proposal`, `item`, `ts`), run the evidence-matching helper for a fixed target item and storeroom, and check inclusion and exclusion, the `http` exclusion, the cap, the order and the `omitted` count. A share of the cases draws empty lists to cover Property 8.

The example tests and the seeded-random property tests are complementary: the example tests pin the exact mock-data scenarios the requirements name (E9, the shipped `reconcile_tolerance: 0`, the missing-audit-file case, an unreadable system, no writes), and the property tests sweep the input space (quantities, tolerances and evidence combinations) that a fixed set of examples cannot practically cover. Both run under the existing `python3 -I -m unittest discover -s tests -p "test_*.py"` command with no change to how tests are invoked, and no dependency is added.
