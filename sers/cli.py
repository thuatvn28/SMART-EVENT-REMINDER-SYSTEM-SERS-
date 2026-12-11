"""Command-Line Interface (Presentation Layer) for SERS.

Supports creating, listing, updating, completing, cancelling, deleting,
inviting, viewing the delivery log, and running the reminder scheduler from
the terminal.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import time
from typing import List, Optional

from .models import ValidationError
from .notification import (
    BackgroundReminderWorker,
    ConsoleNotificationChannel,
    ReminderScheduler,
)
from .repository import SQLiteEventRepository
from .service import EventService


def build_service(db_path: str = "sers.db") -> EventService:
    """Wire together the layered architecture components."""
    repo = SQLiteEventRepository(db_path=db_path)
    channel = ConsoleNotificationChannel()
    scheduler = ReminderScheduler(repository=repo, channel=channel)
    return EventService(repository=repo, scheduler=scheduler)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sers",
        description="Smart Event Reminder System (SERS) CLI",
    )
    parser.add_argument(
        "--db", default="sers.db", help="Path to SQLite database file (default: sers.db)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create", help="Create a new event")
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--date", required=True, help="YYYY-MM-DD")
    p_create.add_argument("--time", required=True, help="HH:MM")
    p_create.add_argument("--owner", default="user@example.com")
    p_create.add_argument("--desc", default="")
    p_create.add_argument("--location", default="")
    p_create.add_argument("--lead", type=int, default=15, help="Reminder minutes before event")

    p_list = sub.add_parser("list", help="List scheduled events")
    p_list.add_argument("--owner", default=None)

    p_invite = sub.add_parser("invite", help="Invite a participant to an event")
    p_invite.add_argument("event_id")
    p_invite.add_argument("email")

    p_update = sub.add_parser("update", help="Edit an event and reschedule its reminder")
    p_update.add_argument("event_id")
    p_update.add_argument("--title")
    p_update.add_argument("--date", help="YYYY-MM-DD")
    p_update.add_argument("--time", help="HH:MM")
    p_update.add_argument("--desc")
    p_update.add_argument("--location")
    p_update.add_argument("--lead", type=int)

    p_complete = sub.add_parser("complete", help="Mark a notified event as completed")
    p_complete.add_argument("event_id")

    p_logs = sub.add_parser("logs", help="Show the reminder delivery log (Admin)")
    p_logs.add_argument("--event", default=None, help="Filter by event id")
    p_logs.add_argument("--limit", type=int, default=50)

    p_run = sub.add_parser("run-scheduler", help="Run the background reminder scheduler")
    p_run.add_argument("--interval", type=float, default=30.0, help="Seconds between checks")

    p_cancel = sub.add_parser("cancel", help="Cancel an event")
    p_cancel.add_argument("event_id")

    p_delete = sub.add_parser("delete", help="Delete an event")
    p_delete.add_argument("event_id")

    sub.add_parser("check-reminders", help="Dispatch any due reminders now")

    args = parser.parse_args(argv)
    service = build_service(db_path=args.db)

    try:
        if args.command == "create":
            ev = service.create_event(
                title=args.title,
                date_str=args.date,
                time_str=args.time,
                owner_id=args.owner,
                description=args.desc,
                location=args.location,
                reminder_minutes_before=args.lead,
            )
            print(
                f"Created event [{ev.event_id}] '{ev.title}' on "
                f"{ev.event_datetime.strftime('%Y-%m-%d %H:%M')} (status={ev.status.value})"
            )
        elif args.command == "list":
            events = service.list_events(owner_id=args.owner)
            if not events:
                print("No events found.")
            for ev in events:
                print(
                    f"[{ev.event_id}] {ev.event_datetime.strftime('%Y-%m-%d %H:%M')} | "
                    f"{ev.status.value:9s} | {ev.title} ({ev.location or 'No location'})"
                )
        elif args.command == "invite":
            ev = service.invite_participant(args.event_id, args.email)
            print(f"Invited {args.email} to '{ev.title}'. Invitees: {', '.join(ev.invitees)}")
        elif args.command == "update":
            ev = service.update_event(
                args.event_id,
                title=args.title,
                date_str=args.date,
                time_str=args.time,
                description=args.desc,
                location=args.location,
                reminder_minutes_before=args.lead,
            )
            print(
                f"Updated event [{ev.event_id}] '{ev.title}' -> "
                f"{ev.event_datetime.strftime('%Y-%m-%d %H:%M')}, reminder at "
                f"{ev.compute_reminder_time().strftime('%Y-%m-%d %H:%M')}"
            )
        elif args.command == "complete":
            ev = service.complete_event(args.event_id)
            print(f"Completed event [{ev.event_id}] '{ev.title}'.")
        elif args.command == "logs":
            records = service.list_notifications(event_id=args.event, limit=args.limit)
            if not records:
                print("No reminders delivered yet.")
            for rec in records:
                print(
                    f"{rec.sent_at.strftime('%Y-%m-%d %H:%M:%S')} | [{rec.event_id}] "
                    f"{rec.channel:7s} -> {rec.recipient}: {rec.message}"
                )
        elif args.command == "run-scheduler":
            worker = BackgroundReminderWorker(
                service.check_and_send_reminders, interval_seconds=args.interval
            )
            print(f"Reminder scheduler running every {args.interval:g}s. Press Ctrl+C to stop.")
            worker.start()
            try:
                while worker.is_running:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
            finally:
                worker.stop()
        elif args.command == "cancel":
            ev = service.cancel_event(args.event_id)
            print(f"Cancelled event [{ev.event_id}] '{ev.title}'.")
        elif args.command == "delete":
            deleted = service.delete_event(args.event_id)
            print("Deleted." if deleted else f"Event '{args.event_id}' not found.")
        elif args.command == "check-reminders":
            sent = service.check_and_send_reminders()
            print(f"Checked at {datetime.now().strftime('%H:%M:%S')}: {len(sent)} reminder(s) sent.")
        return 0
    except ValidationError as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
