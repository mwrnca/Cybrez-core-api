from app.database.database import SessionLocal
from app.services.task_reminder_service import queue_daily_task_reminders


def main() -> None:
    with SessionLocal() as db:
        created = queue_daily_task_reminders(db)
    print(f"Queued {created} local task reminder(s).")


if __name__ == "__main__":
    main()
