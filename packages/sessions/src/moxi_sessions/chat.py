"""Moxi's line format for chats held in the upload store."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from .claude import SAFE_ID_RE, parse_timestamp
from .formats import NAME_RE
from .shape import (
    BAD_STRUCTURE,
    CHAT,
    NOT_OBJECT,
    UNDECODABLE,
    UNKNOWN,
    Malformed,
    Message,
    Other,
    Record,
    ToolCall,
    ToolResult,
    tool_summary,
)


def key_of(app: str, filename: str) -> str | None:
    """The session key of an app's chat filename."""
    session_id = filename.removesuffix(".jsonl")
    if (session_id != filename and NAME_RE.fullmatch(app)
            and SAFE_ID_RE.fullmatch(session_id)):
        return f"{app}:{session_id}"
    return None


def valid_key(session_id: Any) -> bool:
    """Whether a bare or app-qualified chat id can be looked up."""
    if not isinstance(session_id, str):
        return False
    app, separator, one = session_id.partition(":")
    if separator:
        return bool(NAME_RE.fullmatch(app) and SAFE_ID_RE.fullmatch(one))
    return bool(SAFE_ID_RE.fullmatch(session_id))


def head(line: bytes) -> dict | None:
    """Read format fields from a chat's first line."""
    try:
        row = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(row, dict) or row.get("type") != "chat":
        return None
    app, session_id = row.get("app"), row.get("id")
    if not (isinstance(app, str) and NAME_RE.fullmatch(app)
            and isinstance(session_id, str) and SAFE_ID_RE.fullmatch(session_id)):
        return None
    if (not isinstance(row.get("format"), int) or isinstance(row["format"], bool)
            or row["format"] < 1 or parse_timestamp(row.get("created_at")) is None
            or parse_timestamp(row.get("updated_at")) is None
            or "title" not in row or not (row["title"] is None or isinstance(row["title"], str))
            or not isinstance(row.get("read_by"), str)):
        return None
    return row


def message_row(row: Mapping) -> bool:
    return (row.get("type") == "message" and isinstance(row.get("id"), str)
            and bool(row["id"]) and row.get("role") in ("user", "assistant")
            and isinstance(row.get("blocks"), list))


class InvalidChat(ValueError):
    """A chat's header or message is missing a field the line format needs."""


def lines(meta: dict, messages: Iterable[Mapping[str, Any]]) -> Iterator[bytes]:
    """Make the stored lines of a chat, checking its header and each message."""
    first = _line({"type": "chat", "format": 1, **meta})
    if head(first) is None:
        raise InvalidChat("a chat has a missing or invalid header field")
    yield first
    for row in messages:
        if not isinstance(row, Mapping) or not message_row(row):
            raise InvalidChat("a chat has a missing or invalid message field")
        if parse_timestamp(row.get("at")) is None:
            raise InvalidChat("a chat has a missing or invalid message time")
        yield _line(dict(row))


def _line(row: dict) -> bytes:
    return (json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


class Mapper:
    """Turn the line format into session records."""

    closed: tuple[str, ...] = ()

    def __init__(self, *, session_id: str | None, keep_raw: bool, turn_id: str | None = None):
        self.session_id = session_id
        self.keep_raw = keep_raw
        self.turn_id = turn_id

    def feed(self, raw: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Record]:
        at = {"line": line, "offset": offset}
        common = {"harness": CHAT, "session_id": self.session_id, "at": at}
        try:
            row = json.loads(raw)
        except (ValueError, RecursionError):
            why = UNDECODABLE
        else:
            if not isinstance(row, dict):
                why = NOT_OBJECT
            elif offset == 0 and head(raw) is not None:
                return []
            elif message_row(row):
                return self.message(row, common)
            else:
                why = BAD_STRUCTURE
        return [Malformed(**common, raw=raw, why=why, unterminated=unterminated)]

    def message(self, row: dict, common: dict) -> list[Record]:
        role = row["role"]
        if role == "user":
            self.turn_id = row["id"]
        stamp = parse_timestamp(row.get("at"))
        common = {
            **common, "turn_id": self.turn_id or UNKNOWN,
            "time": stamp if stamp is not None else UNKNOWN,
            "raw": row if self.keep_raw else None,
        }
        extra = {"id": row["id"]}
        text: list[str] = []
        attachments: list[str] = []
        files: list[str] = []
        content_kinds: list[str] = []
        records: list[Record] = []
        slot = None
        for block in row["blocks"]:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            body = _text(block, "text")
            if kind == "text":
                if slot is None:
                    slot = len(records)
                text.append(body)
                content_kinds.append(kind)
            elif kind == "attachment":
                label = f"[attachment {_text(block, 'name')}]"
                attachments.append(f"{label}\n{body}" if body else label)
                content_kinds.append(kind)
            elif kind == "file":
                files.append(f"[file {_text(block, 'name')}]")
                content_kinds.append(kind)
            elif kind == "thinking":
                records.append(Message(**common, raw_kind=kind, extra=extra, role=role,
                                       reasoning=True, text=body, content_kinds=(kind,)))
            elif kind == "tool_use":
                name = _text(block, "name") or UNKNOWN
                tool_input = block.get("input")
                records.append(ToolCall(**common, raw_kind=kind, extra=extra, name=name,
                                        call_id=_text(block, "id") or UNKNOWN, input=tool_input,
                                        summary=tool_summary(name, tool_input)))
            elif kind == "tool_result":
                records.append(ToolResult(
                    **common, raw_kind=kind, extra=extra,
                    call_id=_text(block, "tool_use_id") or UNKNOWN,
                    output=body, is_error=block.get("is_error") is True,
                    size_bytes=len(body.encode("utf-8", "replace"))))
            else:
                block_kind = _text(block, "kind") if kind == "other" else kind
                records.append(Other(
                    **common, raw_kind=block_kind if isinstance(block_kind, str) else "other",
                    extra={**extra, "text": body}))
        records.insert(0 if role == "user" else len(records) if slot is None else slot,
                       Message(**common, raw_kind="message", role=role, extra=extra,
                               text="\n".join(text + attachments + files),
                               content_kinds=tuple(content_kinds), injected=False))
        return records

    def finish(self) -> tuple[Record, ...]:
        return ()


def _text(row: dict, key: str) -> str:
    value = row.get(key)
    return value if isinstance(value, str) else ""
