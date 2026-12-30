---
type: guide
title: "Operations"
description: "Start, stop, reset, logs, alerts and troubleshooting."
---

# Operations

[Wiki home](index.md)

| Task | How |
|---|---|
| Start, stop, keep state | [`run_lab.py`](../run_lab.py), `--stop`, `--no-reset`; [`run_lab.ps1`](../run_lab.ps1) |
| Logs | `runtime/*.out.log`, `*.err.log`; console request logging is off |
| Audit | `runtime/audit.jsonl`, `GET /api/audit` |
| Health | `GET /api/connections`, `GET /api/connectors/health` |
| Reset stand-in data | `POST /api/reset` or an episode reset |
| Drain queued scans | `python -I -m connectors.scan_queue drain` |
| Alerts | [`alerts.py`](../agent/analytics/alerts.py), rules in [`alerts.json`](../config/alerts.json); drafts only ([`test_analytics.py`](../tests/test_analytics.py)) |

## Troubleshooting

| Symptom | Cause |
|---|---|
| "Not approved" | Last decision is not approve |
| "Refused: request key ... was already" | Proposal already posted or in flight; check the ledger. A process killed mid-run leaves `started` |
| "only dry runs are allowed" | Real system without `--allow-real-execute` |
| "Source stock changed since the proposal" | Rescan |
| Webhook 503 | `MAXIMO_WEBHOOK_SECRET` unset or Maximo unreachable |
| Run marked `compensated` or `failed` | Read the trace; check `manual_cleanup` |
