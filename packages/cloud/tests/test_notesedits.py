"""What of a clone's notes goes home, against real git: what the session wrote does, and
what git put into the files doesn't. Each case is a list of steps in a clone, some of them
looks, and what home has at the end."""

from __future__ import annotations

import json
import os
import random
import shlex
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from moxi_cloud import notesedits

#: What the export's newest commit holds.
START = {"a.md": "newa", "b.md": "newb", "k.md": "newk"}


def git(cwd, *args, check=True):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
    assert not check or done.returncode == 0, (args, done.stderr)
    return done


def said(cwd, *args):
    return git(cwd, *args).stdout.decode()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def body(last, first="1"):
    return f"{first}\n2\n3\n4\n5\n6\n{last}\n"


@pytest.fixture(autouse=True)
def plain_git(monkeypatch):
    """git with no settings but the clone's own, and looks that wait for nothing."""
    for key, value in {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_EDITOR": "true", "GIT_AUTHOR_NAME": "a",
                       "GIT_COMMITTER_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.invalid",
                       "GIT_COMMITTER_EMAIL": "a@example.invalid"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(notesedits, "INDEX_STILL_S", 0.0)


@pytest.fixture(scope="session")
def made_export(tmp_path_factory):
    """A folder with `origin`, an export with an older and a newer commit and a branch that
    holds no notes, and `clone`, a session's clone of it. Each test works on a copy."""
    top = tmp_path_factory.mktemp("export") / "origin"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           **{f"GIT_{who}_{what}": "a@example.invalid" for who in ("AUTHOR", "COMMITTER")
              for what in ("NAME", "EMAIL")}}

    def run(*args):
        subprocess.run(["git", *args], cwd=top, env=env, check=True, capture_output=True)

    top.mkdir()
    run("init", "-q", "-b", "main")
    for version in ("old", "new"):
        for name in "abk":
            write(top / "notes" / f"{name}.md", body(version + name))
        run("add", ".")
        run("commit", "-qm", version)
    run("branch", "older", "HEAD~1")
    run("checkout", "-q", "--orphan", "bare")
    run("rm", "-rfq", ".")
    write(top / "x", "x")
    run("add", ".")
    run("commit", "-qm", "no notes")
    run("checkout", "-q", "main")
    run("clone", "-q", str(top), str(top.parent / "clone"))
    # git reads it from the clone's top, so it holds in every copy.
    run("-C", str(top.parent / "clone"), "remote", "set-url", "origin", "../origin")
    return top.parent


class Session:
    """A clone, the watcher's memory of it and what is home."""

    def __init__(self, tmp_path, made_export):
        self.origin, self.path = tmp_path / "origin", tmp_path / "clone"
        shutil.copytree(made_export, tmp_path, dirs_exist_ok=True)
        self.begin()

    def begin(self, held_before=None, home=None):
        """Watch the clone as one never seen, with `home` as it is already."""
        self.clone = notesedits.Clone(self.path)
        self.memory = notesedits.Memory.first(
            notesedits.base_commit(self.clone, "refs/remotes/origin/main"))
        base = dict(self.clone.texts(self.memory.base))
        self.home = home or notesedits.Home(dict(base), base, dict(base))
        self.held_before = held_before

    def look(self):
        self.clone = notesedits.Clone(self.path)
        self.seen = notesedits.read_look(self.clone, self.memory)
        memory, self.by_log = notesedits.judge(self.clone, self.seen, self.memory, self.home,
                                               self.held_before)
        # What is remembered goes through the state file.
        self.memory = notesedits.Memory(**json.loads(json.dumps(memory.__dict__)))
        self.held_before = None

    def note(self, name):
        return self.path / "notes" / name

    def text(self, blob):
        return git(self.path, "cat-file", "blob", blob).stdout

    def upstream(self, **notes):
        for name, (last, first) in notes.items():
            write(self.origin / "notes" / f"{name}.md", body(last, first))
        git(self.origin, "commit", "-qam", "upstream")

    def run(self, steps):
        for step in steps:
            word, *rest = shlex.split(step)
            if word == "look":
                self.look()
            elif word == "write":
                write(self.note(rest[0]), body(rest[1]))
            elif word == "delete":
                self.note(rest[0]).unlink()
            elif word == "upstream":
                self.upstream(**{name: tuple(text.split("/")) if "/" in text else (text, "1")
                                 for name, text in (one.split("=") for one in rest)})
            else:
                assert word == "git"
                git(self.path, *rest, check=False)

    def at_home(self):
        """What home has, by the last line of each text; `first/last` when the first line
        was changed as well."""
        out = {}
        for path, blob in self.home.texts.items():
            lines = self.text(blob).decode().split("\n")
            out[path.removeprefix("notes/")] = (
                lines[-2] if lines[0] == "1" else f"{lines[0]}/{lines[-2]}")
        return out


@pytest.fixture
def session(tmp_path, made_export):
    return Session(tmp_path, made_export)


def expected(changes):
    return {name: text for name, text in {**START, **changes}.items() if text}


def case(name, steps, home=None):
    return pytest.param(steps, home or {}, id=name.replace(" ", "-"))


MINE = "write a.md mine"
COMMIT = "git commit -qam c"
TO_OLDER, TO_BARE, TO_MAIN = (f"git checkout -q {name}" for name in ("older", "bare", "main"))
SOFT, MIXED, HARD = ("git reset -q --soft origin/main", "git reset -q origin/main",
                     "git reset -q --hard")
MERGE = "git pull -q --no-rebase origin main"
REBASE = "git pull -q --rebase origin main"
STASH, POP = "git stash", "git stash pop"
HOME_EDIT = [MINE, "look", COMMIT, "look"]

MOVES = [
    case("an older branch and back", [*HOME_EDIT, TO_OLDER, "look", TO_MAIN], {"a.md": "mine"}),
    case("a branch without notes and back", [*HOME_EDIT, TO_BARE, "look", TO_MAIN],
         {"a.md": "mine"}),
    case("a branch without notes then a soft reset", [TO_BARE, "look", SOFT]),
    case("a branch without notes and a mixed reset in one look", [TO_BARE, MIXED]),
    case("a branch without notes then a soft reset a stash and its pop",
         [TO_BARE, "look", SOFT, "look", STASH, "look", POP]),
    case("an older branch then a soft reset", [TO_OLDER, "look", SOFT]),
    case("an older branch then a soft reset a stash and its pop",
         [TO_OLDER, "look", SOFT, "look", STASH, "look", POP]),
    case("an older branch then a mixed reset a stash and its pop",
         [TO_OLDER, "look", MIXED, "look", STASH, "look", POP]),
    case("an older branch a soft reset a stash a pull and a pop",
         [TO_OLDER, "look", SOFT, "look", STASH, "look", "git pull -q", "look", POP]),
    case("an older branch a soft reset a stash its pop and a commit",
         [TO_OLDER, "look", SOFT, "look", STASH, "look", POP, "look", "git commit -qm c"]),
    case("a pull leaves the other notes", ["write b.md mine", "look", "upstream a=pulled",
                                           "git pull -q"], {"b.md": "mine"}),
    case("a pulled note is edited in place", ["upstream a=pulled", "git pull -q", "look", MINE],
         {"a.md": "mine"}),
    case("an orphan branch", [*HOME_EDIT, "git switch -q --orphan o"], {"a.md": "mine"}),
    case("an orphan branch and its first commit in one look",
         ["git switch -q --orphan o", "write n.md new", "git add -A", "git commit -qm c"],
         {"n.md": "new"}),
    case("a sparse checkout hides the notes", ["git sparse-checkout set --no-cone nothing"]),
    case("a renamed branch", [*HOME_EDIT, "git branch -m other", "look", "write a.md after",
                              "look", MINE], {"a.md": "mine"}),
    case("an edit and a renamed branch in one look",
         ["write a.md first", "look", MINE, "git branch -m other"], {"a.md": "mine"}),
    case("a commit between two renames in one look",
         ["write a.md first", "look", "git branch -m other", MINE, COMMIT,
          "git branch -m third", "write a.md last"], {"a.md": "last"}),
    case("a note deleted by hand and a renamed branch in one look",
         ["delete a.md", "git branch -m other"], {"a.md": None}),
    case("a cherry pick of a commit with old texts",
         [TO_OLDER, "look", SOFT, "look", "git checkout -qb x", "git commit -qm old", "look",
          TO_MAIN, "look", "git cherry-pick x"]),
]

COMMITS = [
    case("a commit left behind in one look", ["git checkout -qb claude/x", MINE, COMMIT,
                                              TO_MAIN], {"a.md": "mine"}),
    case("a new note committed and left behind",
         ["git checkout -qb claude/x", "write n.md mine", "git add -A", "git commit -qm c",
          TO_MAIN], {"n.md": "mine"}),
    case("the file counts and not the staged text",
         [MINE, "git add -A", "write a.md later", "look", "git commit -qm c"],
         {"a.md": "later"}),
    case("a note taken out of git whose file stays",
         [*HOME_EDIT, "git rm -q --cached notes/a.md", "git commit -qm c"], {"a.md": "mine"}),
    case("an older branch a soft reset and a commit",
         [TO_OLDER, "look", SOFT, "look", "git commit -qm c"]),
    case("an older branch a soft reset and a commit in one look",
         [TO_OLDER, SOFT, "git commit -qm c"]),
    case("a branch without notes a soft reset and a commit",
         [TO_BARE, "look", SOFT, "look", "git commit -qm c"]),
    case("a branch without notes a mixed reset and a commit",
         [TO_BARE, "look", MIXED, "look", COMMIT]),
    case("a deletion after such a commit still counts",
         ["upstream b=newb/up a=theirs", "git fetch -q", MIXED, "look", COMMIT, "look",
          "delete k.md"], {"k.md": None}),
    case("a message that speaks of a merge",
         ["git checkout -qb x", MINE, "git commit -qam 'Merge made by hand'", TO_MAIN],
         {"a.md": "mine"}),
]

DELETIONS = [
    case("a deletion", ["delete a.md"], {"a.md": None}),
    case("a committed deletion", ["delete a.md", COMMIT], {"a.md": None}),
    case("a deletion and a plain reset in one look", ["delete a.md", "git reset -q"],
         {"a.md": None}),
    case("a deletion taken back by a hard reset", ["delete a.md", "look", HARD]),
    case("a deletion taken back by a stash", ["delete a.md", "look", STASH]),
    case("a deletion taken back by hand", ["delete a.md", "look",
                                           "git checkout -- notes/a.md"]),
    case("a committed deletion taken back by a hard reset",
         ["delete a.md", COMMIT, "look", f"{HARD} HEAD~1"]),
    case("a committed deletion reverted",
         ["delete a.md", COMMIT, "look", "git revert --no-edit HEAD"]),
    case("a committed deletion taken back by a later hard reset",
         ["git rm -q notes/a.md", "git commit -qm d", "look", "look", f"{HARD} origin/main"]),
    case("a committed deletion taken back with a later commit",
         ["git rm -q notes/a.md", "git commit -qm d", "look", "look", "write b.md mine",
          "git commit -qam b", "look", f"{HARD} origin/main"], {"b.md": "mine"}),
    case("a deletion on a branch outlives a plain reset elsewhere",
         ["git checkout -qb f", "git rm -q notes/a.md", "git commit -qm d", "look", TO_MAIN,
          "look", "git reset -q"], {"a.md": None}),
    case("a deletion on a branch outlives a stash elsewhere",
         ["git checkout -qb f", "git rm -q notes/a.md", "git commit -qm d", "look", TO_MAIN,
          "look", "write b.md mine", "look", STASH], {"a.md": None, "b.md": "mine"}),
    case("a new note deleted on a branch that is left",
         ["git commit -q --allow-empty -m e", "git reset -q --soft HEAD~1", "look",
          "git checkout -qb f", "write n.md mine", "git add -A", "git commit -qm n", "look",
          "git rm -q notes/n.md", "git commit -qm d", TO_MAIN]),
    case("a stash on a detached head takes a deletion back",
         ["git checkout -q --detach", "delete a.md", "look", STASH]),
]

UNDONE = [
    case("a stash", [MINE, "look", STASH], {"a.md": "mine"}),
    case("a stash and its pop", [MINE, "look", STASH, "look", POP], {"a.md": "mine"}),
    case("a stash in the look of its edit and a later pop", [MINE, STASH, "look", POP],
         {"a.md": "mine"}),
    case("a new note stashed and popped", ["write n.md new", "git stash -u", "look", POP],
         {"n.md": "new"}),
    case("a stash popped after another edit",
         [MINE, "look", STASH, "look", "write b.md mineb", "look", POP],
         {"a.md": "mine", "b.md": "mineb"}),
    case("a hard reset", [MINE, "look", HARD], {"a.md": "mine"}),
    case("an undo by hand", [MINE, "look", "git checkout -- notes/a.md"]),
    case("an undo by hand after a dropped stash",
         [MINE, "look", STASH, "look", "git stash drop", MINE, "look",
          "git checkout -- notes/a.md"]),
    case("a stash on a detached head", ["git checkout -q --detach", MINE, "look", STASH],
         {"a.md": "mine"}),
    case("a stash and its pop on a detached head",
         ["git checkout -q --detach", MINE, "look", STASH, "look", POP], {"a.md": "mine"}),
    case("a hard reset on a detached head reads as an undo by hand",
         ["git checkout -q --detach", MINE, "look", HARD]),
    case("an undo by hand in the look of a new branch",
         [MINE, "look", "git checkout -qb x", "git checkout -- notes/a.md"]),
    case("an old text brought back by hand", ["git checkout origin/older -- notes/a.md"],
         {"a.md": "olda"}),
]

STOPPED = [MINE, "write b.md mineb", COMMIT, "look", "upstream b=newb/up a=theirs"]
BOTH = {"a.md": "mine", "b.md": "mineb"}
FINISH = ["write a.md both"]
RESOLVE = [MINE, COMMIT, "look", "upstream a=theirs"]

MERGES = [
    *(param for name, start in (("merge", MERGE), ("rebase", REBASE)) for param in (
        case(f"a {name} that stops and is aborted",
             [*STOPPED, start, "look", f"git {name} --abort"], BOTH),
        case(f"a note edited after an aborted {name}",
             [*STOPPED, start, "look", f"git {name} --abort", "look", "write b.md after"],
             {**BOTH, "b.md": "after"}),
        case(f"a new note written during an aborted {name}",
             [*STOPPED, start, "write n.md new", "look", f"git {name} --abort"],
             {**BOTH, "n.md": "new"}),
        case(f"a note deleted during an aborted {name}",
             [*STOPPED, start, "look", "delete b.md", "look", f"git {name} --abort"], BOTH),
        case(f"a {name} that is quit",
             [*STOPPED, start, "look", f"git {name} --quit", "look", "write n.md new"],
             {"a.md": "mine", "b.md": "up/mineb", "n.md": "new"}),
        case(f"a {name} aborted after its conflict was removed",
             [*RESOLVE, start, "look", "git rm -qf notes/a.md", "look",
              f"git {name} --abort"], {"a.md": "mine"}),
    )),
    case("a merge aborted on a detached head beside a stashed edit",
         ["git checkout -q --detach", *HOME_EDIT, "write b.md mineb", "look", STASH, "look",
          "upstream b=newb/up a=theirs", MERGE, "look", "git merge --abort"], BOTH),
    case("a merge resolved then committed",
         [*STOPPED, MERGE, "look", *FINISH, "look", "git commit -qam m"],
         {"a.md": "both", "b.md": "up/mineb"}),
    case("a merge resolved and committed in one look",
         [*STOPPED, MERGE, "look", *FINISH, "git commit -qam m"],
         {"a.md": "both", "b.md": "up/mineb"}),
    case("a rebase resolved then continued",
         [*STOPPED, REBASE, "look", *FINISH, "look", "git add -A", "git rebase --continue"],
         {"a.md": "both", "b.md": "up/mineb"}),
    case("a rebase resolved and left in one look",
         [*STOPPED, REBASE, "look", *FINISH, "git add -A", "git rebase --continue", TO_OLDER],
         {"a.md": "both", "b.md": "up/mineb"}),
    case("a rebase begun and finished in one look",
         [*RESOLVE, REBASE, *FINISH, "git add -A", "git rebase --continue"], {"a.md": "both"}),
    case("a rebase aborted after it made a commit in one look",
         ["write b.md mineb", COMMIT, MINE, COMMIT, "look", "upstream b=newb/up a=theirs",
          REBASE, "git rebase --abort"], BOTH),
    case("a rebase whose conflict is committed by hand",
         [*RESOLVE, REBASE, *FINISH, "git add -A", "git commit -qm by-hand",
          "git rebase --continue"], {"a.md": "both"}),
    case("a rebase that is quit then other commands in one look",
         [*RESOLVE, REBASE, "look", "git rebase --quit", HARD, TO_OLDER], {"a.md": "mine"}),
    case("a commit after a quit rebase left in one look",
         [*RESOLVE, REBASE, "look", "git rebase --quit", HARD, "git checkout -qb fix",
          "write b.md mine", COMMIT, TO_MAIN], {"a.md": "mine", "b.md": "mine"}),
    case("a commit in a look after a quit rebase",
         [*RESOLVE, REBASE, "look", "git rebase --quit", HARD, "look", "git checkout -qb fix",
          "write b.md mine", COMMIT, TO_MAIN], {"a.md": "mine", "b.md": "mine"}),
    case("a rebase quit then another begun in one look",
         [*RESOLVE, REBASE, "git rebase --quit", HARD, "git checkout -qB fix origin/older",
          "write b.md side", COMMIT, "git checkout -q main", REBASE],
         {"a.md": "mine", "b.copy-2.md": "side"}),
    case("a rebase that stops on the first of two commits",
         ["write b.md first", MINE, COMMIT, "write b.md second", COMMIT, "look",
          "upstream a=theirs", REBASE], {"a.md": "mine", "b.md": "second"}),
    case("a merge that only stops elsewhere", [*HOME_EDIT, "upstream b=newb/up a=theirs", MERGE],
         {"a.md": "mine"}),
    case("a merge begun after another was committed is aborted",
         [*STOPPED, MERGE, "look", *FINISH, "git commit -qam m", "upstream a=again", MERGE,
          "look", "git merge --abort"], {"a.md": "both", "b.md": "up/mineb"}),
    case("a cherry pick that stops",
         ["git checkout -qb x", "write a.md xa", "write b.md xb", COMMIT, "look", TO_MAIN,
          "write a.md ma", COMMIT, "look", "write b.md mb", "git commit -qam m2", "look",
          f"{HARD} HEAD~1", "look", "git cherry-pick x"],
         {"a.md": "xa", "a.copy-2.md": "ma", "b.md": "xb", "b.copy-2.md": "mb"}),
    case("a revert that stops",
         ["write b.md one", COMMIT, "look", MINE, "write b.md two", COMMIT, "look",
          "write a.md later", COMMIT, "look", "git revert --no-edit HEAD~1"],
         {"a.md": "later", "b.md": "two"}),
]

COPIES = [
    case("an edit on an older branch", [TO_OLDER, "look", MINE, "look", TO_MAIN],
         {"a.copy-2.md": "mine"}),
    case("two edits on older texts",
         [TO_OLDER, "look", MINE, "look", COMMIT, "git checkout -qb x origin/older", "look",
          "write a.md other"], {"a.copy-2.md": "mine", "a.copy-3.md": "other"}),
    case("a copy is edited in place", [TO_OLDER, "look", MINE, "look", COMMIT, "look",
                                       "write a.md again"], {"a.copy-2.md": "again"}),
    case("a copy is edited in place after its branch was left",
         [TO_OLDER, "look", MINE, COMMIT, "look", TO_MAIN, "look", TO_OLDER, "look",
          "write a.md again"], {"a.copy-2.md": "again"}),
    case("an edit in the look of a hard reset", [MINE, "look", HARD, "write a.md again"],
         {"a.md": "mine", "a.copy-2.md": "again"}),
    case("an older text that is deleted", [TO_OLDER, "look", "delete a.md"]),
    case("a copy that is deleted", [TO_OLDER, "look", MINE, "look", "delete a.md"]),
    case("an edit carried to a new branch",
         [TO_OLDER, MINE, "look", "git checkout -qb z", "look", "git reset -q --soft HEAD",
          "look", "write a.md again"], {"a.copy-2.md": "again"}),
    case("an edit after an unstaged one", [MINE, "look", "git reset -q", "look",
                                           "write a.md again"], {"a.md": "again"}),
    case("an edit in the look of a loose move goes beside",
         [MINE, COMMIT, "look", "git reset -q --soft HEAD~1", "write a.md again"],
         {"a.md": "mine", "a.copy-2.md": "again"}),
    case("a text a loose move once left is not sent from a commit left behind",
         ["git reset -q --soft HEAD~1", "look", SOFT, "look", f"{HARD} HEAD~1",
          f"{HARD} origin/main", "look", MINE, COMMIT, "look", "git checkout -qb f",
          "write a.md newa", COMMIT, TO_MAIN, f"{HARD} HEAD"], {"a.md": "mine"}),
    case("a picked text goes on the copy it was made from",
         ["git checkout -qb x", MINE, COMMIT, "look", "git checkout -qb y main",
          "write a.md other", COMMIT, "look", "git cherry-pick x", "write a.md resolved",
          "git add -A", "git commit -qm r"], {"a.md": "mine", "a.copy-2.md": "resolved"}),
    case("a picked text left behind",
         ["git checkout -qb x", MINE, COMMIT, "look", "git checkout -qb y main",
          "write a.md other", COMMIT, "look", "git cherry-pick x", "write a.md resolved",
          "git add -A", "git commit -qm r", TO_MAIN],
         {"a.md": "mine", "a.copy-2.md": "resolved"}),
    case("an older detached head a stash and its pop",
         ["git checkout -q --detach origin/older", "look", MINE, "look", STASH, "look", POP],
         {"a.copy-2.md": "mine"}),
    case("a note written where git took one away", [TO_BARE, "look", MINE],
         {"a.copy-2.md": "mine"}),
    case("a note named like a copy goes beside it",
         [TO_OLDER, "look", MINE, "look", "write a.copy-2.md own"],
         {"a.copy-2.md": "mine", "a.copy-2.copy-2.md": "own"}),
    case("a file where home has a folder",
         ["write topic/y.md new", "look", "git add -A", "git commit -qm c", "look",
          TO_OLDER, "look", "write topic file"],
         {"topic/y.md": "new", "topic.copy-2": "file"}),
    case("a folder where home has a file",
         ["write topic file", "look", "git add -A", "git commit -qm c", "look", TO_OLDER,
          "look", "write topic/y.md new", "look", "write topic/y.md newer"],
         {"topic": "file", "topic.copy-2/y.md": "newer"}),
    case("a file that becomes a folder", ["write topic file", "look", "delete topic",
                                          "write topic/y.md new"], {"topic/y.md": "new"}),
]


@pytest.mark.parametrize("steps, home", [
    *MOVES, *COMMITS, *DELETIONS, *UNDONE, *MERGES, *COPIES])
def test_what_goes_home(session, steps, home):
    session.look()
    session.run([*steps, "look"])
    assert session.at_home() == expected(home)
    # A pass cut off before it was remembered is made again and ends at the same texts.
    session.look()
    assert session.at_home() == expected(home)


# -- a look -------------------------------------------------------------------------------

def test_a_look_changes_nothing_in_the_clone(session):
    os.utime(session.note("a.md"), (1_700_000_000, 1_700_000_000))
    write(session.note("n.md"), "new\n")
    index, log = session.clone.index.read_bytes(), session.clone.log.read_bytes()
    refs, config = said(session.path, "for-each-ref"), (session.path / ".git/config").read_bytes()
    session.look()
    assert (session.clone.index.read_bytes(), session.clone.log.read_bytes()) == (index, log)
    assert said(session.path, "for-each-ref") == refs
    assert (session.path / ".git/config").read_bytes() == config
    assert "n.md" in session.at_home()


def test_a_look_right_after_or_during_a_git_command_does_not_count(session, monkeypatch):
    monkeypatch.setattr(notesedits, "INDEX_STILL_S", 1.0)
    os.utime(session.clone.index)
    with pytest.raises(notesedits.NotCounted, match="has just run"):
        session.look()
    then = time.time() - 5
    os.utime(session.clone.index, (then, then))
    session.look()
    lock = Path(f"{session.clone.index}.lock")
    lock.touch()
    with pytest.raises(notesedits.NotCounted, match="is running"):
        session.look()


@pytest.mark.parametrize("command", [
    ("checkout", "-q", "older"), ("commit", "-q", "--allow-empty", "-m", "c"),
    ("reset", "-q", "--hard", "HEAD"), ("switch", "-q", "--orphan", "o"),
    ("add", "notes/a.md")])
def test_a_git_command_inside_a_look_spoils_it(session, monkeypatch, command):
    session.run([MINE, COMMIT, "look"])
    before = session.at_home()
    read = notesedits._read_files

    def slowly(clone):
        found = read(clone)
        git(session.path, *command)
        return found

    monkeypatch.setattr(notesedits, "_read_files", slowly)
    with pytest.raises(notesedits.NotCounted, match="ran meanwhile"):
        session.look()
    assert session.at_home() == before


def test_files_a_checkout_has_begun_to_write_never_go_home(session):
    """git writes the files first and holds its lock until its index is written."""
    session.look()
    lock = Path(f"{session.clone.index}.lock")
    lock.touch()
    for name in "abk":
        write(session.note(f"{name}.md"), body(f"old{name}"))
        with pytest.raises(notesedits.NotCounted):
            session.look()
    lock.unlink()
    git(session.path, "checkout", "-q", "-f", "older")
    session.look()
    assert session.at_home() == START


def test_behind_a_left_lock_texts_go_home_and_absent_files_wait(session):
    session.look()
    lock = Path(f"{session.clone.index}.lock")
    lock.touch()
    then = time.time() - notesedits.LEFT_LOCK_S - 5
    os.utime(lock, (then, then))
    write(session.note("a.md"), body("mine"))
    session.note("b.md").unlink()
    session.look()
    assert session.seen.left_lock and session.at_home() == expected({"a.md": "mine"})
    lock.unlink()
    session.look()
    assert session.at_home() == expected({"a.md": "mine", "b.md": None})


@pytest.mark.parametrize("gone", ["the .git file", "git's list"])
def test_notes_that_go_with_their_work_tree_are_not_deletions(session, tmp_path, gone):
    helper = tmp_path / "helper"
    git(session.path, "worktree", "add", "-q", "-b", "helper", str(helper))
    session.path = helper
    session.begin()
    session.look()
    shutil.rmtree(helper / "notes")
    if gone == "the .git file":
        clone = notesedits.Clone(helper)
        (helper / ".git").unlink()
        assert not clone.is_listed()
        return
    found = notesedits.git.run

    def forgotten(args, **kwargs):
        if args[0] == "worktree":
            return notesedits.git.Ran(0, "worktree /elsewhere")
        return found(args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(notesedits.git, "run", forgotten)
        with pytest.raises(notesedits.NotCounted, match="being removed"):
            session.look()
    assert session.at_home() == START


def test_a_file_written_while_it_is_read_waits_for_the_next_look(session, monkeypatch):
    session.look()
    write(session.note("a.md"), body("half"))
    write(session.note("b.md"), body("mine"))
    store = notesedits.store_files

    def meanwhile(clone, paths):
        found = store(clone, paths)
        write(session.note("a.md"), body("the whole text"))
        return found

    with monkeypatch.context() as patch:
        patch.setattr(notesedits, "store_files", meanwhile)
        session.look()
    assert session.seen.changing == ("notes/a.md",)
    assert session.at_home() == expected({"b.md": "mine"})
    session.look()
    assert session.at_home() == expected({"a.md": "the whole text", "b.md": "mine"})


def test_a_conflict_waits_until_its_markers_are_gone(session):
    session.look()
    session.run([*RESOLVE, MERGE, "look"])
    assert session.seen.unmerged == ("notes/a.md",)
    assert session.at_home() == expected({"a.md": "mine"})
    session.run(["write a.md both", "look"])
    assert session.seen.unmerged == () and session.at_home() == expected({"a.md": "both"})


def test_a_commit_goes_home_when_a_conflict_hides_its_file(session):
    session.look()
    session.run([MINE, "look", "write a.md later", COMMIT, "upstream a=theirs", MERGE, "look"])
    assert session.at_home() == expected({"a.md": "later"})
    session.run([MINE, "look"])
    assert session.at_home() == expected({"a.md": "mine"})


@pytest.mark.skipif(os.name == "nt", reason="a link needs a right on Windows")
def test_links_and_nested_repositories_are_named_and_not_carried(session, tmp_path):
    session.look()
    write(tmp_path / "elsewhere" / "n.md", "private\n")
    session.note("link.md").symlink_to(tmp_path / "elsewhere" / "n.md")
    session.note("folder").symlink_to(tmp_path / "elsewhere")
    session.note("a.md").unlink()
    session.note("a.md").symlink_to(tmp_path / "elsewhere" / "n.md")
    git(session.path, "init", "-q", "notes/nested")
    write(session.path / "notes/nested/n.md", "nested\n")
    git(session.path / "notes/nested", "add", ".")
    git(session.path / "notes/nested", "commit", "-qm", "n")
    session.look()
    assert session.seen.not_carried == ("notes/a.md", "notes/folder", "notes/link.md",
                                        "notes/nested")
    assert session.at_home() == START
    session.run(["git add -A", "git commit -qm c", "look", "look"])
    assert session.at_home() == START


@pytest.mark.parametrize("setting", ["false", "input", "true"])
def test_a_text_goes_home_as_git_stores_it(session, setting):
    git(session.path, "config", "core.autocrlf", setting)
    plain, windows = b"one\ntwo\n", b"one\r\ntwo\r\n"
    session.note("plain.md").write_bytes(plain)
    session.note("windows.md").write_bytes(windows)
    session.look()
    home = {name: session.text(session.home.texts[f"notes/{name}.md"])
            for name in ("plain", "windows")}
    assert home == {"plain": plain, "windows": windows if setting == "false" else plain}
    # The commit holds the same texts, and a checkout that writes other line ends is no edit.
    before = dict(session.home.texts)
    session.run(["git add -A", "git commit -qm c", "look", TO_OLDER, "look", TO_MAIN, "look"])
    assert session.home.texts == before


def test_names_git_would_quote(session):
    names = ["a b.md", "ünï.md", "sub/x'y.md"] + (
        [] if os.name == "nt" else ['q"uote.md', "back\\slash.md", "tab\there.md"])
    for name in names:
        write(session.note(name), f"{name}\n")
    session.look()
    assert {f"notes/{name}" for name in names} <= session.home.texts.keys()
    assert all(session.text(session.home.texts[f"notes/{name}"]) == f"{name}\n".encode()
               for name in names)


def test_two_names_that_differ_in_case_only():
    home = notesedits.Home({"notes/Note.md": "1", "notes/Dir/x.md": "2"}, {}, {})
    assert home.free_path("notes/note.md") == "notes/note.md"
    home.ignores_case = True
    assert home.free_path("notes/note.md") == "notes/note.copy-2.md"
    assert home.free_path("notes/dir/y.md") == "notes/dir/y.md"


# -- the first look, and a memory that is lost ----------------------------------------------

def test_work_done_before_the_first_look_goes_home(session):
    session.run([MINE, COMMIT, "git push -q origin HEAD:refs/heads/pushed",
                 "git update-ref refs/remotes/origin/main HEAD", "delete b.md", COMMIT,
                 TO_OLDER, "write n.md new"])
    session.begin()
    session.look()
    assert session.at_home() == expected({"a.md": "mine", "b.md": None, "n.md": "new"})


def test_a_clone_whose_files_were_never_written_deletes_nothing(session, tmp_path):
    session.path = tmp_path / "empty"
    git(tmp_path, "clone", "-q", "--no-checkout", "origin", "empty")
    session.begin()
    session.run(["look", "look"])
    assert session.at_home() == START
    session.run(["git checkout -q main", "look"])
    assert session.at_home() == START


@pytest.mark.parametrize("steps", [
    [MINE, COMMIT, "look", "write a.md later", "look", HARD],
    [MINE, COMMIT, "look", "write a.md later", "look", STASH],
    [TO_OLDER, "look", MINE, COMMIT, "look", "write a.md later", COMMIT],
    ["delete b.md", COMMIT, "look", "git revert --no-edit HEAD", "look"],
    [MINE, COMMIT, "look", "delete b.md", COMMIT, TO_OLDER],
], ids=["a reset", "a stash", "two commits on an older branch", "a deletion reverted",
        "an older branch"])
def test_a_lost_memory_sends_nothing_a_second_time(session, steps):
    session.look()
    held = set(session.home.texts.values())
    for step in [*steps, "look"]:
        session.run([step])
        held |= set(session.home.texts.values())
    before = session.at_home()
    session.begin(frozenset(held), session.home)
    session.look()
    assert session.at_home() == before
    session.run(["write k.md after", "look"])
    assert "after" in session.at_home().values()


BRANCH, LEAVE = "git checkout -q -b mine", "git checkout -q -f main"
FIRST = ["write a.md first", COMMIT]


@pytest.mark.parametrize("steps, has, changes", [
    ([BRANCH, *FIRST, LEAVE], "newer", {"a.md": "newer", "a.copy-2.md": "first"}),
    ([BRANCH, *FIRST, "write a.md second", COMMIT, LEAVE], "newer",
     {"a.md": "newer", "a.copy-2.md": "second"}),
    ([BRANCH, *FIRST, LEAVE], None, {"a.md": "first"}),
    ([BRANCH, *FIRST, "write a.md second", COMMIT, LEAVE], None, {"a.md": "second"}),
    (["upstream a=up", "git pull -q --ff-only origin main", *FIRST], None,
     {"a.md": "first"}),
    ([*FIRST, "write a.md newer"], "newer", {"a.md": "newer"}),
    ([*FIRST, "write a.md newer", COMMIT, "write a.md last"], "newer", {"a.md": "last"}),
], ids=["left", "left after two", "home has the base's", "home has the base's, two",
        "home has the base's, a newer main", "replaced in the file", "replaced and edited again"])
def test_a_lost_memory_puts_no_older_text_over_a_newer_one(session, steps, has, changes):
    base = dict(session.home.texts)
    texts = dict(base)
    if has:
        write(session.path / "newer", body(has))
        texts["notes/a.md"] = said(session.path, "hash-object", "-w", "newer").strip()
        (session.path / "newer").unlink()
    session.run(steps)
    for held in (frozenset(texts.values()), frozenset()):
        session.begin(held, notesedits.Home(dict(texts), base, dict(texts)))
        session.look()
        assert session.at_home() == expected(changes)


def test_a_deletion_cut_off_before_it_was_remembered_can_be_taken_back(session):
    session.look()
    remembered = session.memory
    session.run(["delete a.md", "look"])
    session.memory = remembered
    session.run(["look", HARD, "look"])
    assert session.at_home() == START


def test_a_log_that_lost_the_last_line_read_is_another_clone(session):
    session.run([MINE, COMMIT, "look"])
    log = session.clone.log
    log.write_bytes(b"".join(log.read_bytes().splitlines(keepends=True)[:-1]))
    with pytest.raises(notesedits.OtherClone):
        session.look()


def test_a_clone_with_no_log_sends_texts_and_no_deletion(session):
    git(session.path, "config", "core.logAllRefUpdates", "false")
    session.clone.log.unlink()
    session.begin()
    session.run(["look", MINE, "delete b.md", COMMIT, "delete k.md", "look"])
    assert not session.seen.has_log and session.at_home() == expected({"a.md": "mine"})
    session.run(["git checkout -- notes/k.md", TO_OLDER, "look", TO_MAIN, "look"])
    assert {"mine", "newb", "newk"} <= set(session.at_home().values())
    assert session.at_home()["a.md"] == "mine"


@pytest.mark.parametrize("message, kind, step", [
    ("commit: x", "commit", ""), ("commit (amend): x", "commit", ""),
    ("commit (initial): x", "commit", ""), ("commit (merge): x", "merge", ""),
    ("commit: Merge made by hand", "commit", ""), ("cherry-pick: x", "commit", ""),
    ("revert: Revert x", "commit", ""), ("am: x", "commit", ""),
    ("merge x: Merge made by the 'ort' strategy.", "merge", ""),
    ("pull -q: Merge made by the 'ort' strategy.", "merge", ""),
    ("merge x: Fast-forward", "move", ""), ("pull: Fast-forward", "move", ""),
    ("checkout: moving from a to b", "move", ""), ("clone: from x", "move", ""),
    ("rebase (start): checkout x", "own", "start"), ("rebase -i (pick): x", "own", "pick"),
    ("pull --rebase origin main (finish): returning to x", "own", "finish"),
    ("reset: moving to HEAD", "loose", ""), ("", "loose", ""),
    ("Branch: renamed refs/heads/a to refs/heads/b", "loose", "")])
def test_the_kinds_of_log_lines(message, kind, step):
    raw = f"{'1' * 40} {'2' * 40} A B <a@example.invalid> 1 +0000\t{message}".encode()
    assert notesedits.read_line(raw) == notesedits.Line("1" * 40, "2" * 40, kind, step)


# -- random histories -----------------------------------------------------------------------

ORDINARY = ["edit"] * 6 + [
    "delete", "undo", "commit", "commit", "amend", "switch", "switch", "switch", "new", "stash",
    "pop", "hard", "soft", "mixed", "pull", "rebase", "upstream", "merge", "abort", "resolve",
    "orphan", "revert", "unstage"]
WIDE = ["detach", "rebase-start", "rebase-start", "rebase-abort", "rebase-go-on", "rebase-quit",
        "stash", "pop", "pop", "apply", "soft", "mixed", "switch", "merge-quit", "uncache"]
#: What needs no second copy.
PLAIN = ["edit", "edit", "edit", "delete", "undo", "commit", "amend", "new"]
#: Commands that alone must change nothing at home.
QUIET = {"switch", "new", "stash", "hard", "soft", "mixed", "pull", "upstream", "abort", "orphan",
         "unstage"}
HANDS = {"delete", "commit", "amend", "revert", "undo", "resolve", "rebase-go-on"}


class History:
    """One seeded history of commands, edits and looks."""

    def __init__(self, session, seed, acts):
        self.session, self.rnd, self.acts = session, random.Random(seed), acts
        self.seed, self.count, self.branches = seed, 0, ["main", "older", "bare"]
        self.trail = []

    def git(self, *args):
        return git(self.session.path, *args, check=False).returncode == 0

    def edit(self, path):
        self.count += 1
        lines = path.read_text().splitlines() if path.exists() else list("0123456789")
        lines[self.rnd.choice([0, len(lines) // 2, -1])] = f"line {self.seed}-{self.count}"
        write(path, "\n".join(lines) + "\n")

    def resolve(self, name, *go_on):
        self.edit(self.session.note(name))
        self.git("add", "-A")
        self.git(*go_on)

    def step(self):
        rnd, name = self.rnd, self.rnd.choice(["a.md", "b.md", "k.md"])
        act = rnd.choice(rnd.choice(self.acts))
        note, branch = self.session.note(name), f"b{len(self.trail)}"
        target = {"hard": ["HEAD", "HEAD~1", "origin/main"]}.get(
            act, ["HEAD~1", "origin/main", "main"])
        git_dir = self.session.path / ".git"
        if act == "edit":
            self.edit(note)
        elif act == "delete":
            note.unlink(missing_ok=True)
        elif act in ("commit", "amend"):
            self.git("add", "-A")
            self.git("commit", "-qm", "c", *(["--amend"] if act == "amend" else []))
        elif act in ("new", "orphan"):
            if self.git("checkout", "-q", "-b" if act == "new" else "--orphan", branch):
                self.branches.append(branch)
        elif act in ("hard", "soft", "mixed"):
            self.git("reset", "-q", f"--{act}", rnd.choice(target))
        elif act == "rebase":
            if not self.git("pull", "-q", "--rebase", "origin", "main"):
                self.git("rebase", "--abort")
        elif act == "revert":
            if not self.git("revert", "--no-edit", "HEAD"):
                self.git("revert", "--abort")
        elif act == "resolve":
            if (git_dir / "MERGE_HEAD").exists():
                self.resolve(name, "commit", "-qm", "resolved")
        elif act == "rebase-go-on":
            if (git_dir / "rebase-merge").exists():
                self.resolve(name, "rebase", "--continue")
        elif act == "upstream":
            self.edit(self.session.origin / "notes" / name)
            git(self.session.origin, "commit", "-qam", "upstream")
        else:
            self.git(*{
                "undo": ("checkout", "--", f"notes/{name}"), "stash": ("stash", "-u"),
                "switch": ("checkout", "-q", rnd.choice(self.branches)),
                "pop": ("stash", "pop"), "apply": ("stash", "apply"),
                "unstage": ("reset", "-q"), "abort": ("merge", "--abort"),
                "pull": ("pull", "-q", "--no-rebase", "origin", "main"),
                "merge": ("merge", "-q", rnd.choice(self.branches)),
                "merge-quit": ("merge", "--quit"), "rebase-quit": ("rebase", "--quit"),
                "rebase-start": ("pull", "-q", "--rebase", "origin", "main"),
                "rebase-abort": ("rebase", "--abort"),
                "uncache": ("rm", "-q", "--cached", f"notes/{name}"),
                "detach": ("checkout", "-q", "--detach",
                           rnd.choice(["HEAD", "origin/older", "origin/main"]))}[act])
        self.trail.append(f"{act} {name}")
        return act, name

    def play(self):
        session, since = self.session, []
        session.look()
        for _ in range(self.rnd.randint(6, 18)):
            since.append(self.step())
            if self.rnd.random() < .35:
                continue
            before = dict(session.home.texts)
            session.look()
            self.trail.append("look")
            self.check(before, session.home.texts, since)
            since = []

    def check(self, before, after, since):
        acts, trail = {act for act, _ in since}, " | ".join(self.trail)
        detached = not self.git("symbolic-ref", "-q", "HEAD")
        lost = {path for path, text in before.items() if after.get(path) != text}
        # A pull that merges two edits of a note sends the merged text, also when it stops.
        merged = "pull" in acts and (self.session.seen.in_merge or b"Merge made by" in
                                     self.session.clone.log.read_bytes())
        if acts <= QUIET and not (detached and "hard" in acts) and not merged:
            assert not lost, f"git alone changed {lost}: {trail}"
        if not acts & HANDS:
            assert before.keys() <= after.keys(), f"deleted by no hand: {trail}"
        if acts == {"edit"} and not self.session.seen.unmerged:
            for _, name in since:
                blob = said(self.session.path, "hash-object", f"notes/{name}").strip()
                assert blob in after.values(), f"the edit of {name} isn't home: {trail}"


@pytest.mark.parametrize("acts, count", [([PLAIN], 14), ([ORDINARY], 40), ([ORDINARY, WIDE], 40)],
                         ids=["plain work", "mixed commands", "open commands"])
def test_random_histories(tmp_path, made_export, acts, count):
    """About twenty seconds of them in all, and on Windows, which starts a git many times
    slower, a tenth of them. A seed that fails here fails every time."""
    for seed in range(max(1, count // 10) if os.name == "nt" else count):
        place = tmp_path / str(seed)
        place.mkdir()
        history = History(Session(place, made_export), seed, acts)
        history.play()
        if acts == [PLAIN]:
            assert not history.session.memory.made, " | ".join(history.trail)
