from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, UniqueConstraint, false, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_notification_preferences_user"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    due_reminders: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    overdue_reminders: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    task_assignments: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    invitations: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    class_changes: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    school_assignments: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    assignment_due_reminders: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    submission_receipts: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    submission_feedback: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    email_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    push_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
