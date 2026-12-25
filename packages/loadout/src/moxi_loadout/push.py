"""`moxi loadout push`: the loadout folder's branch sent to its remote through repo's
committer, with every line it sends scanned by secrets first.

The push is a feature that repo and secrets turn on: with both installed it is on;
without either, `push()` refuses with one line naming what is missing and the install
line that adds it. Both are reached in process through `moxi.modules.load`, at the
point of use: repo's interface 4, whose `outgoing` lists the commits a push sends and whose
shared reader `read_added` gives every line the scan judges, and secrets' interface 1. Loadout keeps no git read of its own for the
scan.

`push()` runs on demand only, never on a timer. With the loadout folder in a git work
tree and a branch checked out:

1. It reads the tip of that branch on the remote `push.remote` (`git ls-remote`) and
   fetches it into `refs/remotes/<remote>/<branch>`, for the advice on commits this clone
   lacks and for `push_state()`. A remote it can't read refuses.
2. It takes the commits the remote lacks from repo's `outgoing`, as each push address
   lists them: a commit reachable from `HEAD` that any push address of `push.remote` lacks
   is in (on a first push, every commit), and an address that gives no answer fails the
   push with the reason and the command that shows what git says. It scans each of them,
   oldest first and 200 at a time (repo's `in_parts`, which says on stderr how far it is
   for more than 200), the user's own commits included, with secrets' `scan_lines` and the
   sets `push.sets`: the lines each adds, its author and committer
   lines (`name <email>` as `git log --encoding=UTF-8 --format=%an <%ae>` and `%cn
   <%ce>` print them, at the path `@author`, lines 1 and 2, as notes' push gate scans
   them), its message as `git log --encoding=UTF-8 --format=%B` prints it (at
   `@message`, a line each, trailing newlines dropped) and the path of each file it adds
   (at `@path`, line N the Nth new file in git's path order). A merge's lines and new
   files are those it adds against every parent, so a merge brings in only what it wrote
   itself, and a new file it drops leaves its number empty. When `push.sets` leaves out
   `private-names`, it asks repo whether each of the remote's push URLs reads without
   credentials. If any one does, the destination is public and gets a second
   `private-names` scan with no private allowances; a private or unknown destination
   keeps the setting. A hit refuses.
3. It runs repo's committer with the spec `loadout/push`, whose path is the loadout
   folder's in its repo, in two passes. The spec's prepare step scans the lines a pass
   staged, and the paths of the files it adds (numbered among the folder's new files),
   with the same sets and refuses the pass on a hit. The first pass commits and pushes nothing; a refused or failed first pass ends
   the push with nothing sent. The second pass pushes the branch to `push.remote` when
   it is ahead, with no wait after a failed push, and commits whatever changed in
   between, through the same scan. The first pass, having no remote, also clears the
   committer's record of any other branch's failed `loadout/push` push, so the second
   pushes the checked-out branch alone. repo's push part runs whatever its commit part returned, so when the second
   pass refuses something staged after the first, the branch step 2 scanned is still
   pushed, and the result says so.
4. It returns a `Result` and keeps it in `STATE/loadout/push.json` (`last()`): `pushed` with the
   commit count, `clean` (nothing to push), `refused` with each hit's commit, path, line
   and rule, or `failed` with the reason. Exit 0 for pushed or clean, 3 refused, 1
   failed, as `moxi repo commit` uses them. A push the remote rejects because it has
   commits this clone lacks says to merge or rebase onto them first.

`push_state()` reads how the push stands without reaching the remote, for the doctor and
for other modules: on, or off with what is missing; never pushed; how many commits ahead
of the remote-tracking ref and behind it; and the last result.

A refusal never names the matched text. Each hit carries the commit it is in (or
`staged`) and secrets' fingerprint of the match, which an allowlist line takes; the
result's `advice()` says what to do: fix a staged file, rewrite a commit that holds the
secret (fixing the file leaves the old commit, which the push would still send; a name
in an author or committer line is rewritten with another identity, a message reworded, a
file's name renamed), or, for a hit that is no secret, add a line to the private
allowlist. Every rewrite keeps the history's merges (`--rebase-merges`), and one that
reaches a commit with no parent names `git rebase --root`, since `<commit>~1` doesn't
exist there. A line with several matches is named once, with their count.

The scan reads secrets' two allowlist files as notes' judges do: the public
`.secrets-allow` at the work tree's top (credentials lines only) and the private
`secrets-allow-private` in the repo's common git dir, which git never tracks. One that
can't be read is read as empty, which only takes allowances away, and the result says
why. A set that can't run (a private-names list that can't be read) fails the push, so
nothing unscanned goes out.

The public-destination check uses repo's `reads_anonymously`, reached through the same
loaded API as its other calls. An older repo API without that call is an unknown answer,
so the setting stands.

The spec is built at each run and not saved in the repo's git config, so `moxi repo
commit`, which runs every saved spec, never pushes the loadout folder without the scan
of step 2. `moxi repo specs` still lists it, with its last result.

What it can't hold: a commit made by hand between step 2 and the second pass's push is
sent unscanned. A push made with git itself, outside loadout, is never scanned. A failed
push leaves repo's doctor record for the spec, whose fix names `moxi repo commit`; that
command doesn't run an unsaved spec, so the retry is the next `moxi loadout push`, and a
push that goes (or finds nothing to send) clears the record.
"""

from __future__ import annotations

import dataclasses
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from moxi import times

#: The committer spec's name.
SPEC = "loadout/push"
#: The modules the push needs.
NEEDS = ("repo", "secrets")
#: The interface each needed module is reached through: repo's 4 holds `outgoing` and
#: `read_added`.
INTERFACES = {
    "repo": 4,
    "secrets": 1,
}
STATUSES = ("pushed", "clean", "refused", "failed")
EXIT_CODES = {"pushed": 0, "clean": 0, "refused": 3, "failed": 1}
#: Seconds the push waits for another committer pass's lock.
LOCK_WAIT_S = 30.0
#: Seconds a git call that reaches the remote may take.
REMOTE_TIMEOUT_S = 120.0
#: Seconds any other git call may take.
GIT_TIMEOUT_S = 60.0
#: The allowlist files, as secrets reads them.
PUBLIC_ALLOW = ".secrets-allow"
PRIVATE_ALLOW = "secrets-allow-private"
#: Why a private-name hit is checked even though `push.sets` leaves that set out.
PUBLIC_REMOTE_NOTE = ("the remote reads without credentials, so private names are checked "
                      "here whatever push.sets says")
#: The path a commit's author and committer lines are scanned at, as notes' push gate
#: scans them, so one allowlist line keeps a name in either.
AUTHOR = "@author"
#: The path a commit's message is scanned at.
MESSAGE = "@message"
#: The path the names of the files a commit adds are scanned at.
PATH = "@path"


@dataclass(frozen=True)
class Hit:
    """One hit: `commit` is the commit's full id, or None for a staged line; `rule` is
    `<set>/<rule id>`; `fingerprint` is secrets' `sha256:` and 16 hex digits of the
    matched text, which an allowlist line takes."""

    commit: str | None
    path: str
    line: int
    rule: str
    fingerprint: str

    def words(self) -> str:
        """`<commit's 12> <path> line <n> <rule>`, or `staged <path> ...` for the index;
        `<commit's 12> author <rule>` (or `committer`), `<commit's 12> message line <n>
        <rule>` for a commit's own lines, and `<commit's 12> path <n> <rule>` (or `staged
        path <n> ...`) for the name of the Nth file it adds."""
        where = self.commit[:12] if self.commit else "staged"
        if self.path == AUTHOR:
            return f"{where} {'author' if self.line == 1 else 'committer'} {self.rule}"
        if self.path == MESSAGE:
            return f"{where} message line {self.line} {self.rule}"
        if self.path == PATH:
            return f"{where} path {self.line} {self.rule}"
        return f"{where} {self.path} line {self.line} {self.rule}"

    def as_dict(self) -> dict:
        return {"commit": self.commit, "path": self.path, "line": self.line,
                "rule": self.rule, "fingerprint": self.fingerprint}


@dataclass(frozen=True)
class Result:
    """One push's outcome.

    `status` is one of `STATUSES`; `detail` the reason for `refused` and `failed`, or a
    note; `hits` each hit that refused it; `pushed` how many commits reached the remote
    (with `refused` or `failed`, those a second pass pushed before its refused commit);
    `remote` and `branch` what
    it pushed to; `missing` the modules it needs and lacks; `fix` the one command that
    helps, or None; `allow_file` the private allowlist a hit can be kept in; `notes`
    lines worth saying, such as an allowlist read as empty; `at` when it ended; `roots`
    the hits' commits that have no parent, which a rewrite reaches with `git rebase
    --root`.

    `line()` names each hit; `summary()`, the doctor's words, counts them instead, and
    `next_step()` says what clears them.
    """

    status: str
    detail: str = ""
    hits: tuple[Hit, ...] = ()
    pushed: int = 0
    remote: str | None = None
    branch: str | None = None
    missing: tuple[str, ...] = ()
    fix: str | None = None
    allow_file: str | None = None
    notes: tuple[str, ...] = ()
    at: float = field(default_factory=time.time)
    roots: tuple[str, ...] = ()

    @property
    def exit_code(self) -> int:
        return EXIT_CODES.get(self.status, 1)

    def _where(self) -> str:
        return f"{self.remote} {self.branch}" if self.remote and self.branch else "the remote"

    def line(self) -> str:
        """The one line `moxi loadout push` prints."""
        if self.status == "pushed":
            return f"pushed {_commits(self.pushed)} to {self._where()}"
        if self.status == "clean":
            return f"clean: {self._where()} has every commit"
        return self._said(listed(self.hits) or self.detail)

    def summary(self) -> str:
        """`line()` with the hits counted, not named: how many, in how many commits (or
        staged), and in which kind of line."""
        if not self.hits:
            return self.line()
        return self._said(counted(self.hits))

    def next_step(self) -> str | None:
        """For a refusal on hits, what clears them, in one line; else None."""
        if self.status != "refused" or not self.hits:
            return None
        made = [h for h in self.hits if h.commit is not None]
        acts = []
        if len(made) < len(self.hits):
            acts.append("fix or rename the staged files")
        if made:
            acts.append("rewrite the commits that hold them (git rebase -i --rebase-merges "
                        f"{self._upstream(made)})")
        what = ", ".join(acts)
        if self.allow_file and self._allowable_hits():
            what += f", or keep a hit that is no secret in {self.allow_file}"
        return (f"{what}, then moxi loadout push, which names each hit and the allowlist "
                "line for it")

    def _said(self, what: str) -> str:
        if self.pushed:
            return (f"{self.status}: pushed {_commits(self.pushed)} to {self._where()}; "
                    f"not committed: {what}")
        return f"{self.status}: not pushed: {what}"

    def advice(self) -> list[str]:
        """What to do about a refusal or a failure, a line each."""
        out = list(self.notes)
        if self.fix:
            out.append(f"run: {self.fix}")
        staged = [h for h in self.hits if h.commit is None]
        made = [h for h in self.hits if h.commit is not None]
        if [h for h in staged if h.path != PATH]:
            out.append("a staged hit is in a file not yet committed: fix the file, then "
                       "run moxi loadout push again")
        if [h for h in staged if h.path == PATH]:
            out.append("a staged hit in a file's name (path N is the Nth new file under the "
                       "loadout folder, in git's path order): rename the file, then run "
                       "moxi loadout push again")
        people = [h for h in made if h.path == AUTHOR]
        if people:
            out.append("a hit in an author or committer line: set user.name and user.email "
                       "to what may go out, rewrite those commits with it (git rebase "
                       "--rebase-merges --exec 'git commit --amend --no-edit --reset-author "
                       f"--allow-empty' {self._upstream(people)}), then run moxi loadout "
                       "push again")
        said = [h for h in made if h.path == MESSAGE]
        if said:
            out.append("a hit in a commit's message: reword the commit (git rebase -i "
                       f"--rebase-merges {self._upstream(said)} and reword it, or git commit "
                       "--amend when it is the newest), then run moxi loadout push again; "
                       "revoke a real secret too")
        names = [h for h in made if h.path == PATH]
        if names:
            out.append("a hit in a file's name: path N is the Nth name git show "
                       "--diff-merges=first-parent --no-renames --diff-filter=A --name-only "
                       f"--format= {names[0].commit[:12]} lists; rename the file in the "
                       "commit that adds it (git rebase -i --rebase-merges "
                       f"{self._upstream(names)} and edit it, or git commit --amend when it "
                       "is the newest), then run moxi loadout push again")
        made = [h for h in made if h.path not in (AUTHOR, MESSAGE, PATH)]
        if made:
            out.append("a hit in a commit stays in that commit after the file is fixed, and "
                       "the push would send it: rewrite the commit (git rebase -i "
                       f"--rebase-merges {self._upstream(made)} and edit it, or git commit "
                       "--amend when it is the newest), then run moxi loadout push again; "
                       "revoke a real secret too")
        allowable = self._allowable_hits()
        if allowable and self.allow_file:
            out.append(f"a hit that is no secret: add its line to {self.allow_file} (path, "
                       "rule, fingerprint, date, why, tab-separated), then push again:")
            today = times.day(self.at)
            for h in dict.fromkeys((h.path, h.rule, h.fingerprint) for h in allowable):
                out.append("  " + "\t".join((*h, today, "<why it is no secret>")))
        return out

    def _allowable_hits(self) -> list[Hit]:
        """Hits a private allowance can keep for this destination."""
        if PUBLIC_REMOTE_NOTE not in self.notes:
            return list(self.hits)
        return [h for h in self.hits if not h.rule.startswith("private-names/")]

    def _upstream(self, hits) -> str:
        """What a rebase that rewrites `hits`' commits starts from: the oldest one's parent,
        or `--root` when one of them has no parent."""
        if any(h.commit in self.roots for h in hits):
            return "--root"
        return f"{hits[0].commit[:12]}~1"

    def as_dict(self) -> dict:
        return {"status": self.status, "detail": self.detail,
                "hits": [h.as_dict() for h in self.hits], "pushed": self.pushed,
                "remote": self.remote, "branch": self.branch, "missing": list(self.missing),
                "fix": self.fix, "allow_file": self.allow_file, "notes": list(self.notes),
                "at": self.at, "roots": list(self.roots), "line": self.line(),
                "advice": self.advice()}

    @classmethod
    def from_dict(cls, data: dict) -> Result:
        hits = tuple(Hit(h.get("commit"), str(h["path"]), int(h["line"]), str(h["rule"]),
                         str(h.get("fingerprint", ""))) for h in data.get("hits") or ())
        return cls(str(data["status"]), str(data.get("detail") or ""), hits,
                   int(data.get("pushed") or 0), data.get("remote"), data.get("branch"),
                   tuple(data.get("missing") or ()), data.get("fix"), data.get("allow_file"),
                   tuple(data.get("notes") or ()), float(data.get("at") or 0),
                   tuple(data.get("roots") or ()))


def _commits(n: int) -> str:
    return f"{n} commit{'s' if n != 1 else ''}"


def listed(hits) -> str:
    """Each hit's words, a line with several matches once with their count."""
    seen: dict[str, int] = {}
    for h in hits:
        seen[h.words()] = seen.get(h.words(), 0) + 1
    return "; ".join(w if n == 1 else f"{w} ({n} matches)" for w, n in seen.items())


#: The kind of line a hit is in, by its path; any other path is a file's line.
KINDS = {AUTHOR: "author or committer lines", MESSAGE: "messages",
         PATH: "file names"}


def counted(hits) -> str:
    """How many hits, in how many commits (or staged), and in which kinds of line."""
    commits = len({h.commit for h in hits if h.commit is not None})
    where = " and ".join([*([_commits(commits)] if commits else []),
                          *(["staged"] if any(h.commit is None for h in hits) else [])])
    kinds: dict[str, int] = {}
    for h in hits:
        kind = KINDS.get(h.path, "file lines")
        kinds[kind] = kinds.get(kind, 0) + 1
    each = ", ".join(f"{n} in {kind}" for kind, n in kinds.items())
    return (f"{len(hits)} hit{'s' * (len(hits) != 1)} "
            f"{'in ' if commits else ''}{where} ({each})")


# -- the links ------------------------------------------------------------------------------

def links() -> tuple[dict, list[str], list[str]]:
    """(each linked module's API by name, the needed modules not installed, a line for
    each installed one that can't be loaded)."""
    from moxi import modules

    apis, missing, broken = {}, [], []
    for name in NEEDS:
        if not modules.available(name):
            missing.append(name)
            continue
        found = modules.load(name, interface=INTERFACES[name])
        if found.state == "absent":
            missing.append(name)
        elif not found.ok or found.api is None:
            broken.append(f"{name} can't be loaded ({found.reason})")
        else:
            apis[name] = found.api
    return apis, missing, broken


def install_line(missing) -> str:
    """The line that installs the extras the push lacks."""
    return f"moxi install loadout --with {','.join(missing)}"


def missing_words(missing) -> str:
    """Why the push is off, in a few words."""
    names = " and ".join(missing)
    return (f"the push needs repo and secrets, and {names} "
            f"{'is' if len(missing) == 1 else 'are'} not installed")


def author() -> tuple[str, str]:
    """The committer's author: `loadout`, with an email of this device's own whose
    `.invalid` domain is never a real address."""
    from moxi import paths

    return "loadout", f"loadout+{paths.device_id()[:8]}@moxi.invalid"


# -- the push's state ------------------------------------------------------------------------

@dataclass(frozen=True)
class PushState:
    """How the push stands, read without reaching the remote.

    `enabled` is true when repo and secrets are installed and load, and the loadout folder
    is in a git work tree; else `why` says what is missing and `fix` the command that
    helps (`missing` names the modules not installed). `remote` and `branch` are what it
    pushes to; `pushed_before` is whether this clone has a remote-tracking ref of that
    branch, which a fetch or a push leaves; `ahead` is how many commits `HEAD` has that
    the ref lacks and `behind` how many the ref has that `HEAD` lacks, which a push
    can't send until they are merged (each None when there is no ref or git can't say);
    `last` is the last push's result, or None, which `line()` gives as its `summary()`.
    `problem` says what git couldn't read, or None. With commits behind, `fix` is the pull that takes them, then the push.
    """

    enabled: bool
    why: str | None = None
    fix: str | None = None
    missing: tuple[str, ...] = ()
    remote: str | None = None
    branch: str | None = None
    pushed_before: bool = False
    ahead: int | None = None
    behind: int | None = None
    last: Result | None = None
    problem: str | None = None

    def line(self) -> str:
        """The state in one line."""
        if not self.enabled:
            return f"off: {self.why}"
        where = f"{self.remote} {self.branch}" if self.branch else str(self.remote)
        if self.problem:
            head = f"on, and {self.problem}"
        elif not self.pushed_before:
            head = f"never pushed to {where}"
        elif self.behind:
            head = (f"{where} has {_commits(self.behind)} this clone lacks"
                    + (f", and this clone {_commits(self.ahead)} it lacks" if self.ahead
                       else ""))
        elif self.ahead:
            head = f"{_commits(self.ahead)} ahead of {where}"
        else:
            head = f"{where} has every commit"
        if self.last is not None:
            head += f"; the last push ({_when(self.last.at)}): {self.last.summary()}"
        return head

    def as_dict(self) -> dict:
        return {"enabled": self.enabled, "why": self.why, "fix": self.fix,
                "missing": list(self.missing), "remote": self.remote, "branch": self.branch,
                "pushed_before": self.pushed_before, "ahead": self.ahead,
                "behind": self.behind, "last": None if self.last is None else self.last.as_dict(),
                "problem": self.problem, "line": self.line()}


def _when(at: float) -> str:
    return times.moment(at)


def push_state(*, timeout_s: float = 3.0) -> PushState:
    """The push's state; its git calls may take `timeout_s` seconds in all, each the time
    the ones before it left, so a slow first start of git has most of it. Never raises for
    a reading it can name."""
    import subprocess

    from moxi.config import ConfigError

    from moxi_loadout import repo_link, settings

    try:
        machine = settings.read()
    except ConfigError as exc:
        return PushState(enabled=False, why=f"loadout's config can't be read: {exc}",
                         fix="moxi config loadout")
    apis, missing, broken = links()
    if missing:
        return PushState(enabled=False, why=missing_words(missing),
                         fix=install_line(missing), missing=tuple(missing))
    if broken:
        return PushState(enabled=False, why="; ".join(broken), fix="moxi doctor")
    loadout_dir = machine.source
    if not repo_link.in_work_tree(loadout_dir):
        return PushState(enabled=False,
                         why=f"the loadout folder {loadout_dir} is in no git work tree")
    remote, last_result = machine.push_remote, last()
    git = _Git(apis["repo"], loadout_dir)
    deadline = time.monotonic() + timeout_s

    def left() -> float:
        rest = deadline - time.monotonic()
        if rest <= 0:
            raise subprocess.TimeoutExpired("git", timeout_s)
        return rest

    try:
        code, out, err = git.text("symbolic-ref", "-q", "HEAD", timeout_s=left())
        ref = out.strip()
        if code != 0 or not ref.startswith("refs/heads/"):
            return PushState(enabled=True, remote=remote, last=last_result,
                             problem="HEAD is detached")
        branch = ref[len("refs/heads/"):]
        tracking = f"refs/remotes/{remote}/{branch}"
        code, _, _ = git.text("rev-parse", "-q", "--verify", tracking, timeout_s=left())
        if code != 0:
            return PushState(enabled=True, remote=remote, branch=branch, last=last_result)
        code, out, err = git.text("rev-list", "--left-right", "--count",
                                  f"{tracking}...HEAD", timeout_s=left())
    except subprocess.TimeoutExpired:
        return PushState(enabled=True, remote=remote, last=last_result,
                         problem=f"git did not answer in {timeout_s:g} s")
    except OSError as exc:
        return PushState(enabled=True, remote=remote, last=last_result,
                         problem=f"git couldn't run ({exc})")
    counts = out.split()
    if code != 0 or len(counts) != 2 or not all(c.isdigit() for c in counts):
        return PushState(enabled=True, remote=remote, branch=branch, pushed_before=True,
                         last=last_result, problem="git can't count the commits ahead: "
                         f"{_last_line(err, code)}")
    behind, ahead = int(counts[0]), int(counts[1])
    return PushState(enabled=True, remote=remote, branch=branch, pushed_before=True,
                     ahead=ahead, behind=behind, last=last_result,
                     fix=pull_line(loadout_dir, remote, branch) if behind else None)


def pull_line(loadout_dir, remote: str, branch: str) -> str:
    """What to run when the remote's branch has commits this clone lacks."""
    return f"git -C {loadout_dir} pull {remote} {branch}, then moxi loadout push"


# -- the push -------------------------------------------------------------------------------

def push() -> Result:
    """Run the push and keep its result. Never raises for a failure it can name."""
    result = _push()
    try:
        _record(result)
    except OSError as exc:
        result = dataclasses.replace(
            result, notes=(*result.notes, f"the result wasn't kept: {exc}"))
    return result


def last() -> Result | None:
    """The last push's result, or None when there is none or it can't be read."""
    from moxi_loadout import stores

    try:
        return Result.from_dict(json.loads(stores.push_path().read_bytes()))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _record(result: Result) -> None:
    from moxi import files

    from moxi_loadout import stores

    stores.state_dir(create=True)
    files.atomic_write(stores.push_path(), json.dumps(result.as_dict(), indent=1) + "\n")


class _Git:
    """git in one work tree through repo's helper, `stdout` as bytes."""

    def __init__(self, repo, root):
        self.repo, self.root = repo, root

    def __call__(self, *args: str, stdin_data: bytes | str | None = None,
                 timeout_s: float = GIT_TIMEOUT_S, binary: bool = True):
        del binary  # repo's reader always asks for bytes, as this does
        return self.repo.git(self.root, *args, stdin_data=stdin_data, timeout_s=timeout_s,
                             binary=True)

    def text(self, *args: str, timeout_s: float = GIT_TIMEOUT_S) -> tuple[int, str, str]:
        done = self(*args, timeout_s=timeout_s)
        return done.returncode, done.stdout.decode("utf-8", "surrogateescape"), done.stderr


def _last_line(text: str, code: int) -> str:
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return lines[-1] if lines else f"git exited {code}"


def _push() -> Result:
    import subprocess

    from moxi.config import ConfigError

    from moxi_loadout import repo_link, settings

    try:
        machine = settings.read()
    except ConfigError as exc:
        return Result("failed", f"loadout's config can't be read: {exc}",
                      fix="moxi config loadout")
    apis, missing, broken = links()
    if missing:
        return Result("refused", missing_words(missing), missing=tuple(missing),
                      fix=install_line(missing))
    if broken:
        return Result("failed", "; ".join(broken), fix="moxi doctor")
    loadout_dir = machine.source
    if not repo_link.in_work_tree(loadout_dir):
        return Result("refused", f"the loadout folder {loadout_dir} is in no git work tree")
    try:
        return _run(apis["repo"], apis["secrets"], machine, loadout_dir)
    except subprocess.TimeoutExpired as exc:
        return Result("failed", f"git did not answer in {exc.timeout:g} s",
                      remote=machine.push_remote)
    except OSError as exc:
        return Result("failed", f"git couldn't run ({exc})", remote=machine.push_remote)


def _run(repo, secrets, machine, loadout_dir) -> Result:
    remote, sets = machine.push_remote, machine.push_sets
    here = _Git(repo, loadout_dir)
    code, out, err = here.text("rev-parse", "--path-format=absolute", "--show-toplevel",
                               "--git-common-dir")
    found = out.splitlines()
    if code != 0 or len(found) < 2:
        return Result("failed", f"git can't read the work tree of {loadout_dir}: "
                      f"{_last_line(err, code)}", remote=remote)
    top, common = found[0], found[1]
    code, out, err = here.text("rev-parse", "--show-prefix")
    if code != 0:
        return Result("failed", f"git can't read the work tree of {loadout_dir}: "
                      f"{_last_line(err, code)}", remote=remote)
    pathspec = out.strip().rstrip("/") or "."
    git = _Git(repo, top)

    code, out, _ = git.text("symbolic-ref", "-q", "HEAD")
    ref = out.strip()
    if code != 0 or not ref.startswith("refs/heads/"):
        return Result("refused", f"HEAD is detached in {top}: check out a branch",
                      remote=remote)
    branch = ref[len("refs/heads/"):]
    base = {"remote": remote, "branch": branch}
    code, out, err = git.text("remote")
    if code != 0:
        return Result("failed", f"git can't list the remotes: {_last_line(err, code)}", **base)
    if remote not in out.split():
        return Result("refused", f"{remote} is not a remote of {top}",
                      fix=f"git -C {top} remote add {remote} <url>, or moxi config set "
                          "loadout push.remote <a remote>", **base)

    public_remote = False
    if "private-names" not in sets:
        # git push sends to every push URL, so one that reads anonymously makes it public.
        code, out, err = git.text("remote", "get-url", "--push", "--all", remote)
        urls = [u.strip() for u in out.splitlines() if u.strip()]
        if code != 0 or not urls:
            return Result("failed", f"git can't read {remote}'s push URL: "
                          f"{_last_line(err, code)}", **base)
        reads_anonymously = getattr(repo, "reads_anonymously", None)
        if reads_anonymously is not None:
            public_remote = any(reads_anonymously(u) for u in urls)

    # 1. The remote's tip of the branch, fetched.
    tip = None
    code, out, err = git.text("ls-remote", "--exit-code", remote, ref,
                              timeout_s=REMOTE_TIMEOUT_S)
    if code == 0:
        tip = next((line.split()[0] for line in out.splitlines()
                    if line.split()[1:] == [ref]), None)
    if code not in (0, 2) or (code == 0 and tip is None):
        return Result("failed", f"can't read {remote}'s tip: {_last_line(err, code)}", **base)
    if tip is not None:
        code, _, err = git.text("fetch", "-q", "--no-tags", remote,
                                f"+{ref}:refs/remotes/{remote}/{branch}",
                                timeout_s=REMOTE_TIMEOUT_S)
        if code != 0:
            return Result("failed", f"can't read {remote}'s tip: {_last_line(err, code)}",
                          **base)

    # 2. Every outgoing commit's added lines.
    allow, notes = _allowlist(secrets, top, common)
    allow_file = os.path.join(common, PRIVATE_ALLOW)
    base.update(allow_file=allow_file, notes=notes)
    public_allow = secrets.Allowlist() if public_remote else None

    def scan_for_remote(lines, *, commit: str | None):
        found = scan(lines, sets, allow, commit=commit, scan_lines=secrets.scan_lines)
        if public_allow is not None:
            added = scan(lines, ("private-names",), public_allow, commit=commit,
                         scan_lines=secrets.scan_lines)
            if added and PUBLIC_REMOTE_NOTE not in base["notes"]:
                base["notes"] = (*base["notes"], PUBLIC_REMOTE_NOTE)
            found.extend(added)
        return found

    code, out, _ = git.text("rev-parse", "-q", "--verify", "HEAD^{commit}")
    head = out.strip() if code == 0 else None
    sent, hits = 0, []
    try:
        for part in outgoing_parts(repo, git, remote, head):
            for sha, lines in outgoing_lines(repo, git, part):
                hits += scan_for_remote(lines, commit=sha)
            sent += len(part)
    except repo.Unanswered as exc:
        return Result("failed", str(exc).rstrip("."), fix=exc.fix, **base)
    except (repo.ReadError, secrets.SetUnavailable, ValueError) as exc:
        return Result("failed", f"the scan can't run: {exc}", **base)
    if hits:
        code, out, _ = git.text("rev-list", "--max-parents=0", "HEAD")
        roots = set(out.split()) if code == 0 else set()
        return Result("refused", f"{len(hits)} hit{'s' * (len(hits) != 1)}",
                      tuple(hits), roots=tuple(dict.fromkeys(
                          h.commit for h in hits if h.commit in roots)), **base)

    # 3. The committer, its prepare step scanning what it staged.
    staged: list[Hit] = []
    unscanned: list[str] = []

    def prepare(ctx):
        def staged_git(*args, stdin_data=None, binary=True):
            del binary  # repo's reader always asks for bytes, as this does
            return ctx.git(*args, stdin_data=stdin_data, timeout_s=GIT_TIMEOUT_S,
                           binary=True)
        try:
            lines = staged_lines(repo, staged_git, pathspec, [c.path for c in ctx.changes])
            found = scan_for_remote(lines, commit=None)
        except (repo.ReadError, secrets.SetUnavailable, ValueError) as exc:
            unscanned.append(str(exc))
            return repo.Prepared(refuse=f"the scan can't run: {exc}")
        if found:
            staged.extend(found)
            return repo.Prepared(refuse=listed(found))
        return repo.Prepared()

    spec = repo.Spec(name=SPEC, root=Path(top), paths=(pathspec,), author=author(),
                     prepare=prepare, push=None)
    done = repo.commit(spec, wait_s=LOCK_WAIT_S)
    made = 1 if done.status == "committed" else 0
    stop = _stopped(done, staged, unscanned, base)
    if stop is not None:
        return stop
    done = repo.commit(dataclasses.replace(spec, push=remote, push_backoff_s=0),
                       wait_s=LOCK_WAIT_S)
    made += 1 if done.status == "committed" else 0
    stop = _stopped(done, staged, unscanned, base)
    if stop is not None:
        if done.pushed:
            return dataclasses.replace(stop, pushed=sent + made)
        return stop

    # 4. The result.
    if done.push_error:
        if _rejected_behind(git, remote, branch, done.push_error):
            base["notes"] = (*base["notes"], f"{remote} {branch} has commits this clone "
                             f"lacks: merge or rebase onto them "
                             f"({pull_line(top, remote, branch)})")
        return Result("failed", f"the push failed: {done.push_error}", **base)
    if done.pushed:
        return Result("pushed", pushed=sent + made, **base)
    return Result("clean", **base)


# -- what the scan judges ------------------------------------------------------------------

@dataclass(frozen=True)
class _Update:
    """A ref update as repo's `outgoing` reads one: only the two ids count."""

    local_ref: str
    local_sha: str
    remote_ref: str
    remote_sha: str


def outgoing_parts(repo, git, remote: str, head: str | None):
    """The commits reachable from `head` that a push address of `remote` lacks, oldest
    first, 200 at a time (none on an unborn branch). `repo` is repo's interface 4: its
    `outgoing` asks every push address of `remote` and raises `Unanswered` when one gives
    no answer; its `in_parts` says how far it is."""
    if head is None:
        return iter(())
    found = repo.outgoing(git, remote, [_Update("HEAD", head, "", "0" * 40)])
    return repo.in_parts(found.commits[::-1], remote)


def outgoing_lines(repo, git, commits) -> list[tuple[str, list]]:
    """Each of `commits`, in their order, with the lines it sends: the lines it adds, the
    name of each file it adds at `PATH`, its author and committer at `AUTHOR` (lines 1 and
    2) and its message at `MESSAGE`. `repo` is repo's interface 4, whose `read_added` reads
    them; `git` runs git in the work tree."""
    commits = list(commits)
    if not commits:
        return []
    batches = repo.read_added(git, commits=commits,
                              want=("headers", "lines", "message", "paths"), to="UTF-8")
    return [(batch.commit, [*batch.lines, *path_lines(batch.paths),
                            (AUTHOR, 1, repo.identity(batch, "author")),
                            (AUTHOR, 2, repo.identity(batch, "committer")),
                            *message_lines(batch)])
            for batch in batches]


def staged_lines(repo, git, pathspec: str, paths) -> list[tuple[str, int, str]]:
    """The lines the index adds against `HEAD` (the empty tree on an unborn branch) under
    the literal `pathspec`, then the name of each file it adds at `PATH`, numbered among
    the pathspec's new files, for the files in `paths` alone."""
    keep = set(paths)
    [batch] = repo.read_added(git, index=True, paths=(pathspec,), want=("lines", "paths"))
    return [*(t for t in batch.lines if t[0] in keep), *path_lines(batch.paths, keep)]


def path_lines(paths, keep=None) -> list[tuple[str, int, str]]:
    """Each `(number, path)` at `PATH`, line N the Nth new file; those `keep` lacks left
    out, their numbers kept."""
    return [(PATH, n, path) for n, path in paths if keep is None or path in keep]


def message_lines(batch) -> list[tuple[str, int, str]]:
    """A commit's message as `git log --encoding=UTF-8 --format=%B` prints it, a line each
    at `MESSAGE`, trailing newlines dropped. The reader gives the stored bytes; when git
    converts the commit from its `encoding` header (`batch.converts`), so does this, and
    git keeps a commit it can't convert as stored, as this keeps one Python can't. `%B`
    ends at a NUL byte, and so does this."""
    text = batch.message
    encoding = next((value for name, value in batch.headers if name == "encoding"), None)
    if encoding and batch.converts:
        raw = text.encode("utf-8", "surrogateescape")
        # iconv's `//TRANSLIT` and `//IGNORE` suffixes name how to convert, not what from.
        try:
            text = raw.decode(encoding.split("//", 1)[0])
        except (LookupError, UnicodeDecodeError):
            pass
    text = text.split("\0", 1)[0]
    return [(MESSAGE, n, line) for n, line in enumerate(text.rstrip("\n").split("\n"), 1)]


def scan(lines, sets, allow, *, commit: str | None, scan_lines) -> list[Hit]:
    """The hits in one commit's (or the index's) lines that `allow` doesn't keep.
    `scan_lines` is secrets' function; it raises `SetUnavailable` when a set can't run and
    `ValueError` for a set name it doesn't know."""
    if not lines:
        return []
    return [Hit(commit, h.path, h.line, f"{h.hit.set}/{h.hit.rule}", h.hit.fingerprint)
            for h in scan_lines(lines, sets, allow=allow)]


def _rejected_behind(git, remote: str, branch: str, error: str) -> bool:
    """Whether a failed push was refused for commits the remote has and `HEAD` lacks: the
    tip step 1 fetched isn't in `HEAD`, or git's rejection says so."""
    if "(non-fast-forward)" in error or "(fetch first)" in error:
        return True
    tracking = f"refs/remotes/{remote}/{branch}"
    code, _, _ = git.text("rev-parse", "-q", "--verify", tracking)
    if code != 0:
        return False
    code, _, _ = git.text("merge-base", "--is-ancestor", tracking, "HEAD")
    return code == 1


def _stopped(done, staged, unscanned, base) -> Result | None:
    """The result of a committer pass that stops the push, or None when it goes on."""
    if done.status == "refused":
        if staged:
            return Result("refused", f"{len(staged)} staged hit{'s' * (len(staged) != 1)}",
                          tuple(staged), **base)
        if unscanned:
            return Result("failed", f"the scan can't run: {unscanned[0]}", **base)
        return Result("refused", f"the commit was refused: {done.detail}", **base)
    if done.status not in ("committed", "clean"):
        return Result("failed", f"the commit pass was {done.status}: {done.detail}", **base)
    return None


def _allowlist(secrets, top: str, common: str) -> tuple[object, tuple[str, ...]]:
    """(secrets' allowlist for the work tree at `top`, a note when it reads as empty)."""
    public = Path(top) / PUBLIC_ALLOW
    private = Path(common) / PRIVATE_ALLOW
    try:
        return secrets.Allowlist.read(public=public, private=private,
                                      git_dir=Path(common)), ()
    except secrets.AllowlistError as exc:
        why = str(exc)
    except OSError as exc:
        why = f"{exc.filename or 'an allowlist'}: can't be read ({exc.strerror})"
    return secrets.Allowlist(), (f"the allowlist reads as empty: {why}",)


__all__ = [
    "AUTHOR",
    "EXIT_CODES",
    "Hit",
    "INTERFACES",
    "KINDS",
    "MESSAGE",
    "NEEDS",
    "PATH",
    "PUBLIC_REMOTE_NOTE",
    "PushState",
    "Result",
    "SPEC",
    "STATUSES",
    "author",
    "counted",
    "install_line",
    "last",
    "links",
    "listed",
    "message_lines",
    "missing_words",
    "outgoing_lines",
    "outgoing_parts",
    "path_lines",
    "pull_line",
    "push",
    "push_state",
    "scan",
    "staged_lines",
]
