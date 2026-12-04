---
inclusion: always
---
# Product: Torq

Torq is an approval-gated agent for MRO (maintenance, repair and operations) parts that works across two systems of record at once:
SAP S/4HANA (stock, procurement, valuation) and IBM Maximo (storerooms, reservations, work orders).

Loop: scan both systems -> detect imbalances (available = current - reserved, compared with safety stock, reorder point, work-order demand and lead time)
-> propose (transfer, stock transport order, duplicate merge, drift reconcile, requisition) -> govern with `config/policy.json` -> a named person approves
or rejects with a reason -> execute SAP leg then Maximo leg -> reconcile both -> audit everything. Any failed leg is compensated in reverse order.

Users (fictional customer Ostrander Specialty Chemicals, `data/customer_profile.json`): maintenance planner, storeroom lead, reliability engineer,
maintenance manager (approver), plant controller, master-data steward, buyer. Persona workspaces live in `agent/personas/`.

Product rules that must never break:
- Mocks are the default. Real systems only through environment variables; no real hosts, users or credentials in code, docs or tests.
- Dry run is the default. A real write needs `--allow-real-execute` and a named approval.
- Every write carries the proposal's idempotency key; a retry must never double-post.
- Every HTTP call and decision is written to the audit log; credentials are masked.
- The UI shows only what the console API returned. Notifications are drafted, never sent.
- All company, people, plant and part names in data are fictional.
