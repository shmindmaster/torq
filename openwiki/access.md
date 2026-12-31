---
type: reference
title: "Access control and safety"
description: "What protects writes and what does not."
---

# Access control and safety

[Wiki home](index.md)

## Sign-in

The console has no user accounts. `approver` in a POST body is self-asserted and defaults to `console-user`; names in `customer_profile.json` add a role to the record. It binds `127.0.0.1` by default. With `--allow-real-execute`, a real SAP or Maximo, or a non-loopback `--host`, every `POST` needs a token made for that run (sign-in link or `X-Console-Token`); the signed webhook is excepted. Without those, anyone who can reach the console, or the product UI proxy in front of it, can call every route. A `POST` from another website's origin is refused (the hosted demo excepted). `GET` routes need no token. Tests: [`test_console_auth.py`](../tests/test_console_auth.py).

## Write gates

| Gate | Source |
|---|---|
| Approval required before execution | [`orchestrator.py`](../agent/orchestrator.py) |
| `policy:` actors may approve only auto-approvable proposals | `orchestrator.py` |
| Dry run by default; live posting to a real system needs `--allow-real-execute` (console) | [`server.py`](../console/server.py) |
| Live page also needs `confirm_real` | [`live/service.py`](../console/live/service.py) |
| A non-loopback system without environment credentials gets none | [`config.py`](../agent/config.py) |
| Idempotency key and ledger | [`executor.py`](../agent/executor.py) |
| Fault injection, reset and batch run only against stand-ins | `orchestrator.py`, [`suite.py`](../agent/suite.py) |

The CLI constructs the orchestrator with real execution allowed; it relies on the credentials and dry-run default.

## Inputs and secrets

- Webhook: HMAC-SHA256, constant-time compare, refuses everything without a secret; event ID makes replay a no-op.
- Connection tests refuse metadata, link-local and private addresses ([`netguard.py`](../agent/onboarding/netguard.py)).
- Credentials come from the environment and are masked in traces and MCP output.
- MCP has no decision tool.

Tests: [`test_onboarding_security.py`](../tests/test_onboarding_security.py), [`test_connectors_webhook.py`](../tests/test_connectors_webhook.py), [`test_mcp_server.py`](../tests/test_mcp_server.py), [`test_hygiene.py`](../tests/test_hygiene.py).

## Hosted demo

`TORQ_HOSTED_DEMO=1` limits connection tests to loopback and blocks onboarding save. It also refuses every shared-configuration write with a 400 that says why: `POST /api/workflows/save`, `POST /api/analyze/alerts/rules`, `.../rules/{id}/delete` and `POST /api/guardrails`. The refusal sits in the store functions (`refuse_demo_write` in [`netguard.py`](../agent/onboarding/netguard.py)). Preview, validate, simulate, replay and alert evaluation still work, as do proposal decisions on the stand-ins, which `/api/reset` restores. Tests: [`test_hosted_demo_writes.py`](../tests/test_hosted_demo_writes.py).
