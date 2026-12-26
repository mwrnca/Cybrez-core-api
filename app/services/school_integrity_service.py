import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from difflib import SequenceMatcher
from io import BytesIO
from uuid import UUID

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import PdfReadError, PdfStreamError
from sqlalchemy.orm import Session, joinedload

from app.models.school_assignment import (
    SchoolAssignment,
    SchoolSubmission,
    SchoolSubmissionVersion,
)
from app.services.file_storage import FileStorage


logger = logging.getLogger(__name__)
MAX_ANALYZED_TEXT_CHARACTERS = 200_000
MIN_MATCHING_PASSAGE_WORDS = 8
MAX_PASSAGES = 5
MAX_PASSAGE_CHARACTERS = 1000
TOKEN_PATTERN = re.compile(r"\w+", re.UNICODE)


class DocumentExtractionError(ValueError):
    pass


@dataclass(frozen=True)
class ExtractedText:
    text: str
    truncated: bool


@dataclass(frozen=True)
class IntegrityAnalysis:
    similarity_percent: Decimal
    matching_scope: str | None
    matching_passages: list[str]
    analysis_status: str
    analysis_note: str | None


def extract_submission_text(data: bytes, extension: str) -> ExtractedText:
    try:
        if extension == ".txt":
            text = data.decode("utf-8")
        elif extension == ".pdf":
            reader = PdfReader(BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise DocumentExtractionError(
                    "The PDF is encrypted and its text cannot be read."
                )
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif extension == ".docx":
            document = Document(BytesIO(data))
            paragraphs = [paragraph.text for paragraph in document.paragraphs]
            table_rows = [
                " ".join(cell.text for cell in row.cells)
                for table in document.tables
                for row in table.rows
            ]
            text = "\n".join([*paragraphs, *table_rows])
        else:
            raise DocumentExtractionError(
                "This file type is not supported for text extraction."
            )
    except UnicodeDecodeError as error:
        raise DocumentExtractionError(
            "The text file is not valid UTF-8."
        ) from error
    except (PdfReadError, PdfStreamError, EOFError) as error:
        raise DocumentExtractionError(
            "The PDF could not be read."
        ) from error
    except PackageNotFoundError as error:
        raise DocumentExtractionError(
            "The DOCX package could not be read."
        ) from error
    except DocumentExtractionError:
        raise
    except Exception as error:
        # Damaged files can make the PDF and DOCX readers fail in many ways.
        # A student must still be able to hand in the file.
        raise DocumentExtractionError(
            "The document could not be read."
        ) from error

    text = text.replace("\x00", "")
    truncated = len(text) > MAX_ANALYZED_TEXT_CHARACTERS
    if truncated:
        text = text[:MAX_ANALYZED_TEXT_CHARACTERS]
    return ExtractedText(text=text, truncated=truncated)


def _tokens(text: str) -> list[tuple[str, int, int]]:
    return [
        (match.group(0).casefold(), match.start(), match.end())
        for match in TOKEN_PATTERN.finditer(text)
    ]


def _compare_texts(
    submitted_text: str,
    earlier_text: str,
) -> tuple[Decimal, list[str]]:
    submitted_tokens = _tokens(submitted_text)
    earlier_tokens = _tokens(earlier_text)
    if not submitted_tokens or not earlier_tokens:
        return Decimal("0"), []

    matcher = SequenceMatcher(
        None,
        [token[0] for token in submitted_tokens],
        [token[0] for token in earlier_tokens],
        autojunk=True,
    )
    blocks = [
        block
        for block in matcher.get_matching_blocks()
        if block.size >= MIN_MATCHING_PASSAGE_WORDS
    ]
    if not blocks:
        return Decimal("0"), []

    matched_words = sum(block.size for block in blocks)
    percent = min(100.0, matched_words / len(submitted_tokens) * 100)
    passages = []
    for block in sorted(blocks, key=lambda match: match.size, reverse=True):
        first = submitted_tokens[block.a]
        last = submitted_tokens[block.a + block.size - 1]
        passage = submitted_text[first[1] : last[2]]
        if len(passage) > MAX_PASSAGE_CHARACTERS:
            passage = passage[:MAX_PASSAGE_CHARACTERS].rstrip() + "..."
        passages.append(passage)
        if len(passages) == MAX_PASSAGES:
            break
    return Decimal(f"{percent:.2f}"), passages


def analyze_submission(
    db: Session,
    assignment: SchoolAssignment,
    student_id: UUID,
    submitted_at: datetime,
    data: bytes,
    extension: str,
    storage: FileStorage,
) -> IntegrityAnalysis:
    try:
        current = extract_submission_text(data, extension)
    except DocumentExtractionError:
        logger.exception(
            "Could not extract text for school assignment %s",
            assignment.public_id,
        )
        return IntegrityAnalysis(
            similarity_percent=Decimal("0"),
            matching_scope=None,
            matching_passages=[],
            analysis_status="extraction_error",
            analysis_note="Text extraction failed; this needs human review.",
        )

    if not _tokens(current.text):
        return IntegrityAnalysis(
            similarity_percent=Decimal("0"),
            matching_scope=None,
            matching_passages=[],
            analysis_status="no_text",
            analysis_note=(
                "No selectable text was found. Scanned images are not analyzed."
            ),
        )

    versions = (
        db.query(SchoolSubmissionVersion)
        .join(SchoolSubmission)
        .join(SchoolAssignment)
        .options(
            joinedload(SchoolSubmissionVersion.submission)
            .joinedload(SchoolSubmission.assignment)
        )
        .filter(
            SchoolAssignment.organization_id == assignment.organization_id,
            SchoolSubmission.student_id != student_id,
        )
        .all()
    )
    if submitted_at.tzinfo is None:
        submitted_at = submitted_at.replace(tzinfo=timezone.utc)

    incomplete = current.truncated
    best_percent = Decimal("0")
    best_scope = None
    best_passages: list[str] = []
    for version in versions:
        if version.uploaded_at is None:
            incomplete = True
            continue
        uploaded_at = version.uploaded_at
        if uploaded_at.tzinfo is None:
            uploaded_at = uploaded_at.replace(tzinfo=timezone.utc)
        if uploaded_at >= submitted_at:
            continue
        try:
            earlier_data = storage.read(version.storage_key)
            earlier = extract_submission_text(
                earlier_data,
                f".{version.storage_key.rsplit('.', 1)[-1]}",
            )
        except (OSError, ValueError):
            logger.exception(
                "Could not analyze an earlier school submission version %s",
                version.public_id,
            )
            incomplete = True
            continue
        if earlier.truncated or not _tokens(earlier.text):
            incomplete = True
            continue

        similarity, passages = _compare_texts(current.text, earlier.text)
        if similarity > best_percent:
            best_percent = similarity
            best_passages = passages
            best_scope = (
                "same_assignment"
                if version.submission.assignment_id == assignment.id
                else "earlier_school_submission"
            )

    if incomplete:
        note = (
            "Some text could not be fully analyzed; similarity may be incomplete."
        )
        analysis_status = "incomplete"
    else:
        note = None
        analysis_status = "complete"
    return IntegrityAnalysis(
        similarity_percent=best_percent,
        matching_scope=best_scope,
        matching_passages=best_passages,
        analysis_status=analysis_status,
        analysis_note=note,
    )
