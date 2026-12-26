"""usage's guards for turns: the worker ceiling (`moxi_usage.ceiling`) and the stop
(`moxi_usage.stop`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `usage`, so the guards' ids are
`usage.ceiling` and `usage.stop`. The ceiling covers every tool call of a subagent on
Claude, Codex, OpenCode (a child session's, through turns' plugin), Antigravity, Grok
Build and Muse Code, the harnesses where it can read a subagent's own size while the
subagent runs, and runs only when turned on: by usage's switch `ceiling.enabled`, which
the install asks about, or by naming `usage.ceiling` on turns' `guards.run`. The stop covers every tool call of the
main loop on Claude, Codex and OpenCode, and runs in a session whose launch stamped a stop mark
(`stop.on_for`), or where `guards.run` names `usage.stop`. Its self-relaunch mode permits
that relaunch as wrap-up; its queue mode leaves the next run to the queue. Each judge
raises when it can't check a call, and both declare `on_error = "allow"`: turns then lets
the call run. Both are named in `LOG_ONLY_BREAKS`, so the agent reads nothing of such a
fault, which it can do nothing about: the reason goes to turns' log and `moxi doctor
turns`, and to usage's own log. A check that turns' plugin in Claude Code can't send, or
gets no answer to in time, is only in Claude Code's debug log. The ceiling names no
Pi call, since on Pi it can't read a subagent's own size while the subagent runs, and no
Copilot call: a Copilot helper's size can be read while it runs, from its usage lines in
its session's file, but that has been seen only with a stand-in model, so the ceiling
doesn't cover Copilot until a run on a signed-in account has shown the size too. On Grok
its `*` reaches the hook in Grok's own folder only once
`moxi install turns` writes the hook with the ceiling on (`moxi_turns.grok_user`). The
ceiling's bound is `CEILING_DEADLINE_MS`, since with `ceiling.scopes` a check made by a
new process reads the agent's record from its start; the stop keeps turns' default.

`SETTING_KEYS` names, by guard, the settings of usage that can move its verdict. Places on
this machine (the ceiling's `handoff_roots` and `work_roots`) and launch stamps are not
settings here.

turns is reached through `moxi.modules.load`, since usage installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

from moxi import modules

from . import stop
from .ceiling import NAME, SWITCH

#: The ceiling judge's bound in milliseconds.
CEILING_DEADLINE_MS = 2000

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"usage's guards need turns, which is {_turns.state}")

GUARDS = (
    _turns.api.Guard(
        name=NAME,
        calls={"antigravity": ("*",), "claude": ("*",), "codex": ("*",),
               "grok": ("*",), "muse": ("*",), "opencode": ("*",)},
        who="agents",
        judge="moxi_usage.ceiling:judge", on_error="allow",
        deadline_ms=CEILING_DEADLINE_MS, switch=SWITCH,
        doc="Warn a subagent whose context has grown past ceiling.warn_tokens, and past "
            "ceiling.hard_tokens refuse its tools except to hand off."),
    _turns.api.Guard(
        name=stop.NAME, calls={"claude": ("*",), "codex": ("*",), "opencode": ("*",)},
        who="main", judge="moxi_usage.stop:judge",
        on_error="allow", sessions="moxi_usage.stop:on_for",
        doc="Past the session's stop mark, refuse every tool but wrap-up: git's wrap-up "
            "forms, the hand-in notes, comms, the mode's way out and the commands "
            "stop.allow_commands lists."),
)

#: The guards whose failed check gives the agent no line: a fault in a mark is the user's
#: to fix, not the agent's. A turns that doesn't read this gives the line.
LOG_ONLY_BREAKS = (NAME, stop.NAME)

#: What each judge imports as it judges, for a check that is a process of its own.
LOADS_FIRST = {
    NAME: "moxi_usage.ceiling:load_first",
    stop.NAME: "moxi_usage.stop:load_first",
}

#: The settings of usage that can move each guard's verdict, through its switch, its
#: `sessions` function or its judge, by the guard's name. `model` holds the price rows a
#: mark is worked out from.
SETTING_KEYS = {
    "ceiling": ("ceiling.allow_commands", "ceiling.deny_text", "ceiling.enabled",
                "ceiling.hard_tokens", "ceiling.return_tools", "ceiling.scopes",
                "ceiling.warn_tokens", "ceiling.warning_text", "model"),
    "stop": ("model", "stop.allow_commands", "stop.deny_text"),
}

__all__ = [
    "CEILING_DEADLINE_MS",
    "GUARDS",
    "LOADS_FIRST",
    "LOG_ONLY_BREAKS",
    "SETTING_KEYS",
]
