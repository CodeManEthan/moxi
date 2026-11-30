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
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import files, modules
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
LOCKS_DIR = ".locks"
VERSION_PATTERN = r"[0-9a-f]{64}"

# These hardening flags are not all available on Windows. Descriptor checks after the
# open enforce the same file identity and regular-file rules on every platform.
_OPEN_FLAGS = (os.O_RDONLY | getattr(os, "O_BINARY", 0) |
               getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) |
               getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOINHERIT", 0))

# Control-socket errors outside JSON-RPC's reserved range.
REFUSED = 4040
NO_GATE = 4041
BAD_PARAMS = -32602
NO_GATE_TEXT = ("No installed module can distinguish an agent session from the "
                "operator's terminal, so instructions are not activated.")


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


def instructions_dir() -> Path:
    """The current instructions directory from live settings."""
    configured = settings.load()["startup.instructions.directory"]
    return configured if configured is not None else Layout("connector").config_dir() / "instructions"


def target_path(identifier: str | None = None, *, pending: bool = False) -> Path:
    """The global target, or exact `identifier` target, active or pending.

    Raises `ValueError` for an invalid identifier. No caller-supplied path is accepted.
    """
    root = instructions_dir() / PENDING_DIR if pending else instructions_dir()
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


def scan_display(text: str) -> None:
    """Require a dynamic value that startup will display to survive both output scans
    unchanged. Raises a fixed `InstructionError`, never transformed text."""
    if scrub_text(text) != text:
        raise InstructionError("display-unsafe")
    _scan_exact(text)


def read(path: Path) -> Snapshot:
    """Read `path` as one exact stable instruction snapshot.

    The exception names only a fixed reason, never file text or an absolute path.
    """
    try:
        fd = os.open(path, _OPEN_FLAGS)
    except FileNotFoundError as exc:
        raise InstructionMissing() from exc
    except OSError as exc:
        raise InstructionError("open-failed") from exc
    try:
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode):
                raise InstructionError("not-regular")
            if before.st_size > MAX_BYTES:
                raise InstructionError("too-large")
            chunks, size = [], 0
            while size <= MAX_BYTES:
                chunk = os.read(fd, min(1 << 20, MAX_BYTES + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            data = b"".join(chunks)
            after = os.fstat(fd)
        except InstructionError:
            raise
        except OSError as exc:
            raise InstructionError("read-failed") from exc
    finally:
        os.close(fd)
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


def target_fields(identifier: str | None) -> dict[str, Any]:
    fields: dict[str, Any] = {"target": "identifier" if identifier is not None else "global"}
    if identifier is not None:
        fields["identifier_hash"] = hashlib.sha256(identifier.encode()).hexdigest()
    return fields


def propose(source: Path, identifier: str | None = None) -> Snapshot:
    """Validate `source` exactly and atomically replace the selected pending target."""
    if identifier is not None and check_identifier(identifier) is None:
        raise ValueError("invalid identifier")
    snapshot = read(source)
    files.atomic_write(target_path(identifier, pending=True), snapshot.text)
    return read_target(identifier, pending=True)


def _lock_path(identifier: str | None) -> Path:
    key = "global" if identifier is None else hashlib.sha256(identifier.encode()).hexdigest()
    return instructions_dir() / LOCKS_DIR / f"{key}.lock"


def accept(version: str, identifier: str | None = None) -> Snapshot:
    """Activate the selected pending target only when its full digest is `version`."""
    if identifier is not None and check_identifier(identifier) is None:
        raise ValueError("invalid identifier")
    if not isinstance(version, str) or re.fullmatch(VERSION_PATTERN, version) is None:
        raise ValueError("invalid version")
    with files.lock(_lock_path(identifier)):
        pending = read_target(identifier, pending=True)
        if pending.version != version:
            raise InstructionError("version-mismatch")
        files.atomic_write(target_path(identifier), pending.text)
        return read_target(identifier)


def _one_status(identifier: str | None) -> dict[str, Any]:
    row: dict[str, Any] = {"target": "global" if identifier is None else identifier}
    for name, pending in (("active", False), ("pending", True)):
        try:
            snapshot = read_target(identifier, pending=pending)
        except InstructionMissing:
            row[name] = None
        except InstructionError as exc:
            row[name] = {"error": exc.reason}
        else:
            row[name] = {"version": snapshot.version,
                         "modified": snapshot.modified.isoformat(),
                         "chars": snapshot.chars}
    return row


def _identifiers() -> list[str]:
    found: set[str] = set()
    for base in (instructions_dir(), instructions_dir() / PENDING_DIR):
        identifiers_dir = base / IDENTIFIERS_DIR
        try:
            names = [entry.name for entry in identifiers_dir.iterdir() if entry.is_file()]
        except OSError:
            continue
        for name in names:
            if not name.startswith("id-") or not name.endswith(".md"):
                continue
            identifier = name[3:-3]
            if check_identifier(identifier) is not None:
                found.add(identifier)
    return sorted(found)


def status() -> list[dict[str, Any]]:
    """The global row and sorted identifier rows, with metadata but no body or path."""
    return [_one_status(None), *(_one_status(identifier) for identifier in _identifiers())]


def _parse_target(params: object) -> tuple[str | None, str]:
    if not isinstance(params, dict) or not isinstance(params.get("version"), str):
        raise ValueError("bad params")
    global_target = params.get("global") is True
    identifier = params.get("identifier")
    if global_target == isinstance(identifier, str):
        raise ValueError("bad target")
    if identifier is not None and check_identifier(identifier) is None:
        raise ValueError("bad identifier")
    version = params["version"]
    if re.fullmatch(VERSION_PATTERN, version) is None:
        raise ValueError("bad version")
    return identifier, version


async def _event(calls, kind: str, **fields: Any) -> None:
    import asyncio

    from . import calllog

    try:
        await asyncio.to_thread(calllog.event, calls, kind, **fields)
    except Exception:  # noqa: BLE001 -- activation stands without its log row
        pass


def accept_method(registry, calls):
    """The control socket's version-bound instruction activation behind every gate."""
    async def instructions_accept(peer, params: object) -> dict[str, Any]:
        import asyncio

        from moxi import ipc

        try:
            identifier, version = _parse_target(params)
        except ValueError:
            raise ipc.RpcError(BAD_PARAMS, "instructions_accept takes one target and a "
                               "full SHA-256 version") from None
        fields = target_fields(identifier)
        gates = registry.gates()
        if not gates:
            await _event(calls, "instructions-refused", **fields, check="gate",
                         outcome="no-gate")
            raise ipc.RpcError(NO_GATE, NO_GATE_TEXT, {"check": "gate"})
        for module, gate in gates:
            try:
                said = await asyncio.to_thread(gate.peer, peer)
            except Exception:  # noqa: BLE001 -- a failed gate always refuses
                said = f"The activation gate of {module} failed, so instructions stay pending."
            if said is not None:
                await _event(calls, "instructions-refused", **fields, check="peer",
                             module=module, outcome="refused")
                raise ipc.RpcError(REFUSED, str(said), {"check": "peer", "module": module})
        try:
            snapshot = await asyncio.to_thread(accept, version, identifier)
        except (InstructionError, OSError) as exc:
            reason = exc.reason if isinstance(exc, InstructionError) else "write-failed"
            await _event(calls, "instructions-refused", **fields, check="target",
                         outcome=reason)
            raise ipc.RpcError(REFUSED, f"Instructions were not activated ({reason}).",
                               {"check": "target", "reason": reason}) from None
        await _event(calls, "instructions-accepted", **fields, version=snapshot.version,
                     chars=snapshot.chars, outcome="accepted")
        return {**fields, "version": snapshot.version,
                "modified": snapshot.modified.isoformat(), "chars": snapshot.chars}

    return instructions_accept


__all__ = ["BAD_PARAMS", "GLOBAL_NAME", "IDENTIFIERS_DIR", "InstructionError",
           "InstructionMissing", "MAX_BYTES", "MAX_CHARS", "NO_GATE", "NO_GATE_TEXT",
           "PENDING_DIR", "REFUSED", "Snapshot", "UNSCANNED", "VERSION_PATTERN", "accept",
           "accept_method", "instructions_dir", "propose", "read", "read_target",
           "scan_display", "status", "target_fields", "target_path"]
