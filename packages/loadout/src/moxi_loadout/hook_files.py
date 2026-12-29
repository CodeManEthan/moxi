"""The command forms and table file used by manifest hooks with a runner."""

from __future__ import annotations

import json
import math
import re
import shlex
from pathlib import Path

from moxi import paths
from moxi.files import atomic_write

from moxi_loadout import grok_calls, hook_calls, matchers, stores, takes

SCRIPT = "moxi-loadout-hook"
GROK_FILE = Path("hooks", "moxi-loadout.json")
RUNNER_MISSING = "The Loadout hook runner is missing"
_GROK_HOOK_NAME_ENV = "GROK_HOOK_NAME"
_PREFIX = f'[ -z "${_GROK_HOOK_NAME_ENV}" ] || [ ! -x '
# A word as shlex.quote writes it, including concatenated quotes for apostrophes.
_WORD = r"""(?:[\w@%+=:,./-]|'[^']*'|"'")+"""
_SHARED = re.compile(
    re.escape(_PREFIX) + rf"{_WORD} \] \|\| exec (?P<argv>{_WORD} grok {_WORD} {_WORD}); (?P<plain>.*)",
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
    return found["plain"] if found else command


def matchers_overlap(event: str, first: str, second: str) -> bool:
    """Whether two groups on one event could run for the same call."""
    left, right = hook_calls.matcher_names(first), hook_calls.matcher_names(second)
    if event in hook_calls.NO_MATCHER or not left or not right:
        return True
    if set(left).intersection(right):
        return True
    if event not in hook_calls.TOOL_EVENTS:
        return False
    if {takes.CLAUDE_ALIASES.get(name, name) for name in left}.intersection(
        takes.CLAUDE_ALIASES.get(name, name) for name in right
    ):
        return True
    return any(row.matching(own, left.__contains__) and row.matching(own, right.__contains__)
               for own, rows in grok_calls.CALLS.items() for row in rows)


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
    names = hook_calls.matcher_names(matcher)
    if not names:
        return ""
    if event == "SessionStart":
        return "|".join(raw for raw, claude in grok_calls.EVENT_RENAMES[event].items()
                        if claude in names)
    if event not in hook_calls.TOOL_EVENTS or matchers.means_mcp(matcher):
        return ""
    calls = [(own, call) for own, shapes in grok_calls.CALLS.items() for call in shapes
             if call.matching(own, names.__contains__, windows=windows)]
    if any(not (call.native or own in call.hits) for own, call in calls):
        return ""
    return "|".join(sorted({own for own, _ in calls}))


def table_problems(wanted: dict[str, dict]) -> dict[str, str]:
    """Why each requested hook can't use the table that stands right now."""
    from moxi_loadout.hook_runner import hook_selectors, hook_values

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
            hook_selectors(table[name])
            if hook_values(table[name]) != hook_values(expected):
                problems[name] = f"The Loadout hook table has an out-of-date entry for {name}"
        except (KeyError, TypeError, ValueError):
            problems[name] = f"The Loadout hook table has an invalid entry for {name}"
    return problems


def _with_previous(hook: dict, before: dict) -> dict:
    from moxi_loadout.hook_runner import hook_selectors

    selectors = hook_selectors(hook)
    try:
        old = hook_selectors(before)
    except (KeyError, TypeError, ValueError):
        return hook
    current, *earlier = selectors
    old_current, *older = old
    previous = [list(pair) for pair in dict.fromkeys([*older, old_current, *earlier])
                if pair != current]
    return dict(hook, previous=previous) if previous else hook


def _ledger_hooks(data: dict) -> dict:
    hooks = {}
    for record in data.get("entries", ()):
        if isinstance(record, dict) and (hook := record.get("runner_hook")):
            name = record["item"].removeprefix("hook:")
            hooks[name] = _with_previous(hook, hooks[name]) if name in hooks else hook
    return hooks


def prepare_table(data: dict, wanted: dict) -> None:
    """Put the new commands in place while every installed selector still works."""
    if not wanted:
        return
    hooks = _ledger_hooks(data)
    for name, hook in _installed_hooks().items():
        hooks[name] = _with_previous(hook, hooks[name]) if name in hooks else hook
    for name, hook in wanted.items():
        hooks[name] = _with_previous(hook, hooks[name]) if name in hooks else hook
    _write_hooks(hooks)


def _installed_hooks() -> dict:
    try:
        installed = json.loads(stores.hooks_path().read_text(encoding="utf-8"))["hooks"]
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        return {}
    if not isinstance(installed, dict):
        return {}
    return {name: hook for name, hook in installed.items() if _valid_hook(hook)}


def _valid_hook(hook: dict) -> bool:
    from moxi_loadout.hook_runner import hook_selectors

    try:
        hook_selectors(hook)
    except (KeyError, TypeError, ValueError):
        return False
    return True


def write_table(data: dict) -> None:
    """Keep the ledger's selectors and any installed commands that still name the table."""
    hooks = _ledger_hooks(data)
    retired = {name: hook for name, hook in _installed_hooks().items() if name not in hooks}
    if retired:
        hooks.update({name: retired[name] for name in _referenced_hooks() if name in retired})
    _write_hooks(hooks)


def _referenced_hooks() -> set[str]:
    from moxi_loadout import borrowed, harness

    files = {harness.settings_file("claude"), harness.home("grok") / GROK_FILE,
             borrowed.source_file("grok", "hook")}
    table = str(stores.hooks_path())
    names = set()
    for file in files - {None}:
        try:
            events = json.loads(file.read_bytes())["hooks"]
        except (FileNotFoundError, KeyError, TypeError, ValueError):
            continue
        if not isinstance(events, dict):
            continue
        for groups in events.values():
            if not isinstance(groups, list):
                continue
            for group in groups:
                handlers = group.get("hooks") if isinstance(group, dict) else None
                if not isinstance(handlers, list):
                    continue
                for handler in handlers:
                    if not isinstance(handler, dict):
                        continue
                    command = handler.get("command")
                    shared = _SHARED.fullmatch(command) if isinstance(command, str) else None
                    args = shlex.split(shared["argv"])[1:] if shared else handler.get("args")
                    if (isinstance(args, list) and len(args) == 3 and args[:2] == ["grok", table]
                            and isinstance(args[2], str)):
                        names.add(args[2])
    return names


def _write_hooks(hooks: dict) -> None:
    path = stores.hooks_path()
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
