"""`moxi directories`: list the directory kinds, show one, back them up by hand.

- `list [--path DIR] [--json]`: every kind, on or off, with its root, whether it has a
  backup command, is backed up elsewhere or has neither, and its folder for DIR (default:
  the current folder).
- `show KIND [--path DIR] [--json]`: one kind's settings with where each comes from, its
  folder for DIR and the rule that gave it, its last backup, and every project folder of
  the kind outside its root.
- `find KIND ITEM [--path DIR] [--json]`: where ITEM is among the kind's root and its
  archives. Exits 0 found, 1 not there, 75 it may be there, 3 no folder, 2 wrong use.
- `backup [KIND] [--json]`: back up now. No KIND: every enabled kind with a command it
  runs. A kind backed up elsewhere says so, clears any leftover `backup.<kind>` record and
  runs nothing. A held kind, or a command that names an archive, runs nothing and the
  command exits 3. Each kind's run lock is tried without waiting; a lock another process
  holds is named with its pid and the command exits 75. The walk and the retry wait don't
  stop the run, and there are no retries. It exits 1 when a run failed or was refused.

A kinds file that can't be read stops each verb with its problem and fix (exit 2).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence

from moxi import exit as codes
from moxi import times

from . import backup as _backup
from . import coverage, kinds, lookup, state


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description="Directory kinds: one folder "
                                     "per project under each kind's root, such as media.")
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="VERB")
    listing = verbs.add_parser("list", help="every directory kind and its folder here")
    listing.add_argument("--path", metavar="DIR", help="the session folder to look up "
                         "(default: the current folder)")
    listing.add_argument("--json", action="store_true", help="print JSON")
    showing = verbs.add_parser("show", help="one directory kind in full")
    showing.add_argument("kind", metavar="KIND")
    showing.add_argument("--path", metavar="DIR", help="the session folder to look up "
                         "(default: the current folder)")
    showing.add_argument("--json", action="store_true", help="print JSON")
    backing = verbs.add_parser("backup", help="run each kind's backup command now")
    backing.add_argument("kind", nargs="?", metavar="KIND",
                         help="one kind; none backs up every kind with a command")
    backing.add_argument("--json", action="store_true", help="print JSON")
    finding = verbs.add_parser("find", help="find one item under a directory kind")
    finding.add_argument("kind", metavar="KIND")
    finding.add_argument("item", metavar="ITEM")
    finding.add_argument("--path", metavar="DIR", help="the session folder to look up "
                         "(default: the current folder)")
    finding.add_argument("--json", action="store_true", help="print JSON")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi directories") -> int:
    from moxi.config import ConfigError

    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    try:
        return _VERBS[args.verb](args, sys.stdout)
    except ConfigError as exc:
        print(f"{prog} {args.verb}: {exc.problem}", file=sys.stderr)
        print(f"  fix: {exc.fix}", file=sys.stderr)
        return exc.exit_code
    except ValueError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.USAGE


def _path(text: str | None) -> str:
    return os.path.abspath(os.path.expanduser(text)) if text else os.getcwd()


def _has(kind) -> str:
    if kind.backed_up_elsewhere:
        return "elsewhere"
    return "command" if kind.backup else "none"


_HAS_WORDS = {"elsewhere": "backed up elsewhere", "command": "backup command",
              "none": "no backup"}


def _when(at) -> str:
    return times.moment(at)


# --- list --------------------------------------------------------------------------------

def _list(args, out) -> int:
    where = _path(args.path)
    found = kinds.read()
    dirs = lookup.kind_dirs(where)
    rows = []
    for kind in found:
        res = dirs.get(kind.name, lookup.Resolution(None, "off"))
        rows.append({"name": kind.name, "enabled": kind.enabled, "root": str(kind.root),
                     "backup": _has(kind), **res.as_dict()})
    if args.json:
        print(json.dumps({"path": where, "kinds": rows}, indent=2), file=out)
        return codes.OK
    for row in rows:
        state_word = "on" if row["enabled"] else "off"
        here = row["dir"] or f"none ({row['rule']})"
        print(f"{row['name']} ({state_word}): root {row['root']}, "
              f"{_HAS_WORDS[row['backup']]}; here: {here}", file=out)
        if row["warning"]:
            print(f"  [{row['warning']}]", file=out)
    return codes.OK


# --- show --------------------------------------------------------------------------------

def _last_backup(kind) -> dict:
    held = state.read(kind.name)
    taken = held.get("taken") if isinstance(held.get("taken"), dict) else None
    failed = held.get("failed") if isinstance(held.get("failed"), dict) else None
    return {"taken_at": taken.get("at") if taken else None,
            "taken_root": taken.get("root") if taken else None,
            "failed_at": failed.get("at") if failed else None,
            "failed_reason": failed.get("reason") if failed else None,
            "measured_bytes": state.measured_bytes(held)}


def _show(args, out) -> int:
    where = _path(args.path)
    kind = kinds.get(args.kind)
    if kind is None:
        raise ValueError(f"there is no directory kind {args.kind!r}; moxi directories "
                         "list names them")
    res = lookup.kind_dir(kind.name, where)
    if kind.is_held or res.rule == "blocked":
        detail = "; ".join(kind.hold) if kind.is_held else (res.warning or res.rule)
        if args.json:
            print(json.dumps({"name": kind.name, "held": kind.is_held,
                              "lookup": res.as_dict(), "detail": detail}, indent=2),
                  file=out)
        else:
            print(f"{kind.name}: {detail}", file=out)
        return codes.REFUSED
    outside, warning = coverage.outside_root(kind)
    old = coverage.old_root(kind) if kind.runs_command else None
    last = _last_backup(kind)
    if args.json:
        doc = kind.as_dict()
        doc.update({"path": where, "lookup": res.as_dict(), "backup_state": _has(kind),
                    "archives": _archive_lines(kind, res), "last_backup": last,
                    "outside_root": [{"project": o.project, "path": str(o.path)}
                                     for o in outside],
                    "old_root": None if old is None else str(old),
                    "projects_warning": warning})
        print(json.dumps(doc, indent=2), file=out)
        return codes.OK
    print(f"{kind.name}{' (shipped)' if kind.shipped else ''}", file=out)
    for name in kinds.SETTINGS:
        print(f"  {name} = {json.dumps(kind.value(name))}  ({kind.sources[name]})",
              file=out)
    here = str(res.dir) if res.dir is not None else "none"
    print(f"here: {here} (rule {res.rule})" + (f" [{res.warning}]" if res.warning else ""),
          file=out)
    for archive_line in _archive_lines(kind, res):
        print(archive_line, file=out)
    print(f"backup: {_backup_line(kind, last)}", file=out)
    if outside or old is not None or warning:
        print(f"outside the root ({coverage.misses(kind)}):", file=out)
        for o in outside:
            print(f"  project {o.project}: {o.path}", file=out)
        if old is not None:
            print(f"  the old root {old}, which still holds files", file=out)
        if warning:
            print(f"  [{warning}]", file=out)
    return codes.OK


def _archive_lines(kind, res) -> list[str]:
    """One line per archive: its place under the root's names, and whether it answered.

    The place is text. Nothing in the archive is stated."""
    if not kind.archives:
        return []
    from . import guard

    answers = guard.judge([(kind.name, os.fspath(archive)) for archive in kind.archives],
                          wait_s=guard.answer_wait_s())
    lines = []
    for archive in kind.archives:
        shown = guard.join_place(archive, res.place)
        answer = answers[os.fspath(archive)]
        status = "answered" if answer.ok else f"offline ({answer.reason})"
        lines.append(f"archive: {shown} ({status})")
    return lines


def _backup_line(kind, last: dict) -> str:
    if kind.backed_up_elsewhere:
        return f"outside Moxi, by kinds.{kind.name}.backed_up_elsewhere"
    if not kind.backup:
        return "none set"
    parts = []
    if last["taken_at"] is not None:
        parts.append(f"last taken {_when(last['taken_at'])}")
    else:
        parts.append("never taken")
    if last["failed_at"] is not None:
        parts.append(f"failed {_when(last['failed_at'])}: {last['failed_reason']}")
    return "; ".join(parts)


# --- backup ------------------------------------------------------------------------------

def _backup_verb(args, out) -> int:
    from moxi import files

    if args.kind is None:
        names = [kind.name for kind in kinds.read() if kind.enabled and kind.runs_command]
    else:
        names = [args.kind]
    results = []
    for name in names:
        try:
            outcome = _backup.by_hand(name)
        except files.LockTimeout as exc:
            who = f"pid {exc.holder}" if exc.holder else "another process"
            results.append({"kind": name, "state": "held", "holder_pid": exc.holder,
                            "detail": f"a backup of {name} is running ({who}); try "
                                      "again when it ends"})
            continue
        results.append({"kind": name, "state": outcome.state, "detail": outcome.detail})
    if args.json:
        print(json.dumps({"results": results}, indent=2), file=out)
    elif not results:
        print("no directory kind has a backup command it runs", file=out)
    for result in ([] if args.json else results):
        print(f"{result['kind']}: {result['state']}: {result['detail']}", file=out)
    states = {result["state"] for result in results}
    if "blocked" in states:
        return codes.REFUSED
    if states & {"failed", "refused"}:
        return codes.ERROR
    if "held" in states:
        return codes.TEMPFAIL
    return codes.OK


def _find(args, out) -> int:
    found = lookup.find_item(args.kind, _path(args.path), args.item)
    if args.json:
        print(json.dumps({"outcome": found.outcome, "path": found.path,
                          "reason": found.reason, "kind": args.kind, "item": args.item},
                         indent=2), file=out)
    elif found.outcome == "found":
        print(found.path, file=out)
    else:
        print(f"{found.outcome}: {found.reason or found.outcome}", file=out)
    return {"found": codes.OK, "not-there": codes.ERROR, "may-be-there": codes.TEMPFAIL,
            "no-folder": codes.REFUSED}[found.outcome]


_VERBS = {"list": _list, "show": _show, "backup": _backup_verb, "find": _find}


__all__ = ["main"]
