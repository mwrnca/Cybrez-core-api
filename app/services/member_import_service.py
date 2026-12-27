"""Invite many members at once from a CSV file."""
import csv
from collections import defaultdict
from datetime import datetime, timezone
from io import StringIO

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.roles import Roles
from app.core.unit_access import HEAD, LEADERS, MEMBER
from app.models.invitation import Invitation
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.organization_unit import OrganizationUnit
from app.models.user import User
from app.schemas.invitation import InvitationCreate
from app.services.invitation_service import InvitationService
from app.services.organization_unit_membership_service import (
    OrganizationUnitMembershipService,
)

MAX_ROWS = 200
MAX_BYTES = 256 * 1024

_email = TypeAdapter(EmailStr)


class MemberImportService:
    @staticmethod
    def _read(data: bytes) -> list[dict]:
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError("Save the file as CSV UTF-8 and try again.") from error
        first_line = content.split("\n", 1)[0]
        # Excel uses ";" in some countries.
        delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
        try:
            lines = list(csv.reader(StringIO(content, newline=""), delimiter=delimiter))
        except csv.Error as error:
            raise ValueError("This file could not be read as CSV.") from error
        header = [cell.strip().lower() for cell in lines[0]] if lines else []
        if "email" not in header:
            raise ValueError("The first line must have a column called 'email'.")

        def cell(line: list[str], *names: str) -> str:
            for name in names:
                if name in header and header.index(name) < len(line):
                    return line[header.index(name)].strip()
            return ""

        rows = [
            {
                "row": number,
                "email": cell(line, "email"),
                "role": cell(line, "role").lower(),
                "department": cell(line, "department"),
                "position": cell(line, "position").lower() or MEMBER,
                "job_title": cell(line, "job_title", "job title"),
            }
            for number, line in enumerate(lines[1:], start=2)
            if any(value.strip() for value in line)
        ]
        if not rows:
            raise ValueError("The file has no people in it.")
        if len(rows) > MAX_ROWS:
            raise ValueError(f"Import at most {MAX_ROWS} people at a time.")
        return rows

    @staticmethod
    def _departments(db: Session, organization: Organization) -> dict[str, list]:
        """Find a department by its name, or by "Law / Public Law"."""
        units = {
            unit.id: unit
            for unit in db.query(OrganizationUnit).filter(
                OrganizationUnit.organization_id == organization.public_id,
                OrganizationUnit.deleted_at.is_(None),
            )
        }
        found = defaultdict(list)
        for unit in units.values():
            names, current, seen = [], unit, set()
            while current is not None and current.id not in seen:
                seen.add(current.id)
                names.insert(0, current.name.strip().lower())
                current = units.get(current.parent_unit_id)
            for start in range(len(names)):
                found["/".join(names[start:])].append(unit)
        return found

    @staticmethod
    def _department_problem(
        db: Session, organization: Organization, row: dict, units: list, heads: set
    ) -> str | None:
        name = row["department"]
        if name and not units:
            return f"There is no department called {name[:80]}."
        if len(units) > 1:
            return (
                f"There is more than one {name[:80]}. "
                "Write the one above it too, like: Law / Public Law."
            )
        if row["position"] not in (*LEADERS, MEMBER):
            return "Unknown position. Use one of: head, deputy, member."
        if len(row["job_title"]) > 120:
            return "The job title is too long."
        unit = units[0] if units else None
        try:
            InvitationService.require_department(
                db, organization.public_id, unit, row["role"], row["position"]
            )
            if unit is not None:
                OrganizationUnitMembershipService.check_position(
                    db, unit, row["role"], row["position"]
                )
        except ValueError as error:
            return str(error)
        if unit is not None and row["position"] == HEAD:
            if unit.id in heads:
                return f"The file has more than one head for {unit.name}."
            heads.add(unit.id)
        return None

    @staticmethod
    def preview(db: Session, organization: Organization, data: bytes) -> list[dict]:
        rows = MemberImportService._read(data)
        departments = MemberImportService._departments(db, organization)
        heads: set[int] = set()
        emails = {row["email"].lower() for row in rows}
        accounts = {
            user.email.lower(): user.public_id
            for user in db.query(User).filter(
                func.lower(User.email).in_(emails), User.deleted_at.is_(None)
            )
        }
        members = {
            user_id
            for (user_id,) in db.query(Membership.user_id).filter(
                Membership.organization_id == organization.public_id
            )
        }
        invited = {
            email.lower()
            for (email,) in db.query(Invitation.email).filter(
                Invitation.organization_id == organization.public_id,
                Invitation.accepted.is_(False),
                Invitation.expires_at > datetime.now(timezone.utc),
            )
        }
        roles = [Roles.VIEWER, Roles.EMPLOYEE, Roles.MANAGER, Roles.ADMIN]
        if organization.organization_type == "school":
            roles.append(Roles.STUDENT)

        seen = set()
        results = []
        for row in rows:
            # Without a role: someone who works in a department, or a viewer.
            row["role"] = row["role"] or (
                Roles.EMPLOYEE if row["department"] else Roles.VIEWER
            )
            email, role = row["email"], row["role"]
            key = email.lower()
            units = departments.get(
                "/".join(p.strip() for p in row["department"].lower().split("/")), []
            )
            try:
                _email.validate_python(email)
                valid_email = True
            except ValidationError:
                valid_email = False
            if not valid_email:
                problem = "This is not a valid email address."
            elif key in seen:
                problem = "This email is in the file more than once."
            elif role not in roles:
                problem = f"Unknown role. Use one of: {', '.join(roles)}."
            elif key not in accounts:
                problem = "No CYBREZ account. Ask this person to sign up first."
            elif accounts[key] in members:
                problem = "Already a member."
            elif key in invited:
                problem = "Already invited."
            else:
                problem = MemberImportService._department_problem(
                    db, organization, row, units, heads
                )
            seen.add(key)
            results.append(
                {
                    "row": row["row"],
                    "email": email[:320],
                    "role": role[:50],
                    "department": units[0].name if len(units) == 1 else row["department"][:255],
                    "position": row["position"][:20],
                    "job_title": row["job_title"][:120] or None,
                    "unit_id": units[0].public_id if len(units) == 1 else None,
                    "status": "error" if problem else "ready",
                    "message": problem or "Ready to invite.",
                }
            )
        return results

    @staticmethod
    def run(
        db: Session, organization: Organization, data: bytes, actor: User
    ) -> list[dict]:
        """Check the file again, then invite everyone who is ready."""
        results = MemberImportService.preview(db, organization, data)
        units = {
            unit.public_id: unit
            for unit in db.query(OrganizationUnit).filter(
                OrganizationUnit.public_id.in_(
                    [row["unit_id"] for row in results if row["unit_id"]]
                )
            )
        }
        for row in results:
            if row["status"] != "ready":
                continue
            try:
                InvitationService.create_invitation(
                    db,
                    organization,
                    InvitationCreate(
                        email=row["email"],
                        role=row["role"],
                        position=row["position"],
                        job_title=row["job_title"],
                    ),
                    units.get(row["unit_id"]),
                    actor,
                )
                row.update(status="invited", message="Invitation sent.")
            except ValueError as error:
                row.update(status="error", message=str(error))
        return results
