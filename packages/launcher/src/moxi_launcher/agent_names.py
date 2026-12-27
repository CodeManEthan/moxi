"""The comms name sequence of a project preset, and which names are free now.

A project preset that sets no `identity` draws its comms names from the project it names
(when projects is installed and its `project` row names one projects knows):

- first name: an `agent` project's own key, else the project's `lead`, else
  `<project key>-lead`;
- when the project lists associated agents: each associated agent in projects' order, then
  `<stem>-worker-1`, `<stem>-worker-2` and on, where `<stem>` is the first name with a
  trailing `-lead` cut;
- when the project lists no associated agents: `<stem>-helper`, then `<stem>-worker-1`,
  `<stem>-worker-2` and on;
- when the preset names no project (a folder, even one inside a project, a scratch launch,
  no place, or projects not installed): `<stem>-lead`, `<stem>-helper`, `<stem>-worker-1`
  and on, `<stem>` being the preset's own name with a trailing `-lead` cut.

The sequence never runs out. A project preset that sets `identity` has no sequence.
Without comms installed there is no sequence: the session-name template names the session
as usual.

With comms installed, a single-preset read (`next_name`, `for_preset`) asks comms through
`identity.check` in the scope the launch binds the name in (`launch_scope`: the preset's
own `scope`, else `[defaults]`'s, else the global scope): a name held by a live session is `running`, one comms
refuses otherwise (reserved, retired, or not a valid launch name) is `taken`, and one comms
lets through (`free` or `standing`) is free. A page-wide read (`snapshot`, for
`/api/agent-names`) reads comms once per call (`roster`, bounded at `COMMS_TIMEOUT_S`),
giving every project preset's sequence through one free name past the next (`next`, `then`)
and every seat preset's held/taken state. `listed` reads one project preset as the side
sheet has it, saved or not, and lists its names further: the project's own list, the
pattern's first name after it, and on through `then`. Every read also counts a name one of
the launcher's own live launches holds as `running`, even one comms calls free: a launch
made a moment ago holds its name before its wrapper binds it in comms. When comms does not
answer, every read falls back to the launcher's own live launches alone and marks the
answer `checked = False`.
"""

from __future__ import annotations

import inspect
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from moxi import store as core_store

from . import identity, live, slots, store

#: How long a single comms read waits before falling back to the launcher's live launches.
COMMS_TIMEOUT_S = 2.0
#: The states an entry of a project preset's sequence carries.
RUNNING = "running"
TAKEN = "taken"
NEXT = "next"
THEN = "then"
#: The state of a seat preset's identity when nothing holds or refuses it.
FREE = "free"
#: Where a candidate name came from.
SOURCE_LEAD = "lead"
SOURCE_ASSOCIATED = "associated"
SOURCE_PATTERN = "pattern"
#: The project kind whose own key is its first comms name.
AGENT_KIND = "agent"

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_AUTO_NAME_RE = re.compile(r"^agent-\d+$")
_UNSET = object()
_MAX_STEPS = 10_000


@dataclass(frozen=True)
class Candidate:
    """One name in a project preset's sequence and where it came from (`lead`, `associated`
    or `pattern`)."""

    name: str
    source: str


@dataclass(frozen=True)
class Entry:
    """One evaluated name in a project preset's sequence: `state` is `running`, `taken`,
    `next` or `then`, and `source` is `lead`, `associated` or `pattern`."""

    name: str
    state: str
    source: str

    def as_json(self) -> dict[str, str]:
        return {"name": self.name, "state": self.state, "source": self.source}


@dataclass(frozen=True)
class Sequence:
    """A project preset's names in order through `then` (one free name past `next`).
    `checked` is True when comms answered, False when the launcher's own live launches
    stood in."""

    entries: tuple[Entry, ...]
    next_name: str
    then_name: str
    checked: bool

    def as_json(self, preset: str) -> dict[str, Any]:
        return {"preset": preset, "next": self.next_name, "then": self.then_name,
                "names": [entry.as_json() for entry in self.entries]}


@dataclass(frozen=True)
class Listed:
    """A project preset's names as the side sheet lists them (a `Sequence` that runs on
    past `then` to the end of the project's own list and the pattern's first name after
    it). `project` is the key of the project the names come from, None when the preset
    names none or projects doesn't know the one it names."""

    project: str | None
    sequence: Sequence

    def as_json(self) -> dict[str, Any]:
        seq = self.sequence
        return {"project": self.project, "next": seq.next_name, "then": seq.then_name,
                "names": [entry.as_json() for entry in seq.entries]}


@dataclass(frozen=True)
class SeatState:
    """A seat preset that sets `identity`, and whether a live session holds that name
    (`running`), comms refuses it otherwise (`taken`), or it is `free`."""

    preset: str
    identity: str
    state: str

    def as_json(self) -> dict[str, str]:
        return {"preset": self.preset, "identity": self.identity, "state": self.state}


@dataclass(frozen=True)
class Snapshot:
    """All project presets' sequences and all seat presets' held states, from one comms
    read. `comms` is False without comms installed, when `projects` and `seats` are empty."""

    comms: bool
    checked: bool
    projects: tuple[tuple[str, Sequence], ...]
    seats: tuple[SeatState, ...]


def stem_of(name: str) -> str:
    """The stem a pattern builds `-helper` and `-worker-N` on: `name` with a trailing
    `-lead` cut, keeping `name` whole if cutting would leave it empty."""
    cut = name[:-5] if name.endswith("-lead") else name
    return cut or name


def has_sequence(preset: Any) -> bool:
    """Whether `preset` has an agent name sequence: a project preset that sets no
    `identity` and whose `harness` row, when it sets one, carries a comms identity on the
    target its `target` row sets (`catalog.names_by`), or, when it sets none, on some
    target of that harness (`catalog.named_on`). A launch on a target that takes no name
    fills none whatever this says (`presets.resolve`)."""
    from . import catalog

    if getattr(preset, "kind", None) != "project" or preset.values.get("identity"):
        return False
    harness = preset.values.get("harness")
    if not harness:
        return True
    target = preset.values.get("target")
    if target:
        return catalog.names_by(harness, target) != "none"
    return bool(catalog.named_on(harness))


def candidates(preset: Any, project: Any | None = None) -> Iterator[Candidate]:
    """The infinite sequence of comms names for a project preset, in order. Yields nothing
    for a seat preset or a project preset that sets `identity`."""
    if not has_sequence(preset):
        return
    seen: set[str] = set()
    if project is not None:
        if getattr(project, "kind", None) == AGENT_KIND:
            first, first_source = str(project.key), SOURCE_LEAD
        elif getattr(project, "lead", None):
            first, first_source = str(project.lead), SOURCE_LEAD
        else:
            first, first_source = f"{project.key}-lead", SOURCE_PATTERN
        stem = stem_of(first)
        seen.add(first)
        yield Candidate(first, first_source)
        raw_associated = getattr(project, "associated", None) or ()
        associated = [str(item) for item in raw_associated if item and str(item) not in seen]
        if associated:
            for name in associated:
                if name not in seen:
                    seen.add(name)
                    yield Candidate(name, SOURCE_ASSOCIATED)
        else:
            helper = f"{stem}-helper"
            if helper not in seen:
                seen.add(helper)
                yield Candidate(helper, SOURCE_PATTERN)
    else:
        stem = stem_of(str(preset.name))
        first = f"{stem}-lead"
        seen.add(first)
        yield Candidate(first, SOURCE_PATTERN)
        helper = f"{stem}-helper"
        if helper not in seen:
            seen.add(helper)
            yield Candidate(helper, SOURCE_PATTERN)
    worker = 1
    while True:
        name = f"{stem}-worker-{worker}"
        worker += 1
        if name not in seen:
            seen.add(name)
            yield Candidate(name, SOURCE_PATTERN)


def sequence_key(preset: Any, project: Any | None) -> str:
    """The key of the sequence `candidates(preset, project)` walks: `project:<key>` when
    the names come from `project`, else `preset:<stem>`, `<stem>` being the preset's own
    name with a trailing `-lead` cut (`stem_of`). Two launches whose names come from one
    key draw from one sequence."""
    if project is not None:
        return f"project:{project.key}"
    return f"preset:{stem_of(str(preset.name))}"


def named_project(preset: Any, available: Callable[[str], bool] | None = None
                  ) -> Any | None:
    """The project a project preset's names come from when no project is given: the one
    its `project` row names, read from projects, or None when it names none, projects is
    absent, or the project can't be read (`next_name`'s own reading)."""
    return _project_for_preset(preset, _avail(available))


def launch_scope(preset: Any, defaults: Mapping[str, object] | None = None) -> str | None:
    """The comms scope a launch of `preset` binds its name in: the preset's own `scope`,
    else `[defaults]`'s, None for the global scope. A scope typed for one launch is the
    caller's to pass instead."""
    values = getattr(preset, "values", {}) or {}
    raw = values.get("scope") if "scope" in values else (defaults or {}).get("scope")
    return str(raw) if isinstance(raw, str) and raw not in ("", "global") else None


def _qualified(name: str, scope: str | None) -> str:
    """`name` with its scope, bare when the scope is empty or `global`."""
    if "@" in name:
        bare, _, given = name.partition("@")
        return bare if given in ("", "global") else name
    return name if scope in (None, "", "global") else f"{name}@{scope}"


def running_identities(*, env: Mapping[str, str] | None = None,
                       read_only_log: bool = False) -> frozenset[str]:
    """The qualified comms names held by this launcher's live launches now (bare for global
    scope), from the few columns of each launch that may run (`store.candidates`), no row
    read whole. Empty when there is no launch log or it cannot be read. With
    `read_only_log`, the log is read at its current schema version."""
    if not store.path(env).exists():
        return frozenset()
    try:
        conn = store.connect(env=env, create=False, read_only=read_only_log)
    except (core_store.StoreError, OSError):
        return frozenset()
    try:
        named = [one for one in store.candidates(conn, include_child=False) if one.identity]
        is_alive = live.alive_now()
        return frozenset(_qualified(str(one.identity), one.scope or None)
                         for one in named if is_alive(one))
    except (core_store.StoreError, OSError):
        return frozenset()
    finally:
        conn.close()


def _avail(available: Callable[[str], bool] | None) -> Callable[[str], bool]:
    return slots.links if available is None else available


def _resolve_comms(comms: Any, avail: Callable[[str], bool]) -> Any | None:
    if comms is not _UNSET:
        return comms
    if not avail("comms"):
        return None
    from . import presets

    return presets.comms_api()


def _project_for_preset(preset: Any, avail: Callable[[str], bool],
                        projects_by_key: Mapping[str, Any] | None = None,
                        projects_api: Any = _UNSET) -> Any | None:
    """The project a project preset names in its `project` row, or None when it names
    none, projects is absent, or the project can't be read. A preset's `cwd` never gives
    it a project's names, even inside a project's folder."""
    if not avail("projects"):
        return None
    values = getattr(preset, "values", {}) or {}
    key = values.get("project")
    if not key:
        return None
    if projects_by_key is not None:
        return projects_by_key.get(str(key).casefold())
    if projects_api is _UNSET:
        from . import presets

        try:
            projects_api = presets.projects_api("this", avail)
        except Exception:  # noqa: BLE001  (projects unavailable: fall back to stem)
            return None
    if projects_api is None:
        return None
    try:
        return projects_api.get(str(key))
    except Exception:  # noqa: BLE001  (unknown or unreadable project: fall back to stem)
        return None


def _comms_state(name: str, scope: str | None, comms: Any, *,
                 timeout_s: float) -> str | None:
    """`FREE`, `RUNNING`, `TAKEN` from `identity.check`, or None when comms did not
    answer."""
    try:
        refused = identity.check(name, scope, comms, timeout_s=timeout_s)
    except Exception:  # noqa: BLE001  (comms failed to answer: fall back)
        return None
    if refused is None:
        return FREE
    if isinstance(refused, identity.IdentityTaken):
        return RUNNING if refused.state == "held" else TAKEN
    if isinstance(refused, identity.IdentityRefused):
        return TAKEN
    if isinstance(refused, (identity.CommsOffline, identity.CommsUnanswered)):
        return None
    return TAKEN


def _walk_next(preset: Any, project: Any | None,
               classify: Callable[[str], str | None]) -> tuple[str | None, bool]:
    """Walk `candidates(preset, project)` until `classify` answers `FREE`. Returns
    `(name, True)` on a match, `(None, False)` if `classify` returned None (comms did not
    answer)."""
    for step, cand in enumerate(candidates(preset, project)):
        if step >= _MAX_STEPS:
            return None, False
        state = classify(cand.name)
        if state is None:
            return None, False
        if state == FREE:
            return cand.name, True
    return None, False


def _walk_sequence(preset: Any, project: Any | None,
                   classify: Callable[[str], str | None], *,
                   checked: bool) -> Sequence | None:
    """Walk `candidates(preset, project)` through one free name past `next` (`then`).
    Returns None if `classify` returns None (comms did not answer) or the preset has no
    sequence."""
    entries: list[Entry] = []
    next_found: str | None = None
    for step, cand in enumerate(candidates(preset, project)):
        if step >= _MAX_STEPS:
            return None
        state = classify(cand.name)
        if state is None:
            return None
        if state == FREE:
            if next_found is None:
                next_found = cand.name
                entries.append(Entry(cand.name, NEXT, cand.source))
            else:
                entries.append(Entry(cand.name, THEN, cand.source))
                return Sequence(tuple(entries), next_found, cand.name, checked=checked)
        else:
            entries.append(Entry(cand.name, state, cand.source))
    return None


def _walk_listed(preset: Any, project: Any | None,
                 classify: Callable[[str], str | None], *,
                 checked: bool) -> Sequence | None:
    """Walk `candidates(preset, project)` through `then` and on to the first pattern name
    after the first name and the project's associated agents. A free name past `then` is
    `free`. Returns None if `classify` returns None or the preset has no sequence."""
    entries: list[Entry] = []
    next_found: str | None = None
    then_found: str | None = None
    past_list = False
    for step, cand in enumerate(candidates(preset, project)):
        if step >= _MAX_STEPS:
            return None
        state = classify(cand.name)
        if state is None:
            return None
        if state == FREE and next_found is None:
            next_found, state = cand.name, NEXT
        elif state == FREE and then_found is None:
            then_found, state = cand.name, THEN
        entries.append(Entry(cand.name, state, cand.source))
        past_list = past_list or (step > 0 and cand.source == SOURCE_PATTERN)
        if next_found is not None and then_found is not None and past_list:
            return Sequence(tuple(entries), next_found, then_found, checked=checked)
    return None


def _fallback_classify(held: frozenset[str],
                       scope: str | None = None) -> Callable[[str], str]:
    def classify(name: str) -> str:
        return RUNNING if _qualified(name, scope) in held else FREE

    return classify


def _with_own_launches(classify: Callable[[str], str | None],
                       ours: Callable[[str], str]) -> Callable[[str], str | None]:
    """`classify` (comms' answer), with a name it calls free counted `running` when `ours`
    (the launcher's own live launches) holds it: a launch made a moment ago holds its name
    before its wrapper binds it in comms."""
    def classify_both(name: str) -> str | None:
        state = classify(name)
        return RUNNING if state == FREE and ours(name) == RUNNING else state

    return classify_both


def next_name(preset: Any, *, project: Any | None = _UNSET,
              env: Mapping[str, str] | None = None,
              available: Callable[[str], bool] | None = None,
              comms: Any = _UNSET,
              running: Iterable[str] | None = None,
              read_only_log: bool = False,
              scope: str | None = None,
              timeout_s: float = COMMS_TIMEOUT_S) -> tuple[str | None, bool]:
    """The next free comms name for a project preset, and whether comms answered.

    Each name is checked in `scope` (None for the global scope), the scope the launch
    binds it in. Returns `(None, False)` when `preset` has no sequence (seat preset, or
    project preset that sets `identity`) or when comms is not installed. A name the
    launcher's own live launches hold (`running`, else read from the launch log) is never
    free, even when comms calls it free. When comms does not answer, those launches alone
    decide, with `checked = False`. With `read_only_log`, the launch log is read at its
    current schema version."""
    if not has_sequence(preset):
        return None, False
    avail = _avail(available)
    comms_mod = _resolve_comms(comms, avail)
    if comms_mod is None:
        return None, False
    resolved_project = (_project_for_preset(preset, avail) if project is _UNSET
                        else project)
    held = (frozenset(running) if running is not None
            else running_identities(env=env, read_only_log=read_only_log))
    ours = _fallback_classify(held, scope)
    if identity.asks(comms_mod):
        found, ok = _walk_next(preset, resolved_project, _with_own_launches(
            lambda name: _comms_state(name, scope, comms_mod, timeout_s=timeout_s), ours))
        if ok:
            return found, True
    found, _ = _walk_next(preset, resolved_project, ours)
    return found, False


def for_preset(preset: Any, *, project: Any | None = _UNSET,
               env: Mapping[str, str] | None = None,
               available: Callable[[str], bool] | None = None,
               comms: Any = _UNSET,
               running: Iterable[str] | None = None,
               scope: str | None = None,
               timeout_s: float = COMMS_TIMEOUT_S) -> Sequence | None:
    """One project preset's sequence in order through one free name past `next` (`then`).

    Each name is checked in `scope` (None for the global scope). Returns None when
    `preset` has no sequence or comms is not installed. A name the launcher's own live
    launches hold is `running` even when comms calls it free, as `next_name` counts it.
    Falls back to those launches alone with `checked = False` when comms does not
    answer."""
    if not has_sequence(preset):
        return None
    avail = _avail(available)
    comms_mod = _resolve_comms(comms, avail)
    if comms_mod is None:
        return None
    resolved_project = (_project_for_preset(preset, avail) if project is _UNSET
                        else project)
    held = (frozenset(running) if running is not None
            else running_identities(env=env))
    ours = _fallback_classify(held, scope)
    if identity.asks(comms_mod):
        seq = _walk_sequence(preset, resolved_project, _with_own_launches(
            lambda name: _comms_state(name, scope, comms_mod, timeout_s=timeout_s), ours),
            checked=True)
        if seq is not None:
            return seq
    return _walk_sequence(preset, resolved_project, ours, checked=False)


def _takes_timeout(call: Any) -> bool:
    try:
        params = inspect.signature(call).parameters
    except (TypeError, ValueError):
        return False
    return ("timeout_s" in params
            or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()))


def _roster_sets(comms_mod: Any, *,
                 timeout_s: float) -> tuple[frozenset[str], frozenset[str]] | None:
    """`(bound_qualified, reserved_qualified)` from one `comms.roster` call bounded at
    `timeout_s`, or None when comms doesn't answer or offers no `roster`."""
    roster_call = getattr(comms_mod, "roster", None)
    if roster_call is None:
        return None
    try:
        got = (roster_call(timeout_s=timeout_s) if _takes_timeout(roster_call)
               else roster_call())
    except Exception:  # noqa: BLE001  (comms down or timed out: fall back)
        return None
    bound: set[str] = set()
    for agent in getattr(got, "bound", None) or ():
        qualified = getattr(agent, "qualified", None)
        if qualified:
            bound.add(_qualified(str(qualified), None))
        elif getattr(agent, "name", None):
            bound.add(_qualified(str(agent.name), getattr(agent, "scope", None)))
    reserved: set[str] = set()
    send_only = getattr(comms_mod, "SEND_ONLY", "send-only")
    for row in getattr(got, "standing", None) or ():
        is_reserved = (getattr(row, "kind", None) == send_only
                       or getattr(row, "module", None) is not None
                       or getattr(row, "holder", None) is not None)
        if not is_reserved:
            continue
        qualified = getattr(row, "qualified", None)
        if qualified:
            reserved.add(_qualified(str(qualified), None))
        elif getattr(row, "name", None):
            reserved.add(_qualified(str(row.name), getattr(row, "scope", None)))
    return frozenset(bound), frozenset(reserved)


def _valid_launch_name(name: str, comms_mod: Any) -> bool:
    """Whether `name` (qualified or bare) is a name a launch can claim in comms."""
    bare, sep, scope = name.partition("@")
    name_re = getattr(comms_mod, "NAME_RE", None) or _NAME_RE
    if not name_re.match(bare):
        return False
    if sep and scope != "global" and not name_re.match(scope):
        return False
    return _AUTO_NAME_RE.match(bare) is None


def _load_projects(avail: Callable[[str], bool]) -> tuple[dict[str, Any] | None, Any]:
    """Load projects' API and index every project by casefolded key once, if projects is
    available; `(None, None)` when absent or unreadable."""
    if not avail("projects"):
        return None, None
    from . import presets

    try:
        projects_api = presets.projects_api("this", avail)
        listed = projects_api.list_projects()
        return {str(p.key).casefold(): p for p in listed}, projects_api
    except Exception:  # noqa: BLE001  (projects unavailable or unreadable: fall back)
        return None, None


def _classifier(comms_mod: Any, *, env: Mapping[str, str] | None,
                running: Iterable[str] | None,
                timeout_s: float) -> tuple[Callable[[str], str | None], bool]:
    """How one read classifies qualified names, and whether comms answers it: from one
    `comms.roster` call, else (a comms without `roster`) from `identity.check` within the
    one budget, else from the launcher's own live launches. Where comms answers, a name
    the launcher's own live launches hold is `running` even when comms calls it free. A
    classifier that returns None means comms stopped answering part way."""
    held = (frozenset(running) if running is not None
            else running_identities(env=env))
    ours = _fallback_classify(held)
    roster_info = _roster_sets(comms_mod, timeout_s=timeout_s)
    if roster_info is not None:
        bound, reserved = roster_info

        def _classify_from_roster(qualified: str) -> str:
            if not _valid_launch_name(qualified, comms_mod):
                return TAKEN
            if qualified in bound:
                return RUNNING
            if qualified in reserved:
                return TAKEN
            return FREE

        return _with_own_launches(_classify_from_roster, ours), True
    if getattr(comms_mod, "roster", None) is None and identity.asks(comms_mod):
        deadline = time.monotonic() + timeout_s
        cache: dict[str, str | None] = {}

        def _classify_checked(qualified: str) -> str | None:
            if qualified in cache:
                return cache[qualified]
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            bare, sep, scope = qualified.partition("@")
            state = _comms_state(bare, scope if sep else None, comms_mod,
                                 timeout_s=left)
            cache[qualified] = state
            return state

        return _with_own_launches(_classify_checked, ours), True
    return ours, False


def listed(found: Any | None, *, project: str | None, name: str | None,
           env: Mapping[str, str] | None = None,
           available: Callable[[str], bool] | None = None,
           comms: Any = _UNSET,
           running: Iterable[str] | None = None,
           timeout_s: float = COMMS_TIMEOUT_S) -> Listed | None:
    """The names of a project preset as the side sheet has it, saved or not, reading
    comms at most once: its first name and the project's associated agents, the
    pattern's first name after them, and on through `then`. The preset is the saved
    project preset `name` (from `found`) naming `project` in place of its own; else a
    new one called `name`, or `project` when `name` is empty, that names `project`. An
    empty `project` names none. Returns None without comms installed, with neither
    given, or when the saved preset sets `identity`."""
    key = (project or "").strip()
    own = (name or "").strip()
    if not key and not own:
        return None
    avail = _avail(available)
    comms_mod = _resolve_comms(comms, avail)
    if comms_mod is None:
        return None
    saved = getattr(found, "projects", {}).get(own) if found is not None and own else None
    values = {k: v for k, v in (saved.values if saved is not None else {}).items()
              if k != "project"}
    if key:
        values["project"] = key
    from . import presets

    preset = presets.Preset(kind="project", name=own or key, values=values)
    if not has_sequence(preset):
        return None
    the_project = _project_for_preset(preset, avail)
    scope = launch_scope(preset, getattr(found, "defaults", None) or {})
    classify, checked = _classifier(comms_mod, env=env, running=running,
                                    timeout_s=timeout_s)
    seq = _walk_listed(preset, the_project,
                       lambda each: classify(_qualified(each, scope)), checked=checked)
    if seq is None:
        held = (frozenset(running) if running is not None
                else running_identities(env=env))
        seq = _walk_listed(preset, the_project, _fallback_classify(held, scope),
                           checked=False)
    if seq is None:
        return None
    return Listed(project=None if the_project is None else str(the_project.key),
                  sequence=seq)


def snapshot(found: Any, *, env: Mapping[str, str] | None = None,
             available: Callable[[str], bool] | None = None,
             comms: Any = _UNSET,
             running: Iterable[str] | None = None,
             timeout_s: float = COMMS_TIMEOUT_S) -> Snapshot:
    """Every project preset's sequence and every seat preset's held state, reading comms
    at most once (bounded at `timeout_s`), each name in the scope its launch binds it in
    (`launch_scope`). Without comms installed, returns no names."""
    avail = _avail(available)
    comms_mod = _resolve_comms(comms, avail)
    if comms_mod is None:
        return Snapshot(comms=False, checked=False, projects=(), seats=())

    classify, checked = _classifier(comms_mod, env=env, running=running,
                                    timeout_s=timeout_s)

    projects_by_key, projects_api = _load_projects(avail)
    defaults = getattr(found, "defaults", None) or {}

    def _build(cls_global: Callable[[str], str | None],
               cls_seat: Callable[[str], str | None],
               *, is_checked: bool) -> Snapshot | None:
        proj_out: list[tuple[str, Sequence]] = []
        for preset_name in sorted(found.projects):
            preset = found.projects[preset_name]
            if not has_sequence(preset):
                continue
            project = _project_for_preset(preset, avail, projects_by_key, projects_api)
            scope = launch_scope(preset, defaults)
            seq = _walk_sequence(preset, project,
                                 lambda name, scope=scope: cls_global(_qualified(name, scope)),
                                 checked=is_checked)
            if seq is None:
                return None
            proj_out.append((preset.name, seq))
        seat_out: list[SeatState] = []
        for preset_name in sorted(found.seats):
            seat = found.seats[preset_name]
            raw = seat.values.get("identity")
            if not isinstance(raw, str) or not raw:
                continue
            qualified = _qualified(raw, launch_scope(seat, defaults))
            state = cls_seat(qualified)
            if state is None:
                return None
            seat_out.append(SeatState(preset=seat.name, identity=qualified, state=state))
        return Snapshot(comms=True, checked=is_checked,
                        projects=tuple(proj_out), seats=tuple(seat_out))

    built = _build(classify, classify, is_checked=checked)
    if built is not None:
        return built
    held = (frozenset(running) if running is not None
            else running_identities(env=env))
    fallback = _fallback_classify(held)
    built = _build(fallback, fallback, is_checked=False)
    assert built is not None
    return built


__all__ = ["AGENT_KIND", "COMMS_TIMEOUT_S", "FREE", "NEXT", "RUNNING", "SOURCE_ASSOCIATED",
           "SOURCE_LEAD", "SOURCE_PATTERN", "TAKEN", "THEN", "Candidate", "Entry", "Listed",
           "SeatState", "Sequence", "Snapshot", "candidates", "for_preset", "has_sequence",
           "launch_scope", "listed", "named_project", "next_name", "running_identities",
           "sequence_key", "snapshot", "stem_of"]
