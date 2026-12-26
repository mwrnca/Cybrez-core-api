import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class SchoolIntegrityReport(Base):
    __tablename__ = "school_integrity_reports"
    __table_args__ = (
        UniqueConstraint(
            "submission_version_id",
            name="uq_school_integrity_report_submission_version",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        default=uuid.uuid4,
        unique=True,
        nullable=False,
        index=True,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.public_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("school_assignments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("school_submissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    submission_version_id: Mapped[int] = mapped_column(
        ForeignKey("school_submission_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    similarity_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0")
    )
    matching_scope: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )
    matching_passages: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    analysis_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="complete"
    )
    analysis_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Optional AI-writing check. Empty unless a staff member ran it.
    ai_check_score_percent: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    ai_check_provider: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    ai_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="needs_human_review"
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.public_id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    assignment = relationship("SchoolAssignment")
    submission = relationship("SchoolSubmission")
    version = relationship("SchoolSubmissionVersion")
