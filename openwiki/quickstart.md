---
type: overview
title: "torq repository map"
description: "What Torq does, its applications and how to run it."
tags: [architecture, operations]
---

# torq repository map

[Wiki home](index.md)

Torq reads SAP S/4HANA and IBM Maximo, finds spare-part shortages, duplicates, idle stock and balance drift, proposes the fix, waits for a named person, posts to both systems, reconciles them and reverses the posted legs when one fails. By default both systems are bundled stand-in servers loaded with a fictional company.

## Applications

| Application | Source | Tests |
|---|---|---|
| Agent core and CLI | [`agent/`](../agent/orchestrator.py), [`cli.py`](../agent/cli.py) | [`tests/test_e2e.py`](../tests/test_e2e.py) |
| Console and JSON API, port 8765 | [`console/server.py`](../console/server.py) | [`tests/test_api_routes.py`](../tests/test_api_routes.py), [`tests/test_console_pages.py`](../tests/test_console_pages.py) |
| Product UI (Next.js), port 3000 | [`web/`](../web/next.config.ts) | [`web/e2e/screens.spec.ts`](../web/e2e/screens.spec.ts) |
| Bundled Maximo :8701 and SAP :8702 | [`maximo_connector/server.py`](../maximo_connector/server.py), [`sap_connector/server.py`](../sap_connector/server.py) | [`tests/test_e2e.py`](../tests/test_e2e.py) |
| Supplier catalog stand-in :8703 | [`connectors/mocks/supplier_catalog.py`](../connectors/mocks/supplier_catalog.py) | [`tests/test_connectors_supplier.py`](../tests/test_connectors_supplier.py) |
| MCP server (stdio) | [`mcp_server/`](../mcp_server/server.py) | [`tests/test_mcp_server.py`](../tests/test_mcp_server.py) |
| ABAP wrappers for a real S/4HANA | [`abap/`](../abap/z_st_po_create.abap), [`sap_wrappers.py`](../agent/sap_wrappers.py) | [`tests/test_real_sap.py`](../tests/test_real_sap.py) |

## Run locally

Python 3.13+ with `requests`; Node 24 for the product UI.

```sh
./run_lab.sh              # or: python run_lab.py
cd web && npm ci && npm run dev
./run_lab.sh --stop
```

Launcher: [`run_lab.py`](../run_lab.py). CLI: `python3 -I agent/cli.py scan | review | auto | audit | suite`.

## Further reading

[README](../README.md) · [Engineering instructions](../AGENTS.md) · [API samples](../docs/API.md) · [Process flows](../docs/02_Business_Process_Flows.md) · [Configuration guide](../docs/05_Configuration_Guide.md) · [Episodes](../docs/SCENARIOS_LIVE.md) · [SAP and Maximo call specs](../docs/integration/README.md)
