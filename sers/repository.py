"""Data Access Layer (Repositories) for SERS.

Provides an abstract EventRepository interface with both an InMemoryEventRepository
(fast unit testing) and a SQLiteEventRepository (persistent storage).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import contextmanager
from datetime import datetime
import json
import sqlite3
from typing import Dict, Iterator, List, Optional

from .models import Event, EventStatus, NotificationRecord, Reminder


class EventRepository(ABC):
    """Abstract repository interface decoupling business logic from storage."""

    @abstractmethod
    def save_event(self, event: Event) -> Event:
        """Insert or update an event."""

    @abstractmethod
    def get_event(self, event_id: str) -> Optional[Event]:
        """Retrieve an event by ID, or None if not found."""

    @abstractmethod
    def list_events(self, owner_id: Optional[str] = None) -> List[Event]:
        """List all events, optionally filtered by owner_id."""

    @abstractmethod
    def delete_event(self, event_id: str) -> bool:
        """Delete an event and its reminders. Return True if deleted."""

    @abstractmethod
    def save_reminder(self, reminder: Reminder) -> Reminder:
        """Insert or update a reminder."""

    @abstractmethod
    def get_reminders_for_event(self, event_id: str) -> List[Reminder]:
        """Return all reminders associated with an event."""

    @abstractmethod
    def list_pending_reminders(self) -> List[Reminder]:
        """Return all unsent reminders."""

    @abstractmethod
    def delete_reminders_for_event(self, event_id: str) -> None:
        """Delete all reminders associated with an event."""

    @abstractmethod
    def save_notification(self, record: NotificationRecord) -> NotificationRecord:
        """Append a delivered-notification entry to the audit log."""

    @abstractmethod
    def list_notifications(
        self, event_id: Optional[str] = None, limit: int = 100
    ) -> List[NotificationRecord]:
        """Return audit-log entries, newest first, optionally for one event."""


class InMemoryEventRepository(EventRepository):
    """In-memory repository implementation for lightweight runs and unit tests."""

    def __init__(self) -> None:
        self._events: Dict[str, Event] = {}
        self._reminders: Dict[str, Reminder] = {}
        self._notifications: List[NotificationRecord] = []

    def save_event(self, event: Event) -> Event:
        self._events[event.event_id] = event
        return event

    def get_event(self, event_id: str) -> Optional[Event]:
        return self._events.get(event_id)

    def list_events(self, owner_id: Optional[str] = None) -> List[Event]:
        events = list(self._events.values())
        if owner_id is not None:
            events = [e for e in events if e.owner_id == owner_id]
        return sorted(events, key=lambda e: e.event_datetime)

    def delete_event(self, event_id: str) -> bool:
        existed = event_id in self._events
        self._events.pop(event_id, None)
        self.delete_reminders_for_event(event_id)
        return existed

    def save_reminder(self, reminder: Reminder) -> Reminder:
        self._reminders[reminder.reminder_id] = reminder
        return reminder

    def get_reminders_for_event(self, event_id: str) -> List[Reminder]:
        return [r for r in self._reminders.values() if r.event_id == event_id]

    def list_pending_reminders(self) -> List[Reminder]:
        return [r for r in self._reminders.values() if not r.sent]

    def delete_reminders_for_event(self, event_id: str) -> None:
        to_remove = [
            rid for rid, rem in self._reminders.items() if rem.event_id == event_id
        ]
        for rid in to_remove:
            del self._reminders[rid]

    def save_notification(self, record: NotificationRecord) -> NotificationRecord:
        self._notifications.append(record)
        return record

    def list_notifications(
        self, event_id: Optional[str] = None, limit: int = 100
    ) -> List[NotificationRecord]:
        records = [
            r for r in self._notifications if event_id is None or r.event_id == event_id
        ]
        records.sort(key=lambda r: r.sent_at, reverse=True)
        return records[:limit]


class SQLiteEventRepository(EventRepository):
    """Persistent SQLite repository implementation."""

    def __init__(self, db_path: str = "sers.db") -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    event_datetime TEXT NOT NULL,
                    location TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    reminder_minutes_before INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    invitees_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL DEFAULT 60,
                    priority TEXT NOT NULL DEFAULT 'MEDIUM',
                    category TEXT NOT NULL DEFAULT 'General',
                    recurrence TEXT NOT NULL DEFAULT 'NONE',
                    reminder_offsets_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    reminder_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    trigger_time TEXT NOT NULL,
                    lead_minutes INTEGER NOT NULL,
                    sent INTEGER NOT NULL,
                    sent_at TEXT
                );
                CREATE TABLE IF NOT EXISTS notification_log (
                    record_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    message TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    sent_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for databases created before the smart-features update.
            existing_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(events)").fetchall()
            }
            migrations = [
                ("duration_minutes", "INTEGER NOT NULL DEFAULT 60"),
                ("priority", "TEXT NOT NULL DEFAULT 'MEDIUM'"),
                ("category", "TEXT NOT NULL DEFAULT 'General'"),
                ("recurrence", "TEXT NOT NULL DEFAULT 'NONE'"),
                ("reminder_offsets_json", "TEXT NOT NULL DEFAULT '[]'"),
            ]
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(
                        f"ALTER TABLE events ADD COLUMN {col_name} {col_def}"
                    )

    def _row_to_event(self, row: sqlite3.Row) -> Event:
        keys = set(row.keys())
        raw_offsets = row["reminder_offsets_json"] if "reminder_offsets_json" in keys else "[]"
        offsets = json.loads(raw_offsets) if raw_offsets else []
        return Event(
            event_id=row["event_id"],
            title=row["title"],
            description=row["description"],
            event_datetime=datetime.fromisoformat(row["event_datetime"]),
            location=row["location"],
            owner_id=row["owner_id"],
            reminder_minutes_before=row["reminder_minutes_before"],
            status=EventStatus(row["status"]),
            invitees=json.loads(row["invitees_json"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            duration_minutes=row["duration_minutes"] if "duration_minutes" in keys else 60,
            priority=row["priority"] if "priority" in keys else "MEDIUM",
            category=row["category"] if "category" in keys else "General",
            recurrence=row["recurrence"] if "recurrence" in keys else "NONE",
            reminder_offsets=offsets,
        )

    def _row_to_reminder(self, row: sqlite3.Row) -> Reminder:
        return Reminder(
            reminder_id=row["reminder_id"],
            event_id=row["event_id"],
            trigger_time=datetime.fromisoformat(row["trigger_time"]),
            lead_minutes=row["lead_minutes"],
            sent=bool(row["sent"]),
            sent_at=datetime.fromisoformat(row["sent_at"]) if row["sent_at"] else None,
        )

    def save_event(self, event: Event) -> Event:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO events (
                    event_id, title, description, event_datetime, location,
                    owner_id, reminder_minutes_before, status, invitees_json, created_at,
                    duration_minutes, priority, category, recurrence, reminder_offsets_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.title,
                    event.description,
                    event.event_datetime.isoformat(),
                    event.location,
                    event.owner_id,
                    event.reminder_minutes_before,
                    event.status.value,
                    json.dumps(event.invitees),
                    event.created_at.isoformat(),
                    event.duration_minutes,
                    event.priority,
                    event.category,
                    event.recurrence,
                    json.dumps(event.reminder_offsets),
                ),
            )
        return event

    def get_event(self, event_id: str) -> Optional[Event]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
        return self._row_to_event(row) if row else None

    def list_events(self, owner_id: Optional[str] = None) -> List[Event]:
        with self._connect() as conn:
            if owner_id is not None:
                rows = conn.execute(
                    "SELECT * FROM events WHERE owner_id = ? ORDER BY event_datetime ASC",
                    (owner_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events ORDER BY event_datetime ASC"
                ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def delete_event(self, event_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM events WHERE event_id = ?", (event_id,)
            )
            conn.execute("DELETE FROM reminders WHERE event_id = ?", (event_id,))
        return cursor.rowcount > 0

    def save_reminder(self, reminder: Reminder) -> Reminder:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO reminders (
                    reminder_id, event_id, trigger_time, lead_minutes, sent, sent_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    reminder.reminder_id,
                    reminder.event_id,
                    reminder.trigger_time.isoformat(),
                    reminder.lead_minutes,
                    int(reminder.sent),
                    reminder.sent_at.isoformat() if reminder.sent_at else None,
                ),
            )
        return reminder

    def get_reminders_for_event(self, event_id: str) -> List[Reminder]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE event_id = ?", (event_id,)
            ).fetchall()
        return [self._row_to_reminder(row) for row in rows]

    def list_pending_reminders(self) -> List[Reminder]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE sent = 0"
            ).fetchall()
        return [self._row_to_reminder(row) for row in rows]

    def delete_reminders_for_event(self, event_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM reminders WHERE event_id = ?", (event_id,))

    def save_notification(self, record: NotificationRecord) -> NotificationRecord:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO notification_log (
                    record_id, event_id, recipient, message, channel, sent_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.record_id,
                    record.event_id,
                    record.recipient,
                    record.message,
                    record.channel,
                    record.sent_at.isoformat(),
                ),
            )
        return record

    def list_notifications(
        self, event_id: Optional[str] = None, limit: int = 100
    ) -> List[NotificationRecord]:
        query = "SELECT * FROM notification_log"
        params: tuple = ()
        if event_id is not None:
            query += " WHERE event_id = ?"
            params = (event_id,)
        query += " ORDER BY sent_at DESC LIMIT ?"
        params = params + (int(limit),)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            NotificationRecord(
                record_id=row["record_id"],
                event_id=row["event_id"],
                recipient=row["recipient"],
                message=row["message"],
                channel=row["channel"],
                sent_at=datetime.fromisoformat(row["sent_at"]),
            )
            for row in rows
        ]
