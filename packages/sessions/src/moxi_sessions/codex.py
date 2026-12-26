"""Codex's rollout: where a thread's rollout files are, how its lines map into the one
shape, its limits readings, and the marks of an imported thread.

* **Finding them** (`find_rollout`). Codex writes a thread's rollout under
  `<sessions root>/YYYY/MM/DD/` and names it, by its own rule,
  `rollout-<YYYY-MM-DDThh-mm-ss>-<thread id>[_<rollout id>].jsonl`, compressed to
  `.jsonl.zst` after a week idle. A reverted thread can leave a second file with a rollout
  id suffix. `find_rollout` returns every file whose name parses as the thread's rollout;
  what none, one, a compressed one or two of them mean is the caller's.
* **Reading one forward** (`stream_rollout`): every line's entry, through the one decoder
  in `claude` (`stream_entries`), so a rollout line decodes exactly as a transcript line
  does. A backward read is `read_back`'s.
* **How a line maps into the one shape** (`line_records`, `Mapper`, `read_records`): each
  line to the records of `moxi_sessions.shape`, with the little state a later line needs
  carried forward explicitly (`State`).
* **Limits readings** (`limits_from_app_server`): Codex's app-server rate-limit payload
  as the same limits record a rollout's `token_count` gives.
* **Import marks** (`read_imports`, `read_head`, `import_marks`): the three facts that
  can say a thread was imported from another harness, each as found.
* **Spawned threads** (`read_spawns`, `spawn_link`): the child threads a rollout's spawn
  items name, and the parent a spawned thread's line 1 names.

A paginated history's completed `HookPrompt` item is left out because its persisted user
message gives the same Stop-hook record. Otherwise which records count, and what an
import or a missing reading means, are the caller's.
"""

from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from xml.sax.saxutils import unescape

from .claude import (SAFE_ID_RE, _count, _said, decode, parse_line, parse_timestamp,
                     stream_entries)
from .shape import (ADDED, BAD_STRUCTURE, CODEX, NOT_OBJECT, REFUSED, UNKNOWN,
                    UNSURE_NO_ID, UNSURE_NO_LIST, UNSURE_UNPARSED, VIA_INJECTED,
                    VIA_LISTED_READ, VIA_SKILLS_READ, VIA_UNSURE, Hook, LimitWindow, Limits,
                    Malformed, Marker, Message, Other, Record, Request, SkillLoad, ToolCall,
                    ToolResult, tool_summary)
from .writer import opening


#: Codex's rollout name rule. `thread` is the thread id, `rollout` the suffix a revert
#: adds, `zst` present when the file is compressed.
NAME_RE = re.compile(
    r"^rollout-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-"
    r"(?P<thread>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"(?:_(?P<rollout>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{12}))?\.jsonl(?P<zst>\.zst)?$")


def find_rollout(sessions_root: str | Path, thread_id: str) -> list[Path]:
    """Every rollout file for `thread_id` under `sessions_root`, sorted by path.

    A file is a candidate when it sits three directories down (`YYYY/MM/DD`) and its name
    parses by `NAME_RE` with this thread id; `.jsonl` and `.jsonl.zst` alike. The id is
    matched as Codex writes it, in lower case. An empty list means the root was read and holds none.

    Raises ValueError for an id the search refuses (`claude.SAFE_ID_RE`: empty, a path
    separator, a glob character or a leading dot), and OSError when the root is not a
    directory that can be read, so an empty list is never said of a root nobody looked in.
    """
    if not isinstance(thread_id, str) or not SAFE_ID_RE.match(thread_id):
        raise ValueError(f"{thread_id!r} is not a thread id the search looks up")
    root = Path(sessions_root)
    with os.scandir(root):
        pass                              # raises OSError for an absent or unreadable root
    wanted = thread_id.lower()
    found = []
    for path in root.glob(f"*/*/*/rollout-*{thread_id}*"):
        match = NAME_RE.match(path.name)
        if match and match.group("thread").lower() == wanted and path.is_file():
            found.append(path)
    return sorted(found)


def stream_rollout(path: str | Path, *, start_line: int = 0) -> Iterator[dict]:
    """Every entry of one rollout, in file order, from `start_line` on.

    Lines decode by `claude.stream_entries`: a line that will not decode, a last line
    Codex is still writing among them, is yielded as a MALFORMED entry, never dropped. The
    file is read as UTF-8 with undecodable bytes replaced, and opened when iteration
    starts; an OSError opening or reading it is raised from the iteration. A compressed
    rollout, which this does not read, raises ValueError at the call.
    """
    if str(path).endswith(".zst"):
        raise ValueError(f"{path} is a compressed rollout; it is not read")
    return _entries(Path(path), start_line)


def _entries(path: Path, start_line: int) -> Iterator[dict]:
    with path.open(encoding="utf-8", errors="replace") as fh:
        yield from stream_entries(fh, start_line=start_line)


# --- what Codex writes -----------------------------------------------------------------

#: The Codex versions the mapping was checked against. Each list below was checked
#: against Codex 0.153.0's rollout policy and its rollouts, and again against 0.172.0's:
#: its source, compared with 0.153.0's, and four rollouts it wrote (two threads a user
#: started, two spawned ones; all `paginated`).
CHECKED_VERSIONS = ("0.153.0", "0.172.0")

#: The Codex versions that write no `token_usage_record`. In a rollout whose line 1 names
#: one of them (a patch release included), each `token_count` event's
#: `info.last_token_usage` is a request (legacy mode). Any other version, a version this
#: list does not know included, reads in record mode.
LEGACY_VERSIONS = ("0.145", "0.146")

#: Every top-level line kind Codex persists in a rollout, as far as one has been seen or
#: read in its source. `inter_agent_communication_metadata`, written by a spawning thread
#: and its child when a message passes between them, carries only whether the message
#: starts a turn (`trigger_turn`), so it gives no record of its own. `retained_context`
#: (0.172.0, from its source alone) holds facts Codex keeps beside the history and the
#: model never sees. Codex can also write `inter_agent_communication`,
#: `security_risk_score` and `realtime_item`, none of them seen, and from 0.172.0
#: `dynamic_tools_updated`, which replaces the tools later requests send; each reads as not
#: recognised.
TOP_KINDS = ("session_meta", "turn_context", "world_state", "token_usage_record",
             "compacted", "event_msg", "response_item",
             "inter_agent_communication_metadata", "retained_context")

#: `event_msg` payload types Codex persists in a rollout (its rollout policy's
#: `should_persist_event_msg`; in 0.172.0 the function is persisted_event_msg, and the
#: set is the same), by their serialized names.
EVENT_KINDS = ("item_completed", "token_count", "thread_goal_updated", "thread_rolled_back",
               "turn_aborted", "task_started", "task_complete", "thread_settings_applied",
               "user_message", "agent_message", "agent_reasoning",
               "agent_reasoning_raw_content", "entered_review_mode", "exited_review_mode",
               "patch_apply_end", "context_compacted", "mcp_tool_call_end", "web_search_end",
               "image_generation_end", "sub_agent_activity")

#: `response_item` payload types Codex persists (`should_persist_response_item`). The last
#: two are 0.172.0's: `additional_tools`, the tool namespaces Codex adds to the thread's
#: requests, written near a new thread's start and seen in its rollouts; and
#: `configuration_update`, a reasoning effort changed mid-thread, from its source alone. A
#: `response_item` line of 0.172.0 can carry a top-level `metadata` object, which the
#: record keeps in `extra`.
RESPONSE_KINDS = ("message", "agent_message", "reasoning", "local_shell_call",
                  "function_call", "tool_search_call", "function_call_output",
                  "tool_search_output", "custom_tool_call", "custom_tool_call_output",
                  "web_search_call", "image_generation_call", "compaction",
                  "context_compaction", "additional_tools", "configuration_update")

#: The `session_meta` payload keys Codex writes on line 1 of a thread whose rollout is its
#: whole history. The first fifteen are 0.153.0's; the fifteenth, `memory_mode`, is
#: written when the thread has one (`disabled` with memories off) and says nothing of
#: history kept elsewhere. 0.172.0 adds `account_scoped` and
#: `runtime_workspace_roots`, seen in its rollouts, and `creator_user_id` and
#: `creator_account_id`, from its source alone (written when Codex is signed in to a
#: ChatGPT account). A key off this list (`forked_from_id`, `history_base`, a key not seen
#: before) is named in the `session_meta` marker's `unlisted_keys`.
META_KEYS = ("session_id", "id", "timestamp", "cwd", "originator", "cli_version", "source",
             "thread_source", "model_provider", "base_instructions", "history_mode",
             "multi_agent_version", "context_window", "git", "memory_mode",
             "account_scoped", "creator_account_id", "creator_user_id",
             "runtime_workspace_roots")

#: The line-1 keys Codex writes that stay off `META_KEYS` on purpose. Each of the first
#: nine says the rollout is not the thread's whole history, or that another thread began
#: it. Codex 0.153.0 writes the last two too, and listing one would change how its
#: rollouts read. The doctor's notice of what a later Codex writes counts none of them as
#: unknown.
_KNOWN_UNLISTED_KEYS = ("forked_from_id", "forked_from_ordinal_exclusive",
                        "attached_thread", "parent_thread_id", "agent_nickname",
                        "agent_role", "agent_path", "history_base",
                        "subagent_history_start_ordinal", "dynamic_tools",
                        "selected_capability_roots")

#: The `history_mode` values line 1 can hold.
HISTORY_MODES = ("legacy", "paginated")

#: Who submitted a message (`Message.injected`). Codex writes no submitter on a message.
#: What it does write, on a role-user message, is which kinds of content it holds, in
#: `internal_chat_message_metadata_passthrough.content_item_kinds`. These kinds are
#: content Codex added itself: a message whose kinds are all listed here is injected.
#: Any other kind, `user.text` among them, names no submitter, so the message reads as
#: unknown.
INJECTED_KINDS = frozenset({"plugins.recommendations", "agents_md.instructions",
                            "environments.environment_context", "generic.turn_aborted"})
#: The content kind Codex writes on the developer message that carries a hook's added
#: context. The exact kind is the mark: a developer message without it stays a message.
HOOK_CONTENT_KIND = "hooks.additional_context"
#: A Stop hook's block is a user message made only of one or more of these wrappers.
#: Each wrapper gives one hook record; other text beside the wrappers leaves the whole
#: message a message.
HOOK_PROMPT_RE = re.compile(
    r'<hook_prompt hook_run_id="[^"]+">(?P<text>.*?)</hook_prompt>', re.S)
#: The fixed openings Codex puts on a call output when a PreToolUse hook refused it.
HOOK_REFUSAL_OPENINGS = ("Command blocked by PreToolUse hook: ",
                         "Tool call blocked by PreToolUse hook: ")
#: The opening tags of the blocks Codex adds as a user message in older rollouts, which
#: write no content kinds: a role-user message with no kinds that opens with one of these
#: is injected. Where the kinds are written, they decide alone.
WRAPPER_TAGS = ("<recommended_plugins>", "<environment_context>", "<turn_aborted>")
#: The roles of the messages Codex itself sends the model (its instructions), each
#: injected whatever it holds.
HARNESS_ROLES = frozenset({"developer", "system"})

#: `response_item` types that are a tool call, and those that are a call's output.
CALL_ITEMS = frozenset({"function_call", "custom_tool_call", "local_shell_call",
                        "web_search_call", "tool_search_call", "image_generation_call"})
OUTPUT_ITEMS = frozenset({"function_call_output", "custom_tool_call_output",
                          "tool_search_output"})
#: Where a call item holds its input, the first key present.
CALL_INPUT_KEYS = ("arguments", "input", "action")

#: Lines that mark a compaction: a top-level kind, an event, and two response items.
COMPACTION_KINDS = frozenset({"compacted", "event_msg/context_compacted",
                              "response_item/compaction",
                              "response_item/context_compaction"})

def _is_legacy(cli_version: Any) -> bool:
    return isinstance(cli_version, str) and any(
        cli_version == version or cli_version.startswith(version + ".")
        for version in LEGACY_VERSIONS)


# --- the mapping into the shape --------------------------------------------------------
#
# Each rollout line, `{timestamp, type, payload}`, maps to records of
# `moxi_sessions.shape`:
#
# | line                                         | records                                |
# |----------------------------------------------|----------------------------------------|
# | `session_meta` (line 1)                      | marker `session_meta`                  |
# | `token_usage_record`                         | request                                |
# | `event_msg/token_count`                      | limits, when it carries `rate_limits`; |
# |                                              | in legacy mode also a request          |
# | `turn_context`, `thread_settings_applied`    | marker `settings`                      |
# | `task_started`, `task_complete`              | marker `turn_start`, `turn_end`        |
# | `turn_aborted`, `thread_rolled_back`         | marker `turn_aborted`, `rollback`      |
# | `compacted`, `context_compacted`, and the    | marker `compaction`                    |
# | `compaction` response items                  |                                        |
# | a hook-context developer message             | hook `added`                           |
# | a hook-prompt user message                   | hook `refused` for each prompt         |
# | `response_item/message`, `reasoning`         | message (`reasoning` for the second)   |
# | `response_item` call items and their outputs | tool_call, tool_result; a refused      |
# |                                              | output also gives hook `refused`       |
# | a completed `HookPrompt` item                | nothing (its user message has it)      |
# | anything else                                | other, `recognised` from the lists     |
# | a line that is not an object, or a known     | malformed                              |
# | kind without its payload object              |                                        |
#
# A record's `extra` holds the line's payload keys the mapping does not name, with the
# line's own top-level keys other than `timestamp`, `type` and `payload` beside them
# (`ordinal`).

#: How many turns' models a `State` keeps: a request's turn is almost always the newest.
TURNS_KEPT = 8


@dataclass(frozen=True, kw_only=True)
class State:
    """What a later line's records need from the lines before it.

    * `session_id`: the thread, from the source or else line 1's `id`.
    * `cli_version`: line 1's, which picks legacy mode (`legacy`).
    * `provider`: the newest `thread_settings_applied` provider, else line 1's
      `model_provider`.
    * `context_window`: the newest `model_context_window` written (`task_started`, or a
      `token_count`'s `info`).
    * `service_tier`: the newest one a `turn_context` or the thread settings wrote.
    * `turn`: the newest turn a `task_started` or `turn_context` opened; a line that
      names no turn of its own is in it.
    * `models`: `(turn, model)` from the newest `turn_context` lines, at most
      `TURNS_KEPT` turns.
    * `previous_info`: in legacy mode, the previous `token_count`'s `info`, so a repeat
      is not counted twice.
    * `skills`: the newest skill list before this line, with `skills_known` saying a list
      was read even when it was empty.
    * `skill_calls`: `skills.read` calls still waiting for their output.
    * `history_start`: the first ordinal a spawned thread wrote itself. Earlier items are
      carried history and never give loads, though a skill list in them remains state.

    A compacted line is only a compaction marker. The reader never enters its
    `replacement_history`, so messages and calls repeated there cannot give loads again.

    Each is `UNKNOWN` until a line says it. `to_json` and `from_json` carry it between
    reads, so a read that resumes where another stopped maps its lines the same.
    """

    session_id: Any = UNKNOWN
    cli_version: Any = UNKNOWN
    provider: Any = UNKNOWN
    context_window: Any = UNKNOWN
    service_tier: Any = UNKNOWN
    turn: Any = UNKNOWN
    models: tuple[tuple[str, Any], ...] = ()
    previous_info: Any = UNKNOWN
    skills: tuple[tuple[str, str], ...] = ()
    skills_known: bool = False
    skill_calls: tuple[dict[str, Any], ...] = ()
    history_start: int | None = None
    legacy_fork: bool = False
    loads_tracked: bool = False

    @property
    def legacy(self) -> bool:
        """True when line 1 named a version on `LEGACY_VERSIONS`."""
        return _is_legacy(self.cli_version)

    def model_of(self, turn: Any) -> Any:
        """The model the turn's `turn_context` named, else `UNKNOWN`."""
        for kept, model in reversed(self.models):
            if kept == turn:
                return model
        return UNKNOWN

    def with_model(self, turn: str, model: Any) -> State:
        models = tuple(pair for pair in self.models if pair[0] != turn) + ((turn, model),)
        return replace(self, models=models[-TURNS_KEPT:])

    def to_json(self) -> dict[str, Any]:
        """The state as a JSON object; a field that is `UNKNOWN` is left out."""
        out: dict[str, Any] = {}
        for name in ("session_id", "cli_version", "provider", "context_window",
                     "service_tier", "turn", "previous_info"):
            value = getattr(self, name)
            if value is not UNKNOWN:
                out[name] = value
        if self.models:
            out["models"] = [list(pair) for pair in self.models]
        if self.skills_known:
            out["skills"] = [list(pair) for pair in self.skills]
            out["skills_known"] = True
        if self.skill_calls:
            out["skill_calls"] = [dict(call) for call in self.skill_calls]
        if self.history_start is not None:
            out["history_start"] = self.history_start
        if self.legacy_fork:
            out["legacy_fork"] = True
        if self.loads_tracked:
            out["loads_tracked"] = True
        return out

    @classmethod
    def from_json(cls, obj: Any) -> State:
        """A state back from `to_json`'s object. Raises ValueError for anything else."""
        if not isinstance(obj, Mapping):
            raise ValueError("a Codex mapping state is a JSON object")
        values: dict[str, Any] = {}
        for name in ("session_id", "cli_version", "provider", "context_window",
                     "service_tier", "turn", "previous_info"):
            if name in obj:
                values[name] = obj[name]
        models = obj.get("models", [])
        if not isinstance(models, list) or not all(
                isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str)
                for pair in models):
            raise ValueError("a Codex mapping state's models are [turn, model] pairs")
        values["models"] = tuple((turn, model) for turn, model in models)[-TURNS_KEPT:]
        skills = obj.get("skills", [])
        if not isinstance(skills, list) or not all(
                isinstance(pair, list) and len(pair) == 2
                and all(isinstance(value, str) for value in pair)
                for pair in skills):
            raise ValueError("a Codex mapping state's skills are [name, file] pairs")
        calls = obj.get("skill_calls", [])
        if not isinstance(calls, list) or not all(isinstance(call, dict) for call in calls):
            raise ValueError("a Codex mapping state's skill calls are JSON objects")
        history_start = obj.get("history_start")
        if history_start is not None and (not isinstance(history_start, int)
                                          or isinstance(history_start, bool)):
            raise ValueError("a Codex mapping state's history start is a number")
        for name in ("skills_known", "legacy_fork", "loads_tracked"):
            if name in obj and not isinstance(obj[name], bool):
                raise ValueError(f"a Codex mapping state's {name} is true or false")
        values.update(
            skills=tuple((name, file) for name, file in skills),
            skills_known=obj.get("skills_known", False),
            skill_calls=tuple(dict(call) for call in calls),
            history_start=history_start,
            legacy_fork=obj.get("legacy_fork", False),
            loads_tracked=obj.get("loads_tracked", False),
        )
        return cls(**values)


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _own_turn(payload: dict) -> str | None:
    """The turn a payload names: its `turn_id`, else the one a response item carries in
    its passthrough metadata."""
    turn = _str(payload.get("turn_id"))
    if turn is None:
        meta = payload.get("internal_chat_message_metadata_passthrough")
        if isinstance(meta, dict):
            turn = _str(meta.get("turn_id"))
    return turn


def _advance(state: State, kind: str, sub: str | None, payload: dict) -> State:
    """The state after one line."""
    if kind == "session_meta":
        changes: dict[str, Any] = {}
        if state.session_id is UNKNOWN:
            thread = _str(payload.get("id")) or _str(payload.get("session_id"))
            if thread is not None:
                changes["session_id"] = thread
        if "cli_version" in payload:
            changes["cli_version"] = payload["cli_version"]
        if state.provider is UNKNOWN and "model_provider" in payload:
            changes["provider"] = payload["model_provider"]
        return replace(state, **changes) if changes else state
    if kind == "turn_context":
        turn = _str(payload.get("turn_id"))
        if turn is not None:
            state = replace(state, turn=turn)
            if "model" in payload:
                state = state.with_model(turn, payload["model"])
        if "service_tier" in payload:
            state = replace(state, service_tier=payload["service_tier"])
        return state
    if sub == "thread_settings_applied":
        settings = payload.get("thread_settings")
        if isinstance(settings, dict):
            if "model_provider_id" in settings:
                state = replace(state, provider=settings["model_provider_id"])
            if "service_tier" in settings:
                state = replace(state, service_tier=settings["service_tier"])
        return state
    if sub == "task_started":
        turn = _str(payload.get("turn_id"))
        if turn is not None:
            state = replace(state, turn=turn)
        if "model_context_window" in payload:
            state = replace(state, context_window=payload["model_context_window"])
        return state
    if sub == "token_count":
        info = payload.get("info")
        if isinstance(info, dict) and "model_context_window" in info:
            state = replace(state, context_window=info["model_context_window"])
        if state.legacy:
            state = replace(state, previous_info=info)
        return state
    return state


def _tokens(usage: dict) -> dict[str, Any]:
    """A Codex usage object's token classes, as the shape names them. Codex's input
    includes the cached tokens and its output includes reasoning, as the shape's do."""
    return {
        "input_tokens": _count(usage, "input_tokens"),
        "cache_read_input_tokens": _count(usage, "cached_input_tokens"),
        "cache_creation_input_tokens": _count(usage, "cache_write_input_tokens"),
        "output_tokens": _count(usage, "output_tokens"),
        "reasoning_output_tokens": _count(usage, "reasoning_output_tokens"),
    }


def _request(common: dict, state: State, request_id: str, usage: dict,
             turn: Any) -> Request:
    return Request(
        **common, request_id=request_id, model=state.model_of(turn),
        provider=state.provider, context_window=state.context_window,
        service_tier=state.service_tier, sidechain=False, synthetic=False, final=True,
        **_tokens(usage))


def _windows(obj: Mapping[str, Any], *, by: str, minutes: str, used: str,
             resets: str) -> tuple[LimitWindow, ...]:
    """Every sub-object whose `by` key holds a value, in the order written. Keys are not
    read for meaning, so a window under a name not seen before comes through too."""
    return tuple(
        LimitWindow(name=str(key), used_percent=_said(value, used),
                    window_minutes=_said(value, minutes), resets_at=_said(value, resets))
        for key, value in obj.items()
        if isinstance(value, Mapping) and value.get(by) is not None)


def _rollout_limits(common: dict, rate_limits: dict) -> Limits:
    windows = _windows(rate_limits, by="window_minutes", minutes="window_minutes",
                       used="used_percent", resets="resets_at")
    named = {"limit_id", "limit_name", "plan_type", "rate_limit_reached_type"} | {
        window.name for window in windows}
    return Limits(
        **{**common, "extra": {k: v for k, v in rate_limits.items() if k not in named}},
        observed_at=common["time"], source="rollout",
        limit_id=_said(rate_limits, "limit_id"),
        limit_name=_said(rate_limits, "limit_name"),
        plan_type=_said(rate_limits, "plan_type"), windows=windows,
        reached_type=_said(rate_limits, "rate_limit_reached_type"))


def _legacy_request(common: dict, state: State, before: State, payload: dict,
                    line: Any) -> Request | None:
    """A legacy `token_count`'s request: none for a null `info`, a repeat of the previous
    event's `info`, or zero input with zero output."""
    info = payload.get("info")
    if not isinstance(info, dict) or info == before.previous_info:
        return None
    usage = info.get("last_token_usage")
    if not isinstance(usage, dict):
        return None
    tokens = _tokens(usage)
    if all(tokens[name] in (UNKNOWN, 0) for name in ("input_tokens", "output_tokens")):
        return None
    extra = {k: v for k, v in info.items()
             if k not in ("last_token_usage", "model_context_window")}
    return _request({**common, "extra": extra}, state,
                    f"tc:{_thread_label(state)}:{line}", usage, state.turn)


def _thread_label(state: State) -> str:
    return state.session_id if isinstance(state.session_id, str) else "unknown"


def _text_of(content: Any) -> tuple[str, tuple[str, ...]]:
    """A content list's text blocks joined, and the block types it held."""
    if isinstance(content, str):
        return content, ("text",)
    texts: list[str] = []
    kinds: list[str] = []
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            kinds.append(btype if isinstance(btype, str) else "?")
            if isinstance(block.get("text"), str):
                texts.append(block["text"])
    return "\n".join(texts), tuple(kinds)


def _output(payload: dict) -> tuple[str, Any]:
    """A call output's text as written, and whether it says it failed."""
    output = payload.get("output")
    is_error: Any = UNKNOWN
    if isinstance(output, dict):
        if isinstance(output.get("success"), bool):
            is_error = not output["success"]
        output = output.get("content")
    if isinstance(output, str):
        return output, is_error
    return _text_of(output)[0], is_error


def summary_input(tool_input: Any) -> Any:
    """What a call's summary is made from: its input, or, when the input is JSON text
    that holds an object (a `function_call`'s `arguments`), that object."""
    if isinstance(tool_input, str):
        decoded = parse_line(tool_input)
        if decoded is not None:
            return decoded
    return tool_input


# --- skill loads --------------------------------------------------------------------------

_SKILLS_BLOCK = re.compile(r"<skills_instructions>(.*?)</skills_instructions>", re.S)
_SKILL_ROOT = re.compile(r"^- `(?P<alias>r\d+)` = `(?P<dir>[^`]+)`\s*$", re.M)
_SKILL_ENTRY = re.compile(
    r"^- (?P<name>.+?): .*\(file: (?P<file>[^)\n]+)\)\s*$", re.M)
_SKILL_FRAGMENT = re.compile(r"<skill>(.*?)</skill>", re.S)


def _tag(text: str, name: str) -> str | None:
    found = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    if found is None:
        return None
    value = found.group(1).strip()
    return value or None


def _file_path(value: Any, cwd: Any = None) -> str | None:
    """A command path in one spelling: slashes, file URLs opened, relative paths joined
    to `cwd`, and dot segments removed. No filesystem is touched."""
    if not isinstance(value, str) or not value:
        return None
    text = value
    if text.startswith("file:"):
        parsed = urlsplit(text)
        text = unquote(parsed.path)
        if parsed.netloc and parsed.netloc != "localhost":
            text = f"//{parsed.netloc}{text}"
        if re.match(r"^/[A-Za-z]:/", text):
            text = text[1:]
    text = text.replace("\\", "/")
    absolute = text.startswith(("/", "//")) or re.match(r"^[A-Za-z]:/", text)
    if not absolute:
        base = _file_path(cwd)
        if base is not None:
            text = posixpath.join(base, text)
    return posixpath.normpath(text)


def _listed_skills(payload: Mapping[str, Any]) -> tuple[tuple[str, str], ...] | None:
    meta = payload.get("internal_chat_message_metadata_passthrough")
    kinds = meta.get("content_item_kinds") if isinstance(meta, Mapping) else None
    if not isinstance(kinds, list) or "host_skills.instructions" not in kinds:
        return None
    text = _text_of(payload.get("content"))[0]
    block = _SKILLS_BLOCK.search(text)
    if block is None:
        return ()
    body = block.group(1)
    roots = {match.group("alias"): match.group("dir")
             for match in _SKILL_ROOT.finditer(body)}
    out: list[tuple[str, str]] = []
    for match in _SKILL_ENTRY.finditer(body):
        name, file = match.group("name").strip(), match.group("file").strip(" `")
        first, slash, rest = file.partition("/")
        if slash and first in roots:
            file = posixpath.join(roots[first].replace("\\", "/"), rest)
        normal = _file_path(file)
        if name and normal is not None:
            out.append((name, normal))
    return tuple(out)


def _history_skills(sessions_root: Path | None,
                    history: Mapping[str, Any]) -> tuple[tuple[str, str], ...] | None:
    """The newest skill list in a paginated fork's source history, or None when the
    source rollout cannot be read unambiguously."""
    thread_id = history.get("thread_id")
    end = history.get("end_ordinal_exclusive")
    if sessions_root is None or not isinstance(thread_id, str) \
            or not isinstance(end, int) or isinstance(end, bool):
        return None
    try:
        candidates = [path for path in find_rollout(sessions_root, thread_id)
                      if not str(path).endswith(".zst")]
    except OSError:
        return None
    if len(candidates) != 1:
        return None
    found: tuple[tuple[str, str], ...] | None = None
    try:
        for entry in stream_rollout(candidates[0]):
            ordinal = entry.get("ordinal")
            if isinstance(ordinal, int) and not isinstance(ordinal, bool) and ordinal >= end:
                continue
            payload = entry.get("payload")
            if entry.get("type") == "response_item" and isinstance(payload, Mapping) \
                    and payload.get("type") == "message":
                listed = _listed_skills(payload)
                if listed is not None:
                    found = listed
    except OSError:
        return None
    return found


def _skill_common(entry: Mapping[str, Any], payload: Mapping[str, Any], state: State,
                  position: Mapping[str, Any], agent_id: str | None,
                  raw_kind: str) -> dict[str, Any]:
    turn = _own_turn(dict(payload)) or state.turn
    stamp = parse_timestamp(entry.get("timestamp"))
    return {
        "harness": CODEX,
        "session_id": state.session_id,
        "agent_id": agent_id,
        "at": dict(position),
        "time": UNKNOWN if stamp is None else stamp,
        "turn_id": turn,
        "raw_kind": raw_kind,
    }


def _load_id(native: Any, position: Mapping[str, Any], number: int, *,
             legacy_fork: bool) -> tuple[str, str | None]:
    if isinstance(native, str) and native:
        load_id = native
        why = None
    else:
        load_id = f"line:{position.get('line')}"
        why = UNSURE_NO_ID if legacy_fork else None
    if number > 1:
        load_id = f"{load_id}:{number}"
    return load_id, why


def _load(common: Mapping[str, Any], *, name: Any, skill_dir: str | None, via: str,
          load_id: str, ok: bool | None, final: bool = True,
          why: str | None = None) -> SkillLoad:
    return SkillLoad(**common, name=name, dir=skill_dir, via=via, id=load_id,
                     copy=False, ok=ok, final=final, why=why)


def _read_loads(entry: Mapping[str, Any], payload: Mapping[str, Any], state: State,
                position: Mapping[str, Any], agent_id: str | None) -> list[SkillLoad]:
    item = payload.get("item")
    if not isinstance(item, Mapping) or item.get("type") != "CommandExecution":
        return []
    parsed = item.get("parsed_cmd")
    if not isinstance(parsed, list):
        return []
    common = _skill_common(entry, payload, state, position, agent_id,
                           "event_msg/item_completed")
    cwd = item.get("cwd")
    native = item.get("id")
    ok = item.get("status") == "completed"
    out: list[SkillLoad] = []
    number = 0
    for command in parsed:
        if not isinstance(command, Mapping) or command.get("type") != "read":
            continue
        path = _file_path(command.get("path"), cwd)
        if path is None:
            continue
        number += 1
        matched = next(((name, file) for name, file in state.skills if file == path), None)
        if matched is not None:
            name, file = matched
            load_id, why = _load_id(native, position, number,
                                    legacy_fork=state.legacy_fork)
            out.append(_load(
                common, name=name, skill_dir=posixpath.dirname(file),
                via=VIA_UNSURE if why else VIA_LISTED_READ, load_id=load_id,
                ok=None if why else ok, why=why))
        elif not state.skills_known and posixpath.basename(path).lower() == "skill.md":
            load_id, no_id = _load_id(native, position, number,
                                      legacy_fork=state.legacy_fork)
            out.append(_load(
                common, name=None, skill_dir=posixpath.dirname(path), via=VIA_UNSURE,
                load_id=load_id, ok=None, why=no_id or UNSURE_NO_LIST))

    text = "\n".join(value for value in (item.get("command"),
                                             *(command.get("cmd")
                                               for command in parsed
                                               if isinstance(command, Mapping)))
                         if isinstance(value, str))
    for name, file in state.skills:
        if file not in text and file.replace("/", "\\") not in text:
            continue
        if any(record.name == name and record.dir == posixpath.dirname(file)
               for record in out):
            continue
        number += 1
        load_id, no_id = _load_id(native, position, number,
                                  legacy_fork=state.legacy_fork)
        out.append(_load(
            common, name=name, skill_dir=posixpath.dirname(file), via=VIA_UNSURE,
            load_id=load_id, ok=None, why=no_id or UNSURE_UNPARSED))
    return out


def _injected_loads(entry: Mapping[str, Any], payload: Mapping[str, Any], state: State,
                    position: Mapping[str, Any], agent_id: str | None) -> list[SkillLoad]:
    meta = payload.get("internal_chat_message_metadata_passthrough")
    kinds = meta.get("content_item_kinds") if isinstance(meta, Mapping) else None
    if not isinstance(kinds, list) or "skills.selected_skill_instructions" not in kinds:
        return []
    text = _text_of(payload.get("content"))[0]
    out = []
    for number, fragment in enumerate(_SKILL_FRAGMENT.findall(text), start=1):
        name, path = _tag(fragment, "name"), _file_path(_tag(fragment, "path"))
        load_id, why = _load_id(payload.get("id"), position, number,
                                legacy_fork=state.legacy_fork)
        common = _skill_common(entry, payload, state, position, agent_id,
                               "response_item/message")
        out.append(_load(
            common, name=name, skill_dir=posixpath.dirname(path) if path else None,
            via=VIA_UNSURE if why else VIA_INJECTED, load_id=load_id,
            ok=None if why else True, why=why))
    return out


def _is_skills_read(payload: Mapping[str, Any]) -> bool:
    name = payload.get("name")
    return name == "skills.read" or (name == "read" and payload.get("namespace") == "skills")


def _skills_read_call(entry: Mapping[str, Any], payload: Mapping[str, Any], state: State,
                      position: Mapping[str, Any], agent_id: str | None,
                      raw_kind: str) -> State:
    if not _is_skills_read(payload):
        return state
    tool_input = summary_input(payload.get("arguments", payload.get("input")))
    if not isinstance(tool_input, Mapping):
        return state
    package = tool_input.get("package")
    if not isinstance(package, str) or not package:
        return state
    call_id, why = _load_id(payload.get("call_id"), position, 1,
                            legacy_fork=state.legacy_fork)
    common = _skill_common(entry, payload, state, position, agent_id, raw_kind)
    pending = {"call_id": payload.get("call_id"), "id": call_id, "name": package,
               "why": why, "at": dict(common["at"]), "time": common["time"]
               if common["time"] is not UNKNOWN else None,
               "turn": common["turn_id"] if common["turn_id"] is not UNKNOWN else None,
               "raw_kind": raw_kind, "handed": False}
    return replace(state, skill_calls=(*state.skill_calls, pending))


def _pending_load(call: Mapping[str, Any], state: State, agent_id: str | None, *,
                  ok: bool | None, final: bool) -> SkillLoad:
    common = {
        "harness": CODEX, "session_id": state.session_id, "agent_id": agent_id,
        "at": call["at"], "time": UNKNOWN if call.get("time") is None else call["time"],
        "turn_id": UNKNOWN if call.get("turn") is None else call["turn"],
        "raw_kind": call["raw_kind"],
    }
    why = call.get("why")
    return _load(common, name=call["name"], skill_dir=None,
                 via=VIA_UNSURE if why else VIA_SKILLS_READ, load_id=call["id"],
                 ok=None if why else ok, final=final, why=why)


def _skills_read_output(payload: Mapping[str, Any], state: State,
                        agent_id: str | None) -> tuple[list[SkillLoad], State]:
    call_id = payload.get("call_id")
    at = next((index for index, call in enumerate(state.skill_calls)
               if call.get("call_id") == call_id), None)
    if at is None:
        return [], state
    call = state.skill_calls[at]
    output = payload.get("output")
    failed = False
    if isinstance(output, Mapping):
        if isinstance(output.get("success"), bool):
            failed = not output["success"]
        elif output.get("isError") is True or output.get("is_error") is True:
            failed = True
    calls = (*state.skill_calls[:at], *state.skill_calls[at + 1:])
    return [_pending_load(call, state, agent_id, ok=not failed, final=True)], replace(
        state, skill_calls=calls)


def _skill_line(entry: Mapping[str, Any], *, position: Mapping[str, Any], state: State,
                agent_id: str | None,
                sessions_root: Path | None) -> tuple[list[SkillLoad], State]:
    """One top-level rollout line's skill state and loads.

    This function reads only the line's own payload. In particular, a compacted line's
    `replacement_history` is not walked or handed back through this function.
    """
    kind = entry.get("type")
    payload = entry.get("payload")
    if not isinstance(payload, Mapping):
        return [], state
    sub = payload.get("type") if kind in ("event_msg", "response_item") else None
    if kind == "session_meta":
        start = payload.get("subagent_history_start_ordinal")
        history_start = start if isinstance(start, int) and not isinstance(start, bool) else None
        legacy_fork = (_str(payload.get("forked_from_id")) is not None
                       and payload.get("history_mode") != "paginated")
        state = replace(state, history_start=history_start, legacy_fork=legacy_fork)
        history = payload.get("history_base")
        if not state.skills_known and isinstance(history, Mapping):
            listed = _history_skills(sessions_root, history)
            if listed is not None:
                state = replace(state, skills=listed, skills_known=True)

    if kind == "response_item" and sub == "message":
        listed = _listed_skills(payload)
        if listed is not None:
            state = replace(state, skills=listed, skills_known=True)

    ordinal = entry.get("ordinal")
    carried = (state.history_start is not None and isinstance(ordinal, int)
               and not isinstance(ordinal, bool) and ordinal < state.history_start)
    if carried:
        return [], state
    if kind == "response_item" and sub == "message":
        return _injected_loads(entry, payload, state, position, agent_id), state
    if kind == "event_msg" and sub == "item_completed":
        return _read_loads(entry, payload, state, position, agent_id), state
    raw_kind = f"response_item/{sub}" if kind == "response_item" else str(kind)
    if kind == "response_item" and sub in CALL_ITEMS:
        return [], _skills_read_call(entry, payload, state, position, agent_id, raw_kind)
    if kind == "response_item" and sub in OUTPUT_ITEMS:
        return _skills_read_output(payload, state, agent_id)
    return [], state


def _call(common: dict, sub: str, payload: dict) -> tuple[ToolCall, str | None]:
    name = payload.get("name")
    if not isinstance(name, str):
        name = sub.removesuffix("_call")
    key = next((k for k in CALL_INPUT_KEYS if k in payload), None)
    tool_input = payload.get(key) if key is not None else None
    summary = tool_summary(name, summary_input(tool_input))
    return ToolCall(**common, call_id=_said(payload, "call_id"), name=name,
                    input=tool_input, summary=summary), key


def _marker(common: dict, name: str, **fields: Any) -> Marker:
    return Marker(**common, marker=name, fields=fields)


#: The payload keys each line kind's mapping names, so they stay out of `extra`.
_NAMED: dict[str, frozenset[str]] = {
    "session_meta": frozenset({"history_mode", "originator", "cli_version", "source",
                               "model_provider", "context_window", "forked_from_id"}),
    "token_usage_record": frozenset({"response_id", "usage", "turn_id"}),
    "turn_context": frozenset({"turn_id", "model", "service_tier"}),
    "event_msg/thread_settings_applied": frozenset({"type", "thread_settings"}),
    "event_msg/task_started": frozenset({"type", "turn_id", "model_context_window"}),
    "event_msg/task_complete": frozenset({"type", "turn_id", "duration_ms"}),
    "event_msg/token_count": frozenset({"type", "info", "rate_limits"}),
    "response_item/message": frozenset({"type", "role", "content"}),
    "response_item/reasoning": frozenset({"type", "summary", "content"}),
}
_LINE_KEYS = frozenset({"timestamp", "type", "payload"})


def _map_line(raw: bytes | str, *, position: dict, state: State, agent_id: str | None = None,
              keep_raw: bool = False, unterminated: bool = False,
              ) -> tuple[list[Record], State, dict[str, Any] | None]:
    """One line's records, next state, and decoded object (None for blank or malformed)."""
    entry, why = decode(raw)
    # A line of a kind on the list must carry its payload object and its time as text;
    # one that does not is a line Codex did not write as it writes that kind.
    if why is not None or (entry is not None and entry.get("type") in TOP_KINDS
                           and (not isinstance(entry.get("payload"), dict)
                                or not isinstance(entry.get("timestamp"), str))):
        data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
        kind = entry.get("type") if entry is not None else None
        return [Malformed(harness=CODEX, session_id=state.session_id, agent_id=agent_id,
                          at=position, turn_id=state.turn,
                          time=_time(entry) if entry is not None else UNKNOWN,
                          raw_kind=kind if isinstance(kind, str) else "",
                          raw=data.strip(b"\r\n"), unterminated=unterminated,
                          why=why or BAD_STRUCTURE)], state, None
    if entry is None:
        return [], state, None

    kind = entry.get("type")
    kind = kind if isinstance(kind, str) else ""
    payload = entry.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    sub = None
    if kind in ("event_msg", "response_item"):
        sub = payload.get("type")
        if not isinstance(sub, str):
            data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
            return [Malformed(harness=CODEX, session_id=state.session_id,
                              agent_id=agent_id, at=position, turn_id=state.turn,
                              time=_time(entry), raw_kind=kind, raw=data.strip(b"\r\n"),
                              unterminated=unterminated, why=BAD_STRUCTURE)], state, None
    raw_kind = f"{kind}/{sub}" if sub is not None else kind

    before = state
    state = _advance(state, kind, sub, payload)
    named = _NAMED.get(raw_kind, frozenset({"type", "turn_id"}))
    turn = _own_turn(payload) or state.turn
    common = {
        "harness": CODEX, "session_id": state.session_id, "agent_id": agent_id, "at": position,
        "time": _time(entry), "turn_id": turn, "raw_kind": raw_kind,
        "extra": {**{k: v for k, v in entry.items() if k not in _LINE_KEYS},
                  **{k: v for k, v in payload.items() if k not in named}},
        "raw": entry if keep_raw else None,
    }

    if kind == "session_meta":
        fields = {name: _said(payload, name) for name in _NAMED["session_meta"]}
        fields["unlisted_keys"] = tuple(k for k in payload if k not in META_KEYS)
        return [_marker({**common, "turn_id": UNKNOWN}, "session_meta", **fields)], state, entry
    if kind == "token_usage_record":
        usage = payload.get("usage")
        if not isinstance(usage, dict):
            data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
            return [Malformed(**{**common, "raw": data.strip(b"\r\n")},
                              unterminated=unterminated, why=BAD_STRUCTURE)], state, None
        request_id = (_str(payload.get("response_id"))
                      or f"tc:{_thread_label(state)}:{position.get('line')}")
        return [_request(common, state, request_id, usage, turn)], state, entry
    if kind == "turn_context":
        return [_marker(common, "settings", model=_said(payload, "model"),
                        provider=UNKNOWN,
                        service_tier=_said(payload, "service_tier"))], state, entry
    if raw_kind in COMPACTION_KINDS:
        return [_marker(common, "compaction", trigger=UNKNOWN, pre_tokens=UNKNOWN)], state, entry
    if kind == "event_msg":
        return _event(common, sub, payload, state, before, position), state, entry
    if kind == "response_item":
        return _item(common, sub, payload), state, entry
    return [Other(**common, recognised=kind in TOP_KINDS)], state, entry


def line_records(raw: bytes | str, *, position: dict, state: State, agent_id: str | None = None,
                 keep_raw: bool = False, unterminated: bool = False,
                 ) -> tuple[list[Record], State]:
    """One line's records, and the state after it.

    The state handed in is the state before the line (`State()` for line 1 of a read from
    the start); nothing else is carried between lines. `position` is the record's position
    (`{"line": n, "offset": b}`) and `agent_id` the source's. `unterminated` marks the
    file's last line written without its newline; only a malformed record carries it. A
    blank line gives no records.

    Every request is `final`: Codex writes a request in one line.
    """
    records, state, _entry = _map_line(
        raw, position=position, state=state, agent_id=agent_id,
        keep_raw=keep_raw, unterminated=unterminated)
    return records, state


def _time(entry: dict) -> Any:
    stamp = parse_timestamp(entry.get("timestamp"))
    return UNKNOWN if stamp is None else stamp


def _event(common: dict, sub: str, payload: dict, state: State, before: State,
           position: dict) -> list[Record]:
    if sub == "token_count":
        out: list[Record] = []
        if state.legacy:
            request = _legacy_request(common, state, before, payload, position.get("line"))
            if request is not None:
                out.append(request)
        rate_limits = payload.get("rate_limits")
        if isinstance(rate_limits, dict):
            out.append(_rollout_limits(common, rate_limits))
        return out or [Other(**common, recognised=True)]
    if sub == "thread_settings_applied":
        settings = payload.get("thread_settings")
        settings = settings if isinstance(settings, dict) else {}
        return [_marker(common, "settings", model=_said(settings, "model"),
                        provider=_said(settings, "model_provider_id"),
                        service_tier=_said(settings, "service_tier"))]
    if sub == "task_started":
        return [_marker(common, "turn_start",
                        model_context_window=_said(payload, "model_context_window"))]
    if sub == "task_complete":
        return [_marker(common, "turn_end", duration_ms=_said(payload, "duration_ms"))]
    if sub == "turn_aborted":
        return [_marker(common, "turn_aborted")]
    if sub == "thread_rolled_back":
        return [_marker(common, "rollback")]
    if sub == "item_completed":
        item = payload.get("item")
        if isinstance(item, dict) and item.get("type") == "HookPrompt":
            return []
    return [Other(**common, recognised=sub in EVENT_KINDS)]


def _injected(payload: dict, role: Any, text: str) -> Any:
    """Whether something other than the person at the prompt submitted a message.

    The model's own message is false, and one of Codex's own roles (`HARNESS_ROLES`)
    true. A user message's content kinds decide it when written: true when every kind is
    one Codex added (`INJECTED_KINDS`), else unknown, an empty or unreadable list
    included. With no kinds written, a fixed opening tag (`WRAPPER_TAGS`), after the opening
    characters (`writer.opening`), makes it true;
    anything else is unknown."""
    if role == "assistant":
        return False
    if role in HARNESS_ROLES:
        return True
    if role != "user":
        return UNKNOWN
    passthrough = payload.get("internal_chat_message_metadata_passthrough")
    if isinstance(passthrough, dict) and "content_item_kinds" in passthrough:
        kinds = passthrough["content_item_kinds"]
        injected = (isinstance(kinds, list) and bool(kinds)
                    and all(isinstance(kind, str) and kind in INJECTED_KINDS
                            for kind in kinds))
        return True if injected else UNKNOWN
    if opening(text).startswith(WRAPPER_TAGS):
        return True
    return UNKNOWN


def _content_item_kinds(payload: dict) -> Any:
    """A message's content-item kinds as written, else None."""
    passthrough = payload.get("internal_chat_message_metadata_passthrough")
    return (passthrough.get("content_item_kinds")
            if isinstance(passthrough, dict) else None)


def _hook_prompt_texts(text: str) -> tuple[str, ...] | None:
    """The texts of a user message made only of hook-prompt wrappers, else None."""
    matches = tuple(HOOK_PROMPT_RE.finditer(text))
    if not matches:
        return None
    position = 0
    out = []
    for match in matches:
        if text[position:match.start()].strip():
            return None
        out.append(unescape(match.group("text")))
        position = match.end()
    return tuple(out) if not text[position:].strip() else None


def _item(common: dict, sub: str, payload: dict) -> list[Record]:
    if sub == "message":
        text, kinds = _text_of(payload.get("content"))
        role = _said(payload, "role")
        if role == "developer" and _content_item_kinds(payload) == [HOOK_CONTENT_KIND]:
            return [Hook(**common, event=None, label=None, outcome=ADDED, text=text)]
        prompts = _hook_prompt_texts(text) if role == "user" else None
        if prompts is not None:
            return [Hook(**common, event="Stop", label=None, outcome=REFUSED, text=prompt)
                    for prompt in prompts]
        return [Message(**common, role=role, text=text, content_kinds=kinds,
                        synthetic=False, injected=_injected(payload, role, text))]
    if sub == "reasoning":
        summary, summary_kinds = _text_of(payload.get("summary"))
        content, content_kinds = _text_of(payload.get("content"))
        return [Message(**common, role="assistant", reasoning=True,
                        text="\n".join(t for t in (summary, content) if t),
                        content_kinds=summary_kinds + content_kinds, synthetic=False,
                        injected=False)]
    if sub in CALL_ITEMS:
        call, key = _call(common, sub, payload)
        named = {"type", "call_id", "name"} | ({key} if key else set())
        extra = {k: v for k, v in common["extra"].items() if k not in named}
        return [replace(call, extra=extra)]
    if sub in OUTPUT_ITEMS:
        output, is_error = _output(payload)
        extra = {k: v for k, v in common["extra"].items()
                 if k not in ("call_id", "output")}
        result = ToolResult(**{**common, "extra": extra},
                            call_id=_said(payload, "call_id"), output=output,
                            is_error=is_error,
                            size_bytes=len(output.encode("utf-8", "replace")))
        refused = (sub in {"function_call_output", "custom_tool_call_output"}
                   and output.startswith(HOOK_REFUSAL_OPENINGS))
        if refused:
            hook = Hook(**common, event="PreToolUse", label=None, outcome=REFUSED,
                        text=output)
            return [result, hook]
        return [result]
    return [Other(**common, recognised=sub in RESPONSE_KINDS)]


# --- reading forward ---------------------------------------------------------------------

#: The bytes a line must hold to give a record of each kind, for a reader that decodes
#: only the lines a `kinds` filter can use. A kind with no entry can come from any line,
#: so asking for it decodes every line.
MARKER_BYTES: dict[str, tuple[bytes, ...]] = {
    "request": (b'"token_usage_record"',),
    "marker": (b'"session_meta"', b'"turn_context"', b'"thread_settings_applied"',
               b'"task_started"', b'"task_complete"', b'"turn_aborted"',
               b'"thread_rolled_back"', b'"compacted"', b'"context_compacted"',
               b'"compaction"', b'"context_compaction"'),
    "limits": (b'"rate_limits"',),
    "skill_load": (b'"skills.selected_skill_instructions"',
                   b'"host_skills.instructions"', b'"skills.read"', b'"skills"',
                   b'"CommandExecution"', b"SKILL.md"),
    "hook": (HOOK_CONTENT_KIND.encode(), b"<hook_prompt ",
             *(opening.encode() for opening in HOOK_REFUSAL_OPENINGS)),
}

#: In legacy mode a request also comes from a `token_count` event.
LEGACY_REQUEST_BYTES = (b'"token_count"',)

#: Lines decoded whatever the filter, because they change `State`: line 1, a turn's
#: context and start, the thread settings, and a written context window.
STATE_BYTES = (b'"session_meta"', b'"turn_context"', b'"thread_settings_applied"',
               b'"task_started"', b'"model_context_window"')

#: In legacy mode every `token_count` changes `State` (`previous_info`).
LEGACY_STATE_BYTES = (b'"token_count"',)


def needs_decode(raw: bytes, kinds: frozenset[str] | set[str] | None, *,
                 legacy: bool = False) -> bool:
    """Whether a reader asking for `kinds` must decode this raw line. `legacy` is the
    mapping state's (`State.legacy`).

    The rule: it never skips a line the full decode would turn into a record of a kind
    asked for, or that changes such a record (the state it reads). With `kinds` None, or
    a kind `MARKER_BYTES` has no entry for, every line is decoded.
    """
    if kinds is None:
        return True
    for kind in kinds:
        markers = MARKER_BYTES.get(kind)
        if markers is None:
            return True
        if kind == "request" and legacy:
            markers = markers + LEGACY_REQUEST_BYTES
        if any(marker in raw for marker in markers):
            return True
    state = STATE_BYTES + LEGACY_STATE_BYTES if legacy else STATE_BYTES
    return any(marker in raw for marker in state)


class Mapper:
    """Lines to records, forward, carrying `State` between them.

    Codex writes each request in one line, so every request comes `final`, once, and
    `closed` stays empty and `open_key` None; they are here so a caller reads every
    harness's mapper alike. A read that resumes where another stopped hands in that
    read's `state`.

    `session_id` is the source's thread (None to take line 1's) and `agent_id` the
    source's. Skill loads come only when `kinds` names `skill_load`. `sessions_root`
    lets a paginated fork read the source thread's skill list named by `history_base`.
    """

    def __init__(self, *, session_id: str | None = None, agent_id: str | None = None,
                 keep_raw: bool = False, state: State | None = None,
                 kinds: frozenset[str] | set[str] | None = None,
                 sessions_root: str | Path | None = None):
        state = state if state is not None else State()
        if session_id is not None:
            state = replace(state, session_id=session_id)
        self.kinds = frozenset(kinds) if kinds is not None else None
        self.skill_loads = self.kinds is not None and "skill_load" in self.kinds
        if self.skill_loads:
            if not state.loads_tracked:
                state = replace(state, loads_tracked=True)
        elif (state.loads_tracked or state.skills_known or state.skills
              or state.skill_calls or state.history_start is not None or state.legacy_fork):
            state = replace(state, skills=(), skills_known=False, skill_calls=(),
                            history_start=None, legacy_fork=False, loads_tracked=False)
        self.state = state
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.sessions_root = Path(sessions_root) if sessions_root is not None else None
        self.closed: list[str] = []
        self.open_key: str | None = None

    @property
    def busy(self) -> bool:
        """Whether a pending `skills.read` call makes the next line relevant."""
        return self.skill_loads and bool(self.state.skill_calls)

    def feed(self, raw: bytes | str, *, line: int, offset: int,
             unterminated: bool = False) -> list[Record]:
        """One line, `line` its 1-based number and `offset` the byte offset of its start.
        Returns its records, in order."""
        position = {"line": line, "offset": offset}
        if not self.skill_loads:
            records, self.state = line_records(
                raw, position=position, state=self.state,
                agent_id=self.agent_id, keep_raw=self.keep_raw, unterminated=unterminated)
            return records
        records, self.state, entry = _map_line(
            raw, position=position, state=self.state,
            agent_id=self.agent_id, keep_raw=self.keep_raw, unterminated=unterminated)
        if entry is not None:
            loads, self.state = _skill_line(
                entry, position=position, state=self.state,
                agent_id=self.agent_id, sessions_root=self.sessions_root)
            records.extend(loads)
        return records

    def finish(self) -> list[Record]:
        """Each `skills.read` call not handed on yet, with `final` false."""
        if not self.skill_loads:
            return []
        out = []
        calls = []
        for call in self.state.skill_calls:
            if call.get("handed") is True:
                calls.append(call)
                continue
            out.append(_pending_load(call, self.state, self.agent_id, ok=None, final=False))
            calls.append({**call, "handed": True})
        self.state = replace(self.state, skill_calls=tuple(calls))
        return out


def read_records(path: str | Path, *, session_id: str | None = None,
                 agent_id: str | None = None, kinds: set[str] | frozenset[str] | None = None,
                 keep_raw: bool = False) -> Iterator[Record]:
    """Every record of one rollout, forward, one line held at a time.

    The file's size is taken from the open handle once, and no byte past it is read. A
    last line with no newline is read too; if it will not decode, its malformed record is
    `unterminated`. With `kinds`, only records of those kinds come back, and a line that
    cannot give one or change the state is not decoded (`needs_decode`); the records that
    do come back are the same as without the filter. Raises OSError when the file cannot
    be opened or read, and ValueError for a compressed rollout, which this does not read.
    """
    if str(path).endswith(".zst"):
        raise ValueError(f"{path} is a compressed rollout; it is not read")
    wanted = frozenset(kinds) if kinds is not None else None
    path_obj = Path(path)
    parents = path_obj.parents
    sessions_root = parents[3] if len(parents) > 3 else None
    mapper = Mapper(session_id=session_id, agent_id=agent_id, keep_raw=keep_raw,
                    kinds=wanted, sessions_root=sessions_root)
    with open(path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        offset = 0
        number = 0
        while offset < size:
            data = fh.readline(size - offset)
            if not data:
                break
            number += 1
            start, offset = offset, offset + len(data)
            if wanted is not None and not mapper.busy and not needs_decode(
                    data, wanted, legacy=mapper.state.legacy):
                continue
            for record in mapper.feed(data, line=number, offset=start,
                                      unterminated=not data.endswith(b"\n")):
                if wanted is None or record.kind in wanted:
                    yield record


# --- limits readings from the app-server -------------------------------------------------

def _app_server_limits(snapshot: Any, observed_at: Any, position: dict,
                       key: str | None) -> Limits:
    if not isinstance(snapshot, Mapping):
        raise ValueError("a rate-limit snapshot is a JSON object")
    windows = _windows(snapshot, by="usedPercent", minutes="windowDurationMins",
                       used="usedPercent", resets="resetsAt")
    named = {"limitId", "limitName", "planType", "rateLimitReachedType"} | {
        window.name for window in windows}
    limit_id = _said(snapshot, "limitId")
    if limit_id is UNKNOWN and key is not None:
        limit_id = key
    return Limits(
        harness=CODEX, session_id=None, at=position, time=observed_at,
        raw_kind="app-server/" + position["app_server"],
        extra={k: v for k, v in snapshot.items() if k not in named},
        observed_at=observed_at, source="app-server", limit_id=limit_id,
        limit_name=_said(snapshot, "limitName"), plan_type=_said(snapshot, "planType"),
        windows=windows, reached_type=_said(snapshot, "rateLimitReachedType"))


def limits_from_app_server(payload: Mapping[str, Any], observed_at: float) -> list[Limits]:
    """Codex's app-server rate-limit payload as limits records, `source` `app-server`.

    `payload` is an `account/rateLimits/read` response or an
    `account/rateLimits/updated` notification's params, and `observed_at` the epoch
    seconds the caller received it. The records are one per entry of
    `rateLimitsByLimitId` when it holds any (an entry with no `limitId` takes its key),
    else one from `rateLimits`. Each window is a sub-object carrying `usedPercent`, which
    Codex always writes on one, named by its key: `used_percent` from `usedPercent`,
    `window_minutes` from `windowDurationMins`, `resets_at` from `resetsAt`. Credits and
    the rest ride in `extra`. The reading belongs to the account, not a thread, so `session_id` is None.

    Values come as written. Codex says a null in an update notification means the value
    was not sent and does not clear an earlier one; merging readings is the caller's.
    Raises ValueError for a payload with no snapshot object.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("an app-server rate-limit payload is a JSON object")
    by_id = payload.get("rateLimitsByLimitId")
    if isinstance(by_id, Mapping) and by_id:
        return [_app_server_limits(snapshot, observed_at,
                                   {"app_server": "rateLimitsByLimitId", "key": str(key)},
                                   str(key))
                for key, snapshot in by_id.items()]
    return [_app_server_limits(payload.get("rateLimits"), observed_at,
                               {"app_server": "rateLimits"}, None)]


# --- import marks -------------------------------------------------------------------------

#: The file, beside the sessions root, where Codex lists the threads it imported.
IMPORTS_FILE = "external_agent_session_imports.json"
#: Line 1's `originator` on a thread Codex imported.
IMPORT_ORIGINATOR = "Codex Desktop"
#: How an imported thread's turn ids begin.
IMPORT_TURN_PREFIX = "external-import-turn-"
#: Why `listed` is unknown when the imports file is absent: the user never imported.
IMPORTS_NOT_FOUND = "imports file not found"


def imports_path(sessions_root: str | Path) -> Path:
    """Where Codex keeps its imports file: `<sessions root>/../` + `IMPORTS_FILE`."""
    return Path(sessions_root).parent / IMPORTS_FILE


@dataclass(frozen=True)
class Imports:
    """The imports file, read once: the thread ids it lists, or None with `reason`
    ("imports file not found", or "imports file unreadable: <why>")."""

    path: str
    ids: frozenset[str] | None
    reason: str | None = None


def read_imports(path: str | Path) -> Imports:
    """Read the imports file at `path` (`imports_path` gives Codex's place for it). Never
    raises: a file that cannot be read or parsed is an `Imports` with its reason."""
    label = str(path)
    try:
        text = Path(path).read_bytes()
    except FileNotFoundError:
        return Imports(label, None, IMPORTS_NOT_FOUND)
    except OSError as exc:
        return Imports(label, None, f"imports file unreadable: {exc.strerror or exc}")
    data, why = decode(text)
    if data is None:
        what = "it is not a JSON object" if why == NOT_OBJECT else "it is not JSON"
        return Imports(label, None, f"imports file unreadable: {what}")
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list):
        return Imports(label, None, "imports file unreadable: it holds no records list")
    return Imports(label, frozenset(
        r["imported_thread_id"] for r in records
        if isinstance(r, dict) and _str(r.get("imported_thread_id"))))


@dataclass(frozen=True)
class Head:
    """The head of a rollout: line 1's `session_meta` payload (None when line 1 is not
    one) and the first turn id any line names (None when no line does yet)."""

    meta: dict | None
    first_turn_id: str | None


def read_head(path: str | Path) -> Head:
    """Read forward from line 1 until the first turn id, reading no byte past the size
    the file had when opened. Raises OSError when the file cannot be read."""
    meta: dict | None = None
    with open(path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        offset = 0
        number = 0
        while offset < size:
            data = fh.readline(size - offset)
            if not data:
                break
            number += 1
            offset += len(data)
            entry = parse_line(data)
            payload = entry.get("payload") if entry is not None else None
            if not isinstance(payload, dict):
                continue
            if number == 1 and entry.get("type") == "session_meta":
                meta = payload
            turn = _str(payload.get("turn_id"))
            if turn is not None:
                return Head(meta, turn)
    return Head(meta, None)


@dataclass(frozen=True)
class ImportMarks:
    """The three marks of an imported thread, each as found. Whether the thread was
    imported, and what to do about it, is the caller's.

    * `originator`: line 1's `originator` is `IMPORT_ORIGINATOR`; `UNKNOWN` with no
      line 1 `session_meta`.
    * `turn_id`: the first turn id begins `IMPORT_TURN_PREFIX`; `UNKNOWN` before any
      turn is written.
    * `listed`: the thread is in the imports file; `UNKNOWN` when the file was not read,
      with `listed_reason` saying why, so a missing listing never reads as "not
      imported".

    `raw_originator` is line 1's `originator` as written and `imports_path` the file
    asked.
    """

    originator: Any
    turn_id: Any
    listed: Any
    listed_reason: str | None
    raw_originator: Any
    imports_path: str

    def as_dict(self) -> dict[str, Any]:
        """The marks as JSON-ready data: an unknown mark left out and named in
        `"unknown"`."""
        out: dict[str, Any] = {}
        unknown = []
        for name in ("originator", "turn_id", "listed", "listed_reason", "raw_originator",
                     "imports_path"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = value
        if unknown:
            out["unknown"] = unknown
        return out


def import_marks(head: Head, imports: Imports, *, thread_id: str | None = None
                 ) -> ImportMarks:
    """A rollout's import marks from its head and the imports file. `thread_id` is the
    thread to look up, by default line 1's `id`."""
    meta = head.meta
    raw_originator = meta.get("originator", UNKNOWN) if meta is not None else UNKNOWN
    if thread_id is None and meta is not None:
        thread_id = _str(meta.get("id")) or _str(meta.get("session_id"))
    if imports.ids is None:
        listed, reason = UNKNOWN, imports.reason
    elif thread_id is None:
        listed, reason = UNKNOWN, "the rollout names no thread id"
    else:
        listed, reason = thread_id in imports.ids, None
    return ImportMarks(
        originator=(UNKNOWN if raw_originator is UNKNOWN
                    else raw_originator == IMPORT_ORIGINATOR),
        turn_id=(UNKNOWN if head.first_turn_id is None
                 else head.first_turn_id.startswith(IMPORT_TURN_PREFIX)),
        listed=listed, listed_reason=reason, raw_originator=raw_originator,
        imports_path=imports.path)


# --- spawned threads ----------------------------------------------------------------------
#
# A thread Codex spawns is a thread of its own, with its own rollout. Both sides name the
# link. The spawning thread writes an `event_msg` `item_completed` whose `item` is a
# `SubAgentActivity` (kinds `started`, `interacted`, `interrupted`, `completed`), naming the
# child at `agent_thread_id` and its task at `agent_path`; on `started`, the item's `id` is
# the spawn call's `call_id`. The child's line 1 names its parent at
# `source.subagent.thread_spawn` (`parent_thread_id`, `depth`, `agent_path`,
# `agent_nickname`, `agent_role`), and again at its own `parent_thread_id` and
# `forked_from_id`. Codex's state database has a table for these links, but Codex 0.153.0
# left it empty for a real spawn, so it is not read.

#: The `item_completed` item type that names a spawned child thread.
SPAWN_ITEM = "SubAgentActivity"
#: The bytes a line must hold to be a spawn item, so a scan decodes no other line.
SPAWN_ITEM_BYTES = b'"SubAgentActivity"'
#: The spawn item kind whose `id` is the spawn call's `call_id`.
SPAWN_STARTED = "started"
#: The tool call that spawns a thread, by its `response_item` payload `name`.
SPAWN_CALL = "spawn_agent"
#: The `event_msg` payload type Codex 0.153.0 may persist for a spawn, never seen written.
SPAWN_EVENT = "sub_agent_activity"
#: The bytes a line must hold to be a spawn call or a spawn event, so a scan decodes no
#: other line.
SPAWN_CALL_BYTES = b'"spawn_agent"'
SPAWN_EVENT_BYTES = b'"sub_agent_activity"'


@dataclass(frozen=True)
class SpawnLink:
    """What a spawned thread's line 1 says of its spawn, from
    `source.subagent.thread_spawn`, each as written (a null as None) and `UNKNOWN` where
    line 1 does not say: `parent_thread_id`, `depth` (1 for a child of a main thread),
    `agent_path` (the task's path, `/root/<task>`), `agent_nickname` and `agent_role`."""

    parent_thread_id: Any
    depth: Any
    agent_path: Any
    agent_nickname: Any
    agent_role: Any

    def as_dict(self) -> dict[str, Any]:
        """The link as JSON-ready data: an unknown fact left out and named in
        `"unknown"`."""
        out: dict[str, Any] = {}
        unknown = []
        for name in ("parent_thread_id", "depth", "agent_path", "agent_nickname",
                     "agent_role"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = value
        if unknown:
            out["unknown"] = unknown
        return out


def spawn_link(meta: Mapping[str, Any] | None) -> SpawnLink | None:
    """The spawn link line 1's payload `meta` names, or None when it names no spawn (a
    thread the user started, or no line 1 at all). A fact the `thread_spawn` object leaves
    out is taken from line 1's own key of that name when it has one."""
    if not isinstance(meta, Mapping):
        return None
    source = meta.get("source")
    sub = source.get("subagent") if isinstance(source, Mapping) else None
    spawn = sub.get("thread_spawn") if isinstance(sub, Mapping) else None
    if not isinstance(spawn, Mapping):
        return None

    def fact(name: str) -> Any:
        if name in spawn:
            return spawn[name]
        return meta.get(name, UNKNOWN)

    return SpawnLink(parent_thread_id=fact("parent_thread_id"), depth=fact("depth"),
                     agent_path=fact("agent_path"), agent_nickname=fact("agent_nickname"),
                     agent_role=fact("agent_role"))


@dataclass(frozen=True)
class Spawned:
    """One child thread a rollout's spawn items name, gathered over every item that names
    it: `thread_id`, `agent_path` (the first an item names, else `UNKNOWN`), `call_id`
    (the `started` item's `id`, the spawn call; `UNKNOWN` when no `started` item was
    read) and `kinds`, each item's kind in file order."""

    thread_id: str
    agent_path: Any
    call_id: Any
    kinds: tuple[str, ...]


@dataclass(frozen=True)
class Spawns:
    """A rollout's spawn items, read once: line 1's `session_meta` payload (None when
    line 1 is not one), the children in the order first named, `size`, the bytes read,
    and `unread_spelling`, what the rollout holds that marks a spawn in a spelling this
    reader does not take children from (a `spawn_agent` call, a `sub_agent_activity`
    event), the first one seen, else None."""

    meta: dict | None
    children: tuple[Spawned, ...]
    size: int
    unread_spelling: str | None = None


def _unread_spelling(data: bytes, own_from: int | None = None) -> str | None:
    """What line `data` is when it marks a spawn without a spawn item: a `spawn_agent`
    call or a `sub_agent_activity` event. Decodes only a line holding one of the two
    names in quotes. A line whose `ordinal` is below `own_from` is history the rollout
    carries from the thread it was forked from, and marks no spawn of this thread."""
    call = SPAWN_CALL_BYTES in data
    if not call and SPAWN_EVENT_BYTES not in data:
        return None
    entry = parse_line(data)
    payload = entry.get("payload") if entry is not None else None
    if not isinstance(payload, dict):
        return None
    ordinal = entry.get("ordinal")
    if (own_from is not None and isinstance(ordinal, int) and not isinstance(ordinal, bool)
            and ordinal < own_from):
        return None
    if call and entry.get("type") == "response_item" and payload.get("name") == SPAWN_CALL:
        return f"a `{SPAWN_CALL}` call"
    if entry.get("type") == "event_msg" and payload.get("type") == SPAWN_EVENT:
        return f"a `{SPAWN_EVENT}` event"
    return None


def read_spawns(path: str | Path, *, thread_id: str | None = None,
                end: int | None = None) -> Spawns:
    """The child threads one rollout's spawn items name.

    Reads forward from line 1, no byte past `end` (a listing's size) or the size the file
    has when opened, whichever is less; only line 1 and lines holding `SPAWN_ITEM_BYTES`
    are decoded. A spawn item counts when its `item.type` is `SPAWN_ITEM` and it names an
    `agent_thread_id`. An item whose `thread_id` names a thread other than this one
    (`thread_id`, else line 1's `id`) is history the rollout carries from another thread,
    and is not this thread's spawn. A last line still being written does not decode and
    is skipped. A `spawn_agent` call or a `sub_agent_activity` event is noted in
    `unread_spelling`, so a rollout that spawned in a spelling not read here is not
    taken for one that spawned nothing; one carried from the thread a spawned thread was
    forked from (an `ordinal` below line 1's `subagent_history_start_ordinal`) is not.

    Raises OSError when the file cannot be read, and ValueError for a compressed rollout,
    which this does not read.
    """
    if str(path).endswith(".zst"):
        raise ValueError(f"{path} is a compressed rollout; it is not read")
    meta: dict | None = None
    order: list[str] = []
    paths: dict[str, Any] = {}
    calls: dict[str, Any] = {}
    kinds: dict[str, list[str]] = {}
    unread: str | None = None
    own_from: int | None = None
    with open(path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        if end is not None:
            size = min(size, end)
        offset = 0
        number = 0
        while offset < size:
            data = fh.readline(size - offset)
            if not data:
                break
            number += 1
            offset += len(data)
            if number == 1:
                entry = parse_line(data)
                if entry is not None and entry.get("type") == "session_meta":
                    payload = entry.get("payload")
                    meta = payload if isinstance(payload, dict) else None
                    if thread_id is None and meta is not None:
                        thread_id = _str(meta.get("id"))
                    start = meta.get("subagent_history_start_ordinal") if meta else None
                    if isinstance(start, int) and not isinstance(start, bool):
                        own_from = start
                continue
            if SPAWN_ITEM_BYTES not in data:
                if unread is None:
                    unread = _unread_spelling(data, own_from)
                continue
            entry = parse_line(data)
            payload = entry.get("payload") if entry is not None else None
            if (entry is None or entry.get("type") != "event_msg"
                    or not isinstance(payload, dict)
                    or payload.get("type") != "item_completed"):
                continue
            item = payload.get("item")
            if not isinstance(item, dict) or item.get("type") != SPAWN_ITEM:
                continue
            child = _str(item.get("agent_thread_id"))
            writer = _str(payload.get("thread_id"))
            if child is None or (writer is not None and thread_id is not None
                                 and writer != thread_id):
                continue
            if child not in kinds:
                order.append(child)
                kinds[child] = []
                paths[child] = UNKNOWN
                calls[child] = UNKNOWN
            kind = item.get("kind")
            kinds[child].append(kind if isinstance(kind, str) else "?")
            if paths[child] is UNKNOWN and _str(item.get("agent_path")) is not None:
                paths[child] = item["agent_path"]
            if (kind == SPAWN_STARTED and calls[child] is UNKNOWN
                    and _str(item.get("id")) is not None):
                calls[child] = item["id"]
    return Spawns(meta, tuple(Spawned(child, paths[child], calls[child],
                                      tuple(kinds[child])) for child in order), size,
                  unread)


# --- what a later Codex writes ------------------------------------------------------------

#: How many of the newest rollouts `_newer_unknowns` looks at, and how much of each it reads.
_NEWEST_FILES = 5
_NEWEST_READ_BYTES = 256 * 1024
_VERSION_RE = re.compile(r"^\d+(?:\.\d+)*$")


@dataclass(frozen=True)
class _Newer:
    """What the newest rollouts of a Codex version off `CHECKED_VERSIONS` hold that the
    mapping does not know: line kinds (`raw_kind`, as `event_msg/<type>`) and line-1
    keys, each by name as the file spells it, sorted."""
    version: str
    kinds: tuple[str, ...]
    keys: tuple[str, ...]


def _newest_rollouts(sessions_root: Path) -> list[Path]:
    """Up to `_NEWEST_FILES` uncompressed rollouts under `sessions_root`, newest first by
    name: down the year, month and day folders, newest first, listed only until enough are
    found. Raises OSError when a folder cannot be listed."""
    found: list[Path] = []

    def listed(parent_dir: Path, width: int) -> list[str]:
        with os.scandir(parent_dir) as entries:
            names = [entry.name for entry in entries
                     if len(entry.name) == width and entry.name.isdigit() and entry.is_dir()]
        return sorted(names, reverse=True)

    for year in listed(sessions_root, 4):
        for month in listed(sessions_root / year, 2):
            for day in listed(sessions_root / year / month, 2):
                day_dir = sessions_root / year / month / day
                with os.scandir(day_dir) as entries:
                    names = [entry.name for entry in entries
                             if (match := NAME_RE.match(entry.name)) is not None
                             and not match.group("zst") and entry.is_file()]
                for name in sorted(names, reverse=True):
                    found.append(day_dir / name)
                    if len(found) == _NEWEST_FILES:
                        return found
    return found


def _bounded_lines(path: Path) -> list[bytes]:
    """The whole lines in the first `_NEWEST_READ_BYTES` of `path`. Raises OSError."""
    with open(path, "rb") as fh:
        data = fh.read(_NEWEST_READ_BYTES)
    lines = data.split(b"\n")
    if len(data) == _NEWEST_READ_BYTES:
        lines.pop()                       # cut by the bound, or empty after a last newline
    return lines


def _line_one(lines: list[bytes]) -> dict | None:
    """Line 1's `session_meta` payload, or None."""
    if not lines:
        return None
    entry, why = decode(lines[0])
    if why is not None or entry is None or entry.get("type") != "session_meta":
        return None
    payload = entry.get("payload")
    return payload if isinstance(payload, dict) else None


def _version_key(version: str) -> tuple[int, ...] | None:
    return tuple(int(part) for part in version.split(".")) if _VERSION_RE.match(version) else None


def _later_version(version: str) -> bool:
    """Whether `version` is off `CHECKED_VERSIONS` and not older than its oldest. A version
    that does not compare (a development build) counts as later."""
    if version in CHECKED_VERSIONS:
        return False
    key = _version_key(version)
    if key is None:
        return True
    oldest = min(k for k in map(_version_key, CHECKED_VERSIONS) if k is not None)
    return key > oldest


def _unknowns(lines: list[bytes], meta: dict) -> tuple[set[str], set[str]]:
    """The line kinds that map to an `Other` the lists do not recognise, and line 1's keys
    neither on `META_KEYS` nor among `_KNOWN_UNLISTED_KEYS`. A malformed line is not
    counted."""
    kinds: set[str] = set()
    state = State()
    offset = 0
    for number, raw in enumerate(lines, start=1):
        records, state = line_records(raw, position={"line": number, "offset": offset},
                                      state=state)
        offset += len(raw) + 1
        kinds.update(rec.raw_kind for rec in records
                     if isinstance(rec, Other) and not rec.recognised)
    keys = {key for key in meta if key not in META_KEYS and key not in _KNOWN_UNLISTED_KEYS}
    return kinds, keys


def _newer_unknowns(sessions_root: str | Path) -> _Newer | None:
    """What the newest rollout under `sessions_root` holds that the mapping does not know,
    when a Codex version off `CHECKED_VERSIONS`, and not older than its oldest, wrote it;
    else None.

    The newest rollout is the newest by name (`_newest_rollouts`); its version is line
    1's `cli_version`, so a thread a newer Codex only resumed counts as its creator's.
    What is not known is looked for in it and in those of the same version among the
    `_NEWEST_FILES` newest, in each file's first `_NEWEST_READ_BYTES`, whole lines only: a
    kind that first turns up later in a long rollout is not seen. A folder that cannot be
    listed, a newest file that cannot be read or whose line 1 is not a `session_meta`
    naming a version, gives None; this never raises for what it finds on disk.
    """
    try:
        paths = _newest_rollouts(Path(sessions_root))
    except OSError:
        return None
    kinds: set[str] = set()
    keys: set[str] = set()
    version = None
    for path in paths:
        try:
            lines = _bounded_lines(path)
        except OSError:
            if version is None:
                return None
            continue
        meta = _line_one(lines)
        said = meta.get("cli_version") if meta is not None else None
        if version is None:
            if not isinstance(said, str) or not _later_version(said):
                return None
            version = said
        elif said != version:
            continue
        found_kinds, found_keys = _unknowns(lines, meta)
        kinds |= found_kinds
        keys |= found_keys
    if version is None or not (kinds or keys):
        return None
    return _Newer(version, tuple(sorted(kinds)), tuple(sorted(keys)))
