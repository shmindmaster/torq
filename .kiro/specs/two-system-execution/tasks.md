# Tasks: two-system execution with compensation

> Documented after the fact. All tasks below already exist in the code; they are listed so Kiro has the full picture.

- [x] 1. Idempotency ledger and refusal of repeated live executions (`agent/store.py`, `Executor.execute`)
- [x] 2. Pre-check of live balances before any write (`Executor._transfer`)
- [x] 3. SAP 311 leg and Maximo INVUSE leg for same-plant transfers
- [x] 4. Two-step STO chain (PO UB, delivery, 641, 101) and cross-site INVUSE
- [x] 5. Reconcile: source down and destination up by exactly the quantity in both systems
- [x] 6. Reverse-order compensation and `compensation_failed` audit entries (`Executor._compensate`)
- [x] 7. Demo fault on the mock Maximo to exercise compensation (`Orchestrator.arm_fault`)
- [x] 8. End-to-end coverage in `tests/test_e2e.py`
