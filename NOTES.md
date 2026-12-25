# Overnight build notes

- My Day uses the server's local calendar date and time zone. School schedule
  weekdays follow the existing Monday-first convention.
- This is a recurring weekly class schedule, so "today's classes" matches
  today's weekday and does not represent a one-time dated session.
- My Day tasks are only non-completed tasks assigned to the signed-in user in
  organizations where they still have membership. Archived and deleted tasks
  are excluded.
- The seed data includes an overdue task and a task due on the seed date, plus a
  class scheduled for the seed script's local weekday. Existing seeded rows are
  never deleted or reset.
- Schools now support the non-managing `student` role, course enrollments,
  student invitations, and student-only course, schedule, and upcoming-event
  views. Lecturers can invite students and enroll them in courses they teach.
- Enrollment was tested on a throwaway SQLite database. Set
  `TEST_DATABASE_URL` to a throwaway SQLite URL to run the school tests if the
  local PostgreSQL test service is unavailable. The regular backend test
  configuration still defaults to PostgreSQL.
- Student invitations currently create a shareable acceptance link for an
  existing CYBREZ account. Invitations through the direct-message feature and
  invites for people without an account are not implemented yet.
