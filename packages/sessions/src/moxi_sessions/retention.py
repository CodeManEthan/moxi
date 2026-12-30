"""How long each harness keeps the transcripts sessions reads: `retention()`.

sessions reads transcripts where each harness keeps them. Except for an ended Claude Code
shell's kept output tail, every reader of sessions loses what a harness deletes.
`retention()` reads each harness's setting as it is set and changes nothing, for each of
the seven harnesses sessions reads:

* Claude Code: `cleanupPeriodDays` in `settings.json` under `${CLAUDE_CONFIG_DIR:-~/.claude}`.
  Claude Code deletes transcripts older than that many days; unset, 30.
* Codex: no setting deletes rollouts by age. Two things take a rollout out of sessions'
  reach: the switch `features.local_thread_store_compression` in
  `${CODEX_HOME:-~/.codex}/config.toml`, which compresses rollouts to `.jsonl.zst` (sessions
  lists those but reads none), and archiving a thread, which moves its rollout under
  `archived_sessions/` beside the sessions root, where sessions doesn't read.
* OpenCode and Antigravity: sessions reads no retention setting for them.
* Muse Code: `session_retention_days` in `${XDG_CONFIG_HOME:-~/.config}/muse/settings.json`
  on Unix; unset keeps sessions, and a positive value keeps them that many days. On
  Windows Muse Code does not apply the setting (its session retention runs on Unix
  only), so sessions are kept there whatever it says.
* Grok Build: `storage.cleanup_ttl_days` in `${GROK_HOME:-~/.grok}/config.toml`; unset
  or zero keeps idle sessions, and a positive value deletes them after that many days.
* Pi: no setting deletes sessions by age; Pi deletes a session only when the person
  deletes it in its session picker. Nothing is read for it.

**Accounts.** sessions reads the transcripts of every account the core `accounts` list
gives a harness, so a harness that can have several (Claude Code and Codex) gets one
answer per config folder: the environment's own first, then each configured account's,
then the harness's default folder (`~/.claude`, `~/.codex`) when it exists, while
`CLAUDE_CONFIG_DIR` or `CODEX_HOME` names another and no root setting names the root,
read as source.py reads the roots (`moxi.accounts.listed`, `env_for`, and `path_key`, so a
folder listed twice is read once). A list that can't be read reads as the environment's
folder alone, as the roots do. With several answers each names its folder in its lines
and `brief`, and an account folder that doesn't exist or can't be read says so (a
configured account's warns), which a folder with no settings file (the default days)
never does. With one, the answer is the environment's alone, as it reads without the
list.

For Claude Code and Codex it also names the archive folders sessions' config gives
(`claude.archives`, `codex.archives`) in `archive_dirs` and a line, without touching them,
on the harness's first answer only: what a folder holds stays as long as whoever keeps it
keeps it, and sessions never changes it.

Each harness's answer is a `Retention`, with `lines` that a setup prints and `brief`, the
doctor's words. The files are found over the environment (this process's unless one is
handed in), not through sessions' root keys: a configured root moves where sessions reads,
not where the harness keeps its settings.
"""

from __future__ import annotations

import json
import os
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from moxi import accounts as moxi_accounts
from moxi import harnesses as harness_table
from moxi.config import ConfigError

from .shape import ANTIGRAVITY, CLAUDE, CODEX, GROK, MUSE, OPENCODE, PI

#: Claude Code's setting, and the days it keeps transcripts when the setting is unset.
CLAUDE_KEY = "cleanupPeriodDays"
CLAUDE_DEFAULT_DAYS = 30
#: Codex's compression switch, as a dotted key in its `config.toml`.
CODEX_KEY = "features.local_thread_store_compression"
#: Where Codex moves an archived thread's rollout, under its home.
CODEX_ARCHIVE = "archived_sessions"
#: Muse Code's session retention setting.
MUSE_KEY = "session_retention_days"
#: Grok Build's idle-session cleanup setting.
GROK_KEY = "storage.cleanup_ttl_days"
#: The line that comes before the harnesses' lines.
HEAD = ("sessions reads transcripts where each harness keeps them; except an ended Claude "
        "Code shell's kept output tail, nothing outlives a harness's own cleanup.")


@dataclass(frozen=True)
class Retention:
    """One harness's retention as set.

    * `harness`: `claude`, `codex`, `opencode`, `muse`, `grok`, `antigravity` or `pi`.
      Claude Code and Codex have one per config folder sessions reads.
    * `file`: the settings file read (None for OpenCode, Antigravity, Pi, and Muse Code
      on Windows), under the account's folder; `key`: the setting read there.
    * `value`: the setting as written, None when the file doesn't set it or doesn't exist.
    * `reason`: why the file could not be read or parsed, else None.
    * `archive` and `archived`: Codex's archive folder and the rollouts in it now (None
      when it can't be listed); None for the others.
    * `archive_dirs`: the archive folders sessions' config names for the harness, in the
      order read; none for OpenCode. Named, never opened.
    * `warn`: true when something here takes transcripts from sessions that the user may
      not expect: a file that can't be read, a configured account's folder that doesn't
      exist or can't be read, Codex's compression switched on, or a `cleanupPeriodDays` that is
      not a whole number of days, 1 or more.
    * `lines`: what a setup prints, each a plain sentence; `brief`: one short clause for the
      doctor. Where a harness has several answers, each names its config folder.
    """

    harness: str
    file: str | None
    key: str | None
    value: Any
    reason: str | None
    warn: bool
    lines: tuple[str, ...]
    brief: str
    archive: str | None = None
    archived: int | None = None
    archive_dirs: tuple[str, ...] = ()


def claude_settings(env: Mapping[str, str] | None = None) -> Path:
    """Claude Code's user settings file: `${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json`."""
    home = harness_table.own_dir(CLAUDE, env)
    assert home is not None
    return home / "settings.json"


def codex_home(env: Mapping[str, str] | None = None) -> Path:
    """Codex's home: `${CODEX_HOME:-~/.codex}`."""
    home = harness_table.own_dir(CODEX, env)
    assert home is not None
    return home


def _why(exc: Exception) -> str:
    return getattr(exc, "strerror", None) or str(exc)


def _read(path: Path, parse) -> tuple[Any, str | None]:
    """The parsed file, None when it doesn't exist, or the reason it can't be read."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"cannot be read: {_why(exc)}"
    try:
        return parse(data), None
    except (ValueError, UnicodeDecodeError) as exc:
        return None, f"cannot be parsed: {exc}"


def _claude(env: Mapping[str, str]) -> Retention:
    path = claude_settings(env)
    data, reason = _read(path, lambda b: json.loads(b.decode("utf-8-sig")))
    if reason is None and data is not None and not isinstance(data, dict):
        reason = "does not hold a JSON object"
    file = str(path)
    default = f"unset, Claude Code keeps transcripts {CLAUDE_DEFAULT_DAYS} days"
    raise_it = (f"To keep transcripts longer, raise {CLAUDE_KEY} in {file}; "
                "sessions changes no harness setting.")
    if reason is not None:
        return Retention(CLAUDE, file, CLAUDE_KEY, None, f"{file} {reason}", warn=True, lines=(
            f"Claude Code: {file} {reason}, so its {CLAUDE_KEY} is not known ({default}).",
            raise_it), brief=f"Claude Code: {file} {reason}")
    value = data.get(CLAUDE_KEY) if isinstance(data, dict) else None
    if value is None:
        unset = (f"{CLAUDE_KEY} is not set in {file}" if data is not None else
                 f"{file} doesn't exist, so {CLAUDE_KEY} is not set")
        return Retention(CLAUDE, file, CLAUDE_KEY, None, None, warn=False, lines=(
            f"Claude Code: {unset}: {CLAUDE_DEFAULT_DAYS} days. "
            f"Claude Code deletes transcripts older than that.", raise_it),
            brief=f"Claude Code: {CLAUDE_KEY} not set, {CLAUDE_DEFAULT_DAYS} days")
    if isinstance(value, bool) or not isinstance(value, int):
        return Retention(CLAUDE, file, CLAUDE_KEY, value, None, warn=True, lines=(
            f"Claude Code: {CLAUDE_KEY} is {json.dumps(value)} in {file}, which is not a "
            "whole number of days.", raise_it),
            brief=f"Claude Code: {CLAUDE_KEY} is {json.dumps(value)}, not a whole number")
    if value < 1:
        return Retention(CLAUDE, file, CLAUDE_KEY, value, None, warn=True, lines=(
            f"Claude Code: {CLAUDE_KEY} is {value} in {file}, which is below one day, so how "
            "long Claude Code keeps transcripts is not known.", raise_it),
            brief=f"Claude Code: {CLAUDE_KEY} is {value}, below one day")
    return Retention(CLAUDE, file, CLAUDE_KEY, value, None, warn=False, lines=(
        f"Claude Code: {CLAUDE_KEY} is {value} in {file}. Claude Code deletes transcripts "
        f"older than {value} days.", raise_it),
        brief=f"Claude Code: {CLAUDE_KEY} {value} days")


def _count_rollouts(rollouts_dir: Path) -> int | None:
    if not rollouts_dir.is_dir():
        return 0 if not rollouts_dir.exists() else None
    count = 0
    try:
        for _, _, names in os.walk(rollouts_dir, onerror=_raise):
            count += sum(1 for name in names if name.startswith("rollout-"))
    except OSError:
        return None
    return count


def _raise(exc: OSError) -> None:
    raise exc


def _codex(env: Mapping[str, str]) -> Retention:
    home = codex_home(env)
    path = home / "config.toml"
    file = str(path)
    archive = home / CODEX_ARCHIVE
    archived = _count_rollouts(archive)
    held = ("it holds no rollout" if archived == 0 else
            f"it holds {archived} rollout{'s' if archived != 1 else ''}"
            if archived is not None else "it cannot be listed")
    archive_line = (f"An archived Codex thread's rollout moves to {archive} ({held}), which "
                    "sessions doesn't read.")
    no_age = "Codex: no setting deletes rollouts by age."
    data, reason = _read(path, lambda b: tomllib.loads(b.decode("utf-8")))
    if reason is not None:
        return Retention(CODEX, file, CODEX_KEY, None, f"{file} {reason}", warn=True, lines=(
            no_age, f"Codex: {file} {reason}, so whether it compresses rollouts is not known.",
            archive_line), brief=f"Codex: {file} {reason}", archive=str(archive),
            archived=archived)
    features = data.get("features") if isinstance(data, dict) else None
    value = features.get(CODEX_KEY.split(".", 1)[1]) if isinstance(features, dict) else None
    if value is True:
        return Retention(CODEX, file, CODEX_KEY, value=True, reason=None, warn=True, lines=(
            no_age,
            f"Codex: {CODEX_KEY} is on in {file}: Codex compresses rollouts to .jsonl.zst, "
            "which sessions finds but can't read.", archive_line),
            brief="Codex: compression on, new rollouts can't be read", archive=str(archive),
            archived=archived)
    if value is not None and not isinstance(value, bool):
        return Retention(CODEX, file, CODEX_KEY, value, None, warn=True, lines=(
            no_age, f"Codex: {CODEX_KEY} is {value!r} in {file}, which is not true or "
            "false.", archive_line),
            brief=f"Codex: {CODEX_KEY} is {value!r}, not true or false", archive=str(archive),
            archived=archived)
    said = "off" if value is False else "not set (off)"
    return Retention(CODEX, file, CODEX_KEY, value, None, warn=False, lines=(
        no_age, f"Codex: {CODEX_KEY} is {said} in {file}.", archive_line),
        brief=f"Codex: no age limit, compression {said}, archive {held.removeprefix('it ')}",
        archive=str(archive), archived=archived)


def _opencode() -> Retention:
    return Retention(OPENCODE, None, None, None, None, warn=False,
                     lines=("OpenCode: sessions reads no retention setting for it.",),
                     brief="OpenCode: no setting read")


def _pi() -> Retention:
    """Pi: no setting deletes its sessions by age (read in Pi 0.73.1's settings and
    sessions documentation and its session picker); a session goes only when the person
    deletes it there."""
    return Retention(PI, None, None, None, None, warn=False,
                     lines=("Pi: no setting deletes sessions by age; Pi deletes a session "
                            "only when you delete it in its session picker.",),
                     brief="Pi: no age limit")


def _no_setting(harness: str) -> Retention:
    from moxi.harnesses import display_name

    label = display_name(harness)
    return Retention(harness, None, None, None, None, warn=False,
                     lines=(f"{label}: sessions reads no retention setting for it.",),
                     brief=f"{label}: no setting read")


def _grok(env: Mapping[str, str]) -> Retention:
    home = harness_table.own_dir(GROK, env)
    assert home is not None
    path = home / "config.toml"
    file = str(path)
    data, reason = _read(path, lambda b: tomllib.loads(b.decode("utf-8")))
    if reason is not None:
        return Retention(GROK, file, GROK_KEY, None, f"{file} {reason}", warn=True,
                         lines=(f"Grok Build: {file} {reason}, so {GROK_KEY} is not known.",),
                         brief=f"Grok Build: {file} {reason}")
    storage = data.get("storage") if isinstance(data, dict) else None
    value = storage.get("cleanup_ttl_days") if isinstance(storage, dict) else None
    if value is None or value == 0:
        said = "not set" if value is None else "0"
        return Retention(GROK, file, GROK_KEY, value, None, warn=False,
                         lines=(f"Grok Build: {GROK_KEY} is {said}; idle sessions are kept.",),
                         brief=f"Grok Build: cleanup {said}, sessions kept")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return Retention(GROK, file, GROK_KEY, value, None, warn=True,
                         lines=(f"Grok Build: {GROK_KEY} is {value!r} in {file}, which is "
                                "not a non-negative whole number of days.",),
                         brief=f"Grok Build: {GROK_KEY} is invalid")
    return Retention(GROK, file, GROK_KEY, value, None, warn=False,
                     lines=(f"Grok Build: {GROK_KEY} is {value} in {file}; Grok Build "
                            f"deletes sessions idle for {value} days.",),
                     brief=f"Grok Build: cleanup after {value} days")


def muse_settings(env: Mapping[str, str]) -> Path:
    """Muse Code's user settings file: `${XDG_CONFIG_HOME:-~/.config}/muse/settings.json`."""
    config = env.get("XDG_CONFIG_HOME")
    home = env.get("HOME") or str(Path.home())
    base = Path(config) if config else Path(home) / ".config"
    return base / "muse" / "settings.json"


def _muse(env: Mapping[str, str], *, system: str | None = None) -> Retention:
    if (sys.platform if system is None else system) == "win32":
        return Retention(MUSE, None, None, None, None, warn=False,
                         lines=("Muse Code: session retention runs on Unix only, so "
                                "on Windows Muse Code does not apply "
                                f"{MUSE_KEY}; sessions are kept.",),
                         brief="Muse Code: no retention on Windows")
    path = muse_settings(env)
    file = str(path)
    data, reason = _read(path, lambda b: json.loads(b.decode("utf-8-sig")))
    if reason is None and data is not None and not isinstance(data, dict):
        reason = "does not hold a JSON object"
    if reason is not None:
        return Retention(MUSE, file, MUSE_KEY, None, f"{file} {reason}", warn=True,
                         lines=(f"Muse Code: {file} {reason}, so {MUSE_KEY} is "
                                "not known.",),
                         brief=f"Muse Code: {file} {reason}")
    value = data.get(MUSE_KEY) if isinstance(data, dict) else None
    if value is None:
        return Retention(MUSE, file, MUSE_KEY, None, None, warn=False,
                         lines=(f"Muse Code: {MUSE_KEY} is not set; sessions are "
                                "kept.",),
                         brief="Muse Code: retention not set, sessions kept")
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return Retention(MUSE, file, MUSE_KEY, value, None, warn=True,
                         lines=(f"Muse Code: {MUSE_KEY} is {value!r} in {file}, "
                                "which is not a whole number of days, 1 or more.",),
                         brief=f"Muse Code: {MUSE_KEY} is invalid")
    return Retention(MUSE, file, MUSE_KEY, value, None, warn=False,
                     lines=(f"Muse Code: {MUSE_KEY} is {value} in {file}; Muse Code "
                            f"keeps sessions {value} days.",),
                     brief=f"Muse Code: retention {value} days")


def _with_archives(item: Retention, env: Mapping[str, str] | None = None) -> Retention:
    """`item` with the archive folders sessions' config names for its harness, named and
    never opened."""
    from moxi.config import ConfigError

    from .archives import archive_dirs

    from moxi.harnesses import display_name

    label = display_name(item.harness, env)
    try:
        asked_dirs = archive_dirs(item.harness)
    except ConfigError as exc:
        return replace(item, warn=True, lines=(*item.lines, (
            f"{label}: sessions' config can't be read, so its archive folders are not "
            f"known: {exc}")), brief=f"{item.brief}; archive folders not known")
    if not asked_dirs:
        return item
    many = len(asked_dirs) != 1
    return replace(item, archive_dirs=asked_dirs, lines=(*item.lines, (
        f"{label}: sessions also reads {len(asked_dirs)} archive folder{'s' if many else ''} "
        f"after the live root, in this order: {', '.join(asked_dirs)}. What an archive "
        "folder holds stays as long as whoever keeps it keeps it; sessions never "
        "writes, moves or deletes anything there.")),
        brief=f"{item.brief}; {len(asked_dirs)} archive folder{'s' if many else ''}")


def account_envs(harness: str, env: Mapping[str, str]) -> list[tuple[Path, dict[str, str]]]:
    """Each config folder of `harness` sessions reads, with the environment that names
    it: `env`'s own first, then each configured account of the core `accounts` list, then
    the harness's default folder when it exists, while its home variable names another
    and no root setting names the root, as `source` reads the roots: each account's
    variable from `moxi.accounts.env_for`, and a folder already given (by
    `moxi.accounts.path_key`) left out. A list that can't be read gives no account's
    folder, and a config that can't be read no default folder."""
    from .source import _default_env

    base = dict(env)
    own = harness_table.own_dir(harness, base)
    assert own is not None
    found = [(own, base)]
    seen = {moxi_accounts.path_key(own, base)}
    try:
        listed = moxi_accounts.listed(harness, base)
    except ConfigError:
        listed = []
    for account in listed:
        if not account.configured:
            continue
        account_env = dict(base)
        for name, value in moxi_accounts.env_for(account).items():
            if value is None:
                account_env.pop(name, None)
            else:
                account_env[name] = value
        config_dir = harness_table.own_dir(harness, account_env)
        if config_dir is None:
            continue
        key = moxi_accounts.path_key(config_dir, base)
        if key not in seen:
            seen.add(key)
            found.append((config_dir, account_env))
    try:
        default_env = _default_env(harness, base)
        default_dir = None if default_env is None else harness_table.own_dir(
            harness, default_env)
    except (ConfigError, LookupError):
        return found                     # as the roots: no setting or home, no folder
    if default_env is not None and default_dir is not None and default_dir.is_dir() \
            and moxi_accounts.path_key(default_dir, base) not in seen:
        found.append((default_dir, default_env))
    return found


def _dir_problem(config_dir: Path) -> str | None:
    """Why an account's config folder can't be read: it doesn't exist, isn't a folder,
    or can't be listed; None when it can."""
    try:
        with os.scandir(config_dir):
            return None
    except FileNotFoundError:
        return "doesn't exist"
    except NotADirectoryError:
        return "is not a folder"
    except OSError as exc:
        return f"cannot be read: {_why(exc)}"


def _named(item: Retention, config_dir: Path, env: Mapping[str, str]) -> Retention:
    """`item` with its folder after the harness's name in each line and its brief."""
    label = harness_table.display_name(item.harness, env)
    head, named = f"{label}: ", f"{label} ({config_dir}): "

    def put(text: str) -> str:
        return named + text.removeprefix(head) if text.startswith(head) else text

    return replace(item, lines=tuple(put(line) for line in item.lines),
                   brief=put(item.brief))


def _gone(config_dir: Path, problem: str, read: Retention, env: Mapping[str, str], *,
          warn: bool) -> Retention:
    """The answer for an account folder that can't be read: `read`'s file, key and
    archive, and the folder's problem in place of its setting."""
    label = harness_table.display_name(read.harness, env)
    return replace(read, value=None, reason=f"{config_dir} {problem}", warn=warn,
                   lines=(f"{label} ({config_dir}): the account's folder {config_dir} "
                          f"{problem}, so its setting is not known.",),
                   brief=f"{label} ({config_dir}): folder {problem}")


def _accounts(harness: str, read, env: Mapping[str, str]) -> tuple[Retention, ...]:
    """`read`'s answer for each config folder of `harness` sessions reads, the
    environment's first and alone named by its harness when it is the only one, with the
    archive folders on the first answer. A configured account's folder that can't be
    read warns; the environment's own, which may simply be unused, says so and doesn't."""
    found = account_envs(harness, env)
    if len(found) == 1:
        return (_with_archives(read(found[0][1]), env),)
    out = []
    for number, (config_dir, account_env) in enumerate(found):
        item = read(account_env)
        problem = _dir_problem(config_dir)
        out.append(_gone(config_dir, problem, item, env, warn=number > 0)
                   if problem is not None else _named(item, config_dir, env))
    out[0] = _with_archives(out[0], env)
    return tuple(out)


def retention(env: Mapping[str, str] | None = None) -> tuple[Retention, ...]:
    """Each harness's retention as set, over `env` (this process's when None): Claude
    Code's and then Codex's for each config folder sessions reads (`account_envs`), the
    environment's first, then OpenCode, Muse Code, Grok Build, Antigravity and Pi, with
    the archive folders sessions' config names. Reads a few small files per folder and
    lists each Codex archive folder; opens no archive folder sessions' config names and
    writes nothing."""
    env = os.environ if env is None else env
    return (*_accounts(CLAUDE, _claude, env), *_accounts(CODEX, _codex, env),
            _opencode(), _muse(env), _grok(env), _no_setting(ANTIGRAVITY), _pi())


def lines(env: Mapping[str, str] | None = None) -> list[str]:
    """`HEAD`, then every harness's lines: what a setup prints."""
    out = [HEAD]
    for item in retention(env):
        out.extend(item.lines)
    return out


__all__ = ["CLAUDE_DEFAULT_DAYS", "CLAUDE_KEY", "CODEX_ARCHIVE", "CODEX_KEY", "GROK_KEY",
           "HEAD", "MUSE_KEY", "Retention", "account_envs", "claude_settings", "codex_home",
           "lines", "muse_settings", "retention"]
