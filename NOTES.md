# Notes

Last updated 27 December 2026. The work is on the branch
`feature/finish-and-harden` in both repos. Nothing was merged into `main` and
nothing was deployed.

## Do this first

The database needs two new updates. They add columns and tidy indexes; they do
not delete data. Until you run this, **the dashboard and School pages will show
errors** on this branch. I tested the updates on new throwaway databases, but I
did not run them on your `cybrez` database.

```powershell
cd C:\CYBREZ\Cybrez-core-api
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Then stop both servers with Ctrl+C, and install the safer package versions:

```powershell
cd C:\CYBREZ\Cybrez-core-api
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd C:\CYBREZ\cybrez-web
npm.cmd ci
```

## What works

- **Students:** student role, enrollment, "My schedule", events and courses.
- **Assignments:** hand in a file, hand in again (every version is kept),
  feedback and grades. Uploading from the website never worked before, because
  files were sent in the wrong format. It works now.
- **Notifications:** in the app, and by email if you set up email.
- **Similarity reports:** only compare work inside one school, and always say
  "needs human review". They never give a verdict, and students cannot see them.
- **AI policy:** admins list approved tools, and each course has its own rule.
  Students must say whether they used AI each time they hand in work.
- **AI-writing check:** off by default. It needs a server setting **and** a
  school admin to switch it on. Then staff press a button for one submission.
  It always shows a warning that these tools are unreliable.

## What I fixed

- **Private data in search:** students could find every project, task, comment
  and member email in their school. Employees and viewers could find tasks they
  were not allowed to open. Search now follows the same rules as the pages.
- **Owner's role:** an admin could demote the owner. Now nobody can.
- **Organization overview:** it always failed with an error. It works now, and
  students cannot open it or see unit member lists.
- **Task page:** Logout could be clicked, but the sidebar covered the title and
  the Back and Add buttons. Now they sit side by side.
- **Signup:** a new email and a weak password already worked properly. The real
  bug was capitals: `Amina@...` and `amina@...` became two accounts, and typing
  capitals could stop you logging in. Both are fixed, with clearer messages.
- **Logout:** it failed once your access token had expired, which left the
  session open. Now it always ends the session.
- **Rate limits:** a fake header could avoid them. Fixed, and old entries no
  longer fill up memory.
- **Damaged files:** a broken PDF or DOCX could crash the upload. Now it is
  accepted and marked as unreadable for the lecturer.
- **Database updates:** `alembic check` now finds no differences.

## What does not work yet

- Rooms, courses, classes and events have no delete button.
- Students cannot be removed from a course.
- "My Day" shows classes to lecturers, not to students.
- Timetables repeat weekly. There are no terms, holidays or time zones.
- There is no "forgot password" and no email address check at signup.
- Text inside scanned pictures cannot be compared for similarity.
- Similarity runs during the upload, so it will get slower in a big school.
- A lecturer who leaves by themselves can still be listed on their courses.
- Hotels and logistics are not built.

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

Open `http://localhost:5173`.

1. **Signup:** try the password `abc`, then a good one. Log out and sign up
   again with the same email in capitals. It should say the account exists.
2. **School:** create an organization of type School. Add a room and a course
   with yourself as lecturer.
3. **AI policy:** open **School > AI policy**, add a tool, save, and choose a
   rule for the course.
4. **Student:** sign up a second person in a private window. Invite them from
   **School > Students**, accept the link, then enroll them in the course.
5. **Hand in work:** create an assignment as the lecturer. As the student,
   choose a file, answer the AI question and press **Submit work**.
6. **Review:** as the lecturer, open **Assignments**. Check the declaration and
   the similarity report, then save a grade. The student should see the grade.
7. **Privacy:** as the student, search for the lecturer's email. Nothing should
   appear.
8. **Clashes:** add two classes in the same room at the same time. The second
   must be refused.
9. **Logout:** open any task and press Logout.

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

Result: 252 backend tests and 1 website test pass. The website checks pass with
one old, harmless warning in `ThemeContext.tsx`.

## What only you can do

- Run the "Do this first" steps.
- Change the local database password (see "Secrets in Git history").
- Test on a real phone. I only used a phone-sized browser window.
- Get a privacy policy and terms. You will store students' names, work and
  grades, maybe for children, so ask a lawyer about the rules where you work.
- Decide how long student work is kept and who can ask for it to be deleted.
- Buy a domain, and open real hosting, database and email accounts.
- Follow `DEPLOY_CHECKLIST.md` when you are ready.
- Look at both branches on GitHub and merge them when you are happy.
