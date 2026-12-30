"""Cooperative controls shared by nested diagnostic retrieval stages."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_control: ContextVar[Callable[[str], None] | None] = ContextVar(
    "retrieval_checkpoint", default=None
)


class _CheckpointInterrupted(BaseException):
    """Carry the caller's interruption past stage exception translation."""

    def __init__(self, cause: Exception) -> None:
        self.cause = cause


@contextmanager
def retrieval_checkpoints(control: Callable[[str], None] | None) -> Iterator[None]:
    token = _control.set(control)
    try:
        yield
    except _CheckpointInterrupted as exc:
        raise exc.cause from None
    finally:
        _control.reset(token)


def checkpoint(stage: str) -> None:
    control = _control.get()
    if control is not None:
        try:
            control(stage)
        except Exception as exc:
            raise _CheckpointInterrupted(exc) from exc
