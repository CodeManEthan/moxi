"""Tool limits: the `tool_limit` and `tool_limit_list` rows, checked at resolve and composed
at launch.

A launch sets `tool_limit` to `none` (no limit), `read-only` or `listed`; `listed` takes
its list from `tool_limit_list`, each entry in turns' one form (`read`, `search`, `edit`,
`codemode`, `command:<words>`). `read-only` is the list turns names for it
(`Column.read_only`). The list means the same calls on every harness, read from turns'
map (`turns.tool_map`).

**At resolve** (`refuse`): a `tool_limit_list` without `listed`, a `listed` with no list,
an entry outside the form (`tool-list-entry`), one the map can't express on the launch's
harness (`tool-list-unmapped`), a harness whose column is not built yet (`not-yet`), and
a launch that types a row the limit composes (`COMPOSED`) beside it, are refused naming
what is wrong.

**At compose** (`composed`, `stamps`): on Claude Code the permission mode `dontAsk` with
`allowed_tools` the tool names the list admits, by tool name alone, so the flags never
refuse a call the list admits and turns' tool-list guard draws the line inside a tool.
They are permission flags, not the tool set, so a fork keeps its parent's tool
definitions and its prompt cache. On Pi the limit composes its built-in `tools` row from
the mapped names. The stamp, turns' `TOOLS_ENV`, carries the list and the session's
starting folder, and turns' guard reads it.

**A reporting child** is always allowed its report command: `with_report` adds
`REPORT_COMMAND` to its list, a `read-only` one included, before it composes. A fork
child that sets no limit of its own gets it added to the list it copies from its parent
(`children.tool_rows`); a child whose session has no limit is given none.
"""

from __future__ import annotations

from collections.abc import Mapping

from . import catalog

LIMIT, LIST = "tool_limit", "tool_limit_list"
#: The rows the limit composes, by harness: a launch typing one beside a limit is refused.
COMPOSED: Mapping[str, tuple[str, ...]] = {
    "claude": ("permission_mode", "allowed_tools"),
    "codex": ("sandbox", "approval"),
    "pi": ("tools",),
}
#: The permission mode a limited Claude Code launch runs in: only the allowed tools run.
CLAUDE_MODE = "dontAsk"
#: The entry every reporting child's list holds.
REPORT_COMMAND = "command:moxi turns report"
#: The refusal codes.
ENTRY, UNMAPPED, NOT_YET = "tool-list-entry", "tool-list-unmapped", "not-yet"


class ToolListRefused(catalog.Refused):
    """A tool limit a launch can't take, with its code."""

    def __init__(self, code: str, row: str, problem: str, hint: str):
        self.code = code
        super().__init__(row, problem, hint)


def _turns():
    """turns' API, or None when turns can't be used here."""
    from . import first

    return first.turns_api(quiet=True)


def column(harness: str, env: Mapping[str, str] | None = None):
    """turns' map column for `harness`, or None when turns or its map is not here."""
    turns = _turns()
    tool_map = getattr(turns, "tool_map", None) if turns is not None else None
    return tool_map(harness, env=env) if tool_map is not None else None


def is_limited(values: Mapping[str, object]) -> bool:
    return str(values.get(LIMIT) or "none") != "none"


def entries(values: Mapping[str, object], col=None) -> list[str] | None:
    """The launch's tool list, None when it has no limit. `col` gives `read-only`'s list
    (turns' `Column.read_only`)."""
    limit = str(values.get(LIMIT) or "none")
    if limit == "none":
        return None
    if limit == "read-only":
        return list(getattr(col, "read_only", ("read", "search")))
    return [str(e) for e in values.get(LIST) or ()]


def with_report(values: Mapping[str, object]) -> dict[str, object]:
    """`values` for a child that owes a report: its list with `REPORT_COMMAND` added, a
    `read-only` limit made the `listed` one it names. A launch with no limit is left
    as it is."""
    out = dict(values)
    if not is_limited(values):
        return out
    listed = entries(values, column(str(values.get("harness") or "claude")))
    out[LIMIT] = "listed"
    out[LIST] = list(dict.fromkeys([*(listed or []), REPORT_COMMAND]))
    return out


def refuse(harness: str, values: Mapping[str, object],
           typed: frozenset[str] | set[str] = frozenset(),
           env: Mapping[str, str] | None = None) -> None:
    """Raise `ToolListRefused` (or `catalog.Refused`) when the launch's tool limit can't
    run on `harness`. `typed` names the rows the launch typed."""
    limit = str(values.get(LIMIT) or "none")
    listed = values.get(LIST) or []
    if limit != "listed" and listed:
        raise catalog.BadValue(LIST, f"{LIST} is taken only with {LIMIT} = listed",
                               f"set {LIMIT} = listed, or drop {LIST}")
    if limit == "none":
        return
    if limit == "listed" and not listed:
        raise catalog.BadValue(LIST, f"{LIMIT} = listed needs a {LIST}",
                               f"give {LIST} its entries, or set {LIMIT} = read-only")
    both = [name for name in COMPOSED.get(harness, ()) if name in typed]
    if both:
        raise catalog.BadValue(both[0], f"{both[0]} is what {LIMIT} composes, and both are "
                               "given", f"give {LIMIT} or {both[0]}, not both")
    col = _column_or_refuse(harness, env)
    found = col.problems(entries(values, col) or [])
    if found:
        code, text = found[0]
        raise ToolListRefused(code, LIST if limit == "listed" else LIMIT, text,
                              "change the list, or drop the tool limit" if code != NOT_YET
                              else f"drop the tool limit on {harness}")


def composed(harness: str, values: Mapping[str, object],
             env: Mapping[str, str] | None = None) -> dict[str, object]:
    """`values` with the rows the tool limit composes on `harness`: on Claude Code the
    permission mode and allowed tools; on Pi its built-in tool set. A launch with no
    limit is left as it is. Raises `ToolListRefused` for a limited launch turns' map
    can't compose here, so a limit never runs wider than asked."""
    out = dict(values)
    if not is_limited(values):
        return out
    col = _column_or_refuse(harness, env)
    if harness == "claude":
        out["permission_mode"] = CLAUDE_MODE
        out["allowed_tools"] = list(col.allowed_tools(entries(values, col) or []))
        return out
    if harness == "pi":
        out["tools"] = list(col.allowed_tools(entries(values, col) or []))
        return out
    raise ToolListRefused(NOT_YET, LIMIT, f"tool limits on {harness} are not built yet",
                          f"drop the tool limit on {harness}")


def stamps(harness: str, values: Mapping[str, object], start_dir: str | None,
           env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The tool limit's stamp: turns' `TOOLS_ENV` holding the list and the session's
    starting folder `start_dir`. Empty with no limit."""
    if not is_limited(values):
        return {}
    col = _column_or_refuse(harness, env)
    return {_turns().TOOLS_ENV: col.stamp(entries(values, col) or [], start_dir or None)}


def _column_or_refuse(harness: str, env: Mapping[str, str] | None):
    col = column(harness, env)
    if col is None or getattr(_turns(), "TOOLS_ENV", None) is None:
        raise ToolListRefused(UNMAPPED, LIMIT, f"turns maps no tool list on {harness} here",
                              "install or upgrade moxi-turns, or drop the tool limit")
    return col


__all__ = ["CLAUDE_MODE", "COMPOSED", "ENTRY", "LIMIT", "LIST", "NOT_YET", "REPORT_COMMAND",
           "ToolListRefused", "UNMAPPED", "column", "composed", "entries", "is_limited",
           "refuse", "stamps", "with_report"]
