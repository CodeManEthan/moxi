"""`moxi install`: install a module and its required modules, and set them up.

    moxi install <module> [--with EXTRA,...] [--without EXTRA,...] [--all | --none]
                          [--from SPEC]... [--third-party] [--replace [--accept-diff]]
                          [--skills | --no-skills] [--skills-form auto|link|copy]
                          [--set [MODULE:]KEY=VALUE]...
    moxi install <module> --setup-only
    moxi install <module> --units-only [--replace]

0. The catalogue (`moxi.catalogue`): a name it lists installs its first-party
   distribution. Any other name is refused with the nearest listed names, unless a
   `--from` gives its distribution's source, `--third-party` says to take `moxi-<name>`
   from the index knowing it isn't first-party, or the module is already installed here.
1. Which environment: the one `moxi` runs in. A uv tool environment is known by its
   `uv-receipt.toml`; any other virtual environment is a plain one. The system Python is
   refused, and so is an environment whose `moxi` is an editable install.
2. Install the module with its required modules only. In a uv tool environment this
   re-runs `uv tool install` with everything the receipt holds plus the new requirement,
   since a re-run without an earlier requirement removes it; in a plain environment it
   runs `uv pip install` (or `pip install`) in the core's state directory, with the
   user's own uv settings. When installed modules declare an extra named by the module,
   the requirement is each such extra (`moxi-comms[cache]`), so every depending module's
   version range applies. `--from` gives requirements with a direct URL
   (`moxi-turns @ git+...`), for before PyPI holds the modules: give one for each Moxi
   distribution the module needs that the environment lacks. A relative path in it is
   made a full `file:` URL against the current folder first. A uv call ignores the uv
   sources of a checkout for Moxi's distributions (`moxi._sources`), so a `--from` of a
   checkout never swaps the installed moxi for the checkout's; in a uv tool environment
   the names join the receipt's `no-sources-package` list. On Windows the executables
   the running `moxi` can be are moved aside for the command's run (`_moxi_moved_aside`),
   since Windows refuses to remove or write over a running one. Another program of Moxi's
   that is still open stops the install there, before it changes a package or a setup
   (`refuse_if_open`); an install that changes no package doesn't look.

   Every module that stays installed keeps its version or goes up, and none is swapped
   for the empty distribution that holds its name on PyPI: the call carries a version
   constraint per Moxi distribution (`moxi._floors`), and the uv receipt keeps those of
   the modules here, which hold `uv tool upgrade moxi` to the same. A module whose source
   the person names (`--from`, or a URL or an editable folder in the receipt) is held to
   nothing. Where no version fits, uv changes nothing, the install says in one sentence
   what can't be had, and the exit is 1.

   The uv call may replace the running moxi's files (an upgrade a module needs), so from
   its start the install imports no module of moxi it hadn't imported before: what the
   later steps use is loaded with this module, and they run each settle step in a fresh
   process. `moxi uninstall` keeps the same rule from its re-run on.
3. Run the settle step of each module the step installed, in a fresh process
   (`moxi._settle`): the move of its data out of an old host folder, its `SETUP`, and its
   units, with every daemon the move stopped started again however the step ends; then
   its skills and every `moxi.installs` listener. Its install choices (`QUESTIONS`) are
   settled before its `SETUP`, whoever runs the install, and none is asked about.
   `--skills` places each module's skills; without it a module's first placements are
   not made, and one that has some has them updated;
   `--skills-form` sets the core's `skills.form` before the first settle step.
   `--set` gives a setting of a module this install sets up, the module named when it
   names none: that module's settle step writes it after the move and before `SETUP`
   (`moxi._settle._set_values`), and a value it refuses stops that module's setup. A
   timer's switch is refused, before anything is installed when the module is already
   here and its announcement declares the timer, else at that step. A value for a module
   this install didn't set up is reported at the end, and the exit is 1. Wherever the
   install stops before a value was written, it names the value, and the command it
   prints to go on gives it again (`Installer._go_on`), so that following it never sets a
   module up on a default in the value's place.
4. Choose the module's extras: those `--with` and `--all` name. None is asked about.
5. Install the chosen extras by step 2's route, and set up each new module.
6. Print the list of what is on, what is the person's own, what is off and what isn't
   installed (`moxi._choice_list`): the whole of it where the module, or another that is
   set up with it, hadn't finished its setup here before, else only what is new or
   changed. It is read from the state in a fresh process, before the first settle step and
   after the last, so it holds after a failure too, which it names on top.

A module already present skips step 2 and has its settle step run again. An install that
was cut off leaves modules whose packages are in and whose settle step never came to its
end (`moxi._settle.setup_finished`): the next one runs that of each such module the named
one requires before it, and that of each such module an installed extra brings after it
(`Installer._unfinished`). The command a stopped install prints gives again everything
that was typed (`Installer._command`), so it also installs what hadn't been.

From the catalogue check on, the install holds the core lock (`moxi.paths.core_lock()`),
so two installs never interleave; a second waits for the first. Each settle child works
under that hold. An interrupt (Ctrl-C, SIGTERM, a hang-up) never kills a settle child:
the install forwards it, waits for the child to start its stopped units again, runs no
later step and exits 1.

`--setup-only` installs nothing and reaches no index: it skips steps 0 to 2 and 4 to 6,
and of step 3 runs only the module's `SETUP` and its `setup.json` record
(`python -m moxi._settle --setup-only`), on the module as it is installed in this
environment, whatever installed it, under the same hold of the core lock. It is the
doctor's fix for a setup that last ran at another version (`moxi._settle.setup_command`).
A module not installed here is refused (exit 3), and so is any other option given with it
(exit 2). A module that declares no `SETUP` is said, and nothing is recorded. A `SETUP` that
fails leaves the record as it was, and the exit is 1. It writes no unit; on launchd it loads
each of the module's units whose plist is current and which launchd has not loaded, as an
install does, and a load that fails makes the exit 1.

`--units-only` installs nothing and reaches no index either: of step 3 it runs only the
module's units (`python -m moxi._settle MODULE --units-only`), under the same hold of the
core lock, with no home move, `SETUP`, `setup.json` write, skills, install choices or listeners.
It writes a timer that will run only when the person at the keyboard says yes, holds it
with one line otherwise, and restarts a daemon only when its own unit text changes
(`moxi._settle.units_only`). It is the fix for a unit the plan would add, change or
remove (`moxi.units.write_fix`), and, on launchd, for one whose plist is current and
which launchd has not loaded: it loads it, and says so. It takes `--replace` and no other option (exit 2); a
module not installed here is refused (exit 3). It exits 1 when a unit failed, else 3 when
it held a timer for the person, else 0.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

# `units` is loaded here, before any uv call, since a step after the call uses it: the
# settle child's command line names one of its flags (`moxi._settle.child_argv`).
from . import _floors, _sources, _still_open, names, units
from ._settle import LEFT, NAMED, REFUSED as VALUE_REFUSED, SET, SETUP_ONLY
from .cli import normalize, requirements, speakers_of
from .exit import REFUSED

TOOL = "tool"
PLAIN = "plain"


class InstallError(Exception):
    """The installer refuses, saying why. `exit_code` is what `moxi install` exits with;
    `said_values` is whether the message names the `--set` values that aren't written."""

    def __init__(self, message: str, exit_code: int = 1, *, said_values: bool = False):
        super().__init__(message)
        self.exit_code = exit_code
        self.said_values = said_values


# -- requirements ----------------------------------------------------------------------

@dataclass
class Req:
    """A requirement as the installer writes it: name, extras, and where it comes from."""

    name: str
    extras: list[str] = field(default_factory=list)
    specifier: str = ""
    #: A direct reference (`git+https://...@v1`, `file:///...whl`), or None.
    url: str | None = None
    #: A local directory installed editable (uv tool environments only), or None.
    editable: str | None = None

    @property
    def key(self) -> str:
        return normalize(self.name)

    def text(self) -> str:
        extras = f"[{','.join(self.extras)}]" if self.extras else ""
        if self.url:
            return f"{self.name}{extras} @ {self.url}"
        return f"{self.name}{extras}{self.specifier}"

    def merged(self, other: Req) -> Req:
        """This requirement with `other`'s extras added; `other`'s source wins when it
        names one, so a `--from` URL replaces an index name and a plain name keeps an
        earlier URL."""
        extras = list(self.extras)
        for extra in other.extras:
            if normalize(extra) not in map(normalize, extras):
                extras.append(extra)
        if other.url or other.editable:
            return Req(self.name, extras, url=other.url, editable=other.editable)
        if other.specifier and not (self.url or self.editable):
            return Req(self.name, extras, specifier=other.specifier)
        return Req(self.name, extras, self.specifier, self.url, self.editable)


def union(base: list[Req], added: list[Req]) -> list[Req]:
    """Every requirement of `base` keeps its place, extras and source; each of `added` is
    merged into the one of the same name, or appended."""
    out: dict[str, Req] = {}
    for req in [*base, *added]:
        out[req.key] = out[req.key].merged(req) if req.key in out else req
    return list(out.values())


def parse_from(spec: str) -> Req:
    """A `--from` value: one Moxi distribution's requirement with a direct URL. A
    relative path (`./x.whl`, `x.whl`, `file:x.whl`) is made a full `file:` URL against
    the current folder, its `#subdirectory=` kept, since the installer starts elsewhere."""
    from ._vendor.packaging.requirements import Requirement

    try:
        req = Requirement(spec)
    except ValueError:
        raise InstallError(f"--from {spec!r} is not a requirement") from None
    if not req.url:
        raise InstallError(f"--from {spec!r} names no URL; write it as "
                           f"'<distribution> @ git+https://...'")
    if req.marker is not None or ";" in spec:
        raise InstallError(f"--from {spec!r} carries a marker; give the requirement alone")
    if not _sources.is_moxi_distribution(req.name):
        raise InstallError(f"--from {spec!r} is not a Moxi distribution (moxi or "
                           f"moxi-<module>)")
    return Req(normalize(req.name), sorted(normalize(e) for e in req.extras),
               url=_full_url(req.url))


def _full_url(url: str) -> str:
    """`url` with a relative path, bare or after `file:`, made a full `file:` URL against
    the current folder; any other URL as it is."""
    import re

    base, mark, fragment = url.partition("#")
    if base[:5].lower() == "file:":
        where = base[5:]
        if where.startswith(("/", "\\")):
            return url
    elif re.match(r"[A-Za-z][A-Za-z0-9+.-]+:", base):
        return url
    else:
        where = base
    if not where or os.path.isabs(where):
        return url
    return Path(os.path.abspath(where)).as_uri() + mark + fragment


# -- the uv tool receipt ------------------------------------------------------------------

_ENTRY_KEYS = {"name", "extras", "specifier", "path", "directory", "url", "git",
               "subdirectory", "editable"}


def receipt_entry(entry: dict, where: str = "requirements") -> Req:
    """One receipt requirement as a `Req`. Raises `InstallError` for one it cannot write
    back."""
    from urllib.parse import parse_qsl, urlsplit, urlunsplit

    def refuse(why: str) -> InstallError:
        return InstallError(f"the uv receipt's {where} entry {entry!r} cannot be written "
                            f"back ({why}); reinstall the tool by hand with uv")

    if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
        raise refuse("it names no distribution")
    unknown = sorted(set(entry) - _ENTRY_KEYS)
    if unknown:
        raise refuse(f"unknown key {', '.join(unknown)}")
    name = entry["name"]
    extras = entry.get("extras") or []
    if not isinstance(extras, list) or not all(isinstance(e, str) for e in extras):
        raise refuse("its extras are not a list of names")
    sources = [k for k in ("specifier", "path", "directory", "url", "git", "editable")
               if k in entry]
    if len(sources) > 1:
        raise refuse(f"it has more than one source ({', '.join(sources)})")
    subdirectory = entry.get("subdirectory")
    if subdirectory is not None and (not sources or sources[0] not in ("url", "git")):
        raise refuse("a subdirectory without a URL")
    kind = sources[0] if sources else None
    value = entry.get(kind) if kind else None
    if kind is not None and not isinstance(value, str):
        raise refuse(f"its {kind} is not a string")
    if kind is None:
        return Req(name, list(extras))
    if kind == "specifier":
        return Req(name, list(extras), specifier=value.replace(" ", ""))
    if kind in ("path", "directory"):
        return Req(name, list(extras), url=Path(value).absolute().as_uri())
    if kind == "editable":
        if extras:
            raise refuse("an editable install with extras")
        return Req(name, [], editable=value)
    if kind == "url":
        url = value + (f"#subdirectory={subdirectory}" if subdirectory else "")
        return Req(name, list(extras), url=url)
    # git: "<url>?rev=<ref>&subdirectory=<dir>"
    parts = urlsplit(value)
    if parts.fragment:
        raise refuse("a git URL with a fragment")
    ref = None
    for qkey, qvalue in parse_qsl(parts.query, keep_blank_values=True):
        if qkey in ("rev", "tag", "branch") and ref is None:
            ref = qvalue
        elif qkey == "subdirectory" and subdirectory is None:
            subdirectory = qvalue
        else:
            raise refuse(f"a git URL with {qkey}=")
    base = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    url = f"git+{base}" + (f"@{ref}" if ref else "")
    if subdirectory:
        url += f"#subdirectory={subdirectory}"
    return Req(name, list(extras), url=url)


#: Receipt options written back as `--<key> VALUE`, or once per item of a list.
_OPTION_VALUES = {"index-url", "index-strategy", "keyring-provider", "resolution",
                  "prerelease", "fork-strategy", "exclude-newer", "link-mode"}
_OPTION_LISTS = {"find-links", "extra-index-url", "no-build-package", "no-binary-package",
                 "no-build-isolation-package", "no-sources-package"}
#: Receipt options written back as `--<key>` when true.
_OPTION_FLAGS = {"no-index", "compile-bytecode", "no-build", "no-binary",
                 "no-build-isolation", "no-sources"}


def receipt_options(options: dict) -> list[str]:
    """The receipt's `[tool.options]` as flags, since a re-run without them drops them."""
    def refuse(key: str, value) -> InstallError:
        return InstallError(f"the uv receipt's option {key} = {value!r} cannot be written "
                            f"back; reinstall the tool by hand with uv")

    flags: list[str] = []
    for key, value in options.items():
        if key in _OPTION_VALUES and isinstance(value, str):
            flags += [f"--{key}", value]
        elif key in _OPTION_LISTS and isinstance(value, list) and all(
                isinstance(v, str) for v in value):
            for item in value:
                flags += [f"--{key}", item]
        elif key in _OPTION_FLAGS and isinstance(value, bool):
            if value:
                flags.append(f"--{key}")
        elif key == "index" and isinstance(value, list):
            for index in value:
                flags += _index_flag(index, refuse)
        else:
            raise refuse(key, value)
    return flags


def _index_flag(index, refuse) -> list[str]:
    if not isinstance(index, dict) or not isinstance(index.get("url"), str):
        raise refuse("index", index)
    plain = {"explicit": False, "format": "simple", "authenticate": "auto",
             "default": index.get("default", False)}
    for key, value in index.items():
        if key in ("url", "name"):
            continue
        if key not in plain or value != plain[key]:
            raise refuse("index", index)
    if index.get("default"):
        return ["--default-index", index["url"]]
    name = index.get("name")
    return ["--index", f"{name}={index['url']}" if name else index["url"]]


_TOOL_KEYS = {"requirements", "constraints", "overrides", "build-constraint-dependencies",
              "excludes", "python", "entrypoints", "options"}
_TOOL_FILES = {"constraints": "--constraints", "overrides": "--overrides",
               "build-constraint-dependencies": "--build-constraints"}


def tool_command(receipt: dict, prefix: Path, added: list[Req], uv: str,
                 scratch: Path, *, without: str | None = None,
                 have: Mapping[str, str] | None = None
                 ) -> tuple[list[str], dict[str, str], list[Req]]:
    """The `uv tool install` re-run that keeps everything `receipt` holds and adds `added`.
    With `without` (a module name), it leaves out that module's distribution and every
    extra named by it on another requirement, as `moxi uninstall` does. With `have` (the
    installed versions, `moxi._floors.versions`), the constraints hold uv to them, in
    place of the floors the receipt holds from an earlier run.

    Returns the argv, the environment variables to set, and the requirements it installs.
    Files for the receipt's constraints, overrides and excludes are written in `scratch`.
    The names whose uv sources the run ignores (`moxi._sources.ignored`) join the
    receipt's `no-sources-package` list.
    """
    tool = receipt.get("tool")
    if not isinstance(tool, dict):
        raise InstallError(f"{prefix / 'uv-receipt.toml'} has no [tool] table")
    unknown = sorted(set(tool) - _TOOL_KEYS)
    if unknown:
        raise InstallError(f"the uv receipt holds {', '.join(unknown)}, which the installer "
                           f"cannot write back; reinstall the tool by hand with uv")
    held = tool.get("requirements")
    if not isinstance(held, list) or not held:
        raise InstallError("the uv receipt names no requirement")
    reqs = union([receipt_entry(e) for e in held], added)
    if without is not None:
        from .uninstall import without as leave_out

        reqs = leave_out(reqs, without)
        if not reqs:
            raise InstallError("the uv receipt would name no requirement")
    head, rest = reqs[0], reqs[1:]
    argv = [uv, "tool", "install"]
    argv += ["--editable", head.editable] if head.editable else [head.text()]
    for req in rest:
        argv += ["--with-editable", req.editable] if req.editable else ["--with", req.text()]
    kept: dict[str, list[Req]] = {}
    for key in _TOOL_FILES:
        kept[key] = []
        for entry in tool.get(key) or ():
            if key == "constraints" and _floors.is_floor(entry):
                continue
            req = receipt_entry(entry, key)
            if req.editable:
                raise InstallError(f"the uv receipt's {key} entry {entry!r} cannot be "
                                   f"written back (editable)")
            kept[key].append(req)
    for key, flag in _TOOL_FILES.items():
        lines = [req.text() for req in kept[key]]
        if key == "constraints" and have is not None:
            if not lines:
                argv += _person_constraints()
            lines += _floors.floors(reqs, have, [*kept["constraints"], *kept["overrides"]])
        if not lines:
            continue
        path = scratch / f"{key}.txt"
        path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        argv += [flag, str(path)]
    excludes = tool.get("excludes")
    if excludes:
        if not isinstance(excludes, list) or not all(isinstance(e, str) for e in excludes):
            raise InstallError(f"the uv receipt's excludes {excludes!r} cannot be written "
                               f"back")
        path = scratch / "excludes.txt"
        path.write_text("".join(f"{e}\n" for e in excludes), encoding="utf-8")
        argv += ["--excludes", str(path)]
    python = tool.get("python")
    if python is not None:
        if not isinstance(python, str):
            raise InstallError(f"the uv receipt's python {python!r} cannot be written back")
        argv += ["--python", python]
    options = tool.get("options") or {}
    if not isinstance(options, dict):
        raise InstallError("the uv receipt's [tool.options] is not a table")
    argv += receipt_options(_with_ignored(options, _sources.ignored(reqs).names))

    env = {"UV_TOOL_DIR": str(prefix.parent)}
    bins = {str(Path(e["install-path"]).parent) for e in tool.get("entrypoints") or ()
            if isinstance(e, dict) and isinstance(e.get("install-path"), str)}
    if len(bins) == 1:
        env["UV_TOOL_BIN_DIR"] = bins.pop()
    return argv, env, reqs


def _person_constraints() -> list[str]:
    return [word for path in _floors.constraint_files()
            for word in ("--constraints", path)]


def _with_ignored(options: dict, ignored: list[str]) -> dict:
    """`options` with `ignored` added to its `no-sources-package` list, each name once,
    the receipt's own names first."""
    key = "no-sources-package"
    held = options.get(key, [])
    if not ignored or not isinstance(held, list) or not all(isinstance(n, str)
                                                            for n in held):
        return options  # nothing to add, or a list `receipt_options` refuses
    merged: list[str] = []
    for name in [*held, *ignored]:
        if normalize(name) not in map(normalize, merged):
            merged.append(name)
    return {**options, key: merged}


# -- the environment ----------------------------------------------------------------------

@dataclass
class InstallEnv:
    kind: str
    prefix: Path
    #: The environment's own interpreter, for fresh processes.
    python: str
    receipt: dict | None = None


def install_env() -> InstallEnv:
    """The environment `moxi` runs in, or `InstallError` when the installer refuses it."""
    from . import paths

    prefix = Path(sys.prefix)
    if sys.prefix == sys.base_prefix:
        raise InstallError(f"moxi runs from the system Python ({sys.executable}); install "
                           f"Moxi with `uv tool install moxi` or into a virtual "
                           f"environment")
    url = _direct_url("moxi")
    if url and (url.get("dir_info") or {}).get("editable"):
        raise InstallError(f"moxi is an editable install here ({prefix}), a workspace's; "
                           f"add a module by declaring it in the workspace and running "
                           f"`uv sync`")
    python_text = str(paths.python())
    receipt_path = prefix / "uv-receipt.toml"
    if receipt_path.is_file():
        import tomllib

        try:
            receipt = tomllib.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise InstallError(f"{receipt_path} cannot be read: {exc}") from None
        return InstallEnv(TOOL, prefix, python_text, receipt)
    return InstallEnv(PLAIN, prefix, python_text)


def _direct_url(dist_name: str) -> dict | None:
    from importlib.metadata import PackageNotFoundError, distribution

    try:
        text = distribution(dist_name).read_text("direct_url.json")
    except PackageNotFoundError:
        return None
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def installed_source(dist_name: str) -> Req | None:
    """A requirement naming where an installed distribution came from, when it came from a
    direct URL (`direct_url.json`), so a plain environment's install keeps that source."""
    data = _direct_url(dist_name)
    if not data or not isinstance(data.get("url"), str):
        return None
    url = data["url"]
    vcs = data.get("vcs_info")
    if isinstance(vcs, dict):
        ref = vcs.get("requested_revision") or vcs.get("commit_id")
        url = f"{vcs.get('vcs', 'git')}+{url}" + (f"@{ref}" if ref else "")
    elif (data.get("dir_info") or {}).get("editable"):
        raise InstallError(f"{dist_name} is an editable install here; install its extras "
                           f"in its workspace")
    subdirectory = data.get("subdirectory")
    if subdirectory:
        url += f"#subdirectory={subdirectory}"
    return Req(dist_name, url=url)


# -- running things (replaced in tests) ----------------------------------------------------

def run(argv: list[str], env: dict[str, str] | None = None,
        cwd: Path | None = None) -> int:
    """Run a command with the installer's output, in folder `cwd` when given, with this
    process's environment and `env` over it; returns its exit code."""
    process_env = dict(os.environ)
    if env:
        process_env.update(env)
    print("$ " + " ".join(_quote(a) for a in argv), flush=True)
    try:
        return subprocess.run(argv, env=process_env, cwd=cwd, check=False).returncode
    except OSError as exc:
        print(f"moxi install: cannot run {argv[0]}: {exc}", file=sys.stderr)
        return 127


def _quote(arg: str) -> str:
    import shlex

    return shlex.quote(arg)


def run_resolving(argv: list[str], env: InstallEnv, extra_env: dict[str, str] | None = None,
                  cwd: Path | None = None) -> tuple[int, bool]:
    """`run` a uv or pip call that resolves versions in `env`. Returns its exit code, and
    whether it failed since no released version fits.

    A failed call is asked again as a dry run on `env`'s own interpreter, its output read
    here. uv starts a tool's environment anew, with none of its installed versions to
    take, when the Python it finds first isn't the one the environment was made with:
    where the dry run finds an answer, a uv tool call is run once more with that Python
    named, and the receipt's `python` is put back."""
    code = run(argv, extra_env, cwd=cwd)
    if code != 1:       # uv's exit code for a request it can't solve, among others
        return code, False
    solved = _solvable(argv, env.python, cwd=cwd)
    if solved and env.kind == TOOL:
        named = getattr(sys, "_base_executable", None) or sys.executable
        print("uv may have started from another Python than this environment's; asking "
              "again with that one named.", flush=True)
        code = run([*argv[:3], "--python", named, *_without_python(argv[3:])], extra_env)
        if code == 0:
            tool = (env.receipt or {}).get("tool") or {}
            _floors.settle_receipt(env.prefix / "uv-receipt.toml",
                                   python=(tool.get("python"),))
    return code, solved is False


def _without_python(words: list[str]) -> list[str]:
    at = words.index("--python") if "--python" in words else len(words)
    return words[:at] + words[at + 2:]


#: How long the dry run after a failed call may take.
_DRY_RUN_TIMEOUT_S = 60


def _solvable(argv: list[str], python: str, *, cwd: Path | None = None) -> bool | None:
    """Whether uv finds versions for the call `argv` in the environment of `python`,
    asked with `uv pip install --dry-run`, which changes nothing. None when that can't be
    told: a call of pip, no network, or any failure but uv's that no version fits."""
    words = _dry_run(argv, python)
    if words is None:
        return None
    try:
        done = subprocess.run(words, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", cwd=cwd, check=False,
                              timeout=_DRY_RUN_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode == 0:
        return True
    none_fits = ("No solution found" in done.stderr
                 and "network was disabled" not in done.stderr)
    return False if none_fits else None


def _unfit(asked: list[Req], command: Callable[[Req], list[str]], python: str, *,
           cwd: Path | None = None) -> list[Req]:
    """Of the extras a refused call asked for, the ones no released version fits when asked
    for alone, by `command`; all of `asked` when each fits alone, or there is only one."""
    if sum(len(req.extras) for req in asked) < 2:
        return asked
    found = []
    for req in asked:
        extras = [extra for extra in req.extras
                  if _solvable(command(Req(req.name, [extra])), python, cwd=cwd) is False]
        if extras:
            found.append(Req(req.name, extras))
    return found or asked


def _dry_run(argv: list[str], python: str) -> list[str] | None:
    """The `uv pip install --dry-run` that asks what `argv`, a `uv tool install` or a
    `uv pip install`, asks; None for another command."""
    uv, *words = argv
    if words[:2] == ["pip", "install"]:
        return [uv, "pip", "install", "--dry-run", *words[2:]]
    if words[:2] != ["tool", "install"]:
        return None
    asked = ["--editable" if word == "--with-editable" else word
             for word in _without_python(words[2:]) if word != "--with"]
    return [uv, "pip", "install", "--dry-run", "--python", python, *asked]


def _preload_later_steps() -> None:
    """Load what the steps after an install's uv call can reach: the terminal-agent path
    of the report, and what reads an extra's requirements."""
    from . import config, harnesses, place, proc  # noqa: F401 -- importing is the preload
    from ._vendor import tomlkit  # noqa: F401 -- importing is the preload
    from ._vendor.packaging import requirements as _  # noqa: F401 -- importing is the preload
    from .terminal import _pasted, _walk  # noqa: F401 -- importing is the preload


#: Put between a `moxi` executable's name and a hex part when it is moved aside on Windows.
_ASIDE_MARK = ".old-"
_WINDOWS = sys.platform == "win32"


def _moxi_executables(env: InstallEnv) -> list[Path]:
    """The executables a re-run may remove or write over that a running `moxi` can be: the
    environment's own `Scripts\\moxi.exe` and, in a uv tool environment, each executable
    uv put on PATH for the tool."""
    found = [env.prefix / "Scripts" / "moxi.exe"]
    tool = (env.receipt or {}).get("tool")
    entries = tool.get("entrypoints") if isinstance(tool, dict) else None
    for entry in entries if isinstance(entries, list) else ():
        if isinstance(entry, dict) and isinstance(entry.get("install-path"), str):
            found.append(Path(entry["install-path"]))
    return list(dict.fromkeys(found))


@contextmanager
def _moxi_moved_aside(env: InstallEnv) -> Iterator[list[Path]]:
    """On Windows, while the install or uninstall command runs: each executable a running
    `moxi` can be is renamed to `<name>.old-<hex>` and a copy put back in its place.
    Yields the renamed files.

    Windows refuses to delete or write over an executable a process is running, which
    the `moxi` that runs the command is, and uv's re-run removes and writes the tool's
    executables again. Renaming a running executable is allowed, so the copy, which
    nothing runs, is what uv removes or writes over, and the environment looks to uv as
    it did. Afterwards each renamed file is removed; one still running stays, and the next
    install or uninstall removes what is left of earlier ones first. Elsewhere it does
    nothing: POSIX removes a running executable's name and the process keeps running.

    A rename is refused while a file is open without delete sharing, and this process
    holds its own executable open so: Python runs it as a zip, and `importlib.metadata`
    keeps each zip on `sys.path` it has read open in its cache. The import caches are
    cleared first, which closes them.
    """
    moved: list[Path] = []
    if not _WINDOWS:
        yield moved
        return
    import gc
    import importlib
    import secrets
    import shutil

    importlib.invalidate_caches()
    gc.collect()

    for path in _moxi_executables(env):
        for left in path.parent.glob(f"{path.name}{_ASIDE_MARK}*"):
            try:
                left.unlink()
            except OSError:
                pass
        if not path.is_file():
            continue
        aside = path.with_name(f"{path.name}{_ASIDE_MARK}{secrets.token_hex(4)}")
        try:
            path.rename(aside)
        except OSError:
            continue
        try:
            shutil.copy2(aside, path)
        except OSError:
            aside.replace(path)
            continue
        moved.append(aside)
    try:
        yield moved
    finally:
        for aside in moved:
            try:
                aside.unlink()
            except OSError:
                pass


def refuse_if_open(env: InstallEnv, unchanged: str) -> None:
    """On Windows, raise `InstallError` while a program of `env` is still open
    (`moxi._still_open`): `unchanged`, then what is open and what to do."""
    found = _still_open.programs(env.prefix, _moxi_executables(env))
    if found:
        one = len(found) == 1
        shown = _listed(found if len(found) <= 4 else [*found[:4], f"{len(found) - 4} more"])
        raise InstallError(f"{unchanged}: {shown} {'is' if one else 'are'} still open, and "
                           f"Windows can't change Moxi while a program of it runs. Close "
                           f"{'it' if one else 'them'}, then run the same command again.",
                           exit_code=REFUSED)


_SNAPSHOT = "import sys\nfrom moxi.cli import main\nsys.exit(main(['modules', '--json']))\n"


def snapshot(python: str) -> dict:
    """`moxi modules --json`, read by a fresh process so it sees what was just installed."""
    done = subprocess.run([python, "-P", "-c", _SNAPSHOT], capture_output=True, text=True,
                          check=False)
    if done.returncode != 0:
        raise InstallError(f"`moxi modules --json` failed after the install "
                           f"(exit {done.returncode}): {done.stderr.strip()}")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise InstallError("`moxi modules --json` printed no JSON") from None


_LIST = "import sys\nfrom moxi import _choice_list\nsys.exit(_choice_list.child())\n"
#: How long the list of choices may take to read: every module's own lines are in it.
_LIST_TIMEOUT_S = 60


def choice_list(python: str, request: dict) -> dict:
    """The answer to `request` of `moxi._choice_list.child`, in a fresh process so it sees
    what was just installed. Raises `InstallError`, its text the reason in a few words,
    when there is none."""
    try:
        done = subprocess.run([python, "-P", "-c", _LIST], input=json.dumps(request),
                              capture_output=True, text=True, check=False,
                              timeout=_LIST_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise InstallError(f"no answer in {_LIST_TIMEOUT_S} seconds") from None
    except OSError as exc:
        raise InstallError(str(exc)) from None
    try:
        answer = json.loads(done.stdout) if done.returncode == 0 else None
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        said = done.stderr.strip().splitlines()
        raise InstallError(said[-1] if said else f"exit {done.returncode}")
    return answer


def run_settle(python: str, module: str, *, replace: bool = False,
               accept_diff: bool = False, install_skills: bool | None = None,
               values: Sequence[tuple[str, str]] = (), person: bool = False):
    """Run module `module`'s settle step in a fresh process under this install's hold of
    the core lock, and wait for it however long it takes (`moxi._settle.run_child`).
    `values` are the settings it writes before the module's `SETUP`; `person` is whether
    a person typed the install, so whether the step may ask. Returns its
    `moxi._settle.Outcome`."""
    from . import _settle

    return _settle.run_child(_settle.child_argv(python, module, replace=replace,
                                                accept_diff=accept_diff,
                                                install_skills=install_skills,
                                                values=values), person=person)


def run_units(python: str, module: str, *, replace: bool = False, person: bool = False):
    """Run module `module`'s unit step alone in a fresh process under this install's hold
    of the core lock (`--units-only`), and wait for it however long it takes. `person` is
    as `run_settle` takes it. Returns its `moxi._settle.Outcome`."""
    from . import _settle

    return _settle.run_child(_settle.child_argv(python, module, replace=replace,
                                                units_only=True), person=person)


def run_setup(python: str, module: str, *, person: bool = False):
    """Run module `module`'s `SETUP` alone, and its record, in a fresh process under this
    install's hold of the core lock (`--setup-only`), and wait for it however long it
    takes. `person` is as `run_settle` takes it. Returns its `moxi._settle.Outcome`."""
    from . import _settle

    return _settle.run_child(_settle.child_argv(python, module, setup_only=True),
                             person=person)


# -- the installer ------------------------------------------------------------------------

def _parser(prog: str):
    import argparse

    parser = argparse.ArgumentParser(
        prog=prog, description="Install a Moxi module with its required modules, set it "
                               "up, and list what is on, what is off and how to "
                               "change it.")
    parser.add_argument("module", help="the module, by its name (comms, cache, ...)")
    parser.add_argument("--with", dest="with_", action="append", default=[],
                        metavar="EXTRA,...", help="install these extras too")
    parser.add_argument("--without", action="append", default=[], metavar="EXTRA,...",
                        help="leave these extras out of --all")
    every = parser.add_mutually_exclusive_group()
    every.add_argument("--all", action="store_true", help="install every extra")
    every.add_argument("--none", action="store_true", help="install no extra (the default)")
    parser.add_argument("--from", dest="from_", action="append", default=[],
                        metavar="SPEC",
                        help="a Moxi distribution's requirement with a URL, as "
                             "'moxi-turns @ git+https://...'; before PyPI holds the "
                             "modules, give one for each Moxi distribution the module "
                             "needs that this environment lacks")
    parser.add_argument("--third-party", action="store_true",
                        help="install moxi-<module> from the index though Moxi's catalogue "
                             "doesn't list it: a module that isn't first-party")
    parser.add_argument("--replace", action="store_true",
                        help="move a unit file or a placed skill moxi did not write out "
                             "of the way of the module's own (to DATA/moxi/displaced/)")
    parser.add_argument("--accept-diff", action="store_true",
                        help="with --replace, move a placed skill's occupant aside though "
                             "its contents differ from the module's, without asking; "
                             "at your own terminal you are asked, else it is refused")
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--skills", dest="skills", action="store_true", default=None,
                        help="place each module's skills")
    answer.add_argument("--no-skills", dest="skills", action="store_false",
                        help="place no module's skills (the default where none is placed)")
    parser.add_argument("--skills-form", choices=("auto", "link", "copy"),
                        help="set how skills are placed (the core's skills.form) "
                             "before setting the modules up")
    parser.add_argument("--set", dest="values", action="append", default=[],
                        type=_given_setting, metavar="[MODULE:]KEY=VALUE",
                        help="set one of the module's settings before its setup runs, or, "
                             "with MODULE:, one of another module this install sets up; "
                             "give it once per setting; a timer's switch is refused")
    parser.add_argument(SETUP_ONLY, dest="setup_only", action="store_true",
                        help="run the installed module's setup again and record it, "
                             "installing nothing and reaching no index; takes no other "
                             "option")
    parser.add_argument("--units-only", dest="units_only", action="store_true",
                        help="write the installed module's units alone, installing "
                             "nothing and reaching no index; a timer that will run is "
                             "written only when you say yes at the keyboard; takes no "
                             "option but --replace")
    return parser


#: Each option of `moxi install` other than `--setup-only`: its `args` field, what the
#: field holds when the option isn't given, and the option as typed.
_OTHERS = (("with_", [], "--with"), ("without", [], "--without"), ("all", False, "--all"),
           ("none", False, "--none"), ("from_", [], "--from"),
           ("third_party", False, "--third-party"), ("replace", False, "--replace"),
           ("accept_diff", False, "--accept-diff"),
           ("skills", None, "--skills"), ("skills_form", None, "--skills-form"),
           ("values", [], "--set"),
           ("units_only", False, "--units-only"))


def _options_given(args) -> list[str]:
    """The options other than `--setup-only` given in `args`, as typed."""
    given = []
    for dest, ungiven, flag in _OTHERS:
        value = getattr(args, dest)
        if value != ungiven:
            given.append("--no-skills" if dest == "skills" and value is False else flag)
    return given


def _given_setting(text: str) -> tuple[str | None, str, str]:
    """One `--set` value, `[MODULE:]KEY=VALUE`, as `(module, key, value)`; `module` is
    None when it names none. A colon after the key's first dot is part of the key, so a
    table's row whose name holds one can be given."""
    import argparse

    left, equals, value = text.partition("=")
    head, colon, rest = left.partition(":")
    module, key = (head, rest) if colon and "." not in head else (None, left)
    if not equals or not key:
        raise argparse.ArgumentTypeError(f"{text!r} is not [MODULE:]KEY=VALUE")
    if module is not None and not names.is_module_name(module):
        raise argparse.ArgumentTypeError(f"{module!r} in {text!r} is not a module name")
    return module, key, value


def _config_command(module: str, key: str, value: str) -> str:
    """The `moxi config set` that sets `key`, as one line for this system's shell."""
    from .terminal import pasted_line

    return pasted_line(["moxi", "config", "set", module, key, value])


def _instead(args) -> str:
    """How to set the `--set` values of `args`, for a command that takes none of them."""
    if not args.values:
        return ""
    lines = [_config_command(module or args.module, key, value)
             for module, key, value in args.values]
    return f"; to set a value, first run: {', then: '.join(lines)}"


def _names(values: list[str]) -> list[str]:
    out = []
    for value in values:
        for part in value.split(","):
            part = normalize(part)
            if part and part not in out:
                out.append(part)
    return out


def main(argv: list[str] | None = None, prog: str = "moxi install") -> int:
    parser = _parser(prog)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.setup_only:
        given = _options_given(args)
        if given:
            parser.error(f"{SETUP_ONLY} runs the module's setup alone and takes no other "
                         f"option; drop {', '.join(given)}{_instead(args)}")
    elif args.units_only:
        given = [flag for flag in _options_given(args)
                 if flag not in ("--units-only", "--replace")]
        if given:
            parser.error(f"--units-only writes the module's units alone and takes no "
                         f"option but --replace; drop {', '.join(given)}"
                         f"{_instead(args)}")
    try:
        return Installer(args).run()
    except InstallError as exc:
        print(f"moxi install: {exc}", file=sys.stderr)
        return exc.exit_code


@dataclass
class Given:
    """One `--set` value, and what became of it (`moxi._settle.SET` and its siblings)."""

    module: str
    key: str
    value: str
    state: str = LEFT


class Installer:
    def __init__(self, args):
        self.args = args
        self.module = args.module
        self.yes = _names(args.with_)
        self.no = _names(args.without)
        self.every = True if args.all else False if args.none else None
        self.froms = [parse_from(spec) for spec in args.from_]
        self.third_party = bool(getattr(args, "third_party", False))
        self.replace = bool(getattr(args, "replace", False))
        self.accept_diff = bool(getattr(args, "accept_diff", False))
        self.skills = getattr(args, "skills", None)
        self.skills_form = getattr(args, "skills_form", None)
        #: Each `--set`.
        self.values = [Given(module or args.module, key, value)
                       for module, key, value in getattr(args, "values", ())]
        #: Each module the environment holds, by name, as last read (`snapshot`).
        self.here: dict[str, dict] = {}
        #: The modules this install sets up, in order, those not reached yet included.
        self.queued: list[str] = []
        #: Whether what was typed was taken: until then a refusal is of the command.
        self.started = False
        self.setup_only = bool(getattr(args, "setup_only", False))
        self.units_only = bool(getattr(args, "units_only", False))
        #: Whether a person typed this install at a terminal of theirs: taken once, before
        #: anything is started, and handed to every settle step (`moxi._install_person`).
        self.person = False
        #: The module's catalogue entry, when the catalogue lists it.
        self.listed = None
        self.setup_failed: list[str] = []
        self.installed: list[str] = []
        self.on: list[str] = []
        #: Why a module of `setup_failed` had no settle step to say it, by name.
        self.why: dict[str, str] = {}
        #: Whether the install ends with the whole list: the module, or another it sets up
        #: with it, hadn't finished its setup here when it began. Else only what is new is
        #: listed.
        self.whole = True
        #: The lines of the list before the first settle step.
        self.before: list = []
        #: The modules whose settle step ran, in order.
        self.settled: list[str] = []

    # step 1 ----------------------------------------------------------------------
    def run(self) -> int:
        from . import terminal

        self.person = terminal.person()
        try:
            return self._checked()
        except InstallError as exc:
            if not exc.said_values:
                line = (self._go_on("Once the cause is fixed") if self.started
                        else self._keep())
                exc.args = ("\n".join(filter(None, (str(exc), line))),)
            raise
        except (KeyboardInterrupt, Exception) as exc:
            line = self._go_on("To finish")
            interrupted = isinstance(exc, KeyboardInterrupt)
            if line is None and interrupted and self.started:
                line = self._again()
            if line:
                how = "interrupted" if interrupted else "stopped"
                print(f"moxi install: {how}. {line}", file=sys.stderr)
            if interrupted and self.settled:
                print(_SO_FAR, file=sys.stderr)
            raise

    def _checked(self) -> int:
        module = self.module
        if not names.is_module_name(module):
            raise InstallError(f"{module!r} is not a module name: lower-case ASCII letters "
                               f"and digits only")
        if module in names.VERBS:
            raise InstallError(f"{module!r} is one of moxi's own commands, not a module")
        if module in names.RESERVED:
            raise InstallError(f"{module!r} is a name moxi keeps for itself, not a module: "
                               f"{names.reserved_why(module)}")
        if self.setup_only:
            return self._setup_only(module)
        if self.units_only:
            return self._units_only(module)
        both = sorted(set(self.yes) & set(self.no))
        if both:
            raise InstallError(f"--with and --without both name {', '.join(both)}")
        self._catalogue_gate(module)
        self._check_values()
        self.started = True
        with _core_lock():
            return self._run(module)

    def _run(self, module: str) -> int:
        from ._settle import setup_finished

        env = install_env()
        self.env = env
        before = snapshot(env.python)
        present = self.here = _by_name(before)
        if module not in present or self._chosen(present[module]):
            refuse_if_open(env, "Nothing was installed or changed")
        self._set_skills_form()

        # step 2 and 3 ------------------------------------------------------------
        if module in present:
            print(f"{module} is already installed "
                  f"({present[module]['distribution']} {present[module]['version']}); "
                  f"running its setup again.")
            self._check_answers(present[module])
            after = before
            items = self._to_set_up(present[module])
            self._begin_list(whole=not all(setup_finished(item["name"])
                                           for item in items))
            self._setup(items)
        else:
            speakers = speakers_of(module)
            if speakers:
                reqs = [Req(s.distribution, [module]) for s in speakers]
                for s in speakers:
                    print(f"{s.module} declares the extra {module} ({s.requirement}); "
                          f"installing it through {s.distribution}[{module}].")
            elif self.listed is not None:
                reqs = [Req(self.listed.distribution)]
            else:
                reqs = [Req(names.distribution(module))]
            if not self._install(reqs):
                line = self._go_on("Once the cause is fixed")
                if line:
                    print(line, file=sys.stderr)
                return 1
            after = snapshot(env.python)
            self.here = _by_name(after)
            found = self.here.get(module)
            if found is None:
                raise InstallError(f"the install finished, but no installed distribution "
                                   f"declares the Moxi module {module!r}; is "
                                   f"{names.distribution(module)} a Moxi module?")
            self._check_answers(found)
            new = _new(before, after)
            self.installed += [m["name"] for m in new]
            self._begin_list(whole=True)
            self._setup(self._to_set_up(found, new))

        # step 4 ----------------------------------------------------------------------
        target = _by_name(after)[module]
        if target["state"] != "present":
            print(f"{module} is {target['state']}: {target['reason']}", file=sys.stderr)
            self._report()
            return 1
        chosen = self._chosen(target)

        # step 5 ----------------------------------------------------------------------
        if chosen:
            # Sorted, as a requirement read from metadata is, so the line is the same
            # whatever order the module declares its extras in.
            reqs = [Req(target["distribution"], sorted(chosen))]
            if not self._install(reqs):
                if (self.whole or self.installed or self.setup_failed or self.values
                        or self.skills or self.skills_form):
                    self._report()
                return 1
            final = snapshot(env.python)
            self.here = _by_name(final)
            if module not in self.here:
                raise InstallError(f"the install finished, but {target['distribution']} no "
                                   f"longer holds the Moxi module {module!r}")
            new = _new(after, final)
            self.installed += [m["name"] for m in new]
            self._setup(self._to_set_up(self.here[module], new))
            for extra in chosen:
                sentence = _offer(target, extra)
                self.on.append(f"{module}[{extra}]: {sentence}")
        elif self.froms and module in present:
            print("nothing was installed, so --from was not used.")

        # step 6 ----------------------------------------------------------------------
        self._report()
        return 1 if self.setup_failed or self._unset() else 0

    def _to_set_up(self, item: dict, new: Sequence[dict] = ()) -> list[dict]:
        """The modules to set up for module `item`, in order, less those this install has
        set up already: `item` with the modules it requires, each before the ones that
        need it, then the others, which its extras bring. They are `item` itself, `new`,
        and those an earlier install left unfinished (`_unfinished`)."""
        name = item["name"]
        items = {other["name"]: other for other in [*self._unfinished(item), item, *new]
                 if other["name"] not in self.settled}
        needed = {name, *self._required([name])}
        first = [other for key, other in items.items() if key in needed]
        rest = [other for key, other in items.items() if key not in needed]
        return [*_setup_order(first, name), *_setup_order(rest, name)]

    def _unfinished(self, item: dict) -> list[dict]:
        """Each present module whose settle step hasn't come to its end here
        (`moxi._settle.setup_finished`), of those that module `item` requires, that its
        installed extras bring, less the ones `--without` names, and that a `--from`
        gives: an install that was cut off left them so, their packages already in."""
        from ._settle import setup_finished

        brought = self._extras_here(item)
        return [other for name in dict.fromkeys(self._required([item["name"], *brought]))
                if (other := self.here[name]).get("state") == "present"
                and not setup_finished(name)]

    def _required(self, roots: list[str]) -> list[str]:
        """The installed modules `roots`, with every one they require in turn."""
        found: list[str] = []
        left = list(roots)
        while left:
            name = left.pop()
            if name in self.here and name not in found:
                found.append(name)
                left += self.here[name].get("requires", ())
        return found

    def _extras_here(self, item: dict) -> list[str]:
        """The installed modules that `item`'s installed extras add, less those of an extra
        `--without` names, and those a `--from` gives the source of."""
        by_dist = {normalize(other["distribution"]): name
                   for name, other in self.here.items() if other.get("distribution")}
        found = [by_dist[req.key] for req in self.froms if req.key in by_dist]
        left = [(item["distribution"], offer["extra"]) for offer in item.get("optional", ())
                if offer["installed"] and normalize(offer["extra"]) not in self.no]
        seen = set()
        while left:
            dist, extra = left.pop()
            if (normalize(dist), normalize(extra)) in seen:
                continue
            seen.add((normalize(dist), normalize(extra)))
            for req in requirements(dist, extra):
                if normalize(req.name) in by_dist:
                    found.append(by_dist[normalize(req.name)])
                left += [(req.name, nested) for nested in req.extras]
        return found

    # --setup-only ------------------------------------------------------------------
    def _setup_only(self, module: str) -> int:
        """The module's `SETUP` alone, and its record, in a child under the core lock;
        no environment check, catalogue, index or install."""
        from . import modules, paths
        from ._settle import guard_streams, setup_command
        from .cli import install_hint

        found = modules.load(module)
        if found.state == modules.ABSENT:
            raise InstallError(f"{module} is not installed here, so it has no setup to "
                               f"run; {install_hint(module)}", exit_code=REFUSED)
        if found.state != modules.PRESENT:
            raise InstallError(f"{module} is {found.state}, so its setup can't run"
                               + (f": {found.reason}" if found.reason else ""))
        with _core_lock():
            guard_streams()
            outcome = run_setup(str(paths.python()), module, person=self.person)
        if outcome.interrupted:
            raise InstallError(f"interrupted in {module}'s setup. Run "
                               f"`{setup_command(module)}` again to finish.")
        return 0 if outcome.code == 0 else 1

    # --units-only ------------------------------------------------------------------
    def _units_only(self, module: str) -> int:
        """The module's unit step alone, in a child under the core lock; no environment
        check, catalogue, index or install. 0, 1 when a unit failed, 3 when a timer
        waits for the person at the keyboard."""
        from . import modules, paths
        from ._settle import guard_streams
        from .cli import install_hint

        found = modules.load(module)
        if found.state == modules.ABSENT:
            raise InstallError(f"{module} is not installed here, so it has no units to "
                               f"write; {install_hint(module)}", exit_code=REFUSED)
        if found.state != modules.PRESENT:
            raise InstallError(f"{module} is {found.state}, so its units can't be written"
                               + (f": {found.reason}" if found.reason else ""))
        with _core_lock():
            guard_streams()
            outcome = run_units(str(paths.python()), module, replace=self.replace,
                                person=self.person)
        if outcome.interrupted:
            raise InstallError(f"interrupted in {module}'s units. Run "
                               f"`{units.write_fix(module, replace=self.replace)}` again "
                               f"to finish.")
        return outcome.code if outcome.code in (0, REFUSED) else 1

    # step 0 ----------------------------------------------------------------------
    def _catalogue_gate(self, module: str) -> None:
        """Refuse a name the catalogue doesn't list, unless a source or `--third-party`
        is given for it or it is installed here already."""
        from . import catalogue, modules

        try:
            listed = catalogue.load()
        except (OSError, catalogue.CatalogueError) as exc:
            raise InstallError(f"Moxi's catalogue cannot be read ({exc}); reinstall moxi")
        self.listed = listed.get(module)
        own = normalize(names.distribution(module))
        sourced = any(normalize(req.name) == own for req in self.froms)
        if self.listed is not None:
            if self.listed.unreleased and not sourced:
                raise InstallError(
                    f"{module} is not on PyPI yet; install it from a checkout with --from",
                    exit_code=3)
            return
        if sourced:
            return
        if modules.load(module).state != modules.ABSENT:
            return
        if self.third_party:
            print(f"{module} is not in Moxi's catalogue: installing "
                  f"{names.distribution(module)} from the index as a third-party module, "
                  f"not a first-party one.")
            return
        near = listed.suggest(module)
        hint = f"did you mean {' or '.join(near)}? " if near else ""
        raise InstallError(
            f"{module!r} is not a first-party Moxi module (`moxi modules --available` "
            f"lists them). {hint}To install a third-party module, give --third-party to "
            f"take {names.distribution(module)} from the index, or --from with its source.",
            exit_code=3)

    # the route ---------------------------------------------------------------------
    def _install(self, reqs: list[Req]) -> bool:
        import tempfile

        _preload_later_steps()
        env, asked = self.env, reqs
        have = _floors.versions()
        reqs = union(reqs, self.froms)
        if env.kind == TOOL:
            import shutil

            uv = shutil.which("uv")
            if uv is None:
                raise InstallError("this is a uv tool environment, and uv is not on PATH")
            with tempfile.TemporaryDirectory(prefix="moxi-install-") as scratch:
                def command(wanted: list[Req]):
                    return tool_command(env.receipt, env.prefix, wanted, uv, Path(scratch),
                                        have=have)

                argv, extra_env, ran = command(reqs)
                _check_uv(argv)
                with _moxi_moved_aside(env):
                    code, none_fits = run_resolving(argv, env, extra_env)
                if none_fits:
                    asked = _unfit(asked, lambda one: command([one])[0], env.python)
        else:
            sourced = []
            for req in reqs:
                source = None if req.url or req.editable else installed_source(req.name)
                sourced.append(source.merged(req) if source else req)
            reqs = ran = sourced
            with tempfile.TemporaryDirectory(prefix="moxi-install-") as scratch:
                held = Path(scratch) / "constraints.txt"
                held.write_text("".join(f"{line}\n" for line in
                                        _floors.floors(reqs, have)), encoding="utf-8")
                argv = _plain_command(reqs, constraints=held)
                _check_uv(argv)
                with _moxi_moved_aside(env):
                    code, none_fits = run_resolving(argv, env, cwd=_installer_dir())
                if none_fits:
                    asked = _unfit(asked, lambda one: _plain_command(
                        [one], constraints=held), env.python, cwd=_installer_dir())
        if code != 0:
            if any(r.url for r in reqs) or self.froms:
                print(f"moxi install: the install failed (exit {code}); nothing was set up.",
                      file=sys.stderr)
                print("Before PyPI holds the modules, give one --from for each Moxi "
                      "distribution the module needs that this environment lacks, or has "
                      "at a version the module doesn't take; one left out is looked for on "
                      "the index.", file=sys.stderr)
            else:
                print(f"moxi install: {self._not_had(asked, have, none_fits=none_fits)}",
                      file=sys.stderr)
            if _sources.FLAG in argv:
                if env.kind == TOOL and _sources.has_plain_workspace(ran):
                    print(_sources.WORKSPACE_HINT, file=sys.stderr)
                elif _sources.ignored(ran, have=()).by_url:
                    print(_sources.URL_HINT, file=sys.stderr)
            return False
        if env.kind == TOOL:
            # The re-run rewrote the receipt; read it again for the next run.
            import tomllib

            path = env.prefix / "uv-receipt.toml"
            _floors.settle_receipt(path)
            try:
                env.receipt = tomllib.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
                raise InstallError(f"{path} cannot be read after the install: "
                                   f"{exc}") from None
        return True

    def _not_had(self, asked: list[Req], have: dict[str, str], *, none_fits: bool) -> str:
        """What a failed uv or pip call that asked for `asked` says, where `have` was
        installed: what can't be had beside what is here, why, and what changed."""
        named = {normalize(item["distribution"]): (name, item.get("version"))
                 for name, item in self.here.items() if item.get("distribution")}
        what, beside = [], []
        for req in asked:
            if req.key in named and req.extras:
                name, version = named[req.key]
                what.append(f"{name}'{'' if name.endswith('s') else 's'} "
                            f"extra{'s' if len(req.extras) > 1 else ''} "
                            f"{_listed(req.extras)}")
                beside.append(f"{name} {version}")
        if not what:
            what = [self.module]
            beside = [f"moxi {have[names.HARNESS]}"] if names.HARNESS in have else []
            beside += [f"{name} {version}" for name, version in named.values()]
        around = _listed(beside) if 0 < len(beside) <= 4 else "the modules installed here"
        why = (" yet: no released version fits" if none_fits
               else "; the lines above say why")
        if _floors.versions() != have:
            kept = "The installed modules changed on the way; to see them: moxi modules"
        elif self.installed:
            kept = f"{around} {'stay' if len(beside) > 1 else 'stays'} installed."
        else:
            kept = "Nothing was changed."
        return (f"{_listed(what)} can't be installed beside "
                f"{around}{why}. {kept}")

    # step 3 ------------------------------------------------------------------------
    def _setup(self, items: list[dict]) -> None:
        """Each module's settle step, in order, each in its own child. An interrupted
        child ends the install: no later module is settled."""
        from ._settle import forget_told, guard_streams, say, take_told

        self.queued += [item["name"] for item in items]
        for item in items:
            name = item["name"]
            if item.get("state") != "present":
                say(f"setup {name}: skipped, the module is {item.get('state')}: "
                    f"{item.get('reason')}", err=True)
                self.setup_failed.append(name)
                self.why[name] = f"not set up, the module is {item.get('state')}"
                continue
            guard_streams()
            given = [value for value in self.values if value.module == name]
            if given:
                forget_told()
            outcome = run_settle(self.env.python, name, replace=self.replace,
                                 accept_diff=self.accept_diff, install_skills=self.skills,
                                 values=[(value.key, value.value) for value in given],
                                 person=self.person)
            if given:
                told = [SET] * len(given) if outcome.code == 0 else take_told()
                for value, state in zip(given, told):
                    value.state = state
            if name not in self.settled:
                self.settled.append(name)
            if outcome.interrupted:
                line = self._go_on("To finish") or self._again()
                raise InstallError(f"interrupted in {name}'s settle step; no later step ran. "
                                   f"{line}\n{_SO_FAR}", said_values=True)
            if outcome.code != 0:
                line = self._go_on("Once the cause is fixed", only=name)
                say(f"setup {name}: failed (exit {outcome.code}). The install stays"
                    + (f". {line}" if line else f"; run `{self._command(name)}` again once "
                                                f"the cause is fixed."), err=True)
                self.setup_failed.append(name)

    # the values not written ---------------------------------------------------------
    def _pending(self, module: str | None = None) -> list[Given]:
        """The `--set` values not written, less those whose own command was named; those
        of `module` alone when it is given."""
        return [value for value in self.values if value.state in (LEFT, VALUE_REFUSED)
                and module in (None, value.module)]

    def _absent(self) -> list[Given]:
        """The values not written whose module isn't installed here."""
        return [value for value in self._pending() if value.module not in self.here
                and value.module != self.module]

    def _others(self, name: str) -> list[Given]:
        """The values of modules not installed here that a run of `moxi install NAME` may
        set up, once it is given its extras: every one for the module this install
        names, and for another all of them when it offers one of their modules."""
        absent = self._absent()
        offered = {normalize(offer["extra"])
                   for offer in self.here.get(name, {}).get("optional", ())
                   if not offer["installed"]}
        if name == self.module or offered & {normalize(value.module) for value in absent}:
            return absent
        return []

    def _is_timer_switch(self, value: Given) -> bool:
        """Whether `value` is the switch of a timer that its module, installed here,
        declares: no install takes it."""
        from .units._declare import is_switch_of

        timers = self.here.get(value.module, {}).get("timers") or {}
        return any(entry.get("switch") and is_switch_of(value.key, entry["switch"])
                   for entry in timers.values())

    def _flags(self) -> list[str]:
        """The flags typed that each module's settle step is given."""
        from ._settle import flags_typed

        return flags_typed(replace=self.replace, accept_diff=self.accept_diff,
                           skills=self.skills)

    def _command(self, module: str, words: Sequence[str] | None = None, *,
                 others: Sequence[Given] = ()) -> str:
        """`moxi install MODULE` with `words`, by default the flags typed (`_flags`),
        giving again `module`'s values that aren't written, and `others`, as one line for
        this system's shell. Every command an install prints to run it again is made here,
        so none leaves out what was typed."""
        from ._settle import set_words
        from .terminal import pasted_line

        line = ["moxi", "install", module, *(self._flags() if words is None else words)]
        for value in self.values:
            if ((value in others or value.module == module)
                    and not (value.state == LEFT and self._is_timer_switch(value))):
                label = (value.key if value.module == module
                         else f"{value.module}:{value.key}")
                line += set_words(label, value.value, value.state)
        return pasted_line(line)

    def _whole(self) -> str:
        """The install as it was typed, less the values that are written."""
        return self._command(self.module, self._options(), others=self._absent())

    def _again(self) -> str:
        return f"Run `{self._whole()}` again to finish."

    def _options(self) -> list[str]:
        """The options typed that a run of the whole install again needs, but `--set`."""
        words = []
        for dest, _, flag in _OTHERS:
            value = getattr(self.args, dest, None)
            if dest == "skills":
                words += [] if value is None else ["--skills" if value else "--no-skills"]
            elif dest == "values":
                continue
            elif value is True:
                words.append(flag)
            elif isinstance(value, str):
                words += [flag, value]
            elif value:
                words += [word for part in value for word in (flag, part)]
        return words

    def _go_on(self, opening: str, *, only: str | None = None) -> str | None:
        """Which values aren't written, and, after `opening`, the commands that go on with
        them: those of the install as a whole, or of module `only`, whose settle step
        failed. None when every value was written. A module already installed whose setup
        this install was to run is set up by a command of its own, since the install run
        again wouldn't."""
        pending = self._pending(only)
        commands = []
        if only is not None:
            # An extra asked for is still to come in this run.
            others = [value for value in self._others(only) if self.every is not True
                      and normalize(value.module) not in self.yes]
            pending += others
            commands.append(self._command(only, others=others))
        if not pending:
            return None
        if only is None:
            for name in dict.fromkeys([*self.queued, *self.here]):
                if name == self.module or not self._pending(name):
                    continue
                if name in self.queued:
                    commands.append(self._command(name, others=self._others(name)))
                else:
                    commands += [_config_command(name, value.key, value.value)
                                 for value in self._pending(name)]
            commands.append(self._whole())
        commands += [_config_command(value.module, value.key, value.value)
                     for value in pending if value.state == LEFT
                     and self._is_timer_switch(value)
                     and (value.module == self.module or value.module in self.queued)]
        return (f"Not set: {self._labels(pending, only)}. {opening}, "
                f"{self._put_right(pending, only)}run: {', then: '.join(commands)}")

    def _put_right(self, pending: list[Given], named: str | None = None) -> str:
        """What stands before `run` where a command gives `pending` again: a refused value
        is named in it without its value, so the command isn't taken as it is. Empty when
        none of them was refused."""
        refused = [value for value in pending if value.state == VALUE_REFUSED]
        if not refused:
            return ""
        return (f"put {self._labels(refused, named)} right in this command, as KEY=VALUE, or "
                f"take {'it' if len(refused) == 1 else 'them'} out, then ")

    def _labels(self, values: list[Given], named: str | None = None) -> str:
        """`values` by name, each once, with the module of one that isn't of `named` (by
        default the module the install names)."""
        return ", ".join(dict.fromkeys(
            value.key if value.module == (named or self.module)
            else f"{value.module}:{value.key}" for value in values))

    def _keep(self) -> str | None:
        """For a command refused as it was typed: which values it held."""
        pending = self._pending()
        if not pending:
            return None
        return f"Not set: {self._labels(pending)}. Keep --set in the command you run instead."

    def _set_skills_form(self) -> None:
        """`--skills-form`: set the core's `skills.form` before any settle step."""
        if self.skills_form is None:
            return
        from . import config

        try:
            config.set_value(names.HARNESS, "skills.form", self.skills_form, by="moxi install")
        except config.ConfigError as exc:
            raise InstallError(f"skills.form was not set: {exc}") from None
        print(f"skills.form set to {self.skills_form}")

    def _check_values(self) -> None:
        """Refuse, before anything is installed, a `--set` this install can't take: one
        of the core's own settings, or the switch of a timer that a module already here
        declares. Any other timer's switch is refused at the settle step."""
        if not self.values:
            return
        from . import modules
        from ._settle import timer_switch_text
        from .units._declare import is_switch_of

        refused = []
        for value in self.values:
            module, key = value.module, value.key
            command = _config_command(module, key, value.value)
            if module == names.HARNESS:
                refused.append(f"{key} is one of moxi's own settings, which no install "
                               f"sets up; run: {command}")
            elif any(entry.get("switch") and is_switch_of(key, entry["switch"])
                     for entry in modules.announced(module).timers.values()):
                refused.append(f"{module}: {key} not set, and nothing was installed: "
                               f"{timer_switch_text(command)}")
            else:
                continue
            value.state = NAMED
        if refused:
            raise InstallError("\n".join(filter(None, (*refused, self._go_on(
                "To install with the rest")))), said_values=True)

    def _unset(self) -> list[Given]:
        """The `--set` values of modules this install didn't set up."""
        return [value for value in self.values if value.module not in self.settled]

    def _say_unset(self) -> None:
        """Each value of a module this install didn't set up, with the command that sets
        it: `moxi config set` where the module is here, and where it isn't, the install
        that sets it before the module's setup."""
        absent = []
        for value in self._unset():
            name = value.module
            state = self.here.get(name, {}).get("state")
            if state is None:
                absent.append(value)
                continue
            command = (_config_command(name, value.key, value.value)
                       if state == "present" or self._is_timer_switch(value)
                       else self._command(name, others=self._others(name)))
            print(f"{name}: {value.key} not set: this install did not set {name} up. Run: "
                  f"{command}", file=sys.stderr)
        if not absent:
            return
        offered = {normalize(offer["extra"]) for item in self.here.values()
                   for offer in item.get("optional", ())}
        missing = list(dict.fromkeys(value.module for value in absent))
        # An extra first: its install brings the modules it requires, which may be others
        # of these.
        first = next((name for name in missing if normalize(name) in offered), missing[0])
        froms = [word for spec in self.args.from_ for word in ("--from", spec)]
        what = ", ".join(f"{value.module}: {value.key}" for value in absent)
        print(f"{what} not set: this install did not set {', '.join(missing)} up. Run: "
              f"{self._command(first, [*froms, *self._flags()], others=absent)}", file=sys.stderr)

    # step 4 ------------------------------------------------------------------------
    def _check_answers(self, item: dict) -> None:
        offered = [normalize(o["extra"]) for o in item.get("optional", ())]
        unknown = [e for e in [*self.yes, *self.no] if e not in offered]
        if unknown:
            have = ", ".join(offered) or "none"
            self.started = False  # what was typed is refused, not what was done
            raise InstallError(f"{item['name']} declares no extra "
                               f"{', '.join(unknown)} (its extras: {have})")

    def _chosen(self, target: dict) -> list[str]:
        """The extras of `target` to install: those the flags name. None is asked about;
        the list at the end names each other one that is a package."""
        chosen = []
        for offer in target.get("optional", ()):
            extra = offer["extra"]
            if offer["installed"]:
                continue
            key = normalize(extra)
            if key in self.yes or (self.every is True and key not in self.no):
                chosen.append(extra)
        return chosen

    # step 6 ------------------------------------------------------------------------
    def _begin_list(self, *, whole: bool) -> None:
        """Read the list of choices as it stands before the first settle step."""
        self.whole = whole
        try:
            self.before = choice_list(self.env.python, {"do": "begin"}).get("lines") or []
        except InstallError:
            # The end says so if it can't be read then either; until then, all is new.
            self.whole = True

    def _report(self) -> None:
        print()
        for line in self.on:
            print(f"now on: {line}")
        skills = [flag for flag in self._flags() if flag != "--no-skills"]
        skills += [] if "--skills" in skills else ["--skills"]
        failed = [{"module": name, "words": self.why.get(name),
                   "command": self._command(name, others=self._others(name)),
                   "skills": self._command(name, skills, others=self._others(name)),
                   "put_right": self._put_right(self._pending(name), name)}
                  for name in dict.fromkeys(self.setup_failed)]
        try:
            print(choice_list(self.env.python, {
                "do": "end", "module": self.module, "installed": self.installed,
                "before": self.before, "whole": self.whole, "failed": failed})["text"])
        except (InstallError, KeyError) as exc:
            for row in failed:
                again = f"{row['put_right']}run" if row["put_right"] else "run again"
                print(f"setup failed for {row['module']}; see above. "
                      f"{again[0].upper()}{again[1:]}: {row['command']}", file=sys.stderr)
            print(f"The list of what is on and off can't be read ({exc}). To see it: "
                  f"moxi modules --choices", file=sys.stderr)
        self._say_unset()


#: What a stopped install says once a settle step ran.
_SO_FAR = "What is on so far: moxi modules --choices"


def _core_lock():
    """The core lock, taken once for the whole install; a second install waits for the
    first, saying so."""
    from contextlib import ExitStack, contextmanager

    from . import files, paths

    @contextmanager
    def held():
        path = paths.core_lock()
        with ExitStack() as stack:
            try:
                stack.enter_context(files.lock(path, timeout_s=0))
            except files.LockTimeout as exc:
                who = f"pid {exc.holder}" if exc.holder else "another process"
                print(f"waiting for the core lock, which {who} holds "
                      "(an install or uninstall, or a module reading or changing its units)",
                      file=sys.stderr, flush=True)
                stack.enter_context(files.lock(path))
            yield
    return held()


def _installer_dir() -> Path:
    """The folder a plain environment's installer starts in, so that it runs the same
    from every folder: the core's state directory, made when missing."""
    from . import files, paths

    where = paths.core().state_dir()
    files._make_dirs(where)
    return where


def _listed(words: list[str]) -> str:
    """`words` as a sentence lists them: `a`, `a and b`, `a, b and c`."""
    return " and ".join(filter(None, (", ".join(words[:-1]), *words[-1:])))


def _plain_command(reqs: list[Req], *, constraints: Path | None = None) -> list[str]:
    import shutil

    for req in reqs:
        if req.editable:
            raise InstallError(f"{req.name} is editable; a plain environment's install "
                               f"cannot write it back")
    texts = [req.text() for req in reqs]
    uv = shutil.which("uv")
    if uv is not None:
        held = ([] if constraints is None
                else [*_person_constraints(), "--constraints", str(constraints)])
        return [uv, "pip", "install", "--python", sys.executable, *held,
                *_sources.ignored(reqs).flags(), *texts]
    held = [] if constraints is None else ["--constraint", str(constraints)]
    return [sys.executable, "-P", "-m", "pip", "install", *held, *texts]


def _check_uv(argv: list[str]) -> None:
    """Refuse, naming the uv it needs, a uv call that ignores sources with a uv too old
    to take the flag."""
    if _sources.FLAG in argv:
        why = _sources.uv_too_old(argv[0])
        if why is not None:
            raise InstallError(why)


def _by_name(info: dict) -> dict[str, dict]:
    return {item["name"]: item for item in info.get("modules", ())}


def _new(before: dict, after: dict) -> list[dict]:
    had = set(_by_name(before))
    return [item for item in after.get("modules", ()) if item["name"] not in had]


def _offer(item: dict, extra: str) -> str:
    for offer in item.get("optional", ()):
        if normalize(offer["extra"]) == normalize(extra):
            return offer["sentence"]
    return ""


def _setup_order(items: list[dict], last: str) -> list[dict]:
    """Required modules before the modules that require them; `last` as late as it can."""
    pending = {item["name"]: item for item in items}
    out: list[dict] = []
    while pending:
        ready = sorted((n for n, item in pending.items()
                        if not any(r in pending for r in item.get("requires", ()))),
                       key=lambda n: (n == last, n))
        if not ready:  # a cycle: take them as they come
            ready = sorted(pending, key=lambda n: (n == last, n))
        out.append(pending.pop(ready[0]))
    return out


__all__ = ["main", "Installer", "InstallError", "Req", "union", "parse_from",
           "receipt_entry", "receipt_options", "tool_command", "install_env",
           "installed_source", "snapshot", "run", "run_settle"]
