"""The handlers of turns' page, and the feed that carries the live list to its stream.

One `pagereader.Reader` per page server keeps the list. It starts on the page's first read
or subscribe and runs until the page server stops: its scans, watches and timed reads are
not a request, a stream or a busy hold, so they never delay loopback's idle exit, and that
exit is what stops them when no one has looked for the page's idle time. At process exit
every watch is closed.

- `GET /api/sessions` waits, on its worker thread, at most `FIRST_S` seconds for the
  reader's first scan and the first read of each session it found, then answers the list
  as it stands with the server's `now`. Later reads answer at once.
- `GET /api/shells` asks the matching live Codex endpoint for its in-memory running
  shell tails. A missing, mismatched, incapable or unreadable endpoint answers an empty,
  complete list.
- `GET /api/events` streams the `sessions` topic. Each change the reader reports asks the
  topic's `Snapshot` for one rebuild, which publishes only when the list differs from the
  last one sent; the first value goes out once the first scan has finished.

Like `page`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import json
import logging
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from typing import Any

from moxi import modules

from . import client
from .acp.chat import has_run
from .page import CHAT_TOPIC, INTERACTIONS_TOPIC, TOPIC
from .pagereader import Reader
from .results import ERROR_CAPABILITY

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"turns' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: The longest the page's first read waits for the first scan and reads, in seconds.
FIRST_S = 5.0

log = logging.getLogger("moxi.turns.page")

_reader_lock = threading.Lock()
_reader_now: Reader | None = None


def _reader() -> Reader:
    """The page server's one reader, started on first use."""
    global _reader_now
    with _reader_lock:
        if _reader_now is None:
            _reader_now = Reader()
            _reader_now.start()
        return _reader_now


@atexit.register
def _stop_reader() -> None:
    with _reader_lock:
        reader = _reader_now
    if reader is not None:
        reader.stop()


def sessions(call: Any) -> dict[str, Any]:
    """`GET /api/sessions`: the list now, with the server's `now`."""
    reader = _reader()
    reader.wait_first(FIRST_S)
    return {"now": time.time(), **_named(reader.value())}


def _session(session_id: str):
    found = client.find(session_id=session_id)
    if found is None or found.session_id != session_id:
        if found is not None:
            found.close()
        raise lb.Refused("that session is no longer live")
    return found


@contextlib.contextmanager
def _refused_unless_offered(what: str) -> Iterator[None]:
    """Refuse the request when the session says it does not offer `what`, as one in a
    terminal has no chat. Any other error passes."""
    try:
        yield
    except client.TurnsError as exc:
        if exc.code != ERROR_CAPABILITY:
            raise
        raise lb.Refused(f"this session does not offer {what}") from None


#: What a tool call does in plain words, by its ACP kind, and the words for any other kind.
#: The Sessions page writes the same words on the phone.
CALL_WORDS = {
    "read": "Read",
    "edit": "Edit",
    "delete": "Delete",
    "move": "Move",
    "search": "Search",
    "execute": "Run a command",
    "think": "Think",
    "fetch": "Fetch",
    "switch_mode": "Switch mode",
}
OTHER_CALL = "Use a tool"


def _titles(record: dict[str, Any], detail: dict[str, Any]) -> tuple[str, str | None]:
    """An interaction row's `title`, which the phone gets, and its `detail.title`, which
    only the desk gets and shows first. A permission's own title can be the command itself,
    so it goes in the second and the first says only the kind of call. A question's own
    title goes in the first, after its detail's title when it has one."""
    own = str(record.get("title") or "")
    named = detail.get("title") if isinstance(detail.get("title"), str) else None
    if record.get("kind") == "permission":
        kind = detail.get("kind")
        words = CALL_WORDS.get(kind, OTHER_CALL) if isinstance(kind, str) else OTHER_CALL
        return words, named or own or None
    return ": ".join(one for one in (named, own) if one), named


def _interaction_row(record: dict[str, Any]) -> dict[str, Any]:
    detail = record.get("detail") if isinstance(record.get("detail"), dict) else {}
    locations = detail.get("locations") if isinstance(detail.get("locations"), list) else []
    title, named = _titles(record, detail)
    return {
        "interaction": str(record.get("interaction") or ""),
        "session_id": record.get("session_id") if isinstance(record.get("session_id"), str)
        else None,
        "agent_id": record.get("agent_id") if isinstance(record.get("agent_id"), str)
        else None,
        "kind": str(record.get("kind") or "question"),
        "title": title,
        "detail": {
            "title": named,
            "kind": detail.get("kind") if isinstance(detail.get("kind"), str) else None,
            "locations": [{"path": str(one["path"])} for one in locations
                          if isinstance(one, dict) and isinstance(one.get("path"), str)],
            "rawInput": json.dumps(detail.get("rawInput"), sort_keys=True)
            if detail.get("rawInput") is not None else None,
        },
        "options": [{"option": str(one.get("option") or ""),
                     "name": str(one.get("name") or ""),
                     "kind": str(one.get("kind") or "")}
                    for one in record.get("options") or () if isinstance(one, dict)],
        "schema": json.dumps(record.get("schema"), sort_keys=True)
        if record.get("schema") is not None else None,
        "turn_id": record.get("turn_id") if isinstance(record.get("turn_id"), str) else None,
        "opened_at": float(record.get("opened_at") or 0),
        "closed_at": float(record["closed_at"])
        if isinstance(record.get("closed_at"), (int, float)) else None,
        "how": record.get("how") if isinstance(record.get("how"), str) else None,
        "by": record.get("by") if isinstance(record.get("by"), str) else None,
    }


def _contents(item: dict[str, Any]) -> tuple[str | None, str | None]:
    """A chat item's `content` and `whole_content`, both for the desk alone: the gateway
    sends the phone neither. In `content`, only text is output, and only once the call has
    run: a diff is an edit's input, a terminal block or a link names what the call
    was given, and an agent may put the input's own text in a call's content before it runs.
    `content_ran` says whether the call had run when the content was written; an item of a
    host that doesn't say is taken by its status."""
    whole = item.get("content")
    if whole is None:
        return None, None
    ran = item.get("content_ran")
    if not isinstance(ran, bool):
        ran = has_run(item.get("status"))
    texts = []
    for block in whole if ran and isinstance(whole, list) else ():
        inner = block.get("content") if isinstance(block, dict) else None
        if isinstance(inner, dict) and block.get("type") == "content" \
                and inner.get("type") == "text" and isinstance(inner.get("text"), str):
            texts.append({"type": "content", "content": {"type": "text",
                                                         "text": inner["text"]}})
    return (json.dumps(texts, sort_keys=True),
            None if texts == whole else json.dumps(whole, sort_keys=True))


def _chat_item(item: dict[str, Any]) -> dict[str, Any]:
    interaction = item.get("interaction")
    locations = item.get("locations") if isinstance(item.get("locations"), list) else []
    nullable = ("role", "text", "state", "reason", "by", "session_id", "agent_id",
                "turn_id", "delivery", "event", "title", "tool_kind", "status")
    row = {key: item.get(key) if isinstance(item.get(key), str) else None for key in nullable}
    content, whole_content = _contents(item)
    return {
        "id": str(item.get("id") or ""),
        "cursor": int(item.get("cursor") or 0),
        "kind": str(item.get("kind") or "message"),
        "at": float(item.get("at") or 0),
        **row,
        "input": json.dumps(item.get("input"), sort_keys=True)
        if item.get("input") is not None else None,
        "content": content,
        "whole_content": whole_content,
        "locations": [{"path": str(one["path"])} for one in locations
                      if isinstance(one, dict) and isinstance(one.get("path"), str)],
        "plan": json.dumps(item.get("plan"), sort_keys=True)
        if item.get("plan") is not None else None,
        "interaction": _interaction_row(interaction)
        if isinstance(interaction, dict) else None,
        "collapsed": item.get("collapsed") if isinstance(item.get("collapsed"), bool)
        else None,
    }


def _chat_row(value: dict[str, Any]) -> dict[str, Any]:
    return {"session": value.get("session"),
            "items": [_chat_item(item) for item in value.get("items") or ()],
            "cursor": int(value.get("cursor") or 0),
            "turn_self_started": value.get("turn_self_started") is True}


def _open_interaction_row(record: dict[str, Any]) -> dict[str, Any]:
    return {**_interaction_row(record), "session_key": record["session_key"]}


def interactions(call: Any) -> dict[str, Any]:
    """`GET /api/interactions`: the open interactions Moxi can answer."""
    return {"interactions": [_open_interaction_row(row) for row in _reader().interactions()]}


def asks(call: Any) -> dict[str, Any]:
    """`GET /api/asks`, which the gateway doesn't reach: every open interaction, a Claude
    Code permission prompt or question too."""
    return {"asks": [_open_interaction_row(row) for row in _reader().asks()]}


def chat(call: Any) -> dict[str, Any]:
    with _refused_unless_offered("chat"):
        return _chat_row(_reader().open_chat(call.query["session"],
                                             int(call.query.get("since") or 0)))


def options(call: Any) -> dict[str, Any]:
    with _refused_unless_offered("options"), _session(call.query["session"]) as found:
        return {"options": [json.dumps(row, sort_keys=True) for row in found.options()]}


def _take_answer(call: Any) -> dict[str, Any]:
    body = call.body
    payload: dict[str, Any] = {}
    if body.get("option") is not None:
        payload["option"] = body["option"]
    if body.get("action") is not None:
        payload["action"] = body["action"]
    if body.get("content") is not None:
        try:
            content = json.loads(body["content"])
        except (TypeError, ValueError):
            raise lb.Refused("the question answer is not valid JSON") from None
        if not isinstance(content, dict):
            raise lb.Refused("the question answer is not an object")
        payload["content"] = content
    with _session(body["session"]) as found:
        return {"taken": found.answer_interaction(body["interaction"], payload)}


_ANSWER_JOBS = 4096
_answer_jobs: OrderedDict[str, tuple[str, bool]] = OrderedDict()
_answer_jobs_lock = threading.Lock()


def _answer_once(call: Any, route: str) -> bool:
    assert call.key is not None
    fingerprint = route + ":" + json.dumps(call.body, sort_keys=True, separators=(",", ":"))
    with _answer_jobs_lock:
        previous = _answer_jobs.get(call.key)
        if previous is not None:
            if previous[0] != fingerprint:
                raise lb.Refused("this Idempotency-Key was used for another request")
            _answer_jobs.move_to_end(call.key)
            return previous[1]
        result = _take_answer(call)
        _answer_jobs[call.key] = (fingerprint, result["taken"])
        _answer_jobs.move_to_end(call.key)
        while len(_answer_jobs) > _ANSWER_JOBS:
            _answer_jobs.popitem(last=False)
        return result["taken"]


def answer(call: Any) -> dict[str, Any]:
    return {"taken": _answer_once(call, "desk")}


def answer_phone(call: Any) -> Any:
    _answer_once(call, "phone")
    return lb.Accepted(f"/api/answer-status?job={call.key}")


def answer_status(call: Any) -> dict[str, Any]:
    with _answer_jobs_lock:
        found = _answer_jobs.get(call.query["job"])
        return {"taken": None if found is None else found[1]}


def _delivery(delivery: Any, *, started: str = "delivered") -> dict[str, Any]:
    state = "queued"
    try:
        value = delivery.wait_started(0)
    except TimeoutError:
        pass
    else:
        state = "failed" if type(value).__name__ in ("Refused", "Lost") else started
    return {"delivery": delivery.id, "state": state}


def _deliver_after_idle_steer(found: Any, steered: Any, text: str) -> None:
    try:
        result = steered.wait_started(None)
        if type(result).__name__ == "Refused" and getattr(result, "reason", None) == "idle":
            found.deliver(text, by="page")
    except Exception:  # noqa: BLE001 -- the request has answered; the feed shows the failure
        log.exception("could not settle page steer %s", steered.id)
    finally:
        found.close()


def send(call: Any) -> dict[str, Any]:
    body = call.body
    found = _session(body["session"])
    handed_off = False
    try:
        facts = found.facts()
        if facts.turn_open and "steer" in found.capabilities:
            steered = found.steer(body["text"], by="page")
            try:
                result = steered.wait_started(0)
            except TimeoutError:
                worker = threading.Thread(
                    target=_deliver_after_idle_steer,
                    args=(found, steered, body["text"]),
                    daemon=True,
                    name="moxi-page-steer",
                )
                worker.start()
                handed_off = True
                return {"delivery": steered.id, "state": "queued"}
            if type(result).__name__ != "Refused" or getattr(result, "reason", None) != "idle":
                return _delivery(steered, started="steered")
        return _delivery(found.deliver(body["text"], by="page"))
    finally:
        if not handed_off:
            found.close()


def next_turn(call: Any) -> dict[str, Any]:
    with _session(call.body["session"]) as found:
        return _delivery(found.deliver(call.body["text"], by="page"))


def interrupt(call: Any) -> dict[str, Any]:
    with _session(call.body["session"]) as found:
        found.cancel()
        return _delivery(found.deliver(call.body["text"], by="page"))


def cancel(call: Any) -> dict[str, Any]:
    with _session(call.body["session"]) as found:
        return {"result": found.cancel()}


def release(call: Any) -> dict[str, Any]:
    with _session(call.body["session"]) as found:
        return {"taken": found.turn_end(call.body["turn_id"])}


def option_set(call: Any) -> dict[str, Any]:
    with _session(call.body["session"]) as found:
        raw = call.body["value"]
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw
        return {"taken": found.option_set(call.body["config_id"], value)}


def _named(value: dict[str, Any]) -> dict[str, Any]:
    from moxi.harnesses import display_name

    names = dict.fromkeys(row["harness"] for row in value["sessions"])
    return {**value, "harness_names": {name: display_name(name) for name in names}}


def shells(call: Any) -> dict[str, Any]:
    """`GET /api/shells`: running Codex shell tails for one exact live session."""
    empty = {"entries": [], "complete": True}
    session = None
    try:
        session = client.find(session_id=call.query["session"])
        if (session is None or session.harness != call.query["harness"]
                or session.session_id != call.query["session"]
                or "shells" not in session.capabilities):
            return empty
        answer = session.shells()
        return {"entries": answer["entries"], "complete": answer["complete"]}
    except Exception as exc:  # noqa: BLE001 - a page read never exposes endpoint failure
        log.debug("turns' page could not read shell tails: %s", exc, exc_info=exc)
        return empty
    finally:
        if session is not None:
            session.close()


def hooks(call: Any) -> dict[str, Any]:
    """`GET /api/hooks?harness=&session_id=&since=`: kept results for one session."""
    from . import hookresults

    harness = call.query.get("harness")
    session_id = call.query.get("session_id")
    if not isinstance(harness, str) or not isinstance(session_id, str) or not session_id:
        return {"records": []}
    raw_since = call.query.get("since")
    since = None
    if raw_since is not None:
        try:
            since = float(raw_since)
        except (TypeError, ValueError):
            return {"records": []}
        if not math.isfinite(since):
            return {"records": []}
    return {"records": hookresults.read(harness, session_id, since=since)}


async def events(call: Any) -> Any:
    """`GET /api/events`: the stream over the `sessions` topic."""
    return call.stream(_feed().topics)


class _Feed:
    """The topic, its Snapshot and the task that rebuilds it, on one event loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop, reader: Reader):
        self.loop = loop
        self.reader = reader
        self.topics = lb.Topics(CHAT_TOPIC, INTERACTIONS_TOPIC, TOPIC)
        self.snapshots = (
            lb.Snapshot(self._gather_chats, self.topics, CHAT_TOPIC),
            lb.Snapshot(self._gather_interactions, self.topics, INTERACTIONS_TOPIC),
            lb.Snapshot(self._gather, self.topics, TOPIC),
        )
        self.kick = asyncio.Event()
        self.kick.set()
        self.task = loop.create_task(self._run(), name="turns sessions feed")
        reader.listen(self._on_changed)

    async def _gather(self) -> dict[str, Any]:
        # The reader's lock is held only while rows are copied, so this runs on the loop.
        return _named(self.reader.value())

    async def _gather_chats(self) -> list[dict[str, Any]]:
        return [_chat_row(row) for row in self.reader.chats()]

    async def _gather_interactions(self) -> list[dict[str, Any]]:
        return [_open_interaction_row(row) for row in self.reader.interactions()]

    def _on_changed(self) -> None:
        # From a reader thread.
        try:
            self.loop.call_soon_threadsafe(self.kick.set)
        except RuntimeError:
            # This feed's loop has closed; its streams are gone with it.
            self.reader.unlisten(self._on_changed)

    async def _run(self) -> None:
        while True:
            await self.kick.wait()
            self.kick.clear()
            if not self.reader.listed:
                continue
            try:
                for snapshot in self.snapshots:
                    await snapshot.on_changed()
            except Exception as exc:  # noqa: BLE001 - the next change rebuilds again
                log.warning("turns' page could not rebuild its topic: %s", exc, exc_info=exc)


_feed_now: _Feed | None = None


def _feed() -> _Feed:
    # A page server runs one loop for its life; a loop of its own per in-process test
    # gets a fresh feed, since a task and its Snapshot belong to one loop.
    global _feed_now
    loop = asyncio.get_running_loop()
    if _feed_now is None or _feed_now.loop is not loop:
        if _feed_now is not None:
            _feed_now.reader.unlisten(_feed_now._on_changed)
        _feed_now = _Feed(loop, _reader())
    return _feed_now


__all__ = [
    # keep-sorted start
    "FIRST_S",
    "answer",
    "answer_phone",
    "answer_status",
    "asks",
    "cancel",
    "chat",
    "events",
    "hooks",
    "interactions",
    "interrupt",
    "next_turn",
    "option_set",
    "options",
    "release",
    "send",
    "sessions",
    "shells",
    # keep-sorted end
]
