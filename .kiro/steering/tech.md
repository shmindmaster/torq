---
inclusion: always
---
# Tech stack

- Python 3.13, standard library plus `requests`. No web framework: `http.server.ThreadingHTTPServer` for the console and both mocks.
- Tests: stdlib `unittest`. `python3 -I tests/test_e2e.py` (spins its own mocks on free ports) and
  `python3 -I -m unittest discover -s tests -p "test_*.py"`. Tests must pass offline.
- Mock SAP (`sap_connector/server.py`, :8702): OData v2 with CSRF fetch, `/sap/bc/soap/rfc` BAPIs, session isolation option, SAP-style messages.
- Mock Maximo (`maximo_connector/server.py`, :8701): `/maximo/api/os/...` object structures, `apikey` header, `x-method-override: PATCH`, `/_admin/*` helpers.
- Real SAP path: `agent/sap_real.py` over SOAP RFC, with same-LUW ABAP wrappers in `abap/` (installed by `agent/sap_wrappers.py`).
- Product UI: Next.js 16, React, shadcn/ui, TanStack Query/Table, React Flow, in `web/`. It proxies `/api/*` to the console (`MRO_API_URL`).
  Read `web/AGENTS.md` before changing the web app (this Next.js version has breaking changes).
- MCP server: `mcp_server/` (stdio, JSON-RPC 2.0); read tools plus one gated write.
- Every console route must be listed in `docs/API.md` (enforced by `tests/test_api_routes.py`).
- Run locally: `./run_lab.sh` or `python run_lab.py` (Windows: `run_lab.ps1`). Hosted demo: `deploy/` with `TORQ_HOSTED_DEMO=1`.

Conventions: small pure functions over a snapshot in `agent/analysis.py`; side effects only in `agent/executor.py` and the clients;
configuration in `config/*.json`, not in code; ASCII in code and docs; no new dependencies without a reason.
