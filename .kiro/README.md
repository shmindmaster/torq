# .kiro

Kiro project files for Torq.

| Path | What | Status |
|---|---|---|
| `steering/product.md`, `tech.md`, `structure.md` | Project context for Kiro | Starter, written from the existing code. Refine in Kiro. |
| `specs/two-system-execution/` | Spec of an existing feature (approved proposal -> SAP leg -> Maximo leg -> reconcile -> compensation) | Documented after the fact from `agent/executor.py`; the code came first. |
| `specs/reconciliation-drift-view/` | New feature: post-execution SAP vs Maximo comparison per material and plant | Spec complete in Kiro (acceptance criteria, design, tasks). Implementation runs in Kiro against `tasks.md`. |
| `hooks/run-e2e-on-agent-save.json` | Runs `tests/test_e2e.py` when a file under `agent/` is saved | Starter hook. |

Honesty note: most of Torq was built before these files existed, with other tools. Only the work recorded in
`specs/reconciliation-drift-view/` (and anything added later) is Kiro-driven. `docs/devpost-submission.md` says the same.
