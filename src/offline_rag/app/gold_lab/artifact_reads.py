"""Read experiment artifacts below configured roots without following links."""

from __future__ import annotations

import os
import stat
from contextlib import ExitStack
from pathlib import Path, PurePosixPath


def read_confined_artifact(root: Path, relative_path: str) -> bytes:
    """Open each path component by descriptor and read a regular file.

    The configured root and its ancestors must also be real directories. The
    descriptor walk keeps a directory replacement from redirecting later opens.
    """
    relative = PurePosixPath(relative_path)
    if (
        relative.is_absolute()
        or not relative.parts
        or ".." in relative.parts
        or "\\" in relative_path
        or ":" in relative_path
        or relative.as_posix() != relative_path
    ):
        raise ValueError("artifact reference must be a canonical relative path")
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        raise OSError("confined artifact reads are unavailable on this platform")
    absolute_root = root.absolute()
    if ".." in absolute_root.parts:
        raise ValueError("artifact root must be canonical")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        parent = os.open(absolute_root.anchor, directory_flags)
        stack.callback(os.close, parent)
        for part in (*absolute_root.parts[1:], *relative.parts[:-1]):
            parent = os.open(part, directory_flags, dir_fd=parent)
            stack.callback(os.close, parent)
        descriptor = os.open(
            relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
        )
        with os.fdopen(descriptor, "rb") as artifact:
            if not stat.S_ISREG(os.fstat(artifact.fileno()).st_mode):
                raise OSError("artifact must be a regular file")
            return artifact.read()
