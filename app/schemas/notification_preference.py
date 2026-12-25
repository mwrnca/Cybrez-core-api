from pydantic import BaseModel, ConfigDict, field_validator


class NotificationPreferences(BaseModel):
    due_reminders: bool
    overdue_reminders: bool
    task_assignments: bool
    invitations: bool
    class_changes: bool
    school_assignments: bool
    assignment_due_reminders: bool
    submission_receipts: bool
    submission_feedback: bool
    email_enabled: bool
    push_enabled: bool

    model_config = ConfigDict(from_attributes=True)


class NotificationPreferencesUpdate(BaseModel):
    due_reminders: bool | None = None
    overdue_reminders: bool | None = None
    task_assignments: bool | None = None
    invitations: bool | None = None
    class_changes: bool | None = None
    school_assignments: bool | None = None
    assignment_due_reminders: bool | None = None
    submission_receipts: bool | None = None
    submission_feedback: bool | None = None
    email_enabled: bool | None = None
    push_enabled: bool | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_null_values(cls, value):
        if value is None:
            raise ValueError("Preference values cannot be null.")
        return value
