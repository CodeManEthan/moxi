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

The terminal-shell line. While the removal guard is on, turns also keeps
`unified_exec_tty = false` under `[features]` in that `config.toml` (`follow_guard`), so
agents in runs started by hand open no terminal shell. Whether the guard is on is the guard
loader's answer (`removal_guard`), and whether this Codex has the feature is that Codex's
(`codex_tty`), asked in an empty folder. turns writes the line only when this Codex lists
the feature as on and the file doesn't name it, asks again, and takes its line out when
the answer still isn't off. A value of the user's is never changed. `SWITCH_FILE` in
turns' state directory records each config file turns wrote the line in and whether turns
made the `[features]` table; without a record the line is the user's. A record goes as
soon as turns finds its file without the key, or with another value than false. turns
takes its line out when the guard is off or this Codex no longer lists the feature, and
uninstall takes out every line on record. The file is the one Codex reads, every link
followed (`_config_file`), and each read, write, record and removal of the line names that
file. What decides a write or the drop of a record is read under the lock it holds.

The run check starts the written command through Codex's hook shell. Setup runs it after
each write, and the doctor's "Codex hook runs" row runs it on every doctor pass, because
a trusted command can still fail to start and Codex then runs the call.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
import time
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import harnesses as harness_table

from . import codex_hooks, codex_shell, codex_tty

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
#: How long the doctor's question to Codex may take in all, in seconds: the app-server's
#: start, `initialize` and `hooks/list`.
ASK_TIMEOUT_S = 10.0
#: turns' lock on the Codex config, in its state directory: no lock file is left in the
#: user's Codex folder.
LOCK_FILE = "codex-config.lock"
#: The record of the config files turns wrote its terminal-shell line in, in its state
#: directory: `{<the file's real path>: {"made_table": bool}}`.
SWITCH_FILE = "codex-terminal-shells.json"
#: The trust statuses a file read gives, besides Codex's own.
MISSING = "missing"
DISABLED = "disabled"
UNTRUSTED = "untrusted"
MODIFIED = "modified"


class CodexConfigError(RuntimeError):
    """A Codex config file turns must change can't be read or written."""


class CodexUnasked(RuntimeError):
    """Codex could not be asked about its hooks; the message says why."""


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


def group_hash(group: Mapping) -> str:
    """The hash Codex trusts `group` by, from its handler and matcher as written, with
    Codex's defaults for a field left out."""
    one = dict(group["hooks"][0])
    handler = {"type": one.get("type", "command"), "command": one.get("command"),
               "timeout": one.get("timeout", CODEX_DEFAULT_TIMEOUT_S),
               "async": bool(one.get("async", False))}
    matcher = group.get("matcher")
    return codex_hooks.trusted_hash(LABEL, handler, matcher if isinstance(matcher, str)
                                    else None)


def trust_key(path: Path, index: int, handler: int = 0) -> str:
    return f"{path}:{LABEL}:{index}:{handler}"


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


def _groups(hooks: Mapping) -> list:
    groups = hooks.get(EVENT)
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
    entry = trust_entry(placed.key, env)
    if entry is None or not entry.get("trusted_hash"):
        return placed, UNTRUSTED
    if entry.get("enabled") is False:
        return placed, DISABLED
    if entry.get("trusted_hash") != placed.hash:
        return placed, MODIFIED
    return placed, codex_hooks.TRUSTED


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


def removal_guard(env: Mapping[str, str] | None = None) -> tuple[bool | None, str | None]:
    """Whether the removal guard is on, as the guard loader and its record say
    (`guards.seen.facts`): `(value, None)`, or `(None, why)` when turns' config can't be
    read. A guard that is on but didn't load is on."""
    from moxi.config import ConfigError

    from . import config, guards
    from .guards import seen

    try:
        listed = list(config.load(env)[guards.ON_KEY])
    except ConfigError as exc:
        return None, str(exc)
    loaded = guards.load(listed, env=os.environ if env is None else env)
    last = seen.read_record(seen.record_path(env))
    return seen.facts(loaded, last, config_ok=True, env=env)["removal"], None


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


def _config_file(env: Mapping[str, str] | None) -> Path:
    """The file Codex reads as the user's `config.toml`, every link followed, so its name
    may be another: the one `SWITCH_FILE` names and the terminal-shell line goes in."""
    return Path(os.path.realpath(codex_dir(env) / CONFIG_FILE))


def _switch_value(data) -> object:
    """The feature's value in a parsed `config.toml`; None when the file doesn't name it."""
    table = (data or {}).get(codex_tty.TABLE)
    return table.get(codex_tty.FEATURE) if isinstance(table, Mapping) else None


def _switch_standing(env: Mapping[str, str] | None, path: Path) -> tuple[object, bool]:
    """The feature's value in config file `path`, and whether the line is turns'. Drops a
    record whose file, read again under the lock, doesn't say false."""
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


def _write_switch(env: Mapping[str, str] | None, path: Path) -> bool:
    """Write turns' line into config file `path`, and its record, unless the file names the
    feature by now. A record already there still says turns made the table if it did.
    Returns whether it wrote."""

    def change(doc) -> bool:
        table = doc.get(codex_tty.TABLE)
        if table is not None and (not isinstance(table, Mapping)
                                  or codex_tty.FEATURE in table):
            return False
        made = table is None \
            or bool(_switch_records(env).get(str(path), {}).get("made_table"))
        # Recorded first: a record with no line is dropped at the next look, and a line
        # with no record would be taken for the user's.
        _record_switch(env, path, {"made_table": made})
        if table is None:
            doc[codex_tty.TABLE] = {}
        doc[codex_tty.TABLE][codex_tty.FEATURE] = False
        return True

    return _edit_file(env, path, change)


def _take_switch(env: Mapping[str, str] | None, path: Path) -> bool:
    """Take turns' line out of config file `path` and drop its record. The `[features]`
    table goes too when turns made it and it holds nothing else, a comment included.
    Returns whether there was a line of turns' to take."""
    if str(path) not in _switch_records(env):
        return False

    def change(doc) -> bool:
        record = _switch_records(env).get(str(path))
        if record is None or _switch_value(doc.unwrap()) is not False:
            return False
        table = doc[codex_tty.TABLE]
        del table[codex_tty.FEATURE]
        if record.get("made_table") and not table and "#" not in table.as_string():
            del doc[codex_tty.TABLE]
        return True

    took = _edit_file(env, path, change)
    # The record goes after the line is out of the file, so a write that fails keeps it.
    _switch_standing(env, path)
    return took


def ask_switch(env: Mapping[str, str] | None = None) -> codex_tty.Answer | None:
    """What the user's Codex says about terminal shells, asked with `env` and no flag in an
    empty folder made for it, so no project's config decides it; None with no Codex here."""
    try:
        program = find_program(env)
    except Exception as exc:  # noqa: BLE001 - a codex.program that fails
        return codex_tty.Answer(codex_tty.UNKNOWN, str(exc).strip() or type(exc).__name__)
    if program is None:
        return None
    with tempfile.TemporaryDirectory(prefix="moxi-turns-ask-",
                                     ignore_cleanup_errors=True) as empty:
        return codex_tty.terminal_shells(program, env=env, cwd=empty)


#: What is said wherever the answer isn't off, before why and what to do.
UNJUDGED = "text an agent types into a running shell isn't judged in runs you start by hand"


def _unjudged(answer: codex_tty.Answer, value: object, path: Path) -> str:
    """The line for an answer that isn't off, the feature reading `value` in `path`."""
    why, fix = codex_tty.why_unjudged(answer)
    if answer.state == codex_tty.ON and value is True:
        why, fix = f"{path} sets {codex_tty.KEY} to true", "take that line out"
    elif answer.state == codex_tty.ON and value is None:
        why = "Codex still has terminal shells on"
        fix = f"see what sets {codex_tty.KEY}"
    elif answer.state == codex_tty.ON:
        why = f"something other than {path} turns terminal shells on"
    return f"{UNJUDGED}: {why}. To have it judged, {fix}, then run {_FIX}"


def follow_guard(env: Mapping[str, str] | None = None) -> list[str]:
    """Bring the user's Codex config in line with the removal guard, as the module says.
    Returns the lines to print: what it wrote or took out, and where text typed into a
    running shell isn't judged though the guard is on. Called again it changes nothing.
    Raises `CodexConfigError` for a config that can't be read or written, and
    `LookupError` with no home folder."""
    is_on, why = removal_guard(env)
    if is_on is None:
        return [f"left the Codex config as it is, since turns' config can't be read: {why}"] \
            if _codex_here(env) else []
    path = _config_file(env)
    if not is_on:
        return [f"the removal guard is off, so took {codex_tty.KEY} = false out of {path}; "
                "agents can open terminal shells again"] if _take_switch(env, path) else []
    # Read before Codex is asked, so its answer is never older than the value.
    value, _ = _switch_standing(env, path)
    answer = ask_switch(env)
    if answer is None or answer.state == codex_tty.OFF:
        return []
    lines = []
    if answer.state == codex_tty.ABSENT and _take_switch(env, path):
        lines.append(f"took {codex_tty.KEY} = false out of {path}: this Codex doesn't have it")
    elif answer.state == codex_tty.ON and value is None:
        wrote = _write_switch(env, path)
        answer = ask_switch(env) or answer
        if answer.state == codex_tty.OFF and not wrote:
            return []       # the file came to say false since the look
        if answer.state == codex_tty.OFF:
            return [f"the removal guard is on, so wrote {codex_tty.KEY} = false into {path}: "
                    "agents in Codex runs you start by hand can't answer a prompt or use a "
                    "terminal program from now on. To take it back, run moxi config set "
                    f"turns guards.removal false, then {_FIX}"]
        if wrote:
            _take_switch(env, path)
        value, _ = _switch_standing(env, path)
    return [*lines, _unjudged(answer, value, path)]


def take_switches(env: Mapping[str, str] | None = None) -> list[str]:
    """Take turns' line out of every config file on record. Returns a line per removal.
    Raises `CodexConfigError`."""
    return [f"took {codex_tty.KEY} = false out of {path}"
            for path in sorted(_switch_records(env)) if _take_switch(env, Path(path))]


#: The name of the doctor's row for terminal shells.
SWITCH_ROW = "Codex terminal shells"


def switch_row(env: Mapping[str, str] | None = None):
    """The doctor's row for terminal shells in runs that use the user's own Codex config,
    asked of Codex on every run, or None when there is nothing to say: Codex isn't here, or
    the guard is off and no line of turns' is left. It writes nothing but the dropping of a
    record whose line is gone."""
    from moxi.doctor import Row

    from .config import MODULE

    def warn(detail: str):
        return Row(MODULE, SWITCH_ROW, "warn", detail, _FIX)

    if not _codex_here(env):
        return None
    is_on, why = removal_guard(env)
    if is_on is None:
        return Row(MODULE, SWITCH_ROW, "warn", "whether the removal guard is on can't be "
                   f"told, since turns' config can't be read: {why}")
    try:
        path = _config_file(env)
        value, ours = _switch_standing(env, path)
    except (CodexConfigError, LookupError, OSError) as exc:
        return warn(str(exc)) if is_on else None
    if not is_on:
        return warn(f"the removal guard is off and turns' line {codex_tty.KEY} = false is "
                    f"still in {path}") if ours else None
    answer = ask_switch(env)
    if answer is None:
        return None
    if answer.state == codex_tty.OFF:
        return Row(MODULE, SWITCH_ROW, "ok", "with your Codex config agents can't open a "
                   "terminal shell, so typed text can't pass the guard; a project's own "
                   "config, a profile or a launch flag can turn it back on")
    if answer.state == codex_tty.ON and value is None:
        return warn(UNJUDGED)
    said = _unjudged(answer, value, path)
    if answer.state == codex_tty.ABSENT and ours:
        said += (f". turns' line in {path} does nothing for this Codex, and {_FIX} takes it "
                 "out")
    return warn(said)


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


def _codex_here(env: Mapping[str, str] | None = None) -> bool:
    """`installed`, but with a turns config that won't read, by `codex` on PATH alone, since
    `codex.program` can't be known then."""
    from moxi.config import ConfigError

    from .codex_appserver import BINARY

    try:
        return find_program(env) is not None
    except ConfigError:
        path = (os.environ if env is None else env).get("PATH")
        return shutil.which(BINARY, path=path) is not None
    except Exception:  # noqa: BLE001 - a codex.program that fails: Codex may be here
        return True


#: Why the doctor can't ask Codex on a system whose Python has no Unix sockets.
NO_UNIX_SOCKETS = ("turns reaches Codex's app-server by a Unix socket, which Python has "
                   "none of on this system")


def unix_sockets() -> bool:
    """Whether this Python has Unix sockets, the way `ask` reaches Codex's app-server."""
    return hasattr(socket, "AF_UNIX")


def ask(placed: Placed, program: str, *, cwd=None, timeout_s: float = ASK_TIMEOUT_S,
        env: Mapping[str, str] | None = None) -> dict:
    """Codex's own entry for turns' hook: `program` started as `codex app-server` on a
    private socket, `initialize`, then `hooks/list` for `cwd` (default this process's
    folder; a user hook is the same in every folder), all within `timeout_s`, and the
    app-server stopped again. Returns the listed hook, or {} when Codex doesn't list it.
    Raises `CodexUnasked` with the reason when Codex can't be asked, without starting it
    when this Python has no Unix sockets (Windows)."""
    from .codex_appserver import AppServer

    if not unix_sockets():
        raise CodexUnasked(NO_UNIX_SOCKETS)

    try:
        from .codex_ws import AppServerClient
    except ModuleNotFoundError as exc:
        raise CodexUnasked("turns' codex extra is not installed") from exc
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
    try:
        server.start()
        if not server.wait_for_socket(timeout=left()):
            raise CodexUnasked(f"its app-server did not start (exit {server.returncode})")
        ws = AppServerClient(server.socket_path, timeout=left())
        ws.connect(open_timeout=left())
        ws.initialize()
        result = ws.call("hooks/list", {"cwds": [str(cwd or os.getcwd())]}, timeout=left())
    except CodexUnasked:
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
        server.stop()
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
    from . import guards_ping

    try:
        placed = find(env)
    except (CodexConfigError, LookupError) as exc:
        return False, f"the Codex config can't be read: {exc}"
    if placed is None:
        try:
            config_dir = codex_dir(env)
        except LookupError as exc:
            return False, f"the Codex config can't be read: {exc}"
        return False, f"turns' guards hook is not in {config_dir}"
    shell = codex_shell.hook_shell(env)
    command = placed.group["hooks"][0]["command"]
    run_env = dict(os.environ if env is None else env)
    run_env.pop(codex_hooks.HOST_ENV, None)
    try:
        ran = codex_shell.run_command(command, shell, stdin="{}",
                                      timeout_s=codex_shell.RUN_CHECK_S, env=run_env)
        lines = [line.strip() for line in ran.stdout.splitlines() if line.strip()]
        last = lines[-1] if lines else ""
        expected = json.loads(guards_ping.codex_deny(guards_ping.CANNOT_CHECK))
        try:
            answer = json.loads(last) if last else None
        except ValueError:
            answer = None
    except Exception as exc:  # noqa: BLE001 - a doctor check reports every failure
        ran = None
        last = ""
        why = str(exc).strip() or type(exc).__name__
    else:
        if ran.error is None and ran.returncode == 0 and answer == expected:
            return True, (f"Codex runs hooks through {shell.program}, and turns' hook "
                          "command starts the ping there")
        if ran.error is not None:
            why = ran.error
        elif ran.returncode != 0:
            stderr = next((line.strip() for line in ran.stderr.splitlines() if line.strip()), "")
            why = f"exit {ran.returncode}: {stderr}" if stderr else \
                f"exit {ran.returncode} with nothing on standard error"
        else:
            why = f"exit 0 with other output: {last[:200] or 'nothing'}"
    return False, (f"Codex runs hooks through {shell.program}, and turns' hook command in "
                   f"{placed.path} doesn't start the ping there: {why}")


def run_row(env: Mapping[str, str] | None = None):
    """The doctor's row that sees a command the shell cannot parse.

    The trust rows cannot see that fault because such a command is still trusted.
    """
    from moxi.doctor import Row

    from .config import MODULE

    if not installed(env):
        return Row(MODULE, RUN_ROW, "off", f"{NOT_INSTALLED}, so no hook of turns' runs here")
    try:
        placed = find(env)
    except (CodexConfigError, LookupError):
        placed = None
    if placed is None:
        return Row(MODULE, RUN_ROW, "off", f'no hook of turns\' to run; the "{ROW}" row says why')
    ok, said = run_check(env)
    if ok:
        return Row(MODULE, RUN_ROW, "ok", said)
    return Row(MODULE, RUN_ROW, "fail",
               f"{said}. Codex reads a hook that fails as no answer and runs the call", _FIX)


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
    `hooks/list` that errs or doesn't answer in time, or a system with no Unix sockets,
    Windows among them), that is never read as trusted: the files are read by Codex's
    rule, and the row warns, saying why Codex wasn't asked, when they show the hook
    trusted, and fails naming what they show otherwise. A home folder nothing places
    fails, naming that."""
    from moxi.doctor import Row

    from .config import MODULE

    if not installed(env):
        return _not_installed_row(Row, MODULE, env)
    try:
        config_dir = codex_dir(env)
        placed, status = files_status(env)
    except LookupError as exc:
        return Row(MODULE, ROW, "fail", f"Codex's config folder can't be found: {exc}")
    except CodexConfigError as exc:
        return Row(MODULE, ROW, "fail", str(exc), _FIX)
    if placed is None:
        return Row(MODULE, ROW, "fail", f"turns' guards hook is missing from {config_dir}: "
                   "Codex runs every call unguarded", _FIX)
    if not ping_present(placed.group):
        words = command_words(placed.group)
        return Row(MODULE, ROW, "fail", f"turns' hook in {placed.path} names a ping that "
                   f"isn't there ({words[0] if words else '?'}): Codex can't start it and "
                   "runs every call unguarded", _FIX)
    try:
        unnamed = _unnamed(placed.matcher, env)
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        unnamed = []
        missing_note = f"; the guards on could not be read: {exc}"
    else:
        missing_note = ""
    if unnamed:
        return Row(MODULE, ROW, "fail", f"its matcher in {placed.path} doesn't name "
                   f"{', '.join(unnamed)}, which a guard on covers", _FIX)
    try:
        program = find_program(env)
        if program is None:
            raise CodexUnasked("there is no Codex program here")
        listed = ask(placed, program, cwd=cwd, timeout_s=timeout_s, env=env)
    except Exception as exc:  # noqa: BLE001 - CodexUnasked, or codex.program that fails
        why = str(exc).strip() or type(exc).__name__
        if status == codex_hooks.TRUSTED:
            return Row(MODULE, ROW, "warn",
                       f"could not ask Codex ({why}); {placed.path} and its trust in "
                       f"{config_dir / CONFIG_FILE} show turns' hook trusted{missing_note}")
        return Row(MODULE, ROW, "fail", f"could not ask Codex ({why}); the files show "
                   f"turns' hook {placed.key} as {status}: Codex skips it", _FIX)
    if not listed:
        return Row(MODULE, ROW, "fail", f"Codex does not list turns' hook {placed.key}: "
                   "Codex skips it", _FIX)
    if not listed.get("enabled", True):
        return Row(MODULE, ROW, "fail", f"Codex lists turns' hook {placed.key} as disabled: "
                   "Codex skips it, and moxi install turns turns it back on", _FIX)
    trust = listed.get("trustStatus")
    if trust != codex_hooks.TRUSTED:
        return Row(MODULE, ROW, "fail", f"Codex lists turns' hook {placed.key} as "
                   f"{trust!r}, not trusted: Codex skips it", _FIX)
    return Row(MODULE, ROW, "ok", f"Codex lists turns' hook {placed.key} as trusted"
               f"{missing_note}")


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
           "NOT_INSTALLED", "NO_UNIX_SOCKETS", "command_line", "command_words",
           "files_status", "find",
           "find_program", "group_hash", "installed", "is_ours", "patterns", "ping_argv",
           "ping_present", "place", "remove", "row", "run_check", "run_row", "SKIPPED",
           "SWITCH_FILE", "SWITCH_ROW", "ask_switch", "follow_guard", "removal_guard",
           "switch_row", "take_switches",
           "trust_entry", "trust_key",
           "unix_sockets", "wanted"]
