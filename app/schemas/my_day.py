from datetime import date

from pydantic import BaseModel

from app.schemas.notification import NotificationResponse
from app.schemas.school import SchoolScheduleResponse
from app.schemas.task import TaskResponse


class MyDayResponse(BaseModel):
    today: date
    overdue_tasks: list[TaskResponse]
    tasks_due_today: list[TaskResponse]
    classes_today: list[SchoolScheduleResponse]
    unread_notifications: list[NotificationResponse]
