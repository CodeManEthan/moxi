"""turns' guards in a Claude Code cloud session: what the plain check
(`moxi-turns-ping --guards-only --harness claude`) needs beside the guards themselves.

**The environment.** The check starts with an environment of its own: `HOME`, `PATH` and
the variables that say where Moxi's and Claude's folders are, as they were when the hook
was placed (`FOLDER_ENV`). It reads turns' config by that. Its guards see the session's
environment (`judge_env`), with only the folders kept as placed, so a guard sees what it
sees at home, and no variable of the session points the check at another config.

**What travels.** `cloud_guards` reads, on the user's machine, the guards that are on for
Claude Code, and gives the cloud setup script what each needs in the session: the modules,
the settings the guards name (`guards.SETTING_KEYS`), the user's own guard files, and the
*expectations*, one JSON text that says what must be there:

    {"format": 1, "made": <UTC time>, "max_wait_ms": <digest>,
     "guards": [{"id": <guard id>, "settings": {<setting>: <digest>}}],
     "files": [{"path": <under turns' config folder>, "sha256": <digest>,
                "guards": [<guard id>]}]}

A setting's digest is the SHA-256 of its effective value, the default included, as JSON
with sorted keys; a path under the home folder is written `~/...` with forward slashes. A
file's digest is of its text with every line end read as a newline. So both are equal on
the user's machine and in the session.

**The seal.** The expectations, kept in turns' state folder (`seal_path`) once the guards
loaded there matched them. `sealed` compares them again at each call, and the check allows
a call only while everything matches. What can't be read, or could be changed by a
variable of the session, doesn't match. A guard that is on beyond the expected ones can
only refuse more, so it doesn't matter."""

from __future__ import annotations

import hashlib
import json
import os
import re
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
FOLDER_ENV = ("CLAUDE_CONFIG_DIR", "HOME", "MOXI_HOME", "XDG_CACHE_HOME",
              "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_STATE_HOME")


def is_remote(env: Mapping[str, str]) -> bool:
    """Whether `env` is a Claude Code cloud session's."""
    return env.get(REMOTE_ENV) == "true"


def names_folder(name: str) -> bool:
    """Whether the variable `name` moves a folder the check reads: one of `FOLDER_ENV`,
    or one module's own (`MOXI_<MODULE>_CONFIG_HOME` and its like)."""
    from moxi.paths import LOCATORS

    return name in FOLDER_ENV or (name.startswith("MOXI_")
                                  and name.endswith(tuple(f"_{s}" for s in LOCATORS)))


def judge_env(session: Mapping[str, str], placed: Mapping[str, str]) -> dict[str, str]:
    """The environment the guards see: the session's, its folders as `placed` has them."""
    return {**{k: v for k, v in session.items() if not names_folder(k)},
            **{k: v for k, v in placed.items() if k in FOLDER_ENV}}


# -- reading a setting and a file --------------------------------------------------------

class CannotCarry(ValueError):
    """Why a guard's setting or file can't be the same in a cloud session, or be read."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_text(path: Path) -> str:
    """A guard file's text with every line end as a newline. Raises `CannotCarry`."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise CannotCarry("the file isn't UTF-8 text") from None
    except OSError as exc:
        raise CannotCarry(f"the file can't be read ({exc.strerror or exc})") from None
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
    placed = {k: v for k, v in given.items() if k in _PLACE_ENV or names_folder(k)}
    runner = GuardRunner("claude", env=placed, watched=False, in_endpoint=False)
    try:
        runner.reload()
        return _carried(runner, placed, made)
    finally:
        runner.close()


def _carried(runner: GuardRunner, env: Mapping[str, str], made: str | None) -> CloudGuards:
    from .config import MODULE
    from .guards import MAX_WAIT_KEY, setting_keys

    why = table_problems(runner)
    if why:
        raise CloudGuardsError(why)
    if not any(e.step == "call" for e in runner.entries):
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

    entries = sorted((*runner.entries, *runner.left_out), key=lambda e: e.id)
    sources: list[str] = []
    for e in entries:
        found = e.found
        if found.path is not None:
            if found.path not in sources:
                sources.append(found.path)
            continue
        names = setting_keys(found)
        if names is None:
            reasons.append(f"{e.id} hasn't said which settings it depends on, so it can't "
                           f"be checked in a cloud session (a newer {found.module} may)")
            continue
        guards[e.id] = {n: carry(found.module, n, e.id) for n in sorted(names)}
    max_wait = carry(MODULE, MAX_WAIT_KEY, MODULE)
    files, expected = [], []
    for n, source in enumerate(sources, 1):
        try:
            text = file_text(Path(source).expanduser())
        except CannotCarry as exc:
            reasons.append(f"{source}: {exc}")
            continue
        path = f"guards/{n}/{Path(source).name}"
        files.append(CarriedFile(source, path, text))
        expected.append(ExpectedFile(path, _sha(text), tuple(sorted(
            o.id for o in runner.loaded.on if o.found.path == source))))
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
    for guard_id, digests in expected.guards.items():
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
        ids = {o.id for o in runner.loaded.on
               if o.found.path is not None and _same(Path(o.found.path).expanduser(), path)}
        if not ids:
            out.append(f"{file.path}: it isn't on guards.run")
            continue
        try:
            if _sha(file_text(path)) != file.sha256:
                out.append(f"{file.path}: its text isn't what the script wrote")
        except CannotCarry as exc:
            out.append(f"{file.path}: {exc}")
        if ids != set(file.guards):
            out.append(f"{file.path}: it holds other guards than when the script was made")
    if not any(e.step == "call" and e.id in expected.ids for e in runner.entries):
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


__all__ = [
    "CannotCarry",
    "CarriedFile",
    "CarriedSetting",
    "CloudGuards",
    "CloudGuardsError",
    "ExpectedFile",
    "Expectations",
    "FOLDER_ENV",
    "REMOTE_ENV",
    "Sealed",
    "cloud_guards",
    "differences",
    "file_text",
    "is_remote",
    "judge_env",
    "names_folder",
    "seal_path",
    "sealed",
    "table_problems",
]
