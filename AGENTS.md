## Cloud and AI architecture defaults

- For new applications and significant refactors, compare Cloudflare native with AWS native using the latest generally available AWS Amplify generation (Gen 3 once confirmed generally available) and complementary AWS services. Verify current support in official documentation.
- Choose one primary cloud per application. Prefer its managed or serverless services for web and mobile backends, hosting, APIs, identity, databases, storage, caching, jobs, queues, retrieval, networking, security, monitoring, infrastructure as code and deployment. Use compatible client frameworks. Document why any hybrid design is necessary.
- AI inference is an explicit exception across clouds. By default use only Amazon Bedrock hosted models or the direct Anthropic, OpenAI or Google Gemini APIs. Prefer official SDKs and avoid unnecessary gateways and wrappers. Choose the simplest option that meets quality, latency, privacy and reliability requirements.
- Prioritize security, compliance, ease and speed of implementation, low migration effort, maintainability, performance, scalability and sustainable cost. Consider available credits and costs after they expire.
- Audit existing dependencies before migrating. Consolidate incrementally where there is a measurable benefit. Preserve behavior, interfaces and data. Verify tests, builds and deployment checks and plan rollback. Respect project-specific constraints and surface conflicts. These defaults alone do not authorize a migration or production deployment.

## OpenWiki maintenance

Keep the [OpenWiki index](openwiki/index.md) complete for every application and service. For architecture or workflow questions, start with the index and read only relevant pages. Confirm claims against source and tests.

When behavior, structure, dependencies, interfaces, permissions, data flows, AI providers, tests or operations change, refresh the affected pages and indexes in the same change. Follow the repository maintenance process and [OpenWiki code mode](https://docs.langchain.com/oss/openwiki/overview). Use incremental updates on existing wikis and review the diff. Check links, coverage and source revisions. Flag remaining gaps. Exclude secrets, personal records and private datasets.
