"""Durable at-least-once delivery to a company's HTTPS ticket integration."""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .dotenv import load_dotenv
from .handoff import HandoffQueue


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class NotificationWorker:
    def __init__(self, queue: HandoffQueue, url: str, token: str):
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or
                parsed.password or parsed.query or parsed.fragment):
            raise ValueError('HANDOFF_WEBHOOK_URL must be a clean HTTPS URL')
        if not token or token.startswith('replace-'):
            raise ValueError('HANDOFF_WEBHOOK_TOKEN is required')
        self.queue, self.url, self.token = queue, url, token

    def deliver_one(self) -> str:
        now, lease = time.time(), uuid.uuid4().hex
        with sqlite3.connect(self.queue.path, timeout=5) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT ticket_id, attempts FROM handoff_deliveries '
                'WHERE delivered_at IS NULL AND next_attempt <= ? '
                'ORDER BY next_attempt, ticket_id LIMIT 1', (now,)).fetchone()
            if row is None:
                return 'idle'
            ticket_id, attempts = row
            db.execute('UPDATE handoff_deliveries SET lease = ?, next_attempt = ? '
                       'WHERE ticket_id = ?', (lease, now + 60, ticket_id))
        ticket = self.queue.get(ticket_id)
        payload = json.dumps({'event': 'handoff.created', 'ticket': ticket}).encode()
        request = Request(self.url, data=payload, method='POST', headers={
            'Content-Type': 'application/json', 'Authorization': f'Bearer {self.token}',
            'Idempotency-Key': ticket_id})
        delivered = None
        try:
            with build_opener(NoRedirect()).open(request, timeout=10) as response:
                if not 200 <= response.status < 300:
                    raise OSError('Notification endpoint rejected the ticket')
            delivered = datetime.now(timezone.utc).isoformat()
        except (OSError, ValueError):
            # Retain the ticket and retry without exposing endpoint credentials or content.
            pass
        delay = min(3600, 30 * 2 ** min(attempts, 7))
        with sqlite3.connect(self.queue.path, timeout=5) as db:
            db.execute('UPDATE handoff_deliveries SET attempts = attempts + 1, '
                       'next_attempt = ?, delivered_at = ?, lease = NULL '
                       'WHERE ticket_id = ? AND lease = ?',
                       (time.time() + delay, delivered, ticket_id, lease))
        return 'delivered' if delivered else 'retry_scheduled'


def main():
    load_dotenv()
    path = Path(os.environ.get('HANDOFF_DB_PATH', ''))
    if not path.is_absolute() or not path.is_file():
        raise ValueError('HANDOFF_DB_PATH must identify an existing absolute queue path')
    worker = NotificationWorker(HandoffQueue(path), os.environ.get('HANDOFF_WEBHOOK_URL', ''),
                                os.environ.get('HANDOFF_WEBHOOK_TOKEN', ''))
    while True:
        outcome = worker.deliver_one()
        if outcome == 'idle':
            time.sleep(5)
        else:
            print(json.dumps({'event': 'handoff_notification', 'outcome': outcome}), flush=True)


if __name__ == '__main__':
    main()
