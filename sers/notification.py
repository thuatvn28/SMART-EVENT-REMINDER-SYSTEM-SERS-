"""Notification Service and Reminder Scheduler for SERS.

Handles formatting and dispatching event reminders across pluggable channels,
records every delivery in a persistent audit log, broadcasts live alerts to
connected browser tabs (SSE), and provides a background worker that checks
for due reminders automatically.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
import logging
import queue
import threading
from typing import Any, Callable, Dict, List, Optional

from .models import Event, EventStatus, NotificationRecord, Reminder
from .repository import EventRepository

logger = logging.getLogger(__name__)

__all__ = [
    "NotificationRecord",
    "NotificationChannel",
    "ConsoleNotificationChannel",
    "InMemoryNotificationChannel",
    "RealtimeEventBus",
    "ReminderScheduler",
    "BackgroundReminderWorker",
]


class RealtimeEventBus:
    """Thread-safe in-process pub/sub bus for pushing live SSE alerts to browsers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: List[queue.Queue[Dict[str, Any]]] = []

    def subscribe(self) -> queue.Queue[Dict[str, Any]]:
        q: queue.Queue[Dict[str, Any]] = queue.Queue(maxsize=64)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[Dict[str, Any]]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def publish(self, event_type: str, payload: Dict[str, Any]) -> None:
        message = {"type": event_type, "data": payload}
        with self._lock:
            subscribers = list(self._subscribers)
        for q in subscribers:
            try:
                q.put_nowait(message)
            except queue.Full:
                pass


class NotificationChannel(ABC):
    """Abstract channel for delivering reminder notifications."""

    name: str = "abstract"

    @abstractmethod
    def send(self, recipient: str, message: str, sent_at: datetime) -> None:
        """Deliver a notification message to the given recipient."""


class ConsoleNotificationChannel(NotificationChannel):
    """Outputs reminder notifications to standard output."""

    name = "console"

    def send(self, recipient: str, message: str, sent_at: datetime) -> None:
        timestamp = sent_at.strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{timestamp}] REMINDER -> {recipient}: {message}", flush=True)


class InMemoryNotificationChannel(NotificationChannel):
    """Stores dispatched notifications in memory for testing and inspection."""

    name = "memory"

    def __init__(self) -> None:
        self.sent_notifications: List[NotificationRecord] = []

    def send(self, recipient: str, message: str, sent_at: datetime) -> None:
        self.sent_notifications.append(
            NotificationRecord(
                event_id="",
                recipient=recipient,
                message=message,
                sent_at=sent_at,
                channel=self.name,
            )
        )


class ReminderScheduler:
    """Checks pending reminders and triggers notifications when due."""

    def __init__(
        self,
        repository: EventRepository,
        channel: NotificationChannel,
        event_bus: Optional[RealtimeEventBus] = None,
    ) -> None:
        self.repository = repository
        self.channel = channel
        self.event_bus = event_bus
        # Serialises dispatch so the background worker and a manual
        # "check now" request can never send the same reminder twice.
        self._dispatch_lock = threading.Lock()

    def schedule_for_event(self, event: Event) -> Reminder:
        """Create and persist reminder(s) for all configured offsets of an event."""
        self.repository.delete_reminders_for_event(event.event_id)
        created: List[Reminder] = []
        for lead_minutes, trigger_time in event.compute_reminder_times():
            reminder = Reminder(
                event_id=event.event_id,
                trigger_time=trigger_time,
                lead_minutes=lead_minutes,
            )
            created.append(self.repository.save_reminder(reminder))
        return created[0]

    def schedule_snooze(
        self, event: Event, trigger_time: datetime, snooze_minutes: int
    ) -> Reminder:
        """Schedule an additional snoozed reminder for an active event."""
        reminder = Reminder(
            event_id=event.event_id,
            trigger_time=trigger_time,
            lead_minutes=snooze_minutes,
        )
        return self.repository.save_reminder(reminder)

    def dispatch_due_reminders(self, current_time: datetime) -> List[Reminder]:
        """Evaluate all pending reminders and dispatch those due at current_time."""
        with self._dispatch_lock:
            return self._dispatch_locked(current_time)

    def _dispatch_locked(self, current_time: datetime) -> List[Reminder]:
        dispatched: List[Reminder] = []

        for reminder in self.repository.list_pending_reminders():
            if not reminder.is_due(current_time):
                continue

            event = self.repository.get_event(reminder.event_id)
            if event is None or event.status not in {
                EventStatus.SCHEDULED,
                EventStatus.NOTIFIED,
            }:
                continue

            message = self._format_message(event)
            recipients = [event.owner_id] + list(event.invitees)
            for recipient in recipients:
                self.channel.send(recipient, message, current_time)
                self.repository.save_notification(
                    NotificationRecord(
                        event_id=event.event_id,
                        recipient=recipient,
                        message=message,
                        sent_at=current_time,
                        channel=self.channel.name,
                    )
                )

            reminder.mark_sent(current_time)
            self.repository.save_reminder(reminder)

            if event.status == EventStatus.SCHEDULED:
                event.transition_to(EventStatus.NOTIFIED)
                self.repository.save_event(event)

            if self.event_bus is not None:
                self.event_bus.publish(
                    "reminder",
                    {
                        "event_id": event.event_id,
                        "title": event.title,
                        "date": event.event_datetime.strftime("%Y-%m-%d"),
                        "time": event.event_datetime.strftime("%H:%M"),
                        "location": event.location,
                        "priority": event.priority,
                        "category": event.category,
                        "message": message,
                        "sent_at": current_time.isoformat(timespec="seconds"),
                    },
                )
            dispatched.append(reminder)

        return dispatched

    @staticmethod
    def _format_message(event: Event) -> str:
        """Build a clear, human-readable reminder message."""
        time_str = event.event_datetime.strftime("%Y-%m-%d %H:%M")
        location_suffix = f" at {event.location}" if event.location else ""
        return (
            f"Upcoming event '{event.title}' scheduled for {time_str}"
            f"{location_suffix}."
        )


class BackgroundReminderWorker:
    """Daemon thread that runs a reminder check periodically (FR10).

    The work to perform is injected as a callable (normally
    ``EventService.check_and_send_reminders``) so the worker stays independent
    of the service layer and can be unit-tested with a fake tick function.
    """

    def __init__(
        self,
        tick: Callable[[], object],
        interval_seconds: float = 30.0,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive.")
        self.tick = tick
        self.interval_seconds = interval_seconds
        self.run_count = 0
        self.last_run_at: Optional[datetime] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the worker thread (no-op if it is already running)."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="sers-reminder-worker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: Optional[float] = 5.0) -> None:
        """Signal the worker to stop and wait for the thread to finish."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout)
        self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception:  # keep the worker alive on unexpected errors
                logger.exception("Background reminder check failed")
            self.run_count += 1
            self.last_run_at = datetime.now()
            self._stop_event.wait(self.interval_seconds)
