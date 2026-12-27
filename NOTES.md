# Notes

Last updated 27 December 2026. The newest work is on the branch
`feature/platform-blocks` in both repos. It was made from
`feature/finish-and-harden`, so it has that work too. Nothing was merged into
`main` and nothing was deployed.

## Database updates

Your local `cybrez` database is up to date (version `f3c7e5a9db42`, done on
27 December 2026). On another computer, or after new code with database
changes, run:

```powershell
cd C:\CYBREZ\Cybrez-core-api
.\.venv\Scripts\python.exe -m alembic upgrade head
```

If you see `relation "..." does not exist`, this command is usually the answer.

## Backups

Run `.\.venv\Scripts\python.exe -m scripts.backup` often, then copy the new
folder to a USB drive. `BACKUP.md` explains how, and how to restore.

## What works

### For every organization (Block A)

- **Calendar:** your tasks, deadlines, events, classes and deliveries on one page.
- **Messages:** private chats between two members, and an **Announcements** page
  where the owner and admins can post.
- **Files on tasks:** checked for type and size, and kept outside Git.
- **Search:** only finds what your role may open.
- **Dashboard:** open and late tasks, coming events, and numbers for your type
  (classes today, rooms booked, deliveries in progress).
- **CSV import of members:** you see a preview with the problem in each row
  first. Only people who already have an account get an invitation.
- **Setup checklist** for new organizations, and an **Audit log** for the owner
  and admins.

### Hotel (Block B)

- Room types, rooms, and bookings in a two-week calendar. The same room cannot
  be booked twice for the same night.
- Check-in and check-out. After check-out the room goes to "To clean".
- Housekeeping board: to clean, to inspect, ready.
- Guest orders: new, in progress, delivered, cancelled.

### Logistics (Block C)

- Vehicles, drivers and deliveries. One driver and one vehicle can only do one
  delivery at a time.
- Drivers see "My deliveries today" and only their own deliveries.
- Notes on each delivery. "Delivered" needs a photo and the name of the person
  who received it.

### On a phone (Block D)

- The website can be installed like an app, with a simple "C" picture as icon.
- A bar at the bottom on small screens. "More" opens the full menu and Logout.
- A friendly page when there is no internet. A weak signal no longer logs you out.
- I opened the website's pages in a 360-pixel-wide window. None of them scroll
  sideways.

### School (from before)

- Students, courses, timetable, events, assignments with files and grades.
- Similarity reports that a person must review, an AI policy, and an optional
  AI-writing check that is off by default.

## What does not work yet

- **The `cybrez-mobile` repo was not made**, because the `gh` command is not
  installed. See "The mobile repo" below.
- The app needs internet. It cannot save work while offline.
- No push messages on the phone.
- Hotel: no prices, bills or payments. Guests cannot book or order themselves.
- Logistics: one delivery has one pick-up and one drop-off. No maps or tracking.
- Messages are only between two people, and new ones appear after about
  5 seconds, not instantly.
- Rooms, courses, classes and events in **School** have no delete button, and
  students cannot be removed from a course.
- School timetables repeat weekly. There are no terms or holidays.
- There are no time zones per organization. "Today" at the hotel follows the
  server's date.
- There is no "forgot password" and no email address check at signup.
- Similarity runs during the upload, so it will get slower in a big school.

## The mobile repo

To make it yourself later:

1. Install GitHub's tool: `winget install GitHub.cli`, then open a new PowerShell.
2. Log in: `gh auth login`
3. Make the private repo:
   `gh repo create cybrez-mobile --private --add-readme`
4. Copy the text of `cybrez-web/docs/cybrez-mobile-plan.md` into its README. The
   plan is ready there.

## Bigger upgrades needed

| Package | Now | Needed | Why |
|---|---|---|---|
| `pypdf` | 5.9.0 | 7.2.0 or newer (major) | **Do this before going live.** A specially made PDF can make the server very slow or use all its memory. |
| `python-jose` | 3.5.0 | No fix yet | The known problem affects public/private keys. We use one secret key, so it does not affect us today. Consider changing to `PyJWT`. |
| `ecdsa` | 0.19.2 | No fix | Comes with `python-jose`. We do not use this part. |

The website has no known vulnerable packages after `npm ci`. I removed `pipenv`
and its helpers from `requirements.txt` because nothing uses them.

## Persona

Persona **is** used, and it does have a page: "Public identity" in the sidebar
(`/personas`). Services and the Directory depend on it. Do not delete it.
`tests/test_personas.py` is empty, so its own rules still need tests.

## Secrets in Git history

I did not change history.

- `.env.bak` was saved in the backend commit `0c73bd7` and pushed to GitHub. It
  has an **old** `SECRET_KEY` (not the one you use now) and your **current**
  local database password.
- The same password was in `tests/conftest.py` since `48272b2`. I removed it.
- **You should** change your local PostgreSQL password, update `.env`, and never
  use that password or the old key on a live site.
- The website's old `.env` only held a local address. That is not a secret.

## What I assumed

New in this round:

- **Members:** only the owner can import members, because only the owner can
  invite them. A file can have up to 200 rows.
- **Messages:** you can only write to people in your organization. Students can
  start a chat with the owner, admins and their own lecturers, not with each
  other. If someone leaves, the chat closes.
- **Announcements** appear in the app only. No email is sent.
- **Events** are added by managers and higher.
- **Task files:** up to 10 MB each and 20 per task.
- **Activity Log** stays as it was. The new **Audit log** is only for the owner
  and admins.
- **Hotel:** managers set up rooms. Employees handle bookings, housekeeping and
  orders. Viewers can look, but do not see guests' phone numbers or notes.
- **Hotel:** a guest who has not checked out still blocks the room, even after
  the planned day. Open orders must be finished before check-out.
- **Logistics:** managers plan and assign. A driver must be an employee or
  higher. Only a manager can try a failed delivery again.
- **Logistics:** a driver with open deliveries cannot leave or be removed until
  the work goes to someone else.
- **Phone:** the app keeps only its own design files on the phone. It never
  saves messages, bookings or files there.

From before:

- A course's AI rule starts as "Not set yet. Ask your lecturer".
- If a student admits using AI where it is not allowed, the work is still
  accepted and a person decides what to do.
- Older submissions have no declaration, and staff see that.
- Only the owner and admins change the school policy. A lecturer can change the
  policy for their own course.
- `npm run check` used to check nothing. I changed it so it really checks.
- Tests always use the separate `cybrez_test` database and refuse any database
  without "test" in its name, because they delete all tables.

## Test accounts I made

To test signup I made three accounts in your local database. Their emails start
with `signup.check.` (one is in capitals). They are harmless.

## How to test by hand

Start the servers in two PowerShell windows:

```powershell
cd C:\CYBREZ\Cybrez-core-api
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

```powershell
cd C:\CYBREZ\cybrez-web
npm.cmd run dev
```

Open `http://localhost:5173`. Use two accounts, the second one in a private
window. Invite the second one as **employee**.

**Every organization**

1. Open **Calendar** and look at a day. Add an event as the owner.
2. Post something under **Announcements**. The second person gets a notification.
3. **Messages > New message:** write to each other.
4. Open a task and add a picture under **Attachments**. Then try a `.exe` file. It must
   be refused.
5. In **Invitations**, follow the link to import a CSV. Use a file with one good and one wrong email.
6. Open **Audit log** as the owner. The employee must not see it.

**Hotel** (make an organization of type Hotel)

7. In **Rooms**, add a room and its type in one form. In **Bookings**, book it
   for tonight.
8. Book the same room and night again. It must be refused.
9. Check in, add a guest order, move it to Delivered, then check out. The room
   must appear under "To clean" in **Housekeeping**.

**Logistics** (make an organization of type Logistics)

10. Add a vehicle and make the second person a driver. Add a delivery and
    assign it.
11. Add a second delivery at the same time for the same driver. It must be
    refused.
12. As the driver, open **My deliveries today**: Picked up, On the way, Deliver.
    Add a photo and a name.

**Privacy**

13. Make another organization with a third account. It must not see any of the
    data above. The Hotel page must not show in a logistics organization.

**Phone size**

14. In the browser press F12, then Ctrl+Shift+M, and choose a phone. Check the
    bar at the bottom and "More".

**School:** add a course, enroll a student, hand in a file as the student, and
give a grade as the lecturer.

Automatic checks:

```powershell
cd C:\CYBREZ\Cybrez-core-api
.\.venv\Scripts\python.exe -m pytest
cd C:\CYBREZ\cybrez-web
npm.cmd test
npm.cmd run check
npm.cmd run build
npm.cmd run lint
```

Result: 288 backend tests and 3 website tests pass. The website checks pass with
one old, harmless warning in `ThemeContext.tsx`.

## What only you can do

- Copy your backups to a USB drive or another computer (see `BACKUP.md`).
- Change the local database password (see "Secrets in Git history").
- Click through the new pages yourself before you merge.
- Test on a real phone. I only used a phone-sized browser window. Installing the
  app needs a real `https://` address, so do that part after your first deploy.
  On Android use "Install app"; on iPhone use Share > "Add to Home Screen".
- Choose a real app icon. The "C" is only a placeholder.
- Get a privacy policy and terms. You will store students' work and grades,
  hotel guests' names and phone numbers, private messages, and photos of
  deliveries. Ask a lawyer about the rules where you work.
- Decide how long student work, guest details and photos are kept, and who can
  ask for them to be deleted. Nothing is deleted automatically.
- Buy a domain, and open real hosting, database and email accounts.
- Follow `DEPLOY_CHECKLIST.md` when you are ready.
- Merge `feature/platform-blocks` in both repos when you are happy. It already
  contains `feature/finish-and-harden`.

## Paused work: departments (28 December 2026)

The full plan is `C:\CYBREZ\ORG_STRUCTURE_PROMPT.md`. A copy is in the newest
backup folder.

- Branch `feature/org-structure`: departments with heads and deputies, and
  invitations into a department (backend only, tested).
- Branch `wip/org-structure-tasks` (this one, on top of it): tasks in a
  department, approvals, history and the "My department" data. All 312 older and
  newer tests pass, but the new task rules have no tests of their own yet.
- No web pages for any of this yet.

Next steps:

1. Write tests for the task rules (`app/core/task_access.py`,
   `task_service.py`, `unit_work_service.py`), then move this work to
   `feature/org-structure`.
2. Show a leaving person's open work before they are removed
   (`TaskService.open_work` has no address yet).
3. Build the web pages: department setup, department pages, invitations and work.
4. Then requests, students, hotel and logistics rights, demo data and documents.

New database changes: `a1d4c7e2f905`, `b2e5d8f3a016`, `c3f6e9a4b127`. They were
tested up and down on a copy. They were not run on the `cybrez` database.
