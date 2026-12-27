"""Safe file uploads, shared by assignments, tasks and deliveries."""
import mimetypes
import zipfile
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.config.settings import settings
from app.services.file_storage import LocalFileStorage

# A small DOCX or XLSX can unpack to gigabytes, so limit that size too.
MAX_UNPACKED_BYTES = 200 * 1024 * 1024

IMAGE_TYPES = [".jpg", ".jpeg", ".png", ".webp"]
DOCUMENT_TYPES = [".pdf", ".docx", ".xlsx", ".txt", ".csv"]

_OFFICE_FILES = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}

storage = LocalFileStorage(
    Path(__file__).resolve().parents[2] / settings.SCHOOL_UPLOAD_DIR
)


def original_filename(filename: str, fallback: str = "file") -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(character for character in basename if character.isprintable())
    return cleaned[:255] or fallback


def _content_matches(extension: str, data: bytes, max_unpacked: int) -> bool:
    if extension == ".pdf":
        return data.startswith(b"%PDF-")
    if extension in {".jpg", ".jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if extension == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == ".webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if extension in _OFFICE_FILES:
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                if sum(item.file_size for item in archive.infolist()) > max_unpacked:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="The uploaded document is too large when unpacked.",
                    )
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            return False
        return {"[Content_Types].xml", _OFFICE_FILES[extension]} <= names
    if extension in {".txt", ".csv"}:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return b"\x00" not in data
    return False


def validate_file(
    filename: str,
    data: bytes,
    allowed_types: list[str],
    type_error: str = "This file type is not allowed.",
    max_unpacked: int = MAX_UNPACKED_BYTES,
) -> str:
    """Check the file's type and content. Returns its extension."""
    extension = Path(filename.replace("\\", "/").rsplit("/", 1)[-1]).suffix.lower()
    if extension not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=type_error,
        )
    if not _content_matches(extension, data, max_unpacked):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The uploaded file content does not match its file type.",
        )
    return extension


def read_upload(file: UploadFile, max_bytes: int, allowed_types: list[str]):
    """Read and check an upload. Returns (data, extension, safe name)."""
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A filename is required.",
        )
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The file is too big. The limit is {max_bytes // (1024 * 1024)} MB.",
        )
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The file is empty.",
        )
    extension = validate_file(file.filename, data, allowed_types)
    return data, extension, original_filename(file.filename)


def download(storage_key: str, filename: str) -> FileResponse:
    path = storage.resolve(storage_key)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The file is unavailable.",
        )
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(storage_key)[0] or "application/octet-stream",
        filename=filename,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
