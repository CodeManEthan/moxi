"""The notes watcher: saves what a session writes under a notes export clone's `notes/`
folder, on a branch `notes-cloud/<id>` of the export.

It runs only in a cloud session. Every pass takes one look at each clone (`notesedits`),
whatever branch the clone is on and whoever commits there, and brings what the session wrote
into a work tree of the watcher's own (`notestree`). Repo's committer commits and pushes from
that tree. The clone keeps its files, index, branch and HEAD. The watcher registers the
notes push gate through repo in the clone's shared local config or hooks directory.

Each linked work tree an agent makes of a clone is a clone of its own here, with its own id,
tree and branch. The tree of a clone that is gone is retired: what it holds is still pushed,
except deletions not yet committed, which are given back, because the removal may have made
them. It goes once all of it is pushed.

The committer's prepare step holds a note with a credential in its text or new name. The
shared allowance can clear a text finding already present in any note at the cached default
tip when origin has a single matching fetch and push address. A push that failed is tried
again by a later pass, with or without a new change. Repo's committer keeps the time between
tries, and only the last pass at a stop goes ahead of it.

The state file is written after the tree. A pass cut off between the two is taken again and
ends at the same notes.
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import secrets as _secrets
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import git, notesedits, notesgate, notessession, notestree, session
from .notestree import BRANCH_PREFIX

SPEC_PREFIX = "cloud/notes-watch."
STATE_FILE = "watch.json"
PID_FILE = "watch.pid"
LOCK_FILE = "watch.lock"
HOOK_FILE = "watch-hook.json"
#: A tree is committed once it held still this long, or this long after its first change.
SETTLE_S = 15.0
SETTLE_MAX_S = 45.0
#: How long a pass that no other follows tries for a look that counts, and between tries.
LAST_LOOK_S = 3.0
LAST_LOOK_PAUSE_S = 0.25
#: The least seconds between two scans of a file the scan held, while its text is the same.
HELD_RETRY_S = 60.0
STOP_PASS_TIMEOUT_S = 30.0
#: The doctor's row warns when the last pass ended this long ago, and of a note or a look
#: that has waited this long.
PASS_WARN_S = 60.0
WAIT_WARN_S = 120.0
#: The least seconds between two tries of a branch's push, kept by repo's committer.
PUSH_RETRY_S = 60
#: A commit interval no clone has waited out: a pass with it only pushes.
PUSH_ONLY_INTERVAL_S = 100 * 365 * 86400
class _StopPassExpired(BaseException):
    """The last pass ran out of time. Not an `Exception`, so neither the pass nor repo's
    committer takes it for one clone's failure and goes on."""


def _state_dir(env=None) -> Path:
    from moxi.paths import Layout
    return Layout("cloud").state_dir(env)


def state_path(env=None) -> Path:
    return _state_dir(env) / STATE_FILE


def lock_path(env=None) -> Path:
    return _state_dir(env) / LOCK_FILE


def read_state(env=None) -> dict:
    try:
        data = json.loads(state_path(env).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(env, data: dict) -> None:
    try:
        from moxi import files
        state_path(env).parent.mkdir(parents=True, exist_ok=True)
        files.atomic_write(state_path(env), json.dumps(data, indent=1).encode("utf-8"))
    except OSError:
        pass


def _write_pid(env) -> None:
    from moxi import files, proc

    ident = proc.identity(os.getpid())
    if ident is None:
        return
    data = {"pid": ident.pid, "started": ident.started}
    path = _state_dir(env) / PID_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    files.atomic_write(path, json.dumps(data).encode("utf-8"))


def _clear_pid(env) -> None:
    path = _state_dir(env) / PID_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("pid") == os.getpid():
            path.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


def watcher_running(env=None) -> bool:
    """True while a watcher holds the lock. Never reads the pid file."""
    from moxi import files
    path = lock_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(path, timeout_s=0):
            return False
    except Exception:  # noqa: BLE001 -- LockTimeout or held by another thread/process
        return True


def _new_branch_id() -> str:
    now = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dt%H%M")
    return f"{now}-{_secrets.token_hex(3)}"


def _now_stamp() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _recorded_default(clone: str) -> str | None:
    """The remote-tracking ref the clone's own `refs/remotes/origin/HEAD` names, when the
    clone holds it and it is no session's branch."""
    ran = git.run(["symbolic-ref", "-q", "refs/remotes/origin/HEAD"], cwd=clone)
    ref = ran.out if ran.ok else ""
    return ref if _can_be_default(ref) and _tip(clone, ref) else None


def _can_be_default(ref: str) -> bool:
    return ref.startswith("refs/remotes/origin/") and not (
        ref.endswith("/HEAD") or ref.startswith(f"refs/remotes/origin/{BRANCH_PREFIX}"))


def _default_ref(clone: str) -> str | None:
    """The remote-tracking ref of the default branch, read from the clone alone: the
    recorded one, else the only branch origin has beside the sessions' own; None when
    neither says."""
    ref = _recorded_default(clone)
    if ref:
        return ref
    listed = git.run(["for-each-ref", "--format=%(refname)", "refs/remotes/origin/"],
                     cwd=clone)
    branches = [line.strip() for line in listed.out.splitlines()
                if _can_be_default(line.strip())]
    return branches[0] if len(branches) == 1 else None


def _record_default(clone: str) -> str | None:
    """Give a clone with no `refs/remotes/origin/HEAD` one, so its default branch stays
    known whatever branches come later: the branch origin says is its default, else, when
    origin doesn't say, the only one it can be. Returns why it can't be known, or None."""
    ran = git.run(["ls-remote", "--symref", "origin", "HEAD"], cwd=clone)
    said = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", ran.out, re.MULTILINE)
    if said:
        ref = f"refs/remotes/origin/{said[1]}"
        if not _can_be_default(ref) or not _tip(clone, ref):
            return f"origin's default branch is {said[1]}, which this clone doesn't hold"
    else:
        ref = _default_ref(clone)
        if ref is None:
            return ("origin doesn't say which of its branches is the default"
                    + ("" if ran.ok else f" ({ran.line()})"))
    wrote = git.run(["symbolic-ref", "refs/remotes/origin/HEAD", ref], cwd=clone)
    return None if wrote.ok else f"its default branch can't be recorded ({wrote.line()})"


def _repo_api():
    from moxi import modules
    found = modules.load("repo", interface=1)
    return found.api if found.ok else None


def _secrets_api():
    from moxi import modules
    found = modules.load("secrets", interface=1)
    return found.api if found.ok else None


def prepare(ctx):
    """Drop a staged note with a credential in its new name or an unallowed finding."""
    repo_api = _repo_api()
    if repo_api is None:
        # No Prepared available without repo; refuse by raising, which the
        # committer reports as a prepare failure.
        raise RuntimeError("repo can't be loaded for the notes watcher prepare")
    prepared_cls = repo_api.Prepared
    secrets_api = _secrets_api()
    if secrets_api is None:
        return prepared_cls(refuse="secrets can't be loaded: the watcher never pushes unscanned")
    drop = []
    clone = str(ctx.root)
    allow = notesgate.Allowance(clone, secrets_api, repo_api, ctx.git)
    for change in ctx.changes:
        if not change.blob or not change.path.startswith("notes/"):
            if change.path != "notes" and not change.path.startswith("notes/"):
                drop.append((change.path, "cloud/not-notes"))
            continue
        # The staged text. Whatever keeps git from giving it, the file wasn't scanned.
        if why := _hold_note(clone, change, secrets_api, allow):
            drop.append((change.path, why))
    return prepared_cls(drop=tuple(drop))


def _hold_note(clone, change, secrets, allow: notesgate.Allowance) -> str | None:
    if change.status in ("A", "R", "C"):
        try:
            names = notesgate.credential_matches(secrets, change.path, "@path")
        except notesgate._ScanUnavailable:
            return "credentials/name/unscanned"
        if names:
            return f"credentials/name/{names[0][0].rule}"
    staged = git.run(["--no-replace-objects", "cat-file", "-p", change.blob], cwd=clone)
    if not staged.ok:
        return "credentials/unscanned"
    try:
        matches = notesgate.credential_matches(secrets, staged.answer.text, change.path)
        hits = allow.remaining(change.path, matches)
    except (notesgate._ScanUnavailable, OSError):
        return "credentials/unscanned"
    return f"credentials/{hits[0].rule}" if hits else None


def _name_has_finding(path: str) -> bool:
    """Whether the row gives a number for a held note's path: the scan finds a credential in
    it, or can't tell."""
    secrets = _secrets_api()
    try:
        return secrets is None or bool(notesgate.credential_matches(secrets, path, "@path"))
    except notesgate._ScanUnavailable:
        return True


def _has_foreign_commit(tree: notestree.Tree) -> bool:
    """True when the tree's branch holds a commit since its base that the watcher didn't
    both author and commit, or git can't say: it would be pushed unscanned. Each email is
    printed in `<>`, so an empty one is still a line."""
    return _watcher_commits(tree, f"refs/heads/{tree.branch}") is None


def _watcher_commits(tree: notestree.Tree, tip: str) -> set[str] | None:
    """Commit ids from the tree's base to tip when the watcher made all of them."""
    ancestor = git.run(["--no-replace-objects", "merge-base", "--is-ancestor", tree.base, tip],
                       cwd=tree.path)
    if not ancestor.ok:
        return None
    ran = git.run(["--no-replace-objects", "log", "--format=%H <%ae> <%ce>",
                   f"{tree.base}..{tip}", "--"], cwd=tree.path)
    if not ran.ok:
        return None
    author = _author(tree)[1]
    own = set()
    for line in ran.out.splitlines():
        oid, _, emails = line.partition(" ")
        if emails != f"<{author}> <{author}>":
            return None
        own.add(oid)
    return own


def _author(tree: notestree.Tree) -> tuple[str, str]:
    return f"cloud session {tree.branch_id}", f"{tree.branch_id}@moxi-cloud.invalid"


def _tip(clone: str, ref: str) -> str | None:
    ran = git.run(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=clone)
    return (ran.out or None) if ran.ok else None


def _pushed(work_dir, branch: str, pushed_tip: str | None) -> str | None:
    """The newest commit of `branch` its remote is known to have; None when it has none. A
    clone that doesn't track the branch goes by `pushed_tip`, the last commit a push sent.
    Raises `notesedits.NotCounted` when git can't say."""
    for ref in filter(None, (f"refs/remotes/origin/{branch}", pushed_tip)):
        ran = git.run(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=work_dir)
        if ran.code not in (0, 1):
            raise notesedits.NotCounted(f"git can't say what of {branch} is pushed "
                                        f"({ran.line()})")
        if ran.out:
            return ran.out
    return None


def _note_pushed(info: dict, tree: notestree.Tree) -> bool:
    """Returns whether the remote has every commit of the tree's branch; for a branch never
    pushed, whether they are all on the remote's other branches. When git can't say, it
    hasn't, and the row's `reason` gets to say so."""
    try:
        there = _pushed(tree.path, tree.branch, info.get("pushed_tip"))
    except notesedits.NotCounted as exc:
        info.setdefault("reason", str(exc))
        return False
    ref = f"refs/heads/{tree.branch}"
    # Without the `--`, git first looks for a file of that name, which fails on Windows
    # where the whole path gets too long.
    ran = git.run(["rev-list", "--count", *((f"{there}..{ref}",) if there else
                                           (ref, "--not", "--remotes=origin")), "--"],
                  cwd=tree.path)
    if not ran.ok:
        info.setdefault("reason", f"git can't say what of {tree.branch} isn't pushed "
                                  f"({ran.line()})")
    return ran.ok and ran.out == "0"


def _is_data_repo(clone_path: str, env) -> bool:
    from . import repos, settings
    try:
        cloud = settings.read(env)
        rows = repos.rows(env)
    except Exception:  # noqa: BLE001
        return False
    from .setup import data_repos
    data = data_repos(cloud, rows)
    url = git.origin(clone_path)
    if not url:
        return False
    from moxi import github
    repo = github.repo_of_remote(url)
    return bool(repo and repo.lower() in data)


def _owned_by_watcher(path: str) -> bool:
    own = getattr(os, "getuid", None)
    if own is None:
        return True
    try:
        return os.stat(path).st_uid == own()
    except OSError:
        return False


@dataclass(frozen=True)
class _Item:
    """A clone to watch: its folder, its export's name, and whether the session's newest
    catalogue lists that export."""

    path: str
    name: str
    listed: bool = False


def _discovery(env=None, cwd=None, known: dict[str, dict] | None = None) -> tuple[list, dict]:
    """The clones to watch, each once: those whose files hold an export's marker, those of
    `known`, the state's clones by path, that still stand, and every linked work tree of
    either but the watcher's own. The second value is the clones skipped, by path, with
    why, and `unsaved` where the session may write notes that nothing saves."""
    found = []
    skipped = {}
    record = session.read(env)
    present = notessession.find_present(cwd, env)
    listed = {row.get("name") for row in
              notessession.catalogue([item.marker for item in present], env)[0]}
    for item in present:
        if record.project:
            # never the session's project clone: present clones have markers,
            # project clones don't, but guard by path repo
            from moxi import github
            url = git.origin(item.path)
            repo = item.repo or (github.repo_of_remote(url) if url else None)
            if repo and repo.lower() == record.project.lower():
                skipped[os.path.realpath(item.path)] = {
                    "path": item.path, "name": item.name,
                    "reason": "the session project clone is never watched"}
                continue
        if str(notessession.staging_dir(env)) in os.path.realpath(item.path):
            continue
        if _is_data_repo(item.path, env):
            continue
        found.append(_Item(item.path, item.name))
    found += [_Item(info["path"], info["name"]) for info in (known or {}).values()
              if notestree.mark_of(info["path"]) is not None]
    own = os.path.realpath(notestree.trees_dir(env))
    out: dict[str, _Item] = {}
    for item in found:
        for path in (item.path, *_work_trees(item.path)):
            key = os.path.realpath(path)
            if key in out or key in skipped or os.path.dirname(key) == own:
                continue
            if not _owned_by_watcher(path):
                skipped[key] = {"path": path, "name": item.name, "unsaved": True,
                                "reason": "clone owned by another user"}
                continue
            out[key] = _Item(path, item.name, listed=item.name in listed)
    return list(out.values()), skipped


def _work_trees(path: str) -> list[str]:
    """The work trees git lists for the clone at `path` that still stand."""
    ran = git.run(["worktree", "list", "--porcelain"], cwd=path)
    return [found for line in ran.out.splitlines() if line.startswith("worktree ")
            and notestree.mark_of(
                found := os.path.normpath(line.removeprefix("worktree "))) is not None]


# -- one clone ----------------------------------------------------------------------------
#
# The state's `clones` holds a row per clone, by its real path, and `retired` one per tree
# whose clone is gone, by its branch id. A row's keys:
#   path, name, mark    where the clone is, its export's name, and `notestree.mark_of`
#   id                  its branch's id, once something was to be saved
#   memory              `notesedits.Memory`, as JSON
#   changed_at, unsaved_since, at_once   when the tree changed last, when first since the
#                       last commit, and that the change came from the clone's log
#   deletions           the notes deleted in the tree and not committed: the text and when
#   held, held_at       the files the scan or the committer left out, and when; `hide_name`
#                       is set on one whose path has a finding
#   waiting             the notes whose text isn't pushed: since when, and the pushed text
#   looked_at, look_why the last look that counted, and why the latest one didn't
#   unmerged, not_carried, ignored, left_lock, no_log   what the last look that counted met
#   refused             the notes whose older text or missing file had no proof
#   left_out            those of them the tree has no copy of
#   changing            the notes written while they were read, at every look since when
#   listed              a catalogue the session had listed the clone's export
#   push_error, push_error_since, pushed_tip, default_asked, reason
#   lost                a retired row's tree went with its clone


def _known_default(work_dir, info: dict) -> str | None:
    """The default branch's ref. A clone that doesn't record it asks origin, at most once a
    minute; while it can't be known, None, and `info` says why."""
    ref = _recorded_default(work_dir)
    if ref is None:
        asked = info.get("default_asked")
        if not asked or time.time() - asked["at"] >= PUSH_RETRY_S:
            asked = {"at": time.time(), "why": _record_default(work_dir)}
        if asked["why"]:
            info["default_asked"] = asked
            info["reason"] = f"nothing is saved here: {asked['why']}"
            return None
    info.pop("default_asked", None)
    return ref or _default_ref(work_dir)


def _tree_path(env, info: dict) -> Path:
    return notestree.trees_dir(env) / info["id"]


def _remembered(info: dict) -> notesedits.Memory | None:
    try:
        return notesedits.Memory(**info["memory"])
    except (KeyError, TypeError):
        return None


def _look(env, state: dict, info: dict, default_ref: str) -> None:
    """Take one look at a clone and bring what the session wrote into its tree. Raises
    `notesedits.NotCounted` for a look that doesn't count and `notesedits.OtherClone` when
    another clone stands there now."""
    clone = notesedits.Clone(info["path"])
    memory = _remembered(info)
    if memory is not None:
        # Before a missing tree is made again: a clone made anew here took the tree along.
        notesedits.check_same_clone(clone, memory)
    tree = notestree.find(_tree_path(env, info)) if info.get("id") else None
    if info.get("id") and tree is None and not (memory and memory.is_first):
        # It is lost: what was in it is read again.
        base = memory.base if memory else notesedits.base_commit(clone, default_ref)
        memory = None
        # Forgotten before the tree is there again, for a look that doesn't count now.
        info.pop("memory", None)
        _write_state(env, state)
        branch = BRANCH_PREFIX + info["id"]
        pushed = _pushed(clone.path, branch, info.get("pushed_tip"))
        if pushed or clone.commit(f"refs/heads/{branch}"):
            tree = notestree.make(clone, env, info["id"], base, mark=info["mark"],
                                  start=pushed)
    elif tree is not None:
        base = tree.base
    else:
        base = memory.base if memory else notesedits.base_commit(clone, default_ref)
    tip = clone.commit(f"refs/heads/{tree.branch}") if tree else base
    base_texts = clone.texts(base)
    before = notestree.load(tree) if tree else dict(base_texts)
    if memory is None and tree is not None:
        memory = notesedits.Memory.recovered(clone, base, tip, before)
    elif memory is None:
        memory = notesedits.Memory.first(clone, base)
    home = notesedits.Home(dict(before), base_texts, clone.texts(tip),
                           ignores_case=clone.ignores_case())
    look = notesedits.read_look(clone, memory, home.texts)
    was = memory
    memory, by_log = notesedits.judge(clone, look, memory, home)
    after = home.texts
    if after != before:
        if tree is None:
            info["waiting"] = {
                path: {"since": time.time(), "there": before.get(path)}
                for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
            info.setdefault("id", _new_branch_id())
            # A pass cut off from here on is taken again as the first look it was.
            info["memory"] = dict(was.__dict__)
            _write_state(env, state)
            tree = notestree.make(clone, env, info["id"], base, mark=info["mark"])
        notestree.write(tree, before, after)
        info["changed_at"] = time.time()
        info.setdefault("unsaved_since", info["changed_at"])
        # A deletion of the files alone waits: a removal of the clone may have made it.
        if by_log and not any(text is None and note in clone.texts(look.head)
                              for note, text in look.states.items()):
            info["at_once"] = True
        deletions = info.setdefault("deletions", {})
        deletions.update({path: {"text": before[path], "at": info["changed_at"]}
                          for path in before.keys() - after.keys()})
        for path in after:
            deletions.pop(path, None)
    elif tree is None:
        info["waiting"] = {}
    changing = info.get("changing") or {}
    info["changing"] = {note: changing.get(note, time.time()) for note in look.changing}
    refused = sorted(note for note, text in memory.refused.items()
                     if (note in after if text is None else home.holder(note, text) is None))
    info.update(memory=dict(memory.__dict__), looked_at=time.time(),
                unmerged=list(look.unmerged), not_carried=list(look.not_carried),
                ignored=list(look.ignored), refused=refused,
                left_out=[note for note in refused if not home.family(note)],
                left_lock=look.left_lock, no_log=not look.has_log)
    info.pop("look_why", None)
    _write_state(env, state)


def _unsaved(reader: notesedits.Clone, tree: notestree.Tree,
             texts: dict[str, str]) -> dict[str, str | None]:
    """The notes that differ from the branch's last commit; None for one deleted."""
    saved = reader.texts(reader.commit(f"refs/heads/{tree.branch}"))
    return {path: texts.get(path) for path in texts.keys() | saved.keys()
            if texts.get(path) != saved.get(path)}


def _not_held(info: dict, unsaved: dict[str, str | None]) -> dict[str, str | None]:
    """`unsaved` without the files that were left out with the text they have now."""
    held = {row["path"]: row["text"] for row in info.get("held") or ()}
    return {path: text for path, text in unsaved.items()
            if path not in held or held[path] != text}


def _is_ready(info: dict) -> bool:
    now = time.time()
    return (info.get("at_once") or not
            (0 <= now - info["changed_at"] < SETTLE_S
             and 0 <= now - info["unsaved_since"] < SETTLE_MAX_S))


def _save(env, info: dict, *, commit: bool, push: bool, settle: bool,
          push_retry_s: float) -> None:
    """With `commit`, commit what the row's tree holds, with `settle` only once it has held
    still; with `push`, push what its branch has that the remote doesn't, unless a push
    failed less than `push_retry_s` ago. Writes what came of it into `info`."""
    tree = notestree.find(_tree_path(env, info)) if info.get("id") else None
    if tree is None:
        return
    reader = notesedits.Clone(tree.path)
    texts = notestree.load(tree)
    unsaved = _unsaved(reader, tree, texts)
    committing, error = False, None
    if commit and unsaved:
        if _not_held(info, unsaved):
            info.setdefault("changed_at", time.time())
            info.setdefault("unsaved_since", info["changed_at"])
            committing = not settle or _is_ready(info)
        else:
            committing = not 0 <= time.time() - info["held_at"] < HELD_RETRY_S
    if (committing and not tree.retired and None in unsaved.values()
            and not (notestree.mark_of(info["path"]) == info["mark"]
                     and notesedits.Clone(info["path"]).is_listed())):
        committing = False
    if committing or (push and not _note_pushed(info, tree)):
        error = _run_committer(info, tree, commit=committing, push=push,
                               push_retry_s=push_retry_s, unsaved=unsaved)
        if error:
            info["push_error"] = error
            info.setdefault("push_error_since", _now_stamp())
        unsaved = _unsaved(reader, tree, texts)
    if not error and _note_pushed(info, tree):
        info.pop("push_error", None)
        info.pop("push_error_since", None)
    # A note that no commit ever held leaves no change to commit when it is deleted. Its
    # deletion can be given back for as long as the others wait for theirs.
    info["deletions"] = {path: gone for path, gone in (info.get("deletions") or {}).items()
                         if path in unsaved or (not committing and
                                                0 <= time.time() - gone["at"] < SETTLE_S)}
    if not _not_held(info, unsaved):
        for key in ("changed_at", "unsaved_since", "at_once"):
            info.pop(key, None)
    info["held"] = [row for row in info.get("held") or () if row["path"] in unsaved]
    _note_waiting(info, reader, tree, texts)


def _note_waiting(info: dict, reader: notesedits.Clone, tree: notestree.Tree,
                  texts: dict[str, str]) -> None:
    """Keep since when each note's text isn't on the remote. A push that brought the remote
    a newer text of the note starts its time again."""
    there = reader.texts(_pushed(tree.path, tree.branch, info.get("pushed_tip")) or tree.base)
    earlier = info.get("waiting") or {}
    waiting = {}
    for path in sorted(texts.keys() | there.keys()):
        if texts.get(path) == there.get(path):
            continue
        row = earlier.get(path)
        waiting[path] = (row if row and row["there"] == there.get(path) else
                         {"since": time.time(), "there": there.get(path)})
    info["waiting"] = waiting


def _run_committer(info: dict, tree: notestree.Tree, *, commit: bool, push: bool,
                   push_retry_s: float, unsaved: dict[str, str | None]) -> str | None:
    """One pass of repo's committer on the tree; returns why the push failed."""
    if _has_foreign_commit(tree):
        info["reason"] = (f"{tree.branch} holds a commit the watcher didn't make, so "
                          "nothing more is saved or pushed there")
        return None
    try:
        repo_api = _repo_api()
        if repo_api is None:
            raise RuntimeError("repo is not installed")
        spec = repo_api.Spec(
            # The committer also pushes each branch whose push failed under the spec's
            # name. With the id in it, that is only ever this branch.
            name=f"{SPEC_PREFIX}{info['name']}.{tree.branch_id}", root=tree.path,
            paths=(notesedits.NOTES_DIR,), author=_author(tree),
            # The committer pushes on a pass that is too early to commit as well.
            min_interval_s=0 if commit else PUSH_ONLY_INTERVAL_S,
            message=lambda changes: (f"notes: {len(changes)} paths from cloud "
                                     f"session {tree.branch_id}"),
            prepare="moxi_cloud.watch:prepare", push="origin" if push else None,
            push_backoff_s=push_retry_s)
        result = repo_api.commit(spec, wait_s=5)
    except Exception as exc:  # noqa: BLE001 -- the row says why, and a later pass retries
        info["reason"] = f"the commit failed: {exc}"
        return None
    if commit and result.status in ("committed", "clean"):
        info["held"] = [{"path": path, "rule": why, "text": unsaved.get(path),
                         "hide_name": _name_has_finding(path)} for path, why in result.left]
        info["held_at"] = time.time()
    if result.status not in ("committed", "clean", "throttled"):
        info["reason"] = f"the commit failed: {result.detail or result.status}"
    if tree.branch in result.pushed:
        info["pushed_tip"] = (_tip(tree.path, f"refs/heads/{tree.branch}")
                              or result.sha or info.get("pushed_tip"))
    if tree.branch in result.pushed or any(part[0] == tree.branch
                                           for part in result.pushed_part):
        info.pop("push_error", None)
        info.pop("push_error_since", None)
    return result.push_error


# -- trees and their clones ---------------------------------------------------------------

#: What one clone's part of a pass raises when it leaves the clone's tree for a later pass.
_CANT_SAY = (notesedits.NotCounted, notestree.TreeError, OSError)


def _retire(env, state: dict, key: str) -> None:
    """Take the clone's row out of the clones, because it is gone or another one stands
    there. Its tree gets back the deletions it holds uncommitted and is marked retired; a
    tree that went with the clone leaves a row only when something in it wasn't pushed.
    When the tree can't be read or written it raises, and the row stays as it is."""
    info = state["clones"][key]
    common_dir = (info.get("push_gate") or {}).get("common_dir")
    if common_dir and (repo := _repo_api()) is not None:
        notesgate.forget_gone(common_dir, repo)
    tree = notestree.find(_tree_path(env, info)) if info.get("id") else None
    if tree is not None:
        reader = notesedits.Clone(tree.path)
        before = notestree.load(tree)
        saved = reader.texts(reader.commit(f"refs/heads/{tree.branch}"))
        home = notesedits.Home(dict(before), {}, {}, ignores_case=reader.ignores_case())
        gone = {path: row["text"] for path, row in (info.get("deletions") or {}).items()}
        for path, text in {**saved, **gone}.items():
            if path not in home.texts and home.clash(path) is None:
                home.texts[path] = text
        notestree.write(tree, before, home.texts)
        notestree.retire(tree)
    del state["clones"][key]
    if not info.get("id"):
        return
    info.pop("memory", None)
    info.pop("changing", None)
    if tree is None:
        _keep_lost(env, state, info)
    else:
        info["deletions"] = {}
        state["retired"][info["id"]] = info
    _write_state(env, state)


def _keep_lost(env, state: dict, info: dict) -> None:
    path = _tree_path(env, info)
    if info.get("waiting"):
        info["lost"] = True
        state["retired"][info["id"]] = info
    else:
        state["retired"].pop(info["id"], None)
        shutil.rmtree(path, ignore_errors=True)


def _adopt_trees(env, state: dict) -> None:
    """Give each tree no row knows back to its clone, or retire it when the clone is gone or
    has another tree: a watcher that lost its state finds them all again. A tree that can't
    be read for now is named among the clones skipped."""
    known = {info.get("id") for info in state["clones"].values()} | state["retired"].keys()
    try:
        paths = sorted(notestree.trees_dir(env).iterdir())
    except OSError:
        return
    for path in paths:
        if path.name in known:
            continue
        try:
            _adopt_tree(env, state, path)
        except _CANT_SAY as exc:
            state["clones"].pop(str(path), None)
            state["skipped"][str(path)] = {"path": str(path), "name": path.name,
                                           "unsaved": True, "reason": str(exc)}


def _adopt_tree(env, state: dict, path: Path) -> None:
    tree = notestree.find(path)
    if tree is None:
        notes = notestree.on_disk(path)
        _keep_lost(env, state, {
            "path": str(path), "name": path.name, "mark": "", "id": path.name,
            "waiting": {note: {"since": time.time(), "there": None} for note in notes}})
        return
    info = state["clones"].get(tree.clone)
    if info is None or tree.retired or info.get("id") or info["mark"] != tree.mark:
        info = {"path": tree.clone, "name": path.name, "mark": tree.mark}
        state["clones"][str(path)] = {**info, "id": path.name}
        _retire(env, state, str(path))
    else:
        info["id"] = path.name


def _save_retired(env, state: dict, branch_id: str, **how) -> None:
    """Save what a retired tree still holds, and remove the tree once all of it is pushed."""
    info = state["retired"][branch_id]
    if info.get("lost"):
        return
    tree = notestree.find(_tree_path(env, info))
    if tree is None:
        _keep_lost(env, state, info)
        return
    if _known_default(tree.path, info) is None:
        return
    _save(env, info, **{**how, "settle": False})
    if not info.get("waiting") and _note_pushed(info, tree):
        notestree.remove(tree)
        del state["retired"][branch_id]


def _has_lock(info: dict) -> bool:
    """Whether git's index lock is in the clone, which the last pass then takes later."""
    ran = git.run(["rev-parse", "--path-format=absolute", "--git-path", "index.lock"],
                  cwd=info["path"])
    return not ran.ok or os.path.exists(ran.out)


def _pass_clone(env, state: dict, key: str, item: _Item, *, look: bool, wait_s: float,
                last: bool, **how) -> None:
    """Check the clone's gate when due, then find its default branch and save its tree.

    With `look`, retry a look that doesn't count for up to `wait_s`. The last pass skips
    registration.
    """
    info = state["clones"][key]
    gate = info.get("push_gate") or {}
    now = time.time()
    if not last and (not gate or not 0 <= now - gate["at"] < PUSH_RETRY_S):
        repo = _repo_api()
        if repo is None:
            lines, common_dir = ["moxi-repo can't load. Update it to check pushes."], None
        else:
            lines, common_dir = notesgate.registration(info["path"], repo)
        if _secrets_api() is None:
            lines.append("Install moxi-secrets here so the watcher can save notes "
                         "and the push gate can check this clone.")
        info["push_gate"] = {"at": now, "lines": lines,
                             "common_dir": common_dir or gate.get("common_dir")}
    default_ref = _known_default(info["path"], info)
    if default_ref is None:
        return
    until = time.monotonic() + wait_s
    while look:
        try:
            _look(env, state, info, default_ref)
            break
        except notesedits.OtherClone:
            _retire(env, state, key)
            info = state["clones"][key] = _new_row(item)
            info["listed"] = item.listed
        except notesedits.NotCounted as exc:
            info["look_why"] = str(exc)
            if time.monotonic() >= until:
                break
            time.sleep(LAST_LOOK_PAUSE_S)
    _save(env, info, **how)


def _new_row(item: _Item) -> dict:
    return {"path": item.path, "name": item.name, "mark": notestree.mark_of(item.path),
            "seen_at": time.time()}


def _read_rows(state: dict) -> None:
    """Make the state's rows what a pass works on: a dict each, and only whole rows."""
    for key, needed in (("clones", ("path", "name", "mark")),
                        ("retired", ("path", "name", "id"))):
        rows = state.get(key) if isinstance(state.get(key), dict) else {}
        state[key] = {name: row for name, row in rows.items()
                      if isinstance(row, dict) and all(part in row for part in needed)}


def one_pass(env=None, cwd=None, *, settle: bool = False, starter: str = "watch",
             last: bool = False) -> dict:
    """One watcher pass. Returns the state dict written.

    It looks at every clone, commits what each tree holds and tries each push that waits.
    With `settle`, as the loop runs it, a tree that hasn't held still is left for a later
    pass, and so is a clone whose look doesn't count. The `last` pass, at a stop, commits every
    tree before it pushes any, and then tries each push once, however short ago one failed.
    A clone that may hold the others up goes after them, and so does a first push to an
    address that answers no read."""
    from moxi import modules
    state = read_state(env)
    state.setdefault("since", _now_stamp())
    state["started_by"] = state.get("started_by") or starter
    _read_rows(state)
    # repo/secrets availability
    missing = None
    if not modules.available("repo"):
        missing = "repo is not installed"
    elif not modules.available("secrets"):
        missing = "secrets is not installed, so pushes from watched clones can't be checked"
    if missing:
        state["off_reason"] = missing
        state["watching"] = 0
        _write_state(env, state)
        return state
    state.pop("off_reason", None)
    present, state["skipped"] = _discovery(env, cwd, state["clones"])
    items = {os.path.realpath(item.path): item for item in present}
    for info in (*state["clones"].values(), *state["retired"].values()):
        info.pop("reason", None)
        if last:
            info.pop("default_asked", None)
    kept = set()        # the rows of clones that are gone whose tree can't be read for now
    for key, info in list(state["clones"].items()):
        if key not in items or notestree.mark_of(info["path"]) != info["mark"]:
            try:
                _retire(env, state, key)
            except _CANT_SAY as exc:
                info["reason"] = str(exc)
                kept.add(key)
    for key, item in items.items():
        if key not in state["clones"]:
            state["clones"][key] = _new_row(item)
        if item.listed:
            state["clones"][key]["listed"] = True
    _adopt_trees(env, state)
    state["watching"] = len(present)
    keys = [("clones", key) for key in state["clones"] if key not in kept] + [
        ("retired", key) for key in state["retired"]]
    with notesgate.last_pass_marked(last=last):
        # In the last pass every tree is committed before a push can hang.
        for commit, push in ((True, False), (False, True)) if last else ((True, True),):
            if last:
                silent = _silent_first_pushes(env, state, keys) if push else set()
                keys.sort(key=lambda row: (row in silent, *_may_hold_up(state, *row)))
            how = {"commit": commit, "push": push, "settle": settle,
                   "push_retry_s": 0 if last else PUSH_RETRY_S}
            for kind, key in keys:
                info = state[kind].get(key)
                if info is None:
                    continue
                try:
                    if kind == "clones":
                        _pass_clone(env, state, key, items[key], look=commit,
                                    wait_s=0 if settle else LAST_LOOK_S, last=last, **how)
                    else:
                        _save_retired(env, state, key, **how)
                except _CANT_SAY as exc:
                    state[kind].get(key, info)["reason"] = str(exc)
                _write_state(env, state)
    state["passed_at"] = time.time()
    _write_state(env, state)
    return state


def _may_hold_up(state: dict, kind: str, key: str) -> tuple[bool, bool, bool]:
    """The last pass's order: a clone comes later when git's index lock is there, which a
    look waits for; when origin must be asked for its default branch; and when its last push
    failed."""
    info = state[kind].get(key) or {}
    return (kind == "clones" and _has_lock(info),
            _recorded_default(info.get("path", ".")) is None, "push_error" in info)


def _silent_first_pushes(env, state: dict, keys: list[tuple[str, str]]) -> set:
    """Those of `keys` whose branch goes to its remote for the first time while origin
    answers no read. The push gate and repo's committer both ask origin about such a push,
    so it takes long to fail. Each origin is asked once, and none for a push that is alone."""
    waiting = [(kind, key, info) for kind, key in keys if (info := state[kind].get(key))
               and info.get("id") and info.get("waiting") and not info.get("lost")]
    silent, answers = set(), {}
    for kind, key, info in waiting if len(waiting) > 1 else ():
        tree_path = _tree_path(env, info)
        branch = BRANCH_PREFIX + info["id"]
        if info.get("pushed_tip") or _tip(tree_path, f"refs/remotes/origin/{branch}"):
            continue
        address = git.origin(tree_path)
        if address not in answers:
            answers[address] = git.run(["ls-remote", "--heads", "origin", branch], cwd=tree_path,
                                       timeout_s=notesgate.LAST_PASS_ASK_S).ok
        if not answers[address]:
            silent.add((kind, key))
    return silent


def _stop_pass(env, starter: str, cwd: str | None = None) -> None:
    """The last pass: every clone committed and every waiting push tried once, ended
    after `STOP_PASS_TIMEOUT_S` where the system has an alarm."""
    def expired(*_):
        raise _StopPassExpired

    if hasattr(signal, "SIGALRM") and hasattr(signal, "setitimer"):
        previous = signal.signal(signal.SIGALRM, expired)
        signal.setitimer(signal.ITIMER_REAL, STOP_PASS_TIMEOUT_S)
        try:
            one_pass(env, cwd=cwd, starter=starter, last=True)
        except (Exception, _StopPassExpired):  # noqa: BLE001 -- shutdown keeps ending
            pass
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        return
    try:
        one_pass(env, cwd=cwd, starter=starter, last=True)
    except Exception:  # noqa: BLE001 -- shutdown keeps ending
        pass


def run_loop(env=None, starter: str = "script") -> int:
    from moxi import files
    env = os.environ if env is None else env
    if env.get(session.REMOTE_ENV) != "true":
        print("moxi cloud watch: runs only inside a Claude Code cloud session", file=sys.stderr)
        return 1
    lock = lock_path(env)
    lock.parent.mkdir(parents=True, exist_ok=True)
    stop = {"flag": False}
    def _sig(*_):
        stop["flag"] = True
    for sig in (signal.SIGTERM, signal.SIGINT,
                getattr(signal, "SIGHUP", None)):
        if sig is None:
            continue
        try:
            signal.signal(sig, _sig)
        except (ValueError, OSError):
            pass
    def locked_loop() -> int:
        # The session may remove the folder the watcher was started in, and Windows removes
        # none a process stands in. A home given as a relative path is read from that folder.
        start_dir = os.getcwd()
        if lock.is_absolute():
            os.chdir(lock.parent)
        try:
            state = read_state(env)
            state["started_by"] = starter
            state["since"] = _now_stamp()
            _write_state(env, state)
            _write_pid(env)
            while not stop["flag"]:
                try:
                    one_pass(env, cwd=start_dir, settle=True, starter=starter)
                    state = read_state(env)
                    state.pop("last_error", None)
                    _write_state(env, state)
                except Exception as exc:  # noqa: BLE001 -- a later pass retries
                    state = read_state(env)
                    state["last_error"] = f"{type(exc).__name__}: {exc}"
                    _write_state(env, state)
                for _ in range(5):
                    if stop["flag"]:
                        break
                    time.sleep(1)
            _stop_pass(env, starter, start_dir)
            return 0
        finally:
            _clear_pid(env)
            with contextlib.suppress(OSError):
                os.chdir(start_dir)

    try:
        with files.lock(lock, timeout_s=0):
            return locked_loop()
    except files.LockTimeout:
        return 0


def start_background(env=None, starter: str = "setup", cwd=None) -> bool:
    """Start the watcher detached (its own session) when none runs."""
    if watcher_running(env):
        return False
    argv = [sys.executable, "-P", "-m", "moxi", "cloud", "watch", "--run", "--starter",
            starter]
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True,
                         cwd=cwd or os.getcwd(), env=dict(os.environ if env is None else env))
    except OSError:
        return False
    return True


def wait_for_watcher(env=None, timeout_s: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if watcher_running(env):
            return True
        time.sleep(0.05)
    return watcher_running(env)


def run_once(env=None, cwd=None, *, starter: str = "watch") -> bool:
    from moxi import files

    lock = lock_path(env)
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(lock, timeout_s=0):
            one_pass(env, cwd, starter=starter)
    except (RuntimeError, files.LockTimeout):
        return False
    return True


def stop_watcher(env=None, timeout_s: float = 30) -> bool:
    pid_file = _state_dir(env) / PID_FILE
    try:
        data = json.loads(pid_file.read_text(encoding="utf-8"))
        pid = int(data["pid"])
        started = float(data["started"])
    except (KeyError, OSError, TypeError, ValueError):
        return False
    from moxi import proc
    if not proc.alive(proc.ProcId(pid, started)):
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if not watcher_running(env):
            return True
        time.sleep(0.2)
    return not watcher_running(env)


# -- what the doctor and setup say ---------------------------------------------------------

@dataclass(frozen=True)
class Said:
    """One line of the watcher's report; `warns` when a note may not come home for it, and
    `off_reason` on the line that says the watcher is off: why, `NOT_RUNNING` when only
    no watcher runs."""

    text: str
    warns: bool = False
    off_reason: str | None = None


#: The `off_reason` of a watcher that is not running, with nothing else keeping it off.
NOT_RUNNING = "not running"


def _moment(value) -> str:
    from moxi import times
    return times.moment(value) if value else "unknown"


def _seconds(stamp) -> float:
    """A stamp of `_now_stamp` as seconds; 0 for one that can't be read."""
    try:
        return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, TypeError, ValueError):
        return 0.0


def _is_past(since: float, wait_s: float) -> bool:
    """Whether `since` is at least `wait_s` ago. A time still to come counts as long ago:
    the clock was set back, so nothing says how long."""
    return not 0 <= time.time() - since < wait_s


def _names(paths) -> str:
    """Up to three of the paths, and how many more there are."""
    paths = sorted(paths)
    more = f" and {len(paths) - 3} more" if len(paths) > 3 else ""
    return ", ".join(paths[:3]) + more


def report(env=None) -> list[Said]:
    """What the watcher's state says, line by line: whether it runs, what stands in the way
    of each clone's notes, and the session-start hook."""
    state = read_state(env)
    _read_rows(state)
    why = state.get("off_reason") or (None if watcher_running(env) else NOT_RUNNING)
    if why:
        out = [Said(f"notes watcher: off ({why}); what you write under a notes clone stays "
                    "in this session until a shell command, moxi cloud setup, moxi cloud "
                    "notes or the next session start or resume where the hook fires starts "
                    "it", warns=True, off_reason=why)]
    else:
        out = _running(state)
        for info in (state.get("skipped") or {}).values():
            out.append(Said(f"{info['path']}: {info['reason']}",
                            warns=bool(info.get("unsaved"))))
        for info in state["clones"].values():
            out += _hide_held_names(info, _of_row(info) + _of_clone(info))
        for info in state["retired"].values():
            kept = _tree_path(env, info)
            out += _hide_held_names(info, _of_retired(info) + _of_row(info, kept))
    return [*out, _of_hook(read_hook(env))]


def _running(state: dict) -> list[Said]:
    rows = [*state["clones"].values(), *state["retired"].values()]
    not_pushed = sum(len(info.get("waiting") or ()) for info in rows)
    out = [Said(f"notes watcher: running since {_moment(state.get('since'))} (started by "
                f"{state.get('started_by', 'unknown')}), watching {state.get('watching', 0)} "
                f"clones, {not_pushed} paths not pushed")]
    began, passed = _seconds(state.get("since")), state.get("passed_at") or 0
    if passed < began or not passed:
        out.append(Said("no pass has ended since it started",
                        warns=_is_past(began, PASS_WARN_S)))
    elif _is_past(passed, PASS_WARN_S):
        out.append(Said(f"the last pass ended {_moment(passed)}, which is more than a minute "
                        "ago", warns=True))
    if state.get("last_error"):
        out.append(Said(f"the last pass failed: {state['last_error']}", warns=True))
    return out


def _of_row(info: dict, kept: Path | None = None) -> list[Said]:
    """What keeps the notes of a clone or of a gone one's tree from being saved. `kept` is
    that tree, where the clone is gone."""
    path, held = info["path"], info.get("held") or []
    out = []
    for row in held:
        reason = row["rule"]
        if reason.startswith(_HELD_NAME):
            rule = reason.removeprefix(_HELD_NAME)
            out.append(Said(f"{path}: a note whose name has a finding (credentials/{rule}), "
                            f"{row['path']}. Rename the note to save it.", warns=True))
        else:
            out.append(Said(f"{path}: {row['path']} is held, not saved ({reason})", warns=True))
    if any(row["text"] is None and row["rule"].startswith(
            ("held back:", "dropped with its rename")) for row in held):
        out.append(Said(f"{path}: deletions are waiting for a held note. Take the credential "
                        "out of its text or rename the note if the credential is in its name. "
                        "The deletions go with the next save.", warns=True))
    if info.get("push_error"):
        why = info["push_error"]
        if notesgate.NOT_THERE in why:
            why = ("it would send a credential that origin doesn't have. "
                   + notesgate.history_fix(kept or path))
        out.append(Said(f"{path}: push refused since {_moment(info.get('push_error_since'))}: "
                        f"{why}", warns=True))
    if info.get("reason"):
        out.append(Said(f"{path}: {info['reason']}", warns=True))
    since = {**(info.get("changing") or {}),
             **{note: row["since"] for note, row in (info.get("waiting") or {}).items()}}
    late = {note: at for note, at in since.items()
            if note not in {row["path"] for row in held} and _is_past(at, WAIT_WARN_S)}
    if late and not info.get("lost"):
        out.append(Said(f"{path}: not saved for more than two minutes, since "
                        f"{_moment(min(late.values()))}: {_names(late)}", warns=True))
    return out


_HELD_NAME = "dropped: credentials/name/"


def _hide_held_names(info: dict, lines: list[Said]) -> list[Said]:
    # The line on a second copy also names the note it is a copy of.
    paths = sorted({path for row in info.get("held") or ()
                    if row.get("hide_name") or row["rule"].startswith(_HELD_NAME)
                    for path in (row["path"], notesedits.copied_from(row["path"]))},
                   key=lambda path: (-len(path), path))
    if not paths:
        return lines
    labels = {path: f"held note {number}" for number, path in enumerate(paths, 1)}
    pattern = re.compile("|".join(map(re.escape, paths)))
    return [Said(pattern.sub(lambda match: labels[match[0]], line.text), warns=line.warns)
            for line in lines]


def _of_clone(info: dict) -> list[Said]:
    """What the looks at a clone that stands met."""
    path, out = info["path"], []
    out.extend(Said(f"{path}: {line}", warns=True)
               for line in (info.get("push_gate") or {}).get("lines", ()))
    looked = info.get("looked_at") or info.get("seen_at") or 0
    if _is_past(looked, WAIT_WARN_S):
        why = f": {info['look_why']}" if info.get("look_why") else ""
        out.append(Said(f"{path}: not read since {_moment(looked)}{why}", warns=True))
    if info.get("left_lock"):
        out.append(Said(f"{path}: git's index.lock was left there; until it is removed, a note "
                        "you delete stays in what is saved", warns=True))
    if info.get("no_log"):
        out.append(Said(f"{path}: git keeps no log of HEAD there, so a note you delete stays "
                        "in what is saved", warns=True))
    if info.get("unmerged"):
        out.append(Said(f"{path}: waiting until the conflict in it is settled: "
                        f"{_names(info['unmerged'])}", warns=True))
    if info.get("not_carried"):
        out.append(Said(f"{path}: what stands there isn't saved, as only plain files are: "
                        f"{_names(info['not_carried'])}", warns=True))
    left_out = info.get("left_out") or []
    if stays := [note for note in info.get("refused") or () if note not in left_out]:
        out.append(Said(f"{path}: has an older text or no file there, which git may have "
                        f"brought, so what was saved before stays: {_names(stays)}"))
    if left_out:
        out.append(Said(f"{path}: has an older text there, which git may have brought, and "
                        f"nothing of the note is in what is saved: {_names(left_out)}"))
    if info.get("ignored"):
        out.append(Said(f"{path}: not saved, as git is told to ignore it there: "
                        f"{_names(info['ignored'])}"))
    out += [Said(f"{path}: {copy} is a second copy of {notesedits.copied_from(copy)}, kept "
                 "under a name of its own")
            for copy in (info.get("memory") or {}).get("made") or ()]
    if not info.get("listed"):
        out.append(Said(f"{info['name']}: pulled by its repo; it comes home only where a "
                        "machine has an export row for it"))
    return out


def _of_retired(info: dict) -> list[Said]:
    """What a clone that is gone left behind; its held files have lines of their own."""
    waiting = info.get("waiting") or {}
    if info.get("lost"):
        return [Said(f"{info['path']}: the clone is gone, and with it what was not pushed: "
                     f"{_names(waiting)}", warns=True)]
    waiting = waiting.keys() - {row["path"] for row in info.get("held") or ()}
    return [Said(f"{info['path']}: the clone is gone, and not pushed yet: "
                 f"{_names(waiting)}", warns=True)] if waiting else []


def _of_hook(hook: dict) -> Said:
    if not hook.get("on"):
        return Said(f"session-start hook: off ({hook.get('reason', 'turns not installed')})")
    if hook.get("last"):
        return Said(f"session-start hook: on (last fired {_moment(hook['last'])}, "
                    f"{hook.get('source', '')})")
    return Said("session-start hook: on (never fired in this VM)")


def doctor_lines(env=None) -> list[str]:
    """The report's texts, as `moxi cloud setup` prints them."""
    return [line.text for line in report(env)]


def read_hook(env=None) -> dict:
    try:
        data = json.loads((_state_dir(env) / HOOK_FILE).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    # determine on/off from turns availability
    from moxi import modules
    if not modules.available("turns"):
        return {"on": False, "reason": "turns not installed"}
    loaded = modules.load("turns", interface=2)
    if not loaded.ok:
        return {"on": False, "reason": f"turns can't be loaded: {loaded.reason}"}
    if not any(entry.name == "cloud"
               for entry in modules.extensions("moxi.turns.listeners")):
        return {"on": False, "reason": "cloud's turns listener is not registered"}
    try:
        loaded.api.launch_additions("claude", cwd=os.getcwd(), env=os.environ)
    except Exception as exc:  # noqa: BLE001 -- the hook line reports the check
        return {"on": False, "reason": f"turns' Claude plugin can't be loaded: {exc}"}
    return {"on": True}


def record_hook(env=None, source: str = "") -> None:
    data = read_hook(env)
    data.update({"on": True, "last": _now_stamp()})
    if source:
        data["source"] = source
    try:
        path = _state_dir(env) / HOOK_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        from moxi import files
        files.atomic_write(path, json.dumps(data).encode("utf-8"))
    except OSError:
        pass


__all__ = ["BRANCH_PREFIX", "HOOK_FILE", "LOCK_FILE", "PID_FILE", "SPEC_PREFIX",
           "STATE_FILE", "Said", "doctor_lines", "one_pass", "prepare", "read_hook",
           "read_state", "record_hook", "report", "run_loop", "run_once", "start_background",
           "state_path", "stop_watcher", "wait_for_watcher", "watcher_running"]
