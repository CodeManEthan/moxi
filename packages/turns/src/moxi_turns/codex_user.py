"""The guards hook turns places in the user's Codex config, so every Codex run on the
machine is judged: one typed by hand, a `codex exec`, and one under turns' host.

Where. Codex reads a user's hooks from its config folder (`codex_dir`): the `CODEX_HOME`
variable when it is set, canonicalised as Codex does, else `.codex` in the home folder,
on every system. It reads them from `hooks.json` there or from the `[hooks]` table of
`config.toml` there, and warns when both hold hooks, so turns writes its group into the
file that already holds turns' group, else the one that holds the user's hooks, else
`hooks.json`.

What. One `PreToolUse` group with one handler, the guards-only ping
(`moxi-turns-ping --guards-only --harness codex`, `guards_ping`), at Codex's timeout
`TIMEOUT_S`, above the ping's own wall. Its matcher names the Codex patterns of every
guard available when it is written, on or off, and the stand-ins' tools (`patterns`),
so a guard turned on later reaches the next call it covers; a guard added later reaches
calls after the next `moxi install turns`, which writes the hook again. Every call the
matcher names starts one short ping process.

The command is written in the form of the shell Codex runs hooks through on this
machine (`codex_shell.hook_shell`): PowerShell's `& '...'` form, cmd's form, or a
POSIX shell's. A word that shell cannot carry is refused at write, never written
in a form that might mangle it. turns finds its group in any form it writes, so
the next `moxi install turns` after a shell change rewrites the group where it
stands and writes its trust again; the command is part of the hash.

Trust. Codex runs a user's hook only while the user's `config.toml` holds
`[hooks.state."<file>:pre_tool_use:<group>:<handler>"]` whose `trusted_hash` is the hash
Codex computes over the group's event, handler and matcher (`codex_hooks.trusted_hash`).
Each write of the hook writes that entry at its group's key, keeping the entry's other
fields and the rest of the file as they were, but for an `enabled = false` there, which it
takes out: `moxi install turns` turns turns' own hook back on, and no other. A hook Codex
doesn't trust is skipped with no word, so the doctor asks Codex (`row`).

Its place, and the user's hooks. A key carries the group's index; a hash doesn't. So:
the first write appends turns' group after every user group; a later write rewrites the
group where it stands and only the entry at its key; removal takes out the group and its
entry and moves each entry of that file's `pre_tool_use` whose group is after turns' down
one index, its fields as they were, so every user hook keeps the trust it had. turns
writes no other entry.

Setup writes it only where Codex is installed (`installed`: the program turns runs, `codex`
on PATH or the one `codex.program` names), and makes no Codex folder where it isn't.
Removal takes turns' hook out whether or not Codex is still installed.

Every write holds turns' lock on the Codex config (`lock_path`) and goes through the
core's TOML editor, which keeps the file's comments and order.

The terminal-shell line. turns writes nothing of Codex's features. `SWITCH_FILE` in turns'
state directory names each config file that may still hold `unified_exec_tty = false`
under `[features]` as turns' line (`SWITCH_LINE`), and whether turns made that table;
without a record a line is the user's, and turns never changes it. `take_switches` takes
the line out of every file on record, with the table when turns made it and nothing else
is in it, and drops each record whose file no longer says false. Setup and teardown run
it, whatever the guards; the doctor's row (`switch_row`) names each file on record that
still holds the line, and asks Codex nothing. What decides a removal or the drop of a
record is read under turns' lock.

The run check starts the written command through Codex's hook shell. Setup runs it after
each write, and the doctor's "Codex hook runs" row runs it on every doctor pass, because
a trusted command can still fail to start and Codex then runs the call.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import socket
import tempfile
import threading
import time
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import harnesses as harness_table

from . import codex_hooks, codex_shell

#: Codex's own variable naming its config folder.
CODEX_HOME_ENV = harness_table.built_in()["codex"].own_dir_env
#: The two files Codex reads a user's hooks from, in its config folder.
HOOKS_FILE = "hooks.json"
CONFIG_FILE = "config.toml"
#: The hook event, and its label in a trust key.
EVENT = codex_hooks.PRE_TOOL.event
LABEL = codex_hooks.PRE_TOOL.label
#: Codex's timeout for the hook, in seconds: above the ping's own wall
#: (`guards_ping.WAIT_S`), so the ping answers before Codex gives up on it.
TIMEOUT_S = codex_hooks.TOOL_TIMEOUT
#: The timeout Codex gives a handler that names none, in seconds.
CODEX_DEFAULT_TIMEOUT_S = codex_hooks.DEFAULT_TIMEOUT
#: The timeout Codex gives a `SessionEnd` handler that names none, and the most it gives one.
SESSION_END_TIMEOUT_S = 1
SESSION_END_LIMIT_S = 3
#: The events whose groups run whatever their matcher says, which Codex drops.
EVENTS_WITHOUT_MATCHER = ("Stop", "UserPromptSubmit")
#: How long the doctor's question to Codex may take in all, in seconds: the app-server's
#: start, `initialize` and `hooks/list`.
ASK_TIMEOUT_S = 10.0
#: turns' lock on the Codex config, in its state directory: no lock file is left in the
#: user's Codex folder.
LOCK_FILE = "codex-config.lock"
#: The record of the config files that may hold turns' terminal-shell line, in its state
#: directory: `{<the file's real path>: {"made_table": bool}}`.
SWITCH_FILE = "codex-terminal-shells.json"
#: That line's table and key in a Codex `config.toml`, and the line as it is written.
SWITCH_TABLE = "features"
SWITCH_FEATURE = "unified_exec_tty"
SWITCH_LINE = f"{SWITCH_FEATURE} = false"
#: The trust statuses a file read gives, besides Codex's own.
MISSING = "missing"
DISABLED = "disabled"
HOOKS_OFF = "hooks-off"
UNTRUSTED = "untrusted"
MODIFIED = "modified"


class CodexConfigError(RuntimeError):
    """A Codex config file turns must change can't be read or written."""


class CodexUnasked(RuntimeError):
    """Codex could not be asked about its hooks; the message says why."""


class _CodexExtraMissing(CodexUnasked):
    """The Codex host extra is needed to ask about the hook."""


class _Unchanged(Exception):
    pass


# -- where ---------------------------------------------------------------------------------


def codex_dir(env: Mapping[str, str] | None = None) -> Path:
    """Codex's config folder for `env` (`os.environ` when None): `CODEX_HOME`,
    canonicalised as Codex does, when it is set, else `.codex` in the home folder."""
    effective = os.environ if env is None else env
    found = harness_table.own_dir("codex", effective)
    assert found is not None
    if effective.get(CODEX_HOME_ENV):
        return Path(os.path.realpath(found))
    return found


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    from moxi.paths import Layout

    from .config import MODULE

    return Layout(MODULE).state_dir(env) / LOCK_FILE


def ping_argv() -> list[str]:
    """The guards-only ping's command for Codex, from this environment's scripts.
    Raises `FileNotFoundError` when the environment holds no ping."""
    from moxi import paths

    return [str(paths.script(codex_hooks.PING_SCRIPT)), "--guards-only", "--harness",
            "codex"]


def command_line(argv: list[str]) -> str:
    """``argv`` in the form of the shell Codex runs hooks through here
    (`codex_shell.hook_shell`). Raises `codex_shell.CommandFormError` naming a word
    that shell cannot carry."""
    return codex_shell.command_line(argv, codex_shell.hook_shell())


def command_words(group) -> list[str]:
    """The words of a one-handler group's command, read by
    `codex_shell.split_command` in any form turns writes; [] when the group isn't one
    handler with such a command."""
    if not isinstance(group, Mapping):
        return []
    hooks = group.get("hooks")
    if not isinstance(hooks, list) or len(hooks) != 1 or not isinstance(hooks[0], Mapping):
        return []
    command = hooks[0].get("command")
    if not isinstance(command, str):
        return []
    return codex_shell.split_command(command)


def is_ours(group) -> bool:
    """Whether a `PreToolUse` group is turns': one handler, running the guards-only ping
    for Codex, wherever its interpreter is."""
    words = command_words(group)
    if not words:
        return False
    stem = Path(words[0]).name
    stem = stem[:-4] if stem.lower().endswith(".exe") else stem
    return stem == codex_hooks.PING_SCRIPT and "--guards-only" in words \
        and "codex" in words


def ping_present(group) -> bool:
    """Whether the program turns' group runs is there: the file its command names, or a
    bare name found on `PATH`."""
    words = command_words(group)
    if not words:
        return False
    if os.path.dirname(words[0]):
        return Path(words[0]).is_file()
    return shutil.which(words[0]) is not None


# -- what ----------------------------------------------------------------------------------


def patterns(env: Mapping[str, str] | None = None) -> list[str]:
    """The Codex patterns the hook's matcher names, sorted: every available guard's, on or
    off, and the stand-ins' (the removal and no-nested-agents guards')."""
    from . import guards

    found: set[str] = set()
    for g in guards.GUARDS:
        found.update(g.patterns("codex"))
    loaded = guards.load(env=os.environ if env is None else env)
    for on in loaded.on:
        found.update(on.guard.patterns("codex"))
    for off in loaded.off:
        found.update(off.guard.patterns("codex"))
    return sorted(p for p in found if isinstance(p, str) and p)


def wanted(env: Mapping[str, str] | None = None, *, ping: list[str] | None = None) -> dict:
    """turns' group as it should be written now."""
    argv = list(ping) if ping is not None else ping_argv()
    return {"matcher": codex_hooks.matcher(patterns(env)),
            "hooks": [codex_hooks.handler(command_line(argv), TIMEOUT_S)]}


def hook_hash(event: str, group: Mapping, handler: int = 0) -> str:
    """The hash Codex trusts handler number `handler` of an `event`'s `group` by, from both
    as written: Codex fills in what is left out, holds a `SessionEnd` hook to
    `SESSION_END_LIMIT_S`, and leaves a matcher out where the event takes none."""
    one = dict(group["hooks"][handler])
    default, limit = CODEX_DEFAULT_TIMEOUT_S, None
    if event == "SessionEnd":
        default, limit = SESSION_END_TIMEOUT_S, SESSION_END_LIMIT_S
    timeout = max(1, one.get("timeout", default))
    normal = {"type": one.get("type", "command"), "command": one.get("command"),
              "timeout": timeout if limit is None else min(timeout, limit),
              "async": bool(one.get("async", False))}
    normal |= {key: one[key] for key in ("statusMessage", "additionalContextLimit")
               if one.get(key) is not None}
    matcher = group.get("matcher") if event not in EVENTS_WITHOUT_MATCHER else None
    return codex_hooks.trusted_hash(event_label(event), normal,
                                    matcher if isinstance(matcher, str) else None)


def group_hash(group: Mapping) -> str:
    """`hook_hash` of turns' own group."""
    return hook_hash(EVENT, group)


def event_label(event: str) -> str:
    """An event's name in a trust key and its hash: `pre_tool_use` for `PreToolUse`."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", event).lower()


def trust_key(path: Path, index: int, handler: int = 0, event: str = EVENT) -> str:
    return f"{path}:{event_label(event)}:{index}:{handler}"


# -- reading -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Placed:
    """turns' group as one of Codex's files holds it."""

    path: Path
    index: int
    group: dict

    @property
    def key(self) -> str:
        return trust_key(self.path, self.index)

    @property
    def hash(self) -> str:
        return group_hash(self.group)

    @property
    def matcher(self) -> str | None:
        value = self.group.get("matcher")
        return value if isinstance(value, str) else None


def _read_json(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise CodexConfigError(f"cannot read {path}: {exc}") from exc
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        raise CodexConfigError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise CodexConfigError(f"{path} does not hold a JSON object")
    return data


def _read_toml(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise CodexConfigError(f"cannot read {path}: {exc}") from exc
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise CodexConfigError(f"{path} is not valid TOML: {exc}") from exc


def _hooks_of(data) -> Mapping:
    hooks = (data or {}).get("hooks")
    return hooks if isinstance(hooks, Mapping) else {}


def _holds_hooks(hooks: Mapping) -> bool:
    return any(isinstance(v, list) and v for k, v in hooks.items() if k != "state")


def _groups(hooks: Mapping, event: str = EVENT) -> list:
    groups = hooks.get(event)
    return list(groups) if isinstance(groups, list) else []


def find(env: Mapping[str, str] | None = None) -> Placed | None:
    """turns' group in the user's Codex config, `hooks.json` looked in first, or None.
    Raises `CodexConfigError` when a file that exists can't be read."""
    config_dir = codex_dir(env)
    for name, read in ((HOOKS_FILE, _read_json), (CONFIG_FILE, _read_toml)):
        path = config_dir / name
        for index, group in enumerate(_groups(_hooks_of(read(path)))):
            if is_ours(group):
                return Placed(path, index, json.loads(json.dumps(group)))
    return None


def trust_entry(key: str, env: Mapping[str, str] | None = None) -> dict | None:
    """The `hooks.state` entry at `key` in the user's `config.toml`, or None."""
    state = _hooks_of(_read_toml(codex_dir(env) / CONFIG_FILE)).get("state")
    entry = state.get(key) if isinstance(state, Mapping) else None
    return dict(entry) if isinstance(entry, Mapping) else None


def files_status(env: Mapping[str, str] | None = None) -> tuple[Placed | None, str]:
    """turns' hook and its trust by Codex's rule, read from the files: `trusted`,
    `missing`, `untrusted` (no entry at its key), `modified` (an entry whose hash isn't
    the group's) or `disabled` (an entry that turns it off)."""
    placed = find(env)
    if placed is None:
        return None, MISSING
    return placed, _trust(trust_entry(placed.key, env), placed.hash)


def _trust(entry: dict | None, hash_value: str) -> str:
    """What the `hooks.state` entry `entry` says of a hook whose hash is `hash_value`."""
    if entry is None or not entry.get("trusted_hash"):
        return UNTRUSTED
    if entry.get("enabled") is False:
        return DISABLED
    return codex_hooks.TRUSTED if entry["trusted_hash"] == hash_value else MODIFIED


def codex_hook_trust(file: str | os.PathLike, event: str, group: int, handler: int = 0, *,
                     env: Mapping[str, str] | None = None) -> str:
    """Whether Codex runs one hook of the user's, by Codex's own rule and from its files
    alone: handler number `handler` of group number `group` of `event` in `file`, the
    `hooks.json` or `config.toml` of the Codex folder `env` names. One of

    - `trusted`: Codex runs it;
    - `untrusted`: nobody has trusted a hook at its place, so Codex skips it;
    - `modified`: the hook trusted at its place was another one, or this one before a
      change, so Codex skips it;
    - `disabled`: it is switched off in Codex;
    - `hooks-off`: `hooks = false` under `[features]` switches every hook off;
    - `missing`: the file holds no such hook.

    A place is a number, so a hook written or taken out above another moves that one off
    its trust. Raises `CodexConfigError` when a file that is there can't be read, and
    `ValueError` when `file` isn't one of that folder's two."""
    config_dir, file = codex_dir(env), Path(file)
    if file.name not in (HOOKS_FILE, CONFIG_FILE) \
            or os.path.realpath(file.parent) != os.path.realpath(config_dir):
        raise ValueError(f"{file} is not a hooks file of {config_dir}")
    path = config_dir / file.name
    held = _groups(_hooks_of((_read_json if file.name == HOOKS_FILE else _read_toml)(path)),
                   event)
    try:
        hash_value = hook_hash(event, held[group], handler)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return MISSING
    features = (_read_toml(config_dir / CONFIG_FILE) or {}).get(SWITCH_TABLE)
    if isinstance(features, Mapping) and features.get("hooks") is False:
        return HOOKS_OFF
    return _trust(trust_entry(trust_key(path, group, handler, event), env), hash_value)


# -- writing -------------------------------------------------------------------------------


def _edit(env: Mapping[str, str] | None, change) -> bool:
    """Run `change(doc, config_dir)` in one edit of the user's `config.toml`, as
    `_edit_file` does, making Codex's config folder when it is missing."""
    config_dir = codex_dir(env)
    config_dir.mkdir(parents=True, exist_ok=True)
    return _edit_file(env, config_dir / CONFIG_FILE, lambda doc: change(doc, config_dir))


def _edit_file(env: Mapping[str, str] | None, path: Path, change) -> bool:
    """Run `change(doc)` in one edit of the Codex config file `path`, under turns' lock.
    `change` returns whether it changed the document; when it didn't, nothing is written.
    Returns that."""
    from moxi.files import edit_toml

    lock = lock_path(env)
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with edit_toml(path, lock=lock) as doc:
            if not change(doc):
                raise _Unchanged
    except _Unchanged:
        return False
    except ValueError as exc:
        raise CodexConfigError(f"{path} is not valid TOML: {exc}") from exc
    except OSError as exc:
        raise CodexConfigError(f"cannot write {path}: {exc}") from exc
    return True


def _write_json(path: Path, data: dict) -> None:
    from moxi.files import atomic_write

    try:
        mode = os.stat(path).st_mode & 0o7777
    except FileNotFoundError:
        mode = 0o600
    try:
        atomic_write(path, json.dumps(data, indent=2) + "\n", mode=mode)
    except OSError as exc:
        raise CodexConfigError(f"cannot write {path}: {exc}") from exc


def _state_table(doc, *, create: bool):
    if "hooks" not in doc:
        if not create:
            return None
        doc["hooks"] = {}
    hooks = doc["hooks"]
    if "state" not in hooks:
        if not create:
            return None
        hooks["state"] = {}
    return hooks["state"]


def _set_trust(doc, key: str, hash_value: str) -> bool:
    """Trust turns' group at `key` by `hash_value`, and turn it back on when the entry
    there turns it off. Touches no other entry."""
    state = _state_table(doc, create=True)
    if key not in state:
        state[key] = {"trusted_hash": hash_value}
        return True
    entry = state[key]
    changed = False
    if entry.get("enabled") is False:
        del entry["enabled"]
        changed = True
    if entry.get("trusted_hash") != hash_value:
        entry["trusted_hash"] = hash_value
        changed = True
    return changed


def _carry_down(doc, path: Path, removed: int) -> bool:
    """Take out the entry of `path`'s group `removed` and move each entry of a later group
    of that file's `pre_tool_use` down one index, its fields as they were."""
    state = _state_table(doc, create=False)
    if state is None:
        return False
    prefix = f"{path}:{LABEL}:"
    later: list[tuple[int, int, str]] = []
    changed = False
    for key in list(state.keys()):
        if not key.startswith(prefix):
            continue
        group, _, handler = key[len(prefix):].partition(":")
        if not (group.isdigit() and handler.isdigit()):
            continue
        if int(group) == removed:
            del state[key]
            changed = True
        elif int(group) > removed:
            later.append((int(group), int(handler), key))
    for group, handler, key in sorted(later):
        value = state[key].unwrap()
        del state[key]
        state[trust_key(path, group - 1, handler)] = value
        changed = True
    return changed


def _drop_empty(container, key: str) -> None:
    if key in container and not container[key]:
        del container[key]


def place(env: Mapping[str, str] | None = None, *, ping: list[str] | None = None) -> str:
    """Write turns' group and its trust entry into the user's Codex config, as the module
    says. Returns one line saying what it did. Raises `CodexConfigError`, and
    `FileNotFoundError` when this environment holds no ping. A command word the hook
    shell cannot carry is reported as `CodexConfigError` before anything is written."""
    try:
        group = wanted(env, ping=ping)
    except codex_shell.CommandFormError as exc:
        raise CodexConfigError(str(exc)) from exc
    hash_value = group_hash(group)
    pending: list[tuple[Path, dict]] = []
    outcome: dict = {}

    def change(doc, config_dir: Path) -> bool:
        hooks_path, config_path = config_dir / HOOKS_FILE, config_dir / CONFIG_FILE
        json_data = _read_json(hooks_path)
        toml_hooks = _hooks_of(doc.unwrap())
        placed = find(env)
        if placed is not None:
            path, index = placed.path, placed.index
        elif _holds_hooks(_hooks_of(json_data)) or not _holds_hooks(toml_hooks):
            path, index = hooks_path, len(_groups(_hooks_of(json_data)))
        else:
            path, index = config_path, len(_groups(toml_hooks))
        outcome["path"] = path
        # The trust is written before the hook: an entry for a group not yet written is
        # harmless, and `config.toml` is written at the end of this edit.
        changed = _set_trust(doc, trust_key(path, index), hash_value)
        outcome["hook"] = placed is None or placed.group != group
        if not outcome["hook"]:
            return changed
        if path == hooks_path:
            data = json_data if json_data is not None else {}
            hooks = data.setdefault("hooks", {})
            groups = hooks.setdefault(EVENT, []) if isinstance(hooks, dict) else None
            if not isinstance(groups, list):
                raise CodexConfigError(f"{hooks_path} holds no {EVENT} list turns can add to")
            if placed is None:
                groups.append(group)
            else:
                groups[index] = group
            pending.append((hooks_path, data))
            return changed
        table = doc["hooks"]
        if EVENT not in table:
            table[EVENT] = [group]
        elif placed is None:
            table[EVENT].append(group)
        else:
            table[EVENT][index] = group
        return True

    wrote_trust = _edit(env, change)
    for path, data in pending:
        _write_json(path, data)
    if not wrote_trust and not outcome.get("hook"):
        return f"the Codex hook is in place in {outcome['path']}"
    return f"wrote the Codex hook and its trust into {outcome['path']}"


def remove(env: Mapping[str, str] | None = None) -> list[str]:
    """Take turns' group and its trust entry out of the user's Codex config, moving the
    trust of the user's later groups down with them. Returns a line per removal.
    Raises `CodexConfigError`."""
    lines: list[str] = []
    try:
        config_dir = codex_dir(env)
    except LookupError:
        return lines
    if not (config_dir / HOOKS_FILE).exists() and not (config_dir / CONFIG_FILE).exists():
        return lines
    for _ in range(16):
        placed = find(env)
        if placed is None:
            break
        _remove_one(env, placed)
        lines.append(f"removed the Codex hook from {placed.path}")
    return lines


def _remove_one(env: Mapping[str, str] | None, placed: Placed) -> None:
    written: list[tuple[Path, dict | None]] = []

    def change(doc, config_dir: Path) -> bool:
        current = find(env)
        if current is None or current.path != placed.path or current.index != placed.index:
            raise CodexConfigError("the Codex config changed while turns removed its hook; "
                                   "run the removal again")
        changed = _carry_down(doc, placed.path, placed.index)
        if placed.path.name == HOOKS_FILE:
            data = _read_json(placed.path) or {}
            hooks = data.get("hooks") or {}
            del hooks[EVENT][placed.index]
            _drop_empty(hooks, EVENT)
            if not hooks:
                data.pop("hooks", None)
            written.append((placed.path, data or None))
        else:
            table = doc["hooks"]
            del table[EVENT][placed.index]
            _drop_empty(table, EVENT)
            changed = True
        hooks = doc.get("hooks")
        if hooks is not None:
            _drop_empty(hooks, "state")
            _drop_empty(doc, "hooks")
        return changed

    _edit(env, change)
    for path, data in written:
        if data is None:
            try:
                path.unlink()
            except OSError as exc:
                raise CodexConfigError(f"cannot remove {path}: {exc}") from exc
        else:
            _write_json(path, data)


# -- the terminal-shell line ---------------------------------------------------------------


def _switch_path(env: Mapping[str, str] | None) -> Path:
    return lock_path(env).with_name(SWITCH_FILE)


def _switch_records(env: Mapping[str, str] | None) -> dict[str, dict]:
    """The records of `SWITCH_FILE`, by config file; {} when it is missing or unreadable."""
    try:
        data = json.loads(_switch_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} \
        if isinstance(data, dict) else {}


def _record_switch(env: Mapping[str, str] | None, path: Path, record: dict | None) -> None:
    """Set the record for config file `path`, or drop it with `record` None. The caller
    holds turns' lock on the Codex config."""
    from moxi.files import atomic_write

    records = _switch_records(env)
    if records.get(str(path)) == record:
        return
    if record is None:
        del records[str(path)]
    else:
        records[str(path)] = record
    where = _switch_path(env)
    try:
        if records:
            atomic_write(where, json.dumps(records, indent=2) + "\n")
        else:
            where.unlink()
    except OSError as exc:
        raise CodexConfigError(f"cannot write {where}: {exc}") from exc


def _switch_value(data) -> object:
    """The feature's value in a parsed `config.toml`; None when the file doesn't name it."""
    table = (data or {}).get(SWITCH_TABLE)
    return table.get(SWITCH_FEATURE) if isinstance(table, Mapping) else None


def _switch_standing(env: Mapping[str, str] | None, path: Path) -> tuple[object, bool]:
    """The feature's value in config file `path`, and whether the line is turns'. Drops a
    record whose file, read again under the lock, doesn't say false. Raises
    `CodexConfigError` for a file that can't be read."""
    from moxi.files import lock

    value = _switch_value(_read_toml(path))
    ours = str(path) in _switch_records(env)
    if ours and value is not False:
        with lock(lock_path(env), timeout_s=10.0):
            value = _switch_value(_read_toml(path))
            if value is not False:
                _record_switch(env, path, None)
            ours = str(path) in _switch_records(env)
    return value, ours


def _take_switch(env: Mapping[str, str] | None, path: Path) -> bool:
    """Take turns' line out of config file `path` and drop its record. The `[features]`
    table goes too when turns made it and it holds nothing else, a comment included.
    Returns whether there was a line of turns' to take. Raises `CodexConfigError` for a
    file that can't be read or written, and keeps the record then."""
    if str(path) not in _switch_records(env):
        return False

    def change(doc) -> bool:
        record = _switch_records(env).get(str(path))
        if record is None or _switch_value(doc.unwrap()) is not False:
            return False
        table = doc[SWITCH_TABLE]
        del table[SWITCH_FEATURE]
        if record.get("made_table") and not table and "#" not in table.as_string():
            del doc[SWITCH_TABLE]
        return True

    took = _edit_file(env, path, change)
    # The record goes after the line is out of the file, so a write that fails keeps it.
    _switch_standing(env, path)
    return took


def take_switches(env: Mapping[str, str] | None = None) -> tuple[list[str], list[str]]:
    """Take turns' line out of every config file on record, whether or not a guard is on
    and whether or not Codex is installed. A record whose file is gone, or no longer says
    false, is dropped and that file left as it is. Returns a line per file it took the line
    out of, and a line per file it couldn't read or write, which keeps its record; every
    other file on record is done all the same."""
    took: list[str] = []
    left: list[str] = []
    for name in sorted(_switch_records(env)):
        path = Path(name)
        try:
            if _take_switch(env, path):
                took.append(f"took turns' line {SWITCH_LINE} under [{SWITCH_TABLE}] out of "
                            f"{path}, so Codex agents there can open terminal shells again; "
                            "if you wrote that line yourself, put it back")
        except (CodexConfigError, OSError) as exc:
            left.append(f"left turns' line {SWITCH_LINE} in {path} as it is: {exc}")
    return took, left


#: The name of the doctor's row for turns' terminal-shell line.
SWITCH_ROW = "Codex terminal shells"


def switch_row(env: Mapping[str, str] | None = None):
    """The doctor's row for turns' terminal-shell line: a warning naming each file on
    record that still holds the line, or can't be read, and `moxi install turns`; None when
    there is none. It asks Codex nothing, and writes nothing but the dropping of a record
    whose line is gone."""
    from moxi.doctor import Row

    from .config import MODULE

    held: list[str] = []
    unread: list[str] = []
    try:
        records = sorted(_switch_records(env))
    except LookupError:
        return None
    for name in records:
        try:
            value, ours = _switch_standing(env, Path(name))
        except (CodexConfigError, OSError) as exc:
            unread.append(f"{name} ({exc})")
            continue
        if ours and value is False:
            held.append(name)
    if not held and not unread:
        return None
    said = []
    if held:
        said.append(f"turns' line {SWITCH_LINE} under [{SWITCH_TABLE}] is still in "
                    f"{', '.join(held)}, so Codex agents that read it can't open a terminal "
                    f"shell; {_FIX} takes it out")
    if unread:
        said.append(f"turns' line {SWITCH_LINE} is on record in a file that can't be read: "
                    f"{', '.join(unread)}; fix that and run {_FIX}")
    detail = ". ".join(said)
    if unread and held:
        return Row(MODULE, SWITCH_ROW, "warn", detail,
                   problem="Turns still keeps Codex agents from opening a terminal "
                   "shell, and could not check every config file",
                   fix_words="Install turns again so it takes its line out of the "
                   "files it can read, then fix the other and install again",
                   fix_command=_INSTALL)
    if unread:
        return Row(MODULE, SWITCH_ROW, "warn", detail,
                   problem="Turns could not check a Codex config file where it may "
                   "still block terminal shells",
                   fix_words="Fix the unreadable file, then install turns again so it "
                   "takes its line out")
    return Row(MODULE, SWITCH_ROW, "warn", detail,
               problem="Turns still keeps Codex agents from opening a terminal shell",
               fix_words="Install turns again so it takes the line that stops them "
               "out of the Codex config",
               fix_command=_INSTALL)


# -- the doctor ----------------------------------------------------------------------------


def find_program(env: Mapping[str, str] | None = None) -> str | None:
    """The Codex program the doctor asks: the one turns runs (`codex.program`), or None
    when there is none. Raises as `codex_appserver.program` does."""
    from .codex_appserver import program

    return program(env)


def installed(env: Mapping[str, str] | None = None) -> bool:
    """Whether Codex is installed here, by the program turns runs (`find_program`):
    `codex` on PATH, or the one `codex.program` names. A `codex.program` that names no
    program, or a turns config that won't read, counts as installed: Codex is meant to be
    here, and the doctor's "Codex binary" row names what is wrong."""
    try:
        return find_program(env) is not None
    except Exception:  # noqa: BLE001 - a codex.program that fails: Codex may be here
        return True


def ask(placed: Placed, program: str, *, cwd=None, timeout_s: float = ASK_TIMEOUT_S,
        env: Mapping[str, str] | None = None) -> dict:
    """Codex's own entry for turns' hook: `program` started as `codex app-server` on a
    private socket, `initialize`, then `hooks/list` for `cwd` (default this process's
    folder; a user hook is the same in every folder), all within `timeout_s`, and the
    app-server stopped again. Returns the listed hook, or {} when Codex doesn't list it.
    Raises `CodexUnasked` with the reason when Codex can't be asked."""
    from .codex_appserver import AppServer
    from .doctor import _READS, _Late

    reads = _READS.get()
    try:
        from .codex_ws import AppServerClient
    except ModuleNotFoundError as exc:
        raise _CodexExtraMissing("turns' codex extra is not installed") from exc
    deadline = time.monotonic() + timeout_s

    def left() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CodexUnasked(f"Codex did not answer hooks/list within {timeout_s:g} s")
        return remaining

    server_dir = Path(tempfile.mkdtemp(prefix="moxi-turns-hooks-"))
    server = AppServer(server_dir / "app.sock", binary=program,
                       env=None if env is None else dict(env))
    ws = None
    lifeline = None
    try:
        if reads is not None and time.monotonic() >= reads.deadline:
            raise _Late
        server.start()
        if reads is not None and server.process is not None:
            lifeline = getattr(server.process, "lifeline", None)
            if lifeline is not None:
                reads.hold(lifeline)
        if not server.wait_for_socket(timeout=left()):
            raise CodexUnasked(f"its app-server did not start (exit {server.returncode})")
        ws = AppServerClient(server.socket_path, timeout=left())
        ws.connect(open_timeout=left())
        ws.initialize()
        result = ws.call("hooks/list", {"cwds": [str(cwd or os.getcwd())]}, timeout=left())
    except (CodexUnasked, _Late):
        raise
    except Exception as exc:  # noqa: BLE001 - any failure is a Codex that wasn't asked
        if time.monotonic() >= deadline:
            raise CodexUnasked(f"Codex did not answer hooks/list within {timeout_s:g} s") \
                from exc
        reason = str(exc).strip() or type(exc).__name__
        raise CodexUnasked(f"hooks/list failed: {reason}") from exc
    finally:
        if ws is not None:
            ws.close()
        try:
            server.stop()
        finally:
            if lifeline is not None:
                reads.drop(lifeline)
            shutil.rmtree(server_dir, ignore_errors=True)
    for entry in (result or {}).get("data") or [] if isinstance(result, Mapping) else []:
        for hook in (entry or {}).get("hooks") or []:
            if isinstance(hook, Mapping) and hook.get("key") == placed.key:
                return dict(hook)
    return {}


def _unnamed(matcher: str | None, env: Mapping[str, str] | None) -> list[str]:
    """The Codex patterns of the guards on now that `matcher` doesn't name."""
    from . import guards

    loaded = guards.load(env=os.environ if env is None else env)
    wanted_patterns = sorted({p for on in loaded.on for p in on.guard.patterns("codex")})
    return [p for p in wanted_patterns if not codex_hooks.names(matcher, p)]


#: The doctor row's name.
ROW = "Codex hook"
_FIX = "moxi install turns"
#: The same command as a list, so a row never splits the finished line.
_INSTALL = ["moxi", "install", "turns"]
_CHECK = ["moxi", "doctor", "turns"]
#: The line setup says when it skips Codex's step.
SKIPPED = ("Codex is not installed; skipped its guards hook. Run moxi install turns "
           "again once Codex is installed to place it.")
#: How each doctor row that speaks of Codex's hook says Codex isn't here (`installed`).
NOT_INSTALLED = "Codex is not installed here"
RUN_ROW = "Codex hook runs"


def run_check(env: Mapping[str, str] | None = None) -> tuple[bool, str]:
    """Run the placed command as Codex runs a hook and check the ping's answer.

    A guards-only ping given ``{}`` has no tool name, so it prints Codex's refusal with
    `guards_ping.CANNOT_CHECK` and exits 0, loading no guards and writing nothing. This
    proves the shell parses the command, the program starts, its interpreter imports
    turns, and the ping answers as Codex's hook. This function never raises.
    """
    outcome, detail = _run_check(env)
    return outcome == "ok", detail


def _run_check(env: Mapping[str, str] | None) -> tuple[str, str]:
    """The hook run's outcome and the detail for setup and the doctor."""
    from . import guards_ping

    try:
        placed = find(env)
    except (CodexConfigError, LookupError) as exc:
        return "config", f"the Codex config can't be read: {exc}"
    if placed is None:
        try:
            config_dir = codex_dir(env)
        except LookupError as exc:
            return "config", f"the Codex config can't be read: {exc}"
        return "missing", f"turns' guards hook is not in {config_dir}"
    shell = codex_shell.hook_shell(env)
    command = placed.group["hooks"][0]["command"]
    run_env = dict(os.environ if env is None else env)
    run_env.pop(codex_hooks.HOST_ENV, None)
    try:
        ran = _run_hook_check(command, shell, run_env)
        lines = [line.strip() for line in ran.stdout.splitlines() if line.strip()]
        last = lines[-1] if lines else ""
        expected = json.loads(guards_ping.codex_deny(guards_ping.CANNOT_CHECK))
        try:
            answer = json.loads(last) if last else None
        except ValueError:
            answer = None
    except Exception as exc:  # noqa: BLE001 - a doctor check reports every failure
        outcome = "failed"
        why = str(exc).strip() or type(exc).__name__
    else:
        if ran.error is None and ran.returncode == 0 and answer == expected:
            return "ok", (f"Codex runs hooks through {shell.program}, and turns' hook "
                          "command starts the ping there")
        if ran.error is not None:
            outcome = "timeout" if ran.error.startswith("no answer within ") else "shell"
            why = ran.error
        elif ran.returncode != 0:
            outcome = "failed"
            stderr = next((line.strip() for line in ran.stderr.splitlines() if line.strip()), "")
            why = f"exit {ran.returncode}: {stderr}" if stderr else \
                f"exit {ran.returncode} with nothing on standard error"
        else:
            outcome = "other-output"
            why = f"exit 0 with other output: {last[:200] or 'nothing'}"
    return outcome, (f"Codex runs hooks through {shell.program}, and turns' hook command in "
                   f"{placed.path} doesn't start the ping there: {why}")


def _run_hook_check(command: str, shell: codex_shell.HookShell, env) -> codex_shell.Ran:
    """Run the hook as Codex does, with a lifeline when the doctor owns the run."""
    from .doctor import _READS, _probe_process

    timeout_s = codex_shell.RUN_CHECK_S
    if _READS.get() is None:
        return codex_shell.run_command(command, shell, stdin="{}", timeout_s=timeout_s, env=env)
    argv = [shell.program, *shell.args, command]
    if os.name == "nt" and any(arg.lower() == "/c" for arg in shell.args):
        argv = subprocess.list2cmdline([shell.program, *shell.args]) + f' "{command}"'
    try:
        ran = _probe_process(argv, timeout_s=timeout_s, env=env, stdin_data="{}")
    except OSError as exc:
        return codex_shell.Ran(None, "", "", f"{shell.program} did not start: {exc}")
    except subprocess.TimeoutExpired:
        return codex_shell.Ran(None, "", "", f"no answer within {timeout_s:g} s")
    return codex_shell.Ran(ran.returncode, ran.stdout, ran.stderr, None)


def run_row(env: Mapping[str, str] | None = None):
    """The doctor's row that sees a command the shell cannot parse.

    The trust rows cannot see that fault because such a command is still trusted.
    """
    from moxi.doctor import Row

    from .config import MODULE
    from .doctor import _READS

    reads = _READS.get()
    if reads is not None and threading.current_thread() is reads.reader:
        return reads.row(RUN_ROW, reads.codex[RUN_ROW])

    if not installed(env):
        return Row(MODULE, RUN_ROW, "off", f"{NOT_INSTALLED}, so no hook of turns' runs here")
    try:
        placed = find(env)
    except (CodexConfigError, LookupError):
        placed = None
    if placed is None:
        return Row(MODULE, RUN_ROW, "off", f'no hook of turns\' to run; the "{ROW}" row says why')
    outcome, said = _run_check(env)
    if outcome == "ok":
        return Row(MODULE, RUN_ROW, "ok", said)
    detail = f"{said}. Codex reads a hook that fails as no answer and runs the call"
    if outcome == "shell":
        return Row(MODULE, RUN_ROW, "fail", detail,
                   problem="The shell Codex runs hooks through did not start, so calls run unguarded",
                   fix_words="Get that shell to start, then try the turns checks again",
                   fix_command=_CHECK)
    if outcome == "timeout":
        return Row(MODULE, RUN_ROW, "fail", detail,
                   problem="Turns' Codex hook did not answer within the doctor's wait, "
                   "so calls may run unguarded",
                   fix_words="Try the turns checks again",
                   fix_command=_CHECK)
    return Row(MODULE, RUN_ROW, "fail", detail,
               problem=_run_problem(outcome),
               fix_words="Install turns again so it rewrites the Codex hook command",
               fix_command=_INSTALL)


def row(env: Mapping[str, str] | None = None, *, cwd=None,
        timeout_s: float = ASK_TIMEOUT_S):
    """The doctor's row for turns' hook in the user's Codex config, read on every run.

    It passes only when Codex, asked (`ask`), lists the hook as trusted and enabled, its
    matcher names the Codex patterns of every guard on, and the ping its command names is
    there. With Codex not installed here (`installed`) the row reads `off`, saying so,
    whether or not a hook of turns' is left in the files from before: nothing runs it
    until Codex is installed, and then the row checks it. A hook missing from the files
    fails; one whose ping isn't there fails (Codex can't start it and runs
    the call); one Codex lists as missing, disabled, `untrusted` or `modified` fails. When
    Codex can't be asked (no Codex program, an app-server that doesn't start, a
    `hooks/list` that errs or doesn't answer in time), that is never read as trusted:
    the files are read by Codex's
    rule, and the row warns, saying why Codex wasn't asked, when they show the hook
    trusted, and fails naming what they show otherwise. A home folder nothing places
    fails, naming that."""
    from moxi.doctor import Row

    from .config import MODULE
    from .doctor import _READS, _Late

    reads = _READS.get()
    if reads is not None and threading.current_thread() is reads.reader:
        return reads.row(ROW, reads.codex[ROW])

    if not installed(env):
        return _not_installed_row(Row, MODULE, env)
    try:
        config_dir = codex_dir(env)
        placed, status = files_status(env)
    except LookupError as exc:
        return Row(MODULE, ROW, "fail", f"Codex's config folder can't be found: {exc}",
                   problem="Codex's config folder cannot be found")
    except CodexConfigError as exc:
        return Row(MODULE, ROW, "fail", str(exc),
                   problem="Turns cannot read Codex's config, so it cannot check the "
                   "hook",
                   fix_words="Fix the unreadable Codex config file, then install turns again")
    if placed is None:
        return Row(MODULE, ROW, "fail", f"turns' guards hook is missing from {config_dir}: "
                   "Codex runs every call unguarded",
                   problem="Turns' Codex hook is missing, so Codex runs every call "
                   "unguarded",
                   fix_words="Install turns again so it places the Codex hook",
                   fix_command=_INSTALL)
    if not ping_present(placed.group):
        words = command_words(placed.group)
        return Row(MODULE, ROW, "fail", f"turns' hook in {placed.path} names a ping that "
                   f"isn't there ({words[0] if words else '?'}): Codex can't start it and "
                   "runs every call unguarded",
                   problem="Turns' Codex hook starts a program that is not there, "
                   "so Codex runs every call unguarded",
                   fix_words="Install turns again so its Codex hook starts the right program",
                   fix_command=_INSTALL)
    try:
        unnamed = _unnamed(placed.matcher, env)
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        unnamed = []
        missing_note = f"; the guards on could not be read: {exc}"
    else:
        missing_note = ""
    if unnamed:
        return Row(MODULE, ROW, "fail", f"its matcher in {placed.path} doesn't name "
                   f"{', '.join(unnamed)}, which a guard on covers",
                   problem="Turns' Codex hook leaves out a tool that a guard covers, "
                   "so calls to that tool run unguarded",
                   fix_words="Install turns again so its Codex hook covers every guarded tool",
                   fix_command=_INSTALL)
    try:
        program = find_program(env)
        if program is None:
            raise CodexUnasked("there is no Codex program here")
        listed = ask(placed, program, cwd=cwd, timeout_s=timeout_s, env=env)
    except _Late:
        raise
    except Exception as exc:  # noqa: BLE001 - CodexUnasked, or codex.program that fails
        why = str(exc).strip() or type(exc).__name__
        unread = bool(missing_note)
        if status == codex_hooks.TRUSTED:
            if unread:
                problem = ("Codex could not be asked, nor the guards read, though the "
                           "files show the hook as trusted")
            else:
                problem = ("Codex could not be asked, though the files show the hook "
                           "as trusted")
            words, command = None, None
            if isinstance(exc, _CodexExtraMissing):
                words = "Install turns' Codex extra so turns can ask Codex"
                command = ["moxi", "install", "turns", "--with", "codex"]
            return Row(MODULE, ROW, "warn",
                       f"could not ask Codex ({why}); {placed.path} and its trust in "
                       f"{config_dir / CONFIG_FILE} show turns' hook trusted{missing_note}",
                       problem=problem, fix_words=words, fix_command=command)
        return Row(MODULE, ROW, "fail", f"could not ask Codex ({why}); the files show "
                   f"turns' hook {placed.key} as {status}: Codex skips it",
                   problem=_unasked_problem(status, guards_unread=unread),
                   fix_words="Install turns again so it writes the hook and records "
                   "it as trusted",
                   fix_command=_INSTALL)
    if not listed:
        return Row(MODULE, ROW, "fail", f"Codex does not list turns' hook {placed.key}: "
                   "Codex skips it",
                   problem="Codex does not list turns' hook, so Codex skips it",
                   fix_words="Install turns again so it writes the Codex hook again, "
                   "and check that hooks are not switched off in Codex's config",
                   fix_command=_INSTALL)
    if not listed.get("enabled", True):
        return Row(MODULE, ROW, "fail", f"Codex lists turns' hook {placed.key} as disabled: "
                   "Codex skips it, and moxi install turns turns it back on",
                   problem="Codex has turns' hook switched off, so Codex skips it",
                   fix_words="Install turns again so it turns the Codex hook back on",
                   fix_command=_INSTALL)
    trust = listed.get("trustStatus")
    if trust != codex_hooks.TRUSTED:
        return Row(MODULE, ROW, "fail", f"Codex lists turns' hook {placed.key} as "
                   f"{trust!r}, not trusted: Codex skips it",
                   problem=_trust_problem(trust),
                   fix_words="Install turns again so it writes the hook and records "
                   "it as trusted",
                   fix_command=_INSTALL)
    return Row(MODULE, ROW, "ok", f"Codex lists turns' hook {placed.key} as trusted"
               f"{missing_note}")


def _unasked_problem(status: str, *, guards_unread: bool) -> str:
    """The sentence when Codex could not be asked and the files do not show the hook trusted."""
    if guards_unread and status == UNTRUSTED:
        return ("Codex could not be asked, the hook is not trusted and the guards on "
                "could not be read")
    if guards_unread and status == DISABLED:
        return ("Codex could not be asked, the hook is switched off and the guards on "
                "could not be read")
    if guards_unread and status == MODIFIED:
        return ("Codex could not be asked, the hook has changed and the guards on "
                "could not be read")
    if guards_unread:
        return ("Codex could not be asked, Codex skips the hook and the guards on "
                "could not be read")
    if status == UNTRUSTED:
        return ("Codex could not be asked and the files show the hook as not trusted, "
                "so Codex skips it")
    if status == DISABLED:
        return ("Codex could not be asked and the files show the hook switched off, "
                "so Codex skips it")
    if status == MODIFIED:
        return ("Codex could not be asked and the files show the hook changed since "
                "it was trusted")
    return "Codex could not be asked, and the files show Codex skipping the hook"


def _trust_problem(trust: object) -> str:
    """The sentence for a hook Codex lists with a trust other than trusted."""
    if trust == UNTRUSTED:
        return "Codex has not trusted turns' hook, so Codex skips it"
    if trust == MODIFIED:
        return ("Codex sees turns' hook as changed since it was trusted, so Codex "
                "skips it")
    return "Codex does not trust turns' hook, so Codex skips it"


def _run_problem(outcome: str) -> str:
    """The sentence for a hook command that did not answer as Codex's hook."""
    if outcome == "config":
        return "Turns cannot read Codex's config, so it cannot run the hook"
    if outcome == "missing":
        return "Turns' Codex hook is not in the config, so there is nothing to run"
    if outcome == "other-output":
        return ("Turns' Codex hook did not give the answer turns expects, so calls "
                "may run unguarded")
    return "Turns' Codex hook command failed, so Codex runs calls unguarded"


def _not_installed_row(row_type, module, env: Mapping[str, str] | None):
    """The row with Codex not installed: `off`, naming a hook of turns' left from before."""
    try:
        placed = find(env)
    except (LookupError, CodexConfigError):
        placed = None
    if placed is None:
        return row_type(module, ROW, "off", f"{NOT_INSTALLED}, so turns places no hook "
                        "for it; moxi install turns places it once Codex is installed")
    return row_type(module, ROW, "off", f"{NOT_INSTALLED}; turns' hook from before is "
                    f"still in {placed.path}, unchecked until Codex is installed")


__all__ = ["ASK_TIMEOUT_S", "CODEX_HOME_ENV", "CONFIG_FILE", "CodexConfigError",
           "CodexUnasked", "HOOKS_FILE", "Placed", "ROW", "RUN_ROW", "TIMEOUT_S",
           "ask", "codex_dir",
           "NOT_INSTALLED", "command_line", "command_words",
           "files_status", "find",
           "find_program", "group_hash", "installed", "is_ours", "patterns", "ping_argv",
           "ping_present", "place", "remove", "row", "run_check", "run_row", "SKIPPED",
           "SWITCH_FEATURE", "SWITCH_FILE", "SWITCH_LINE", "SWITCH_ROW", "SWITCH_TABLE",
           "switch_row", "take_switches",
           "trust_entry", "trust_key", "wanted"]
