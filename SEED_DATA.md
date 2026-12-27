# CYBREZ Local Demo Data

> **LOCAL DEMO DATA ONLY.** These fictional accounts and shared demo password are for a local development database. Never reuse them in production or with real services.

The seed script creates 50 fictional accounts and nine organizations (including an intentionally empty school). It fills shared-core projects, tasks, comments, workspace snapshots, organization units, invitations, notifications and preferences, stub email/push delivery logs, marketplace profiles and services, messages, and activity history, plus school rooms, courses, classes, events, and an enrolled student with an assignment submission. All account emails use `example.com`.

## Run it (PowerShell)

From `C:\CYBREZ\Cybrez-core-api`, with local PostgreSQL running:

```powershell
$env:APP_ENV = 'development'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe seed.py
```

The script refuses remote database hosts and production/staging markers. If no environment mode is set and `DEBUG` is off, it requires the explicit `APP_ENV=development` shown above. It only creates or reuses its `demo.*@example.com` accounts and `CYBREZ Demo ...` organizations; it never deletes or resets records.

Every account below uses the same local-only password: `CybrezDemo!2026`.

| Email | Password | Account role and organization roles | Organization(s) | Good for testing |
| --- | --- | --- | --- | --- |
| demo.user01@example.com | CybrezDemo!2026 | consumer account; owner in CYBREZ Demo School Nairobi; employee in CYBREZ Demo Hotel Nairobi; employee in CYBREZ Demo Logistics Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi, CYBREZ Demo Logistics Mombasa | Test owner controls, organization setup, school resources, and email stub preferences. |
| demo.user02@example.com | CybrezDemo!2026 | professional account; admin in CYBREZ Demo School Nairobi; admin in CYBREZ Demo School Mombasa; viewer in CYBREZ Demo Hotel Mombasa; viewer in CYBREZ Demo Logistics Nairobi; manager in CYBREZ Demo General Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo School Mombasa, CYBREZ Demo Hotel Mombasa, CYBREZ Demo Logistics Nairobi, CYBREZ Demo General Nairobi | Test admin management, member roles, projects, and school resources. |
| demo.user03@example.com | CybrezDemo!2026 | business account; manager in CYBREZ Demo School Nairobi; employee in CYBREZ Demo School Kisumu Empty; admin in CYBREZ Demo Logistics Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo School Kisumu Empty, CYBREZ Demo Logistics Nairobi | Test manager task assignment, review, organization units, and read access. |
| demo.user04@example.com | CybrezDemo!2026 | employee account; employee in CYBREZ Demo School Nairobi; employee in CYBREZ Demo School Mombasa; manager in CYBREZ Demo Hotel Nairobi; manager in CYBREZ Demo Logistics Nairobi; viewer in CYBREZ Demo General Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo School Mombasa, CYBREZ Demo Hotel Nairobi, CYBREZ Demo Logistics Nairobi, CYBREZ Demo General Nairobi | Test employee task work, My Day reminders, push stub preferences, and lecturer timetable visibility. |
| demo.user05@example.com | CybrezDemo!2026 | management account; viewer in CYBREZ Demo School Nairobi; admin in CYBREZ Demo School Kisumu Empty; employee in CYBREZ Demo Hotel Nairobi; employee in CYBREZ Demo Hotel Mombasa; viewer in CYBREZ Demo General Nakuru | CYBREZ Demo School Nairobi, CYBREZ Demo School Kisumu Empty, CYBREZ Demo Hotel Nairobi, CYBREZ Demo Hotel Mombasa, CYBREZ Demo General Nakuru | Test viewer read-only access and an empty personal timetable. |
| demo.user06@example.com | CybrezDemo!2026 | institution account; admin in CYBREZ Demo School Nairobi; owner in CYBREZ Demo School Mombasa; viewer in CYBREZ Demo Hotel Nairobi; viewer in CYBREZ Demo Logistics Nairobi; admin in CYBREZ Demo General Nakuru | CYBREZ Demo School Nairobi, CYBREZ Demo School Mombasa, CYBREZ Demo Hotel Nairobi, CYBREZ Demo Logistics Nairobi, CYBREZ Demo General Nakuru | Test the admin school role and cross-organization membership. |
| demo.user07@example.com | CybrezDemo!2026 | admin account; manager in CYBREZ Demo School Nairobi; owner in CYBREZ Demo School Kisumu Empty; admin in CYBREZ Demo Hotel Mombasa; admin in CYBREZ Demo Logistics Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo School Kisumu Empty, CYBREZ Demo Hotel Mombasa, CYBREZ Demo Logistics Mombasa | Test the manager school role and cross-organization membership. |
| demo.user08@example.com | CybrezDemo!2026 | consumer account; employee in CYBREZ Demo School Nairobi; owner in CYBREZ Demo Hotel Nairobi; manager in CYBREZ Demo Logistics Nairobi; viewer in CYBREZ Demo General Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi, CYBREZ Demo Logistics Nairobi, CYBREZ Demo General Nairobi | Test the employee school role and cross-organization membership. |
| demo.user09@example.com | CybrezDemo!2026 | professional account; viewer in CYBREZ Demo School Nairobi; owner in CYBREZ Demo Hotel Mombasa; employee in CYBREZ Demo Logistics Mombasa; viewer in CYBREZ Demo General Nakuru | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Mombasa, CYBREZ Demo Logistics Mombasa, CYBREZ Demo General Nakuru | Test the viewer school role and cross-organization membership. |
| demo.user10@example.com | CybrezDemo!2026 | business account; admin in CYBREZ Demo School Nairobi; owner in CYBREZ Demo Logistics Nairobi; manager in CYBREZ Demo General Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Nairobi, CYBREZ Demo General Nairobi | Test the admin school role and cross-organization membership. |
| demo.user11@example.com | CybrezDemo!2026 | employee account; manager in CYBREZ Demo School Nairobi; owner in CYBREZ Demo Logistics Mombasa; manager in CYBREZ Demo General Nakuru | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Mombasa, CYBREZ Demo General Nakuru | Test the manager school role and cross-organization membership. |
| demo.user12@example.com | CybrezDemo!2026 | management account; employee in CYBREZ Demo School Nairobi; owner in CYBREZ Demo General Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo General Nairobi | Test the employee school role and cross-organization membership. |
| demo.user13@example.com | CybrezDemo!2026 | institution account; viewer in CYBREZ Demo School Nairobi; owner in CYBREZ Demo General Nakuru | CYBREZ Demo School Nairobi, CYBREZ Demo General Nakuru | Test the viewer school role and cross-organization membership. |
| demo.user14@example.com | CybrezDemo!2026 | admin account; admin in CYBREZ Demo School Nairobi; admin in CYBREZ Demo School Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo School Mombasa | Test the admin school role and cross-organization membership. |
| demo.user15@example.com | CybrezDemo!2026 | consumer account; manager in CYBREZ Demo School Nairobi; manager in CYBREZ Demo School Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo School Mombasa | Test the manager school role and cross-organization membership. |
| demo.user16@example.com | CybrezDemo!2026 | professional account; employee in CYBREZ Demo School Nairobi; employee in CYBREZ Demo School Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo School Mombasa | Test the employee school role and cross-organization membership. |
| demo.user17@example.com | CybrezDemo!2026 | business account; viewer in CYBREZ Demo School Nairobi; admin in CYBREZ Demo School Kisumu Empty | CYBREZ Demo School Nairobi, CYBREZ Demo School Kisumu Empty | Test the viewer school role and cross-organization membership. |
| demo.user18@example.com | CybrezDemo!2026 | employee account; admin in CYBREZ Demo School Nairobi; manager in CYBREZ Demo School Kisumu Empty | CYBREZ Demo School Nairobi, CYBREZ Demo School Kisumu Empty | Test the admin school role and cross-organization membership. |
| demo.user19@example.com | CybrezDemo!2026 | management account; manager in CYBREZ Demo School Nairobi; employee in CYBREZ Demo School Kisumu Empty | CYBREZ Demo School Nairobi, CYBREZ Demo School Kisumu Empty | Test the manager school role and cross-organization membership. |
| demo.user20@example.com | CybrezDemo!2026 | institution account; employee in CYBREZ Demo School Nairobi; manager in CYBREZ Demo Hotel Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi | Test the employee school role and cross-organization membership. |
| demo.user21@example.com | CybrezDemo!2026 | admin account; viewer in CYBREZ Demo School Nairobi; employee in CYBREZ Demo Hotel Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi | Test the viewer school role and cross-organization membership. |
| demo.user22@example.com | CybrezDemo!2026 | consumer account; admin in CYBREZ Demo School Nairobi; viewer in CYBREZ Demo Hotel Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi | Test the admin school role and cross-organization membership. |
| demo.user23@example.com | CybrezDemo!2026 | professional account; manager in CYBREZ Demo School Nairobi; admin in CYBREZ Demo Hotel Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi | Test the manager school role and cross-organization membership. |
| demo.user24@example.com | CybrezDemo!2026 | business account; employee in CYBREZ Demo School Nairobi; manager in CYBREZ Demo Hotel Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Nairobi | Test the employee school role and cross-organization membership. |
| demo.user25@example.com | CybrezDemo!2026 | employee account; viewer in CYBREZ Demo School Nairobi; employee in CYBREZ Demo Hotel Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Mombasa | Test the viewer school role and cross-organization membership. |
| demo.user26@example.com | CybrezDemo!2026 | management account; admin in CYBREZ Demo School Nairobi; viewer in CYBREZ Demo Hotel Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Mombasa | Test the admin school role and cross-organization membership. |
| demo.user27@example.com | CybrezDemo!2026 | institution account; manager in CYBREZ Demo School Nairobi; admin in CYBREZ Demo Hotel Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Mombasa | Test the manager school role and cross-organization membership. |
| demo.user28@example.com | CybrezDemo!2026 | admin account; employee in CYBREZ Demo School Nairobi; manager in CYBREZ Demo Hotel Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Mombasa | Test the employee school role and cross-organization membership. |
| demo.user29@example.com | CybrezDemo!2026 | consumer account; viewer in CYBREZ Demo School Nairobi; employee in CYBREZ Demo Hotel Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Hotel Mombasa | Test the viewer school role and cross-organization membership. |
| demo.user30@example.com | CybrezDemo!2026 | professional account; admin in CYBREZ Demo School Nairobi; viewer in CYBREZ Demo Logistics Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Nairobi | Test the admin school role and cross-organization membership. |
| demo.user31@example.com | CybrezDemo!2026 | business account; manager in CYBREZ Demo School Nairobi; admin in CYBREZ Demo Logistics Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Nairobi | Test the manager school role and cross-organization membership. |
| demo.user32@example.com | CybrezDemo!2026 | employee account; employee in CYBREZ Demo School Nairobi; manager in CYBREZ Demo Logistics Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Nairobi | Test the employee school role and cross-organization membership. |
| demo.user33@example.com | CybrezDemo!2026 | management account; viewer in CYBREZ Demo School Nairobi; employee in CYBREZ Demo Logistics Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Nairobi | Test the viewer school role and cross-organization membership. |
| demo.user34@example.com | CybrezDemo!2026 | institution account; admin in CYBREZ Demo School Nairobi; viewer in CYBREZ Demo Logistics Nairobi | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Nairobi | Test the admin school role and cross-organization membership. |
| demo.user35@example.com | CybrezDemo!2026 | admin account; manager in CYBREZ Demo School Nairobi; admin in CYBREZ Demo Logistics Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Mombasa | Test the manager school role and cross-organization membership. |
| demo.user36@example.com | CybrezDemo!2026 | consumer account; student in CYBREZ Demo School Nairobi; manager in CYBREZ Demo Logistics Mombasa | CYBREZ Demo School Nairobi, CYBREZ Demo Logistics Mombasa | Test student courses, timetable, and private assignment submissions. |
| demo.user37@example.com | CybrezDemo!2026 | professional account; employee in CYBREZ Demo Logistics Mombasa | CYBREZ Demo Logistics Mombasa | Test shared-core access, account role, and organization privacy. |
| demo.user38@example.com | CybrezDemo!2026 | business account; viewer in CYBREZ Demo Logistics Mombasa | CYBREZ Demo Logistics Mombasa | Test shared-core access, account role, and organization privacy. |
| demo.user39@example.com | CybrezDemo!2026 | employee account; admin in CYBREZ Demo Logistics Mombasa | CYBREZ Demo Logistics Mombasa | Test shared-core access, account role, and organization privacy. |
| demo.user40@example.com | CybrezDemo!2026 | management account; viewer in CYBREZ Demo General Nairobi | CYBREZ Demo General Nairobi | Test shared-core access, account role, and organization privacy. |
| demo.user41@example.com | CybrezDemo!2026 | institution account; admin in CYBREZ Demo General Nairobi | CYBREZ Demo General Nairobi | Test shared-core access, account role, and organization privacy. |
| demo.user42@example.com | CybrezDemo!2026 | admin account; manager in CYBREZ Demo General Nairobi | CYBREZ Demo General Nairobi | Test shared-core access, account role, and organization privacy. |
| demo.user43@example.com | CybrezDemo!2026 | consumer account; employee in CYBREZ Demo General Nairobi | CYBREZ Demo General Nairobi | Test shared-core access, account role, and organization privacy. |
| demo.user44@example.com | CybrezDemo!2026 | professional account; viewer in CYBREZ Demo General Nairobi | CYBREZ Demo General Nairobi | Test shared-core access, account role, and organization privacy. |
| demo.user45@example.com | CybrezDemo!2026 | business account; viewer in CYBREZ Demo General Nakuru | CYBREZ Demo General Nakuru | Test shared-core access, account role, and organization privacy. |
| demo.user46@example.com | CybrezDemo!2026 | employee account; admin in CYBREZ Demo General Nakuru | CYBREZ Demo General Nakuru | Test shared-core access, account role, and organization privacy. |
| demo.user47@example.com | CybrezDemo!2026 | management account; manager in CYBREZ Demo General Nakuru | CYBREZ Demo General Nakuru | Test shared-core access, account role, and organization privacy. |
| demo.user48@example.com | CybrezDemo!2026 | institution account; employee in CYBREZ Demo General Nakuru; employee in CYBREZ Demo School Nairobi; accepted invitation to CYBREZ Demo School Nairobi as employee | CYBREZ Demo General Nakuru, CYBREZ Demo School Nairobi | Test an accepted invitation and the resulting school membership. |
| demo.user49@example.com | CybrezDemo!2026 | admin account; viewer in CYBREZ Demo General Nakuru; pending invitation to CYBREZ Demo School Nairobi as viewer | CYBREZ Demo General Nakuru, CYBREZ Demo School Nairobi (pending invitation) | Test the pending school invitation and accept it from notifications. |
| demo.user50@example.com | CybrezDemo!2026 | consumer account; admin in CYBREZ Demo General Nakuru; expired invitation to CYBREZ Demo School Nairobi as viewer | CYBREZ Demo General Nakuru, CYBREZ Demo School Nairobi (expired invitation) | Test an expired school invitation and its rejection message. |

## Seeded feature coverage

- Accounts and profiles; multiple organization memberships; all five organization roles.
- General, school, hotel, and logistics organizations. CYBREZ Demo Hotel Nairobi has room types, rooms, bookings, housekeeping and guest orders. The second hotel has no rooms yet.
- Organization units, projects and tasks with varied statuses/priorities, assignees, reviewers, overdue due dates, comments, and empty project states.
- Pending, accepted, and expired invitations; read and unread notifications; activity history.
- Personas, public and private service offerings, directory entries, and a sample service conversation with messages.
- School rooms, member-led courses, weekly classes without room/lecturer clashes, and past and upcoming events.

The frontend's AI, communities, and tools folders are not mounted application routes and have no corresponding backend persistence/API in this version, so they are not seeded.

The script prints table counts before and after each run. A second run should add zero records. Authentication tests create refresh-session rows, so run count comparisons before logging in.
