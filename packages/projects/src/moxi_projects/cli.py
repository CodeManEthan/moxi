"""`moxi projects`: the list of named places, from the command line.

    moxi projects add KEY [--root DIR] [--create] [--kind KIND] [--lead NAME]
                          [--notes-root DIR] [--dir NAME=PATH]...
    moxi projects set KEY [--root DIR] [--kind KIND] [--lead NAME | --no-lead]
                          [--notes-root DIR | --no-notes-root]
                          [--dir NAME=PATH]... [--no-dir NAME]...
    moxi projects remove KEY
    moxi projects promote SLUG KEY [--kind KIND] [--root DIR] [--create]
    moxi projects list [--kind KIND]
    moxi projects show KEY
    moxi projects find [PATH]
    moxi projects kinds
    moxi projects agents add KEY NAME
    moxi projects agents remove KEY NAME

A write prints the project as it now stands (remove prints it as it was). `promote` makes
notes' inbox one-off SLUG project KEY, a topic by default, and moves its folder to the
project's notes folder; it needs notes installed. `find` prints the key of the project
PATH (default: the working directory) is in, or nothing. `show` also prints `github`, the
GitHub repo (`owner/name`) the `origin` remote of the root's own git repository names,
asked of git each time (`none` when it names none). Every verb takes `--json`, which
prints the read API's field names instead; `find --json` prints the project or `null`,
and `show --json` carries `github` too, a string or `null`.

`--root` and `--notes-root` paths on the command line are made absolute: `~` expanded,
relative ones against the working directory; an empty path is a usage error. `--dir
NAME=PATH` takes an absolute path (`~` expanded), stored as given. Notes that
refuse nothing (a root that doesn't exist yet, what `--create` made, what `promote`
moved) go to stderr. So does a warning: an `add` or `promote` goes ahead past a
contribution that won't load, unless the kind may be its own, and says on one line which
it skipped and the fix; with `--json` the project also carries it, as `warnings`.

`remove` also takes the project's entry out of projects' setting `packages.left_out_by_project` and
tells the modules that keep something under the project's key. Where one of them can't
let go, the project is removed all the same, and a `warning:` line on stderr names what
stays and the command that clears it; with `--json` the project carries those lines as
`warnings`.

Once the row is written, `add` puts the questions other modules offer about the new
project (publishing, say, offers to keep a git repository's history publishable). Run
with a terminal on both stdin and stdout and without `--json`, it asks each one, its
suggestion the default answer; a question a module's setting already answers is not
asked. Otherwise it asks nothing, turns nothing on, and prints to stderr one `not asked:`
line per question naming the command that sets it later; with `--json` the project
carries those lines as `asked`, and the answers acted on as `answered`, each only when
there is one. An answer that fails leaves the project added: a warning names the
failure and the command to run.

A refusal prints its reason and the command that fixes it to stderr, and exits 1 (an
error), 2 (usage), 3 (refused) or 75 (the store stayed locked; try again).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence

from moxi import exit as codes
from moxi import times

from . import acts, api, origin
from .api import DEFAULT_KIND, Kinds, Project, ProjectsError, Question
from .errors import Usage
from .rules import absolutize, check_dir_name, expand_dir_path

_PARSERS: dict[str, argparse.ArgumentParser] = {}


def _dir_text(text: str) -> str:
    """A directory as typed; empty is a usage error, not the working directory."""
    if not text:
        raise argparse.ArgumentTypeError("is empty; name a directory")
    return text


def _dir_pair(text: str) -> tuple[str, str]:
    """A `NAME=PATH` pair as typed; missing `=`, empty name or empty path is usage."""
    if "=" not in text:
        raise argparse.ArgumentTypeError("must be NAME=PATH")
    name, path = text.split("=", 1)
    if not name:
        raise argparse.ArgumentTypeError("is missing the name before '='; write NAME=PATH")
    if not path:
        raise argparse.ArgumentTypeError("is empty after '='; name a directory")
    return name, path


def _dir_name_text(text: str) -> str:
    """A directory entry name as typed; empty is a usage error."""
    if not text:
        raise argparse.ArgumentTypeError("is empty; give a directory name")
    return text


def _parser(prog: str) -> argparse.ArgumentParser:
    """The parser, built once per `prog`."""
    if prog in _PARSERS:
        return _PARSERS[prog]
    parser = argparse.ArgumentParser(
        prog=prog, description="Moxi's list of named places: projects, their roots, "
                               "kinds and agents.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    def verb(name: str, help_text: str) -> argparse.ArgumentParser:
        p = verbs.add_parser(name, help=help_text, description=help_text[0].upper() + help_text[1:] + ".")
        p.add_argument("--json", action="store_true", help="print JSON")
        return p

    p = verb("add", "add a project")
    p.add_argument("key", metavar="KEY")
    p.add_argument("--root", metavar="DIR", type=_dir_text,
                   help="its directory (needed unless an installed module supplies it)")
    p.add_argument("--create", action="store_true",
                   help="make the root first (for most kinds, a directory and git init)")
    p.add_argument("--kind", default=DEFAULT_KIND, metavar="KIND",
                   help=f"its kind (default: {DEFAULT_KIND}; `kinds` lists them)")
    p.add_argument("--lead", metavar="NAME", help="its lead agent")
    p.add_argument("--notes-root", metavar="DIR", type=_dir_text,
                   help="its notes directory (only while notes is installed)")
    p.add_argument("--dir", action="append", metavar="NAME=PATH", type=_dir_pair,
                   help="a named directory for this project (repeatable; PATH is absolute)")

    p = verb("set", "change a project's fields")
    p.add_argument("key", metavar="KEY")
    p.add_argument("--root", metavar="DIR", type=_dir_text, help="a new directory")
    p.add_argument("--kind", metavar="KIND", help="a new kind")
    lead = p.add_mutually_exclusive_group()
    lead.add_argument("--lead", metavar="NAME", help="a new lead agent")
    lead.add_argument("--no-lead", action="store_true", help="clear the lead")
    notes = p.add_mutually_exclusive_group()
    notes.add_argument("--notes-root", metavar="DIR", type=_dir_text,
                       help="a new notes directory (only while notes is installed)")
    notes.add_argument("--no-notes-root", action="store_true", help="clear the notes root")
    p.add_argument("--dir", action="append", metavar="NAME=PATH", type=_dir_pair,
                   help="set a named directory (repeatable; PATH is absolute)")
    p.add_argument("--no-dir", action="append", metavar="NAME", type=_dir_name_text,
                   help="clear a named directory (repeatable)")

    p = verb("remove", "remove a project")
    p.add_argument("key", metavar="KEY")

    p = verb("promote", "make an inbox one-off of notes' a project, moving its folder to "
                        "the project's notes folder")
    p.add_argument("slug", metavar="SLUG", help="the one-off (`moxi notes inbox list`)")
    p.add_argument("key", metavar="KEY")
    p.add_argument("--kind", default=acts.TOPIC, metavar="KIND",
                   help=f"its kind (default: {acts.TOPIC}, whose folder is the one-off)")
    p.add_argument("--root", metavar="DIR", type=_dir_text,
                   help="its directory (needed for any kind but a topic)")
    p.add_argument("--create", action="store_true",
                   help="make the root first (not for a topic)")

    p = verb("list", "list every project, by key")
    p.add_argument("--kind", metavar="KIND", help="only projects of this kind")

    p = verb("show", "show one project with its agents")
    p.add_argument("key", metavar="KEY")

    p = verb("find", "print the project a directory is in")
    p.add_argument("path", nargs="?", metavar="PATH",
                   help="the directory (default: the working directory)")

    verb("kinds", "list the kinds, built in and contributed, and any contribution that "
                  "won't load")

    agents = verbs.add_parser("agents", help="add or remove a project's associated agents",
                              description="Add or remove a project's associated agents. "
                                          "The lead is set with `set --lead`.")
    pair = agents.add_subparsers(dest="action", metavar="ACTION")
    pair.required = True
    for action, action_help in (("add", "add an associated agent"),
                         ("remove", "remove an associated agent")):
        p = pair.add_parser(action, help=action_help, description=action_help[0].upper() + action_help[1:] + ".")
        p.add_argument("key", metavar="KEY")
        p.add_argument("name", metavar="NAME")
        p.add_argument("--json", action="store_true", help="print JSON")

    _PARSERS[prog] = parser
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi projects") -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    out = sys.stdout
    try:
        return _VERBS[args.verb](args, out)
    except ProjectsError as exc:
        name = f"{prog} {args.verb}" + (f" {args.action}" if args.verb == "agents" else "")
        print(f"{name}: {exc.reason}", file=sys.stderr)
        if exc.fix and exc.fix != exc.reason:
            print(f"  fix: {exc.fix}", file=sys.stderr)
        return exc.exit_code


# --- the verbs ------------------------------------------------------------------------------

def _path(text: str | None) -> str | None:
    return None if text is None else absolutize(text)


def _parse_dirs(pairs: Sequence[tuple[str, str]] | None,
                cleared: Sequence[str] | None = None) -> dict[str, str | None] | None:
    """Turn `--dir NAME=PATH` pairs and `--no-dir NAME` names into a `dirs` mapping,
    checking each name and requiring each PATH to be absolute (`~` expanded)."""
    out: dict[str, str | None] = {}
    for raw_name, raw_path in pairs or ():
        name = check_dir_name(raw_name)
        if name in out:
            raise Usage(f"--dir {name} was given twice",
                        f"pass --dir {name}=PATH once")
        out[name] = expand_dir_path(raw_path, name)
    for raw_name in cleared or ():
        name = check_dir_name(raw_name)
        if name in out and out[name] is not None:
            raise Usage(f"--dir {name} and --no-dir {name} cannot both be given",
                        f"pass either --dir {name}=PATH or --no-dir {name}")
        out[name] = None
    return out or None


def _add(args, out) -> int:
    dirs = _parse_dirs(args.dir)
    added = acts.add(args.key, root=_path(args.root), kind=args.kind, lead=args.lead,
                     notes_root=_path(args.notes_root), dirs=dirs, create=args.create,
                     ask=_terminal_asker(out, as_json=args.json))
    _print_written(added, as_json=args.json, out=out)
    return codes.OK


def _terminal_asker(out, *, as_json: bool) -> _Asker | None:
    if not as_json and _is_terminal(sys.stdin) and _is_terminal(out):
        return _Asker(sys.stdin, out)
    return None


def _is_terminal(stream) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError, OSError):
        return False


class _Asker:
    """Asks a question on the terminal: its suggestion is the default, an answer not
    among its choices asks again, and an end of input (or Ctrl-C) stops the asking, so
    that question and every later one goes unanswered."""

    def __init__(self, stdin, out):
        self.stdin = stdin
        self.out = out
        self.stopped = False

    def __call__(self, q: Question) -> str | None:
        if self.stopped:
            return None
        shown = f" [{'/'.join(q.choices)}]" if q.choices else ""
        default = f" ({q.suggested})" if q.suggested is not None else ""
        while True:
            print(f"{q.module}: {q.text}{shown}{default} ", end="", file=self.out,
                  flush=True)
            try:
                line = self.stdin.readline()
            except KeyboardInterrupt:
                line = ""
            if not line:
                print(file=self.out)
                self.stopped = True
                return None
            text = line.strip()
            if not text:
                if q.suggested is not None:
                    return q.suggested
                if not q.choices:
                    return ""
            elif not q.choices or any(c.casefold() == text.casefold() for c in q.choices):
                return text
            print(f"  answer {' or '.join(q.choices)}", file=self.out)


def _set(args, out) -> int:
    changes: dict[str, object] = {}
    if args.root is not None:
        changes["root"] = _path(args.root)
    if args.kind is not None:
        changes["kind"] = args.kind
    if args.lead is not None:
        changes["lead"] = args.lead
    elif args.no_lead:
        changes["lead"] = None
    if args.notes_root is not None:
        changes["notes_root"] = _path(args.notes_root)
    elif args.no_notes_root:
        changes["notes_root"] = None
    dirs = _parse_dirs(args.dir, args.no_dir)
    if dirs is not None:
        changes["dirs"] = dirs
    written = acts.set_fields(args.key, ask=_terminal_asker(out, as_json=args.json), **changes)
    _print_written(written, as_json=args.json, out=out)
    return codes.OK


def _remove(args, out) -> int:
    warnings: list[str] = []
    project = acts.remove(args.key, say=warnings.append)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.json:
        extra = {"warnings": warnings} if warnings else {}
        print(json.dumps({**project.as_dict(), **extra}, indent=2), file=out)
    else:
        print(f"removed project {project.key} (root {project.root})", file=out)
    return codes.OK


def _promote(args, out) -> int:
    added = acts.promote(args.slug, args.key, kind=args.kind, root=_path(args.root),
                         create=args.create)
    _print_written(added, as_json=args.json, out=out)
    return codes.OK


def _list(args, out) -> int:
    projects = api.list_projects(args.kind)
    if args.json:
        print(json.dumps([p.as_dict() for p in projects], indent=2), file=out)
        return codes.OK
    if not projects:
        if args.kind is None:
            print("no projects yet; `moxi projects add KEY --root DIR` adds one", file=out)
        else:
            print(f"no projects of kind {args.kind}", file=out)
        return codes.OK
    width = max(len(p.key) for p in projects)
    kinds = max(len(p.kind) for p in projects)
    for p in projects:
        print(f"{p.key:<{width}}  {p.kind:<{kinds}}  {p.root}", file=out)
    return codes.OK


def _show(args, out) -> int:
    project = api.get(args.key)
    _print(project, as_json=args.json, out=out,
           extra={"github": origin.github_of(project.root)})
    return codes.OK


def _find(args, out) -> int:
    path = _path(args.path) if args.path is not None else os.getcwd()
    project = api.for_path(path)
    if args.json:
        print(json.dumps(None if project is None else project.as_dict(), indent=2),
              file=out)
    elif project is not None:
        print(project.key, file=out)
    return codes.OK


def _kinds(args, out) -> int:
    found = api.kinds()
    if args.json:
        print(json.dumps(_kinds_dict(found), indent=2), file=out)
        return codes.OK
    width = max((len(k.name) for k in found.found), default=0)
    module = max((len(k.module) for k in found.found), default=0)
    for k in found.found:
        print(f"{k.name:<{width}}  {k.module:<{module}}  {k.mint:<6}  {k.doc}", file=out)
    if found.broken:
        print("\ncan't be used:", file=out)
        for name, reason in found.broken:
            print(f"  {name}: {reason}", file=out)
    return codes.OK


def _agents(args, out) -> int:
    act = acts.add_agent if args.action == "add" else acts.remove_agent
    _print(act(args.key, args.name), as_json=args.json, out=out)
    return codes.OK


_VERBS = {"add": _add, "set": _set, "remove": _remove, "promote": _promote, "list": _list,
          "show": _show, "find": _find, "kinds": _kinds, "agents": _agents}


# --- printing -------------------------------------------------------------------------------

def _kinds_dict(found: Kinds) -> dict:
    return {"found": [{"name": k.name, "doc": k.doc, "module": k.module, "mint": k.mint}
                      for k in found.found],
            "broken": [{"module": module, "reason": reason}
                       for module, reason in found.broken]}


def _print_written(written: acts.Written, *, as_json: bool, out) -> None:
    """The notes, warnings and questions not asked on stderr, then the project. With
    `as_json`, the project's JSON also carries `warnings`, `asked` and `answered`, each
    present only when there is one."""
    for note in written.notes:
        print(f"note: {note}", file=sys.stderr)
    for warning in written.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for line in written.asked:
        print(f"not asked: {line}", file=sys.stderr)
    if as_json:
        extra = {name: value for name, value in (("warnings", written.warnings),
                                                 ("asked", written.asked),
                                                 ("answered", written.answered)) if value}
        print(json.dumps({**written.project.as_dict(), **extra}, indent=2), file=out)
        return
    _print(written.project, as_json=as_json, out=out)


def _print(project: Project, *, as_json: bool, out,
           extra: Mapping[str, str | None] | None = None) -> None:
    """The project's rows, or with `as_json` its read API dict; `extra`'s fields, worked
    out apart from the store (`show`'s `github`), follow `kind`, `none` for a None."""
    extra = extra or {}
    if as_json:
        print(json.dumps({**project.as_dict(), **extra}, indent=2), file=out)
        return
    lines = [("root", project.root), ("kind", project.kind),
             *((label, value or "none") for label, value in extra.items()),
             ("lead", project.lead or "none"),
             ("associated", " ".join(project.associated) or "none")]
    if project.notes_root is not None:
        lines.append(("notes root", project.notes_root))
    for name, dir_path in project.dirs.items():
        lines.append((f"dir {name}", dir_path))
    lines.append(("created", times.moment(project.created)))
    width = max(11, *(len(label) for label, _value in lines))
    print(project.key, file=out)
    for label, value in lines:
        print(f"  {label:<{width}} {value}", file=out)


__all__ = ["main"]
