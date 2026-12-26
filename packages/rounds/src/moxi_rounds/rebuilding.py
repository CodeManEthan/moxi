"""Rebuilding a project's generated files in a merge that stopped on them, and running
its own commands over the files it settles in a merge.

A project names its generated files in `generated_files` (`settings.generated_files`):
`paths`, globs matched as `drift.is_shared` matches them (a glob with a `/` against the
whole path, `*` crossing `/`; one with none against the last part); `commands`, the
command lines that remake them; and `timeout_s`, how long the commands may run in all.
Three merges use the rebuild here: the lander's candidate build and its carry of a moved
batch onto the new head (`batching`), and `moxi rounds merge-target` in a build's
worktree (`merging`). No other merge rounds makes rebuilds.

`rebuild(place, generated_files, message)` runs in a checkout where a merge is under way
(`MERGE_HEAD` set), in this order:

1. Read the unmerged paths (`git diff --name-only -z --diff-filter=U`). When one of them
   matches no glob of `paths` it is a source conflict: nothing runs and nothing changes
   (`SOURCE`).
2. Write each unmerged path as git's merge left it (`restore_conflicts`: `git checkout
   -m`, its conflict markers and all; a path one side removed, the other side's bytes),
   so bytes a hand build or a killed rebuild left there count for nothing, and note
   them. End every live process carrying the tag an earlier rebuild left in the
   checkout's git folder (`end_leftovers`), write a fresh tag there, then run
   `commands` in order, in the checkout, each split into words as a check's command is,
   its first word found on `PATH` as `shutil.which` finds it, with no shell, output
   captured, the tag in its environment and its leftovers ended when it ends
   (`moxi.proc.run`'s `tag` and `end_leftovers`), within `timeout_s` in all. Each must
   exit 0, and `HEAD` and `MERGE_HEAD` must be what they were before them, whatever the
   commands' exit: one that moved means a command committed or ended the merge, and that
   is the failure named first (`moved_from`). The tag file is removed once the commands
   are over.
3. Read what the commands changed (`touched`): each path whose index entries, every
   stage, differ from those before them (`index_entries`, read after the restore), then
   each path whose working tree differs from the index (`git diff --name-only -z`) and
   the untracked files git does not ignore. Every such path must match `paths`: one that
   doesn't means a command wrote a source, staged or not.
4. Every path that was unmerged must have been removed, or rewritten into what the
   commands made: bytes other than git's merge left there, with no conflict markers
   (`has_conflict_markers`).
5. Stage the paths whose working tree still differs from the index (`git add --all
   --pathspec-from-file=- --pathspec-file-nul`, each path given literally, on stdin); a
   path a command staged itself is staged already, and counts in `staged` all the same.
   No unmerged path may be left.
6. Take the commit line (`commit_line`) and commit with `git commit -m`, the message
   given and the line in its last paragraph: the merge commit itself, both parents from
   `MERGE_HEAD`, under `finishing.MERGE_TIMEOUT_S`. git runs the repo's commit hooks
   (`pre-commit`, `prepare-commit-msg`, `commit-msg`, `post-commit`); one that refuses
   fails the rebuild.

Any failure is `FAILED`, with a one-line reason, the failing step's whole output and the
step it failed at (`step`): `RESTORE_STEP` (1 and 2's restore), `COMMANDS_STEP` (2),
`CHECK_STEP` (3 and 4), `STAGE_STEP` (5), `SETTLE_STEP` (the settled files) or
`COMMIT_STEP` (6). The lander takes a rebuild
that failed at `COMMIT_STEP` for a failed merge, since that commit runs the hooks and the
signing a merge runs, and any other for a conflict of the build's own. A failure
leaves the checkout as the failure found it: the caller puts it back (the lander aborts
and cleans; `merging` restores what `snapshot` saved). A git command that fails, a file
that can't be read or written (the tag's among them), and an error reading or ending an
earlier rebuild's processes are failures too, never raised.

**The settled files.** A project names files its own commands settle in a merge in
`settled_files` (`settings.settled_files`): `paths`, `commands` and `timeout_s`, as
`generated_files` has them. A merge owes them when both its sides changed a path of
`paths` since their merge-base (`to_settle`), whether or not git merged that path
cleanly; `to_settle` fills `{target}` in each command with the commit the build merges
with and `{tip}` with the build's own, so the command reads the same sides whichever of
them is checked out. The same merges run them as run the rebuild. The caller stops such a
merge before its commit (`finishing.MergeGit.start_merge`) and hands `rebuild` the table
as `settled_files`, with `generated_files` None where no generated path conflicted. The
commands then run between steps 5 and 6, over the merge with its generated files
rebuilt, by step 2's rules, `HEAD` and `MERGE_HEAD` kept among them; every path they
changed, staged or not, read as step 3 reads it, must match `paths`, and is staged as step
5 stages it. One that fails, commits, ends the merge or writes another path, staged or
not, is `FAILED` at `SETTLE_STEP`, which the lander takes
for a failed merge, not a conflict, and judges apart from the others: a command that is
missing or broken on the machine must blame no build, so one counts only while the same
commands changed a file (`Rebuilt.settled`) in another build's merge.

**The commit line.** A rebuilt or settled merge's tree is not what `git merge-tree`
makes of its two heads, so it carries the `Commit-Check:` line for its own staged tree
where the repo module gives one: rounds loads repo through `moxi.modules.load` and takes
the one line of repo's `api.rules(<checkout>)` that starts `Commit-Check:`, reading no
other. With repo not installed, no commit-proof piece registered, or `rules` raising,
there is no line, and the commit is made without one; the reason `rules` gave is kept
for a hook's refusal.

**The install.** A check of the lander's in a worktree of its own (the carry's, the
local check's) needs what the first of `commands` installs, which git ignores and the
worktree may lack or hold from another commit. `install(place, generated_files)` runs
that one command there, as step 2 runs `commands`, when the lockfiles at the checkout's
HEAD (each tracked file whose last part is one of `drift.LOCKFILES`, with its blob) are
not the ones it last ran with there, which `INSTALLED_FILE` in the checkout's git folder
holds. The file is written once the command exits 0 and removed before it starts, so a
failed or killed install runs again next time.

**Leftovers.** A rebuild's processes carry its tag. For a rounds process killed outright,
the tag stays in the checkout's git folder, and the next pass ends every live process
whose environment carries it before it resets, merges or rebuilds there; on Windows the
run's job ended them with the rounds process. A process that can't be ended is named, and
nothing is done in that checkout.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import files, proc

from . import drift
from .errors import UnfencedTest
from .gitreads import Git, GitError, git_env, make_commit

#: The file in a checkout's git folder that holds the tag of the rebuild running there,
#: or, in the lander's carry worktree, of the carry's check running there.
TAG_FILE = "moxi-rounds-rebuild-tag"
#: The file in a checkout's git folder that holds the lockfiles the first of
#: `generated_files.commands` last ran with there (`install`).
INSTALLED_FILE = "moxi-rounds-installed"
#: The command a builder runs to merge the target into a build's branch in a project
#: with generated files.
MERGE_TARGET = "moxi rounds merge-target"
#: How a rebuild ended: committed, stopped by a source conflict, or failed.
COMMITTED, SOURCE, FAILED = "committed", "source", "failed"
#: The steps a rebuild fails at (`Rebuilt.step`), by the module docstring's numbers.
RESTORE_STEP, COMMANDS_STEP, CHECK_STEP, STAGE_STEP, SETTLE_STEP, COMMIT_STEP = (
    "restore", "commands", "check", "stage", "settle", "commit")
#: The line a rebuilt merge's message carries for its own staged tree.
CHECK_TRAILER = "Commit-Check:"
#: How long a tagged leftover gets to end after it is asked to, before it is killed.
LEFTOVER_GRACE_S = 5.0

_WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class Rebuilt:
    """What `rebuild` did: `state` (`COMMITTED`, `SOURCE` or `FAILED`); `commit`, the
    merge commit made; `staged`, every path it staged; `sources` and `generated_paths`, the
    unmerged paths outside and inside `paths`; `failure`, one line saying why it failed;
    `output`, the failing step's whole output; `step`, the step it failed at
    (`COMMIT_STEP` and the others); `code`, the commit's exit code when that step ran
    (124 when it gave no answer in time); `no_line`, why the commit carries no
    `Commit-Check:` line, when it doesn't; `settled`, the paths the commands of
    `settled_files` changed, staged by them or not, None where they weren't run to their
    end; and `moved_from`, the `HEAD` before the commands, where one of them committed or
    ended the merge."""

    state: str
    commit: str | None = None
    staged: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    generated_paths: tuple[str, ...] = ()
    failure: str | None = None
    output: str = ""
    no_line: str | None = None
    step: str | None = None
    code: int | None = None
    settled: tuple[str, ...] | None = None
    moved_from: str | None = None

    @property
    def ok(self) -> bool:
        return self.state == COMMITTED

    @property
    def refused(self) -> bool:
        """Whether its commit failed: the hooks and the signing a merge runs."""
        return self.state == FAILED and self.step == COMMIT_STEP

    @property
    def unsettled(self) -> bool:
        """Whether the commands of `settled_files` failed."""
        return self.state == FAILED and self.step == SETTLE_STEP


@dataclass
class Snapshot:
    """What a merge left in a checkout before a rebuild, for `restore`: the index
    entries of every path (`entries`, path to its `ls-files -s` lines), the bytes of each
    path whose working tree differs from the index (`bytes_of`, None where it is
    absent), and the untracked files git does not ignore (`untracked`)."""

    entries: dict[str, list[str]] = field(default_factory=dict)
    bytes_of: dict[str, bytes | None] = field(default_factory=dict)
    untracked: frozenset[str] = frozenset()


# -- paths -------------------------------------------------------------------------------

def is_generated(path: str, globs: Sequence[str]) -> bool:
    """Whether `path`, as git names it with `/`, matches a glob of `globs`."""
    return drift.is_shared(path, globs)


def merge_way(target: str, *, has_merge_target: bool) -> str:
    """How a builder is told to merge `target` into the build's branch: by
    `moxi rounds merge-target` where the project has it (`settings.has_merge_target`),
    else by hand."""
    if has_merge_target:
        return f"{MERGE_TARGET} in the build's worktree"
    return f"git merge --no-ff {target} in the build's worktree"


def paths_to_settle(git: Git, settled_files: Mapping | None, *, target: str, tip: str
                    ) -> list[str]:
    """The paths of `settled_files.paths` that both the build's commit `tip` and `target`
    changed since their merge-base, sorted; none where the project names no such table."""
    bases = () if settled_files is None else git.merge_bases(target, tip)
    if not bases:
        return []
    both = git.changed_paths(bases[0], target) & git.changed_paths(bases[0], tip)
    return sorted(one for one in both if is_generated(one, settled_files["paths"]))


def to_settle(git: Git, settled_files: Mapping | None, *, target: str, tip: str
              ) -> dict | None:
    """The `settled_files` table a merge of the build's commit `tip` with `target` owes,
    `{target}` and `{tip}` in its commands filled in; None where the merge has nothing to
    settle (`paths_to_settle`)."""
    from . import checking

    if not paths_to_settle(git, settled_files, target=target, tip=tip):
        return None
    commands = checking.fill(settled_files["commands"], {"target": target, "tip": tip},
                             also=("target",))
    return {**settled_files, "commands": commands}


def _zlist(out: str) -> list[str]:
    return [one for one in out.split("\0") if one]


def unmerged(git: Git) -> list[str]:
    """The paths a stopped merge left unmerged in the checkout."""
    return _zlist(git._run("diff", "--name-only", "-z", "--diff-filter=U")[1])


def changed(git: Git) -> list[str]:
    """The paths whose working tree differs from the index, then the untracked files git
    does not ignore."""
    tracked = _zlist(git._run("diff", "--name-only", "-z")[1])
    untracked = _zlist(git._run("ls-files", "-z", "--others", "--exclude-standard")[1])
    return list(dict.fromkeys((*tracked, *untracked)))


def index_entries(git: Git) -> dict[str, list[str]]:
    """The index entries of every path, path to its `ls-files -s` lines, every stage of a
    conflicted path among them."""
    entries: dict[str, list[str]] = {}
    for line in _zlist(git._run("ls-files", "-s", "-z")[1]):
        _info, _tab, path = line.partition("\t")
        entries.setdefault(path, []).append(line)
    return entries


def touched(git: Git, before: Mapping[str, list[str]]) -> list[str]:
    """The paths changed since the index held `before` (`index_entries`): each whose
    index entries differ, sorted, then those `changed` gives."""
    now = index_entries(git)
    staged = [one for one in sorted(set(now) | set(before))
              if now.get(one) != before.get(one)]
    return list(dict.fromkeys((*staged, *changed(git))))


def heads(git: Git) -> tuple[str | None, str | None]:
    """The commits `HEAD` and `MERGE_HEAD` name, None for one that names none."""
    found = []
    for ref in ("HEAD", "MERGE_HEAD"):
        code, out = git._run("rev-parse", "--verify", "--quiet", ref, ok=(0, 1))
        found.append(out.strip() if code == 0 else None)
    return found[0], found[1]


def moved_line(before: tuple[str | None, str | None], after: tuple[str | None, str | None]
               ) -> str | None:
    """What is said of commands that left `HEAD` or `MERGE_HEAD` other than `before`
    (`heads`) found them, `after` being what they are now; None when both are as they
    were."""
    if after == before:
        return None
    said = [f"{ref} was {old or 'none'} and is {new or 'none'}"
            for ref, old, new in zip(("HEAD", "MERGE_HEAD"), before, after, strict=True)
            if old != new]
    return "a command committed or ended the merge: " + "; ".join(said)


def stage(git: Git, paths: Sequence[str]) -> None:
    """Stage `paths` as they are in the working tree, removals included, each given
    literally on stdin, so no command line grows with them."""
    if not paths:
        return
    listed = "".join(f":(literal){one}\0" for one in paths)
    git._run("add", "--all", "--pathspec-from-file=-", "--pathspec-file-nul",
             stdin_data=listed)


_OPENS = re.compile(rb"^<{7,}(?:[ \t\r]|$)", re.MULTILINE)
_CLOSES = re.compile(rb"^>{7,}(?:[ \t\r]|$)", re.MULTILINE)


def has_conflict_markers(data: bytes) -> bool:
    """Whether `data` holds a conflict as git writes one: a line opening it with seven or
    more `<` and a later line closing it with as many `>`. A line of `=` alone, as a
    heading's underline, is not one."""
    opened = _OPENS.search(data)
    return opened is not None and _CLOSES.search(data, opened.end()) is not None


def restore_conflicts(git: Git, paths: Sequence[str]) -> None:
    """Write each unmerged path of `paths` into the working tree as git's merge left it:
    one with both sides by `git checkout -m` (its conflict with markers; a binary one
    ours), one a side removed by the other side's stage. Its index entries stay as they
    are, and no hook runs."""
    wanted = set(paths)
    stages: dict[str, set[str]] = {}
    for line in _zlist(git._run("ls-files", "-u", "-z")[1]):
        info, _tab, path = line.partition("\t")
        if path in wanted:
            stages.setdefault(path, set()).add(info.split()[2])
    both = [one for one, held in stages.items() if {"2", "3"} <= held]
    if both:
        listed = "".join(f":(literal){one}\0" for one in both)
        with tempfile.TemporaryDirectory() as no_hooks_dir:
            git._run("-c", f"core.hooksPath={no_hooks_dir}", "checkout", "-m",
                     "--pathspec-from-file=-", "--pathspec-file-nul", stdin_data=listed)
    for side in ("2", "3"):
        kept = [one for one, held in stages.items() if held & {"2", "3"} == {side}]
        if kept:
            git._run("checkout-index", "--force", f"--stage={side}", "-z", "--stdin",
                     stdin_data="".join(one + "\0" for one in kept))


def _read(place: Path, path: str) -> bytes | None:
    try:
        return (place / path).read_bytes()
    except OSError:
        return None


# -- the tag and its leftovers -----------------------------------------------------------

def git_dir(place: Path) -> Path:
    """The checkout's own git folder."""
    out = Git(place)._run("rev-parse", "--absolute-git-dir")[1].strip()
    return Path(out)


def _tagged(tag: str) -> list:
    """The live processes whose environment carries `tag`, this one left out."""
    import psutil

    found = []
    me = os.getpid()
    for process in psutil.process_iter():
        if process.pid == me:
            continue
        env = proc.process_env(process.pid)
        if env is None or env.get(proc.RUN_TAG_ENV) != tag:
            continue
        try:
            if process.status() != psutil.STATUS_ZOMBIE:
                found.append(process)
        except psutil.Error:
            continue
    return found


def end_tagged(tag: str) -> list[int]:
    """End every live process carrying `tag`: each is asked to end, and killed when it
    hasn't within `LEFTOVER_GRACE_S`. Gives the pids it could not end. Nothing is read on
    Windows, where a run's job ends its processes."""
    import psutil

    if not tag or _WINDOWS:
        return []
    processes = _tagged(tag)
    for one in processes:
        try:
            one.terminate()
        except psutil.Error:
            pass
    _gone, alive = psutil.wait_procs(processes, timeout=LEFTOVER_GRACE_S)
    for one in alive:
        try:
            one.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(alive, timeout=LEFTOVER_GRACE_S)
    return [one.pid for one in _tagged(tag)]


def end_leftovers(place: Path) -> list[int]:
    """End every live process carrying the tag an earlier rebuild left in the checkout
    at `place` (`end_tagged`), then remove the tag file. Gives the pids it could not end,
    and leaves the tag file while there is one; empty when none is left."""
    tag_file = git_dir(place) / TAG_FILE
    try:
        tag = tag_file.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return []
    left = end_tagged(tag)
    if left:
        return left
    tag_file.unlink(missing_ok=True)
    return []


def leftovers_line(left: Sequence[int]) -> str:
    """What is said of tagged processes of an earlier rebuild that could not be
    ended."""
    return ("a process of an earlier rebuild of the generated files still runs there "
            f"and could not be ended (pid {', '.join(map(str, left))})")


# -- the commit line ---------------------------------------------------------------------

def commit_line(place: Path) -> tuple[str | None, str | None]:
    """The `Commit-Check:` line the repo module gives for the staged tree of the work
    tree at `place`, and why there is none when there isn't: repo not installed, no
    commit-proof piece registered there, or `rules` raising."""
    from moxi import modules

    if not modules.available("repo"):
        return None, "the repo module is not installed"
    found = modules.load("repo", interface=1)
    if not found.ok:
        return None, f"the repo module did not load: {found.reason}"
    try:
        lines = found.api.rules(place)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - every failure of rules means no line
        return None, f"moxi repo rules gave no line: {exc}"
    line = next((one for one in lines if one.startswith(CHECK_TRAILER)), None)
    if line is None:
        return None, "moxi repo rules gives no Commit-Check line in this repo"
    return line, None


def with_line(message: str, line: str | None) -> str:
    """`message` with `line` as its last paragraph, when there is one."""
    return message if line is None else f"{message.rstrip()}\n\n{line}\n"


# -- the rebuild -------------------------------------------------------------------------

def _words(command: str) -> list[str] | None:
    """The words of `command` with its first found on `PATH`; None when it isn't."""
    words = shlex.split(command)
    found = shutil.which(words[0])
    return None if found is None else [found, *words[1:]]


def _first(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _said(done) -> str:
    return "\n".join(part.strip() for part in (done.stdout or "", done.stderr or "")
                     if isinstance(part, str) and part.strip())


def _failed(failure: str, output: str = "", *, step: str, **fields) -> Rebuilt:
    return Rebuilt(FAILED, failure=failure, output=output, step=step, **fields)


def _ran(git: Git, place: Path, table: Mapping, *, step: str, conflicted: tuple[str, ...]
         ) -> tuple[Rebuilt | None, list[str]]:
    """Run the commands of `table` in the merge under way at `place`, by step 2's rules:
    the failure, `HEAD` or `MERGE_HEAD` moved before any other, else None and what they
    changed (`touched`)."""
    held, was = index_entries(git), heads(git)
    why, output = run_commands(place, table)
    moved = moved_line(was, heads(git))
    if moved is not None:
        return _failed(moved, output, step=step, generated_paths=conflicted,
                       moved_from=was[0]), []
    if why is not None:
        return _failed(why, output, step=step, generated_paths=conflicted), []
    return None, touched(git, held)


def run_commands(place: Path, table: Mapping) -> tuple[str | None, str]:
    """Run the commands of `table`, a `generated_files` or a `settled_files`, in order in
    the checkout at `place`, tagged, within its `timeout_s` in all. Gives why they failed
    (None when every one exited 0) and the failing command's output."""
    left = end_leftovers(place)
    if left:
        return leftovers_line(left), ""
    tag_file = git_dir(place) / TAG_FILE
    tag = f"rounds-rebuild-{uuid.uuid4().hex}"
    files.atomic_write(tag_file, tag + "\n", mode=0o644)
    deadline = time.monotonic() + float(table["timeout_s"])
    try:
        for command in table["commands"]:
            argv = _words(command)
            if argv is None:
                return (f"{command!r} can't start: {shlex.split(command)[0]} is not "
                        "found on PATH"), ""
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return (f"the commands ran past their {table['timeout_s']} s "
                        f"before {command!r}"), ""
            try:
                done = proc.run(argv, timeout_s=remaining, cwd=place, env=git_env(),
                                stdin_data="", tag=tag, end_leftovers=True)
            except subprocess.TimeoutExpired as exc:
                out = "\n".join(part for part in (exc.output, exc.stderr)
                                if isinstance(part, str) and part.strip())
                return (f"{command!r} ran past the commands' {table['timeout_s']} s"
                        ), out
            except OSError as exc:
                return f"{command!r} can't start: {exc}", ""
            output = _said(done)
            if done.returncode != 0:
                first = _first(output)
                return (f"{command!r} exited {done.returncode}"
                        + (f": {first}" if first else "")), output
    finally:
        tag_file.unlink(missing_ok=True)
    return None, ""


def lockfiles(place: Path) -> str:
    """The lockfiles of HEAD in the checkout at `place`: each tracked path whose last
    part is one of `drift.LOCKFILES`, after its blob, one a line, sorted."""
    out = Git(place)._run("ls-tree", "-r", "-z", "HEAD")[1]
    found = []
    for entry in out.split("\0"):
        meta, _tab, path = entry.partition("\t")
        if path and path.rsplit("/", 1)[-1] in drift.LOCKFILES:
            found.append(f"{meta.split()[2]} {path}\n")
    return "".join(sorted(found))


def install(place: str | os.PathLike, generated_files: Mapping) -> tuple[str | None, str]:
    """Run the first of `generated_files`' commands in the checkout at `place` when its
    lockfiles are not the ones it last ran with there, by the module docstring's
    install. Gives why it failed (None when it ran and exited 0, or had no need to run,
    or there is no command) and the command's output."""
    place = Path(place)
    first = list(generated_files["commands"])[:1]
    if not first:
        return None, ""
    marker = git_dir(place) / INSTALLED_FILE
    now = lockfiles(place)
    try:
        if marker.read_text(encoding="utf-8") == now:
            return None, ""
    except FileNotFoundError:
        pass
    marker.unlink(missing_ok=True)
    why, output = run_commands(place, {**generated_files, "commands": first})
    if why is None:
        files.atomic_write(marker, now, mode=0o644)
    return why, output


def rebuild(place: str | os.PathLike, generated_files: Mapping | None, message: str, *,
            settled_files: Mapping | None = None) -> Rebuilt:
    """Rebuild the generated files of the merge under way in the checkout at `place`,
    settle its `settled_files` and commit it with `message`, by the steps of this module's
    docstring. `generated_files` is the project's `settings.generated_files`, None to
    rebuild nothing; `settled_files` is what `to_settle` gives for the merge, None to
    settle nothing. A failure leaves the checkout as the step that failed left it."""
    import psutil

    place = Path(place)
    git = Git(place)
    globs = [] if generated_files is None else list(generated_files["paths"])
    now: list[str] = []
    settled: tuple[str, ...] | None = None
    conflicted: tuple[str, ...] = ()
    at = RESTORE_STEP
    try:
        stopped = unmerged(git)
        sources = tuple(one for one in stopped if not is_generated(one, globs))
        conflicted = tuple(one for one in stopped if is_generated(one, globs))
        if sources:
            return Rebuilt(SOURCE, sources=sources, generated_paths=conflicted)
        if generated_files is not None:
            restore_conflicts(git, conflicted)
            before = {one: _read(place, one) for one in conflicted}
            at = COMMANDS_STEP
            failed, now = _ran(git, place, generated_files, step=at, conflicted=conflicted)
            if failed is not None:
                return failed
            at = CHECK_STEP
            wrote = [one for one in now if not is_generated(one, globs)]
            if wrote:
                return _failed("a command wrote a path outside generated_files.paths: "
                               + ", ".join(wrote), step=at, generated_paths=conflicted)
            after = {one: _read(place, one) for one in conflicted}
            same = [one for one in conflicted if after[one] == before[one]]
            if same:
                return _failed("the commands left a conflicted path as git's merge left "
                               "it: " + ", ".join(same), step=at,
                               generated_paths=conflicted)
            marked = [one for one in conflicted
                      if after[one] is not None and has_conflict_markers(after[one])]
            if marked:
                return _failed("the commands left conflict markers in a conflicted path: "
                               + ", ".join(marked), step=at, generated_paths=conflicted)
            at = STAGE_STEP
            stage(git, changed(git))
            left = unmerged(git)
            if left:
                return _failed("a path is still unmerged after the rebuild: "
                               + ", ".join(left), step=at, generated_paths=conflicted)
        if settled_files is not None:
            at = SETTLE_STEP
            failed, wrote_now = _ran(git, place, settled_files, step=at,
                                     conflicted=conflicted)
            if failed is not None:
                return failed
            wrote = [one for one in wrote_now
                     if not is_generated(one, settled_files["paths"])]
            if wrote:
                return _failed("a command wrote a path outside settled_files.paths: "
                               + ", ".join(wrote), step=at, generated_paths=conflicted)
            stage(git, changed(git))
            settled = tuple(wrote_now)
            now = list(dict.fromkeys((*now, *wrote_now)))
        line, no_line = commit_line(place)
        at = COMMIT_STEP
        code, said = _commit(place, with_line(message, line))
    except GitError as exc:
        return _failed(exc.reason, step=at, generated_paths=conflicted)
    except OSError as exc:
        return _failed(f"the rebuild could not read or write a file: {exc}", step=at,
                       generated_paths=conflicted)
    except psutil.Error as exc:
        return _failed(f"the processes of an earlier rebuild could not be read or ended: "
                       f"{exc}", step=at, generated_paths=conflicted)
    if code != 0:
        first = _first(said)
        why = "the commit was refused" + (f": {first}" if first else "")
        if no_line is not None:
            why += f" ({no_line})"
        return _failed(why, said, step=COMMIT_STEP, generated_paths=conflicted,
                       staged=tuple(now), no_line=no_line, code=code)
    head = git._run("rev-parse", "--verify", "HEAD")[1].strip()
    return Rebuilt(COMMITTED, commit=head, staged=tuple(now), generated_paths=conflicted,
                   no_line=no_line, settled=settled)


def _commit(place: Path, message: str) -> tuple[int, str]:
    """Conclude the merge under way with `message`, as `finishing.MergeGit.merge` runs
    its merge: the exit code and what git printed."""
    from .finishing import MERGE_TIMEOUT_S

    return make_commit(place, "the commit", "commit", "--quiet", "-m", message,
                       timeout_s=MERGE_TIMEOUT_S)


# -- putting a build's worktree back ------------------------------------------------------

def snapshot(place: str | os.PathLike) -> Snapshot:
    """What the merge under way in the checkout at `place` left there, for `restore`."""
    place = Path(place)
    git = Git(place)
    entries = index_entries(git)
    tracked = _zlist(git._run("diff", "--name-only", "-z")[1])
    untracked = _zlist(git._run("ls-files", "-z", "--others", "--exclude-standard")[1])
    return Snapshot(entries=entries,
                    bytes_of={one: _read(place, one) for one in tracked},
                    untracked=frozenset(untracked))


def _zero(lines: list[str]) -> str:
    """The null object id, as long as the ids of `lines`, `ls-files -s` lines."""
    return "0" * len(lines[0].split()[1])


def restore(place: str | os.PathLike, saved: Snapshot) -> None:
    """Put the checkout at `place` back as `saved` found it: each path whose index
    entries differ gets the saved ones back (a conflicted path its three stages), each
    path the working tree changed since gets its saved bytes or the index's, and each
    untracked file made since is removed. Runs no hook."""
    place = Path(place)
    git = Git(place)
    now = index_entries(git)
    feed = []
    for path in sorted(set(now) | set(saved.entries)):
        if now.get(path) == saved.entries.get(path):
            continue
        feed.append(f"0 {_zero(saved.entries.get(path) or now[path])} 0\t{path}")
        feed += saved.entries.get(path, [])
    if feed:
        git._run("update-index", "-z", "--index-info",
                 stdin_data="".join(one + "\0" for one in feed))
    tracked = _zlist(git._run("diff", "--name-only", "-z")[1])
    untracked = _zlist(git._run("ls-files", "-z", "--others", "--exclude-standard")[1])
    for path in untracked:
        if path not in saved.untracked:
            (place / path).unlink(missing_ok=True)
    back = [path for path in tracked if path not in saved.bytes_of]
    if back:
        git._run("checkout-index", "--force", "-z", "--stdin",
                 stdin_data="".join(one + "\0" for one in back))
    for path, data in saved.bytes_of.items():
        target = place / path
        if data is None:
            target.unlink(missing_ok=True)
        elif _read(place, path) != data:
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                mode = stat.S_IMODE(target.stat().st_mode)
            except OSError:
                mode = 0o644
            files.atomic_write(target, data, mode=mode)


__all__ = [
    # keep-sorted start
    "CHECK_STEP",
    "CHECK_TRAILER",
    "COMMANDS_STEP",
    "COMMITTED",
    "COMMIT_STEP",
    "FAILED",
    "INSTALLED_FILE",
    "LEFTOVER_GRACE_S",
    "MERGE_TARGET",
    "RESTORE_STEP",
    "Rebuilt",
    "SETTLE_STEP",
    "SOURCE",
    "STAGE_STEP",
    "Snapshot",
    "TAG_FILE",
    "changed",
    "commit_line",
    "end_leftovers",
    "end_tagged",
    "git_dir",
    "has_conflict_markers",
    "heads",
    "index_entries",
    "install",
    "is_generated",
    "leftovers_line",
    "lockfiles",
    "merge_way",
    "moved_line",
    "paths_to_settle",
    "rebuild",
    "restore",
    "restore_conflicts",
    "run_commands",
    "snapshot",
    "stage",
    "to_settle",
    "touched",
    "unmerged",
    "with_line",
    # keep-sorted end
]
