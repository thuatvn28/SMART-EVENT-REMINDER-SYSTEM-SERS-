"""Lightweight Web UI & REST API Server (Presentation Layer) for SERS.

Uses Python's built-in http.server so it runs with zero external dependencies:
    python -m sers.server [--host 127.0.0.1] [--port 8000] [--interval 30]

REST & SSE endpoints
--------------------
GET    /api/events                    list events (optional ?owner=)
POST   /api/events                    create an event (returns conflicts if any)
POST   /api/events/quick-add          parse natural language & create event
GET    /api/events/export.ics         download all active events as .ics
GET    /api/events/{id}               get one event
PUT    /api/events/{id}               edit an event (reschedules reminders)
DELETE /api/events/{id}               delete an event
GET    /api/events/{id}/ics           download single event as .ics
POST   /api/events/{id}/cancel        cancel an event
POST   /api/events/{id}/complete      mark NOTIFIED as COMPLETED (+ next recurrence)
POST   /api/events/{id}/invite        invite a participant {"email": ...}
POST   /api/events/{id}/snooze        snooze reminder {"minutes": 10}
POST   /api/reminders/check           dispatch due reminders immediately
GET    /api/notifications             reminder delivery log (?event_id=&limit=)
GET    /api/status                    background scheduler status
GET    /api/stream                    Server-Sent Events for live browser alerts
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import queue
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .models import ValidationError
from .notification import (
    BackgroundReminderWorker,
    ConsoleNotificationChannel,
    RealtimeEventBus,
    ReminderScheduler,
)
from .repository import SQLiteEventRepository
from .service import EventService

INDEX_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Smart Event Reminder System (SERS)</title>
  <style>
    :root {
      --bg:#f1f5f9; --card:#ffffff; --card-alt:#f8fafc; --primary:#2563eb; --primary-hover:#1d4ed8;
      --text:#0f172a; --muted:#64748b; --border:#e2e8f0; --header:#0f172a; --input-bg:#ffffff;
      --danger:#dc2626; --success:#15803d; --warn:#d97706; --shadow:0 2px 8px rgba(15,23,42,.06);
    }
    body.dark {
      --bg:#0b1120; --card:#111827; --card-alt:#1e293b; --primary:#3b82f6; --primary-hover:#60a5fa;
      --text:#f1f5f9; --muted:#94a3b8; --border:#334155; --header:#020617; --input-bg:#1e293b;
      --shadow:0 2px 10px rgba(0,0,0,.35);
    }
    * { box-sizing:border-box; font-family:"Segoe UI",system-ui,-apple-system,sans-serif; }
    body { margin:0; background:var(--bg); color:var(--text); transition:background .2s,color .2s; }
    header { background:var(--header); color:#fff; padding:12px 24px; display:flex; flex-wrap:wrap; gap:12px; justify-content:space-between; align-items:center; border-bottom:1px solid #1e293b; }
    .brand { display:flex; flex-direction:column; gap:2px; }
    .brand strong { font-size:1.05rem; letter-spacing:.2px; }
    .status { font-size:.76rem; color:#94a3b8; display:flex; align-items:center; gap:6px; }
    .dot { width:8px; height:8px; border-radius:50%; background:#22c55e; display:inline-block; }
    .dot.off { background:#64748b; }
    .tools { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
    header input { width:205px; padding:6px 10px; border-radius:6px; border:1px solid #334155; background:#1e293b; color:#fff; font-size:.85rem; }
    .container { max-width:1180px; margin:18px auto; padding:0 16px 40px; }
    .stats { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-bottom:16px; }
    .stat { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:12px 16px; box-shadow:var(--shadow); display:flex; justify-content:space-between; align-items:center; }
    .stat .num { font-size:1.5rem; font-weight:700; }
    .stat .lbl { font-size:.78rem; color:var(--muted); text-transform:uppercase; letter-spacing:.4px; }
    .quick-bar { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:12px 14px; margin-bottom:18px; box-shadow:var(--shadow); display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
    .quick-bar input { flex:1; min-width:240px; padding:10px 12px; border:1px solid var(--border); border-radius:8px; background:var(--input-bg); color:var(--text); font-size:.93rem; }
    .quick-hint { width:100%; font-size:.76rem; color:var(--muted); margin-top:-4px; }
    main { display:grid; grid-template-columns:360px 1fr; gap:18px; align-items:start; }
    .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:18px; box-shadow:var(--shadow); }
    .wide { grid-column:1 / -1; margin-top:18px; }
    h2 { margin:0 0 12px; font-size:1.05rem; display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }
    label { display:block; font-size:.8rem; color:var(--muted); margin:9px 0 3px; font-weight:600; }
    input, textarea, select { width:100%; padding:8px 10px; border:1px solid var(--border); border-radius:6px; font-size:.9rem; background:var(--input-bg); color:var(--text); }
    .grid2 { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
    .grid3 { display:grid; grid-template-columns:1fr 1fr 1fr; gap:8px; }
    button { background:var(--primary); color:#fff; border:none; border-radius:6px; padding:8px 13px; cursor:pointer; font-weight:600; font-size:.85rem; transition:opacity .15s,background .15s; }
    button:hover { background:var(--primary-hover); }
    button.secondary { background:#475569; }
    button.secondary:hover { background:#334155; }
    button.ghost { background:transparent; color:var(--text); border:1px solid var(--border); }
    button.ghost:hover { background:var(--card-alt); }
    button.success { background:var(--success); }
    button.warn { background:var(--warn); }
    button.danger { background:var(--danger); }
    button.small { padding:5px 9px; font-size:.78rem; }
    button.active-tab { background:var(--primary); color:#fff; border-color:var(--primary); }
    .chips { display:flex; gap:6px; flex-wrap:wrap; margin-top:6px; }
    .chip { font-size:.74rem; padding:3px 8px; border-radius:999px; border:1px solid var(--border); background:var(--card-alt); color:var(--text); cursor:pointer; }
    .chip:hover { border-color:var(--primary); color:var(--primary); }
    .form-actions { display:flex; gap:8px; margin-top:14px; }
    .filters { display:grid; grid-template-columns:130px 120px 120px 1fr; gap:8px; margin-bottom:12px; }
    .event-item { border:1px solid var(--border); border-left:4px solid #3b82f6; border-radius:8px; padding:12px; margin-bottom:10px; display:flex; justify-content:space-between; align-items:flex-start; gap:12px; background:var(--card-alt); }
    .event-item.prio-HIGH { border-left-color:#dc2626; }
    .event-item.prio-LOW { border-left-color:#64748b; }
    .row-actions { display:flex; gap:5px; flex-wrap:wrap; justify-content:flex-end; max-width:260px; }
    .badge { display:inline-block; font-size:.7rem; font-weight:700; padding:2px 7px; border-radius:999px; background:#dbeafe; color:#1e40af; vertical-align:middle; }
    .badge.CANCELLED { background:#fee2e2; color:#991b1b; }
    .badge.NOTIFIED { background:#fef3c7; color:#92400e; }
    .badge.COMPLETED { background:#dcfce7; color:#166534; }
    .badge.prio-HIGH { background:#fee2e2; color:#b91c1c; }
    .badge.prio-MEDIUM { background:#e0f2fe; color:#0369a1; }
    .badge.prio-LOW { background:#e2e8f0; color:#475569; }
    .badge.cat { background:#ede9fe; color:#5b21b6; }
    .badge.rec { background:#cffafe; color:#0e7490; }
    .badge.countdown { background:#fef9c3; color:#854d0e; }
    .meta { font-size:.8rem; color:var(--muted); display:block; margin-top:3px; }
    .msg { margin-top:8px; font-size:.84rem; color:var(--danger); min-height:18px; }
    .msg.ok { color:var(--success); }
    /* Calendar grid */
    .cal-head { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; }
    .cal-grid { display:grid; grid-template-columns:repeat(7,1fr); gap:4px; }
    .cal-dow { text-align:center; font-size:.75rem; font-weight:700; color:var(--muted); padding:4px 0; }
    .cal-day { min-height:84px; border:1px solid var(--border); border-radius:6px; padding:4px; background:var(--card-alt); cursor:pointer; display:flex; flex-direction:column; gap:3px; }
    .cal-day.other { opacity:.42; }
    .cal-day.today { border-color:var(--primary); box-shadow:inset 0 0 0 1px var(--primary); }
    .cal-day-num { font-size:.76rem; font-weight:700; color:var(--muted); }
    .cal-day.today .cal-day-num { color:var(--primary); }
    .cal-pill { font-size:.7rem; padding:2px 5px; border-radius:4px; background:#dbeafe; color:#1e3a8a; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .cal-pill.prio-HIGH { background:#fee2e2; color:#991b1b; }
    .cal-pill.COMPLETED { background:#dcfce7; color:#166534; text-decoration:line-through; }
    .cal-pill.CANCELLED { background:#e2e8f0; color:#64748b; text-decoration:line-through; }
    table { width:100%; border-collapse:collapse; font-size:.83rem; }
    th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--border); vertical-align:top; }
    th { color:var(--muted); font-weight:600; }
    /* Toast & Floating Reminder Alerts */
    #toasts { position:fixed; right:18px; bottom:18px; z-index:999; display:flex; flex-direction:column; gap:10px; max-width:380px; width:calc(100vw - 36px); }
    .toast { background:var(--card); color:var(--text); border:1px solid var(--border); border-left:4px solid var(--primary); border-radius:10px; padding:12px 14px; box-shadow:0 10px 28px rgba(0,0,0,.22); animation:slideIn .2s ease-out; }
    .toast.ok { border-left-color:var(--success); }
    .toast.warn { border-left-color:var(--warn); }
    .toast.err { border-left-color:var(--danger); }
    .toast.alert { border-left-color:#ef4444; border-width:1px 1px 1px 5px; }
    .toast-head { display:flex; justify-content:space-between; align-items:center; gap:8px; font-weight:700; font-size:.9rem; margin-bottom:4px; }
    .toast-body { font-size:.84rem; color:var(--muted); }
    .toast-actions { display:flex; gap:6px; margin-top:8px; flex-wrap:wrap; }
    @keyframes slideIn { from { transform:translateY(14px); opacity:0; } to { transform:none; opacity:1; } }
    /* Modal */
    .modal-backdrop { position:fixed; inset:0; background:rgba(2,6,23,.55); display:none; align-items:center; justify-content:center; z-index:900; padding:16px; }
    .modal-backdrop.open { display:flex; }
    .modal { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:20px; width:100%; max-width:400px; box-shadow:0 20px 45px rgba(0,0,0,.3); }
    .modal h3 { margin:0 0 10px; font-size:1.05rem; }
    @media (max-width:900px) { main { grid-template-columns:1fr; } .stats { grid-template-columns:repeat(2,1fr); } .filters { grid-template-columns:1fr 1fr; } }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <strong>Smart Event Reminder System (SERS)</strong>
      <span id="workerStatus" class="status"><span class="dot off"></span> Đang kết nối...</span>
    </div>
    <div class="tools">
      <input id="owner" type="email" placeholder="Email của bạn (owner)" />
      <button id="notifBtn" class="secondary small" onclick="enableBrowserNotifications()" title="Bật thông báo desktop & âm thanh">🔔 Thông báo</button>
      <button id="themeBtn" class="secondary small" onclick="toggleTheme()" title="Chuyển chế độ Sáng/Tối">🌙</button>
      <button class="secondary small" onclick="window.location='/api/events/export.ics'" title="Tải toàn bộ lịch .ics">⬇ .ics</button>
      <button class="small" onclick="checkReminders()">Kiểm tra nhắc ngay</button>
    </div>
  </header>

  <div class="container">
    <section class="stats">
      <div class="stat"><div><div class="lbl">Hôm nay</div><div id="stToday" class="num">0</div></div><span>📅</span></div>
      <div class="stat"><div><div class="lbl">Sắp tới</div><div id="stScheduled" class="num">0</div></div><span>⏰</span></div>
      <div class="stat"><div><div class="lbl">Đã nhắc</div><div id="stNotified" class="num">0</div></div><span>🔔</span></div>
      <div class="stat"><div><div class="lbl">Hoàn tất</div><div id="stCompleted" class="num">0</div></div><span>✅</span></div>
    </section>

    <form class="quick-bar" onsubmit="event.preventDefault(); quickAdd();">
      <input id="quickInput" placeholder="⚡ Nhập nhanh: VD &quot;Họp nhóm ngày mai 14:30 ở phòng 302 nhắc trước 30p 1h lặp hàng tuần #Work !high&quot;" />
      <button type="submit">⚡ Thêm nhanh</button>
      <div class="quick-hint">Hỗ trợ tiếng Việt &amp; Anh: ngày/giờ (<i>hôm nay, ngày mai, thứ 6, 20/12, 14:30</i>), địa điểm (<i>ở/tại/at</i>), nhiều mốc nhắc (<i>nhắc 1h 15p</i>), lặp (<i>hàng ngày/tuần/tháng</i>), thẻ (<i>#Work</i>), ưu tiên (<i>!high</i>). Phím tắt: <b>N</b> tạo mới, <b>/</b> tìm kiếm.</div>
    </form>

    <main>
      <section class="card">
        <h2><span id="formTitle">Tạo sự kiện mới</span></h2>
        <form id="eventForm" onsubmit="event.preventDefault(); saveEvent();">
          <input id="editId" type="hidden" />
          <label>Tiêu đề *</label>
          <input id="title" maxlength="120" required placeholder="Sprint Review Meeting" />
          <div class="grid2">
            <div><label>Ngày *</label><input id="date" type="date" required /></div>
            <div><label>Giờ *</label><input id="time" type="time" required /></div>
          </div>
          <div class="grid2">
            <div><label>Thời lượng (phút)</label><input id="duration" type="number" value="60" min="1" max="10080" /></div>
            <div><label>Địa điểm</label><input id="location" placeholder="Phòng 302 / Zoom" /></div>
          </div>
          <div class="grid3">
            <div>
              <label>Ưu tiên</label>
              <select id="priority"><option value="HIGH">High</option><option value="MEDIUM" selected>Medium</option><option value="LOW">Low</option></select>
            </div>
            <div>
              <label>Danh mục</label>
              <input id="category" list="catList" value="General" maxlength="30" />
              <datalist id="catList"><option value="General"></option><option value="Work"></option><option value="Study"></option><option value="Deadline"></option><option value="Personal"></option></datalist>
            </div>
            <div>
              <label>Lặp lại</label>
              <select id="recurrence"><option value="NONE">Không</option><option value="DAILY">Hàng ngày</option><option value="WEEKLY">Hàng tuần</option><option value="MONTHLY">Hàng tháng</option></select>
            </div>
          </div>
          <label>Các mốc nhắc trước (phút, cách nhau bởi dấu phẩy)</label>
          <input id="offsets" value="15" placeholder="VD: 1440, 60, 15" />
          <div class="chips">
            <span class="chip" onclick="setOffsets('15')">15p</span>
            <span class="chip" onclick="setOffsets('60, 15')">1h + 15p</span>
            <span class="chip" onclick="setOffsets('1440, 60, 15')">1 ngày + 1h + 15p</span>
            <span class="chip" onclick="setOffsets('0')">Đúng giờ</span>
          </div>
          <label>Mô tả</label>
          <textarea id="description" rows="2" placeholder="Ghi chú thêm..."></textarea>
          <div class="form-actions">
            <button id="saveBtn" type="submit" style="flex:1">Lưu &amp; Lập lịch nhắc</button>
            <button id="cancelEditBtn" type="button" class="secondary" style="display:none" onclick="resetForm()">Hủy sửa</button>
          </div>
          <div id="msg" class="msg"></div>
        </form>
      </section>

      <section class="card">
        <h2>
          <span>Danh sách sự kiện</span>
          <span style="display:flex;gap:6px">
            <button id="viewListBtn" class="ghost small active-tab" onclick="setView('list')">📋 Danh sách</button>
            <button id="viewCalBtn" class="ghost small" onclick="setView('calendar')">🗓️ Lịch tháng</button>
          </span>
        </h2>
        <div class="filters">
          <select id="statusFilter" onchange="renderCurrentView()">
            <option value="">Tất cả trạng thái</option>
            <option>SCHEDULED</option><option>NOTIFIED</option><option>COMPLETED</option><option>CANCELLED</option>
          </select>
          <select id="priorityFilter" onchange="renderCurrentView()">
            <option value="">Mọi ưu tiên</option>
            <option value="HIGH">High</option><option value="MEDIUM">Medium</option><option value="LOW">Low</option>
          </select>
          <select id="categoryFilter" onchange="renderCurrentView()">
            <option value="">Mọi danh mục</option>
          </select>
          <input id="search" placeholder="🔍 Tìm tiêu đề, địa điểm..." oninput="renderCurrentView()" />
        </div>
        <div id="events">Đang tải...</div>
        <div id="calendarView" style="display:none"></div>
      </section>
    </main>

    <section class="card wide">
      <h2>
        <span>Nhật ký thông báo (Notification Log)</span>
        <button class="secondary small" onclick="loadLogs()">Làm mới</button>
      </h2>
      <div id="logs">Đang tải...</div>
    </section>
  </div>

  <div id="toasts"></div>

  <div id="modalBackdrop" class="modal-backdrop" onclick="if(event.target===this) closeModal();">
    <div class="modal">
      <h3 id="modalTitle"></h3>
      <div id="modalBody"></div>
      <div class="form-actions" style="justify-content:flex-end">
        <button type="button" class="ghost" onclick="closeModal()">Đóng</button>
        <button id="modalConfirmBtn" type="button">Xác nhận</button>
      </div>
    </div>
  </div>

  <script>
    let EVENTS = [];
    let CURRENT_VIEW = 'list';
    let CAL_MONTH = new Date(); CAL_MONTH.setDate(1);
    let SOUND_ENABLED = localStorage.getItem('sers_sound') !== 'off';
    let MODAL_HANDLER = null;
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
    function setOffsets(val) { $('offsets').value = val; }

    function playChime() {
      if (!SOUND_ENABLED) return;
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        [880, 1174.66].forEach((freq, i) => {
          const osc = ctx.createOscillator(), gain = ctx.createGain();
          osc.type = 'sine'; osc.frequency.value = freq;
          gain.gain.setValueAtTime(0.001, ctx.currentTime + i * 0.16);
          gain.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + i * 0.16 + 0.02);
          gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.16 + 0.35);
          osc.connect(gain); gain.connect(ctx.destination);
          osc.start(ctx.currentTime + i * 0.16); osc.stop(ctx.currentTime + i * 0.16 + 0.36);
        });
      } catch (_) {}
    }

    function showToast(title, body, kind = 'ok', ttlMs = 4500) {
      const el = document.createElement('div');
      el.className = `toast ${kind}`;
      el.innerHTML = `<div class="toast-head"><span>${esc(title)}</span><button class="ghost small" style="padding:1px 6px" onclick="this.closest('.toast').remove()">✕</button></div><div class="toast-body">${esc(body)}</div>`;
      $('toasts').appendChild(el);
      if (ttlMs > 0) setTimeout(() => el.remove(), ttlMs);
      return el;
    }

    function showReminderPopup(payload) {
      playChime();
      const el = document.createElement('div');
      el.className = 'toast alert';
      const eid = esc(payload.event_id);
      el.innerHTML = `
        <div class="toast-head"><span>🔔 Nhắc nhở: ${esc(payload.title)}</span><button class="ghost small" style="padding:1px 6px" onclick="this.closest('.toast').remove()">✕</button></div>
        <div class="toast-body">${esc(payload.date)} ${esc(payload.time)}${payload.location ? ' • ' + esc(payload.location) : ''}<br/>${esc(payload.message)}</div>
        <div class="toast-actions">
          <button class="small warn" data-popup-snooze="${eid}" data-min="5">⏰ +5p</button>
          <button class="small warn" data-popup-snooze="${eid}" data-min="15">⏰ +15p</button>
          <button class="small success" data-popup-complete="${eid}">✅ Hoàn tất</button>
        </div>`;
      $('toasts').appendChild(el);

      if ('Notification' in window && Notification.permission === 'granted') {
        try {
          new Notification('SERS: ' + payload.title, { body: payload.message });
        } catch (_) {}
      }
    }

    $('toasts').addEventListener('click', async (ev) => {
      const snoozeBtn = ev.target.closest('button[data-popup-snooze]');
      const compBtn = ev.target.closest('button[data-popup-complete]');
      try {
        if (snoozeBtn) {
          const eid = snoozeBtn.dataset.popupSnooze, mins = Number(snoozeBtn.dataset.min);
          await api('POST', `/api/events/${encodeURIComponent(eid)}/snooze`, { minutes: mins });
          snoozeBtn.closest('.toast').remove();
          showToast('Đã hoãn nhắc nhở', `Sẽ nhắc lại sau ${mins} phút.`, 'ok');
        } else if (compBtn) {
          const eid = compBtn.dataset.popupComplete;
          const res = await api('POST', `/api/events/${encodeURIComponent(eid)}/complete`);
          compBtn.closest('.toast').remove();
          showToast('Đã hoàn tất sự kiện', res.next_event ? `Đã tự tạo kỳ lặp tiếp theo (${res.next_event.date} ${res.next_event.time}).` : 'Trạng thái: COMPLETED.', 'ok');
          await loadEvents();
        }
      } catch (err) { showToast('Lỗi', err.message, 'err'); }
    });

    async function enableBrowserNotifications() {
      if (!('Notification' in window)) {
        showToast('Trình duyệt không hỗ trợ', 'Vẫn hiển thị thông báo nổi ngay trên trang web.', 'warn');
        return;
      }
      const perm = await Notification.requestPermission();
      updateNotifBtn();
      if (perm === 'granted') {
        playChime();
        showToast('Đã bật thông báo nổi', 'Bạn sẽ nhận thông báo góc màn hình + âm thanh khi đến giờ nhắc.', 'ok');
      } else {
        showToast('Chưa cấp quyền thông báo hệ thống', 'Thông báo nổi vẫn hiển thị ngay trong tab SERS.', 'warn');
      }
    }

    function updateNotifBtn() {
      const btn = $('notifBtn');
      if ('Notification' in window && Notification.permission === 'granted') {
        btn.textContent = '🔔 Đã bật TB'; btn.className = 'success small';
      }
    }

    function applyTheme() {
      const dark = localStorage.getItem('sers_theme') === 'dark';
      document.body.classList.toggle('dark', dark);
      $('themeBtn').textContent = dark ? '☀️' : '🌙';
    }
    function toggleTheme() {
      const next = document.body.classList.contains('dark') ? 'light' : 'dark';
      localStorage.setItem('sers_theme', next); applyTheme();
    }

    function openModal(title, bodyHtml, confirmLabel, onConfirm) {
      $('modalTitle').textContent = title;
      $('modalBody').innerHTML = bodyHtml;
      $('modalConfirmBtn').textContent = confirmLabel;
      MODAL_HANDLER = onConfirm;
      $('modalBackdrop').classList.add('open');
      const firstInput = $('modalBody').querySelector('input,select');
      if (firstInput) setTimeout(() => firstInput.focus(), 40);
    }
    function closeModal() { $('modalBackdrop').classList.remove('open'); MODAL_HANDLER = null; }
    $('modalConfirmBtn').addEventListener('click', async () => {
      if (!MODAL_HANDLER) return;
      try { await MODAL_HANDLER(); closeModal(); } catch (err) { showToast('Lỗi', err.message, 'err'); }
    });

    function defaultDateTime() {
      const d = new Date(); d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1);
      const pad = (n) => String(n).padStart(2, '0');
      return {
        date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
        time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
      };
    }

    function formatCountdown(isoStr, status) {
      if (status === 'COMPLETED' || status === 'CANCELLED') return '';
      const diffMs = new Date(isoStr) - new Date();
      if (diffMs <= 0) return 'Đã đến giờ';
      const mins = Math.floor(diffMs / 60000);
      if (mins < 60) return `Còn ${mins}p`;
      const hrs = Math.floor(mins / 60), remM = mins % 60;
      if (hrs < 24) return `Còn ${hrs}h ${remM}p`;
      const days = Math.floor(hrs / 24);
      return `Còn ${days} ngày ${hrs % 24}h`;
    }

    function updateStats() {
      const pad = (n) => String(n).padStart(2, '0');
      const now = new Date();
      const todayStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
      $('stToday').textContent = EVENTS.filter(e => e.date === todayStr && e.status !== 'CANCELLED').length;
      $('stScheduled').textContent = EVENTS.filter(e => e.status === 'SCHEDULED').length;
      $('stNotified').textContent = EVENTS.filter(e => e.status === 'NOTIFIED').length;
      $('stCompleted').textContent = EVENTS.filter(e => e.status === 'COMPLETED').length;
    }

    function syncCategoryFilter() {
      const sel = $('categoryFilter'), cur = sel.value;
      const cats = [...new Set(EVENTS.map(e => e.category || 'General'))].sort();
      sel.innerHTML = '<option value="">Mọi danh mục</option>' + cats.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
      if (cats.includes(cur)) sel.value = cur;
    }

    function filteredEvents() {
      const status = $('statusFilter').value;
      const prio = $('priorityFilter').value;
      const cat = $('categoryFilter').value;
      const q = $('search').value.trim().toLowerCase();
      return EVENTS.filter(e =>
        (!status || e.status === status) &&
        (!prio || e.priority === prio) &&
        (!cat || e.category === cat) &&
        (!q || e.title.toLowerCase().includes(q) || (e.location || '').toLowerCase().includes(q) || (e.description || '').toLowerCase().includes(q))
      );
    }

    async function loadEvents() {
      const data = await api('GET', '/api/events');
      EVENTS = data.events;
      updateStats();
      syncCategoryFilter();
      renderCurrentView();
    }

    function setView(view) {
      CURRENT_VIEW = view;
      $('viewListBtn').classList.toggle('active-tab', view === 'list');
      $('viewCalBtn').classList.toggle('active-tab', view === 'calendar');
      $('events').style.display = view === 'list' ? '' : 'none';
      $('calendarView').style.display = view === 'calendar' ? '' : 'none';
      renderCurrentView();
    }

    function renderCurrentView() {
      if (CURRENT_VIEW === 'list') renderEvents();
      else renderCalendar();
    }

    function renderEvents() {
      const list = filteredEvents();
      const box = $('events');
      if (!list.length) { box.innerHTML = '<p style="color:var(--muted)">Không có sự kiện nào phù hợp.</p>'; return; }
      box.innerHTML = list.map(e => {
        const id = esc(e.event_id);
        const active = e.status === 'SCHEDULED' || e.status === 'NOTIFIED';
        const cd = formatCountdown(e.event_datetime, e.status);
        const offsetsText = (e.reminder_offsets && e.reminder_offsets.length ? e.reminder_offsets : [e.reminder_minutes_before]).map(m => m + 'p').join(', ');
        return `
        <div class="event-item prio-${esc(e.priority)}">
          <div style="flex:1;min-width:0">
            <div>
              <strong>${esc(e.title)}</strong>
              <span class="badge ${esc(e.status)}">${esc(e.status)}</span>
              <span class="badge prio-${esc(e.priority)}">${esc(e.priority)}</span>
              <span class="badge cat">#${esc(e.category)}</span>
              ${e.recurrence && e.recurrence !== 'NONE' ? `<span class="badge rec">🔁 ${esc(e.recurrence)}</span>` : ''}
              ${cd ? `<span class="badge countdown">⏱ ${esc(cd)}</span>` : ''}
            </div>
            <span class="meta">📅 ${esc(e.date)} ${esc(e.time)} (${esc(e.duration_minutes)}p)${e.location ? ' • 📍 ' + esc(e.location) : ''} • 🔔 Nhắc trước: ${esc(offsetsText)}</span>
            <span class="meta">👤 ${esc(e.owner_id)}${e.invitees.length ? ' • 👥 ' + e.invitees.map(esc).join(', ') : ''}</span>
            ${e.description ? `<p style="margin:5px 0 0;font-size:.85rem;color:var(--text);opacity:.88">${esc(e.description)}</p>` : ''}
          </div>
          <div class="row-actions">
            ${e.status === 'SCHEDULED' ? `<button class="small" data-action="edit" data-id="${id}">Sửa</button>` : ''}
            ${active ? `<button class="small warn" data-action="snooze" data-id="${id}">⏰ Hoãn</button>` : ''}
            ${active ? `<button class="small secondary" data-action="invite" data-id="${id}">Mời</button>` : ''}
            ${e.status === 'NOTIFIED' ? `<button class="small success" data-action="complete" data-id="${id}">Hoàn tất</button>` : ''}
            ${active ? `<button class="small secondary" data-action="cancel" data-id="${id}">Hủy</button>` : ''}
            <button class="small ghost" data-action="ics" data-id="${id}" title="Tải file .ics">.ics</button>
            <button class="small danger" data-action="delete" data-id="${id}">Xóa</button>
          </div>
        </div>`;
      }).join('');
    }

    function renderCalendar() {
      const box = $('calendarView');
      const year = CAL_MONTH.getFullYear(), month = CAL_MONTH.getMonth();
      const first = new Date(year, month, 1);
      const startDow = (first.getDay() + 6) % 7; // Mon=0..Sun=6
      const gridStart = new Date(year, month, 1 - startDow);
      const pad = (n) => String(n).padStart(2, '0');
      const now = new Date();
      const todayKey = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;

      const byDate = {};
      for (const e of filteredEvents()) {
        (byDate[e.date] = byDate[e.date] || []).push(e);
      }

      let cells = ['T2','T3','T4','T5','T6','T7','CN'].map(d => `<div class="cal-dow">${d}</div>`).join('');
      for (let i = 0; i < 42; i++) {
        const d = new Date(gridStart); d.setDate(gridStart.getDate() + i);
        const key = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
        const cls = ['cal-day', d.getMonth() !== month ? 'other' : '', key === todayKey ? 'today' : ''].join(' ');
        const pills = (byDate[key] || []).slice(0, 3).map(e =>
          `<div class="cal-pill prio-${esc(e.priority)} ${esc(e.status)}" data-cal-event="${esc(e.event_id)}" title="${esc(e.time + ' ' + e.title)}">${esc(e.time)} ${esc(e.title)}</div>`
        ).join('');
        const extra = (byDate[key] || []).length > 3 ? `<div style="font-size:.68rem;color:var(--muted)">+${byDate[key].length - 3} nữa</div>` : '';
        cells += `<div class="${cls}" data-cal-date="${key}"><div class="cal-day-num">${d.getDate()}</div>${pills}${extra}</div>`;
      }
      box.innerHTML = `
        <div class="cal-head">
          <button class="ghost small" onclick="shiftMonth(-1)">◀ Tháng trước</button>
          <strong>Tháng ${month + 1} / ${year}</strong>
          <div style="display:flex;gap:6px">
            <button class="ghost small" onclick="CAL_MONTH=new Date();CAL_MONTH.setDate(1);renderCalendar();">Hôm nay</button>
            <button class="ghost small" onclick="shiftMonth(1)">Tháng sau ▶</button>
          </div>
        </div>
        <div class="cal-grid">${cells}</div>`;
    }
    function shiftMonth(delta) { CAL_MONTH.setMonth(CAL_MONTH.getMonth() + delta); renderCalendar(); }

    $('calendarView').addEventListener('click', (ev) => {
      const pill = ev.target.closest('[data-cal-event]');
      if (pill) { startEdit(pill.dataset.calEvent); return; }
      const cell = ev.target.closest('[data-cal-date]');
      if (cell) { resetForm(); $('date').value = cell.dataset.calDate; $('title').focus(); showToast('Đã chọn ngày', `Form đã điền sẵn ngày ${cell.dataset.calDate}.`, 'ok', 2500); }
    });

    // Delegated click handler for event actions (no inline JS interpolation of IDs).
    $('events').addEventListener('click', async (ev) => {
      const btn = ev.target.closest('button[data-action]');
      if (!btn) return;
      const id = btn.dataset.id, action = btn.dataset.action;
      try {
        if (action === 'edit') return startEdit(id);
        if (action === 'ics') { window.location = `/api/events/${encodeURIComponent(id)}/ics`; return; }
        if (action === 'invite') {
          openModal('Mời người tham gia', '<label>Email người được mời</label><input id="mEmail" type="email" placeholder="teammate@example.com" />', 'Gửi lời mời', async () => {
            const email = $('mEmail').value.trim();
            if (!email) throw new Error('Vui lòng nhập email.');
            await api('POST', `/api/events/${encodeURIComponent(id)}/invite`, { email });
            showToast('Đã mời tham gia', `Đã thêm ${email} vào sự kiện.`, 'ok');
            await loadEvents();
          });
          return;
        }
        if (action === 'snooze') {
          openModal('Hoãn nhắc nhở (Snooze)', '<label>Nhắc lại sau (phút)</label><select id="mSnooze"><option value="5">5 phút</option><option value="10" selected>10 phút</option><option value="15">15 phút</option><option value="30">30 phút</option><option value="60">1 giờ</option></select>', 'Hoãn nhắc', async () => {
            const minutes = Number($('mSnooze').value);
            const res = await api('POST', `/api/events/${encodeURIComponent(id)}/snooze`, { minutes });
            showToast('Đã hoãn nhắc nhở', `Sẽ nhắc lại lúc ${res.trigger_time.replace('T', ' ')}.`, 'ok');
          });
          return;
        }
        if (action === 'complete') {
          const res = await api('POST', `/api/events/${encodeURIComponent(id)}/complete`);
          showToast('Đã hoàn tất', res.next_event ? `Sự kiện lặp lại: đã tạo kỳ mới vào ${res.next_event.date} ${res.next_event.time}.` : 'Đã đánh dấu hoàn tất.', 'ok');
          await loadEvents(); return;
        }
        if (action === 'cancel') {
          await api('POST', `/api/events/${encodeURIComponent(id)}/cancel`);
          if ($('editId').value === id) resetForm();
          showToast('Đã hủy sự kiện', 'Các lịch nhắc chờ đã được xóa.', 'warn');
          await loadEvents(); return;
        }
        if (action === 'delete') {
          openModal('Xóa sự kiện vĩnh viễn?', '<p style="margin:0;color:var(--muted);font-size:.9rem">Thao tác này không thể hoàn tác.</p>', 'Xóa ngay', async () => {
            await api('DELETE', `/api/events/${encodeURIComponent(id)}`);
            if ($('editId').value === id) resetForm();
            showToast('Đã xóa sự kiện', 'Sự kiện đã bị xóa khỏi cơ sở dữ liệu.', 'warn');
            await loadEvents();
          });
          return;
        }
      } catch (err) { showToast('Lỗi', err.message, 'err'); }
    });

    function startEdit(id) {
      const e = EVENTS.find(x => x.event_id === id);
      if (!e || e.status === 'COMPLETED' || e.status === 'CANCELLED') return;
      $('editId').value = e.event_id;
      $('title').value = e.title; $('date').value = e.date; $('time').value = e.time;
      $('duration').value = e.duration_minutes || 60;
      $('location').value = e.location; $('description').value = e.description;
      $('priority').value = e.priority || 'MEDIUM';
      $('category').value = e.category || 'General';
      $('recurrence').value = e.recurrence || 'NONE';
      $('offsets').value = (e.reminder_offsets && e.reminder_offsets.length ? e.reminder_offsets : [e.reminder_minutes_before]).join(', ');
      $('formTitle').textContent = 'Chỉnh sửa sự kiện';
      $('saveBtn').textContent = 'Cập nhật & Đặt lại nhắc';
      $('cancelEditBtn').style.display = '';
      showMsg('', true);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    function resetForm() {
      const def = defaultDateTime();
      $('editId').value = '';
      $('title').value = ''; $('date').value = def.date; $('time').value = def.time;
      $('duration').value = 60; $('location').value = ''; $('description').value = '';
      $('priority').value = 'MEDIUM'; $('category').value = 'General'; $('recurrence').value = 'NONE';
      $('offsets').value = '15';
      $('formTitle').textContent = 'Tạo sự kiện mới';
      $('saveBtn').textContent = 'Lưu & Lập lịch nhắc';
      $('cancelEditBtn').style.display = 'none';
    }

    function parseOffsetsInput() {
      const raw = $('offsets').value.trim();
      if (!raw) return [15];
      const nums = raw.split(',').map(s => Number(s.trim())).filter(n => !Number.isNaN(n));
      return nums.length ? nums : [15];
    }

    function warnIfConflicts(conflicts) {
      if (!conflicts || !conflicts.length) return;
      const names = conflicts.map(c => `${c.title} (${c.time})`).join(', ');
      showToast('⚠️ Cảnh báo trùng lịch', `Sự kiện này trùng khung giờ với: ${names}`, 'warn', 7000);
    }

    async function saveEvent() {
      const offsets = parseOffsetsInput();
      const payload = {
        title: $('title').value, date: $('date').value, time: $('time').value,
        duration_minutes: Number($('duration').value || 60),
        location: $('location').value, description: $('description').value,
        priority: $('priority').value, category: $('category').value.trim() || 'General',
        recurrence: $('recurrence').value,
        reminder_offsets: offsets, reminder_minutes_before: offsets[0],
      };
      const editId = $('editId').value;
      try {
        let res;
        if (editId) {
          res = await api('PUT', `/api/events/${encodeURIComponent(editId)}`, payload);
          showMsg('Đã cập nhật sự kiện và đặt lại lịch nhắc.', true);
          showToast('Đã cập nhật', res.event.title, 'ok');
        } else {
          payload.owner_id = $('owner').value.trim() || 'user@example.com';
          res = await api('POST', '/api/events', payload);
          showMsg('Đã tạo sự kiện và lập lịch nhắc.', true);
          showToast('Đã tạo sự kiện', `${res.event.title} (${res.event.date} ${res.event.time})`, 'ok');
        }
        warnIfConflicts(res.conflicts);
        resetForm();
        await loadEvents();
      } catch (err) { showMsg(err.message, false); }
    }

    async function quickAdd() {
      const text = $('quickInput').value.trim();
      if (!text) return;
      try {
        const res = await api('POST', '/api/events/quick-add', {
          text, owner_id: $('owner').value.trim() || 'user@example.com'
        });
        $('quickInput').value = '';
        showToast('⚡ Đã thêm nhanh', `${res.event.title} — ${res.event.date} ${res.event.time} (#${res.event.category})`, 'ok');
        warnIfConflicts(res.conflicts);
        await loadEvents();
      } catch (err) { showToast('Không thể phân tích câu nhập nhanh', err.message, 'err'); }
    }

    async function checkReminders() {
      try {
        const data = await api('POST', '/api/reminders/check');
        showToast('Kiểm tra nhắc nhở', data.dispatched ? `Đã gửi ${data.dispatched} nhắc nhở đến hạn.` : 'Chưa có nhắc nhở nào đến hạn.', data.dispatched ? 'ok' : 'warn');
        await Promise.all([loadEvents(), loadLogs()]);
      } catch (err) { showToast('Lỗi', err.message, 'err'); }
    }

    async function loadLogs() {
      const data = await api('GET', '/api/notifications?limit=50');
      const box = $('logs');
      if (!data.notifications.length) { box.innerHTML = '<p style="color:var(--muted)">Chưa có nhắc nhở nào được gửi.</p>'; return; }
      box.innerHTML = `<table><thead><tr><th>Thời điểm</th><th>Sự kiện</th><th>Người nhận</th><th>Kênh</th><th>Nội dung</th></tr></thead><tbody>` +
        data.notifications.map(n => `<tr><td>${esc(n.sent_at.replace('T', ' '))}</td><td>${esc(n.event_id)}</td><td>${esc(n.recipient)}</td><td>${esc(n.channel)}</td><td>${esc(n.message)}</td></tr>`).join('') +
        `</tbody></table>`;
    }

    async function loadStatus() {
      try {
        const s = await api('GET', '/api/status');
        $('workerStatus').innerHTML = s.scheduler_running
          ? `<span class="dot"></span> Tự động nhắc mỗi ${esc(s.interval_seconds)}s (${esc(s.run_count)} lần quét) • Realtime SSE`
          : `<span class="dot off"></span> Lập lịch nền đang tắt`;
      } catch (_) {}
    }

    function connectRealtimeStream() {
      if (!window.EventSource) return;
      const es = new EventSource('/api/stream');
      es.addEventListener('reminder', (ev) => {
        try {
          const payload = JSON.parse(ev.data);
          showReminderPopup(payload);
          loadEvents(); loadLogs();
        } catch (_) {}
      });
    }

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') { closeModal(); if ($('editId').value) resetForm(); return; }
      const tag = (document.activeElement || {}).tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (ev.key === 'n' || ev.key === 'N') { ev.preventDefault(); $('title').focus(); }
      if (ev.key === '/') { ev.preventDefault(); $('search').focus(); }
    });

    applyTheme();
    updateNotifBtn();
    resetForm();
    $('owner').value = localStorage.getItem('sers_owner') || '';
    $('owner').addEventListener('change', () => localStorage.setItem('sers_owner', $('owner').value.trim()));
    async function refreshAll() { await Promise.all([loadEvents(), loadLogs(), loadStatus()]); }
    refreshAll();
    connectRealtimeStream();
    setInterval(() => { loadStatus(); if (CURRENT_VIEW === 'list') renderEvents(); }, 30000);
  </script>
</body>
</html>
"""


def _event_id_from(parts: List[str]) -> str:
    """Extract the event id from a split path like ['', 'api', 'events', '{id}', ...]."""
    if len(parts) < 4 or not parts[3]:
        raise ValidationError("Event id is missing from the URL.")
    return parts[3]


def _parse_offsets(raw: Any, fallback_lead: int) -> List[int]:
    if raw is None:
        return [int(fallback_lead)]
    if isinstance(raw, list):
        return [int(x) for x in raw]
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        return [int(p) for p in parts] if parts else [int(fallback_lead)]
    return [int(raw)]


def create_handler(
    service: EventService,
    worker: Optional[BackgroundReminderWorker] = None,
    event_bus: Optional[RealtimeEventBus] = None,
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

        def _send_ics(self, ics_text: str, filename: str) -> None:
            body = ics_text.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _stream_sse(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
            except OSError:
                return
            if event_bus is None:
                return
            q = event_bus.subscribe()
            try:
                while True:
                    try:
                        msg = q.get(timeout=25)
                        frame = (
                            f"event: {msg['type']}\n"
                            f"data: {json.dumps(msg['data'])}\n\n"
                        ).encode("utf-8")
                        self.wfile.write(frame)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except OSError:
                pass
            finally:
                event_bus.unsubscribe(q)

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
                if path.rstrip("/") == "/healthz":
                    self._send_json(HTTPStatus.OK, {"status": "ok"})
                    return
                if path.rstrip("/") == "/api/stream":
                    self._stream_sse()
                    return
                if path.rstrip("/") == "/api/events/export.ics":
                    self._send_ics(service.export_ics(), "sers-calendar.ics")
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
                if is_events and len(parts) == 5 and parts[4] == "ics":
                    eid = _event_id_from(parts)
                    self._send_ics(service.export_ics(eid), f"sers-{eid}.ics")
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
                if path.rstrip("/") == "/api/events/quick-add":
                    data = self._read_json()
                    ev, parsed = service.quick_add(
                        text=str(data.get("text", "")),
                        owner_id=data.get("owner_id") or "user@example.com",
                    )
                    conflicts = [c.to_dict() for c in service.find_conflicts(ev)]
                    self._send_json(
                        HTTPStatus.CREATED,
                        {"event": ev.to_dict(), "parsed": parsed, "conflicts": conflicts},
                    )
                    return
                if is_events and len(parts) == 3:
                    data = self._read_json()
                    lead = int(data.get("reminder_minutes_before", 15))
                    offsets = _parse_offsets(data.get("reminder_offsets"), lead)
                    ev = service.create_event(
                        title=data.get("title", ""),
                        date_str=data.get("date", ""),
                        time_str=data.get("time", ""),
                        owner_id=data.get("owner_id") or "user@example.com",
                        description=data.get("description", ""),
                        location=data.get("location", ""),
                        reminder_minutes_before=offsets[0],
                        reminder_offsets=offsets,
                        duration_minutes=int(data.get("duration_minutes", 60)),
                        priority=str(data.get("priority", "MEDIUM")),
                        category=str(data.get("category", "General")),
                        recurrence=str(data.get("recurrence", "NONE")),
                    )
                    conflicts = [c.to_dict() for c in service.find_conflicts(ev)]
                    self._send_json(
                        HTTPStatus.CREATED,
                        {"event": ev.to_dict(), "conflicts": conflicts},
                    )
                    return
                if is_events and len(parts) == 5:
                    event_id, action = _event_id_from(parts), parts[4]
                    if action == "cancel":
                        ev = service.cancel_event(event_id)
                        self._send_json(HTTPStatus.OK, {"event": ev.to_dict()})
                        return
                    if action == "complete":
                        ev, next_ev = service.complete_event_with_next(event_id)
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "event": ev.to_dict(),
                                "next_event": next_ev.to_dict() if next_ev else None,
                            },
                        )
                        return
                    if action == "invite":
                        ev = service.invite_participant(
                            event_id, str(self._read_json().get("email", ""))
                        )
                        self._send_json(HTTPStatus.OK, {"event": ev.to_dict()})
                        return
                    if action == "snooze":
                        mins = int(self._read_json().get("minutes", 10))
                        rem = service.snooze_event(event_id, minutes=mins)
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "event_id": event_id,
                                "snooze_minutes": mins,
                                "trigger_time": rem.trigger_time.isoformat(timespec="seconds"),
                            },
                        )
                        return
                if path.rstrip("/") == "/api/reminders/check":
                    sent = service.check_and_send_reminders()
                    self._send_json(HTTPStatus.OK, {"dispatched": len(sent)})
                    return

            elif method == "PUT":
                if is_events and len(parts) == 4:
                    data = self._read_json()
                    lead = data.get("reminder_minutes_before")
                    raw_offsets = data.get("reminder_offsets")
                    offsets = (
                        _parse_offsets(raw_offsets, int(lead) if lead is not None else 15)
                        if raw_offsets is not None
                        else None
                    )
                    dur = data.get("duration_minutes")
                    ev = service.update_event(
                        _event_id_from(parts),
                        title=data.get("title"),
                        date_str=data.get("date"),
                        time_str=data.get("time"),
                        description=data.get("description"),
                        location=data.get("location"),
                        reminder_minutes_before=int(lead) if lead is not None else None,
                        reminder_offsets=offsets,
                        duration_minutes=int(dur) if dur is not None else None,
                        priority=data.get("priority"),
                        category=data.get("category"),
                        recurrence=data.get("recurrence"),
                    )
                    conflicts = [c.to_dict() for c in service.find_conflicts(ev)]
                    self._send_json(
                        HTTPStatus.OK, {"event": ev.to_dict(), "conflicts": conflicts}
                    )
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
) -> Tuple[EventService, BackgroundReminderWorker, RealtimeEventBus]:
    """Wire repository, scheduler, event bus, service and background worker together."""
    db_dir = os.path.dirname(db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    repo = SQLiteEventRepository(db_path=db_path)
    bus = RealtimeEventBus()
    scheduler = ReminderScheduler(repo, ConsoleNotificationChannel(), event_bus=bus)
    service = EventService(repo, scheduler)
    worker = BackgroundReminderWorker(
        service.check_and_send_reminders, interval_seconds=interval_seconds
    )
    return service, worker, bus


def run_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: str = "sers.db",
    interval_seconds: float = 30.0,
    auto_reminders: bool = True,
) -> None:
    service, worker, bus = build_app(db_path, interval_seconds)
    if auto_reminders:
        worker.start()
    server = ThreadingHTTPServer((host, port), create_handler(service, worker, bus))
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
    default_port = int(os.environ.get("PORT", "8000"))
    default_host = os.environ.get(
        "HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    )
    default_db = os.environ.get("SERS_DB_PATH", "sers.db")
    default_interval = float(os.environ.get("SERS_INTERVAL", "30.0"))

    parser = argparse.ArgumentParser(prog="sers.server", description="SERS Web UI & REST API")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--db", default=default_db)
    parser.add_argument(
        "--interval",
        type=float,
        default=default_interval,
        help="Seconds between automatic reminder checks (default: 30)",
    )
    parser.add_argument(
        "--no-auto",
        action="store_true",
        help="Disable the background reminder scheduler",
    )
    args = parser.parse_args(argv)
    run_server(args.host, args.port, args.db, args.interval, not args.no_auto)


if __name__ == "__main__":
    main()
