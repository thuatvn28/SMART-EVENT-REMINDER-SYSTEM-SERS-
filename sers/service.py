"""Application / Service Layer for SERS.

Coordinates event CRUD operations, lifecycle transitions, participant invites,
and reminder scheduling while enforcing domain rules.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, List, Optional

from .models import Event, EventStatus, NotificationRecord, Reminder, ValidationError
from .notification import ReminderScheduler
from .repository import EventRepository


class EventService:
    """Primary application service handling all event use cases."""

    def __init__(
        self,
        repository: EventRepository,
        scheduler: ReminderScheduler,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.repository = repository
        self.scheduler = scheduler
        self.clock = clock

    def create_event(
        self,
        title: str,
        date_str: str,
        time_str: str,
        owner_id: str,
        description: str = "",
        location: str = "",
        reminder_minutes_before: int = 15,
    ) -> Event:
        """Validate input, persist a new event, and schedule its reminder."""
        event_dt = self._parse_datetime(date_str, time_str)
        event = Event(
            title=title.strip() if isinstance(title, str) else "",
            description=description.strip(),
            event_datetime=event_dt,
            location=location.strip(),
            owner_id=owner_id,
            reminder_minutes_before=reminder_minutes_before,
            status=EventStatus.CREATED,
            created_at=self.clock(),
        )
        event.validate(reference_time=self.clock())

        # Transition from CREATED -> SCHEDULED once persisted and scheduled
        event.transition_to(EventStatus.SCHEDULED)
        self.repository.save_event(event)
        self.scheduler.schedule_for_event(event)
        return event

    def update_event(
        self,
        event_id: str,
        title: Optional[str] = None,
        date_str: Optional[str] = None,
        time_str: Optional[str] = None,
        description: Optional[str] = None,
        location: Optional[str] = None,
        reminder_minutes_before: Optional[int] = None,
    ) -> Event:
        """Edit an existing event and reschedule its reminder if needed."""
        event = self._require_event(event_id)
        if event.status in {EventStatus.COMPLETED, EventStatus.CANCELLED}:
            raise ValidationError(
                f"Cannot edit an event with status {event.status.value}."
            )

        if title is not None:
            event.title = title.strip()
        if description is not None:
            event.description = description.strip()
        if location is not None:
            event.location = location.strip()
        if reminder_minutes_before is not None:
            event.reminder_minutes_before = reminder_minutes_before
        if date_str is not None or time_str is not None:
            new_date = date_str or event.event_datetime.strftime("%Y-%m-%d")
            new_time = time_str or event.event_datetime.strftime("%H:%M")
            event.event_datetime = self._parse_datetime(new_date, new_time)

        event.validate(reference_time=self.clock())
        self.repository.save_event(event)
        self.scheduler.schedule_for_event(event)
        return event

    def cancel_event(self, event_id: str) -> Event:
        """Cancel an event and remove pending reminders."""
        event = self._require_event(event_id)
        event.transition_to(EventStatus.CANCELLED)
        self.repository.save_event(event)
        self.repository.delete_reminders_for_event(event.event_id)
        return event

    def complete_event(self, event_id: str) -> Event:
        """Mark a notified event as completed."""
        event = self._require_event(event_id)
        event.transition_to(EventStatus.COMPLETED)
        self.repository.save_event(event)
        return event

    def delete_event(self, event_id: str) -> bool:
        """Permanently delete an event and its associated reminders."""
        return self.repository.delete_event(event_id)

    def invite_participant(self, event_id: str, email: str) -> Event:
        """Invite another user to share the event."""
        event = self._require_event(event_id)
        if event.status in {EventStatus.COMPLETED, EventStatus.CANCELLED}:
            raise ValidationError(
                f"Cannot invite participants to a {event.status.value} event."
            )
        event.add_invitee(email)
        return self.repository.save_event(event)

    def get_event(self, event_id: str) -> Optional[Event]:
        """Return a single event by ID."""
        return self.repository.get_event(event_id)

    def list_events(self, owner_id: Optional[str] = None) -> List[Event]:
        """Return all events sorted chronologically."""
        return self.repository.list_events(owner_id=owner_id)

    def check_and_send_reminders(self) -> List[Reminder]:
        """Trigger the reminder scheduler using the service clock."""
        return self.scheduler.dispatch_due_reminders(self.clock())

    def list_notifications(
        self, event_id: Optional[str] = None, limit: int = 100
    ) -> List[NotificationRecord]:
        """Return the persisted reminder-delivery audit log (US6)."""
        return self.repository.list_notifications(event_id=event_id, limit=limit)

    def _require_event(self, event_id: str) -> Event:
        event = self.repository.get_event(event_id)
        if event is None:
            raise ValidationError(f"Event '{event_id}' not found.")
        return event

    @staticmethod
    def _parse_datetime(date_str: str, time_str: str) -> datetime:
        """Parse YYYY-MM-DD and HH:MM strings into a datetime object."""
        if not date_str or not time_str:
            raise ValidationError("Both event date (YYYY-MM-DD) and time (HH:MM) are required.")
        try:
            return datetime.strptime(f"{date_str.strip()} {time_str.strip()}", "%Y-%m-%d %H:%M")
        except ValueError as exc:
            raise ValidationError(
                "Invalid date/time format. Expected YYYY-MM-DD and HH:MM."
            ) from exc
