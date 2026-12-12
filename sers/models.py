"""Domain models for the Smart Event Reminder System (SERS).

Defines core entities (User, Event, Reminder), the EventStatus lifecycle state
machine, and domain-level validation rules.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple
import uuid


class ValidationError(ValueError):
    """Raised when domain entity data violates business rules."""


class EventStatus(str, Enum):
    """Lifecycle states of an Event matching the UML State Machine Diagram."""

    CREATED = "CREATED"
    SCHEDULED = "SCHEDULED"
    NOTIFIED = "NOTIFIED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


# Allowed state transitions matching the Event Lifecycle State Diagram.
VALID_TRANSITIONS: Dict[EventStatus, Set[EventStatus]] = {
    EventStatus.CREATED: {EventStatus.SCHEDULED, EventStatus.CANCELLED},
    EventStatus.SCHEDULED: {EventStatus.NOTIFIED, EventStatus.CANCELLED},
    EventStatus.NOTIFIED: {EventStatus.COMPLETED, EventStatus.CANCELLED},
    EventStatus.COMPLETED: set(),
    EventStatus.CANCELLED: set(),
}


@dataclass
class User:
    """Represents a registered user or administrator in SERS."""

    name: str
    email: str
    role: str = "User"
    user_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def validate(self) -> None:
        """Validate user fields."""
        if not self.name or not self.name.strip():
            raise ValidationError("User name cannot be empty.")
        if not self.email or "@" not in self.email:
            raise ValidationError("A valid email address is required.")
        if self.role not in {"User", "Admin"}:
            raise ValidationError("Role must be either 'User' or 'Admin'.")


@dataclass
class Reminder:
    """Represents a scheduled reminder notification for an Event."""

    event_id: str
    trigger_time: datetime
    lead_minutes: int = 15
    sent: bool = False
    sent_at: Optional[datetime] = None
    reminder_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def is_due(self, current_time: datetime) -> bool:
        """Return True if this reminder has not been sent and is due now."""
        return not self.sent and current_time >= self.trigger_time

    def mark_sent(self, sent_time: datetime) -> None:
        """Mark the reminder as delivered at the given timestamp."""
        self.sent = True
        self.sent_at = sent_time


@dataclass
class NotificationRecord:
    """Audit-log entry for one reminder delivered to one recipient (US6)."""

    event_id: str
    recipient: str
    message: str
    sent_at: datetime
    channel: str = "console"
    record_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def to_dict(self) -> Dict[str, object]:
        """Serialize the record to a JSON-compatible dictionary."""
        return {
            "record_id": self.record_id,
            "event_id": self.event_id,
            "recipient": self.recipient,
            "message": self.message,
            "channel": self.channel,
            "sent_at": self.sent_at.isoformat(timespec="seconds"),
        }


VALID_PRIORITIES: Set[str] = {"LOW", "MEDIUM", "HIGH"}
VALID_RECURRENCES: Set[str] = {"NONE", "DAILY", "WEEKLY", "MONTHLY"}


@dataclass
class Event:
    """Core domain entity representing a scheduled event."""

    title: str
    event_datetime: datetime
    owner_id: str
    description: str = ""
    location: str = ""
    reminder_minutes_before: int = 15
    status: EventStatus = EventStatus.CREATED
    invitees: List[str] = field(default_factory=list)
    event_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    created_at: datetime = field(default_factory=datetime.now)
    duration_minutes: int = 60
    priority: str = "MEDIUM"
    category: str = "General"
    recurrence: str = "NONE"
    reminder_offsets: List[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.priority = (self.priority or "MEDIUM").strip().upper()
        self.recurrence = (self.recurrence or "NONE").strip().upper()
        self.category = (self.category or "General").strip() or "General"
        if not self.reminder_offsets:
            self.reminder_offsets = [self.reminder_minutes_before]
        else:
            self.reminder_offsets = sorted(
                {int(m) for m in self.reminder_offsets}, reverse=True
            )
            self.reminder_minutes_before = self.reminder_offsets[0]

    @property
    def end_datetime(self) -> datetime:
        """Return the calculated end time of the event."""
        return self.event_datetime + timedelta(minutes=self.duration_minutes)

    def validate(self, reference_time: Optional[datetime] = None) -> None:
        """Validate all event attributes against business rules.

        Centralized here to avoid duplicate validation logic across create
        and update operations.
        """
        if not self.title or not self.title.strip():
            raise ValidationError("Event title is required and cannot be empty.")
        if len(self.title.strip()) > 120:
            raise ValidationError("Event title cannot exceed 120 characters.")
        if not isinstance(self.event_datetime, datetime):
            raise ValidationError("Event date and time must be a valid datetime.")
        if reference_time is not None and self.event_datetime <= reference_time:
            raise ValidationError("Event date and time must be in the future.")
        if self.reminder_minutes_before < 0 or self.reminder_minutes_before > 10080:
            raise ValidationError(
                "Reminder lead time must be between 0 and 10080 minutes (7 days)."
            )
        for offset in self.reminder_offsets:
            if offset < 0 or offset > 10080:
                raise ValidationError(
                    "Each reminder lead time must be between 0 and 10080 minutes (7 days)."
                )
        if self.duration_minutes < 1 or self.duration_minutes > 10080:
            raise ValidationError(
                "Event duration must be between 1 and 10080 minutes."
            )
        if self.priority not in VALID_PRIORITIES:
            raise ValidationError("Priority must be LOW, MEDIUM, or HIGH.")
        if self.recurrence not in VALID_RECURRENCES:
            raise ValidationError(
                "Recurrence must be NONE, DAILY, WEEKLY, or MONTHLY."
            )
        if len(self.category) > 30:
            raise ValidationError("Category cannot exceed 30 characters.")
        if not self.owner_id or not self.owner_id.strip():
            raise ValidationError("Event owner_id is required.")

    def compute_reminder_time(self) -> datetime:
        """Calculate the primary timestamp when the reminder should fire."""
        return self.event_datetime - timedelta(minutes=self.reminder_minutes_before)

    def compute_reminder_times(self) -> List[Tuple[int, datetime]]:
        """Calculate (lead_minutes, trigger_time) for every configured reminder offset."""
        offsets = self.reminder_offsets or [self.reminder_minutes_before]
        return [
            (lead, self.event_datetime - timedelta(minutes=lead))
            for lead in sorted({int(x) for x in offsets}, reverse=True)
        ]

    def overlaps_with(self, other: "Event") -> bool:
        """Return True when this event's time window overlaps another event."""
        return (
            self.event_datetime < other.end_datetime
            and other.event_datetime < self.end_datetime
        )

    def next_occurrence_datetime(self) -> Optional[datetime]:
        """Compute the next datetime for a recurring event, or None if one-off."""
        if self.recurrence == "DAILY":
            return self.event_datetime + timedelta(days=1)
        if self.recurrence == "WEEKLY":
            return self.event_datetime + timedelta(weeks=1)
        if self.recurrence == "MONTHLY":
            year = self.event_datetime.year
            month = self.event_datetime.month + 1
            if month > 12:
                year += 1
                month = 1
            last_day = calendar.monthrange(year, month)[1]
            day = min(self.event_datetime.day, last_day)
            return self.event_datetime.replace(year=year, month=month, day=day)
        return None

    def transition_to(self, next_status: EventStatus) -> None:
        """Transition event state if permitted by the lifecycle state machine."""
        allowed = VALID_TRANSITIONS.get(self.status, set())
        if next_status not in allowed:
            raise ValidationError(
                f"Invalid state transition: {self.status.value} -> {next_status.value}"
            )
        self.status = next_status

    def add_invitee(self, email: str) -> None:
        """Invite another user by email (idempotent)."""
        normalized = email.strip().lower()
        if not normalized or "@" not in normalized:
            raise ValidationError("Invitee email address is invalid.")
        if normalized not in self.invitees:
            self.invitees.append(normalized)

    def to_dict(self) -> Dict[str, object]:
        """Serialize the Event to a JSON-compatible dictionary."""
        return {
            "event_id": self.event_id,
            "title": self.title,
            "description": self.description,
            "date": self.event_datetime.strftime("%Y-%m-%d"),
            "time": self.event_datetime.strftime("%H:%M"),
            "event_datetime": self.event_datetime.isoformat(timespec="minutes"),
            "end_datetime": self.end_datetime.isoformat(timespec="minutes"),
            "duration_minutes": self.duration_minutes,
            "location": self.location,
            "owner_id": self.owner_id,
            "reminder_minutes_before": self.reminder_minutes_before,
            "reminder_offsets": list(self.reminder_offsets),
            "priority": self.priority,
            "category": self.category,
            "recurrence": self.recurrence,
            "status": self.status.value,
            "invitees": list(self.invitees),
            "created_at": self.created_at.isoformat(timespec="seconds"),
        }
