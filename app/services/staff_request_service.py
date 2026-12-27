"""Requests go to the head of the person's main department, and up if needed."""
from uuid import UUID

from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.unit_access import UnitTree
from app.models.organization_unit_membership import OrganizationUnitMembership
from app.models.staff_request import StaffRequest, StaffRequestEvent
from app.models.user import User
from app.schemas.staff_request import StaffRequestCreate
from app.services.notification_service import NotificationService

ANSWERS = {"approved": "approved", "rejected": "rejected"}


class StaffRequestService:
    # --- Who may do what ----------------------------------------------------

    @staticmethod
    def approvers(tree: UnitTree, request: StaffRequest) -> set[UUID]:
        return tree.approvers(request.current_unit_id, request.requester_id)

    @staticmethod
    def can_decide(tree: UnitTree, request: StaffRequest, user_id: UUID) -> bool:
        return request.status == "waiting" and tree.can_approve(
            user_id, request.current_unit_id, request.requester_id
        )

    @staticmethod
    def can_view(tree: UnitTree, request: StaffRequest, user_id: UUID) -> bool:
        return (
            user_id == request.requester_id
            or tree.can_approve(user_id, request.unit_id, request.requester_id)
            or tree.can_approve(user_id, request.current_unit_id, request.requester_id)
        )

    @staticmethod
    def next_level(
        tree: UnitTree, request: StaffRequest, user_id: UUID
    ) -> tuple[bool, int | None]:
        """The next department up where somebody else can answer."""
        above = [*tree.chain(request.current_unit_id)[1:], None]
        if request.current_unit_id not in tree.parents:
            return False, None
        for unit_id in above:
            people = tree.approvers(unit_id, request.requester_id)
            if people and user_id not in people:
                return True, unit_id
        return False, None

    # --- Reading ------------------------------------------------------------

    @staticmethod
    def query(db: Session, organization_id: UUID):
        return (
            db.query(StaffRequest)
            .options(
                joinedload(StaffRequest.requester),
                joinedload(StaffRequest.unit),
                selectinload(StaffRequest.events).joinedload(StaffRequestEvent.actor),
            )
            .filter(StaffRequest.organization_id == organization_id)
            .order_by(StaffRequest.id.desc())
        )

    @staticmethod
    def describe(
        db: Session, tree: UnitTree, requests: list[StaffRequest], user_id: UUID
    ) -> list[dict]:
        waiting = {
            request.id: StaffRequestService.approvers(tree, request)
            for request in requests
            if request.status == "waiting"
        }
        ids = set().union(*waiting.values()) if waiting else set()
        names = dict(
            db.query(User.public_id, User.full_name).filter(User.public_id.in_(ids))
        )
        result = []
        for request in requests:
            can_decide = StaffRequestService.can_decide(tree, request, user_id)
            result.append(
                {
                    **{
                        key: getattr(request, key)
                        for key in (
                            "public_id", "kind", "title", "details", "starts_on",
                            "ends_on", "amount", "status", "requester_id", "created_at",
                        )
                    },
                    "requester_name": request.requester.full_name,
                    "unit_name": request.unit.name if request.unit else None,
                    "waiting_for": sorted(
                        names[id_] for id_ in waiting.get(request.id, ()) if id_ in names
                    ),
                    "can_decide": can_decide,
                    "can_send_up": can_decide
                    and StaffRequestService.next_level(tree, request, user_id)[0],
                    "can_cancel": request.status == "waiting"
                    and user_id == request.requester_id,
                    "events": [
                        {
                            "action": event.action,
                            "actor_name": (
                                event.actor.full_name if event.actor else "Former member"
                            ),
                            "note": event.note,
                            "created_at": event.created_at,
                        }
                        for event in request.events
                    ],
                }
            )
        return result

    # --- Steps --------------------------------------------------------------

    @staticmethod
    def _step(
        db: Session, request: StaffRequest, actor: User, action: str, note: str | None
    ) -> None:
        request.events.append(
            StaffRequestEvent(actor_id=actor.public_id, action=action, note=note)
        )

    @staticmethod
    def _tell(
        db: Session, request: StaffRequest, user_ids, title: str, message: str
    ) -> None:
        for user in db.query(User).filter(User.public_id.in_(user_ids)).all():
            NotificationService.create(
                db, user, title=title, message=message, type="staff_request",
                reference_id=f"{request.organization_id}:{request.public_id}",
            )

    @staticmethod
    def _ask(db: Session, tree: UnitTree, request: StaffRequest) -> None:
        StaffRequestService._tell(
            db, request, StaffRequestService.approvers(tree, request),
            "A request is waiting for you",
            f"{request.requester.full_name} asks: '{request.title}'.",
        )

    @staticmethod
    def create(
        db: Session, organization_id: UUID, user: User, data: StaffRequestCreate
    ) -> StaffRequest:
        tree = UnitTree(db, organization_id)
        main = (
            db.query(OrganizationUnitMembership.organization_unit_id)
            .filter(
                OrganizationUnitMembership.organization_id == organization_id,
                OrganizationUnitMembership.user_id == user.public_id,
                OrganizationUnitMembership.is_main,
            )
            .scalar()
        )
        if not tree.approvers(main, user.public_id):
            raise ValueError("Nobody is above you here, so you do not need to ask.")
        request = StaffRequest(
            organization_id=organization_id,
            requester_id=user.public_id,
            unit_id=main,
            current_unit_id=main,
            **data.model_dump(),
        )
        db.add(request)
        StaffRequestService._step(db, request, user, "asked", None)
        db.commit()
        StaffRequestService._ask(db, tree, request)
        return request

    @staticmethod
    def _lock(db: Session, request: StaffRequest) -> UnitTree:
        db.refresh(request, with_for_update=True)
        if request.status != "waiting":
            raise ValueError("This request is already finished.")
        return UnitTree(db, request.organization_id)

    @staticmethod
    def decide(
        db: Session, request: StaffRequest, user: User, answer: str, note: str | None
    ) -> None:
        tree = StaffRequestService._lock(db, request)
        if not StaffRequestService.can_decide(tree, request, user.public_id):
            raise PermissionError("You cannot answer this request.")
        request.status = answer
        StaffRequestService._step(db, request, user, answer, note)
        db.commit()
        StaffRequestService._tell(
            db, request, [request.requester_id], f"Request {ANSWERS[answer]}",
            f"{user.full_name} {ANSWERS[answer]} '{request.title}'."
            + (f" {note}" if note else ""),
        )

    @staticmethod
    def send_up(
        db: Session, request: StaffRequest, user: User, note: str | None
    ) -> None:
        tree = StaffRequestService._lock(db, request)
        if not StaffRequestService.can_decide(tree, request, user.public_id):
            raise PermissionError("You cannot answer this request.")
        found, unit_id = StaffRequestService.next_level(tree, request, user.public_id)
        if not found:
            raise ValueError("Nobody is above you, so please answer it yourself.")
        request.current_unit_id = unit_id
        StaffRequestService._step(db, request, user, "sent_up", note)
        db.commit()
        StaffRequestService._ask(db, tree, request)
        StaffRequestService._tell(
            db, request, [request.requester_id], "Request sent up",
            f"{user.full_name} sent '{request.title}' one level up.",
        )

    @staticmethod
    def cancel(db: Session, request: StaffRequest, user: User) -> None:
        tree = StaffRequestService._lock(db, request)
        if user.public_id != request.requester_id:
            raise PermissionError("Only the person who asked can cancel.")
        request.status = "cancelled"
        StaffRequestService._step(db, request, user, "cancelled", None)
        db.commit()
        StaffRequestService._tell(
            db, request, StaffRequestService.approvers(tree, request),
            "Request cancelled", f"{user.full_name} cancelled '{request.title}'.",
        )

    @staticmethod
    def cancel_all(db: Session, organization_id: UUID, user_id: UUID) -> None:
        """Someone leaves. The caller saves (commits)."""
        for request in db.query(StaffRequest).filter(
            StaffRequest.organization_id == organization_id,
            StaffRequest.requester_id == user_id,
            StaffRequest.status == "waiting",
        ):
            request.status = "cancelled"
            request.events.append(
                StaffRequestEvent(
                    actor_id=user_id, action="cancelled", note="Left the organization"
                )
            )
