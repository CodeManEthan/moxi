"""What a launch costs at its start: each package's start text, counted before the launch.

At a session's start turns asks the start list (`listeners`), shares its room out over the
answers and hands the result to the agent. A listener's length is known only by running
it, and running it does work, so this count asks each package what it would give instead,
in the group `moxi.turns.start_previews`: an entry named by its module, whose target is a
function

    [project.entry-points."moxi.turns.start_previews"]
    mymod = "moxi_mymod.start:preview"

    def preview(request):            # a PreviewRequest: harness, cwd, name, settings, env
        return [StartPart(kind="text", text=start_text(request.env),
                          note="the module's notes", if_off="the notes")]

It returns a list of `StartPart`s, or None for nothing. **A preview has no side effect and
answers fast**: it starts no process, writes no file, logs nothing and uses no network.
It builds its text by the same function its `start` row uses, so the count is the start's.
A preview that raises, is late, does not load, or answers anything but a list of
well-formed `StartPart`s is unknown, with a short reason; it never spoils another's row.

A part's `kind` is `text`, `tools` or `skill`. `route` is `start-list` (the default) for
text that comes through the start list, which counts only while the module is on
`start.order`, is shared out with the rest and may be cut; or `launch` for text the
package puts in some other way, which counts in the total, takes no room and does not
depend on the start list. Tools and skills count in the total and take no room either.

Two steps, so a caller can keep the parts and count again after a switch without asking
again:

    parts = start_parts(PreviewRequest("claude", cwd, settings={"model": m}, env=env))
    cost = start_cost(parts, off=("notes",))
    cost.as_dict()                   # plain JSON: rows, total, room, later, unlisted,
                                     # own_files

`start_parts` asks every package at once, each in a daemon thread (its import included),
and waits `wait_s` for all together. It reads the start list from turns' config of the
request's environment, the start list's files as a start reads them, and the sizes of the
last real start (`start_sizes`), which stand in for a module with a `start` row and no
preview and for a run entry. `start_cost` shares the room as the start does
(`listeners.share_pieces`): the pieces it counts, joined, are the start's text for the
same texts.

Counting changes nothing: it starts no agent, calls no listener, runs no program on the
list, writes no file, logs nothing and uses no network. What is not known is unknown
(`chars` None), never 0, and then the total is a lower bound (`at_least`). Only what is
loaded at the start is in the total; what comes later (a tool's definitions where the
agent searches its tools) stands beside it. The texts stay inside turns: neither the
answer nor the `repr` of a request, a part or the parts holds one.

`start_parts` also finds the instruction files of the person's own the tool reads at its
start (`own_files.find_own_files`), on a daemon thread beside the previews, under the same
wait; the count keeps them as `own_files`, outside its rows, its total and its room.

Tools count by the agent's tool: on `codex` the names count and the definitions come
later; on `opencode` and `pi` the definitions count in place of the names and nothing
comes later; on `claude` as on `codex` while Claude Code's tool search is on and as on
`opencode` while it is off (`claude_tool_search`). Any other tool's are unknown.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .own_files import OwnFiles

#: The entry-point group.
GROUP = "moxi.turns.start_previews"
#: What a part may be.
KINDS = ("text", "skill", "tools")
#: How a part's text comes in: through the start list, or the package's own way.
START_LIST = "start-list"
LAUNCH = "launch"
ROUTES = (START_LIST, LAUNCH)
#: Claude makes more tokens from the same text: Moxi's start texts measured about 2.8
#: characters a token on Claude and 4.0 with OpenAI's public tokenizer.
CHARS_PER_TOKEN = {"claude": 3}
DEFAULT_CHARS_PER_TOKEN = 4
#: How long `start_parts` waits for the previews, together, in seconds.
WAIT_S = 2.0
#: What a row says the agent misses without it when its package said nothing.
NO_IF_OFF = "it won't get this text"
#: Why a row of a start-list module or a run entry with no size is unknown.
NO_SIZE = "no preview, and no earlier start on record"

#: Claude Code's tool search, as `claude_tool_search` reads it.
TOOL_SEARCH_ON = "on"
TOOL_SEARCH_OFF = "off"
TOOL_SEARCH_UNKNOWN = "unknown"
#: Claude Code's variables that tell whether its tool search is on.
ENABLE_TOOL_SEARCH_ENV = "ENABLE_TOOL_SEARCH"
DISABLE_BETAS_ENV = "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS"
BASE_URL_ENV = "ANTHROPIC_BASE_URL"
USE_BEDROCK_ENV = "CLAUDE_CODE_USE_BEDROCK"
USE_FOUNDRY_ENV = "CLAUDE_CODE_USE_FOUNDRY"
USE_VERTEX_ENV = "CLAUDE_CODE_USE_VERTEX"
_SEARCH_ENVS = (BASE_URL_ENV, DISABLE_BETAS_ENV, ENABLE_TOOL_SEARCH_ENV, USE_BEDROCK_ENV,
                USE_FOUNDRY_ENV, USE_VERTEX_ENV)
#: The variables that send Claude Code to another provider than Anthropic's API.
_ELSEWHERE_ENVS = (BASE_URL_ENV, USE_BEDROCK_ENV, USE_FOUNDRY_ENV, USE_VERTEX_ENV)
#: Claude Code's managed settings file on Windows, under `%ProgramFiles%`.
WINDOWS_MANAGED = ("ClaudeCode", "managed-settings.json")
#: The most of a settings file read, in bytes; a longer one cannot be read.
SETTINGS_MAX_BYTES = 4 << 20
#: Claude Code's model aliases that name a model tool search serves.
_CLAUDE_ALIASES = frozenset({"default", "opus", "opusplan", "sonnet"})
#: A model name of the Claude 3 family or older.
_OLD_CLAUDE = re.compile(r"(^|[./:@])claude-(instant|[123])([-.@]|$)")
_CLAUDE = re.compile(r"(^|[./:@])claude-")
_TRUE = frozenset({"1", "true", "yes", "on"})


@dataclass(frozen=True)
class PreviewRequest:
    """What a preview is asked about: the launch about to start. `cwd` may not exist yet;
    `name` is the agent's name, or None; `settings` the launch's settings (`model` among
    them); and `env` the launch's environment. A preview gets its own read-only copies
    of `settings` and `env`, both kept out of the `repr`."""

    harness: str
    cwd: str
    name: str | None = None
    settings: Mapping[str, object] = field(default_factory=dict, repr=False)
    env: Mapping[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class StartPart:
    """One piece of what a package gives an agent at its start.

    `kind` is `text`, `tools` or `skill`. `text` is what the agent gets at its start; for
    `tools`, the names as the tool lists them. `later_text` is, for `tools`, the full
    definitions, names included, and empty for any other kind. `route` is `start-list`
    or `launch` (see the module text). `kept` is true for text the package answers as
    `KeptText`. `most_chars` is the most the part grows to, or None. `note` is a few words
    for the row; `if_off` what the agent misses without it, in a few words. Neither text
    is in the `repr`."""

    kind: str
    text: str = field(default="", repr=False)
    later_text: str = field(default="", repr=False)
    route: str = START_LIST
    kept: bool = False
    most_chars: int | None = None
    note: str = ""
    if_off: str = ""


@dataclass(frozen=True)
class _Answer:
    """One package's preview: its parts, or why it is unknown."""

    parts: tuple[StartPart, ...] = ()
    reason: str | None = None


@dataclass(frozen=True)
class _Listed:
    """One entry of the effective start list: `listener` (a module's `start` rows),
    `file` or `run`."""

    name: str
    kind: str


@dataclass(frozen=True, repr=False)
class StartParts:
    """What `start_parts` gathered for one launch, to count once or many times. It holds
    the texts, which stay inside turns: its `repr` names the entries alone."""

    harness: str
    cwd: str
    #: The room: `start.limit_chars`, at most the harness's ceiling (`start_total`).
    room_chars: int
    listed: tuple[_Listed, ...]
    #: Modules with start-list text that are not on the start list.
    unlisted: tuple[str, ...]
    answers: Mapping[str, _Answer]
    #: Each file entry's text as a start reads it, or None when it cannot be read now.
    files: Mapping[str, str | None]
    sizes: Mapping[str, object]
    #: Claude Code's tool search for a `claude` launch, None for any other.
    tool_search: str | None
    #: The instruction files of the person's own the tool reads at the start
    #: (`own_files.find_own_files`), sizes and paths alone.
    own_files: OwnFiles

    def __repr__(self) -> str:
        known = sorted(name for name, a in self.answers.items() if a.reason is None)
        unknown = sorted(name for name, a in self.answers.items() if a.reason is not None)
        return (f"StartParts(harness={self.harness!r}, room_chars={self.room_chars}, "
                f"listed={[e.name for e in self.listed]!r}, previews={known!r}, "
                f"unknown={unknown!r}, sized={sorted(self.sizes)!r})")


@dataclass(frozen=True)
class StartCostRow:
    """One row of a start count: one package's (or start-list entry's) part of one kind
    and route.

    `chars` and `tokens` are what the agent gets, None when not known (`is_known` false,
    `reason` says why). `uncut_chars` is the text's length before a cut, `is_cut` whether
    it was cut, and `whole_by_off` whether it would be cut with nothing off and is whole
    now. `later_chars` and `later_tokens` are what comes after the start. `most_chars` and
    `most_tokens` the most it grows to, or None. `sized_at` is the time of the earlier
    start a size comes from (`time.time()` seconds), and `sized_elsewhere` whether that
    start was in another directory."""

    name: str
    kind: str | None
    route: str | None
    is_known: bool
    reason: str | None
    is_off: bool
    chars: int | None
    tokens: int | None
    uncut_chars: int | None
    is_cut: bool
    whole_by_off: bool
    later_chars: int
    later_tokens: int
    most_chars: int | None
    most_tokens: int | None
    note: str
    if_off: str
    sized_at: float | None = None
    sized_elsewhere: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name, "kind": self.kind, "route": self.route,
            "is_known": self.is_known, "reason": self.reason, "is_off": self.is_off,
            "chars": self.chars, "tokens": self.tokens, "uncut_chars": self.uncut_chars,
            "is_cut": self.is_cut, "whole_by_off": self.whole_by_off,
            "later_chars": self.later_chars, "later_tokens": self.later_tokens,
            "most_chars": self.most_chars, "most_tokens": self.most_tokens,
            "note": self.note, "if_off": self.if_off, "sized_at": self.sized_at,
            "sized_elsewhere": self.sized_elsewhere,
        }


@dataclass(frozen=True)
class StartCost:
    """One count of what a launch costs at its start: the one owner of its numbers.

    `rows` go in the start list's order, then by name. `total_chars` is every known row's
    characters plus the start list's separators, and `total_tokens` that rounded
    (`rounded_tokens`); `at_least` is true when a row is unknown, so the total is a lower
    bound. `room_chars` is the start list's room (`start_total`) and `used_chars` how much
    of it the start-list text uses, separators included. `later_chars` and
    `later_tokens` are what comes after the start, in sum. `unlisted` names the modules
    with start-list text that are not on the start list: they have no row and are off for
    every agent. `reached` is false for a launch no start text reaches: its start-list
    rows count nothing. `own_files` is the instruction files of the person's own the
    tool reads at the start (`OwnFiles`): outside the rows, the total, the room and
    `at_least`, and the same whatever `off` and `reached` say."""

    harness: str
    rows: tuple[StartCostRow, ...]
    total_chars: int
    total_tokens: int
    at_least: bool
    room_chars: int
    used_chars: int
    later_chars: int
    later_tokens: int
    unlisted: tuple[str, ...]
    reached: bool
    own_files: OwnFiles

    def as_dict(self) -> dict[str, object]:
        """The count as plain JSON: sizes, names and short notes, never a text."""
        return {
            "harness": self.harness, "rows": [row.as_dict() for row in self.rows],
            "total_chars": self.total_chars, "total_tokens": self.total_tokens,
            "at_least": self.at_least, "room_chars": self.room_chars,
            "used_chars": self.used_chars, "later_chars": self.later_chars,
            "later_tokens": self.later_tokens, "unlisted": list(self.unlisted),
            "reached": self.reached, "own_files": self.own_files.as_dict(),
        }


def rounded_tokens(chars: int, harness: str) -> int:
    """Estimate tokens for `harness` from `chars`. Round to the nearest 5 under 100 and to
    the nearest 10 from there on. A text that isn't empty is never 0."""
    if chars <= 0:
        return 0
    tokens = chars / CHARS_PER_TOKEN.get(harness, DEFAULT_CHARS_PER_TOKEN)
    step = 5 if tokens < 100 else 10
    return int(tokens / step + 0.5) * step or step


# -- asking ------------------------------------------------------------------------------


def start_parts(request: PreviewRequest, *, wait_s: float = WAIT_S) -> StartParts:
    """Ask every package of the preview group about `request`, at once, each in a daemon
    thread, and wait `wait_s` for them together; read the start list from turns' config of
    `request.env`, its files as a start reads them, and the last start's sizes. Changes
    nothing; never raises for a package's fault. Raises `TypeError` for a request that is
    not a `PreviewRequest`."""
    if not isinstance(request, PreviewRequest):
        raise TypeError(f"start_parts takes a PreviewRequest, not a "
                        f"{type(request).__name__}")
    from moxi import modules

    from . import listeners, own_files, start_sizes

    deadline = time.monotonic() + max(0.0, wait_s)
    reads = _SettingsReads()
    own = own_files._started(request, deadline, reads)
    answers, asked = _ask(modules.extensions(GROUP), request)
    order, limit = _start_settings(request.env)
    registry = listeners.load(order=listeners.default_order() if order is None else order,
                              limit=limit, quiet=True)
    the_plan = listeners.plan(registry, present=modules.present)
    room = listeners.start_total(registry, request.harness)
    listed = tuple(_Listed(e.entry, "run" if e.program is not None
                           else "file" if e.path is not None else "listener")
                   for e in the_plan.entries)
    files: dict[str, str | None] = {}
    for e in the_plan.entries:
        if e.path is not None:
            try:
                files[e.entry] = listeners._read_file(e.path, room)
            except (OSError, UnicodeError):
                files[e.entry] = None
    sizes = start_sizes.read(request.harness, request.env)
    tool_search = (_tool_search(request.env, request.cwd, request.settings, reads)
                   if request.harness == "claude" else None)
    answers.update(_collected(asked, deadline, wait_s))
    found_own = own_files._collected(own, deadline, wait_s)
    on_list = set(registry.start_order())
    unlisted = set(the_plan.off_list) | {
        name for name, answer in answers.items()
        if name not in on_list and any(_start_list_text(p) for p in answer.parts)}
    return StartParts(request.harness, request.cwd, room, listed, tuple(sorted(unlisted)),
                      MappingProxyType(answers), MappingProxyType(files),
                      MappingProxyType(sizes), tool_search, found_own)


def _start_settings(env: Mapping[str, str]) -> tuple[tuple[str, ...] | None, int]:
    """The start list and its limit from turns' config of `env`; the default list and the
    ceiling when it cannot be read. Logs nothing."""
    from . import config

    try:
        settings = config.load(env)
        return tuple(settings["start.order"]), int(settings["start.limit_chars"])
    except Exception:  # noqa: BLE001 - a config that does not read counts the default
        return None, 0


def _ask(entries: Iterable, request: PreviewRequest) -> tuple[dict[str, _Answer], list]:
    """Start one daemon thread per entry of the group, as `additions.load` reads a group:
    one distribution to a name, module names only, a broken entry kept apart."""
    from moxi import names

    by_name: dict[str, list] = {}
    for ep in entries:
        by_name.setdefault(ep.name, []).append(ep)
    answers: dict[str, _Answer] = {}
    asked = []
    for name in sorted(by_name):
        claims = by_name[name]
        if len(claims) > 1:
            answers[name] = _Answer(reason=f"{len(claims)} distributions register "
                                           f"previews named {name}")
            continue
        if not names.is_module_name(name):
            answers[name] = _Answer(reason="its name is not a Moxi module name")
            continue
        own = replace(request, env=MappingProxyType(dict(request.env)),
                      settings=MappingProxyType(dict(request.settings)))
        slot: dict[str, _Answer] = {}
        thread = threading.Thread(target=_preview, args=(claims[0], own, slot),
                                  name=f"turns-preview-{name}", daemon=True)
        asked.append((name, thread, slot))
    for _, thread, _ in asked:
        thread.start()
    return answers, asked


def _collected(asked: list, deadline: float, wait_s: float) -> dict[str, _Answer]:
    out: dict[str, _Answer] = {}
    for name, thread, slot in asked:
        thread.join(max(0.0, deadline - time.monotonic()))
        answer = slot.get("answer")
        out[name] = answer if answer is not None else _Answer(
            reason=f"it did not answer within {int(wait_s * 1000)} ms")
    return out


def _preview(ep, request: PreviewRequest, slot: dict[str, _Answer]) -> None:
    """Load one entry and call its preview, in its own thread; the answer goes in `slot`
    once, whole."""
    try:
        function = ep.load()
    except BaseException as exc:  # noqa: BLE001 - every failure is the entry's
        slot["answer"] = _Answer(reason=f"its entry does not load: {type(exc).__name__}")
        return
    if not callable(function):
        slot["answer"] = _Answer(reason=f"its entry is a {type(function).__name__}, not a "
                                        "function")
        return
    try:
        answer = function(request)
    except BaseException as exc:  # noqa: BLE001 - one package's fault costs its own row
        slot["answer"] = _Answer(reason=f"its preview raised {type(exc).__name__}")
        return
    slot["answer"] = _shaped(answer)


def _shaped(answer: object) -> _Answer:
    """A preview's answer as its parts, or why it is not a list of well-formed parts."""
    if answer is None:
        return _Answer()
    if not isinstance(answer, list):
        return _Answer(reason=f"its preview answered a {type(answer).__name__}, not a list "
                              "of StartPart")
    for part in answer:
        why = _malformed(part)
        if why is not None:
            return _Answer(reason=f"its preview answered {why}")
    return _Answer(tuple(answer))


def _malformed(part: object) -> str | None:
    if not isinstance(part, StartPart):
        return f"a {type(part).__name__} in its list, not a StartPart"
    if part.kind not in KINDS:
        return "a part of a kind turns does not know"
    if part.route not in ROUTES:
        return "a part of a route turns does not know"
    if not all(isinstance(t, str) for t in (part.text, part.later_text, part.note,
                                             part.if_off)):
        return "a part whose text, later_text, note or if_off is not a str"
    if part.later_text and part.kind != "tools":
        return "later_text on a part that is not tools"
    if not isinstance(part.kept, bool):
        return "a part whose kept is not a bool"
    most = part.most_chars
    if most is not None and (isinstance(most, bool) or not isinstance(most, int)
                             or most < 0):
        return "a part whose most_chars is not a whole number"
    return None


def _start_list_text(part: StartPart) -> bool:
    return part.kind == "text" and part.route == START_LIST and bool(part.text)


# -- counting ----------------------------------------------------------------------------


@dataclass
class _Listing:
    """One start-list entry's texts for the count, or why they are unknown."""

    name: str
    kept: str = ""
    plain: str = ""
    reason: str | None = None
    parts: tuple[StartPart, ...] = ()
    sized_at: float | None = None
    sized_elsewhere: bool = False


def start_cost(parts: StartParts, *, off: Iterable[str] = (),
               reached: bool = True) -> StartCost:
    """Count `parts` for a launch. `off` names the start list's entries whose text the
    launch goes without, as its caller gives them (the stamp in the environment is never
    read): for a package it takes away the text of both routes, never its tools or skills,
    and its row stays, with what the agent misses. `reached=False` is a launch no start
    text reaches: its start-list rows count nothing, the unknown ones too. What a package
    puts in another way (`launch`) still counts: whether the launch gets it is that
    package's preview to say. Asks no package again; changes nothing."""
    from . import listeners

    text_off = frozenset(off)
    listings = [_listing(parts, entry) for entry in parts.listed]
    now = {p.entry: p for p in _shared(parts, text_off, listings)}
    whole = {p.entry: p for p in _shared(parts, (), listings)}
    texts = [t for p in now.values() for t in (p.kept, p.plain) if t]
    used = (sum(map(len, texts)) + len(listeners.JOIN) * max(0, len(texts) - 1)
            if reached else 0)
    rows: list[StartCostRow] = []
    for one in listings:
        if one.reason is None and not (one.kept or one.plain):
            continue
        rows.append(_listed_row(parts.harness, one, now.get(one.name), whole.get(one.name),
                                is_off=one.name in text_off, reached=reached))
    on_list = {e.name for e in parts.listed}
    rank = {e.name: i for i, e in enumerate(parts.listed)}
    for name in sorted(parts.answers, key=lambda n: (rank.get(n, len(rank)), n)):
        answer = parts.answers[name]
        if answer.reason is not None:
            if name not in on_list:
                rows.append(_row(parts.harness, name, None, None, chars=None,
                                 reason=answer.reason))
            continue
        for kind in KINDS:
            for route in ROUTES:
                if kind == "text" and route == START_LIST:
                    continue
                group = [p for p in answer.parts if p.kind == kind and p.route == route
                         and (p.text or p.later_text)]
                if group:
                    rows.append(_part_row(parts, name, kind, route, group,
                                          is_off=name in text_off))
    known = [row.chars for row in rows if row.chars is not None
             and not (row.kind == "text" and row.route == START_LIST)]
    total = used + sum(known)
    later = sum(row.later_chars for row in rows)
    return StartCost(parts.harness, tuple(rows), total, rounded_tokens(total, parts.harness),
                     any(not row.is_known for row in rows), parts.room_chars, used, later,
                     rounded_tokens(later, parts.harness), parts.unlisted, reached,
                     parts.own_files)


def _listing(parts: StartParts, entry: _Listed) -> _Listing:
    from . import listeners

    name = entry.name
    if entry.kind == "file":
        text = parts.files.get(name)
        if text is None:
            return _Listing(name, reason="the file cannot be read now")
        return _Listing(name, plain=text)
    answer = parts.answers.get(name) if entry.kind == "listener" else None
    if answer is not None:
        if answer.reason is not None:
            return _Listing(name, reason=answer.reason)
        own = tuple(p for p in answer.parts if _start_list_text(p))
        return _Listing(name, kept=listeners.JOIN.join(p.text for p in own if p.kept),
                        plain=listeners.JOIN.join(p.text for p in own if not p.kept),
                        parts=own)
    size = parts.sizes.get(name)
    if size is None:
        return _Listing(name, reason=NO_SIZE)
    # Stand-in text of the recorded lengths: the count shares room by length alone.
    return _Listing(name, kept="x" * size.kept_chars, plain="x" * (size.chars - size.kept_chars),
                    sized_at=size.at,
                    sized_elsewhere=size.cwd is not None and size.cwd != parts.cwd)


def _shared(parts: StartParts, off: Iterable[str],
            listings: list[_Listing] | None = None) -> list:
    """The start list's pieces (`listeners.SharePiece`) for a launch that goes without
    `off`'s texts, shared as the start shares them; an entry whose text is unknown is
    left out. Joined with `listeners.JOIN`, they are the start's text."""
    from . import listeners

    text_off = frozenset(off)
    if listings is None:
        listings = [_listing(parts, entry) for entry in parts.listed]
    shared = [one for one in listings if one.reason is None and (one.kept or one.plain)
              and one.name not in text_off]
    return listeners.share_pieces([(one.name, one.plain or None) for one in shared],
                                  parts.room_chars,
                                  kept={one.name: one.kept for one in shared if one.kept})


def _piece_chars(piece) -> tuple[int, int]:
    """A piece's characters as the agent gets them, and before a cut, its own separator
    between kept and plain text included."""
    from . import listeners

    inner = len(listeners.JOIN) if piece.kept and piece.plain else 0
    whole_inner = len(listeners.JOIN) if piece.kept_chars and piece.plain_chars else 0
    return (len(piece.kept) + len(piece.plain) + inner,
            piece.kept_chars + piece.plain_chars + whole_inner)


def _row(harness: str, name: str, kind: str | None, route: str | None, *, chars: int | None,
         uncut_chars: int | None = None, reason: str | None = None, is_off: bool = False,
         is_cut: bool = False, whole_by_off: bool = False, later_chars: int = 0,
         most: int | None = None, note: str = "", if_off: str = NO_IF_OFF,
         sized_at: float | None = None, sized_elsewhere: bool = False) -> StartCostRow:
    """A row, its tokens rounded from its characters; known unless it has a `reason`."""
    return StartCostRow(
        name=name, kind=kind, route=route, is_known=reason is None, reason=reason,
        is_off=is_off, chars=chars, tokens=_tokens(chars, harness), uncut_chars=uncut_chars,
        is_cut=is_cut, whole_by_off=whole_by_off, later_chars=later_chars,
        later_tokens=rounded_tokens(later_chars, harness), most_chars=most,
        most_tokens=_tokens(most, harness),
        note=note, if_off=if_off, sized_at=sized_at, sized_elsewhere=sized_elsewhere)


def _listed_row(harness: str, one: _Listing, piece, whole_piece, *, is_off: bool,
                reached: bool) -> StartCostRow:
    from . import listeners

    note, if_off, most = _about(one.parts)
    if one.sized_at is not None:
        note = note or "the size of the last start"
    about = {"most": most, "note": note, "if_off": if_off, "sized_at": one.sized_at,
             "sized_elsewhere": one.sized_elsewhere}
    if one.reason is not None:
        if is_off or not reached:
            return _row(harness, one.name, "text", START_LIST, chars=0, is_off=is_off, **about)
        return _row(harness, one.name, "text", START_LIST, chars=None, reason=one.reason,
                    **about)
    inner = len(listeners.JOIN) if one.kept and one.plain else 0
    uncut = len(one.kept) + len(one.plain) + inner
    if is_off or piece is None:
        return _row(harness, one.name, "text", START_LIST, chars=0, uncut_chars=uncut,
                    is_off=is_off, **about)
    chars, _ = _piece_chars(piece)
    is_cut = chars < uncut
    was_cut = whole_piece is not None and _piece_chars(whole_piece)[0] < uncut
    if not reached:
        chars, is_cut = 0, False
    return _row(harness, one.name, "text", START_LIST, chars=chars, uncut_chars=uncut,
                is_cut=is_cut, whole_by_off=reached and was_cut and not is_cut, **about)


def _part_row(parts: StartParts, name: str, kind: str, route: str,
              group: list[StartPart], *, is_off: bool) -> StartCostRow:
    harness = parts.harness
    note, if_off, most = _about(tuple(group))
    about = {"most": most, "note": note, "if_off": if_off}
    text_chars = sum(len(p.text) for p in group)
    later_chars = sum(len(p.later_text) for p in group)
    if kind == "text":
        return _row(harness, name, kind, route, chars=0 if is_off else text_chars,
                    uncut_chars=text_chars, is_off=is_off, **about)
    if kind == "skill":
        return _row(harness, name, kind, route, chars=text_chars, uncut_chars=text_chars, **about)
    loads = _tool_loading(harness, parts.tool_search)
    if loads is None:
        why = ("Claude Code's tool search may be on or off" if harness == "claude"
               else f"turns does not know how {harness} loads tools")
        return _row(harness, name, kind, route, chars=None, reason=why, **about)
    chars, later = (text_chars, later_chars) if loads == "names" else (later_chars, 0)
    return _row(harness, name, kind, route, chars=chars, uncut_chars=chars, later_chars=later,
                **about)


def _about(group: tuple[StartPart, ...]) -> tuple[str, str, int | None]:
    """A row's note, what the agent misses without it, and its most characters (None
    unless every part gives one)."""
    notes = list(dict.fromkeys(p.note for p in group if p.note))
    misses = list(dict.fromkeys(p.if_off for p in group if p.if_off))
    most = (sum(p.most_chars for p in group)
            if group and all(p.most_chars is not None for p in group) else None)
    return "; ".join(notes), "; ".join(misses) or NO_IF_OFF, most


def _tokens(chars: int | None, harness: str) -> int | None:
    return None if chars is None else rounded_tokens(chars, harness)


def _tool_loading(harness: str, tool_search: str | None) -> str | None:
    """What of a tool counts at the start on `harness`: `names` (the definitions come
    later), `definitions` (in place of the names), or None when it is not known."""
    if harness == "codex":
        return "names"
    if harness in ("opencode", "pi"):
        return "definitions"
    if harness == "claude":
        return {TOOL_SEARCH_ON: "names", TOOL_SEARCH_OFF: "definitions"}.get(
            tool_search or "")
    return None


# -- Claude Code's tool search -----------------------------------------------------------


def claude_tool_search(env: Mapping[str, str], cwd: str,
                       settings: Mapping[str, object] | None = None) -> str:
    """Whether Claude Code's tool search is on for a launch: `TOOL_SEARCH_ON`,
    `TOOL_SEARCH_OFF` or `TOOL_SEARCH_UNKNOWN`. It reads the launch's environment `env`,
    the `env` part of Claude Code's settings files (managed, the person's, the project's
    in `cwd` and its local one) and the model in the launch's `settings`.

    Off: `ENABLE_TOOL_SEARCH` is `false`, `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS` is set
    to a true value, or the model is of the Claude 3 family or older. Unknown: a settings
    file is there and cannot be read; the environment and a settings file, or two
    settings files, give one of these variables different values; `ENABLE_TOOL_SEARCH`
    is neither `true` nor `false`; `ANTHROPIC_BASE_URL` or a variable that sends Claude
    Code to another provider is set; or the model is a haiku, or not a Claude model.
    Otherwise on; no model named is no reason for unknown. Writes nothing."""
    return _tool_search(env, cwd, settings, _SettingsReads())


def _tool_search(env: Mapping[str, str], cwd: str, settings: Mapping[str, object] | None,
                 reads: _SettingsReads) -> str:
    """`claude_tool_search`, its settings files read through `reads`."""
    found: dict[str, set[str]] = {}
    for name in _SEARCH_ENVS:
        if name in env:
            found.setdefault(name, set()).add(str(env[name]))
    for path in _settings_files(env, cwd):
        part = _env_part(reads.data(path))
        if part is False:
            return TOOL_SEARCH_UNKNOWN
        for name in _SEARCH_ENVS:
            if part is not None and name in part:
                found.setdefault(name, set()).add(part[name])
    if any(len(values) > 1 for values in found.values()):
        return TOOL_SEARCH_UNKNOWN
    value = {name: next(iter(values)) for name, values in found.items()}
    search = value.get(ENABLE_TOOL_SEARCH_ENV)
    model = (settings or {}).get("model")
    model = model.strip().lower() if isinstance(model, str) and model.strip() else None
    if search is not None and search.strip().lower() == "false":
        return TOOL_SEARCH_OFF
    if (value.get(DISABLE_BETAS_ENV) or "").strip().lower() in _TRUE:
        return TOOL_SEARCH_OFF
    if model is not None and _OLD_CLAUDE.search(model.split("[", 1)[0]):
        return TOOL_SEARCH_OFF
    if search is not None and search.strip().lower() != "true":
        return TOOL_SEARCH_UNKNOWN
    if any(value.get(name) for name in _ELSEWHERE_ENVS):
        return TOOL_SEARCH_UNKNOWN
    if model is not None:
        bare = model.split("[", 1)[0]
        if "haiku" in bare:
            return TOOL_SEARCH_UNKNOWN
        if bare not in _CLAUDE_ALIASES and not _CLAUDE.search(bare):
            return TOOL_SEARCH_UNKNOWN
    return TOOL_SEARCH_ON


def _settings_places(env: Mapping[str, str], cwd: str) -> dict[str, Path]:
    """Claude Code's settings files for a launch in `cwd`, by source: `managed`, `user`
    (the person's), `project` and `local` (the project's local one), each only where a
    path can be given. The managed one's paths are those `acp.grok.MANAGED` names, and
    `ClaudeCode/managed-settings.json` under `%ProgramFiles%` on Windows."""
    from moxi.paths import claude_home

    from .acp.grok import MANAGED

    out: dict[str, Path] = {}
    if sys.platform == "win32":
        program_files = env.get("ProgramFiles") or env.get("PROGRAMFILES")
        if program_files:
            out["managed"] = Path(program_files, *WINDOWS_MANAGED)
    elif sys.platform in MANAGED:
        out["managed"] = Path(MANAGED[sys.platform])
    try:
        out["user"] = claude_home(env) / "settings.json"
    except LookupError:
        pass
    if cwd:
        project = Path(os.path.abspath(cwd)) / ".claude"
        out["project"] = project / "settings.json"
        out["local"] = project / "settings.local.json"
    return out


def _settings_files(env: Mapping[str, str], cwd: str) -> list[Path]:
    """Claude Code's settings files for a launch in `cwd`, in `_settings_places`' order:
    the managed one, the person's, the project's and the project's local one."""
    return list(_settings_places(env, cwd).values())


def _settings_data(path: Path) -> Mapping[str, object] | None | bool:
    """A settings file's object: None when the file is not there, False when it is there
    and cannot be read as a JSON object (a folder, a pipe or a device among them: only a
    regular file is opened)."""
    try:
        if not os.path.lexists(path):
            return None
        if not stat.S_ISREG(os.stat(path).st_mode):
            return False
        with open(path, "rb") as fh:
            data = fh.read(SETTINGS_MAX_BYTES + 1)
        if len(data) > SETTINGS_MAX_BYTES:
            return False
        found = json.loads(data.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    return found if isinstance(found, dict) else False


class _SettingsReads:
    """Each settings file read once for every use in one count, whichever thread asks
    first; a second ask waits for the first and shares its answer."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._done: dict[str, Mapping[str, object] | None | bool] = {}

    def data(self, path: Path) -> Mapping[str, object] | None | bool:
        """`_settings_data` of `path`, read at most once."""
        key = str(path)
        with self._lock:
            one = self._locks.setdefault(key, threading.Lock())
        with one:
            if key not in self._done:
                self._done[key] = _settings_data(path)
            return self._done[key]


def _settings_env(path: Path) -> Mapping[str, str] | None | bool:
    """The `env` part of a settings file: None when the file is not there or has none,
    False when it is there and cannot be read."""
    return _env_part(_settings_data(path))


def _env_part(data: object) -> Mapping[str, str] | None | bool:
    """The `env` part of a settings file's object (`_settings_data`): None when there is
    no file or no part, False when the file cannot be read or the part is no object or
    gives a tool search variable a value that is no scalar."""
    if data is None:
        return None
    if not isinstance(data, dict):
        return False
    part = data.get("env")
    if part is None:
        return None
    if not isinstance(part, dict):
        return False
    out: dict[str, str] = {}
    for name, value in part.items():
        if isinstance(value, bool):
            out[name] = "true" if value else "false"
        elif isinstance(value, (str, int, float)):
            out[name] = str(value)
        elif name in _SEARCH_ENVS:
            return False
    return out


__all__ = ["GROUP", "PreviewRequest", "StartCost", "StartCostRow", "StartPart",
           "StartParts", "claude_tool_search", "rounded_tokens", "start_cost",
           "start_parts"]
