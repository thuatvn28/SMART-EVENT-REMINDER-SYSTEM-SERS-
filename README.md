# Smart Event Reminder System (SERS)

Complete Mini Software Engineering Project built according to `MR_Assignment.pdf` (Deadline: December 12, 2026).

## Project Structure

```text
.
├── MR_Assignment.pdf              # Original assignment specification
├── SERS_Project_Report.pdf        # Final 10-page submission PDF report (ready to submit)
├── README.md                      # Project overview and usage instructions
├── sers/                          # Layered Python 3.12 application (zero external dependencies)
│   ├── models.py                  # Domain Layer: Event, Reminder, NotificationRecord, User, EventStatus
│   ├── repository.py              # Data Access Layer: EventRepository ABC, SQLite (events/reminders/log) & InMemory
│   ├── notification.py            # Notification Service: ReminderScheduler, BackgroundReminderWorker, Channels
│   ├── service.py                 # Application Layer: EventService (CRUD, invite, lifecycle, audit logs)
│   ├── server.py                  # Presentation Layer: Web UI (XSS-safe), REST API & auto-scheduler (localhost:8000)
│   └── cli.py                     # Presentation Layer: Command-line interface (CRUD, logs, run-scheduler)
├── tests/                         # Automated unittest suite (23 tests: Unit, Integration, System, API)
│   ├── test_models.py
│   ├── test_service.py
│   ├── test_reminder_system.py
│   └── test_sprint2_features.py
├── diagrams/                      # Vector SVG diagrams & Mermaid source
│   ├── burndown_chart.svg         # Sprint 1 Burndown Chart
│   ├── sequence_diagram.svg       # UML Sequence Diagram
│   ├── state_diagram.svg          # UML State Machine Diagram
│   ├── class_diagram.svg          # UML Class Diagram
│   ├── architecture_diagram.svg   # 4-Tier Layered Architecture Diagram
│   └── diagrams.mmd               # Editable Mermaid diagram source
└── docs/
    ├── SERS_Project_Report.html   # Editable HTML report source (embedded SVGs)
    └── build_report.py            # Script to regenerate SERS_Project_Report.pdf
```

## Quick Start

Requires Python 3.10+ (uses only the Python standard library — no `pip install` required).

### 1. Run the Automated Test Suite
```bash
python -m unittest discover -s tests -v
```

### 2. Run the CLI Demo
```bash
python -m sers.cli create --title "Sprint Demo" --date 2026-12-20 --time 10:00 --location "Room 302" --lead 15
python -m sers.cli list
python -m sers.cli update <event_id> --time 11:00 --lead 30
python -m sers.cli check-reminders
python -m sers.cli logs
python -m sers.cli run-scheduler --interval 30
```

### 3. Run the Web UI & REST API
```bash
python -m sers.server
# Open http://127.0.0.1:8000 in your browser
```

### 4. Regenerate the PDF Report (e.g., after editing team member names)
Edit `docs/build_report.py` (or `docs/SERS_Project_Report.html`) with your group members' names, then run:
```bash
python docs/build_report.py
```
