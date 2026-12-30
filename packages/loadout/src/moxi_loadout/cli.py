"""`moxi loadout`: your skills, agents and settings, placed for each harness.

    moxi loadout install [--user] [--project P]... [--replace ID]... [--accept-diff]
                         [--dry-run] [--json]
    moxi loadout status [--user] [--project P]... [--json]
    moxi loadout add KIND NAME [--user | --project P] [--harness H]... [--json]
    moxi loadout remove KIND NAME [--user | --project P] [--json]
    moxi loadout enable|disable ID [--user | --project P] [--json]
    moxi loadout copy-back ID [--user | --project P] [--json]
    moxi loadout list [--json]
    moxi loadout take PATH [--user | --project P] [--json]
    moxi loadout move-aside PATH [--json]
    moxi loadout global show [--diff] | global mode MODE | global remove
    moxi loadout push [--json]

`install` takes over the module skills you said yes to, plans the whole manifest and
applies the steps in scope (all of them without a flag). `--replace` takes a path or an id,
`<kind>:<name>@<harness>`. No write of loadout's destroys bytes it can't show it wrote:
whatever a write goes over that isn't loadout's (what `--replace` replaces, an edited copy
a removal takes away) is kept under the core's `displaced/` folder first, until you delete
it, and the run names each copy with the command that puts it back (`BACK`). A skill or
agent in the way whose contents differ from what would be placed is asked about at a
terminal, refused without one, and replaced without a question with `--accept-diff`.
`status` prints one line per item that is not `ok` or is `ok` with a reason (Grok's own
line hides it, say), then, under `not loadout's:`, each entry of a harness folder loadout
places into that no placement holds (a stray), then notes, then a count. `take` copies a stray into the loadout folder as a source, lists it
(in its own section unless one is named) and installs it, its bytes kept under
`displaced/` first; `move-aside` moves a stray under `displaced/` and prints the command
that puts it back. `add` and
`remove` write a section's list (`add --harness` lists the item for those harnesses only,
through that section's `disabled`, and `remove` takes the item's ids there out with it),
`enable` and `disable` its `disabled` ids, then each installs with that item's steps as
the scope. `copy-back` copies a hand edit in a harness's copy of an item (or a file saved
over loadout's link) into the item's source in the folder, keeping each of the folder's
files it writes over (`COPY_BACK`). `list` prints every item with its kind, scope,
harnesses and source. `global show` prints, for each harness, the files it reads
through loadout (the shared file, then its part or "no part"), its global file and what
the next install makes of it (`--diff` as a diff); `global mode MODE` writes the mode
(off, managed or if-absent) and installs the global file alone; `global remove` sets `off`
and takes loadout's part out, leaving the user's own text. `push` sends the loadout
folder's branch to its remote through repo's committer, after secrets scans every line it
would send (`moxi_loadout.push`); it needs repo and secrets, and prints one line, then what
to do about a refusal.

KIND is skill, agent, hook, permissions or mcp. Exit codes: 0 done (every item `ok`,
`partly` or `off`); 1 an error, or for `status` any item in another state; 2 usage, an unknown
manifest key included; 3 refused; 75 a lock held past its wait.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from moxi import exit as codes

#: How a copy a run kept comes back, as `install --help` says it.
BACK = """\
What a write goes over that isn't loadout's is kept under the core's displaced/
folder first, as <stamp>/<harness>/<file name>, until you delete it. The run says
each copy and the command that puts it back (--json: "kept", each with "back"):
  a copy loadout wrote, then wrote the target: cp COPY TARGET puts the file back
    as it was (an agent file then reads changed, and loadout leaves it)
  moved aside and loadout's placed there: turn the item off there first,
    moxi loadout disable ID [--user | --project P], then mv COPY TARGET
  moved aside on a removal: mv COPY TARGET
On Windows each is one PowerShell line, ending # PowerShell: Copy-Item and
Move-Item, and ; if ($?) { ... } after the disable."""

#: What `copy-back --help` says after its options.
COPY_BACK = """\
Where an item is copied rather than linked, an edit made where the harness reads it
lands in the harness's copy, and status reads the row blocked. copy-back copies that
copy into the item's source in the loadout folder, and writes nowhere else. It acts
only on such a row, for the one harness ID names, and refuses, writing nothing, when
the row reads otherwise, the copy can't be read, or it holds a link that differs from
the folder's.
Each file of the folder it writes over or takes out is kept first under the core's
displaced/ folder, as <stamp>/folder/<file name>, until you delete it; the run says
each copy and the command that puts it back (--json: "kept", each with "back"):
  cp COPY FILE puts the folder's file back as it was; for a file taken out with
  its folder, mkdir -p FOLDER && comes first. On Windows it is one PowerShell
  line, ending # PowerShell: New-Item -ItemType Directory -Force -Path FOLDER |
  Out-Null; first where the folder went too, then Copy-Item.
Afterwards status reads the row stale, and the next install places the item again,
moving the harness's copy aside under displaced/ first."""

#: Each verb's function, by name, so a verb can be added beside these.
VERBS: dict = {}
#: Functions that add more verbs to the parser: `fn(verbs, verb)`.
EXTRA_VERBS: list = []


def _parser(prog: str) -> argparse.ArgumentParser:
    from moxi_loadout.manifest import KINDS, MODES

    parser = argparse.ArgumentParser(
        prog=prog, description="Your skills, agents and settings, placed for each harness.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    def verb(name: str, help_text: str) -> argparse.ArgumentParser:
        description = help_text[0].upper() + help_text[1:] + "."
        p = verbs.add_parser(name, help=help_text, description=description)
        p.add_argument("--json", action="store_true", help="print JSON")
        return p

    def scopes(p, *, many: bool) -> None:
        if many:
            p.add_argument("--user", action="store_true", help="the user section only")
            p.add_argument("--project", action="append", default=[], metavar="P",
                           help="project section P (a path or a key); may repeat")
        else:
            group = p.add_mutually_exclusive_group()
            group.add_argument("--user", action="store_true", help="the user section")
            group.add_argument("--project", metavar="P",
                               help="project section P (a path or a key)")

    p = verb("install", "place what the manifest lists")
    p.epilog = BACK
    p.formatter_class = argparse.RawDescriptionHelpFormatter
    scopes(p, many=True)
    p.add_argument("--replace", action="append", default=[], metavar="ID",
                   help="keep what is in the way under displaced/ and place over it: a "
                        "path, or <kind>:<name>@<harness>; may repeat")
    p.add_argument("--accept-diff", action="store_true",
                   help="with --replace, place over a skill or agent whose contents differ "
                        "without asking; at a terminal you are asked, and without one "
                        "it is refused")
    p.add_argument("--dry-run", action="store_true", help="plan and print, change nothing")
    p = verb("status", "say what has drifted")
    scopes(p, many=True)
    for name, verb_help in (("add", "list an item in a section, then install it"),
                       ("remove", "take an item out of a section, then install")):
        p = verb(name, verb_help)
        p.add_argument("kind", metavar="KIND", choices=KINDS)
        p.add_argument("name", metavar="NAME")
        scopes(p, many=False)
        if name == "add":
            p.add_argument("--harness", action="append", default=[], metavar="H",
                           help="list it for harness H only, a harness loadout places for; "
                                "may repeat (default: every harness)")
    for name, verb_help in (("enable", "switch an item back on, then install it"),
                       ("disable", "switch an item off for a harness, then install")):
        p = verb(name, verb_help)
        p.add_argument("ident", metavar="ID", help="<kind>:<name>@<harness>, harness * "
                                                    "for every one")
        scopes(p, many=False)
    p = verb("copy-back", "copy a hand edit in a harness's copy into the folder")
    p.epilog = COPY_BACK
    p.formatter_class = argparse.RawDescriptionHelpFormatter
    p.add_argument("ident", metavar="ID", help="<kind>:<name>@<harness>, one harness")
    scopes(p, many=False)
    verb("list", "every item, with its kind, scope, harnesses and source")
    p = verb("take", "copy a stray into the loadout folder, list it and install it")
    p.add_argument("path", metavar="PATH", help="a stray, as status lists it")
    scopes(p, many=False)
    p = verb("move-aside", "move a stray under displaced/ and print how to put it back")
    p.add_argument("path", metavar="PATH", help="a stray, as status lists it")
    p = verbs.add_parser("global", help="the global instruction file",
                         description="The global instruction file.")
    parts = p.add_subparsers(dest="part", metavar="PART")
    parts.required = True
    show = parts.add_parser("show", help="what the next install makes of each global file")
    show.add_argument("--diff", action="store_true", help="print it as a diff")
    mode = parts.add_parser("mode", help="set the global mode, then install it")
    mode.add_argument("mode", metavar="MODE", choices=MODES)
    parts.add_parser("remove", help="take loadout's part out of every global file")
    for sub in (show, mode, parts.choices["remove"]):
        sub.add_argument("--json", action="store_true", help="print JSON")
    verb("push", "commit and push the loadout folder, scanned for secrets first")
    for extra in EXTRA_VERBS:
        extra(verbs, verb)
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi loadout") -> int:
    from moxi import log

    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    log.setup("loadout")
    from moxi.config import ConfigError

    from moxi_loadout.ledger import LedgerError
    from moxi_loadout.manifest import ManifestError

    try:
        return VERBS[args.verb](args)
    except ManifestError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return exc.exit_code
    except (ConfigError, LedgerError) as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.ERROR
    except _lock_timeout() as exc:
        print(f"{prog} {args.verb}: {exc}; try again", file=sys.stderr)
        return codes.TEMPFAIL


def _lock_timeout():
    from moxi.files import LockTimeout

    return LockTimeout


# -- the verbs ------------------------------------------------------------------------------

def _scope(args, item=None):
    from moxi_loadout.manifest import load
    from moxi_loadout.planner import Scope

    projects = args.project if isinstance(args.project, list) else (
        [] if args.project is None else [args.project])
    named = []
    if projects:
        found = load()
        for p in projects:
            section = found.section(p)
            if section is None:
                from moxi_loadout.manifest import ManifestError

                raise ManifestError(found.path, [f"no section [project.{p}]"])
            named.append(section.name)
    return Scope(user=bool(args.user), projects=tuple(named), item=item)


def _emit(outcome, args, said: Sequence[str] = (), *, ok_reasons: bool = False) -> int:
    if args.json:
        print(json.dumps(outcome.as_json(), indent=1))
    else:
        shown = list(said)
        for line in outcome.text(ok_reasons=ok_reasons):
            if line in shown:
                shown.remove(line)   # printed on stderr already, as it happened
                continue
            print(line)
    return outcome.code


def _run_install(args, scope, *, written: Sequence[str] = (), **kw) -> int:
    """Run an install and print its outcome, `written` (what the verb wrote to the
    manifest first) leading its lines. With `--json` every line is in the outcome alone;
    without it the core lock's waiting line is printed on stderr as it waits, and not
    again with the rest."""
    from moxi_loadout import install

    said: list[str] = []

    def live(line: str) -> None:
        print(line, file=sys.stderr, flush=True)
        said.append(line)

    outcome = install.install(scope, say=None if args.json else live, **kw)
    outcome.lines[:0] = list(written)
    return _emit(outcome, args, said)


def _install(args) -> int:
    return _run_install(args, _scope(args), replace=args.replace, dry_run=args.dry_run,
                        accept_diff=args.accept_diff, ask=_terminal_ask(args))


def _terminal_ask(args):
    """A yes-or-no question on stderr, answered on stdin, when both are a terminal and
    the run prints no JSON; else None, so a different occupant is refused."""
    if args.json or not (sys.stdin is not None and sys.stdin.isatty()
                         and sys.stderr is not None and sys.stderr.isatty()):
        return None

    def ask(question: str) -> bool:
        print(question, end="", file=sys.stderr, flush=True)
        try:
            answer = sys.stdin.readline()
        except (EOFError, KeyboardInterrupt):
            return False
        return answer.strip().lower() in ("y", "yes")
    return ask


def _status(args) -> int:
    from moxi_loadout import install

    return _emit(install.status(_scope(args)), args, ok_reasons=True)


def _write_then_install(args, written: list[str], item) -> int:
    from moxi_loadout.planner import Scope

    return _run_install(args, Scope(item=item), written=written)


def _add(args) -> int:
    from moxi_loadout import writes

    where = "user" if args.project is None else f"project {args.project}"
    named = list(dict.fromkeys(args.harness))
    changed = writes.add(args.kind, args.name, project=args.project, harnesses=named)
    on = _listed_for(args.kind, args.name, args.project)
    if changed:
        line = f"listed {args.kind} {args.name} in {where} for {on}"
    else:
        line = (f"{where} lists {args.kind} {args.name} already, for {on}; enable and "
                "disable change its harnesses")
    return _write_then_install(args, [line], (args.kind, args.name))


def _listed_for(kind: str, name: str, project: str | None) -> str:
    """Which harnesses section `project` (the user section when None) has `kind` `name`
    on for, as a line says it: `every harness`, the names, or `no harness`."""
    from moxi import place

    from moxi_loadout import manifest, takes

    found = manifest.load()
    section = found.section(project)
    own = found.harnesses(kind, name)
    rows = takes.names(place.harnesses()[0]) if own is None else list(own)
    on = [h for h in rows if section is None or not section.is_disabled(kind, name, h)]
    if own is None and on == rows:
        return "every harness"
    return ", ".join(on) or "no harness"


def _remove(args) -> int:
    from moxi_loadout import writes

    where = "user" if args.project is None else f"project {args.project}"
    changed = writes.remove(args.kind, args.name, project=args.project)
    line = (f"took {args.kind} {args.name} out of {where}" if changed
            else f"{where} doesn't list {args.kind} {args.name}")
    return _write_then_install(args, [line], (args.kind, args.name))


def _toggle(args, write, done: str) -> int:
    from moxi_loadout.manifest import ManifestError, parse_id

    try:
        ident = parse_id(args.ident)
    except ValueError as exc:
        raise ManifestError(None, [str(exc)]) from None
    changed = write(ident, user_only=args.user, project=args.project)
    lines = [f"{done} {ident} in {s}" for s in changed] or [f"{ident}: nothing to change"]
    return _write_then_install(args, lines, (ident.kind, ident.name))


def _enable(args) -> int:
    from moxi_loadout import writes

    return _toggle(args, writes.enable, "enabled")


def _disable(args) -> int:
    from moxi_loadout import writes

    return _toggle(args, writes.disable, "disabled")


def _copy_back(args) -> int:
    from moxi_loadout import copyback

    said: list[str] = []

    def live(line: str) -> None:
        print(line, file=sys.stderr, flush=True)
        said.append(line)

    outcome = copyback.copy_back(args.ident, _scope(args), say=None if args.json else live)
    return _emit(outcome, args, said)


def _list(args) -> int:
    from moxi_loadout import listing

    entries = listing.entries()
    if args.json:
        print(json.dumps(entries, indent=1))
    else:
        for e in entries:
            harnesses = ",".join(e["harnesses"]) if e["harnesses"] else "every harness"
            print(f"{e['kind']} {e['name']}  {e['scope']}  {harnesses}  {e['source']}")
    return codes.OK


def _global(args) -> int:
    from moxi_loadout import writes
    from moxi_loadout.planner import GLOBAL_KIND, Scope

    if args.part == "show":
        return _global_show(args)
    mode = "off" if args.part == "remove" else args.mode
    changed = writes.set_mode(mode)
    line = f"global mode {mode}" + ("" if changed else " already")
    return _run_install(args, Scope(item=(GLOBAL_KIND, GLOBAL_KIND)), written=[line])


def _global_show(args) -> int:
    from moxi_loadout import install

    preview = install.global_preview()
    if args.json:
        print(json.dumps(preview, indent=1))
        return codes.OK
    print(f"global mode {preview['mode']}")
    for f in preview["files"]:
        if f["parts"]:
            names = " and ".join(f["parts"]) + ("" if len(f["parts"]) > 1 else ", no part")
            print(f"{f['harness']} reads {names}")
        if f.get("placed"):
            print(f"{f['file']}: {f['state']}" + (f" ({f['diff']})" if f["diff"] else ""))
        elif not f["changes"]:
            print(f"{f['file']}: unchanged")
        elif args.diff:
            print(f["diff"], end="")
        else:
            print(f"{f['file']}: install changes it (--diff shows how)")
    return codes.OK


def _take(args) -> int:
    from moxi_loadout import strays

    said: list[str] = []

    def live(line: str) -> None:
        print(line, file=sys.stderr, flush=True)
        said.append(line)

    try:
        outcome = strays.take(args.path, project=args.project, user=args.user,
                              ask=_terminal_ask(args), say=None if args.json else live)
    except strays.Refused as exc:
        print(f"moxi loadout take: {exc}", file=sys.stderr)
        return codes.REFUSED
    except OSError as exc:
        print(f"moxi loadout take: {exc}", file=sys.stderr)
        return codes.ERROR
    return _emit(outcome, args, said)


def _move_aside(args) -> int:
    from moxi import place

    from moxi_loadout import strays

    try:
        kept = strays.move_aside(args.path)
    except strays.Refused as exc:
        print(f"moxi loadout move-aside: {exc}", file=sys.stderr)
        return codes.REFUSED
    except place.PartlyMoved as exc:
        print(f"moxi loadout move-aside: {exc}", file=sys.stderr)
        return codes.ERROR
    except OSError as exc:
        print(f"moxi loadout move-aside: {exc}; it is where it was", file=sys.stderr)
        return codes.ERROR
    if args.json:
        print(json.dumps(kept, indent=1))
    else:
        print(f"moved {kept['target']} to {kept['copy']}")
        print(f"to put it back: {kept['back']}")
    return codes.OK


def _push(args) -> int:
    from moxi_loadout import push

    result = push.push()
    if args.json:
        print(json.dumps(result.as_dict(), indent=1))
    else:
        print(result.line())
        for line in result.advice():
            print(line)
    return result.exit_code


VERBS.update({"push": _push, "global": _global, "install": _install, "status": _status, "add": _add,
              "remove": _remove, "enable": _enable, "disable": _disable, "copy-back": _copy_back,
              "list": _list, "take": _take, "move-aside": _move_aside})


__all__ = ["VERBS", "EXTRA_VERBS", "main"]
