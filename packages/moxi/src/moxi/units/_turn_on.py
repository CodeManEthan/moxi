"""The core's fence on turning a unit on through `moxi config set`, `unset` and `answer`.

A change of a module's setting turns a unit on when the setting is the switch of one of
its timers or daemons (a daemon's `switch`, or the key its socket's `start` names in its
login form), or the switch key of a foreign timer the module wrapped (`wraps`), and that
switch reads off now and on after the change (`turned_on`). Such a change is refused
(`refusal`) unless the run is the person's own (`moxi.terminal.person()`), or it is the
Settings page's own write for a page signed in at the person's own terminal
(`page_person`). Turning off, and every other change, is never refused here.

The refusal names `moxi services enable` for each unit when services is installed, since
services asks the operator's approval and then sets the switch itself, through
`moxi.config.set_value`, which this fence does not judge. Without services it says the
turn-on is the operator's, at their own terminal.

The Settings page runs `moxi config set`, `unset` or `answer` as a child of ui's shell,
whose walk finds the shell above it, so the person test fails there. For a page session
that carries the person's mark, the shell puts `UI_PERSON_ENV` set to `1` on that one
child. Any program can set a variable, so it counts only together with two reads of the
run itself: no agent harness above it (`moxi.terminal.agent()`), and ui's own program or
unit the first thing the walk meets above it, the start mark aside (`first_module`).
"""

from __future__ import annotations

#: The variable ui's Settings page puts on its own `moxi config` write child, set to `1`,
#: for a page session signed in where the person test held. The core can't import ui, so
#: it names ui's variable here.
UI_PERSON_ENV = "MOXI_UI_PERSON"  # noqa: MX2 -- the core cannot import ui
#: The module whose program or unit must be the first the walk meets above that child.
PAGE_MODULE = "ui"
#: The module that turns a unit on with the operator's approval.
SERVICES = "services"


def turned_on(module: str, key: str, op: str, value=None) -> list[tuple[str, str]]:
    """The units of `module` that `moxi config set MODULE KEY VALUE` (`op` "set", `value`
    as typed) or `unset` (`op` "unset") would turn on: `(kind, name)` for each declared
    timer and daemon, and each foreign timer the module wrapped (by its record name, kind
    `timer`), whose switch `key` sets and which reads off now and on after. Reads only;
    raises `moxi.config.ConfigError` for a value the key refuses."""
    from .. import config

    switches = _switches(module, key)
    if not switches or op not in ("set", "unset"):
        return []
    schema, _ = config._schema_of(module)
    if op == "set":
        _, _, new = config._prepared(schema, module, key, value, config._config_file(module),
                                     text=True)
        after = config.check_text(module, schema, config.draft_text(module, [(key, new)])[0])
    else:
        after = config.check_text(module, schema, "")
    now = config.load(module, schema)
    return [(kind, name) for kind, name, switch in switches
            if bool(after[switch]) and not bool(now[switch])]


def _switches(module: str, key: str) -> list[tuple[str, str, str]]:
    """`(kind, name, switch)` for each unit of `module` whose switch `key` sets."""
    from .. import modules
    from ..modules import login_switch
    from ._declare import is_switch_of, merge
    from ._types import DeclarationError
    from ._wrap import wraps

    found = modules.load(module)
    if found.state != modules.PRESENT:
        return []
    try:
        merged = merge(found)
        timers, daemons = merged.timers, merged.daemons
    except DeclarationError:
        timers, daemons = found.timers, found.daemons
    out = []
    for name, entry in timers.items():
        switch = entry.get("switch")
        if switch and is_switch_of(key, switch):
            out.append(("timer", name, switch))
    for name, entry in daemons.items():
        for switch in dict.fromkeys((entry.get("switch"), login_switch(entry))):
            if switch and is_switch_of(key, switch):
                out.append(("daemon", name, switch))
    try:
        wrapped = wraps(module)
    except (OSError, NotImplementedError):
        wrapped = {}
    for found_wrap in wrapped.values():
        if is_switch_of(key, found_wrap.key):
            out.append(("timer", found_wrap.name, found_wrap.key))
    return out


def refusal(module: str, key: str, op: str, value=None) -> str | None:
    """The refusal of a `set` or `unset` of `module`'s `key` that would turn one of its
    units on (`turned_on`) from a run that is neither the person's own nor the Settings
    page's marked write (`page_person`), else None. A change the key refuses, or one that
    turns nothing on, is left to the change itself."""
    from .. import config, names, terminal

    if module == names.HARNESS or op not in ("set", "unset"):
        return None
    try:
        units = turned_on(module, key, op, value)
    except config.ConfigError:
        return None
    if not units or terminal.person() or page_person():
        return None
    return refused_text(module, units)


def refused_text(module: str, units: list[tuple[str, str]]) -> str:
    """The refusal's text for `units` of `module`, as `turned_on` gives them: it names
    `moxi services enable` for each when services is installed here."""
    from .. import modules

    kinds = {kind for kind, _ in units}
    what = "a timer" if kinds == {"timer"} else "a daemon" if kinds == {"daemon"} else (
        "a timer and a daemon")
    if modules.present(SERVICES):
        ids = " ".join(f"{module}/{name}" for _, name in dict.fromkeys(units))
        return (f"Turning {what} on from here goes through `moxi services enable {ids}`, "
                "which asks the operator's approval.")
    return f"Turning {what} on is for the operator, at their own terminal."


def page_person(env=None, view=None, run=None) -> bool:
    """Whether this run is the Settings page's write for a page signed in at the
    person's own terminal: `UI_PERSON_ENV` is `1` in `env` (default: the environment
    this process started with), no agent harness is above `run` (default: this
    process), and the first Moxi program or unit the walk meets above it, the start mark
    aside, is ui's (module doc). `view` is the process view both reads use."""
    from .. import _mark
    from ..terminal import _view, _walk

    env = _mark.start_env if env is None else env
    if not env or env.get(UI_PERSON_ENV) != "1":
        return False
    view = _view.default_view() if view is None else view
    if _walk.agent(view, run) is not None:
        return False
    return _walk.first_module(view, run) == PAGE_MODULE
