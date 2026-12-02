"""Durable local support queue; only server-side code may write tickets."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .agent import Reply


class HandoffQueue:
    def __init__(self, path: Path) -> None:
        if path.is_symlink():
            raise ValueError("Handoff database must not be a symlink")
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Set restrictive permissions before SQLite creates journals or writes records.
        descriptor = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descriptor)
        os.chmod(self.path, 0o600)
        with sqlite3.connect(self.path, timeout=5) as db:
            # Serialize schema inspection and migration across server/worker startup.
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS handoffs ("
                       "id TEXT PRIMARY KEY, created_at TEXT NOT NULL, "
                       "reason TEXT NOT NULL, question TEXT NOT NULL, "
                       "order_id TEXT, sources TEXT NOT NULL, state TEXT NOT NULL, "
                       "customer_id TEXT)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(handoffs)")}
            if "customer_id" not in columns:
                db.execute("ALTER TABLE handoffs ADD COLUMN customer_id TEXT")
            for name in ("assigned_to", "resolved_at", "resolution"):
                if name not in columns:
                    db.execute(f"ALTER TABLE handoffs ADD COLUMN {name} TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS handoff_deliveries ("
                       "ticket_id TEXT PRIMARY KEY, attempts INTEGER NOT NULL DEFAULT 0, "
                       "next_attempt REAL NOT NULL DEFAULT 0, lease TEXT, delivered_at TEXT)")
            db.execute("INSERT OR IGNORE INTO handoff_deliveries (ticket_id) SELECT id FROM handoffs")
            db.commit()
        os.chmod(self.path, 0o600)

    def enqueue(self, reply: Reply, customer_id: str | None = None) -> str:
        if reply.outcome != "handoff" or not reply.handoff:
            raise ValueError("Only handoff replies can be queued")
        ticket_id = uuid.uuid4().hex
        item = reply.handoff
        with sqlite3.connect(self.path, timeout=5) as db:
            db.execute("INSERT INTO handoffs "
                       "(id, created_at, reason, question, order_id, sources, state, customer_id) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (ticket_id, datetime.now(timezone.utc).isoformat(), reply.reason,
                        item["question"], item["order_id"],
                        json.dumps(reply.sources), "open", customer_id))
            db.execute("INSERT INTO handoff_deliveries (ticket_id) VALUES (?)", (ticket_id,))
            db.commit()
        return ticket_id

    def list_open(self) -> list[dict]:
        with sqlite3.connect(self.path, timeout=5) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM handoffs WHERE state = 'open' "
                              "ORDER BY created_at, id").fetchall()
        return [{**dict(row), "sources": json.loads(row["sources"])} for row in rows]

    def assign(self, ticket_id: str, owner: str) -> bool:
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 128:
            raise ValueError("Owner must be 1 to 128 nonblank characters")
        with sqlite3.connect(self.path, timeout=5) as db:
            cursor = db.execute(
                "UPDATE handoffs SET assigned_to = ? WHERE id = ? AND state = 'open'",
                (owner.strip(), ticket_id))
        return cursor.rowcount == 1

    def close(self, ticket_id: str, resolution: str | None = None) -> bool:
        if resolution is not None and (not isinstance(resolution, str) or
                                       not resolution.strip() or len(resolution) > 4000):
            raise ValueError("Resolution must be 1 to 4000 nonblank characters")
        with sqlite3.connect(self.path, timeout=5) as db:
            cursor = db.execute(
                "UPDATE handoffs SET state = 'closed', resolved_at = ?, resolution = ? "
                "WHERE id = ? AND state = 'open'",
                (datetime.now(timezone.utc).isoformat(), resolution, ticket_id))
        return cursor.rowcount == 1

    def get(self, ticket_id: str) -> dict | None:
        with sqlite3.connect(self.path, timeout=5) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM handoffs WHERE id = ?", (ticket_id,)).fetchone()
        return {**dict(row), "sources": json.loads(row["sources"])} if row else None

    def backup(self, destination: Path) -> None:
        """Create a consistent private snapshot, refusing to overwrite any file."""
        destination = destination.absolute()
        # Exclusive creation prevents accidentally overwriting a live database.
        descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(descriptor)
        try:
            with sqlite3.connect(self.path, timeout=5) as source:
                with sqlite3.connect(destination, timeout=5) as target:
                    source.backup(target)
                    if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise RuntimeError("Backup integrity check failed")
        except Exception:
            destination.unlink()
            raise

    def ready(self) -> bool:
        try:
            with sqlite3.connect(self.path, timeout=2) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("SELECT 1 FROM handoffs LIMIT 1").fetchone()
                db.rollback()
            return True
        except sqlite3.Error:
            return False
