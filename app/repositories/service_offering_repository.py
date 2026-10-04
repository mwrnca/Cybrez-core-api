from uuid import UUID

from sqlalchemy.orm import Session, joinedload

from app.models.persona import Persona
from app.models.service_offering import ServiceOffering
from app.models.user import User


class ServiceOfferingRepository:
    @staticmethod
    def get_public(db: Session, public_id: UUID) -> ServiceOffering | None:
        return (
            db.query(ServiceOffering)
            .join(Persona, Persona.id == ServiceOffering.persona_id)
            .join(User, User.public_id == ServiceOffering.provider_user_id)
            .options(joinedload(ServiceOffering.persona))
            .filter(
                ServiceOffering.public_id == public_id,
                ServiceOffering.is_published.is_(True),
                ServiceOffering.deleted_at.is_(None),
                Persona.is_public.is_(True),
                Persona.is_directory_visible.is_(True),
                Persona.deleted_at.is_(None),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
            .first()
        )

    @staticmethod
    def get_for_user(
        db: Session,
        public_id: UUID,
        user_id: UUID,
    ) -> ServiceOffering | None:
        return (
            db.query(ServiceOffering)
            .options(joinedload(ServiceOffering.persona))
            .filter(
                ServiceOffering.public_id == public_id,
                ServiceOffering.provider_user_id == user_id,
                ServiceOffering.deleted_at.is_(None),
            )
            .first()
        )

    @staticmethod
    def get_for_user_list(db: Session, user_id: UUID) -> list[ServiceOffering]:
        return (
            db.query(ServiceOffering)
            .options(joinedload(ServiceOffering.persona))
            .filter(
                ServiceOffering.provider_user_id == user_id,
                ServiceOffering.deleted_at.is_(None),
            )
            .order_by(ServiceOffering.updated_at.desc())
            .all()
        )

    @staticmethod
    def get_public_list(db: Session) -> list[ServiceOffering]:
        return (
            db.query(ServiceOffering)
            .join(Persona, Persona.id == ServiceOffering.persona_id)
            .join(User, User.public_id == ServiceOffering.provider_user_id)
            .options(joinedload(ServiceOffering.persona))
            .filter(
                ServiceOffering.is_published.is_(True),
                ServiceOffering.deleted_at.is_(None),
                Persona.is_public.is_(True),
                Persona.is_directory_visible.is_(True),
                Persona.deleted_at.is_(None),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
            .order_by(ServiceOffering.created_at.desc())
            .all()
        )

    @staticmethod
    def create(db: Session, offering: ServiceOffering) -> ServiceOffering:
        db.add(offering)
        db.commit()
        db.refresh(offering)
        return offering

    @staticmethod
    def update(db: Session, offering: ServiceOffering) -> ServiceOffering:
        db.commit()
        db.refresh(offering)
        return offering

    @staticmethod
    def delete(db: Session, offering: ServiceOffering, user_id: int) -> None:
        from datetime import datetime, timezone

        offering.deleted_at = datetime.now(timezone.utc)
        offering.deleted_by = user_id
        offering.is_published = False
        db.commit()