# CYBREZ Core API

The FastAPI backend for CYBREZ's shared organization workspace and modules.

For fictional, local-only demo accounts and instructions, see
[SEED_DATA.md](./SEED_DATA.md). The seed script is guarded to refuse remote
databases and production/staging environments; it does not delete or reset
existing records.

## My Day

Authenticated users can request `GET /api/v1/dashboard/my-day` for their
overdue tasks, tasks due today, today's school classes, and up to ten unread
notifications. Task results are restricted to tasks assigned to the signed-in
user in organizations where they are currently a member. Class results include
only the user's own lectures in schools where they are a member. The current
server-local date and time zone determine "today".
