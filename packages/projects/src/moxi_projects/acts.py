"""projects' acts: add (for an existing directory or a minted one), set, remove, and the
associated agents. The verbs and the page call these.

Each act checks everything it can before it writes, writes through the store's one write
sequence (`moxi_projects.store.write`), and returns the project as it now stands (for
remove, as it was). Each refusal is a `moxi_projects.api.ProjectsError` carrying the
reason, the fix and the exit code.

Once the row is written, `add` and `set_fields` put the questions contributions offer.
At a set, a link must opt in. Each question takes its preset, the caller's answer, or what
the caller's `ask` callback returns, and the contribution acts on it. The reply names
each unanswered question and the command that sets it later. A failed answer leaves the
written row in place.

`add` with `create=True` mints the root first, then writes the row, in three steps:

1. Every check `add` makes, plus: the kind's mint is not `refuse`; the root is absent or
   an empty directory; for a `git` mint, `git` is on PATH. Any failure refuses (exit 3)
   and nothing is made.
2. Make the root, with any missing parents. For a `git` mint, then run `git init` on it,
   with a timeout, reading only its exit status, and make the first commit (below). A
   `dir` mint stops at the directory.
3. Write the row.

**The first commit.** A repository `git init` made has no commit, and so no branch a build
could start from. Right after `git init`, a `git` mint makes one empty commit with the
message `FIRST_COMMIT` and no file, so the project can be built in at once. It is made
under the person's own Git name and email: git is told not to guess them
(`user.useConfigOnly`), since a guessed address holds the computer's name. It is not
signed, since signing can bring up a password window. The person's own hooks run, as at
any commit. `git init` and the commit share one time limit, the mint's. The mint first
asks `git var` for the author and the committer; when git has no name and email for one
of them, no commit is tried. A mint whose commit was not made still succeeds: the
repository stays without a commit, and `Written.warnings` has one sentence that says why
and names the command that makes it.

A mint refuses before it makes anything, and never leaves a row whose root it failed to
make. If making the directory or `git init` fails, no row is written (exit 1) and the
message names the directory left, the topmost one the mint made, and the commands that
finish by hand. If the row write then fails, the directory stays as made and the message
names the `moxi projects add` that adds its row.

`remove` takes a `record` from the page: what the remove came to is then kept in the
store under the `job` the page minted for that press, so a repeat of it gets the same answer
(`record_status`, `remove_status`). The verb passes none and keeps nothing.

**What is kept under a project's key goes with the project.** Once a remove has deleted
the row, it takes the project's entry out of projects' setting `packages.left_out_by_project`, then
tells every contribution that offers `on_removed`, so nothing kept for a removed project
comes back for a new one of that name. Neither can undo the remove: where the entry can't
be cleared, or a contribution can't let go, the project is removed all the same and
`remove` hands its `say` one sentence each, naming what stays and the command that clears
it.

`promote` turns one of notes' inbox one-offs into a project. It reaches notes only through
`moxi.modules`, and writes the row through `add`'s own steps, putting its move between
them: every check `add` makes and the defaults; for a kind other than a topic with
`create=True`, the mint of the root; the move of the one-off's folder to the row's notes
folder; then the row. A topic's notes folder is its root, so the move makes it; a topic
is never minted. A refusal comes before anything is made or moved. If the row write
fails, the folder is moved back and a minted root stays, as `add` leaves it. A root
promote mints gets its first commit as `add`'s does.
"""

from __future__ import annotations

import errno
import os
import shlex
import shutil
import sqlite3
import subprocess
import time
from collections.abc import Callable, Mapping

from . import api, store
from . import contributions as _contributions
from .api import DEFAULT_KIND, NotFound, Project, Question
from .contributions import Contributions, Planned
from .errors import Broken, MintFailed, MoveFailed, NoGit, ProjectsError, Refused, Usage
from .rules import check_root, same_root

#: How long `git init` and the first commit may run together, in seconds, unless the caller
#: gives another bound. The page gives a shorter one, so its answer comes inside the shell's
#: deadline for it.
GIT_TIMEOUT = 30
#: The message of the commit a `git` mint makes.
FIRST_COMMIT = "First commit"


class Written:
    """What a write did: `project`, the row as written; `notes`, the sentences worth
    showing that refuse nothing (a root that doesn't exist yet, what a mint made, what an
    answer did); `warnings`, sentences about what the write went ahead without (a contribution
    skipped since it won't load, an answer that failed, each naming the fix);
    `asked`, a line per question not asked, naming the command that sets it later; and
    `answered`, `{module, key, value}` for each answer acted on."""

    __slots__ = ("project", "notes", "warnings", "asked", "answered")

    def __init__(self, project: Project, notes: list[str],
                 warnings: list[str] | None = None, asked: list[str] | None = None,
                 answered: list[dict[str, str]] | None = None):
        self.project = project
        self.notes = notes
        self.warnings = list(warnings or [])
        self.asked = list(asked or [])
        self.answered = list(answered or [])


def root_note(root: str) -> str | None:
    """A sentence about a root that doesn't exist yet, or isn't a directory; else None."""
    if os.path.isdir(root):
        return None
    if os.path.lexists(root):
        return f"the root {root} is not a directory"
    return f"the root {root} doesn't exist yet; the project is kept all the same"


# --- add ----------------------------------------------------------------------------------

def add(key: str, *, root: str | None = None, kind: str = DEFAULT_KIND,
        lead: str | None = None, notes_root: str | None = None,
        dirs: Mapping[str, str] | None = None, create: bool = False,
        contributions: Contributions | None = None, notes_installed: bool | None = None,
        git_timeout: float = GIT_TIMEOUT,
        answers: Mapping[tuple[str, str], str] | None = None,
        ask: Callable[[Question], str | None] | None = None) -> Written:
    """Add project `key`; with `create`, mint its root first; then put the contributions'
    questions.

    Paths must already be absolute (`rules.absolutize` makes a command line's so); `dirs`
    entries are absolute or relative with no `..` part (`rules.expand_dir_path` makes a
    command line's `--dir` absolute). A root left out comes from a contribution's
    default, or the add stops with `Usage`. A contribution that won't load is skipped
    unless the kind may be its own, and `Written.warnings` names it. `contributions` and
    `notes_installed` stand in for the installed contributions and for whether notes is
    installed. `git_timeout` bounds a `git` mint's `git init` and first commit together,
    in seconds.

    `answers` holds answers to the questions, keyed by `(module, key)`; `ask` is called
    with each question that has no preset and no answer there, and returns the answer or
    None. With neither, nothing is asked and `Written.asked` names each question's command.
    """
    contributions = contributions if contributions is not None else _contributions.load()
    planned = _contributions.plan_add(key, kind=kind, root=root, lead=lead,
                                      notes_root=notes_root, dirs=dirs,
                                      contributions=contributions, notes_installed=notes_installed)
    if not create:
        project = store.write(planned.insert)
        note = root_note(project.root)
        return _put_questions(Written(project, [note] if note else [], planned.warnings),
                              contributions, mint=None, answers=answers, ask=ask)
    command = _add_command(planned, notes_root, dirs)
    git = _check_mint(planned)
    _check_free(planned)
    made = _mint(planned, git, command, timeout=git_timeout)
    try:
        project = store.write(planned.insert)
    except ProjectsError as exc:
        what = _made_words(planned, made.top)
        _amend(exc, f"{exc.reason}; {what}, and is left as it is",
               f"{exc.fix + '; then ' if exc.fix else ''}`{command}` adds its row")
        raise
    return _put_questions(Written(project, [_made_words(planned, made.top)],
                                  [*planned.warnings, *made.warnings]),
                          contributions, mint=planned.kind.kind.mint, answers=answers, ask=ask)


def _put_questions(written: Written, found: Contributions, *, mint: str | None,
                   answers: Mapping[tuple[str, str], str] | None,
                   ask: Callable[[Question], str | None] | None,
                   changed: list[str] | None = None) -> Written:
    """Put and answer the questions for a row already written. `mint` is what
    `--create` made, or None. Only a set passes `changed`."""
    project = written.project
    fields: dict[str, object] = {
        "key": project.key, "root": project.root, "kind": project.kind,
        "lead": project.lead, "notes_root": project.notes_root, "mint": mint,
    }
    if changed is not None:
        fields["changed"] = changed
    questions, warnings = found.questions(fields)
    written.warnings.extend(warnings)
    if not questions:
        return written
    settled = found.settle(questions, project, given=answers, ask=ask, on_set=changed is not None)
    written.notes.extend(settled.notes)
    written.warnings.extend(settled.warnings)
    written.asked.extend(settled.asked)
    written.answered.extend(settled.answered)
    return written


def _check_mint(planned: Planned) -> str | None:
    """Refuse a mint that can't go ahead, before anything is made. Returns git's path
    for a `git` mint."""
    kind = planned.kind.kind
    root = planned.row["root"]
    if kind.mint == "refuse":
        raise Refused(f"kind {kind.name!r} ({kind.module}) can't be made with --create",
                      f"make the directory yourself, then run `moxi projects add "
                      f"{planned.row['key']} --root DIR --kind {kind.name}` without "
                      "--create")
    if os.path.lexists(root):
        if not os.path.isdir(root):
            raise Refused(f"--create makes the root {root}, and something that is not a "
                          "directory is there", "pick another root, or add it without "
                                                "--create")
        try:
            entries = os.listdir(root)
        except OSError as exc:
            raise Refused(f"--create makes the root {root}, and it can't be listed "
                          f"({exc.strerror or exc})", "pick another root") from exc
        if entries:
            raise Refused(f"--create makes the root {root}, and it is not empty",
                          f"add it without --create (`moxi projects add "
                          f"{planned.row['key']} --root {_quote(root)}`), or pick an "
                          "empty or absent directory")
    if kind.mint != "git":
        return None
    git = shutil.which("git")
    if git is None:
        raise NoGit(f"--create for kind {kind.name!r} runs `git init`, and git is not "
                    "on PATH", "install git, or make the directory yourself and add it "
                               "without --create")
    return git


def _check_free(planned: Planned) -> None:
    """Refuse a key or root already taken, before the mint makes anything. The write
    checks again under its lock."""
    key, root = planned.row["key"], planned.row["root"]
    for project in api.list_projects():
        if project.key.casefold() == key.casefold():
            raise planned.annotate(store.refuse_key(key, project.key))
        if same_root(project.root, root):
            raise planned.annotate(store.refuse_root(root, project.key))


def _missing_top(path: str) -> str | None:
    """The topmost of `path` and its parents that doesn't exist, or None."""
    top = None
    while not os.path.lexists(path):
        top = path
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return top


class _Minted:
    """What a mint made: `top`, the topmost directory made, or None when the root was
    there already, empty; `warnings`, a sentence when a `git` mint left the repository
    without its first commit, else empty."""

    __slots__ = ("top", "warnings")

    def __init__(self, top: str | None, warnings: list[str] | None = None):
        self.top = top
        self.warnings = list(warnings or [])


def _mint(planned: Planned, git: str | None, command: str,
          timeout: float = GIT_TIMEOUT) -> _Minted:
    """Make the root, and for a `git` mint `git init` it and make its first commit, the
    two stopped past `timeout` seconds from the start of `git init`. Raises `MintFailed`
    when the directory or `git init` fails; a first commit that is not made is a
    warning of the `_Minted` returned."""
    root = planned.row["root"]
    top = _missing_top(root)
    by_hand = ((f"`git init {_quote(root)}`, then " if git else "") + f"`{command}`")
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        left = top if top is not None and os.path.lexists(top) else None
        what = (f"{left} is left as made" if left else "nothing was made")
        raise MintFailed(f"the root {root} could not be made ({exc.strerror or exc}); "
                         f"{what}, and no project was added",
                         f"make {_quote(root)} yourself, then run {by_hand}",
                         left) from exc
    if git is None:
        return _Minted(top)
    import moxi.git

    deadline = time.monotonic() + timeout
    answer = moxi.git.run(None, "init", root, timeout_s=timeout, program=git)
    if answer.ok:
        uncommitted = _first_commit(git, root, deadline, timeout)
        return _Minted(top, [uncommitted] if uncommitted else [])
    if answer.state == moxi.git.TIMED_OUT:
        why = f"it ran past {timeout:g} s and was stopped"
    elif answer.state == moxi.git.FAILED and answer.answered and answer.err.strip():
        why = f"exit {answer.code}: {answer.said}"
    else:
        why = answer.said
    left = top if top is not None else root
    what = (f"{top} is left as made" if top is not None
            else f"{root} was there before and is left")
    raise MintFailed(f"`git init {root}` failed ({why}); {what}, and no project was added",
                     f"finish by hand: {by_hand}", left)


#: git's settings for the first commit: no guessed name or email, and no signature.
_COMMIT_SETTINGS = ("-c", "user.useConfigOnly=true", "-c", "commit.gpgSign=false")


def _first_commit(git: str, root: str, deadline: float, timeout: float) -> str | None:
    """Make the empty first commit in the repository just made at `root`, with the time
    left until `deadline` (`time.monotonic()`), `timeout` seconds after `git init`
    started. Returns None when it is made, else the sentence that says why not and names
    the command that makes it."""
    import moxi.git

    by_hand = f'`git -C {_quote(root)} commit --allow-empty -m "{FIRST_COMMIT}"`'

    def stopped(answer) -> str | None:
        """Why `answer` is no answer of git's, or None when git ran to its end."""
        if answer.state == moxi.git.TIMED_OUT:
            return (f"git init and the commit ran past the {timeout:g} s they share and "
                    "were stopped")
        return None if answer.answered else answer.said

    why = None
    for who in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        asked = moxi.git.run(root, *_COMMIT_SETTINGS, "var", who,
                             timeout_s=deadline - time.monotonic(), program=git)
        if asked.ok:
            continue
        why = stopped(asked)
        if why is None:
            return (f"No first commit was made in {root}, because Git doesn't know your "
                    "name and email. Set them with `git config --global user.name` and "
                    f"`git config --global user.email`, then run {by_hand}.")
        break
    if why is None:
        done = moxi.git.run(root, *_COMMIT_SETTINGS, "commit", "--allow-empty",
                            "--no-gpg-sign", "-m", FIRST_COMMIT,
                            timeout_s=deadline - time.monotonic(), program=git)
        if done.ok:
            return None
        why = stopped(done) or done.said
    why = why.rstrip(". ")
    return (f"No first commit was made in {root}, because {why}. Once that is put right, "
            f"run {by_hand}.")


def _made_words(planned: Planned, made: str | None) -> str:
    root = planned.row["root"]
    git = planned.kind.kind.mint == "git"
    if made is None:
        return (f"ran git init in {root}, which was empty" if git
                else f"{root} was there already, empty")
    return f"made {made}" + (f" and ran git init in {root}" if git else "")  # noqa: MX7 -- made is a path


def _add_command(planned: Planned, typed_notes_root: str | None,
                 typed_dirs: Mapping[str, str] | None = None) -> str:
    """The `moxi projects add` that adds `planned`'s row for a root made by hand."""
    row = planned.row
    parts = ["moxi projects add", _quote(row["key"]), "--root", _quote(row["root"])]
    if row["kind"] != DEFAULT_KIND:
        parts += ["--kind", _quote(row["kind"])]
    if row["lead"] is not None:
        parts += ["--lead", _quote(row["lead"])]
    if typed_notes_root is not None:
        parts += ["--notes-root", _quote(row["notes_root"])]
    if typed_dirs:
        for name in sorted(typed_dirs):
            parts += ["--dir", _quote(f"{name}={row['dirs'][name]}")]
    return " ".join(parts)


#: Characters a Windows shell (cmd or PowerShell) reads specially outside double quotes.
_WINDOWS_SPECIAL = frozenset("&|<>^()%!;,=`$@{}'")


def _quote(text: str) -> str:
    """`text` as one word a pasted command line reads back unchanged: shell quoting on
    POSIX; on Windows, double quotes around text holding a space, a tab or a character
    the shell reads specially, the way programs split their command lines."""
    if os.name != "nt":
        return shlex.quote(text)
    quoted = subprocess.list2cmdline([text])
    if quoted != text or not any(c in _WINDOWS_SPECIAL for c in text):
        return quoted
    # A run of backslashes before the closing quote is doubled, or it escapes the quote.
    tail = len(text) - len(text.rstrip("\\"))
    return '"' + text + "\\" * tail + '"'


def _amend(exc: ProjectsError, reason: str, fix: str | None) -> None:
    """Change what `exc` says, keeping its type and exit code."""
    exc.reason = reason
    exc.fix = fix
    exc.args = (f"{reason}; {fix}" if fix else reason,)


# --- promote ------------------------------------------------------------------------------

#: The kind `promote` gives a one-off unless told another.
TOPIC = "topic"


def promote(slug: str, key: str, *, kind: str = TOPIC, root: str | None = None,
            create: bool = False, contributions: Contributions | None = None) -> Written:
    """Make notes' inbox one-off `slug` project `key`, and move its folder to the
    project's notes folder.

    A topic (the default kind) takes `key` and `kind` alone: its root and notes folder
    are the defaults notes gives, its folder under the notes' topics folder, and the move
    makes that folder. `root` and `create` are refused for a topic. Any other kind needs
    `root`, which must already be absolute; its row's notes folder is the one notes
    computes for `root`, passed as the user's own value so no default replaces it, and
    `create` mints `root` as `add` does.

    Every refusal comes before anything is made or moved: notes not installed (or not
    loading), each refusal `add` makes with the code `add` gives it, a bad slug or no such
    one-off, a notes folder that already exists (promote never merges two folders), a
    root notes gives no notes folder, and a `git` mint inside the notes root. A move that
    fails (across file systems, say) is `MoveFailed`, nothing moved. If the row write
    then fails, the folder is moved back and the write's error raised, saying so.
    `contributions` stands in for the installed contributions.
    """
    notes = _notes()
    topic = kind == TOPIC
    again = f"`moxi projects promote {_quote(slug)} {_quote(key)}`"
    if topic and root is not None:
        raise Refused("a topic's root is its folder under the notes' topics folder, which "
                      "promote makes by moving the one-off there; drop --root",
                      f"{again}, or pass --kind with --root for a project with code")
    if topic and create:
        raise Refused("promote makes a topic's folder by moving the one-off there; drop "
                      "--create", again)
    if not topic and root is None:
        raise Usage(f"promoting to kind {kind!r} needs the project's root",
                    f"pass --root DIR: `moxi projects promote {_quote(slug)} {_quote(key)} "
                    f"--kind {_quote(kind)} --root DIR`")
    source = str(_ask(notes, f"where the one-off {slug!r} is", notes.inbox_dir, slug))
    if not os.path.isdir(source) or os.path.islink(source):
        raise Refused(f"no inbox one-off is named {slug!r} ({source} is not a folder)",
                      "`moxi notes inbox list` shows them")
    notes_root = None
    if not topic:
        root = check_root(root)
        found = _ask(notes, f"the notes folder for {root}", notes.notes_root_for, root)
        notes_root = None if found is None else str(found)
    planned = _contributions.plan_add(key, kind=kind, root=root, notes_root=notes_root,
                                      contributions=contributions, notes_installed=True)
    root = planned.row["root"]
    if create and planned.kind.kind.mint == "git":
        top = str(_ask(notes, "where the notes root is", notes.root))
        if _inside(root, top):
            raise Refused(f"--create runs `git init` in {root}, inside the notes root "
                          f"{top}, and a repository there keeps its files out of the "
                          "notes' snapshots", "pick a root outside the notes root")
    if not topic and notes_root is None:
        raise Refused(f"notes gives no notes folder for the root {root}, so the one-off "
                      "has nowhere to go", "pick a root under your home and outside the "
                                           "notes root, or promote it as a topic")
    target = planned.row["notes_root"]
    if target is None:
        raise Broken("notes", f"notes gave kind {kind!r} no notes folder for {key!r}",
                     _contributions._fix("notes"))
    git = _check_mint(planned) if create else None
    _check_free(planned)
    if os.path.lexists(target):
        raise Refused(f"{target} exists already, and promote never merges two folders",
                      f"move {_quote(target)} aside, or pick another "
                      + ("key" if topic else "root"))
    by_hand = _add_command(planned, notes_root)
    command = _promote_command(slug, planned)
    made = _mint(planned, git, command) if create else None
    made_words = _made_words(planned, made.top) if made is not None else None
    left = f"; {made_words}, and is left as it is" if made_words else ""
    parent = os.path.dirname(target)
    top_made = _missing_top(parent)
    try:
        os.makedirs(parent, exist_ok=True)
        os.rename(source, target)
    except OSError as exc:
        _unmake(top_made, parent)
        why = ("they are on different file systems, and promote moves a folder, never "
               "copies one" if exc.errno == errno.EXDEV else exc.strerror or str(exc))
        raise MoveFailed(f"{source} could not be moved to {target} ({why}); nothing was "
                         f"moved and no project was added{left}",
                         f"move it yourself, then run `{by_hand}`") from exc
    try:
        project = store.write(planned.insert)
    except BaseException as exc:
        back = _move_back(target, source, top_made, parent)
        if isinstance(exc, ProjectsError):
            then = f"{exc.fix}; then " if exc.fix else ""
            if back:
                _amend(exc, f"{exc.reason}; the one-off is moved back to {source}{left}",
                       f"{then}promote it again: `{command}`")
            else:
                _amend(exc, f"{exc.reason}; the one-off is at {target} and could not be "
                            f"moved back to {source}{left}",
                       f"{then}`{by_hand}` adds its row, or move {_quote(target)} back to "
                       f"{_quote(source)} by hand")
        raise
    said = [made_words] if made_words else []
    if not topic and not create:
        note = root_note(project.root)
        if note:
            said.append(note)
    said.append(f"moved {source} to {target}")
    return Written(project, said,
                   [*planned.warnings, *(made.warnings if made is not None else [])])


def _notes():
    """notes' API, reached through the core: `Refused` while notes is not installed,
    `Broken` while it won't load."""
    import moxi.modules

    found = (moxi.modules.load("notes", interface=1)
             if moxi.modules.available("notes") else None)
    if found is None or found.state == "absent":
        raise Refused("promote moves one of notes' inbox one-offs, and notes is not "
                      "installed", "run `moxi install notes`, then promote again")
    if not found.ok:
        raise Broken("notes", f"promote needs notes' API, and notes won't load "
                              f"({found.reason})", _contributions._fix("notes"))
    return found.api


def _ask(notes, what: str, call, *args):
    """`call(*args)` on notes' API. A refusal of notes' own is `Refused`; anything else
    it raises is `Broken`, naming notes."""
    try:
        return call(*args)
    except notes.Refused as exc:
        raise Refused(exc.reason, exc.fix) from exc
    except Exception as exc:  # noqa: BLE001 - whatever notes raises is named as notes'
        raise Broken("notes", f"notes could not say {what} "
                              f"({_contributions._describe(exc)})",
                     getattr(exc, "fix", None) or _contributions._fix("notes")) from exc


def _inside(path: str, top: str) -> bool:
    """Whether `path` is `top` or under it, as spelled or with links resolved."""
    def spelled(p: str) -> str:
        return os.path.normcase(os.path.normpath(p))

    for inner in (spelled(path), spelled(os.path.realpath(path))):
        for outer in (spelled(top), spelled(os.path.realpath(top))):
            if inner == outer or inner.startswith(outer.rstrip(os.sep) + os.sep):
                return True
    return False


def _unmake(top: str | None, deepest: str) -> None:
    """Take away the empty folders a move made, from `deepest` up to `top`; None means
    it made none. A folder that can't go stops it."""
    if top is None:
        return
    here = deepest
    while True:
        try:
            os.rmdir(here)
        except OSError:
            return
        if here == top:
            return
        here = os.path.dirname(here)


def _move_back(target: str, source: str, top: str | None, parent: str) -> bool:
    """Move the one-off back after a failed write; whether it went."""
    try:
        os.rename(target, source)
    except OSError:
        return False
    _unmake(top, parent)
    return True


def _promote_command(slug: str, planned: Planned) -> str:
    """The `moxi projects promote` that tries again, with no `--create`: a root a mint
    made is there by then."""
    row = planned.row
    parts = ["moxi projects promote", _quote(slug), _quote(row["key"])]
    if row["kind"] != TOPIC:
        parts += ["--kind", _quote(row["kind"]), "--root", _quote(row["root"])]
    return " ".join(parts)


# --- set, remove and the agents ------------------------------------------------------------

_FIELDS = ("root", "kind", "lead", "notes_root", "dirs")


def set_fields(key: str, *, contributions: Contributions | None = None,
               notes_installed: bool | None = None,
               answers: Mapping[tuple[str, str], str] | None = None,
               ask: Callable[[Question], str | None] | None = None, **changes) -> Written:
    """Change the named fields of project `key`, then put opted-in questions as `add` does.

    `changes` holds any of `root`, `kind`, `lead`, `notes_root` and `dirs`; None clears
    `lead` or `notes_root`, and `dirs` maps directory names to a path or None to clear
    that entry. Naming none is `Usage`. A set takes no defaults."""
    if not changes or (set(changes) == {"dirs"} and isinstance(changes["dirs"], Mapping)
                       and not changes["dirs"]):
        raise Usage("nothing to change: name at least one field",
                    "pass --root, --kind, --lead, --no-lead, --notes-root, "
                    "--no-notes-root, --dir or --no-dir")
    found = contributions if contributions is not None else _contributions.load()
    _contributions.plan_set(key, contributions=found, notes_installed=notes_installed, **changes)

    def update(conn: sqlite3.Connection) -> tuple[Project, list[str]]:
        before = store.project(conn, key)
        after = store.update(conn, key, **changes)
        changed = [name for name in sorted(changes)
                   if getattr(before, name) != getattr(after, name)]
        return after, changed

    project, changed = store.write(update)
    note = root_note(project.root) if "root" in changes else None
    return _put_questions(Written(project, [note] if note else []), found, mint=None,
                          answers=answers, ask=ask, changed=changed)


#: What `remove` gives its `record`: the connection of the write it runs in, and the
#: outcome, a dict of plain values (see `remove`).
Record = Callable[[sqlite3.Connection, dict], None]


#: Who the core's settings history names for the entry a remove takes out of
#: `packages.left_out_by_project`.
REMOVE_BY = "projects remove"


def remove(key: str, *, contributions: Contributions | None = None,
           record: Record | None = None,
           say: Callable[[str], None] | None = None) -> Project:
    """Remove project `key` and return the row as it was.

    First a read refuses while the project has associated agents. Then every
    contribution is asked whether something it keeps still holds the project, outside
    any write, so a slow one never holds the store's lock; any answer refuses, listing
    every one. Then one write checks the associated set again and deletes the row.

    With `record`, what the remove came to is kept. `record(conn, outcome)` runs inside
    the delete's own write, with `{"state": "removed", "key": <the key as stored>}`. A
    refusal decided about the project (associated agents, a contribution's sentences,
    the key not found in a store that exists, the check again inside the write) is
    recorded through a write of its own, after the delete's write has rolled back, with
    `{"state": "refused", "key", "reason", "fix", "sentences", "exit_code"}`, and then
    raised as without `record`. So is a contribution that won't load, raises or answers
    out of shape (`Broken`): the remove can't say whether that module holds the project,
    and that too is an answer about this project's remove. `sentences` lists each
    contribution's sentence, named by its module, or holds the reason alone. A refusal
    that is the store's own (newer than this code, unreadable, locked past the wait, or
    no store yet, as the read API counts it: no file, an empty one, or one no write has
    finished setting up) is raised and records nothing; nothing is written and no store
    file is made. If the refusal's own write meets one of those, that is raised in its
    place. So after a raise, a caller tells a kept refusal from the rest by whether its
    record was written.

    Without `record` nothing is written on a refusal.

    Once the row is deleted, what is kept under the project's key goes too
    (`_let_go`): its entry in `packages.left_out_by_project`, then each contribution's
    `on_removed`. The remove stands whatever they do; `say` is called with one sentence
    for each thing that stays, after the delete's write and so after `record` ran."""
    stored, sentences = key, None
    try:
        project = api.get(key)
        stored = project.key
        if project.associated:
            raise store.refuse_held_by_agents(project)
        found = contributions if contributions is not None else _contributions.load()
        refusals = found.remove_refusals(project)
        if refusals:
            sentences = [f"{module}: {sentence}" for module, sentence in refusals]
            raise Refused(f"project {project.key!r} is still held ({'; '.join(sentences)})",
                          f"free it as each says, then run `moxi projects remove "
                          f"{project.key}` again")

        def delete(conn: sqlite3.Connection) -> Project:
            gone = store.delete(conn, project.key)
            if record is not None:
                record(conn, {"state": "removed", "key": gone.key})
            return gone

        gone = store.write(delete)
        for sentence in _let_go(gone, found):
            if say is not None:
                say(sentence)
        return gone
    except (Refused, NotFound, Broken) as exc:
        if record is None or (isinstance(exc, NotFound) and not _store_exists()):
            raise
        outcome = {"state": "refused",
                   "key": stored,
                   "reason": exc.reason, "fix": exc.fix,
                   "sentences": sentences or [exc.reason], "exit_code": exc.exit_code}
        store.write(lambda conn: record(conn, outcome))
        raise


def _let_go(project: Project, found: Contributions) -> list[str]:
    """Let go of what is kept under the removed `project`'s key: its entry in projects'
    setting `packages.left_out_by_project`, then what each contribution keeps (`on_removed`).
    Returns a sentence for each that stays, with the command that clears it. Never
    raises."""
    from . import settings

    said: list[str] = []
    try:
        settings.clear_left_out(project.key, by=REMOVE_BY)
    except Exception as exc:  # noqa: BLE001 - the row is gone; a list that stays is said
        why = getattr(exc, "problem", None) or _contributions._describe(exc)
        said.append(f"project {project.key!r} is removed, but its entry in projects' "
                    f"setting {settings.LEFT_OUT_KEY} could not be cleared ({why}), so "
                    "a new project of that name would start with it; fix: run "
                    f"`{settings.clear_command(project.key)}`")
    said.extend(found.tell_removed(project))
    return said


def _store_exists() -> bool:
    """Whether there is a store to keep a refusal in, as the read API decides it: a
    missing file, an empty one or one at schema version 0 is none. A store that can't be
    read counts as none too, so the refusal is answered and nothing is written."""
    try:
        opened = api._open(store.path())
    except api.ProjectsError:
        return False
    if opened is None:
        return False
    opened[0].close()
    return True


def record_status(job: str) -> Record:
    """A `record` for `remove` that keeps its outcome under `job`, the page's key for
    that press, for `remove_status` to read back."""
    def record(conn: sqlite3.Connection, outcome: dict) -> None:
        store.keep_remove_status(conn, job, outcome["key"], outcome)

    return record


def remove_status(job: str) -> dict | None:
    """What the remove request `job` came to, kept by `record_status`: the outcome `remove`
    recorded, with `job`, `project` (the key it was for) and `created`; or None for no
    such request (never kept, older than a day, or a store before the table). A read:
    it never writes."""
    return store.remove_status(job)


def add_agent(key: str, name: str) -> Project:
    """Add `name` to project `key`'s associated agents; return the project."""
    return store.write(lambda conn: store.add_agent(conn, key, name))


def remove_agent(key: str, name: str) -> Project:
    """Take `name` out of project `key`'s associated agents; return the project. A pair
    that isn't there refuses."""
    return store.write(lambda conn: store.remove_agent(conn, key, name))


__all__ = ["FIRST_COMMIT", "GIT_TIMEOUT", "REMOVE_BY", "TOPIC", "Record", "Written", "root_note", "add",
           "promote", "set_fields", "remove", "record_status", "remove_status", "add_agent",
           "remove_agent"]
