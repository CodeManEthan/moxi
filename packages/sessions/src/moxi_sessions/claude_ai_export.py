"""Claude web conversations, split and mapped one conversation at a time."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Sequence
from typing import BinaryIO

from .claude import SAFE_ID_RE, parse_timestamp
from .formats import ChatSession, Member, Pick

APP = "claude"
CONVERSATIONS = "conversations.json"
MAX_CONVERSATION_BYTES = 512 << 20
_CHUNK_BYTES = 1 << 20
_SPACE = re.compile(rb"[ \t\r\n]*")
_STRUCTURE = re.compile(rb'["\\{}\[\],]')
_INVALID_ARRAY = "conversations.json must hold a JSON array"


def _split_array(fh: BinaryIO) -> Iterator[bytearray | None]:
    """Yield each array element's bytes. None marks an element that exceeds the cap."""
    opened = active = closed = after_comma = quoted = False
    depth = 0
    escape_at = -1
    data = bytearray()
    oversized = False

    def append(chunk: bytes, start: int, end: int) -> None:
        nonlocal oversized
        if len(data) + end - start > MAX_CONVERSATION_BYTES:
            data.clear()
            oversized = True
        if not oversized:
            data.extend(memoryview(chunk)[start:end])

    while chunk := fh.read(_CHUNK_BYTES):
        position = 0
        while position < len(chunk):
            if not active:
                position = _SPACE.match(chunk, position).end()
                if position == len(chunk):
                    break
                if closed:
                    raise ValueError(_INVALID_ARRAY)
                if not opened:
                    if chunk[position] != ord("["):
                        raise ValueError(_INVALID_ARRAY)
                    opened = True
                    position += 1
                    continue
                if chunk[position] == ord("]") and not after_comma:
                    closed = True
                    position += 1
                    continue
                if chunk[position] in b",]":
                    raise ValueError(_INVALID_ARRAY)
                active = True

            start = position
            for match in _STRUCTURE.finditer(chunk, position):
                position = match.start()
                symbol = chunk[position]
                if quoted:
                    if position == escape_at:
                        continue
                    if symbol == ord("\\"):
                        escape_at = position + 1
                    elif symbol == ord('"'):
                        quoted = False
                elif symbol == ord('"'):
                    quoted = True
                elif symbol in b"{[":
                    depth += 1
                elif depth and symbol in b"}]":
                    depth -= 1
                elif not depth and symbol in b",]":
                    append(chunk, start, position)
                    element = None if oversized else data
                    data = bytearray()
                    oversized = active = False
                    closed = symbol == ord("]")
                    after_comma = not closed
                    position += 1
                    yield element
                    del element
                    break
            else:
                append(chunk, start, len(chunk))
                break
        escape_at = 0 if escape_at == len(chunk) else -1
    if not closed:
        raise ValueError(_INVALID_ARRAY)


def _id(row: dict, field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f"a conversation has a missing or invalid {field}")
    return value


def _stamp(row: dict, field: str) -> str:
    value = row.get(field)
    if parse_timestamp(value) is None:
        raise ValueError(f"a conversation has a missing or invalid {field}")
    return value


def _text(row: dict, field: str) -> str:
    value = row.get(field)
    return value if isinstance(value, str) else ""


def _objects(values: object) -> Iterator[dict]:
    if isinstance(values, list):
        yield from (value for value in values if isinstance(value, dict))


def _block(block: dict) -> dict:
    kind = block.get("type")
    if kind == "text":
        return {"type": kind, "text": _text(block, "text")}
    if kind == "thinking":
        return {"type": kind, "text": _text(block, "thinking")}
    if kind == "tool_use":
        return {"type": kind, "id": _text(block, "id"), "name": _text(block, "name"),
                "input": block.get("input")}
    if kind == "tool_result":
        text = _text(block, "text") or "\n".join(
            _text(part, "text") for part in _objects(block.get("content"))
            if isinstance(part.get("text"), str))
        return {"type": kind, "tool_use_id": _text(block, "tool_use_id"),
                "text": text, "is_error": block.get("is_error") is True}
    return {"type": "other", "kind": _text(block, "type") or "unknown",
            "text": _text(block, "text")}


def _message(row: dict, message_id: str, role: str, stamp: str) -> dict:
    blocks = [_block(block) for block in _objects(row.get("content"))]
    if not blocks and (text := _text(row, "text")):
        blocks.append({"type": "text", "text": text})
    blocks.extend({"type": "attachment", "name": _text(item, "file_name"),
                   "text": _text(item, "extracted_content")}
                  for item in _objects(row.get("attachments")))
    blocks.extend({"type": "file", "name": _text(item, "file_name")}
                  for item in _objects(row.get("files")))
    return {"type": "message", "id": message_id, "role": role, "at": stamp, "blocks": blocks}


def _conversation(row: object) -> ChatSession:
    if not isinstance(row, dict):
        raise ValueError("a conversation isn't an object")
    session_id = _id(row, "uuid")
    if not SAFE_ID_RE.fullmatch(session_id):
        raise ValueError("a conversation has an invalid uuid")
    created = _stamp(row, "created_at")
    updated = _stamp(row, "updated_at")
    messages = row.get("chat_messages")
    if not isinstance(messages, list):
        raise ValueError("a conversation has a missing or invalid chat_messages")
    by_id: dict[str, tuple[dict, str, str, str]] = {}
    has_parents = False
    for message in messages:
        if not isinstance(message, dict):
            raise ValueError("a conversation's message isn't an object")
        message_id = _id(message, "uuid")
        if message_id in by_id:
            raise ValueError("a conversation has repeated message uuids")
        sender = message.get("sender")
        if sender not in ("human", "assistant"):
            raise ValueError("a conversation has a missing or invalid sender")
        stamp = _stamp(message, "created_at")
        parent = _text(message, "parent_message_uuid")
        has_parents |= "parent_message_uuid" in message
        by_id[message_id] = (message, "user" if sender == "human" else "assistant", stamp, parent)

    path = list(by_id)
    if has_parents and path:
        newest = max(reversed(path), key=lambda key: parse_timestamp(by_id[key][2]))
        path = []
        seen: set[str] = set()
        while newest in by_id:
            if newest in seen:
                raise ValueError("a conversation has a loop of parent message uuids")
            path.append(newest)
            seen.add(newest)
            newest = by_id[newest][3]
        path.reverse()

    def mapped() -> Iterator[dict]:
        for message_id in path:
            message, role, stamp, _parent = by_id[message_id]
            yield _message(message, message_id, role, stamp)

    title = row.get("name")
    return ChatSession(APP, session_id, title if isinstance(title, str) else None,
                       created, updated, mapped(), dropped_messages=len(messages) - len(path))


class ClaudeAiExport:
    """The conversations member of a claude.ai export archive or that file alone."""

    name = "claude-ai-export"
    doc = "Claude web conversations from conversations.json or its export zip"

    def pick(self, members: Sequence[tuple[str, int]]) -> Pick:
        names = frozenset(name for name, _size in members)
        read = frozenset(name for name in names if name.rsplit("/", 1)[-1] == CONVERSATIONS)
        return Pick(read=read, skip=names - read if read else frozenset())

    def claims(self, member: Member) -> bool:
        if member.base_name != CONVERSATIONS:
            return False
        head = member.head.lstrip()
        if not head.startswith(b"["):
            return False
        first = head[1:].lstrip()
        if first.startswith(b"]"):
            return True
        if not first.startswith(b"{"):
            return False
        try:
            row, _position = json.JSONDecoder().raw_decode(first.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            # The first conversation can run past the claim's fixed prefix.
            return member.size > len(member.head)
        return isinstance(row.get("uuid"), str) and isinstance(row.get("chat_messages"), list)

    def read(self, member: Member, *,
             on_refused: Callable[[str], None] | None = None) -> Iterator[ChatSession]:
        with member.open() as fh:
            for raw in _split_array(fh):
                if raw is None:
                    if on_refused is not None:
                        on_refused("a conversation past 512 MiB")
                    continue
                try:
                    row = json.loads(raw)
                except (ValueError, RecursionError):
                    if on_refused is not None:
                        on_refused("a conversation isn't valid JSON")
                    continue
                finally:
                    del raw
                try:
                    session = _conversation(row)
                except ValueError as exc:
                    if on_refused is not None:
                        on_refused(str(exc))
                else:
                    yield session
                    del session
                finally:
                    del row


CLAUDE_AI_EXPORT = ClaudeAiExport()
