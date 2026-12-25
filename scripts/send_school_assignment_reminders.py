from app.database.database import SessionLocal
from app.services.school_assignment_reminder_service import (
    queue_daily_school_assignment_reminders,
)


def main() -> None:
    with SessionLocal() as db:
        created = queue_daily_school_assignment_reminders(db)
    print(f"Queued {created} school assignment reminder(s).")


if __name__ == "__main__":
    main()
