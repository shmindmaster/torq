---
type: reference
title: "API routes"
description: "Console HTTP routes and MCP tools."
---

# API routes

[Wiki home](index.md)

Served by [`console/server.py`](../console/server.py). JSON bodies; errors `{"error": ...}`. CORS allows only `localhost` and `127.0.0.1` origins. `POST` routes need the run's token only when the console is exposed or can touch a real system ([access](access.md)). Request and response samples: [docs/API.md](../docs/API.md).

## Proposals and audit

| Route | Purpose |
|---|---|
| `GET /api/overview`, `/api/proposals`, `/api/proposals/{id}`, `/api/proposals/{id}/trace` | Heat map, inbox, detail (includes derived `job` view from [`job.py`](../agent/job.py), or `null` if building the view fails so responses are never broken), run trace |
| `POST /api/scan` | Re-read both systems and re-propose |
| `POST /api/proposals/{id}/approve`, `/reject`, `/execute` | Decisions; `dry_run` defaults true |
| `GET /api/audit`, `/api/connections`, `/api/policy`, `/api/kpis`, `/api/profile` | Audit, health, effective policy |
| `GET /api/docs/{id}/{file}`, `/api/fulfilment/{id}/{file}` | Delivery note, label, drafts |
| `GET /api/value`, `/api/harmonize`, `/api/drift`; `POST /api/materials/check` | Value record, clusters, drift, create gate |

## Guardrails, runbooks, demo

[`product_views.py`](../console/product_views.py): `GET /api/runbooks[/{id}]`, `/api/exceptions`, `/api/guardrails`; `POST /api/guardrails/preview`, `/api/guardrails`, `/api/episodes/{id}/reset`. In `server.py`: `GET /api/episodes`, `GET`/`POST /api/demo/fault`, `POST /api/demo/week`, `/api/reset`, `/api/suite/run`, `/api/suite/precheck`.

## Feature route groups

| Prefix | Source | Tests |
|---|---|---|
| `/api/personas/*` (queues, decide, confirm pick, merge, material request) | [`personas/__init__.py`](../console/personas/__init__.py) | [`test_personas.py`](../tests/test_personas.py) |
| `/api/assistant/*` (status, suggestions, tools, ask, drafts submit and discard) | [`assistant_view.py`](../console/assistant_view.py) | [`test_assistant_console.py`](../tests/test_assistant_console.py) |
| `/api/live`, `/api/live/{id}`, `/run`, `/inject` (inject is stand-in only) | [`live/routes.py`](../console/live/routes.py) | [`test_live.py`](../tests/test_live.py) |
| `/api/onboarding/state`, `test-sap`, `test-maximo`, `mapping/suggest`, `materials/match`, `policy/validate`, `first-scan`, `save` | [`onboarding/routes.py`](../console/onboarding/routes.py) | [`test_onboarding_api_routes.py`](../tests/test_onboarding_api_routes.py) |
| `/api/eam/workorder`, `inventory`, `invuse`, `asset`, `links` | [`eam/routes.py`](../console/eam/routes.py) | [`test_eam.py`](../tests/test_eam.py) |
| `/api/workflows`, `meta`, `{id}`, `validate`, `simulate`, `replay`, `save` | [`workflows/routes.py`](../agent/workflows/routes.py) | [`test_workflows.py`](../tests/test_workflows.py) |
| `/api/analyze/metrics`, `charts`, `breakdown`, `runs`, `alerts/*` | [`analytics/views.py`](../agent/analytics/views.py) | [`test_analytics_views.py`](../tests/test_analytics_views.py) |
| `/api/interfaces`, `datamap`, `approaches`, `gotchas` | [`integration_views.py`](../console/integration_views.py) | [`test_integration_views.py`](../tests/test_integration_views.py) |
| `/api/connectors/*` (alias `/api/connections/*`): health, read-only test, webhook simulate, scan queue drain, notification drafts | [`console_page.py`](../connectors/console_page.py) | [`test_connectors_console.py`](../tests/test_connectors_console.py) |
| `POST /api/webhooks/maximo/workorder-approved` (HMAC-SHA256) | [`webhook.py`](../connectors/webhook.py) | [`test_connectors_webhook.py`](../tests/test_connectors_webhook.py) |

## MCP tools

[`mcp_server/tools.py`](../mcp_server/tools.py): `list_proposals`, `get_proposal`, `material_lookup`, `execution_trace`, `value_summary`, `connection_health`, and `request_scan` (queues only, needs `confirm=true`, removed by `MRO_MCP_READ_ONLY=1`). No tool approves, executes or posts. Protocol 2025-06-18 over stdio.
