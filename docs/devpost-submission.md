# Devpost fields — paste into the existing draft

Draft: https://devpost.com/submit-to/31667-kiroween-2026/manage/submissions/1322894/edit

This is **one** Kiroween 2026 entry. It **replaces** the earlier project on this draft, Signal & Consent Lab (Skeleton Crew, named in the Nov 6 credit request). Change the category and the story to Torq / Frankenstein. Do not open a second submission.

Everything marked `SAROSH:` must be written or confirmed in your own words before you submit. Do not submit text that is not true. The repo must be public (your yes) and the Apache-2.0 license must show in the About section before judges see it.

---

## Project name
Torq

## Elevator pitch / tagline
One agent loop stitched across SAP S/4HANA and IBM Maximo: it finds the part, asks a human, moves the stock in both systems, and unwinds itself if either one fails.

## Category
Frankenstein

## Try it out

- **Live product:** https://torq.mahumtech.com (no login; bundled SAP and Maximo services with example data; resets every 30 minutes)
- **Repo:** https://github.com/shmindmaster/torq (public)
- **Video:** https://www.youtube.com/watch?v=x_E-9n8haB8 (public, 2:30)

### Testing instructions for judges
1. Open https://torq.mahumtech.com. No login is needed.
2. Go to **Proposals**, open **SEAL-3300**, approve it with *Execute right after approval* on and *Dry run* off.
3. Watch **Live execution**, then open **Audit**.
4. On **Live execution**, turn on *Failure injection* (DEMO FAULT), run another approved transfer and watch the compensation.
5. The hosted instance resets every 30 minutes. To run locally: `./run_lab.sh` (or `python run_lab.py`), then `cd web && npm ci && npm run dev`.

---

## About the project

Paste the block below into the story field. Devpost's usual headings are already in it. The "How we used Kiro" section is required by the hackathon; keep it in this story (or in a dedicated Kiro field if the form has one).

```markdown
## Inspiration
SAROSH: one or two sentences in your own words on why MRO parts across SAP and Maximo (your experience only; do not name employers or clients).

Spare parts sit in two systems that disagree. Maximo knows the work orders and reservations; SAP knows the stock and the money. A planner who sees a critical seal short at one plant and surplus at another still has to do about ten manual steps across both systems to move it. Torq does that loop end to end, with a human approval in the middle.

## What it does
- **Scans both systems** (Maximo balances, reservations, work orders, shipments; SAP stock) and detects real shortages: available = on hand minus reserved, compared with safety stock, reorder points and work-order demand inside the supplier lead time.
- **Proposes** the cheapest fix: a same-plant transfer (SAP 311), a cross-plant stock transport order (PO type UB, delivery, goods issue 641, goods receipt 101), a duplicate-part merge (SAP 309), a drift reconcile (561/562), or a purchase requisition when no plant has surplus.
- **Governs** with a policy file: value over $5,000 or criticality A needs a named approver; small same-plant moves can auto-approve.
- **Executes in both systems** with an idempotency key, re-reads balances before writing, reconciles after, and **compensates in reverse order** if any leg fails.
- **Proves it:** every HTTP call, decision and step is in an audit log; a run trace shows each call with latency and masked payloads; a value page counts only executed and reconciled outcomes.
- Also: duplicate-part harmonization with scored evidence and a create gate, printable delivery notes and labels, drafted (never sent) notifications, persona workspaces, a workflow simulator, an operator assistant and an MCP server.

## How we built it
- Python 3.13, standard library plus `requests`, for the agent core, the approval console, and two mock servers that imitate SAP (OData v2 with CSRF, SOAP RFC BAPIs) and Maximo (REST object structures, `apikey`, `x-method-override`).
- Six ABAP function modules for an optional real S/4HANA, because a BAPI and its COMMIT in two separate SOAP calls never commit.
- Next.js 16, shadcn/ui and React Flow for the product UI, which renders only what the console API returns.
- 973 offline tests, stdlib `unittest` (5 skipped by environment), including 26 end-to-end tests that start their own mocks and 26 drift-view tests whose 8 correctness properties run 200 seeded cases each.
- Hosted as one small AWS container behind CloudFront, with real execution off and a reset every 30 minutes.
- Built in part with **Kiro** (Kiro Pro+ on the Builder ID). See "How we used Kiro" below.

## How we used Kiro
SAROSH: replace this whole section with what you actually did in Kiro. You have Kiro Pro+ on your Builder ID. Template:

- **Steering** (`.kiro/steering/`): SAROSH: did Kiro use product/tech/structure while you worked? What did you refine?
- **Spec-driven development** (`.kiro/specs/reconciliation-drift-view/`): SAROSH: you generated the design and tasks from the requirements in Kiro, then implemented the tasks with Kiro. Describe one decision Kiro's design made and one task you had to correct.
- **Hooks** (`.kiro/hooks/run-e2e-on-agent-save.json`): SAROSH: did it run on save? Did it catch a regression? Paste one real example.
- **What changed in how you work:** SAROSH: one or two honest sentences.
- **The table below is what each Kiro feature actually did for this project** (what last year's winners showed on screen):

  | Kiro feature | Where it lives | What it did for Torq |
  |---|---|---|
  | Steering | `.kiro/steering/product.md, tech.md, structure.md` | Made every generated design obey the repo's real rules — stdlib plus `requests`, offline tests, mocks as default |
  | Spec: requirements | `.kiro/specs/reconciliation-drift-view/requirements.md` | Turned two paragraphs of intent into testable EARS acceptance criteria |
  | Spec: design | `.kiro/specs/reconciliation-drift-view/design.md` | Chose the read-only architecture (pure builder, one GET route, no new dependencies) and wrote 8 correctness properties |
  | Spec: tasks | `.kiro/specs/reconciliation-drift-view/tasks.md` | Broke the feature into small ordered tasks ending in the two full test suites |
  | Agent hooks | `.kiro/hooks/run-e2e-on-agent-save.json` | Ran the end-to-end suite on every save under `agent/`, so a regression could not hide until the end |
  | Property-based testing | `tests/test_drift.py` (seeded `random`, stdlib `unittest`) | 8 properties x 200 generated cases per run swept the input space example tests cannot |
  | Kiro CLI v3 (headless) | terminal, this repo | Generated the spec docs and implemented `tasks.md` unattended: builder, route, typed client, page, tests |

- **Where Kiro struggled, and what we did about it:** the first design draft proposed the Hypothesis library, which the steering forbade; Kiro caught the conflict and rewrote the properties with seeded `random` instead. The first requirements draft also failed the spec-format check and was restructured before design generation. SAROSH: add one more real example from the session if one jumps out.
- **Eligibility:** Torq started Dec 1-2, 2026 — inside the submission period (Oct 30 - Dec 4). The drift view is the feature built end to end in Kiro; everything before it is disclosed below.
- **Disclosure:** Torq was started on Dec 1-2, 2026, inside the submission period. Most of the code before the drift view was written with other AI coding assistants; `.kiro/specs/two-system-execution/` documents an existing feature after the fact. This entry replaces an earlier idea, Signal & Consent Lab (Skeleton Crew), whose start was pre-window. SAROSH: confirm this wording, and list any other pre-existing code or work you incorporated.

## Challenges we ran into
- Two systems with no shared transaction: a Maximo failure after an SAP posting must be undone in SAP, in the right order, and audited.
- Stateless SOAP RFC: BAPI plus COMMIT across two HTTP calls does not commit, so the commit has to live inside one wrapper function module.
- Idempotency across retries: the same proposal must never post twice, so the key and attempt number travel into the SAP reference document and the Maximo INVUSE description.
- Making the mocks strict enough (CSRF, negative stock rules, session isolation, SAP-style messages) that passing against them means something.

## Accomplishments that we're proud of
- One code path for mocks and real systems; the only switch is environment variables.
- Compensation you can watch: arm a demo fault on the mock Maximo, approve, and see the SAP leg reversed.
- 973 tests that run offline in minutes, including property-swept correctness for the drift view.

## What we learned
SAROSH: your own words.

## What's next for Torq
- The reconciliation drift view (being built in Kiro).
- Verifying the Maximo side against a real Maximo (it is proven against the mock only today).
- Batches, serials and special stock, which the mocks do not model yet.
```

---

## Built with

Suggested tags (add or drop to match the form):

`Python` `Next.js` `TypeScript` `React` `Kiro` `AWS` `CloudFront` `Docker` `ABAP` `SAP` `IBM Maximo` `MCP` `shadcn/ui`

---

## Video shot list (not a Devpost field; for recording)

Rules: footage of the Torq UI against the bundled mocks only. No SAP Fiori, SAP GUI or Maximo screens, no SAP or IBM logos, no copyrighted music (use no music, or a track you have a licence for). Record at 1920x1080 from the hosted demo or a local run. Under 3 minutes, public on YouTube.

| Time | Shot | Voice-over idea |
|---|---|---|
| 0:00-0:15 | Title card (`media/motion/title-card.html`) | "Torq stitches SAP and Maximo into one agent loop." |
| 0:15-0:35 | System map (`media/motion/system-map.html`) | The body parts: SAP OData and SOAP RFC, Maximo REST, Python agent, Next.js UI, MCP. |
| 0:35-1:00 | Overview, Proposals, *Rescan* | It reads both systems and finds the shortages a balance-only view misses (BLT-B68 reservation trap). |
| 1:00-1:40 | SEAL-3300: evidence, approval gate, approve, Live execution | PO UB, delivery, 641, 101, then the Maximo transfer, then reconcile. |
| 1:40-2:05 | *Failure injection* on Live execution, run, compensation | Maximo fails, Torq reverses SAP. |
| 2:05-2:25 | Audit and the run trace | Every call, every decision, masked. |
| 2:25-2:50 | Kiro: `.kiro/` in the editor, the drift-view spec, the hook running tests, the new drift page | SAROSH: show your real Kiro session. |
| 2:50-3:00 | End card (`media/motion/end-card.html`) | Repo and demo URL. |

