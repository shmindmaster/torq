---
type: reference
title: "Configuration"
description: "Environment variable names."
---

# Configuration

[Wiki home](index.md)

Names only. No `.env` loading. Config files are listed in [data model](data-model.md); tuning guide: [docs/05_Configuration_Guide.md](../docs/05_Configuration_Guide.md).

| Area | Names | Read by |
|---|---|---|
| SAP | `SAP_MODE`, `SAP_BASE_URL`, `SAP_USER`, `SAP_PASSWORD`, `SAP_CLIENT`, `SAP_TLS_VERIFY`, `SAP_POSTING_DATE`, `SAP_PO_WRAPPER_FM` | [`config.py`](../agent/config.py) |
| Maximo | `MAXIMO_BASE_URL`, `MAXIMO_APIKEY`, `MAXIMO_WEBHOOK_SECRET` | `config.py`, [`registry.py`](../connectors/registry.py) |
| Runtime | `LAB_RUNTIME`, `LAB_TODAY` | `config.py` |
| Connectors | `SUPPLIER_CATALOG_URL`, `SUPPLIER_CATALOG_APIKEY`, `NOTIFY_GRAPH_URL`, `GRAPH_DRAFTS_TOKEN` | `registry.py` |
| Assistant | `ASSISTANT_LLM`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION` | [`llm.py`](../agent/assistant/llm.py) |
| Features | `HARMONIZE_LLM`, `MRO_MCP_READ_ONLY`, `MRO_ALERTS_CONFIG`, `TORQ_HOSTED_DEMO`, `ONBOARDING_ALLOW_PRIVATE` | feature modules |
| Product UI | `MRO_API_URL` (rewrite target) | [`next.config.ts`](../web/next.config.ts) |
| Container | `RESET_MINUTES` | [`entrypoint.sh`](../deploy/entrypoint.sh) |
