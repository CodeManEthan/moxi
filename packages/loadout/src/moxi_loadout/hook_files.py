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


#: The runner's own key in the table for each harness's lines.
TABLE_KEYS = {"grok": "hooks", "muse": "muse"}
#: How much longer the harness waits than the runner gives the command, in seconds.
_RUNNER_GRACE_S = 1


def caret(text: str) -> str:
    """`text` as one word for `cmd.exe` with no quotes: a `^` before each space, tab and
    character `cmd.exe` reads, and before whatever follows a `%`."""
    out, after = [], False
    for char in text:
        out.append("^" + char if char in " \t&|<>()^,;=!%" or after else char)
        after = char == "%"
    return "".join(out)


def posix_word(text: str) -> str:
    """`text` as one word that sh, bash, zsh and fish all read the same: single quotes
    around everything but an apostrophe or a backslash, which go in double quotes."""
    if text and re.fullmatch(r"[\w@+=:,./-]+", text, flags=re.ASCII):
        return text
    parts = re.split(r"(['\\])", text)
    return "".join(('"\\\\"' if part == "\\" else "\"'\"") if part in ("'", "\\")
                   else f"'{part}'" for part in parts if part) or "''"


def table_arg(table: Path) -> str:
    """The table's path as the runner's argument on Windows: base64url of its UTF-8
    bytes, without `=`, so that it holds no character `cmd.exe` reads."""
    import base64

    return base64.urlsafe_b64encode(str(table).encode("utf-8")).decode("ascii").rstrip("=")


def muse_command(name: str, *, windows: bool, script: Path | None = None,
                 table: Path | None = None) -> str:
    """The one string Muse's entry runs for hook `name`: quoted words for the person's
    shell, or on Windows `cd /d` into the runner's folder, escaped by carets, and the
    runner by its own name with the table's path encoded. `script` and `table` are the
    runner's and the table's own paths unless given. Raises FileNotFoundError when the
    runner is missing, and ValueError for a folder no form can hold."""
    script = paths.script(SCRIPT) if script is None else script
    table = stores.hooks_path() if table is None else table
    if not windows:
        return " ".join(posix_word(word) for word in (str(script), "muse", str(table), name))
    script_dir = str(script.parent)
    if script_dir.startswith(("\\\\", "//")):
        raise ValueError("cmd.exe can't start a hook from a network path")
    return f"cd /d {caret(script_dir)}&&.\\{script.name} muse {table_arg(table)} {name}"


def muse_group(hook: dict, command: str) -> dict:
    """One Muse hook group in Claude's shape and Muse's strict keys alone: the matcher
    where every call it means has been shown to hit by Muse's own names, else none, and
    a timeout a little longer than the runner's own."""
    matcher = muse_matcher(hook["event"], hook["matcher"])
    handler = {"type": "command", "command": command,
               "timeout": math.ceil(hook["timeout"]) + _RUNNER_GRACE_S}
    return ({"matcher": matcher} if matcher else {}) | {"hooks": [handler]}


def muse_matcher(event: str, matcher: str, *, windows: bool | None = None) -> str:
    """The matcher Muse's entry is written with. Muse's matcher has to match the whole
    name, and none is written on an event Muse drops a group with one for."""
    import sys

    from moxi_loadout import muse_calls

    if windows is None:
        windows = sys.platform == "win32"
    if event in ("SubagentStart", "SubagentStop"):
        return muse_calls.SUBAGENT_ID
    if event not in hook_calls.TOOL_EVENTS:
        return ""
    names = hook_calls.matcher_names(matcher) if matcher not in ("", "*") else None
    if not names or matchers.means_mcp(matcher):
        return ""
    other = muse_calls.SHELLS["posix" if windows else "win32"]
    calls = [(own, call) for own, call in muse_calls.CALLS.items()
             if own not in other[::2] and call.matching(own, names.__contains__, windows=windows)]
    if not calls or any(not call.native for _, call in calls) or any(
            claude in names for claude in muse_calls.NO_HOOK.values()):
        return ""
    return "|".join(sorted(own for own, _ in calls))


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


def table_problems(wanted: dict[str, dict], harness: str = "grok") -> dict[str, str]:
    """Why each requested hook can't use the table that stands right now."""
    from moxi_loadout.hook_runner import hook_selectors, hook_values

    if not wanted:
        return {}
    events = _events(harness)
    try:
        table = json.loads(stores.hooks_path().read_text(encoding="utf-8"))[TABLE_KEYS[harness]]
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
            hook_selectors(table[name], events)
            if hook_values(table[name], events) != hook_values(expected, events):
                problems[name] = f"The Loadout hook table has an out-of-date entry for {name}"
        except (KeyError, TypeError, ValueError):
            problems[name] = f"The Loadout hook table has an invalid entry for {name}"
    return problems


def _events(harness: str):
    if harness == "muse":
        from moxi_loadout import muse_calls

        return muse_calls.EVENTS
    return grok_calls.EVENTS


def _with_previous(hook: dict, before: dict, events=None) -> dict:
    from moxi_loadout.hook_runner import hook_selectors

    selectors = hook_selectors(hook, events)
    try:
        old = hook_selectors(before, events)
    except (KeyError, TypeError, ValueError):
        return hook
    current, *earlier = selectors
    old_current, *older = old
    previous = [list(pair) for pair in dict.fromkeys([*older, old_current, *earlier])
                if pair != current]
    return dict(hook, previous=previous) if previous else hook


def _ledger_hooks(data: dict, harness: str = "grok") -> dict:
    hooks, events = {}, _events(harness)
    for record in data.get("entries", ()):
        if (isinstance(record, dict) and (hook := record.get("runner_hook"))
                and record.get("harness", "grok") == harness):
            name = record["item"].removeprefix("hook:")
            hooks[name] = _with_previous(hook, hooks[name], events) if name in hooks else hook
    return hooks


def prepare_table(data: dict, wanted: dict, muse: dict | None = None) -> None:
    """Put the new commands in place while every installed selector still works: Grok's
    `wanted` and Muse's `muse`, each beside the other's lines as they stand."""
    if not wanted and not muse:
        return
    lines = {}
    for harness, asked in (("grok", wanted), ("muse", muse or {})):
        events = _events(harness)
        hooks = _ledger_hooks(data, harness)
        for name, hook in _installed_hooks(harness).items():
            hooks[name] = _with_previous(hook, hooks[name], events) if name in hooks else hook
        for name, hook in asked.items():
            hooks[name] = _with_previous(hook, hooks[name], events) if name in hooks else hook
        lines[harness] = hooks
    _write_hooks(lines["grok"], lines["muse"])


def _installed_hooks(harness: str = "grok") -> dict:
    try:
        installed = json.loads(stores.hooks_path().read_text(encoding="utf-8"))[
            TABLE_KEYS[harness]]
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        return {}
    if not isinstance(installed, dict):
        return {}
    events = _events(harness)
    return {name: hook for name, hook in installed.items() if _valid_hook(hook, events)}


def _installed_rules() -> dict:
    try:
        rules = json.loads(stores.hooks_path().read_text(encoding="utf-8"))["rules"]
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        return {}
    return rules if isinstance(rules, dict) else {}


def _valid_hook(hook: dict, events=None) -> bool:
    from moxi_loadout.hook_runner import hook_selectors

    try:
        hook_selectors(hook, events)
    except (KeyError, TypeError, ValueError):
        return False
    return True


def write_table(data: dict) -> None:
    """Keep the ledger's selectors and any installed commands that still name the table."""
    lines = {}
    for harness in TABLE_KEYS:
        hooks = _ledger_hooks(data, harness)
        retired = {name: hook for name, hook in _installed_hooks(harness).items()
                   if name not in hooks}
        if retired:
            hooks.update({name: retired[name] for name in _referenced_hooks(harness)
                          if name in retired})
        lines[harness] = hooks
    _write_hooks(lines["grok"], lines["muse"])


def _referenced_hooks(harness_name: str = "grok") -> set[str]:
    from moxi_loadout import borrowed, harness

    if harness_name == "muse":
        files = {harness.settings_file("muse")}
    else:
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
                    if harness_name == "muse":
                        if isinstance(command, str) and (named := _muse_named(command, table)):
                            names.add(named)
                        continue
                    shared = _SHARED.fullmatch(command) if isinstance(command, str) else None
                    args = shlex.split(shared["argv"])[1:] if shared else handler.get("args")
                    if (isinstance(args, list) and len(args) == 3 and args[:2] == ["grok", table]
                            and isinstance(args[2], str)):
                        names.add(args[2])
    return names


def _muse_named(command: str, table: str) -> str:
    """The hook a Muse entry of loadout's names in this table, or ""."""
    windows = re.fullmatch(r"cd /d .+&&\.\\[^ ]+ muse (?P<table>[A-Za-z0-9_-]+) "
                           r"(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)", command, re.DOTALL)
    if windows:
        return windows["name"] if windows["table"] == table_arg(Path(table)) else ""
    try:
        words = shlex.split(command)
    except ValueError:
        return ""
    if len(words) == 4 and words[1:3] == ["muse", table]:
        return words[3]
    return ""


def _muse_servers() -> dict:
    """Each server of Muse's settings file by its name in Muse's tools, where no two
    come out the same, so that the runner gives the hook the name the person wrote."""
    from moxi_loadout import harness, muse_servers

    try:
        servers = json.loads(harness.settings_file("muse").read_bytes())[muse_servers.SERVERS_KEY]
    except (FileNotFoundError, KeyError, TypeError, ValueError, OSError):
        return {}
    if not isinstance(servers, dict):
        return {}
    by_tool: dict[str, list[str]] = {}
    for name in servers:
        by_tool.setdefault(name.replace("-", "_"), []).append(name)
    return {tool: names[0] for tool, names in sorted(by_tool.items()) if len(names) == 1}


def _write_hooks(hooks: dict, muse: dict | None = None) -> None:
    path = stores.hooks_path()
    rules = _installed_rules()
    if not hooks and not muse and not rules:
        path.unlink(missing_ok=True)
        return
    table = {"hooks": hooks, "rules": rules}
    if muse:
        table["muse"] = muse
        if servers := _muse_servers():
            table["muse_servers"] = servers
    body = (json.dumps(table, indent=2, sort_keys=True) + "\n").encode()
    try:
        if path.read_bytes() == body:
            return
    except FileNotFoundError:
        pass
    stores.state_dir(create=True)
    atomic_write(path, body)
