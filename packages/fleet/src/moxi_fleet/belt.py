"""The fleet lead's tool list: the Moxi modules here, each in its own words.

Every word comes from the module it describes: a present module's line is its
announcement's `SUMMARY` and the names of the skills its `SKILLS` folder ships, and the
names not installed come from the core's catalogue. A broken module is named on a line
of its own, first, so a cut from the end never drops it; the not-installed line comes
last, so a cut drops it first.

It reads modules through `moxi.modules.installed` and `moxi.modules.announced`, which
import a module's announcement and never its `API` module.
"""

from __future__ import annotations

from dataclasses import dataclass

#: The line before the present modules.
HEADER = "Moxi here (`moxi help <module>` lists a module's verbs):"


@dataclass(frozen=True)
class Tool:
    """One present module: its name, its `SUMMARY` and the names of its skills."""

    name: str
    summary: str
    skills: tuple[str, ...] = ()


@dataclass(frozen=True)
class Tools:
    """What the tool list is made from: the present modules, the broken ones' names and
    the catalogue's names not installed here, each sorted by name."""

    present: tuple[Tool, ...]
    broken: tuple[str, ...]
    missing: tuple[str, ...]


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
        present.append(Tool(name, " ".join(found.summary.split()), _skills(found)))
    try:
        listed = catalogue.load(env).names()
    except (OSError, catalogue.CatalogueError):
        listed = []
    missing = sorted(set(listed) - set(installed))
    return Tools(tuple(present), tuple(broken), tuple(missing))


def lines(tools: Tools) -> str:
    """The tool list's text: the Broken line, the header and one line per present module,
    then the Not installed line. A part with nothing to say is left out."""
    out: list[str] = []
    if tools.broken:
        out.append(f"Broken: {', '.join(tools.broken)} (`moxi doctor`).")
    if tools.present:
        out.append(HEADER)
        out.extend(_line(tool) for tool in tools.present)
    if tools.missing:
        out.append(f"Not installed: {', '.join(tools.missing)} "
                   f"(`moxi modules --available` says what each adds).")
    return "\n".join(out)


def text(env=None) -> str:
    """The tool list for this environment."""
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


__all__ = ["HEADER", "Tool", "Tools", "lines", "read", "text"]
