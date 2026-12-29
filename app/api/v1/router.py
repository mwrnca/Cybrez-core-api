from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    users,
    organization,
    membership,
    invitation,
    project,
    task,
    comment,
    activity_log,
    dashboard,
    notification,
    persona,
    directory,
    service_offering,
    conversation,
    school,
    school_assignments,
    school_ai,
    school_students,
    shared_core,
    hotel,
    restaurant,
    guest,
    logistics,
    task_attachments,
    staff_requests,
)

from app.api.v1.endpoints import search
from app.api.v1.endpoints.organization_units import router as organization_units_router
from app.api.v1.endpoints.task_workspace import router as task_workspace_router

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(organization.router)
api_router.include_router(membership.router)
api_router.include_router(invitation.router)
api_router.include_router(project.router)
# Register /tasks/me before the UUID route /tasks/{task_public_id}.
api_router.include_router(task_workspace_router)
api_router.include_router(task.router)
api_router.include_router(comment.router)
api_router.include_router(activity_log.router)
api_router.include_router(dashboard.router)
api_router.include_router(notification.router)
api_router.include_router(persona.router)
api_router.include_router(directory.router)
api_router.include_router(service_offering.router)
api_router.include_router(conversation.router)
api_router.include_router(school.router)
api_router.include_router(school_assignments.router)
api_router.include_router(school_ai.router)
api_router.include_router(school_students.router)
api_router.include_router(shared_core.router)
api_router.include_router(task_attachments.router)
api_router.include_router(staff_requests.router)
api_router.include_router(hotel.router)
api_router.include_router(restaurant.router)
api_router.include_router(guest.router)
api_router.include_router(logistics.router)
api_router.include_router(search.router)
api_router.include_router(organization_units_router)