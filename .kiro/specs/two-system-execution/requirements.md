# Requirements: two-system execution with compensation

> Documented after the fact from the existing implementation (`agent/executor.py`, `agent/store.py`, `agent/orchestrator.py`).
> This spec describes code that already exists; it was not generated before the code.

## Introduction
An approved proposal must change stock in SAP and Maximo so that both systems agree afterwards, or leave both as they were.

## Requirement 1: refuse unsafe executions
**User story:** As a maintenance manager, I want a proposal executed at most once, so that a retry never double-posts.
1. WHEN a proposal is not actionable THEN the system SHALL refuse execution with an error and send nothing.
2. WHEN a live (not dry-run) execution starts AND the idempotency ledger already marks the proposal key `started` or `done` THEN the system SHALL refuse and send nothing.
3. WHEN a live execution starts THEN the system SHALL record `started` in the ledger and use `<key><attempt>` as the reference in both systems.

## Requirement 2: pre-check live balances
1. WHEN a transfer executes THEN the system SHALL re-read live balances in both systems before any write.
2. IF Maximo available or SAP unrestricted stock at the source is below the quantity THEN the system SHALL stop with a PRECHECK failure and post nothing.

## Requirement 3: SAP leg, then Maximo leg, then reconcile
1. WHEN a same-plant transfer executes THEN the system SHALL post SAP movement 311 and then a Maximo INVUSE transfer completed with status COMPLETE.
2. WHEN a cross-plant transfer executes in two-step mode THEN the system SHALL create an SAP stock transport order (PO type UB), an outbound delivery, goods issue 641 and goods receipt 101, then a cross-site Maximo INVUSE.
3. WHEN all legs succeed THEN the system SHALL re-read both systems and check that the source decreased and the destination increased by exactly the quantity in SAP and in Maximo; IF any check fails THEN the reconcile SHALL fail.

## Requirement 4: compensate on failure
1. IF any leg or the reconcile fails THEN the system SHALL run the compensations of the legs that succeeded, in reverse order.
2. WHEN every compensation succeeds THEN the system SHALL mark the proposal `compensated`; otherwise `failed` with manual cleanup flagged in the ledger and a `compensation_failed` audit entry.

## Requirement 5: dry run and audit
1. WHEN an execution is a dry run THEN the system SHALL validate (SAP TESTRUN where available) and post nothing.
2. WHEN anything executes THEN the system SHALL write `execution_started`, one `step` per leg and `execution_finished` to the audit log, with credentials masked.
