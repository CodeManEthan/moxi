"""The command forms and table file used by manifest hooks with a runner."""

from __future__ import annotations

import json
import math
import re
import shlex
from pathlib import Path

from moxi import paths
from moxi.files import atomic_write

from moxi_loadout import grok_calls, matchers, stores

SCRIPT = "moxi-loadout-hook"
GROK_FILE = Path("hooks", "moxi-loadout.json")
RUNNER_MISSING = "The Loadout hook runner is missing"
_GROK_HOOK_NAME_ENV = "GROK_HOOK_NAME"
_PREFIX = f'[ -z "${_GROK_HOOK_NAME_ENV}" ] || [ ! -x '
# A word as shlex.quote writes it, including concatenated quotes for apostrophes.
_WORD = r"""(?:[\w@%+=:,./-]|'[^']*'|"'")+"""
_SHARED = re.compile(
    re.escape(_PREFIX) + rf"{_WORD} \] \|\| exec {_WORD} grok {_WORD} {_WORD}; (.*)",
    re.DOTALL,
)


def invocation(name: str) -> list[str]:
    """The runner and its arguments, all paths resolved in this environment."""
    return [str(paths.script(SCRIPT)), "grok", str(stores.hooks_path()), name]


def shared_command(command: str, argv: list[str]) -> str:
    """Dispatch in Grok with the runner present. Run the original shell text otherwise."""
    return f"{_PREFIX}{shlex.quote(argv[0])} ] || exec {shlex.join(argv)}; {command}"


def plain_command(command: str) -> str:
    """The person's shell text, including when read back from the shared command."""
    found = _SHARED.fullmatch(command)
    return found[1] if found else command


def hook_data(event: str, matcher: str, command: str, timeout_s: int | None) -> dict:
    from moxi_loadout.hook_runner import default_timeout_s

    return {"event": event, "matcher": matcher, "command": command,
            "timeout": default_timeout_s(event) if timeout_s is None else timeout_s}


def grok_group(hook: dict, command: str, args: list[str], *, translate: bool,
               windows: bool) -> dict:
    """One Grok hook group, with time for the runner to stop its command."""
    matcher = hook["matcher"]
    if translate:
        matcher = _grok_matcher(hook["event"], matcher, windows=windows)
    handler = {"type": "command", "command": command,
               "timeout": math.ceil(hook["timeout"]) + int(translate)}
    if args:
        handler["args"] = args
    return ({"matcher": matcher} if matcher else {}) | {"hooks": [handler]}


def _grok_matcher(event: str, matcher: str, *, windows: bool) -> str:
    """A narrower matcher only where every selected call has a known Grok name."""
    names = grok_calls.matcher_names(matcher)
    if not names:
        return ""
    if event == "SessionStart":
        return "|".join(raw for raw, claude in grok_calls.EVENT_RENAMES[event].items()
                        if claude in names)
    if event not in grok_calls.TOOL_EVENTS or matchers.means_mcp(matcher):
        return ""
    calls = [(own, call) for own, shapes in grok_calls.CALLS.items() for call in shapes
             if call.matching(own, names.__contains__, windows=windows)]
    if any(not (call.native or own in call.hits) for own, call in calls):
        return ""
    return "|".join(sorted({own for own, _ in calls}))


def table_problems(wanted: dict[str, dict]) -> dict[str, str]:
    """Why each requested hook can't use the table that stands right now."""
    from moxi_loadout.hook_runner import hook_values

    if not wanted:
        return {}
    try:
        table = json.loads(stores.hooks_path().read_text(encoding="utf-8"))["hooks"]
        if not isinstance(table, dict):
            raise ValueError
    except FileNotFoundError:
        return dict.fromkeys(wanted, "The Loadout hook table is missing")
    except (OSError, KeyError, TypeError, ValueError):
        return dict.fromkeys(wanted, "The Loadout hook table can't be read")

    problems = {}
    for name, expected in wanted.items():
        if name not in table:
            problems[name] = f"The Loadout hook table has no entry for {name}"
            continue
        try:
            if hook_values(table[name]) != hook_values(expected):
                problems[name] = f"The Loadout hook table has an out-of-date entry for {name}"
        except (KeyError, TypeError, ValueError):
            problems[name] = f"The Loadout hook table has an invalid entry for {name}"
    return problems


def write_table(data: dict) -> None:
    """Write only the commands recorded in the ledger. An empty table goes away."""
    path = stores.hooks_path()
    hooks = {record["item"].removeprefix("hook:"): record["runner_hook"]
             for record in data.get("entries", ())
             if isinstance(record, dict) and record.get("runner_hook")}
    if not hooks:
        path.unlink(missing_ok=True)
        return
    body = (json.dumps({"hooks": hooks, "rules": {}}, indent=2, sort_keys=True) + "\n").encode()
    try:
        if path.read_bytes() == body:
            return
    except FileNotFoundError:
        pass
    stores.state_dir(create=True)
    atomic_write(path, body)
