"""What a launch would cost at its start, asked before the launch: `api.start_count` and
what `moxi launcher preview` prints of it.

turns owns the count (`start_parts`, `start_cost`): it asks every installed package's
start preview, the launcher's own among them (`start_preview`), shares the start text's
room as a real start does and gives one `StartCost`. This module only asks, prints and
hands on; it adds nothing up, and where a figure is missing as tokens turns'
`rounded_tokens` makes it.

`ask(request, composition)` gives an `Asked`: the parts turns gathered, the start texts the
launch goes without (`start_text.names`), those its project leaves out among them
(`start_text.project_names`), whether start text reaches it (`start_text.reached`), or a
`problem`, one sentence, where there is no count. `Asked.cost` counts the parts, again
after a switch without asking the packages again; a switch never brings back a text the
project leaves out. The request turns
is given:

- `harness`, the composition's; `cwd`, where the session starts (`memory_seat.cwd_of`);
- `name`, the launch's comms name (its `identity` value), else None;
- `settings`, every value of the composition, with the launcher's `LaunchStart` under
  `start_preview.SETTING`, and `mode` as comms reads it: on target `acp` the word after
  `--mode` in the composed command, left out without one and on every other target;
- `env`, the environment the launch would get (`api.child_env`).

Counting changes nothing: it starts no program, writes no file, claims no launch, picks
no handoff, binds no name, logs nothing and uses no network. `ask` never raises: turns not
installed, turns older than `TURNS_INTERFACE`, and anything raised on the way are each a
`problem`, an exception named by its type alone.

`lines(asked, env=...)` is the block `preview` prints, and `json_fields(asked)` the two
keys `preview --json` adds, `start_cost` (`StartCost.as_dict` with `used_tokens` and
`room_tokens`) and `start_cost_problem`: sizes, names and short notes, never a text.
`about(row, tokens)` is a row's words, in the block and on the page alike. The page's
routes (`start_count_page`) send `ESTIMATE`, how the count is made, and `not_counted`,
what it leaves out, as they stand here.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

from moxi import modules

#: turns' interface that estimates tokens for the launch's harness.
TURNS_INTERFACE = 18
#: The problems, where there is no count.
NO_TURNS = "turns isn't installed, and it does the counting"
OLD_TURNS = "update moxi-turns"
FAILED = "the count failed ({kind})"
#: The most of the person's own files printed one to a line.
FILES_SHOWN = 20
#: How the count is made, as the page says it.
ESTIMATE = "Estimated from the text itself."
#: What the page says the count leaves out, `{tool}` the tool's name in the possessive.
NOT_COUNTED = ("Not counted: {tool} own prompt, tools and memory notes, and other tools' "
               "servers. Guards add nothing here and always run.")
#: The setting comms reads as an ACP session's mode, and the flag that carries it.
MODE_SETTING = "mode"
MODE_FLAG = "--mode"


@dataclass(frozen=True)
class Asked:
    """What the packages said of one launch's start, to count once or many times: `parts`
    (turns' `StartParts`, or None), `off`, the start texts the launch goes without, its
    project's among them, `project_off`, those its project leaves out
    (`start_text.project_names`), and `project_key`, that project's key; `is_reached`,
    whether start text reaches it, and `problem`, why there is no count, or None."""

    parts: Any = None
    off: tuple[str, ...] = ()
    is_reached: bool = True
    problem: str | None = None
    project_off: tuple[str, ...] = ()
    project_key: str | None = None

    def cost(self, off: Sequence[str] | None = None):
        """turns' `StartCost` of the parts, `off` in place of the launch's own list when
        given, the project's names still off; None where there is no count. Asks no
        package again; never raises."""
        return self.counted(off)[0]

    def counted(self, off: Sequence[str] | None = None) -> tuple[Any, str | None]:
        """`cost` and the problem where it is None."""
        if self.problem is not None or self.parts is None:
            return None, self.problem or FAILED.format(kind="nothing asked")
        found = self.off if off is None else tuple(dict.fromkeys((*off, *self.project_off)))
        try:
            turns = modules.load("turns", interface=TURNS_INTERFACE)
            if not turns.ok or turns.api is None:
                return None, OLD_TURNS
            return turns.api.start_cost(self.parts, off=found,
                                        reached=self.is_reached), None
        except Exception as exc:  # noqa: BLE001 -- the count never stops a preview
            return None, FAILED.format(kind=type(exc).__name__)


def ask(request, composition, *, env: Mapping[str, str] | None = None) -> Asked:
    """Ask turns for the parts of `composition`'s start (module text). Never raises."""
    try:
        plain = modules.load("turns")
        if not plain.ok and plain.state == modules.ABSENT:
            return Asked(problem=NO_TURNS)
        found = modules.load("turns", interface=TURNS_INTERFACE)
        if not found.ok or found.api is None:
            return Asked(problem=OLD_TURNS)
        turns = found.api
        asked = preview_request(turns, request, composition, env=env)
        parts = turns.start_parts(asked)
        from . import start_text

        return Asked(parts=parts, off=start_text.names(composition.values),
                     is_reached=bool(start_text.reached(composition)),
                     project_off=start_text.project_names(composition.values),
                     project_key=str(composition.values.get("project") or "") or None)
    except Exception as exc:  # noqa: BLE001 -- the count never stops a preview
        return Asked(problem=FAILED.format(kind=type(exc).__name__))


def preview_request(turns, request, composition, *, env: Mapping[str, str] | None = None):
    """turns' `PreviewRequest` for `composition` (module text)."""
    from . import api, catalog, memory_seat, start_preview

    values = dict(composition.values)
    settings = {name: value for name, value in values.items() if name != MODE_SETTING}
    if composition.target == "acp":
        argv = list(composition.argv)
        if MODE_FLAG in argv:
            at = argv.index(MODE_FLAG)
            if at + 1 < len(argv):
                settings[MODE_SETTING] = argv[at + 1]
    settings[start_preview.SETTING] = composition.launch_start
    identity = values.get("identity")
    name = str(identity) if catalog.is_set(identity) else None
    cwd = memory_seat.cwd_of(composition, str(values.get("cwd") or ""))
    return turns.PreviewRequest(composition.harness, cwd, name=name, settings=settings,
                                env=api.child_env(request, composition, env))


# -- JSON ----------------------------------------------------------------------------------


def json_fields(asked: Asked | None) -> dict[str, object]:
    """`start_cost` and `start_cost_problem` for `preview --json`: both null without an
    `Asked`. Never raises."""
    if asked is None:
        return {"start_cost": None, "start_cost_problem": None}
    cost, problem = asked.counted()
    if cost is None:
        return {"start_cost": None, "start_cost_problem": problem}
    try:
        tokens = _tokens(cost.harness)
        shown = {**cost.as_dict(), "used_tokens": tokens(cost.used_chars),
                 "room_tokens": tokens(cost.room_chars)}
    except Exception as exc:  # noqa: BLE001 -- the count never stops a preview
        return {"start_cost": None, "start_cost_problem": FAILED.format(
            kind=type(exc).__name__)}
    return {"start_cost": shown, "start_cost_problem": None}


def _tokens(harness: str):
    """turns' `rounded_tokens` for this count's harness."""
    turns = modules.load("turns", interface=TURNS_INTERFACE).api
    return partial(turns.rounded_tokens, harness=harness)


# -- the printed block -----------------------------------------------------------------------


def lines(asked: Asked, *, env: Mapping[str, str] | None = None) -> list[str]:
    """The block `preview` prints for `asked`; `env` is the launch's environment, whose
    home shortens the person's own files' paths. One line where there is no count. Never
    raises."""
    cost, problem = asked.counted()
    if cost is not None:
        try:
            return cost_lines(cost, cwd=str(getattr(asked.parts, "cwd", "") or ""),
                              env=env)
        except Exception as exc:  # noqa: BLE001 -- the count never stops a preview
            problem = FAILED.format(kind=type(exc).__name__)
    return [f"at its start: not counted; {problem}"]


def cost_lines(cost, *, cwd: str, env: Mapping[str, str] | None = None) -> list[str]:
    """The block of one `StartCost` for a launch in `cwd` with the environment `env`
    (`lines`)."""
    from moxi import harnesses

    env = env or {}

    tokens = _tokens(cost.harness)
    total = f"{'at least' if cost.at_least else 'about'} {cost.total_tokens:,} tokens"
    estimate = "estimate"
    if cost.reached:
        estimate += (f"; start text {tokens(cost.used_chars):,} of "
                     f"{tokens(cost.room_chars):,}")
    out = [f"at its start, {total} on {cost.harness} ({estimate}):"]
    rows = [row for row in cost.rows if cost.reached or not _start_list_text(row)]
    out += _columns([(_name(row), _figure(row), about(row, tokens))
                     for row in _ordered(rows)])
    if not cost.reached:
        out.append("  start text doesn't reach this launch")
    elif cost.unlisted:
        out.append(f"off for every agent: {', '.join(cost.unlisted)}")
    out += _own_files(cost.own_files, cwd=cwd, env=env)
    shown = harnesses.display_name(cost.harness, env or None)
    out.append(f"not counted: {_possessive(shown)} own prompt and tools, other tools' "
               "servers")
    return out


def _start_list_text(row) -> bool:
    return row.kind == "text" and row.route == "start-list"


def _ordered(rows) -> list:
    """Known rows by tokens, largest first, then unknown ones, then the ones that are off;
    equal ones in turns' order."""
    def rank(row) -> tuple[int, int]:
        if row.is_off:
            return 2, 0
        if not row.is_known:
            return 1, 0
        return 0, -(row.tokens or 0)
    return sorted(rows, key=rank)


def _possessive(name: str) -> str:
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def not_counted(tool: str) -> str:
    """`NOT_COUNTED` for the tool a person knows as `tool`."""
    return NOT_COUNTED.format(tool=_possessive(tool))


def _name(row) -> str:
    return f"{_possessive(row.name)} tools" if row.kind == "tools" else row.name


def _figure(row) -> str:
    if row.is_off:
        return "off"
    if not row.is_known:
        return "not known"
    return f"about {row.tokens:,}"


def about(row, tokens) -> str:
    """A row's words: the third column of its line in the printed block, and its `about`
    on the page. `tokens` is turns' `rounded_tokens` for this count's harness."""
    from moxi import times

    if row.is_off:
        return row.if_off
    if not row.is_known:
        return row.reason or ""
    said = []
    if row.sized_at is not None:
        said.append(f"at its last start, {times.date(row.sized_at)}"
                    + (", in another folder" if row.sized_elsewhere else ""))
    elif row.note:
        said.append(row.note)
    if row.is_cut and row.uncut_chars is not None:
        said.append(f"cut from {tokens(row.uncut_chars):,} at its place in the list")
    if row.whole_by_off:
        said.append("now whole")
    if row.most_tokens is not None and row.most_tokens > (row.tokens or 0):
        said.append(f"grows to about {row.most_tokens:,}")
    if row.later_tokens > 0:
        said.append(f"about {row.later_tokens:,} more on first use")
    return "; ".join(said)


def _columns(rows: list[tuple[str, ...]]) -> list[str]:
    """`rows` as lines two spaces in, each column as wide as its widest entry, two spaces
    between, no line ending in spaces."""
    if not rows:
        return []
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)]
    return [("  " + "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths)),
                               row[-1]])).rstrip()
            for row in rows]


def _own_files(own, *, cwd: str, env: Mapping[str, str]) -> list[str]:
    """The lines on the instruction files of the person's own (`OwnFiles`)."""
    head = "your own instruction files"
    if not own.is_known:
        reason = own.reason or ""
        if reason.startswith("not known"):
            return [f"{head}: {reason}"]
        return [f"{head}: not known ({reason})" if reason else f"{head}: not known"]
    if not own.files:
        why = [own.reason] if own.reason else list(own.gaps)
        return [f"{head}: none" + ("; " + "; ".join(why) if why else "")]
    total = f"{'at least' if own.at_least else 'about'} {own.total_tokens:,}"
    out = [f"{head}, {total} (not in the total):"]
    home = _home(env)
    rows = []
    for one in own.files[:FILES_SHOWN]:
        shown = _shown_path(one.path, cwd=cwd, home=home)
        if one.chars is None:
            rows.append((shown, "not known", one.reason or ""))
        else:
            rows.append((shown, f"about {one.tokens:,}",
                         "once you allow it" if one.needs_approval else ""))
    out += _columns(rows)
    if len(own.files) > FILES_SHOWN:
        out.append(f"  and {len(own.files) - FILES_SHOWN} more")
    out += [f"  {gap}" for gap in own.gaps]
    return out


def _home(env: Mapping[str, str]) -> str | None:
    """The home of the launch's environment, or None where it has none."""
    from moxi import paths

    try:
        return str(paths.home(dict(env) or None))
    except (LookupError, OSError, ValueError):
        return None


def _shown_path(path: str, *, cwd: str, home: str | None) -> str:
    """`path` relative to the launch's folder when it is in it, else from `~` when it is in
    the home, else whole; compared as the system compares paths."""
    for base, prefix in ((cwd, None), (home, "~")):
        if not base:
            continue
        inside = _inside(path, base)
        if inside is not None:
            return inside if prefix is None else os.path.join(prefix, inside)
    return path


def _inside(path: str, base: str) -> str | None:
    """`path` relative to `base` when it is under it, else None."""
    whole, root = os.path.abspath(path), os.path.abspath(base)
    try:
        if os.path.commonpath([os.path.normcase(whole), os.path.normcase(root)]) \
                != os.path.normcase(root):
            return None
        relative = os.path.relpath(whole, root)
    except ValueError:  # another drive on Windows
        return None
    return None if relative in (".", "") else relative


__all__ = ["ESTIMATE", "FAILED", "NOT_COUNTED", "NO_TURNS", "OLD_TURNS", "TURNS_INTERFACE",
           "Asked", "about", "ask", "cost_lines", "json_fields", "lines", "not_counted",
           "preview_request"]
