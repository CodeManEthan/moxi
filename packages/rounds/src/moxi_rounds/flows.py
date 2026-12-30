"""Flows: the steps rounds defines, the four flows it ships, and the check of a flow a
config file writes.

A flow is a named list of step entries. An entry is a table: `step` names one of rounds'
twelve steps or a step of the user's own, and the other keys say who does it, at which
model tier and what they read first. A step of the user's own has one of two shapes: a
report someone writes (`does = "report"`) or a command rounds runs (`does = "command"`,
with its `argv`). Both are done before `finish`.

`names(steps)` gives the steps a flow lists and `has(steps, step)` says whether the flow
has a step, listed or not: four steps come with `build`, one with `verify-design` and
`fix` with `verify-build`. A flow's `build` entry may leave out `render`, `ratify` or
both of the steps that come with it, by its `without` key (`WITHOUT`); `has` then says
the flow has no such step, and every reader of a round's steps asks there.
`entry_of(steps, step)` gives the entry a flow has for a step: its own, else the default entry of a step it has without listing it
(`DEFAULT_ENTRIES`, which holds `render`'s: the judge, at the second tier, its re-check
at the third; and for `fix`, the builder at the tier of the flow's `build` entry).

**The `fix` step** of a stage is the fixer's pass over the findings a checker sent to a
fixer (`fix_step`). A flow may list it to set `by`, `model` and `reads`; it then stands
where it is listed, and needs `verify-build`. A step of the user's own called `fix`, an
entry with `does`, stays the user's step (`is_user_step`), and that flow has no
built-in `fix` step. The built-in flow named `fix` is another thing.

`read(settings)` gives every flow by name as plain lists of tables, the built-in ones
first; a flow the config names like a built-in one stands in its place. `check(settings)`
refuses a flow the rest of rounds could not follow, and a tier that names no flow.

`recorded(steps)` gives a flow's steps as a round's record holds them: each word of a
command step's argv that is a path under the home folder in its `~` form.
"""

from __future__ import annotations

import copy
import re

from moxi.config import ConfigError

from . import places

#: A step done once for the round.
ROUND = "round"
#: A step done once for each build.
STAGE = "stage"

#: The twelve steps rounds defines, each with what it is done for.
STEPS = {
    "design": ROUND,
    "verify-design": ROUND,
    "docket": ROUND,
    "commission": STAGE,
    "build": STAGE,
    "check": STAGE,
    "render": STAGE,
    "verify-build": STAGE,
    "fix": STAGE,
    "finish": STAGE,
    "ratify": ROUND,
    "retro": ROUND,
}
#: The two steps a checker does, which also take `recheck_model`.
VERIFY_STEPS = ("verify-design", "verify-build")
#: The steps whose entry takes `recheck_model`: the checker's two and `render`.
RECHECK_STEPS = VERIFY_STEPS + ("render",)
#: The two steps that are the operator's, which take no `by`.
OPERATOR_STEPS = ("docket", "ratify")
#: The steps a flow has without listing them: the first four whenever it has `build`,
#: `docket` whenever it has `verify-design`, `fix` whenever it has `verify-build`.
UNLISTED_STEPS = ("commission", "check", "render", "ratify", "docket", "fix")
#: The steps that come with `build` which a flow's `build` entry may leave out, by
#: naming them in its `without` list.
WITHOUT = ("render", "ratify")
#: The entry of a step a flow has without listing it, for the steps that have one.
DEFAULT_ENTRIES = {
    "render": {"step": "render", "by": "judge", "model": "second",
               "recheck_model": "third"},
}

#: The two things a step of the user's own may be.
REPORT = "report"
COMMAND = "command"
DOES = (REPORT, COMMAND)
#: The one step a user's own step may come before.
BEFORE = "finish"

#: What a user's own step may be called.
_USER_STEP_NAME = re.compile(r"[a-z0-9-]+\Z")

#: The flows rounds ships, lightest first.
BUILT_IN = {
    "track": [
        {"step": "build", "by": "builder", "model": "second",
         "without": ["render", "ratify"]},
        {"step": "finish", "by": "builder"},
    ],
    "fix": [
        {"step": "build", "by": "builder", "model": "second"},
        {"step": "verify-build", "by": "checker", "model": "third"},
        {"step": "finish", "by": "builder"},
    ],
    "small": [
        {"step": "design", "by": "lead", "model": "second"},
        {"step": "build", "by": "builder", "model": "second"},
        {"step": "verify-build", "by": "checker", "model": "second",
         "recheck_model": "third"},
        {"step": "finish", "by": "builder"},
        {"step": "retro", "by": "worker", "model": "third"},
    ],
    "full": [
        {"step": "design", "by": "lead", "model": "second"},
        {"step": "verify-design", "by": "checker", "model": "second",
         "recheck_model": "third"},
        {"step": "build", "by": "builder", "model": "second"},
        {"step": "verify-build", "by": "checker", "model": "second",
         "recheck_model": "third"},
        {"step": "finish", "by": "builder"},
        {"step": "retro", "by": "worker", "model": "third"},
    ],
}


#: The step a checker's findings tagged `fix` go to. A step of the user's own may have
#: its name: an entry of that name with `does` is the user's step.
FIX = "fix"


def is_user_step(entry) -> bool:
    """True when step entry `entry` names a step of the user's own: a name that is none
    of the twelve, or `fix` with `does`, a step of the user's own of that name."""
    return entry["step"] not in STEPS or (entry["step"] == FIX and "does" in entry)


def names(steps) -> tuple[str, ...]:
    """The names of the steps the entries `steps` list, in their order."""
    return tuple(str(entry.get("step")) for entry in steps)


def has(steps, step: str) -> bool:
    """Whether a flow whose entries are `steps` has the step `step`: it lists it, or
    the step is one a flow has without listing it. `commission`, `check`, `render` and
    `ratify` come with `build`, `docket` with `verify-design` and `fix` with
    `verify-build`. A step the `build` entry names in `without` does not come with it."""
    listed = names(steps)
    if step in listed:
        return True
    if step == "docket":
        return "verify-design" in listed
    if step == FIX:
        return "verify-build" in listed
    if step not in UNLISTED_STEPS or "build" not in listed:
        return False
    return step not in left_out(steps)


def left_out(steps) -> tuple[str, ...]:
    """The steps the `build` entry of a flow whose entries are `steps` leaves out, as
    its `without` key names them; empty where the flow has no `build` entry or the entry
    has no such key."""
    for entry in steps:
        if entry.get("step") == "build":
            named = entry.get("without")
            return tuple(str(one) for one in named) if isinstance(named, list) else ()
    return ()


def entry_of(steps, step: str) -> dict | None:
    """The entry a flow whose entries are `steps` has for the step `step`: the one it
    lists, else the default entry of a step it has without listing it, else None. The
    default entry of `fix` is the builder's, at the `model` of the flow's `build` entry.
    The entry is the caller's to read, not to change."""
    for entry in steps:
        if entry.get("step") == step:
            return entry
    if step in DEFAULT_ENTRIES and has(steps, step):
        return DEFAULT_ENTRIES[step]
    if step == FIX and has(steps, step):
        built = next((entry for entry in steps if entry.get("step") == "build"), {})
        made = {"step": FIX, "by": "builder"}
        if built.get("model") is not None:
            made["model"] = built["model"]
        return made
    return None


def read(settings) -> dict[str, list[dict]]:
    """Every flow by name, each a list of step entries: the built-in flows, then the
    config's own, one named like a built-in standing in its place. The lists are the
    caller's to keep or change."""
    flows = copy.deepcopy(BUILT_IN)
    for name, flow in settings["flows"].items():
        flows[name] = copy.deepcopy(flow["steps"])
    return flows


def recorded(steps) -> list[dict]:
    """A copy of the step entries `steps` as a round's record holds them: each word of a
    command step's `argv` that is the home folder or a path under it in its `~` form,
    every other word and key as it is. Two lists of steps that name the same commands
    are equal once both are read through this."""
    entries = copy.deepcopy(list(steps))
    for entry in entries:
        argv = entry.get("argv") if isinstance(entry, dict) else None
        if isinstance(argv, list):
            entry["argv"] = [places.contract_home(word) if isinstance(word, str) else word
                             for word in argv]
    return entries


def check(settings) -> None:
    """Refuse a flow of `settings` that is not a list of well-formed steps or that leaves
    out a step another of its steps needs, and a tier that names no flow. Raises
    `moxi.config.ConfigError` naming the key and the fix."""
    file = settings.file
    for name, flow in settings["flows"].items():
        _check_flow(file, f"flows.{name}", flow)
    known = read(settings)
    for tier in settings["tiers"]:
        if tier not in known:
            raise ConfigError(
                file, "tiers", f"names {tier!r}, which is no flow",
                f"name only flows ({', '.join(known)}), or add [flows.{tier}]")


def _check_flow(file, key, flow) -> None:
    if not isinstance(flow, dict):
        raise ConfigError(file, key, f"is {kind_of(flow)}, not a table",
                          f"write it as a [{key}] table with a `steps` list")
    for other in flow:
        if other != "steps":
            raise ConfigError(file, f"{key}.{other}", "is not a key of a flow",
                              "remove it; a flow holds `steps` and nothing else")
    steps = flow.get("steps")
    if not isinstance(steps, list):
        raise ConfigError(
            file, f"{key}.steps",
            "is missing" if steps is None else f"is {kind_of(steps)}, not a list",
            "give the flow's steps as a list of tables, each with `step`")
    names = []
    for index, entry in enumerate(steps):
        names.append(_check_entry(file, f"{key}.steps[{index}]", entry))
    key = f"{key}.steps"
    for name in names:
        if names.count(name) > 1:
            raise ConfigError(file, key, f"lists the step {name!r} twice",
                              "list each step once")
    user = [str(entry.get("step")) for entry in steps if is_user_step(entry)]
    if "verify-design" in names and "design" not in names:
        raise ConfigError(file, key, "has `verify-design` and no `design`",
                          "add a `design` step, or remove `verify-design`")
    for name in ("render", "verify-build", "finish", *user):
        if name in names and "build" not in names:
            raise ConfigError(file, key, f"has {name!r} and no `build`",
                              f"add a `build` step, or remove {name!r}")
    if FIX in names and FIX not in user and "verify-build" not in names:
        raise ConfigError(file, key, "has `fix` and no `verify-build`: the fix step "
                                     "fixes what a verification of the build sent back",
                          "add a `verify-build` step, or remove `fix`")
    if "build" in names and "finish" not in names:
        raise ConfigError(file, key, "has `build` and no `finish`",
                          "add a `finish` step, or remove `build`")
    for name in left_out(steps):
        if name in names:
            raise ConfigError(
                file, key, f"lists the step {name!r}, which its `build` entry leaves "
                           "out with `without`",
                f"remove the {name!r} step, or take {name!r} out of `without`")


def _check_entry(file, key, entry) -> str:
    """Check one step entry and return the step's name."""
    if not isinstance(entry, dict):
        raise ConfigError(file, key, f"is {kind_of(entry)}, not a table",
                          'write each step as a table: { step = "build", by = '
                          '"builder" }')
    name = entry.get("step")
    if not isinstance(name, str) or not name:
        raise ConfigError(file, f"{key}.step",
                          "is missing" if name is None else "is not a step's name",
                          f"name one of {', '.join(STEPS)}, or a step of your own")
    if name in STEPS and not is_user_step(entry):
        allowed = ["step", "by", "model", "reads"]
        if name in RECHECK_STEPS:
            allowed.append("recheck_model")
        if name in OPERATOR_STEPS:
            allowed.remove("by")
        if name == "build":
            allowed.append("without")
        for other in entry:
            if other not in allowed:
                raise ConfigError(
                    file, f"{key}.{other}", f"is not a key of the step {name!r}",
                    f"remove it; {name!r} takes {_listed(allowed)}")
    else:
        _check_user_step(file, key, name, entry)
    for text, what in (("by", "the name of who does it"), ("model", "a tier's name"),
                       ("recheck_model", "a tier's name")):
        value = entry.get(text)
        if text in entry and (not isinstance(value, str) or not value):
            raise ConfigError(
                file, f"{key}.{text}",
                "is empty" if value == "" else f"is {kind_of(value)}, not a name",
                f"give {what}, or leave the key out")
    if "reads" in entry and not _strings(entry["reads"]):
        raise ConfigError(file, f"{key}.reads", "is not a list of strings",
                          "give each line to read as a string")
    if "without" in entry:
        _check_without(file, f"{key}.without", entry["without"])
    return name


def _check_without(file, key, value) -> None:
    """Refuse a `without` that is not a list of the steps a `build` entry may leave
    out."""
    fix = f"name only {_listed(WITHOUT)}, the steps `build` may leave out"
    if not isinstance(value, list):
        raise ConfigError(file, key, f"is {kind_of(value)}, not a list", fix)
    for index, name in enumerate(value):
        if name not in WITHOUT:
            raise ConfigError(
                file, f"{key}[{index}]",
                f"is {name!r}, which is no step `build` may leave out"
                if isinstance(name, str) else f"is {kind_of(name)}, not a step's name",
                fix)


def _check_user_step(file, key, name, entry) -> None:
    """Check the entry of a step of the user's own: its name and its shape."""
    if not _USER_STEP_NAME.match(name):
        raise ConfigError(
            file, f"{key}.step",
            f"is {name!r}, which is none of rounds' steps and not a name a step of your "
            "own may have",
            f"name one of {', '.join(STEPS)}, or call your own step by lower-case "
            "letters, digits and `-`")
    does = entry.get("does")
    if does not in DOES:
        raise ConfigError(
            file, f"{key}.does",
            f"is missing, and {name!r} is none of rounds' steps" if does is None
            else f"is {does!r}, which it cannot be",
            f'say what your step is: does = "{REPORT}" or does = "{COMMAND}"')
    if entry.get("before") != BEFORE:
        raise ConfigError(
            file, f"{key}.before",
            "is missing" if "before" not in entry
            else f"is {entry['before']!r}, which it cannot be",
            f'write before = "{BEFORE}": a step of your own is done before `{BEFORE}`')
    allowed = ["step", "does", "before", "by", "model", "reads"]
    if does == COMMAND:
        allowed += ["argv", "timeout_s"]
    for other in entry:
        if other not in allowed:
            raise ConfigError(
                file, f"{key}.{other}", f"is not a key of a {does} step",
                f"remove it; a {does} step takes {_listed(allowed)}")
    if does == COMMAND:
        check_argv(file, f"{key}.argv", entry.get("argv"))
        check_timeout(file, f"{key}.timeout_s", entry.get("timeout_s"))


def check_argv(file, key, argv) -> None:
    """Refuse an `argv` that is not a list of strings with a command first."""
    if argv is None:
        raise ConfigError(file, key, "is missing",
                          'give the command as a list: argv = ["./run.sh", "{tip}"]')
    if not _strings(argv) or not argv or not argv[0]:
        raise ConfigError(file, key, "is not a command",
                          "give a list of strings, the command first")


def check_timeout(file, key, timeout_s) -> None:
    """Refuse a `timeout_s` that is set and is not a whole number of seconds above 0."""
    if timeout_s is None:
        return
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or timeout_s <= 0:
        raise ConfigError(file, key, "is not a number of seconds",
                          "give a whole number above 0, or leave the key out")


def _strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _listed(names) -> str:
    return ", ".join(f"`{name}`" for name in names)


def kind_of(value) -> str:
    """What `value` is, in the words of the file it came from."""
    kinds = ((bool, "a boolean"), (int, "an int"), (float, "a float"), (str, "a string"),
             (list, "a list"), (dict, "a table"))
    return next((text for kind, text in kinds if isinstance(value, kind)), "a value")


__all__ = [
    # keep-sorted start
    "BEFORE",
    "BUILT_IN",
    "COMMAND",
    "DEFAULT_ENTRIES",
    "DOES",
    "FIX",
    "OPERATOR_STEPS",
    "RECHECK_STEPS",
    "REPORT",
    "ROUND",
    "STAGE",
    "STEPS",
    "UNLISTED_STEPS",
    "VERIFY_STEPS",
    "WITHOUT",
    "check",
    "check_argv",
    "check_timeout",
    "entry_of",
    "has",
    "is_user_step",
    "kind_of",
    "left_out",
    "names",
    "read",
    "recorded",
    # keep-sorted end
]
