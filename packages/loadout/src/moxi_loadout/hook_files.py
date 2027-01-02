"""The command forms and table file used by manifest hooks with a runner."""

from __future__ import annotations

import base64
import json
import math
import re
import shlex
from pathlib import Path, PureWindowsPath

from moxi import paths
from moxi.files import atomic_write

from moxi_loadout import grok_calls, hook_calls, matchers, muse_calls, stores, takes

SCRIPT = "moxi-loadout-hook"
GROK_FILE = Path("hooks", "moxi-loadout.json")
RUNNER_MISSING = "The Loadout hook runner is missing"
RUNNER_SECTIONS = {
    "antigravity": "antigravity",
    "claude": "hooks",
    "grok": "hooks",
    "muse": "muse",
    "pi": "pi",
}
#: The harnesses whose hooks go through the runner, each with its lines in the table.
RUNNERS = ("antigravity", "grok", "muse", "pi")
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


def _encoded_table() -> str:
    return base64.urlsafe_b64encode(str(stores.hooks_path()).encode()).decode().rstrip("=")


def _cmd_dir(path: str) -> str:
    """Escape the working directory for Muse's unquoted cmd.exe invocation."""
    out = []
    after_percent = False
    for char in path:
        if char in " \t&|<>()^,;=!%" or after_percent:
            out.append("^")
        out.append(char)
        after_percent = char == "%"
    return "".join(out)


#: The harnesses whose entries name the runner alone, as one shell command, and their names.
_COMMAND_HARNESSES = {"antigravity": "Antigravity", "muse": "Muse"}


def runner_command(runner: Path, harness: str, name: str, *, windows: bool) -> str:
    """The single shell command Muse or Antigravity starts for a hook: quoted words, or on
    Windows a cmd.exe line that changes to the runner's folder."""
    if not windows:
        return shlex.join([str(runner), harness, str(stores.hooks_path()), name])
    runner = PureWindowsPath(runner)
    if (not re.fullmatch(r"[A-Za-z]:", runner.drive) or not runner.is_absolute()
            or runner.name.lower() != f"{SCRIPT}.exe"):
        raise ValueError(f"{_COMMAND_HARNESSES[harness]} needs a Loadout hook runner on a "
                         "local Windows drive")
    return (f"cd /d {_cmd_dir(str(runner.parent))}&&.\\{runner.name} {harness} "
            f"{_encoded_table()} {name}")


def command_names(commands, harness: str) -> set[str]:
    """The hook names that the runner commands among `commands` give for `harness`."""
    names = set()
    windows_tail = f"&&.\\{SCRIPT}.exe {harness} {_encoded_table()} "
    table = str(stores.hooks_path())
    for command in commands:
        if not isinstance(command, str):
            continue
        if command.startswith("cd /d ") and windows_tail in command:
            names.add(command.rsplit(windows_tail, 1)[1])
            continue
        try:
            argv = shlex.split(command)
        except ValueError:
            continue
        if len(argv) == 4 and argv[1:3] == [harness, table]:
            names.add(argv[3])
    return names


def muse_group(hook: dict, command: str, *, windows: bool) -> dict:
    """Use a native matcher only when it covers every call selected by the runner."""
    event, matcher = hook["event"], hook["matcher"]
    native = ""
    if event in ("SubagentStart", "SubagentStop"):
        native = muse_calls.SUBAGENT_ID
    elif event in ("PreToolUse", "PostToolUse") and not matchers.means_mcp(matcher):
        if names := hook_calls.matcher_names(matcher):
            other = muse_calls.SHELLS["posix" if windows else "win32"][::2]
            calls = {own: call for own, call in muse_calls.CALLS.items()
                     if own not in other and call.matching(own, names.__contains__, windows=windows)}
            if all(call.native and (not windows or own not in ("web_fetch", "web_search"))
                   for own, call in calls.items()):
                native = "|".join(sorted(calls))
    handler = {"type": "command", "command": command, "timeout": math.ceil(hook["timeout"]) + 1}
    return ({"matcher": native} if native else {}) | {"hooks": [handler]}


def muse_rule_group(command: str) -> dict:
    """Monitor starts the rule hook too, so Muse sends every call to this group."""
    return muse_group(hook_data("PreToolUse", "", command, None), command,
                      windows=False)


def rule_problems(wanted: dict, harness: str = "muse") -> dict[str, str]:
    if not wanted:
        return {}
    key = "pi_rules" if harness == "pi" else "rules"
    try:
        rules = json.loads(stores.hooks_path().read_text(encoding="utf-8")).get(key, {})
        if not isinstance(rules, dict):
            raise ValueError
    except FileNotFoundError:
        return dict.fromkeys(wanted, "The Loadout hook table is missing")
    except (AttributeError, OSError, ValueError):
        return dict.fromkeys(wanted, "The Loadout hook table can't be read")
    return {name: f"The Loadout hook table has an out-of-date rule for {name}"
            for name, expected in wanted.items() if rules.get(name) != expected}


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


def _events(section: str):
    """The events the runner's lines in `section` may name."""
    if section == "muse":
        return muse_calls.EVENTS
    if section == "pi":
        from moxi_loadout import pi_calls

        return pi_calls.EVENTS
    if section == "antigravity":
        from moxi_loadout import antigravity_calls

        return antigravity_calls.EVENTS
    return grok_calls.EVENTS


def table_problems(wanted: dict[str, dict], section: str = "hooks") -> dict[str, str]:
    """Why each requested hook can't use the table that stands right now."""
    from moxi_loadout.hook_runner import hook_selectors, hook_values

    if not wanted:
        return {}
    try:
        table = json.loads(stores.hooks_path().read_text(encoding="utf-8")).get(section, {})
        if not isinstance(table, dict):
            raise ValueError
    except FileNotFoundError:
        return dict.fromkeys(wanted, "The Loadout hook table is missing")
    except (AttributeError, OSError, TypeError, ValueError):
        return dict.fromkeys(wanted, "The Loadout hook table can't be read")

    events = _events(section)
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


def _with_previous(hook: dict, before: dict, section: str) -> dict:
    from moxi_loadout.hook_runner import hook_selectors

    events = _events(section)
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


def _ledger_hooks(data: dict, section: str) -> dict:
    hooks = {}
    for record in data.get("entries", ()):
        if (isinstance(record, dict) and RUNNER_SECTIONS.get(record.get("harness")) == section
                and (hook := record.get("runner_hook"))):
            name = record["item"].removeprefix("hook:")
            hooks[name] = _with_previous(hook, hooks[name], section) if name in hooks else hook
    return hooks


def prepare_table(data: dict, wanted: dict, rules: dict | None = None,
                  rule_pending: dict | None = None) -> None:
    """Put the new commands in place while every installed selector still works."""
    if not (wanted or rules):
        return
    table = _installed_table()
    for section, add in wanted.items():
        hooks = _ledger_hooks(data, section)
        installed = _installed_hooks(table, section)
        if section == "muse":
            add = _keep_placement_counts(add, installed)
        for names in (installed, add):
            for name, hook in names.items():
                hooks[name] = _with_previous(hook, hooks[name], section) if name in hooks else hook
        table[section] = hooks
    if "muse" in wanted:
        table.pop("muse_servers", None)
        if servers := _muse_servers():
            table["muse_servers"] = servers
    if rules:
        for harness, key in (("muse", "rules"), ("pi", "pi_rules")):
            wanted_h = rules.get(harness) or {}
            ledger = _ledger_rules(data, harness)
            if not (wanted_h or ledger or _installed_rules(table, key)):
                continue
            combined = {}
            for names in (ledger, _installed_rules(table, key), wanted_h):
                for name, limits in names.items():
                    previous = combined.setdefault(name, {})
                    for action, prefixes in limits.items():
                        held = previous.setdefault(action, [])
                        held.extend(prefix for prefix in prefixes if prefix not in held)
            table[key] = combined
        if rule_pending is not None:
            table["rule_pending"] = rule_pending
    _write_table(table)


def _installed_table() -> dict:
    try:
        table = json.loads(stores.hooks_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return table if isinstance(table, dict) else {}


def _installed_hooks(table: dict, section: str) -> dict:
    installed = table.get(section, {})
    if not isinstance(installed, dict):
        return {}
    return {name: hook for name, hook in installed.items() if _valid_hook(hook, section)}


def installed_line(section: str, name: str) -> dict:
    """The line of hook `name` in `section` of the table as it stands, or an empty one."""
    return _installed_hooks(_installed_table(), section).get(name, {})


def muse_pending(name: str, file: str) -> dict:
    """The count of equal groups before a new Muse entry was written."""
    table = _installed_table()
    if name == muse_calls.RULES_HOOK:
        pending = table.get("rule_pending")
    else:
        pending = _installed_hooks(table, "muse").get(name, {}).get("pending")
    if (isinstance(pending, dict) and pending.get("file") == file
            and type(pending.get("copies")) is int):
        return pending
    return {}


def _installed_rules(table: dict, key: str = "rules") -> dict:
    rules = table.get(key)
    if not isinstance(rules, dict):
        return {}
    return {name: limits for name, limits in rules.items()
            if isinstance(limits, dict) and all(
                action in ("ask", "deny") and isinstance(prefixes, list)
                and all(isinstance(prefix, list) and prefix
                        and all(isinstance(word, str) for word in prefix)
                        for prefix in prefixes)
                for action, prefixes in limits.items())}


def _ledger_rules(data: dict, harness: str | None = None) -> dict:
    return {record["item"].removeprefix("permissions:"): record["runner_rules"]
            for record in data.get("entries", ())
            if record.get("harness") in ("muse", "pi")
            and (harness is None or record.get("harness") == harness)
            and record.get("runner_rules")}


def _keep_placement_counts(hooks: dict, installed: dict) -> dict:
    """Keep the first placement count while its settings entry may precede the ledger."""
    out = dict(hooks)
    for name, hook in hooks.items():
        previous = installed.get(name, {})
        if ("pending" not in hook and "pending" in previous
                and all(hook.get(key) == previous.get(key) for key in ("event", "matcher", "timeout"))):
            out[name] = dict(hook, pending=previous["pending"])
    return out


def _valid_hook(hook: dict, section: str) -> bool:
    from moxi_loadout.hook_runner import hook_selectors

    try:
        hook_selectors(hook, _events(section))
    except (KeyError, TypeError, ValueError):
        return False
    return True


def write_table(data: dict, sections: set[str], removed_muse: set[str], *,
                wrote_rules: bool = False) -> None:
    """Keep the ledger's selectors and any installed commands that still name the table."""
    table = _installed_table()
    for section in sections:
        hooks = _ledger_hooks(data, section)
        installed = _installed_hooks(table, section)
        if section == "muse":
            hooks = _keep_placement_counts(hooks, installed)
            for name in removed_muse & installed.keys() - hooks.keys():
                installed[name].pop("pending", None)
        retired = {name: hook for name, hook in installed.items() if name not in hooks}
        if retired:
            refs = _REFERENCED.get(section, _referenced_hooks)()
            hooks.update({name: retired[name] for name in refs if name in retired})
        if section == "pi":
            # An extension running from before the write dispatches the old event;
            # its selector stays in the line until no file names the hook.
            for name, hook in hooks.items():
                if name in installed:
                    hooks[name] = _with_previous(hook, installed[name], section)
        if section == "hooks" or hooks:
            table[section] = hooks
        else:
            table.pop(section, None)
    if "muse" in sections:
        table.pop("muse_servers", None)
        if table.get("muse") and (servers := _muse_servers()):
            table["muse_servers"] = servers
    if wrote_rules:
        table["rules"] = _ledger_rules(data, "muse")
        table["pi_rules"] = _ledger_rules(data, "pi")
        if not table["pi_rules"]:
            table.pop("pi_rules", None)
        if not table["rules"]:
            table.pop("rule_pending", None)
    _write_table(table)


def _muse_settings() -> dict:
    from moxi_loadout import harness, muse_servers

    try:
        return muse_servers.Settings(harness.settings_file("muse")).data
    except harness.Refused:
        return {}


def _muse_servers() -> dict[str, str]:
    from moxi_loadout import muse_servers

    servers = _muse_settings().get(muse_servers.SERVERS_KEY)
    if not isinstance(servers, dict):
        return {}
    names = {}
    collisions = set()
    for name in servers:
        own = name.replace("-", "_")
        if own in names:
            collisions.add(own)
        names[own] = name
    return {own: name for own, name in names.items() if own not in collisions}


def _referenced_muse_hooks() -> set[str]:
    return command_names((handler.get("command") for handler in _commands(_muse_settings())),
                         "muse")


def _referenced_antigravity_hooks() -> set[str]:
    from moxi_loadout import antigravity_hooks

    return command_names(antigravity_hooks.standing_commands(), "antigravity")


def _referenced_hooks() -> set[str]:
    from moxi_loadout import borrowed, harness

    files = {harness.settings_file("claude"), harness.home("grok") / GROK_FILE,
             borrowed.source_file("grok", "hook")}
    table = str(stores.hooks_path())
    names = set()
    for file in files - {None}:
        try:
            data = json.loads(file.read_bytes())
        except (FileNotFoundError, ValueError):
            continue
        for handler in _commands(data):
            command = handler.get("command")
            shared = _SHARED.fullmatch(command) if isinstance(command, str) else None
            args = shlex.split(shared["argv"])[1:] if shared else handler.get("args")
            if (isinstance(args, list) and len(args) == 3 and args[:2] == ["grok", table]
                    and isinstance(args[2], str)):
                names.add(args[2])
    return names


def hook_events(data, root: tuple[str, ...] = ("hooks",)) -> dict:
    """The object under `root` in a harness file that maps each event to its groups: Claude's
    `hooks`, and Antigravity's one name of loadout's. Empty when it isn't an object."""
    node = data
    for part in root:
        node = node.get(part) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else {}


def group_handlers(group, *, flat: bool = False) -> list[dict]:
    """The handlers of one entry under an event: a group's `hooks`, or with `flat` an entry
    that is a handler itself, as Antigravity's events without a matcher hold them."""
    if not isinstance(group, dict):
        return []
    handlers = group.get("hooks")
    if flat and "hooks" not in group:
        handlers = [group] if "command" in group else []
    return [h for h in handlers if isinstance(h, dict)] if isinstance(handlers, list) else []


def _commands(data, root: tuple[str, ...] = ("hooks",), *, flat: bool = False):
    for groups in hook_events(data, root).values():
        if isinstance(groups, list):
            for group in groups:
                yield from group_handlers(group, flat=flat)


def _referenced_pi_hooks() -> set[str]:
    from moxi_loadout import harness as hz

    try:
        data = json.loads((hz.pi_home() / "extensions" / "moxi-loadout"
                           / "moxi-loadout.json").read_text(encoding="utf-8"))
        hooks = data.get("hooks") if isinstance(data, dict) else None
        return set(hooks) if isinstance(hooks, dict) else set()
    except (OSError, ValueError):
        return set()


_REFERENCED = {
    "antigravity": _referenced_antigravity_hooks,
    "muse": _referenced_muse_hooks,
    "pi": _referenced_pi_hooks,
}


def _write_table(table: dict) -> None:
    path = stores.hooks_path()
    if not any(table.get(section) for section in ("antigravity", "hooks", "muse", "pi", "pi_rules", "rules")):
        path.unlink(missing_ok=True)
        return
    table.setdefault("hooks", {})
    table.setdefault("rules", {})
    body = (json.dumps(table, indent=2, sort_keys=True) + "\n").encode()
    try:
        if path.read_bytes() == body:
            return
    except FileNotFoundError:
        pass
    stores.state_dir(create=True)
    atomic_write(path, body)
