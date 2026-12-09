"""Temporary file storage for uploaded files."""

import asyncio
import json
import logging
import re
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Strict UUID v4 pattern used to validate externally-supplied file IDs before
# they are composed into filesystem paths (defence-in-depth).
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


@dataclass
class FileInfo:
    """
    Metadata about a file stored in a :class:`TempFileStore`.

    Attributes:
        id: Unique file identifier (UUID).
        name: Original filename as provided by the uploader.
        size: File size in bytes.
        content_type: MIME type of the file.
        inline: When ``True`` the file is served with
            ``Content-Disposition: inline`` so browsers display it
            (images, video, PDF).  When ``False`` (default) it is served
            with ``Content-Disposition: attachment`` to force a download.
        user_upload: When ``True`` the file originated from a browser upload
            and its content type must be sanitized before serving.  When
            ``False`` (default) the file was produced server-side via
            :meth:`~refast.context.Context.create_file_url` and its content
            type is developer-controlled, so it is served as-is.
    """

    id: str
    name: str
    size: int
    content_type: str
    inline: bool = False
    user_upload: bool = False
    _store: Any = field(default=None, repr=False, compare=False)

    async def read(self) -> bytes:
        """Read the file content from the store.

        Raises:
            RuntimeError: If the :class:`FileInfo` has no associated store.
            FileNotFoundError: If the file has expired or been deleted.
        """
        if self._store is None:
            raise RuntimeError("No store associated with this FileInfo")
        data = await self._store.get_file(self.id)
        if data is None:
            raise FileNotFoundError(f"File {self.id!r} not found or expired")
        return data

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict (without internal store reference)."""
        return {
            "id": self.id,
            "name": self.name,
            "size": self.size,
            "content_type": self.content_type,
            "inline": self.inline,
            # user_upload is intentionally excluded — it is an internal flag
            # and does not need to be exposed to the browser.
        }


class TempFileStore(ABC):
    """
    Abstract base class for temporary file storage.

    Subclasses must implement :meth:`store_file`, :meth:`get_file`,
    :meth:`get_file_info`, and :meth:`delete_file`.

    Args:
        max_size_bytes: Maximum allowed size per file in bytes.
            ``None`` means no limit.
        ttl_seconds: How long files are kept before they expire.
    """

    def __init__(
        self,
        max_size_bytes: int | None = 10 * 1024 * 1024,
        ttl_seconds: int = 3600,
    ) -> None:
        self.max_size_bytes = max_size_bytes
        self.ttl_seconds = ttl_seconds

    def _validate_size(self, data: bytes) -> None:
        """Raise :exc:`ValueError` if *data* exceeds :attr:`max_size_bytes`."""
        if self.max_size_bytes is not None and len(data) > self.max_size_bytes:
            raise ValueError(
                f"File size {len(data)} bytes exceeds the limit of {self.max_size_bytes} bytes"
            )

    @abstractmethod
    async def store_file(
        self,
        data: bytes,
        filename: str,
        content_type: str = "application/octet-stream",
        inline: bool = False,
        user_upload: bool = False,
    ) -> FileInfo:
        """Store *data* and return a :class:`FileInfo` with a unique ID.

        Args:
            data: Raw file bytes.
            filename: Original filename.
            content_type: MIME type.
            inline: Serve inline (``True``) or as attachment (``False``).
            user_upload: ``True`` when the file comes from a browser upload
                (content type should be sanitized at serve time).  ``False``
                (default) for server-generated files.

        Raises:
            ValueError: If *data* exceeds :attr:`max_size_bytes`.
        """
        ...

    @abstractmethod
    async def get_file(self, file_id: str) -> bytes | None:
        """Return the raw bytes for *file_id*, or ``None`` if missing/expired."""
        ...

    @abstractmethod
    async def get_file_info(self, file_id: str) -> FileInfo | None:
        """Return metadata for *file_id*, or ``None`` if missing/expired."""
        ...

    @abstractmethod
    async def delete_file(self, file_id: str) -> None:
        """Delete the file identified by *file_id* (no-op if not found)."""
        ...

    async def close(self) -> None:
        """Stop background tasks and release resources."""
        return None


class MemoryFileStore(TempFileStore):
    """
    In-memory temporary file store.

    Files are stored in a plain Python dict. Suitable for most use cases
    where file sizes are reasonable (controlled by *max_size_bytes*,
    *max_total_bytes*, and *max_files*).

    A background :mod:`asyncio` task cleans up expired entries automatically
    when the store is first used inside a running event loop.

    Args:
        max_size_bytes: Maximum allowed size per file. Defaults to 10 MiB.
        ttl_seconds: Time-to-live for stored files. Defaults to 3600 s.
        max_total_bytes: Maximum total bytes stored across all files.
            Defaults to 100 MiB. ``None`` disables the total-bytes cap.
        max_files: Maximum number of stored files before oldest entries are
            evicted. Defaults to 1000. ``None`` disables the file-count cap.

    Example:
        ```python
        store = MemoryFileStore(max_size_bytes=5 * 1024 * 1024, ttl_seconds=600)
        ui = RefastApp(file_store=store)
        ```
    """

    def __init__(
        self,
        max_size_bytes: int | None = 10 * 1024 * 1024,
        ttl_seconds: int = 3600,
        max_total_bytes: int | None = 100 * 1024 * 1024,
        max_files: int | None = 1000,
    ) -> None:
        super().__init__(max_size_bytes=max_size_bytes, ttl_seconds=ttl_seconds)
        self.max_total_bytes = max_total_bytes
        self.max_files = max_files
        # {file_id: (data, FileInfo, expires_at)}
        self._files: dict[str, tuple[bytes, FileInfo, float]] = {}
        self._cleanup_task: asyncio.Task[None] | None = None

    # ── Cleanup ────────────────────────────────────────────────────────────

    def _start_cleanup(self) -> None:
        """Ensure the background cleanup task is running."""
        try:
            loop = asyncio.get_running_loop()
            if self._cleanup_task is None or self._cleanup_task.done():
                self._cleanup_task = loop.create_task(self._cleanup_loop())
        except RuntimeError:
            pass  # No event loop (e.g. during tests with non-async code)

    async def _cleanup_loop(self) -> None:
        while True:
            try:
                interval = max(min(self.ttl_seconds / 2, 300), 1)
                await asyncio.sleep(interval)
                self._cleanup_expired()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error in MemoryFileStore cleanup loop")

    def _cleanup_expired(self) -> None:
        now = time.monotonic()
        expired = [fid for fid, (_, _, exp) in self._files.items() if exp <= now]
        for fid in expired:
            self._files.pop(fid, None)

    def _current_total_bytes(self) -> int:
        return sum(len(data) for data, _, _ in self._files.values())

    def _evict_for_capacity(self, incoming_size: int) -> None:
        """Evict oldest entries until file-count and total-byte quotas are satisfied."""
        self._cleanup_expired()
        if self.max_files is not None:
            while self._files and len(self._files) >= self.max_files:
                oldest_id = next(iter(self._files))
                self._files.pop(oldest_id, None)
        if self.max_total_bytes is not None:
            total = self._current_total_bytes()
            while self._files and total + incoming_size > self.max_total_bytes:
                oldest_id = next(iter(self._files))
                removed = self._files.pop(oldest_id, None)
                if removed is not None:
                    total -= len(removed[0])

    async def close(self) -> None:
        """Cancel and await the background cleanup task."""
        task = self._cleanup_task
        self._cleanup_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    # ── TempFileStore interface ────────────────────────────────────────────

    async def store_file(
        self,
        data: bytes,
        filename: str,
        content_type: str = "application/octet-stream",
        inline: bool = False,
        user_upload: bool = False,
    ) -> FileInfo:
        self._validate_size(data)
        if self.max_total_bytes is not None and len(data) > self.max_total_bytes:
            raise ValueError(
                f"File size {len(data)} bytes exceeds total store limit of "
                f"{self.max_total_bytes} bytes"
            )
        if self.max_files is not None and self.max_files <= 0:
            raise ValueError("Store max_files quota does not allow storing files")

        self._evict_for_capacity(len(data))

        file_id = str(uuid.uuid4())
        info = FileInfo(
            id=file_id,
            name=filename,
            size=len(data),
            content_type=content_type,
            inline=inline,
            user_upload=user_upload,
            _store=self,
        )
        expires_at = time.monotonic() + self.ttl_seconds
        self._files[file_id] = (data, info, expires_at)
        self._start_cleanup()
        return info

    async def get_file(self, file_id: str) -> bytes | None:
        entry = self._files.get(file_id)
        if entry is None:
            return None
        data, _, expires_at = entry
        if time.monotonic() > expires_at:
            self._files.pop(file_id, None)
            return None
        return data

    async def get_file_info(self, file_id: str) -> FileInfo | None:
        entry = self._files.get(file_id)
        if entry is None:
            return None
        _, info, expires_at = entry
        if time.monotonic() > expires_at:
            self._files.pop(file_id, None)
            return None
        return info

    async def delete_file(self, file_id: str) -> None:
        self._files.pop(file_id, None)


class DiskFileStore(TempFileStore):
    """
    Disk-based temporary file store.

    Files are written to a temporary directory alongside ``.meta.json`` sidecar
    files so metadata survives worker restarts and is readable across multiple
    worker processes. Disk I/O is offloaded to worker threads via
    :func:`asyncio.to_thread`.

    A background :mod:`asyncio` task cleans up expired files automatically.

    Args:
        max_size_bytes: Maximum allowed size per file. Defaults to 100 MiB.
        ttl_seconds: Time-to-live for stored files. Defaults to 3600 s.
        directory: Directory to store files in.  A new temporary directory
            under the system's temp location is created if omitted.
        max_total_bytes: Maximum total bytes stored across all tracked files.
            Defaults to 1 GiB. ``None`` disables the total-bytes cap.
        max_files: Maximum number of stored files before oldest entries are
            evicted. Defaults to 1000. ``None`` disables the file-count cap.

    Example:
        ```python
        store = DiskFileStore(
            max_size_bytes=500 * 1024 * 1024,
            directory="/var/tmp/refast_uploads",
        )
        ui = RefastApp(file_store=store)
        ```
    """

    def __init__(
        self,
        max_size_bytes: int | None = 100 * 1024 * 1024,
        ttl_seconds: int = 3600,
        directory: str | None = None,
        max_total_bytes: int | None = 1024 * 1024 * 1024,
        max_files: int | None = 1000,
    ) -> None:
        super().__init__(max_size_bytes=max_size_bytes, ttl_seconds=ttl_seconds)
        self.max_total_bytes = max_total_bytes
        self.max_files = max_files
        if directory is not None:
            self._directory = Path(directory)
        else:
            import tempfile

            self._directory = Path(tempfile.mkdtemp(prefix="refast_uploads_"))
        self._directory.mkdir(parents=True, exist_ok=True)
        # {file_id: (FileInfo, monotonic_expires_at)}
        self._metadata: dict[str, tuple[FileInfo, float]] = {}
        self._cleanup_task: asyncio.Task[None] | None = None

    def _file_path(self, file_id: str) -> Path:
        """Return the filesystem path for *file_id*.

        Raises ``ValueError`` if *file_id* is not a valid UUID to prevent
        path-traversal attacks in case the ID originates from user input.
        """
        if not _UUID_RE.match(file_id):
            raise ValueError(f"Invalid file ID: {file_id!r}")
        path = self._directory / file_id
        # Belt-and-suspenders: ensure the resolved path stays inside the store directory.
        try:
            path.resolve().relative_to(self._directory.resolve())
        except ValueError as exc:
            raise ValueError(f"Invalid file ID: {file_id!r}") from exc
        return path

    def _meta_path(self, file_id: str) -> Path:
        """Return the sidecar metadata path for *file_id*."""
        data_path = self._file_path(file_id)
        return data_path.with_name(f"{data_path.name}.meta.json")

    def _write_file_and_meta(
        self,
        file_id: str,
        data: bytes,
        meta_payload: dict[str, Any],
    ) -> None:
        data_path = self._file_path(file_id)
        meta_path = self._meta_path(file_id)
        data_path.write_bytes(data)
        meta_path.write_text(json.dumps(meta_payload), encoding="utf-8")

    def _unlink_file_and_meta(self, file_id: str) -> None:
        self._file_path(file_id).unlink(missing_ok=True)
        self._meta_path(file_id).unlink(missing_ok=True)

    def _read_meta_from_disk(self, file_id: str) -> tuple[FileInfo, float] | None:
        """Load metadata from the sidecar ``.meta.json`` file if present and unexpired."""
        try:
            data_path = self._file_path(file_id)
            meta_path = self._meta_path(file_id)
        except ValueError:
            return None

        if not meta_path.is_file() or not data_path.is_file():
            return None

        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            wall_expires = float(raw["expires_at"])
        except Exception:
            logger.warning("Corrupted metadata sidecar for file %s; removing", file_id)
            data_path.unlink(missing_ok=True)
            meta_path.unlink(missing_ok=True)
            return None

        remaining = wall_expires - time.time()
        if remaining <= 0:
            data_path.unlink(missing_ok=True)
            meta_path.unlink(missing_ok=True)
            return None

        info = FileInfo(
            id=str(raw.get("id", file_id)),
            name=str(raw.get("name", "download")),
            size=int(raw.get("size", data_path.stat().st_size)),
            content_type=str(raw.get("content_type", "application/octet-stream")),
            inline=bool(raw.get("inline", False)),
            user_upload=bool(raw.get("user_upload", False)),
            _store=self,
        )
        return info, time.monotonic() + remaining

    # ── Cleanup ────────────────────────────────────────────────────────────

    def _start_cleanup(self) -> None:
        try:
            loop = asyncio.get_running_loop()
            if self._cleanup_task is None or self._cleanup_task.done():
                self._cleanup_task = loop.create_task(self._cleanup_loop())
        except RuntimeError:
            pass

    async def _cleanup_loop(self) -> None:
        while True:
            try:
                interval = max(min(self.ttl_seconds / 2, 300), 1)
                await asyncio.sleep(interval)
                await asyncio.to_thread(self._cleanup_expired)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error in DiskFileStore cleanup loop")

    def _cleanup_expired(self) -> None:
        now_mono = time.monotonic()
        expired = [fid for fid, (_, exp) in list(self._metadata.items()) if exp <= now_mono]
        for fid in expired:
            self._unlink_file_and_meta(fid)
            self._metadata.pop(fid, None)

        # Also sweep any expired sidecar files on disk not tracked in this worker.
        now_wall = time.time()
        try:
            for meta_file in self._directory.glob("*.meta.json"):
                fid = meta_file.name[: -len(".meta.json")]
                if fid in self._metadata or not _UUID_RE.match(fid):
                    continue
                try:
                    raw = json.loads(meta_file.read_text(encoding="utf-8"))
                    if float(raw.get("expires_at", 0)) <= now_wall:
                        self._unlink_file_and_meta(fid)
                except Exception:
                    continue
        except OSError:
            pass

    def _current_total_bytes(self) -> int:
        return sum(info.size for info, _ in self._metadata.values())

    def _evict_for_capacity_sync(self, incoming_size: int) -> None:
        self._cleanup_expired()
        if self.max_files is not None:
            while self._metadata and len(self._metadata) >= self.max_files:
                oldest_id = next(iter(self._metadata))
                self._unlink_file_and_meta(oldest_id)
                self._metadata.pop(oldest_id, None)
        if self.max_total_bytes is not None:
            total = self._current_total_bytes()
            while self._metadata and total + incoming_size > self.max_total_bytes:
                oldest_id = next(iter(self._metadata))
                removed = self._metadata.pop(oldest_id, None)
                self._unlink_file_and_meta(oldest_id)
                if removed is not None:
                    total -= removed[0].size

    async def close(self) -> None:
        """Cancel and await the background cleanup task."""
        task = self._cleanup_task
        self._cleanup_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    # ── TempFileStore interface ────────────────────────────────────────────

    async def store_file(
        self,
        data: bytes,
        filename: str,
        content_type: str = "application/octet-stream",
        inline: bool = False,
        user_upload: bool = False,
    ) -> FileInfo:
        self._validate_size(data)
        if self.max_total_bytes is not None and len(data) > self.max_total_bytes:
            raise ValueError(
                f"File size {len(data)} bytes exceeds total store limit of "
                f"{self.max_total_bytes} bytes"
            )
        if self.max_files is not None and self.max_files <= 0:
            raise ValueError("Store max_files quota does not allow storing files")

        await asyncio.to_thread(self._evict_for_capacity_sync, len(data))

        file_id = str(uuid.uuid4())
        wall_expires = time.time() + self.ttl_seconds
        meta_payload = {
            "id": file_id,
            "name": filename,
            "size": len(data),
            "content_type": content_type,
            "inline": inline,
            "user_upload": user_upload,
            "expires_at": wall_expires,
        }
        await asyncio.to_thread(self._write_file_and_meta, file_id, data, meta_payload)
        info = FileInfo(
            id=file_id,
            name=filename,
            size=len(data),
            content_type=content_type,
            inline=inline,
            user_upload=user_upload,
            _store=self,
        )
        expires_at = time.monotonic() + self.ttl_seconds
        self._metadata[file_id] = (info, expires_at)
        self._start_cleanup()
        return info

    async def get_file(self, file_id: str) -> bytes | None:
        if not _UUID_RE.match(file_id):
            return None
        entry = self._metadata.get(file_id)
        if entry is None:
            loaded = await asyncio.to_thread(self._read_meta_from_disk, file_id)
            if loaded is None:
                return None
            self._metadata[file_id] = loaded
            entry = loaded
        _, expires_at = entry
        if time.monotonic() > expires_at:
            await asyncio.to_thread(self._unlink_file_and_meta, file_id)
            self._metadata.pop(file_id, None)
            return None
        path = self._file_path(file_id)
        if not await asyncio.to_thread(path.exists):
            self._metadata.pop(file_id, None)
            return None
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            self._metadata.pop(file_id, None)
            return None

    async def get_file_info(self, file_id: str) -> FileInfo | None:
        if not _UUID_RE.match(file_id):
            return None
        entry = self._metadata.get(file_id)
        if entry is None:
            loaded = await asyncio.to_thread(self._read_meta_from_disk, file_id)
            if loaded is None:
                return None
            self._metadata[file_id] = loaded
            entry = loaded
        info, expires_at = entry
        if time.monotonic() > expires_at:
            await asyncio.to_thread(self._unlink_file_and_meta, file_id)
            self._metadata.pop(file_id, None)
            return None
        return info

    async def delete_file(self, file_id: str) -> None:
        await asyncio.to_thread(self._unlink_file_and_meta, file_id)
        self._metadata.pop(file_id, None)
