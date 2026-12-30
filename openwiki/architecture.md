---
type: architecture
title: "Architecture"
description: "Processes, component boundaries, connectors and MCP."
---

# Architecture

[Wiki home](index.md)

```
web (Next.js) --/api/* rewrite--> console (http.server) --> Orchestrator --> Executor
CLI --------------------------------------------------------^      |            |
MCP (stdio) ------------------------------------------------^   analysis     clients.py / sap_real.py
                                                                   |            |
                                                              runtime/ files   SAP, Maximo
```

One code path serves stand-in and real systems; environment variables are the only switch. The core is stdlib plus `requests`.

## Components

| Component | Responsibility | Source |
|---|---|---|
| Orchestrator | Scan, decisions, execute, reset, guardrails, views | [`orchestrator.py`](../agent/orchestrator.py) |
| Analysis, harmonization | Pure detection, proposals, policy routing | [`analysis.py`](../agent/analysis.py), [`harmonize.py`](../agent/harmonize.py) |
| Executor | Postings, reconcile, compensation | [`executor.py`](../agent/executor.py) |
| Clients | SAP OData v2 and SOAP RFC, Maximo REST; every call audited | [`clients.py`](../agent/clients.py), [`sap_real.py`](../agent/sap_real.py) |
| Connectors | Uniform triggers, reads, writes, reversals; health; masking | [`base.py`](../connectors/base.py), [`registry.py`](../connectors/registry.py), [`masking.py`](../connectors/masking.py) |
| Console | HTTP routing and server-rendered pages | [`server.py`](../console/server.py), [`site_routes.py`](../console/site_routes.py) |
| Personas | Planner, approver, storeroom, steward, controller workspaces | [`agent/personas/`](../agent/personas/common.py) |
| Workflow builder | Graph files, validator, read-only simulator | [`agent/workflows/`](../agent/workflows/model.py), [`config/workflows/`](../config/workflows/cross_plant_sto.json) |
| Analytics | Metrics, runs, alerts from store and audit | [`agent/analytics/`](../agent/analytics/metrics.py) |
| Onboarding | Connection test, mapping, materials, policy, dry-run scan, save | [`agent/onboarding/`](../agent/onboarding/save.py) |
| Product UI | Renders API results only | [`web/lib/api/`](../web/lib/api/core.ts), [`web/app/`](../web/app/%28app%29/page.tsx) |

## Connectors

SAP OData ([`sap.py`](../connectors/sap.py)), Maximo ([`maximo.py`](../connectors/maximo.py)), supplier catalog, read only ([`supplier.py`](../connectors/supplier.py)), work-order webhook ([`webhook.py`](../connectors/webhook.py)), notification drafts with no send operation ([`notifications.py`](../connectors/notifications.py)), scan queue ([`scan_queue.py`](../connectors/scan_queue.py)). Triggers only append to the queue; a person drains it.

Tests: [`test_connectors_base.py`](../tests/test_connectors_base.py), [`test_connectors_adapters.py`](../tests/test_connectors_adapters.py), [`test_connectors_registry.py`](../tests/test_connectors_registry.py).

## Real SAP

`SAP_MODE=real` uses SOAP RFC only ([`sap_real.py`](../agent/sap_real.py)). The RFC endpoint is stateless, so each wrapper in [`abap/`](../abap/z_st_goodsmvt.abap) runs a BAPI and commit in one unit of work. The Maximo side is verified against the bundled service only.

## Other entry scripts

[`sto_agent.py`](../sto_agent.py), [`sap_loader.py`](../sap_loader.py), [`scripts/record_episodes.sh`](../scripts/record_episodes.sh), [`media/motion/`](../media/motion/render.mjs) (explainer title cards).
