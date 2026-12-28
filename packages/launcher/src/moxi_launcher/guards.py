"""The launcher's guards for turns: the wake guard (`moxi_launcher.wake`), the declare
guard (`moxi_launcher.declare_guard`), the scope-leave guard (`moxi_launcher.scope_leave`),
the queue-foreground guard (`moxi_launcher.queue_foreground`) and the writing-rules
guard (`moxi_launcher.writing_rules`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `launcher`, so the guards' ids are
`launcher.wake`, `launcher.declare`, `launcher.scope-leave`, `launcher.queue-foreground`,
and `launcher.writing-rules`. The wake, declare and scope-leave guards each cover Claude
Code's `Bash` and `PowerShell` and Codex's `Bash`, main loop and subagents. The wake
guard's pre-filter passes only a command holding a kill-family word; it runs where cache
loads and the launcher's setting `wake_guard.enabled` isn't false (`wake.on_for`), or
where turns' `guards.run` names `launcher.wake`. The declare guard's pre-filter passes
only a command holding the word `launcher`; it runs where the launcher's setting
`declare_guard.enabled` is true, or where turns' `guards.run` names `launcher.declare`. A
break lets the call run. The scope-leave guard's pre-filter passes only a command holding
a word it could refuse on or a script it could open; it runs where the launcher's setting
`scope_guard.enabled` is true, or where turns' `guards.run` names `launcher.scope-leave`.
A break lets the call run. The queue-foreground guard covers Claude Code's `Bash`,
`PowerShell`, `Monitor`, `Agent` and `Task`, main loop and subagents, and refuses only a
call whose environment holds the queue-job stamp; it runs where a session's environment
holds that stamp and the launcher's setting `foreground_guard.enabled` isn't false
(`queue_foreground.on_for`). The writing-rules guard records reads and checks draft
writes, git commits, and pull request, comment, review and release writes through
gh or glab in sessions stamped with a writing skill. A break lets the call run.

`SETTING_KEYS` names, by guard, the launcher's setting that can move its verdict: its
switch, or the one its `sessions` function reads. That function reads it without the
launcher's check of the relaunch environment (`settings.unchecked`), so a wrong relaunch
key doesn't move it. No judge reads a setting.

turns is reached through `moxi.modules.load`, since the launcher installs it only as an
extra; turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

from moxi import modules

from . import declare_guard, queue_foreground, scope_leave, writing_rules
from .wake import CALLS, DEADLINE_MS, MATCH, NAME

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"the launcher's guards need turns, which is {_turns.state}")

GUARDS = (
    _turns.api.Guard(
        name=NAME, calls=CALLS, who="any", match=MATCH, match_flags="i",
        judge="moxi_launcher.wake:judge", on_error="allow", deadline_ms=DEADLINE_MS,
        sessions="moxi_launcher.wake:on_for",
        doc="Refuse a shell call that would end processes under another live session "
            "whose cache is cold, since ending them would give it a turn on a cold cache."),
    _turns.api.Guard(
        name=declare_guard.NAME, calls=declare_guard.CALLS, who="any",
        match=declare_guard.MATCH, match_flags="i", judge="moxi_launcher.declare_guard:judge",
        on_error="allow", deadline_ms=declare_guard.DEADLINE_MS,
        switch=declare_guard.SETTING,
        doc="Refuse an agent's moxi launcher run that carries no --declaration, naming "
            "moxi launcher declare, the step that gives one."),
    _turns.api.Guard(
        name=scope_leave.NAME, calls=scope_leave.CALLS, who="any",
        match=scope_leave.MATCH, match_flags="i", judge="moxi_launcher.scope_leave:judge",
        on_error="allow", deadline_ms=scope_leave.DEADLINE_MS, switch=scope_leave.SETTING,
        doc="Refuse an agent's plain systemd-run --user outside a Moxi slice, systemctl "
            "--user start of a unit not Moxi's, and ssh to this machine."),
    _turns.api.Guard(
        name=queue_foreground.NAME, calls=queue_foreground.CALLS, who="any",
        judge="moxi_launcher.queue_foreground:judge", on_error="allow",
        deadline_ms=queue_foreground.DEADLINE_MS,
        sessions="moxi_launcher.queue_foreground:on_for",
        doc="Refuse a queue session's background shell, Monitor or background subagent, "
            "which would die when the session's turn ends."),
    _turns.api.Guard(
        name=writing_rules.NAME, calls=writing_rules.CALLS, who="any",
        judge="moxi_launcher.writing_rules:judge", on_error="allow",
        sessions="moxi_launcher.writing_rules:on_for",
        doc="Ask an approved writer to read the applicable rules before saving drafts, "
            "committing, or writing pull requests, comments, reviews or releases with gh or glab."),
)

#: Each guard's settings of the launcher that can move its verdict, by its name: what
#: turns' `setting_keys` carries to a cloud session's setup.
SETTING_KEYS = {
    # keep-sorted start
    "declare": ("declare_guard.enabled",),
    "queue-foreground": ("foreground_guard.enabled",),
    "scope-leave": ("scope_guard.enabled",),
    "wake": ("wake_guard.enabled",),
    "writing-rules": (),
    # keep-sorted end
}

__all__ = [
    # keep-sorted start
    "GUARDS",
    "SETTING_KEYS",
    # keep-sorted end
]
