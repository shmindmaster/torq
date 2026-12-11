---
inclusion: always
---
# Structure

| Path | Role |
|---|---|
| `agent/orchestrator.py` | Entry point for scan, approve, reject, execute, reset; owns the lock, store and audit |
| `agent/analysis.py` | Scan, detect, propose, govern (pure functions over a snapshot of both systems) |
| `agent/executor.py` | SAP leg, Maximo leg, reconcile, compensation; one method per proposal kind |
| `agent/clients.py`, `agent/sap_real.py` | HTTP clients (mock and real use the same interface) |
| `agent/store.py` | Audit log (`runtime/audit.jsonl`), idempotency ledger, proposal store |
| `agent/harmonize.py` | Duplicate-part clustering and the create gate |
| `agent/trace.py`, `agent/value.py`, `agent/exceptions.py` | Read models built from the audit and proposals |
| `agent/onboarding/` | Site onboarding wizard; `netguard.py` decides which URLs a connection test may reach |
| `agent/assistant/`, `agent/personas/` | Operator assistant and per-role JSON workspaces |
| `console/server.py` | JSON API and the classic console UI on :8765 |
| `web/` | Next.js product UI (`web/app/(app)/<page>/page.tsx`, components in `web/components/<area>/`, API clients in `web/lib/api/`) |
| `sap_connector/`, `maximo_connector/` | Mock systems; `--reset` regenerates their state from `data/` |
| `config/` | mapping, policy, material map, runbooks, workflows |
| `data/` | Synthetic data and its generator (`data/generate.py`) |
| `tests/` | `test_<area>.py`; shared fixtures in `tests/connector_lab.py` |
| `docs/` | `API.md`, `integration/` call specs, `SCENARIOS_LIVE.md` (episodes E1-E11) |

New read-only views follow the pattern: a pure builder in `agent/<area>.py`, a GET route in `console/server.py` documented in `docs/API.md`,
a typed client in `web/lib/api/<area>.ts`, a page in `web/app/(app)/<area>/page.tsx`, and tests in `tests/test_<area>.py`.
