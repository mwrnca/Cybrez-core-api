"""Invite many members at once from a CSV file."""
import csv
from datetime import datetime, timezone
from io import StringIO

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.roles import Roles
from app.models.invitation import Invitation
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.schemas.invitation import InvitationCreate
from app.services.invitation_service import InvitationService

MAX_ROWS = 200
MAX_BYTES = 256 * 1024

_email = TypeAdapter(EmailStr)


class MemberImportService:
    @staticmethod
    def _read(data: bytes) -> list[tuple[int, str, str]]:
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
        email_at = header.index("email")
        role_at = header.index("role") if "role" in header else None

        def cell(line: list[str], index: int | None) -> str:
            return line[index].strip() if index is not None and index < len(line) else ""

        rows = [
            (number, cell(line, email_at), cell(line, role_at).lower() or Roles.VIEWER)
            for number, line in enumerate(lines[1:], start=2)
            if any(value.strip() for value in line)
        ]
        if not rows:
            raise ValueError("The file has no people in it.")
        if len(rows) > MAX_ROWS:
            raise ValueError(f"Import at most {MAX_ROWS} people at a time.")
        return rows

    @staticmethod
    def preview(db: Session, organization: Organization, data: bytes) -> list[dict]:
        rows = MemberImportService._read(data)
        emails = {email.lower() for _, email, _ in rows}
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
        for number, email, role in rows:
            key = email.lower()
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
                problem = None
            seen.add(key)
            results.append(
                {
                    "row": number,
                    "email": email[:320],
                    "role": role[:50],
                    "status": "error" if problem else "ready",
                    "message": problem or "Ready to invite.",
                }
            )
        return results

    @staticmethod
    def run(db: Session, organization: Organization, data: bytes) -> list[dict]:
        """Check the file again, then invite everyone who is ready."""
        results = MemberImportService.preview(db, organization, data)
        for row in results:
            if row["status"] != "ready":
                continue
            try:
                InvitationService.create_invitation(
                    db,
                    organization,
                    InvitationCreate(email=row["email"], role=row["role"]),
                )
                row.update(status="invited", message="Invitation sent.")
            except ValueError as error:
                row.update(status="error", message=str(error))
        return results
