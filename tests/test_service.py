"""Unit and Integration tests for EventService (Black-box & White-box cases)."""

from datetime import datetime
import unittest

from sers.models import EventStatus, ValidationError
from sers.notification import InMemoryNotificationChannel, ReminderScheduler
from sers.repository import InMemoryEventRepository
from sers.service import EventService


class TestEventService(unittest.TestCase):
    def setUp(self) -> None:
        self.current_time = datetime(2026, 12, 12, 9, 0)
        self.repo = InMemoryEventRepository()
        self.channel = InMemoryNotificationChannel()
        self.scheduler = ReminderScheduler(self.repo, self.channel)
        self.service = EventService(
            repository=self.repo,
            scheduler=self.scheduler,
            clock=lambda: self.current_time,
        )

    def test_T1_create_event_with_valid_data(self) -> None:
        """T1: Valid event is saved in SCHEDULED status with a reminder."""
        event = self.service.create_event(
            title="Meeting",
            date_str="2026-12-15",
            time_str="10:00",
            owner_id="alice@example.com",
            location="Room 201",
            reminder_minutes_before=15,
        )
        saved = self.service.get_event(event.event_id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.title, "Meeting")
        self.assertEqual(saved.status, EventStatus.SCHEDULED)
        reminders = self.repo.get_reminders_for_event(event.event_id)
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0].trigger_time, datetime(2026, 12, 15, 9, 45))

    def test_T2_create_event_with_missing_title_fails(self) -> None:
        """T2: Missing/blank title is rejected with ValidationError."""
        with self.assertRaises(ValidationError) as ctx:
            self.service.create_event(
                title="",
                date_str="2026-12-15",
                time_str="10:00",
                owner_id="alice@example.com",
            )
        self.assertIn("title", str(ctx.exception).lower())
        self.assertEqual(len(self.service.list_events()), 0)

    def test_T4_create_event_with_invalid_date_format_fails(self) -> None:
        """T4: Malformed date input raises ValidationError."""
        with self.assertRaises(ValidationError):
            self.service.create_event(
                title="Workshop",
                date_str="15-12-2026",
                time_str="10:00",
                owner_id="alice@example.com",
            )

    def test_T5_edit_event_reschedules_reminder(self) -> None:
        """T5: Editing an event updates details and recalculates reminder time."""
        event = self.service.create_event(
            title="Standup",
            date_str="2026-12-15",
            time_str="10:00",
            owner_id="alice@example.com",
            reminder_minutes_before=10,
        )
        updated = self.service.update_event(
            event.event_id,
            title="Daily Standup",
            time_str="11:00",
            reminder_minutes_before=30,
        )
        self.assertEqual(updated.title, "Daily Standup")
        reminders = self.repo.get_reminders_for_event(event.event_id)
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0].trigger_time, datetime(2026, 12, 15, 10, 30))

    def test_T6_cancel_event_suppresses_reminder(self) -> None:
        """T6: Cancelling an event moves it to CANCELLED and removes pending reminders."""
        event = self.service.create_event(
            title="Cancelled Sync",
            date_str="2026-12-15",
            time_str="10:00",
            owner_id="alice@example.com",
            reminder_minutes_before=1,
        )
        self.service.cancel_event(event.event_id)
        self.current_time = datetime(2026, 12, 15, 9, 59)
        dispatched = self.service.check_and_send_reminders()
        self.assertEqual(len(dispatched), 0)
        self.assertEqual(len(self.channel.sent_notifications), 0)

    def test_T7_invite_participant_receives_reminder(self) -> None:
        """T7: Invited users receive reminder notifications alongside the owner."""
        event = self.service.create_event(
            title="Design Review",
            date_str="2026-12-15",
            time_str="10:00",
            owner_id="alice@example.com",
            reminder_minutes_before=5,
        )
        self.service.invite_participant(event.event_id, "bob@example.com")
        self.current_time = datetime(2026, 12, 15, 9, 55)
        self.service.check_and_send_reminders()
        recipients = [n.recipient for n in self.channel.sent_notifications]
        self.assertEqual(recipients, ["alice@example.com", "bob@example.com"])


if __name__ == "__main__":
    unittest.main()
