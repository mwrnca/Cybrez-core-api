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
