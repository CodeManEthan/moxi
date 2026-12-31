"""The `moxi` command: the umbrella every module's commands run under.

    moxi <module> <verb> ...     runs the module's own command, in this process
    moxi modules [--json]        what this environment holds
    moxi modules --available     the first-party modules `moxi install` knows by name
    moxi modules --choices [<module>]
                                 what is on, what is yours, what is off, how to change each
    moxi install <module> ...    installs a module, sets it up, lists what is on
    moxi install <module> --setup-only
                                 runs an installed module's setup again, installing nothing
    moxi install <module> --units-only
                                 writes an installed module's units, installing nothing
    moxi uninstall <module>      runs its teardown, removes its units, skills and package
    moxi shortcut [<module>]     the opt-in bare command for a module
    moxi config <module> ...     a module's settings and its config file
    moxi config set ...          changes one of them (`moxi config unset` removes one)
    moxi config answer ...       answers one of a module's install choices
    moxi paths <module> [--json] where a module keeps its files
    moxi doctor [<module>...]    checks every module, its units, stores and records
    moxi guide [<module>]        a module's guide, or the modules that have one
    moxi help [<verb>|<module>]  help
    moxi version                 versions

`moxi check` ran the module contract check, which is moxi-dev's now; the verb stays
reserved and says where it went.

The verbs are reserved: no module may take one as its name. A module owns only what
follows its name: `moxi comms send ...` calls the `CLI` target comms' announcement names
as `main(argv, prog="moxi comms")` and exits with what it returns.

Only the core declares the console script `moxi = "moxi.cli:main"`: `uv tool install
moxi` puts `moxi` on PATH, and `moxi install <module>` adds a module to the environment it
runs in. A Moxi module installed anywhere else is a stray, which moxi can't see; every
command but `help`, `guide`, `version` and `run` tells each new one once (`moxi.strays`).

The same commands, typed by a person in a terminal of their own, keep the core's record
of the environment that terminal runs with (`moxi.terminal`), which a browser page
compares its own with before it writes. Nothing Moxi or an agent started writes it.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping

from . import names

USAGE = """\
usage: moxi <module> <verb> ...
       moxi <command> ...

commands:
  modules [--json]                   list the Moxi modules this environment holds
  modules --available [--refresh]    list the first-party modules, installed or not
  modules --choices [<module>] [--json]
                                     what is on, what is yours and what is off here,
                                     with the command that changes each
  install <module> [options]         install a module, set it up and list what is on
  install <module> --setup-only      run an installed module's setup again, installing
                                     nothing
  install <module> --units-only [--replace]
                                     write an installed module's units, installing
                                     nothing
  uninstall <module> [--purge [--yes]] [--skip-teardown]
                                     uninstall a module; its config is kept, and its
                                     stores too unless --purge is given
  shortcut [<module>] [--remove]     put a bare <module> command on PATH, or take it off
  config <module> [show [--json]|path|check|init]
                                     a module's settings and its config file
  config set|unset <module> <key> ...
                                     change one of a module's settings
  config answer <module> <key> on|off
                                     answer one of a module's install choices
  paths <module> [--json]            where a module keeps its files, and its stores
  doctor [<module>...] [--json] [--costs]
                                     check the modules, their settings, units and stores
  doctor --clear <module> <key>      remove a record a program left for the doctor
  guide [<module>]                   print a module's guide, or list the modules that
                                     have one
  help [<command>|<module>]          this help, or a command's or a module's
  version                            the versions of moxi and its modules
"""

#: How a shortcut file marks itself; `moxi shortcut --remove` removes only a file
#: carrying the marker of the module named. A Windows `.cmd` shortcut carries
#: `CMD_SHORTCUT_MARKER`.
SHORTCUT_MARKER = "# moxi shortcut: "
CMD_SHORTCUT_MARKER = "rem moxi shortcut: "


def main(argv: list[str] | None = None) -> int:
    """The `moxi` console script. Returns the exit code.

    Run as the console script (no `argv` given), stdout prints a character its encoding
    can't hold as an escape (`_escape_unprintable`), a `TZ` in its environment sets the
    run's time zone (`moxi.times.use_run_zone`), and every command but `help`, `guide`,
    `version` and `run` first tells each stray not told before (`moxi.strays`), then records the
    terminal's environment when it changed and a person typed the command
    (`_record_terminal`). A caller passing `argv` in process runs the command alone, with
    its streams as they are, in the zone the settings give, and records nothing.
    """
    console = argv is None
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if console:
            _escape_unprintable()
            _use_run_zone()
            _tell_strays(argv)
            _record_terminal(argv)
        return _main(argv)
    except KeyboardInterrupt:
        print("moxi: interrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # Output piped into a reader that went away (`moxi modules | head`).
        try:
            sys.stdout = open(os.devnull, "w")  # noqa: SIM115
        except OSError:
            pass
        return 1


def _main(argv: list[str]) -> int:
    if not argv:
        sys.stderr.write(USAGE)
        return 2
    first, rest = argv[0], argv[1:]
    if first in ("-h", "--help"):
        sys.stdout.write(USAGE)
        return 0
    if first == "--version":
        return _version([])
    verb = _VERBS.get(first)
    if verb is not None:
        return _exit_code(verb, rest)
    if first in names.VERBS:
        return _not_yet(first)
    if first.startswith("-"):
        _error(f"unknown option {first!r}")
        sys.stderr.write(USAGE)
        return 2
    return dispatch(first, rest)


#: The error handler a stdout that held surrogateescape gets: `_surrogates_then_escape`.
_SURROGATES_THEN_ESCAPE = "moxi.surrogateescape.backslashreplace"


def _escape_unprintable() -> None:
    """Have stdout write a character its encoding can't hold as a backslash escape
    (写 as \\u5199) instead of raising, so one such character in a line (a folder named
    写真 on a Windows stdout that is piped, so cp1252) costs that character, not the line
    and every line after it. A strict stdout escapes. A surrogateescape stdout (a Windows
    pipe, a C locale) still writes a surrogate back as the byte it stands for and escapes
    the rest. A stdout given another handler (through PYTHONIOENCODING) keeps it; stderr
    escapes already."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    errors = getattr(sys.stdout, "errors", None)
    if reconfigure is None or errors not in ("strict", "surrogateescape"):
        return
    if errors == "surrogateescape":
        import codecs

        codecs.register_error(_SURROGATES_THEN_ESCAPE, _surrogates_then_escape)
        errors = _SURROGATES_THEN_ESCAPE
    else:
        errors = "backslashreplace"
    try:
        reconfigure(errors=errors)
    except (OSError, ValueError):
        pass  # a stream that can't change keeps printing as it did


def _surrogates_then_escape(exc: UnicodeError) -> tuple[str | bytes, int]:
    """surrogateescape where it applies (a surrogate standing for a byte), else
    backslashreplace."""
    import codecs

    try:
        return codecs.lookup_error("surrogateescape")(exc)
    except UnicodeError:
        return codecs.backslashreplace_errors(exc)


def _use_run_zone() -> None:
    """Show this run's times in the zone a `TZ` in the console script's environment names;
    a value the zone database can't load is ignored, and the doctor's time row says so."""
    value = os.environ.get("TZ")
    if value:
        from . import times

        times.use_run_zone(value)


#: The first words that skip the stray check, and the terminal record step.
_NO_STRAY_CHECK = frozenset({"run", "help", "guide", "version", "-h", "--help",
                             "--version"})


def _tell_strays(argv: list[str]) -> None:
    """One stderr line per stray not told before. Never fails the command."""
    if not argv or argv[0] in _NO_STRAY_CHECK:
        return
    try:
        from . import strays

        strays.tell()
    except Exception:  # noqa: BLE001 - a broken check must not stop the command
        return


def _record_terminal(argv: list[str]) -> None:
    """The `moxi` command's record step: the core's record of the terminal's environment,
    written when the environment changed, a keyboard is on the input, and nothing Moxi or
    an agent started is above this run (`moxi.terminal.step`). The words the stray check
    skips skip it too, so the gate (`moxi run`) never records.

    It prints at most one stderr line: a note when the walk couldn't decide, a warning
    when the record can't be placed or written. It never fails the command or changes
    its exit code. Its outcome stays in `moxi.terminal.last` for the doctor's row.
    """
    if not argv or argv[0] in _NO_STRAY_CHECK:
        return
    try:
        from . import terminal

        outcome = terminal.step()
        terminal.last = outcome
        line = outcome.line()
    except Exception:  # noqa: BLE001 - a broken step must not stop the command
        return
    if line:
        print(line, file=sys.stderr)


def _stray_note(name: str) -> str | None:
    """The absent-module message's line about a stray copy of `name`, if there is one."""
    try:
        from . import strays

        stray = strays.copy_of(name)
    except Exception:  # noqa: BLE001
        return None
    return stray.absent_note() if stray is not None else None


def _exit_code(func, argv: list[str]) -> int:
    """Run a verb, turning argparse's SystemExit into an exit code."""
    try:
        code = func(argv)
    except SystemExit as exc:
        return _system_exit_code(exc)
    return 0 if code is None else int(code)


def _system_exit_code(exc: SystemExit) -> int:
    code = exc.code
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1


def _error(message: str) -> None:
    print(f"moxi: {message}", file=sys.stderr)


def _not_yet(verb: str) -> int:
    """A verb the core keeps for a command this version does not have."""
    _error(f"`moxi {verb}` is not in this version of moxi")
    return 2


def _parser(verb: str, description: str):
    import argparse

    return argparse.ArgumentParser(prog=f"moxi {verb}", description=description)


# -- dispatch to a module ---------------------------------------------------------------

def dispatch(name: str, argv: list[str]) -> int:
    """Run module `name`'s command with `argv`, in this process. Returns its exit code.

    An absent or broken module, or one with no command, prints why and returns 2.
    """
    from . import modules

    if not names.is_module_name(name):
        _error(f"{name!r} is neither a moxi command nor a module name")
        sys.stderr.write(USAGE)
        return 2
    found = modules.load(name)
    if found.state != modules.PRESENT:
        _error(found.reason)
        print(install_hint(name), file=sys.stderr)
        if found.state == modules.ABSENT:
            note = _stray_note(name)
            if note:
                print(note, file=sys.stderr)
        return 2
    if found.cli is None:
        print(f"{name}: {found.summary or '(no summary)'}", file=sys.stderr)
        print(f"{name} has no command of its own; other modules call it.", file=sys.stderr)
        users = users_of(name)
        if users:
            print(f"used here by: {', '.join(users)}", file=sys.stderr)
        else:
            print("no installed module uses it.", file=sys.stderr)
        return 2
    target, _, attr = found.cli.partition(":")
    try:
        import importlib

        func = getattr(importlib.import_module(target), attr)
    except Exception as exc:  # noqa: BLE001 - a broken module is reported, not raised
        _error(f"{name}'s command {found.cli} cannot be loaded: "
               f"{type(exc).__name__}: {exc}")
        print(install_hint(name), file=sys.stderr)
        return 2
    try:
        code = func(argv, prog=f"moxi {name}")
    except SystemExit as exc:
        return _system_exit_code(exc)
    # What the command returns means what `sys.exit` would make of it.
    return _system_exit_code(SystemExit(code))


def install_hint(name: str) -> str:
    """The one command that installs module `name`, which a feature missing it names.

    When installed modules declare an extra named by `name` that installs it (see
    `speakers_of`), the line goes through the first of them (`moxi install comms --with cache`) and says which range each speaks,
    so the depending module's range applies. Otherwise it is `moxi install <name>`.
    """
    speakers = speakers_of(name)
    if not speakers:
        return f"install it: moxi install {name}"
    first = speakers[0]
    ranges = "; ".join(f"{s.module} speaks {s.requirement}" for s in speakers)
    return f"install it: moxi install {first.module} --with {name}   ({ranges})"


# -- what the environment holds ----------------------------------------------------------

def normalize(name: str) -> str:
    """A distribution or extra name in its normalized form (PEP 503, PEP 685)."""
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def _distribution(name: str):
    from importlib.metadata import PackageNotFoundError, distribution

    try:
        return distribution(name)
    except PackageNotFoundError:
        return None


def _applies(req, extra: str) -> bool:
    """True when `req` is installed here with extra `extra` asked for ("" for none)."""
    return _marker_says(req, extra) is True


def _marker_says(req, extra: str) -> bool | None:
    """Whether `req` is installed here with extra `extra` asked for ("" for none), or
    None when its marker cannot be evaluated."""
    if req.marker is None:
        return not extra
    from . import paths

    paths.uname()  # the marker reads `platform`; this fills it without a WMI query
    try:
        return bool(req.marker.evaluate({"extra": extra}))
    except (ValueError, KeyError):
        return None


def requirements(dist_name: str, extra: str | None = None) -> list:
    """The requirements a distribution's metadata declares that apply in this environment,
    each a vendored `packaging` Requirement.

    With no `extra`, the ones it always installs; with one, the ones that extra adds. Every
    marker is evaluated here, `extra == ...` included. A line that does not parse, or whose
    marker cannot be evaluated, is skipped.
    """
    from ._vendor.packaging.requirements import Requirement

    dist = _distribution(dist_name)
    if dist is None:
        return []
    wanted = normalize(extra) if extra else ""
    out = []
    for line in dist.requires or ():
        try:
            req = Requirement(line)
        except ValueError:
            continue
        if not _applies(req, wanted):
            continue
        if wanted and _applies(req, ""):
            continue
        out.append(req)
    return out


_BOUND_ORDER = (">=", ">", "==", "===", "~=", "!=", "<=", "<")


def requirement_text(req) -> str:
    """A requirement as `moxi` shows it: normalized name, sorted extras, then the lower
    bounds before the upper ones (`moxi-cache>=0.1,<0.2`), or the URL. No marker."""
    name = normalize(req.name)
    extras = sorted(normalize(e) for e in req.extras)
    shown = f"{name}[{','.join(extras)}]" if extras else name
    if req.url:
        return f"{shown} @ {req.url}"
    specs = sorted(req.specifier, key=lambda s: (_BOUND_ORDER.index(s.operator), s.version))
    return shown + ",".join(str(s) for s in specs)


def provided_extras(dist_name: str) -> list[str]:
    dist = _distribution(dist_name)
    if dist is None:
        return []
    return [normalize(e) for e in dist.metadata.get_all("Provides-Extra") or ()]


def extra_installed(dist_name: str, extra: str, _seen: set | None = None) -> bool:
    """True when every requirement extra `extra` of `dist_name` adds is installed.

    A requirement is installed when its distribution is, and every extra it names is in
    turn. Version ranges are not checked; a requirement whose marker excludes this
    environment is not asked for.
    """
    seen = set() if _seen is None else _seen
    key = (normalize(dist_name), normalize(extra))
    if key in seen:
        return True
    seen.add(key)
    for req in requirements(dist_name, key[1]):
        if _distribution(req.name) is None:
            return False
        if not all(extra_installed(req.name, e, seen) for e in req.extras):
            return False
    return True


class Speaker:
    """An installed module that declares an extra named by another module."""

    __slots__ = ("module", "distribution", "requirement")

    def __init__(self, module: str, distribution: str, requirement: str):
        self.module = module
        self.distribution = distribution
        self.requirement = requirement


def speakers_of(name: str) -> list[Speaker]:
    """Installed modules declaring an extra that installs module `name`, with the
    requirement it adds."""
    from . import modules

    # Only an extra named by a module and installing that module's distribution routes
    # it. A feature extra that happens to share the name (comms' `codex`, which adds
    # moxi-turns[codex]) or a third party's extra says nothing about module `name`, so
    # the hint and `moxi install` would go through the wrong distribution.
    wanted = normalize(names.distribution(name))
    out = []
    for entry in modules.installed():
        if entry.name == name or not entry.distribution:
            continue
        if normalize(name) not in provided_extras(entry.distribution):
            continue
        own = [r for r in requirements(entry.distribution, name)
               if normalize(r.name) == wanted]
        if not own:
            continue
        out.append(Speaker(entry.name, entry.distribution,
                           ", ".join(requirement_text(r) for r in own)))
    return out


def _module_of_distribution() -> dict[str, str]:
    from . import modules

    return {normalize(e.distribution): e.name for e in modules.installed() if e.distribution}


def required_modules(dist_name: str, by_dist: dict[str, str] | None = None) -> list[str]:
    """The installed Moxi modules a distribution requires outright (not through an extra)."""
    by_dist = _module_of_distribution() if by_dist is None else by_dist
    out = []
    for req in requirements(dist_name):
        module = by_dist.get(normalize(req.name))
        if module is not None and module not in out:
            out.append(module)
    return out


def users_of(name: str) -> list[str]:
    """Installed modules that require module `name`, or take it through an installed
    extra."""
    from . import modules

    wanted = normalize(names.distribution(name))
    out = []
    for entry in modules.installed():
        if entry.name == name or not entry.distribution:
            continue
        dist = entry.distribution
        if any(normalize(r.name) == wanted for r in requirements(dist)):
            out.append(entry.name)
            continue
        for extra in provided_extras(dist):
            if (any(normalize(r.name) == wanted for r in requirements(dist, extra))
                    and extra_installed(dist, extra)):
                out.append(f"{entry.name} (through its extra {extra})")
                break
    return out


# -- moxi modules -------------------------------------------------------------------------

def describe() -> dict:
    """Everything `moxi modules --json` prints: one object for this environment.

    At the top level, beside the core's version, the Python and its prefix, it gives the
    core's own `short_summary` (`moxi.modules.CORE_SHORT_SUMMARY`), since the core is no
    entry of `modules`. It reads every module by the full scan, so a name two distributions
    claim, or a module whose distribution is not named for it, shows as broken. Each
    module's object carries every field of its `Found` but the imported API module, under
    the field's name (so `short_summary`, `start_line`, `guide` and `shown_on` as
    declared, empty when omitted);
    `optional` is the richer list of its extras; `starts` names, for each daemon with a
    socket, what starts it now as the plan resolves it (`login` or `connection`, null
    when a switch-form `start` can't be read), beside the declared form in `daemons`.
    It is what systemd and launchd do: on Windows the logon task starts every daemon at
    each logon whatever it says.
    """
    from . import modules

    shortcut_dir = _shortcut_dir()
    by_dist = _module_of_distribution()
    listed = []
    for found in modules.scan():
        dist = found.distribution or ""
        optional = []
        for extra, sentence in found.optional.items():
            optional.append({
                "extra": extra,
                "sentence": sentence,
                "installed": bool(dist) and extra_installed(dist, extra),
                "add": f"moxi install {found.name} --with {extra}",
            })
        item = _found_json(found)
        item.update({
            "distribution": dist,
            "version": found.version or "",
            "shortcut": shortcut_dir is not None and _is_shortcut(
                _shortcut_path(shortcut_dir, found.name), found.name),
            "requires": required_modules(dist, by_dist) if dist else [],
            "optional": optional,
            "starts": _starts(found),
        })
        listed.append(item)
    return {
        "moxi": _version_of("moxi"),
        "python": sys.executable,
        "prefix": sys.prefix,
        "short_summary": modules.CORE_SHORT_SUMMARY,
        "modules": listed,
    }


def _starts(found) -> dict:
    """What starts each socket daemon of a present module now; empty for any other."""
    from . import modules

    if found.state != modules.PRESENT or not any(
            "socket" in entry for entry in found.daemons.values()):
        return {}
    from . import units

    return units.starts(found)


def _found_json(found) -> dict:
    """A `Found`'s fields as JSON values: tables as objects, sets and tuples as lists."""
    def plain(value):
        if isinstance(value, Mapping):
            return {k: plain(v) for k, v in value.items()}
        if isinstance(value, frozenset):
            return sorted(value)
        if isinstance(value, (list, tuple)):
            return [plain(v) for v in value]
        return value

    return {name: plain(getattr(found, name)) for name in found._fields if name != "api"}


def _modules(argv: list[str]) -> int:
    parser = _parser("modules", "List the Moxi modules this Python environment holds.")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    parser.add_argument("--available", action="store_true",
                        help="list the first-party modules moxi install knows by name")
    parser.add_argument("--refresh", action="store_true",
                        help="with --available: fetch the published catalogue first (the "
                             "one command that uses the network)")
    parser.add_argument("--choices", action="store_true",
                        help="list what is on, what is yours and what is off, with the "
                             "command that changes each")
    parser.add_argument("module", nargs="?",
                        help="with --choices: the lines of this module alone, with the "
                             "packages it offers")
    args = parser.parse_args(argv)
    if args.refresh and not args.available:
        parser.error("--refresh goes with --available")
    if args.choices and args.available:
        parser.error("--choices and --available are two lists; give one")
    if args.module is not None and not args.choices:
        parser.error("a module's name goes with --choices")
    if args.choices:
        return _choices(args.module, as_json=args.json)
    if args.available:
        return _available(refresh=args.refresh, as_json=args.json)
    info = describe()
    if args.json:
        import json

        print(json.dumps(info, indent=2))
        return 0
    if not info["modules"]:
        print("No Moxi module is installed in this environment.")
        print("Install one with: moxi install <module>")
        return 0
    for item in info["modules"]:
        head = f"{item['name']}  {item['distribution']} {item['version']}  {item['state']}"
        if item["cli"]:
            head += f"  shortcut {'on' if item['shortcut'] else 'off'}"
        print(head)
        if item["reason"]:
            print(f"    {item['reason']}")
        if item["summary"]:
            print(f"    {item['summary']}")
        elif item["state"] == "present":
            print("    (no summary)")
        for opt in item["optional"]:
            mark = "installed" if opt["installed"] else "not installed"
            line = f"    [{opt['extra']}] {mark}: {opt['sentence']}"
            if not opt["installed"]:
                line += f"  ({opt['add']})"
            print(line)
    return 0


def _choices(module: str | None, *, as_json: bool) -> int:
    """`moxi modules --choices [MODULE]`; exit 3 for a module that isn't here."""
    from . import _choice_list, modules
    from .exit import REFUSED

    if module is not None and module not in {found.name for found in modules.scan()}:
        _error(f"{module} is not installed here; {install_hint(module)}")
        return REFUSED
    return _choice_list.show(module, as_json=as_json)


def _available(*, refresh: bool, as_json: bool) -> int:
    """`moxi modules --available`: the catalogue, each row installed or not.

    Each JSON row's `brings` is what installing its module would add beside it
    (`moxi.catalogue.Catalogue.brings`), a module counting as installed in any state the
    scan finds but absent; null when that is unknown."""
    from . import catalogue, modules

    try:
        if refresh:
            try:
                listed, said = catalogue.refresh()
            except catalogue.CatalogueError as exc:
                listed = catalogue.load()
                said = f"refresh failed: {exc}; the catalogue in effect stays"
            print(f"moxi: {said}", file=sys.stderr)
        else:
            listed = catalogue.load()
    except catalogue.CatalogueError as exc:
        _error(f"the catalogue cannot be read: {exc}")
        return 1
    states = {found.name: found for found in modules.scan()}
    installed = {name for name, found in states.items() if found.state != modules.ABSENT}
    rows = []
    for entry in listed.entries:
        found = states.get(entry.name)
        rows.append({"name": entry.name, "distribution": entry.distribution,
                     "summary": entry.summary,
                     "state": found.state if found is not None else modules.ABSENT,
                     "version": (found.version or "") if found is not None else "",
                     "install": f"moxi install {entry.name}",
                     "brings": listed.brings(entry.name, installed)})
    if as_json:
        import json

        print(json.dumps({"version": listed.version, "source": listed.source,
                          "modules": rows}, indent=2))
        return 0
    for row in rows:
        if row["state"] == modules.ABSENT:
            mark = f"not installed  ({row['install']})"
        else:
            mark = f"installed {row['version']}".rstrip()
            if row["state"] != modules.PRESENT:
                mark += f" ({row['state']})"
        print(f"{row['name']}  {row['distribution']}  {mark}")
        print(f"    {row['summary']}")
    return 0


# -- moxi shortcut ------------------------------------------------------------------------

def _shortcut_dir() -> str | None:
    """The directory of the `moxi` on PATH, where shortcuts are written."""
    import shutil

    found = shutil.which("moxi")
    return os.path.dirname(found) if found else None


def _is_shortcut(path: str, module: str | None = None) -> bool:
    """True when `path` is a shortcut file (for `module`, when given)."""
    marked = _shortcut_module(path)
    return marked is not None and (module is None or marked == module)


def _shortcut_module(path: str) -> str | None:
    try:
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as fh:
            head = fh.read(256)
    except OSError:
        return None
    for line in head.decode("utf-8", "replace").splitlines()[:3]:
        for marker in (SHORTCUT_MARKER, CMD_SHORTCUT_MARKER):
            if line.startswith(marker):
                return line[len(marker):].strip() or None
    return None


def _on_windows() -> bool:
    return sys.platform == "win32"


def _shortcut_path(where: str, module: str) -> str:
    """Where module `module`'s shortcut goes in `where`: `<module>.cmd` on Windows."""
    return os.path.join(where, f"{module}.cmd" if _on_windows() else module)


def shortcut_text(module: str, *, is_windows: bool | None = None) -> str:
    """The content of module `module`'s shortcut file: a `/bin/sh` script, or on Windows
    a `.cmd` file (with CRLF line ends)."""
    if is_windows if is_windows is not None else _on_windows():
        return f"@echo off\r\n{CMD_SHORTCUT_MARKER}{module}\r\nmoxi {module} %*\r\n"
    return f'#!/bin/sh\n{SHORTCUT_MARKER}{module}\nexec moxi {module} "$@"\n'


def _shortcut(argv: list[str]) -> int:
    parser = _parser("shortcut", "Put a bare <module> command on PATH that runs "
                                 "`moxi <module>`, or take it off. With no module, "
                                 "list the shortcuts that are on.")
    parser.add_argument("module", nargs="?")
    parser.add_argument("--remove", action="store_true", help="take the shortcut off")
    args = parser.parse_args(argv)
    import shutil

    where = _shortcut_dir()
    if args.module is None:
        if args.remove:
            parser.error("--remove needs a module")
        if where is None:
            _error("moxi is not on PATH, so no shortcut can be on")
            return 1
        on = []
        try:
            entries = sorted(os.listdir(where))
        except OSError as exc:
            _error(f"cannot read {where}: {exc}")
            return 1
        for entry in entries:
            path = os.path.join(where, entry)
            module = _shortcut_module(path)
            if module is not None:
                on.append((module, path))
        if not on:
            print(f"No shortcut is on (they would be in {where}).")
        for module, path in on:
            print(f"{module}  {path}")
        return 0

    module = args.module
    if not names.is_module_name(module):
        _error(f"{module!r} is not a module name")
        return 2
    if where is None:
        _error("moxi is not on PATH; a shortcut is written beside it, so put the "
               "directory holding moxi on PATH first")
        return 1
    path = _shortcut_path(where, module)

    if args.remove:
        if not os.path.lexists(path):
            _error(f"no shortcut for {module} at {path}")
            return 1
        if not _is_shortcut(path, module):
            _error(f"{path} is not moxi's shortcut for {module}; leaving it alone")
            return 1
        os.unlink(path)
        print(f"removed the shortcut {path}")
        return 0

    from . import modules

    found = modules.load(module)
    if found.state != modules.PRESENT:
        _error(found.reason)
        print(install_hint(module), file=sys.stderr)
        return 1
    if found.cli is None:
        _error(f"{module} has no command of its own, so it takes no shortcut")
        return 1
    clash = shutil.which(module)
    if clash is not None:
        if _is_shortcut(clash, module):
            print(f"the shortcut for {module} is already on: {clash}")
            return 0
        _error(f"{module} is already on PATH at {clash}; refusing to shadow it. "
               f"Run it as `moxi {module}`.")
        return 1
    if os.path.lexists(path):
        _error(f"{path} exists; refusing to overwrite it")
        return 1
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                     0o755)
        with os.fdopen(fd, "wb") as fh:
            fh.write(shortcut_text(module).encode("utf-8"))
    except OSError as exc:
        _error(f"cannot write {path}: {exc}")
        return 1
    print(f"wrote the shortcut {path}: `{module} ...` now runs `moxi {module} ...`")
    return 0


# -- moxi config --------------------------------------------------------------------------

_CONFIG_USAGE = """\
usage: moxi config <module> [show [--json]|path|check|init]
       moxi config set <module> <key> <value> [--by WHO] [--json] [--request ID]
       moxi config set <module> <key> (--add VALUE | --remove VALUE) [--by WHO] [--json]
                                                                      [--request ID]
       moxi config unset <module> <key> [--by WHO] [--json] [--request ID]
       moxi config answer <module> <key> on|off [--by WHO] [--json] [--request ID]
"""


def _record_keys(module: str, schema) -> None:
    """Record `module`'s declared keys for other copies (`moxi._keys`); a
    failed record never fails the verb."""
    from . import _keys

    _keys.record_keys(module, schema)


def _record_module_keys(module: str) -> None:
    """Record `module`'s declared keys when its schema can be read here."""
    from . import config, modules

    try:
        if module == names.HARNESS:
            schema = config._core_schema()
        else:
            found = modules.load(module)
            if found.state != modules.PRESENT:
                return
            schema = config.schema_for(found)
    except Exception:  # noqa: BLE001 - recording never fails a verb
        return
    if schema is not None:
        _record_keys(module, schema)


def _config(argv: list[str]) -> int:
    if argv and argv[0] in ("set", "unset"):
        return _config_change(argv[0], argv[1:])
    if argv and argv[0] == "answer":
        return _config_answer(argv[1:])
    parser = _parser("config", "A module's settings and its config file, and any table "
                     "the module keeps in a file of its own (its rows named "
                     "<table>.<row>). `moxi config set` and `moxi config unset` change "
                     "one key or row; `moxi` names the core's own settings.")
    parser.usage = _CONFIG_USAGE.removeprefix("usage: ")
    parser.add_argument("module")
    parser.add_argument("action", nargs="?", default="show",
                        choices=("show", "path", "check", "init"),
                        help="show (the default): every key with its value, source, doc, "
                             "when it is read and who last set it, then each table's rows; "
                             "path: the file's path; "
                             "check: exit non-zero when the file cannot be read or the "
                             "module refuses it; init: "
                             "write the file with every key commented out at its default")
    parser.add_argument("--json", action="store_true",
                        help="with show: print the keys as one JSON list")
    args = parser.parse_args(argv)
    if args.json and args.action != "show":
        parser.error("--json goes with show")
    from . import config, modules
    from .paths import _layout

    module = args.module
    if not names.is_module_name(module):
        _error(f"{module!r} is not a module name")
        return 2
    if module == names.HARNESS:
        found = None
    else:
        found = modules.load(module)
        if found.state != modules.PRESENT:
            _error(found.reason)
            print(install_hint(module), file=sys.stderr)
            return 2
    path = _layout(module).config_file()
    if args.action == "path":
        print(path)
        return 0
    try:
        schema = config._core_schema() if found is None else config.schema_for(found)
    except config.ConfigError as exc:
        _error(f"{module}'s settings schema cannot be read: {exc}")
        return 1
    if schema is not None and args.action != "check":
        _record_keys(module, schema)
    tabled = found is not None and bool(found.config_tables)
    if schema is None and not (tabled and args.action == "show"):
        if args.json:
            print("[]")
            return 0
        print(f"{module} has no settings.")
        return 0
    if args.action == "init":
        if os.path.lexists(path):
            _error(f"{path} exists; refusing to overwrite it")
            return 1
        try:
            schema.check_env(module)
        except config.ConfigError as exc:
            _error(str(exc))
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(config_template(module, schema))
        except OSError as exc:
            _error(f"cannot write {path}: {exc}")
            return 1
        print(f"wrote {path}")
        return 0
    if args.action == "check":
        try:
            checked = config._check_config(module, schema,
                                           config._check_target(module, found))
        except config.ConfigError as exc:
            _error(str(exc))
            return 1
        for name, words in checked.left_out.items():
            held = schema.keys.get(name) if schema is not None else None
            if held is not None and held.retired is not None:
                print(f"warning: {path}: {name} is retired and left out: {words}",
                      file=sys.stderr)
            else:
                print(f"warning: {path}: {name} is left out: {words}",
                      file=sys.stderr)
        state = "" if path.exists() else " (no file: every key at its default)"
        print(f"ok: {path}{state}")
        return 0
    if args.json:
        return _config_json(module, found, schema)
    code = 0
    if schema is not None:
        code = _show_keys(module, schema, path)
    if tabled:
        code = max(code, _show_tables(module, found))
    return code


def _show_keys(module: str, schema, path) -> int:
    """`moxi config <module> show`'s lines for the module's own keys; 1 when its config
    file can't be read."""
    from . import config

    try:
        settings = config.load(module, schema)
    except config.ConfigError as exc:
        _error(str(exc))
        return 1
    last = _last_set(config.history(module, tail=None), schema.keys)
    print(f"# {path}{'' if path.exists() else '  (no file: every key at its default)'}")
    for key in schema.live():
        value = settings[key.name]
        shown = "(none)" if value is None else _toml_value(
            str(value) if key.type == "path" else value)
        print(f"{key.name} = {shown}    [{settings.source(key.name)}]")
        extra = f"read at {key.read}"
        if key.env:
            extra += f"; env {key.env}"
        print(f"    {key.doc} ({extra})")
        record = last.get(key.name)
        if record is not None:
            print(f"    last {_DONE.get(record.get('op'), 'changed')} by "
                  f"{record.get('by')} at {_shown_at(record.get('at'))}")  # noqa: MX7 -- _shown_at uses the shared formatter
    return 0


_DONE = {"set": "set", "unset": "unset", "add": "added to", "remove": "removed from"}


def _shown_at(at) -> str:
    """A history line's stamp as the time settings show it."""
    from . import times

    return times.moment(at) if at else "an unknown time"


def _show_tables(module: str, found) -> int:
    """`moxi config <module> show`'s lines for the tables the module declares: per table
    its title, file, line and when a change applies, then each row as a key is shown, with
    the module's `warning` or `refused` words; or the error a table's file gives. 1 when
    some table can't be read."""
    from . import config

    items, failed = _table_items(found)
    last = _last_set(config.history(module, tail=None), {item["name"] for item in items})
    title = None
    for item in items:
        if "table_error" in item:
            print(f"# {item['table_title']}: {item['table_file'] or '(no file)'}")
            print(f"    error: {item['table_error']}; fix: {item['table_fix']}")
            title = None
            continue
        if item["table_title"] != title:
            title = item["table_title"]
            print(f"# {title}: {item['table_file']}")
            for said in (item["table_line"], item["applies"]):
                if said:
                    print(f"#   {said}")
        value = item["value"]
        shown = "(none)" if value is None else _toml_value(value)
        print(f"{item['name']} = {shown}    [{item['source']}]")
        print(f"    {item['doc']}")
        for word in ("refused", "warning"):
            if item[word]:
                print(f"    {word}: {item[word]}")
        record = last.get(item["name"])
        if record is not None:
            print(f"    last {_DONE.get(record.get('op'), 'changed')} by "
                  f"{record.get('by')} at {_shown_at(record.get('at'))}")  # noqa: MX7 -- _shown_at uses the shared formatter
    return 1 if failed else 0


#: The fields of a config key in `show --json` that a table's row may give, each with the
#: value it takes when the row leaves it out.
_TABLE_ROW_JSON = {"type": "string", "default": None, "doc": "", "values": None,
                   "read": "use", "env": None, "needs": None, "items": None,
                   "label": None, "line": None, "common": False, "group": None,
                   "unit": None, "choices": None, "pick": False, "hurts": None,
                   "terminal": None, "elsewhere": None, "value": None,
                   "source": "default"}


def _table_items(found) -> tuple[list[dict], bool]:
    """The rows of each table module `found` declares in `CONFIG_TABLES`, as `show
    --json` prints them, through each table's hook (see `moxi.config`): each in a config
    key's shape, named `<table>.<row>`, with `table_title`, `table_line`, `table_file`
    and `applies` from the hook, and the row's `warning` and `refused` (null when it
    gives none), `clear_only` (false when it gives none) and `install` (null: a row is
    no install choice). A table whose hook can't run, can't name its file (`_table_file`)
    or whose file can't be read is one item named by the table, holding `table_title`,
    `table_line`, `table_file`, `table_error` and `table_fix` in place of its rows; the
    bool is true when some table is."""
    from . import config

    env = os.environ
    try:
        hooks = config.table_hooks(found)
    except config.ConfigError as exc:
        return [_table_error(table, None, exc) for table in found.config_tables], True
    out: list[dict] = []
    failed = False
    for table, hook in hooks.items():
        named = None
        try:
            named = _table_file(hook, table, env)
            rows = list(hook.keys(env))
        except config.ConfigError as exc:
            out.append(_table_error(table, hook, exc, named))
            failed = True
            continue
        head = {"table_title": hook.title, "table_line": hook.line,
                "table_file": named, "applies": hook.applies}
        for row in rows:
            item = {"name": f"{table}.{row['name']}"}
            item.update({field: _plain_json(row.get(field, default))
                         for field, default in _TABLE_ROW_JSON.items()})
            item.update(head)
            item["warning"] = row.get("warning")
            item["refused"] = row.get("refused")
            item["clear_only"] = bool(row.get("clear_only"))
            item["install"] = None
            out.append(item)
    return out, failed


def _table_file(hook, table: str, env) -> str:
    """The file table `table`'s hook `hook` names. A held lock or a `ValueError` from its
    `file` is raised as the `ConfigError` a change of a row would give
    (`moxi.config.change_table`); a `ConfigError` passes through."""
    from . import config, files

    try:
        return str(hook.file(env))
    except (files.LockTimeout, ValueError) as exc:
        raise config._edit_refused(exc, None, table) from None


def _table_error(table: str, hook, exc, named: str | None = None) -> dict:
    """The one item that stands for table `table` when its hook can't run (`hook`
    None), can't name its file or its file can't be read: its file is `named`, the file
    the hook named, else the one the refusal `exc` names."""
    return {"name": table,
            "table_title": table if hook is None else hook.title,
            "table_line": None if hook is None else hook.line,
            "table_file": exc.file if named is None else named,
            "table_error": exc.problem, "table_fix": exc.fix}


def _config_json(module: str, found, schema) -> int:
    """`moxi config <module> show --json`: one JSON list, one object per live key.

    Each object holds the key's schema fields (`name`, `type`, `default`, `doc`,
    `values`, `read`, `env`, `needs`, `items`), its page fields, its `value` and its
    `source` (`default`, `file` or `env`), and its `install` mark. The page fields are
    `label`, `line`, `group`, `unit` and `elsewhere` (a string or null), `common` and
    `pick` (a bool, false when not given), `choices` (one `{value, words}` per value it
    names, in the enum's order, or null), `hurts` (`{when, says, confirm, stays}` or null)
    and `terminal` (`{on, off}` or null). A switch table also holds `switch_table: true`
    and `entries`, one `{name, value, source, named_by, install}` per entry in the file
    and per entry the module's units, wraps and questions name as a switch (see
    `_switch_names`). When the file cannot be read the output is one `{"error", "fix"}`
    object instead, and the exit 1.

    `install` is null unless the key is one of the module's install choices
    (`QUESTIONS`); then it is `{question, answered, suggested, settled}`: the question's
    text, whether a person answered it, whether a new install turns it on
    (`QUESTIONS_YES`), and whether it stands as the install settled it, with nobody's
    answer. A person answered a key that `questions.json` records without a settled
    value, one whose value differs from the settled one, and one with no record that the
    config file sets (`moxi._settle.unanswered`). A switch table's
    entry that is an install choice carries its own `install` the same way. The read
    records nothing, so a key set in the file stays unrecorded until an install or
    `moxi config set`, `unset` or `answer` records it.

    A module that declares tables in `CONFIG_TABLES` lists their rows after its own keys
    (`_table_items`), and exits 1 when a table's file can't be read; when its own config
    file can't be read, the error object holds them as `keys`.
    """
    import json

    from . import config

    tables, failed = ([], False)
    if found is not None and found.config_tables:
        tables, failed = _table_items(found)
    out: list = []
    if schema is not None:
        try:
            settings = config.load(module, schema)
        except config.ConfigError as exc:
            error = {"error": exc.problem, "fix": exc.fix}
            if found is not None and found.config_tables:
                error["keys"] = tables
            print(json.dumps(error, indent=2))
            return 1
        out = _keys_json(module, found, schema, settings)
    print(json.dumps(out + tables, indent=2))
    return 1 if failed else 0


def _keys_json(module: str, found, schema, settings) -> list[dict]:
    """The module's own live keys as `show --json` prints them."""
    from . import config

    marks = _install_marks(module, found)
    names: list = []
    out = []
    for key in schema.live():
        item = {field: _plain_json(getattr(key, field))
                for field in ("name", "type", "default", "doc", "values", "read", "env",
                              "needs", "items")}
        item.update(_page_json(key))
        item["value"] = _plain_json(settings[key.name])
        item["source"] = settings.source(key.name)
        item["install"] = marks.get(key.name)
        if config.is_switch_table(key):
            if not names:
                names.append(_switch_names(module, found))
            named, unavailable = names[0]
            item["switch_table"] = True
            item["entries"] = _switch_entries(key.name, settings, named,
                                              with_named=unavailable is None)
            for entry in item["entries"]:
                entry["install"] = marks.get(f"{key.name}.{entry['name']}")
            if unavailable is not None:
                item["declarations"] = "unavailable"
                item["reason"] = unavailable
        out.append(item)
    return out


def _install_marks(module: str, found) -> dict[str, dict]:
    """`show --json`'s `install` mark of each of the module's install choices, by key:
    `{question, answered, suggested, settled}`. Reads only; records nothing."""
    if found is None or not found.questions:
        return {}
    from . import _questions, _settle

    left = set(_settle.unanswered(module, found))
    entries = _questions.entries(module)
    return {key: {"question": text, "answered": key not in left,
                  "suggested": key in found.questions_yes,
                  "settled": (key in left
                              and _questions.settled_value(entries.get(key)) is not None)}
            for key, text in found.questions.items()}


def _page_json(key) -> dict:
    """Key `key`'s page fields as `show --json` prints them, each always present."""
    choices = None
    if key.choices is not None:
        choices = [{"value": value, "words": key.choices[value]}
                   for value in key.values if value in key.choices]
    return {"label": key.label, "line": key.line, "common": bool(key.common),
            "group": key.group, "unit": key.unit, "choices": choices,
            "pick": bool(key.pick), "hurts": _plain_json(key.hurts),
            "terminal": _plain_json(key.terminal), "elsewhere": key.elsewhere}


def _plain_json(value):
    from collections.abc import Mapping as _Mapping
    from pathlib import PurePath

    if isinstance(value, PurePath):
        return str(value)
    if isinstance(value, _Mapping):
        return {str(k): _plain_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain_json(v) for v in value]
    return value


def _switch_names(module: str, found) -> tuple[dict[str, list[str]], str | None]:
    """What names each switch of `module`: `{switch: ["daemon:<n>", "timer:<n>",
    "wrap:<ref>", "question"]}`, from its merged declarations (the read `plan` makes, with
    its time limit), its wraps and its `QUESTIONS`; and the reason when the declarations
    could not be read (None when they were), in which case the table is empty."""
    named: dict[str, list[str]] = {}
    if found is None:
        return named, None
    from . import units

    try:
        decl = units.declarations(module)
    except units.DeclarationError as exc:
        return {}, f"UNITS_FROM failed: {exc.text}"
    for kind, table in (("daemon", decl.daemons), ("timer", decl.timers)):
        for name, entry in table.items():
            if entry.get("switch"):
                named.setdefault(entry["switch"], []).append(f"{kind}:{name}")
    try:
        wrapped = units.wraps(module)
    except OSError:
        wrapped = {}
    for ref, wrap in sorted(wrapped.items()):
        named.setdefault(wrap.key, []).append(f"wrap:{ref}")
    for key in found.questions:
        named.setdefault(key, []).append("question")
    return named, None


def _switch_entries(table: str, settings, named: dict[str, list[str]],
                    *, with_named: bool) -> list[dict]:
    """A switch table's entries: each in the file, then each a switch names that the file
    lacks (false, from the default); by entry name."""
    in_file = {}
    if settings.source(table) == "file":
        in_file = dict(settings[table] or {})
    by_entry: dict[str, list[str]] = {}
    if with_named:
        for switch, by in named.items():
            head, dot, entry = switch.rpartition(".")
            if dot and head == table and entry:
                by_entry.setdefault(entry, []).extend(by)
    entries = []
    for entry in sorted(set(in_file) | set(by_entry)):
        there = entry in in_file
        entries.append({"name": entry, "value": bool(in_file[entry]) if there else False,
                        "source": "file" if there else "default",
                        "named_by": by_entry.get(entry, [])})
    return entries


def _last_set(records: list[dict], keys) -> dict[str, dict]:
    """The newest change of each key in `keys`, a switch table's entries counting as
    changes of their table. `records` is oldest first."""
    last: dict[str, dict] = {}
    for record in records:
        key = record.get("key")
        if isinstance(key, str):
            for name in (key, key.rpartition(".")[0]):
                if name in keys:
                    last[name] = record
    return last


def _record_answer(module: str, key: str) -> None:
    """Record `key` as answered by a person when it is one of `module`'s install choices,
    also where the change left its value as the install settled it."""
    from . import _questions, modules

    if module == names.HARNESS:
        return
    found = modules.load(module)
    if found.state == modules.PRESENT and key in found.questions:
        _questions.record(module, key)


def _config_change(op: str, argv: list[str]) -> int:
    """`moxi config set` and `moxi config unset`. A key that is one of the module's
    install choices is recorded as answered, in one held span with the change."""
    if op == "set":
        description = ("Set one key of a module's config file, or one row of a table "
                       "the module keeps in a file of its own (<table>.<row>, which the "
                       "module checks and writes). The value is read by the key's type; a "
                       "list or a table is one TOML value. --add and --remove change one "
                       "item of a list, and not a table's row.")
    else:
        description = ("Remove one key from a module's config file, or one row from a "
                       "table it keeps in a file of its own, so it reads its default.")
    parser = _parser(f"config {op}", description)
    parser.add_argument("module", help="the module, or moxi for the core's own settings")
    parser.add_argument("key", help="the setting's dotted name, or <table>.<row>")
    if op == "set":
        parser.add_argument("value", nargs="?", help="the new value")
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--add", metavar="VALUE", help="add one item to a list")
        group.add_argument("--remove", metavar="VALUE",
                           help="remove one item from a list")
    parser.add_argument("--by", default="cli", metavar="WHO",
                        help="who makes the change, for the history (default: cli)")
    _request_argument(parser)
    parser.add_argument("--json", action="store_true",
                        help="print one JSON object, {changed, problem, fix, units}, and "
                             "nothing else on stdout; the exit code is the same")
    args = parser.parse_args(argv)
    if op == "set":
        given = [v is not None for v in (args.value, args.add, args.remove)]
        if sum(given) != 1:
            parser.error("give exactly one of a value, --add VALUE or --remove VALUE")
        if args.add is not None:
            op, value = "add", args.add
        elif args.remove is not None:
            op, value = "remove", args.remove
        else:
            value = args.value
    else:
        value = None
    from . import config
    from ._settle import held
    from .units import unwritten_timers

    verb = "set" if op in ("add", "remove") else op
    table = config.table_of(args.module, args.key) is not None
    passed = _person_fence(args, verb, op, value, table=table)
    if not passed.go:
        return _fence_refused(args, verb, passed)
    if table:
        return _table_change(args, op, value, passed)
    _record_module_keys(args.module)
    try:
        with held():
            changed = config._change(args.module, args.key, op, value, by=args.by,
                                     text=True, base=passed.base)
            _record_answer(args.module, args.key)
    except config.ConfigError as exc:
        return _change_refused(args, exc, passed.request)
    if args.json:
        units: list[str] = []
        failed = op in ("set", "unset") and any(
            not a.ok for a in config.apply_units(args.module, args.key, say=units.append))
        if op in ("set", "unset"):
            units += unwritten_timers(args.module, args.key)
        _change_json(changed=changed, problem=None, fix=None, units=units)
        return 1 if failed else 0
    if not changed and op == "unset":
        print(f"{args.module}: {args.key} is not set in the file; nothing changed")
    elif not changed:
        print(f"{args.module}: {args.key} already holds that item; nothing changed")
    elif op in ("add", "remove"):
        done = "added" if op == "add" else "removed"
        print(f"{args.module}: {args.key}: one item {done} (by {args.by})")
    else:
        print(f"{args.module}: {args.key} {op} (by {args.by})")
    if op in ("set", "unset"):
        applied = config.apply_units(args.module, args.key)
        for line in unwritten_timers(args.module, args.key):
            print(line)
        if any(not a.ok for a in applied):
            return 1
    return 0


def _config_answer(argv: list[str]) -> int:
    """`moxi config answer`: set one of a module's install choices on or off, as `moxi
    config set` would, and record it in `questions.json` as answered. Both happen in one
    held span, the key set first, so an
    answer cut short between the two leaves the key set in the file, which counts as
    answered."""
    parser = _parser("config answer",
                     "Answer one of a module's install choices: set its key on or off, "
                     "as `moxi config set` does, and record it as answered, so the "
                     "Settings page shows it as answered. "
                     "A key that is not one of the module's install choices is "
                     "refused.")
    parser.add_argument("module", help="the module whose install choice it is")
    parser.add_argument("key", help="the choice's setting, as `moxi config <module> "
                                    "show --json` names it")
    parser.add_argument("answer", choices=("on", "off"), help="the answer")
    parser.add_argument("--by", default="cli", metavar="WHO",
                        help="who answers, for the history (default: cli)")
    _request_argument(parser)
    parser.add_argument("--json", action="store_true",
                        help="print one JSON object, {changed, problem, fix, units}, and "
                             "nothing else on stdout; the exit code is the same")
    args = parser.parse_args(argv)
    from . import _questions, config, modules
    from . import exit as codes
    from ._settle import held
    from .units import unwritten_timers

    value = "true" if args.answer == "on" else "false"
    refused = None
    found = None
    if not names.is_module_name(args.module):
        refused = f"{args.module!r} is not a module name"
    elif args.module != names.HARNESS:
        found = modules.load(args.module)
        if found.state != modules.PRESENT:
            refused = found.reason
    if refused is None and (found is None or args.key not in found.questions):
        refused = f"{args.key} is not one of {args.module}'s install choices"
    if refused is not None:
        if args.json:
            _change_json(changed=False, problem=refused, fix=None, units=[])
        else:
            _error(f"config answer {args.module} {args.key}: {refused}")
        return codes.REFUSED
    passed = _person_fence(args, "answer", "set", value, table=False)
    if not passed.go:
        return _fence_refused(args, "answer", passed)
    _record_module_keys(args.module)
    try:
        with held():
            changed = config._change(args.module, args.key, "set", value, by=args.by,
                                     text=True, base=passed.base)
            _questions.record(args.module, args.key)
    except config.ConfigError as exc:
        return _change_refused(args, exc, passed.request)
    if args.json:
        units: list[str] = []
        failed = any(not a.ok for a in config.apply_units(args.module, args.key,
                                                          say=units.append))
        units += unwritten_timers(args.module, args.key)
        _change_json(changed=changed, problem=None, fix=None, units=units)
        return 1 if failed else 0
    print(f"{args.module}: {args.key} answered {args.answer} (by {args.by})")
    applied = config.apply_units(args.module, args.key)
    for line in unwritten_timers(args.module, args.key):
        print(line)
    return 1 if any(not a.ok for a in applied) else 0


def _request_argument(parser) -> None:
    parser.add_argument("--request", metavar="ID",
                        help="make a change the operator approved, once: the request id "
                             "that asking for it printed")


def _person_fence(args, verb: str, op: str, value, *, table: bool):
    """Whether the change `args` names may be written now, as a `moxi._operator_change.Gate`:
    one that would turn one of the module's timers or daemons on is refused from a run
    that isn't the person's own (`moxi.units._turn_on`); one the module keeps for the
    operator (its `CONFIG_FENCE`, or a table hook's `person_only`) is judged and, from
    anyone else's run, asked or, with `--request`, written once over the file that was
    judged (`moxi._operator_change.gate`). A change the key refuses, or one that does
    neither, is left to the change itself."""
    from . import _operator_change
    from . import exit as codes
    from .units import _turn_on

    if not table and op in ("set", "unset"):
        refused = _turn_on.refusal(args.module, args.key, op, value)
        if refused is not None:
            return _operator_change.Gate(go=False, code=codes.REFUSED, text=refused)
    return _operator_change.gate(args.module, args.key, op, value,
                                 argv=_shown_command(args, verb, op, value),
                                 request=args.request)


def _shown_command(args, verb: str, op: str, value) -> list[str]:
    """The `moxi config` command `args` ran, as a refusal shows it to the operator and a
    request holds it: no `--json` or `--request`, an item as `--add=VALUE` or
    `--remove=VALUE`, and `--by=WHO` when it isn't the default."""
    argv = ["moxi", "config", verb, args.module, args.key]
    if verb == "answer":
        argv.append(args.answer)
    elif op in ("add", "remove"):
        argv.append(f"--{op}={value}")
    elif op == "set":
        argv.append(value)
    if args.by != "cli":
        argv.append(f"--by={args.by}")
    return argv


def _fence_refused(args, verb: str, passed) -> int:
    """Say the fence's refusal `passed` of `moxi config set`, `unset` or `answer`, and
    return its exit."""
    if args.json:
        _change_json(changed=False, problem=passed.text, fix=passed.fix, units=[])
    else:
        _error(f"config {verb} {args.module} {args.key}: {passed.text}")
    return passed.code


def _change_refused(args, exc, request: str | None = None) -> int:
    """Say the refusal `exc` of `moxi config set` or `unset`, and return its exit. A write
    that used the operator's yes of `request` gives it back first, and says so."""
    from . import _operator_change

    freed = _operator_change.release(request)
    if args.json:
        if freed:
            print(freed, file=sys.stderr)
        _change_json(changed=False, problem=_json_problem(exc, args.module, args.key),
                     fix=exc.fix, units=[])
    else:
        _error(str(exc))
        if freed:
            _error(freed)
    return exc.exit_code


def _table_change(args, op: str, value, passed) -> int:
    """`moxi config set` and `unset` of a row of a table the module declares
    (`moxi.config.change_table`), over the file the fence judged (`passed.base`): the same
    lines, exits and `--json` object as a config key's, then the module's warning lines,
    `warning: <line>` each, on stdout (on stderr with `--json`). A row applies no units."""
    from . import config

    try:
        changed, warnings = config.change_table(args.module, args.key, op, value,
                                                by=args.by, base=passed.base)
    except config.ConfigError as exc:
        return _change_refused(args, exc, passed.request)
    if args.json:
        for line in warnings:
            print(f"warning: {line}", file=sys.stderr)
        _change_json(changed=changed, problem=None, fix=None, units=[])
        return 0
    if not changed and op == "unset":
        print(f"{args.module}: {args.key} is not set in the file; nothing changed")
    elif not changed:
        print(f"{args.module}: {args.key} already holds that value; nothing changed")
    else:
        print(f"{args.module}: {args.key} {op} (by {args.by})")
    for line in warnings:
        print(f"warning: {line}")
    return 0


def _json_problem(exc, module: str, key: str) -> str:
    """`set --json`'s and `unset --json`'s `problem` for the refusal `exc` of a change of
    `module`'s `key`: its bare predicate when it is about that key's value; else the whole
    sentence, naming what it is about (the config file, another key in it, the module, or
    the module's settings schema)."""
    from . import config

    if not isinstance(exc, config.SchemaError) and exc.exit_code == 2 and exc.key == key:
        return exc.problem
    whole = str(exc).removesuffix(f"; fix: {exc.fix}")
    if isinstance(exc, config.SchemaError):
        return f"{module}'s settings schema cannot be read: {whole}"
    return whole


def _change_json(*, changed: bool, problem, fix, units: list[str]) -> None:
    """The one object `moxi config set --json` and `unset --json` print: whether the file
    changed, the refusal's `problem` and `fix` (null when there was none), and the lines
    applying the module's units said, then one for each timer the key switches that now
    reads on and whose unit is not written yet (`units`; empty when there is nothing to
    say)."""
    import json

    print(json.dumps({"changed": changed, "problem": problem, "fix": fix, "units": units}))


def config_template(module: str, schema) -> str:
    """The text `moxi config <module> init` writes: every live key commented out at its
    default, under its doc. Uncommenting every line gives a file that reads as the
    defaults."""
    lines = [f"# The config file of the Moxi module {module}.",
             "# Every key is shown commented out at its default. Uncomment a key to set it;",
             "# `moxi config " + module + "` shows what is in effect.", ""]
    groups: dict[str, list] = {}
    for key in schema.live():
        group, _, leaf = key.name.rpartition(".")
        groups.setdefault(group, []).append((leaf, key))
    order = sorted(groups, key=lambda g: (g != "", list(groups).index(g)))
    for group in order:
        if group:
            lines.append(f"# [{group}]")
        for leaf, key in groups[group]:
            notes = [f"read at {key.read}"]
            if key.values:
                notes.append("one of " + ", ".join(map(_toml_value, key.values)))
            if key.env:
                notes.append(f"env {key.env} overrides it")
            lines.append(f"# {key.doc} ({'; '.join(notes)})")
            lines.append(f"# {_toml_key(leaf)} = {_toml_value(key.default)}")
        lines.append("")
    return "\n".join(lines)


_BARE = re.compile(r"[A-Za-z0-9_-]+")


def _toml_key(key: str) -> str:
    return key if _BARE.fullmatch(key) else _toml_string(key)


def _toml_string(text: str) -> str:
    out = ['"']
    for ch in text:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _toml_value(value) -> str:
    """A TOML inline value for a schema default."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value:
            return "nan"
        if value in (float("inf"), float("-inf")):
            return "inf" if value > 0 else "-inf"
        return repr(value)
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        return "{ " + ", ".join(f"{_toml_key(str(k))} = {_toml_value(v)}"
                                for k, v in value.items()) + " }"
    raise TypeError(f"cannot write {value!r} as TOML")


# -- moxi check, install, help, version -----------------------------------------------------

#: What `moxi check` says: the contract check moved to the contributors' package.
CHECK_MOVED = """\
the module contract check moved out of moxi, to the contributors' package moxi-dev:
  moxi-dev check                        every check a change needs, from a checkout
                                        of the Moxi repository
  moxi-dev contract [--staged] [PATH]   the contract check alone, over one module's
                                        directory
"""


def _check(argv: list[str]) -> int:
    asked = bool(argv) and argv[0] in ("-h", "--help")
    (sys.stdout if asked else sys.stderr).write(f"moxi check: {CHECK_MOVED}")
    return 0 if asked else 2


# -- moxi paths ---------------------------------------------------------------------------

def _paths(argv: list[str]) -> int:
    parser = _parser("paths", "Where a module keeps its files: its five directories, its "
                              "config file and each store it declares. `moxi paths moxi` "
                              "gives the core's own, with the file that records the "
                              "environment your terminal runs with.")
    parser.add_argument("module")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    args = parser.parse_args(argv)
    module = args.module
    if not names.is_module_name(module):
        _error(f"{module!r} is not a module name")
        return 2
    try:
        info = _paths_of(module)
    except LookupError as exc:
        _error(str(exc))
        print(install_hint(module), file=sys.stderr)
        return 2
    if args.json:
        import json

        print(json.dumps(info, indent=2))
        return 0
    print(info["module"])
    for kind, path in info["directories"].items():
        print(f"  {kind:<12}{path}")
    print(f"  {'config file':<12}{info['config_file']}")
    if "terminal_record" in info:
        print(f"  {'terminal':<12}{info['terminal_record'] or 'nowhere'}")
    for note in info["notes"]:
        print(f"  {note}")
    if info["stores"]:
        print("stores")
    for store in info["stores"]:
        if store["exists"]:
            facts = f"{store['kind']}  {_size_text(store['size'])}  {store['mode']}"
        else:
            facts = f"{store['kind']}  " + ("not created yet" if store["lazy"] else "missing")
        print(f"  {store['name']}  {store['path']}  {facts}")
    return 0


def _paths_of(module: str) -> dict:
    """`moxi paths <module>` as one JSON-ready mapping. `LookupError` when the module is
    not installed here, or broken; `moxi` is the core, which declares no stores."""
    from . import paths

    if module == names.HARNESS:
        layout, stores = paths.core(), {}
    else:
        from . import modules

        found = modules.load(module)
        if found.state != modules.PRESENT:
            raise LookupError(found.reason)
        layout, stores = paths.Layout(module), found.stores
    store_dirs = {"data": layout.data_dir(), "state": layout.state_dir(),
                   "cache": layout.cache_dir(), "config": layout.config_dir(),
                   "runtime": layout.runtime_dir()}
    notes = [f"{kind} is read where it is, under a host folder; a later release of "
             "moxi moves it"
             for kind, root in (("state", layout.state_root()), ("cache", layout.cache_root()))
             if store_dirs[kind] != root / module]
    listed = []
    for name, entry in stores.items():
        path = store_dirs[entry["root"]] / entry["path"]
        listed.append({"name": name, "path": str(path), "root": entry["root"],
                       "kind": entry["kind"], "lazy": bool(entry.get("lazy", False)),
                       **_store_facts(path, entry["kind"])})
    info = {"module": module,
            "directories": {kind: str(path) for kind, path in store_dirs.items()},
            "config_file": str(layout.config_file()), "notes": notes, "stores": listed}
    if module == names.HARNESS:
        # The core's record of the terminal's environment, in the anchor no variable
        # moves; `None` with a note when the account can't be placed.
        try:
            info["terminal_record"] = str(paths.terminal_record())
        except paths.NoAnchor as exc:
            info["terminal_record"] = None
            notes.append(f"the terminal record has no place: {exc.cause}; {exc.step}")
    return info


def _store_facts(path, kind: str) -> dict:
    """Whether a store exists, its size in bytes (a directory's: every file under it) and
    its permission bits."""
    import stat

    try:
        st = os.stat(path)
    except FileNotFoundError:
        return {"exists": False, "size": None, "mode": None}
    size = st.st_size
    if kind == "dir" and stat.S_ISDIR(st.st_mode):
        size = 0
        for top, _, files in os.walk(path):
            for name in files:
                try:
                    size += os.lstat(os.path.join(top, name)).st_size
                except OSError:
                    pass
    return {"exists": True, "size": size, "mode": f"{stat.S_IMODE(st.st_mode):04o}"}


def _size_text(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    for unit in ("KB", "MB", "GB"):
        size /= 1024
        if size < 1024 or unit == "GB":
            break
    return f"{size:.1f} {unit}"


def _doctor(argv: list[str]) -> int:
    from .doctor import _run

    return _run.main(argv)


def _install(argv: list[str]) -> int:
    from . import install

    return install.main(argv)


def _uninstall(argv: list[str]) -> int:
    from . import uninstall

    return uninstall.main(argv)


def _run(argv: list[str]) -> int:
    from . import run

    return run.main(argv)


def _help(argv: list[str]) -> int:
    if not argv:
        sys.stdout.write(USAGE)
        return 0
    topic, rest = argv[0], argv[1:]
    if topic in ("help", "-h", "--help"):
        sys.stdout.write(USAGE)
        return 0
    verb = _VERBS.get(topic)
    if verb is not None:
        return _exit_code(verb, ["--help"])
    if topic in names.VERBS:
        return _not_yet(topic)
    return dispatch(topic, ["--help", *rest])


# -- moxi guide --------------------------------------------------------------------------

def _guide(argv: list[str]) -> int:
    """`moxi guide [NAME]`: the `GUIDE` module `NAME` announces, read from its
    announcement alone, so it prints while the module's own code can't be imported; with
    no `NAME`, the installed modules that have one. It only reads: like `help`, it skips
    the stray check and the terminal record (`_NO_STRAY_CHECK`)."""
    parser = _parser("guide", "Print the short guide an installed module writes: how to "
                              "do the common thing, what needs the person, and where the "
                              "rest is. With no NAME, list the modules that have one.")
    parser.add_argument("name", nargs="?", metavar="NAME", help="the module's name")
    args = parser.parse_args(argv)
    if args.name is None:
        return _guides_listed()
    name = args.name
    if name in names.VERBS:
        print(f"{name} is a command of moxi's, not a package; moxi help {name} shows it.",
              file=sys.stderr)
        return 2
    if not names.is_module_name(name):
        _error(f"{name!r} is neither a moxi command nor a module name")
        return 2
    from . import modules

    found = modules.announced(name)
    if found.state != modules.PRESENT:
        _error(found.reason)
        print(install_hint(name), file=sys.stderr)
        if found.state == modules.ABSENT:
            note = _stray_note(name)
            if note:
                print(note, file=sys.stderr)
        return 2
    if found.guide:
        sys.stdout.write(found.guide if found.guide.endswith("\n") else found.guide + "\n")
        return 0
    if found.summary:
        print(found.summary)
    if found.cli is None:
        print(f"{name} has no guide and no command of its own; other packages call it.")
    else:
        print(f"{name} has no guide; moxi help {name} lists its commands.")
    return 0


def _guides_listed() -> int:
    """`moxi guide` alone: each installed module with a guide and its few words, then how
    to print one; with none, that and `moxi modules`."""
    from . import modules

    rows = []
    for name in sorted({entry.name for entry in modules.installed()}):
        found = modules.announced(name)
        if found.state == modules.PRESENT and found.guide:
            rows.append((name, found.short_summary or found.summary))
    if not rows:
        print("No installed package has a guide. moxi modules lists the installed ones.")
        return 0
    print("Packages with a guide:")
    width = max(len(name) for name, _ in rows)
    for name, words in rows:
        print(f"  {name:<{width}}  {words}".rstrip())
    print("Print one: moxi guide NAME")
    return 0


def _version_of(dist: str) -> str | None:
    found = _distribution(dist)
    return found.version if found is not None else None


def _version(argv: list[str]) -> int:
    parser = _parser("version", "The versions of moxi and the modules it sees.")
    parser.parse_args(argv)
    from . import modules

    print(f"moxi {_version_of('moxi') or 'unknown'}")
    for entry in modules.installed():
        print(f"{entry.name} {entry.version} ({entry.distribution})")
    for line in _source_lines():
        print(line)
    return 0


def _source_lines() -> list[str]:
    """`moxi version`'s lines for this environment's source record (`moxi.source`), one
    per source: `source <branch> <commit> (level)` or `(behind by N)`; none with no
    record."""
    from . import source

    try:
        record = source.read()
    except source.SourceError as exc:
        return [f"source: {exc}"]
    if record is None:
        return []
    lines = []
    for held in record["sources"]:
        head = f"source {held['branch']} {held['commit'][:9]}"
        if record["state"] != source.DONE:
            state = ("an update is running" if record["state"] == source.UPDATING
                     else "an update didn't finish")
            lines.append(f"{head} ({state})")
            continue
        try:
            far = source.behind_of(held)
        except source.GitError as exc:
            lines.append(f"{head} (can't read {held['repo']}: {exc})")
            continue
        lines.append(f"{head} (behind by {far.count})" if far.count else f"{head} (level)")
    return lines


_VERBS = {
    "modules": _modules,
    "install": _install,
    "uninstall": _uninstall,
    "shortcut": _shortcut,
    "config": _config,
    "paths": _paths,
    "doctor": _doctor,
    "check": _check,
    "guide": _guide,
    "help": _help,
    "version": _version,
    "run": _run,
}


__all__ = ["main", "dispatch", "install_hint", "describe", "speakers_of", "users_of",
           "required_modules", "extra_installed", "normalize", "shortcut_text",
           "config_template", "SHORTCUT_MARKER", "CMD_SHORTCUT_MARKER"]
