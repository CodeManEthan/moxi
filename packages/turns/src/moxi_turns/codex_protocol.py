"""Pure helpers for the Codex app-server JSON-RPC protocol.

The app-server's Unix socket carries WebSockets, not JSON lines. A connection must
initialize before any other request and must start or resume a thread to receive that
thread's notifications. Delivery is steer-first because a turn can begin between an
idle reading and an input request.
"""

from __future__ import annotations

import re

JSONRPC = "2.0"
INVALID_REQUEST = -32600
#: JSON-RPC's code for a method the server does not have (an older Codex).
METHOD_NOT_FOUND = -32601
NO_ACTIVE_TURN_MESSAGE = "no active turn to steer"
_MISMATCH_RE = re.compile(r"expected active turn id `([^`]*)` but found `([^`]*)`")
ZERO_TURN_ID = "00000000-0000-0000-0000-000000000000"

STATUS_COMPLETED = "completed"
STATUS_IN_PROGRESS = "inProgress"
TERMINAL_STATUSES = ("completed", "interrupted", "failed")
#: `thread/start`'s `sessionStartSource` for a thread that a clear opens.
SOURCE_CLEAR = "clear"


class AppServerOffline(Exception):
    """The app-server socket is gone, closed, or did not answer in time."""


class NoReply(AppServerOffline):
    """A request went out and no answer came: the connection closed after the send, or
    the wait ran out. Codex may have acted on it, so a delivery it carried is not a
    refusal. Plain `AppServerOffline` means the request was never sent."""


class CodexError(Exception):
    """A JSON-RPC error returned by the app-server."""

    def __init__(self, code: int, message: str, data=None):
        super().__init__(f"{message} (code {code})")
        self.code = code
        self.message = message
        self.data = data


class NoActiveTurn(CodexError):
    """The thread is idle, so delivery may fall back to ``turn/start``."""


class ActiveTurnMismatch(CodexError):
    """A steer named a stale turn; the refusal names the live one."""

    def __init__(self, code: int, message: str, expected: str, found: str, data=None):
        super().__init__(code, message, data)
        self.expected = expected
        self.found = found


def classify_error(error: dict) -> CodexError:
    code = error.get("code", 0)
    message = str(error.get("message", ""))
    data = error.get("data")
    if code == INVALID_REQUEST:
        match = _MISMATCH_RE.search(message)
        if match:
            return ActiveTurnMismatch(code, message, match.group(1), match.group(2), data)
        if NO_ACTIVE_TURN_MESSAGE in message:
            return NoActiveTurn(code, message, data)
    return CodexError(code, message, data)


def request(rid, method: str, params=None) -> dict:
    frame = {"jsonrpc": JSONRPC, "id": rid, "method": method}
    if params is not None:
        frame["params"] = params
    return frame


def notification(method: str, params=None) -> dict:
    frame = {"jsonrpc": JSONRPC, "method": method}
    if params is not None:
        frame["params"] = params
    return frame


def text_input(text: str) -> list[dict[str, str]]:
    return [{"type": "text", "text": text}]


def initialize_params(client_name: str, version: str) -> dict:
    return {"clientInfo": {"name": client_name, "version": version},
            "capabilities": {"experimentalApi": True}}


def resume_params(thread_id: str, instructions: str | None = None,
                  options=None) -> dict:
    params = dict(options or {})
    params.update({"threadId": str(thread_id), "excludeTurns": True,
                   "approvalPolicy": "never"})
    if instructions:
        params["developerInstructions"] = instructions
    return params


def fork_params(thread_id: str, cwd: str, instructions: str | None = None,
                options=None) -> dict:
    """`thread/fork` of `thread_id` into a new thread in `cwd`, with the options a load
    sends. Its answer is shaped as `thread/resume`'s, its thread the new one."""
    params = resume_params(thread_id, instructions, options)
    params["cwd"] = cwd
    return params


def start_thread_params(cwd: str, instructions: str | None = None,
                        options=None, *, source: str | None = None) -> dict:
    """`thread/start` in `cwd`. `source` is what Codex names the thread's `SessionStart`
    by (`SOURCE_CLEAR`); Codex says `startup` without one."""
    params = dict(options or {})
    params.update({"cwd": cwd, "approvalPolicy": "never"})
    if source is not None:
        params["sessionStartSource"] = source
    if instructions:
        params["developerInstructions"] = instructions
    return params


def unsubscribe_params(thread_id: str) -> dict:
    """`thread/unsubscribe`: this connection gets no more of the thread's notices."""
    return {"threadId": str(thread_id)}


def steer_params(thread_id: str, expected_turn_id: str | None, text: str) -> dict:
    return {"threadId": str(thread_id),
            "expectedTurnId": str(expected_turn_id or ZERO_TURN_ID),
            "input": text_input(text)}


def start_params(thread_id: str, text: str, sound: str | None = None) -> dict:
    """`turn/start` with `text`, and the sound file at the path `sound` after it as a
    `localAudio` item: Codex reads the file itself."""
    items: list[dict[str, str]] = text_input(text)
    if sound is not None:
        items.append({"type": "localAudio", "path": str(sound)})
    return {"threadId": str(thread_id), "input": items}


#: What a model's `inputModalities` in `model/list` holds when it takes sound.
AUDIO_MODALITY = "audio"
#: The notices that name a thread's model anew: `model/rerouted` (`toModel`) and
#: `thread/settings/updated` (`model`, at the top or under `settings`).
MODEL_NOTICES = ("model/rerouted", "thread/settings/updated")


def models_params(cursor: str | None = None) -> dict:
    """`model/list`, from its first page or from `cursor`."""
    return {} if cursor is None else {"cursor": cursor}


def model_page(result) -> tuple[dict[str, bool], str | None]:
    """One `model/list` page: whether each model takes sound, by its `id` and by its
    `model`, and the next page's cursor. A model whose `inputModalities` is missing or
    lacks `audio` takes none. An answer of any other shape raises `ValueError`."""
    data = result.get("data") if isinstance(result, dict) else None
    if not isinstance(data, list):
        raise ValueError("the model list has no data list")
    hears: dict[str, bool] = {}
    for entry in data:
        if not isinstance(entry, dict):
            continue
        modalities = entry.get("inputModalities")
        takes = isinstance(modalities, list) and AUDIO_MODALITY in modalities
        for key in ("id", "model"):
            name = entry.get(key)
            if isinstance(name, str) and name:
                hears[name] = hears.get(name, False) or takes
    cursor = result.get("nextCursor")
    return hears, cursor if isinstance(cursor, str) and cursor else None


def load_model(answer) -> str | None:
    """The model a `thread/start`, `thread/resume` or `thread/fork` answer names."""
    model = answer.get("model") if isinstance(answer, dict) else None
    return model if isinstance(model, str) and model else None


def notice_model(method: str, params) -> str | None:
    """The model a `MODEL_NOTICES` notice names, or None. `thread/settings/updated` is
    read with its model at the top or under `settings`."""
    if not isinstance(params, dict):
        return None
    if method == "model/rerouted":
        model = params.get("toModel")
    elif method == "thread/settings/updated":
        settings = params.get("settings")
        model = params.get("model")
        if model is None and isinstance(settings, dict):
            model = settings.get("model")
    else:
        return None
    return model if isinstance(model, str) and model else None


def inject_params(thread_id: str, text: str) -> dict:
    """`thread/inject_items` with one developer message: it is written into the thread's
    model-visible history, which writes the rollout, and starts no turn. Codex refuses an
    empty list, so `text` is never empty."""
    if not text:
        raise ValueError("an injected item needs text")
    return {"threadId": str(thread_id),
            "items": [{"type": "message", "role": "developer",
                       "content": [{"type": "input_text", "text": text}]}]}


def method_missing(exc: BaseException) -> bool:
    """Whether `exc` is the app-server's answer that it has no such method."""
    return isinstance(exc, CodexError) and exc.code == METHOD_NOT_FOUND


def compact_params(thread_id: str) -> dict:
    return {"threadId": str(thread_id)}


def terminals_params(thread_id: str, cursor: str | None = None) -> dict:
    params = {"threadId": str(thread_id)}
    if cursor is not None:
        params["cursor"] = cursor
    return params


def terminate_params(thread_id: str, process_id: str) -> dict:
    return {"threadId": str(thread_id), "processId": process_id}


def terminal_entries(result) -> list[tuple[str, str | None]]:
    """One `thread/backgroundTerminals/list` page as `(process id, item id)` pairs. The
    item id is optional for callers that only need the process. An answer of any other
    shape raises `ValueError`: a page turns cannot read is not an empty one."""
    data = result.get("data") if isinstance(result, dict) else None
    if not isinstance(data, list):
        raise ValueError("the background terminal list has no data list")
    entries = []
    for entry in data:
        process_id = entry.get("processId") if isinstance(entry, dict) else None
        if not isinstance(process_id, (str, int)) or isinstance(process_id, bool):
            raise ValueError("a background terminal has no process id")
        item_id = entry.get("itemId")
        if item_id is not None and not isinstance(item_id, str):
            item_id = None
        entries.append((str(process_id), item_id))
    return entries


def terminal_page(result) -> tuple[list[str], str | None]:
    """One terminal list page's process ids and next cursor."""
    ids = [process_id for process_id, _item_id in terminal_entries(result)]
    cursor = result.get("nextCursor")
    if cursor is not None and (not isinstance(cursor, str) or not cursor):
        raise ValueError("the background terminal list has an unreadable next cursor")
    return ids, cursor


def terminal_ids(result) -> list[str]:
    """The process ids on one `thread/backgroundTerminals/list` page, in order."""
    return terminal_page(result)[0]


#: A collab agent's status (`CollabAgentStatus`) as turns' state, and whether it is a
#: final notice.
COLLAB_STATES = {
    "pendingInit": ("pending", False), "running": ("running", False),
    "completed": ("done", True), "errored": ("failed", True),
    "interrupted": ("stopped", True), "shutdown": ("stopped", True),
    "notFound": ("unknown", False),
}
COLLAB_ITEM = "collabAgentToolCall"
#: A spawn as Codex's ``multi_agent_v2`` reports it: an item turns cannot read a
#: subagent's state from.
SUBAGENT_ACTIVITY_ITEM = "subAgentActivity"
#: An agent message: the model's text, the last of a turn being its answer.
AGENT_MESSAGE_ITEM = "agentMessage"


def read_params(thread_id: str) -> dict:
    """`thread/read` with the thread's turns and their items."""
    return {"threadId": thread_id, "includeTurns": True}


def collab_state(status) -> tuple[str, bool | None]:
    """A collab agent status as `(state, final)`; one turns does not know reads
    `unknown`, with no notice to call final."""
    return COLLAB_STATES.get(status, ("unknown", None)) if isinstance(status, str) \
        else ("unknown", None)


def collab_notices(item) -> list[tuple[str, str | None, str | None]]:
    """A `collabAgentToolCall` item's notices, in order: `(agent thread id, status or
    None, sender thread id)` for each receiver and each agent its `agentsStates` names.
    Any other item gives none."""
    if not isinstance(item, dict) or item.get("type") != COLLAB_ITEM:
        return []
    sender = item.get("senderThreadId") if isinstance(item.get("senderThreadId"), str) \
        else None
    states = item.get("agentsStates") if isinstance(item.get("agentsStates"), dict) else {}
    ids = [r for r in item.get("receiverThreadIds") or () if isinstance(r, str) and r]
    ids += [k for k in states if isinstance(k, str) and k and k not in ids]
    out = []
    for agent_id in ids:
        state = states.get(agent_id)
        status = state.get("status") if isinstance(state, dict) else None
        out.append((agent_id, status if isinstance(status, str) else None, sender))
    return out


def thread_items(result) -> list:
    """The items of a `thread/read` answer, turn by turn in its order. Raises
    `ValueError` on any other shape: a history turns cannot read is not an empty one."""
    thread = result.get("thread") if isinstance(result, dict) else None
    turns = thread.get("turns") if isinstance(thread, dict) else None
    if not isinstance(turns, list):
        raise ValueError("the thread read has no turns list")
    items = []
    for turn in turns:
        turn_items = turn.get("items") if isinstance(turn, dict) else None
        if not isinstance(turn_items, list):
            raise ValueError("a turn of the thread read has no items list")
        items.extend(turn_items)
    return items


def thread_is_active(thread: dict | None) -> bool:
    return bool(thread and (thread.get("status") or {}).get("type") == "active")


def no_turns(turns_result) -> bool:
    """Whether a `thread/turns/list` answer shows a thread that has had no turn: its
    list is empty. An answer of any other shape is not read as empty."""
    data = turns_result.get("data") if isinstance(turns_result, dict) else None
    return isinstance(data, list) and not data


def active_turn_id(turns_result: dict | None) -> str | None:
    for turn in (turns_result or {}).get("data") or []:
        if turn.get("status") == STATUS_IN_PROGRESS:
            return turn.get("id")
    return None


__all__ = [
    "JSONRPC", "INVALID_REQUEST", "METHOD_NOT_FOUND", "NO_ACTIVE_TURN_MESSAGE",
    "AUDIO_MODALITY", "MODEL_NOTICES", "models_params", "model_page", "load_model",
    "notice_model",
    "ZERO_TURN_ID", "SOURCE_CLEAR",
    "STATUS_COMPLETED", "STATUS_IN_PROGRESS", "TERMINAL_STATUSES", "AppServerOffline",
    "NoReply", "CodexError", "NoActiveTurn", "ActiveTurnMismatch", "classify_error",
    "request", "notification",
    "text_input", "initialize_params", "resume_params", "fork_params", "start_thread_params",
    "unsubscribe_params",
    "steer_params", "start_params", "inject_params", "method_missing", "compact_params",
    "terminals_params", "terminate_params", "terminal_entries", "terminal_page",
    "terminal_ids",
    "COLLAB_STATES", "COLLAB_ITEM", "AGENT_MESSAGE_ITEM",
    "SUBAGENT_ACTIVITY_ITEM",
    "read_params", "collab_state", "collab_notices", "thread_items", "thread_is_active",
    "no_turns", "active_turn_id",
]
