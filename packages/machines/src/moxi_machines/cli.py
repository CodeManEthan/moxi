"""`moxi machines`: the record of your machines, from the command line.

    moxi machines list [--role ROLE] [--start-line]
    moxi machines show NAME
    moxi machines add NAME [--reach ssh|none] [--host HOST] [--ssh WORD]...
                           [--connect-timeout-s N] [--moxi COMMAND] [--os OS]
                           [--shell SHELL] [--path-form FORM] [--role ROLE]... [--no-check]
    moxi machines set NAME [the same field flags] [--no-roles]
    moxi machines remove NAME
    moxi machines check [NAME]...
    moxi machines watch [--dry-run]

`add` asks a machine reached by ssh for its system and shell first, unless `--no-check`;
`check` asks each named machine, or every one, and writes nothing. `watch` runs one pass
of the watch timer by hand (`moxi_machines.watch`): it asks each machine holding a role of
`watch.roles`, records what it found and tells the queue owner of a drop or a return;
`--dry-run` asks the machines and prints what it would record and tell, writing nothing. A write prints the
machine as it now stands (`remove` prints it as it was). Every verb takes `--json`, which
prints the read API's field names instead. Warnings and notes go to stderr. `list
--start-line` prints exactly the line a session started here reads, or nothing: what a
lead pastes into the brief of a worker that turns doesn't reach.

A refusal prints its reason and the command that fixes it to stderr, and exits 1 (an
error: the record can't be read, or `check` found a machine that doesn't answer or
differs from the record), 2 (asked wrongly), 3 (refused: a name taken or unknown, or `add`
with no `--os` for a machine that doesn't answer) or 75 (the config file stayed locked,
or another watch pass is running; try again).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence

from moxi import exit as codes

from . import acts, probe, record, watch
from .acts import ConfigError, MachinesError

_PARSERS: dict[str, argparse.ArgumentParser] = {}
#: How usage lines show a machine's name.
NAME_METAVAR = "NAME"


def _timeout_s(text: str) -> float:
    """Parse `--connect-timeout-s` to the same bound the record holds: every accepted value
    runs in `moxi machines check` and round-trips in TOML."""
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("is not a number of seconds") from None
    if not math.isfinite(value) or value <= 0 or value > record.TIMEOUT_MAX_S:
        raise argparse.ArgumentTypeError(
            f"must be above 0 and at most {record.TIMEOUT_MAX_S}")
    return int(value) if value.is_integer() else value


def _word(text: str) -> str:
    if not text:
        raise argparse.ArgumentTypeError("is empty")
    return text


def _fields(p: argparse.ArgumentParser) -> None:
    """The field flags `add` and `set` share."""
    p.add_argument("--reach", choices=record.REACHES,
                   help="how Moxi reaches it from here: ssh, or none")
    p.add_argument("--host", type=_word, metavar="HOST",
                   help="its ssh destination: a Host of your ssh config, or user@host")
    p.add_argument("--ssh", action="append", type=_word, metavar="WORD",
                   help="a word of the command that runs the ssh client here, once per "
                        "word (replaces the list)")
    p.add_argument("--connect-timeout-s", type=_timeout_s, metavar="N",
                   help="how long reaching it may take, in seconds "
                        f"(above 0, at most {record.TIMEOUT_MAX_S})")
    p.add_argument("--moxi", type=_word, metavar="COMMAND",
                   help="the command line that runs Moxi there")
    p.add_argument("--os", choices=record.SYSTEMS, help="its system")
    p.add_argument("--shell", choices=record.SHELLS,
                   help="the shell an ssh session lands in there")
    p.add_argument("--path-form", choices=record.PATH_FORMS,
                   help="Windows only: how paths are written there")
    p.add_argument("--role", action="append", metavar="ROLE",
                   help="what it is for, once per role, such as test (replaces the list)")


def _parser(prog: str) -> argparse.ArgumentParser:
    """The parser, built once per `prog`."""
    if prog in _PARSERS:
        return _PARSERS[prog]
    parser = argparse.ArgumentParser(
        prog=prog, description="Your machines: how Moxi reaches each from here, its system "
                               "and what it is for.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    def verb(name: str, help_text: str) -> argparse.ArgumentParser:
        p = verbs.add_parser(name, help=help_text,
                             description=help_text[0].upper() + help_text[1:] + ".")
        p.add_argument("--json", action="store_true", help="print JSON")
        return p

    p = verb("list", "list every machine, in the record's order")
    p.add_argument("--role", metavar="ROLE", help="only machines with this role")
    p.add_argument("--start-line", action="store_true",
                   help="print the line a session started here reads, or nothing")

    p = verb("show", "show one machine, every field, each default marked")
    p.add_argument("name", metavar=NAME_METAVAR)

    p = verb("add", "add a machine; one reached by ssh is asked for its system and shell")
    p.add_argument("name", metavar=NAME_METAVAR)
    _fields(p)
    p.add_argument("--no-check", action="store_true",
                   help="ask the machine nothing (then --os is needed)")

    p = verb("set", "change a machine's fields; a flag left out keeps its field")
    p.add_argument("name", metavar=NAME_METAVAR)
    _fields(p)
    p.add_argument("--no-roles", action="store_true", help="empty its roles")

    p = verb("remove", "take a machine out of the record")
    p.add_argument("name", metavar=NAME_METAVAR)

    p = verb("check", "ask each named machine, or every one, whether it answers")
    p.add_argument("names", nargs="*", metavar=NAME_METAVAR)

    p = verb("watch", "run one pass of the watch: ask each machine holding a watched role, "
                      "and tell the queue owner of a drop or a return")
    p.add_argument("--dry-run", action="store_true",
                   help="ask the machines and print what would be recorded and told; write "
                        "and send nothing")

    _PARSERS[prog] = parser
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi machines") -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    out = sys.stdout
    name = f"{prog} {args.verb}"
    try:
        return _VERBS[args.verb](args, out)
    except MachinesError as exc:
        _refusal(name, exc.reason, exc.fix)
        return exc.exit_code
    except ConfigError as exc:
        where = exc.file or "config"
        if exc.key:
            where += f": key {exc.key!r}"
        _refusal(name, f"{where}: {exc.problem}", exc.fix)
        return exc.exit_code


def _refusal(name: str, reason: str, fix: str | None) -> None:
    print(f"{name}: {reason}", file=sys.stderr)
    if fix:
        print(f"  fix: {fix}", file=sys.stderr)


# --- the verbs ------------------------------------------------------------------------------

def _given(args) -> dict:
    """The field flags given, as `acts` takes them."""
    given = {}
    for flag, key in (("host", "host"), ("ssh", "ssh"),
                      ("connect_timeout_s", "connect_timeout_s"), ("moxi", "moxi"),
                      ("os", "os_name"), ("shell", "shell"), ("path_form", "path_form"),
                      ("role", "roles")):
        value = getattr(args, flag)
        if value is not None:
            given[key] = value
    if getattr(args, "no_roles", False):
        if "roles" in given:
            raise MachinesError("--role and --no-roles both say what its roles are",
                                "give one of them", exit_code=codes.USAGE)
        given["roles"] = []
    return given


def _list(args, out) -> int:
    if args.start_line:
        if args.role is not None:
            raise MachinesError("--start-line prints the whole line; it takes no --role",
                                "leave out --role", exit_code=codes.USAGE)
        from . import start

        line = start.text(acts.named(()))
        if args.json:
            print(json.dumps({"start_line": line}), file=out)
        elif line is not None:
            print(line, file=out)
        return codes.OK
    machines = acts.named(())
    if args.role is not None:
        machines = [m for m in machines if args.role in m.roles]
    if args.json:
        print(json.dumps([m.as_dict() for m in machines], indent=2), file=out)
        return codes.OK
    if not machines:
        print("no machines recorded; moxi machines add NAME adds one" if args.role is None
              else f"no machine has the role {args.role}", file=out)
        return codes.OK
    rows = [(m.name, probe.SYSTEM_NAMES[m.os], probe.SHELL_NAMES.get(m.shell, "-"),
             ",".join(m.roles) or "-",
             record.command_line(m) or "not reached from here") for m in machines]
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=False))
              + "  " + row[4], file=out)
    return codes.OK


def _show(args, out) -> int:
    [machine] = acts.named((args.name,))
    _print(machine, as_json=args.json, out=out)
    return codes.OK


def _add(args, out) -> int:
    added = acts.add(args.name, reach=args.reach, ask=not args.no_check, **_given(args))
    for note in added.notes:
        print(f"note: {note}", file=sys.stderr)
    for warning in added.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.json:
        extra = {key: value for key, value in (("warnings", added.warnings),
                                               ("notes", added.notes)) if value}
        print(json.dumps({**added.machine.as_dict(), **extra}, indent=2), file=out)
    else:
        _print(added.machine, as_json=False, out=out)
    return codes.OK


def _set(args, out) -> int:
    machine = acts.set_fields(args.name, reach=args.reach, **_given(args))
    _print(machine, as_json=args.json, out=out)
    return codes.OK


def _remove(args, out) -> int:
    machine = acts.remove(args.name)
    if args.json:
        print(json.dumps(machine.as_dict(), indent=2), file=out)
    else:
        print(f"removed machine {machine.name}, which was:", file=out)
        _print(machine, as_json=False, out=out)
    return codes.OK


def _check(args, out) -> int:
    machines = acts.named(args.names)
    if not machines:
        if args.json:
            print("[]", file=out)
        else:
            print("no machines recorded; moxi machines add NAME adds one", file=out)
        return codes.OK
    by_name = {m.name: m for m in machines}

    def on_checked(checked: probe.Checked) -> None:
        if not args.json:
            print(probe.line(by_name[checked.name], checked), file=out, flush=True)

    results = probe.check_many(machines, on_checked=on_checked)
    if args.json:
        print(json.dumps([r.as_dict() for r in results], indent=2), file=out)
    return codes.OK if all(r.ok for r in results) else codes.ERROR


def _watch(args, out) -> int:
    def say(text: str) -> None:
        print(text, file=sys.stderr if args.json else out, flush=True)

    try:
        found = watch.run(dry_run=args.dry_run, say=say)
    except watch.WatchBusy as exc:
        raise MachinesError(str(exc), "wait for it to end, then run this again",
                            exit_code=exc.exit_code) from None
    if args.json:
        print(json.dumps([entry.as_dict() for entry in found.seen], indent=2), file=out)
        return codes.OK
    if not found.seen:
        roles = ", ".join(found.roles) or "none"
        print(f"no machine reached by ssh holds a watched role (watch.roles: {roles})",
              file=out)
    for entry in found.seen:
        print(watch.line(entry), file=out)
    return codes.OK


_VERBS = {"add": _add, "check": _check, "list": _list, "remove": _remove, "set": _set,
          "show": _show, "watch": _watch}


# --- printing -------------------------------------------------------------------------------

def _print(machine: record.Machine, *, as_json: bool, out) -> None:
    if as_json:
        print(json.dumps(machine.as_dict(), indent=2), file=out)
        return
    print(machine.name, file=out)
    for key in record.MACHINE_KEYS:
        value = getattr(machine, key)
        if value is None:
            continue
        if isinstance(value, tuple):
            value = (record.words_line(value) if key == "ssh"
                     else ", ".join(value) or "none")
        mark = "  (default)" if key in machine.defaults else ""
        print(f"  {key:<17} {value}{mark}", file=out)


__all__ = ["main"]
