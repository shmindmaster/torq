# Hosted product

One container runs the console and both bundled servers on loopback, and the Next.js product UI on port 3000.

- `TORQ_HOSTED_DEMO=1`: connection tests may only reach 127.0.0.1 (the bundled servers) and saving the onboarding wizard, workflows, alert rules and guardrails is turned off.
- No real-system variables are passed; the entrypoint unsets them. The console runs without `--allow-real-execute`.
- The bundled starting data is reset and rescanned every `RESET_MINUTES` (default 30). Anyone can also call `POST /api/reset`.

```bash
docker build -f deploy/Dockerfile -t torq .
docker run --rm -p 3000:3000 torq      # http://localhost:3000
```

The same image runs on AWS Lambda with `deploy/aws/template.yaml`; see [openwiki/deployment.md](../openwiki/deployment.md).

Without Docker: `./run_lab.sh`, then `cd web && npm ci && npm run dev`.
