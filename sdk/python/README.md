# Customer Agent Python HTTP SDK

Install with `python -m pip install ./sdk/python` from the repository root, or build a wheel with `python -m pip wheel ./sdk/python --no-deps`. Import `Client` and `APIError` from `customer_agent_client`.

Create `Client(base_url, token, timeout=60, admin_key=None)`. The base URL is the deployed service root without `/v1`. Token can be a string or a callback returning the current user's access token. Use HTTPS except for local loopback testing.

- `ask(question, order_id=None)` returns the API decision dictionary.
- `stream(question, order_id=None)` yields SSE event dictionaries. Exhaust or close the generator.
- `ready()` checks deployment readiness.
- `list_documents()`, `upload_document(name, content)` and `delete_document(id)` require an admin key.

Methods with `order_id` accept it as a keyword argument. No automatic retries are performed because requests can create tickets or documents. `APIError` exposes `status`, `request_id`, and `retry_after` when available. Treat streams ending before the `done` event as incomplete.

See the repository's `docs/API.md` for authentication, integration responsibilities, full API behavior, and OpenAPI contract location. The SDK contains no company records or provider credentials.
