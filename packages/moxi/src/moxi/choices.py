"""What an install chose for the person, read back as a list, and the one way a setup asks.

An install asks a question only where a yes would change something that was the person's
before Moxi. Everything else takes its default, and `moxi install` ends with a list of
what is on, what is the person's own and what is off, with the command that changes each.
`moxi modules --choices` shows it again.

    ask_own(module, question, suggest=...)   ask about something of the person's
    Choice(module, state, words, change)     one line of the list
    listed(modules)                          every line, read from the state as it is now

The core makes the lines for a module's install choices (`QUESTIONS`), timers, services
and skills. A module adds its own with `CHOICES` in its announcement, the target of
`fn(env) -> list[Choice]`. It is called in a fresh process, only reads, and returns at
once: no network, no waiting. A line it gives for a settings key takes the place of the
core's line for that key.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

#: The states of a `Choice`.
ON, OFF, YOURS = "on", "off", "yours"
STATES = (ON, OFF, YOURS)
#: How often `ask_own` asks before it gives up.
TRIES = 3


@dataclass(frozen=True)
class Choice:
    """One line of the list.

    `state` is `on` (it runs, reads or refuses now), `off`, or `yours` (something of the
    person's own, and what became of it). `words` say what it is, in the person's words.
    `change` is the command that changes it, or several as `A, then B`. The list prints it
    after `label`, which is `off` for a line that is on, `on` for one that is off and
    `change it` for the person's own unless one is given (`turn it off`). A `change` of
    None says that only uninstalling the module takes it away: the list fills in that
    command, and what has to go first. `key` is the settings key, for a line that is a
    switch.
    """

    module: str
    state: str
    words: str
    change: str | None
    key: str | None = None
    label: str | None = None


def ask_own(module: str, question: str, *, suggest: bool) -> bool | None:
    """Ask the person `question` about something of their own that `module`'s setup would
    change: the only question a setup asks. True or False is their answer; an empty one is
    `suggest`. None when nothing was asked or nobody answered: no person is at the
    terminal, the module's setup has finished here before, the input ended, or three
    answers were neither yes nor no. On None the setup leaves what is the person's as it
    is.

    In a setup that `moxi install` runs, the terminal is the one the install was typed
    in, and a person is there when a person typed it (`moxi._install_person`). Called
    anywhere else, by a module's own setup command say, it goes by
    `moxi.terminal.person()`.

    `question` may be several lines, the last one the question itself; `[Y/n]` or `[y/N]`
    is added. Nothing is printed when nothing is asked."""
    from . import _install_person, modules
    from ._choice_list import note

    if modules.setup_ran(module):
        return None
    if not _install_person.person():
        note("own", module, "nobody")
        return None
    note("own", module, None)
    prompt = f"{question} {'[Y/n]' if suggest else '[y/N]'} "
    again = prompt.rpartition("\n")[2]
    for _ in range(TRIES):
        try:
            text = input(prompt).strip().lower()
        except EOFError:
            print()
            return None
        if text in ("", "y", "yes", "n", "no"):
            answer = suggest if not text else text in ("y", "yes")
            note("own", module, "yes" if answer else "no")
            return answer
        prompt = f"{text!r} is neither yes nor no. {again}"
    return None


def listed(modules: Iterable[str] | None = None) -> list[Choice]:
    """Every line of `modules`, by default of every module here, in the order of their
    names. Reads only. An install choice or a timer no install has settled yet has no
    line, and neither has what can't be read."""
    return read(modules)[0]


def read(modules: Iterable[str] | None = None) -> tuple[list[Choice], list[str]]:
    """`listed`, and one sentence for each part of it that can't be read."""
    from . import modules as found_modules, uninstall

    scanned = {found.name: found for found in found_modules.scan()}
    required = uninstall.required_here(scanned.values())
    lines: list[Choice] = []
    problems: list[str] = []
    for name in sorted(scanned if modules is None else set(modules) & set(scanned)):
        found = scanned[name]
        if found.state != found_modules.PRESENT:
            problems.append(f"{name}: not listed, it is {found.state}"
                            + (f": {found.reason}" if found.reason else ""))
            continue
        own = _own(found, problems)
        taken = {line.key for line in own if line.key}
        daemons, timers = _units(found, problems)
        parts = {"switches": lambda: _switches(found, timers),
                 "services": lambda: _services(found, daemons, timers),
                 "skills": lambda: _skills(found)}
        for part, made in parts.items():
            try:
                own += [line for line in made() if line.key not in taken]
            except Exception as exc:  # noqa: BLE001 - one part never costs the others
                problems.append(f"{name}: its {part} can't be read: {_reason(exc)}")
        lines += [_filled(line, required) for line in own]
    return lines, problems


def _own(found, problems: list[str]) -> list[Choice]:
    """The lines the module gives itself (`CHOICES`)."""
    if found.choices is None:
        return []
    from ._settle import _target

    try:
        lines = _target(found.choices)(os.environ)
        for line in lines:
            if not isinstance(line, Choice) or line.state not in STATES:
                raise TypeError(f"{line!r} is not a line of the list")
        return list(lines)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - the module's own code
        problems.append(f"{found.name}: its own entries can't be read: {_reason(exc)}")
        return []


def _units(found, problems: list[str]) -> tuple[dict[str, Mapping], dict[str, Mapping]]:
    """The module's own services and timers, by name, which its install writes: those it
    announces, and of those it declares at run time (`UNITS_FROM`) the ones that run a
    program of its own (`command`) and aren't off (`enabled`). One that names its program
    in full (`argv`) is what somebody registered, and no install chose it."""
    from .units import declarations

    daemons, timers = dict(found.daemons), dict(found.timers)
    if found.units_from is not None:
        try:
            declared = declarations(found.name)
        except Exception as exc:  # noqa: BLE001 - the module's own code
            problems.append(f"{found.name}: what it declares at run time can't be read: "
                            f"{_reason(exc)}")
        else:
            for own, every in ((daemons, declared.daemons), (timers, declared.timers)):
                own.update((name, entry) for name, entry in every.items()
                           if "command" in entry and entry.get("enabled", True))
    return daemons, timers


def _switches(found, timers: Mapping[str, Mapping]) -> list[Choice]:
    """One line for each settled install choice, and for the switch of each timer an
    install has met."""
    from . import _questions, config
    from .units import _state

    settled = set(_questions.entries(found.name))
    keys = {key: text for key, text in found.questions.items() if key in settled}
    for name, entry in timers.items():
        switch = entry.get("switch")
        if (switch and switch not in found.questions
                and _state.recorded(found.name, name) is not None):
            keys.setdefault(switch, _unit_words(name, entry))
    if not keys:
        return []
    schema = config.schema_for(found)
    settings = config.load(found.name, schema)
    return [_switch(found.name, key, text, schema, on=bool(settings[key]))
            for key, text in keys.items()]


def _switch(module: str, key: str, text: str, schema, *, on: bool) -> Choice:
    """The line of switch `key`; `text` names it where its setting has no `label`."""
    from .terminal import pasted_line

    spec = schema.keys.get(key) if schema is not None else None
    words = getattr(spec, "label", None) or _capital(text)
    line = getattr(spec, "line", None)
    if on and line:
        words += f": {_lower(first_sentence(line))}"
    change = pasted_line(["moxi", "config", "set", module, key, "false" if on else "true"])
    return Choice(module, ON if on else OFF, words, change, key)


def _services(found, daemons: Mapping[str, Mapping],
              timers: Mapping[str, Mapping]) -> list[Choice]:
    """One line for each service with a switch of its own, by that switch, and one for all
    the module's services and timers without a switch whose unit is written. A switch that
    is an install choice or a timer's too has its line already."""
    from . import config, units

    listed_already = {*found.questions, *(entry.get("switch")
                                          for entry in timers.values())}
    plain, switched = [], {}
    unswitched = {name: entry for name, entry in timers.items() if not entry.get("switch")}
    for name, entry in {**daemons, **unswitched}.items():
        words = _unit_words(name, entry)
        switch = entry.get("switch")
        if switch is None:
            if units.written(found.name, name) is not None:
                plain.append(words)
        elif switch not in listed_already:
            switched.setdefault(switch, words)
    lines = []
    if switched:
        schema = config.schema_for(found)
        settings = config.load(found.name, schema)
        lines = [_switch(found.name, key, words, schema, on=bool(settings[key]))
                 for key, words in switched.items()]
    if plain:
        lines.append(Choice(found.name, ON, _capital(_and(plain)), None))
    return lines


def _unit_words(name: str, entry: Mapping) -> str:
    """What a service or timer is, in its own words: its title, or how its `doc` begins."""
    return entry.get("title") or opening(entry.get("doc") or name).partition(" (")[0]


def _skills(found) -> list[Choice]:
    """One line for the module's skills: on where any is placed, off where none is. None
    where another owner places them."""
    from . import harnesses, place
    from ._settle import _skill_dirs

    if found.skills is None or not _skill_dirs(found)[0]:
        return []
    record = place._read_ledger().get(found.name, {})
    placed = {entry.get("harness") for entry in record.get("placed", {}).values()
              if isinstance(entry, dict) and not entry.get("dest")
              and place.from_package(found, entry.get("source") or "")}
    if placed:
        where = _and(sorted(harnesses.display_name(name) for name in placed if name))
        return [Choice(found.name, ON, f"Skills in {where}", None)]
    if record.get("handed"):
        return []
    return [Choice(found.name, OFF, "Its skills for your agents",
                   f"moxi install {found.name} --skills")]


def _filled(line: Choice, required: Mapping[str, list[str]]) -> Choice:
    """`line` with the uninstall that takes it away, where it names no command: one that
    goes through as things stand, so every module that needs this one goes first."""
    from dataclasses import replace

    from .uninstall import order_out, requirers_of

    if line.change is not None:
        return line
    order = order_out(line.module, required)
    if order is None:
        needed = _and(sorted(requirers_of(line.module, required)))
        return replace(line, change="", label=f"needed by {needed}")
    commands = [f"moxi uninstall {name}" for name in order]
    change = ", ".join(commands[:-1]) + (", then " if order[1:] else "") + commands[-1]
    if not order[1:]:
        return replace(line, change=change)
    what = "both" if len(order) == 2 else "all"
    return replace(line, change=change,
                   label=f"needed by {_and(sorted(order[:-1]))}; to remove {what}")


def not_installed(module: str | None = None) -> tuple[list[dict], list[dict]]:
    """The released first-party modules not installed here, each `{name, words, add}`:
    those `module` offers as extras of its own, with the opening words of what it says of
    each, then the others, with the catalogue's summary. Both are in name order."""
    from . import catalogue, modules
    from .cli import normalize

    here = {found.name: found for found in modules.scan()}
    absent = {entry.name: entry for entry in catalogue.load().entries
              if entry.name not in here and not entry.unreleased}
    by_extra = {normalize(name): name for name in absent}
    found = here.get(module)
    offers = []
    for extra, sentence in (found.optional.items() if found is not None else ()):
        name = by_extra.get(normalize(extra))
        if name is not None:
            offers.append(_row(name, opening(sentence)))
            del absent[name]
    offers.sort(key=lambda row: row["name"])
    return offers, [_row(name, absent[name].summary) for name in sorted(absent)]


def _row(name: str, words: str) -> dict:
    return {"name": name, "words": words, "add": f"moxi install {name}"}


# -- words ------------------------------------------------------------------------------------

def opening(sentence: str) -> str:
    """`sentence` up to its first colon, comma or full stop. One inside a word, such as a
    file name's, ends nothing."""
    return re.split(r"[:,.](?=\s|$)", sentence.strip(), maxsplit=1)[0]


def first_sentence(text: str) -> str:
    """`text` up to its first full stop, without it."""
    return re.split(r"\.(?=\s|$)", text.strip(), maxsplit=1)[0]


#: Names a sentence can begin with that keep their capital inside another.
_PROPER = ("Claude", "Codex", "Moxi")


def _lower(text: str) -> str:
    """`text` as it reads after a colon."""
    word = text.split(" ", 1)[0]
    kept = word.startswith(_PROPER) or word[1:] != word[1:].lower()
    return text if kept else text[:1].lower() + text[1:]


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _and(names: list[str]) -> str:
    """`a`, `a and b`, or `a, b and c`."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _reason(exc: BaseException) -> str:
    from ._settle import _one_line

    return _one_line(exc)


__all__ = [
    # keep-sorted start
    "Choice",
    "ask_own",
    "listed",
    # keep-sorted end
]
