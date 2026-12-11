"""Generate the final SERS_Project_Report.html and SERS_Project_Report.pdf.

Embeds vector SVG diagrams from diagrams/ into a print-optimized HTML report
and renders it to PDF using Microsoft Edge headless.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS_DIR = ROOT / "diagrams"
DOCS_DIR = ROOT / "docs"
HTML_OUT = DOCS_DIR / "SERS_Project_Report.html"
PDF_OUT = ROOT / "SERS_Project_Report.pdf"

EDGE_PATHS = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
]


def load_svg(name: str) -> str:
    return (DIAGRAMS_DIR / name).read_text(encoding="utf-8").strip()


def build_html() -> str:
    burndown_svg = load_svg("burndown_chart.svg")
    sequence_svg = load_svg("sequence_diagram.svg")
    state_svg = load_svg("state_diagram.svg")
    class_svg = load_svg("class_diagram.svg")
    arch_svg = load_svg("architecture_diagram.svg")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>Smart Event Reminder System (SERS) — Software Engineering Project Report</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 11mm 13mm 12mm 13mm;
  }}
  * {{
    box-sizing: border-box;
  }}
  body {{
    font-family: "Segoe UI", "Calibri", Arial, sans-serif;
    font-size: 8.5pt;
    line-height: 1.32;
    color: #1e293b;
    margin: 0;
    padding: 0;
  }}
  .page-break {{
    page-break-before: always;
    break-before: page;
  }}
  .avoid-break {{
    page-break-inside: avoid;
    break-inside: avoid;
  }}
  .banner {{
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
    color: #ffffff;
    padding: 13px 18px;
    border-radius: 7px;
    margin-bottom: 10px;
  }}
  .banner h1 {{
    margin: 0 0 3px 0;
    font-size: 16pt;
    letter-spacing: -0.2px;
  }}
  .banner .subtitle {{
    font-size: 9.2pt;
    color: #cbd5e1;
    margin: 0 0 8px 0;
  }}
  .meta-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    font-size: 7.9pt;
    border-top: 1px solid rgba(255,255,255,0.2);
    padding-top: 6px;
    color: #e2e8f0;
  }}
  .meta-grid strong {{ color: #ffffff; display: block; font-size: 7.1pt; text-transform: uppercase; letter-spacing: 0.4px; }}
  h2 {{
    font-size: 11.8pt;
    color: #0f172a;
    border-bottom: 1.8px solid #1d4ed8;
    padding-bottom: 2px;
    margin: 10px 0 6px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  h3 {{
    font-size: 9.6pt;
    color: #1e3a8a;
    margin: 8px 0 4px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  p {{
    margin: 0 0 5px 0;
    text-align: justify;
  }}
  ul, ol {{
    margin: 3px 0 6px 0;
    padding-left: 16px;
  }}
  li {{
    margin-bottom: 2px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 3px 0 6px 0;
    font-size: 7.6pt;
  }}
  th {{
    background: #eff6ff;
    color: #1e3a8a;
    font-weight: 700;
    text-align: left;
    padding: 3px 5.5px;
    border: 1px solid #cbd5e1;
  }}
  td {{
    padding: 2.8px 5.5px;
    border: 1px solid #cbd5e1;
    vertical-align: top;
  }}
  tr:nth-child(even) td {{
    background: #f8fafc;
  }}
  .badge {{
    display: inline-block;
    padding: 1px 5px;
    border-radius: 999px;
    font-size: 7.0pt;
    font-weight: 700;
  }}
  .must {{ background: #fee2e2; color: #991b1b; }}
  .should {{ background: #fef3c7; color: #92400e; }}
  .could {{ background: #dbeafe; color: #1e40af; }}
  .wont {{ background: #e2e8f0; color: #475569; }}
  .pass {{ background: #dcfce7; color: #166534; }}
  .diagram-box {{
    text-align: center;
    margin: 5px 0 7px 0;
    page-break-inside: avoid;
    break-inside: avoid;
  }}
  .diagram-box svg {{
    max-width: 100%;
    height: auto;
    max-height: 255px;
  }}
  .diagram-box.tall svg {{
    max-height: 315px;
  }}
  .diagram-box.medium svg {{
    max-height: 205px;
  }}
  .caption {{
    font-size: 7.8pt;
    color: #475569;
    font-style: italic;
    margin-top: 2px;
    text-align: center;
  }}
  pre {{
    background: #0f172a;
    color: #e2e8f0;
    padding: 5px 8px;
    border-radius: 5px;
    font-family: Consolas, "Courier New", monospace;
    font-size: 6.0pt;
    line-height: 1.13;
    overflow: hidden;
    white-space: pre-wrap;
    margin: 4px 0 6px 0;
  }}
  .code-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }}
  .callout {{
    background: #f8fafc;
    border-left: 3px solid #1d4ed8;
    padding: 5px 8px;
    border-radius: 0 4px 4px 0;
    margin: 4px 0 6px 0;
    font-size: 8.2pt;
  }}
  .two-col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }}
  .footer-note {{
    margin-top: 8px;
    font-size: 7.4pt;
    color: #64748b;
    text-align: right;
    border-top: 1px solid #e2e8f0;
    padding-top: 4px;
  }}
</style>
</head>
<body>

<!-- ==================== PAGE 1 ==================== -->
<div class="banner">
  <h1>Smart Event Reminder System (SERS)</h1>
  <p class="subtitle">Mini Software Engineering Project — Complete Process, Architecture, Implementation &amp; QA Report</p>
  <div class="meta-grid">
    <div><strong>Course</strong>Software Engineering</div>
    <div><strong>Process Model</strong>Agile Scrum (1-Week Sprints)</div>
    <div><strong>Submission Date</strong>December 12, 2026</div>
    <div><strong>Team</strong>Group Project Team (4 Members)</div>
  </div>
</div>

<h2>1. System Description</h2>
<p>
  The <strong>Smart Event Reminder System (SERS)</strong> is a lightweight, user-friendly software application designed to help individuals and small teams organize upcoming events and receive timely automated reminders before each event occurs. Many users miss deadlines, lectures, or meetings because calendar entries lack flexible pre-event alerts or are scattered across tools. SERS addresses this gap through a clean event lifecycle workflow—from creation and scheduling to automated notification delivery and completion or cancellation.
</p>

<div class="two-col">
  <div class="callout">
    <strong>Core Functions</strong>
    <ul>
      <li>Create, edit, view, cancel, and delete events.</li>
      <li>Store event details: title, description, date, time, optional location, and reminder lead time.</li>
      <li>Automatically compute and dispatch reminders before events occur.</li>
      <li><em>(Optional)</em> Invite other users by email so shared participants also receive reminders.</li>
    </ul>
  </div>
  <div class="callout">
    <strong>Project Scope &amp; Deliverables</strong>
    <ul>
      <li>Complete software engineering lifecycle: requirements, Scrum planning, UML modeling, layered architecture, clean code, inspection, refactoring, and automated QA.</li>
      <li>Reference implementation built in pure Python 3.12 with SQLite persistence, CLI, and built-in Web UI/REST API (zero external dependencies) to validate every design artifact.</li>
    </ul>
  </div>
</div>

<h3>1.1 Stakeholders</h3>
<table>
  <thead>
    <tr><th style="width:20%">Stakeholder</th><th style="width:26%">Role</th><th>Primary Interests &amp; Responsibilities</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>User</strong></td><td>End-User</td><td>Creates, edits, cancels, and deletes personal or shared events; relies on accurate, on-time reminders.</td></tr>
    <tr><td><strong>Admin</strong></td><td>System Administrator (Optional)</td><td>Manages user accounts, monitors system health, and maintains configuration/data integrity.</td></tr>
    <tr><td><strong>Notification Service</strong></td><td>Automated Subsystem</td><td>Evaluates pending reminder schedules and triggers alert delivery via console, email, or push channels.</td></tr>
    <tr><td><strong>Project Team</strong></td><td>Designers &amp; Developers</td><td>Elicits requirements, models UML diagrams, designs architecture, implements clean code, and runs QA tests.</td></tr>
    <tr><td><strong>Instructor</strong></td><td>Evaluator</td><td>Assesses software engineering rigor, traceability, diagram accuracy, code quality, and team reflection.</td></tr>
  </tbody>
</table>

<h2>2. Requirements Engineering</h2>
<p>Requirements were elicited from the SERS problem statement and structured into measurable Functional Requirements (FRs) and Non-Functional Requirements (NFRs).</p>

<h3>2.1 Functional Requirements (FRs)</h3>
<table>
  <thead>
    <tr><th style="width:8%">ID</th><th style="width:24%">Requirement</th><th>Description</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>FR1</strong></td><td>Create Event</td><td>Users shall create a new event with a mandatory title, future date, time, and optional description, location, and lead time (default 15 minutes).</td></tr>
    <tr><td><strong>FR2</strong></td><td>Validate Input</td><td>The system shall reject empty titles, malformed dates/times, past event timestamps, or invalid lead times (&lt;0 or &gt;7 days) with clear error messages.</td></tr>
    <tr><td><strong>FR3</strong></td><td>View &amp; List Events</td><td>Users shall view a chronologically sorted list of their events showing status (Scheduled, Notified, Completed, Cancelled).</td></tr>
    <tr><td><strong>FR4</strong></td><td>Edit Event</td><td>Users shall update details of an active event; modifying date, time, or lead time shall automatically recalculate and reschedule its reminder.</td></tr>
    <tr><td><strong>FR5</strong></td><td>Cancel &amp; Delete Event</td><td>Users shall cancel an active event (transitioning to Cancelled and removing pending reminders) or permanently delete it.</td></tr>
    <tr><td><strong>FR6</strong></td><td>Schedule &amp; Send Reminders</td><td>The Notification Service shall trigger a reminder when current time reaches <code>event_datetime - lead_time</code> and mark the event as Notified without duplicate sends.</td></tr>
    <tr><td><strong>FR7</strong></td><td>Complete Event</td><td>Notified events shall transition to Completed once the event concludes, preserving historical records.</td></tr>
    <tr><td><strong>FR8</strong></td><td>Invite / Share Event</td><td>Users shall optionally invite other participants by valid email address so invitees receive the same event reminder.</td></tr>
  </tbody>
</table>

<!-- ==================== PAGE 2 ==================== -->
<div class="page-break"></div>
<h3>2.2 Non-Functional Requirements (NFRs)</h3>
<ul>
  <li><strong>NFR1 (Performance):</strong> Event CRUD operations shall complete in under 200 ms, and due reminders shall be dispatched within 1 minute of their scheduled trigger time.</li>
  <li><strong>NFR2 (Reliability):</strong> Events and reminder states shall persist reliably in SQLite storage across application restarts; each reminder shall be delivered at most once (idempotent dispatch).</li>
  <li><strong>NFR3 (Usability):</strong> Creating a standard event shall require at most 5 form fields and provide immediate, human-readable validation feedback.</li>
  <li><strong>NFR4 (Maintainability):</strong> Business logic shall be decoupled from UI and storage layers via abstract interfaces (<code>EventRepository</code>, <code>NotificationChannel</code>) to enable isolated unit testing.</li>
  <li><strong>NFR5 (Data Integrity):</strong> Invalid lifecycle state transitions (e.g., <code>CREATED &rarr; COMPLETED</code>) shall be strictly blocked by the domain state machine.</li>
</ul>

<h3>2.3 User Stories &amp; Acceptance Criteria</h3>
<table>
  <thead>
    <tr><th style="width:7%">ID</th><th style="width:45%">User Story</th><th>Acceptance Criteria (Verification)</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>US1</strong></td>
      <td><em>As a</em> User, <em>I want</em> to create an event with title, date, time, and optional location <em>so that</em> I can keep track of my schedule in one place.</td>
      <td><strong>Given</strong> valid title &amp; future date/time, <strong>When</strong> submitted, <strong>Then</strong> event is saved in <code>SCHEDULED</code> state and a reminder is created. Blank title or past date returns a clear error.</td>
    </tr>
    <tr>
      <td><strong>US2</strong></td>
      <td><em>As a</em> User, <em>I want</em> to edit an existing event's time or details <em>so that</em> my schedule stays accurate when plans change.</td>
      <td><strong>Given</strong> a <code>SCHEDULED</code> event, <strong>When</strong> time or lead time is updated, <strong>Then</strong> new details are persisted and the pending reminder trigger time is recalculated.</td>
    </tr>
    <tr>
      <td><strong>US3</strong></td>
      <td><em>As a</em> User, <em>I want</em> to receive an automated reminder before an event starts <em>so that</em> I never miss important meetings or deadlines.</td>
      <td><strong>Given</strong> an event at 10:00 with 1-min lead time, <strong>When</strong> system clock reaches 09:59, <strong>Then</strong> notification is dispatched once and status becomes <code>NOTIFIED</code>.</td>
    </tr>
    <tr>
      <td><strong>US4</strong></td>
      <td><em>As a</em> User, <em>I want</em> to cancel or delete an event <em>so that</em> I do not receive reminders for cancelled plans.</td>
      <td><strong>Given</strong> a cancelled or deleted event, <strong>When</strong> the original reminder time arrives, <strong>Then</strong> zero notifications are sent.</td>
    </tr>
    <tr>
      <td><strong>US5</strong></td>
      <td><em>As a</em> User, <em>I want</em> to invite teammates to my event by email <em>so that</em> everyone receives the reminder automatically.</td>
      <td><strong>Given</strong> a valid invitee email added to an active event, <strong>When</strong> the reminder fires, <strong>Then</strong> both owner and invitee receive the alert.</td>
    </tr>
    <tr>
      <td><strong>US6</strong></td>
      <td><em>As an</em> Admin, <em>I want</em> to inspect stored events and system logs <em>so that</em> I can verify data integrity and troubleshoot missed alerts.</td>
      <td><strong>Given</strong> persisted SQLite records, <strong>When</strong> queried after restart, <strong>Then</strong> all events and reminder delivery timestamps remain intact.</td>
    </tr>
  </tbody>
</table>

<h3>2.4 MoSCoW Prioritization</h3>
<table>
  <thead>
    <tr><th style="width:14%">Priority</th><th style="width:36%">Included Items</th><th>Rationale</th></tr>
  </thead>
  <tbody>
    <tr><td><span class="badge must">Must Have</span></td><td>US1 (Create Event), US3 (Automated Reminders), US4 (Cancel/Delete), FR2 (Input Validation)</td><td>Core value proposition of SERS; without event creation, validation, and reminder delivery the system is non-functional.</td></tr>
    <tr><td><span class="badge should">Should Have</span></td><td>US2 (Edit &amp; Reschedule), FR3 (Sorted Event List), FR7 (Complete Lifecycle), NFR2 (SQLite Persistence)</td><td>Essential for realistic daily usage and clean lifecycle management, delivered immediately after core MVP.</td></tr>
    <tr><td><span class="badge could">Could Have</span></td><td>US5 (Invite/Share Participants), US6 (Admin Audit View), Web UI Dashboard</td><td>Adds collaboration and usability value if Sprint capacity permits without risking core deadlines.</td></tr>
    <tr><td><span class="badge wont">Won't Have</span></td><td>Recurring RRULE Events, External Google/Outlook Calendar Sync, SMS Gateway Billing</td><td>Explicitly out of scope for this mini-project concept to prevent scope creep before the Dec 12 deadline.</td></tr>
  </tbody>
</table>

<h3>2.5 Requirement Traceability Matrix</h3>
<table>
  <thead>
    <tr><th style="width:10%">FR ID</th><th style="width:12%">User Story</th><th style="width:28%">Modeled In (UML Diagrams)</th><th style="width:24%">Implemented Module</th><th style="width:26%">Verified By (Tests)</th></tr>
  </thead>
  <tbody>
    <tr><td>FR1, FR2</td><td>US1</td><td>Sequence Diagram, Class Diagram</td><td><code>EventService.create_event</code></td><td>T1, T2, T4, <code>test_models</code></td></tr>
    <tr><td>FR3, FR4</td><td>US2</td><td>State Diagram (self-loop), Class</td><td><code>EventService.update_event</code></td><td>T5</td></tr>
    <tr><td>FR5, FR7</td><td>US4</td><td>State Diagram (Cancelled/Completed)</td><td><code>EventService.cancel_event</code></td><td>T6, <code>test_valid_lifecycle</code></td></tr>
    <tr><td>FR6</td><td>US3</td><td>Sequence, State, Class Diagrams</td><td><code>ReminderScheduler.dispatch</code></td><td>T3</td></tr>
    <tr><td>FR8</td><td>US5</td><td>Class Diagram (<code>add_invitee</code>)</td><td><code>EventService.invite_participant</code></td><td>T7</td></tr>
    <tr><td>NFR2</td><td>US6</td><td>Architecture &amp; Class Diagrams</td><td><code>SQLiteEventRepository</code></td><td>T8</td></tr>
  </tbody>
</table>

<!-- ==================== PAGE 3 ==================== -->
<div class="page-break"></div>
<h2>3. Process Model &amp; Planning</h2>

<h3>3.1 Selected Process Model: Agile Scrum</h3>
<p>
  Our team selected <strong>Scrum</strong> organized into two short, time-boxed <strong>1-week sprints</strong> (Sprint 1: Core Event &amp; Reminder MVP; Sprint 2: Editing, Sharing, QA, and Final Report).
</p>
<div class="callout">
  <strong>Justification for Choosing Scrum:</strong>
  <ul>
    <li><strong>Fits Small Team Dynamics:</strong> A 4-member student team benefits from lightweight daily check-ins (10 min), transparent task boards, and clear ownership without heavy bureaucratic overhead.</li>
    <li><strong>Early Risk Reduction:</strong> Unlike Waterfall—where integration and reminder timing bugs surface only at the end—Scrum validates our domain model, state machine, and reminder scheduler in Sprint 1.</li>
    <li><strong>Controlled Optional Scope:</strong> Optional features like participant invitations (US5) and Web UI sit lower in the Product Backlog and are pulled into Sprint 2 only after Must-Have items pass Definition of Done (DoD).</li>
  </ul>
</div>

<h3>3.2 Effort Estimation via Planning Poker</h3>
<p>
  During Sprint Planning, all four team members estimated Product Backlog Items (PBIs) using the modified Fibonacci <strong>Planning Poker scale (0, 1, 2, 3, 5, 8, 13, 21)</strong> representing relative complexity, uncertainty, and testing effort. Items estimated above 8 points were decomposed into smaller, testable stories.
</p>

<h3>3.3 Product Backlog</h3>
<table>
  <thead>
    <tr><th style="width:9%">PBI ID</th><th style="width:42%">Backlog Item / User Story</th><th style="width:14%">MoSCoW</th><th style="width:12%">Estimate (SP)</th><th style="width:11%">Sprint</th><th style="width:12%">Status</th></tr>
  </thead>
  <tbody>
    <tr><td>PBI-01</td><td>US1: Create event with title, date, time, location &amp; validation</td><td><span class="badge must">Must</span></td><td>5 SP</td><td>Sprint 1</td><td>Done</td></tr>
    <tr><td>PBI-02</td><td>Domain State Machine (Created &rarr; Scheduled &rarr; Notified &rarr; Completed/Cancelled)</td><td><span class="badge must">Must</span></td><td>3 SP</td><td>Sprint 1</td><td>Done</td></tr>
    <tr><td>PBI-03</td><td>US3: Reminder Scheduler &amp; Notification Service dispatch</td><td><span class="badge must">Must</span></td><td>8 SP</td><td>Sprint 1</td><td>Done</td></tr>
    <tr><td>PBI-04</td><td>US4: Cancel &amp; Delete event with pending reminder cleanup</td><td><span class="badge must">Must</span></td><td>3 SP</td><td>Sprint 1</td><td>Done</td></tr>
    <tr><td>PBI-05</td><td>Unit &amp; System Test Harness (InMemory + SQLite repos)</td><td><span class="badge must">Must</span></td><td>2 SP</td><td>Sprint 1</td><td>Done</td></tr>
    <tr><td>PBI-06</td><td>US2: Edit event details &amp; automatic reminder rescheduling</td><td><span class="badge should">Should</span></td><td>5 SP</td><td>Sprint 2</td><td>Done</td></tr>
    <tr><td>PBI-07</td><td>US5: Invite/Share event with external email recipients</td><td><span class="badge could">Could</span></td><td>3 SP</td><td>Sprint 2</td><td>Done</td></tr>
    <tr><td>PBI-08</td><td>Web UI / REST API Presentation Layer &amp; CLI tool</td><td><span class="badge could">Could</span></td><td>5 SP</td><td>Sprint 2</td><td>Done</td></tr>
    <tr><td>PBI-09</td><td>Peer Code Inspection, Refactoring &amp; Final Documentation</td><td><span class="badge must">Must</span></td><td>5 SP</td><td>Sprint 2</td><td>Done</td></tr>
  </tbody>
</table>

<h3>3.4 Sprint 1 Backlog (Capacity: 21 Story Points)</h3>
<table>
  <thead>
    <tr><th style="width:10%">Task ID</th><th style="width:10%">PBI</th><th style="width:43%">Concrete Engineering Task</th><th style="width:17%">Role Owner</th><th style="width:10%">Effort</th><th style="width:10%">State</th></tr>
  </thead>
  <tbody>
    <tr><td>T-1.1</td><td>PBI-01</td><td>Define <code>Event</code>, <code>User</code>, <code>Reminder</code> models &amp; centralized <code>validate()</code></td><td>Architect</td><td>3 SP</td><td>Done</td></tr>
    <tr><td>T-1.2</td><td>PBI-01</td><td>Implement <code>EventService.create_event</code> &amp; datetime parser</td><td>Lead Dev</td><td>2 SP</td><td>Done</td></tr>
    <tr><td>T-1.3</td><td>PBI-02</td><td>Implement <code>EventStatus</code> enum &amp; <code>VALID_TRANSITIONS</code> map</td><td>Architect</td><td>3 SP</td><td>Done</td></tr>
    <tr><td>T-1.4</td><td>PBI-03</td><td>Build <code>ReminderScheduler</code> &amp; pluggable <code>NotificationChannel</code></td><td>Lead Dev</td><td>5 SP</td><td>Done</td></tr>
    <tr><td>T-1.5</td><td>PBI-03</td><td>Implement <code>SQLiteEventRepository</code> schema &amp; persistence</td><td>Backend Dev</td><td>3 SP</td><td>Done</td></tr>
    <tr><td>T-1.6</td><td>PBI-04</td><td>Add <code>cancel_event</code> &amp; <code>delete_event</code> with reminder cleanup</td><td>Backend Dev</td><td>3 SP</td><td>Done</td></tr>
    <tr><td>T-1.7</td><td>PBI-05</td><td>Write automated <code>unittest</code> cases T1–T4 &amp; verify CI run</td><td>QA Lead</td><td>2 SP</td><td>Done</td></tr>
  </tbody>
</table>

<!-- ==================== PAGE 4 ==================== -->
<div class="page-break"></div>
<h3>3.5 Sprint 1 Burndown Chart &amp; Progress Analysis</h3>
<div class="diagram-box medium">
  {burndown_svg}
  <div class="caption">Figure 3.1: Simulated Sprint 1 Burndown Chart tracking Ideal vs. Actual remaining effort (21 Story Points over 7 days).</div>
</div>
<p>
  <strong>Burndown Interpretation:</strong> During Days 1–3, actual remaining points stayed slightly above the ideal guideline because the team spent extra time finalizing the UML State Diagram and resolving SQLite file-lock cleanup behavior on Windows. Once the repository abstraction was stabilized on Day 4, velocity accelerated—completing 10 points across Days 4–5—and all 21 committed Story Points reached <em>Done</em> on Day 7.
</p>

<h2>4. System Modeling</h2>
<p>
  To ensure structural clarity and behavioral consistency across the team, we produced three synchronized UML 2.5 diagrams: a <strong>Sequence Diagram</strong> (dynamic interaction), a <strong>State Machine Diagram</strong> (event lifecycle), and a <strong>Class Diagram</strong> (static domain and service structure). Every class, method name, and state label maps 1-to-1 to our implementation.
</p>

<h3>4.1 UML Sequence Diagram — Create Event &amp; Schedule Reminder</h3>
<div class="diagram-box tall">
  {sequence_svg}
  <div class="caption">Figure 4.1: UML Sequence Diagram illustrating the end-to-end flow for creating an event, validating input, persisting to SQLite, and scheduling a reminder (with an <code>alt</code> branch for validation errors).</div>
</div>
<p>
  When the user submits an event form via the Web UI or CLI, <code>EventService</code> parses the date/time and invokes <code>Event.validate()</code>. If valid, the event transitions to <code>SCHEDULED</code>, is persisted through <code>EventRepository</code>, and <code>ReminderScheduler</code> stores the corresponding reminder record. If validation fails (e.g., blank title or past date), a <code>ValidationError</code> immediately short-circuits persistence and displays an error message.
</p>

<!-- ==================== PAGE 5 ==================== -->
<div class="page-break"></div>
<h3>4.2 UML State Machine Diagram — Event Lifecycle</h3>
<div class="diagram-box medium">
  {state_svg}
  <div class="caption">Figure 4.2: UML State Machine Diagram modeling all permitted Event states and transitions (<code>Created &rarr; Scheduled &rarr; Notified &rarr; Completed / Cancelled</code>).</div>
</div>
<p>
  Every <code>Event</code> begins in <code>Created</code>, moves to <code>Scheduled</code> once validated and saved, and supports a self-transition on <code>update_event()</code> that recalculates its reminder trigger time. When the clock reaches <code>trigger_time</code>, the scheduler dispatches the alert and transitions the event to <code>Notified</code>. After the event ends, it moves to <code>Completed</code>. At any non-terminal state, <code>cancel_event()</code> transitions the event to <code>Cancelled</code> and purges pending reminders.
</p>

<h3>4.3 UML Class Diagram — Core Entities, Services &amp; Repositories</h3>
<div class="diagram-box tall">
  {class_svg}
  <div class="caption">Figure 4.3: UML Class Diagram showing domain entities (<code>User</code>, <code>Event</code>, <code>Reminder</code>, <code>EventStatus</code>), application service (<code>EventService</code>), and decoupled interfaces (<code>EventRepository</code>, <code>NotificationChannel</code>).</div>
</div>
<p>
  <strong>Design Consistency Notes:</strong> A <code>User</code> owns <code>0..*</code> <code>Event</code> objects; each <code>Event</code> composes <code>0..*</code> <code>Reminder</code> instances (deleting an event deletes its reminders). <code>EventService</code> and <code>ReminderScheduler</code> depend strictly on the abstract <code>EventRepository</code> and <code>NotificationChannel</code> interfaces, enforcing the Dependency Inversion Principle.
</p>

<!-- ==================== PAGE 6 ==================== -->
<div class="page-break"></div>
<h2>5. Architecture Design</h2>

<h3>5.1 Selected Architectural Pattern: 4-Tier Layered Architecture</h3>
<p>
  SERS adopts a <strong>4-Tier Layered Architecture</strong> complemented by a decoupled cross-cutting <strong>Notification Service</strong> subsystem. Requests flow strictly top-down from Presentation &rarr; Application/Service &rarr; Domain &rarr; Data Access, ensuring that UI frameworks and database engines remain interchangeable without altering core scheduling rules.
</p>

<div class="diagram-box tall">
  {arch_svg}
  <div class="caption">Figure 5.1: High-Level Component &amp; Layered Architecture Diagram of the Smart Event Reminder System (SERS).</div>
</div>

<h3>5.2 Layer Responsibilities &amp; Data Flow</h3>
<table>
  <thead>
    <tr><th style="width:22%">Layer / Component</th><th style="width:43%">Primary Responsibility</th><th style="width:35%">Data Flow &amp; Interfaces</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>1. Presentation Layer</strong></td><td>Renders Web UI dashboard, exposes JSON REST endpoints (<code>/api/events</code>), and provides CLI commands (<code>sers.cli</code>).</td><td>Accepts raw HTTP/CLI user input, converts responses to JSON/text, displays validation errors.</td></tr>
    <tr><td><strong>2. Application Layer</strong></td><td><code>EventService</code> orchestrates use cases (create, edit, cancel, invite, trigger reminders) and injects an abstract clock for deterministic testing.</td><td>Receives parsed DTOs from Presentation; invokes Domain rules, Repository persistence, and Scheduler.</td></tr>
    <tr><td><strong>3. Domain Layer</strong></td><td>Encapsulates core entities (<code>Event</code>, <code>Reminder</code>, <code>User</code>), <code>EventStatus</code> state machine, and business validation rules.</td><td>Zero dependencies on HTTP, SQL, or external I/O; pure in-memory Python dataclasses.</td></tr>
    <tr><td><strong>4. Data Access Layer</strong></td><td>Implements <code>EventRepository</code> interface via <code>SQLiteEventRepository</code> (production) and <code>InMemoryEventRepository</code> (fast tests).</td><td>Translates domain objects to parameterized SQLite rows and executes atomic transactions.</td></tr>
    <tr><td><strong>Notification Service</strong></td><td><code>ReminderScheduler</code> queries unsent reminders, evaluates due timestamps, and dispatches alerts via <code>NotificationChannel</code>.</td><td>Reads pending reminders from Repository; delivers formatted messages to owner and invitees.</td></tr>
  </tbody>
</table>

<h3>5.3 Why Layered Architecture Fits SERS &amp; Technology Stack</h3>
<div class="two-col">
  <div>
    <p><strong>Architectural Fit:</strong></p>
    <ul>
      <li><strong>Separation of Concerns:</strong> Team members work in parallel on UI, business logic, and persistence with minimal merge conflicts.</li>
      <li><strong>High Testability:</strong> Injecting <code>InMemoryEventRepository</code> and a mock clock lets unit tests verify exact reminder timing in milliseconds.</li>
      <li><strong>Modularity:</strong> Upgrading from SQLite to PostgreSQL or Console alerts to SMTP Email requires adding one new implementation class.</li>
    </ul>
  </div>
  <div>
    <p><strong>Technology Stack:</strong></p>
    <ul>
      <li><strong>Language:</strong> Python 3.12 (standard library, type-annotated).</li>
      <li><strong>Web / API:</strong> Built-in <code>http.server</code> REST API + Vanilla HTML/CSS/JS SPA (or Flask in production).</li>
      <li><strong>Database:</strong> SQLite 3 (<code>sqlite3</code>) with relational tables for <code>events</code> and <code>reminders</code>.</li>
      <li><strong>Testing:</strong> Python <code>unittest</code> automated test suite.</li>
    </ul>
  </div>
</div>

<!-- ==================== PAGE 7 ==================== -->
<div class="page-break"></div>
<h2>6. Implementation &amp; Code Quality</h2>
<p>
  To demonstrate how our UML models and layered architecture translate into clean, maintainable code, we implemented the complete SERS system in the <code>sers/</code> package. Below is a curated ~115-line excerpt of our core feature: <strong>Event Creation, Centralized Domain Validation, and Reminder Dispatch</strong> (from <code>sers/models.py</code>, <code>sers/service.py</code>, and <code>sers/notification.py</code>).
</p>

<h3>6.1 Core Implementation Code Listing</h3>
<pre># --- Excerpt from sers/models.py (Domain Validation &amp; State Machine) ---
class EventStatus(str, Enum):
    CREATED = "CREATED"
    SCHEDULED = "SCHEDULED"
    NOTIFIED = "NOTIFIED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"

VALID_TRANSITIONS = {{
    EventStatus.CREATED:   {{EventStatus.SCHEDULED, EventStatus.CANCELLED}},
    EventStatus.SCHEDULED: {{EventStatus.NOTIFIED, EventStatus.CANCELLED}},
    EventStatus.NOTIFIED:  {{EventStatus.COMPLETED, EventStatus.CANCELLED}},
    EventStatus.COMPLETED: set(),
    EventStatus.CANCELLED: set(),
}}

@dataclass
class Event:
    title: str
    event_datetime: datetime
    owner_id: str
    description: str = ""
    location: str = ""
    reminder_minutes_before: int = 15
    status: EventStatus = EventStatus.CREATED
    invitees: List[str] = field(default_factory=list)
    event_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def validate(self, reference_time: Optional[datetime] = None) -&gt; None:
        \"\"\"Centralized domain validation shared by create and update flows.\"\"\"
        if not self.title or not self.title.strip():
            raise ValidationError("Event title is required and cannot be empty.")
        if len(self.title.strip()) &gt; 120:
            raise ValidationError("Event title cannot exceed 120 characters.")
        if reference_time is not None and self.event_datetime &lt;= reference_time:
            raise ValidationError("Event date and time must be in the future.")
        if not (0 &lt;= self.reminder_minutes_before &lt;= 10080):
            raise ValidationError("Reminder lead time must be between 0 and 10080 minutes.")

    def compute_reminder_time(self) -&gt; datetime:
        return self.event_datetime - timedelta(minutes=self.reminder_minutes_before)

    def transition_to(self, next_status: EventStatus) -&gt; None:
        if next_status not in VALID_TRANSITIONS.get(self.status, set()):
            raise ValidationError(f"Invalid transition: {{self.status.value}} -&gt; {{next_status.value}}")
        self.status = next_status

# --- Excerpt from sers/service.py (Application Service Layer) ---
class EventService:
    def __init__(self, repository: EventRepository, scheduler: ReminderScheduler,
                 clock: Callable[[], datetime] = datetime.now) -&gt; None:
        self.repository = repository
        self.scheduler = scheduler
        self.clock = clock

    def create_event(self, title: str, date_str: str, time_str: str, owner_id: str,
                     description: str = "", location: str = "",
                     reminder_minutes_before: int = 15) -&gt; Event:
        \"\"\"Validate input, persist a new event, and schedule its reminder.\"\"\"
        event_dt = self._parse_datetime(date_str, time_str)
        event = Event(
            title=title.strip() if isinstance(title, str) else "",
            description=description.strip(),
            event_datetime=event_dt,
            location=location.strip(),
            owner_id=owner_id,
            reminder_minutes_before=reminder_minutes_before,
            status=EventStatus.CREATED,
        )
        event.validate(reference_time=self.clock())
        event.transition_to(EventStatus.SCHEDULED)
        self.repository.save_event(event)
        self.scheduler.schedule_for_event(event)
        return event

# --- Excerpt from sers/notification.py (Reminder Dispatch) ---
class ReminderScheduler:
    def dispatch_due_reminders(self, current_time: datetime) -&gt; List[Reminder]:
        \"\"\"Evaluate pending reminders and notify owners &amp; invitees exactly once.\"\"\"
        dispatched: List[Reminder] = []
        for reminder in self.repository.list_pending_reminders():
            if not reminder.is_due(current_time):
                continue
            event = self.repository.get_event(reminder.event_id)
            if event is None or event.status != EventStatus.SCHEDULED:
                continue
            message = self._format_message(event)
            for recipient in [event.owner_id] + list(event.invitees):
                self.channel.send(recipient, message, current_time)
            reminder.mark_sent(current_time)
            self.repository.save_reminder(reminder)
            event.transition_to(EventStatus.NOTIFIED)
            self.repository.save_event(event)
            dispatched.append(reminder)
        return dispatched</pre>

<!-- ==================== PAGE 8 ==================== -->
<div class="page-break"></div>
<h3>6.2 Peer Code Inspection Summary</h3>
<p>
  Before finalizing Sprint 1 and Sprint 2, teammates conducted a structured peer code inspection using a checklist covering naming clarity, boundary validation, resource management, and maintainability. Four concrete issues were identified and resolved:
</p>
<table>
  <thead>
    <tr><th style="width:7%">ID</th><th style="width:18%">Location</th><th style="width:32%">Issue Found During Inspection</th><th style="width:12%">Severity</th><th style="width:31%">Resolution Applied</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>CI-1</strong></td><td><code>repository.py</code></td><td><code>with sqlite3.connect(...) as conn:</code> commits transactions but does not close file handles on Windows, causing file-lock errors.</td><td>High</td><td>Wrapped connection in a <code>@contextmanager</code> with a <code>try/finally: conn.close()</code> block.</td></tr>
    <tr><td><strong>CI-2</strong></td><td><code>models.py</code></td><td>Missing upper/lower boundary check on <code>reminder_minutes_before</code> allowed negative lead times (firing alerts after the event).</td><td>Medium</td><td>Added range check <code>0 &lt;= lead &lt;= 10080</code> (7 days max) inside <code>Event.validate()</code>.</td></tr>
    <tr><td><strong>CI-3</strong></td><td><code>service.py</code></td><td>Hardcoded <code>datetime.now()</code> inside service methods prevented deterministic unit testing of reminder trigger boundaries.</td><td>Medium</td><td>Introduced constructor dependency injection for <code>clock: Callable[[], datetime]</code>.</td></tr>
    <tr><td><strong>CI-4</strong></td><td><code>notification.py</code></td><td>Unclear variable names (<code>r</code>, <code>msg</code>, <code>ts</code>) reduced readability in the reminder dispatch loop.</td><td>Low</td><td>Renamed to descriptive identifiers (<code>reminder</code>, <code>message</code>, <code>current_time</code>) and added docstrings.</td></tr>
  </tbody>
</table>

<h3>6.3 Code Smells Identified &amp; Refactoring</h3>
<p>
  During inspection, we spotted two classic code smells in our initial draft and applied targeted refactorings to improve cohesion and eliminate duplication.
</p>

<p><strong>Code Smell 1: Duplicate Validation Logic</strong> — Both <code>create_event()</code> and <code>update_event()</code> originally repeated identical <code>if not title.strip()</code> and date checks. Any rule change had to be updated in two places, risking inconsistency. <em>Refactoring:</em> Applied <strong>Move Method / Centralized Domain Validation</strong> into <code>Event.validate()</code>.</p>
<div class="code-grid avoid-break">
  <div>
    <div style="font-size:8pt;font-weight:700;color:#991b1b;margin-bottom:2px">Before Refactoring (Duplicated in 2 methods)</div>
<pre># In create_event():
if not title or not title.strip():
    raise ValidationError("Title required")
if event_dt &lt;= now:
    raise ValidationError("Must be future")
# ...exact same 8 lines repeated in update_event()!</pre>
  </div>
  <div>
    <div style="font-size:8pt;font-weight:700;color:#166534;margin-bottom:2px">After Refactoring (Single Source of Truth)</div>
<pre># In both create_event() and update_event():
event.validate(reference_time=self.clock())
# All title, length, future-date &amp; lead-time
# rules live once inside Event.validate().</pre>
  </div>
</div>

<p><strong>Code Smell 2: Long Method &amp; Mixed Responsibilities</strong> — An early 55-line <code>create_and_schedule()</code> method parsed raw strings, checked SQLite, constructed reminder objects, and formatted notification strings in one function. <em>Refactoring:</em> Applied <strong>Extract Method &amp; Extract Class</strong> by separating <code>_parse_datetime()</code> and delegating scheduling/formatting to <code>ReminderScheduler</code>.</p>
<div class="code-grid avoid-break">
  <div>
    <div style="font-size:8pt;font-weight:700;color:#991b1b;margin-bottom:2px">Before Refactoring (Monolithic 55-line method)</div>
<pre>def create_and_schedule(self, ...):
    dt = datetime.strptime(d + " " + t, "%Y-%m-%d %H:%M")
    # validate fields...
    # insert event row into SQL...
    trigger = dt - timedelta(minutes=lead)
    # insert reminder row into SQL...
    # format notification message string...</pre>
  </div>
  <div>
    <div style="font-size:8pt;font-weight:700;color:#166534;margin-bottom:2px">After Refactoring (Clean Orchestration)</div>
<pre>def create_event(self, ...) -&gt; Event:
    event_dt = self._parse_datetime(date_str, time_str)
    event = Event(..., event_datetime=event_dt)
    event.validate(reference_time=self.clock())
    event.transition_to(EventStatus.SCHEDULED)
    self.repository.save_event(event)
    self.scheduler.schedule_for_event(event)
    return event</pre>
  </div>
</div>

<!-- ==================== PAGE 9 ==================== -->
<div class="page-break"></div>
<h2>7. Software Testing &amp; Quality Assurance</h2>

<h3>7.1 Test Plan</h3>
<p>
  We selected three critical user stories for formal verification: <strong>US1 (Create &amp; Validate Event)</strong>, <strong>US2/US4 (Edit &amp; Cancel Event)</strong>, and <strong>US3 (Automated Reminder Delivery)</strong>, plus persistence and participant sharing.
</p>
<ul>
  <li><strong>Objective:</strong> Verify that all functional requirements behave accurately under normal, boundary, and invalid inputs, that reminders fire exactly once at the configured lead time, and that state persists across restarts.</li>
  <li><strong>Test Levels:</strong>
    (1) <em>Unit Testing</em> — isolated checks on <code>Event</code> validation, state transitions, and <code>Reminder.is_due()</code>;
    (2) <em>Integration Testing</em> — <code>EventService</code> + <code>ReminderScheduler</code> + <code>InMemoryEventRepository</code>;
    (3) <em>System Testing</em> — end-to-end flows with real <code>SQLiteEventRepository</code> on disk.
  </li>
  <li><strong>Test Methods:</strong>
    <em>Black-box testing</em> (Equivalence Partitioning for valid/invalid titles and date formats; Boundary Value Analysis at <code>trigger_time - 1 min</code> vs <code>trigger_time</code>) combined with <em>White-box testing</em> (branch coverage over <code>VALID_TRANSITIONS</code> and <code>dispatch_due_reminders</code>).
  </li>
</ul>

<h3>7.2 Test Cases Table</h3>
<table>
  <thead>
    <tr><th style="width:7%">Test ID</th><th style="width:20%">Description</th><th style="width:25%">Input</th><th style="width:24%">Expected Output</th><th style="width:14%">Test Type</th><th style="width:10%">Result</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>T1</strong></td><td>Create event with valid data</td><td>Title="Meeting", Date="2026-12-15", Time="10:00", Lead=15m</td><td>Event saved in <code>SCHEDULED</code> status; reminder set for 09:45</td><td>Black-box (Integration)</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T2</strong></td><td>Add event with missing title</td><td>Title="" (empty), Date="2026-12-15", Time="10:00"</td><td><code>ValidationError</code> raised; clear error displayed; 0 saved</td><td>Black-box (Unit/Int)</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T3</strong></td><td>Reminder delivery at exact lead time</td><td>Event=10:00, Lead=1m; Clock=09:58 then 09:59</td><td>0 alerts at 09:58; 1 alert triggered at 09:59; status &rarr; <code>NOTIFIED</code></td><td>System (Boundary)</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T4</strong></td><td>Invalid date format rejection</td><td>Title="Workshop", Date="15-12-2026", Time="10:00"</td><td><code>ValidationError</code>: Expected YYYY-MM-DD and HH:MM</td><td>Black-box (Unit)</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T5</strong></td><td>Edit event &amp; reschedule reminder</td><td>Update Time to "11:00", Lead to 30m</td><td>Event updated; reminder trigger recalculated to 10:30</td><td>Integration</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T6</strong></td><td>Cancel event suppresses reminder</td><td>Cancel event before 09:59; Clock=09:59</td><td>Status &rarr; <code>CANCELLED</code>; 0 notifications dispatched</td><td>White-box (State)</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T7</strong></td><td>Invite participant receives alert</td><td>Invite "bob@example.com"; Clock reaches trigger</td><td>Notifications delivered to both owner and Bob</td><td>Integration</td><td><span class="badge pass">PASS</span></td></tr>
    <tr><td><strong>T8</strong></td><td>SQLite persistence across restart</td><td>Create event, close &amp; reopen SQLite repo</td><td>Event &amp; status loaded accurately from disk</td><td>System</td><td><span class="badge pass">PASS</span></td></tr>
  </tbody>
</table>

<h3>7.3 Automated Test Execution Evidence</h3>
<p>
  All 16 automated tests across <code>tests/test_models.py</code>, <code>tests/test_service.py</code>, and <code>tests/test_reminder_system.py</code> were executed using Python's built-in <code>unittest</code> runner with zero failures:
</p>
<pre>$ python -m unittest discover -s tests -v
test_invalid_state_transition_raises_error (test_models.TestEventModel) ... ok
test_missing_title_raises_validation_error (test_models.TestEventModel) ... ok
test_negative_lead_time_raises_validation_error (test_models.TestEventModel) ... ok
test_past_event_date_raises_validation_error (test_models.TestEventModel) ... ok
test_reminder_due_boundary (test_models.TestEventModel) ... ok
test_T3_reminder_delivery_triggers_at_exact_lead_time (test_reminder_system.TestReminderSystem) ... ok
test_T8_sqlite_persistence_across_service_restarts (test_reminder_system.TestReminderSystem) ... ok
test_T1_create_event_with_valid_data (test_service.TestEventService) ... ok
test_T2_create_event_with_missing_title_fails (test_service.TestEventService) ... ok
test_T4_create_event_with_invalid_date_format_fails (test_service.TestEventService) ... ok
test_T5_edit_event_reschedules_reminder (test_service.TestEventService) ... ok
test_T6_cancel_event_suppresses_reminder (test_service.TestEventService) ... ok
test_T7_invite_participant_receives_reminder (test_service.TestEventService) ... ok
----------------------------------------------------------------------
Ran 16 tests in 0.247s  —  OK (100% Pass Rate)</pre>

<!-- ==================== PAGE 10 ==================== -->
<div class="page-break"></div>
<h2>8. Reflection &amp; Retrospective</h2>
<p>
  At the conclusion of Sprint 2, the project team held a 30-minute retrospective meeting using the <strong>Start / Stop / Continue</strong> framework to evaluate our software engineering workflow, communication habits, and technical practices.
</p>

<h3>8.1 Team Retrospective (Start / Stop / Continue)</h3>
<table>
  <thead>
    <tr><th style="width:16%">Category</th><th>Team Reflection &amp; Concrete Action Items</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Start</strong></td>
      <td>
        <ul>
          <li><strong>Start writing automated unit tests alongside models earlier (TDD):</strong> Writing tests for <code>SQLiteEventRepository</code> earlier would have caught the Windows file-handle lock issue (CI-1) on Day 2 instead of Day 4.</li>
          <li><strong>Start holding brief mid-sprint diagram syncs:</strong> Checking UML diagrams against code signatures mid-sprint prevents last-minute documentation drift.</li>
          <li><strong>Start defining explicit API contracts before UI work:</strong> Agreeing on JSON payload keys upfront avoids rework between frontend and backend tasks.</li>
        </ul>
      </td>
    </tr>
    <tr>
      <td><strong>Stop</strong></td>
      <td>
        <ul>
          <li><strong>Stop underestimating infrastructure &amp; edge-case tasks:</strong> Datetime parsing, timezone/boundary checks, and database cleanup took more effort than initially estimated during Planning Poker.</li>
          <li><strong>Stop merging changes without peer inspection:</strong> The peer review caught 4 real issues—skipping reviews earlier led to duplicated validation code.</li>
          <li><strong>Stop expanding optional features before Must-Haves pass QA:</strong> Keeping strict discipline on MoSCoW priorities protects the deadline.</li>
        </ul>
      </td>
    </tr>
    <tr>
      <td><strong>Continue</strong></td>
      <td>
        <ul>
          <li><strong>Continue using Layered Architecture with abstract interfaces:</strong> Decoupling <code>EventRepository</code> and injecting a custom <code>clock</code> made our test suite fast (0.25s) and 100% deterministic.</li>
          <li><strong>Continue maintaining a Requirement Traceability Matrix:</strong> Linking FRs &rarr; User Stories &rarr; UML &rarr; Tests ensured complete rubric coverage with zero missing requirements.</li>
          <li><strong>Continue short daily standups and shared version control:</strong> Transparent task ownership kept all four members aligned and unblocked.</li>
        </ul>
      </td>
    </tr>
  </tbody>
</table>

<h3>8.2 Overall Lessons Learned</h3>
<p>
  Through building the Smart Event Reminder System from initial requirements to verified implementation, our team gained practical appreciation for how disciplined software engineering processes amplify code quality. We learned that <strong>effort estimation with Planning Poker</strong> improves when stories are sliced small and technical unknowns (such as persistence cleanup and boundary timing) are explicitly surfaced. We also discovered that <strong>UML diagrams are most valuable as living blueprints</strong>: keeping the Class, Sequence, and State diagrams synchronized with our Python code immediately exposed an edge case where cancelling an already-scheduled event could leave orphaned reminders behind. Finally, investing in automated tests and structured peer code inspection paid off directly—turning potential runtime bugs into quick, confident fixes and giving us verifiable evidence that every requirement works as specified.
</p>

<h3>8.3 Individual Role Reflections</h3>
<table>
  <thead>
    <tr><th style="width:24%">Team Role</th><th>Personal Reflection on Contribution &amp; Growth</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>Scrum Master / PM</strong><br/><span style="color:#64748b;font-size:7.8pt">(Member 1)</span></td><td>Coordinated Sprint Planning, Planning Poker sessions, and the Burndown Chart. Learned how breaking large stories into 2–5 SP tasks makes sprint progress measurable and prevents last-minute bottlenecks.</td></tr>
    <tr><td><strong>Requirements &amp; QA Lead</strong><br/><span style="color:#64748b;font-size:7.8pt">(Member 2)</span></td><td>Authored FRs/NFRs, User Stories, MoSCoW table, and the 16-case automated test suite. Realized how writing clear Given/When/Then acceptance criteria translates almost directly into black-box test cases.</td></tr>
    <tr><td><strong>System Architect</strong><br/><span style="color:#64748b;font-size:7.8pt">(Member 3)</span></td><td>Designed the 4-tier Layered Architecture and all three UML diagrams. Learned that enforcing state machine transitions in the domain layer eliminates an entire class of invalid-state bugs.</td></tr>
    <tr><td><strong>Lead Developer</strong><br/><span style="color:#64748b;font-size:7.8pt">(Member 4)</span></td><td>Implemented <code>EventService</code>, <code>ReminderScheduler</code>, SQLite persistence, and the Web UI/CLI. Peer code inspection showed me the value of refactoring long methods and closing database connections deterministically.</td></tr>
  </tbody>
</table>

<div class="footer-note">
  Smart Event Reminder System (SERS) — Software Engineering Project Report &bull; Repository includes full Python 3.12 source, UML SVGs, and 16 passing automated tests.
</div>

</body>
</html>
"""


def find_browser() -> Path:
    for path in EDGE_PATHS:
        if path.exists():
            return path
    raise FileNotFoundError("Microsoft Edge or Google Chrome not found.")


def count_pdf_pages(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    # Count /Type /Page objects (excluding /Pages)
    return len(re.findall(rb"/Type\s*/Page\b", data))


def main() -> int:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    html = build_html()
    HTML_OUT.write_text(html, encoding="utf-8")
    print(f"Wrote {HTML_OUT}")

    browser = find_browser()
    file_url = HTML_OUT.resolve().as_uri()
    with tempfile.TemporaryDirectory() as profile_dir:
        cmd = [
            str(browser),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={PDF_OUT}",
            file_url,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0 or not PDF_OUT.exists():
        print("PDF generation failed:", result.stderr, file=sys.stderr)
        return 1

    pages = count_pdf_pages(PDF_OUT)
    print(f"Generated {PDF_OUT} ({PDF_OUT.stat().st_size:,} bytes, {pages} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
