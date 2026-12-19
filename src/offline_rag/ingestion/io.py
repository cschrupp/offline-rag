"""Atomic filesystem helpers."""

from __future__ import annotations

import errno
import os
import stat
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from offline_rag.core.ids import artifact_bytes_hash


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes via temp file + rename into ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def atomic_publish_directory(
    destination: Path,
    files: dict[str, str],
    *,
    validate: Callable[[Path], None] | None = None,
) -> None:
    """Publish a directory of text files as one logical artifact.

    Writes into a temporary sibling directory, optionally validates that
    temporary directory **before** any existing destination is moved aside,
    then promotes via ``os.replace``. On validation/promotion failure the
    previous destination (if any) is left intact.
    """
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(
        tempfile.mkdtemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
        )
    )
    try:
        for name, text in files.items():
            if "/" in name or "\\" in name or name in {".", ".."}:
                raise ValueError(f"invalid publish filename: {name!r}")
            target = tmp_dir / name
            target.write_text(text, encoding="utf-8")
            with target.open("rb") as handle:
                os.fsync(handle.fileno())

        if validate is not None:
            validate(tmp_dir)

        if destination.exists():
            # Unique non-existing sibling pathname (more portable than
            # os.replace onto an occupied mkdtemp directory).
            backup = destination.parent / (
                f".{destination.name}.bak.{uuid.uuid4().hex}"
            )
            while backup.exists():
                backup = destination.parent / (
                    f".{destination.name}.bak.{uuid.uuid4().hex}"
                )
            os.replace(destination, backup)
            try:
                os.replace(tmp_dir, destination)
            except Exception:
                os.replace(backup, destination)
                raise
            _rmtree(backup)
        else:
            os.replace(tmp_dir, destination)
    except Exception:
        _rmtree(tmp_dir)
        raise


def _rmtree(path: Path) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)


def open_artifact_root(root: Path) -> tuple[Path, int]:
    """Open the caller-authorized artifact root without following later paths."""
    candidate = Path(root).expanduser()
    if candidate.is_symlink():
        raise ValueError("native artifact root cannot be a symlink")
    resolved = candidate.resolve(strict=True)
    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    descriptor = os.open(resolved, flags)
    return resolved, descriptor


def read_regular_file_at(root_fd: int, filename: str) -> bytes:
    """Read one non-symlink regular file relative to an already-open root."""
    if not filename or Path(filename).name != filename or filename in {".", ".."}:
        raise ValueError("artifact filename must be a single leaf")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        descriptor = os.open(filename, flags, dir_fd=root_fd)
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise ValueError("native artifact path is not a regular file") from exc
        raise
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("native artifact must be a regular file")
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def publish_immutable_bytes_at(root_fd: int, filename: str, data: bytes) -> None:
    """Publish a file without replacement, safely handling concurrent writers."""
    temp_name = f".{filename}.{uuid.uuid4().hex}.tmp"
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    descriptor = os.open(temp_name, flags, 0o600, dir_fd=root_fd)
    try:
        with os.fdopen(descriptor, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(
                temp_name,
                filename,
                src_dir_fd=root_fd,
                dst_dir_fd=root_fd,
                follow_symlinks=False,
            )
        except FileExistsError:
            return
        os.fsync(root_fd)
    finally:
        os.close(descriptor)
        try:
            os.unlink(temp_name, dir_fd=root_fd)
        except FileNotFoundError:
            pass


def read_pinned_artifact(
    root: Path, filename: str, expected_digest: str | None
) -> bytes:
    """Confine an artifact read and verify the original bytes before decoding."""
    _, descriptor = open_artifact_root(root)
    try:
        data = read_regular_file_at(descriptor, filename)
    finally:
        os.close(descriptor)
    if expected_digest is not None and artifact_bytes_hash(data) != expected_digest:
        raise ValueError("stored artifact bytes differ from pinned checksum")
    return data
