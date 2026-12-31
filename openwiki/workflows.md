---
type: guide
title: "Execution workflows"
description: "Scan, policy, approval, posting, reconcile, compensation and fulfilment."
---

# Execution workflows

[Wiki home](index.md)

scan -> detect -> propose -> govern -> approve or reject -> execute -> reconcile -> audit

## Policy

`govern` in [`analysis.py`](../agent/analysis.py) requires a human for: drift adjustments, duplicate merges, value over 5,000 USD, criticality A, requisitions. Auto-approval needs an enabled policy, type `transfer`, scope `intra_plant`, criticality C and value at most 500 USD. Everything else defaults to human approval. Values: [`policy.json`](../config/policy.json); editable subset and what-if: [`guardrails.py`](../agent/guardrails.py).

Tests: [`test_guardrails.py`](../tests/test_guardrails.py), [`test_drift.py`](../tests/test_drift.py).

## Execution

[`executor.py`](../agent/executor.py). Execution requires the last decision to be `approve`. A live run is refused when the key is already `started` or `done`. The reference is key plus attempt number, written into the SAP reference and the Maximo INVUSE.

| Type | SAP | Maximo |
|---|---|---|
| Intra-plant transfer | 311 | INVUSE transfer, COMPLETE |
| Cross-plant transfer | STO (UB), delivery, goods issue 641, receipt 101; or 647 when `sto_mode` is `one_step` | INVUSE cross-site transfer |
| Requisition | Purchase requisition | |
| Rebook | 311 | |
| Duplicate merge | 309 per storage location | Balance moves, then retired item status |
| Drift | 561 or 562 | |

Transfer: re-read live balances (pre-check), post SAP, post Maximo, compare both deltas. A dry run validates (SAP test run for the STO) and writes nothing.

## Compensation

On any failure the completed steps reverse in reverse order: 102 before 642, then delete the STO; 312 for a 311; cancel or reverse-transfer the INVUSE. An outbound delivery is left open for manual deletion in VL02N (shown as `left_open` via the shared mapping in [`compensation.py`](../agent/compensation.py), used by both [`job.py`](../agent/job.py) and [`console/live/model.py`](../console/live/model.py)). A failed reversal sets `manual_cleanup` in the ledger. Tests: [`test_e2e.py`](../tests/test_e2e.py), [`test_merge.py`](../tests/test_merge.py), [`test_runbooks.py`](../tests/test_runbooks.py).

## Fulfilment

After a live transfer: delivery note, label, three notification drafts and valuation ([`fulfilment.py`](../agent/fulfilment.py), [`documents.py`](../agent/documents.py)). Failure here never undoes a posting. Test: [`test_fulfilment.py`](../tests/test_fulfilment.py).

## Harmonization and views

[`harmonize.py`](../agent/harmonize.py) clusters duplicates with deterministic rules (merge 0.9, block 0.75) and gates new material requests. Read-only views: [`drift.py`](../agent/drift.py), [`exceptions.py`](../agent/exceptions.py), [`job.py`](../agent/job.py) (per-proposal step ownership, state including `left_open`, audit time/person, and current turn; `storeroom_release` is done only when the storeroom lead started a successful live run, executed requisitions wait on `purchasing` with only the requisition-number check claimed, and technician/purchasing steps are never invented and are omitted on rejected, failed or compensated proposals), [`value.py`](../agent/value.py), [`trace.py`](../agent/trace.py). Tests: [`test_harmonize.py`](../tests/test_harmonize.py), [`test_job.py`](../tests/test_job.py), [`test_value.py`](../tests/test_value.py), [`test_trace.py`](../tests/test_trace.py).

## Workflow builder

Graphs in `config/workflows/` are validated (every action has a compensation path, no write without an approval or policy gate) and simulated read-only ([`validator.py`](../agent/workflows/validator.py), [`simulator.py`](../agent/workflows/simulator.py)). The executor does not import them; runbooks label its steps ([`runbooks.py`](../agent/runbooks.py)).

## Episodes

E1 to E11 ([`episodes.py`](../agent/episodes.py), [doc](../docs/SCENARIOS_LIVE.md)) run through the same calls in the batch suite ([`suite.py`](../agent/suite.py), [`test_episodes.py`](../tests/test_episodes.py)). Stock alignment for real mode: [`align.py`](../agent/align.py).
