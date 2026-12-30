# Torq product image: one container with the approval console, the bundled SAP and Maximo connectors, and the Next.js product UI.
# Build from the repo root:  docker build -f deploy/Dockerfile -t torq .
# Run:                       docker run --rm -p 3000:3000 torq     then open http://localhost:3000
FROM public.ecr.aws/docker/library/node:24-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
ENV NEXT_TELEMETRY_DISABLED=1 MRO_API_URL=http://127.0.0.1:8765
RUN npm run build && cp -r .next/static .next/standalone/.next/static && (cp -r public .next/standalone/public 2>/dev/null || true)

FROM public.ecr.aws/docker/library/python:3.13-slim
RUN pip install --no-cache-dir requests==2.32.5 boto3==1.43.8
# Lets the same image run on AWS Lambda (deploy/aws/template.yaml). It does nothing anywhere else.
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 /lambda-adapter /opt/extensions/lambda-adapter
COPY --from=web /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY . /app
RUN rm -rf /app/web /app/runtime/* && mkdir -p /app/runtime
COPY --from=web /src/web/.next/standalone /app/web-standalone
RUN sed -i 's/\r$//' /app/deploy/entrypoint.sh /app/run_lab.sh && chmod +x /app/deploy/entrypoint.sh && useradd -r -u 10001 torq && chown -R torq /app && chmod -R a+rX /app
USER torq
ENV PYTHONUNBUFFERED=1 TORQ_HOSTED_DEMO=1
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:3000/',timeout=4)"
CMD ["/app/deploy/entrypoint.sh"]
