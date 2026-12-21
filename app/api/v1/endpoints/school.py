from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.roles import Roles
from app.database.session import get_db
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.school_course import SchoolCourse
from app.models.school_room import SchoolRoom
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.school import (
    SchoolCourseCreate,
    SchoolCourseResponse,
    SchoolCourseUpdate,
    SchoolRoomCreate,
    SchoolRoomResponse,
    SchoolRoomUpdate,
)


router = APIRouter(
    prefix="/organizations/{organization_public_id}/school",
    tags=["School"],
)


def _require_school_membership(
    db: Session,
    organization_id: UUID,
    user: User,
    *,
    manage: bool = False,
) -> tuple[Organization, Membership]:
    organization = OrganizationRepository.get_by_public_id(db, organization_id)
    if organization is None or organization.organization_type != "school":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School organization not found.",
        )

    membership = MembershipRepository.get_by_user_and_organization(
        db,
        user.public_id,
        organization.public_id,
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this school.",
        )

    if manage and membership.role not in {Roles.OWNER, Roles.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage school resources.",
        )

    return organization, membership


def _get_room(
    db: Session,
    organization_id: UUID,
    room_id: UUID,
) -> SchoolRoom:
    room = (
        db.query(SchoolRoom)
        .filter(
            SchoolRoom.public_id == room_id,
            SchoolRoom.organization_id == organization_id,
        )
        .first()
    )
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found.",
        )
    return room


def _get_course(
    db: Session,
    organization_id: UUID,
    course_id: UUID,
) -> SchoolCourse:
    course = (
        db.query(SchoolCourse)
        .filter(
            SchoolCourse.public_id == course_id,
            SchoolCourse.organization_id == organization_id,
        )
        .first()
    )
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found.",
        )
    return course


def _require_lecturer_membership(
    db: Session,
    organization_id: UUID,
    lecturer_id: UUID,
) -> None:
    if MembershipRepository.get_by_user_and_organization(
        db,
        lecturer_id,
        organization_id,
    ) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The lecturer must be a member of this school.",
        )


@router.get(
    "/rooms",
    response_model=list[SchoolRoomResponse],
)
def list_rooms(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user
    )
    return (
        db.query(SchoolRoom)
        .filter(SchoolRoom.organization_id == organization.public_id)
        .order_by(SchoolRoom.name.asc())
        .all()
    )


@router.post(
    "/rooms",
    response_model=SchoolRoomResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_room(
    organization_public_id: UUID,
    data: SchoolRoomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    room = SchoolRoom(organization_id=organization.public_id, name=data.name)
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


@router.put(
    "/rooms/{room_public_id}",
    response_model=SchoolRoomResponse,
)
def update_room(
    organization_public_id: UUID,
    room_public_id: UUID,
    data: SchoolRoomUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_school_membership(db, organization_public_id, current_user, manage=True)
    room = _get_room(db, organization_public_id, room_public_id)
    if data.name is not None:
        room.name = data.name
    db.commit()
    db.refresh(room)
    return room


@router.get(
    "/courses",
    response_model=list[SchoolCourseResponse],
)
def list_courses(
    organization_public_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user
    )
    return (
        db.query(SchoolCourse)
        .filter(SchoolCourse.organization_id == organization.public_id)
        .order_by(SchoolCourse.name.asc())
        .all()
    )


@router.post(
    "/courses",
    response_model=SchoolCourseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_course(
    organization_public_id: UUID,
    data: SchoolCourseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization, _ = _require_school_membership(
        db, organization_public_id, current_user, manage=True
    )
    _require_lecturer_membership(db, organization.public_id, data.lecturer_id)
    course = SchoolCourse(
        organization_id=organization.public_id,
        name=data.name,
        lecturer_id=data.lecturer_id,
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


@router.put(
    "/courses/{course_public_id}",
    response_model=SchoolCourseResponse,
)
def update_course(
    organization_public_id: UUID,
    course_public_id: UUID,
    data: SchoolCourseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_school_membership(db, organization_public_id, current_user, manage=True)
    course = _get_course(db, organization_public_id, course_public_id)
    if data.name is not None:
        course.name = data.name
    if data.lecturer_id is not None:
        _require_lecturer_membership(
            db, organization_public_id, data.lecturer_id
        )
        course.lecturer_id = data.lecturer_id
    db.commit()
    db.refresh(course)
    return course
