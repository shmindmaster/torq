# Torq

**A work order needs two seals in two days. The storeroom it draws from has none; another plant has nine. Your planner finds out at the storeroom window, with a pump down.**

Torq reads SAP S/4HANA and IBM Maximo, proposes the transfer, merge or purchase that fixes the gap, and waits for a named person to approve it. Then it writes to SAP and Maximo, checks they match, and if one side fails it unwinds the other, so you never end up with stock that moved in one system and not the other.

```bash
./run_lab.sh    # bundled SAP and Maximo services plus the approval console at http://127.0.0.1:8765/
```

Needs Python 3.13+ and `pip install requests`. No accounts, keys or client data are needed.

**Live product:** [torq.mahumtech.com](https://torq.mahumtech.com) runs the same approval loop, hosted against the bundled SAP and Maximo services with the bundled starting data (reset every 30 minutes). No login.

![Torq console: one approved transfer with its SAP and Maximo steps, the reconcile and the audit entries](docs/assistant/trace-1920x1080.png)

The screenshot shows one executed transfer: the SAP steps (stock transport order, delivery, goods issue 641, goods receipt 101), the Maximo steps, the reconcile, and the audit entries with who approved.

Next: [Quick start](#quick-start). If Torq saves you one storeroom surprise, a star helps other SAP and Maximo teams find it.

## The Frankenstein part

The body parts do not match, and that is the point:

| Part | What it is | Why it should not fit |
|---|---|---|
| SAP S/4HANA | OData v2 with CSRF tokens, plus SOAP RFC calls to BAPIs (`BAPI_PO_CREATE1`, `BAPI_GOODSMVT_CREATE`, `WS_DELIVERY_UPDATE_2`) | Stateless SOAP means a BAPI and its COMMIT in two calls never commit, so Torq ships ABAP wrappers (`abap/`) that run each BAPI plus COMMIT in one LUW |
| IBM Maximo | JSON REST object structures (`mxapiinventory`, `mxapiinvuse`), `apikey` header, `x-method-override: PATCH` | Different item numbers, different units of truth (balances, reservations, work orders), no shared transaction with SAP |
| Python agent core | stdlib plus `requests` (`agent/`) | One code path for the bundled services and real systems; the only switch is environment variables |
| Approval console | stdlib HTTP server with a JSON API (`console/`) | Every write is a dry run until a named person approves |
| Product UI | Next.js 16 + shadcn/ui + React Flow (`web/`) | Proxies `/api/*` to the Python console and shows nothing it did not get from the API |
| MCP server | Model Context Protocol over stdio (`mcp_server/`) | Lets any MCP client read proposals and request a scan; writes stay behind the approval gate |
| ABAP | Six function modules (`abap/*.abap`) | 1990s-era RFC plumbing inside a 2026 agent loop |

One proposal flows through all of them: **scan** (Maximo + SAP) -> **detect** -> **propose** -> **govern** (`config/policy.json`) -> **human approve or
reject with a reason** -> **execute** (SAP leg, then Maximo leg) -> **reconcile** -> **audit**. On a mismatch or a failed leg the executor compensates in
reverse order (such as SAP 311 cancelled, STO receipt 102 and issue 642 reversed, the Maximo INVUSE cancelled). Each proposal detail page includes a
server-derived job view showing who owns each step (Torq agent, planner, storeroom, purchasing or technician), its state, recorded audit time and person, and whose
turn it is next.

## Quick start

Requirements: Python 3.13+ (tested on 3.13) with `requests` (`pip install requests`), running against the two bundled SAP and Maximo services. Node 24 only for the optional product UI.

```bash
# Linux / macOS
./run_lab.sh                 # resets the starting data and starts the bundled Maximo :8701 and SAP :8702 services, console :8765
# open http://127.0.0.1:8765/
./run_lab.sh --stop

# Windows (PowerShell)
python run_lab.py            # same launcher; run_lab.ps1 also works
```

Product UI (optional, recommended):

```bash
cd web
npm ci
npm run dev                  # http://localhost:3000, proxies /api/* to the console on :8765
```

Try this in order in the product UI (about 5 minutes):

1. **Proposals:** press *Rescan*. Torq lists its proposals across two plants (Pasadena Works 1710, Geismar Works 1720).
2. Open **SEAL-3300**: a critical seal is short at Geismar while Pasadena has surplus. It needs approval because the part is criticality A.
3. **Approve** it, switch on *Execute right after approval* and switch off *Dry run*. **Live execution** shows the SAP stock transport order
   (PO type UB), outbound delivery, goods issue 641 and goods receipt 101, then the Maximo cross-site transfer, then the reconcile.
4. **Audit:** every HTTP call, who approved, every step.
5. **Compensation:** on **Live execution**, turn on *Failure injection* (bundled Maximo only), run another approved transfer, and watch
   Torq reverse the SAP leg.
6. **Harmonize:** duplicate bearings (6205 family) are clustered with scored evidence and can be merged as SAP 309 plus Maximo balance adjustments.
7. **Reset:** `POST /api/reset` (or restart the launcher) returns everything to the starting scenario.

The classic console on http://127.0.0.1:8765/ has the same data without the Next.js app.

CLI: `python3 -I agent/cli.py scan | review | auto | audit`. Batch test of all episodes: `python3 -I agent/cli.py suite`.

## Architecture

```mermaid
flowchart LR
  subgraph core["agent/ (one code path)"]
    CLI["cli.py"] --> ORCH["Orchestrator"]
    UI["Console :8765<br/>console/server.py"] --> ORCH
    ORCH --> AN["analysis.py + harmonize.py<br/>scan, detect, propose, govern"]
    ORCH --> EX["executor.py<br/>SAP leg, Maximo leg, reconcile,<br/>compensation"]
    ORCH --> ST[("runtime/<br/>proposals, ledger, audit")]
    AN --> CL["clients.py / sap_real.py"]
    EX --> CL
  end
  WEB["web/ Next.js :3000"] -- "/api/* proxy" --> UI
  MCP["mcp_server/ (stdio)"] --> ORCH
  POL["config/policy.json<br/>mapping.json, runbooks/"] --> ORCH
  CL -- "REST + apikey" --> MX["Maximo<br/>bundled :8701 (default)"]
  CL -- "OData + CSRF, SOAP RFC" --> SAP["SAP<br/>bundled :8702 (default)"]
```

| Path | What |
|---|---|
| `agent/` | Orchestrator, analysis, harmonization, executor, guardrails, documents, assistant, personas, onboarding |
| `console/` | Approval console and JSON API (routes in `openwiki/api.md`, samples in `docs/API.md`) |
| `web/` | Next.js product UI |
| `*_sap/`, `*_maximo/` | Bundled SAP and Maximo servers with realistic validation, CSRF, sessions and error codes |
| `connectors/`, `mcp_server/` | Connector registry, notifications (drafted, never sent), MCP server |
| `config/` | Mapping, policy, runbooks, workflows (edit these, not code) |
| `data/` | Deterministic MRO data (`data/generate.py`, seed 20261202) for the company Ostrander Specialty Chemicals, with no client data |
| `abap/` | Same-LUW RFC wrappers for a real S/4HANA (optional) |
| `docs/` | API, integration call specs, process flows, episodes |
| `media/motion/` | Explainer motion pack: title cards, system map and flow animations, rendered with `media/motion/render.mjs` |
| `tests/` | Unit and end-to-end tests (stdlib `unittest`) |
| `deploy/` | Container image and its entrypoint |
| `.kiro/` | Kiro steering, specs and hooks |

## Safety

- **The bundled servers are the only default.** Real systems are used only when you export `SAP_BASE_URL`/`SAP_USER`/`SAP_PASSWORD` (`SAP_MODE=real`) or
  `MAXIMO_BASE_URL`/`MAXIMO_APIKEY`. There are no built-in real hosts or users. A non-loopback URL without credentials is refused.
- **Dry run by default.** The console never writes to a real system unless started with `--allow-real-execute`, and even then only after a named approval.
- **Sign-in link when it counts.** With `--allow-real-execute`, a real SAP or Maximo, or a `--host` other than loopback, every change needs a token made for that run: open the link the console prints. Pages from other websites can never change anything.
- **Policy gate:** value over $5,000 or criticality A needs a human; only small same-plant criticality-C transfers can auto-approve (`config/policy.json`).
- **Idempotency:** one key per proposal and attempt, written into the SAP reference document and the Maximo INVUSE, so a retry never double-posts.
- **Pre-check and reconcile:** live balances are re-read before any write and compared after; a mismatch triggers compensation.
- **Network guard:** connection tests refuse metadata, link-local and private addresses (`agent/onboarding/netguard.py`). `TORQ_HOSTED_DEMO=1`
  (used by the container image) limits them to loopback and turns off saving the onboarding wizard.
- **No secrets in code or logs:** credentials come from the environment only and are masked in every trace.

## Tests

```bash
python3 -I tests/test_e2e.py                      # end-to-end: spins its own bundled servers on free ports
python3 -I -m unittest discover -s tests -p "test_*.py"
```

## Container image

`deploy/Dockerfile` builds one image with the console, both bundled servers and the product UI. `deploy/entrypoint.sh` starts them with real execution off
and resets the bundled data every 30 minutes. See `deploy/README.md`.

## How Kiro was used

Torq is Kiro-built where it counts. `.kiro/steering/` (product, tech, structure) keeps every generated design inside the repo's real rules: stdlib plus `requests`, offline stdlib-`unittest` tests, bundled servers as the only default. The **reconciliation drift view** was specced and built entirely in Kiro CLI: requirements refined into acceptance criteria, `design.md` (read-only `GET /api/drift`, pure builder in `agent/drift.py`, one web page) and `tasks.md` generated by Kiro, then implemented task by task with the suites gating every change: 8 correctness properties x 200 seeded cases per run in `tests/test_drift.py`, plus 26 more drift tests, typecheck and lint clean. Kiro's own format check also caught and restructured both spec drafts. Full field-by-field write-up: `docs/devpost-submission.md`.

## Optional: a real S/4HANA or Maximo

The same code path talks to a real S/4HANA over SOAP RFC (`agent/sap_real.py`, with the ABAP wrappers in `abap/` installed by
`agent/sap_wrappers.py`) and to a real Maximo over REST. You supply every URL and credential through environment variables; nothing is preset.
The Maximo side has been verified against the bundled Maximo service only. See `docs/SCENARIOS_LIVE.md` and `docs/integration/`.

## Credits and trademarks

Built for Kiroween 2026, Frankenstein category. Apache-2.0 (see `LICENSE`).


SAP, S/4HANA, IBM and Maximo are trademarks of their respective owners. Torq is not affiliated with or endorsed by SAP or IBM. All company names,
people, plants and parts in the data do not identify any client.

---

**More tools for agents that act on real systems** (all Apache-2.0):
[faultplane](https://github.com/shmindmaster/faultplane) replays retries and timeouts in CI ·
[Heatlot](https://github.com/shmindmaster/heatlot) checks supplier certs with cited verdicts ·
[Torq](https://github.com/shmindmaster/torq) keeps SAP and Maximo in step with human approval ·
[replyonce](https://github.com/shmindmaster/faultplane/tree/main/packages/replyonce) ·
[subtext-scan](https://github.com/shmindmaster/faultplane/tree/main/packages/subtext-scan) ·
[prompt-safeguards](https://github.com/shmindmaster/faultplane/tree/main/packages/safeguards)
