"""repo's doctor records, and the ledger of the ones it has open.

This module is the only code in repo that calls `moxi.doctor.record` or `clear`. Each key
names one condition in one repo:

- `<cgd>::spec::<name>::commit`: a committer spec's last conclusive pass;
- `<cgd>::spec::<name>::push::<branch>`: the spec's last push of that branch;
- `<cgd>::piece::<id>`: a piece's last run broke, or a post-* piece returned `record`.

`<cgd>` is the repo's common git dir, `normcase`d. A newer record with the same key
replaces the older, so there is at most one per key.

The ledger (`STATE/repo/records.json`, the `records` store) holds every key repo has open,
with its repo's common git dir, its kind and its subject. A key enters the ledger before
its record is written and leaves after its record is cleared, so the ledger names every
open key even when the repo it names is gone. A `clear` that fails because the record is
already gone counts as done. No code holds the ledger's lock across a git call.

`sweep()` clears each key whose subject is gone: its repo's common git dir doesn't exist,
or its piece's section is missing or disabled (and then unsets the disabled piece's
`recorded` flag); and it sets a missing `recorded` flag on an open piece key whose piece is
registered and enabled. Spec and push keys are judged by the committer's own rules
(`committer.spec_gone`) and cleared under the committer's lock, taken try-once: while a
pass holds it, they are left for that pass's own sweep.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

MODULE = "repo"
#: The ledger's file name under the module's state directory.
LEDGER = "records.json"
KINDS = ("piece", "commit", "push")


def key_of(cgd: str | os.PathLike) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(cgd)))


def piece_key(cgd: str | os.PathLike, piece_id: str) -> str:
    return f"{key_of(cgd)}::piece::{piece_id}"


def commit_key(cgd: str | os.PathLike, spec: str) -> str:
    return f"{key_of(cgd)}::spec::{spec}::commit"


def push_key(cgd: str | os.PathLike, spec: str, branch: str) -> str:
    return f"{key_of(cgd)}::spec::{spec}::push::{branch}"


def ledger_path() -> Path:
    from moxi import paths

    return paths.Layout(MODULE).state_dir() / LEDGER


def ledger() -> dict[str, dict]:
    """Every open key: key -> {"cgd", "kind", "subject"}."""
    try:
        data = json.loads(ledger_path().read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _change(fn: Callable[[dict], None]) -> None:
    from moxi import files

    def edit(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        fn(data)
        return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)
                + "\n").encode()

    files.update(ledger_path(), edit)


def open_record(key: str, *, cgd: str | os.PathLike, kind: str, subject: dict, text: str,
                fix: str | None = None, before: Callable[[], object] | None = None) -> None:
    """The ledger key, then `before()` (a piece's `recorded` flag), then the record."""
    from moxi import doctor

    if kind not in KINDS:
        raise ValueError(f"a record's kind is one of {', '.join(KINDS)}, not {kind!r}")
    entry = {"cgd": key_of(cgd), "kind": kind, "subject": dict(subject)}

    def put(data: dict) -> None:
        data[key] = entry

    _change(put)
    if before is not None:
        before()
    doctor.record(MODULE, text, key=key, fix=fix,
                  problem=_record_problem(kind, subject, text))


def _record_problem(kind: str, subject: dict, text: str) -> str:
    """The caller's result, without the hook's output or the spec's diagnostic text."""
    if kind == "piece":
        _, _, result = text.partition(f" git hook: {subject.get('piece')}")
        if result.startswith(" broke ("):
            return "A step in a Git hook failed while it was running"
        return "A step in a Git hook reported a problem"

    spec = subject.get("spec")
    if kind == "push":
        if text.startswith(f"repo: {spec} can't push {subject.get('branch')}: remote "):
            return "An automatic push could not run because its Git remote is missing"
        return "An automatic push failed and the branch has changes the remote may still need"

    # The first line starts with "repo: SPEC". The committer's index texts put a colon
    # after the spec name; a pass result's line puts a space. The reason is the rest
    # of that line. A line with no such label is read as its own text.
    head = text.partition("\n")[0]
    label = f"repo: {spec}"
    result = head[len(label):].lstrip(" :") if head.startswith(label) else head
    if result.startswith("git's index lock "):
        return "A Git index lock has held up the automatic committer for several passes"
    if result.startswith("commit ") and " behind in the index;" in result:
        return "The automatic commit landed but the Git index has yet to catch up"
    if result.startswith(("refused:", "refused ")):
        return "A Git hook or preparation step stopped the automatic commit"
    if result.startswith(("error:", "error ")):
        return "The automatic committer hit an error during its pass"
    return "An automatic commit pass reported a problem"


def close_record(key: str, *, after: Callable[[], object] | None = None) -> None:
    """The record, then the ledger key, then `after()` (unsetting a piece's flag)."""
    from moxi import doctor

    try:
        doctor.clear(MODULE, key)
    except (KeyError, LookupError):
        pass

    def drop(data: dict) -> None:
        data.pop(key, None)

    _change(drop)
    if after is not None:
        after()


def keys_of_repo(cgd: str | os.PathLike) -> list[str]:
    want = key_of(cgd)
    return sorted(k for k, v in ledger().items() if v.get("cgd") == want)


def open_of(cgd: str | os.PathLike) -> list[dict]:
    """Each open record of one repo, by key: its `kind`, `subject`, and the record's
    `text`, `fix` and `at` as the doctor shows them. A ledger key whose record is already
    gone (`moxi doctor --clear` took it) is left out."""
    from moxi import doctor, paths

    want = key_of(cgd)
    keys = {k: v for k, v in ledger().items() if v.get("cgd") == want}
    if not keys:
        return []
    try:
        held = json.loads((paths.Layout(MODULE).state_dir() / doctor.RECORDS_FILE)
                          .read_bytes())
    except (OSError, ValueError):
        return []
    if not isinstance(held, dict):
        return []
    out = []
    for key, entry in sorted(keys.items()):
        record = held.get(key)
        if not isinstance(record, dict):
            continue
        subject = entry.get("subject") if isinstance(entry.get("subject"), dict) else {}
        out.append({"key": key, "kind": entry.get("kind"),
                    "piece": subject.get("piece"), "spec": subject.get("spec"),
                    "branch": subject.get("branch"),
                    "text": str(record.get("text", "")), "fix": record.get("fix"),
                    "at": record.get("at")})
    return out


def close_repo(cgd: str | os.PathLike) -> list[str]:
    """Clear every key of one repo (`remove PATH`); return the keys cleared."""
    keys = keys_of_repo(cgd)
    for key in keys:
        close_record(key)
    return keys


def close_all() -> list[str]:
    """Clear every key repo has open (repo's own uninstall); return them."""
    keys = sorted(ledger())
    for key in keys:
        close_record(key)
    return keys


def close_piece(cgd: str | os.PathLike, piece_id: str) -> bool:
    """Clear one piece's record if it is open; True when it was."""
    key = piece_key(cgd, piece_id)
    if key not in ledger():
        return False
    close_record(key)
    return True


#: The reason a piece key is cleared whose section stays, so its flag is unset too.
DISABLED = "its piece is disabled"
#: The reason every key of a repo whose common git dir is gone is cleared.
GONE = "its repo is gone"


class Finding:
    """One thing the sweep found: a key to clear, or a flag to set."""

    __slots__ = ("key", "action", "reason", "cgd", "subject")

    def __init__(self, key: str, action: str, reason: str, cgd: str, subject: dict):
        self.key, self.action, self.reason = key, action, reason
        self.cgd, self.subject = cgd, subject

    def __repr__(self) -> str:
        return f"Finding({self.key!r}, {self.action!r}, {self.reason!r})"


def _pieces(cgd: str) -> dict[str, dict[str, list]] | None:
    from moxi_repo.gitrun import git
    from moxi_repo.run import parse_config, pieces_of

    done = git(cgd, f"--git-dir={cgd}", "config", "--local", "-z", "--get-regexp",
               r"^moxi-repo\.piece\.")
    if done.returncode == 1 and not done.stdout:
        return {}
    if done.returncode != 0:
        return None
    return pieces_of(parse_config(done.stdout.encode("utf-8", "surrogateescape")))


def judge(repo: str | os.PathLike | None = None) -> list[Finding]:
    """What a sweep would do, writing nothing: what the doctor shows as `warn` rows."""
    from moxi_repo.run import enabled

    want = key_of(repo) if repo is not None else None
    by_repo: dict[str, dict[str, dict]] = {}
    for key, entry in ledger().items():
        cgd = entry.get("cgd") or ""
        if want is None or cgd == want:
            by_repo.setdefault(cgd, {})[key] = entry
    out: list[Finding] = []
    for cgd, entries in sorted(by_repo.items()):
        if not cgd or not os.path.isdir(cgd):
            for key, entry in sorted(entries.items()):
                out.append(Finding(key, "clear", GONE, cgd,
                                   entry.get("subject") or {}))
            continue
        pieces = None
        if any(e.get("kind") == "piece" for e in entries.values()):
            pieces = _pieces(cgd)
        for key, entry in sorted(entries.items()):
            kind, subject = entry.get("kind"), entry.get("subject") or {}
            if kind == "piece":
                if pieces is None:
                    continue
                section = pieces.get(subject.get("piece", ""))
                if section is None:
                    out.append(Finding(key, "clear", "its piece is no longer registered",
                                       cgd, subject))
                elif not enabled(section):
                    out.append(Finding(key, "clear", DISABLED, cgd, subject))
                elif "recorded" not in section:
                    out.append(Finding(key, "flag", "its piece has no recorded flag", cgd,
                                       subject))
            elif kind in ("commit", "push"):
                from moxi_repo import committer

                why = committer.spec_gone(cgd, kind, subject)
                if why:
                    out.append(Finding(key, "clear", why, cgd, subject))
    return out


def sweep(repo: str | os.PathLike | None = None) -> list[Finding]:
    """Clear each open key whose subject is gone and set each missing `recorded` flag, in
    every repo or in `repo` (a common git dir); return what was done."""
    from moxi_repo.gitrun import git

    found = judge(repo)
    done: list[Finding] = []
    specs_of: set[str] = set()
    for item in found:
        if item.reason != GONE and "spec" in item.subject:
            specs_of.add(item.cgd)
            continue
        done.append(item)
        flag = f"moxi-repo.piece.{item.subject.get('piece')}.recorded"
        if item.action == "clear" and item.reason == DISABLED:
            close_record(item.key, after=lambda cgd=item.cgd, flag=flag: git(
                cgd, f"--git-dir={cgd}", "config", "--local", "--unset-all", flag))
        elif item.action == "clear":
            close_record(item.key)
        elif item.action == "flag":
            git(item.cgd, f"--git-dir={item.cgd}", "config", "--local", flag, "true")
    if specs_of:
        from moxi_repo import committer

        for cgd in sorted(specs_of):
            done += committer.clear_gone(cgd)
    return done


__all__ = ["MODULE", "piece_key", "commit_key", "push_key", "ledger", "open_record",
           "close_record", "close_repo", "close_all", "close_piece", "keys_of_repo", "judge",
           "sweep", "Finding", "DISABLED", "GONE"]
