# Design: two-system execution with compensation

> Documented after the fact from the existing implementation.

- `Executor.execute(p, actor, dry_run=True)` checks actionability and the ledger, logs `execution_started`, picks the runbook (`agent/runbooks.py`)
  and dispatches by proposal type: `_transfer` (311 or STO), `_requisition`, `_rebook`, `_merge` (309), `_drift` (561/562).
- Each successful leg appends `(system, code, text, undo_fn)` to `comps`. On any exception, `_compensate` walks `comps` in reverse and records each
  undo as a `compensated` or `failed` step.
- `_step` records each leg on `p["execution"]["steps"]` (system, code, status, document, before/after) and in the audit log.
- `ledger` (`agent/store.py`) is append-only JSONL: `started`, `done`, `compensated`, `failed`, keyed by the proposal key.
- Successful live transfers then build the fulfilment pack (documents, drafted notifications); a failure there is audited and never undoes a posting.
- The demo fault (`Orchestrator.arm_fault`, mock Maximo only) makes the next Maximo write fail so the compensation path can be shown.

```mermaid
sequenceDiagram
  participant C as Console
  participant E as Executor
  participant S as SAP
  participant M as Maximo
  C->>E: execute(p, actor, dry_run=false)
  E->>S: PRECHECK read
  E->>M: PRECHECK read
  E->>S: post 311 / STO chain (ref = key+attempt)
  E->>M: INVUSE transfer + COMPLETE
  alt Maximo fails
    E->>S: compensate (312 cancel / 102 + 642)
  end
  E->>S: reconcile read
  E->>M: reconcile read
```
