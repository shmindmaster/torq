---
type: reference
title: "Data model and data flow"
description: "Proposals, ledger, audit, configuration and source data."
---

# Data model and data flow

[Wiki home](index.md)

There is no database. State is files under `runtime/` (`LAB_RUNTIME`), written by [`store.py`](../agent/store.py) under a process-level lock.

| File | Content |
|---|---|
| `proposals.json` | Proposals keyed by ID; atomic replace |
| `ledger.jsonl` | Request-key states: `started`, `done`, `compensated`, `failed` |
| `audit.jsonl` | Time, run, actor, event, data, including HTTP calls |
| `policy_override.json` | Saved guardrails on top of `config/policy.json` |
| `docs/`, `fulfilment/` | Printable documents and email drafts |
| `scan_queue.json`, `webhook_events.jsonl`, `alert_events.jsonl` | Triggers and alert history |

## Proposal

`id` (`P-` plus 8 hex of the key), `key`, `type` (`transfer`, `requisition`, `duplicate_item`, `reconciliation_drift`, `eo_review`, `covered_by_in_transit`, `rebook`), `scope`, `item`, `qty`, `value`, `criticality`, `risk`, `from`, `to`, `approval`, `decisions`, `status`, `execution` (attempt, steps, reconcile). Built in [`analysis.py`](../agent/analysis.py).

Statuses: `proposed`, `auto_approvable`, `approved`, `dry_run_done`, `executed`, `rejected`, `compensated`, `failed`, `blocked`, `info`. A rescan keeps acted-on proposals and drops stale open ones. `GET /api/proposals/{id}` (and approve/reject/execute) attaches a derived `job` view (`agent/job.py`, computed from the proposal and non-HTTP rows returned by `Audit.rows_since_start()` in `agent/store.py`, not persisted; returns `null` and logs on error) alongside `chain` for transfers.

## Flow

Maximo (items, inventory, work orders, reservations, consumption) and SAP (unrestricted stock) form a snapshot; `analyze` returns proposals, cell status and flags.

## Configuration files

| File | Holds |
|---|---|
| [`mapping.json`](../config/mapping.json) | Storeroom to plant and storage location |
| [`policy.json`](../config/policy.json) | Approval and detection thresholds |
| [`material_map.json`](../config/material_map.json) | Item to SAP material (`real_map` in real mode) |
| [`interchange.json`](../config/interchange.json) | Manufacturer equivalences |
| [`alerts.json`](../config/alerts.json) | Alert rules |
| [`runbooks/`](../config/runbooks/cross_plant_sto.json), [`workflows/`](../config/workflows/eo_redeploy.json) | Procedures and graphs |

## Source data

[`data/generate.py`](../data/generate.py) (seed 20261202) writes the fictional Ostrander Specialty Chemicals set; [`customer_profile.json`](../data/customer_profile.json) holds plants, people and roles ([`profile.py`](../agent/profile.py)). Tests: [`test_seed.py`](../tests/test_seed.py), [`test_profile.py`](../tests/test_profile.py).
