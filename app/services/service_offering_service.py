from uuid import UUID

from sqlalchemy.orm import Session

from app.models.persona import Persona
from app.models.service_offering import ServiceOffering
from app.models.user import User
from app.repositories.persona_repository import PersonaRepository
from app.repositories.service_offering_repository import ServiceOfferingRepository
from app.schemas.service_offering import ServiceOfferingCreate, ServiceOfferingUpdate


class ServiceOfferingService:
    @staticmethod
    def serialize(offering: ServiceOffering) -> dict:
        persona = offering.persona
        return {
            "public_id": offering.public_id,
            "persona_public_id": persona.public_id,
            "provider_user_id": offering.provider_user_id,
            "provider_name": persona.display_name,
            "provider_slug": persona.slug,
            "provider_type": persona.type,
            "title": offering.title,
            "category": offering.category,
            "summary": offering.summary,
            "details": offering.details,
            "rate_description": offering.rate_description,
            "is_published": offering.is_published,
            "created_at": offering.created_at,
            "updated_at": offering.updated_at,
        }

    @staticmethod
    def _get_publishable_persona(persona: Persona) -> None:
        if not persona.is_public or not persona.is_directory_visible:
            raise ValueError(
                "Make this persona public and visible in the directory before publishing a service"
            )

    @staticmethod
    def create(
        db: Session,
        current_user: User,
        data: ServiceOfferingCreate,
    ) -> ServiceOffering:
        persona = PersonaRepository.get_user_persona_by_public_id(
            db,
            current_user.id,
            data.persona_public_id,
        )
        if persona is None:
            raise ValueError("Persona not found")
        if data.is_published:
            ServiceOfferingService._get_publishable_persona(persona)

        offering = ServiceOffering(
            persona_id=persona.id,
            provider_user_id=current_user.public_id,
            title=data.title,
            category=data.category,
            summary=data.summary,
            details=data.details,
            rate_description=data.rate_description,
            is_published=data.is_published,
        )
        return ServiceOfferingRepository.create(db, offering)

    @staticmethod
    def get_mine(db: Session, current_user: User) -> list[dict]:
        return [
            ServiceOfferingService.serialize(item)
            for item in ServiceOfferingRepository.get_for_user_list(
                db,
                current_user.public_id,
            )
        ]

    @staticmethod
    def get_public(db: Session, public_id: UUID) -> dict | None:
        offering = ServiceOfferingRepository.get_public(db, public_id)
        return ServiceOfferingService.serialize(offering) if offering else None

    @staticmethod
    def get_public_list(db: Session) -> list[dict]:
        return [
            ServiceOfferingService.serialize(item)
            for item in ServiceOfferingRepository.get_public_list(db)
        ]

    @staticmethod
    def update(
        db: Session,
        current_user: User,
        public_id: UUID,
        data: ServiceOfferingUpdate,
    ) -> dict:
        offering = ServiceOfferingRepository.get_for_user(
            db,
            public_id,
            current_user.public_id,
        )
        if offering is None:
            raise ValueError("Service offering not found")

        values = data.model_dump(exclude_unset=True)
        if values.get("is_published"):
            ServiceOfferingService._get_publishable_persona(offering.persona)
        for field, value in values.items():
            setattr(offering, field, value)
        updated = ServiceOfferingRepository.update(db, offering)
        return ServiceOfferingService.serialize(updated)

    @staticmethod
    def delete(
        db: Session,
        current_user: User,
        public_id: UUID,
    ) -> None:
        offering = ServiceOfferingRepository.get_for_user(
            db,
            public_id,
            current_user.public_id,
        )
        if offering is None:
            raise ValueError("Service offering not found")
        ServiceOfferingRepository.delete(db, offering, current_user.id)