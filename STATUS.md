# Status check (27 December 2026)

> See `NOTES.md` for the result. Everything marked missing below is now done.

This is the starting point, written **before** any code was changed.
The newest branch in both repos was `feature/school-students`
(backend `91edf7e`, website `882cc8a`). The new work is on
`feature/finish-and-harden`.

## The school-students plan

| Part | Status | Details |
|---|---|---|
| Student role and enrollment | Done | Role, course enrollment, invite by link or direct message |
| "My schedule" for students | Done | Courses, weekly timetable, upcoming events |
| Assignments and submissions | Partly done | Versions, feedback and grades work in the API. The website sends uploads as JSON, so uploading from the browser needs checking |
| Notifications | Done | In-app and optional email |
| Similarity reports | Partly done | Report and human review work. Needs the review wording checked and more tests |
| AI-writing check | Missing | Must be off by default, with an unreliable-tool notice |
| AI policy | Missing | Approved tools, course policy, student declaration |

## Problems seen while reading the code

- Rate limits can be avoided by sending a fake `X-Forwarded-For` header.
- Logout fails when the access token has expired, so the session stays alive.
- An admin can change the owner's role.
- Email addresses are case-sensitive at signup and login.
- The local database password is written in `tests/conftest.py`.
- An old `.env.bak` is in git history.
- Persona **does** have a page on the website, although the plan says it does not.
