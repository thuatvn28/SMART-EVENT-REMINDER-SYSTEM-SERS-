"""Lightweight Web UI & REST API Server (Presentation Layer) for SERS.

Uses Python's built-in http.server so it runs with zero external dependencies:
    python -m sers.server [--host 127.0.0.1] [--port 8000] [--interval 30]

REST endpoints
--------------
GET    /api/events                    list events (optional ?owner=)
POST   /api/events                    create an event
GET    /api/events/{id}               get one event
PUT    /api/events/{id}               edit an event (reminder is rescheduled)
DELETE /api/events/{id}               delete an event
POST   /api/events/{id}/cancel        cancel an event
POST   /api/events/{id}/complete      mark a NOTIFIED event as COMPLETED
POST   /api/events/{id}/invite        invite a participant {"email": ...}
POST   /api/reminders/check           dispatch due reminders immediately
GET    /api/notifications             reminder delivery log (?event_id=&limit=)
GET    /api/status                    background scheduler status
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from .models import ValidationError
from .notification import (
    BackgroundReminderWorker,
    ConsoleNotificationChannel,
    ReminderScheduler,
)
from .repository import SQLiteEventRepository
from .service import EventService

INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Smart Event Reminder System (SERS)</title>
  <style>
    :root { --bg:#f5f7fb; --card:#ffffff; --primary:#1d4ed8; --text:#0f172a; --muted:#64748b; --border:#e2e8f0; }
    * { box-sizing: border-box; font-family: "Segoe UI", system-ui, sans-serif; }
    body { margin:0; background:var(--bg); color:var(--text); }
    header { background:#0f172a; color:#fff; padding:14px 28px; display:flex; flex-wrap:wrap; gap:12px; justify-content:space-between; align-items:center; }
    header .tools { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
    header input { width:220px; padding:7px 9px; border-radius:6px; border:1px solid #334155; background:#1e293b; color:#fff; }
    .status { font-size:.78rem; color:#94a3b8; }
    main { max-width:1040px; margin:24px auto; padding:0 16px; display:grid; grid-template-columns:340px 1fr; gap:20px; }
    .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:18px; box-shadow:0 1px 3px rgba(0,0,0,.05); }
    .wide { grid-column:1 / -1; }
    h2 { margin-top:0; font-size:1.1rem; display:flex; justify-content:space-between; align-items:center; }
    label { display:block; font-size:.85rem; color:var(--muted); margin:10px 0 4px; }
    input, textarea, select { width:100%; padding:8px 10px; border:1px solid var(--border); border-radius:6px; font-size:.92rem; }
    button { background:var(--primary); color:#fff; border:none; border-radius:6px; padding:9px 14px; cursor:pointer; font-weight:600; margin-top:12px; }
    button.secondary { background:#475569; }
    button.success { background:#15803d; }
    button.danger { background:#dc2626; }
    button.small { padding:5px 10px; font-size:.8rem; margin-top:0; }
    .row-actions { display:flex; gap:6px; flex-wrap:wrap; justify-content:flex-end; }
    .event-item { border:1px solid var(--border); border-radius:8px; padding:12px; margin-bottom:10px; display:flex; justify-content:space-between; align-items:flex-start; gap:12px; }
    .badge { display:inline-block; font-size:.72rem; font-weight:700; padding:2px 8px; border-radius:999px; background:#dbeafe; color:#1e40af; }
    .badge.CANCELLED { background:#fee2e2; color:#991b1b; }
    .badge.NOTIFIED { background:#fef3c7; color:#92400e; }
    .badge.COMPLETED { background:#dcfce7; color:#166534; }
    .meta { font-size:.8rem; color:var(--muted); }
    .msg { margin-top:10px; font-size:.86rem; color:#dc2626; }
    .msg.ok { color:#15803d; }
    .filters { display:flex; gap:8px; margin-bottom:12px; }
    .filters select, .filters input { width:auto; flex:1; }
    table { width:100%; border-collapse:collapse; font-size:.84rem; }
    th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--border); vertical-align:top; }
    th { color:var(--muted); font-weight:600; }
    @media (max-width:780px) { main { grid-template-columns:1fr; } }
  </style>
</head>
<body>
  <header>
    <div><strong>Smart Event Reminder System (SERS)</strong><br/><span id="workerStatus" class="status"></span></div>
    <div class="tools">
      <input id="owner" type="email" placeholder="Your email (event owner)" />
      <button class="secondary small" onclick="checkReminders()">Check Due Reminders Now</button>
    </div>
  </header>
  <main>
    <section class="card">
      <h2><span id="formTitle">Create New Event</span></h2>
      <input id="editId" type="hidden" />
      <label>Title *</label><input id="title" maxlength="120" placeholder="Sprint Review Meeting" />
      <label>Date *</label><input id="date" type="date" />
      <label>Time *</label><input id="time" type="time" />
      <label>Location (Optional)</label><input id="location" placeholder="Room 302 / Zoom" />
      <label>Description</label><textarea id="description" rows="2"></textarea>
      <label>Remind Minutes Before</label><input id="lead" type="number" value="15" min="0" max="10080" />
      <button id="saveBtn" onclick="saveEvent()">Save &amp; Schedule Reminder</button>
      <button id="cancelEditBtn" class="secondary" style="display:none" onclick="resetForm()">Cancel Edit</button>
      <div id="msg" class="msg"></div>
    </section>
    <section class="card">
      <h2>Events</h2>
      <div class="filters">
        <select id="statusFilter" onchange="renderEvents()">
          <option value="">All statuses</option>
          <option>SCHEDULED</option><option>NOTIFIED</option><option>COMPLETED</option><option>CANCELLED</option>
        </select>
        <input id="search" placeholder="Search title / location" oninput="renderEvents()" />
      </div>
      <div id="events">Loading...</div>
    </section>
    <section class="card wide">
      <h2>Notification Log <button class="secondary small" onclick="loadLogs()">Refresh</button></h2>
      <div id="logs">Loading...</div>
    </section>
  </main>
  <script>
    let EVENTS = [];
    const $ = (id) => document.getElementById(id);

    // Escape every user-supplied value before inserting it into HTML (prevents XSS).
    function esc(value) {
      return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
      })[ch]);
    }

    async function api(method, url, body) {
      const opts = { method, headers: {} };
      if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
      const res = await fetch(url, opts);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || ('Request failed: ' + res.status));
      return data;
    }

    function showMsg(text, ok) { const m = $('msg'); m.textContent = text; m.className = ok ? 'msg ok' : 'msg'; }

    async function loadEvents() {
      const data = await api('GET', '/api/events');
      EVENTS = data.events;
      renderEvents();
    }

    function renderEvents() {
      const status = $('statusFilter').value;
      const q = $('search').value.trim().toLowerCase();
      const list = EVENTS.filter(e => (!status || e.status === status) &&
        (!q || e.title.toLowerCase().includes(q) || (e.location || '').toLowerCase().includes(q)));
      const box = $('events');
      if (!list.length) { box.innerHTML = '<p style="color:#64748b">No matching events.</p>'; return; }
      box.innerHTML = list.map(e => {
        const id = esc(e.event_id);
        const active = e.status === 'SCHEDULED' || e.status === 'NOTIFIED';
        return `
        <div class="event-item">
          <div>
            <strong>${esc(e.title)}</strong> <span class="badge ${esc(e.status)}">${esc(e.status)}</span><br/>
            <span class="meta">${esc(e.date)} ${esc(e.time)}${e.location ? ' &bull; ' + esc(e.location) : ''} &bull; Remind ${esc(e.reminder_minutes_before)}m before</span><br/>
            <span class="meta">Owner: ${esc(e.owner_id)}${e.invitees.length ? ' &bull; Invitees: ' + e.invitees.map(esc).join(', ') : ''}</span>
            ${e.description ? `<p style="margin:4px 0 0;font-size:.86rem;color:#334155">${esc(e.description)}</p>` : ''}
          </div>
          <div class="row-actions">
            ${e.status === 'SCHEDULED' ? `<button class="small" data-action="edit" data-id="${id}">Edit</button>` : ''}
            ${active ? `<button class="small secondary" data-action="invite" data-id="${id}">Invite</button>` : ''}
            ${e.status === 'NOTIFIED' ? `<button class="small success" data-action="complete" data-id="${id}">Complete</button>` : ''}
            ${active ? `<button class="small secondary" data-action="cancel" data-id="${id}">Cancel</button>` : ''}
            <button class="small danger" data-action="delete" data-id="${id}">Delete</button>
          </div>
        </div>`;
      }).join('');
    }

    // One delegated click handler: no event IDs are ever interpolated into inline JS.
    $('events').addEventListener('click', async (ev) => {
      const btn = ev.target.closest('button[data-action]');
      if (!btn) return;
      const id = btn.dataset.id, action = btn.dataset.action;
      try {
        if (action === 'edit') return startEdit(id);
        if (action === 'invite') {
          const email = prompt('Invite participant by email:');
          if (!email) return;
          await api('POST', `/api/events/${encodeURIComponent(id)}/invite`, { email });
        }
        if (action === 'complete') await api('POST', `/api/events/${encodeURIComponent(id)}/complete`);
        if (action === 'cancel') await api('POST', `/api/events/${encodeURIComponent(id)}/cancel`);
        if (action === 'delete') {
          if (!confirm('Delete this event permanently?')) return;
          await api('DELETE', `/api/events/${encodeURIComponent(id)}`);
        }
        await loadEvents();
      } catch (err) { alert(err.message); }
    });

    function startEdit(id) {
      const e = EVENTS.find(x => x.event_id === id);
      if (!e) return;
      $('editId').value = e.event_id;
      $('title').value = e.title; $('date').value = e.date; $('time').value = e.time;
      $('location').value = e.location; $('description').value = e.description;
      $('lead').value = e.reminder_minutes_before;
      $('formTitle').textContent = 'Edit Event';
      $('saveBtn').textContent = 'Update & Reschedule Reminder';
      $('cancelEditBtn').style.display = '';
      showMsg('', true);
    }

    function resetForm() {
      ['editId', 'title', 'date', 'time', 'location', 'description'].forEach(k => $(k).value = '');
      $('lead').value = 15;
      $('formTitle').textContent = 'Create New Event';
      $('saveBtn').textContent = 'Save & Schedule Reminder';
      $('cancelEditBtn').style.display = 'none';
    }

    async function saveEvent() {
      const payload = {
        title: $('title').value, date: $('date').value, time: $('time').value,
        location: $('location').value, description: $('description').value,
        reminder_minutes_before: Number($('lead').value || 15),
      };
      const editId = $('editId').value;
      try {
        if (editId) {
          await api('PUT', `/api/events/${encodeURIComponent(editId)}`, payload);
          showMsg('Event updated and reminder rescheduled.', true);
        } else {
          payload.owner_id = $('owner').value.trim() || 'user@example.com';
          await api('POST', '/api/events', payload);
          showMsg('Event created and reminder scheduled.', true);
        }
        resetForm();
        await loadEvents();
      } catch (err) { showMsg(err.message, false); }
    }

    async function checkReminders() {
      const data = await api('POST', '/api/reminders/check');
      alert('Dispatched ' + data.dispatched + ' due reminder(s).');
      await Promise.all([loadEvents(), loadLogs()]);
    }

    async function loadLogs() {
      const data = await api('GET', '/api/notifications?limit=50');
      const box = $('logs');
      if (!data.notifications.length) { box.innerHTML = '<p style="color:#64748b">No reminders delivered yet.</p>'; return; }
      box.innerHTML = `<table><thead><tr><th>Sent at</th><th>Event</th><th>Recipient</th><th>Channel</th><th>Message</th></tr></thead><tbody>` +
        data.notifications.map(n => `<tr><td>${esc(n.sent_at.replace('T', ' '))}</td><td>${esc(n.event_id)}</td><td>${esc(n.recipient)}</td><td>${esc(n.channel)}</td><td>${esc(n.message)}</td></tr>`).join('') +
        `</tbody></table>`;
    }

    async function loadStatus() {
      try {
        const s = await api('GET', '/api/status');
        $('workerStatus').textContent = s.scheduler_running
          ? `Auto-reminder ON (every ${s.interval_seconds}s, ${s.run_count} checks)`
          : 'Auto-reminder OFF (use "Check Due Reminders Now")';
      } catch (err) { $('workerStatus').textContent = ''; }
    }

    $('owner').value = localStorage.getItem('sers_owner') || '';
    $('owner').addEventListener('change', () => localStorage.setItem('sers_owner', $('owner').value.trim()));
    async function refreshAll() { await Promise.all([loadEvents(), loadLogs(), loadStatus()]); }
    refreshAll();
    setInterval(refreshAll, 15000);  // pick up statuses changed by the background scheduler
  </script>
</body>
</html>
"""


def _event_id_from(parts: List[str]) -> str:
    """Extract the event id from a split path like ['', 'api', 'events', '{id}', ...]."""
    if len(parts) < 4 or not parts[3]:
        raise ValidationError("Event id is missing from the URL.")
    return parts[3]


def create_handler(
    service: EventService, worker: Optional[BackgroundReminderWorker] = None
):
    """Create an HTTP request handler bound to the given EventService."""

    class SERSRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Keep the console readable: only reminders are printed there.
            pass

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValidationError("Request body must be a JSON object.")
            return data

        def _handle(self, method: str) -> None:
            parsed = urlparse(self.path)
            parts = parsed.path.rstrip("/").split("/") if parsed.path != "/" else [""]
            query = parse_qs(parsed.query)
            try:
                self._route(method, parsed.path, parts, query)
            except ValidationError as exc:
                status = (
                    HTTPStatus.NOT_FOUND
                    if "not found" in str(exc).lower()
                    else HTTPStatus.BAD_REQUEST
                )
                self._send_json(status, {"error": str(exc)})
            except (ValueError, TypeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid request: {exc}"})

        def _route(
            self, method: str, path: str, parts: List[str], query: Dict[str, List[str]]
        ) -> None:
            is_events = len(parts) >= 3 and parts[1] == "api" and parts[2] == "events"

            if method == "GET":
                if path == "/":
                    body = INDEX_HTML.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if is_events and len(parts) == 3:
                    owner = query.get("owner", [None])[0]
                    events = [e.to_dict() for e in service.list_events(owner_id=owner)]
                    self._send_json(HTTPStatus.OK, {"events": events})
                    return
                if is_events and len(parts) == 4:
                    event = service.get_event(_event_id_from(parts))
                    if event is None:
                        raise ValidationError(f"Event '{parts[3]}' not found.")
                    self._send_json(HTTPStatus.OK, {"event": event.to_dict()})
                    return
                if path.rstrip("/") == "/api/notifications":
                    event_id = query.get("event_id", [None])[0]
                    limit = int(query.get("limit", ["100"])[0])
                    records = service.list_notifications(event_id=event_id, limit=limit)
                    self._send_json(
                        HTTPStatus.OK, {"notifications": [r.to_dict() for r in records]}
                    )
                    return
                if path.rstrip("/") == "/api/status":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "scheduler_running": bool(worker and worker.is_running),
                            "interval_seconds": worker.interval_seconds if worker else None,
                            "run_count": worker.run_count if worker else 0,
                            "last_run_at": (
                                worker.last_run_at.isoformat(timespec="seconds")
                                if worker and worker.last_run_at
                                else None
                            ),
                        },
                    )
                    return

            elif method == "POST":
                if is_events and len(parts) == 3:
                    data = self._read_json()
                    ev = service.create_event(
                        title=data.get("title", ""),
                        date_str=data.get("date", ""),
                        time_str=data.get("time", ""),
                        owner_id=data.get("owner_id") or "user@example.com",
                        description=data.get("description", ""),
                        location=data.get("location", ""),
                        reminder_minutes_before=int(data.get("reminder_minutes_before", 15)),
                    )
                    self._send_json(HTTPStatus.CREATED, {"event": ev.to_dict()})
                    return
                if is_events and len(parts) == 5:
                    event_id, action = _event_id_from(parts), parts[4]
                    if action == "cancel":
                        ev = service.cancel_event(event_id)
                    elif action == "complete":
                        ev = service.complete_event(event_id)
                    elif action == "invite":
                        ev = service.invite_participant(
                            event_id, str(self._read_json().get("email", ""))
                        )
                    else:
                        ev = None
                    if ev is not None:
                        self._send_json(HTTPStatus.OK, {"event": ev.to_dict()})
                        return
                if path.rstrip("/") == "/api/reminders/check":
                    sent = service.check_and_send_reminders()
                    self._send_json(HTTPStatus.OK, {"dispatched": len(sent)})
                    return

            elif method == "PUT":
                if is_events and len(parts) == 4:
                    data = self._read_json()
                    lead = data.get("reminder_minutes_before")
                    ev = service.update_event(
                        _event_id_from(parts),
                        title=data.get("title"),
                        date_str=data.get("date"),
                        time_str=data.get("time"),
                        description=data.get("description"),
                        location=data.get("location"),
                        reminder_minutes_before=int(lead) if lead is not None else None,
                    )
                    self._send_json(HTTPStatus.OK, {"event": ev.to_dict()})
                    return

            elif method == "DELETE":
                if is_events and len(parts) == 4:
                    if service.delete_event(_event_id_from(parts)):
                        self._send_json(HTTPStatus.OK, {"deleted": True})
                    else:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Event not found"})
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

        def do_PUT(self) -> None:
            self._handle("PUT")

        def do_DELETE(self) -> None:
            self._handle("DELETE")

    return SERSRequestHandler


def build_app(
    db_path: str = "sers.db", interval_seconds: float = 30.0
) -> "tuple[EventService, BackgroundReminderWorker]":
    """Wire repository, scheduler, service and background worker together."""
    repo = SQLiteEventRepository(db_path=db_path)
    scheduler = ReminderScheduler(repo, ConsoleNotificationChannel())
    service = EventService(repo, scheduler)
    worker = BackgroundReminderWorker(
        service.check_and_send_reminders, interval_seconds=interval_seconds
    )
    return service, worker


def run_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: str = "sers.db",
    interval_seconds: float = 30.0,
    auto_reminders: bool = True,
) -> None:
    service, worker = build_app(db_path, interval_seconds)
    if auto_reminders:
        worker.start()
    server = ThreadingHTTPServer((host, port), create_handler(service, worker))
    print(f"SERS web app running at http://{host}:{port}")
    if auto_reminders:
        print(f"Background reminder scheduler: checking every {interval_seconds:g}s")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        worker.stop()
        server.server_close()


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="sers.server", description="SERS Web UI & REST API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="sers.db")
    parser.add_argument("--interval", type=float, default=30.0,
                        help="Seconds between automatic reminder checks (default: 30)")
    parser.add_argument("--no-auto", action="store_true",
                        help="Disable the background reminder scheduler")
    args = parser.parse_args(argv)
    run_server(args.host, args.port, args.db, args.interval, not args.no_auto)


if __name__ == "__main__":
    main()
