"""The source record: which trees and commits an environment was installed from.

An environment updated from a source tree (a checkout installed with uv) holds
`moxi-source.json` in its root (`sys.prefix`):

    {"format": 1, "state": "done", "at": "2026-12-09T03:09:12Z", "host": "<hostname>",
     "update": "update this environment from /home/you/src/moxi",
     "sources": [{"root": "/home/you/src/moxi", "repo": "/home/you/src/moxi.git",
                  "branch": "main", "commit": "<sha>", "dirty": false,
                  "paths": ["packages/moxi", "pyproject.toml", "uv.lock"]}]}

Each source names the tree it was built from (`root`, the top of its checkout), the repo
the tree follows (`repo`: the tree's origin when that is a local path, else the tree
itself), the branch it follows there (`branch`), the tree's HEAD when it was installed
(`commit`), whether `git status --porcelain` showed changes under `paths` (`dirty`), and
the paths installed from it (`paths`, relative to `root`). `state` is `updating` while an
update runs, `done` after it and `failed` when one stopped partway; `updating` and
`failed` keep the last done `sources` and `at` and add `since`, when the update started.
`update` is one line saying how this environment is updated. `run`, when the writer gives
one, is an id of the run that wrote the record: an `updating` record keeps `since` from
one updating by the same run and starts it anew for any other, while one with no `run`
given keeps it from any record that is updating. A record with no `run` is as valid as
one with it, and a reader that doesn't know the key passes it by.

Run with the environment's own Python, `python -m moxi.source write --root PATH ...`
writes the record (temp file and rename, keeping the old record's mode, else the mode the
umask gives a new file). `--repo`, `--branch` and `--paths` belong to the `--root` before
them, so one write records several trees, each with its own repo, branch and paths:

    python -m moxi.source write \
        --root ~/src/moxi --branch main --paths packages/moxi uv.lock \
        --root ~/src/addons --branch main --paths addon

With one `--root` they may come before it too. Paths are relative to the root, the top
of its checkout: a part installed from a subfolder is its checkout's top as the root and
the subfolder as a path. `--run ID` names the run that writes, kept as `run`.

`read` reads the record, `carries` answers "does this install carry commit X of repo R?"
and `behind` "how far behind its branch is it?", each by asking git in the source repo,
commit by commit. Git runs from an argv list with a `GIT_TIMEOUT_S` timeout. Standard
library only.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

#: The record's file name, in the environment's root.
FILE_NAME = "moxi-source.json"
#: The record's format.
FORMAT = 1
#: The states a record is in.
DONE, FAILED, UPDATING = "done", "failed", "updating"
STATES = (DONE, FAILED, UPDATING)
#: Seconds one git call gets.
GIT_TIMEOUT_S = 10.0
#: Seconds an update may run before the doctor takes it for one that stopped.
UPDATE_STALE_S = 600.0


class SourceError(Exception):
    """The record can't be read, or can't be written; the message names the file or tree
    and the fault."""


class GitError(Exception):
    """A git call in a source repo failed or timed out; the message says why."""


@dataclass(frozen=True)
class Behind:
    """How far one source is behind its branch: `count` commits on `branch` since
    `commit` that touch `paths`, the oldest committed at `oldest_at` (epoch seconds,
    None when `count` is 0)."""

    source: dict
    count: int
    oldest_at: float | None


def _prefix(prefix: str | os.PathLike | None) -> Path:
    return Path(sys.prefix if prefix is None else prefix)


def record_path(prefix: str | os.PathLike | None = None) -> Path:
    """The record's path in the environment at `prefix` (this one's when None)."""
    return _prefix(prefix) / FILE_NAME


# -- reading -----------------------------------------------------------------------------

def _fault(data) -> str | None:
    """What is wrong with a parsed record, or None."""
    if not isinstance(data, dict):
        return "not a JSON object"
    if data.get("format") != FORMAT:
        return f"unknown format {data.get('format')!r} (this moxi reads {FORMAT})"
    if data.get("state") not in STATES:
        return f"unknown state {data.get('state')!r}"
    for key in ("at", "update"):
        if not isinstance(data.get(key), str):
            return f"{key!r} is not text"
    if data["state"] != DONE and not isinstance(data.get("since"), str):
        return f"a {data['state']} record has no 'since'"
    sources = data.get("sources")
    if not isinstance(sources, list):
        return "'sources' is not a list"
    for number, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            return f"source {number} is not an object"
        for key in ("root", "repo", "branch", "commit"):
            if not isinstance(source.get(key), str) or not source[key]:
                return f"source {number} has no {key!r}"
        if not isinstance(source.get("dirty"), bool):
            return f"source {number}'s 'dirty' is not true or false"
        paths = source.get("paths")
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            return f"source {number}'s 'paths' is not a list of text"
    return None


def read(prefix: str | os.PathLike | None = None) -> dict | None:
    """The record of the environment at `prefix` (this one's when None), or None when it
    has none. SourceError, naming the file and the fault, when the file can't be read or
    parsed, or holds an unknown format or a malformed record."""
    path = record_path(prefix)
    try:
        text = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SourceError(f"{path} can't be read: {exc.strerror or exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SourceError(f"{path} is not JSON: {exc}") from exc
    fault = _fault(data)
    if fault is not None:
        raise SourceError(f"{path}: {fault}")
    return data


# -- git ---------------------------------------------------------------------------------

def _git(cwd: str | os.PathLike, *args: str) -> subprocess.CompletedProcess:
    """`git -C cwd args`, captured as text. GitError when git can't start or runs past
    `GIT_TIMEOUT_S`; the caller reads the exit code."""
    argv = ["git", "-C", str(cwd), *args]
    try:
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=GIT_TIMEOUT_S,
                              stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} ran past {GIT_TIMEOUT_S:g} s") from exc
    except OSError as exc:
        raise GitError(f"git can't start: {exc.strerror or exc}") from exc


def _git_out(cwd: str | os.PathLike, *args: str) -> str:
    """`git -C cwd args`'s output, stripped. GitError, with git's first error line, when
    it exits non-zero."""
    done = _git(cwd, *args)
    if done.returncode != 0:
        lines = (done.stderr or "").strip().splitlines()
        raise GitError(lines[0] if lines else f"git {args[0]} exited {done.returncode}")
    return done.stdout.strip()


def _same_path(first: str | os.PathLike, second: str | os.PathLike) -> bool:
    try:
        one, other = Path(first).resolve(), Path(second).resolve()
    except (OSError, RuntimeError):
        return False
    return os.path.normcase(str(one)) == os.path.normcase(str(other))


def carries(repo: str | os.PathLike, commit: str, *,
            prefix: str | os.PathLike | None = None) -> bool:
    """Whether this environment carries `commit` of `repo`: true when its record is done
    and a source names `repo` (the same path once resolved) whose commit has `commit` in
    its history (`git merge-base --is-ancestor`). SourceError when the record can't be
    read; GitError when git fails in a way other than answering no."""
    record = read(prefix)
    if record is None or record["state"] != DONE:
        return False
    for source in record["sources"]:
        if not _same_path(source["repo"], repo):
            continue
        done = _git(source["repo"], "merge-base", "--is-ancestor", commit,
                    source["commit"])
        if done.returncode == 0:
            return True
        if done.returncode != 1:
            lines = (done.stderr or "").strip().splitlines()
            raise GitError(lines[0] if lines else f"git merge-base exited {done.returncode}")
    return False


def behind_of(source: dict) -> Behind:
    """How far `source` is behind its branch: the commits on `branch` since `commit` that
    touch its `paths`, and when the oldest of them was committed. GitError when git
    can't read the repo, the commit or the branch."""
    paths = source["paths"] or ["."]
    out = _git_out(source["repo"], "log", "--format=%ct",
                   f"{source['commit']}..{source['branch']}", "--", *paths)
    stamps = [int(line) for line in out.split() if line.isdigit()]
    return Behind(source, len(stamps), float(min(stamps)) if stamps else None)


def behind(prefix: str | os.PathLike | None = None) -> list[Behind]:
    """`behind_of` for each source of this environment's record, in its order; empty when
    there is no record. SourceError when the record can't be read; GitError as
    `behind_of` raises it."""
    record = read(prefix)
    return [] if record is None else [behind_of(source) for source in record["sources"]]


# -- writing -----------------------------------------------------------------------------

def _stamp(now: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))  # noqa: MX7 -- a stored machine stamp


def _is_local(url: str, root: Path) -> Path | None:
    """`url` (a remote's URL as git holds it) as a local directory, or None when it names
    another host."""
    if url.startswith("file://"):
        url = url[len("file://"):]
        if sys.platform == "win32" and url.startswith("/") and url[2:3] == ":":
            url = url[1:]
    elif "://" in url:
        return None
    candidate = Path(url)
    if not candidate.is_absolute():
        candidate = root / candidate
    return candidate.resolve() if candidate.is_dir() else None


def _upstream(root: Path) -> tuple[str | None, str | None]:
    """The current branch's upstream: its remote's name and the branch name there (each
    None when there is none)."""
    try:
        branch = _git_out(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    except GitError:
        return None, None
    try:
        remote = _git_out(root, "config", "--get", f"branch.{branch}.remote")
        merge = _git_out(root, "config", "--get", f"branch.{branch}.merge")
    except GitError:
        return None, branch
    return remote, merge.removeprefix("refs/heads/")


def workspace_paths(root: Path) -> list[str]:
    """The paths an install from `root` takes: its `[tool.uv.workspace] members` (globs
    expanded to the directories that hold a `pyproject.toml`, less its `exclude`) and its
    `pyproject.toml` and `uv.lock`, or `.`, the root itself, with no workspace. Each is
    relative to `root`, with forward slashes."""
    import tomllib

    try:
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["."]
    workspace = project.get("tool", {}).get("uv", {}).get("workspace")
    if not isinstance(workspace, dict):
        return ["."]
    excluded = set()
    for pattern in workspace.get("exclude", []) or []:
        excluded |= {found.relative_to(root).as_posix() for found in root.glob(pattern)}
    members = set()
    for pattern in workspace.get("members", []) or []:
        for found in root.glob(pattern):
            name = found.relative_to(root).as_posix()
            if (found / "pyproject.toml").is_file() and name not in excluded:
                members.add(name)
    pins = [name for name in ("pyproject.toml", "uv.lock") if (root / name).is_file()]
    return sorted(members) + pins


def source_of(root: str | os.PathLike, *, repo: str | os.PathLike | None = None,
              branch: str | None = None, paths: list[str] | None = None) -> dict:
    """One source as the tree at `root` stands now. `repo` defaults to the root's origin
    when that is a local path, else the root; `branch` to the branch the root's branch
    follows (in the root itself, `<remote>/<branch>`, when its origin is not local); and
    `paths` to `workspace_paths(root)`. SourceError when `root` is not the top of a git
    checkout or git can't read it."""
    tree = Path(root).resolve()
    try:
        top = _git_out(tree, "rev-parse", "--show-toplevel")
        if not _same_path(top, tree):
            raise SourceError(f"{tree} is not the top of its checkout ({top} is); give "
                              "the top as the root and the subfolder as one of its paths")
        commit = _git_out(tree, "rev-parse", "HEAD")
        remote, upstream = _upstream(tree)
        origin = None
        if repo is None and remote not in (None, "."):
            url = _git_out(tree, "remote", "get-url", remote)
            origin = _is_local(url, tree)
        held_repo = Path(repo).resolve() if repo is not None else origin or tree
        if branch is None:
            if upstream is None:
                raise SourceError(f"{tree} follows no branch; give --branch")
            branch = upstream if (origin is not None or remote in (None, ".")
                                  or repo is not None) else f"{remote}/{upstream}"
        held_paths = list(paths) if paths else workspace_paths(tree)
        status = _git_out(tree, "status", "--porcelain", "--", *held_paths)
    except GitError as exc:
        raise SourceError(f"can't read {tree}: {exc}") from exc
    return {"root": str(tree), "repo": str(held_repo), "branch": branch, "commit": commit,
            "dirty": bool(status), "paths": held_paths}


def default_update(roots: list[str]) -> str:
    """The `update` line with none given."""
    return "update this environment from " + ", ".join(roots)


def build(roots: list[str | os.PathLike | Mapping], *,
          repo: str | os.PathLike | None = None, branch: str | None = None,
          paths: list[str] | None = None, update: str | None = None, state: str = DONE,
          prefix: str | os.PathLike | None = None, now: float | None = None,
          run: str | None = None) -> dict:
    """The record to write. Each of `roots` is a tree's path, or a mapping with its
    `root` and any of its own `repo`, `branch` and `paths`; the keyword `repo`, `branch`
    and `paths` stand for each one a root doesn't give. A done record reads each root
    through `source_of`; an updating or failed one keeps the last done record's `sources`
    and `at` (none when there is none) and adds `since`, kept from a record that is
    updating already. `run`, when given, names the run that writes and is kept in the
    record: an updating record then keeps `since` only from one updating by the same run,
    so a new update after one that was killed starts its own clock; a failed record keeps
    it from any updating one. SourceError as `read` and `source_of` raise it."""
    if state not in STATES:
        raise SourceError(f"unknown state {state!r}")
    now = time.time() if now is None else now
    given = {"repo": repo, "branch": branch, "paths": paths}
    specs = []
    for root in roots:
        spec = dict(root) if isinstance(root, Mapping) else {"root": root}
        for key, value in given.items():
            if spec.get(key) is None:
                spec[key] = value
        spec["root"] = str(Path(spec["root"]).resolve())
        specs.append(spec)
    trees = [spec["root"] for spec in specs]
    record = {"format": FORMAT, "state": state, "at": _stamp(now),
              "host": socket.gethostname(), "update": update or default_update(trees)}
    if state == DONE:
        record["sources"] = [source_of(spec["root"], repo=spec["repo"],
                                       branch=spec["branch"], paths=spec["paths"])
                             for spec in specs]
        return record
    held = read(prefix)
    record["sources"] = held["sources"] if held is not None else []
    if held is not None:
        record["at"] = held["at"]
    if run is not None:
        record["run"] = run
    record["since"] = held["since"] if _same_update(held, state, run) else _stamp(now)
    return record


def _same_update(held: dict | None, state: str, run: str | None) -> bool:
    """Whether a record in `state`, written by the run `run` (None when unnamed), goes on
    with the update `held` records, so keeps its `since`: `held` is updating and, for an
    updating record that names a run, `held` names the same one."""
    if held is None or held["state"] != UPDATING:
        return False
    return state != UPDATING or run is None or held.get("run") == run


def _umask() -> int:
    """The process's umask, which is set back as it was."""
    mask = os.umask(0o022)
    os.umask(mask)
    return mask


def _mode_for(path: Path) -> int:
    """The mode the record at `path` is written with: the old record's, else what the
    umask leaves of 0o666, as for any other new file."""
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return 0o666 & ~_umask()


def write(record: dict, prefix: str | os.PathLike | None = None) -> Path:
    """Write the record given into the environment at `prefix` (this one's when None): to
    a temp file beside it, given the old record's mode (else what the umask leaves of
    0o666), then renamed into place. Its path; SourceError when it can't."""
    path = record_path(prefix)
    fault = _fault(record)
    if fault is not None:
        raise SourceError(f"{path}: {fault}")
    text = json.dumps(record, indent=2) + "\n"
    part = None
    try:
        fd, part = tempfile.mkstemp(prefix=f".{FILE_NAME}.", suffix=".part",
                                    dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(part, _mode_for(path))
        os.replace(part, path)
    except OSError as exc:
        if part is not None:
            Path(part).unlink(missing_ok=True)
        raise SourceError(f"{path} can't be written: {exc.strerror or exc}") from exc
    return path


# -- the command -------------------------------------------------------------------------

class _RootAction(argparse.Action):
    """`--root`: starts a new source in `sources`."""

    def __call__(self, parser, namespace, values, option_string=None):
        namespace.sources = [*(namespace.sources or []), {"root": values}]


class _PerRootAction(argparse.Action):
    """`--repo`, `--branch` and `--paths`: set on the source of the `--root` before them,
    or held in `leading` until there is one."""

    def __call__(self, parser, namespace, values, option_string=None):
        held = namespace.sources[-1] if namespace.sources else namespace.leading
        if self.dest in held:
            where = f"--root {held['root']}" if "root" in held else "the first --root"
            parser.error(f"{option_string} is given twice for {where}")
        held[self.dest] = values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m moxi.source",
        description="Record which source trees this environment was installed from.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    put = verbs.add_parser(
        "write", help="write this environment's source record",
        description="Write this environment's source record. --repo, --branch and "
                    "--paths belong to the --root before them, so each tree gets its "
                    "own; with one --root they may also come before it. Paths are "
                    "relative to the root, the top of its checkout: a part installed "
                    "from a subfolder is the checkout's top as --root and the subfolder "
                    "in its --paths.")
    put.set_defaults(sources=None, leading={})
    put.add_argument("--root", action=_RootAction, dest="sources", required=True,
                     help="a source tree the environment was built from, the top of its "
                          "checkout (repeatable; each starts a new source)")
    put.add_argument("--repo", action=_PerRootAction,
                     help="the repo this root follows")
    put.add_argument("--branch", action=_PerRootAction,
                     help="the branch this root follows there")
    put.add_argument("--paths", nargs="+", action=_PerRootAction,
                     help="the paths installed from this root, relative to it")
    put.add_argument("--update", help="one line: how this environment is updated")
    put.add_argument("--state", choices=STATES, default=DONE)
    put.add_argument("--run",
                     help="an id of the run that writes; an updating record keeps the "
                          "start of the update only when the record held names the "
                          "same run")
    args = parser.parse_args(argv)
    sources = args.sources
    if args.leading:
        if len(sources) > 1:
            put.error("with more than one --root, give --repo, --branch and --paths "
                      "after the --root they belong to")
        for key, value in args.leading.items():
            if key in sources[0]:
                put.error(f"--{key} is given twice for --root {sources[0]['root']}")
            sources[0][key] = value
    try:
        record = build(sources, update=args.update, state=args.state, run=args.run)
        path = write(record)
    except SourceError as exc:
        print(f"moxi.source: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {path} ({record['state']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
