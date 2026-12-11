"""Tests for the Sprint 2 additions: notification audit log, background
reminder scheduler, and the extended REST API / Web UI."""

from datetime import datetime
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

# Talk to the local test server directly, ignoring any HTTP(S)_PROXY settings.
_OPENER = build_opener(ProxyHandler({}))

from sers.models import EventStatus
from sers.notification import (
    BackgroundReminderWorker,
    InMemoryNotificationChannel,
    ReminderScheduler,
)
from sers.repository import InMemoryEventRepository, SQLiteEventRepository
from sers.server import INDEX_HTML, create_handler
from sers.service import EventService


class TestNotificationLog(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "log.db")
        self.now = datetime(2026, 12, 15, 9, 0)
        self.repo = SQLiteEventRepository(self.db_path)
        self.service = EventService(
            self.repo,
            ReminderScheduler(self.repo, InMemoryNotificationChannel()),
            clock=lambda: self.now,
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_T9_delivery_log_persisted_per_recipient(self) -> None:
        """T9: Every delivered reminder is logged per recipient and survives restart."""
        event = self.service.create_event(
            "Demo Day", "2026-12-15", "10:00", "alice@example.com", reminder_minutes_before=5
        )
        self.service.invite_participant(event.event_id, "bob@example.com")
        self.assertEqual(self.service.list_notifications(), [])

        self.now = datetime(2026, 12, 15, 9, 55)
        self.service.check_and_send_reminders()

        reopened = SQLiteEventRepository(self.db_path)
        records = reopened.list_notifications(event_id=event.event_id)
        self.assertEqual(
            sorted(r.recipient for r in records), ["alice@example.com", "bob@example.com"]
        )
        self.assertTrue(all(r.channel == "memory" for r in records))
        self.assertTrue(all("Demo Day" in r.message for r in records))
        self.assertEqual(records[0].sent_at, datetime(2026, 12, 15, 9, 55))


class TestBackgroundReminderWorker(unittest.TestCase):
    def test_T10_worker_dispatches_due_reminder_automatically(self) -> None:
        """T10: The background worker sends a due reminder with no manual trigger."""
        now = [datetime(2026, 12, 15, 9, 0)]
        repo = InMemoryEventRepository()
        channel = InMemoryNotificationChannel()
        service = EventService(repo, ReminderScheduler(repo, channel), clock=lambda: now[0])
        event = service.create_event(
            "Auto Reminder", "2026-12-15", "10:00", "alice@example.com", reminder_minutes_before=1
        )

        worker = BackgroundReminderWorker(service.check_and_send_reminders, interval_seconds=0.05)
        worker.start()
        try:
            self.assertTrue(worker.is_running)
            now[0] = datetime(2026, 12, 15, 9, 59)  # clock reaches trigger_time
            deadline = time.time() + 3
            while not channel.sent_notifications and time.time() < deadline:
                time.sleep(0.02)
        finally:
            worker.stop()

        self.assertFalse(worker.is_running)
        self.assertEqual(len(channel.sent_notifications), 1)  # sent exactly once
        self.assertEqual(service.get_event(event.event_id).status, EventStatus.NOTIFIED)
        self.assertGreaterEqual(worker.run_count, 2)

    def test_worker_survives_errors_and_rejects_bad_interval(self) -> None:
        calls = []

        def flaky_tick() -> None:
            calls.append(1)
            raise RuntimeError("boom")

        worker = BackgroundReminderWorker(flaky_tick, interval_seconds=0.02)
        with self.assertLogs("sers.notification", level="ERROR"):
            worker.start()
            time.sleep(0.15)
            worker.stop()
        self.assertGreaterEqual(len(calls), 2)
        with self.assertRaises(ValueError):
            BackgroundReminderWorker(flaky_tick, interval_seconds=0)

    def test_concurrent_checks_never_double_send(self) -> None:
        repo = InMemoryEventRepository()
        channel = InMemoryNotificationChannel()
        now = datetime(2026, 12, 15, 9, 0)
        service = EventService(repo, ReminderScheduler(repo, channel), clock=lambda: now)
        service.create_event("Race", "2026-12-15", "10:00", "a@x.io", reminder_minutes_before=60)
        threads = [threading.Thread(target=service.check_and_send_reminders) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(channel.sent_notifications), 1)


class TestRestApi(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 15, 9, 0)
        repo = InMemoryEventRepository()
        self.service = EventService(
            repo, ReminderScheduler(repo, InMemoryNotificationChannel()), clock=lambda: self.now
        )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(self.service))
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, method=method,
                      headers={"Content-Type": "application/json"})
        try:
            with _OPENER.open(req, timeout=5) as res:
                return res.status, json.loads(res.read())
        except HTTPError as err:
            return err.code, json.loads(err.read())

    def test_T11_full_event_lifecycle_over_rest_api(self) -> None:
        """T11: Create -> edit -> invite -> notify -> complete -> log via REST."""
        status, data = self.call("POST", "/api/events", {
            "title": "API Review", "date": "2026-12-15", "time": "10:00",
            "owner_id": "alice@example.com", "reminder_minutes_before": 10,
        })
        self.assertEqual(status, 201)
        eid = data["event"]["event_id"]

        status, data = self.call("PUT", f"/api/events/{eid}",
                                 {"time": "11:00", "reminder_minutes_before": 30})
        self.assertEqual(status, 200)
        self.assertEqual(data["event"]["time"], "11:00")

        status, data = self.call("POST", f"/api/events/{eid}/invite", {"email": "Bob@Example.com"})
        self.assertEqual(status, 200)
        self.assertEqual(data["event"]["invitees"], ["bob@example.com"])

        self.now = datetime(2026, 12, 15, 10, 30)
        status, data = self.call("POST", "/api/reminders/check")
        self.assertEqual(data["dispatched"], 1)

        status, data = self.call("POST", f"/api/events/{eid}/complete")
        self.assertEqual(status, 200)
        self.assertEqual(data["event"]["status"], "COMPLETED")

        status, data = self.call("GET", f"/api/notifications?event_id={eid}")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["notifications"]), 2)

        status, data = self.call("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertFalse(data["scheduler_running"])

    def test_api_error_handling(self) -> None:
        status, data = self.call("POST", "/api/events", {"title": "", "date": "2026-12-15", "time": "10:00"})
        self.assertEqual(status, 400)
        self.assertIn("title", data["error"].lower())
        status, _ = self.call("PUT", "/api/events/missing", {"title": "x"})
        self.assertEqual(status, 404)
        status, _ = self.call("POST", "/api/events/missing/complete")
        self.assertEqual(status, 404)

    def test_web_ui_escapes_user_content(self) -> None:
        """XSS fix: the UI escapes user data and avoids inline onclick with IDs."""
        self.assertIn("function esc(", INDEX_HTML)
        self.assertIn("${esc(e.title)}", INDEX_HTML)
        self.assertNotIn("onclick=\"cancelEvent('", INDEX_HTML)


if __name__ == "__main__":
    unittest.main()
