"""Smart utilities for SERS: natural-language Quick Add parser & iCalendar (.ics) export.

Zero external dependencies — uses only Python's standard library.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any, Dict, List, Optional

from .models import Event, ValidationError

# Weekday mappings (Monday=0 .. Sunday=6) for Vietnamese and English
_WEEKDAY_PATTERNS = [
    (r"\b(?:thứ\s*2|thu\s*2|t2|monday|mon)\b", 0),
    (r"\b(?:thứ\s*3|thu\s*3|t3|tuesday|tue)\b", 1),
    (r"\b(?:thứ\s*4|thu\s*4|t4|wednesday|wed)\b", 2),
    (r"\b(?:thứ\s*5|thu\s*5|t5|thursday|thu)\b", 3),
    (r"\b(?:thứ\s*6|thu\s*6|t6|friday|fri)\b", 4),
    (r"\b(?:thứ\s*7|thu\s*7|t7|saturday|sat)\b", 5),
    (r"\b(?:chủ\s*nhật|chu\s*nhat|cn|sunday|sun)\b", 6),
]

_DURATION_TOKEN = re.compile(
    r"(\d+)\s*(ngày|ngay|days?|d|giờ|gio|tiếng|tieng|hours?|hrs?|h|phút|phut|mins?|minutes?|m|p)\b",
    re.IGNORECASE,
)


def _token_to_minutes(amount: int, unit: str) -> int:
    u = unit.lower()
    if u in {"d", "day", "days", "ngày", "ngay"}:
        return amount * 1440
    if u in {"h", "hr", "hrs", "hour", "hours", "giờ", "gio", "tiếng", "tieng"}:
        return amount * 60
    return amount


def parse_quick_add(text: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Parse a Vietnamese or English quick-add sentence into structured event fields.

    Examples
    --------
    - "Họp nhóm ngày mai 14:30 ở phòng 302 nhắc trước 30p #Work !high"
    - "Deadline báo cáo thứ 6 23:59 nhắc 1h 15p lặp hàng tuần #Deadline"
    - "Sprint review tomorrow 10:00 at Zoom remind 15m for 90m"
    """
    if not text or not text.strip():
        raise ValidationError("Quick-add input cannot be empty.")

    ref = now or datetime.now()
    working = " ".join(text.strip().split())

    priority = "MEDIUM"
    category = "General"
    recurrence = "NONE"
    duration_minutes = 60
    reminder_offsets: List[int] = []
    location = ""
    parsed_date: Optional[datetime] = None
    parsed_hour: Optional[int] = None
    parsed_minute: int = 0

    # 1. Category hashtag (#Work, #Study, #Deadline, #Personal, ...)
    tag_match = re.search(r"#([A-Za-zÀ-ỹ0-9_-]{1,30})", working)
    if tag_match:
        category = tag_match.group(1)
        working = working[: tag_match.start()] + " " + working[tag_match.end() :]

    # 2. Priority markers (!high / !cao / !low / !thấp / !medium)
    for pat, level in [
        (r"(?:!(?:high|cao|urgent)|(?:^|\s)(?:khẩn cấp|gấp)(?=\s|$))", "HIGH"),
        (r"(?:!(?:low|thấp|thap))", "LOW"),
        (r"(?:!(?:medium|med|tb))", "MEDIUM"),
    ]:
        m = re.search(pat, working, re.IGNORECASE)
        if m:
            priority = level
            working = working[: m.start()] + " " + working[m.end() :]
            break

    # 3. Recurrence (hàng ngày / hàng tuần / hàng tháng / daily / weekly / monthly)
    for pat, rec in [
        (r"\b(?:lặp\s+)?(?:hàng\s+ngày|mỗi\s+ngày|hang\s+ngay|moi\s+ngay|daily|every\s+day)\b", "DAILY"),
        (r"\b(?:lặp\s+)?(?:hàng\s+tuần|mỗi\s+tuần|hang\s+tuan|moi\s+tuan|weekly|every\s+week)\b", "WEEKLY"),
        (r"\b(?:lặp\s+)?(?:hàng\s+tháng|mỗi\s+tháng|hang\s+thang|moi\s+thang|monthly|every\s+month)\b", "MONTHLY"),
    ]:
        m = re.search(pat, working, re.IGNORECASE)
        if m:
            recurrence = rec
            working = working[: m.start()] + " " + working[m.end() :]
            break

    # 4. Reminder offsets: "nhắc trước 1h 15p" / "remind 30m"
    rem_match = re.search(
        r"\b(?:nhắc\s+trước|nhac\s+truoc|nhắc\s+nhở|nhắc|nhac|remind(?:\s+me)?(?:\s+before)?)\s+"
        r"((?:\d+\s*(?:ngày|ngay|days?|d|giờ|gio|tiếng|tieng|hours?|hrs?|h|phút|phut|mins?|minutes?|m|p)\b[\s,]*)+)",
        working,
        re.IGNORECASE,
    )
    if rem_match:
        for amt_str, unit in _DURATION_TOKEN.findall(rem_match.group(1)):
            reminder_offsets.append(_token_to_minutes(int(amt_str), unit))
        working = working[: rem_match.start()] + " " + working[rem_match.end() :]

    # 5. Duration: "trong 90p" / "kéo dài 2h" / "for 45m"
    dur_match = re.search(
        r"\b(?:trong|kéo\s+dài|keo\s+dai|for)\s+"
        r"(\d+\s*(?:giờ|gio|tiếng|tieng|hours?|hrs?|h|phút|phut|mins?|minutes?|m|p)\b)",
        working,
        re.IGNORECASE,
    )
    if dur_match:
        amt_str, unit = _DURATION_TOKEN.findall(dur_match.group(1))[0]
        duration_minutes = max(1, _token_to_minutes(int(amt_str), unit))
        working = working[: dur_match.start()] + " " + working[dur_match.end() :]

    # 6. Location: "ở Phòng 302" / "tại Zoom" / "at Room 201"
    loc_match = re.search(
        r"\b(?:ở|o|tại|tai|at)\s+(.+?)(?=\s+(?:lúc|luc|vào|vao|ngày|ngay|hôm|hom|mai|mốt|mot|thứ|thu|chủ|chu|today|tomorrow|\d{1,2}[:h]\d{0,2}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2})|$)",
        working,
        re.IGNORECASE,
    )
    if loc_match:
        location = loc_match.group(1).strip(" ,.-")
        working = working[: loc_match.start()] + " " + working[loc_match.end() :]

    # 7. Explicit date: YYYY-MM-DD or DD/MM(/YYYY)
    iso_date = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", working)
    dmy_date = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", working)
    if iso_date:
        y, mo, d = int(iso_date.group(1)), int(iso_date.group(2)), int(iso_date.group(3))
        parsed_date = datetime(y, mo, d)
        working = working[: iso_date.start()] + " " + working[iso_date.end() :]
    elif dmy_date:
        d, mo = int(dmy_date.group(1)), int(dmy_date.group(2))
        y = int(dmy_date.group(3)) if dmy_date.group(3) else ref.year
        parsed_date = datetime(y, mo, d)
        if not dmy_date.group(3) and parsed_date.date() < ref.date():
            parsed_date = datetime(y + 1, mo, d)
        working = working[: dmy_date.start()] + " " + working[dmy_date.end() :]
    else:
        # Relative date keywords
        for pat, delta_days in [
            (r"\b(?:ngày\s+mốt|ngay\s+mot|mốt|day\s+after\s+tomorrow)\b", 2),
            (r"\b(?:ngày\s+mai|ngay\s+mai|mai|tomorrow)\b", 1),
            (r"\b(?:hôm\s+nay|hom\s+nay|today)\b", 0),
        ]:
            m = re.search(pat, working, re.IGNORECASE)
            if m:
                parsed_date = (ref + timedelta(days=delta_days)).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                working = working[: m.start()] + " " + working[m.end() :]
                break

        if parsed_date is None:
            for pat, target_wd in _WEEKDAY_PATTERNS:
                m = re.search(pat, working, re.IGNORECASE)
                if m:
                    days_ahead = (target_wd - ref.weekday()) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    parsed_date = (ref + timedelta(days=days_ahead)).replace(
                        hour=0, minute=0, second=0, microsecond=0
                    )
                    working = working[: m.start()] + " " + working[m.end() :]
                    break

    # 8. Time: "14:30", "9h15", "9h", "2:30pm", "10am"
    time_match = re.search(
        r"\b(?:lúc|luc|vào|vao|at)?\s*(\d{1,2})\s*(?:[:hH]\s*(\d{2})|\s*(am|pm)|[hH]\b)",
        working,
        re.IGNORECASE,
    )
    if time_match:
        hr = int(time_match.group(1))
        mn = int(time_match.group(2)) if time_match.group(2) else 0
        ampm = (time_match.group(3) or "").lower()
        if ampm == "pm" and hr < 12:
            hr += 12
        elif ampm == "am" and hr == 12:
            hr = 0
        if 0 <= hr <= 23 and 0 <= mn <= 59:
            parsed_hour, parsed_minute = hr, mn
            working = working[: time_match.start()] + " " + working[time_match.end() :]

    # Resolve final date & time defaults
    if parsed_date is None and parsed_hour is None:
        # Default to 1 hour from now (rounded to next minute)
        dt = (ref + timedelta(hours=1)).replace(second=0, microsecond=0)
    elif parsed_date is None:
        dt = ref.replace(hour=parsed_hour, minute=parsed_minute, second=0, microsecond=0)
        if dt <= ref:
            dt += timedelta(days=1)
    elif parsed_hour is None:
        dt = parsed_date.replace(hour=9, minute=0, second=0, microsecond=0)
        if dt <= ref:
            dt = (ref + timedelta(hours=1)).replace(second=0, microsecond=0)
    else:
        dt = parsed_date.replace(
            hour=parsed_hour, minute=parsed_minute, second=0, microsecond=0
        )

    # Clean leftover connector words from title
    title = re.sub(r"\b(?:lúc|luc|vào|vao|ngày|ngay)\s*$", "", working, flags=re.IGNORECASE)
    title = re.sub(r"\s+", " ", title).strip(" ,.-")
    if not title:
        raise ValidationError(
            "Could not extract an event title from quick-add input."
        )

    offsets = sorted(set(reminder_offsets), reverse=True) if reminder_offsets else [15]
    return {
        "title": title,
        "date": dt.strftime("%Y-%m-%d"),
        "time": dt.strftime("%H:%M"),
        "location": location,
        "duration_minutes": duration_minutes,
        "priority": priority,
        "category": category,
        "recurrence": recurrence,
        "reminder_offsets": offsets,
        "reminder_minutes_before": offsets[0],
    }


def _ics_escape(value: str) -> str:
    return (
        (value or "")
        .replace("\\", "\\\\")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def export_events_ics(events: List[Event]) -> str:
    """Serialize one or more Events into an RFC 5545 iCalendar (.ics) document."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//SERS//Smart Event Reminder System//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    for ev in events:
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{ev.event_id}@sers.local",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{ev.event_datetime.strftime('%Y%m%dT%H%M%S')}",
                f"DTEND:{ev.end_datetime.strftime('%Y%m%dT%H%M%S')}",
                f"SUMMARY:{_ics_escape(ev.title)}",
                f"CATEGORIES:{_ics_escape(ev.category)}",
            ]
        )
        if ev.description:
            lines.append(f"DESCRIPTION:{_ics_escape(ev.description)}")
        if ev.location:
            lines.append(f"LOCATION:{_ics_escape(ev.location)}")
        if ev.recurrence in {"DAILY", "WEEKLY", "MONTHLY"}:
            lines.append(f"RRULE:FREQ={ev.recurrence}")
        for offset in ev.reminder_offsets:
            lines.extend(
                [
                    "BEGIN:VALARM",
                    "ACTION:DISPLAY",
                    f"TRIGGER:-PT{int(offset)}M",
                    f"DESCRIPTION:Reminder: {_ics_escape(ev.title)}",
                    "END:VALARM",
                ]
            )
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
