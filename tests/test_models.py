"""Unit tests for domain models, validation rules, and state transitions."""

from datetime import datetime
import unittest

from sers.models import Event, EventStatus, Reminder, User, ValidationError


class TestEventModel(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 12, 9, 0)

    def test_valid_event_passes_validation(self) -> None:
        event = Event(
            title="Project Demo",
            event_datetime=datetime(2026, 12, 15, 10, 0),
            owner_id="alice@example.com",
            reminder_minutes_before=15,
        )
        event.validate(reference_time=self.now)
        self.assertEqual(event.compute_reminder_time(), datetime(2026, 12, 15, 9, 45))

    def test_missing_title_raises_validation_error(self) -> None:
        event = Event(
            title="   ",
            event_datetime=datetime(2026, 12, 15, 10, 0),
            owner_id="alice@example.com",
        )
        with self.assertRaises(ValidationError):
            event.validate(reference_time=self.now)

    def test_past_event_date_raises_validation_error(self) -> None:
        event = Event(
            title="Past Meeting",
            event_datetime=datetime(2026, 12, 10, 8, 0),
            owner_id="alice@example.com",
        )
        with self.assertRaises(ValidationError):
            event.validate(reference_time=self.now)

    def test_negative_lead_time_raises_validation_error(self) -> None:
        event = Event(
            title="Bad Lead Time",
            event_datetime=datetime(2026, 12, 15, 10, 0),
            owner_id="alice@example.com",
            reminder_minutes_before=-5,
        )
        with self.assertRaises(ValidationError):
            event.validate(reference_time=self.now)

    def test_valid_lifecycle_state_transitions(self) -> None:
        event = Event(
            title="Lifecycle Check",
            event_datetime=datetime(2026, 12, 15, 10, 0),
            owner_id="alice@example.com",
        )
        self.assertEqual(event.status, EventStatus.CREATED)
        event.transition_to(EventStatus.SCHEDULED)
        event.transition_to(EventStatus.NOTIFIED)
        event.transition_to(EventStatus.COMPLETED)
        self.assertEqual(event.status, EventStatus.COMPLETED)

    def test_invalid_state_transition_raises_error(self) -> None:
        event = Event(
            title="Invalid Jump",
            event_datetime=datetime(2026, 12, 15, 10, 0),
            owner_id="alice@example.com",
        )
        with self.assertRaises(ValidationError):
            event.transition_to(EventStatus.COMPLETED)

    def test_user_validation(self) -> None:
        user = User(name="Alice", email="alice@example.com", role="User")
        user.validate()
        bad_user = User(name="Bob", email="invalid-email", role="User")
        with self.assertRaises(ValidationError):
            bad_user.validate()

    def test_reminder_due_boundary(self) -> None:
        rem = Reminder(event_id="e1", trigger_time=datetime(2026, 12, 15, 9, 59))
        self.assertFalse(rem.is_due(datetime(2026, 12, 15, 9, 58)))
        self.assertTrue(rem.is_due(datetime(2026, 12, 15, 9, 59)))


if __name__ == "__main__":
    unittest.main()
