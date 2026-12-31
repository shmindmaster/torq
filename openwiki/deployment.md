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

`https://torq.mahumtech.com` runs on AWS in `us-east-2`. The repository holds no definition of this running setup and no deploy workflow; these names were read from the live account on 2026-12-29.

| Part | Name |
|---|---|
| Edge | CloudFront distribution with alias `torq.mahumtech.com`, VPC origin |
| Load balancer | internal `lawli-recovery-alb` (shared with Lawli), host routing to target group `torq-shared-tg` |
| Service | ECS cluster `torq`, service `torq`, container `torq` port 3000, rolling deploy with circuit-breaker rollback |
| Image | ECR repository `torq`, tag = full commit SHA |
| Build | CodeBuild project `torq-image`, source `source/torq-<sha>-src.zip` in the bucket `torq-recovery-artifacts-<account>-us-east-2` |

Live since 2026-12-31 13:48 CST: commit `a23fdc8dbd45760a06758b551eb9a1a4019b1d9c`, task definition `torq:6`. To go back, point the service at `torq:5` (commit `2f29d16f`).

### Publish

1. `git archive --format=zip -o torq-src.zip <sha>` and upload it to the source key above.
2. Start `torq-image` with `--source-location-override` for that key and `--buildspec-override`: the project's buildspec with its hard-coded `COMMIT` value replaced by `<sha>`. Without the override the project rebuilds the old commit.
3. Register a new `torq` task definition revision from the running one, changing only the image tag.
4. `aws ecs update-service --cluster torq --service torq --task-definition torq:<new>` and wait for the rollout to complete.
5. Check `/` returns 200; `/api/connections` shows both systems in stand-in mode with `execute_allowed_real` false; saving a workflow, alert rule or guardrail change returns 400; approving a proposal works. Then `POST /api/reset` and `POST /api/scan`.

### Roll back

`aws ecs update-service --cluster torq --service torq --task-definition torq:<previous>`. For the 2026-12-29 release the previous revision is `torq:3` (image tag `6934cd232401df2aefca553b9866eecbc9be989f`), which still allows the shared-state writes.

## Lambda (prepared, not deployed)

[`deploy/aws/template.yaml`](../deploy/aws/template.yaml) runs the same image on Lambda behind an HTTP API; the existing CloudFront distribution can keep the host name by changing its origin. The stack takes `ImageUri`.

On Lambda the entrypoint starts [`deploy/serverless.py`](../deploy/serverless.py): console and both mocks in one process, plus Next.js. A copy can be paused or replaced at any time, so:

- runtime files, data files and mock state are one S3 object, read before each request ([`deploy/shared_state.py`](../deploy/shared_state.py));
- a writer holds a lock object and saves before it answers; a second writer waits up to 20 s, then gets 503;
- the live-execution run is an asynchronous call of the same function, guarded by a one-time code, and saves after each step; other changes save once, at the end. The Next.js proxy limit ([`web/next.config.ts`](../web/next.config.ts)) is above the function timeout, so a slow run is not cut off;
- while a live run holds the lock, other visitors can read but their changes wait or get 503;
- the 30-minute reset happens on the first request after it is due.

At cut-over, give CloudFront a cache behavior for `/_next/static/*` with the managed `CachingOptimized` policy. A page loads about 28 of these files at once; uncached, each needs its own copy, and one cold page nearly fills the limit of 30 copies. Everything else stays uncached.

API Gateway stops waiting after 30 seconds. The longest request, `POST /api/suite/run`, took 19.5 s in an emulated copy with 0.87 CPU; it has not been timed on AWS.

Configuration names: `TORQ_STATE_BUCKET`, `RESET_MINUTES`, `AWS_LWA_PORT`, `AWS_LWA_READINESS_CHECK_PATH`, `AWS_LWA_ASYNC_INIT`. Tests: [`tests/test_serverless.py`](../tests/test_serverless.py). Without `AWS_LAMBDA_FUNCTION_NAME` the image behaves as before.

## Real systems

Export the SAP and Maximo variables, install the ABAP wrappers ([`sap_wrappers.py`](../agent/sap_wrappers.py)), dry-run, run `POST /api/suite/precheck`, then start the console with `--allow-real-execute`. See [SCENARIOS_LIVE](../docs/SCENARIOS_LIVE.md).

## Rollback

- Software: run the previous image or commit. State lives in `runtime/`; the container keeps it only for its own life.
- Postings: the executor compensates failed runs. An executed proposal cannot be rejected or re-run; reverse it in SAP and Maximo or with a new transfer. `manual_cleanup` entries in the ledger need hand reversal.
- Policy: delete `runtime/policy_override.json` or reset a stand-in environment.
