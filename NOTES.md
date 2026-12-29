# Notes

Last updated 29 December 2026. The newest work is on the branch
`feature/restaurant` in both repos. It also has the work of
`feature/org-structure`,
`feature/platform-blocks`, `feature/finish-and-harden` and (website)
`feature/marketing-site`. Nothing was merged into `main` and nothing was deployed.

## Database updates

**Do this first.** The restaurant work has 1 new database update. Your local
`cybrez` database does not have it yet (it is at `fc0c43b3e6c3`; the newest is
`bfd99d821bce`). Until you run this on the new branch, the app shows errors:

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

### Departments and hierarchy (branch `feature/org-structure`)

- **Departments in levels** (School > Department, Branch > Team), up to 6 deep.
  A new organization starts with a list that fits its type.
- **Positions:** head, deputy, member. A head's power covers their department
  and everything below it, and nothing else. The role stays `employee`.
- **Invitations** go into a department, with a position and a job title.
- **Work:** projects and tasks belong to a department. The person hands in, the
  head approves or returns it with a reason. The history is kept. Nobody can
  approve their own work, except an owner who works alone.
- **Requests** for leave, purchases and other things go to the nearest head.
- **Students** have a record with admission number, programme, year and status.
  Universities have programmes, semesters and course registration that the head
  approves. Other schools have classes with a class teacher.
- **Hotel and logistics:** the head of Housekeeping, Front Office, Dispatch or
  Fleet leads that work without being a manager.

### Hotel (Block B)

- Room types, rooms, and bookings in a two-week calendar. The same room cannot
  be booked twice for the same night.
- Check-in and check-out. After check-out the room goes to "To clean".
- Housekeeping board: to clean, to inspect, ready.
- Guest orders: new, in progress, delivered, cancelled.

### Restaurant and guest links (branch `feature/restaurant`)

- **Restaurant** is a new type of organization. A hotel can also switch on its
  own restaurant, or connect one whose owner or admin is the same person.
- **Guests need no account.** A long secret in the link or QR code opens one
  table, one order, one hotel stay or one hotel page, and nothing else.
- **Ordering:** the server decides the price. Sending twice orders once. The
  guest follows the order, and can cancel it until cooking starts.
- **Kitchen screen:** new, cooking, ready. It reloads every 5 seconds.
- **Records:** paid, not paid, on a room bill, and what was sold.
- **Hotel guests** book, check in, order food, ask for things, see their bill and
  check out by themselves. The owner decides what is allowed.
- **Room service** goes to the connected kitchen and onto the room bill.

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
- **No online payment.** CYBREZ writes down what is paid, but a person must take
  the money and mark it. This is the one step that still needs staff.
- Guests do not get their link by SMS or email. Staff send it, or the guest sees
  it after booking online.
- Laundry and other requests have no price, so they are not on the bill.
- Dishes have no pictures or choices such as size and extras.
- Logistics: one delivery has one pick-up and one drop-off. No maps or tracking.
- Messages are only between two people, and new ones appear after about
  5 seconds, not instantly.
- Rooms, courses, classes and events in **School** have no delete button, and
  students cannot be removed from a course.
- School timetables repeat weekly, all year or in one semester. There are no
  holidays, exams, fees or repeated courses.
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

Restaurant and guest links:

- Guests can check in only on the day of arrival and only if the room is ready.
  They can check out only when the bill is paid and nothing is on its way.
  Staff can still check out a guest who has not paid.
- **Nobody checks an ID.** Many countries want hotels to register guests. Ask what
  the rule is where you work before you switch on check-in by link.
- Online booking starts switched off. At most 30 nights, one year ahead, and 3
  waiting bookings per phone number.
- A photo of a table's code also works away from the restaurant. The kitchen can
  cancel an order, and **New code** stops the old one. One place can have at most
  30 open orders.
- The price of a room is that of the day of booking. Older bookings have price 0.
- The currency starts as KES. It is fixed after the first order or priced booking.
- When a hotel uses another organization's restaurant, that kitchen sees the
  room number and the order, not the guest's name or phone number.

Departments and students:

- Organizations that existed before keep working. Their people are shown as "Not
  in a department yet" until you place them.
- Old tasks that had a reviewer now need approval before they are done.
- Managers, admins and owners still act for the whole organization.
- Comments on a task without a department stay visible to all employees.
- A new student gets an empty record, "To be completed". The Registry fills it.
- A student takes each course once. Repeating a course is an idea for later.
- Existing schools must say what kind of school they are (School page). Until
  then, lecturers can still add students to courses as before.
- Courses students had before are kept in a semester called "Before semesters".
- CSV import stays for the owner only.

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

**Departments** (use four accounts: owner, Dean, lecturer, student)

- **Owner:** make a School, choose University, and save the departments. Invite
  the Dean into School of Law as **Head**, and the lecturer into Public Law.
- **Dean:** open **Projects**, make one for School of Law, and give the lecturer
  a task. The Dean must not be able to change School of Business.
- **Lecturer:** open the task, press **Hand in for approval**. Then ask for leave
  under **Requests**.
- **Dean:** open **My department** and approve the task. Return one too, and check
  that a reason is needed. Answer the leave request.
- **Owner:** in **School**, add a semester with open registration, a programme,
  its courses, and complete the student's record.
- **Student:** open **School**, choose courses and send. The courses appear only
  after the Dean approves.

**Hotel** (make an organization of type Hotel)

7. In **Rooms**, add a room and its type in one form. In **Bookings**, book it
   for tonight.
8. Book the same room and night again. It must be refused.
9. Check in, add a guest order, move it to Delivered, then check out. The room
   must appear under "To clean" in **Housekeeping**.

**Restaurant and guest links** (make an organization of type Restaurant)

- In **Menu** add two dishes. In **Tables and QR codes** add a table and press
  **Open**. That is what a guest sees. Send an order.
- Open **Kitchen** in the first window. The order appears within 5 seconds. Move
  it along, and watch the guest's page change.
- In your hotel, give a room type a price. In **Guest links**, connect your
  restaurant and turn on online booking. Press **Open** under the code and book a
  room. Check in, order food, and look at the bill.
- In **Bookings > Bill and link** save the payment. Now the guest can check out.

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

Result: 380 backend tests and 31 website tests pass. The website checks pass with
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
- Merge `feature/restaurant` in both repos when you are happy. It already
  contains all the earlier branches.
