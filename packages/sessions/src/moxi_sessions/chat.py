"""Moxi's line format for chats held in the upload store."""

from __future__ import annotations

import json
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
    Record,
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
            or not (row.get("title") is None or isinstance(row["title"], str))
            or not isinstance(row.get("read_by"), str)):
        return None
    return row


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
            elif (row.get("type") == "message" and isinstance(row.get("id"), str)
                  and row["id"] and row.get("role") in ("user", "assistant")
                  and isinstance(row.get("blocks"), list)):
                return self.message(row, common)
            else:
                why = BAD_STRUCTURE
        return [Malformed(**common, raw=raw, why=why, unterminated=unterminated)]

    def message(self, row: dict, common: dict) -> list[Record]:
        role = row["role"]
        if role == "user":
            self.turn_id = row["id"]
        stamp = parse_timestamp(row.get("at"))
        text = [block["text"] for block in row["blocks"] if isinstance(block, dict)
                and block.get("type") == "text" and isinstance(block.get("text"), str)]
        return [Message(**common, turn_id=self.turn_id or UNKNOWN,
                        time=stamp if stamp is not None else UNKNOWN,
                        raw_kind="message", raw=row if self.keep_raw else None,
                        role=role, extra={"id": row["id"]}, text="\n".join(text),
                        injected=False if role == "user" else UNKNOWN)]

    def finish(self) -> tuple[Record, ...]:
        return ()
