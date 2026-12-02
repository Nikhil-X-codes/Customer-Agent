# Operations

Copy `.env.example` to `.env`, connect a real read-only source, and run `python -m support_agent.cli doctor`. Start with `AI_MODE=off` and `SUPPLY_AGENT_MODE=deterministic`. After supplying both keys, enable Groq plus OpenRouter multi-agent mode and test with redacted real questions. `doctor` checks configuration and source readiness; it does not make a model call or inspect every record.

Serve behind TLS and your staff identity gateway. Use company OIDC access tokens with a required staff role, or a trusted backend that issues signed tokens after SSO and role checks. Review the SQLite handoff queue with `python -m support_agent.cli handoffs list`; connect tickets to your team workflow, backup, and retention policy. Watch for source and provider failures, overdue records, and uncertain tool calls. Keep ERP and Qdrant sync timestamps current. Use `eval --cases` with approved labeled questions and review false answers and missed handoffs before launch.

See `docs/REAL_DATA.md` for API and database contracts. No operational source, identity integration, or live provider key is bundled.

## Ticket ownership and resolution

Run administrative commands only from the trusted server terminal. They use the private queue configured in `HANDOFF_DB_PATH`.

```sh
python -m support_agent.cli handoffs list
python -m support_agent.cli handoffs show TICKET_ID
python -m support_agent.cli handoffs assign TICKET_ID --owner OPERATIONS_USER
python -m support_agent.cli handoffs close TICKET_ID --resolution 'Resolution recorded by the operator'
python -m support_agent.cli handoffs backup --destination /secure/backups/handoffs.db
```

Backups use SQLite's online snapshot API, check integrity, and create a file readable only by its owner. The destination must be a new file in an existing directory. To recover, stop the agent and notification worker, preserve the current database, restore the snapshot to `HANDOFF_DB_PATH` with the application's ownership and mode 0600, and restart. Verify tickets with `handoffs show` and readiness before reopening traffic. A restored notification queue can redeliver tickets, so receivers must deduplicate.

## Ticket notifications

Set `HANDOFF_WEBHOOK_URL` to your ticket integration's HTTPS endpoint and `HANDOFF_WEBHOOK_TOKEN` to its bearer credential. Start `python -m support_agent.notifications` alongside the server, or add `-f deploy/compose.notifications.yaml` to the Docker Compose command. The worker posts a JSON object with `event` equal to `handoff.created` and a `ticket` object. Tickets contain the question and authenticated subject, so use an endpoint approved to handle company records.

The endpoint must durably accept the ticket before returning HTTP 2xx and deduplicate the `Idempotency-Key` header, which contains the stable local ticket ID. Redirects are rejected. Failures retain the delivery in SQLite and retry with delays from 30 seconds to one hour. A 60-second lease allows a replacement worker to recover interrupted deliveries. Delivery is at least once. The notification is a ticket creation event, and subsequent assignment or closure is managed locally with the CLI. External ticket lifecycle synchronization requires the selected platform's adapter.

Monitor structured `handoff_notification` logs for `retry_scheduled` and configure alerts in your hosting log service. The worker sends existing queued tickets when first enabled. A local queued response means the ticket is persisted locally, and external notification is asynchronous.

## HTTPS deployment

For a company-owned DNS hostname pointing to this host, set `PUBLIC_HOSTNAME` in `.env` and run from the repository root:

```sh
docker compose --env-file .env -f deploy/compose.production.yaml -f deploy/compose.tls.yaml up --build -d
```

Caddy obtains and renews TLS certificates. Permit inbound ports 80 and 443 and persist its certificate volumes. Add the notification overlay to the command when a receiver is configured. Use one deployment, operational source, document collection, and identity audience per company. This deployment model gives each company independent data and storage. Site restrictions within a company require a source gateway scoped to the authorized site or separate installations per site.
