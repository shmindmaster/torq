---
type: guide
title: "Deployment and rollback"
description: "Container, hosted demo, real systems and reversal."
---

# Deployment and rollback

[Wiki home](index.md)

## Image

[`deploy/Dockerfile`](../deploy/Dockerfile): Node 24 builds the standalone UI; Python 3.13 slim runs everything as a non-root user. Port 3000; health check on `/`.

```sh
docker build -f deploy/Dockerfile -t torq .
docker run --rm -p 3000:3000 torq
```

[`entrypoint.sh`](../deploy/entrypoint.sh) unsets all real-system variables, starts the stand-ins and console on loopback without `--allow-real-execute`, scans, starts the UI and resets every `RESET_MINUTES` (30). Details: [deploy/README.md](../deploy/README.md).

## Hosted demo

On 2026-12-29 `https://torq.mahumtech.com` answered through CloudFront and `/api/connections` reported both systems in stand-in mode with real execution off. The repository holds no infrastructure definition or deploy workflow, so the origin, the served commit and the publish step are not recorded here.

## Real systems

Export the SAP and Maximo variables, install the ABAP wrappers ([`sap_wrappers.py`](../agent/sap_wrappers.py)), dry-run, run `POST /api/suite/precheck`, then start the console with `--allow-real-execute`. See [SCENARIOS_LIVE](../docs/SCENARIOS_LIVE.md).

## Rollback

- Software: run the previous image or commit. State lives in `runtime/`; the container keeps it only for its own life.
- Postings: the executor compensates failed runs. An executed proposal cannot be rejected or re-run; reverse it in SAP and Maximo or with a new transfer. `manual_cleanup` entries in the ledger need hand reversal.
- Policy: delete `runtime/policy_override.json` or reset a stand-in environment.
