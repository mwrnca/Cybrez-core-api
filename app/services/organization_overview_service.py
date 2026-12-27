from uuid import UUID

from sqlalchemy.orm import Session

from app.core.permissions import require_role
from app.core.roles import Roles
from app.core.task_access import without_private_tasks
from app.models.invitation import Invitation
from app.models.user import User
from app.services.organization_service import (
    OrganizationService,
)
from app.repositories.dashboard_repository import (
    DashboardRepository,
)
from app.repositories.activity_log_repository import (
    ActivityLogRepository,
)


class OrganizationOverviewService:

    @staticmethod
    def get_overview(
        db: Session,
        organization_public_id: UUID,
        current_user: User,
    ):
        organization = OrganizationService.get_by_public_id(
            db,
            organization_public_id,
            current_user,
        )

        # The overview includes the activity log, so use the same rule.
        require_role(db, organization.public_id, current_user, Roles.VIEWER)

        stats = DashboardRepository.get_organization_stats(
            db,
            organization.public_id,
        )

        stats["invitations"] = (
            db.query(Invitation)
            .filter(
                Invitation.organization_id == organization.public_id,
                Invitation.accepted.is_(False),
            )
            .count()
        )

        recent_activity = without_private_tasks(
            db,
            current_user,
            ActivityLogRepository.get_by_organization(db, organization.id),
        )

        return {
            "organization": organization,
            "stats": stats,
            "recent_activity": recent_activity[:10],
        }