"""The connector's exact instruction-file store.

Active files are `global.md` and `identifiers/id-<identifier>.md` under the configured
instructions directory. Pending files repeat that shape under `pending`. Every read
opens one file once, accepts one bounded stable descriptor snapshot, and delivers it only
when the final scrub and secrets' interface-1 `chat_redact` both leave it unchanged.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from moxi import modules
from moxi.paths import Layout

from . import settings
from .provider import check_identifier, identifier_component
from .scrub import scrub_text

MAX_CHARS = 64_000
MAX_BYTES = MAX_CHARS * 4
UNSCANNED = "[REDACTED:unscanned]"
GLOBAL_NAME = "global.md"
IDENTIFIERS_DIR = "identifiers"
PENDING_DIR = "pending"


class InstructionError(Exception):
    """A safe fixed reason an instruction snapshot cannot be used."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class InstructionMissing(InstructionError):
    """The selected instruction target does not exist."""

    def __init__(self):
        super().__init__("missing")


@dataclass(frozen=True)
class Snapshot:
    """One accepted instruction snapshot and its complete version metadata."""

    text: str
    version: str
    modified: _dt.datetime
    chars: int


def directory() -> Path:
    """The current instructions directory from live settings."""
    configured = settings.load()["startup.instructions.directory"]
    return configured if configured is not None else Layout("connector").config_dir() / "instructions"


def target_path(identifier: str | None = None, *, pending: bool = False) -> Path:
    """The global target, or exact `identifier` target, active or pending.

    Raises `ValueError` for an invalid identifier. No caller-supplied path is accepted.
    """
    root = directory() / PENDING_DIR if pending else directory()
    if identifier is None:
        return root / GLOBAL_NAME
    component = identifier_component(identifier)
    if component is None:
        raise ValueError("invalid identifier")
    return root / IDENTIFIERS_DIR / f"{component}.md"


def _stamp(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _scan_exact(text: str) -> None:
    found = modules.load("secrets", interface=1)
    redact = getattr(found.api, "chat_redact", None) if found.ok else None
    if not callable(redact):
        raise InstructionError("scan-unavailable")
    try:
        safe = redact(text)
    except Exception as exc:  # noqa: BLE001 -- scanner failures are a fixed refusal
        raise InstructionError("scan-failed") from exc
    if safe == UNSCANNED:
        raise InstructionError("scan-failed")
    if safe != text:
        raise InstructionError("scan-changed")


def read(path: Path) -> Snapshot:
    """Read `path` as one exact stable instruction snapshot.

    The exception names only a fixed reason, never file text or an absolute path.
    """
    try:
        fh = path.open("rb")
    except FileNotFoundError as exc:
        raise InstructionMissing() from exc
    except OSError as exc:
        raise InstructionError("open-failed") from exc
    with fh:
        try:
            before = os.fstat(fh.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise InstructionError("not-regular")
            if before.st_size > MAX_BYTES:
                raise InstructionError("too-large")
            data = fh.read(MAX_BYTES + 1)
            after = os.fstat(fh.fileno())
        except InstructionError:
            raise
        except OSError as exc:
            raise InstructionError("read-failed") from exc
    if len(data) > MAX_BYTES:
        raise InstructionError("too-large")
    if _stamp(before) != _stamp(after):
        raise InstructionError("changed")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InstructionError("bad-format") from exc
    if not text or text.startswith("\ufeff") or "\r" in text or len(text) > MAX_CHARS:
        raise InstructionError("bad-format")
    if scrub_text(text) != text:
        raise InstructionError("bad-format")
    _scan_exact(text)
    return Snapshot(text=text, version=hashlib.sha256(data).hexdigest(),
                    modified=_dt.datetime.fromtimestamp(before.st_mtime, _dt.UTC),
                    chars=len(text))


def read_target(identifier: str | None = None, *, pending: bool = False) -> Snapshot:
    """Read the selected active or pending target exactly."""
    if identifier is not None and check_identifier(identifier) is None:
        raise ValueError("invalid identifier")
    return read(target_path(identifier, pending=pending))


__all__ = ["GLOBAL_NAME", "IDENTIFIERS_DIR", "InstructionError", "InstructionMissing",
           "MAX_BYTES", "MAX_CHARS", "PENDING_DIR", "Snapshot", "UNSCANNED", "directory",
           "read", "read_target", "target_path"]
