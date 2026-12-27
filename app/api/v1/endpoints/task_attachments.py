from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user
from app.core.organization_access import has_role
from app.core.permissions import require_role
from app.core.roles import Roles
from app.core.task_access import require_task_view
from app.database.session import get_db
from app.models.membership import Membership
from app.models.shared_core import TaskAttachment
from app.models.task import Task
from app.models.user import User
from app.repositories.task_repository import TaskRepository
from app.schemas.shared_core import TaskAttachmentResponse
from app.services import upload_service
from app.services.activity_log_service import ActivityLogService

router = APIRouter(prefix="/tasks/{task_id}/attachments", tags=["Task attachments"])

MAX_BYTES = 10 * 1024 * 1024
MAX_FILES_PER_TASK = 20
ALLOWED_TYPES = upload_service.DOCUMENT_TYPES + upload_service.IMAGE_TYPES


def _task(db: Session, task_id: UUID, user: User) -> tuple[Task, Membership]:
    """The same rule as opening the task."""
    not_found = HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Task not found."
    )
    task = TaskRepository.get_by_public_id(db, task_id)
    if (
        task is None
        or task.deleted_at is not None
        or task.project.deleted_at is not None
        or task.project.organization.deleted_at is not None
    ):
        raise not_found
    membership = require_role(db, task.project.organization_id, user, Roles.VIEWER)
    access = require_task_view(db, task, user)
    # The head of the task's department may also remove files.
    membership.manages_task = access.can_manage(task.organization_unit_id)
    return task, membership


def _can_delete(attachment: TaskAttachment, membership: Membership) -> bool:
    return membership.manages_task or (
        has_role(membership, Roles.EMPLOYEE)
        and attachment.uploaded_by == membership.user_id
    )


def _response(attachment: TaskAttachment, membership: Membership):
    response = TaskAttachmentResponse.model_validate(attachment)
    response.can_delete = _can_delete(attachment, membership)
    return response


def _attachment(db: Session, task: Task, attachment_id: UUID) -> TaskAttachment:
    attachment = (
        db.query(TaskAttachment)
        .filter(
            TaskAttachment.public_id == attachment_id,
            TaskAttachment.task_id == task.id,
        )
        .first()
    )
    if attachment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found."
        )
    return attachment


@router.get("", response_model=list[TaskAttachmentResponse])
def list_attachments(
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task, membership = _task(db, task_id, current_user)
    return [
        _response(attachment, membership)
        for attachment in db.query(TaskAttachment)
        .options(joinedload(TaskAttachment.uploader))
        .filter(TaskAttachment.task_id == task.id)
        .order_by(TaskAttachment.id)
    ]


@router.post(
    "", response_model=TaskAttachmentResponse, status_code=status.HTTP_201_CREATED
)
def add_attachment(
    task_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task, membership = _task(db, task_id, current_user)
    if not has_role(membership, Roles.EMPLOYEE):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission.",
        )
    if task.project.is_completed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This project is completed, so files cannot be added.",
        )
    data, extension, name = upload_service.read_upload(file, MAX_BYTES, ALLOWED_TYPES)
    # Wait for other uploads to this task, so the limit is really a limit.
    db.query(Task.id).filter(Task.id == task.id).with_for_update().first()
    if (
        db.query(TaskAttachment).filter(TaskAttachment.task_id == task.id).count()
        >= MAX_FILES_PER_TASK
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A task can have at most {MAX_FILES_PER_TASK} files.",
        )
    storage_key = upload_service.storage.save(data, extension)
    attachment = TaskAttachment(
        task_id=task.id,
        uploaded_by=current_user.public_id,
        storage_key=storage_key,
        original_filename=name,
        file_size_bytes=len(data),
    )
    try:
        db.add(attachment)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        upload_service.storage.delete(storage_key)
        raise
    ActivityLogService.log(
        db, task.project.organization.id, current_user.id, "attachment_added", "task",
        task.id, f"Added file '{name}' to '{task.title}'",
    )
    return _response(attachment, membership)


@router.get("/{attachment_id}/file")
def download_attachment(
    task_id: UUID,
    attachment_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task, _ = _task(db, task_id, current_user)
    attachment = _attachment(db, task, attachment_id)
    return upload_service.download(
        attachment.storage_key, attachment.original_filename
    )


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    task_id: UUID,
    attachment_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task, membership = _task(db, task_id, current_user)
    attachment = _attachment(db, task, attachment_id)
    if not _can_delete(attachment, membership):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a manager or the person who added this file can delete it.",
        )
    storage_key, name = attachment.storage_key, attachment.original_filename
    db.delete(attachment)
    db.commit()
    upload_service.storage.delete(storage_key)
    ActivityLogService.log(
        db, task.project.organization.id, current_user.id, "attachment_deleted", "task",
        task.id, f"Deleted file '{name}' from '{task.title}'",
    )
