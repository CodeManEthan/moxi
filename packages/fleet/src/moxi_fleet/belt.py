"""The fleet lead's tool list: the Moxi modules here, each in its own words.

Every word comes from the module it describes: a present module's line is its
announcement's `SUMMARY` and the names of the skills its `SKILLS` folder ships, and the
names not installed come from the core's catalogue. A broken module is named on a line
of its own, first, so a cut from the end never drops it; the not-installed line comes
last, so a cut drops it first.

It reads modules through `moxi.modules.installed` and `moxi.modules.announced`, which
import a module's announcement and never its `API` module.

`at_start` makes the list a session reads at its start from the whole one. turns gives
each package that announces a `START_LINE` a line of its own in the block of package
lines, so the list leaves that package out and says so in one sentence, `LEFT_OUT`. A
package whose start text is off for the session gets no line there and stays in the
list. The whole list, `read` and `text`, is what `moxi fleet show` prints.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace

#: The line before the present modules.
HEADER = "Moxi here (`moxi help <module>` lists a module's verbs):"
#: The sentence after the present modules where a start's list left any out.
LEFT_OUT = "Packages with a line of their own above aren't repeated; moxi modules lists all."
#: turns' lowest interface that offers `start_text_off`, the names off for a session.
OFF_INTERFACE = 15


@dataclass(frozen=True)
class Tool:
    """One present module: its name, its `SUMMARY`, the names of its skills, and
    `has_line`, whether it announces a `START_LINE` (a constant line or `row`)."""

    name: str
    summary: str
    skills: tuple[str, ...] = ()
    has_line: bool = False


@dataclass(frozen=True)
class Tools:
    """What the tool list is made from: the present modules, the broken ones' names and
    the catalogue's names not installed here, each sorted by name. `left_out` is true for
    a start's list that `at_start` took a module out of."""

    present: tuple[Tool, ...]
    broken: tuple[str, ...]
    missing: tuple[str, ...]
    left_out: bool = False


def read(env=None) -> Tools:
    """The modules installed here, read through their announcements, and the catalogue's
    names not installed. `env` is the environment the catalogue's refreshed copy is
    found from (this process's when None)."""
    from moxi import catalogue, modules

    present: list[Tool] = []
    broken: list[str] = []
    installed = sorted({entry.name for entry in modules.installed()})
    for name in installed:
        found = modules.announced(name)
        if not found.ok:
            broken.append(name)
            continue
        present.append(Tool(name, " ".join(found.summary.split()), _skills(found),
                            has_line=_announces_line(found)))
    try:
        listed = catalogue.load(env).names()
    except (OSError, catalogue.CatalogueError):
        listed = []
    missing = sorted(set(listed) - set(installed))
    return Tools(tuple(present), tuple(broken), tuple(missing))


def at_start(tools: Tools, env: Mapping[str, str] | None = None) -> Tools:
    """`tools` as the session of `env` reads them at its start (this process's
    environment when None): without each present module that announces a `START_LINE`
    and is not off for the session, and with `left_out` true where any was taken out.

    What is off is turns' answer, `start_text_off(env)`, asked through
    `moxi.modules.load("turns", interface=OFF_INTERFACE)` at the call. With no turns, or
    one that does not offer it, no block of package lines is known to reach the session,
    so `tools` comes back whole. turns is loaded only when a present module announces a
    line."""
    lined = {tool.name for tool in tools.present if tool.has_line}
    if not lined:
        return tools
    from moxi import modules

    found = modules.load("turns", interface=OFF_INTERFACE)
    if not found.ok or found.api is None:
        return tools
    gone = lined - set(found.api.start_text_off(os.environ if env is None else env))
    if not gone:
        return tools
    return replace(tools, left_out=True,
                   present=tuple(tool for tool in tools.present if tool.name not in gone))


def lines(tools: Tools) -> str:
    """The tool list's text: the Broken line, the header and one line per present module,
    the `LEFT_OUT` sentence for a start's list that left any out, then the Not installed
    line. A part with nothing to say is left out."""
    out: list[str] = []
    if tools.broken:
        out.append(f"Broken: {', '.join(tools.broken)} (`moxi doctor`).")
    if tools.present:
        out.append(HEADER)
        out.extend(_line(tool) for tool in tools.present)
    if tools.left_out:
        out.append(LEFT_OUT)
    if tools.missing:
        out.append(f"Not installed: {', '.join(tools.missing)} "
                   f"(`moxi modules --available` says what each adds).")
    return "\n".join(out)


def text(env=None) -> str:
    """The whole tool list for this environment, every present module in it."""
    return lines(read(env))


def _line(tool: Tool) -> str:
    summary = tool.summary.strip()
    if summary and summary[-1] not in ".!?":
        summary += "."
    line = f"- {tool.name}: {summary}" if summary else f"- {tool.name}"
    if tool.skills:
        word = "Skill" if len(tool.skills) == 1 else "Skills"
        line += f" {word}: {', '.join(tool.skills)}."
    return line


def _announces_line(found) -> bool:
    """Whether `found` announces a `START_LINE`; a core with no such name has none."""
    line = getattr(found, "start_line", "")
    return isinstance(line, str) and bool(line.strip())


def _skills(found) -> tuple[str, ...]:
    """The skill names in `found`'s `SKILLS` folder, sorted; none when it has none or it
    can't be read."""
    import importlib.resources

    from moxi import names as moxi_names

    if found.skills is None or found.package is None:
        return ()
    try:
        skill_dir = importlib.resources.files(found.package).joinpath(found.skills)
        found_names = sorted(entry.name for entry in skill_dir.iterdir()
                             if moxi_names.is_skill_dir(entry.name) and entry.is_dir())
    except (ImportError, OSError, TypeError, ValueError):
        return ()
    return tuple(found_names)


__all__ = [
    "HEADER",
    "LEFT_OUT",
    "OFF_INTERFACE",
    "Tool",
    "Tools",
    "at_start",
    "lines",
    "read",
    "text",
]
