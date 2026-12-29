# torq: agent instructions

Read the README first.

## Architecture and AI provider standard (owner, 2026-12-29)

This standard applies to all work in this repository, for the existing application and for new builds.

- **One cloud ecosystem, end to end.** Use AWS native (AWS Amplify, latest generally available generation, Gen 3 where available, plus complementary AWS-native services) or Cloudflare native (the latest production-ready Cloudflare services). Do not mix AWS and Cloudflare unless there is a compelling, documented technical or business reason.
- **Every layer.** Web and mobile frontends, backend services and APIs, databases and storage, authentication and authorization, file and object storage, caching and sessions, background jobs, queues and schedules, AI, embeddings, vector stores and RAG, hosting, networking and CDN, security, logging and observability, infrastructure as code, CI/CD and deployment.
- **AI providers.** By default only Amazon Bedrock-hosted models, the Anthropic API, the OpenAI API and the Google Gemini API. Prefer official SDKs and native integrations. Avoid unnecessary third-party AI gateways, orchestration platforms, wrappers and dependencies.
- **Priorities.** Simplicity; minimal refactoring; long-term maintainability; security, privacy and compliance; performance and reliability; lowest sustainable operating cost; maximum use of available startup credits; minimal operations overhead; minimal third-party dependencies; managed and serverless services wherever practical.
- **Existing code.** Audit the current architecture, verify current official documentation, compare AWS-native and Cloudflare-native options, and recommend one ecosystem. Migrate in small steps only where there is a measurable benefit. Preserve functionality, user experience, data integrity and business logic. Validate with automated tests, builds and deployment checks. Keep a rollback path. Do not rewrite working components only to adopt newer technology.
- **Approval.** New paid infrastructure, new accounts or keys, a change of the provider that serves production, and deletions need the owner's explicit approval.

Default operating principle: build and maintain the simplest, fastest, most secure, cost-effective and operationally efficient production architecture possible; choose one primary cloud ecosystem per application; use native capabilities wherever practical; keep the AI layer flexible within the approved providers.
