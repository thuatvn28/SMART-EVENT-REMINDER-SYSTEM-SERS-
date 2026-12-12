"""Tests for smart SERS features: Quick Add NLP, multi-reminders, snooze,
conflict detection, recurring events, iCalendar (.ics) export, SQLite migration,
and SSE realtime browser notifications."""

from datetime import datetime
from http.server import ThreadingHTTPServer
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from sers.models import EventStatus
from sers.notification import (
    InMemoryNotificationChannel,
    RealtimeEventBus,
    ReminderScheduler,
)
from sers.repository import InMemoryEventRepository, SQLiteEventRepository
from sers.server import INDEX_HTML, create_handler
from sers.service import EventService
from sers.smart import parse_quick_add

_OPENER = build_opener(ProxyHandler({}))


class TestQuickAddParser(unittest.TestCase):
    def test_vietnamese_full_sentence(self) -> None:
        now = datetime(2026, 12, 12, 10, 0)  # Saturday
        parsed = parse_quick_add(
            "Họp nhóm ngày mai 14:30 ở phòng 302 nhắc trước 1h 15p trong 90p lặp hàng tuần #Work !high",
            now=now,
        )
        self.assertEqual(parsed["title"], "Họp nhóm")
        self.assertEqual(parsed["date"], "2026-12-13")
        self.assertEqual(parsed["time"], "14:30")
        self.assertEqual(parsed["location"], "phòng 302")
        self.assertEqual(parsed["reminder_offsets"], [60, 15])
        self.assertEqual(parsed["duration_minutes"], 90)
        self.assertEqual(parsed["recurrence"], "WEEKLY")
        self.assertEqual(parsed["category"], "Work")
        self.assertEqual(parsed["priority"], "HIGH")

    def test_english_and_explicit_date(self) -> None:
        now = datetime(2026, 12, 12, 10, 0)
        parsed = parse_quick_add(
            "Dentist appointment 20/12 9h15 at City Clinic remind 30m #Personal !low",
            now=now,
        )
        self.assertEqual(parsed["title"], "Dentist appointment")
        self.assertEqual(parsed["date"], "2026-12-20")
        self.assertEqual(parsed["time"], "09:15")
        self.assertEqual(parsed["location"], "City Clinic")
        self.assertEqual(parsed["reminder_offsets"], [30])
        self.assertEqual(parsed["category"], "Personal")
        self.assertEqual(parsed["priority"], "LOW")


class TestSmartServiceFeatures(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 15, 8, 0)
        self.repo = InMemoryEventRepository()
        self.channel = InMemoryNotificationChannel()
        self.bus = RealtimeEventBus()
        self.scheduler = ReminderScheduler(self.repo, self.channel, event_bus=self.bus)
        self.service = EventService(self.repo, self.scheduler, clock=lambda: self.now)

    def test_multiple_reminders_and_snooze(self) -> None:
        q = self.bus.subscribe()
        ev = self.service.create_event(
            "Launch", "2026-12-15", "10:00", "alice@example.com",
            reminder_offsets=[60, 15],
        )
        self.assertEqual(len(self.repo.get_reminders_for_event(ev.event_id)), 2)

        # 09:00 -> 60m reminder fires
        self.now = datetime(2026, 12, 15, 9, 0)
        self.assertEqual(len(self.service.check_and_send_reminders()), 1)
        self.assertEqual(self.service.get_event(ev.event_id).status, EventStatus.NOTIFIED)
        live_msg = q.get_nowait()
        self.assertEqual(live_msg["type"], "reminder")
        self.assertEqual(live_msg["data"]["title"], "Launch")

        # 09:45 -> 15m reminder also fires even though status is already NOTIFIED
        self.now = datetime(2026, 12, 15, 9, 45)
        self.assertEqual(len(self.service.check_and_send_reminders()), 1)

        # Snooze +10m at 09:45 -> fires at 09:55
        self.service.snooze_event(ev.event_id, minutes=10)
        self.now = datetime(2026, 12, 15, 9, 54)
        self.assertEqual(len(self.service.check_and_send_reminders()), 0)
        self.now = datetime(2026, 12, 15, 9, 55)
        self.assertEqual(len(self.service.check_and_send_reminders()), 1)
        self.assertEqual(len(self.channel.sent_notifications), 3)
        self.bus.unsubscribe(q)

    def test_conflict_detection(self) -> None:
        e1 = self.service.create_event(
            "Meeting A", "2026-12-15", "10:00", "alice@example.com", duration_minutes=60
        )
        e2 = self.service.create_event(
            "Meeting B", "2026-12-15", "10:30", "alice@example.com", duration_minutes=30
        )
        e3 = self.service.create_event(
            "Meeting C", "2026-12-15", "11:00", "alice@example.com", duration_minutes=30
        )
        self.assertEqual([c.event_id for c in self.service.find_conflicts(e2)], [e1.event_id])
        self.assertEqual(self.service.find_conflicts(e3), [])

    def test_recurring_event_spawns_next_on_complete(self) -> None:
        ev = self.service.create_event(
            "Weekly Sync", "2026-12-15", "10:00", "alice@example.com",
            recurrence="WEEKLY", reminder_minutes_before=15, priority="HIGH", category="Work",
        )
        self.now = datetime(2026, 12, 15, 9, 45)
        self.service.check_and_send_reminders()
        completed, next_ev = self.service.complete_event_with_next(ev.event_id)
        self.assertEqual(completed.status, EventStatus.COMPLETED)
        self.assertIsNotNone(next_ev)
        self.assertEqual(next_ev.event_datetime, datetime(2026, 12, 22, 10, 0))
        self.assertEqual(next_ev.status, EventStatus.SCHEDULED)
        self.assertEqual(next_ev.priority, "HIGH")
        self.assertEqual(next_ev.category, "Work")

    def test_ics_export(self) -> None:
        ev = self.service.create_event(
            "Standup", "2026-12-15", "10:00", "alice@example.com",
            location="Room 1", recurrence="DAILY", reminder_offsets=[30, 5],
        )
        ics = self.service.export_ics(ev.event_id)
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("SUMMARY:Standup", ics)
        self.assertIn("RRULE:FREQ=DAILY", ics)
        self.assertIn("TRIGGER:-PT30M", ics)
        self.assertIn("TRIGGER:-PT5M", ics)

    def test_sqlite_legacy_schema_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "legacy.db")
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE events (
                    event_id TEXT PRIMARY KEY, title TEXT NOT NULL,
                    description TEXT NOT NULL, event_datetime TEXT NOT NULL,
                    location TEXT NOT NULL, owner_id TEXT NOT NULL,
                    reminder_minutes_before INTEGER NOT NULL, status TEXT NOT NULL,
                    invitees_json TEXT NOT NULL, created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("old1", "Legacy Event", "", "2026-12-20T10:00:00", "", "a@b.c",
                 15, "SCHEDULED", "[]", "2026-12-12T08:00:00"),
            )
            conn.commit()
            conn.close()

            repo = SQLiteEventRepository(db_path)
            loaded = repo.get_event("old1")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.title, "Legacy Event")
            self.assertEqual(loaded.duration_minutes, 60)
            self.assertEqual(loaded.priority, "MEDIUM")
            self.assertEqual(loaded.reminder_offsets, [15])


class TestSmartRestApi(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 15, 9, 0)
        repo = InMemoryEventRepository()
        self.bus = RealtimeEventBus()
        self.service = EventService(
            repo,
            ReminderScheduler(repo, InMemoryNotificationChannel(), event_bus=self.bus),
            clock=lambda: self.now,
        )
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), create_handler(self.service, event_bus=self.bus)
        )
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def call_json(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, method=method,
                      headers={"Content-Type": "application/json"})
        try:
            with _OPENER.open(req, timeout=5) as res:
                return res.status, json.loads(res.read())
        except HTTPError as err:
            return err.code, json.loads(err.read())

    def test_quick_add_conflict_snooze_and_ics_endpoints(self) -> None:
        status, data = self.call_json("POST", "/api/events/quick-add", {
            "text": "Họp dự án ngày mai 10:00 ở Zoom nhắc trước 30p #Work !high",
            "owner_id": "alice@example.com",
        })
        self.assertEqual(status, 201)
        eid = data["event"]["event_id"]
        self.assertEqual(data["event"]["priority"], "HIGH")
        self.assertEqual(data["conflicts"], [])

        # Second overlapping event triggers conflict warning
        status, data2 = self.call_json("POST", "/api/events", {
            "title": "Overlap", "date": "2026-12-16", "time": "10:30",
            "owner_id": "alice@example.com", "duration_minutes": 30,
        })
        self.assertEqual(status, 201)
        self.assertEqual(len(data2["conflicts"]), 1)

        # Snooze endpoint
        status, snz = self.call_json("POST", f"/api/events/{eid}/snooze", {"minutes": 10})
        self.assertEqual(status, 200)
        self.assertEqual(snz["snooze_minutes"], 10)

        # ICS export endpoint
        with _OPENER.open(self.base + f"/api/events/{eid}/ics", timeout=5) as res:
            self.assertEqual(res.status, 200)
            ics_body = res.read().decode("utf-8")
            self.assertIn("BEGIN:VCALENDAR", ics_body)
            self.assertIn("Họp dự án", ics_body)

        # Health check endpoint (for Render)
        status, health = self.call_json("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        # UI contains SSE stream, Calendar View, Quick Add, Dark Mode
        self.assertIn("EventSource('/api/stream')", INDEX_HTML)
        self.assertIn("renderCalendar", INDEX_HTML)
        self.assertIn("toggleTheme", INDEX_HTML)


if __name__ == "__main__":
    unittest.main()
