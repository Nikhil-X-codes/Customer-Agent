# Company integration API

The company deploys the service with its own operational source, document collection, identity provider and handoff queue. Its application backend authenticates employees and sends their access tokens to this API. The agent returns a grounded answer, asks for clarification, or records a human handoff. The company application displays the result and ticket ID in its existing interface.

The versioned API uses `/v1`. The existing unversioned routes remain supported for existing integrations. Every `/v1/chat` request requires a valid bearer token. The machine-readable OpenAPI 3.0 contract is served at `/openapi.json` and `/v1/openapi.json`. Import it into Swagger Editor, Postman or an OpenAPI client generator. The file is packaged at `support_agent/web/openapi.json`.

## Endpoints

| Method | Path | Authentication | Purpose |
| --- | --- | --- | --- |
| POST | `/v1/chat` | Bearer access token | Ask a question |
| POST | `/v1/chat/stream` | Bearer access token | Receive SSE progress and verified answer chunks |
| GET | `/v1/health` | Public | Check process liveness |
| GET | `/v1/ready` | Public | Check required backing services |
| GET | `/v1/admin/documents` | X-Admin-Key | List approved uploaded documents |
| POST | `/v1/admin/documents` | X-Admin-Key | Upload raw document bytes |
| DELETE | `/v1/admin/documents/{document_id}` | X-Admin-Key | Remove a document |

## Authentication and isolation

Use HTTPS in production. With OIDC, supply an RS256 access token with the configured issuer, audience and operations role. With signed authentication, the company's trusted backend issues tokens after checking its own user session and permissions. Keep provider keys, source credentials and the admin key on the server. The token subject supplies the actor identity.

Use one deployment per company and per source access boundary. A role grants access to the configured source and document collection. For staff limited to individual sites, deploy a separate source boundary or enforce scoped data access in the company's gateway. The in-process SDK supports separate instances with tenant-specific adapters. Shared multi-tenant hosting requires additional authorization integration.

## Request and response

Send JSON containing `question` and optional `order_id`. The entire body must fit within 8192 bytes. Send exactly one Content-Length header matching the complete body. Chunked request bodies and conflicting length headers are rejected. A successful response includes `outcome`, `message`, `reason`, `sources`, `explanation`, and optional document `evidence` and `agent_trace`. A persisted handoff includes `ticket_id`. The outcomes are `answered`, `clarify`, and `handoff`. Use `reason` for machine-readable routing and `message` for display. Show the explanation and source references where staff can inspect them.

```sh
curl --fail-with-body "$AGENT_URL/v1/chat" \
  -H "Authorization: Bearer $STAFF_ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  --data-binary @question.json
```

Create `question.json` using a real question and identifiers from your company data. Company source credentials stay in the agent deployment.

## Streaming

`/v1/chat/stream` returns `text/event-stream`. Each event contains an `event:` name and JSON `data:`. Process `progress` for status, `meta` for the outcome and references, `chunk` for its `text`, and `done` for successful completion. An `error` event indicates failure. A disconnected stream before `done` is incomplete. Chunks contain the final verified answer. Disable proxy response buffering for this route.

## Errors and retries

| Status | Meaning | Caller action |
| --- | --- | --- |
| 400 | Invalid body, document or identifier | Correct the request |
| 401 | Missing, invalid or expired chat identity | Obtain a valid access token |
| 403 | Invalid admin credential | Check server-side admin configuration |
| 404 | Unknown route, disabled document feature, or missing document | Check route and enabled capabilities |
| 408 | Request timed out | Check connection and request size |
| 429 | Rate limit exceeded | Respect `Retry-After` |
| 503 | Required service or handoff storage unavailable | Surface an unavailable state and inspect readiness/logs |

API JSON responses include `X-Request-ID` for correlation. Unknown routes and server-level overload responses may use HTML. Errors after SSE headers arrive as events with HTTP 200. Retrying chat or upload after an ambiguous connection failure can create another ticket or document. The SDK performs no automatic retries. Treat `ticket_id` as a local durable handoff reference. Optional webhook delivery happens asynchronously and requires receiver deduplication by `Idempotency-Key`.

## Document ingestion

Enable Qdrant and Groq and configure `ADMIN_API_KEY`. Upload text, Markdown or text-based PDFs as raw bytes with `X-Document-Name` containing the percent-encoded filename. Maximum size is 5 MiB. The returned document metadata includes its ID, checksum, upload timestamp and chunk count. Approve documents before upload. Keep administration behind company access controls.

## Python HTTP SDK

Install the dedicated SDK from this repository with `python -m pip install ./sdk/python`. It has no runtime dependencies and can be built and distributed as its own wheel. Supply the deployment root URL without `/v1`.

```python
import os
from customer_agent_client import Client, APIError

client = Client(os.environ['AGENT_URL'], token=get_current_staff_access_token)
# get_current_staff_access_token is your backend's authenticated token callback.
try:
    response = client.ask(question_from_your_application)
    render_in_company_application(response)
except APIError as error:
    report_service_error(error.status, error.request_id)
```

The names for your token callback, question, rendering, and error reporting are integration points supplied by your application. `Client.stream(question)` yields dictionaries with `event` and `data`. Exhaust the generator or call `close()` when abandoning it. Other methods are `ready()`, `list_documents()`, `upload_document(name, bytes)`, and `delete_document(id)`. Document methods require `admin_key` when constructing the client. `APIError` exposes `status`, `request_id`, and `retry_after` when available. Keep a client per user token or supply a callback that resolves the current request's token safely.

For Python companies embedding the engine directly, use the existing `AgentSDK` described in [SDK.md](SDK.md). Other languages can call HTTPS or generate a client from OpenAPI.
