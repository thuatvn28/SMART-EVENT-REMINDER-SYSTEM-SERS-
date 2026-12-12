"""Smart Event Reminder System (SERS).

A layered Python application for managing events, participants, and automated
pre-event reminders.
"""

from .models import Event, EventStatus, NotificationRecord, Reminder, User, ValidationError
from .notification import (
    BackgroundReminderWorker,
    ConsoleNotificationChannel,
    InMemoryNotificationChannel,
    NotificationChannel,
    RealtimeEventBus,
    ReminderScheduler,
)
from .repository import EventRepository, InMemoryEventRepository, SQLiteEventRepository
from .service import EventService
from .smart import export_events_ics, parse_quick_add

__all__ = [
    "Event",
    "EventStatus",
    "Reminder",
    "User",
    "ValidationError",
    "EventRepository",
    "InMemoryEventRepository",
    "SQLiteEventRepository",
    "NotificationChannel",
    "ConsoleNotificationChannel",
    "InMemoryNotificationChannel",
    "ReminderScheduler",
    "RealtimeEventBus",
    "BackgroundReminderWorker",
    "NotificationRecord",
    "EventService",
    "parse_quick_add",
    "export_events_ics",
]
