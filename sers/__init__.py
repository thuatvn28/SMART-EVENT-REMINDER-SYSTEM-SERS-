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
    ReminderScheduler,
)
from .repository import EventRepository, InMemoryEventRepository, SQLiteEventRepository
from .service import EventService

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
    "BackgroundReminderWorker",
    "NotificationRecord",
    "EventService",
]
