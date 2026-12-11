"""System tests covering end-to-end reminder delivery and SQLite persistence."""

from datetime import datetime
import os
import tempfile
import unittest

from sers.models import EventStatus
from sers.notification import InMemoryNotificationChannel, ReminderScheduler
from sers.repository import SQLiteEventRepository
from sers.service import EventService


class TestReminderSystem(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_sers.db")
        self.current_time = datetime(2026, 12, 15, 9, 0)
        self.repo = SQLiteEventRepository(db_path=self.db_path)
        self.channel = InMemoryNotificationChannel()
        self.scheduler = ReminderScheduler(self.repo, self.channel)
        self.service = EventService(
            repository=self.repo,
            scheduler=self.scheduler,
            clock=lambda: self.current_time,
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_T3_reminder_delivery_triggers_at_exact_lead_time(self) -> None:
        """T3: Event at 10:00 with 1-min lead triggers notification at 09:59."""
        event = self.service.create_event(
            title="Final Presentation",
            date_str="2026-12-15",
            time_str="10:00",
            owner_id="student@university.edu",
            location="Auditorium A",
            reminder_minutes_before=1,
        )

        # At 09:58 -> not yet due
        self.current_time = datetime(2026, 12, 15, 9, 58)
        self.assertEqual(len(self.service.check_and_send_reminders()), 0)

        # At 09:59 -> due and delivered
        self.current_time = datetime(2026, 12, 15, 9, 59)
        dispatched = self.service.check_and_send_reminders()
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(len(self.channel.sent_notifications), 1)
        self.assertIn("Final Presentation", self.channel.sent_notifications[0].message)

        # Event transitions to NOTIFIED, and re-checking does not double-send
        refreshed = self.service.get_event(event.event_id)
        self.assertEqual(refreshed.status, EventStatus.NOTIFIED)
        self.assertEqual(len(self.service.check_and_send_reminders()), 0)

        # Complete event lifecycle
        completed = self.service.complete_event(event.event_id)
        self.assertEqual(completed.status, EventStatus.COMPLETED)

    def test_T8_sqlite_persistence_across_service_restarts(self) -> None:
        """T8: Events and reminders survive repository/service restart."""
        created = self.service.create_event(
            title="Sprint Retrospective",
            date_str="2026-12-16",
            time_str="14:00",
            owner_id="scrum@team.io",
        )
        # Re-open SQLite repository from disk
        reopened_repo = SQLiteEventRepository(db_path=self.db_path)
        reopened_service = EventService(
            reopened_repo,
            ReminderScheduler(reopened_repo, self.channel),
            clock=lambda: self.current_time,
        )
        loaded = reopened_service.get_event(created.event_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.title, "Sprint Retrospective")
        self.assertEqual(loaded.status, EventStatus.SCHEDULED)


if __name__ == "__main__":
    unittest.main()
