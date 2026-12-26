"""rounds' start preview: what a launch's agent would get of rounds at its start, for
turns' start count (the group `moxi.turns.start_previews`), worked out before the launch.

Standard library only when imported: turns imports the entry in a thread of its own at
each count, and `preview` loads the rest at its call. It gives up to two `StartPart`s,
turns' own part type from `moxi.modules.load("turns", interface=16)`, and None with
neither or with no turns of that interface.

**The lines** (kind `text`) are the start lines (`start_lines`) a start would give, read
by `start_lines.preview`. The agent's name is the request's `name` where it is given and
comms is installed, since comms gives a session that name, else the comms name in the
request's environment; its `@scope` goes off and its shape is checked as a start checks
it. No name, a launch whose `target` setting is `headless`, or `rounds` not on turns'
`start.order` in the request's environment: no lines, and no round is read. turns names
rounds as off for every agent by itself then; a start list that can't be read is read as
holding rounds. The reads are a start's, within its bound, less those that run git,
write or ask about a launch that exists: each round shown has the short line from the
index, and landings, failures and notices are counted from the last day. A read still
running at the bound, or one that fails where a start logs and goes on, raises, and
turns shows rounds as unknown.

**The skill** (kind `skill`) is `moxi-rounds`'s line as the agent's tool lists it,
`- <name>: <description>`, from the front matter of the `SKILL.md` placed for that
tool: the one in the tool's skills folder of `moxi.place.harnesses`, in the request's
environment, and for OpenCode also the one under `.claude/skills` in the home, unless
one of OpenCode's switches turns that folder off. A launch whose `skills` setting lists
skills and not this one has no part; a placed file that can't be read, or has no name
or description, raises.

An empty request environment means this process's. Nothing here writes, starts a
program, logs or uses the network.
"""

import os
import time

#: turns' interface that offers the start count's part type, `StartPart`.
TURNS_INTERFACE = 16
#: The skill rounds ships, and its file.
SKILL = "moxi-rounds"
SKILL_FILE = "SKILL.md"
#: The launch setting that keeps a launch's skills, and the one that names its target.
SKILLS_SETTING = "skills"
TARGET_SETTING = "target"
#: The target of a launch that gets no start text.
HEADLESS = "headless"
#: OpenCode's switches that turn off its read of Claude Code's skills folder.
OPENCODE_DISABLE_CLAUDE_CODE_ENV = "OPENCODE_DISABLE_CLAUDE_CODE"
OPENCODE_DISABLE_CLAUDE_CODE_SKILLS_ENV = "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS"
OPENCODE_DISABLE_EXTERNAL_SKILLS_ENV = "OPENCODE_DISABLE_EXTERNAL_SKILLS"
#: What turns on one of OpenCode's switches.
_SWITCHED = frozenset({"1", "true"})


def preview(request) -> list | None:
    """rounds' parts of a launch's start: its start lines and its skill, or None with
    neither or with no turns of `TURNS_INTERFACE`."""
    started = time.monotonic()
    from moxi import modules

    found = modules.load("turns", interface=TURNS_INTERFACE)
    if not getattr(found, "ok", False) or found.api is None:
        return None
    part = found.api.StartPart
    env = dict(getattr(request, "env", None) or {}) or dict(os.environ)
    settings = getattr(request, "settings", None) or {}
    out = []
    said = _lines(request, env, settings, started=started)
    if said is not None:
        lines, queue_only = said
        out.append(part(kind="text", text="\n".join(lines),
                        note=("what the queue needs from it" if queue_only
                              else "the rounds it leads"),
                        if_off="it won't be told where its rounds stand"))
    skill = _skill(getattr(request, "harness", ""), env, settings)
    if skill is not None:
        out.append(part(kind="skill", text=skill, note="a skill's name and line"))
    return out or None


def _lines(request, env, settings, *, started: float) -> tuple[list[str], bool] | None:
    """The start lines of the request's agent and whether they are the tender's alone, or
    None where it gets none."""
    from . import start_lines

    if settings.get(TARGET_SETTING) == HEADLESS:
        return None
    key = start_lines.key_of(_name(request, env))
    if key is None or not start_lines.listed(env):
        return None
    lines, queue_only = start_lines.preview(key, started=started)
    return (lines, queue_only) if lines else None


def _name(request, env) -> str | None:
    """The agent's comms name: the request's where it gives one and comms is installed,
    else the environment's."""
    from moxi import modules

    from .start_lines import COMMS_NAME_ENV

    name = getattr(request, "name", None)
    if isinstance(name, str) and name and modules.available("comms"):
        return name
    return env.get(COMMS_NAME_ENV)


# -- the skill ---------------------------------------------------------------------------


def _skill(harness: str, env, settings) -> str | None:
    """The skill's line as the tool `harness` lists it, or None where the launch keeps
    other skills or it is not placed for that tool."""
    kept = settings.get(SKILLS_SETTING)
    if isinstance(kept, str):
        kept = [kept]
    if kept and SKILL not in kept:
        return None
    file = _placed(harness, env)
    if file is None:
        return None
    return skill_line(file.read_text(encoding="utf-8"))


def _placed(harness: str, env):
    """The `SKILL.md` of the skill placed for `harness`, or None: in the tool's skills
    folder, and for OpenCode under `.claude/skills` in the home unless its switches turn
    that read off."""
    from moxi import paths, place

    table, _skipped = place.harnesses(env=env)
    row = table.get(harness)
    skill_dirs = [row.skills] if row is not None and row.skills is not None else []
    if harness == "opencode" and not any(
            str(env.get(name, "")).strip().lower() in _SWITCHED
            for name in (OPENCODE_DISABLE_CLAUDE_CODE_ENV,
                         OPENCODE_DISABLE_CLAUDE_CODE_SKILLS_ENV,
                         OPENCODE_DISABLE_EXTERNAL_SKILLS_ENV)):
        skill_dirs.append(paths.home(env) / ".claude" / "skills")
    for skills_dir in skill_dirs:
        file = skills_dir / SKILL / SKILL_FILE
        if file.exists():
            return file
    return None


def skill_line(text: str) -> str:
    """`- <name>: <description>` from the front matter of a `SKILL.md`'s `text`. Raises
    `ValueError` where it has no front matter, or no name or description."""
    fields = _front_matter(text)
    name, description = fields.get("name"), fields.get("description")
    if not name or not description:
        raise ValueError("the skill's front matter has no name or no description")
    return f"- {name}: {description}"


def _front_matter(text: str) -> dict[str, str]:
    """The keys of a front matter block, each with its value on one line: a quoted value
    unquoted, a folded or literal block and the lines that go on a plain value joined
    with spaces. Empty where the text has no closed block."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, list[str]] = {}
    last = None
    for line in lines[1:]:
        if line.strip() == "---":
            return {key: " ".join(part for part in parts if part)
                    for key, parts in fields.items()}
        if line[:1] in (" ", "\t") and last is not None:
            fields[last].append(line.strip())
            continue
        key, sep, value = line.partition(":")
        if not sep:
            last = None
            continue
        last = key.strip()
        value = value.strip()
        if value[:1] in (">", "|") and value[1:] in ("", "-", "+"):
            value = ""
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        fields[last] = [value]
    return {}


__all__ = ["SKILL", "TURNS_INTERFACE", "preview", "skill_line"]
