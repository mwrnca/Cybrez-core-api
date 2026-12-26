from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from uuid import UUID

from app.core.role_hierarchy import ROLE_HIERARCHY
from app.core.roles import Roles
from app.models.comment import Comment
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.project import Project
from app.models.task import Task
from app.models.user import User


class SearchRepository:

    @staticmethod
    def _organization_ids_for_user(
        user_id: UUID,
        minimum_role: str = Roles.STUDENT,
    ):
        """Organizations where the user has at least ``minimum_role``.

        Search must follow the same role rules as the normal pages.
        """
        allowed_roles = [
            role
            for role, level in ROLE_HIERARCHY.items()
            if level >= ROLE_HIERARCHY[minimum_role]
        ]
        return select(Membership.organization_id).where(
            Membership.user_id == user_id,
            Membership.role.in_(allowed_roles),
        )

    @staticmethod
    def search_organizations(
        db: Session,
        query: str,
        user_id: UUID,
    ):
        return (
            db.query(Organization)
            .filter(
                Organization.public_id.in_(
                    SearchRepository._organization_ids_for_user(user_id)
                ),
                Organization.deleted_at.is_(None),
                or_(
                    Organization.name.ilike(f"%{query}%"),
                    Organization.description.ilike(f"%{query}%"),
                ),
            )
            .limit(10)
            .all()
        )

    @staticmethod
    def search_projects(
        db: Session,
        query: str,
        user_id: UUID,
    ):
        return (
            db.query(Project)
            .filter(
                Project.organization_id.in_(
                    SearchRepository._organization_ids_for_user(user_id, Roles.VIEWER)
                ),
                Project.deleted_at.is_(None),
                or_(
                    Project.name.ilike(f"%{query}%"),
                    Project.description.ilike(f"%{query}%"),
                ),
            )
            .limit(10)
            .all()
        )

    @staticmethod
    def search_tasks(
        db: Session,
        query: str,
        user_id: UUID,
    ):
        return (
            db.query(Task)
            .join(Project)
            .filter(
                # Employees and viewers only see tasks assigned to them.
                or_(
                    Project.organization_id.in_(
                        SearchRepository._organization_ids_for_user(
                            user_id, Roles.MANAGER
                        )
                    ),
                    and_(
                        Project.organization_id.in_(
                            SearchRepository._organization_ids_for_user(
                                user_id, Roles.VIEWER
                            )
                        ),
                        Task.assignee.has(User.public_id == user_id),
                    ),
                ),
                Task.deleted_at.is_(None),
                or_(
                    Task.title.ilike(f"%{query}%"),
                    Task.description.ilike(f"%{query}%"),
                ),
            )
            .limit(10)
            .all()
        )

    @staticmethod
    def search_comments(
        db: Session,
        query: str,
        user_id: UUID,
    ):
        return (
            db.query(Comment)
            .join(Task)
            .join(Project)
            .filter(
                Project.organization_id.in_(
                    SearchRepository._organization_ids_for_user(user_id, Roles.EMPLOYEE)
                ),
                Comment.deleted_at.is_(None),
                Comment.content.ilike(f"%{query}%"),
            )
            .limit(10)
            .all()
        )

    @staticmethod
    def search_members(
        db: Session,
        query: str,
        user_id: UUID,
    ):
        return (
            db.query(User)
            .join(Membership)
            .filter(
                Membership.organization_id.in_(
                    SearchRepository._organization_ids_for_user(user_id, Roles.VIEWER)
                ),
                User.deleted_at.is_(None),
                or_(
                    User.full_name.ilike(f"%{query}%"),
                    User.email.ilike(f"%{query}%"),
                ),
            )
            .limit(10)
            .all()
        )