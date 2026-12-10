"""Streaming image and video upload validation, storage, and deletion services."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import tempfile
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status

from ..core.config import Settings
from ..schemas.upload import (
    DeleteUploadResponse,
    UploadBatchResponse,
    UploadListResponse,
    UploadMetadataResponse,
)
from .project_service import require_existing_project
from .storage_service import (
    ProjectPaths,
    atomic_write_json,
    ensure_project_directories,
    ensure_within_base,
    read_json_file,
)


@dataclass(frozen=True)
class MediaFormatSpec:
    """Validation specification for a supported image or video format."""

    media_type: Literal["image", "video"]
    canonical_mime: str
    allowed_mimes: frozenset[str]
    min_header_bytes: int
    signature_check: Callable[[bytes], bool]


def _is_jpeg(header: bytes) -> bool:
    return header.startswith(b"\xff\xd8\xff")


def _is_png(header: bytes) -> bool:
    return header.startswith(b"\x89PNG\r\n\x1a\n")


def _is_webp(header: bytes) -> bool:
    return header[:4] == b"RIFF" and header[8:12] == b"WEBP"


def _is_mp4(header: bytes) -> bool:
    return header[4:8] == b"ftyp"


def _is_mov(header: bytes) -> bool:
    return header[4:8] in {b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"}


def _is_avi(header: bytes) -> bool:
    return header[:4] == b"RIFF" and header[8:12] in {b"AVI ", b"AVIX"}


_JPEG_SPEC = MediaFormatSpec(
    media_type="image",
    canonical_mime="image/jpeg",
    allowed_mimes=frozenset({"image/jpeg", "image/jpg", "image/pjpeg"}),
    min_header_bytes=3,
    signature_check=_is_jpeg,
)

SUPPORTED_FORMATS: dict[str, MediaFormatSpec] = {
    ".jpg": _JPEG_SPEC,
    ".jpeg": _JPEG_SPEC,
    ".png": MediaFormatSpec(
        media_type="image",
        canonical_mime="image/png",
        allowed_mimes=frozenset({"image/png"}),
        min_header_bytes=8,
        signature_check=_is_png,
    ),
    ".webp": MediaFormatSpec(
        media_type="image",
        canonical_mime="image/webp",
        allowed_mimes=frozenset({"image/webp"}),
        min_header_bytes=12,
        signature_check=_is_webp,
    ),
    ".mp4": MediaFormatSpec(
        media_type="video",
        canonical_mime="video/mp4",
        allowed_mimes=frozenset({"video/mp4"}),
        min_header_bytes=12,
        signature_check=_is_mp4,
    ),
    ".mov": MediaFormatSpec(
        media_type="video",
        canonical_mime="video/quicktime",
        allowed_mimes=frozenset({"video/quicktime", "video/mp4"}),
        min_header_bytes=12,
        signature_check=_is_mov,
    ),
    ".avi": MediaFormatSpec(
        media_type="video",
        canonical_mime="video/x-msvideo",
        allowed_mimes=frozenset({"video/x-msvideo", "video/avi", "video/msvideo"}),
        min_header_bytes=12,
        signature_check=_is_avi,
    ),
}

_UNSAFE_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_original_filename(raw_filename: str | None) -> str:
    """Strip directory components and control characters from a client filename."""
    if not raw_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is missing a filename.",
        )

    cleaned = _UNSAFE_CHARS_RE.sub("", raw_filename).strip()
    # Extract basename regardless of whether client sent POSIX or Windows separators.
    posix_base = PurePosixPath(cleaned.replace("\\", "/")).name
    base_name = PureWindowsPath(posix_base).name
    if not base_name or base_name in {".", ".."}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename provided.",
        )
    return base_name


def validate_extension_and_mime(
    filename: str,
    raw_content_type: str | None,
) -> tuple[str, MediaFormatSpec]:
    """Validate file extension and declared MIME type against supported formats."""
    ext = Path(filename).suffix.lower()
    spec = SUPPORTED_FORMATS.get(ext)
    if spec is None:
        supported = ", ".join(sorted(SUPPORTED_FORMATS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext or '(none)'}'. Supported formats: {supported}.",
        )

    normalized_mime = (raw_content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime and normalized_mime != "application/octet-stream":
        if normalized_mime not in spec.allowed_mimes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"MIME type '{normalized_mime}' is not valid for '{ext}' files."
                ),
            )

    return ext, spec


def validate_file_signature(header: bytes, ext: str, spec: MediaFormatSpec) -> None:
    """Inspect initial bytes to catch empty files or file-signature mismatches."""
    if len(header) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty files cannot be uploaded.",
        )
    if len(header) < spec.min_header_bytes or not spec.signature_check(header):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File content does not match expected '{ext}' file signature.",
        )


def _target_dir_for_media(paths: ProjectPaths, media_type: Literal["image", "video"]) -> Path:
    return paths.images if media_type == "image" else paths.videos


def _to_metadata_response(record: dict) -> UploadMetadataResponse:
    return UploadMetadataResponse(
        file_id=UUID(record["file_id"]),
        project_id=UUID(record["project_id"]),
        original_filename=record["original_filename"],
        stored_filename=record["stored_filename"],
        media_type=record["media_type"],
        content_type=record["content_type"],
        file_size=record["file_size"],
        uploaded_at=datetime.fromisoformat(record["uploaded_at"]),
    )


async def _stream_to_temp_file(
    upload_file: UploadFile,
    temp_dir: Path,
    ext: str,
    spec: MediaFormatSpec,
    max_file_size: int,
    chunk_size: int,
) -> tuple[Path, int]:
    """Stream upload chunks to a temporary file while enforcing size and signature."""
    temp_path: Path | None = None
    total_bytes = 0
    header_buffer = bytearray()
    signature_validated = False

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=temp_dir,
            prefix=".upload_",
            suffix=".part",
            delete=False,
        ) as temp_handle:
            temp_path = Path(temp_handle.name)

            while True:
                chunk = await upload_file.read(chunk_size)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > max_file_size:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=(
                            f"File exceeds the maximum allowed size of "
                            f"{max_file_size} bytes."
                        ),
                    )

                if not signature_validated:
                    needed = max(spec.min_header_bytes - len(header_buffer), 0)
                    header_buffer.extend(chunk[: max(needed, 16)])
                    if len(header_buffer) >= spec.min_header_bytes:
                        validate_file_signature(bytes(header_buffer), ext, spec)
                        signature_validated = True

                temp_handle.write(chunk)

        if not signature_validated:
            validate_file_signature(bytes(header_buffer), ext, spec)

        return temp_path, total_bytes
    except Exception:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise


async def upload_project_files(
    settings: Settings,
    project_id: UUID,
    files: list[UploadFile],
) -> UploadBatchResponse:
    """Validate, stream, and store multiple image/video files for a project."""
    paths = require_existing_project(settings, project_id)
    ensure_project_directories(paths)

    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file must be provided.",
        )

    if len(files) > settings.max_upload_files_per_request:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Too many files in a single request ({len(files)}). "
                f"Maximum allowed is {settings.max_upload_files_per_request}."
            ),
        )

    staged_items: list[tuple[Path, Path, dict]] = []
    finalized_paths: list[Path] = []

    try:
        for upload_file in files:
            safe_original = sanitize_original_filename(upload_file.filename)
            ext, spec = validate_extension_and_mime(safe_original, upload_file.content_type)
            target_dir = _target_dir_for_media(paths, spec.media_type)

            temp_path, file_size = await _stream_to_temp_file(
                upload_file=upload_file,
                temp_dir=target_dir,
                ext=ext,
                spec=spec,
                max_file_size=settings.max_upload_file_size_bytes,
                chunk_size=settings.upload_chunk_size_bytes,
            )

            file_id = uuid4()
            stored_filename = f"{file_id}{ext}"
            final_path = ensure_within_base(target_dir / stored_filename, target_dir)
            if final_path.exists():
                temp_path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Generated storage filename collided; please retry.",
                )

            normalized_mime = (
                (upload_file.content_type or "").split(";", 1)[0].strip().lower()
            )
            recorded_mime = (
                normalized_mime
                if normalized_mime and normalized_mime != "application/octet-stream"
                else spec.canonical_mime
            )

            record = {
                "file_id": str(file_id),
                "project_id": str(project_id),
                "original_filename": safe_original,
                "stored_filename": stored_filename,
                "media_type": spec.media_type,
                "content_type": recorded_mime,
                "file_size": file_size,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
            }
            staged_items.append((temp_path, final_path, record))

        for temp_path, final_path, _ in staged_items:
            os.replace(temp_path, final_path)
            finalized_paths.append(final_path)

        existing_records = read_json_file(paths.uploads_meta_file, [])
        if not isinstance(existing_records, list):
            existing_records = []

        new_records = [item[2] for item in staged_items]
        atomic_write_json(paths.uploads_meta_file, existing_records + new_records)

        responses = [_to_metadata_response(record) for record in new_records]
        return UploadBatchResponse(
            project_id=project_id,
            uploaded_count=len(responses),
            files=responses,
        )
    except Exception:
        for temp_path, _, _ in staged_items:
            temp_path.unlink(missing_ok=True)
        for final_path in finalized_paths:
            final_path.unlink(missing_ok=True)
        raise
    finally:
        for upload_file in files:
            await upload_file.close()


def list_project_uploads(settings: Settings, project_id: UUID) -> UploadListResponse:
    """List uploaded file metadata for an existing project."""
    paths = require_existing_project(settings, project_id)
    records = read_json_file(paths.uploads_meta_file, [])
    if not isinstance(records, list):
        records = []

    files = [_to_metadata_response(record) for record in records]
    return UploadListResponse(
        project_id=project_id,
        total=len(files),
        files=files,
    )


def delete_project_upload(
    settings: Settings,
    project_id: UUID,
    file_id: UUID,
) -> DeleteUploadResponse:
    """Delete an uploaded file belonging to the project and remove its metadata."""
    paths = require_existing_project(settings, project_id)
    records = read_json_file(paths.uploads_meta_file, [])
    if not isinstance(records, list):
        records = []

    target_index: int | None = None
    target_record: dict | None = None
    for idx, record in enumerate(records):
        if record.get("file_id") == str(file_id) and record.get("project_id") == str(project_id):
            target_index = idx
            target_record = record
            break

    if target_index is None or target_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File '{file_id}' was not found in project '{project_id}'.",
        )

    media_type = target_record["media_type"]
    target_dir = _target_dir_for_media(paths, media_type)
    stored_filename = sanitize_original_filename(target_record["stored_filename"])
    file_path = ensure_within_base(target_dir / stored_filename, target_dir)

    updated_records = [r for i, r in enumerate(records) if i != target_index]
    atomic_write_json(paths.uploads_meta_file, updated_records)
    if file_path.is_file():
        file_path.unlink()

    return DeleteUploadResponse(
        project_id=project_id,
        file_id=file_id,
        deleted=True,
        message=f"Deleted upload '{file_id}' from project '{project_id}'.",
    )


def get_project_upload_file(
    settings: Settings,
    project_id: UUID,
    file_id: UUID,
) -> tuple[Path, UploadMetadataResponse]:
    """Resolve and verify an uploaded media file inside a project's storage directory."""
    paths = require_existing_project(settings, project_id)
    records = read_json_file(paths.uploads_meta_file, [])
    if not isinstance(records, list):
        records = []

    target_record: dict | None = None
    for record in records:
        if record.get("file_id") == str(file_id) and record.get("project_id") == str(project_id):
            target_record = record
            break

    if target_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File '{file_id}' was not found in project '{project_id}'.",
        )

    media_type = target_record["media_type"]
    target_dir = _target_dir_for_media(paths, media_type)
    stored_filename = sanitize_original_filename(target_record["stored_filename"])
    file_path = ensure_within_base(target_dir / stored_filename, target_dir)
    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Stored media file for '{file_id}' was not found on disk.",
        )

    return file_path, _to_metadata_response(target_record)
