# Customer Agent

A company-hosted AI application for customer support and supply chain operations. It answers questions using current business records and approved documents, explains the evidence behind its decisions, and records a human handoff when data is unavailable, uncertain, or requires an operational action.

Companies can use the web workspace, integrate the versioned HTTP API into an existing application, install the dedicated Python HTTP SDK, or embed the agent engine directly in a Python backend. The default deployment serves one company with its own source credentials, document collection, identity configuration, and ticket storage.

**Current status** — The repository includes the application, API, two Python integration options, deployment configuration, and automated tests. Production acceptance requires a company's live data, identity integration, provider credentials, monitored handoff workflow, and evaluation results. Runtime startup requires a current operational source. Synthetic fixtures are confined to automated tests.

## Contents

- [Capabilities](#capabilities)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Functional requirements](#functional-requirements)
- [Non-functional requirements](#non-functional-requirements)
- [Local setup](#local-setup)
- [API and SDK integration](#api-and-sdk-integration)
- [Deployment and operations](#deployment-and-operations)
- [Testing and evaluation](#testing-and-evaluation)
- [Current limitations](#current-limitations)
- [Documentation](#documentation)

## Capabilities

- **Supply chain operations** — Query inventory, purchase orders, shipments, and low-stock records from a live source.
- **Customer support** — Answer product and policy questions and check order status after verifying customer ownership.
- **Approved document answers** — Upload text, Markdown, and text-based PDFs. Retrieve relevant passages and verify selected quotes against the source.
- **Optional multi-agent execution** — A supervisor routes to inventory, procurement, logistics, or guidance specialists. Groq is primary, with OpenRouter fallback for transient failures in the multi-agent provider chain.
- **Human review** — Persist tickets, assign owners, record resolutions, and optionally notify an HTTPS ticket integration with durable retries.
- **Explainable responses** — Return outcome, reason codes, source references, evidence, and validation summaries.
- **Streaming interface** — Show progress followed by verified answer chunks over Server-Sent Events. Preserve an already-created ticket reference if the connection is interrupted.
- **Company integration** — HTTP API, OpenAPI contract, standalone Python HTTP client, in-process Python SDK, and a local MCP stdio adapter.

## Technology stack

| Layer | Technology | Role |
| --- | --- | --- |
| Application runtime | Python 3.10+ | Agent logic, source adapters, API and SDK |
| HTTP server | Python standard library with bounded worker threads | Request handling, validation, authentication and process-local limits |
| Frontend | HTML, vanilla JavaScript, Tailwind CSS | Chat, document administration and decision explanations |
| AI providers | Groq and OpenRouter | Optional model routing and tool selection |
| Default model | `openai/gpt-oss-120b` | Configurable model on both providers |
| Orchestration | Custom Python supervisor and four specialists | Constrained tool execution and handoff decisions |
| Document retrieval | Qdrant | Vector search over approved company guidance |
| Embeddings | FastEmbed, `BAAI/bge-small-en-v1.5` | Local document and query embeddings |
| Document parsing | Python text handling and pypdf | Text, Markdown and text-based PDF ingestion |
| Operational data | Read-only HTTPS gateway or synced SQLite | Current ERP/WMS/TMS records |
| Handoff persistence | SQLite | Tickets, ownership, resolution and notification delivery state |
| Authentication | OIDC RS256/JWKS through PyJWT, or signed tokens | Verified identity and configured staff role |
| Streaming | SSE | Progress, metadata, checked answer chunks and completion |
| Integration contract | OpenAPI 3.0.3, Python SDKs, MCP SDK | Company application integration |
| Deployment | Docker, Docker Compose, optional Caddy | Packaging, persistent storage and HTTPS |
| Verification | Python unittest, Node.js regression test, GitHub Actions | Behavior, integration boundaries and packaging checks |

Node.js is used to build frontend assets and run the JavaScript regression test. The deployed application serves the compiled assets from Python.

## Architecture

```mermaid
flowchart TD
    UI[Web workspace] --> API[Versioned HTTP API]
    APP[Company application backend] --> CLIENT[Python HTTP SDK or HTTPS client]
    CLIENT --> API
    API --> AUTH[OIDC or signed-token verification]
    AUTH --> ENGINE[Agent execution and validation]
    HOST[Trusted company Python backend] --> SDK[In-process AgentSDK]
    SDK --> ENGINE
    MCP[Trusted MCP host] --> ADAPTER[MCP stdio adapter]
    ADAPTER --> ENGINE

    ENGINE --> ROUTE[Deterministic routing or multi-agent supervisor]
    ROUTE --> SPECIALISTS[Inventory / Procurement / Logistics / Guidance]
    ROUTE --> PROVIDERS[Groq with OpenRouter fallback for multi-agent calls]
    SPECIALISTS --> TOOLS[Validated read-only tools]
    TOOLS --> SOURCE[Company HTTPS source or current SQLite sync]
    TOOLS --> RAG[Qdrant retrieval and exact quote verification]
    DOCS[Approved document uploads] --> EMBED[FastEmbed embeddings]
    EMBED --> RAG
    SOURCE --> CHECKS[Freshness, ownership, evidence and stop checks]
    RAG --> CHECKS
    CHECKS --> ANSWER[Answer or clarification with explanation]
    CHECKS --> TICKETS[Durable human handoff queue]
    TICKETS --> WORKER[Notification worker with retry and lease recovery]
    WORKER --> TEAM[Company ticket integration / Operations team]
```

Operational facts are read from the configured source on each question. Document retrieval supplies approved guidance. Application code validates tool arguments, record freshness and answer evidence before returning a decision. Requests for changes, exceptions, overdue records and uncertain answers trigger human review.

For HTTP integration, the service verifies access tokens. For in-process integration, the host supplies an authenticated actor and enforces its own user and site permissions. Each deployment's configured source and document collection define its data access boundary.

## Functional requirements

| Requirement | Implemented behavior |
| --- | --- |
| Read current business records | Read-only source adapters with source and record freshness checks |
| Support two operating domains | `supply_chain` for operations, `support` for store questions and order status |
| Ground document answers | Approved upload ingestion, semantic retrieval and exact quote verification |
| Authenticate access | Bearer authentication for versioned chat, OIDC staff-role verification, customer order ownership checks |
| Select and validate tools | Optional supervisor and specialists with constrained read-only tool calls |
| Stop when evidence is insufficient | Clarification or human handoff for missing information, uncertainty and operational exceptions |
| Explain decisions | Structured reasons, source references, evidence and validation summaries |
| Deliver interactive responses | SSE progress and verified answer chunks |
| Record human review | Durable tickets, assignment, resolution and optional asynchronous notifications |
| Integrate with company products | Versioned API, OpenAPI specification, HTTP SDK and in-process SDK |
| Expose tools to trusted agent hosts | MCP stdio integration |
| Evaluate behavior | Explicit labeled case files with case accuracy and handoff precision/recall |

## Non-functional requirements

| Requirement | Current implementation and deployment responsibility |
| --- | --- |
| Security | Token verification, admin credentials, request-size checks and credential-safe decision logs. Company deployment supplies TLS, secret management and site authorization. |
| Data isolation | Separate deployments, credentials, sources and document collections per company or access boundary. |
| Reliability | Fail-closed source checks, durable ticket storage, serialized schema migration, notification leases and bounded retry delays. |
| Data durability | Persistent volume configuration and integrity-checked SQLite backup command. Operators schedule backups and verify restoration. |
| Observability | Liveness/readiness routes, request IDs and structured decision/notification logs. Operators configure monitoring and alerts. |
| Resource control | Bounded HTTP workers, request limits, socket timeouts, upload limits and container resource settings. |
| Performance | Model, retrieval and source latency depend on configured providers. Measure latency and load against expected company traffic before launch. |
| Maintainability | Separate source adapters, SDK interfaces, OpenAPI contract, tests and CI builds. |
| Privacy | Runtime reads company-provided data. Decision logs exclude question text, tokens and source records. Tickets retain question and actor details and require a company retention policy. |
| Compatibility | Existing unversioned HTTP routes remain available alongside `/v1`. The HTTP SDK builds as an independent Python wheel. |

## Local setup

### 1. Prerequisites

- Python 3.10 or newer and pip. CI uses Python 3.11.
- A real read-only supply source matching the documented API contract, or a complete current SQLite sync from your business system.
- A company token issuer or OIDC configuration.
- Optional Groq and OpenRouter credentials for multi-agent mode.
- Optional HTTPS Qdrant service for document answers. FastEmbed needs access to download its model on first use and a writable model cache.
- Node.js 20+ when rebuilding frontend assets. Docker and Compose when using containers.

### 2. Install

```bash
git clone https://github.com/Nikhil-X-codes/Customer-Agent.git
cd Customer-Agent
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[knowledge,mcp,oidc]'
cp .env.example .env
mkdir -p var
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Run subsequent CLI commands from the repository root so the application can load `.env`.

### 3. Configure real data and identity

Edit the private `.env` using the following choices. Replace example paths and blank credentials with actual deployment values.

| Setting | Value or source |
| --- | --- |
| `APP_MODE` | `production` |
| `AGENT_DOMAIN` | `supply_chain` |
| `SUPPLY_API_URL`, `SUPPLY_API_TOKEN` | Company HTTPS supply gateway and read-only service credential |
| `SUPPLY_DB_PATH` | Alternative absolute path to a live SQLite sync. Choose exactly one API URL or database path. |
| `SUPPLY_MAX_SYNC_AGE_MINUTES` | `30` by default, aligned with your source sync cadence |
| `HANDOFF_DB_PATH` | Absolute writable persistent path, such as your checkout's `var/handoffs.db` |
| `AUTH_MODE` | `oidc` or `signed` |
| OIDC settings | `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `OIDC_ROLE_CLAIM`, `OIDC_REQUIRED_ROLE` from the company's identity configuration |
| `SESSION_SECRET` | Required for signed-token mode and the local MCP adapter |
| `AI_MODE`, `SUPPLY_AGENT_MODE` | `off` and `deterministic` initially, or `groq` and `multi` with both provider keys |

Generate a signed-token secret locally if that authentication mode is used:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep the generated value in `.env` or your secret manager. A trusted company backend must issue user tokens after authenticating and authorizing staff. The web workspace accepts these tokens through **Connect session**.

The HTTPS source must implement the endpoints and schema in the source contract. A synced database must have the required tables and current live-source metadata. See [real data integration](docs/REAL_DATA.md) and the [environment value guide](docs/ENVIRONMENT.md).

### 4. Enable AI and approved documents

For tool-calling multi-agent mode, configure:

```dotenv
AI_MODE=groq
SUPPLY_AGENT_MODE=multi
GROQ_API_KEY=YOUR_PRIVATE_GROQ_KEY
GROQ_MODEL=openai/gpt-oss-120b
OPENROUTER_API_KEY=YOUR_PRIVATE_OPENROUTER_KEY
OPENROUTER_MODEL=openai/gpt-oss-120b
```

For document answers, also configure an HTTPS `QDRANT_URL`, the service's `QDRANT_API_KEY`, `QDRANT_COLLECTION=supply_chain_live_knowledge_v1`, a writable `EMBEDDING_CACHE_PATH`, and a distinct random `ADMIN_API_KEY` of at least 32 characters. Document answering requires Groq. Upload approved files through `/admin` or the API. Maximum file size is 5 MiB.

### 5. Check configuration and start

```bash
python -m support_agent.cli doctor
python -m support_agent.cli serve --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000` on the machine running the server. `doctor` checks configuration, source readiness, ticket storage and optional document storage. It may create the handoff database. Live model calls require a separate test with your provider credentials.

For frontend development:

```bash
npm ci
npm run build:css
```

Compiled CSS is included in the application package. Use `npm run watch:css` while editing styles.

### Customer support mode

Set `AGENT_DOMAIN=support`, `ORDER_DB_PATH`, `STATUS_API_URL`, `STATUS_API_TOKEN`, and either `CATALOG_DB_PATH` or Qdrant with Groq. The application reads the company order/catalog databases and retrieves status from the live HTTPS API. Configure authentication and persistent handoff storage as above. Customer identity comes from the verified session and is checked against order ownership.

## API and SDK integration

### HTTP API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/v1/chat` | Answer, clarification or persisted handoff |
| POST | `/v1/chat/stream` | SSE progress, metadata, chunks and completion |
| GET | `/v1/health` | Process liveness |
| GET | `/v1/ready` | Dependency readiness |
| GET / POST | `/v1/admin/documents` | List or upload approved documents |
| DELETE | `/v1/admin/documents/{document_id}` | Delete a document |
| GET | `/openapi.json` | OpenAPI 3.0 contract |

Chat requires `Authorization: Bearer <company-access-token>`. Document administration uses `X-Admin-Key`. Send a JSON object with `question` and optional `order_id`. The service returns `outcome`, `message`, `reason`, `sources`, `explanation`, and relevant evidence or ticket references.

The response stream completes with a `done` event. An error or connection loss before completion must be surfaced in the integrating UI. Repeating a chat request after an ambiguous connection failure can create another ticket. The HTTP client leaves retry decisions to the host application. See the [API guide](docs/API.md) and [OpenAPI contract](support_agent/web/openapi.json).

### Dedicated Python HTTP SDK

Install only the client in your company backend:

```bash
python -m pip install ./sdk/python
```

```python
import os
from customer_agent_client import Client

client = Client(
    base_url=os.environ["AGENT_URL"],
    token=os.environ["STAFF_ACCESS_TOKEN"],
)
question = input("Question about your company records: ")
response = client.ask(question)
print(response["message"])
```

For request-scoped users, pass a token callback that resolves the authenticated caller's current access token. The client also supports streaming, readiness and document administration. Build a distributable wheel with `python -m pip wheel ./sdk/python --no-deps -w dist`. See the [HTTP SDK guide](sdk/python/README.md).

### In-process SDK and MCP

Use `AgentSDK.for_supply_chain(...)` or `AgentSDK.for_customer_support(...)` to embed execution directly in a trusted Python backend. Supply your source adapters, authenticated actor and handoff sink. See [SDK integration](docs/SDK.md) and the [environment-driven factory example](examples/sdk_integration.py).

For a trusted MCP host, install the `mcp` extra and configure the local `customer-agent-mcp` executable with an absolute environment-file path. See the [MCP configuration example](examples/mcp-config.example.json). The stdio adapter uses signed tokens.

## Deployment and operations

The base deployment binds the application to loopback and persists ticket storage and the embedding cache:

```bash
docker compose --env-file .env -f deploy/compose.production.yaml up --build -d
```

For automatic HTTPS, set `PUBLIC_HOSTNAME` to a company-owned hostname pointing at the deployment host, allow inbound ports 80 and 443, and add the Caddy overlay:

```bash
docker compose --env-file .env \
  -f deploy/compose.production.yaml \
  -f deploy/compose.tls.yaml up --build -d
```

For ticket notifications, configure `HANDOFF_WEBHOOK_URL` and `HANDOFF_WEBHOOK_TOKEN`, then add `-f deploy/compose.notifications.yaml`. The receiver must durably accept notifications and deduplicate by the `Idempotency-Key` header. Delivery is at least once with persistent retry state.

For a SQLite operational source, add a read-only bind mount at the exact container path configured by `SUPPLY_DB_PATH`. Docker Compose overrides ticket and model-cache paths to persistent paths under `/app/var`.

Administrative commands run from a trusted server terminal:

```bash
python -m support_agent.cli handoffs list
python -m support_agent.cli handoffs show TICKET_ID
python -m support_agent.cli handoffs assign TICKET_ID --owner OPERATIONS_USER
python -m support_agent.cli handoffs close TICKET_ID --resolution 'Operator resolution'
python -m support_agent.cli handoffs backup --destination /secure/backups/handoffs.db
```

The backup destination must be a new file in an existing directory. Monitor readiness, notification retry logs, source freshness and the open ticket queue. Configure backup schedules, alert delivery, ownership and retention in your hosting environment. See [production deployment](docs/PRODUCTION.md), [operations](docs/OPERATIONS.md), and [security](SECURITY.md).

## Testing and evaluation

```bash
python -m unittest discover -s tests -v
node tests/test_web_stream.cjs
```

Tests cover source freshness, ownership, provider routing, quote verification, SDK behavior, API authentication, handoff persistence, migration concurrency, notification retry and interrupted streaming. Synthetic records and simulated provider responses stay under `tests/`.

Measure behavior on an approved, redacted set of real company questions:

```bash
python -m support_agent.cli eval --cases /absolute/path/to/company-cases.json
```

Evaluation reports case accuracy and handoff precision/recall. Before launch, test real records, unauthorized users, stale data, dependency outages, provider fallback, and a ticket through human resolution. Agree on accuracy, latency and handoff targets with the company. CI runs automated tests, rebuilds frontend assets, builds the client wheel and checks the container entry point.

## Current limitations

- Live provider behavior and company-specific accuracy require testing with real credentials and data.
- Shared multi-tenant hosting and fine-grained site permissions require additional authorization integration. The current deployment model isolates companies through separate installations.
- SQLite storage and process-local rate limits require capacity testing for the expected workload. Multiple replicas require shared coordination and appropriate storage design.
- External notifications create ticket events. External assignment and resolution synchronization require a ticket-platform adapter.
- Scanned PDFs require an OCR pipeline before ingestion. The built-in PDF path reads embedded text.
- The application reads operational systems. Actions and changes are handled through human review.

## Documentation

| Document | Contents |
| --- | --- |
| [Environment configuration](docs/ENVIRONMENT.md) | Variables, values and authentication/source choices |
| [Environment template](.env.example) | Private configuration starting point |
| [API guide](docs/API.md) | Authentication, endpoints, errors, streaming and SDK usage |
| [OpenAPI contract](support_agent/web/openapi.json) | Machine-readable API specification |
| [Python HTTP SDK](sdk/python/README.md) | Client installation and methods |
| [In-process SDK](docs/SDK.md) | Embedding, actors, sources and handoff sinks |
| [Architecture](docs/ARCHITECTURE.md) | Agent components and data flow |
| [Real data contract](docs/REAL_DATA.md) | Supply API and synced database requirements |
| [Supply chain domain](docs/SUPPLY_CHAIN.md) | Domain records and behavior |
| [Multi-agent execution](docs/MULTI_AGENT.md) | Supervisor, specialists and provider chain |
| [Production integration](docs/PRODUCTION.md) | Company launch responsibilities |
| [Operations](docs/OPERATIONS.md) | Tickets, notifications, backups and HTTPS |
| [Requirements](docs/REQUIREMENTS.md) | Project requirements and acceptance criteria |
| [Development phases](docs/PHASES.md) | Implementation history and validation gates |
| [Security](SECURITY.md) | Trust boundaries and deployment controls |
| [Agent implementation guide](AGENT.md) | Behavior and contribution rules |
