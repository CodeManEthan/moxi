"""A launch's start count for the page: `GET /api/start-texts` and `POST /api/start-count`.

turns counts (`start_count`, over turns' `startcost`); these routes hand its figures and
words on as the command line has them (`start_count.json_fields`, `start_count.about`) and
add up and round nothing of their own. No answer and no log line holds a start text.
Counting changes nothing: it starts no program, writes no file, makes no launch row and
binds no name. What isn't known is null, never 0.

`GET /api/start-texts` names what a launch's switches can take away, and asks no package:
`names`, the entries of turns' start plan (`start_plan`'s `entries`, for
`start_text.PLAN_HARNESS`), in order, each with its `label` and, where it has no switch,
why (`fixed`); and `off`, what `[defaults]` leaves out (`start_text.names`). With turns
absent or older than `start_count.TURNS_INTERFACE`, `names` is empty.

`POST /api/start-count` counts a launch not saved yet, `launch` as `/api/preview` takes
it:

1. With `own_folder`, `launch.values.identity` names a folder of its own that may not be
   there yet: it is a preset's name (`presets._NAME`) or refused, and the launch's `cwd`
   is that name in projects' agents folder (`new_agent.projects`), made by nothing here.
2. The request (`pagehandlers.launch_request`), its place (`job.placed`), the composition
   (`api.preview`) and the count (`api.start_count`). A launch no layer names a place for
   (`job.NoPlace`) is counted in the home folder, with `is_home` true. `api.check` is not
   asked: it refuses a folder that isn't there yet.
3. Each count is kept in this process's memory under a random id (`count`), with the
   `launch` and `own_folder` it was asked for, `KEEP_S` from the asking, at most
   `KEPT_MAX`, the oldest dropped first; a count with a problem is not kept. A body whose
   `count` is kept and whose `launch` and `own_folder` are the same counts again with its
   `off` (`start_count.Asked.counted`) and asks no package; any other is asked anew and
   gets a new id, so an id lost to time or a restart is no error.

`off` left out counts the launch's own list. Whatever `off` holds, the texts the launch's
project leaves out stay off, and their rows have no switch: each row's `fixed` names the
project (`FROM_PROJECT`). A refusal on the way (`pagehandlers.REFUSALS`) is `why`
`refused` with its problem as `detail`; anything else is `failed`, logged by its type. A
row's `fixed` says why it has no switch (`ALWAYS`, `NO_SWITCH_YET`, `NO_SWITCH_HERE`,
`WITH_ABOVE`, `FROM_PROJECT`): each name has one switch, on its first row that is text or
of no known kind, whose `key` is the name. A row of start-list text on a launch no start
text reaches is locked, its tokens null. The kept counts hold the page server awake only
while a call runs (`call.busy`).
"""

from __future__ import annotations

import collections
import copy
import os
import secrets
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from moxi import modules
from moxi import names as module_names

from . import api, catalog, job, new_agent, pagehandlers, presets, start_count, start_text

#: How long a count is kept from its asking, in seconds, and the most counts kept.
KEEP_S = 600.0
KEPT_MAX = 8
#: Why a row has no switch.
ALWAYS = "always there"
NO_SWITCH_YET = "no switch yet"
NO_SWITCH_HERE = "no switch here"
WITH_ABOVE = "with the switch above"
#: Why a text the launch's project leaves out has no switch: a launch can't bring it back.
FROM_PROJECT = "left out by project {key}"
#: turns' scopes of an instruction file of the person's own (its `own_files`).
EVERY_PROJECT = "every-project"
THIS_DIR = "this-folder"
#: The most reasons `own` gives one to a line; the rest are counted.
REASONS_SHOWN = 5
#: The `why` of an answer that has no count, beside `refused` and `failed`.
WHY_NO_TURNS = "no-turns"
WHY_OLD_TURNS = "old-turns"
WHY_REFUSED = "refused"
WHY_FAILED = "failed"


class OwnFolderName(catalog.Refused):
    """A folder of its own asked for under an identity that can't name a folder."""

    code = new_agent.BAD_NAME


# -- words ------------------------------------------------------------------------------------


def label(name: str, kind: str | None = None) -> str:
    """What the page calls a start text: a module's name with its first letter capital,
    its tools `<Name>' tools`; a file or a `run:` entry as the list writes it."""
    shown = name[:1].upper() + name[1:] if module_names.is_module_name(name) else name
    if kind == "tools":
        return f"{shown}' tools" if shown.endswith("s") else f"{shown}'s tools"
    return shown


def _fixed_name(name: str) -> str | None:
    from .children import START_ENTRY

    return ALWAYS if name == START_ENTRY else None


# -- GET /api/start-texts -----------------------------------------------------------------------


def _texts(**answer: Any) -> dict[str, Any]:
    return {"state": "up", "detail": None, "why": None, "names": [], "off": [], **answer}


def _turns() -> tuple[Any | None, str | None, str | None]:
    """turns' API at `start_count.TURNS_INTERFACE`, else None with the `why` and the
    sentence."""
    plain = modules.load("turns")
    if not plain.ok and plain.state == modules.ABSENT:
        return None, WHY_NO_TURNS, start_count.NO_TURNS
    found = modules.load("turns", interface=start_count.TURNS_INTERFACE)
    if not found.ok or found.api is None:
        return None, WHY_OLD_TURNS, start_count.OLD_TURNS
    return found.api, None, None


def start_texts_now() -> dict[str, Any]:
    """`/api/start-texts`' answer. Asks no package's start preview."""
    off = list(start_text.names(presets.layered(presets.Request(), some_target=True).values))
    turns, why, detail = _turns()
    if turns is None:
        return _texts(state="error", detail=detail, why=why, off=off)
    plan = turns.start_plan(start_text.PLAN_HARNESS)
    listed = [{"name": entry.name, "label": label(entry.name), "fixed": _fixed_name(entry.name)}
              for entry in plan.entries]
    return _texts(names=listed, off=off)


def read_start_texts(call: Any) -> dict[str, Any]:
    """`GET /api/start-texts`: the start texts a launch's switches can take away, and what
    `[defaults]` leaves out."""
    with call.busy("read"):
        try:
            return start_texts_now()
        except pagehandlers.REFUSALS as exc:
            return _texts(state="error", detail=str(pagehandlers._refusal(exc)["problem"]),
                          why=WHY_FAILED)
        except Exception as exc:
            pagehandlers._log_once(exc, "reading the start texts failed", with_traceback=False)
            return _texts(state="error", detail=pagehandlers.UNEXPECTED.format(
                type(exc).__name__), why=WHY_FAILED)


# -- the kept counts ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Kept:
    """One count kept: what the packages said, what it was asked for, when, and what the
    answer needs of the launch."""

    asked: start_count.Asked
    launch: Mapping[str, Any]
    in_own_dir: bool
    asked_at: float
    harness: str
    is_home: bool
    cwd: str
    home: str | None


_kept: collections.OrderedDict[str, _Kept] = collections.OrderedDict()
_kept_lock = threading.Lock()


def _drop_old(now: float) -> None:
    """Drop the counts kept past `KEEP_S`; the lock is held."""
    for one in [key for key, kept in _kept.items() if now - kept.asked_at >= KEEP_S]:
        del _kept[one]


def _kept_for(count: str | None, launch: Mapping[str, Any], *,
              in_own_dir: bool) -> _Kept | None:
    """The count kept under `count` when it was asked for `launch` and `own_folder`."""
    if not count:
        return None
    with _kept_lock:
        _drop_old(time.monotonic())
        kept = _kept.get(count)
    if kept is None or kept.launch != launch or kept.in_own_dir != in_own_dir:
        return None
    return kept


def _keep(kept: _Kept) -> str:
    """Keep `kept` under a new id and give the id."""
    count = secrets.token_urlsafe(18)
    with _kept_lock:
        _drop_old(time.monotonic())
        _kept[count] = kept
        while len(_kept) > KEPT_MAX:
            _kept.popitem(last=False)
    return count


# -- POST /api/start-count ----------------------------------------------------------------------


def _counted(**answer: Any) -> dict[str, Any]:
    empty = {"state": "up", "detail": None, "why": None, "count": None, "harness_name": None,
             "is_home": False, "reached": None, "total_tokens": None, "at_least": None,
             "used_tokens": None, "room_tokens": None, "rows": [], "unlisted": [],
             "own": None, "estimate": start_count.ESTIMATE, "not_counted": None}
    return {**empty, **answer}


def _why_of(problem: str) -> str:
    if problem == start_count.NO_TURNS:
        return WHY_NO_TURNS
    if problem == start_count.OLD_TURNS:
        return WHY_OLD_TURNS
    return WHY_FAILED


def _in_own_dir(launch: Mapping[str, Any]) -> dict[str, Any]:
    """`launch` started in a folder of its own: its identity's name in projects' agents
    folder, which may not be there. Makes nothing."""
    values = dict(launch.get("values") or {})
    identity = values.get("identity")
    if not isinstance(identity, str) or presets._NAME.fullmatch(identity) is None:
        raise OwnFolderName(
            "identity", "an agent with a folder of its own needs a name that can name that "
                        "folder", "use letters, digits, '.', '_' and '-', starting with a "
                                  "letter or a digit")
    found = new_agent.projects()
    if found is None:
        raise new_agent.AgentNotMade(new_agent.NO_PROJECTS, new_agent.NO_PROJECTS_HINT)
    place = found.agents_dir()
    where = place.path if isinstance(place.path, str) and place.path else None
    if where is None:
        raise new_agent.AgentNotMade(str(place.reason or "No agents folder is set."),
                                     place.fix)
    values["cwd"] = os.path.join(where, identity)
    leave_out = [name for name in launch.get("leave_out") or () if name != "cwd"]
    return {**launch, "values": values, "leave_out": leave_out}


def _asked(launch: Mapping[str, Any], *, in_own_dir: bool) -> _Kept:
    """Ask the packages about `launch`. Raises a refusal on the way."""
    body = _in_own_dir(launch) if in_own_dir else dict(launch)
    request, _ = pagehandlers.launch_request(body, str(uuid.uuid4()))
    is_home = False
    try:
        job.placed(request, read_only_log=True)
    except job.NoPlace:
        request = replace(request, cwd=pagehandlers._home())
        is_home = True
    composition = api.preview(request, read_only_log=True)
    asked = api.start_count(request, composition)
    env = api.child_env(request, composition)
    cwd = str(getattr(asked.parts, "cwd", "") or "")
    return _Kept(asked=asked, launch=launch, in_own_dir=in_own_dir,
                 asked_at=time.monotonic(), harness=composition.harness, is_home=is_home,
                 cwd=cwd, home=start_count._home(env))


def _rows(cost: Any, tokens: Any, *, project_off: Sequence[str] = (),
          project_key: str | None = None) -> list[dict[str, Any]]:
    """The count's rows for the page, in turns' order. A name the launch's project leaves
    out (`project_off`) has no switch: its row's `fixed` is `FROM_PROJECT`."""
    from .children import START_ENTRY

    switched: set[int] = set()
    seen: set[str] = set()
    for at, row in enumerate(cost.rows):
        if row.kind in ("text", None) and row.name not in seen:
            seen.add(row.name)
            switched.add(at)
    out = []
    for at, row in enumerate(cost.rows):
        if row.name == START_ENTRY:
            fixed = ALWAYS
        elif row.kind == "skill":
            fixed = NO_SWITCH_YET
        elif row.kind == "tools":
            fixed = NO_SWITCH_HERE
        elif at not in switched:
            fixed = WITH_ABOVE
        elif row.name in project_off:
            fixed = FROM_PROJECT.format(key=project_key or "?")
        else:
            fixed = None
        is_locked = (not cost.reached and row.kind == "text"
                     and row.route == "start-list")
        out.append({
            "key": row.name if at in switched
            else f"{row.name}/{row.kind or ''}/{row.route or ''}",
            "name": row.name, "label": label(row.name, row.kind), "kind": row.kind,
            "tokens": None if is_locked else row.tokens, "is_off": bool(row.is_off),
            "is_locked": is_locked, "about": "" if is_locked else start_count.about(row, tokens),
            "fixed": fixed})
    return out


def _own(own: Any, tokens: Any, *, cwd: str, home: str | None) -> dict[str, Any]:
    """The instruction files of the person's own, for the page (`OwnFiles`)."""
    if not own.is_known:
        return {"is_known": False, "total_tokens": None, "at_least": bool(own.at_least),
                "every_project_tokens": None, "this_folder_tokens": None,
                "reasons": [own.reason] if own.reason else []}

    def scope_tokens(scope: str) -> int:
        return tokens(sum(one.chars for one in own.files
                          if one.scope == scope and one.chars is not None))

    reasons = [own.reason] if own.reason and not own.files else []
    reasons += list(own.gaps)
    for one in own.files:
        shown = start_count._shown_path(one.path, cwd=cwd, home=home)
        if one.chars is None:
            reasons.append(f"{shown}: {one.reason or 'not known'}")
        elif one.needs_approval:
            reasons.append(f"{shown}: once you allow it")
    if len(reasons) > REASONS_SHOWN:
        reasons = [*reasons[:REASONS_SHOWN], f"and {len(reasons) - REASONS_SHOWN} more"]
    return {"is_known": True, "total_tokens": own.total_tokens,
            "at_least": bool(own.at_least),
            "every_project_tokens": scope_tokens(EVERY_PROJECT),
            "this_folder_tokens": scope_tokens(THIS_DIR), "reasons": reasons}


def _answer(kept: _Kept, off: Sequence[str] | None) -> dict[str, Any]:
    """The answer of `kept` counted with `off`, before an id is assigned."""
    shown = pagehandlers.harness_name(kept.harness)
    said = {"harness_name": shown, "is_home": kept.is_home,
            "not_counted": start_count.not_counted(shown)}
    cost, problem = kept.asked.counted(off)
    if cost is None:
        return _counted(state="error", detail=problem, why=_why_of(problem or ""), **said)
    tokens = start_count._tokens(cost.harness)
    return _counted(
        reached=bool(cost.reached), total_tokens=cost.total_tokens,
        at_least=bool(cost.at_least), used_tokens=tokens(cost.used_chars),
        room_tokens=tokens(cost.room_chars),
        rows=_rows(cost, tokens, project_off=kept.asked.project_off,
                   project_key=kept.asked.project_key),
        unlisted=[label(name) for name in cost.unlisted],
        own=_own(cost.own_files, tokens, cwd=kept.cwd, home=kept.home), **said)


def start_count_now(body: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/start-count`'s answer for `body` (the module text). Raises a refusal."""
    launch = copy.deepcopy(dict(body["launch"]))
    in_own_dir = body.get("own_folder") is True
    given = body.get("off")
    off = None if given is None else tuple(str(name) for name in given)
    if off is not None:
        start_text.refuse({start_text.ROW: list(off)})
    count = body.get("count") or None
    kept = _kept_for(count, launch, in_own_dir=in_own_dir)
    if kept is None:
        count = None
        kept = _asked(launch, in_own_dir=in_own_dir)
    answer = _answer(kept, off)
    if answer["state"] == "up":
        answer["count"] = count or _keep(kept)
    return answer


def count_start(call: Any) -> dict[str, Any]:
    """`POST /api/start-count`: what a launch not saved yet would get at its start."""
    with call.busy("preview"):
        try:
            return start_count_now(call.body)
        except pagehandlers.REFUSALS as exc:
            return _counted(state="error", detail=str(pagehandlers._refusal(exc)["problem"]),
                            why=WHY_REFUSED)
        except Exception as exc:
            pagehandlers._log_once(exc, "counting a launch's start failed", with_traceback=False)
            return _counted(state="error", detail=pagehandlers.UNEXPECTED.format(
                type(exc).__name__), why=WHY_FAILED)


__all__ = ["ALWAYS", "EVERY_PROJECT", "KEEP_S", "KEPT_MAX", "NO_SWITCH_HERE", "NO_SWITCH_YET",
           "REASONS_SHOWN", "THIS_DIR", "WHY_FAILED", "WHY_NO_TURNS", "WHY_OLD_TURNS",
           "WHY_REFUSED", "WITH_ABOVE", "OwnFolderName", "count_start", "label",
           "read_start_texts", "start_count_now", "start_texts_now"]
