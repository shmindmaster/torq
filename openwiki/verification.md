---
type: guide
title: "Tests and verification"
description: "Suites and checks per change."
---

# Tests and verification

[Wiki home](index.md)

```sh
python3 -I tests/test_e2e.py
python3 -I -m unittest discover -s tests -p "test_*.py"
python3 -I agent/cli.py suite
cd web && npm run typecheck && npm run lint
```

Suites use stdlib `unittest` and start their own stand-in servers. Browser screens: [`screens.spec.ts`](../web/e2e/screens.spec.ts), [`run-e2b.sh`](../web/e2e/run-e2b.sh). Run suites remotely, not on a workstation.

The only workflow is [`openwiki-index.yml`](../.github/workflows/openwiki-index.yml). No workflow runs tests, builds or deploys, so a merge is verified only by a run you do.

## Per change

| Change | Check |
|---|---|
| Posting or compensation | [`test_e2e.py`](../tests/test_e2e.py), [`test_merge.py`](../tests/test_merge.py); fail one system and inspect retry identity |
| Policy or detection | [`test_guardrails.py`](../tests/test_guardrails.py), [`test_episodes.py`](../tests/test_episodes.py) |
| Route | Route group test in [API routes](api.md) |
| Assistant | `tests/test_assistant_*.py` |
| Container | Build, health check, `/api/connections` shows stand-in mode |
| Docs only | Relative links; `python3 .github/openwiki_index.py` after commit |
