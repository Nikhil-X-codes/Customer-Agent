import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from support_agent.agent import Reply
from support_agent.handoff import HandoffQueue
from support_agent.notifications import NotificationWorker


class NotificationTests(unittest.TestCase):
    def test_failure_retry_success_and_no_repeat(self):
        with tempfile.TemporaryDirectory() as directory:
            queue = HandoffQueue(Path(directory) / 'queue.db')
            ticket = queue.enqueue(Reply('handoff', 'Review', 'unknown', [],
                                        {'question': 'Review this', 'order_id': None}))
            worker = NotificationWorker(queue, 'https://tickets.example/receive', 'test-token')
            opener = MagicMock()
            opener.open.side_effect = OSError('unavailable')
            with patch('support_agent.notifications.build_opener', return_value=opener):
                self.assertEqual(worker.deliver_one(), 'retry_scheduled')
                self.assertEqual(worker.deliver_one(), 'idle')
                self.assertEqual(opener.open.call_count, 1)
                with sqlite3.connect(queue.path) as db:
                    db.execute('UPDATE handoff_deliveries SET next_attempt = 0')
                opener.open.side_effect = None
                opener.open.return_value.__enter__.return_value.status = 204
                self.assertEqual(worker.deliver_one(), 'delivered')
                self.assertEqual(worker.deliver_one(), 'idle')
                request = opener.open.call_args.args[0]
                self.assertEqual(request.get_header('Idempotency-key'), ticket)
            self.assertEqual(queue.get(ticket)['state'], 'open')

    def test_lease_recovery_and_redirect_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            queue = HandoffQueue(Path(directory) / 'queue.db')
            queue.enqueue(Reply('handoff', 'Review', 'unknown', [],
                                {'question': 'Review this', 'order_id': None}))
            with sqlite3.connect(queue.path) as db:
                db.execute("UPDATE handoff_deliveries SET lease = 'old', next_attempt = 0")
            worker = NotificationWorker(queue, 'https://tickets.example/receive', 'test-token')
            opener = MagicMock()
            opener.open.return_value.__enter__.return_value.status = 302
            with patch('support_agent.notifications.build_opener', return_value=opener):
                self.assertEqual(worker.deliver_one(), 'retry_scheduled')
            with sqlite3.connect(queue.path) as db:
                row = db.execute('SELECT lease, delivered_at, attempts FROM handoff_deliveries').fetchone()
                self.assertEqual(row, (None, None, 1))
            for url in ('http://tickets.example', 'https://user:password@tickets.example',
                        'https://tickets.example?token=secret'):
                with self.assertRaises(ValueError):
                    NotificationWorker(queue, url, 'test-token')
