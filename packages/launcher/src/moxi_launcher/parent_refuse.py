"""Calls a parent session reserves for children that are on for its launch.

`parent_refuse` is a child-preset key. Each entry is `command:<words>` or
`tool:<name>`, in turns' form. `check` checks that form while resolving a child.
`stamps` gathers every enabled child's nonempty list and stamps turns' parent-refusal
guard on the parent launch. The variable is turns' session stamp, so the launch scrub
drops it before any child is composed; a child's own recall calls therefore remain its
own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from . import catalog, first

KEY = "parent_refuse"
NOT_YET = "not-yet"


class ParentRefuseRefused(catalog.Refused):
    """A parent-refusal list this launcher cannot check or stamp."""

    def __init__(self, code: str, problem: str, hint: str):
        self.code = code
        super().__init__(KEY, problem, hint)


def _api():
    return first.turns_api(quiet=True)


def _parts():
    turns = _api()
    env_name = getattr(turns, "REFUSE_ENV", None) if turns is not None else None
    problem = getattr(turns, "refuse_entry_problem", None) if turns is not None else None
    make = getattr(turns, "refuse_stamp", None) if turns is not None else None
    if not isinstance(env_name, str) or not env_name or not callable(problem) \
            or not callable(make):
        raise ParentRefuseRefused(
            "child-needs",
            "turns' parent-refusal guard is not installed",
            "install or upgrade moxi-turns, or drop parent_refuse",
        )
    return env_name, problem, make


def check(entries: Iterable[object], harness: str = "claude") -> None:
    """Raise `ParentRefuseRefused` when an entry is outside turns' refusal form or its
    parent harness cannot enforce it."""
    _env_name, problem, _make = _parts()
    for entry in entries:
        why = problem(entry)
        if why is not None:
            raise ParentRefuseRefused("child-key", str(why),
                                      "use command:<words> or tool:<name>")
    if harness == "codex":
        raise ParentRefuseRefused(
            NOT_YET,
            "parent refusals on Codex are not built yet",
            "drop parent_refuse on Codex",
        )


def stamps(values: Mapping[str, object]) -> dict[str, str]:
    """The turns parent-refusal stamp for the children recorded in launch `values`, or
    empty when none reserves a call."""
    found: list[tuple[str, list[str]]] = []
    for child in values.get("children") or ():
        if not isinstance(child, Mapping):
            continue
        entries = child.get(KEY)
        if not isinstance(entries, list) or not entries:
            continue
        name = str(child.get("preset") or "")
        if not name:
            continue
        found.append((name, [str(entry) for entry in entries]))
    if not found:
        return {}
    env_name, _problem, make = _parts()
    return {env_name: str(make(found))}


__all__ = ["KEY", "NOT_YET", "ParentRefuseRefused", "check", "stamps"]
