import sqlite3
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

from support_agent.agent import Reply
from support_agent.handoff import HandoffQueue


class HandoffOperationsTests(unittest.TestCase):
    def test_concurrent_initialization(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'shared.db'
            with ThreadPoolExecutor(max_workers=8) as pool:
                queues = list(pool.map(lambda _: HandoffQueue(path), range(16)))
            self.assertTrue(all(queue.ready() for queue in queues))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_assignment_resolution_and_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            queue = HandoffQueue(root / 'tickets.db')
            reply = Reply('handoff', 'Review required', 'source_unavailable', [],
                          {'question': 'Check shipment', 'order_id': None})
            ticket = queue.enqueue(reply, 'staff')
            self.assertTrue(queue.assign(ticket, 'operations'))
            self.assertTrue(queue.close(ticket, 'Verified with warehouse'))
            self.assertFalse(queue.assign(ticket, 'another-owner'))
            self.assertFalse(queue.close(ticket, 'Duplicate close'))
            item = queue.get(ticket)
            self.assertEqual(item['assigned_to'], 'operations')
            self.assertEqual(item['resolution'], 'Verified with warehouse')
            self.assertIsNotNone(item['resolved_at'])
            snapshot = root / 'backup.db'
            queue.backup(snapshot)
            restored = HandoffQueue(snapshot)
            self.assertEqual(restored.get(ticket), item)
            with self.assertRaises(FileExistsError):
                queue.backup(snapshot)
            with self.assertRaises(FileExistsError):
                queue.backup(queue.path)
            self.assertEqual(snapshot.stat().st_mode & 0o777, 0o600)

    def test_existing_database_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'legacy.db'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE handoffs (id TEXT PRIMARY KEY, created_at TEXT, '
                           'reason TEXT, question TEXT, order_id TEXT, sources TEXT, state TEXT)')
                db.execute("INSERT INTO handoffs VALUES ('existing', 'date', 'reason', "
                           "'question', NULL, '[]', 'open')")
            queue = HandoffQueue(path)
            self.assertTrue(queue.assign('existing', 'team'))
            self.assertTrue(queue.close('existing'))
            self.assertIsNone(queue.get('existing')['customer_id'])
            self.assertIsNone(queue.get('missing'))
            with self.assertRaises(ValueError):
                queue.assign('existing', ' ')
