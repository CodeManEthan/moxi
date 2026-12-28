"""The verbs behind `moxi repo git-hooks`, `moxi repo rules` and `moxi repo specs`, for the
CLI and for other modules.

`add`, `remove`, `enable`, `disable` and `refresh` change a repo's git hooks and return a
`Report` of what they did; `status`, `available` and `rules` read. `plan_add`,
`plan_enable` and `plan_refresh` say what `add`, `enable` and `refresh` would write, and
write nothing. A verb that can't act raises a
`Failure` whose `code` is the exit code (`Usage` 2, `Refused` 3, else 1) and whose text
says what to do.

This module is the one other modules import from repo, so it also hands out the added-data
reader, committer and git hook pieces' names. Each is the same object as in its home module
and is loaded only when first asked for, so importing this module loads nothing it didn't
load before.

A repo is named by a path inside any of its work trees; repo keeps an index of the repos it
has written to (the `repos` store), which `refresh` and listings walk. An indexed repo is
keyed by its common git dir, and its `root` is its main work tree; it is gone only when its
common git dir is gone, so removing a linked worktree, or the work tree it was added
through, leaves it indexed. The git config is the truth: a repo missing from the index
still runs its pieces, and `add PATH` with no piece indexes it again.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from moxi_repo import EXPORTS as _PACKAGE_EXPORTS
from moxi_repo import _records, gitconf, pieces, shim
from moxi_repo.gitconf import Repo, State
from moxi_repo.run import (EVENTS, enabled, fail_policy, last, order_of, settings_of)
from moxi_repo.run import quote_arg as _arg

TYPE_CHECKING = False
if TYPE_CHECKING:
    from moxi_repo.proof_read import Proof

MODULE = "repo"
#: The index's file name under the module's state directory.
INDEX = "repos.json"
#: The lock every verb that writes a repo's registrations, entries, shims or launcher
#: holds while it reads and writes them, in `<common git dir>/moxi-repo/`.
HOOKS_LOCK = "hooks.lock"
#: How long a verb waits for another's hold on that lock before it raises `Busy`.
LOCK_WAIT_S = 10.0


class Failure(Exception):
    """A verb that could not act. `code` is its exit code. `reason` names a refusal (one
    of `REFUSAL_CODES`, None for one with no name), and `partial` is true when it was
    raised after the verb's first write, so some of it may be written."""

    code = 1

    def __init__(self, text: str, *, lines: list[str] | None = None,
                 reason: str | None = None, partial: bool = False):
        super().__init__(text)
        self.text = text
        self.lines = list(lines or [])
        self.reason, self.partial = reason, partial


class Usage(Failure):
    code = 2


class Refused(Failure):
    code = 3


class Busy(Failure):
    """Another process holds a lock the verb needs; try again later."""

    code = 75


class Changed(Failure):
    """A verb given the digest of a plan (`expect`) made a different plan under the
    repo's lock: what it would write changed since that plan was read. Nothing was
    written; `plan` is the new plan."""

    def __init__(self, plan: dict):
        super().__init__(f"what this would write in {plan['root']} changed since it was "
                         "planned; nothing was written")
        self.plan = plan


#: Every `Failure.reason` a verb gives, each named for what it refused.
REFUSAL_CODES = ("not-absolute", "not-a-repo", "unknown-piece", "declaration-refused",
                 "seed-refused", "git-too-old", "shim-place", "not-registered",
                 "index-unreadable", "config-unreadable", "outside-copy", "busy")


class Problem(str):
    """One problem a listing names, as the text it prints, carrying the parts the doctor's
    row takes: `detail`, `fix` (the command, or None) and `state` (`fail`, `warn` or `ok`:
    `ok` for something worth saying that needs no action).

    It also carries what kind of problem it is, for a reader that words it itself: `code`
    (one of `PROBLEM_CODES`), its subject, `piece` and `event` (each None when it has
    none), and `refresh`, true when its fix is `git-hooks refresh` of this repo. A
    `no-module` problem's `uninstalled_at` is when the piece's module was uninstalled, in
    epoch seconds, as repo's install listener noted it; None when nothing noted one."""

    def __new__(cls, detail: str, fix: str | None = None, *, state: str = "fail",
                how: str = "run", code: str | None = None, piece: str | None = None,
                event: str | None = None, refresh: bool = False,
                uninstalled_at: float | None = None):
        self = super().__new__(cls, detail if fix is None else f"{detail}; {how}: {fix}")
        self.detail, self.fix, self.state = detail, fix, state
        self.code, self.piece, self.event, self.refresh = code, piece, event, refresh
        self.uninstalled_at = uninstalled_at
        return self


#: Every `Problem.code` a listing gives, each named for what is wrong.
PROBLEM_CODES = ("gone", "unreadable", "no-module", "not-an-event", "git-too-old", "no-entry",
                 "interpreter-missing", "runner-missing", "other-environment", "shim-moved",
                 "shim-missing", "launcher-missing", "left-shim", "left-hook",
                 "left-hook-taken")


class Report:
    """What a verb did: lines to print, problems found, and chain lines the user adds."""

    __slots__ = ("lines", "problems", "chain", "already")

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.problems: list[str] = []
        #: (repo root, event, hook file, chain line, present)
        self.chain: list[tuple[str, str, str, str, bool]] = []
        #: True when the verb, given a plan's digest, found nothing left to write: it is
        #: already so, and it wrote nothing.
        self.already = False

    def take(self, root: Path, done: gitconf.Sync) -> None:
        self.lines += done.lines
        self.problems += [f"{root}: {p}" for p in done.problems]
        for event, (hook, line, present) in sorted(done.chain.items()):
            self.chain.append((str(root), event, str(hook), line, present))

    @property
    def ok(self) -> bool:
        return not self.problems


#: repo's own two pieces.
COMMIT_RULES = "repo/commit-rules"
COMMIT_PROOF = "repo/commit-proof"
COMMIT_PROOF_REPLAY = "repo/commit-proof-replay"
COMMIT_PROOF_RECORD = "repo/commit-proof-record"
COMMIT_PROOF_SUPPORT = (COMMIT_PROOF_REPLAY, COMMIT_PROOF_RECORD)
#: The config key that makes `add` and `refresh` register a piece in each repo they touch
#: that lacks it: piece id -> key, in the order the pieces are registered.
EVERYWHERE: dict[str, str] = {COMMIT_RULES: "commit_rules.everywhere",
                              COMMIT_PROOF: "commit_proof.everywhere"}


def _seed_commit_rules() -> dict[str, list[str]]:
    return {"tag-pattern": [str(p) for p in _config()["commit_rules.tag_patterns"]]}


def _check_commit_rules(name: str, values: list[str]) -> str | None:
    from moxi_repo.commit_rules import TAG_CHECK_TRAILERS, pattern_problem, switch_problem

    if name == TAG_CHECK_TRAILERS:
        why = switch_problem(values[-1]) if values else None
        return None if why is None else f"--set {name}: {why}"
    if name != "tag-pattern":
        return None
    for value in values:
        why = pattern_problem(value)
        if why is not None:
            return f"--set tag-pattern: {why}"
    return None


def _seed_commit_proof() -> dict[str, list[str]]:
    from moxi_repo.commit_proof import SALT, new_salt

    return {SALT: [new_salt()]}


def _check_commit_proof(name: str, values: list[str]) -> str | None:
    from moxi_repo.commit_proof import SALT, salt_problem

    if name != SALT:
        return None
    # Without a salt the piece refuses every commit, so clearing it is refused too.
    why = salt_problem(values[-1] if values else "")
    return None if why is None else f"--set {SALT}: {why}"


#: Settings a piece starts with in a repo where it is first registered: piece id ->
#: fn() -> {setting: [values]}. A key the same call gives with `--set` (the clearing form
#: included) is not seeded.
SEEDS: dict[str, Callable[[], dict[str, list[str]]]] = {
    COMMIT_RULES: _seed_commit_rules, COMMIT_PROOF: _seed_commit_proof}

#: Checks of a piece's setting values before anything is written: piece id ->
#: fn(setting, values) -> why they are refused, or None. `--set KEY=`, which removes the
#: key, reaches the check as no values.
SETTING_CHECKS: dict[str, Callable[[str, list[str]], str | None]] = {
    COMMIT_RULES: _check_commit_rules, COMMIT_PROOF: _check_commit_proof}


def _commit_rules_lines(repo: Repo, settings: dict[str, list[str]], *, top: Path,
                        enabled: bool) -> list[str]:
    from moxi_repo.commit_rules import rule_lines

    # The lines say what the repo refuses; with the piece off nothing refuses it.
    off = [] if enabled else [f"{COMMIT_RULES} is disabled in this repo: nothing checks "
                              "a commit against the lines below"]
    return off + rule_lines(settings)


def _commit_proof_lines(repo: Repo, settings: dict[str, list[str]], *, top: Path,
                        enabled: bool) -> list[str]:
    from moxi_repo.commit_proof import rule_lines

    return rule_lines(settings, top)


#: The pieces that give a repo commit rules, in the order `rules` prints them: piece id ->
#: fn(repo, the piece's settings there, top=the work tree the command was pointed at,
#: enabled=whether the piece is on there) -> its lines. A repo where none of them is
#: registered has no commit rules.
RULE_LINES: dict[str, Callable[..., list[str]]] = {
    COMMIT_RULES: _commit_rules_lines, COMMIT_PROOF: _commit_proof_lines}


# -- the module's config ------------------------------------------------------------------

def _config():
    """repo's settings as they stand."""
    from moxi import config

    from moxi_repo import settings

    try:
        return settings.load()
    except config.ConfigError as exc:
        raise Failure(f"repo's config can't be read: {exc}") from None


def default_mode() -> str:
    """`git_hooks.mode` from repo's config: auto, config or shim."""
    return str(_config()["git_hooks.mode"])


def everywhere(piece_id: str = COMMIT_RULES) -> bool:
    """Whether repo's config makes `add` and `refresh` register `piece_id` in each repo
    they touch: `commit_rules.everywhere` for the commit-rules piece,
    `commit_proof.everywhere` for the commit-proof piece. False for any other piece."""
    key = EVERYWHERE.get(piece_id)
    return key is not None and bool(_config()[key])


# -- the index ----------------------------------------------------------------------------

def index_path() -> Path:
    from moxi import paths

    return paths.Layout(MODULE).state_dir() / INDEX


class IndexUnreadable(Failure):
    """The index file is there and can't be read as an index. Nothing overwrites it, since
    the repos it names can't be found again from anywhere else. `detail` is what is wrong,
    without the fix."""

    def __init__(self, path: Path, why: str, *, writing: bool = False):
        self.path, self.why = path, why
        self.detail = f"repo's index {path} can't be read ({why})"
        super().__init__(self.detail + ("; the index was not changed" if writing else "")
                         + "; fix or remove it, then index each repo again with: "
                         "moxi repo git-hooks add PATH", reason="index-unreadable")


def _unreadable(path: Path, why: str) -> IndexUnreadable:
    return IndexUnreadable(path, why)


def _parse_index(path: Path, raw: bytes | None) -> dict:
    """The index file's data, `{"repos": {key: entry}}`; raises `IndexUnreadable` when it
    is there and isn't that. No file, or an empty one, is an empty index."""
    if not raw or not raw.strip():
        return {"repos": {}}
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise _unreadable(path, f"not JSON: {exc}") from None
    repos = data.get("repos") if isinstance(data, dict) else None
    if not isinstance(repos, dict) or not all(isinstance(v, dict) for v in repos.values()):
        raise _unreadable(path, 'not {"repos": {key: entry}}')
    return data


def indexed() -> dict[str, dict]:
    """The index: repo key -> {"root", "common_dir"}. Raises `IndexUnreadable` when the
    file is there and can't be read."""
    path = index_path()
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise _unreadable(path, exc.strerror or str(exc)) from None
    return _parse_index(path, raw)["repos"]


def _index_change(fn: Callable[[dict], None]) -> None:
    from moxi import files

    path = index_path()

    def edit(old: bytes | None) -> bytes:
        try:
            data = _parse_index(path, old)
        except IndexUnreadable as exc:
            raise IndexUnreadable(path, exc.why, writing=True) from None
        fn(data["repos"])
        return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)
                + "\n").encode()

    files.update(path, edit)


def indexed_at(path: str | os.PathLike) -> list[str]:
    """The keys of indexed repos whose root, or key, is `path`. A path that no longer
    exists also names a repo when git still lists it as a work tree of that repo's common
    git dir: a linked worktree whose directory was deleted."""
    want = gitconf.key_of(path)
    index = indexed()
    found = [key for key, entry in index.items()
             if gitconf.key_of(entry.get("root", "")) == want or key == want]
    if found or os.path.lexists(path):
        return found
    for key, entry in index.items():
        common = entry.get("common_dir") or key
        if os.path.isdir(common) and any(gitconf.key_of(top) == want
                                         for top, _ in gitconf.worktrees(common)):
            found.append(key)
    return found


def _index_put(repo: Repo) -> None:
    def put(repos: dict) -> None:
        entry = repos.setdefault(repo.key, {})
        entry["root"] = str(repo.root)
        entry["common_dir"] = str(repo.common_dir)

    _index_change(put)


def _index_drop(key: str) -> None:
    def drop(repos: dict) -> None:
        repos.pop(key, None)

    _index_change(drop)


def gone_text(root: str) -> str:
    return f"{root} is no longer a git work tree"


def open_indexed(key: str, entry: dict) -> tuple[Repo | None, str | None]:
    """An index entry's repo, or (None, why it can't be opened).

    The repo is found through its common git dir: from its stored root, else from any
    work tree git lists for that dir, so a removed linked worktree doesn't lose it. A
    path that now resolves to another repo is not this one.
    """
    common = entry.get("common_dir") or key
    root = entry.get("root") or common
    if not os.path.isdir(common):
        return None, gone_text(root)
    tried = [root] + [str(top) for top, bare in gitconf.worktrees(common) if not bare]
    for where in dict.fromkeys(tried):
        if not os.path.isdir(where):
            continue
        try:
            repo = gitconf.resolve(where)
        except gitconf.NotARepo:
            continue
        if repo.key == key:
            return repo, None
    return None, (f"{gone_text(root)}, and git lists no other work tree of its git dir "
                  f"{common}")


def indexed_repos(index: dict | None = None) -> list[tuple[str, dict, Repo | None,
                                                           str | None]]:
    """Each index entry, sorted by key: (key, entry, its repo or None, why it is None)."""
    index = indexed() if index is None else index
    return [(key, entry, *open_indexed(key, entry))
            for key, entry in sorted(index.items())]


# -- helpers ------------------------------------------------------------------------------

def _resolve(path: str | os.PathLike, within: str | None = None) -> Repo:
    try:
        repo = gitconf.resolve(path)
    except gitconf.NotARepo as exc:
        raise Usage(f"no git work tree at {exc}", reason="not-a-repo") from None
    _check_within(repo, within)
    return repo


def _real(path: str | os.PathLike) -> Path:
    return Path(os.path.normcase(os.path.realpath(path)))


def _check_within(repo: Repo, within: str | None) -> None:
    """Refuse (`outside-copy`) a repo whose main work tree, common git dir or hooks dir
    is not inside the folder `within`, each by its real path and whole path parts; a
    `within` that isn't absolute places no folder, so it refuses every repo. None checks
    nothing."""
    if within is None:
        return
    lead = f"This page runs in a copy of Moxi whose home is {within}. It changes no repo"
    if not os.path.isabs(within):
        raise Refused(f"{lead}, since that is not a full path.", reason="outside-copy")
    home = _real(within)
    for what, place in (("", repo.root), ("the git folder of ", repo.common_dir),
                        ("the hooks folder of ", repo.hooks_dir)):
        if not _real(place).is_relative_to(home):
            named = f"{repo.root}" if not what else f"{what}{repo.root}, {place},"
            raise Refused(f"{lead} outside that folder, and {named} is outside it.",
                          reason="outside-copy")


#: Lock file path -> the lock this process's threads queue on before they take that file's
#: lock, which a second thread of one process can't wait on.
_QUEUES: dict[str, threading.RLock] = {}
_QUEUES_GUARD = threading.Lock()


@contextlib.contextmanager
def _hooks_lock(repo: Repo) -> Iterator[None]:
    """Hold the repo's lock (`HOOKS_LOCK`) for the block; raises `Busy` when another
    process, or another thread of this one, holds it past `LOCK_WAIT_S`. A verb takes it
    once per repo, and never while it waits on the committer's lock."""
    from moxi import files

    path = repo.own_dir / HOOKS_LOCK
    with _QUEUES_GUARD:
        queue = _QUEUES.setdefault(os.path.abspath(path), threading.RLock())
    deadline = time.monotonic() + LOCK_WAIT_S
    # a timed acquire can return a little before its timeout on Windows
    while not queue.acquire(timeout=max(0.0, deadline - time.monotonic())):
        if time.monotonic() >= deadline:
            raise _busy(repo, os.getpid())
    try:
        with contextlib.ExitStack() as held:
            try:
                held.enter_context(files.lock(
                    path, timeout_s=max(0.0, deadline - time.monotonic())))
            except files.LockTimeout as exc:
                raise _busy(repo, exc.holder) from None
            yield
    finally:
        queue.release()


def _busy(repo: Repo, holder: int | None) -> Busy:
    who = f"pid {holder}" if holder else "another process"
    return Busy(f"{who} is changing repo's git hooks in {repo.root}; try again in a moment",
                reason="busy")


def _remove_all(repo: Repo, state: State | None = None, *, final: bool = False) -> list[str]:
    """`gitconf.remove_all` under the repo's lock (reading the State there when none is
    given), then the lock file and its folder once the lock is let go: a file held open
    can't be deleted on every system. A lock file another process removed first is fine,
    and so is a folder something else wrote in meanwhile, which stays."""
    with _hooks_lock(repo):
        lines = gitconf.remove_all(repo, state or _state(repo), final=final,
                                   keep=HOOKS_LOCK)
    (repo.own_dir / HOOKS_LOCK).unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        repo.own_dir.rmdir()
    return lines


def _version(*, need: bool = True) -> tuple[int, int, int] | None:
    version = gitconf.git_version()
    if need:
        _floor(version)
    return version


def _floor(version: tuple[int, int, int] | None) -> None:
    """Refuse a git older than the floor, or none."""
    if version is None:
        raise Refused("git is not on PATH, or `git version` gave no version; install git "
                      f"{gitconf.version_text(gitconf.FLOOR)} or later")
    if version < gitconf.FLOOR:
        raise Refused(f"git {gitconf.version_text(version)} is older than "
                      f"{gitconf.version_text(gitconf.FLOOR)}, the oldest repo's git hooks "
                      "support; install a newer git", reason="git-too-old")


def _named(ids: list[str], good: dict, bad: dict) -> list[pieces.Piece]:
    out = []
    for pid in ids:
        if pid in bad:
            raise Refused(f"{pid}'s declaration is refused: {bad[pid]}",
                          reason="declaration-refused")
        if pid not in good:
            raise Usage(f"no installed module declares the piece {pid}; "
                        "see: moxi repo git-hooks available", reason="unknown-piece")
        if good[pid] not in out:
            out.append(good[pid])
    return out


def _state(repo: Repo) -> State:
    try:
        return gitconf.read(repo)
    except gitconf.GitError as exc:
        raise Failure(str(exc), reason="config-unreadable") from None


def _sweep(repo: Repo) -> None:
    _records.sweep(repo.common_dir)


def _trim(repo: Repo) -> None:
    """Delete the git hooks' history files of days past keeping; one that can't be
    deleted is left for the next time."""
    from moxi_repo import _history

    _history.trim(repo.common_dir)


# -- verbs --------------------------------------------------------------------------------

def available() -> dict:
    """Declared pieces of installed modules: {"pieces": [...], "refused": {id: why}}."""
    good, bad = pieces.declared()
    return {"pieces": [good[pid].as_dict() for pid in sorted(good)],
            "refused": dict(sorted(bad.items()))}


def _ids(given: tuple, piece: str | None = None) -> list[str]:
    """Piece ids given one per argument, as lists, or both: `add(path, "a/b", "c/d")` and
    `add(path, ["a/b", "c/d"])` name the same pieces."""
    out: list[str] = []
    for item in (*given, *(() if piece is None else (piece,))):
        for pid in ((item,) if isinstance(item, str) else item):
            if not isinstance(pid, str):
                raise Usage(f"a piece id is a string like owner/name, not {pid!r}")
            if pid not in out:
                out.append(pid)
    return out


def add(path: str | os.PathLike, *piece_ids: str | list[str] | tuple[str, ...],
        mode: str | None = None, sets: list[str] | tuple = (),
        expect: str | None = None, within: str | None = None) -> Report:
    """Register pieces in the repo at `path`; with none, index the repo and write nothing
    else. Each piece id is its own argument, or they come as a list. `mode` pins the mode
    (auto unpins); `sets` are `KEY=VALUE` settings for the named pieces.

    It writes what `plan_add` plans, made under the repo's lock. `expect` is the digest of
    a plan read before (`plan_add`'s): when there is then nothing left to write it writes
    nothing and the report is `already`; when the plan differs it writes nothing and
    raises `Changed`. A `Failure` raised after its first write is `partial`. `within` is
    the folder of a copy of Moxi: a repo not inside it is refused (`outside-copy`) before
    anything is read under the lock or written."""
    piece_ids = tuple(_ids(piece_ids))
    if mode is not None and mode not in gitconf.MODE_SETS:
        raise Usage(f"--mode {mode}: it is one of {', '.join(gitconf.MODE_SETS)}")
    if sets and not piece_ids:
        raise Usage("--set sets a setting of a piece named in the same call; name the piece")
    version = _version()
    repo = _resolve(path, within)
    good, bad = _declared(piece_ids)
    plan = _plan_add(repo, _state(repo), piece_ids, mode, sets, version, good, bad)
    if plan.in_repo or _starts_commit_proof(plan, repo):
        with _hooks_lock(repo):
            plan = _plan_add(repo, _state(repo), piece_ids, mode, sets, version, good, bad)
            report = _write(plan, expect)
            if _starts_commit_proof(plan, repo):
                try:
                    from moxi_repo.proof_record import start

                    start(repo.root)
                except (OSError, RuntimeError, ValueError) as exc:
                    raise Failure(f"could not start the commit proof record in {repo.root}: "
                                  f"{exc}", partial=True) from None
                report.lines.append(f"started the commit proof record in {repo.root}")
    else:
        # A plan that writes nothing in the repo takes no lock there.
        report = _write(plan, expect)
    _sweep(repo)
    _trim(repo)
    return report


def plan_add(path: str | os.PathLike, piece_ids: str | list[str] | tuple[str, ...] = (),
             *, within: str | None = None) -> dict:
    """What `add(path, piece_ids)` would write, read without writing anything or taking a
    lock: `{root, name, is_repo, git_version, mode, indexed, pieces, mode_change,
    own_hooks, in_progress, writes, refusal, digest}`.

    `pieces` is each piece it would register or rewrite, `{id, event, new, implied_by,
    seeds}` (`implied_by` the `everywhere` key that brings it in, `seeds` the names of the
    settings it would seed); `mode` the mode after it; `mode_change` `{from, to}` when the
    repo's mode changes; `own_hooks` the user's own git hooks in the hooks dir; and
    `in_progress` `merge` or `rebase` when one is under way, else None. `writes` is every
    item it writes, in order, as `gitconf.plan_sync` gives them, with `config` items for
    the registrations, settings and mode and an `index` item when the repo joins the index
    (`from` its root there before, when it moved). A value drawn at random as it is written
    (commit-proof's salt) is shown as None. `digest` is the SHA-256 of `{act, root,
    writes}`. `refusal` is `{code, text}` when `add` would refuse, with no `writes` and no
    `digest`. `path` must be absolute (after `~`). `within` refuses a repo outside it, as
    `add` does."""

    def make(repo: Repo, version) -> _Plan:
        ids = tuple(_ids((piece_ids,)))
        good, bad = _declared(ids)
        return _plan_add(repo, _state(repo), ids, None, (), version, good, bad)

    return _planned(path, make, floor=True, within=within)


def _planned(path: str | os.PathLike, make: Callable[[Repo, tuple | None], _Plan], *,
             floor: bool, within: str | None) -> dict:
    """A plan of the repo at the absolute `path`, made by `make(repo, git version)`, as
    `plan_add` returns it; a refusal is the plan's `refusal`. `floor` refuses a git older
    than repo supports, and `within` a repo outside that folder."""
    where = Path(os.path.expanduser(os.fspath(path)))
    view = _plan_view(None, where)
    version = _version(need=False)
    view["git_version"] = version and gitconf.version_text(version)
    try:
        if not where.is_absolute():
            raise Usage(f"{path} is not an absolute path", reason="not-absolute")
        if floor:
            _floor(version)
        repo = _resolve(where)
        view.update(root=str(repo.root), name=repo.root.name, is_repo=True)
        _check_within(repo, within)
        plan = make(repo, version)
    except Failure as exc:
        view["refusal"] = {"code": exc.reason, "text": exc.text}
        return view
    return _plan_view(plan, repo.root)


class _Plan:
    """What one act writes in one repo: `steps` (the index's and the config keys') then
    `sync`'s, the lines its report prints first, and what the plan's reader is shown."""

    __slots__ = ("act", "repo", "steps", "sync", "lines", "pieces", "mode", "mode_change",
                 "indexed", "version")

    def __init__(self, act: str, repo: Repo, version) -> None:
        self.act, self.repo, self.version = act, repo, version
        self.steps: list[gitconf.Step] = []
        self.sync = gitconf.SyncPlan()
        self.lines: list[str] = []
        self.pieces: list[dict] = []
        self.mode: str | None = None
        self.mode_change: dict | None = None
        self.indexed = False

    @property
    def writes(self) -> list[dict]:
        return [item for step in self.steps for item in step.items] + self.sync.writes

    @property
    def nothing(self) -> bool:
        """True when it writes nothing: no item, or only chain lines the user adds."""
        return all(item["place"] == "chain" for item in self.writes)

    @property
    def in_repo(self) -> bool:
        """True when it writes in the repo, not only into the index."""
        return any(item["place"] not in ("index", "chain") for item in self.writes)

    @property
    def digest(self) -> str:
        return _digest(self.act, self.repo.root, self.writes)


def _digest(act: str, root: Path, writes: list[dict]) -> str:
    import hashlib

    text = json.dumps({"act": act, "root": str(root), "writes": writes}, sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plan_view(plan: _Plan | None, root: Path) -> dict:
    """A plan as `plan_add` returns it; with no plan, its fields as for a refusal."""
    view = {"root": str(root), "name": root.name, "is_repo": False, "git_version": None,
            "mode": None, "indexed": False, "pieces": [], "mode_change": None,
            "own_hooks": [], "in_progress": None, "writes": [], "refusal": None,
            "digest": None}
    if plan is None:
        return view
    repo = plan.repo
    version = plan.version or gitconf.git_version()
    view.update(is_repo=True, git_version=version and gitconf.version_text(version),
                mode=plan.mode, indexed=plan.indexed, pieces=plan.pieces,
                mode_change=plan.mode_change, own_hooks=own_hooks(repo, ()),
                in_progress=_in_progress(repo), writes=plan.writes, digest=plan.digest)
    return view


def _in_progress(repo: Repo) -> str | None:
    """`merge` or `rebase` when one is under way in the work tree, else None."""
    if (repo.git_dir / "MERGE_HEAD").exists():
        return "merge"
    if any((repo.git_dir / name).is_dir() for name in ("rebase-merge", "rebase-apply")):
        return "rebase"
    return None


def _declared(piece_ids: tuple) -> tuple[dict, dict]:
    """The declared pieces an add or refresh needs: none when it names none and no
    `everywhere` key is on."""
    if piece_ids or any(map(everywhere, EVERYWHERE)):
        return pieces.declared()
    return {}, {}


def _drawn(piece_id: str) -> set[str]:
    """The settings whose seed is drawn at random as it is written (commit-proof's salt),
    which no plan shows or digests. Every other seed comes from the user's configuration
    and is shown."""
    if piece_id != COMMIT_PROOF:
        return set()
    from moxi_repo.commit_proof import SALT

    return {SALT}


def _is_indexed(repo: Repo) -> bool:
    """Whether the repo is in the index; refuses an index that can't be read, before
    anything is written."""
    try:
        return repo.key in indexed()
    except IndexUnreadable as exc:
        raise IndexUnreadable(exc.path, exc.why, writing=True) from None


def _index_step(repo: Repo) -> list[gitconf.Step]:
    """The index's step when the repo joins it, or its entry there changes."""
    entry = indexed().get(repo.key)
    if entry == {"root": str(repo.root), "common_dir": str(repo.common_dir)}:
        return []
    before = (entry or {}).get("root")
    return [gitconf.Step([gitconf.item("index", None, None, before, str(repo.root))],
                         lambda: _index_put(repo))]


def _plan_add(repo: Repo, state: State, piece_ids: tuple, mode: str | None, sets, version,
              good: dict, bad: dict) -> _Plan:
    """`add`'s plan from `state`; raises the refusal `add` gives, before any write."""
    import copy

    plan = _Plan("add", repo, version)
    named = _named(list(piece_ids), good, bad)
    implied = _implied(state, named, good)
    plan.indexed = _is_indexed(repo)
    plan.mode = state.mode
    if not piece_ids and mode is None and not implied:
        plan.steps += _index_step(repo)
        plan.lines.append(f"indexed {repo.root}")
        return plan
    try:
        planned = pieces.plan_sets(named, list(sets))
    except pieces.SetError as exc:
        raise Usage(str(exc)) from None
    named += implied
    _add_commit_proof_support(state, named, good)
    changes_of = {piece.id: _changes(piece, state, planned) for piece in named}
    mode_set = mode if mode is not None else state.mode_set
    effective = gitconf.pick_mode(mode_set, default_mode(), version)
    if effective == "shim" and repo.hooks_inside:
        events = set(state.events()) | {p.event for p in named}
        problems = []
        for event in sorted(events):
            try:
                shim.check_place(repo.hooks_dir, event, moved=event in state.moved)
            except shim.ShimRefused as exc:
                problems.append(f"{event}: {exc}")
        if problems:
            raise Refused(f"repo can't place its shims in {repo.hooks_dir}; nothing was "
                          "written", lines=problems, reason="shim-place")
    plan.steps += _index_step(repo)
    after = copy.deepcopy(state)
    plan.steps += gitconf.plan_mode(
        repo, after, mode=effective,
        mode_set=mode_set if (mode is not None or state.mode is None) else None)
    plan.mode = effective
    if state.mode is not None and state.mode != effective:
        plan.mode_change = {"from": state.mode, "to": effective}
    for piece in named:
        new = piece.id not in after.pieces
        changes = changes_of[piece.id]
        seeded = sorted(set(changes) - set(planned.get(piece.id, {})))
        plan.steps += gitconf.plan_register(repo, piece, after)
        plan.steps += gitconf.plan_settings(repo, piece.id, changes, after, event=piece.event,
                                            seeded=seeded, drawn=_drawn(piece.id))
        why = EVERYWHERE[piece.id] if piece in implied else None
        plan.lines.append(f"{'added' if new else 'rewrote'} {piece.id} ({piece.event}, "
                          f"{piece.fail}) in {repo.root}" + (f" ({why})" if why else ""))
        plan.pieces.append({"id": piece.id, "event": piece.event, "new": new,
                            "implied_by": why, "seeds": seeded})
    plan.sync = gitconf.plan_sync(repo, after)
    return plan


class _GitFailed(Failure):
    """git failed while a plan was written."""


def _write(plan: _Plan, expect: str | None) -> Report:
    """Write `plan`'s items, in order, and report them. With `expect`, first: nothing to
    write answers `already`, and another digest raises `Changed`."""
    report = Report()
    done = gitconf.Sync()
    done.problems += plan.sync.problems
    done.chain.update(plan.sync.chain)
    if expect is not None and plan.nothing:
        report.already = True
        report.take(plan.repo.root, done)
        return report
    if expect is not None and plan.digest != expect:
        raise Changed(_plan_view(plan, plan.repo.root))
    # A step can make several writes, so a failure partway through the first one is
    # partial too: git's own count of the config writes it made says so.
    wrote, start = False, gitconf.writes_made()
    try:
        for step in plan.steps:
            step.run()
            wrote = True
        for step in plan.sync.steps:
            if step.run is not None:
                done.lines += step.run() or []
                wrote = True
    except gitconf.GitError as exc:
        raise _GitFailed(str(exc), partial=wrote or gitconf.writes_made() != start) from None
    report.lines += plan.lines
    report.take(plan.repo.root, done)
    return report


def _implied(state: State, named: list[pieces.Piece], good: dict) -> list[pieces.Piece]:
    """Each of repo's own pieces whose `everywhere` key is on and that the repo lacks.
    A disabled registration is a registration, so it is left alone."""
    return [good[pid] for pid in EVERYWHERE
            if pid not in state.pieces and pid in good
            and not any(p.id == pid for p in named) and everywhere(pid)]


def _add_commit_proof_support(state: State, named: list[pieces.Piece], good: dict) -> None:
    """Add the missing commit-proof companions beside a planned main piece."""
    if not any(piece.id == COMMIT_PROOF for piece in named):
        return
    present = {piece.id for piece in named}
    for pid in COMMIT_PROOF_SUPPORT:
        if pid in good and pid not in state.pieces and pid not in present:
            named.append(good[pid])


def _starts_commit_proof(plan: _Plan, repo: Repo) -> bool:
    """Whether a completed plan needs a new start entry.

    New companions begin a new record. Naming the main piece also repairs an earlier
    partial add whose companion registrations landed but whose first start did not.
    """
    if any(piece["new"] and piece["id"] in COMMIT_PROOF_SUPPORT
           for piece in plan.pieces):
        return True
    if not any(piece["id"] == COMMIT_PROOF for piece in plan.pieces):
        return False
    from moxi_repo.proof_record import read

    return not read(repo.root).starts


def _changes(piece: pieces.Piece, state: State,
             planned: dict) -> dict[str, list[str] | None]:
    """The settings a call writes for `piece`: its `--set`s, then, on its first
    registration, the seed for every key no `--set` named. Raises `Usage` when a check
    refuses a value, before anything is written."""
    changes = dict(planned.get(piece.id, {}))
    if piece.id not in state.pieces and piece.id in SEEDS:
        for name, values in SEEDS[piece.id]().items():
            if name not in changes and name in piece.settings and values:
                changes[name] = list(values)
    check = SETTING_CHECKS.get(piece.id)
    if check is not None:
        for name, values in changes.items():
            why = check(name, values or [])
            if why is not None:
                raise Usage(f"{piece.id}: {why}; nothing was written", reason="seed-refused")
    return changes


def remove(path: str | os.PathLike, *piece_ids: str | list[str] | tuple[str, ...],
           piece: str | None = None) -> Report:
    """Remove pieces from the repo at `path`, given as `add` takes them or as `piece=`;
    with none, everything repo wrote there. On a path that no longer exists, drop its
    index entry and its records."""
    piece_ids = tuple(_ids(piece_ids, piece))
    support = set(COMMIT_PROOF_SUPPORT)
    if support.intersection(piece_ids) and COMMIT_PROOF not in piece_ids:
        raise Usage(f"a commit-proof support piece goes with {COMMIT_PROOF}; remove it with: "
                    f"moxi repo git-hooks remove {_arg(path)} {COMMIT_PROOF}")
    report = Report()
    where = Path(path)
    if not where.exists():
        gone = indexed_at(where)
        if not gone:
            raise Usage(f"{path} doesn't exist and no indexed repo was there")
        if piece_ids:
            raise Usage(f"{path} doesn't exist; remove the whole repo with: "
                        f"moxi repo git-hooks remove {_arg(path)}")
        _drop_stale(path, gone, report, why="it no longer exists")
        return report
    repo = _resolve(path)
    stale = [key for key in indexed_at(where) if key != repo.key]
    if stale:
        # An indexed repo was here and is gone; the path is now inside another repo,
        # which this call leaves alone.
        if piece_ids:
            raise Usage(f"{path} is indexed as a repo that is no longer there, and is now "
                        f"inside {repo.root}; drop it first with: "
                        f"moxi repo git-hooks remove {_arg(path)}")
        _drop_stale(path, stale, report,
                    why=f"that repo is gone and {repo.root}, which was left as it is, "
                    "holds the path now")
        return report
    if not piece_ids:
        try:
            report.lines += _remove_all(repo)
        except gitconf.GitError as exc:
            raise Failure(str(exc)) from None
        _records.close_repo(repo.common_dir)
        _index_drop(repo.key)
        report.lines.append(f"removed repo's git hooks from {repo.root}")
        return report
    with _hooks_lock(repo):
        state = _state(repo)
        if COMMIT_PROOF in piece_ids:
            piece_ids = tuple(dict.fromkeys((*piece_ids, *(pid for pid in
                COMMIT_PROOF_SUPPORT if pid in state.pieces))))
        for pid in piece_ids:
            if pid not in state.pieces:
                raise Usage(f"{pid} is not registered in {repo.root}")
        try:
            for pid in piece_ids:
                gitconf.remove_piece(repo, pid, state)
                _records.close_piece(repo.common_dir, pid)
                report.lines.append(f"removed {pid} from {repo.root}")
            report.take(repo.root, gitconf.sync(repo, state))
        except gitconf.GitError as exc:
            raise Failure(str(exc)) from None
    _sweep(repo)
    return report


def _drop_stale(path, keys: list[str], report: Report, *, why: str) -> None:
    """Drop index entries whose repo is gone, with their records; an entry whose repo is
    still there elsewhere gets its root corrected and a problem naming it."""
    index = indexed()
    for key in keys:
        repo, _ = open_indexed(key, index.get(key, {}))
        if repo is not None:
            _index_put(repo)
            report.problems.append(
                f"{path} is not where its repo is: the repo indexed there is at "
                f"{repo.root}; to remove repo's git hooks from it run: "
                f"moxi repo git-hooks remove {_arg(repo.root)}")
            continue
        _records.close_repo(index.get(key, {}).get("common_dir") or key)
        _index_drop(key)
        report.lines.append(f"dropped {path} from the index; {why}")


def enable(path: str | os.PathLike, piece_id: str, *, expect: str | None = None,
           within: str | None = None) -> Report:
    """Turn a registered piece on in the repo at `path`. It writes what `plan_enable`
    plans, made under the repo's lock; `expect` and `within` are as `add` takes them."""
    repo = _resolve(path, within)
    with _hooks_lock(repo):
        report = _write(_plan_enable(repo, _state(repo), piece_id, None), expect)
    if not report.already:
        report.lines.append(f"enabled {piece_id} in {repo.root}")
    _sweep(repo)
    return report


def plan_enable(path: str | os.PathLike, piece_id: str, *, within: str | None = None
                ) -> dict:
    """What `enable(path, piece_id)` would write, read as `plan_add` reads it, and in its
    shape. A piece not registered there is the refusal `not-registered`."""
    return _planned(path, lambda repo, version: _plan_enable(repo, _state(repo), piece_id,
                                                              version),
                    floor=False, within=within)


def _plan_enable(repo: Repo, state: State, piece_id: str, version) -> _Plan:
    import copy

    if piece_id not in state.pieces:
        raise Usage(f"{piece_id} is not registered in {repo.root}", reason="not-registered")
    plan = _Plan("enable", repo, version)
    plan.indexed = _is_indexed(repo)
    plan.mode = state.mode
    after = copy.deepcopy(state)
    plan.steps += gitconf.plan_enabled(repo, piece_id, enabled=True, state=after)
    plan.pieces.append({"id": piece_id, "event": last(state.pieces[piece_id], "event"),
                        "new": False, "implied_by": None, "seeds": []})
    plan.sync = gitconf.plan_sync(repo, after)
    return plan


def disable(path: str | os.PathLike, piece_id: str) -> Report:
    """Turn a registered piece off in the repo at `path`, closing its doctor record."""
    repo = _resolve(path)
    report = Report()
    with _hooks_lock(repo):
        state = _state(repo)
        if piece_id not in state.pieces:
            raise Usage(f"{piece_id} is not registered in {repo.root}", reason="not-registered")
        try:
            gitconf.set_enabled(repo, piece_id, enabled=False, state=state)
            # The record, its ledger key, then the flag.
            _records.close_piece(repo.common_dir, piece_id)
            gitconf.clear_recorded(repo, piece_id, state)
            report.take(repo.root, gitconf.sync(repo, state))
        except gitconf.GitError as exc:
            raise Failure(str(exc)) from None
    report.lines.append(f"disabled {piece_id} in {repo.root}")
    _sweep(repo)
    _trim(repo)
    return report


def refresh(path: str | os.PathLike | None = None, *, expect: str | None = None,
            within: str | None = None) -> Report:
    """Re-read declarations, git's version and the interpreter, and rewrite every entry,
    shim and launcher of one repo or every indexed repo by the rewrite rule; then sweep.

    In each repo it writes what `plan_refresh` plans, made under that repo's lock.
    `expect`, as `add` takes it, needs `path`; with it, a git failure raises (`partial`
    once something was written) where without it the failure is a problem of the report.
    `within`, as `add` takes it, needs `path` too."""
    if expect is not None and path is None:
        raise Usage("a plan's digest is of one repo; name its path")
    if within is not None and path is None:
        raise Usage("a copy's folder is checked against one repo; name its path")
    version = _version()
    report = Report()
    if path is not None:
        repos = [_resolve(path, within)]
    else:
        repos = []
        for key, entry, repo, why in indexed_repos():
            if repo is None:
                report.problems.append(f"{why}; run: moxi repo git-hooks remove "
                                       f"{_arg(entry.get('root') or key)}")
            else:
                repos.append(repo)
    good, bad = pieces.declared()
    default = default_mode()
    for repo in repos:
        try:
            with _hooks_lock(repo):
                done = _refresh_one(repo, report, good, bad, default, version, expect)
        except Busy as exc:
            if path is not None:
                raise
            report.problems.append(exc.text)
            continue
        if not done:
            continue
        _sweep(repo)
        _trim(repo)
        if not report.already:
            report.lines.append(f"refreshed {repo.root}")
    if path is None:
        _records.sweep()
    return report


def plan_refresh(path: str | os.PathLike, *, within: str | None = None) -> dict:
    """What `refresh(path)` would write, read as `plan_add` reads it, and in its shape;
    `pieces` names each piece it registers (its `everywhere` key on) or whose declared
    keys it puts back."""

    def make(repo: Repo, version) -> _Plan:
        good, bad = pieces.declared()
        return _plan_refresh(repo, _state(repo), good, bad, default_mode(), version, [])

    return _planned(path, make, floor=True, within=within)


def _plan_refresh(repo: Repo, state: State, good: dict, bad: dict, default: str, version,
                  problems: list[str]) -> _Plan:
    """`refresh`'s plan in one repo, from `state`; adds to `problems` each registration
    it leaves as it is. Raises `Usage` when a seed is refused."""
    import copy

    plan = _Plan("refresh", repo, version)
    plan.indexed = _is_indexed(repo)
    plan.steps += _index_step(repo)
    after = copy.deepcopy(state)
    implied = _implied(state, [], good)
    planned = list(implied)
    _add_commit_proof_support(state, planned, good)
    for piece in planned:
        changes = _changes(piece, state, {})
        plan.steps += gitconf.plan_register(repo, piece, after)
        plan.steps += gitconf.plan_settings(repo, piece.id, changes, after, event=piece.event,
                                            seeded=set(changes), drawn=_drawn(piece.id))
        why = EVERYWHERE.get(piece.id) if piece in implied else None
        plan.lines.append(f"added {piece.id} ({piece.event}, {piece.fail}) in "
                          f"{repo.root}" + (f" ({why})" if why else ""))
        plan.pieces.append({"id": piece.id, "event": piece.event, "new": True,
                            "implied_by": why, "seeds": sorted(changes)})
    for pid in sorted(state.pieces):
        if pid in good:
            steps = gitconf.plan_register(repo, good[pid], after)
            plan.steps += steps
            if steps:
                plan.pieces.append({"id": pid, "event": good[pid].event, "new": False,
                                    "implied_by": None, "seeds": []})
        elif pid in bad:
            problems.append(f"{repo.root}: {pid}'s declaration is refused "
                            f"({bad[pid]}); its registration is left as it is")
        else:
            problems.append(
                f"{repo.root}: no installed module declares {pid}; remove it with: "
                f"moxi repo git-hooks remove {_arg(repo.root)} {pid}")
    effective = gitconf.pick_mode(state.mode_set, default, version)
    plan.mode = effective
    if effective != state.mode:
        if state.mode:
            plan.lines.append(f"{repo.root}: {state.mode} mode to {effective} "
                              f"(git {gitconf.version_text(version)})")
            plan.mode_change = {"from": state.mode, "to": effective}
        plan.steps += gitconf.plan_mode(repo, after, mode=effective)
    plan.sync = gitconf.plan_sync(repo, after)
    return plan


def _refresh_one(repo: Repo, report: Report, good: dict, bad: dict, default: str,
                 version, expect: str | None = None) -> bool:
    """`refresh`'s writes in one repo, under its lock; False when a problem stopped them,
    which is then the report's. With `expect`, a refusal, a changed plan and a git failure
    raise."""
    state = _state(repo)
    try:
        plan = _plan_refresh(repo, state, good, bad, default, version, report.problems)
    except Usage as exc:
        if expect is not None:
            raise
        report.problems.append(f"{repo.root}: {exc.text}")
        return False
    try:
        done = _write(plan, expect)
    except _GitFailed as exc:
        if expect is not None:
            raise
        report.problems.append(f"{repo.root}: {exc.text}")
        return False
    if _starts_commit_proof(plan, repo):
        try:
            from moxi_repo.proof_record import start

            start(repo.root)
        except (OSError, RuntimeError, ValueError) as exc:
            text = f"could not start the commit proof record in {repo.root}: {exc}"
            if expect is not None:
                raise Failure(text, partial=True) from None
            report.lines += done.lines
            report.problems += done.problems + [f"{repo.root}: {text}"]
            report.chain += done.chain
            return False
        done.lines.append(f"started the commit proof record in {repo.root}")
    report.lines += done.lines
    report.problems += done.problems
    report.chain += done.chain
    report.already = report.already or done.already
    return True


# -- other modules' installs and uninstalls, and repo's own -------------------------------

def module_of(name: str) -> str:
    """The module a piece id or a spec name belongs to: the part before its `/`."""
    return name.split("/", 1)[0]


def _declares_otherwise(section: dict[str, list], piece: pieces.Piece) -> bool:
    """True when the registration's declared keys differ from the declaration's."""
    return any(section.get(var) != [value] for var, value in piece.registration().items())


def _unreadable_repo(key: str, entry: dict) -> str | None:
    """Why an indexed repo that `open_indexed` couldn't open is still there: its root
    exists, so it isn't gone, but git can't read it (a broken config, say). None when the
    repo is gone: its root no longer exists, or is now another repo's or no repo's."""
    root = entry.get("root") or key
    if not os.path.isdir(root) or not os.path.isdir(entry.get("common_dir") or key):
        return None
    try:
        gitconf.resolve(root)
    except gitconf.NotARepo as exc:
        return str(exc)
    return None


def install_module(module: str) -> Report:
    """What `on_install` does after module `module`'s install or upgrade: in every indexed
    repo, rewrite each registered piece of that module that its declaration now gives
    otherwise, by the rewrite rule, and remove each one it no longer declares as `remove`
    does, with a line naming the piece and the repo. A piece whose declaration is refused
    is left as it is, with a problem. Raises `IndexUnreadable` when the index can't be
    read; one repo's problem is a problem of the report."""
    report = Report()
    index = indexed()
    if not index:
        return report
    good, bad = pieces.declared()
    for key, entry, repo, why in indexed_repos(index):
        if repo is None:
            # A repo that is gone is the doctor's row and `refresh`'s problem.
            problem = _unreadable_repo(key, entry)
            if problem:
                report.problems.append(f"{problem}, so it is left as it is")
            continue
        try:
            with _hooks_lock(repo):
                mine = _install_in(repo, module, good, bad, report)
        except Busy as exc:
            report.problems.append(f"{exc.text}; {module}'s pieces there are left as they "
                                   "are until the next refresh")
            continue
        except (gitconf.GitError, OSError) as exc:
            report.problems.append(f"{repo.root}: {exc}")
            continue
        if mine:
            _sweep(repo)
    return report


def _install_in(repo: Repo, module: str, good: dict, bad: dict, report: Report) -> list[str]:
    """`install_module`'s writes in one repo, under its lock: the module's registered
    piece ids."""
    state = gitconf.read(repo)
    mine = sorted(pid for pid in state.pieces if module_of(pid) == module)
    changed = False
    for pid in mine:
        if pid in good:
            if _declares_otherwise(state.pieces[pid], good[pid]):
                gitconf.register(repo, good[pid], state)
                report.lines.append(f"rewrote {pid} ({good[pid].event}, "
                                    f"{good[pid].fail}) in {repo.root}")
                changed = True
        elif pid in bad:
            report.problems.append(f"{repo.root}: {pid}'s declaration is refused "
                                   f"({bad[pid]}); its registration is left as it is")
        else:
            gitconf.remove_piece(repo, pid, state)
            _records.close_piece(repo.common_dir, pid)
            report.lines.append(f"removed {pid} from {repo.root}: {module} no "
                                "longer declares it")
            changed = True
    if changed:
        report.take(repo.root, gitconf.sync(repo, state))
    return mine


def uninstall_module(module: str) -> Report:
    """What `on_uninstall` does when module `module` is uninstalled: in every indexed repo,
    remove each of its registered pieces as `remove` does, and forget each of its specs,
    saved or only in the repo's state file, as `remove_spec` does. Raises
    `IndexUnreadable` when the index can't be read; one repo's problem is a problem of the
    report."""
    from moxi import files

    from moxi_repo import committer

    report = Report()
    index = indexed()
    for key, entry, repo, why in indexed_repos(index):
        if repo is None:
            # The sweep clears a gone repo's records once its git dir is gone.
            problem = _unreadable_repo(key, entry)
            if problem:
                report.problems.append(f"{problem}, so {module}'s pieces and specs are "
                                       "left there")
            continue
        try:
            # Released before the committer's lock is taken for the specs below.
            with _hooks_lock(repo):
                state = gitconf.read(repo)
                mine = sorted(pid for pid in state.pieces if module_of(pid) == module)
                for pid in mine:
                    gitconf.remove_piece(repo, pid, state)
                    _records.close_piece(repo.common_dir, pid)
                    report.lines.append(f"removed {pid} from {repo.root}: {module} is "
                                        "uninstalled")
                if mine:
                    report.take(repo.root, gitconf.sync(repo, state))
            names = (set(committer.saved_names(repo.common_dir))
                     | set(committer.read_state(repo.common_dir)["specs"]))
            for name in sorted(n for n in names if module_of(n) == module):
                report.lines += committer.remove_spec(repo.root, name)
        except Busy as exc:
            report.problems.append(f"{exc.text}; {module}'s pieces and specs there are left "
                                   "as they are")
            continue
        except files.LockTimeout as exc:
            report.problems.append(f"{repo.root}: a committer pass holds {exc.path}, so "
                                   f"{module}'s specs are left; forget each with: "
                                   f"moxi repo specs remove {_arg(repo.root)} NAME")
            continue
        except (gitconf.GitError, committer.SpecError, OSError) as exc:
            report.problems.append(f"{repo.root}: {exc}")
            continue
        _sweep(repo)
    return report


def chain_holders(repo: Repo) -> list[tuple[str, Path]]:
    """Each (event, git hook file) in a hooks dir outside the repo's git dir that holds
    repo's chain line."""
    if repo.hooks_inside:
        return []
    return [(event, hook) for event in sorted(EVENTS)
            for hook in gitconf.chain_hooks(repo, event)
            if gitconf.holds_chain_line(hook, event)]


def _shims_to_remove(repo: Repo) -> bool:
    """True when `remove_all` has shims of repo's to take out of the git dir: in the hooks
    dir when it is inside it, or in `<common git dir>/hooks` when git reads another."""
    return bool((repo.hooks_inside and shim.our_shims(repo.hooks_dir))
                or (repo.stray_dir is not None and shim.our_shims(repo.stray_dir)))


def _wrote_in(repo: Repo, state: gitconf.State) -> bool:
    """True when `remove_all` has something of repo's to remove there: a config key, a
    shim, a git hook it moved aside, or `<common git dir>/moxi-repo/`."""
    return bool(state.sections or state.entries or state.moved or repo.own_dir.exists()
                or _shims_to_remove(repo) or shim.our_shims(repo.hooks_dir))


def _removing(repo: Repo, state: gitconf.State) -> str:
    """What `remove_all` is about to remove from the repo's git dir, in words, for its
    line."""
    parts = []
    if state.sections or state.entries:
        parts.append("config keys")
    if state.entries or _shims_to_remove(repo):
        parts.append("git hooks")
    if repo.launcher.exists():
        parts.append("launcher")
    elif not parts and repo.own_dir.exists():
        parts.append(f"{repo.own_dir.name}/ dir")
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else "nothing"


def _left_outside(repo: Repo, moved: set[str]) -> list[str]:
    """A line for each git hook repo moved aside (an event in `moved`) that is in a hooks
    dir outside the git dir, which `remove_all` doesn't move back: it takes only its own
    shims out of such a dir."""
    if repo.hooks_inside:
        return []
    out = []
    for event in sorted(moved):
        local, hook = repo.hooks_dir / (event + shim.LOCAL), repo.hooks_dir / event
        if local.exists() or local.is_symlink():
            out.append(f"{local} may be the git hook repo moved aside for {event}, left as "
                       f"it is outside {repo.common_dir}; repo no longer records it, so "
                       f"move it back to {hook} or delete it")
    return out


class Teardown(Report):
    """`teardown`'s report, which also names each repo it cleaned."""

    __slots__ = ("cleaned",)

    def __init__(self) -> None:
        super().__init__()
        #: The root of each repo whose git hooks it removed and that it dropped from the
        #: index.
        self.cleaned: list[str] = []


def teardown() -> Teardown:
    """What repo's own uninstall does: for every indexed repo, what `remove PATH` does (its
    sections, entries, shims with each `.local` moved back, the launcher and
    `<common git dir>/moxi-repo/`), naming each git hook file that still holds a chain line
    for the user to delete; an indexed path that is no longer a repo is dropped from the
    index with one line. When that repo's common git dir is still there with no work tree,
    what repo wrote in it goes too, through `git --git-dir`, and the line says what went;
    where git reads that git dir's hooks from a dir outside it, only repo's shims there
    are removed, and the report says so and names each chain line and moved git hook left
    there. Then every doctor record repo has open is cleared.

    It first opens and reads every indexed repo, and when one can't be read (a config git
    can't read, say) it removes nothing and the report names that repo. A step that still
    fails once removing began stops it there: that repo and the rest stay indexed with
    their records, and the report's `cleaned` names the repos already cleaned. Raises
    `IndexUnreadable` when the index can't be read."""
    report = Teardown()
    plan: list[tuple[str, dict, Repo | None, str | None, gitconf.State | None,
                     list[tuple[str, Path]], Repo | None]] = []
    for key, entry, repo, why in indexed_repos():
        left = None
        if repo is None:
            problem = _unreadable_repo(key, entry)
            if problem:
                report.problems.append(f"{problem}, so repo can't clean it")
                continue
            # A git dir still there with no work tree keeps repo's keys, which a work
            # tree added later would run.
            left = gitconf.git_dir_only(entry.get("common_dir") or key)
        target = repo or left
        try:
            state = gitconf.read(target) if target is not None else None
            found = chain_holders(target) if target is not None else []
        except (gitconf.GitError, OSError) as exc:
            report.problems.append(f"{repo.root if repo is not None else left.common_dir}: "
                                   f"{exc}, so repo can't clean it")
            continue
        if left is not None and not _wrote_in(left, state):
            target = None
        plan.append((key, entry, target, why, state, found, left))
    if not report.ok:
        return report
    held: list[tuple[str, Path]] = []
    # Read once every removal is done, so a moved git hook in a hooks dir another indexed
    # repo shares, which that repo's cleaning has just moved back, isn't named.
    outside: list[tuple[Repo, set[str]]] = []
    for key, entry, repo, why, state, found, left in plan:
        gone = why is not None
        root = (entry.get("root") or key) if gone else str(repo.root)
        try:
            if gone:
                line = f"dropped {root} from the index: {why}"
                moved = set(state.moved) if state is not None else set()
                if repo is not None:
                    what = _removing(repo, state)
                    shims = not repo.hooks_inside and shim.our_shims(repo.hooks_dir)
                    report.lines += _remove_all(repo, state, final=True)
                    line += f"; removed repo's {what} from {repo.common_dir} too"
                    if not repo.hooks_inside:
                        line += (f"; its hooks dir {repo.hooks_dir} is outside that git dir, "
                                 "so repo removed "
                                 + ("only its shims there" if shims else "nothing there"))
                _records.close_repo(entry.get("common_dir") or key)
                _index_drop(key)
                report.lines.append(line)
                held += found
                if left is not None:
                    outside.append((left, moved))
                continue
            report.lines += _remove_all(repo, state, final=True)
            _records.close_repo(repo.common_dir)
            _index_drop(key)
        except (gitconf.GitError, OSError, IndexUnreadable, Busy) as exc:
            report.problems.append(f"{root}: {exc}; repo stopped there, so it and the "
                                   "repos after it are left as they are")
            break
        report.lines.append(f"removed repo's git hooks from {root}")
        report.cleaned.append(root)
        held += found
    for event, hook in held:
        report.lines.append(f"{hook} still holds repo's chain line for {event}, which does "
                            "nothing now; delete that line")
    for left, moved in outside:
        report.lines += _left_outside(left, moved)
    if report.ok:
        _records.close_all()
    return report


# -- committer specs ----------------------------------------------------------------------

def specs(path: str | os.PathLike | None = None, *, sweep: bool = True) -> list[dict]:
    """Each indexed repo, or the one at `path`, with its saved specs and the specs that ran
    there without being saved, each with its last result (`moxi repo specs --json`). Runs
    the record sweep for each repo first, unless `sweep` is false: then nothing is
    written. A saved spec's `last_commit` is its author's newest commit, `{"sha",
    "time"}`, or None; a spec not saved names no author, so its `last_commit` is None."""
    from moxi_repo import committer

    if path is not None:
        repos = [_resolve(path)]
    else:
        repos = [repo for _, _, repo, _ in indexed_repos() if repo is not None]
    out = []
    for repo in repos:
        if sweep:
            _sweep(repo)
        try:
            listed = committer.listing(repo.root)
        except committer.SpecError as exc:
            raise Failure(str(exc)) from None
        if path is None and not listed:
            continue
        for item in listed:
            author = (item.get("spec") or {}).get("author")
            found = committer.last_commit(repo.root, tuple(author)) if author else None
            item["last_commit"] = (None if found is None
                                   else {"sha": found[0], "time": found[1]})
        out.append({"root": str(repo.root), "common_dir": str(repo.common_dir),
                    "specs": listed})
    return out


def forget_spec(path: str | os.PathLike, name: str) -> Report:
    """Forget a spec in the repo at `path`, saved or not: its saved section, its state-file
    entry and its doctor records (`moxi repo specs remove`)."""
    from moxi import files

    from moxi_repo import committer

    repo = _resolve(path)
    try:
        lines = committer.remove_spec(repo.root, name)
    except files.LockTimeout as exc:
        raise Busy(f"a committer pass holds {exc.path}; try again") from None
    except committer.SpecError as exc:
        raise Failure(str(exc)) from None
    if not lines:
        raise Usage(f"no spec named {name} in {repo.root}; see: "
                    f"moxi repo specs {_arg(repo.root)}")
    report = Report()
    report.lines += lines
    _sweep(repo)
    return report


# -- reading ------------------------------------------------------------------------------

def rules(path: str | os.PathLike, *, proof: bool = True) -> list[str]:
    """What a committer in the repo at `path` must know, as the lines `moxi repo rules`
    prints: a heading naming the work tree `path` is in, then the lines of each
    registered piece in `RULE_LINES`, the commit-proof piece's `Commit-Check` line last.
    With none of those pieces registered, one line saying the repo has no commit rules.

    The pieces and their settings are the repo's, shared by all its work trees; the
    `Commit-Check` line is for the index of the work tree `path` is in, since a linked
    work tree has its own. A disabled piece is still registered, so its lines print.
    With `proof` false the commit-proof piece gives no line, so nothing is written (its
    line runs `git write-tree`)."""
    repo = _resolve(path)
    top = gitconf.work_tree(path)
    state = _state(repo)
    if not any(pid in state.pieces for pid in RULE_LINES):
        return [f"no commit rules for {top}"]
    return [f"commit rules for {top}", *rule_lines_of(repo, state, top=top, proof=proof)]


def proof(path: str | os.PathLike, range_: str, *, within: str | None = None) -> Proof:
    """The commit proof of ``range_``, oldest commit first, in the repo holding ``path``."""
    repo = _resolve(path, within)
    top = gitconf.work_tree(path)
    state = _state(repo)
    present = COMMIT_PROOF in state.pieces
    needed = [COMMIT_PROOF_REPLAY, COMMIT_PROOF_RECORD]
    missing = [pid for pid in needed if pid not in state.pieces]
    problem = None
    if present and missing:
        names = ", ".join(missing)
        problem = (f"commit proof needs {names}; add it with: moxi repo git-hooks add "
                   f"{_arg(top)} {COMMIT_PROOF}")
    from moxi_repo.proof_read import read

    try:
        return read(top, range_, present=present, problem=problem)
    except (RuntimeError, ValueError) as exc:
        raise Usage(str(exc)) from None


def rule_lines_of(repo: Repo, state: State, *, top: Path, proof: bool = True) -> list[str]:
    """The lines `rules` prints under its heading, from a repo and the `State` already
    read from it: each registered piece's of `RULE_LINES`, for the work tree `top`. With
    `proof` false the commit-proof piece gives none; then no git runs and nothing is
    written."""
    lines = []
    for pid in RULE_LINES:
        if pid not in state.pieces or (pid == COMMIT_PROOF and not proof):
            continue
        section = state.pieces[pid]
        lines += RULE_LINES[pid](repo, settings_of(section), top=top,
                                 enabled=enabled(section))
    return lines


def own_hooks(repo: Repo, events) -> list[str]:
    """The git events not in `events` whose git hook in the repo's hooks dir is the user's
    own: a runnable file named for the event that is not repo's shim. One listing of the
    hooks dir; a sample (`pre-commit.sample`) is named for no event."""
    try:
        names = sorted(entry.name for entry in os.scandir(repo.hooks_dir))
    except OSError:
        return []
    return [name for name in names if name in EVENTS and name not in events
            and _runnable(repo.hooks_dir / name)
            and shim.shim_event(repo.hooks_dir / name) is None]


def status(path: str | os.PathLike | None = None, *, with_rules: bool = False
           ) -> list[dict]:
    """Each indexed repo, or the one at `path`: its git hooks as `git-hooks list --json`
    prints them. Each repo's `pieces` lists every registered piece with its id, event,
    enabled, fail policy, order, settings and whether a doctor record of it is open; its
    `events` how git reaches each event's pieces (`via`), the existing git hook
    (`existing`, a sentence; `existing_hook`, the path of the user's own git hook that runs
    after the pieces, or alone while each of them is disabled, None in launcher mode and
    when there is none), and `command`, the text git runs for it as repo wrote it (the
    config entry's command, the shim, or the launcher; None when it can't be read or
    nothing of repo's runs); its `own_hooks` (`own_hooks`); and its `records` each doctor
    record repo has open for it (`_records.open_of`). Each of its `problems` is a
    `Problem`.

    `with_rules` adds, for each repo that can be opened, `rules`: the lines `rules` prints
    for its main work tree under its heading, without the commit-proof piece's line, built
    from the config already read, so no git runs for them and nothing is written (None
    when they can't be built); and `proof`, whether the commit-proof piece is registered
    there."""
    version = _version(need=False)
    index = indexed()
    if path is not None:
        targets = [(None, _resolve(path), None)]
    else:
        targets = [(key, repo, why) for key, _, repo, why in indexed_repos(index)]
    good, _ = pieces.declared()
    out = []
    for key, repo, why in targets:
        if repo is None:
            entry = index[key]
            root = entry.get("root") or key
            common = entry.get("common_dir") or key
            # Gone when its folder or its git dir no longer exists; else git can't read
            # what is there now.
            if not os.path.isdir(root) or not os.path.isdir(common):
                code, detail = "gone", why
            else:
                code, detail = "unreadable", _unreadable_repo(key, entry) or why
            out.append({"root": root, "common_dir": entry.get("common_dir"),
                        "indexed": True, "pieces": [], "events": {}, "own_hooks": [],
                        "records": _records.open_of(common),
                        "problems": [Problem(detail,
                                             f"moxi repo git-hooks remove {_arg(root)}",
                                             state="warn", code=code)]})
            continue
        out.append(_status_of(repo, in_index=repo.key in index, version=version, good=good,
                              with_rules=with_rules))
    return out


def _status_of(repo: Repo, *, in_index: bool, version, good: dict,
               with_rules: bool = False) -> dict:
    from moxi_repo import _uninstalls

    state = _state(repo)
    problems: list[Problem] = []
    left: dict[str, float] | None = None
    listed = []
    for pid, section in state.pieces.items():
        listed.append({"id": pid, "event": last(section, "event"),
                       "enabled": enabled(section), "fail": fail_policy(section),
                       "order": order_of(section), "settings": settings_of(section),
                       "recorded": "recorded" in section, "declared": pid in good})
        if pid not in good:
            # Enabled and closed, it refuses every event it runs on.
            closing = enabled(section) and fail_policy(section) == "closed"
            if left is None:
                left = _uninstalls.read()
            problems.append(Problem(f"{pid} is registered but no installed module "
                                    "declares it",
                                    f"moxi repo git-hooks remove {_arg(repo.root)} {pid}",
                                    state="fail" if closing else "warn",
                                    how="remove it with", code="no-module", piece=pid,
                                    event=last(section, "event"),
                                    uninstalled_at=left.get(module_of(pid))))
        if last(section, "event") not in EVENTS:
            problems.append(Problem(f"{pid} names {last(section, 'event')!r}, not a git "
                                    "event", state="warn", code="not-an-event", piece=pid,
                                    event=last(section, "event")))
    listed.sort(key=lambda p: (p["event"] or "", p["order"], p["id"]))
    mode = state.mode
    if mode == "config" and version is not None and version < gitconf.CONFIG_FROM:
        # refresh keeps config mode when the repo or the module's default pins it, so
        # then the fix is the pin to shim mode.
        try:
            default = default_mode()
        except Failure:
            default = "auto"  # refresh itself then names the config that can't be read
        pinned = gitconf.pick_mode(state.mode_set, default, version) == "config"
        if pinned:
            fix = f"moxi repo git-hooks add {_arg(repo.root)} --mode shim"
        else:
            fix = f"moxi repo git-hooks refresh {_arg(repo.root)}"
        problems.append(Problem(f"git {gitconf.version_text(version)} runs no config "
                                "entries, so no piece runs here", fix, code="git-too-old",
                                refresh=not pinned))
    events = {}
    ours = shim.our_shims(repo.hooks_dir)
    python, runner = gitconf.interpreter(), gitconf.runner_file()
    running = state.events()
    for event in sorted({p["event"] for p in listed if p["event"] in EVENTS}):
        info: dict = {"pieces": [p["id"] for p in listed if p["event"] == event],
                      "via": None, "existing": None, "existing_hook": None,
                      "chain_line": None, "command": None}
        hook = repo.hooks_dir / event
        if event not in running:
            # Every piece of it is disabled, so nothing of repo's is there to check.
            info["existing"] = str(hook) if _runnable(hook) else None
            if _runnable(hook) and shim.shim_event(hook) is None:
                info["existing_hook"] = str(hook)
        elif mode == "config":
            info["via"] = "config entry"
            command = state.entries.get(event)
            if command is None:
                problems.append(Problem(f"{event} has pieces but no config entry",
                                        f"moxi repo git-hooks refresh {_arg(repo.root)}",
                                        code="no-entry", event=event, refresh=True))
            else:
                info["command"] = command
                problems += _guard_problems(event, command, python, runner, repo.root)
            if _runnable(hook) and shim.shim_event(hook) is None:
                info["existing"] = f"{hook}, run by git after the pieces"
                info["existing_hook"] = str(hook)
        elif repo.hooks_inside:
            info["via"] = "shim"
            mine = ours.get(event, [])
            local = repo.hooks_dir / (event + shim.LOCAL)
            if hook in mine:
                text = hook.read_text(encoding="utf-8", errors="replace")
                info["command"] = text
                problems += _guard_problems(event, text, python, runner, repo.root)
            elif mine:
                # A manager that moves a hook aside as `<event>.legacy` runs it from its
                # own hook; one that renames it anything else (`.old`) doesn't.
                runs = mine[0].name == event + shim.LEGACY
                problems.append(Problem(
                    f"{event}: another tool's git hook took {hook}, and moved repo's shim "
                    f"to {mine[0].name}; the pieces run only if that tool runs it",
                    state="ok" if runs else "fail", code="shim-moved", event=event))
                if runs:
                    # It still runs, so its guard's two paths matter as the shim's do.
                    info["command"] = mine[0].read_text(encoding="utf-8", errors="replace")
                    problems += _guard_problems(event, info["command"], python, runner,
                                                repo.root)
            else:
                problems.append(Problem(f"{event}: repo's shim is missing or another tool "
                                        "replaced it",
                                        f"moxi repo git-hooks refresh {_arg(repo.root)}",
                                        code="shim-missing", event=event, refresh=True))
            if _runnable(local):
                info["existing"] = f"{local}, run by the shim after the pieces"
                info["existing_hook"] = str(local)
        else:
            info["via"] = "launcher"
            chain_hook, line, present = gitconf.chain_state(repo, event)
            info["chain_line"] = "present" if present else "needed"
            info["hook"] = str(chain_hook)
            info["existing"] = str(hook) if hook.exists() else None
            if not present:
                info["line"] = line
            if not repo.launcher.exists():
                # With the chain line in place the pieces then don't run at all.
                problems.append(Problem(f"{event}: the launcher {repo.launcher} is missing, "
                                        "so the chain line skips quietly",
                                        f"moxi repo git-hooks refresh {_arg(repo.root)}",
                                        state="fail" if present else "warn",
                                        code="launcher-missing", event=event, refresh=True))
            else:
                info["command"] = repo.launcher.read_text(encoding="utf-8",
                                                          errors="replace")
                problems += _guard_problems(event, info["command"], python, runner,
                                            repo.root)
        events[event] = info
    for event, path, fixable in gitconf.leftovers(repo, state):
        if shim.shim_event(path) is not None:
            problems.append(Problem(f"{event}: repo's shim {path} is left in {path.parent}, "
                                    "which git no longer reads as the hooks dir",
                                    f"moxi repo git-hooks refresh {_arg(repo.root)}",
                                    state="warn", code="left-shim", event=event,
                                    refresh=True))
        elif fixable:
            problems.append(Problem(f"{event}: the git hook repo moved aside is still "
                                    f"{path}, which nothing runs",
                                    f"moxi repo git-hooks refresh {_arg(repo.root)}",
                                    state="warn", code="left-hook", event=event,
                                    refresh=True))
        else:
            problems.append(Problem(f"{event}: the git hook repo moved aside is still "
                                    f"{path}, which nothing runs, and another git hook took "
                                    f"{path.with_name(event)}; merge them or remove one",
                                    state="warn", code="left-hook-taken", event=event))
    out = {"root": str(repo.root), "common_dir": str(repo.common_dir),
           "hooks_dir": str(repo.hooks_dir), "indexed": in_index,
           "git_version": gitconf.version_text(version), "mode": mode,
           "mode_set": state.mode_set, "pieces": listed, "events": events,
           "own_hooks": own_hooks(repo, {p["event"] for p in listed}),
           "records": _records.open_of(repo.common_dir), "problems": problems}
    if with_rules:
        out["proof"] = COMMIT_PROOF in state.pieces
        try:
            out["rules"] = rule_lines_of(repo, state, top=repo.root, proof=False)
        except Exception:  # noqa: BLE001 - the rest of the repo's listing still reads
            out["rules"] = None
    return out


def _runnable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _guard_problems(event: str, text: str, python: str, runner: str,
                    root) -> list[Problem]:
    """What is wrong with the guard's two paths in an entry, shim or launcher's text."""
    import re

    out = []
    py = re.search(r"\[ -x '((?:[^']|'\\'')*)' \]|PY='((?:[^']|'\\'')*)'", text)
    run = re.search(r"\[ -f '((?:[^']|'\\'')*)' \]|RUN='((?:[^']|'\\'')*)'", text)
    written_py = (py.group(1) or py.group(2)).replace("'\\''", "'") if py else None
    written_run = (run.group(1) or run.group(2)).replace("'\\''", "'") if run else None
    fix = f"moxi repo git-hooks refresh {_arg(root)}"
    if written_py and not Path(written_py).exists():
        out.append(Problem(f"{event}: the interpreter {written_py} is missing", fix,
                           code="interpreter-missing", event=event, refresh=True))
    elif written_run and not Path(written_run).exists():
        out.append(Problem(f"{event}: the runner {written_run} is missing", fix,
                           code="runner-missing", event=event, refresh=True))
    elif written_py != python or written_run != runner:
        # Both still exist, so the pieces run, from another environment.
        out.append(Problem(f"{event}: written for another interpreter or runner", fix,
                           state="warn", code="other-environment", event=event,
                           refresh=True))
    return out


#: Each name this module hands out for another module -> the module it comes from. This
#: includes the package exports, the added-data reader, the push reader and scanner,
#: supporting names from repo's committer, git hooks, project resolver and commit-proof
#: reader, and one from the core's git call.
REEXPORTS = {
    **_PACKAGE_EXPORTS,
    "Added": "moxi_repo.added",
    "BlobReadError": "moxi_repo.push_scan",
    "CommitProof": "moxi_repo.proof_read",
    "FileChange": "moxi_repo.added",
    "NotARepo": "moxi_repo.gitconf",
    "Outgoing": "moxi_repo.outgoing",
    "OversizedBlob": "moxi_repo.push_scan",
    "PATHSPEC_VARS": "moxi.git",
    "ProjectUnavailable": "moxi_repo.projects",
    "Proof": "moxi_repo.proof_read",
    "PushFinding": "moxi_repo.push_scan",
    "PushScan": "moxi_repo.push_scan",
    "ReadError": "moxi_repo.added",
    "Scan": "moxi_repo.push_scan",
    "ScanError": "moxi_repo.added",
    "ScanMatch": "moxi_repo.push_scan",
    "ScanPlace": "moxi_repo.push_scan",
    "SpecError": "moxi_repo.committer",
    "Unanswered": "moxi_repo.outgoing",
    "blob_contents": "moxi_repo.push_scan",
    "blob_sizes": "moxi_repo.push_scan",
    "comment_prefix": "moxi_repo.commit_rules",
    "identity": "moxi_repo.added",
    "in_parts": "moxi_repo.outgoing",
    "interpreter": "moxi_repo.gitconf",
    "last_commit_time": "moxi_repo.committer",
    "outgoing": "moxi_repo.outgoing",
    "parse_patch": "moxi_repo.added",
    "quote_arg": "moxi_repo.run",
    "read_added": "moxi_repo.added",
    "read_blobs": "moxi_repo.push_scan",
    "reads_anonymously": "moxi_repo.anonymous",
    "redacted": "moxi_repo.outgoing",
    "resolve_project": "moxi_repo.projects",
    "resolve_repo": "moxi_repo.gitconf",
    "saved_spec": "moxi_repo.committer",
    "scan_push": "moxi_repo.push_scan",
    "shown_url": "moxi_repo.outgoing",
}


def __getattr__(name):
    module = REEXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module 'moxi_repo.api' has no attribute {name!r}")
    from importlib import import_module

    return getattr(import_module(module), name)


def __dir__():
    return sorted({*globals(), *REEXPORTS})


__all__ = ["Failure", "Usage", "Refused", "Busy", "Changed", "IndexUnreadable", "Report", "Problem", "PROBLEM_CODES", "REFUSAL_CODES", "SEEDS", "SETTING_CHECKS",
           "RULE_LINES", "EVERYWHERE", "available", "add", "plan_add", "remove", "enable", "plan_enable", "disable",
           "refresh", "plan_refresh", "rules", "proof", "rule_lines_of", "own_hooks", "status",
           "indexed", "indexed_repos", "open_indexed", "default_mode", "everywhere", "specs",
           "forget_spec", "module_of", "install_module", "uninstall_module",
           "chain_holders", "teardown", "Teardown", *sorted(REEXPORTS)]
