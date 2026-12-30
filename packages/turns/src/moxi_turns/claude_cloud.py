"""turns' guards in a Claude Code cloud session: what the plain check
(`moxi-turns-ping --guards-only --harness claude`) needs beside the guards themselves.

**The environment.** The check starts with an environment of its own: `HOME`, `PATH` and
the variables that say where Moxi's and Claude's folders are, as they were when the hook
was placed (`LOCATION_ENV`). It reads turns' config by that. Its guards see the session's
environment (`judge_env`), with only the folders kept as placed, so a guard sees what it
sees at home, and no variable of the session points the check at another config.

**What travels.** `cloud_guards` reads, on the user's machine, the guards that are on for
Claude Code, and gives the cloud setup script what each needs in the session: the modules,
the settings the guards name (`guards.SETTING_KEYS`), the user's own guard files, and the
*expectations*, one JSON text that says what must be there. A guard with
`cloud_carried = False` travels nowhere: it is in none of those, its module is installed
for it alone no longer, and inside the session it does not run and is not counted against
the expectations, whether or not its module is installed there.

    {"format": 1, "made": <UTC time>, "max_wait_ms": <digest>,
     "guards": [{"id": <guard id>, "settings": {<setting>: <digest>}}],
     "files": [{"path": <under turns' config folder>, "sha256": <digest>,
                "guards": [<guard id>]}]}

A module's guard is compared by its id and its settings, not by its code, which is
whatever version of the module is installed. A setting's digest is the SHA-256 of its effective value, the default included, as JSON
with sorted keys; a path under the home folder is written `~/...` with forward slashes. A
file's digest is of its text with every line end read as a newline. So both are equal on
the user's machine and in the session. The text is of the bytes the file's guards were made
from (`guards.Found.raw`), read once, so the code that judges is the code compared; what
the file imports is not.

**The seal.** The expectations, kept in turns' state folder (`seal_path`) once the guards
loaded there matched them. `sealed` compares them again at each call, and the check allows
a call only while everything matches. What can't be read, or could be changed by a
variable of the session, doesn't match. A guard that is on beyond the expected ones can
only refuse more, so it doesn't matter.

**The hook.** `enable` writes two groups into Claude Code's user `settings.json`, one for
each point the check is asked at, and then the seal, only where everything matches. The
command names Python and the check by absolute path, runs Python with `-I`, and carries
the environment above as `--env` words, so nothing of the session changes what it reads.
A hook with no seal can only refuse. `disable` takes both out. The hook's `timeout`
(`HOOK_TIMEOUT_S`) leaves the check's wall room for Python to start and for its record:
Claude Code throws away what a hook that ran past its timeout printed, a refusal
included."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .guards.run import GuardRunner

#: Set to `true` by Claude Code in a cloud session.
REMOTE_ENV = "CLAUDE_CODE_REMOTE"
#: The variables that say where the home, Moxi's and Claude's folders are.
LOCATION_ENV = ("CLAUDE_CONFIG_DIR", "HOME", "MOXI_HOME", "XDG_CACHE_HOME",
                "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_STATE_HOME")


def is_remote(env: Mapping[str, str]) -> bool:
    """Whether `env` is a Claude Code cloud session's."""
    return env.get(REMOTE_ENV) == "true"


def names_location(name: str) -> bool:
    """Whether the variable `name` moves a folder the check reads: one of `LOCATION_ENV`,
    or one module's own (`MOXI_<MODULE>_CONFIG_HOME` and its like)."""
    from moxi.paths import LOCATORS

    return name in LOCATION_ENV or (name.startswith("MOXI_")
                                    and name.endswith(tuple(f"_{s}" for s in LOCATORS)))


def judge_env(session: Mapping[str, str], placed: Mapping[str, str]) -> dict[str, str]:
    """The environment the guards see: the session's, its folders as `placed` has them."""
    return {**{k: v for k, v in session.items() if not names_location(k)},
            **{k: v for k, v in placed.items() if k in LOCATION_ENV}}


# -- reading a setting and a file --------------------------------------------------------

class CannotCarry(ValueError):
    """Why a guard's setting or file can't be the same in a cloud session, or be read."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_text(raw: bytes | None) -> str:
    """A guard file's text with every line end as a newline, from the bytes its guards were
    made from. Raises `CannotCarry`."""
    if raw is None:
        raise CannotCarry("the text its guards were made from wasn't kept")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CannotCarry("the file isn't UTF-8 text") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


class _Settings:
    """The modules' settings as `env` places their config files, each read once."""

    def __init__(self, env: Mapping[str, str]):
        self.env = env
        self._read: dict[str, Any] = {}

    def value(self, module: str, name: str, *, under_home: bool = False) -> Any:
        """Setting `name`'s effective value, a path under the home folder as `~/...`.
        Raises `CannotCarry`, with `under_home` for a path anywhere else too."""
        from moxi import config as moxi_config

        from .guards import _schema_of

        settings = self._read.get(module)
        if settings is None:
            try:
                settings = moxi_config.load(module, _schema_of(module), env=self.env)
            except Exception as exc:  # noqa: BLE001 - whatever fails, the value is unknown
                raise CannotCarry(f"module {module}'s settings don't read ({exc})") from exc
            self._read[module] = settings
        if name not in settings:
            raise CannotCarry(f"module {module} has no setting {name}")
        hit = settings.schema.entry(name)
        if settings.schema.keys[hit[0] if hit is not None else name].env:
            raise CannotCarry(f"the environment can override {name}")
        value = settings[name]
        if not isinstance(value, Path):
            return value
        text = self._portable(value)
        if under_home and not text.startswith("~/"):
            raise CannotCarry(f"its setting {name} is {text}, which isn't under your home "
                              "folder, so a cloud session can't have it")
        return text

    def _portable(self, path: Path) -> str:
        from moxi import paths

        plain = Path(os.path.normpath(path))
        try:
            under = plain.relative_to(os.path.normpath(paths.home(self.env)))
        except (LookupError, ValueError):
            return plain.as_posix()
        return "~/" + ("" if under == Path() else under.as_posix())

    def digest(self, module: str, name: str) -> str:
        """The digest of setting `name`. Raises `CannotCarry`."""
        value = self.value(module, name)
        try:
            return _sha(json.dumps(value, sort_keys=True, separators=(",", ":")))
        except (TypeError, ValueError):
            raise CannotCarry(f"{name} holds a value that has no digest") from None


# -- the expectations --------------------------------------------------------------------

#: The expectations' format number.
FORMAT = 1
_DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ExpectedFile:
    """One guard file that must be there: its `path` under turns' config folder with
    forward slashes, its text's digest, and the ids of the guards it holds."""

    path: str
    sha256: str
    guards: tuple[str, ...]


@dataclass(frozen=True)
class Expectations:
    """What the cloud setup script wrote down (the module's docstring has the form).
    `guards` holds, by a module guard's id, the digest of each setting it names."""

    made: str
    max_wait_ms: str  # noqa: MX1 -- the digest of the setting of that name
    guards: Mapping[str, Mapping[str, str]]
    files: tuple[ExpectedFile, ...] = ()

    @property
    def ids(self) -> tuple[str, ...]:
        """Every expected guard's id."""
        return (*self.guards, *(i for f in self.files for i in f.guards))

    def to_text(self) -> str:
        """The JSON text, on one line."""
        return json.dumps({
            "format": FORMAT, "made": self.made, "max_wait_ms": self.max_wait_ms,
            "guards": [{"id": i, "settings": dict(s)} for i, s in self.guards.items()],
            "files": [{"path": f.path, "sha256": f.sha256, "guards": list(f.guards)}
                      for f in self.files]}, separators=(",", ":"))

    @classmethod
    def parse(cls, text: str) -> Expectations:
        """The expectations `text` holds. Raises `ValueError` for anything but the whole
        form, and when they name no guard."""
        data = json.loads(text)
        _fields(data, "format", "made", "max_wait_ms", "guards", "files")
        if type(data["format"]) is not int or data["format"] != FORMAT:
            raise ValueError(f"their format is {data['format']!r}, not {FORMAT}")
        guards: dict[str, dict[str, str]] = {}
        for row in _rows(data["guards"]):
            _fields(row, "id", "settings")
            settings = row["settings"]
            if not isinstance(settings, dict) or not all(settings):
                raise ValueError("a guard's settings are not a table")
            guards[_text(row["id"])] = {k: _digest(v) for k, v in settings.items()}
        files = []
        for row in _rows(data["files"]):
            _fields(row, "path", "sha256", "guards")
            if not isinstance(row["guards"], list):
                raise ValueError("a file's guards are not a list")
            path = PurePosixPath(_text(row["path"]))
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise ValueError(f"{path} is not a path under turns' config folder")
            files.append(ExpectedFile(str(path), _digest(row["sha256"]),
                                      tuple(_text(i) for i in row["guards"])))
        found = cls(_text(data["made"]), _digest(data["max_wait_ms"]), guards, tuple(files))
        if not found.ids:
            raise ValueError("they name no guard")
        if len(set(found.ids)) != len(found.ids) or len(guards) != len(data["guards"]):
            raise ValueError("they name a guard twice")
        return found


def _fields(row: object, *names: str) -> None:
    if not isinstance(row, dict) or set(row) != set(names):
        raise ValueError(f"a table holds other fields than {', '.join(names)}")


def _rows(value: object) -> list:
    if not isinstance(value, list):
        raise ValueError("guards and files must be lists")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{value!r} is not a name")
    return value


def _digest(value: object) -> str:
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise ValueError(f"{value!r} is not a SHA-256 digest")
    return value


# -- on the user's machine ---------------------------------------------------------------

class CloudGuardsError(ValueError):
    """The guards that are on can't decide in a cloud session: `reasons`, one line each."""

    def __init__(self, reasons):
        self.reasons = tuple(reasons)
        super().__init__("; ".join(self.reasons))


@dataclass(frozen=True)
class CarriedSetting:
    """One setting to set in the session: `text` is `moxi config set`'s VALUE."""

    module: str
    key: str
    text: str


@dataclass(frozen=True)
class CarriedFile:
    """One guard file of the user's: `source` as `guards.run` names it, `path` where it
    goes under turns' config folder in the session, with forward slashes, and its text."""

    source: str
    path: str
    text: str


@dataclass(frozen=True)
class CloudGuards:
    """What the guards that are on need in a cloud session. The session's `guards.run`
    holds `guards`, the module guards' ids, and the `files` by the path each has there."""

    guards: tuple[str, ...]
    modules: tuple[str, ...]
    settings: tuple[CarriedSetting, ...]
    files: tuple[CarriedFile, ...]
    #: The expectations' text, which `moxi turns cloud-hook enable --expect -` reads.
    expectations: str


#: The variables that place the home folder on Windows, and the search path.
_PLACE_ENV = ("HOMEDRIVE", "HOMEPATH", "PATH", "USERPROFILE", "WIN_PD_OVERRIDE_APPDATA",
              "WIN_PD_OVERRIDE_LOCAL_APPDATA")
#: Why the script is refused when nothing would judge a call.
NO_GUARD = ("no guard that judges Claude Code's calls before they run is on: with no guard, "
            "everything would run without asking you")


def _value_text(value: Any) -> str:
    """`value` as `moxi config set` takes it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        from moxi.files import toml_item

        return toml_item(value, inline=True).as_string()
    return value if isinstance(value, str) else repr(value)


def cloud_guards(*, env: Mapping[str, str] | None = None,
                 made: str | None = None) -> CloudGuards:
    """The guards that are on for Claude Code on this machine, and what they need in a
    cloud session. `made` is the time the expectations carry, by default now.

    Which guards are on is asked with only the variables of `env` (`os.environ` without
    one) that place folders, and `PATH`, so nothing a launch stamped plays a part. Raises
    `CloudGuardsError` when the guards can't be carried whole, or none judges a call
    before it runs."""
    from .guards.run import GuardRunner

    given = os.environ if env is None else env
    placed = {k: v for k, v in given.items() if k in _PLACE_ENV or names_location(k)}
    runner = GuardRunner("claude", env=placed, watched=False, in_endpoint=False)
    try:
        runner.reload()
        return _carried(runner, placed, made)
    finally:
        runner.close()


def _not_carried(found) -> bool:
    """Whether guard `found` says it is not carried into a cloud session."""
    return found is not None and getattr(found.guard, "cloud_carried", True) is False


def _carried(runner: GuardRunner, env: Mapping[str, str], made: str | None) -> CloudGuards:
    from .config import MODULE
    from .guards import MAX_WAIT_KEY, setting_keys

    why = table_problems(runner)
    if why:
        raise CloudGuardsError(why)
    entries = sorted((e for e in (*runner.entries, *runner.left_out)
                      if not _not_carried(e.found)), key=lambda e: e.id)
    if not any(e.step == "call" and not _not_carried(e.found) for e in runner.entries):
        raise CloudGuardsError([NO_GUARD])
    read = _Settings(env)
    reasons: list[str] = []
    guards: dict[str, dict[str, str]] = {}
    values: dict[tuple[str, str], Any] = {}

    def carry(module: str, name: str, where: str) -> str:
        try:
            values[module, name] = read.value(module, name, under_home=True)
            return read.digest(module, name)
        except CannotCarry as exc:
            reasons.append(f"{where}: {exc}")
            return ""

    sources: dict[str, bytes | None] = {}
    for e in entries:
        found = e.found
        if found.path is not None:
            sources[found.path] = found.raw
            continue
        names = setting_keys(found)
        if names is None:
            reasons.append(f"{e.id} hasn't said which settings it depends on, so it can't "
                           f"be checked in a cloud session (a newer {found.module} may)")
            continue
        guards[e.id] = {n: carry(found.module, n, e.id) for n in sorted(names)}
    max_wait = carry(MODULE, MAX_WAIT_KEY, MODULE)
    files, expected = [], []
    for source, raw in sources.items():
        ids = tuple(sorted(o.id for o in runner.loaded.on
                           if o.found.path == source and not _not_carried(o.found)))
        if not ids:
            continue
        try:
            text = file_text(raw)
        except CannotCarry as exc:
            reasons.append(f"{source}: {exc}")
            continue
        path = f"guards/{len(files) + 1}/{Path(source).name}"
        files.append(CarriedFile(source, path, text))
        expected.append(ExpectedFile(path, _sha(text), ids))
    if reasons:
        raise CloudGuardsError(reasons)
    if made is None:
        made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored machine stamp
    return CloudGuards(
        tuple(guards),
        tuple(sorted({MODULE, *(e.found.module for e in entries if e.found.module)})),
        # A value of none has no text to set; its digest stands for it.
        tuple(CarriedSetting(m, k, _value_text(v)) for (m, k), v in sorted(
            values.items(), key=lambda item: item[0]) if v is not None),
        tuple(files), Expectations(made, max_wait, guards, tuple(expected)).to_text())


# -- the seal ----------------------------------------------------------------------------

#: The seal's store in `STORES`, and its file under turns' state folder.
STORE = "cloud-seal"
FILE = "cloud-seal.json"


def seal_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/turns/cloud-seal.json`, in `env`'s folders."""
    from moxi.paths import Layout

    from .config import MODULE

    return Layout(MODULE).state_dir(env) / FILE


@dataclass(frozen=True)
class Sealed:
    """Whether the guards that are loaded are the ones written down, and why not."""

    ok: bool
    why: str = ""


def table_problems(runner: GuardRunner) -> list[str]:
    """Why the table `runner` loaded isn't whole, one line each; empty when it is."""
    if not runner.config_ok:
        return ["turns' config doesn't read"]
    loaded = runner.loaded
    if not runner.load_ok or loaded is None:
        return ["the guards don't load"]
    out = [p.reason if p.id in p.reason else f"{p.id}: {p.reason}" for p in loaded.problems]
    out += [f"{i}: its match does not compile" for i in runner.unloaded]
    if runner.stand_in and not out:
        out.append(f"a guard didn't load ({', '.join(runner.stand_in)})")
    return out


def differences(runner: GuardRunner, expected: Expectations, *,
                env: Mapping[str, str]) -> list[str]:
    """What differs between the guards `runner` loaded, with their settings and files in
    `env`'s folders, and `expected`; empty when everything matches."""
    from moxi.paths import Layout

    from .config import MODULE
    from .guards import MAX_WAIT_KEY, setting_keys

    out = table_problems(runner)
    if out:
        return out
    read = _Settings(env)

    def compare(module: str, name: str, digest: str, where: str) -> None:
        try:
            if read.digest(module, name) != digest:
                out.append(f"{where}: {name} isn't what the script set")
        except CannotCarry as exc:
            out.append(f"{where}: {exc}")

    compare(MODULE, MAX_WAIT_KEY, expected.max_wait_ms, MODULE)
    here = {e.id: e.found for e in (*runner.entries, *runner.left_out)}
    known = {o.id: o.found for o in runner.loaded.on} if runner.loaded else {}
    for guard_id, digests in expected.guards.items():
        if _not_carried(known.get(guard_id)):
            continue
        found = here.get(guard_id)
        if found is None or found.source != "module":
            out.append(f"{guard_id}: it isn't on")
            continue
        if set(setting_keys(found) or ()) != set(digests) or setting_keys(found) is None:
            out.append(f"{guard_id}: it names other settings than when the script was made")
            continue
        for name, digest in digests.items():
            compare(found.module, name, digest, guard_id)
    config_dir = Layout(MODULE).config_dir(env)
    for file in expected.files:
        path = config_dir / file.path
        here_from = [o.found for o in runner.loaded.on
                     if o.found.path is not None
                     and _same(Path(o.found.path).expanduser(), path)]
        if not here_from:
            out.append(f"{file.path}: it isn't on guards.run")
            continue
        try:
            if any(_sha(file_text(raw)) != file.sha256
                   for raw in {found.raw for found in here_from}):
                out.append(f"{file.path}: its text isn't what the script wrote")
        except CannotCarry as exc:
            out.append(f"{file.path}: {exc}")
        held = {found.id for found in here_from if not _not_carried(found)}
        named = set(file.guards) - {found.id for found in here_from
                                    if _not_carried(found)}
        if held != named:
            out.append(f"{file.path}: it holds other guards than when the script was made")
    counted = [i for i in expected.ids if not _not_carried(known.get(i))]
    if not any(e.step == "call" and e.id in counted for e in runner.entries):
        out.append("no guard the script names judges a call before it runs here")
    return out


def _same(a: Path, b: Path) -> bool:
    if os.path.normpath(a) == os.path.normpath(b):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def sealed(runner: GuardRunner, *, env: Mapping[str, str]) -> Sealed:
    """Whether the guards `runner` loaded match the seal in `env`'s folders."""
    try:
        expected = Expectations.parse(seal_path(env).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Sealed(ok=False, why="there is no seal")
    except (OSError, ValueError, RecursionError) as exc:
        return Sealed(ok=False, why=f"the seal doesn't read ({exc})")
    out = differences(runner, expected, env=env)
    return Sealed(ok=not out, why="; ".join(out))


# -- the hook ----------------------------------------------------------------------------

#: Seconds Claude Code gives the hook: the check's wall (8), its record and its close (1
#: each), and 5 for Python to start.
HOOK_TIMEOUT_S = 15
#: The hook event of Claude Code's settings at each point the check is asked at.
HOOK_POINTS = {"PreToolUse": "pre", "PermissionRequest": "ask"}
#: The key of Claude Code's settings that switches every hook off.
HOOKS_OFF_KEY = "disableAllHooks"
#: The store in `STORES` that keeps Claude Code's settings file from before each write, and
#: how many copies of it.
BACKUPS_STORE = "claude-settings"
BACKUPS_KEPT = 5
#: Whether this system's hooks can run the command, which is a POSIX one.
_WINDOWS = sys.platform == "win32"


class CloudHookError(Exception):
    """Why the hook or the seal couldn't be placed or taken out: one line."""


@dataclass(frozen=True)
class CloudHook:
    """Whether the guards decide in this session. `is_placed`: the hook is in Claude Code's
    user settings. `is_deciding`: the check allows what every guard lets through. `guards`:
    how many guards the check loads. `why`: why it doesn't decide, empty when it does."""

    is_placed: bool
    is_deciding: bool
    guards: int = 0
    why: str = ""


def placed_env(env: Mapping[str, str]) -> dict[str, str]:
    """The variables of `env` the hook's command carries: the home folder, the search path
    and those of `LOCATION_ENV` that are set."""
    from moxi import paths

    out = {k: env[k] for k in (*LOCATION_ENV, "PATH") if env.get(k)}
    out.setdefault("HOME", str(paths.home(env)))
    return out


def hook_command(point: str, placed: Mapping[str, str]) -> str:
    """The hook's command line at `point`. Raises `FileNotFoundError` when this
    environment holds no check."""
    from moxi import paths

    from .codex_hooks import PING_SCRIPT

    argv = [str(paths.python()), "-I", str(paths.script(PING_SCRIPT)), "--guards-only",
            "--harness", "claude", "--point", point]
    for name in sorted(placed):
        argv += ["--env", f"{name}={placed[name]}"]
    return shlex.join(argv)


def settings_file(env: Mapping[str, str] | None = None) -> Path:
    """Claude Code's user `settings.json`, as `env` places it."""
    from moxi import paths

    return paths.claude_home(env) / "settings.json"


def _words(hook: object) -> list[str] | None:
    """The words of a hook entry's command when it is this module's, else None."""
    command = hook.get("command") if isinstance(hook, dict) else None
    if not isinstance(command, str):
        return None
    from .codex_hooks import PING_SCRIPT

    try:
        words = shlex.split(command)
    except ValueError:
        return None
    ours = (len(words) > 5 and words[1] == "-I" and Path(words[2]).name == PING_SCRIPT
            and words[3:6] == ["--guards-only", "--harness", "claude"])
    return words if ours else None


def _env_of(words: list[str]) -> dict[str, str]:
    return dict(value.partition("=")[::2] for word, value in zip(words, words[1:])
                if word == "--env")


def _hooks_in(data: Mapping[str, Any], event: str) -> list[list[str]]:
    """The words of each of this module's hooks at `event` in Claude's settings."""
    hooks = data.get("hooks")
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    found = []
    for group in groups if isinstance(groups, list) else []:
        held = group.get("hooks") if isinstance(group, dict) else None
        found += [w for w in map(_words, held if isinstance(held, list) else []) if w]
    return found


def _take_out(data: dict) -> None:
    """Take this module's hooks out of Claude's settings, and what that leaves empty."""
    for event in HOOK_POINTS:
        if not _hooks_in(data, event):
            continue
        kept = []
        for group in data["hooks"][event]:
            held = group.get("hooks") if isinstance(group, dict) else None
            left = [h for h in held if _words(h) is None] if isinstance(held, list) else held
            if left == held:
                kept.append(group)
            elif left:
                kept.append({**group, "hooks": left})
        if kept:
            data["hooks"][event] = kept
        else:
            del data["hooks"][event]
        if not data["hooks"]:
            del data["hooks"]


def _put_in(data: dict, placed: Mapping[str, str], path: Path) -> None:
    """Add this module's group at each event of Claude's settings."""
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise CloudHookError(f"hooks in {path} is not a table")
    for event, point in HOOK_POINTS.items():
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            raise CloudHookError(f"hooks.{event} in {path} is not a list")
        groups.append({"matcher": "*", "hooks": [{
            "type": "command", "command": hook_command(point, placed),
            "timeout": HOOK_TIMEOUT_S}]})


def _write_settings(doc, placed: Mapping[str, str]) -> None:
    from moxi import harnessfile
    from moxi.paths import Layout

    from .config import MODULE

    if not doc.changed:
        return
    try:
        why = harnessfile.write(doc, Layout(MODULE).state_dir(placed) / BACKUPS_STORE,
                                BACKUPS_KEPT)
    except OSError as exc:
        why = f"{doc.path} can't be written ({exc.strerror or exc})"
    if why is not None:
        raise CloudHookError(why)


def _settings_doc(env: Mapping[str, str]):
    from moxi import harnessfile

    try:
        return harnessfile.Doc(settings_file(env), "json")
    except harnessfile.Refused as exc:
        raise CloudHookError(str(exc)) from None


def _hooks_off(data: Mapping) -> bool:
    """Whether Claude Code's settings `data` switch every hook off."""
    return data.get(HOOKS_OFF_KEY) not in (None, False)


def _hooks_off_words(path) -> str:
    return f"{path} sets {HOOKS_OFF_KEY}, so no hook runs"


def _remove_seal(env: Mapping[str, str]) -> bool:
    """Remove the seal in `env`'s folders; whether there was one."""
    path = seal_path(env)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise CloudHookError(f"the seal {path} can't be removed ({exc.strerror or exc})"
                             ) from None
    return True


def enable(expectations: str, *, env: Mapping[str, str] | None = None) -> list[str]:
    """Place the hook in the user settings of `env` (`os.environ` without one), and seal
    `expectations` when the guards, settings and files here match them. Returns what
    differs, one line each; then there is no seal, and the hook allows nothing. Raises
    `CloudHookError`, with no seal left, when the expectations don't read or name no guard
    that judges a call before it runs, or a file can't be written."""
    from moxi.files import atomic_write

    from .guards.run import GuardRunner

    if _WINDOWS:
        raise CloudHookError("the hook's command is a POSIX one, so it can't be placed on "
                             "Windows")
    placed = placed_env(os.environ if env is None else env)
    _remove_seal(placed)
    try:
        expected = Expectations.parse(expectations)
    except (ValueError, RecursionError) as exc:
        raise CloudHookError(f"the expectations don't read: {exc}") from None
    runner = GuardRunner("claude", env=placed, watched=False, in_endpoint=False)
    try:
        runner.reload()
        steps = {o.id: o.guard.step for o in runner.loaded.on} if runner.loaded else {}
        if all(steps.get(i) == "ask" for i in expected.ids):
            raise CloudHookError("the expectations name no guard that judges a call before "
                                 "it runs")
        doc = _settings_doc(placed)
        _take_out(doc.data)
        try:
            _put_in(doc.data, placed, doc.path)
        except FileNotFoundError as exc:
            raise CloudHookError(str(exc)) from None
        _write_settings(doc, placed)
        out = differences(runner, expected, env=placed)
        if _hooks_off(doc.data):
            out = [*out, _hooks_off_words(doc.path)]
        if out:
            return out
        path = seal_path(placed)
        try:
            atomic_write(path, expectations, mode=0o600)
        except OSError as exc:
            _remove_seal(placed)
            raise CloudHookError(f"the seal {path} can't be written ({exc.strerror or exc})"
                                 ) from None
        got = sealed(runner, env=placed)
        if not got.ok:
            _remove_seal(placed)
        return [] if got.ok else [got.why]
    finally:
        runner.close()


def disable(*, env: Mapping[str, str] | None = None) -> list[str]:
    """Take the seal and the hook out of `env`'s folders (`os.environ` without one).
    Returns one line for each thing taken out. A settings file that doesn't read as JSON
    and holds no word of the check's is left alone. Raises `CloudHookError`."""
    from .codex_hooks import PING_SCRIPT

    if _WINDOWS:
        return []          # `enable` places nothing there
    try:
        placed = placed_env(os.environ if env is None else env)
    except LookupError:
        return []          # no home folder, so nothing was placed in one
    out = ["removed the cloud seal"] if _remove_seal(placed) else []
    try:
        doc = _settings_doc(placed)
    except CloudHookError:
        path = settings_file(placed)
        try:
            raw = path.read_bytes()
        except OSError:
            raw = PING_SCRIPT.encode()
        if PING_SCRIPT.encode() not in raw:
            return out
        raise
    # A hook placed with other folders keeps its seal there.
    for words in (w for event in HOOK_POINTS for w in _hooks_in(doc.data, event)):
        if _remove_seal(_env_of(words)):
            out.append("removed the cloud seal")
    _take_out(doc.data)
    if doc.changed:
        _write_settings(doc, placed)
        out.append(f"removed the cloud hook from {doc.path}")
    return out


def cloud_hook(*, env: Mapping[str, str] | None = None) -> CloudHook:
    """Whether the hook is placed for the session whose environment is `env`
    (`os.environ` without one), and whether its guards decide there. Reads Claude Code's
    user settings alone: a repository's own settings, or an organization's, can switch
    hooks off too (`disableAllHooks`), and that can't be seen from here. Changes
    nothing."""
    from . import config as turns_config
    from .guards import MAX_WAIT_KEY, ON_KEY
    from .guards.run import GuardRunner

    given = os.environ if env is None else env
    try:
        data = _settings_doc(given).data
    except (CloudHookError, LookupError) as exc:
        return CloudHook(is_placed=False, is_deciding=False, why=str(exc))
    found = {event: _hooks_in(data, event) for event in HOOK_POINTS}
    if not all(found.values()):
        return CloudHook(is_placed=False, is_deciding=False, why="the hook isn't placed")
    words = found["PreToolUse"][0]
    placed = _env_of(words)

    def settings() -> tuple[list[str], int]:
        read = turns_config.load(placed)
        return list(read[ON_KEY]), int(read[MAX_WAIT_KEY])

    runner = GuardRunner("claude", env=judge_env(given, placed), settings=settings,
                         watched=False, in_endpoint=False)
    try:
        runner.reload()
        why = "; ".join(table_problems(runner))
        if not is_remote(given):
            why = "this isn't a Claude Code cloud session"
        elif _hooks_off(data):
            why = _hooks_off_words(settings_file(given))
        elif not all(os.path.isfile(w) for w in (words[0], words[2])):
            why = "the program the hook names is gone"
        elif not why:
            why = sealed(runner, env=placed).why
        return CloudHook(is_placed=True, is_deciding=not why, why=why,
                         guards=len(runner.entries) + len(runner.left_out))
    finally:
        runner.close()


__all__ = [
    "BACKUPS_STORE",
    "CannotCarry",
    "CarriedFile",
    "CarriedSetting",
    "CloudGuards",
    "CloudGuardsError",
    "CloudHook",
    "CloudHookError",
    "ExpectedFile",
    "Expectations",
    "HOOK_POINTS",
    "HOOK_TIMEOUT_S",
    "LOCATION_ENV",
    "REMOTE_ENV",
    "Sealed",
    "cloud_guards",
    "cloud_hook",
    "differences",
    "disable",
    "enable",
    "file_text",
    "hook_command",
    "is_remote",
    "judge_env",
    "names_location",
    "placed_env",
    "seal_path",
    "sealed",
    "settings_file",
    "table_problems",
]
