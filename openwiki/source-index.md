---
type: guide
title: Source and test index
description: Tracked implementation, checks and operating documentation by area.
---

# Source and test index

[Wiki home](index.md)

Use the area and test links together. Categories follow path names. Fingerprints cover all matched Git blobs in each row, including files beyond the examples. They identify changes, not passing tests or deployed state.

## .github

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Delivery | 1 | [`.github/workflows/openwiki-index.yml`](../.github/workflows/openwiki-index.yml) | `18182ef5071d46b3` |
| Implementation | 1 | [`.github/openwiki_index.py`](../.github/openwiki_index.py) | `097017187b09e73c` |

## .kiro

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Documentation | 3 | [`.kiro/steering/tech.md`](../.kiro/steering/tech.md) · [`.kiro/steering/product.md`](../.kiro/steering/product.md) · [`.kiro/steering/structure.md`](../.kiro/steering/structure.md) | `16de49e975880972` |
| Project files | 1 | [`.kiro/README.md`](../.kiro/README.md) | `b83f99de02048706` |
| Tests | 6 | [`.kiro/specs/two-system-execution/tasks.md`](../.kiro/specs/two-system-execution/tasks.md) · [`.kiro/specs/two-system-execution/design.md`](../.kiro/specs/two-system-execution/design.md) · [`.kiro/specs/reconciliation-drift-view/tasks.md`](../.kiro/specs/reconciliation-drift-view/tasks.md) · [`.kiro/specs/reconciliation-drift-view/design.md`](../.kiro/specs/reconciliation-drift-view/design.md) · [`.kiro/specs/two-system-execution/requirements.md`](../.kiro/specs/two-system-execution/requirements.md) | `964d95ce86681c0a` |

## Root

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Documentation | 1 | [`CONTRIBUTING.md`](../CONTRIBUTING.md) | `73ed238182e71998` |
| Implementation | 6 | [`run_lab.py`](../run_lab.py) · [`run_lab.sh`](../run_lab.sh) · [`run_lab.ps1`](../run_lab.ps1) · [`sap_align.py`](../sap_align.py) · [`sto_agent.py`](../sto_agent.py) | `d44b9658f5dbec3e` |
| Project files | 3 | [`README.md`](../README.md) · [`AGENTS.md`](../AGENTS.md) · [`CLAUDE.md`](../CLAUDE.md) | `850b47386a828529` |

## agent

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 73 | [`agent/cli.py`](../agent/cli.py) · [`agent/align.py`](../agent/align.py) · [`agent/clock.py`](../agent/clock.py) · [`agent/drift.py`](../agent/drift.py) · [`agent/store.py`](../agent/store.py) | `80daa454010e3620` |
| Interfaces | 3 | [`agent/assistant/router.py`](../agent/assistant/router.py) · [`agent/workflows/routes.py`](../agent/workflows/routes.py) · [`agent/personas/controller.py`](../agent/personas/controller.py) | `ec41a7926c91c2f9` |
| Models | 1 | [`agent/assistant/llm.py`](../agent/assistant/llm.py) | `a7bf675c98c9cfc9` |
| Operations | 1 | [`agent/runbooks.py`](../agent/runbooks.py) | `cbbe2cc482db2497` |

## api

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Project files | 1 | [`api/README.md`](../api/README.md) | `e32fbcc0024dd5a0` |

## connectors

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 16 | [`connectors/sap.py`](../connectors/sap.py) · [`connectors/base.py`](../connectors/base.py) · [`connectors/maximo.py`](../connectors/maximo.py) · [`connectors/masking.py`](../connectors/masking.py) · [`connectors/webhook.py`](../connectors/webhook.py) | `9870cd186c18b56a` |

## console

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 20 | [`console/server.py`](../console/server.py) · [`console/index.html`](../console/index.html) · [`console/shell.py`](../console/shell.py) · [`console/product_views.py`](../console/product_views.py) · [`console/assistant_view.py`](../console/assistant_view.py) | `79b1b8bc9a266fcd` |
| Interfaces | 4 | [`console/site_routes.py`](../console/site_routes.py) · [`console/eam/routes.py`](../console/eam/routes.py) · [`console/live/routes.py`](../console/live/routes.py) · [`console/onboarding/routes.py`](../console/onboarding/routes.py) | `fac8068f1b7d6bcc` |

## deploy

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Operations | 3 | [`deploy/entrypoint.sh`](../deploy/entrypoint.sh) · [`deploy/serverless.py`](../deploy/serverless.py) · [`deploy/shared_state.py`](../deploy/shared_state.py) | `dc3a02be4cdf8b84` |
| Project files | 2 | [`deploy/README.md`](../deploy/README.md) · [`deploy/Dockerfile`](../deploy/Dockerfile) | `cb480a1d8f054637` |

## docs

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Documentation | 28 | [`docs/API.md`](../docs/API.md) · [`docs/devto-post.md`](../docs/devto-post.md) · [`docs/SCENARIOS_LIVE.md`](../docs/SCENARIOS_LIVE.md) · [`docs/devpost-submission.md`](../docs/devpost-submission.md) · [`docs/05_Configuration_Guide.md`](../docs/05_Configuration_Guide.md) | `489c2d55737c2797` |
| Project files | 1 | [`docs/integration/README.md`](../docs/integration/README.md) | `525874b9028d8e21` |

## maximo_connector

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 1 | [`maximo_connector/server.py`](../maximo_connector/server.py) | `55a54508a448c261` |

## mcp_server

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 3 | [`mcp_server/server.py`](../mcp_server/server.py) · [`mcp_server/tools.py`](../mcp_server/tools.py) · [`mcp_server/__init__.py`](../mcp_server/__init__.py) | `13dcbaa606aac294` |

## media

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 13 | [`media/motion/index.html`](../media/motion/index.html) · [`media/motion/render.mjs`](../media/motion/render.mjs) · [`media/motion/e2b-render.sh`](../media/motion/e2b-render.sh) · [`media/motion/end-card.html`](../media/motion/end-card.html) · [`media/motion/same-luw.html`](../media/motion/same-luw.html) | `17feb39e00d89a79` |
| Tests | 1 | [`media/motion/test_motion.py`](../media/motion/test_motion.py) | `fa31a8e58c9a3db4` |

## sap_connector

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 1 | [`sap_connector/server.py`](../sap_connector/server.py) | `0ab0f0f25474b8ef` |

## scripts

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Implementation | 1 | [`scripts/record_episodes.sh`](../scripts/record_episodes.sh) | `c8cf0c5229ca75b2` |

## tests

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Tests | 50 | [`tests/test_e2e.py`](../tests/test_e2e.py) · [`tests/test_eam.py`](../tests/test_eam.py) · [`tests/test_live.py`](../tests/test_live.py) · [`tests/test_seed.py`](../tests/test_seed.py) · [`tests/test_drift.py`](../tests/test_drift.py) | `c6a3839bd6aa8247` |

## web

| Area | Files | Entry points | Fingerprint |
|---|---:|---|---|
| Documentation | 1 | [`web/docs/COMPONENTS.md`](../web/docs/COMPONENTS.md) | `229f68c03521460d` |
| Implementation | 227 | [`web/next.config.ts`](../web/next.config.ts) · [`web/eslint.config.mjs`](../web/eslint.config.mjs) · [`web/postcss.config.mjs`](../web/postcss.config.mjs) · [`web/playwright.config.ts`](../web/playwright.config.ts) · [`web/playwright.record.config.ts`](../web/playwright.record.config.ts) | `00126c0f6b56396b` |
| Interfaces | 20 | [`web/lib/api/core.ts`](../web/lib/api/core.ts) · [`web/lib/api/live.ts`](../web/lib/api/live.ts) · [`web/lib/api/audit.ts`](../web/lib/api/audit.ts) · [`web/lib/api/drift.ts`](../web/lib/api/drift.ts) · [`web/lib/api/hooks.ts`](../web/lib/api/hooks.ts) | `fe574201de246c8a` |
| Project files | 4 | [`web/README.md`](../web/README.md) · [`web/package.json`](../web/package.json) · [`web/AGENTS.md`](../web/AGENTS.md) · [`web/CLAUDE.md`](../web/CLAUDE.md) | `89df629a8254556e` |
| Tests | 8 | [`web/e2e/helpers.ts`](../web/e2e/helpers.ts) · [`web/e2e/run-e2b.sh`](../web/e2e/run-e2b.sh) · [`web/e2e/screens.spec.ts`](../web/e2e/screens.spec.ts) · [`web/e2e/record/cursor.ts`](../web/e2e/record/cursor.ts) · [`web/e2e/record/episodes.ts`](../web/e2e/record/episodes.ts) | `95baafd835d77ac8` |

## Maintenance

Run `python3 .github/openwiki_index.py` after committing source changes. Use `--check` to detect drift. Review the affected narrative pages against the implementation and tests when a fingerprint changes. This index covers tracked source, tests, docs and delivery files. It excludes datasets, generated assets and private evidence.
