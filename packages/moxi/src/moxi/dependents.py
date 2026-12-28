"""Dependents: Python environments outside this install that hold Moxi packages and read
the same config files, as a project's own venv that uses Moxi as a library does.

    rows(env=None, *, runner=None, here=None)   the doctor's rows: one `dependent <name>`
                                                per registered environment, and one
                                                `dependents` row per row skipped
    roots(env=None)                             each registered environment's folder;
                                                never raises

The core's `dependents` setting (`moxi config moxi`) registers them, one row each:

    name  a lower-case word (letters, digits, `-`, `_`), unique among the rows
    env   the environment's folder: a string, `~` expanded, absolute once expanded
    sync  optional: the command that brings it level with this install; shown in the
          row's fix, never run

A row that isn't a table, has a bad or repeated name, a bad `env` or a `sync` that is not
a string is skipped with one `warn` row, and so is a row whose `env` is this install.

For each row, `rows` reads every `moxi` and `moxi-<m>` distribution in the environment's
site directories and compares it with the same distribution here (`importlib.metadata`):

- different versions differ;
- the same version, neither side editable: the two `RECORD` files' `(path, sha256)`
  pairs, leaving out `*.dist-info/`, `__pycache__/`, `.pyc` files and paths that start
  with `..` (scripts, whose first line names their own environment), so code that moved
  without a version bump reads as other code; a `RECORD` missing on either side compares
  the versions alone, and the row says so;
- the same version, editable on either side: an editable install's `RECORD` lists no
  code, so its code is the package folder its install points at (a `.pth` path, else the
  `direct_url.json` folder or its `src`), hashed file by file, and both sides are
  compared on the package's own paths. An editable copy whose folder can't be found is
  not taken as the same code;
- a distribution only the environment has is named, and changes the state only through
  its probe.

Only what doesn't match is probed: the core when its code differs, and each module
distribution there that declares a `moxi.modules` entry point and differs or isn't here.
A probe runs that environment's own reader in process,

    <python> -I -c "...main(['config', <m>, 'check'])" <m>

with stdin from the null device, this process's environment, `PROBE_TIMEOUT_S` each and
at most `PROBES_AT_ONCE` at a time. `moxi.cli.main` given `argv` records nothing, so the
probe writes nothing. Its exit says what that reader does with this install's config
file: 0 reads (a `warning: <path>` line leaves a key out), 1 with a `moxi: <path>` line
refuses, 2 doesn't load the module; anything else could not run.

A row is `fail` when a reader refused, `warn` when code differs, a key was left out, a
module doesn't load there or a probe could not run, else `ok`. The fix for these
problems gives the registered `sync` command or asks you to align the packages, then
asks you to restart what runs from the environment.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Mapping

from .doctor import Row

#: Seconds one probe gets.
PROBE_TIMEOUT_S = 10.0
#: How many probes run at once.
PROBES_AT_ONCE = 4
#: The most characters of a refusal a row's detail keeps.
REFUSAL_CHARS = 300
#: A row's name.
_ROW_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
#: The probe: that environment's `moxi config <m> check`, run in process.
PROBE_CODE = ("import sys; from moxi.cli import main; "
              "sys.exit(main(['config', sys.argv[1], 'check']))")


class Dependent:
    """One registered environment: its `name`, its `env` as written, its folder `root`
    (expanded and absolute) and its `sync` command, or None."""

    __slots__ = ("name", "env", "root", "sync")

    def __init__(self, name: str, env: str, root: str, sync: str | None = None):
        self.name = name
        self.env = env
        self.root = root
        self.sync = sync

    def fix(self) -> str:
        if self.sync:
            return f"{self.sync}, then restart what runs from it"
        return (f"Match the Moxi packages in the {self.name} environment to this "
                "installation, then restart what runs from that environment")


# -- the rows of the setting -------------------------------------------------------------------

def _settings(env: Mapping[str, str] | None):
    from . import config

    return config.load("moxi", config._core_schema(), env=env)


def parse(rows, env: Mapping[str, str] | None = None) -> tuple[list[Dependent], list[str]]:
    """The setting's valid rows, and one line per row skipped. `env` is the mapping a
    leading `~` is expanded from (`os.environ` without one)."""
    found, skipped = _parse(rows, env)
    return found, [detail for detail, _ in skipped]


def _parse(rows, env: Mapping[str, str] | None) -> tuple[list[Dependent], list[tuple[str, str]]]:
    """The valid registrations and each skipped row's detail and problem."""
    from . import paths, strays

    env = os.environ if env is None else env
    found: list[Dependent] = []
    skipped: list[tuple[str, str]] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, 1):
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(row, dict):
            fault = "it is not a table"
            problem = "A Python environment registration has the wrong format"
        elif name is None:
            fault = "its name is missing"
            problem = "A Python environment registration has no name"
        elif not isinstance(name, str) or not _ROW_NAME.fullmatch(name):
            fault = "its name is not a lower-case word (letters, digits, - and _)"
            problem = "A Python environment registration has an invalid name"
        elif name in seen:
            fault = f"its name {name} is an earlier row's"
            problem = f"More than one Python environment registration uses the name {name}"
        else:
            seen.add(name)
            given = row.get("env")
            sync = row.get("sync")
            root = (paths._expanduser(given, env) if isinstance(given, str) and given
                    else None)
            if given is None:
                fault = "its env is missing"
                problem = f"The {name} registration is missing its Python environment path"
            elif root is None:
                fault = "its env is not a folder's path"
                problem = f"The {name} registration has an invalid Python environment path"
            elif not os.path.isabs(root):
                fault = f"its env {given} is not an absolute folder"
                problem = f"The {name} registration needs an absolute path to its Python environment"
            elif sync is not None and not isinstance(sync, str):
                fault = "its sync is not a string"
                problem = f"The {name} registration has an invalid command to sync its Moxi packages"
            elif strays._same(root, sys.prefix):
                fault = f"its env {given} is this install"
                problem = f"The {name} registration points to this Moxi installation"
            else:
                found.append(Dependent(name, given, os.path.abspath(root), sync or None))
                continue
        label = f"dependents row {number}" + (f" ({name})" if isinstance(name, str)
                                              and name else "")
        skipped.append((f"{label} is skipped: {fault}", problem))
    return found, skipped


def roots(env: Mapping[str, str] | None = None) -> list[str]:
    """Each valid row's folder. A core config that can't be read gives none; never
    raises."""
    try:
        found, _ = parse(_settings(env)["dependents"], env)
    except Exception:  # noqa: BLE001 - the strays filter never fails because of this
        return []
    return [dep.root for dep in found]


# -- reading an environment's distributions --------------------------------------------------------

def python_of(root: str) -> str:
    """The interpreter of the environment at `root`."""
    if sys.platform == "win32":
        return os.path.join(root, "Scripts", "python.exe")
    return os.path.join(root, "bin", "python")


def _distributions(site_dirs: list[str]) -> dict[str, str]:
    """Each Moxi distribution in `site_dirs` by its distribution name (`moxi`,
    `moxi-<m>`): its dist-info folder. The first site directory holding one wins."""
    from . import names

    found: dict[str, str] = {}
    for site_dir in site_dirs:
        try:
            entries = sorted(os.listdir(site_dir))
        except OSError:
            continue
        for entry in entries:
            if not entry.lower().endswith(".dist-info"):
                continue
            dist = entry[: -len(".dist-info")].partition("-")[0].lower()
            if dist == names.HARNESS:
                name = dist
            elif dist.startswith("moxi_") and names.is_module_name(dist[len("moxi_"):]):
                name = f"moxi-{dist[len('moxi_'):]}"
            else:
                continue
            found.setdefault(name, os.path.join(site_dir, entry))
    return dict(sorted(found.items()))


def _here(distribution: str):
    """This environment's `distribution`, or None."""
    from importlib import metadata

    try:
        return metadata.distribution(distribution)
    except metadata.PackageNotFoundError:
        return None


def _package(distribution: str) -> str:
    return distribution.replace("-", "_")


def _short(distribution: str) -> str:
    """The name a row shows: `moxi` for the core, the module's name for a module."""
    return distribution.removeprefix("moxi-")


def _editable(dist) -> bool:
    import json

    try:
        data = json.loads(dist.read_text("direct_url.json") or "null")
    except ValueError:
        return False
    info = data.get("dir_info") if isinstance(data, dict) else None
    return isinstance(info, dict) and info.get("editable") is True


def _record_pairs(dist) -> set[tuple[str, str]] | None:
    """The `(path, hash)` pairs of `dist`'s `RECORD`, the compared ones only (module
    doc); None without a `RECORD`."""
    import csv

    text = dist.read_text("RECORD")
    if text is None:
        return None
    pairs = set()
    for fields in csv.reader(text.splitlines()):
        if not fields or not fields[0]:
            continue
        path = fields[0].replace("\\", "/")
        if _left_out(path):
            continue
        pairs.add((path, fields[1] if len(fields) > 1 else ""))
    return pairs


def _left_out(path: str) -> bool:
    parts = path.split("/")
    return (path.startswith("..") or path.startswith("/") or path.endswith(".pyc")
            or "__pycache__" in parts or any(p.endswith(".dist-info") for p in parts))


def _source_dir(dist, package: str) -> str | None:
    """The package folder an editable `dist` points at, or None."""
    import json
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    bases: list[str] = []
    for file in dist.files or ():
        if not str(file).endswith(".pth"):
            continue
        try:
            text = dist.locate_file(file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        bases += [line.strip() for line in text.splitlines()
                  if line.strip() and not line.startswith(("#", "import ", "import\t"))]
    try:
        url = json.loads(dist.read_text("direct_url.json") or "{}").get("url", "")
    except (ValueError, AttributeError):
        url = ""
    if isinstance(url, str) and url.startswith("file:"):
        project_dir = url2pathname(urlparse(url).path)
        bases += [os.path.join(project_dir, "src"), project_dir]
    for base in bases:
        candidate = os.path.join(base, package)
        if os.path.isdir(candidate):
            return candidate
    return None


def _source_pairs(source_dir: str, package: str) -> set[tuple[str, str]]:
    """The `(path, hash)` pairs of every file under `source_dir`, as a `RECORD` names
    them."""
    import base64
    import hashlib

    pairs = set()
    for walk_dir, dirs, files in os.walk(source_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for file in files:
            full = os.path.join(walk_dir, file)
            rel = os.path.relpath(full, source_dir).replace(os.sep, "/")
            path = f"{package}/{rel}"
            if _left_out(path):
                continue
            try:
                with open(full, "rb") as fh:
                    digest = hashlib.sha256(fh.read()).digest()
            except OSError:
                continue
            pairs.add((path, "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=")
                       .decode("ascii")))
    return pairs


def _code_pairs(dist, package: str) -> set[tuple[str, str]] | None:
    """An editable `dist`'s code as `(path, hash)` pairs under `package/`, or None when
    its folder can't be found."""
    source_dir = _source_dir(dist, package)
    return None if source_dir is None else _source_pairs(source_dir, package)


def _within(pairs: set[tuple[str, str]], package: str) -> set[tuple[str, str]]:
    return {pair for pair in pairs if pair[0].startswith(f"{package}/")}


class Compared:
    """One distribution of a dependent against this install's: `kind` is `same`,
    `same-version` (a `RECORD` missing, versions alone compared), `version`, `code`,
    `unread` (an editable copy whose code can't be found) or `not-here`."""

    __slots__ = ("distribution", "there", "here", "kind", "editable", "dist_info")

    def __init__(self, distribution: str, there: str, here: str | None, kind: str,
                 editable: str, dist_info: str):
        self.distribution = distribution
        self.there = there
        self.here = here
        self.kind = kind
        #: "", "there", "here" or "on both sides".
        self.editable = editable
        self.dist_info = dist_info

    @property
    def matches(self) -> bool:
        return self.kind in ("same", "same-version")

    def words(self) -> str:
        name = _short(self.distribution)
        editable = f", editable {self.editable}" if self.editable else ""
        if self.kind == "not-here":
            return f"{name} {self.there}: not installed here"
        if self.kind == "version":
            return f"{name} {self.there} (here {self.here}){editable}"
        if self.kind == "code":
            return f"{name} {self.there}, other code than here{editable}"
        if self.kind == "unread":
            return f"{name} {self.there}, editable {self.editable}, its code not found"
        if self.kind == "same-version":
            return f"{name} {self.there} (no RECORD, versions compared)"
        return f"{name} {self.there}{editable}"


def compare(distribution: str, dist_info: str, here=None) -> Compared:
    """`distribution` at `dist_info` (another environment's) against this one's.
    `here(distribution)` gives this environment's distribution or None
    (`importlib.metadata` without one)."""
    from importlib import metadata
    from pathlib import Path

    there_dist = metadata.PathDistribution(Path(dist_info))
    there_version = (there_dist.version
                     or os.path.basename(dist_info)[: -len(".dist-info")].partition("-")[2])
    here_dist = (here or _here)(distribution)
    if here_dist is None:
        return Compared(distribution, there_version, None, "not-here", "", dist_info)
    sides = [side for side, dist in (("there", there_dist), ("here", here_dist))
             if _editable(dist)]
    editable = "on both sides" if len(sides) == 2 else (sides[0] if sides else "")

    def made(kind: str) -> Compared:
        return Compared(distribution, there_version, here_dist.version, kind, editable,
                        dist_info)

    if there_version != here_dist.version:
        return made("version")
    package = _package(distribution)
    if editable:
        both = [(_code_pairs(dist, package) if _editable(dist)
                 else _within(_record_pairs(dist) or set(), package))
                for dist in (there_dist, here_dist)]
        if both[0] is None or both[1] is None:
            return made("unread")
        return made("same" if both[0] == both[1] else "code")
    there_pairs, here_pairs = _record_pairs(there_dist), _record_pairs(here_dist)
    if there_pairs is None or here_pairs is None:
        return made("same-version")
    return made("same" if there_pairs == here_pairs else "code")


# -- the probe ---------------------------------------------------------------------------------

def run_probe(argv: list[str], timeout_s: float) -> tuple[int, str]:
    """Run `argv` with stdin from the null device and this process's environment, and
    return its exit code and stderr. Raises `subprocess.TimeoutExpired` (the child is
    ended) or `OSError`."""
    import subprocess

    done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, timeout=timeout_s, check=False)
    return done.returncode, done.stderr.decode("utf-8", "replace")


class Probed:
    """What one probe found: `kind` is `clean`, `left-out`, `refused`, `no-load` or
    `could-not-run`, and `words` say it."""

    __slots__ = ("module", "kind", "words")

    def __init__(self, module: str, kind: str, words: str):
        self.module = module
        self.kind = kind
        self.words = words


def probe(python: str, module: str, config_file: str, runner=None) -> Probed:
    """Run the environment's `moxi config <module> check` through `runner` (`run_probe`
    without one) and read its exit against `config_file`, this install's path for the
    module's config."""
    import subprocess

    runner = runner or run_probe
    argv = [python, "-I", "-c", PROBE_CODE, module]
    try:
        code, err = runner(argv, PROBE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return Probed(module, "could-not-run",
                      f"its check of {module} could not run (no answer in "
                      f"{PROBE_TIMEOUT_S:g} s)")
    except OSError as exc:
        return Probed(module, "could-not-run",
                      f"its check of {module} could not run ({exc.strerror or exc})")
    lines = [line for line in err.splitlines() if line.strip()]
    last = lines[-1].strip() if lines else ""
    if code == 0:
        warned = [line.removeprefix(f"warning: {config_file}: ").split(" ", 1)[0]
                  for line in lines if line.startswith(f"warning: {config_file}: ")]
        if warned:
            return Probed(module, "left-out",
                          f"its {module} leaves out {', '.join(warned)}")
        return Probed(module, "clean", f"its {module} reads the config")
    if code == 1:
        for line in lines:
            if line.startswith(f"moxi: {config_file}"):
                text = line.removeprefix("moxi: ")
                if len(text) > REFUSAL_CHARS:
                    text = text[: REFUSAL_CHARS - 3] + "..."
                return Probed(module, "refused", f"its {module} refuses: {text}")
    if code == 2:
        return Probed(module, "no-load",
                      f"its {module} doesn't load there: {last or 'no message'}")
    why = f"exit {code}" + (f": {last}" if last else "")
    return Probed(module, "could-not-run", f"its check of {module} could not run ({why})")


# -- the rows ----------------------------------------------------------------------------------

def check(dep: Dependent, *, runner=None, here=None,
          config_file: Callable[[str], str] | None = None) -> Row:
    """The `dependent <name>` row of one registered environment."""
    from concurrent.futures import ThreadPoolExecutor

    from . import names, strays

    title = f"dependent {dep.name}"
    edit_words = f"Find the {dep.name} registration in the Moxi settings, then correct or remove it"
    python = python_of(dep.root)
    site_dirs = strays._site_dirs(dep.root)
    if not site_dirs or not os.path.isfile(python):
        return Row(names.HARNESS, title, "warn",
                   f"{dep.env} is not a Python environment",
                   problem=f"The folder registered for {dep.name} is not a Python environment",
                   fix_words=edit_words, fix_command=["moxi", "config", "moxi"])
    found = _distributions(site_dirs)
    if not found:
        return Row(names.HARNESS, title, "warn",
                   f"{dep.name} ({dep.env}): no Moxi package is installed there",
                   problem=f"The {dep.name} environment has no Moxi packages installed",
                   fix_words=edit_words, fix_command=["moxi", "config", "moxi"])
    compared = [compare(dist, info, here) for dist, info in found.items()]
    probed_names = [_short(c.distribution) for c in compared
                    if not c.matches and (c.distribution == names.HARNESS
                                          or strays._declares_a_module(c.dist_info))]
    config_file = config_file or _config_file
    probes: list[Probed] = []
    if probed_names:
        with ThreadPoolExecutor(max_workers=PROBES_AT_ONCE,
                                thread_name_prefix="moxi-dependents") as pool:
            probes = list(pool.map(
                lambda module: probe(python, module, config_file(module), runner),
                probed_names))
    kinds = {p.kind for p in probes}
    if "refused" in kinds:
        state = "fail"
    elif (kinds - {"clean"}) or any(c.kind in ("version", "code", "unread")
                                     for c in compared):
        state = "warn"
    else:
        state = "ok"
    detail = f"{dep.name} ({dep.env}): " + ", ".join(c.words() for c in compared)
    if all(c.matches for c in compared):
        detail += ", the same code as here"
    said = [p.words for p in probes if p.kind != "clean"]
    if said:
        detail += "; " + "; ".join(said)
    if state == "ok":
        return Row(names.HARNESS, title, "ok", detail)
    if state == "fail":
        problem = f"The {dep.name} environment rejects the shared Moxi settings"
    elif "left-out" in kinds:
        problem = f"The {dep.name} environment skips a shared Moxi setting"
    elif "no-load" in kinds:
        problem = f"The {dep.name} environment could not load one of its Moxi modules"
    elif "could-not-run" in kinds:
        problem = f"Moxi could not check whether the {dep.name} environment can read its settings"
    elif any(c.kind == "unread" for c in compared):
        problem = f"Moxi could not compare the installed code in the {dep.name} environment"
    else:
        problem = f"The {dep.name} environment has different Moxi code from this installation"
    if dep.sync:
        return Row(names.HARNESS, title, state, detail, dep.fix(), problem=problem)
    return Row(names.HARNESS, title, state, detail, problem=problem, fix_words=dep.fix())


def _config_file(module: str) -> str:
    from .paths import _layout

    return str(_layout(module).config_file())


def rows(env: Mapping[str, str] | None = None, *, runner=None, here=None) -> list[Row]:
    """The doctor's rows (module doc). `runner` runs a probe (`run_probe` without one);
    `here` looks up this environment's distribution (`importlib.metadata`)."""
    from . import config, names

    try:
        settings = _settings(env)
    except config.ConfigError as exc:
        return [Row(names.HARNESS, "dependents", "warn",
                    f"the core's settings can't be read, so no dependent is checked: {exc}",
                    problem="Moxi could not read its settings to check the registered Python environments",
                    fix_words="Check the Moxi settings and correct the reported error",
                    fix_command=["moxi", "config", "moxi", "check"])]
    found, skipped = _parse(settings["dependents"], env)
    out = [Row(names.HARNESS, "dependents", "warn", detail, problem=problem,
               fix_words="Find the invalid registration in the Moxi settings, then correct or remove it",
               fix_command=["moxi", "config", "moxi"])
           for detail, problem in skipped]
    out += [check(dep, runner=runner, here=here) for dep in found]
    return out


__all__ = ["Dependent", "Compared", "Probed", "PROBE_TIMEOUT_S", "PROBES_AT_ONCE",
           "check", "compare", "parse", "probe", "python_of", "roots", "rows", "run_probe"]
