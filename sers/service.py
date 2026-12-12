"""Application / Service Layer for SERS.

Coordinates event CRUD operations, lifecycle transitions, participant invites,
smart quick-add, conflict detection, snoozing, recurring events, iCalendar
export, and reminder scheduling while enforcing domain rules.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from .models import Event, EventStatus, NotificationRecord, Reminder, ValidationError
from .notification import ReminderScheduler
from .repository import EventRepository
from .smart import export_events_ics, parse_quick_add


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
        duration_minutes: int = 60,
        priority: str = "MEDIUM",
        category: str = "General",
        recurrence: str = "NONE",
        reminder_offsets: Optional[List[int]] = None,
    ) -> Event:
        """Validate input, persist a new event, and schedule its reminder(s)."""
        event_dt = self._parse_datetime(date_str, time_str)
        offsets = list(reminder_offsets) if reminder_offsets else [reminder_minutes_before]
        event = Event(
            title=title.strip() if isinstance(title, str) else "",
            description=description.strip(),
            event_datetime=event_dt,
            location=location.strip(),
            owner_id=owner_id,
            reminder_minutes_before=reminder_minutes_before,
            reminder_offsets=offsets,
            duration_minutes=duration_minutes,
            priority=priority,
            category=category,
            recurrence=recurrence,
            status=EventStatus.CREATED,
            created_at=self.clock(),
        )
        event.validate(reference_time=self.clock())

        # Transition from CREATED -> SCHEDULED once persisted and scheduled
        event.transition_to(EventStatus.SCHEDULED)
        self.repository.save_event(event)
        self.scheduler.schedule_for_event(event)
        return event

    def quick_add(
        self, text: str, owner_id: str = "user@example.com"
    ) -> Tuple[Event, Dict[str, Any]]:
        """Parse a natural-language sentence and create the resulting event."""
        parsed = parse_quick_add(text, now=self.clock())
        event = self.create_event(
            title=parsed["title"],
            date_str=parsed["date"],
            time_str=parsed["time"],
            owner_id=owner_id,
            location=parsed["location"],
            duration_minutes=parsed["duration_minutes"],
            priority=parsed["priority"],
            category=parsed["category"],
            recurrence=parsed["recurrence"],
            reminder_minutes_before=parsed["reminder_minutes_before"],
            reminder_offsets=parsed["reminder_offsets"],
        )
        return event, parsed

    def update_event(
        self,
        event_id: str,
        title: Optional[str] = None,
        date_str: Optional[str] = None,
        time_str: Optional[str] = None,
        description: Optional[str] = None,
        location: Optional[str] = None,
        reminder_minutes_before: Optional[int] = None,
        duration_minutes: Optional[int] = None,
        priority: Optional[str] = None,
        category: Optional[str] = None,
        recurrence: Optional[str] = None,
        reminder_offsets: Optional[List[int]] = None,
    ) -> Event:
        """Edit an existing event and reschedule its reminder(s) if needed."""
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
        if reminder_offsets is not None:
            cleaned = sorted({int(m) for m in reminder_offsets}, reverse=True)
            if not cleaned:
                raise ValidationError("At least one reminder offset is required.")
            event.reminder_offsets = cleaned
            event.reminder_minutes_before = cleaned[0]
        elif reminder_minutes_before is not None:
            event.reminder_minutes_before = reminder_minutes_before
            event.reminder_offsets = [reminder_minutes_before]
        if duration_minutes is not None:
            event.duration_minutes = duration_minutes
        if priority is not None:
            event.priority = priority.strip().upper()
        if category is not None:
            event.category = category.strip() or "General"
        if recurrence is not None:
            event.recurrence = recurrence.strip().upper()
        if date_str is not None or time_str is not None:
            new_date = date_str or event.event_datetime.strftime("%Y-%m-%d")
            new_time = time_str or event.event_datetime.strftime("%H:%M")
            event.event_datetime = self._parse_datetime(new_date, new_time)

        event.validate(reference_time=self.clock())
        self.repository.save_event(event)
        self.scheduler.schedule_for_event(event)
        return event

    def find_conflicts(self, event: Event) -> List[Event]:
        """Return active events of the same owner that overlap with the given event."""
        conflicts: List[Event] = []
        for other in self.repository.list_events(owner_id=event.owner_id):
            if other.event_id == event.event_id:
                continue
            if other.status not in {EventStatus.SCHEDULED, EventStatus.NOTIFIED}:
                continue
            if event.overlaps_with(other):
                conflicts.append(other)
        return conflicts

    def snooze_event(self, event_id: str, minutes: int = 10) -> Reminder:
        """Postpone/re-remind an active event after the given number of minutes."""
        event = self._require_event(event_id)
        if event.status not in {EventStatus.SCHEDULED, EventStatus.NOTIFIED}:
            raise ValidationError(
                f"Cannot snooze an event with status {event.status.value}."
            )
        if minutes < 1 or minutes > 1440:
            raise ValidationError("Snooze duration must be between 1 and 1440 minutes.")
        trigger_time = self.clock() + timedelta(minutes=minutes)
        return self.scheduler.schedule_snooze(event, trigger_time, minutes)

    def cancel_event(self, event_id: str) -> Event:
        """Cancel an event and remove pending reminders."""
        event = self._require_event(event_id)
        event.transition_to(EventStatus.CANCELLED)
        self.repository.save_event(event)
        self.repository.delete_reminders_for_event(event.event_id)
        return event

    def complete_event(self, event_id: str) -> Event:
        """Mark a notified event as completed (spawns next occurrence if recurring)."""
        completed, _ = self.complete_event_with_next(event_id)
        return completed

    def complete_event_with_next(
        self, event_id: str
    ) -> Tuple[Event, Optional[Event]]:
        """Complete an event and, if recurring, schedule its next occurrence."""
        event = self._require_event(event_id)
        event.transition_to(EventStatus.COMPLETED)
        self.repository.save_event(event)
        self.repository.delete_reminders_for_event(event.event_id)

        next_event: Optional[Event] = None
        next_dt = event.next_occurrence_datetime()
        if next_dt is not None:
            # Advance past current clock if the completed event was overdue
            now = self.clock()
            candidate = Event(
                title=event.title,
                description=event.description,
                event_datetime=next_dt,
                location=event.location,
                owner_id=event.owner_id,
                reminder_minutes_before=event.reminder_minutes_before,
                reminder_offsets=list(event.reminder_offsets),
                duration_minutes=event.duration_minutes,
                priority=event.priority,
                category=event.category,
                recurrence=event.recurrence,
                invitees=list(event.invitees),
                status=EventStatus.CREATED,
                created_at=now,
            )
            while candidate.event_datetime <= now:
                bumped = candidate.next_occurrence_datetime()
                if bumped is None:
                    break
                candidate.event_datetime = bumped
            candidate.validate(reference_time=now)
            candidate.transition_to(EventStatus.SCHEDULED)
            self.repository.save_event(candidate)
            self.scheduler.schedule_for_event(candidate)
            next_event = candidate

        return event, next_event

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

    def export_ics(self, event_id: Optional[str] = None) -> str:
        """Export one event or all active events to iCalendar (.ics) format."""
        if event_id is not None:
            events = [self._require_event(event_id)]
        else:
            events = [
                e
                for e in self.repository.list_events()
                if e.status != EventStatus.CANCELLED
            ]
        return export_events_ics(events)

    def _require_event(self, event_id: str) -> Event:
        event = self.repository.get_event(event_id)
        if event is None:
            raise ValidationError(f"Event '{event_id}' not found.")
        return event

    @staticmethod
    def _parse_datetime(date_str: str, time_str: str) -> datetime:
        """Parse YYYY-MM-DD and HH:MM strings into a datetime object."""
        if not date_str or not time_str:
            raise ValidationError(
                "Both event date (YYYY-MM-DD) and time (HH:MM) are required."
            )
        try:
            return datetime.strptime(
                f"{date_str.strip()} {time_str.strip()}", "%Y-%m-%d %H:%M"
            )
        except ValueError as exc:
            raise ValidationError(
                "Invalid date/time format. Expected YYYY-MM-DD and HH:MM."
            ) from exc
