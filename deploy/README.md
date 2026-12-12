# Hosted product

One container runs the console and both bundled servers on loopback, and the Next.js product UI on port 3000.

- `TORQ_HOSTED_DEMO=1`: connection tests may only reach 127.0.0.1 (the bundled servers) and saving the onboarding wizard is turned off.
- No real-system variables are passed; the entrypoint unsets them. The console runs without `--allow-real-execute`.
- The bundled example data is reset and rescanned every `RESET_MINUTES` (default 30). Anyone can also call `POST /api/reset`.

```bash
docker build -f deploy/Dockerfile -t torq-demo .
docker run --rm -p 3000:3000 torq-demo      # http://localhost:3000
```

Without Docker: `./run_lab.sh`, then `cd web && npm ci && npm run dev`.
