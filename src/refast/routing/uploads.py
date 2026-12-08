"""Streaming file upload, rollback, and safe file-serving helpers."""

from __future__ import annotations

import logging
import re
import unicodedata
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import UploadFile
from fastapi.responses import JSONResponse, Response

from refast.assets import UNSAFE_CONTENT_TYPES as _UNSAFE_CONTENT_TYPES

if TYPE_CHECKING:
    from refast.app import RefastApp
    from refast.utils.temp_file_store import TempFileStore

logger = logging.getLogger(__name__)

# UUID format for validating file IDs received from URLs.
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

_UPLOAD_CHUNK_SIZE = 65536  # 64 KiB streaming read chunk size


class UploadLimitError(Exception):
    """Raised when a streaming upload exceeds per-file or batch byte limits."""

    def __init__(self, message: str, *, filename: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.filename = filename


def sanitize_upload_filename(raw_name: str | None, *, default: str = "upload") -> str:
    """Strip directory components, control characters, and leading/trailing dots/spaces."""
    name = raw_name or default
    sanitized = Path(name).name
    sanitized = "".join(
        c
        for c in sanitized
        if unicodedata.category(c)[0] != "C" and c not in ("/", "\\", "\0")
    ).strip(" .")
    return sanitized or default


def sanitize_upload_content_type(raw_content_type: str | None) -> str:
    """Remap active-content MIME types to ``application/octet-stream``."""
    raw_full = raw_content_type or "application/octet-stream"
    base_ct = raw_full.split(";")[0].strip().lower()
    return "application/octet-stream" if base_ct in _UNSAFE_CONTENT_TYPES else raw_full


def build_content_disposition(name: str, *, inline: bool) -> str:
    """Build a safe RFC 5987 ``Content-Disposition`` header stripping control chars."""
    disposition = "inline" if inline else "attachment"
    safe_name = (
        "".join(c for c in name if unicodedata.category(c)[0] != "C").strip() or "download"
    )
    ascii_name = safe_name.encode("ascii", errors="replace").decode().replace('"', "'")
    encoded_name = urllib.parse.quote(safe_name, safe="")
    return f'{disposition}; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_name}'


async def rollback_uploaded_files(store: TempFileStore, stored_ids: list[str]) -> None:
    """Delete all files already persisted in a partially-failed upload batch."""
    for fid in stored_ids:
        try:
            await store.delete_file(fid)
        except Exception:
            logger.exception("Failed to roll back uploaded file %s", fid)


async def read_upload_stream(
    upload: UploadFile,
    *,
    filename: str,
    per_file_limit: int | None,
    max_total: int | None,
    current_total: int,
    chunk_size: int = _UPLOAD_CHUNK_SIZE,
) -> tuple[bytes, int]:
    """Stream an upload in fixed-size chunks with incremental per-file and batch caps.

    Returns:
        ``(file_bytes_content, updated_total_bytes)``

    Raises:
        UploadLimitError: If either *per_file_limit* or *max_total* is exceeded.
    """
    chunks: list[bytes] = []
    file_bytes = 0
    total_bytes = current_total

    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        file_bytes += len(chunk)
        total_bytes += len(chunk)

        if per_file_limit is not None and file_bytes > per_file_limit:
            raise UploadLimitError(
                f"File size exceeds the limit of {per_file_limit} bytes",
                filename=filename,
            )

        if max_total is not None and total_bytes > max_total:
            raise UploadLimitError("Total upload size exceeds the allowed limit")

        chunks.append(chunk)

    return b"".join(chunks), total_bytes


async def handle_file_upload(
    app: RefastApp,
    files: list[UploadFile],
) -> JSONResponse:
    """Handle multipart file uploads with incremental streaming size checks and rollback."""
    if not files:
        return JSONResponse(
            content={"error": "No files provided"},
            status_code=400,
        )

    max_files = app.max_upload_files
    if len(files) > max_files:
        return JSONResponse(
            content={"error": f"Too many files: maximum {max_files} per request"},
            status_code=400,
        )

    results = []
    stored_ids: list[str] = []
    store = app.file_store
    per_file_limit = store.max_size_bytes
    max_total = app.max_upload_size
    total_bytes = 0

    for upload in files:
        filename = sanitize_upload_filename(upload.filename)

        try:
            data, total_bytes = await read_upload_stream(
                upload,
                filename=filename,
                per_file_limit=per_file_limit,
                max_total=max_total,
                current_total=total_bytes,
            )
        except UploadLimitError as exc:
            await rollback_uploaded_files(store, stored_ids)
            payload: dict[str, str] = {"error": exc.message}
            if exc.filename is not None:
                payload["file"] = exc.filename
            return JSONResponse(content=payload, status_code=413)

        content_type = sanitize_upload_content_type(upload.content_type)

        try:
            info = await store.store_file(
                data, filename, content_type, inline=False, user_upload=True
            )
        except ValueError as exc:
            await rollback_uploaded_files(store, stored_ids)
            return JSONResponse(
                content={"error": str(exc), "file": filename},
                status_code=413,
            )

        stored_ids.append(info.id)
        results.append(info.to_dict())

    return JSONResponse(content={"files": results})


async def handle_file_download(app: RefastApp, file_id: str) -> Response:
    """Serve a stored file by UUID with safe MIME and ``Content-Disposition`` headers."""
    if not _UUID_RE.match(file_id):
        return JSONResponse(content={"error": "File not found or expired"}, status_code=404)

    store = app.file_store
    info = await store.get_file_info(file_id)
    if info is None:
        return JSONResponse(content={"error": "File not found or expired"}, status_code=404)

    data = await store.get_file(file_id)
    if data is None:
        return JSONResponse(content={"error": "File not found or expired"}, status_code=404)

    # Remap active-content MIME types for user-uploaded files only; server-generated
    # files stored via ctx.create_file_url are developer-controlled.
    serve_ct = info.content_type
    if info.user_upload and serve_ct.split(";")[0].strip().lower() in _UNSAFE_CONTENT_TYPES:
        serve_ct = "application/octet-stream"

    headers = {
        "Content-Disposition": build_content_disposition(info.name, inline=info.inline),
        "Content-Length": str(len(data)),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if info.inline:
        headers["Content-Security-Policy"] = "sandbox"

    return Response(
        content=data,
        media_type=serve_ct,
        headers=headers,
    )
