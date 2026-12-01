"""The data fence for harnesses only the person may start.

The catalog decides which harnesses are person-only. This module gives every launch
path the same refusal and the page's deliberately small request shape; it never names a
particular harness as the rule.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from . import catalog

#: Launcher rows the page may offer for a person-only harness. The harness's own rows
#: are allowed beside them; rows not offered on this install are removed elsewhere.
PAGE_ROWS = frozenset({"harness", "target", "cwd", "project", "scratch", "inbox"})
#: The two places a person-only harness may run.
PAGE_TARGETS = frozenset({"terminal", "slot"})


class PersonOnly(catalog.Refused):
    """A path other than the person's typed command or page launch."""

    code = "person-only"

    def __init__(self, harness: str):
        found = catalog.load(harness)
        name = harness.replace("-", " ").title()
        command = found.command or harness
        super().__init__(
            "harness",
            f"only you can start {name}: Google's consumer terms forbid agents, queues "
            f"and scripts launching {command}",
            f"run moxi launcher run --harness {harness} in your own terminal, or press "
            "launch on the launcher page",
        )


def person_only(harness: object) -> bool:
    """Whether `harness` names a shipped catalog only the person may start."""
    return (isinstance(harness, str) and harness in catalog.HARNESSES
            and catalog.load(harness).launched_by == "person")


def refuse_person_only(harness: object) -> None:
    """Refuse `harness` when its catalog says only the person may start it."""
    if person_only(harness):
        raise PersonOnly(str(harness))


def page_row(harness: str, name: str) -> bool:
    """Whether `name` is one of the rows a person-only page form may carry."""
    return name in PAGE_ROWS or name in catalog.load(harness)


def refuse_page_request(
    harness: str,
    *,
    seat: object = None,
    project_preset: object = None,
    values: Mapping[str, object] | None = None,
    extra: Iterable[str] = (),
    left_out: Iterable[str] = (),
    filled: Iterable[str] = (),
) -> None:
    """Refuse a person-only page request outside the page's small allowed shape."""
    if not person_only(harness):
        return
    if seat or project_preset or tuple(extra) or tuple(filled):
        raise PersonOnly(harness)
    sent = values or {}
    if any(not page_row(harness, str(name)) for name in (*sent, *left_out)):
        raise PersonOnly(harness)
    target = sent.get("target")
    if target is not None and target not in PAGE_TARGETS:
        raise PersonOnly(harness)
