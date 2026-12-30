"""What of a clone's notes goes home, against real git: what the session wrote does, and
what git put into the files doesn't. Each case is a list of steps in a clone, some of them
looks, and what home has at the end."""

from __future__ import annotations

import json
import os
import random
import re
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


#: What git says of a commit, a branch or a path that isn't there.
MISSING = re.compile(rb"unknown revision|did not match|not a commit|not a valid|invalid reference"
                     rb"|invalid upstream|bad revision|could not resolve|no such|does not exist"
                     rb"|needed a single revision|not something we can merge")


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
    run("config", "receive.denyCurrentBranch", "ignore")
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


@pytest.fixture(scope="session")
def made_shallow(made_export, tmp_path_factory):
    """The same with a shallow clone, which has the newest commit and nothing before it."""
    top = tmp_path_factory.mktemp("shallow")
    shutil.copytree(made_export / "origin", top / "origin")
    # This runs before `plain_git`, and git for Windows writes `\r\n` when told nothing.
    git(top, "clone", "-q", "-c", "core.autocrlf=false", "--depth", "1",
        (top / "origin").as_uri(), "clone")
    git(top / "clone", "remote", "set-url", "origin", "../origin")
    return top


def _make_writable(remove, path, _):
    """Windows removes none of the files git writes read-only."""
    os.chmod(path, 0o700)
    remove(path)


class Session:
    """A clone, the watcher's memory of it and what is home."""

    def __init__(self, tmp_path, made_export, *, is_shallow=False):
        self.origin, self.path = tmp_path / "origin", tmp_path / "clone"
        self.is_shallow = is_shallow
        shutil.copytree(made_export, tmp_path, dirs_exist_ok=True)
        # The copies' times aren't those the index has, and git hides no file it finds changed.
        git(self.path, "update-index", "-q", "--refresh", check=False)
        self.unreadable, self.saved = set(), None
        self.begin()

    def begin(self):
        """Watch the clone as one never seen."""
        self.clone = notesedits.Clone(self.path)
        base = notesedits.base_commit(self.clone, "refs/remotes/origin/main")
        self.memory = notesedits.Memory.first(self.clone, base)
        texts = self.clone.texts(base)
        self.home = notesedits.Home(dict(texts), texts, dict(texts))

    def lose_memory(self, held=()):
        """Forget all but what home has and, by note, the texts its branch `held`."""
        base = self.memory.base
        self.memory = notesedits.Memory.recovered(self.clone, base, None, self.home.texts)
        for note, text in held:
            self.memory.seen.setdefault(note, []).append(text)

    def look(self, *, is_saved=True):
        self.clone = notesedits.Clone(self.path)
        with pytest.MonkeyPatch.context() as patch:
            if self.unreadable:
                same = notesedits._same_file
                patch.setattr(notesedits, "_same_file", lambda path, found: same(path, found) and (
                    path.relative_to(self.path).as_posix() not in self.unreadable))
                index = notesedits._read_index
                patch.setattr(notesedits, "_read_index", lambda clone: (
                    {**dict.fromkeys(self.unreadable, ("H", "")), **index(clone)[0]},
                    index(clone)[1]))
            self.seen = notesedits.read_look(self.clone, self.memory, self.home.texts)
        memory, self.by_log = notesedits.judge(self.clone, self.seen, self.memory, self.home)
        # What is remembered goes through the state file.
        self.memory = notesedits.Memory(**json.loads(json.dumps(memory.__dict__)))
        if is_saved:
            self.save()

    def save(self):
        """Put home on the watcher's own branch in the clone, as each pass does: one commit
        with no parent and home's texts, made by one git process."""
        ref, home = f"refs/heads/{notesedits.BRANCH_PREFIX}own", dict(self.home.texts)
        if home == self.saved:
            return
        lines = [f"commit {ref}", "committer a <a@example.invalid> now", "data 5", "saved",
                 "deleteall"]
        for path, text in home.items():
            quoted = path.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            lines.append(f'M 100644 {text} "{quoted}"')
        subprocess.run(["git", "fast-import", "--quiet", "--force", "--date-format=now"],
                       cwd=self.path, check=True, capture_output=True,
                       input="".join(f"{line}\n" for line in lines).encode())
        self.saved = home

    def note(self, name):
        return self.path / "notes" / name

    def text(self, blob):
        return self.texts([blob])[blob]

    def texts(self, blobs):
        """Each blob's bytes, read by one git process."""
        ran = subprocess.run(["git", "cat-file", "--batch"], cwd=self.path, check=True,
                             capture_output=True, input="".join(f"{blob}\n" for blob in blobs).encode())
        out, at = {}, 0
        for blob in blobs:
            head_end = ran.stdout.index(b"\n", at)
            size = int(ran.stdout[at:head_end].split()[2])
            out[blob] = ran.stdout[head_end + 1:head_end + 1 + size]
            at = head_end + 2 + size
        return out

    def upstream(self, **notes):
        for name, (last, first) in notes.items():
            write(self.origin / "notes" / f"{name}.md", body(last, first))
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-qm", "upstream")

    def run(self, steps):
        """Take each step: a dict says what home has by then, `git` runs in the clone, and the
        other words are the session's hand or someone else's."""
        for step in steps:
            if isinstance(step, dict):
                assert self.at_home() == expected(step)
                continue
            word, *rest = shlex.split(step.replace("{origin}", self.origin.as_uri()))
            if word == "look":
                self.look()
            elif word == "write":
                write(self.note(rest[0]), body(*rest[1:]))
            elif word == "elsewhere":
                write(self.path.parent / rest[0], body(*rest[1:]))
            elif word == "put":
                write(self.path / rest[0], rest[1] + "\n")
            elif word == "delete":
                self.note(rest[0]).unlink()
            elif word == "remove":
                shutil.rmtree(self.path / rest[0], onexc=_make_writable)
            elif word == "move":
                shutil.move(self.path / rest[0], self.path / rest[1])
            elif word == "link":
                (self.path / rest[0]).symlink_to(rest[1], target_is_directory=True)
            elif word == "touch":
                os.utime(self.note(rest[0]), (time.time() + 9,) * 2)
            elif word == "unreadable":
                self.unreadable = {f"notes/{name}" for name in rest}
            elif word == "clone":
                shutil.rmtree(self.path, onexc=_make_writable)
                depth = ("--depth", "1") if self.is_shallow else ()
                git(self.path.parent, "clone", "-q", *depth, *rest,
                    self.origin.as_uri() if depth else "origin", "clone")
                if git(self.path, "rev-parse", "-q", "--verify", "origin/main",
                       check=False).returncode:
                    pytest.skip("a shallow clone of another branch doesn't have origin's main")
                self.begin()
            elif word == "upstream":
                self.upstream(**{name: tuple(text.split("/")) if "/" in text else (text, "1")
                                 for name, text in (one.split("=") for one in rest)})
            else:
                assert word in ("git", "yes")
                self.git(rest, answer=b"y\n" * 9 if word == "yes" else None)

    def git(self, args, answer):
        """git in the clone, which may refuse; `> FILE` keeps what it prints."""
        *args, sign, name = args if ">" in args else (*args, "", "")
        args = [one for arg in args for one in (
            sorted(path.as_posix() for path in self.path.parent.glob(arg.removeprefix("../")))
            if "*" in arg else [arg])]
        ran = subprocess.run(["git", *args], cwd=self.path, capture_output=True, input=answer)
        if self.is_shallow and ran.returncode and MISSING.search(ran.stderr):
            pytest.skip(f"a shallow clone doesn't have what `git {' '.join(args)}` reaches for")
        if sign:
            (self.path / name).write_bytes(ran.stdout)

    def at_home(self):
        """What home has, by the last line of each text; `first/last` when the first line
        was changed as well."""
        out, texts = {}, self.texts(list(self.home.texts.values()))
        for path, blob in self.home.texts.items():
            lines = texts[blob].decode().split("\n")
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
OLDER_POP = "git stash pop stash@{1}"
HOME_EDIT = [MINE, "look", COMMIT, "look"]
#: A new note and the settled clash, staged where a rebase has stopped, and home with both
#: kept beside what stood before the rebase.
KEPT_ON = [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look", "write a.md both",
           "write n.md new", "git add -A"]
RESCUED = {"a.md": "mine", "a.copy-2.md": "both", "n.md": "new"}
KEEP, ABORT = ["git branch backup", "look"], "git rebase --abort"
#: Two commits of one note and one of another, a rebase that stops at the first one, and that
#: one settled; git's own next step is then made on top of it.
NEXT_OVER = ["write a.md newa m1", COMMIT, "write a.md m2 m1", COMMIT, "write b.md minb", COMMIT,
             "look", "upstream a=newa/u1", "upstream b=ub", "git fetch -q"]
SETTLE_FIRST = ["look", "write a.md newa both", "write n.md new", "git add -A"]
NEXT_KEPT = {"a.md": "m1/m2", "a.copy-2.md": "both/m2", "n.md": "new", "b.md": "minb"}
#: Two texts of a note, both committed, then a rebase stopped at another note and settled.
OLDER_THERE = ["write k.md one", COMMIT, "look", "git branch one", "write k.md two", COMMIT, "look",
               "git branch two", MINE, COMMIT, "look", "upstream a=ua", REBASE, "look",
               "write a.md both", "git add -A"]
#: A note home has a committed edit of, a rebase stopped at another one and settled, and the
#: first written anew on a branch that a checkout left the rebase for.
LEFT = ["write k.md mk", COMMIT, "look", *KEPT_ON, "git commit -qm s", "look", TO_BARE, "look",
        "write k.md fresh there", "look"]
THERE, BACK = ["git add -A", "git commit -qm t", "look"], "git checkout -q -"
BOTH_KEPT = {"a.md": "mine", "k.md": "mk", "k.copy-2.md": "there/fresh"}
#: Two notes home has, and a change of origin's to each, in a commit of its own.
TWO_CLASHES = ["upstream a=ua", "upstream b=ub", "git fetch -q", MINE, "write b.md minb",
               COMMIT, "look"]
#: What stands in the files, committed on a branch of its own, and main again.
ON_TOPIC = ["git checkout -q -b topic", COMMIT, "look", TO_MAIN, "look"]
#: A helper's edit of the same note, put on the one stash from a work tree of its own.
HELPERS_STASH = ["git worktree add -q --detach ../w", "elsewhere w/notes/a.md helper",
                 "git -C ../w stash"]
#: Two notes home has, each from a commit of its own, and the second's clash settled.
TWO_HOME = [MINE, COMMIT, "write b.md minb", COMMIT, "look"]
SETTLED = ["write b.md minb", "git add -A", "git rebase --continue"]

#: A commit of the session's, an open edit home has, and origin's change of the same note.
ACROSS = ["write b.md mb", COMMIT, "look", MINE, "look", "upstream a=newa/up"]
#: Three commits whose rebase stops at the first, and again at the last.
TWO_STOPS = ["write b.md mb", COMMIT, "write a.md ma", COMMIT, "write k.md mk", COMMIT, "look",
             "upstream a=newa/up b=ub k=uk", REBASE, "look"]
AMEND = "git commit -qa --amend --no-edit"
SETTLE_B = ["write b.md mb", "git add -A", "git commit -qm s"]
SKIP, GO_ON = "git rebase --skip", "git rebase --continue"
#: Commits of two notes, and origin's change of the first.
TWO_NOTES = ["write a.md ma", COMMIT, "look", "write k.md mk", COMMIT, "look",
             "upstream a=newa/up", "git fetch -q"]
#: Two fixups of a note, the second with another note's change that clashes.
CLASHING_FIXUP = ["write a.md m1", "git commit -qam one", "look", "write a.md m2",
                  "git commit -qam 'fixup! one'", "look", "write a.md m3", "write k.md mk",
                  "git commit -qam 'fixup! one'", "look", "upstream a=newa/up k=uk",
                  "git fetch -q", "git rebase -q -i --autosquash origin/main", "look"]
#: Commits of a note and then of another, both of which clash with origin's; the second one
#: changes the first note too.
CLASHING_NOTES = ["write a.md m1", COMMIT, "write a.md m1 f", "write b.md mb", COMMIT, "look",
                  "upstream a=ua b=ub", "git fetch -q"]
#: The same two on a branch of their own, to be picked in a row.
PICKS = ["upstream a=ua b=ub", "look", "git fetch -q", "git checkout -q -b f origin/main~1",
         "write a.md m1", COMMIT, "write a.md m1 f", "write b.md mb", COMMIT, "look", TO_MAIN,
         MERGE, "look", "git cherry-pick f~1 f", "look", "write a.md mine x", "look"]


def rebase_list(change):
    """A rebase whose list of steps `change`, a sed command, rewrites."""
    return f"git -c 'sequence.editor=sed -i.bak \"{change}\"' rebase -q -i origin/main"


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
          "git rm -q notes/n.md", "git commit -qm d", TO_MAIN], {"n.md": "mine"}),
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
         {"a.md": "later", "b.md": "one"}),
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
         {"a.md": "again"}),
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


#: What git's commands and the session's hand do to home, one after the other.
CASES = [
    case("ignored",
         ["write n.md fresh", "look", "put .gitignore notes/n.md"], {"n.md": "fresh"}),
    case("ignored, committed",
         ["write n.md fresh", "look", "put .gitignore notes/n.md", "git add .gitignore",
          "git commit -qm i"], {"n.md": "fresh"}),
    case("a folder ignores itself",
         ["write w/n.md fresh", "look", "put notes/w/.gitignore *"], {"w/n.md": "fresh"}),
    case("rm --cached, ignored, committed",
         ["write n.md fresh", "git add -A", "git commit -qm c", "look",
          "git rm -q --cached notes/n.md", "put .gitignore notes/n.md",
          "git add .gitignore", "git commit -qm i"], {"n.md": "fresh"}),
    case("assume-unchanged",
         ["write a.md mine", "look", "git update-index --assume-unchanged notes/a.md"],
         {"a.md": "mine"}),
    case("skip-worktree",
         ["write a.md mine", "look", "git update-index --skip-worktree notes/a.md"],
         {"a.md": "mine"}),
    case("a repo in the folder",
         ["write s/n.md fresh", "look", "git init -q notes/s"], {"s/n.md": "fresh"}),
    case("the folder moved and linked",
         ["write s/n.md fresh", "look", "move notes/s ../s", "link notes/s ../../s"],
         {"s/n.md": "fresh"}),
    case("an ignored note edited, then deleted",
         ["write n.md fresh", "look", "put .gitignore notes/n.md", "look",
          "write n.md later", "look", {"n.md": "later"}, "delete n.md"]),
    case("assume-unchanged, then edited, then deleted",
         ["git update-index --assume-unchanged notes/a.md", "write a.md mine", "look",
          {"a.md": "mine"}, "delete a.md"], {"a.md": None}),
    case("a helper's note, merge",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git merge -q helper",
          "git worktree remove --force ../w"], {"n.md": "fresh"}),
    case("a helper's note, true merge",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h",
          "git merge -q --no-ff helper", "git worktree remove --force ../w"],
         {"n.md": "fresh"}),
    case("a helper's note, rebase",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git rebase -q helper",
          "git worktree remove --force ../w"], {"n.md": "fresh"}),
    case("a helper's note, switch",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git worktree remove ../w",
          "git switch -q helper", "git worktree remove --force ../w"], {"n.md": "fresh"}),
    case("a helper's note, cherry-pick",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git cherry-pick helper",
          "git worktree remove --force ../w"], {"n.md": "fresh"}),
    case("a helper's note, squash, uncommitted",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h",
          "git merge -q --squash helper", "git worktree remove --force ../w"],
         {"n.md": "fresh"}),
    case("a helper's note, merged and pushed",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md fresh",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git merge -q helper",
          "git push -q origin HEAD:refs/heads/x", "git worktree remove --force ../w"],
         {"n.md": "fresh"}),
    case("a helper's last text",
         ["look", "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md first",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git merge -q helper",
          "look", {"n.md": "first"}, "elsewhere w/notes/n.md last",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git merge -q helper",
          "git worktree remove --force ../w"], {"n.md": "last"}),
    case("a second clone, pulled",
         ["look", "git clone -q . ../t2", "elsewhere t2/notes/n.md fresh",
          "git -C ../t2 add -A", "git -C ../t2 commit -qm t", "git pull -q ../t2 main",
          "remove ../t2"], {"n.md": "fresh"}),
    case("a helper's edit merged with one of ours",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git worktree add -q ../w -b helper", "elsewhere w/notes/b.md H",
          "git -C ../w add -A", "git -C ../w commit -qm h", "write b.md newb top",
          "git add -A", "git commit -qm c", "git merge -q helper",
          "git worktree remove --force ../w"], {"a.md": "mine", "b.md": "top/H"}),
    case("rebase origin/main feature",
         ["git checkout -qb feature", "write a.md mine", "git add -A",
          "git commit -qm c", "look", "git checkout -qb next", "write a.md later",
          "git add -A", "git commit -qm c", "look", "upstream b=u", "git fetch -q",
          "git rebase -q origin/main feature", "look", {"a.md": "later"},
          "git checkout -q next"], {"a.md": "later"}),
    case("rebase --onto",
         ["git checkout -qb feature", "write a.md mine", "git add -A",
          "git commit -qm c", "look", "git checkout -qb next", "write a.md later",
          "git add -A", "git commit -qm c", "look", "upstream b=u", "git fetch -q",
          "git rebase -q --onto origin/main main feature"], {"a.md": "later"}),
    case("rebase --onto, with a merged text",
         ["git checkout -qb feature", "write a.md mine", "git add -A",
          "git commit -qm c", "look", "git checkout -qb next", "write a.md later",
          "git add -A", "git commit -qm c", "look", "upstream b=u", "git fetch -q",
          "upstream a=newa/top", "git fetch -q", "git rebase -q origin/main feature"],
         {"a.md": "later", "a.copy-2.md": "top/mine"}),
    case("reset --hard to a newer main, revert",
         ["git checkout -q -B main origin/older", "look",
          "git reset -q --hard origin/main", "look", "git revert --no-edit HEAD"],
         {"a.md": "olda", "b.md": "oldb", "k.md": "oldk"}),
    case("checkout an old text, commit",
         ["git checkout -q -B main origin/older", "look",
          "git reset -q --hard origin/main", "look",
          "git checkout HEAD~1 -- notes/a.md", "git commit -qm o"], {"a.md": "olda"}),
    case("commit, soft reset, edit, edit back, commit",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git reset -q --soft HEAD~1", "look", "write a.md later", "look",
          {"a.md": "later"}, "write a.md mine", "look", {"a.md": "mine"}, "git add -A",
          "git commit -qm c"], {"a.md": "mine"}),
    case("pull --autostash stops",
         ["write a.md mine", "write b.md minb", "git add -A", "git commit -qm c",
          "look", "upstream b=theirs", "write a.md later", "look",
          "git pull -q --no-rebase --autostash", "look",
          {"a.md": "later", "b.md": "minb"}, "write b.md both", "look",
          "git commit -qam m"], {"a.md": "later", "b.md": "both"}),
    case("rebase --autostash stops",
         ["write a.md mine", "write b.md minb", "git add -A", "git commit -qm c",
          "look", "upstream b=theirs", "write a.md later", "look",
          "git pull -q --rebase --autostash", "look", {"a.md": "later", "b.md": "minb"},
          "write b.md both", "git add -A", "git rebase --continue"],
         {"a.md": "later", "b.md": "both"}),
    case("rebase --autostash stops, aborted",
         ["write a.md mine", "write b.md minb", "git add -A", "git commit -qm c",
          "look", "upstream b=theirs", "write a.md later", "look",
          "git pull -q --no-rebase --autostash", "look", "git merge --abort"],
         {"a.md": "later", "b.md": "minb"}),
    case("the edit is merged when it comes back",
         ["write a.md mine", "write b.md minb", "git add -A", "git commit -qm c",
          "look", "upstream b=theirs", "write a.md later", "look",
          "upstream a=newa/top", "git pull -q --no-rebase --autostash", "look",
          "write b.md both", "git commit -qam m"], {"a.md": "top/later", "b.md": "both"}),
    case("pull by URL, merged",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "upstream a=newa/top", "git pull -q --no-rebase {origin} main"],
         {"a.md": "top/mine"}),
    case("pull --rebase by URL",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "upstream a=newa/top", "git pull -q --rebase {origin} main"], {"a.md": "top/mine"}),
    case("a refspec",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "upstream a=newa/top",
          "git pull -q --no-rebase origin main:refs/remotes/origin/main"],
         {"a.md": "top/mine"}),
    case("am stops, aborted",
         ["write a.md mine", "git add -A", "git commit -qm c",
          "git format-patch -q -1 --stdout > ../1.patch", "look", "write k.md K",
          "git add -A", "git commit -qm c",
          "git format-patch -q -1 --stdout > ../2.patch",
          "git reset -q --hard origin/main", "write k.md other", "git add -A",
          "git commit -qm c", "look", "git am ../1.patch ../2.patch", "look",
          "git am --abort"], {"a.md": "mine", "k.md": "K", "k.copy-2.md": "other"}),
    case("revert -n",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert -n HEAD"]),
    case("revert -n, then committed",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert -n HEAD", "look", "git commit -qm r"]),
    case("revert -n brings a note back",
         ["git rm -q notes/a.md", "git commit -qm d", "look", {"a.md": None},
          "git revert -n HEAD"]),
    case("revert stops, aborted",
         ["write a.md mine", "write b.md B1", "git add -A", "git commit -qm c",
          "write b.md B2", "git add -A", "git commit -qm c", "look",
          "git revert HEAD~1", "look", "git revert --abort"], {"a.md": "mine", "b.md": "B2"}),
    case("stash, pull, pop with looks",
         ["write a.md mine", "look", "upstream a=newa/top", "git stash", "look",
          {"a.md": "mine"}, "git pull -q", "look", {"a.md": "mine"}, "git stash pop",
          "look", {"a.md": "top/mine"}, "write a.md later top"], {"a.md": "top/later"}),
    case("in one look",
         ["write a.md mine", "look", "upstream a=newa/top", "git stash", "git pull -q",
          "git stash pop"], {"a.md": "top/mine"}),
    case("stash and pull, then pop",
         ["write a.md mine", "look", "upstream a=newa/top", "git stash", "git pull -q",
          "look", "git stash pop"], {"a.md": "top/mine"}),
    case("stash, then pull and pop",
         ["write a.md mine", "look", "upstream a=newa/top", "git stash", "look",
          "git pull -q", "git stash pop"], {"a.md": "top/mine"}),
    case("soft reset to the pushed state, edited, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git reset -q --soft origin/main", "write a.md later", "git add -A",
          "git commit -qm c"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("reset --hard twice: the second leaves nothing but its line",
         ["write a.md mine", "look", "git reset -q --hard", "look", {"a.md": "mine"},
          "write a.md later", "look", "git reset -q --hard"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("commit and push in one look",
         ["write a.md mine", "git add -A", "git commit -qm c",
          "git push -q origin HEAD:refs/heads/x"], {"a.md": "mine"}),
    case("commit and push to the default branch in one look",
         ["write a.md mine", "git add -A", "git commit -qm c",
          "git push -q origin HEAD:main"], {"a.md": "mine"}),
    case("commit and push to the default branch in one look, main moved on and pulled",
         ["write a.md mine", "git add -A", "git commit -qm c",
          "git push -q origin HEAD:main", "git -C ../origin reset -q --hard",
          "upstream b=u", "git pull -q"]),
    case("a clone made on another branch, which is then the base",
         ["clone -b older"], {"a.md": "olda", "b.md": "oldb", "k.md": "oldk"}),
    case("a clone made on a branch without notes",
         ["clone -b bare", "look", "write n.md fresh"], {"n.md": "fresh"}),
    case("orphan, commit, renamed to main, one look",
         ["git switch -q --orphan t", "put x x", "git add x", "git commit -qm x",
          "git branch -M main"]),
    case("delete on a new branch, one look",
         ["git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d"], {"a.md": None}),
    case("hidden by a sparse checkout, moved, shown",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git sparse-checkout set --no-cone nothing", "look", "git checkout -q older",
          "look", "git sparse-checkout disable"], {"a.md": "mine"}),
    case("merge stopped, aborted, made again",
         ["write a.md mine", "write b.md minb", "git add -A", "git commit -qm c",
          "look", "upstream a=theirs", "git -C ../origin reset -q --soft HEAD~1",
          "upstream b=newb/top", "git pull -q --no-rebase", "look", "write a.md both",
          "look", "git merge --abort", "look", {"a.md": "mine", "b.md": "minb"},
          "git pull -q --no-rebase", "write a.md both", "git commit -qam m"],
         {"a.md": "both", "b.md": "top/minb"}),
    case("a file the look couldn't read, moved by git",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "unreadable a.md", "git checkout -q older", "look", "unreadable"], {"a.md": "mine"}),
    case("two stashes, the lower one popped",
         ["write a.md mine", "look", "git stash", "write b.md B", "look", "git stash",
          "look", "upstream a=newa/top", "git pull -q", "look",
          "git stash pop stash@{1}"], {"a.md": "top/mine", "b.md": "B"}),
    case("stashed away, another edit",
         ["write a.md mine", "look", "git stash", "look", "write a.md later"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("stash another edit while one is stashed, edit again",
         ["write a.md mine", "look", "git stash", "look", "write a.md later", "look",
          "git stash", "write a.md last"],
         {"a.md": "mine", "a.copy-2.md": "later", "a.copy-3.md": "last"}),
    case("detached, reset --hard",
         ["git checkout -q --detach", "write a.md mine", "look", "git reset -q --hard",
          "look", {"a.md": "mine"}, "write a.md later", "look", "git reset -q --hard"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("an edit reset away on a detached head left in the same look",
         ["git checkout -q --detach", "look", "write a.md mine", "look",
          "git reset -q --hard", "git checkout -q -"], {"a.md": "mine"}),
    case("an edit reset away on a head detached and left in one look",
         ["write a.md mine", "look", "git checkout -q --detach", "git reset -q --hard",
          "git checkout -q -"], {"a.md": "mine"}),
    case("an edit reset away on a detached head left for a new branch",
         ["git checkout -q --detach", "look", "write a.md mine", "look",
          "git reset -q --hard", "git checkout -q -b topic"], {"a.md": "mine"}),
    case("a staged new note reset away on a detached head left in the same look",
         ["git checkout -q --detach", "look", "write n.md fresh", "git add -A", "look",
          "git reset -q --hard", "git checkout -q -"], {"n.md": "fresh"}),
    case("an edit undone by hand and a new branch in one look",
         ["write a.md mine", "look", "git checkout -q -- notes/a.md",
          "git checkout -q -b topic"]),
    case("a deletion on a detached head left in the same look",
         ["git checkout -q --detach", "look", "delete a.md", "git checkout -q -"],
         {"a.md": None}),
    case("a deletion reset away on a detached head left in the same look",
         ["git checkout -q --detach", "look", "delete a.md", "look", {"a.md": None},
          "git reset -q --hard", "git checkout -q -"]),
    case("a text written again in the look of another note's stash, then reset away",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "look", "git checkout -q -- notes/a.md", "look", {"a.md": "first"},
          "write b.md mine", "git stash push -q -- notes/b.md", "write a.md later", "look",
          {"a.md": "later"}, "git reset -q --hard"], {"a.md": "later"}),
    case("an edit popped and stashed again, then another edit, in one look",
         ["write a.md mine", "look", "git stash", "look", "git stash pop",
          "git stash push -q -m again", "write a.md later"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("an edit popped and edited on in one look",
         ["write a.md mine", "look", "git stash", "look", "git stash pop",
          "write a.md later"], {"a.md": "later"}),
    case("an untracked note deleted by hand, then another stashed and popped",
         ["write n.md fresh", "look", "delete n.md", "look", {}, "write m.md mine",
          "git stash -q -u", "look", "git stash pop"], {"m.md": "mine"}),
    case("a deletion stashed, then the older branch's note deleted by hand",
         ["delete a.md", "look", {"a.md": None}, "git stash", "look", {},
          "git checkout -q older", "look", {}, "delete a.md"]),
    case("an older text stashed, then an edit on the older branch undone",
         ["git checkout origin/older -- notes/a.md", "look", {"a.md": "olda"}, "git stash",
          "look", {}, "git checkout -q older", "look", {}, "write a.md mine", "look",
          "git checkout -q -- notes/a.md"], {"a.copy-2.md": "mine"}),
    case("a deletion stashed, popped on a new branch",
         ["delete a.md", "look", "git stash", "look", {}, "git checkout -q -b topic", "look",
          "git stash pop"], {"a.md": None}),
    *(case(f"a deletion stashed, its note's commit undone by a soft reset, then {then}",
           ["write n.md fresh", "git add -A", COMMIT, "look", "delete n.md", "look", {},
            "git stash", "look",
            {"n.md": "fresh"}, "git reset -q --soft HEAD~1", "look", then], want)
      for then, want in ((HARD, {"n.md": "fresh"}),
                         ("git stash push -q -- notes/n.md", {"n.md": "fresh"}),
                         ("git stash pop", {}))),
    case("an older text stashed, the newer one's commit undone by a soft and a hard reset",
         ["write a.md first", COMMIT, "look", "git checkout -q HEAD~1 -- notes/a.md", "look", {},
          "git stash", "look", {"a.md": "first"}, "git reset -q --soft HEAD~1", "look", HARD],
         {"a.md": "first"}),
    case("deleted on a branch, then main reset to origin's in one look, and back",
         ["git checkout -qb x", "look", "git rm -q notes/a.md", "git commit -qm d", "look",
          {"a.md": None}, "git checkout -q main", "git reset -q --hard origin/main", "look",
          {"a.md": None}, "git checkout -q x"], {"a.md": None}),
    case("deleted, another note stashed on the way to an older branch, popped on the way back",
         ["git rm -q notes/a.md", "git commit -qm d", "look", "write b.md mine", "look",
          "git stash", "git checkout -q older", "look", {"a.md": None, "b.md": "mine"},
          "git checkout -q main", "git stash pop"], {"a.md": None, "b.md": "mine"}),
    case("an older text committed on a branch, then main reset to origin's in one look",
         ["git checkout -qb x", "look", "git checkout origin/older -- notes/a.md",
          "git commit -qm o", "look", {"a.md": "olda"}, "git checkout -q main",
          "git reset -q --hard origin/main"], {"a.md": "olda"}),
    case("deleted, a look, committed, then main reset to origin's in one look",
         ["git checkout -qb x", "delete a.md", "look", {"a.md": None}, "git commit -qam d",
          "git checkout -q main", "git reset -q --hard origin/main"], {"a.md": None}),
    case("deleted but not committed, reset away on the way to a new branch",
         ["delete a.md", "look", {"a.md": None}, "git reset -q --hard",
          "git checkout -qb x"]),
    case("a deletion pushed, then reset away here",
         ["git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d",
          "git push -q origin x", "look", {"a.md": None}, "git reset -q --hard HEAD~1"]),
    case("deleted on a branch, the commit amended and the branch left in one look, and back",
         ["git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d", "look",
          {"a.md": None}, "git commit -q --amend -m better", TO_MAIN, f"{HARD} origin/main",
          "look", {"a.md": None}, "git checkout -q x"], {"a.md": None}),
    case("deleted on a branch, rebased and left in one look, and back",
         ["upstream b=u", "git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d",
          "look", {"a.md": None}, "git fetch -q", "git rebase -q origin/main", TO_MAIN,
          f"{HARD} origin/main", "look", {"a.md": None}, "git checkout -q x"],
         {"a.md": None}),
    case("an older text committed, amended, another note stashed on the way out",
         ["git checkout -qb x", "git checkout origin/older -- notes/a.md", "git commit -qm o",
          "look", {"a.md": "olda"}, "write b.md mine", "look",
          "git commit -q --amend -m better", "git stash -q", TO_MAIN],
         {"a.md": "olda", "b.md": "mine"}),
    case("deleted, another note stashed, pulled with a rebase, left and popped in one look",
         ["upstream b=u", "git checkout -qb x", "git branch -q -u origin/main",
          "git rm -q notes/a.md", "git commit -qm d", "look", {"a.md": None},
          "write b.md mine", "look", "git stash -q", "git pull -q --rebase", TO_MAIN,
          "git stash pop -q"], {"a.md": None, "b.md": "mine"}),
    case("deleted, a look, committed, rebased and left in one look",
         ["upstream b=u", "git checkout -qb x", "delete a.md", "look", {"a.md": None},
          "git commit -qam d", "git fetch -q", "git rebase -q origin/main", TO_MAIN,
          f"{HARD} origin/main"], {"a.md": None}),
    case("a deletion reverted on its branch, which is left in the same look",
         ["git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d", "look",
          {"a.md": None}, "git revert --no-edit HEAD", TO_MAIN, f"{HARD} origin/main"]),
    case("deleted on a branch that is renamed and left in one look",
         ["git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d", "look",
          {"a.md": None}, "git branch -m y", TO_MAIN, f"{HARD} origin/main"], {"a.md": None}),
    case("a deletion picked onto another branch, its own removed, in one look",
         ["git checkout -qb x", "git rm -q notes/a.md", "git commit -qm d", "look",
          {"a.md": None}, "git checkout -q -b topic origin/main", "git cherry-pick x",
          "git branch -qD x", TO_MAIN, f"{HARD} origin/main"], {"a.md": None}),
    case("an older text not committed, stashed, while another branch has it from origin",
         ["git branch -q old origin/older", "write a.md olda", "look", {"a.md": "olda"},
          "git stash -q", "git checkout -qb topic"]),
    case("a commit reset away inside a rebase its branch still has, then aborted",
         ["write a.md mine", "git commit -qam c", "look", "write a.md olda",
          "git commit -qam o", "look", {"a.md": "olda"}, "git rebase --exec false HEAD~1", "look",
          "git reset -q --hard HEAD~1", "look", {"a.md": "olda"}, "git rebase --abort"],
         {"a.md": "olda"}),
    case("a deletion on the branch a rebase moves, which stops with an autostash",
         ["git checkout -qb x", "write b.md mine", COMMIT, "git rm -q notes/a.md",
          "git commit -qm d", "look", {"a.md": None, "b.md": "mine"}, "upstream b=u",
          "write k.md more", f"{REBASE} --autostash"], {"a.md": None, "b.md": "mine"}),
    *(case(f"an older text folded in by an amend, the branch left with {name}",
           ["git checkout -qb x", "write a.md first", COMMIT, "write a.md later",
            "write b.md mine", COMMIT, "look", {"a.md": "later", "b.md": "mine"},
            "write a.md first", "git commit -qa --amend --no-edit", "look",
            {"a.md": "first", "b.md": "mine"}, "write k.md more", *leave],
           {"a.md": "first", "b.md": "mine", **want})
      for name, leave, want in (
          ("a stash", ["git stash -q", TO_MAIN, "git checkout -qb y", "git stash pop -q"],
           {"k.md": "more"}),
          ("a reset", [TO_MAIN, HARD], {}),
          ("a reset and renamed", ["git branch -m y", TO_MAIN, HARD], {}))),
    *(case(f"an edit discarded by hand, then brought back by {name}, {where}",
           [*other, *steps, "write a.md later"], {"a.md": "later"})
      for where, other in (("on a new branch", ["git checkout -qb x"]),
                           ("beside a backup branch", ["git branch backup"]))
      for name, steps in (
          ("a pop", [MINE, "look", STASH, "look", "git stash apply", "look",
                     "git restore notes/a.md", "look", {}, POP, "look", {"a.md": "mine"}]),
          ("a reset", ["git checkout -qb z", MINE, COMMIT, "git checkout -q -", "look", MINE,
                       "look", "git restore notes/a.md", "look", {}, f"{HARD} z", "look",
                       {"a.md": "mine"}]))),
    case("a new note's commit taken back softly, the note removed, the commit brought back",
         ["git checkout -qb x", "write n.md fresh", "git add -A", COMMIT, "look",
          "git reset -q --soft HEAD~1", "look", "git rm -qf notes/n.md", "look", {},
          "git reset -q --hard HEAD@{1}"], {"n.md": "fresh"}),
    case("an edit undone by hand to the branch's own text, then the branch left with a reset",
         ["git checkout -qb x", "write a.md first", COMMIT, "look", "write a.md later", "look",
          {"a.md": "later"}, "git checkout -q -- notes/a.md", "look", {"a.md": "first"},
          TO_MAIN, HARD], {"a.md": "first"}),
    case("an older text main has too, brought back by a revert that is reset away",
         ["write a.md first", COMMIT, "look", "git checkout -qb x", "write a.md later", COMMIT,
          "look", {"a.md": "later"}, "git revert --no-edit HEAD", "look", {"a.md": "first"},
          f"{HARD} HEAD~1"], {"a.md": "later"}),
    case("an older text checked out from main by its path, then stashed",
         ["write a.md first", COMMIT, "look", "git checkout -qb x", "write a.md later", COMMIT,
          "look", "git checkout -q main -- notes/a.md", "look", {"a.md": "first"}, STASH],
         {"a.md": "later"}),
    case("a revert reset away while a merged branch still has the older text",
         ["git checkout -qb x", "write a.md first", COMMIT, "look", TO_MAIN, "git merge -q x",
          "write a.md later", COMMIT, "look", "git revert --no-edit HEAD", "look",
          {"a.md": "first"}, f"{HARD} HEAD~1"], {"a.md": "later"}),
    case("a deletion reset away while a branch never had the note",
         ["git branch old", "write n.md fresh", "git add -A", COMMIT, "look",
          "git rm -q notes/n.md", "git commit -qm d", "look", {}, f"{HARD} HEAD~1"],
         {"n.md": "fresh"}),
    case("a deletion pushed, more pulled, then the branch left with a stash in one look",
         ["git branch -q old origin/older", "git rm -q notes/k.md", "git commit -qm d",
          "git push -q origin HEAD:x", "git fetch -q", "git push -q origin main", "look",
          {"k.md": None}, "git -C ../origin reset -q --hard", "upstream b=u", MERGE, "look",
          MINE, STASH, "git checkout -q old"], {"k.md": None}),
    case("a deletion committed, reverted without a commit and aborted",
         ["git rm -q notes/k.md", "git commit -qm d", "look", {"k.md": None},
          "git revert -n HEAD", "look", {}, "git revert --abort"], {"k.md": None}),
    case("detached, a deletion, committed",
         ["git checkout -q --detach", "git rm -q notes/a.md", "git commit -qm d"],
         {"a.md": None}),
    case("git mv",
         ["git mv notes/a.md notes/z.md"], {"a.md": None, "z.md": "newa"}),
    case("mv, committed, then away",
         ["git checkout -qb x", "git mv notes/a.md notes/z.md", "git commit -qm mv",
          "look", "git checkout -q main"], {"a.md": None, "z.md": "newa"}),
    case("a squash merge of a newer main that deleted a note",
         ["git -C ../origin rm -q notes/k.md", "git -C ../origin commit -qm d",
          "git fetch -q", "git merge -q --squash origin/main"]),
    case("cherry-pick -n of main's change",
         ["write a.md mine", "git add -A", "git commit -qm c", "look", "upstream b=u",
          "git fetch -q", "git cherry-pick -n origin/main"], {"a.md": "mine", "b.md": "u"}),
    case("amend",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git commit -qa --amend -m c2"], {"a.md": "later"}),
    case("edit, commit, edit back, one look",
         ["write a.md mine", "look", "write a.md later", "git add -A",
          "git commit -qm c", "write a.md mine"], {"a.md": "mine"}),
    case("write, commit, delete, one look",
         ["write n.md fresh", "look", "write n.md x", "git add -A", "git commit -qm c",
          "delete n.md"]),
    case("pull of a text built on ours, then an edit",
         ["write a.md mine", "git add -A", "git commit -qm c",
          "git push -q origin HEAD:main", "git -C ../origin reset -q --hard", "look",
          "upstream a=mine/top", "git pull -q", "look", "write a.md later top"],
         {"a.md": "top/later"}),
    *(case(f"a rebase stops after a step that merged a note, {name}",
           [*TWO_HOME, "upstream a=newa/up", "upstream b=theirs", REBASE, "look",
            {"a.md": "up/mine", "b.md": "minb"}, *then], {"a.md": "up/mine", "b.md": "minb", **want})
      for name, then, want in (
          ("then edited", [*SETTLED, "look", "write a.md after up"], {"a.md": "up/after"}),
          ("then deleted", [*SETTLED, "look", "git rm -q notes/a.md", "git commit -qm d"],
           {"a.md": None}),
          ("aborted", ["git rebase --abort"], {"a.md": "mine"}),
          ("quit", ["git rebase --quit"], {}))),
    case("a rebase stops, another note edited, edited on and continued in one look",
         [*TWO_HOME, "upstream b=theirs", REBASE, "look", "write a.md half", "look",
          {"a.md": "half", "b.md": "minb"}, "write a.md whole", *SETTLED],
         {"a.md": "whole", "b.md": "minb"}),
    *(case(f"a clash settled, settled better and {name} in one look",
           [*TWO_HOME, "upstream b=theirs", REBASE, "look", "write b.md both", "look",
            {"a.md": "mine", "b.md": "both"}, "write b.md better", "git add -A", *then],
           {"a.md": "mine", "b.md": "better"})
      for name, then in (("continued", ["git rebase --continue"]),
                         ("committed", ["git commit -qm s", "git rebase --continue"]))),
    case("a clash settled better and continued in one look, then the next commit stops",
         [*TWO_HOME, "upstream a=theirs", "upstream b=theirs", REBASE, "look",
          "write a.md both", "look", {"a.md": "both", "b.md": "minb"}, "write a.md better",
          "git add -A", "git rebase --continue", "look", {"a.md": "better", "b.md": "minb"},
          *SETTLED], {"a.md": "better", "b.md": "minb"}),
    case("a rebase stops between two commits that changed a note",
         ["write a.md first", "write b.md minb", COMMIT, "write a.md later", COMMIT, "look",
          "upstream a=newa/up", "upstream b=theirs", REBASE, "look",
          {"a.md": "later", "a.copy-2.md": "up/first", "b.md": "minb"}, *SETTLED],
         {"a.md": "up/later", "b.md": "minb"}),
    case("a clash settled and continued in one look, then the next commit stops",
         [*TWO_HOME, "upstream a=theirs", "upstream b=theirs", REBASE, "look",
          "write a.md both", "git add -A", "git rebase --continue", "look",
          {"a.md": "both", "b.md": "minb"}, *SETTLED], {"a.md": "both", "b.md": "minb"}),
    *(case(f"a {what} that stopped is aborted, then {name} in the same look",
           [*TWO_HOME, "upstream a=newa/up", "upstream b=theirs", start, "look",
            {"a.md": "up/mine", "b.md": "minb"}, f"git {what} --abort", *then],
           {"a.md": "mine", "b.md": "minb", **want})
      for what, start in (("merge", MERGE), ("rebase", REBASE))
      for name, then, want in (
          ("the note edited", ["write a.md after"], {"a.md": "after"}),
          ("the note edited and committed", ["write a.md after", COMMIT], {"a.md": "after"}),
          ("another committed and the note edited later",
           ["write k.md more", COMMIT, "look", {"a.md": "mine", "b.md": "minb", "k.md": "more"},
            "write a.md after"], {"a.md": "after", "k.md": "more"}),
          ("another branch checked out", [TO_OLDER], {}),
          ("an edit stashed", ["write a.md after", STASH], {}),
          ("an older commit reset to", ["git reset -q --hard HEAD~1"], {}))),
    *(case(f"a {what} that stopped is aborted, a note only origin changed edited in the same look",
           ["write b.md minb", COMMIT, "look", "upstream a=newa/up", "upstream b=theirs", start,
            "look", {"b.md": "minb"}, f"git {what} --abort", "write a.md mine"],
           {"a.md": "mine", "b.md": "minb"})
      for what, start in (("merge", MERGE), ("rebase", REBASE))),
    *(case(f"a {what} stops at a note deleted here and changed on origin, and is aborted",
           ["git rm -q notes/a.md", "git commit -qm d", "look", {"a.md": None},
            "upstream a=theirs", start, "look", f"git {what} --abort"], {"a.md": None})
      for what, start in (("merge", MERGE), ("rebase", REBASE))),
    case("a rebase stops at the later deletion of an edited note, and is aborted",
         [MINE, COMMIT, "git rm -q notes/a.md", "git commit -qm d", "look", {"a.md": None},
          "upstream a=newa/up", REBASE, "look", {"a.md": "up/mine"}, "git rebase --abort"],
         {"a.md": None}),
    case("a rebase aborted and a commit amended in one look, the next one's clash settled",
         [*TWO_HOME, "upstream a=newa/up", "upstream b=theirs", REBASE, "look",
          {"a.md": "up/mine", "b.md": "minb"}, "git rebase --abort", "write b.md more",
          "git commit -qa --amend --no-edit", "look", "upstream a=newer/up", REBASE, "look",
          "write a.md both up", "git add -A", "git rebase --continue"],
         {"a.md": "up/both", "b.md": "more"}),
    *(case(f"a merge that stopped is ended by a plain reset, the merged note {name}",
           [*TWO_HOME, "upstream a=newa/up", "upstream b=theirs", MERGE, "look",
            {"a.md": "up/mine", "b.md": "minb"}, "git reset -q",
            "git checkout -q -- notes/b.md", *then], {"a.md": last, "b.md": "minb"})
      for name, then, last in (
          ("committed", [COMMIT], "up/mine"),
          ("committed and the branch left", [COMMIT, TO_OLDER], "up/mine"),
          ("edited on and committed", ["write a.md more up", COMMIT], "up/more"))),
    case("a note edited while a merge stands stopped, the merge aborted and the edit stashed",
         [*TWO_HOME, "upstream b=theirs", MERGE, "look", "write a.md later", "look",
          {"a.md": "later", "b.md": "minb"}, "git merge --abort", STASH],
         {"a.md": "later", "b.md": "minb"}),
    *(case(f"a new note written while a {what} stands stopped, aborted and {name} in one look",
           ["write b.md minb", COMMIT, "look", "upstream b=theirs", start, "look",
            "write n.md new", "look", f"git {what} --abort", *then], {"b.md": "minb", **want})
      for what, start in (("merge", MERGE), ("rebase", REBASE))
      for name, then, want in (
          ("edited on", ["write n.md newer"], {"n.md": "newer"}),
          ("stashed", [STASH + " -u"], {"n.md": "new"}),
          ("edited on and stashed", ["write n.md newer", STASH + " -u"], {"n.md": "new"}),
          ("deleted", ["delete n.md"], {"n.md": "new"}))),
    case("a new note staged while a rebase stands stopped, aborted",
         ["write b.md minb", COMMIT, "look", "upstream b=theirs", REBASE, "look",
          "write n.md new", "git add notes/n.md", "look", "git rebase --abort"],
         {"b.md": "minb"}),
    case("a note edited while a rebase stands stopped, aborted, edited on and stashed in one look",
         ["write b.md minb", COMMIT, "look", "upstream b=theirs", REBASE, "look", MINE, "look",
          "git rebase --abort", "write a.md after", STASH], {"b.md": "minb"}),
    *(case(f"an open edit {name}, then a merge that changes the note stops at another in one look",
           [*TWO_HOME, "write a.md later", "look", "upstream a=newa/up", "upstream b=theirs",
            undo, MERGE], {"a.md": "later", "a.copy-2.md": "up/mine", "b.md": "minb"})
      for name, undo in (("reset away", HARD), ("stashed", STASH),
                         ("undone by checkout", "git checkout -q -- notes/a.md"))),
    case("an open edit reset away, then a merge that stops in one look, settled later",
         [*TWO_HOME, "write a.md later", "look", "upstream a=newa/up", "upstream b=theirs",
          HARD, MERGE, "look", "write b.md both", COMMIT],
         {"a.md": "later", "a.copy-2.md": "up/mine", "b.md": "both"}),
    case("an open edit reset away, then a pick that stops in one look",
         ["git checkout -q -b other", "write a.md newa up", "write b.md theirs", COMMIT,
          "git checkout -q main", "look", *TWO_HOME, "write a.md later", "look", HARD,
          "git cherry-pick other"],
         {"a.md": "up/newa", "b.md": "theirs", "a.copy-2.md": "later", "b.copy-2.md": "minb",
          "a.copy-3.md": "up/mine"}),
    case("a note edited on and staged in the look of a merge that doesn't change it",
         [*TWO_HOME, "write k.md first", "look", "upstream b=theirs", MERGE, "write k.md then",
          "git add notes/k.md"], {"a.md": "mine", "b.md": "minb", "k.md": "then"}),
    case("an open edit committed, then a merge that changes the note stops in one look",
         [*TWO_HOME, "write a.md later", "look", "upstream a=newa/up", "upstream b=theirs",
          COMMIT, MERGE], {"a.md": "up/later", "b.md": "minb"}),
    *(case(f"an edit on an older branch, origin gone on, then a {what} settled{name}",
           [TO_OLDER, MINE, "look", {"a.copy-2.md": "mine"}, COMMIT, "look",
            "upstream a=third", start, *between, "write a.md both", *then, *ends],
           {"a.md": "both"})
      for what, start, ends in (
          ("merge", MERGE, [COMMIT]),
          ("rebase", REBASE, ["git add -A", "git rebase --continue"]))
      for name, between, then in (
          (" in one look", [], []), (" after a look", ["look"], []),
          (" with a look before its end", ["look"],
           ["git add -A", "look", {"a.md": "both"}]))),
    *(case(f"an edit on an older branch, origin gone on, the clash of an autostash {name}",
           [TO_OLDER, MINE, "look", "upstream a=third",
            "git pull -q --no-rebase --autostash origin main", "look", "write a.md both", then],
           {"a.md": "both"})
      for name, then in (("settled", "git add -A"), ("settled and committed", COMMIT))),
    *(case(f"two open edits, one clashes at the pop after {name}",
           [MINE, "write b.md minb", "look", "upstream b=theirs", "upstream a=newa/up", *pull,
            "look", {"a.md": "up/mine", "b.md": "minb"}, "write b.md both", COMMIT],
           {"a.md": "up/mine", "b.md": "both"})
      for name, pull in (
          ("a merge", ["git pull -q --no-rebase --autostash origin main"]),
          ("a rebase", ["git pull -q --rebase --autostash origin main"]),
          ("a pull of its own", [STASH, MERGE, POP]),
          ("a pull with looks", [STASH, "look", MERGE, "look", POP]))),
    case("two open edits, one clashes at the pop, the other edited on in that look",
         [MINE, "write b.md minb", "look", "upstream b=theirs", "upstream a=newa/up",
          "git pull -q --no-rebase --autostash origin main", "write a.md more up"],
         {"a.md": "up/more", "b.md": "minb"}),
    *(case(f"a hard reset to origin and an edit of a note only origin changed{name}",
           ["upstream a=newa/up", "git fetch -q", HARD + " origin/main", "write a.md mine up",
            *then], {"a.md": "up/mine"})
      for name, then in ((" in one look", []), (" committed in one look", [COMMIT]))),
    case("a pull thrown away and a note only origin had changed edited in one look",
         [MINE, COMMIT, "look", "upstream b=theirs", MERGE, "look", HARD + " HEAD~1",
          "write b.md after"], {"a.md": "mine", "b.md": "after"}),
    case("a soft reset to origin and an edit of the older text in one look",
         ["upstream a=newa/up", "git fetch -q", SOFT, MINE], {"a.md": "mine"}),
    case("a commit thrown away by a hard reset and the note edited in one look",
         [MINE, COMMIT, "look", HARD + " HEAD~1", "write a.md after"],
         {"a.md": "mine", "a.copy-2.md": "after"}),
    case("an open edit thrown away by a hard reset to origin and the note edited in one look",
         [MINE, "look", "upstream a=newa/up", "git fetch -q", HARD + " origin/main",
          "write a.md after up"], {"a.md": "mine", "a.copy-2.md": "up/after"}),
    case("a branch without notes, then a soft reset and a note written anew in one look",
         [TO_BARE, "look", SOFT, MINE], {"a.copy-2.md": "mine"}),
    case("a merge of two older branches leaves the newer text that neither has",
         ["git checkout -q -b y origin/older", MINE, COMMIT, "look",
          "git checkout -q -b z origin/older", "write a.md other", COMMIT, "look",
          "git merge -q y", "write a.md both", COMMIT], {"a.copy-3.md": "both"}),
    *(case(f"another note edited while a merge stands stopped, {name}",
           [*TWO_HOME, "upstream b=theirs", MERGE, "look", "write k.md more", "look",
            {"a.md": "mine", "b.md": "minb", "k.md": "more"}, *then],
           {"a.md": "mine", "b.md": "minb", "k.md": "more"})
      for name, then in (
          ("the merge ended by a hard reset", [HARD]),
          ("the merge aborted", ["git merge --abort"]),
          ("the merge aborted, then a hard reset", ["git merge --abort", HARD]),
          ("the merge aborted, then a hard reset past a commit",
           ["git merge --abort", "git reset -q --hard HEAD~1"]),
          ("the merge aborted, then an older branch by force",
           ["git merge --abort", "git checkout -q -f older"]))),
    case("another note edited while a merge stands stopped, the merge aborted, edited on",
         [*TWO_HOME, "upstream b=theirs", MERGE, "look", "write k.md more", "look",
          "git merge --abort", "write a.md after", "git commit -qm c notes/a.md",
          "write k.md last"], {"a.md": "after", "b.md": "minb", "k.md": "last"}),
    case("a new note written while a merge stands stopped, then a hard reset and a clean",
         [*TWO_HOME, "upstream b=theirs", MERGE, "look", "write n.md fresh", "look", HARD,
          "git clean -qf"], {"a.md": "mine", "b.md": "minb", "n.md": "fresh"}),
    *(case(f"a note origin changed, edited while the pull stands stopped{name}",
           ["write b.md minb", COMMIT, "look", "upstream a=newa/up", "upstream b=theirs", MERGE,
            "look", {"b.md": "minb"}, "write a.md after up", *then],
           {"a.md": "up/after", "b.md": "minb"})
      for name, then in (("", []), (", settled and committed", ["write b.md minb", COMMIT]))),
    *(case(f"a stash popped over a pull clashes and is settled, {name}",
           [MINE, "look", STASH, "look", "upstream a=theirs", MERGE, "look", POP, "look",
            {"a.md": "mine"}, "write a.md both", *then], {"a.md": "both"})
      for name, then in (("the entry dropped", ["git add -A", "git stash drop"]),
                         ("the entry kept", ["git add -A"]),
                         ("the entry kept and all committed", [COMMIT]),
                         ("committed and edited on", [COMMIT, "write a.md both"]))),
    case("a pull's autostash clashes and is settled",
         [MINE, "look", "upstream a=theirs", f"{REBASE} --autostash", "look", {"a.md": "mine"},
          "write a.md both", COMMIT], {"a.md": "both"}),
    case("a stash popped over a pull clashes, is reset away, and the note edited anew",
         [MINE, "look", STASH, "look", "upstream a=theirs", MERGE, "look", POP, "look", HARD,
          "write a.md other"], {"a.md": "mine", "a.copy-2.md": "other"}),
    case("rebase of two commits stops at the second",
         ["write a.md mine", "git add -A", "git commit -qm c", "write a.md later",
          "write b.md minb", "git add -A", "git commit -qm c", "look",
          "upstream a=newa/top", "upstream b=theirs", "git pull -q --rebase", "look",
          {"a.md": "top/later", "b.md": "minb"}, "git rebase --abort"],
         {"a.md": "later", "b.md": "minb"}),
    case("rebase of two commits stops at the second, continued",
         ["write a.md mine", "git add -A", "git commit -qm c", "write a.md later",
          "write b.md minb", "git add -A", "git commit -qm c", "look",
          "upstream a=newa/top", "upstream b=theirs", "git pull -q --rebase", "look",
          "write b.md both", "git add -A", "git rebase --continue"],
         {"a.md": "top/later", "b.md": "both"}),
    case("reset --hard drops a commit, then an edit",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git reset -q --hard HEAD~1", "look", {"a.md": "mine"}, "write a.md later"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("unstage and edit in one look",
         ["write a.md mine", "git add -A", "look", "git reset -q", "write a.md later"],
         {"a.md": "later"}),
    case("a new note staged, then reset --hard",
         ["write n.md fresh", "git add -A", "look", "git reset -q --hard"], {"n.md": "fresh"}),
    case("a deletion stashed, popped",
         ["delete a.md", "look", {"a.md": None}, "git stash", "look", {},
          "git stash pop"], {"a.md": None}),
    case("commit --fixup and autosquash",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git commit -qam 'fixup! c'",
          "git rebase -q -i --autosquash HEAD~2"], {"a.md": "later"}),
    case("a branch renamed while a note is edited",
         ["write a.md mine", "git branch -m other"], {"a.md": "mine"}),
    case("bisect",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git bisect start HEAD HEAD~2", "look", "git bisect reset"], {"a.md": "mine"}),
    case("pull --autostash, one look, nothing stops",
         ["write a.md mine", "look", "upstream b=u", "upstream a=newa/top",
          "git pull -q --rebase --autostash"], {"a.md": "top/mine"}),
    case("rebase on a committed and an open edit, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "look", "upstream a=newa/top",
          "git pull -q --rebase --autostash"], {"a.md": "top/later"}),
    case("the upstream is renamed, then an older commit",
         ["git remote rename origin up", "git reset -q --hard HEAD~1"]),
    case("a revert dropped by a reset",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD", "look", {}, "git reset -q --hard HEAD~1"],
         {"a.md": "mine"}),
    case("checkout -f",
         ["write a.md mine", "look", "git checkout -qf main"]),
    case("checkout -f, orphan, then a note of the same name, one look",
         ["git switch -q --orphan t", "write a.md mine"], {"a.copy-2.md": "mine"}),
    case("without the notes, reset to main, a note written anew",
         ["git checkout -q bare", "look", "git reset -q origin/main", "look",
          "write a.md mine"], {"a.copy-2.md": "mine"}),
    case("older, soft reset, commit, then an edit",
         ["git checkout -q older", "look", "git reset -q --soft origin/main", "look",
          "git commit -qm s", "look", "write a.md mine"], {"a.copy-2.md": "mine"}),
    case("an edit, a cherry-pick that is empty, a stash",
         ["write a.md mine", "git cherry-pick HEAD", "look", "git stash"], {"a.md": "mine"}),
    case("reset --hard and a revert in one look",
         ["write a.md mine", "look", "git reset -q --hard", "git revert --no-edit HEAD"],
         {"a.md": "mine", "b.md": "newb"}),
    case("a note written where a sparse checkout hides one",
         ["git sparse-checkout set --no-cone nothing", "look", "write a.md mine"],
         {"a.copy-2.md": "mine"}),
    case("the mark of a hidden note taken off",
         ["git sparse-checkout set --no-cone nothing", "look",
          "git update-index --no-skip-worktree notes/a.md"]),
    *(case(f"edited and stashed in one look, {name}",
           [MINE, "look", "write a.md later", *away, "look", {"a.md": "mine"}, *back],
           {"a.md": last} if last else {"a.md": None})
      for name, away, back, last in (
          ("popped", [STASH], [POP], "later"),
          ("popped and deleted", [STASH], [POP, "look", "git rm -qf notes/a.md"], None),
          ("stashed by its path", ["git stash push -q -- notes/a.md"], [POP], "later"),
          ("applied", [STASH], ["git stash apply"], "later"),
          ("applied and committed", [STASH], ["git stash apply", COMMIT], "later"),
          ("a branch of the stash", [STASH], ["git stash branch f"], "later"),
          ("popped after a pull", [STASH], ["upstream a=newa/up", MERGE, "look", POP], "up/later"),
          ("a clash of the pop settled",
           [STASH], ["upstream a=theirs", MERGE, "look", POP, "look", "write a.md both",
                     "git add -A", COMMIT], "both"))),
    case("edited and stashed in one look, around a pull with a rebase",
         ["write b.md mb", COMMIT, MINE, "look", "write a.md later", STASH, "look",
          "upstream a=newa/up", REBASE, "look", POP], {"a.md": "up/later", "b.md": "mb"}),
    case("edited in the look of a pull with an autostash that stops at another note",
         ["write b.md mb", COMMIT, MINE, "look", "write a.md later", "upstream a=newa/up b=ub",
          "git pull -q --rebase --autostash origin main", "look", "write b.md both",
          "git add -A", GO_ON], {"a.md": "up/later", "b.md": "both"}),
    case("another note committed, then edited and stashed, all in one look",
         [MINE, "look", "write b.md mb", "git commit -qm b -- notes/b.md", "write a.md later",
          STASH, "look", POP], {"a.md": "later", "b.md": "mb"}),
    case("a stash popped, edited on and stashed again in one look",
         [MINE, "look", STASH, "look", POP, "write a.md later", STASH, "look", POP],
         {"a.md": "later"}),
    case("a new note edited on and stashed in one look",
         ["write n.md fresh", "look", "write n.md later", "git stash -u", "look", POP],
         {"n.md": "later"}),
    *(case(f"a new note stashed, popped and {name} in one look",
           ["write n.md fresh", "look", "git stash -u", "look", POP, "write n.md later", *how],
           {"n.md": "later"})
      for name, how in (("edited on", []), ("committed", ["git add -A", COMMIT]))),
    *(case(f"a stash that deletes a note origin changed, {name}",
           ["delete b.md", "look", MINE, "look", *steps], {"a.md": "up/mine"})
      for name, steps in (
          ("popped after a pull", [STASH, "look", "upstream a=newa/up b=ub", MERGE, "look", POP]),
          ("by a pull with an autostash",
           ["upstream a=newa/up b=ub",
            "git pull -q --no-rebase --autostash origin main"]))),
    *(case(f"a stash popped on an older branch{name}",
           ["write a.md newa one", *first, "look", STASH, "look", TO_OLDER, "look", POP, "look",
            {"a.md": "one/newa", "a.copy-2.md": "one/olda", **also}, "write a.md olda two"],
           {"a.md": "one/newa", "a.copy-2.md": "two/olda", **also})
      for name, first, also in (
          ("", [], {}),
          (" clashes over a note it deletes", ["delete b.md"], {}),
          (" clashes over another edit", ["write b.md mb"], {"b.md": "mb"}))),
    *(case(f"a stash popped on an older branch clashes and is settled{name}",
           ["write a.md mine one", "look", STASH, "look", TO_OLDER, "look", POP, "look",
            "write a.md both one", "git add -A", *how],
           {"a.md": "one/mine", "a.copy-2.md": "one/both"})
      for name, how in (("", []), (" and dropped", ["git reset -q", "git stash drop -q"]))),
    case("a stash that clashes on a branch with the same text of another note",
         ["write b.md mb", COMMIT, "look", "write a.md newa one", "write b.md b2", "look",
          STASH, "look", "git checkout -q -b topic HEAD~1", "look", POP],
         {"a.md": "one/newa", "b.md": "b2"}),
    case("an edit stashed and another from HEAD's text stashed too",
         [MINE, "look", STASH, "write a.md later", STASH, "look", POP],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("an edit thrown away by --skip and a new one stashed in that look",
         ["write a.md m1", COMMIT, "look", "upstream a=theirs", REBASE, "look",
          "write a.md mine x", "look", SKIP, "write a.md later y", STASH, "look", POP],
         {"a.md": "x/mine", "a.copy-2.md": "y/later"}),
    case("older, a cherry-pick that stops, resolved a look later",
         ["upstream a=X", "upstream a=Y", "git fetch -q", "git checkout -q older",
          "git cherry-pick origin/main", "look", "write a.md mine", "git commit -qam p"],
         {"a.copy-2.md": "mine"}),
    case("a staged text hidden by a sparse checkout",
         ["write a.md mine", "git add -A", "look",
          "git sparse-checkout set --no-cone nothing", "look",
          "git sparse-checkout disable"], {"a.md": "mine"}),
    case("an edit during a stopped am, reset, am ended",
         ["write a.md mine", "git format-patch -q -1 --stdout HEAD > ../1.patch",
          "git checkout -q -- .", "git am ../1.patch", "look", "write a.md mine",
          "look", "git reset -q --hard", "look", "git am --quit"], {"a.md": "mine"}),
    case("deleted on a branch, written anew by a helper",
         ["git checkout -q bare", "git reset -q origin/main", "git commit -qam d",
          "git worktree add -q ../w -b helper", "elsewhere w/notes/a.md H z",
          "git -C ../w add -A", "git -C ../w commit -qm h", "git merge -q helper",
          "git worktree remove --force ../w"], {"a.copy-2.md": "z/H"}),
    case("older, soft reset, stash, stash apply",
         ["git checkout -q older", "look", "git reset -q --soft origin/main", "look",
          "git stash", "look", "git stash apply"]),
    case("pull --autostash stops, and git merged the edited note's committed text",
         ["write a.md mine", "look", "upstream a=newa/top", "upstream b=theirs",
          "write b.md minb", "git add notes/b.md", "git commit -qm b",
          "write a.md later", "look", "git pull -q --no-rebase --autostash"],
         {"a.md": "later", "b.md": "minb"}),
    case("commit T1, edit T2, a pull with autostash stops with T1 merged",
         ["write a.md mine", "write b.md minb", "git add -A", "git commit -qm c",
          "write a.md later", "look", "upstream a=newa/top", "upstream b=theirs",
          "git pull -q --no-rebase --autostash"],
         {"a.md": "later", "a.copy-2.md": "top/mine", "b.md": "minb"}),
    case("a commit, then an older text committed over it, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "git checkout -q older",
          "git reset -q --soft main", "git commit -qm s"], {"a.copy-2.md": "mine"}),
    case("a commit and its revert in one look",
         ["write a.md mine", "git add -A", "git commit -qm c",
          "git revert --no-edit HEAD"]),
    case("an edit right before a merge that stops, then reset --hard",
         ["write b.md minb", "git add -A", "git commit -qm c", "upstream b=theirs",
          "look", "write a.md mine", "git pull -q --no-rebase", "look",
          "git reset -q --hard"], {"a.md": "mine", "b.md": "minb"}),
    case("a note written as an am stops, ended, then left",
         ["write n.md fresh",
          "git format-patch -q -1 --stdout origin/older > ../1.patch",
          "git am ../1.patch", "look", "git am --skip", "git add -A",
          "git commit -qm n", "git switch -q --orphan t", "git reset -q origin/main"],
         {"n.md": "fresh"}),
    case("commit and a merge that stops in one look, aborted",
         ["look", "write a.md mine", "write b.md minb", "git add -A",
          "git commit -qm c", "upstream b=theirs", "upstream a=newa/top",
          "git pull -q --no-rebase", "look", {"a.md": "top/mine", "b.md": "minb"},
          "git merge --abort"], {"a.md": "mine", "b.md": "minb"}),
    case("a merge stops, is ended by hand, then reset away in one look",
         ["write b.md minb", "git add -A", "git commit -qm c", "upstream b=theirs",
          "write a.md mine", "look", "git pull -q --no-rebase", "look",
          "write b.md both", "git commit -qam m", "git reset -q --hard HEAD~1"],
         {"a.md": "mine", "b.md": "both"}),
    case("stashed on main, popped on an older branch",
         ["write a.md newa mine", "look", "git -C ../origin branch old2 older",
          "git stash", "git checkout -q older", "look", "git stash pop"],
         {"a.md": "mine/newa", "a.copy-2.md": "mine/olda"}),
    case("a note written anew where the index has it, then a checkout",
         ["git checkout -q older", "git rm -q notes/a.md", "git commit -qm d", "look",
          "git reset -q origin/main", "git reset -q --soft HEAD~1", "look",
          "write a.md mine", "git checkout -q main"], {"a.copy-2.md": "mine"}),
    case("a note written anew where the index has it, then a checkout, a cherry-pick over an ignored note of the same name",
         ["write n.md fresh", "look", "put .gitignore notes/n.md",
          "git worktree add -q ../w -b helper", "elsewhere w/notes/n.md H z",
          "git -C ../w add -f notes/n.md", "git -C ../w commit -qm h",
          "git cherry-pick helper", "git worktree remove --force ../w"],
         {"n.md": "fresh", "n.copy-2.md": "z/H"}),
    case("an open edit thrown away by a reset to an older commit, another edit, one look",
         ["write a.md mine", "look", "git reset -q --hard HEAD~1", "write a.md later"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a merge that stopped is ended, then reset away in one look",
         ["write b.md minb", "git add -A", "git commit -qm c", "upstream b=theirs",
          "write a.md mine", "git commit -qam c", "look", "upstream a=newa/top",
          "git pull -q --no-rebase", "look", {"a.md": "top/mine", "b.md": "minb"},
          "write b.md both", "git commit -qam m", "git reset -q --hard HEAD~1"],
         {"a.md": "top/mine", "b.md": "both"}),
    case("a rebase that stops at its second commit and is aborted, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "write b.md minb",
          "git add -A", "git commit -qm c", "look", "upstream a=newa/top",
          "upstream b=theirs", "git pull -q --rebase", "git rebase --abort"],
         {"a.md": "mine", "b.md": "minb"}),
    case("deleted by a soft reset and a commit, then a helper's two commits",
         ["git checkout -q bare", "look", "git reset -q --soft main", "look",
          "git commit -qm s", "look", "git worktree add -q ../w -b helper",
          "elsewhere w/notes/a.md H z", "git -C ../w add -A",
          "git -C ../w commit -qm h", "elsewhere w/notes/a.md H2 z",
          "git -C ../w add -A", "git -C ../w commit -qm h",
          "git merge -q --no-ff helper", "git worktree remove --force ../w"],
         {"a.copy-2.md": "z/H2"}),
    case("a pick that stopped, settled with an older text",
         ["write a.md mine", "git add -A", "git commit -qm c", "look", "git tag t",
          "git checkout -q -b s HEAD~1", "write a.md later", "git commit -qam x",
          "git checkout -q -", "look", "git cherry-pick s", "look",
          "git checkout -q HEAD~1 -- notes/a.md", "git add -A", "git commit -qm p"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("an older text committed over a newer one, then a helper's two edits of it",
         ["git checkout -q older", "look", "git reset -q --mixed main", "look",
          "git add -A", "git commit -qm c", "look",
          "git worktree add -q ../w -b helper", "elsewhere w/notes/a.md H z",
          "git -C ../w add -A", "git -C ../w commit -qm h",
          "elsewhere w/notes/a.md H2 z", "git -C ../w add -A",
          "git -C ../w commit -qm h", "git merge -q --no-ff helper",
          "git worktree remove --force ../w"], {"a.copy-2.md": "z/H2"}),
    case("an older text committed over a newer one, then a helper's edit of it",
         ["git checkout -q older", "look", "git reset -q --mixed main", "look",
          "git add -A", "git commit -qm c", "look",
          "git worktree add -q ../w -b helper", "elsewhere w/notes/a.md H z",
          "git -C ../w add -A", "git -C ../w commit -qm h",
          "git merge -q --no-ff helper", "git worktree remove --force ../w"],
         {"a.copy-2.md": "z/H"}),
    case("an assume-unchanged edit that a pull with autostash throws away, the pull fails",
         ["git update-index --assume-unchanged notes/a.md", "write a.md mine", "look",
          "upstream n=theirs", "write n.md fresh", "write b.md minb", "look",
          "git pull -q --no-rebase --autostash"],
         {"a.md": "mine", "n.md": "fresh", "b.md": "minb"}),
    case("an assume-unchanged edit that a pull with autostash throws away, the pull fails, thrown away by a merge that fails",
         ["git update-index --assume-unchanged notes/a.md", "git rm -q notes/b.md",
          "git commit -qm d", "write a.md mine", "look",
          "git worktree add -q ../w -b helper", "elsewhere w/notes/b.md H z",
          "git -C ../w add -A", "git -C ../w commit -qm h", "write b.md minb", "look",
          "touch k.md", "git merge -q --no-ff helper",
          "git worktree remove --force ../w"], {"a.md": "mine", "b.md": "minb"}),
    case("an assume-unchanged edit, then an edit from HEAD's text",
         ["git update-index --assume-unchanged notes/a.md", "write a.md mine", "look",
          "git show HEAD:notes/a.md > notes/a.md", "look", {"a.md": "mine"},
          "write a.md later"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a stash of a path, popped, committed, pushed",
         ["write a.md mine", "look", "git stash push -q -- notes/a.md", "look",
          {"a.md": "mine"}, "git stash pop -q", "look", {"a.md": "mine"}, "git add -A",
          "git commit -qm c", "look", "git push -q origin HEAD:refs/heads/f"],
         {"a.md": "mine"}),
    case("a stash of notes",
         ["write a.md mine", "look", "git stash push -q -- notes"], {"a.md": "mine"}),
    case("a stash of a path, dropped later",
         ["write a.md mine", "look", "git stash push -q -- notes/a.md", "look",
          "git stash drop -q"], {"a.md": "mine"}),
    case("a stash of a path, applied",
         ["write a.md mine", "look", "git stash push -q -- notes/a.md", "look",
          "git stash apply -q"], {"a.md": "mine"}),
    case("--keep-index with a path",
         ["write a.md mine", "look", "git stash push -q --keep-index -- notes/a.md"],
         {"a.md": "mine"}),
    case("stash -p",
         ["write a.md mine", "look", "yes git stash push -q -p -- notes/a.md"],
         {"a.md": "mine"}),
    case("a stash of ., a pull, a pop",
         ["write a.md mine", "look", "git stash push -q -- .", "look", "upstream b=u",
          "git pull -q", "look", "git stash pop -q"], {"a.md": "mine"}),
    case("a stash of a path and a new edit from HEAD's text, one look",
         ["write a.md mine", "look", "git stash push -q -- notes/a.md",
          "write a.md later"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a stash of another path leaves the edit in place",
         ["write a.md mine", "write b.md minb", "look",
          "git stash push -q -- notes/b.md", "write a.md later"],
         {"a.md": "later", "b.md": "minb"}),
    case("a new note stashed by its path, popped, deleted",
         ["write n.md fresh", "look", "git stash push -q -u -- notes/n.md", "look",
          {"n.md": "fresh"}, "git stash pop -q", "look", {"n.md": "fresh"},
          "delete n.md"]),
    case("restore .",
         ["write a.md mine", "look", "git restore ."]),
    case("checkout -- notes",
         ["write a.md mine", "look", "git checkout -q -- notes"]),
    case("checkout HEAD -- notes",
         ["write a.md mine", "git add -A", "look", "git checkout -q HEAD -- notes"]),
    case("restore --staged --worktree",
         ["write a.md mine", "git add -A", "look", "git restore --staged --worktree ."]),
    case("a stash of a path and its drop, one look",
         ["write a.md mine", "look", "git stash push -q -- notes/a.md",
          "git stash drop -q"]),
    case("clean -fd",
         ["write n.md fresh", "look", "git clean -qfd"]),
    case("a hook that takes the edit out by checkout and puts it back",
         ["write a.md mine", "look", "git diff > ../p", "git checkout -q -- .", "look",
          "git apply ../p"], {"a.md": "mine"}),
    case("orphan, a look, rm -rf .",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "look", "git rm -rfq ."], {"a.md": "mine"}),
    case("orphan, a look, rm -rf ., then a first commit",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "look", "git rm -rfq .", "put x x",
          "git add x", "git commit -qm o", "look", "put x y", "git commit -qam p"],
         {"a.md": "mine"}),
    case("orphan and rm, one look, then a first commit",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "git rm -rfq .", "look", "put x x",
          "git add x", "git commit -qm o"], {"a.md": "mine"}),
    case("orphan, an edit and a new note, commit, back",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "look", "write a.md later",
          "write n.md fresh", "look", "git add -A", "git commit -qm c", "look",
          "git checkout -q main"], {"a.md": "mine", "a.copy-2.md": "later", "n.md": "fresh"}),
    case("HEAD set to a branch that isn't there",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git symbolic-ref HEAD refs/heads/nothing", "look", "remove notes"],
         {"a.md": "mine"}),
    case("orphan, a look, all removed and a note written anew, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "look", "git rm -rfq .", "write a.md later",
          "look", {"a.md": "mine", "a.copy-2.md": "later"}, "write a.md last"],
         {"a.md": "mine", "a.copy-2.md": "last"}),
    case("orphan, a look, all removed, a note written anew, a first commit, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "look", "git rm -rfq .", "write a.md later",
          "git add -A", "git commit -qm c", "look",
          {"a.md": "mine", "a.copy-2.md": "later"}, "write a.md last"],
         {"a.md": "mine", "a.copy-2.md": "last"}),
    case("orphan, a look, all removed, a note written anew, a first commit, one look, committed without the note",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q --orphan site", "look", "git rm -rfq .", "put x x",
          "git add x", "git commit -qm o", "write a.md later"],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a deletion by hand on a branch without a commit stays out",
         ["git checkout -q --orphan site", "look", "write n.md fresh", "look",
          "delete n.md"], {"n.md": "fresh"}),
    case("a pull, git rm and a commit",
         ["look", "upstream a=v1", "git pull -q", "look", "git rm -q notes/a.md",
          "git commit -qm d"], {"a.md": None}),
    case("a pull, git mv and a commit",
         ["look", "upstream a=v1", "git pull -q", "look",
          "git mv notes/a.md notes/z.md", "git commit -qm mv"], {"a.md": None, "z.md": "v1"}),
    case("a pull, rm",
         ["look", "upstream a=v1", "git pull -q", "look", "delete a.md"], {"a.md": None}),
    case("a put-back text on main, a pull, git rm and a commit",
         ["look", "upstream a=v1", "upstream a=v2", "upstream a=v1", "git pull -q",
          "look", "git rm -q notes/a.md", "git commit -qm d"], {"a.md": None}),
    case("an edit on an older branch, deleted there",
         ["git checkout -q older", "look", "write a.md mine", "look", "delete a.md"]),
    case("a note gone since an older branch, then a commit without it on main",
         ["git checkout -q older", "look", "delete a.md", "look",
          "git checkout -q --orphan site", "git rm -rfq .", "look",
          "git reset -q --soft origin/main", "look", "git commit -qm s"]),
    case("autostash, a stop, settled and committed in one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "write a.md later",
          "look", "upstream a=up", "git pull -q --no-rebase --autostash",
          "write a.md both", "git add -A", "git commit -qm m"],
         {"a.md": "later", "a.copy-2.md": "both"}),
    case("a stash, another text committed, one look",
         ["write a.md mine", "look", "git stash -q", "write a.md later",
          "git commit -qam c"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a clone made with --no-checkout, looked at before its checkout",
         ["clone --no-checkout"]),
    case("a clone made with --no-checkout, looked at before its checkout, checked out later, then a deletion",
         ["clone --no-checkout", "look", "git checkout -q main", "look", "delete a.md"],
         {"a.md": None}),
    case("deleted before the first look, not committed",
         ["clone", "delete a.md"]),
    case("deleted before the first look, committed",
         ["clone", "git rm -q notes/a.md", "git commit -qm d"], {"a.md": None}),
    case("deleted, then a new note at the path and a reset",
         ["git rm -q notes/a.md", "git commit -qm d", "look", "put y y", "git add y",
          "git commit -qm y", "look", "git reset -q HEAD~1", "write a.md N"], {"a.md": "N"}),
    case("an older text checked out, reset --hard",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", {"a.md": "olda"},
          "git reset -q --hard"]),
    case("restore --source, a stash",
         ["git restore --source=HEAD~1 notes/a.md", "look", {"a.md": "olda"},
          "git stash -q"]),
    case("an undo in an editor, reset --hard",
         ["write a.md olda", "look", {"a.md": "olda"}, "git reset -q --hard"]),
    case("all of notes, a stash of paths",
         ["git checkout -q HEAD~1 -- notes", "look",
          {"a.md": "olda", "b.md": "oldb", "k.md": "oldk"}, "git stash push -q -- notes"]),
    case("a revert, reset",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD", "look", {"a.md": "newa"},
          "git reset -q --hard HEAD~1"], {"a.md": "mine"}),
    case("a revert, other work, a reset past both",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD", "look", "write n.md fresh", "git add -A",
          "git commit -qm c", "look", "git reset -q --hard HEAD~2"],
         {"a.md": "mine", "n.md": "fresh"}),
    case("a revert, other work, a reset of that only",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD", "look", "write n.md fresh", "git add -A",
          "git commit -qm c", "look", "git reset -q --hard HEAD~1"],
         {"a.md": "newa", "n.md": "fresh"}),
    case("two older texts one after the other, reset",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q HEAD~1 -- notes/a.md", "look", {"a.md": "newa"},
          "git checkout -q HEAD~2 -- notes/a.md", "look", {"a.md": "olda"},
          "git reset -q --hard"], {"a.md": "mine"}),
    case("two reverts, one taken back",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q HEAD~1 -- notes/a.md", "git commit -qm r1", "look",
          "git checkout -q HEAD~3 -- notes/a.md", "git commit -qm r2", "look",
          {"a.md": "olda"}, "git reset -q --hard HEAD~1"], {"a.md": "newa"}),
    case("an older text, then deleted, reset",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q HEAD~1 -- notes/a.md", "look", "delete a.md", "look",
          {"a.md": None}, "git reset -q --hard"], {"a.md": "mine"}),
    case("an open edit undone, then an older text, reset",
         ["write a.md mine", "look", "write a.md olda", "look", {"a.md": "olda"},
          "git reset -q --hard"], {"a.md": "mine"}),
    case("an older text, a new edit of it, reset",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", "write a.md mine", "look",
          {"a.md": "mine"}, "git reset -q --hard"], {"a.md": "mine"}),
    case("a revert on a branch, back to main",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q -b r", "git revert --no-edit HEAD", "look", {"a.md": "newa"},
          "git checkout -q main"], {"a.md": "newa"}),
    case("a revert on a branch, back to main, then a reset on main",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git checkout -q -b r", "git revert --no-edit HEAD", "look",
          "git checkout -q main", "look", "git reset -q --hard"], {"a.md": "newa"}),
    case("an older text, reset and a new edit in one look",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", "git reset -q --hard",
          "write a.md mine"], {"a.md": "mine"}),
    case("a pull after an older text was committed",
         ["git checkout -q HEAD~1 -- notes/a.md", "git add -A", "git commit -qm c",
          "look", {"a.md": "olda"}, "upstream b=u", "git pull -q --no-rebase"],
         {"a.md": "olda"}),
    case("a second copy, reverted, reset",
         ["git checkout -q older", "look", "write a.md mine", "git add -A",
          "git commit -qm c", "look", {"a.copy-2.md": "mine"}, "write a.md later",
          "git add -A", "git commit -qm c", "look", {"a.copy-2.md": "later"},
          "git revert --no-edit HEAD", "look", {"a.copy-2.md": "mine"},
          "git reset -q --hard HEAD~1"], {"a.copy-2.md": "later"}),
    case("a second copy, a new text for the first, git rm, one look",
         ["write a.md mine", "look", "git stash -q", "look", "write a.md later", "look",
          {"a.md": "mine", "a.copy-2.md": "later"}, "write a.md mine", "git add -A",
          "git commit -qm c", "git rm -q notes/a.md", "git commit -qm d"],
         {"a.copy-2.md": "later", "a.md": None}),
    case("an older text, stash, pop",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", {"a.md": "olda"},
          "git stash -q", "look", {}, "git stash pop -q", "look", {"a.md": "olda"},
          "git reset -q --hard"]),
    case("a deletion, stash, pop, commit",
         ["delete a.md", "look", "git stash -q", "look", {}, "git stash pop -q", "look",
          {"a.md": None}, "git add -A", "git commit -qm c"], {"a.md": None}),
    case("a stash of the path, applied",
         ["git checkout -q HEAD~1 -- notes/a.md", "look",
          "git stash push -q -- notes/a.md", "look", {}, "git stash apply -q"],
         {"a.md": "olda"}),
    case("stash, a new edit committed, then the entry dropped and the older text by hand",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", "git stash -q", "look",
          "write a.md mine", "git add -A", "git commit -qm c", "look", {"a.md": "mine"},
          "git stash drop -q", "look", "git checkout -q HEAD~2 -- notes/a.md"],
         {"a.md": "olda"}),
    case("stash, an older branch that has the text",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", "git stash -q", "look",
          "git checkout -q older"]),
    case("stash, pull, pop",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", "git stash -q", "look",
          "upstream b=u", "git pull -q", "look", "git stash pop -q"], {"a.md": "olda"}),
    case("stash and pop in one look",
         ["git checkout -q HEAD~1 -- notes/a.md", "look", "git stash -q",
          "git stash pop -q"], {"a.md": "olda"}),
    case("an old note brought back, then reset away, stays",
         ["git rm -q notes/b.md", "git commit -qm d", "look",
          "git checkout -q HEAD~1 -- notes/b.md", "look", {}, "git reset -q --hard"]),
    case("one of two edits replayed, then quit",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --rebase", "look", "write a.md s1", "git add -A",
          "git rebase --continue", "look", "git rebase --quit", "look",
          "git reset -q --hard"], {"a.md": "later", "a.copy-2.md": "s1"}),
    case("one of two edits replayed, then quit, all in one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --rebase", "write a.md s1", "git add -A",
          "git rebase --continue", "git rebase --quit", "git reset -q --hard"],
         {"a.md": "later", "a.copy-2.md": "s1"}),
    case("one of two edits replayed, then quit, finished",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --rebase", "look", "write a.md s1", "git add -A",
          "git rebase --continue", "look", "write a.md s2", "git add -A",
          "git rebase --continue"], {"a.md": "s2"}),
    case("stash, a pull that clashes, the stash's text kept, one look",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "look", "upstream a=up", "git stash -q",
          "git pull -q --no-rebase", "write a.md m", "git add -A", "git commit -qm m",
          "git stash pop", "git checkout -q --theirs notes/a.md", "git reset -q",
          "git stash drop -q"], {"a.md": "later", "a.copy-2.md": "m"}),
    case("another text committed, a stash's text back, one look",
         ["write a.md mine", "look", "git stash -q", "write a.md later", "git add -A",
          "git commit -qm c", "git checkout -q stash@{0} -- notes/a.md",
          "git stash drop -q"], {"a.md": "mine"}),
    case("a new text committed and taken back by hand",
         ["write a.md mine", "look", "write a.md later", "git add -A",
          "git commit -qm c", "write a.md mine"], {"a.md": "mine"}),
    case("a rebase stops, a note edited, --skip onto the next clash",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --rebase", "look", "write b.md B1", "look",
          {"a.md": "later", "b.md": "B1"}, "git rebase --skip"],
         {"a.md": "later", "b.md": "B1"}),
    case("a new note staged there",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --rebase", "look", "write n.md fresh", "git add notes/n.md",
          "look", "git rebase --skip"], {"a.md": "later", "n.md": "fresh"}),
    case("a new note staged there, cherry-pick",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git fetch -q", "git checkout -q -b t origin/main",
          "git cherry-pick main~1 main", "look", "write b.md B1", "look",
          {"a.md": "later", "b.md": "B1"}, "git cherry-pick --skip"],
         {"a.md": "later", "b.md": "B1"}),
    case("a new note staged there, am",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git fetch -q", "git format-patch -q -2 -o ../p",
          "git checkout -q -b t origin/main", "git am -q ../p/*", "look",
          "write b.md B1", "look", {"a.md": "later", "b.md": "B1"}, "git am --skip"],
         {"a.md": "later", "b.md": "B1"}),
    case("an edit undone by hand while a merge stands open",
         ["write a.md mine", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --no-rebase", "look", "write b.md B1", "look",
          "git checkout -q -- notes/b.md"], {"a.md": "mine", "b.md": "B1"}),
    case("a note deleted by hand while a merge stands open",
         ["write a.md mine", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git pull -q --no-rebase", "look", "delete b.md"], {"a.md": "mine", "b.md": None}),
    case("am, a new note staged, --skip",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look", "upstream a=up",
          "git fetch -q", "git format-patch -q -2 -o ../p",
          "git checkout -q -b t origin/main", "git am -q ../p/*", "look",
          "write n.md fresh", "git add notes/n.md", "look",
          {"a.md": "later", "n.md": "fresh"}, "git am --skip"],
         {"a.md": "later", "n.md": "fresh"}),
    case("a revert that stops, a new note staged, --skip ends it as an abort does",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD~1", "look", "write n.md fresh",
          "git add notes/n.md", "look", {"a.md": "later", "n.md": "fresh"},
          "git revert --skip"], {"a.md": "later"}),
    case("two reverts that stop, a new note staged, --skip onto the next",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look",
          "write a.md last", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD~1 HEAD~2", "look", "write n.md fresh",
          "git add notes/n.md", "look", "git revert --skip"],
         {"a.md": "last", "n.md": "fresh"}),
    case("revert -n, undone by hand",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "git revert -n HEAD", "look", {"a.md": "newa"},
          "git checkout -q HEAD -- notes/a.md"], {"a.md": "mine"}),
    case("a revert that stops, settled with the older text, committed",
         ["write a.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "git add -A", "git commit -qm c", "look",
          "git revert --no-edit HEAD~1", "look", "git checkout -q HEAD~2 -- notes/a.md",
          "git commit -qm r"]),
    case("a note written, committed, deleted, committed, one look",
         ["write n.md fresh", "git add -A", "git commit -qm c", "git rm -q notes/n.md",
          "git commit -qm c"]),
    case("a note written, committed, a look, deleted, committed",
         ["write n.md fresh", "git add -A", "git commit -qm c", "look",
          "git rm -q notes/n.md", "git commit -qm c"]),
    case("a note written, committed, renamed, committed, one look",
         ["write n.md fresh", "git add -A", "git commit -qm c",
          "git mv notes/n.md notes/m.md", "git commit -qm c"], {"m.md": "fresh"}),
    case("a note written, committed, deleted by hand, one look",
         ["write n.md fresh", "git add -A", "git commit -qm c", "delete n.md"]),
    case("a note committed, a look, edited, committed, deleted, committed",
         ["write n.md fresh", "git add -A", "git commit -qm c", "look", "write n.md later",
          "git add -A", "git commit -qm c", "git rm -q notes/n.md", "git commit -qm c"]),
    case("a note renamed and renamed again, each committed, one look",
         ["git mv notes/b.md notes/m.md", "git commit -qm c",
          "git mv notes/m.md notes/c.md", "git commit -qm c"], {"b.md": None, "c.md": "newb"}),
    case("a note written, committed, taken out of git and ignored, one look, then edited",
         ["write n.md fresh", "git add -A", "git commit -qm c",
          "git rm -q --cached notes/n.md", "put .gitignore notes/n.md", "git add -A",
          "git commit -qm c", "look", {"n.md": "fresh"}, "write n.md later"],
         {"n.md": "later"}),
    case("staged, edited again, committed and stashed in one look, popped, committed",
         ["write a.md first", "git add -A", "write a.md later", "look", "git commit -qm c",
          "git stash -q", "look", {"a.md": "later", "a.copy-2.md": "first"},
          "git stash pop -q", "look", "git commit -qam all"],
         {"a.md": "later", "a.copy-2.md": "first"}),
    case("staged, edited again, committed, a look, stashed, popped, committed",
         ["write a.md first", "git add -A", "write a.md later", "look", "git commit -qm c",
          "look", {"a.md": "later"}, "git stash -q", "look", {"a.md": "later"},
          "git stash pop -q", "look", "git commit -qam all"], {"a.md": "later"}),
    case("staged, edited again, committed, stashed, popped in one look with a pull",
         ["write a.md first", "git add -A", "write a.md later", "look", "git commit -qm c",
          "look", "git stash -q", "look", "upstream b=up", "git pull -q --no-rebase",
          "git stash pop -q"], {"a.md": "later"}),
    case("staged, edited again, committed, a look, a hard reset",
         ["write a.md first", "git add -A", "write a.md later", "look", "git commit -qm c",
          "look", "git reset -q --hard"], {"a.md": "later"}),
    case("staged, a look, edited again, committed and stashed in one look, popped",
         ["write a.md first", "git add -A", "look", "write a.md later", "look",
          "git commit -qm c", "git stash -q", "look", "git stash pop -q"], {"a.md": "later"}),
    case("staged, edited again, committed and edited on in one look",
         ["write a.md first", "git add -A", "write a.md later", "look", "git commit -qm c",
          "write a.md last"], {"a.md": "last"}),
    case("two commits that leave an edit out in one look",
         ["write a.md first", "git add -A", "write a.md later", "look", "git commit -qm c",
          "write a.md last", "git add -A", "write a.md later", "git commit -qm c"],
         {"a.md": "later"}),
    case("a new note staged, edited again, committed and stashed in one look, popped",
         ["write n.md first", "git add -A", "write n.md later", "look", "git commit -qm c",
          "git stash -q", "look", "git stash pop -q"],
         {"n.md": "later", "n.copy-2.md": "first"}),
    case("an edit undone by hand, written again, stashed",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "look", "git checkout -q -- notes/a.md", "look", {"a.md": "first"},
          "write a.md later", "look", {"a.md": "later"}, "git stash -q"], {"a.md": "later"}),
    case("an edit undone by hand, written again, stashed, popped on a new branch",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "look", "git checkout -q -- notes/a.md", "look", "write a.md later", "look",
          "git stash -q", "look", "git checkout -q -b topic", "git stash pop -q",
          "git commit -qam rest"], {"a.md": "later"}),
    case("an edit undone by hand, written again and committed, reset away and back",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "look", "git checkout -q -- notes/a.md", "look", "write a.md later", "look",
          "git commit -qam all", "look", "git reset -q --hard HEAD~1", "look",
          "git reset -q --hard ORIG_HEAD"], {"a.md": "later"}),
    case("an edit undone by hand, an older branch and back, written again, stashed",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "look", "git checkout -q -- notes/a.md", "look", "git checkout -q older", "look",
          "git checkout -q main", "look", "write a.md later", "look", "git stash -q"],
         {"a.md": "later"}),
    case("two steps back by hand, one forward, reset",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "git add -A", "git commit -qm c", "look", "git checkout -q HEAD~1 -- notes/a.md",
          "look", "git checkout -q origin/older -- notes/a.md", "look", {"a.md": "olda"},
          "git checkout -q HEAD~1 -- notes/a.md", "look", {"a.md": "first"},
          "git reset -q --hard"], {"a.md": "later"}),
    case("a second clone's commit, another and its revert, pulled",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "elsewhere h/notes/a.md later",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main"], {"a.md": "first"}),
    case("a commit, another, its revert, rebased onto a change",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "git add -A", "git commit -qm c", "look", "git revert --no-edit HEAD", "look",
          {"a.md": "first"}, "upstream a=newa/up", "git pull -q --rebase"],
         {"a.md": "up/first"}),
    case("a commit, another and its revert in one look",
         ["write a.md first", "git add -A", "git commit -qm c", "write a.md later",
          "git add -A", "git commit -qm c", "git revert --no-edit HEAD"], {"a.md": "first"}),
    case("a deletion undone by hand on a detached HEAD",
         ["git checkout -q --detach", "look", "delete a.md", "look", {"a.md": None},
          "git checkout -q -- notes/a.md"]),
    case("a deletion undone by hand while a rebase stands open",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write a.md later",
          "git add -A", "git commit -qm c", "look", "upstream a=up", "git pull -q --rebase",
          "look", "delete k.md", "look", "git checkout -q -- notes/k.md"], {"a.md": "later"}),
    case("a text withdrawn in a second clone, then brought by am",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "elsewhere h/notes/a.md later",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main", "look", {"a.md": "first"},
          "git format-patch -q -1 -o ../p HEAD~1", "git am -q -3 ../p/*"], {"a.md": "later"}),
    case("a text withdrawn in a second clone, then checked out",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "elsewhere h/notes/a.md later",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main", "look", "git checkout -q HEAD~1"], {"a.md": "later"}),
    case("a commit and its revert pulled, later the revert reverted",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main", "look", {}, "git revert --no-edit HEAD"],
         {"a.md": "first"}),
    case("a commit and its revert pulled, later the commit picked",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main", "look", {}, "git cherry-pick HEAD~1"], {"a.md": "first"}),
    case("a commit and its revert pulled, later a hard reset to the commit",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main", "look", {}, "git reset -q --hard HEAD~1"],
         {"a.md": "first"}),
    *(case(f"committed and taken back by its file in one look, then {undo}",
           ["write a.md first", COMMIT, "look", "write a.md later", COMMIT, away, "look",
            {"a.md": "first"}, undo], {"a.md": "later"})
      for away, undo in (("git checkout -q HEAD~1 -- notes/a.md", STASH),
                         ("git checkout -q HEAD~1 -- notes/a.md", HARD),
                         ("git revert -n HEAD", "git revert --abort"))),
    case("committed and reverted without a commit, an older text put in, all thrown away",
         ["write a.md first", COMMIT, "look", "write a.md later", COMMIT, "git revert -n HEAD",
          "look", {"a.md": "first"}, "git checkout -q origin/older -- notes/a.md", "look",
          {"a.md": "olda"}, HARD], {"a.md": "later"}),
    case("two commits taken back by the file in one look, then a hard reset to the first",
         ["write a.md first", COMMIT, "look", "write a.md second", COMMIT, "write a.md third",
          COMMIT, "git checkout -q HEAD~2 -- notes/a.md", "look", {"a.md": "first"},
          f"{HARD} HEAD~1"], {"a.md": "second"}),
    *(case(f"committed and taken back by its file, edited, then {undo}",
           ["write a.md first", COMMIT, "look", "write a.md second", COMMIT,
            "git checkout -q HEAD~1 -- notes/a.md", "look", "write a.md third", "look",
            {"a.md": "third"}, undo], {"a.md": "third", "a.copy-2.md": "second"})
      for undo in (STASH, HARD)),
    *(case(f"a staged part committed, then the edit {name}",
           ["write a.md part", "git add notes/a.md", MINE, "look", {"a.md": "mine"},
            "git commit -qm part", *steps], {"a.md": "mine", **more})
      for name, steps, more in (
          ("with an amend", ["git commit -qa --amend --no-edit"], {}),
          ("with an amend, and edited again",
           ["git commit -qa --amend --no-edit", "look", "write a.md after"], {"a.md": "after"}),
          ("on top of it", [COMMIT], {}),
          ("stashed in the next look", ["look", STASH], {}),
          ("after a soft reset", ["git reset -q --soft HEAD~1", COMMIT],
           {"a.copy-2.md": "part"}),
          ("with an amend, and the branch left",
           ["git commit -qa --amend --no-edit", "git checkout -qb y origin/main"], {}),
          ("with an amend, and another note stashed",
           ["write b.md other", "git commit -q --amend --no-edit notes/a.md", STASH], {}))),
    case("a commit and its revert pulled, the text checked out by its path in that look",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git pull -q ../h main", "git checkout -q HEAD~1 -- notes/a.md"], {"a.md": "first"}),
    case("two commits and both reverts pulled, later the first picked",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "elsewhere h/notes/a.md later",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "git -C ../h revert --no-edit HEAD~2", "git pull -q ../h main", "look", {},
          "git cherry-pick HEAD~3"], {"a.md": "first"}),
    case("a commit, its revert and another commit pulled, later the first checked out",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "git -C ../h revert --no-edit HEAD",
          "elsewhere h/notes/a.md last", "git -C ../h commit -qam c", "git pull -q ../h main",
          "look", {"a.md": "last"}, "git checkout -q HEAD~2"],
         {"a.md": "last", "a.copy-2.md": "first"}),
    case("two commits pulled, later the first checked out",
         ["git clone -q . ../h", "elsewhere h/notes/a.md first",
          "git -C ../h commit -qam c", "elsewhere h/notes/a.md later",
          "git -C ../h commit -qam c", "git pull -q ../h main", "look", {"a.md": "later"},
          "git checkout -q HEAD~1"], {"a.md": "later"}),
    case("a note written, committed, removed, a link git ignores in its place, one look",
         ["write n.md fresh", "git add -A", "git commit -qm c", "git rm -q notes/n.md",
          "put .gitignore notes/n.md", "git add -A", "git commit -qm c",
          "link notes/n.md a.md"], {"n.md": "fresh"}),
    case("a note git ignores where a deleted one stood, another's deletion pulled",
         ["git clone -q . ../h", "git -C ../h rm -q notes/k.md", "git -C ../h commit -qm c",
          "git rm -q notes/k.md", "put .gitignore notes/k.md", "git add -A",
          "git commit -qm c", "look", "write k.md private", "look",
          "git pull -q --no-rebase ../h main"], {"k.md": None}),
    case("a note written, committed, removed, a link to nothing git ignores in its place, one look",
         ["write n.md fresh", "git add -A", "git commit -qm c", "git rm -q notes/n.md",
          "put .gitignore notes/n.md", "git add -A", "git commit -qm c",
          "link notes/n.md nowhere"], {"n.md": "fresh"}),
    case("another note stashed, then a commit, one look",
         ["write a.md first", "git add -A", "git commit -qm c", "look", "write b.md mine",
          "git stash -q", "write a.md later", "git add -A", "git commit -qm c"],
         {"a.md": "later"}),
    case("a text withdrawn and brought again in one look, edited, stashed",
         ["write a.md first", "git add -A", "git commit -qm c", "write a.md later",
          "git add -A", "git commit -qm c", "git revert --no-edit HEAD",
          "git revert --no-edit HEAD", "write a.md last", "look", {"a.md": "last"},
          "git stash -q"], {"a.md": "last"}),
    case("an edit undone by hand, its second copy edited as a note, written again",
         ["git checkout -q older", "look", "write a.md first", "git add -A",
          "git commit -qm c", "look", "write a.md later", "git add -A", "git commit -qm c",
          "look", "git revert --no-edit HEAD", "look", {"a.copy-2.md": "first"},
          "write a.copy-2.md first", "look", "write a.copy-2.md own", "look",
          "write a.md later"], {"a.copy-2.md": "own", "a.copy-3.md": "later"}),
    case("an edit undone by hand, written again while a rebase stands open, aborted",
         ["write a.md first", "write b.md mine", "git add -A", "git commit -qm c", "look",
          "write a.md later", "look", "git checkout -q -- notes/a.md", "look",
          "upstream b=theirs", "git pull -q --rebase", "look", "write a.md later", "look",
          {"a.md": "later", "b.md": "mine"}, "git rebase --abort"],
         {"a.md": "first", "b.md": "mine"}),
]

WORK_TREE = "git worktree add -q --detach ../other"
#: The branch moves here with no line in HEAD's log: another work tree moved it.
MOVED = [WORK_TREE, "git -C ../other update-ref refs/heads/main origin/older"]
OLD_TEXT = "git checkout -q HEAD~1 -- notes/a.md"

#: Small differences in what git did, each of which decides what goes home.
NEAR_MISSES = [
    case("a saved note git ignores since written anew on another branch",
         ["git checkout -qb x", "write n.md mine", "git add -A", "git commit -qm c", "look",
          TO_MAIN, "look", "put .gitignore n.md",
          "write n.md later"], {"n.md": "mine", "n.copy-2.md": "later"}),
    case("a text the clone began with whose branch is gone",
         ["git checkout -qb x", "write a.md theirs", COMMIT, "git push -q origin x",
          "clone -b x", "look", "git push -q origin --delete x", TO_MAIN, "look",
          "git checkout -q x"]),
    case("an edit undone by hand and a second commit on a detached head",
         ["write b.md mine", COMMIT, "look", "git checkout -q --detach", "look",
          "write b.md later", "look", "git checkout -q -- notes/b.md", "write k.md later",
          COMMIT], {"b.md": "later", "k.md": "later"}),
    case("two commits after an edit and a stash of another note in one look",
         ["write b.md mine", MINE, "look", "git stash push -q -- notes/b.md",
          "write a.md second", COMMIT, "write a.md third",
          COMMIT], {"a.md": "third", "b.md": "mine"}),
    case("a deletion put into the last commit",
         [*HOME_EDIT, "delete k.md",
          "git commit -q --amend -a --no-edit"], {"a.md": "mine", "k.md": None}),
    case("a patch with an older text",
         [TO_OLDER, "look", SOFT, "look", "git checkout -qb x", "git commit -qm old", "look",
          TO_MAIN, "look", "git format-patch -q -1 x -o ../p", "git am -q ../p/*"]),
    case("an edit undone by hand while a squash waits for its commit",
         ["git checkout -q -b side", "write k.md theirs", COMMIT, TO_MAIN,
          "git merge -q --squash side", "look", "write b.md mine", "look",
          "git checkout -q -- notes/b.md"], {"k.md": "theirs"}),
    case("a stash a pull and a pop that clashes settled with the pulled text",
         [MINE, "look", STASH, "upstream a=up", "git pull -q", POP, "look",
          "git checkout -q --ours notes/a.md"], {"a.md": "mine"}),
    case("an edit undone by hand while a stash holds another note",
         ["write b.md mine", "look", STASH, "look", MINE, "look",
          "git checkout -q -- notes/a.md"], {"b.md": "mine"}),
    case("an older text committed then a hard reset from a branch without the notes",
         [OLD_TEXT, "git commit -qm c", "look", {"a.md": "olda"}, TO_BARE, "look",
          f"{HARD} origin/main"], {"a.md": "olda"}),
    case("a second copy deleted and a note of its name written then a hard reset",
         [TO_OLDER, "look", MINE, "look", {"a.copy-2.md": "mine"}, "delete a.md", "look",
          "write a.copy-2.md own", "look", HARD], {"a.copy-2.md": "own"}),
    case("a second copy deleted and the note written anew then a hard reset",
         ["git checkout -qb x origin/older", "look", MINE, COMMIT, "look", TO_MAIN, "look",
          "delete a.md", COMMIT, "look", "git checkout -q x", "look", "delete a.md", COMMIT,
          "look", {"a.md": None}, "write a.md later", "git add -A", "git commit -qm c",
          "look", {"a.md": "later"}, TO_BARE, "look",
          f"{HARD} origin/main"], {"a.md": "later"}),
    case("an older text reset away and put in again with a stash of another note",
         [OLD_TEXT, "look", HARD, "look", "write b.md mine", "look", OLD_TEXT,
          "git stash push -q -- notes/b.md"], {"b.md": "mine"}),
    case("an older text stashed and dropped then put in again with a stash of another note",
         [OLD_TEXT, "look", STASH, "look", "git stash drop -q", "write b.md mine", "look",
          OLD_TEXT, "git stash push -q -- notes/b.md"], {"b.md": "mine"}),
    case("an older text stashed then an edit undone and the pop in one look",
         [OLD_TEXT, "look", STASH, "look", MINE, "look", "git checkout -q -- notes/a.md",
          POP], {"a.md": "mine"}),
    case("a merge that stops reset past the last commit",
         [*HOME_EDIT, "write b.md mine", COMMIT, "look", "upstream a=up", MERGE, "look",
          "write a.md both", "look", f"{HARD} HEAD~1"], {"a.md": "both", "b.md": "mine"}),
    case("a merge that stops ended by a forced checkout",
         [*HOME_EDIT, "upstream a=up", MERGE, "look", "write a.md both", "look",
          "git checkout -q -f main"], {"a.md": "both"}),
    case("a settled merge stashed",
         [*HOME_EDIT, "upstream a=up", MERGE, "look", "write a.md both", "git add -A", "look",
          STASH], {"a.md": "both"}),
    case("a merge aborted and the note written anew in one look",
         [*HOME_EDIT, "upstream a=up", MERGE, "look", "write a.md both", "look",
          "git merge --abort", "write a.md fresh"], {"a.md": "fresh"}),
    case("an older text a merge aborted then a reset",
         [OLD_TEXT, "git commit -qm c", "look", {"a.md": "olda"}, "upstream a=up", MERGE,
          "look", "write a.md both", "look", {"a.md": "both"}, "git merge --abort", "look",
          {"a.md": "olda"}, f"{HARD} HEAD~1"]),
    case("an edit right before a merge that stops put back at its abort",
         [*HOME_EDIT, "upstream a=up", "write b.md mine", MERGE, "look", "write b.md later",
          "look", {"a.md": "mine", "b.md": "later"}, "write b.md mine",
          "git merge --abort"], {"a.md": "mine", "b.md": "mine"}),
    case("two patches the second stops and is aborted",
         ["git checkout -q -b side", "write k.md side", COMMIT, "write a.md side", COMMIT,
          "git format-patch -q -2 -o ../p", "look", TO_MAIN, MINE, COMMIT, "look",
          "git am -q -3 ../p/*", "look", "write a.md both", "look",
          "git am --abort"], {"k.md": "side", "a.md": "side", "a.copy-2.md": "mine"}),
    case("a soft reset and an edit of the older text in one look",
         [TO_OLDER, "look", SOFT, "write a.md later"], {"a.copy-2.md": "later"}),
    case("a commit reset away and an edit of another note in one look",
         ["write b.md mine", COMMIT, "look", f"{HARD} HEAD~1",
          "write a.md later"], {"b.md": "mine", "a.md": "later"}),
    case("a stash then an edit committed on an older branch in one look",
         [MINE, "look", STASH, TO_OLDER, "write a.md later",
          COMMIT], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a commit then a stash in one look",
         [MINE, "look", "write a.md second", COMMIT, "write a.md third",
          STASH], {"a.md": "second"}),
    case("a new note stashed and written anew in one look",
         ["write n.md mine", "look", "git stash -q -u",
          "write n.md later"], {"n.md": "mine", "n.copy-2.md": "later"}),
    case("a rebase that leaves no commit then one in one look",
         [*HOME_EDIT, "upstream a=mine/up", REBASE, "write a.md later up",
          COMMIT], {"a.md": "up/later"}),
    case("a rebase that leaves no commit a plain reset and an edit in one look",
         [*HOME_EDIT, "upstream a=mine/up", REBASE, "git reset -q",
          "write a.md later up"], {"a.md": "up/later"}),
    case("a rebase of another branch then an edit in one look",
         [*HOME_EDIT, "git branch side origin/older", "git rebase -q origin/main side",
          "write a.md later"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a pull that takes a pushed edit back then an edit in one look",
         [*HOME_EDIT, "git push -q origin HEAD:main", "upstream a=newa", "git pull -q",
          "write a.md later"], {"a.md": "later"}),
    case("a later branch without the edit checked out then an edit in one look",
         [*HOME_EDIT, "git push -q origin HEAD:main", "upstream a=newa", "git fetch -q",
          "git checkout -q -b x origin/main",
          "write a.md later"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a stash popped on another branch and edited in one look",
         ["git checkout -q -b x", "write b.md side", COMMIT, MINE, "look", STASH, TO_MAIN,
          "look", POP, "write a.md later"], {"a.md": "later", "b.md": "side"}),
    case("an edit stashed and popped on an older branch in one look",
         ["write a.md newa mine", "look", STASH, TO_OLDER, POP],
         {"a.md": "mine/newa", "a.copy-2.md": "mine/olda"}),
    case("an edit stashed, popped and committed on an older branch in one look, edited on",
         ["write a.md newa mine", "look", STASH, TO_OLDER, POP, COMMIT, "write a.md more mine"],
         {"a.md": "mine/newa", "a.copy-2.md": "mine/more"}),
    case("an edit over a commit stashed and popped on main in one look",
         ["git checkout -q -b x", MINE, COMMIT, "look", "write a.md mine top", "look", STASH,
          TO_MAIN, POP], {"a.md": "top/mine", "a.copy-2.md": "top/newa"}),
    case("an edit carried to a branch with the same text and edited on in one look",
         ["write a.md newa mine", "look", "git checkout -q -b x", "write a.md newa more"],
         {"a.md": "more/newa"}),
    case("an edit stashed, a pull and the pop in one look",
         ["write a.md newa mine", "look", "upstream a=newer", STASH, "git pull -q", POP],
         {"a.md": "mine/newer"}),
    case("a merge settled and committed in one look where home has the other side",
         ["git checkout -q -b side", MINE, COMMIT, "look", TO_MAIN, "upstream a=up",
          "git pull -q", "look", "git merge -q side", "write a.md both",
          "git commit -qam m"], {"a.md": "both"}),
    case("a pulled note edited and committed in one look",
         ["upstream a=pulled", "git pull -q", "look", MINE, COMMIT], {"a.md": "mine"}),
    case("an older branch a soft reset an edit and a commit",
         [TO_OLDER, "look", SOFT, "look", "write a.md later",
          COMMIT], {"a.copy-2.md": "later"}),
    case("a rebase quit then a new edit of the other text",
         [*HOME_EDIT, "upstream a=up", REBASE, "look", "git rebase --quit", HARD, "look",
          "write a.md later"], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("a new text that stands in another note",
         [*HOME_EDIT, "write a.copy-2.md other", "look", "write a.md other"],
         {"a.md": "mine", "a.copy-2.md": "other"}),
    case("a stash popped and edited whose text stands in another note",
         [*HOME_EDIT, "write a.md other", STASH, "write a.copy-2.md other", "look", POP,
          "write a.md later"], {"a.md": "later", "a.copy-2.md": "other"}),
    case("a merged note changed by a pull then edited",
         ["git checkout -q -b side", MINE, COMMIT, "look", TO_MAIN, "write b.md mine", COMMIT,
          "git merge -q side", "look", "git push -q origin main",
          "git -C ../origin reset -q --hard", "upstream a=up", "git pull -q", "look",
          "write a.md later"], {"a.md": "later", "b.md": "mine"}),
    case("another branch's text committed and deleted in one look",
         ["git checkout -q -b x", "write a.md theirs", COMMIT, "git push -q origin x",
          "clone", "look", TO_OLDER, "look", "upstream a=v1", "git fetch -q", SOFT, "look",
          "git checkout -q origin/x -- notes/a.md", "git commit -qm t",
          "git rm -q notes/a.md"], {"a.md": None}),
    case("a staged edit hidden in one look",
         [MINE, "git add -A", "git update-index --skip-worktree notes/a.md",
          "delete a.md"], {"a.md": "mine"}),
    case("a hidden note no longer hidden and not written yet",
         ["git sparse-checkout set --no-cone nothing", "look",
          "git update-index --no-skip-worktree notes/a.md"]),
    case("a note a merge brings hidden and written anew",
         ["git checkout -q -b side", MINE, "write b.md side", COMMIT, "look", TO_MAIN,
          "write b.md other", COMMIT, "look", "git sparse-checkout set --no-cone nothing",
          "look", "git merge -q side", "look",
          "write a.md later"],
         {"a.md": "mine", "a.copy-2.md": "later", "b.md": "side", "b.copy-2.md": "other"}),
    case("a conflict whose file is deleted",
         [*HOME_EDIT, "upstream a=up", MERGE, "look", "delete a.md"], {"a.md": "mine"}),
    case("a file the look couldn't read then deleted two looks later",
         [*HOME_EDIT, "unreadable a.md", TO_OLDER, "look", "unreadable", TO_MAIN, "look",
          "look", "delete a.md"], {"a.md": None}),
    case("an edit undone by hand and a commit on a head detached in one look",
         ["write b.md mine", "look", "git checkout -q --detach",
          "git checkout -q -- notes/b.md", "write k.md later",
          COMMIT], {"b.md": "mine", "k.md": "later"}),
    case("an older text committed pushed and built on in one look on a detached head",
         ["git -C ../origin reset -q --hard", "git checkout -q --detach", "look",
          "git checkout -q origin/older -- notes/b.md", "git commit -qm c",
          "git push -q origin HEAD:main", "git -C ../origin reset -q --hard",
          "upstream k=theirs", "git fetch -q"], {"b.md": "oldb"}),
    case("a new note deleted before the first commit of an orphan branch in one look",
         ["git checkout -q --orphan o", "look", "write n.md fresh", "look", "delete n.md",
          "git add -A", "git commit -qm c"], {"n.md": "fresh"}),
    case("a branch moved from another work tree and a deletion in one look",
         [*MOVED, "delete a.md"]),
    case("a branch moved from another work tree and a deletion committed in one look",
         [*MOVED, "delete a.md", COMMIT]),
    case("a branch moved from another work tree then an edit committed in one look",
         [*MOVED, HARD, MINE, COMMIT], {"a.copy-2.md": "mine"}),
    case("two picks the second stops and is aborted",
         ["git checkout -q -b side", "write k.md side", COMMIT, "write a.md side", COMMIT,
          "look", TO_MAIN, MINE, COMMIT, "look", "git cherry-pick side~1 side", "look",
          "write a.md both", "look", {"k.md": "side", "a.md": "side", "a.copy-2.md": "both"},
          "git cherry-pick --abort"], {"k.md": "side", "a.md": "side", "a.copy-2.md": "mine"}),
    case("a deletion committed before the first look at a clone of another branch",
         ["git checkout -q -b x", "write a.md theirs", COMMIT, "git push -q origin x",
          "clone -b x", "git rm -q notes/b.md", "git commit -qm d"], {"b.md": None}),
    case("a commit and one with an older text in one look",
         [*HOME_EDIT, "write a.md second", COMMIT, "git checkout -q HEAD~2 -- notes/a.md",
          COMMIT], {"a.md": "newa", "a.copy-2.md": "second"}),
    *(case(f"an edit stashed, a rebase, the edit popped, {name}",
           [*ACROSS, *steps, "look", {"a.md": "up/mine", "b.md": "mb"}, "write a.md later up"],
           {"a.md": "up/later", "b.md": "mb"})
      for name, steps in (
          ("a look between each", [STASH, "look", REBASE, "look", POP]),
          ("a look after the stash", [STASH, "look", REBASE, POP]),
          ("a look after the rebase", [STASH, REBASE, "look", POP]),
          ("two rebases", [STASH, "look", REBASE, "look", "upstream k=uk", REBASE, "look", POP]))),
    case("the same, the note then deleted",
         [*ACROSS, STASH, "look", REBASE, "look", POP, "look", "git rm -qf notes/a.md",
          "git commit -qm d"], {"a.md": None, "b.md": "mb"}),
    case("an edit stashed by a rebase that stops at another note",
         [*ACROSS, "upstream b=ub", f"{REBASE} --autostash", "look", "write b.md both",
          "git add -A", "git rebase --continue", "look", "write a.md later up"],
         {"a.md": "up/later", "b.md": "both"}),
    case("an edit stashed, the commit under it amended, a rebase, the edit popped",
         [*ACROSS, STASH, "look", "write b.md mc", AMEND, "look", REBASE, "look", POP],
         {"a.md": "up/mine", "b.md": "mc"}),
    case("an edit stashed, the note amended under it, the edit popped",
         ["write a.md newa first", COMMIT, "look", "write a.md mine first", "look", STASH,
          "look", "write a.md newa second", AMEND, "look", POP], {"a.md": "second/mine"}),
    case("an edit stashed on a branch, popped on one without what it was made from",
         ["git checkout -qb f", "write a.md newa first", COMMIT, "look", "write a.md mine first",
          "look", STASH, "look", TO_MAIN, "look", POP],
         {"a.md": "first/mine", "a.copy-2.md": "mine"}),
    *(case(f"an edit in a stopped rebase thrown away by --skip, {name}",
           [*TWO_STOPS, "write a.md mine up", "look", "git rebase --skip", "look", *steps],
           {"a.md": "up/ma", "a.copy-2.md": "up/mine", "b.md": "mb", "k.md": "mk"})
      for name, steps in (
          ("which stops again", []),
          ("to its end", ["write k.md mk", "git add -A", "git rebase --continue"]))),
    case("an edit in a stopped rebase that --continue takes, which stops again",
         [*TWO_STOPS, "write a.md newa mine", "look", "write b.md mb", "git add -A",
          "git rebase --continue"], {"a.md": "mine/ma", "b.md": "mb", "k.md": "mk"}),
    case("an edit amended into a stopped rebase in one look, and another",
         [*TWO_STOPS, *SETTLE_B, "git rebase --continue", "look", "write k.md mk", "git add -A",
          "git commit -qm s", "look", "write a.md mine up", AMEND, "look",
          {"a.md": "up/mine", "b.md": "mb", "k.md": "mk"}, "write a.md later up", AMEND, "look",
          "git rebase --continue"], {"a.md": "up/later", "b.md": "mb", "k.md": "mk"}),
    case("two commits by hand in the look that ends a rebase",
         ["write a.md ma", COMMIT, "write b.md mb", COMMIT, "look", "upstream a=newa/up b=ub",
          REBASE, "look", *SETTLE_B, "write a.md mine up", COMMIT, "git rebase --continue"],
         {"a.md": "up/mine", "b.md": "mb"}),
    case("an edit seen in a stopped rebase, amended and rebased to its end in one look",
         ["write b.md mb", COMMIT, "write a.md mine", COMMIT, "look", "upstream b=ub", REBASE,
          "look", *SETTLE_B, "write a.md newa e", "look", {
              "a.md": "mine", "a.copy-2.md": "e/newa", "b.md": "mb"},
          AMEND, "git rebase --continue"], {"a.md": "e/mine", "b.md": "mb"}),
    case("two stash entries alike where the pop clashes",
         [MINE, "write b.md first", "look", STASH, "look", MINE, "write b.md second", "look",
          STASH, "look", {"a.md": "mine", "b.md": "first", "b.copy-2.md": "second"},
          "upstream a=ua b=newb/up", MERGE, "look", POP],
         {"a.md": "mine", "b.md": "first", "b.copy-2.md": "up/second"}),
    *(case(f"commits made one by a soft reset to HEAD~{count}, then an edit, in one look",
           [MINE, COMMIT, "write a.md later", COMMIT, "look",
            f"git reset -q --soft HEAD~{count}", COMMIT, "write a.md last"], {"a.md": "last"})
      for count in (1, 2)),
    *(case(f"an edit where a rebase stopped for one, thrown away by --skip, {name}",
           [*TWO_NOTES, rebase_list(change), "write a.md mine up", "look",
            {"a.md": "up/mine", "k.md": "mk"}, SKIP, *steps],
           {"a.md": "up/mine", "a.copy-2.md": f"up/{beside}", "k.md": "mk"})
      for name, change, steps, beside in (
          ("which stops again", "s/^pick/edit/", [], "ma"),
          ("to its end", "1s/^pick/edit/", [], "ma"),
          ("and another edit in that look", "1s/^pick/edit/", ["write a.md later up"], "later"))),
    *(case(f"an edit in the look a rebase stops at another note, thrown away by {how}",
           ["write a.md ma", COMMIT, "write b.md mb", COMMIT, "write k.md mk", COMMIT, "look",
            "upstream a=newa/up b=ub k=uk", REBASE, "write a.md mine up", "look", how],
           {"a.md": "up/mine", "a.copy-2.md": "up/ma", "b.md": "mb", "k.md": "mk"})
      for how in (SKIP, HARD)),
    case("an edit at a second fixup that clashes, thrown away by --skip",
         [*CLASHING_FIXUP, "write a.md mine up", "look", SKIP],
         {"a.md": "up/mine", "a.copy-2.md": "up/m2", "k.md": "mk"}),
    *(case(f"an edit at a clash, thrown away by --skip, which stops again at once, {name}",
           [*CLASHING_NOTES, begin, "look", "write a.md mine x", "look",
            {"a.md": "f/m1", "a.copy-2.md": "x/mine", "b.md": "mb"}, SKIP, *steps],
           {"a.md": has, "a.copy-2.md": "x/mine", "b.md": "mb"})
      for name, begin, steps, has in (
          ("the note changed by the next step", "git rebase -q origin/main", [], "f/ua"),
          ("the same with --apply", "git rebase -q --apply origin/main", [], "f/ua"),
          ("and another edit in that look", "git rebase -q origin/main",
           ["write a.md later y"], "y/later"))),
    *(case(f"a new note in a stopped rebase, {name}, then edited on in that look",
           ["write a.md m1", COMMIT, *more, "look", "upstream a=ua b=ub", REBASE, "look",
            "write n.md fresh", "look", *steps, "write n.md later"],
           {"a.md": "m1", "n.md": "later", **has})
      for name, more, steps, has in (
          ("--skip, which stops again", ["write b.md mb", COMMIT], [SKIP], {"b.md": "mb"}),
          ("--skip to its end", [], [SKIP], {}),
          ("--continue", ["write b.md mb", COMMIT],
           ["write a.md m1", "git add notes/a.md", GO_ON], {"b.md": "mb"}))),
    *(case(f"an edit at a clash in a row of picks, thrown away by --skip, {name}",
           [*PICKS, "git cherry-pick --skip", *steps],
           {"a.md": "f/m1", "a.copy-2.md": "x/mine", "a.copy-3.md": beside, "b.md": "mb"})
      for name, steps, beside in (
          ("the note changed by the next pick", [], "f/ua"),
          ("and another edit in that look", ["write a.md later y"], "y/later"))),
    case("an edit at a second fixup that clashes, taken by --continue",
         [*CLASHING_FIXUP, "write a.md mine up", "look", "write k.md mk", "git add -A", GO_ON],
         {"a.md": "up/mine", "k.md": "mk"}),
    case("an edit at a clash, edited on and taken by --continue, a squash after it",
         ["write b.md mb", COMMIT, "look", "write k.md mk", COMMIT, "look", "upstream b=ub",
          "git fetch -q", rebase_list("2s/^pick/squash/"), "look", MINE, "look",
          "write a.md later", "write b.md mb", "git add -A", GO_ON],
         {"a.md": "later", "b.md": "mb", "k.md": "mk"}),
    case("an edit amended where a rebase stopped, a look before its end",
         ["write a.md ma", COMMIT, "look", "write k.md mk", COMMIT, "look",
          "upstream a=newa/up k=uk", "git fetch -q", rebase_list("1s/^pick/edit/"),
          "write a.md mine up", "look", AMEND, "look", GO_ON, "look", "write a.md later up",
          "write k.md mk", "git add -A", GO_ON], {"a.md": "up/later", "k.md": "mk"}),
    *(case(f"a stash, {name}, then its pop and a commit in one look",
           [*before, MINE, "look", STASH, "look", "upstream a=newa/top", pull, *between,
            POP, COMMIT], {"a.md": "top/mine", **more})
      for name, before, pull, between, more in (
          ("a pull", [], "git pull -q", ["look"], {}),
          ("a pull in that look too", [], "git pull -q", [], {}),
          ("a rebase", ["write b.md mb", COMMIT, "look"], REBASE, ["look"], {"b.md": "mb"}))),
    *(case(f"a stash popped, edited on and committed in one look, {name}",
           ["write b.md mb", COMMIT, MINE, "look", STASH, "look", *steps],
           {"a.md": "later", "b.md": b})
      for name, steps, b in (
          ("by a commit", [POP, "write a.md later", COMMIT], "mb"),
          ("by an amend", [POP, "write a.md later", AMEND], "mb"),
          ("after another commit", ["write b.md mc", COMMIT, POP, "write a.md later", COMMIT],
           "mc"),
          ("then rebased", ["upstream z=uz", POP, "write a.md later", COMMIT, REBASE],
           "mb"),
          ("its branch left", ["git checkout -q -b x", POP, "write a.md later", COMMIT,
                               TO_MAIN], "mb"))),
    *(case(f"a commit, then a pop of home's edit on another branch, {name}",
           [MINE, "look", STASH, "look", "write a.md later", COMMIT,
            "git checkout -q -b x HEAD~1", POP, *steps],
           {"a.md": "mine", "a.copy-2.md": "later"})
      for name, steps in (("left open", []), ("committed", [COMMIT]))),
    *(case(f"a pull of a note, then an edit, a commit and an amend in one look, {name}",
           ["upstream a=newa/top", REBASE, "look", "write a.md mine top", COMMIT, *steps],
           {"a.md": f"top/{last}"})
      for name, steps, last in (
          ("the note as it was", ["git commit -q --amend -m again"], "mine"),
          ("more of the edit", ["write a.md later top", AMEND], "later"),
          ("twice", ["write a.md later top", AMEND, "write a.md last top", AMEND], "last"),
          ("and edited on", ["git commit -q --amend -m again", "write a.md later top"], "later"),
          ("stashed and popped before it", ["write a.md later top", STASH, POP, AMEND], "later"))),
    case("a stash popped and stashed again, then another edit committed",
         [MINE, "look", STASH, "look", POP, STASH, "write a.md later", COMMIT],
         {"a.md": "mine", "a.copy-2.md": "later"}),
    *(case(f"an edit {name} and joined by a fixup of another note in one look",
           ["write a.md m1", COMMIT, "look", MINE, "look", "write a.md later", *how,
            "write b.md mb", "git commit -qa --fixup HEAD", "git fetch -q",
            "git -c sequence.editor=true rebase -q -i --autosquash origin/main"],
           {"a.md": last, "b.md": "mb"})
      for name, how, last in (
          ("committed", ["git commit -qam two"], "later"), ("amended", [AMEND], "later"),
          ("committed, amended", ["git commit -qam two", "write a.md last", AMEND], "last"))),
    case("a commit, its amend and a fixup of the same note, joined in one look",
         ["write a.md m1", COMMIT, "write a.md m2", AMEND, "write a.md m3",
          "git commit -qa --fixup HEAD", "git fetch -q",
          "git -c sequence.editor=true rebase -q -i --autosquash origin/main"], {"a.md": "m3"}),
    *(case(f"a stash, a pull with a rebase, {name} and the pop",
           [*ACROSS[:-1], STASH, "look", ACROSS[-1], REBASE, how, "look", POP],
           {"a.md": "up/mine", "b.md": "mb"})
      for name, how in (("a new branch", "git checkout -q -b f"),
                        ("the branch renamed", "git branch -m f"))),
    *(case(f"an edit where a rebase stopped at the commit it began on, {name}",
           ["write b.md mb", COMMIT, "look", "git fetch -q", rebase_list("1s/^pick/edit/"),
            "look", MINE, "look", *steps], {"b.md": "mb", **home})
      for name, steps, home in (
          ("thrown away by --skip", [SKIP], {"a.md": "mine"}),
          ("thrown away by --skip and written anew", [SKIP, "write a.md later"],
           {"a.md": "mine", "a.copy-2.md": "later"}),
          ("thrown away by --skip, and a hard reset", [SKIP, HARD], {"a.md": "mine"}),
          ("thrown away by --abort", ["git rebase --abort"], {}))),
    case("a commit skipped that held a note's change, and that note edited at the next stop",
         ["write a.md m1", "write b.md mb", COMMIT, "write b.md mb2", COMMIT, "look",
          "upstream b=ub", REBASE, "look", SKIP, "look", MINE],
         {"a.md": "m1", "a.copy-2.md": "mine", "b.md": "mb2"}),
    *(case(f"a second commit of a note and a rebase that stops at the first for another note{name}",
           ["write a.md m1", "write k.md mk", COMMIT, "look", "write a.md m2", COMMIT,
            "upstream k=uk", "git fetch -q", f"git rebase -q {how} origin/main", "look",
            {"a.md": "m2", "k.md": "mk"}, "write k.md both", "git add -A", GO_ON],
           {"a.md": "m2", "k.md": "both"})
      for name, how in (("", "--merge"), (", by --apply", "--apply"))),
    case("a fixup that clashes before a later commit is replayed",
         ["write a.md m1", COMMIT, "look", "write a.md m2", "write k.md k1", COMMIT, "look",
          "write k.md k2", "git commit -qa --fixup HEAD~1", "look", "upstream a=newa/up",
          "git fetch -q", "git -c sequence.editor=true rebase -q -i --autosquash origin/main",
          "look", {"a.md": "m2", "a.copy-2.md": "up/m1", "k.md": "k2"},
          "write k.md k2", "git add -A", GO_ON, "write k.md k2", "git add -A", GO_ON],
         {"a.md": "up/m2", "k.md": "k2"}),
    case("a pick of what HEAD has, over an open edit written in that look",
         ["write a.md m1", COMMIT, "look", MINE, "look", "write a.md later",
          "git cherry-pick HEAD"], {"a.md": "later"}),
    case("two fixups joined over origin's change of the note",
         ["write a.md m1", "git commit -qam one", "write a.md m2", "git commit -qam 'fixup! one'",
          "write a.md m3", "git commit -qam 'fixup! one'", "look", "upstream a=newa/up",
          "git fetch -q", "git rebase -q -i --autosquash origin/main"], {"a.md": "up/m3"}),
    case("another note's staged part in a stash by its path, popped where the edit isn't",
         ["write a.md newa p", "git add -A", "write a.md q p", "write b.md mb", "look",
          "git stash push -- notes/b.md", "look", *ON_TOPIC, POP],
         {"a.md": "p/q", "a.copy-2.md": "p/newa", "b.md": "mb"}),
    *(case(f"another note's staged part stashed and the edit {name} in one look, then popped",
           ["write b.md mb", *before, "write a.md newa p", "git add -A", "write a.md q p",
            "write k.md mk", "look", "upstream c=uc", "git stash push -- notes/k.md",
            *took, "look", TO_MAIN, "look", POP],
           {"a.md": "p/q", "a.copy-2.md": "p/newa", "b.md": "mb", "k.md": "mk"})
      for name, before, took in (
          ("committed on a branch", [COMMIT], ["git checkout -q -b topic", "git commit -qam q"]),
          ("amended into a commit", [COMMIT], ["git checkout -q -b topic", AMEND]),
          ("committed and rebased", [COMMIT],
           ["git checkout -q -b topic", "git commit -qam q", REBASE]))),
    *(case(f"an edit written on, stashed and a pull {name} in one look, then popped",
           ["write a.md newa p", COMMIT, "look", "write a.md q p", "look", "upstream b=ub",
            "write a.md q2 p", STASH, pull, "look", POP], {"a.md": "p/q2"})
      for name, pull in (("with a rebase", REBASE), ("with a merge", MERGE))),
    case("an edit written on and stashed, and another text committed in one look, then popped",
         [MINE, "look", "write a.md later", STASH, "write a.md last", *ON_TOPIC, POP],
         {"a.md": "mine", "a.copy-2.md": "last", "a.copy-3.md": "later"}),
    case("the staged part and the rest stashed apart in one look",
         ["write a.md newa p", "git add -A", "write a.md q p", "look", "git stash push --staged",
          STASH, "look", OLDER_POP], {"a.md": "p/q", "a.copy-2.md": "p/newa"}),
    *(case(f"a helper's stash popped here, the edit {name}",
           [MINE, "look", *HELPERS_STASH, *steps], {"a.md": "mine", "a.copy-2.md": "helper"})
      for name, steps in (
          ("committed on another branch", ["look", *ON_TOPIC, POP]),
          ("stashed", ["look", STASH, "look", OLDER_POP]),
          ("stashed in that look", [STASH, "look", OLDER_POP]),
          ("committed on another branch in that look", [*ON_TOPIC, POP]))),
    case("two stashes that changed places, popped where the first isn't",
         [MINE, "look", STASH, "look", "write a.md later", "look", STASH, OLDER_POP, "look",
          *ON_TOPIC, "upstream a=newa/up", "git pull -q", "look", POP],
         {"a.md": "mine", "a.copy-2.md": "up/later"}),
    case("an edit stashed and an older stash popped in one look, then that edit popped",
         [MINE, "look", STASH, "look", "write a.md later", STASH, OLDER_POP, "look",
          {"a.md": "mine"}, STASH, "look", OLDER_POP], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("an edit committed on a branch, another stashed on main in that look, and popped",
         [MINE, "look", "git checkout -q -b topic", COMMIT, TO_MAIN, "write a.md later", STASH,
          "look", POP], {"a.md": "mine", "a.copy-2.md": "later"}),
    case("an edit written on, staged and stashed in one look, then popped",
         [MINE, "look", "write a.md later", "git add -A", STASH, "look", POP], {"a.md": "later"}),
    *(case(f"an edit written on and put into a clash by {name} in one look",
           [MINE, "look", "upstream a=ua", "write a.md later", *pull, "look", "write a.md both",
            *steps], {"a.md": "both"})
      for name, pull, steps in (
          ("a pull with an autostash", ["git pull -q --rebase --autostash"], ["git add -A"]),
          ("a pull that merges with an autostash", ["git pull -q --no-rebase --autostash"],
           [COMMIT]),
          ("a stash, a pull and a pop", [STASH, "git pull -q", POP], ["git add -A"]),
          ("an autostash that is dropped before git add", ["git pull -q --rebase --autostash"],
           ["git stash drop", "git add -A"]))),
    case("two edits written on, a pull with an autostash merges one and clashes in the other",
         [MINE, "write b.md minb", "look", "upstream a=ua", "upstream b=newb/top",
          "write a.md later", "write b.md B", "git pull -q --rebase --autostash", "look",
          "write a.md both", "git add -A"], {"a.md": "both", "b.md": "top/B"}),
    *(case(f"an edit written on and put away in the look of {name} that clashes",
           ["write a.md first", COMMIT, "look", MINE, "look", {"a.md": "mine"}, "upstream a=ua",
            "write a.md later", *pull, "look", "write a.md settled", "git add -A", *steps, "look",
            "write a.md both", "git add -A"], {"a.md": "both"})
      for name, pull, steps in (
          ("a pull with an autostash", ["git pull -q --no-rebase --autostash"], [COMMIT]),
          ("a rebase with an autostash", ["git pull -q --rebase --autostash"],
           ["git rebase --continue"]),
          ("a pull after a stash", [STASH, "git pull -q --no-rebase"], [COMMIT, "look", POP]),
          ("a rebase after a stash", [STASH, REBASE], ["git rebase --continue", "look", POP]))),
    *(case(f"an edit written on and put away, {name} merges its note and clashes in another",
           ["write a.md first", COMMIT, "look", "write b.md minb", "look", "upstream a=ua",
            "upstream b=newb/top", "write b.md B", *pull, "look", "write a.md settled",
            "git add -A", *steps], {"a.md": "settled", "b.md": "top/B"})
      for name, pull, steps in (
          ("a pull with an autostash", ["git pull -q --no-rebase --autostash"], [COMMIT]),
          ("a pull after a stash", [STASH, "git pull -q --no-rebase"], [COMMIT, "look", POP]),
          ("a rebase after a stash", [STASH, REBASE], ["git rebase --continue", "look", POP]))),
    *(case(f"a helper's stash, home's edit committed on a branch and {name} that clashes, one look",
           ["write a.md first", COMMIT, "look", MINE, "look", "git worktree add -q ../w -b helper",
            "write ../w/notes/a.md H", "git -C ../w stash", "git checkout -q -b topic", COMMIT,
            TO_MAIN, "upstream a=ua", pull, "look", "write a.md settled", "git add -A", done,
            "look", POP, "look", "write a.md both", "git add -A"],
           {"a.md": "mine", "a.copy-2.md": "both"})
      for name, pull, done in (("a pull", "git pull -q --no-rebase", COMMIT),
                               ("a rebase", REBASE, "git rebase --continue"))),
    case("a helper's stash popped into a clash, home's edit committed on a branch in that look",
         ["write a.md newa c", "look", "git worktree add -q ../w -b helper",
          "write ../w/notes/a.md H", "git -C ../w stash", "git checkout -q -b topic", COMMIT,
          TO_MAIN, "upstream a=ua", "git pull -q", POP, "look", "write a.md both",
          "git add -A"], {"a.md": "c/newa", "a.copy-2.md": "both"}),
    case("an edit stashed where another was dropped before HEAD left and came back in that look",
         [MINE, "look", STASH, "git stash drop", TO_OLDER, TO_MAIN, "write a.md other", STASH,
          "look", POP], {"a.md": "mine", "a.copy-2.md": "other"}),
    case("a stash's clash settled two looks after its entry was dropped",
         [MINE, "look", STASH, "look", "upstream a=ua", "git pull -q", POP, "look",
          "git stash drop", "look", "look", "write a.md both", "git add -A"], {"a.md": "both"}),
    case("a stash popped into a clash and dropped in one look, then settled",
         [MINE, "look", STASH, "look", "upstream a=ua", "git pull -q", POP, "git stash drop",
          "look", "write a.md both", "git add -A"], {"a.md": "both"}),
    case("a rebase quit in its clash, settled after a look",
         [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look", "git rebase --quit", "look",
          "write a.md both", "git add -A"], {"a.md": "both"}),
    case("a stash popped and committed after a commit of the note on another branch, one look",
         [MINE, "look", "write a.md more", STASH, "look", "git checkout -q -b topic",
          "write a.md topics", COMMIT, TO_MAIN, POP, COMMIT],
         {"a.md": "more", "a.copy-2.md": "topics"}),
    # What an aborted command gave home and a branch still has stays, beside what comes back.
    *(case(f"work committed in a stopped rebase, {name}, the rebase aborted{when}",
           [*KEPT_ON, *steps, "git rebase --abort"], home)
      for when, look in ((" after a look", ["look"]), (" in that look", []))
      for name, steps, home in (
          ("the branch backup made", ["git commit -qm s", *look, "git branch backup", *look],
           RESCUED),
          ("on a branch of its own", ["git checkout -q -b rescue", "git commit -qm s", *look],
           RESCUED),
          ("on no branch", ["git commit -qm s", *look], {"a.md": "mine"}))),
    *(case(f"another note edited and committed in a stopped rebase, {name}, the rebase aborted",
           ["write b.md minb", COMMIT, "look", "upstream b=ub", REBASE, "look", "write a.md mine",
            "write b.md both", "git add -A", "git commit -qm s", "look", *branch,
            "git rebase --abort"], home)
      for name, branch, home in (
          ("the branch backup made", ["git branch backup", "look"],
           {"a.copy-2.md": "mine", "b.md": "minb", "b.copy-2.md": "both"}),
          ("on no branch", [], {"b.md": "minb"}))),
    case("a deletion committed in a stopped rebase and kept on a branch, the rebase aborted",
         [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look", "delete k.md", "look",
          "write a.md both", "git add -A", "git commit -qm s", "look", "git branch backup",
          "look", "git rebase --abort"],
         {"a.md": "mine", "a.copy-2.md": "both"}),
    case("a note git merged in a rebase and kept on a branch, the rebase aborted",
         ["write k.md mink", COMMIT, MINE, COMMIT, "look", "upstream k=newk/top", "upstream a=ua",
          REBASE, "look", "git branch backup", "look", "git rebase --abort"],
         {"a.md": "mine", "k.md": "mink", "k.copy-2.md": "top/mink"}),
    *(case(f"git's next step over a settled clash{how}, a branch made, the rebase aborted{when}",
           [*NEXT_OVER, f"git rebase -q {start} origin/main", *SETTLE_FIRST, GO_ON, *look,
            "git branch backup", *look, ABORT], NEXT_KEPT)
      for how, start in (("", "--merge"), (" by --apply", "--apply"))
      for when, look in ((" after a look", ["look"]), (" in that look", []))),
    case("git's next step over a settled clash, on no branch, the rebase aborted",
         [*NEXT_OVER, "git rebase -q origin/main", *SETTLE_FIRST, GO_ON, "look", ABORT],
         {"a.md": "m1/m2", "b.md": "minb"}),
    *(case(f"a fixup over a settled clash, a branch made, the rebase aborted{when}",
           [MINE, "git commit -qam one", "write k.md mink", "git commit -qam 'fixup! one'",
            "write b.md minb", COMMIT, "look", "upstream a=ua", "upstream b=ub", "git fetch -q",
            "git rebase -q -i --autosquash origin/main", "look", "write a.md both",
            "write n.md new", "git add -A", GO_ON, *look, "git branch backup", *look, ABORT],
           {**RESCUED, "b.md": "minb", "k.md": "mink"})
      for when, look in ((" after a look", ["look"]), (" in that look", []))),
    case("an older text put back in a stopped rebase and kept on a branch, the rebase aborted",
         [*OLDER_THERE, "git checkout -q one -- notes/k.md", "look", "git commit -qm s", "look",
          *KEEP, ABORT],
         {"a.md": "mine", "a.copy-2.md": "both", "k.md": "two", "k.copy-2.md": "one"}),
    case("a commit reverted in a stopped rebase and kept on a branch, the rebase aborted",
         [*OLDER_THERE, "git commit -qm s", "look", "git revert --no-edit two", "look", *KEEP,
          ABORT],
         {"a.md": "mine", "a.copy-2.md": "both", "k.md": "two", "k.copy-2.md": "one"}),
    case("a rebase stopped between two commits of a note, a branch made, the rebase aborted",
         ["write k.md one", COMMIT, "look", MINE, COMMIT, "look", "write k.md two", COMMIT,
          "look", "upstream a=ua", REBASE, "look", *KEEP, ABORT],
         {"a.md": "mine", "k.md": "two", "k.copy-2.md": "one"}),
    case("a rebase over old commits as they are, a branch at an older text, its command fails",
         ["write k.md two", COMMIT, "look", "write k.md one", COMMIT, "git branch one", "look",
          "write k.md two", COMMIT, "look", "write b.md minb", COMMIT, "look",
          "git rebase -q -x 'git diff --quiet HEAD~1 -- notes/b.md' HEAD~4", "look", ABORT],
         {"k.md": "two", "b.md": "minb"}),
    case("a clash settled by origin's own text and kept on a branch, the rebase aborted",
         [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look",
          "git checkout -q origin/main -- notes/a.md", "write n.md new", "look", "git add -A",
          "git commit -qm s", "look", *KEEP, ABORT], {"a.md": "mine", "n.md": "new"}),
    case("a settled clash taken back by its file alone and kept on a branch, the rebase aborted",
         [*KEPT_ON, "git commit -qm s", "look", "git checkout -q HEAD~1 -- notes/a.md", "look",
          "git commit -qm t", "look", *KEEP, ABORT],
         {"a.md": "mine", "a.copy-2.md": "ua", "n.md": "new"}),
    case("an older text of origin's put back in a stopped rebase, kept on a branch, then aborted",
         [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look",
          "git checkout -q origin/main~1 -- notes/a.md", "look", "git add -A",
          "git commit -qm s", "look", *KEEP, ABORT], {"a.md": "mine", "a.copy-2.md": "newa"}),
    # What a branch keeps comes home too where the note's file looked as before already.
    *(case(f"a new note kept on a branch, then deleted{how}, the rebase aborted{then}",
           [*KEPT_ON, "git commit -qm s", "look", *KEEP, "git rm -q notes/n.md", *deleted, "look",
            ABORT, *more], RESCUED)
      for how, deleted in (("", []), (" and committed", ["git commit -qm d"]))
      for then, more in (("", []), (" and begun again", [REBASE]))),
    case("a settled clash committed and reverted in one look, a branch, the abort, then on to it",
         [*KEPT_ON, "git commit -qm s", "git revert --no-edit HEAD", "look", *KEEP, ABORT, "look",
          {"a.md": "mine", "a.copy-2.md": "ua"}, "git checkout -q backup"],
         {"a.md": "mine", "a.copy-2.md": "ua"}),
    case("a deletion reverted in a stopped rebase and kept on a branch, the rebase aborted",
         ["write k.md one", COMMIT, "look", "git rm -q notes/k.md", "git commit -qm d", "look",
          MINE, COMMIT, "look", "write k.md anew 9", "git add -A", COMMIT, "look",
          "upstream a=ua", REBASE, "look", "write a.md both", "git add -A", "git commit -qm s",
          "git checkout -q HEAD~2 -- notes/k.md", "git commit -qm r", "look", *KEEP, ABORT],
         {"a.md": "mine", "a.copy-2.md": "both", "k.md": "9/anew", "k.copy-2.md": "one"}),
    case("a text never committed, written again in a stopped rebase, a branch, then the abort",
         ["write k.md one", "look", "write k.md two", COMMIT, "look", MINE, COMMIT, "look",
          "write k.md three", COMMIT, "look", "upstream a=ua", REBASE, "look", "write a.md both",
          "git add -A", "git commit -qm s", "look", "write k.md one", COMMIT, "look", *KEEP,
          ABORT],
         {"a.md": "mine", "a.copy-2.md": "both", "k.md": "three", "k.copy-2.md": "one"}),
    case("a kept text edited on after the abort on its branch, then a checkout of the older one",
         [*KEPT_ON, "git commit -qm s", "look", *KEEP, ABORT, "look", "git checkout -q backup",
          "write a.md more", "look", COMMIT, "look", "git checkout -q HEAD~1"],
         {"a.md": "mine", "a.copy-2.md": "more", "n.md": "new"}),
    case("a kept text of git's own, the rebase aborted, begun again with an edit, and aborted",
         ["write k.md one", COMMIT, "look", MINE, "write k.md two", COMMIT, "look",
          "upstream k=newk/top", "upstream a=ua", REBASE, "look", *KEEP, ABORT, "look",
          {"a.md": "mine", "k.md": "two", "k.copy-2.md": "top/one"}, REBASE,
          "write k.md more top", "look", ABORT],
         {"a.md": "mine", "k.md": "top/more", "k.copy-2.md": "top/one"}),
    case("a settled note kept on a branch, then put back by hand, the rebase aborted",
         [*KEPT_ON, "git commit -qm s", "look", *KEEP, "git checkout -q main -- notes/a.md",
          "look", ABORT], RESCUED),
    case("a new note kept on a branch, then deleted, the pick aborted",
         [*TWO_CLASHES, "git cherry-pick origin/main~1 origin/main", "look", "write n.md new",
          "write a.md both", "git add -A", "git -c core.editor=true cherry-pick --continue",
          "look", *KEEP, "git rm -q notes/n.md", "look", "git cherry-pick --abort"],
         {**RESCUED, "b.md": "minb"}),
    case("a settled note kept on a branch, renamed by git's next step, the rebase aborted",
         ["write k.md mink", COMMIT, "look", "git mv notes/k.md notes/m.md", "write m.md moved",
          "git add -A", "git commit -qm r", "look", "upstream k=uk", REBASE, "look",
          "write k.md both", "git add -A", "git commit -qm s", "look", GO_ON, "look", *KEEP,
          ABORT], {"k.md": "both", "m.md": "moved"}),
    case("an edit thrown away in a stopped am, which is then ended without going back",
         [MINE, "git format-patch -q -1 --stdout HEAD > ../one.patch", "git checkout -q -- .",
          "git am ../one.patch", "look", MINE, "look", HARD, "look", "git am --quit"],
         {"a.md": "mine"}),
    # An aborted rebase that no look saw settled.
    case("a stop at another note, an edit, a branch and the abort in one look",
         [MINE, COMMIT, "look", "write b.md minb", COMMIT, "look", "upstream b=ub", REBASE,
          "look", "write b.md both", "write a.md more", "git add -A", "git commit -qm s",
          "git branch backup", ABORT],
         {"a.md": "mine", "a.copy-2.md": "more", "b.md": "minb", "b.copy-2.md": "both"}),
    case("a note committed, deleted and aborted in one look, then a branch there by the log",
         [*KEPT_ON, "git commit -qm s", "git rm -q notes/n.md", "git commit -qm d", ABORT, "look",
          "git checkout -q -b rescue HEAD@{1}"], RESCUED),
    case("a branch at another text of a note that a stopped rebase deletes, the rebase aborted",
         ["write k.md one", COMMIT, "look", "git revert --no-edit HEAD", "look",
          "git branch other", "git reset -q --hard HEAD~1", "look", MINE, COMMIT, "look",
          "upstream a=ua", REBASE, "look", "git rm -q notes/k.md", "write a.md both",
          "git add -A", "git commit -qm s", "look", ABORT], {"a.md": "mine"}),
    # A rebase's own line tells its abort, also where the next command stands open already.
    *(case(f"a note deleted in a stopped rebase, aborted and {name} in one look",
           [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look", "git rm -q notes/k.md", "look",
            {"a.md": "mine", "k.md": None}, ABORT, again, "look", {"a.md": "mine"},
            "write a.md both", "git add -A", "git commit -qm s"], {"a.md": "both"})
      for name, again in (("merged", MERGE), ("begun again", REBASE))),
    *(case(f"a clash settled in a stopped rebase{kept}, aborted and {name} in one look",
           [*KEPT_ON, *steps, "look", ABORT, again, "look", home, "write a.md again",
            "git add -A", "git commit -qm t"], {**home, "a.md": "again"})
      for name, again in (("merged", MERGE), ("begun again", REBASE))
      for kept, steps, home in (
          ("", [], {"a.md": "mine"}),
          (" and kept on a branch", ["git commit -qm s", "git branch backup"], RESCUED))),
    case("a clash settled in a stopped rebase, aborted and begun again, settled the same way",
         [*KEPT_ON, "look", ABORT, REBASE, "look", {"a.md": "mine"}, "write a.md both",
          "git add -A"], {"a.md": "both"}),
    *(case(f"a note git joined in a rebase, aborted and begun again in one look{how}, and aborted",
           [MINE, COMMIT, "look", "write k.md one", COMMIT, "look", "write k.md two", COMMIT,
            "look", "upstream a=newa/top", "upstream k=uk", REBASE, "look",
            {"a.md": "top/mine", "k.md": "two"}, ABORT, REBASE, *more, "look", ABORT],
           {"a.md": "mine", "k.md": "two"})
      for how, more in (("", []), (" and gone on", ["write k.md both", "git add -A", GO_ON]))),
    case("a rebase aborted, a commit kept on a branch and a merge in one look, the merge aborted",
         [MINE, COMMIT, "look", "upstream a=ua k=newk/top", REBASE, "look", ABORT,
          "write k.md k2", COMMIT, "git branch backup", MERGE, "look", "git merge --abort"],
         {"a.md": "mine", "k.md": "k2"}),
    case("a rebase aborted, begun again and aborted again",
         [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look", "git rm -q notes/k.md", "look",
          ABORT, REBASE, "look", ABORT], {"a.md": "mine"}),
    case("a rebase aborted and a merge that gives a note the same text, aborted a look later",
         [MINE, "write b.md minb", COMMIT, "look", "upstream a=newa/top", "upstream b=ub",
          REBASE, "look", {"a.md": "top/mine", "b.md": "minb"}, ABORT, MERGE, "look",
          "git merge --abort"], {"a.md": "mine", "b.md": "minb"}),
    case("a stopped rebase set back to the commit it began on by a reset, not aborted",
         [*KEPT_ON, "git commit -qm s", "look", "git reset -q --hard main"],
         {"a.md": "both", "n.md": "new"}),
    # What is done after a checkout away from a stopped rebase is judged as outside one.
    case("a note written on another branch while a rebase stands open", LEFT,
         {**BOTH_KEPT, "a.md": "both", "n.md": "new"}),
    case("the same, committed there, back and the rebase goes on",
         [*LEFT, *THERE, BACK, "look", GO_ON], {**BOTH_KEPT, "a.md": "both", "n.md": "new"}),
    case("the same, committed there, back and the rebase aborted",
         [*LEFT, *THERE, BACK, "look", ABORT], BOTH_KEPT),
    case("the same, committed there and the rebase aborted from there",
         [*LEFT, *THERE, ABORT], {**BOTH_KEPT, "n.md": "new"}),
    case("the same, committed there and the rebase goes on from there",
         [*LEFT, *THERE, GO_ON], {**BOTH_KEPT, "a.md": "both", "n.md": "new"}),
    case("the same, the rebase quit from there and the note edited on in one look",
         [*LEFT, "git rebase --quit", "write k.md more there"],
         {**BOTH_KEPT, "a.md": "both", "n.md": "new", "k.copy-2.md": "there/more"}),
    case("the same, thrown away there, back and the rebase aborted",
         [*LEFT, "delete k.md", BACK, "look", ABORT], BOTH_KEPT),
    case("away, a note written and committed, and back in one look, the rebase goes on",
         ["write k.md mk", COMMIT, "look", *KEPT_ON, "git commit -qm s", "look", TO_BARE,
          "write k.md fresh there", "git add -A", "git commit -qm t", BACK, "look", GO_ON],
         {**BOTH_KEPT, "a.md": "both", "n.md": "new"}),
    *(case(f"the note a rebase settled, written on another branch{how}, the rebase aborted",
           [*KEPT_ON, "git commit -qm s", "look", TO_BARE, "look", "write a.md fresh there",
            "look", *steps, BACK, "look", ABORT], {"a.md": "mine", "a.copy-2.md": "there/fresh"})
      for how, steps in ((" and committed", THERE), (" and thrown away", ["delete a.md"]))),
    case("a note written on another branch while a rebase by --apply stands open, then aborted",
         ["write k.md mk", COMMIT, MINE, COMMIT, "look", "upstream a=ua", "git fetch -q",
          "git rebase -q --apply origin/main", "look", "write a.md both", "git add -A",
          "git commit -qm s", "look", TO_BARE, "look", "write k.md fresh there", "look", *THERE,
          BACK, "look", ABORT], BOTH_KEPT),
    *(case(f"the branch being rebased checked out, a note edited on it{how}, the rebase aborted",
           [*LEFT[:-4], TO_MAIN, "look", "write k.md more", *look, COMMIT, "look", *back, ABORT],
           {"a.md": "mine", "k.md": "more", **new})
      for how, look, back, new in (
          ("", ["look"], [], {"a.md": "both", "n.md": "new"}),
          (" and committed in one look", [], [], {"a.md": "both", "n.md": "new"}),
          (" and left again", ["look"], [BACK, "look"], {}))),
    case("a note deleted on the branch being rebased, which a reset on another one follows",
         [*LEFT[:-4], TO_MAIN, "look", "git rm -q notes/k.md", "look", "git commit -qm d", "look",
          TO_OLDER, HARD], {"a.md": "both", "n.md": "new", "k.md": None}),
    case("away and back, the settled note written on there, the rebase aborted",
         [*LEFT, *THERE, BACK, "look", "write a.md again", "look", ABORT], BOTH_KEPT),
    case("a rebase that goes on from another branch, its next clash settled there",
         [MINE, COMMIT, "write m.md new", "git add -A", COMMIT, "write b.md minb", COMMIT, "look",
          "upstream a=ua", REBASE, "look", "write a.md both", "git add -A", "git commit -qm s",
          "look", TO_OLDER, "look", GO_ON, "look", "write b.md both", "git add -A"],
         {"a.md": "both", "b.md": "both", "m.md": "new"}),
    # A reset inside a stopped rebase takes a step away; the abort brings all back.
    *(case(f"the first of two clashes in a note settled, reset at the second{how}",
           [MINE, COMMIT, "look", "write a.md more", COMMIT, "look", "upstream a=ua", REBASE,
            "look", "write a.md both", "look", "git add -A", GO_ON, "look",
            "git reset -q --hard HEAD~1", *more], home)
      for how, more, home in (
          ("", [], {"a.md": "more", "a.copy-2.md": "both"}),
          (", the rebase aborted", ["look", ABORT], {"a.md": "more"}),
          (" and edited, the rebase aborted", ["write a.md again", "look", ABORT],
           {"a.md": "more"}))),
    case("a text kept on a branch, an older one committed over it on the next, then the abort",
         [*KEPT_ON, "git commit -qm s", "look", "write n.md newer", COMMIT, "git branch one",
          "write n.md new", COMMIT, "git branch two", "look", ABORT],
         {**RESCUED, "n.copy-2.md": "newer"}),
    *(case(f"a note deleted in a stopped rebase, then a commit and the abort in one look{how}",
           [MINE, COMMIT, "look", "upstream a=ua", REBASE, "look", "git rm -q notes/k.md", *look,
            "write a.md both", "git add -A", "git commit -qm s", ABORT], {"a.md": "mine"})
      for how, look in (("", ["look"]), (" with the deletion", []))),
    case("a deletion committed, an am refused over a staged edit, then a reset to origin",
         ["git rm -q notes/a.md", "git commit -qm d", "write b.md x", "git add -A", "look",
          "git format-patch -q -1 -o ../p older", "git am -q -3 ../p/*", "look",
          "git reset -q --hard origin/main"], {"b.md": "x"}),
    *(case(f"the first of two steps of a {what} settled, a branch made, the {what} aborted",
           [*before, "write a.md both", "write n.md new", "git add -A", f"git {what} --continue",
            "look", "git branch backup", "look", f"git {what} --abort"],
           {"a.md": "mine", "a.copy-2.md": "both", "b.md": "minb", "n.md": "new"})
      for what, before in (
          ("cherry-pick", [*TWO_CLASHES, "git cherry-pick origin/main~1 origin/main", "look"]),
          ("am", [*TWO_CLASHES, "git format-patch -q -2 -o ../p origin/main",
                  "git am -q -3 ../p/*", "look"]),
          ("revert", ["write a.md v1", COMMIT, "write b.md v1", COMMIT, MINE, "write b.md minb",
                      COMMIT, "look", "git revert --no-edit HEAD~2 HEAD~1", "look"]))),
    *(case(f"a rebase aborted after a note git had merged was edited there, done again{name}",
           [MINE, "write b.md minb", COMMIT, "look", "upstream a=newa/top", "upstream b=ub",
            REBASE, "look", {"a.md": "top/mine", "b.md": "minb"}, "write a.md later top", *staged,
            "look", {"a.md": "top/later", "b.md": "minb"}, "git rebase --abort", "look",
            {"a.md": "mine", "b.md": "minb"}, REBASE, "look", "write b.md both", "git add -A",
            "git rebase --continue", *after], {"a.md": last, "b.md": "both"})
      for name, staged, after, last in (
          ("", [], [], "top/mine"),
          (", the edit staged", ["git add -A notes/a.md"], [], "top/mine"),
          (", then edited", [], ["look", "write a.md last top"], "top/last"),
          (", then deleted", [], ["look", "git rm -q notes/a.md"], None))),
    *(case(f"a stash that clashes on another branch, dropped before git add, {name}",
           ["git checkout -q -b topic", "write a.md newa c", COMMIT, "look", "write a.md mine c",
            "look", STASH, "look", "upstream a=ua", TO_MAIN, "git pull -q", "look", POP, "look",
            "write a.md both", *steps], {"a.md": "c/mine", "a.copy-2.md": last})
      for name, steps, last in (
          ("each step looked at", ["look", "git stash drop", "look", "write a.md later", "look",
                                   "git add -A"], "later"),
          ("settled and dropped in one look", ["git stash drop"], "both"))),
    *(case(f"a stash that clashes on its own branch, dropped before git add, {name}",
           [MINE, "look", STASH, "look", "upstream a=ua", "git pull -q", "look", POP, "look",
            "write a.md both", *steps, "write a.md later", "look", "git add -A"],
           {"a.md": "later"})
      for name, steps in (("each step looked at", ["look", "git stash drop", "look"]),
                          ("settled and dropped in one look", ["git stash drop", "look"]))),
    *(case(f"a stash moved to a branch {name} and a new edit in one look",
           [MINE, "look", STASH, "look", *moved, COMMIT, TO_MAIN, *steps, "write a.md later"], home)
      for name, moved, steps, home in (
          ("by a pop", ["git checkout -q -b topic", POP], [],
           {"a.md": "mine", "a.copy-2.md": "later"}),
          ("by git stash branch", ["git stash branch topic"], [],
           {"a.md": "mine", "a.copy-2.md": "later"}),
          ("with an edit of its own",
           ["git checkout -q -b topic", "write a.md newa c", COMMIT, POP], [],
           {"a.md": "c/mine", "a.copy-2.md": "later"}),
          ("that is merged", ["git checkout -q -b topic", POP], ["git merge -q topic"],
           {"a.md": "later"}))),
    case("two stashes, each committed on a branch of its own in one look",
         [MINE, STASH, "write a.md later", STASH, "look", "git checkout -q -b one", OLDER_POP,
          COMMIT, "git checkout -q -b two main", POP, COMMIT],
         {"a.md": "mine", "a.copy-2.md": "later"}),
]


@pytest.mark.parametrize("steps, home", CASES)
def test_what_a_session_does_comes_home(session, steps, home):
    if any(isinstance(step, str) and step.startswith("link") for step in steps) and os.name == "nt":
        pytest.skip("a link needs a right on Windows")
    if not (steps and str(steps[0]).startswith("clone")):
        session.look()
    session.run([*steps, "look"])
    assert session.at_home() == expected(home)


@pytest.mark.parametrize("steps, home", CASES)
def test_the_same_comes_home_from_a_shallow_clone(tmp_path, made_shallow, steps, home):
    if any(isinstance(step, str) and re.match(r"write \S+ old", step) for step in steps):
        pytest.skip("a shallow clone can't tell that a text written by hand is an older one")
    test_what_a_session_does_comes_home(
        Session(tmp_path, made_shallow, is_shallow=True), steps, home)


@pytest.mark.parametrize("steps, home", [
    *MOVES, *COMMITS, *DELETIONS, *UNDONE, *MERGES, *COPIES, *NEAR_MISSES])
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
    session.look(is_saved=False)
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
    ("rm", "-q", "--cached", "notes/k.md"), ("reset", "-q", "--soft", "HEAD"),
    ("-C", "../other", "update-ref", "refs/heads/main", "origin/older"), ()])
def test_a_git_command_inside_a_look_spoils_it(session, monkeypatch, command):
    """The last but one moves the branch from another work tree, which leaves no line in
    HEAD's log here; the last one has only begun."""
    session.run([MINE, COMMIT, "look", "git worktree add -q --detach ../other"])
    before = session.at_home()
    read = notesedits._read_files

    def slowly(*args, **kwargs):
        found = read(*args, **kwargs)
        if command:
            git(session.path, *command)
        else:
            Path(f"{session.clone.index}.lock").touch()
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


def test_behind_a_left_lock_a_note_committed_and_taken_away_stays_and_is_named(session):
    session.look()
    session.run(["write n.md fresh", "git add -A", COMMIT, "git rm -q notes/n.md", COMMIT])
    lock = Path(f"{session.clone.index}.lock")
    lock.touch()
    then = time.time() - notesedits.LEFT_LOCK_S - 5
    os.utime(lock, (then, then))
    session.look()
    assert session.at_home() == expected({"n.md": "fresh"})
    assert session.memory.refused == {"notes/n.md": None}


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
    # An older text that settles it stays out, and is named.
    session.run([MINE, "look", COMMIT, "look"])
    assert session.at_home() == expected({"a.md": "later"})
    assert set(session.memory.refused) == {"notes/a.md"}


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
    named = session.seen.not_carried
    session.run(["git add -A", "git commit -qm c", "look", "look"])
    assert session.seen.not_carried == named and session.at_home() == START
    session.run([TO_OLDER, "look"])
    # git leaves the nested repository's folder there.
    assert session.seen.not_carried == ("notes/nested",)


def test_a_nested_repository_the_export_has_itself_is_not_named(session):
    tip = said(session.path, "rev-parse", "HEAD").strip()
    session.run([f"git update-index --add --cacheinfo 160000,{tip},notes/nested",
                 "git commit -qm c", "git push -q origin HEAD:main",
                 "clone", MINE, "look"])
    assert session.seen.not_carried == () and session.at_home() == expected({"a.md": "mine"})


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


def test_merged_lines_are_read_one_after_the_other(session, monkeypatch):
    """Also when their commits took turns: a text of this line isn't lost to an older one
    that the other line put back."""
    session.run(["git branch side"])
    for day, (branch, text) in enumerate((("side", "other"), ("main", "mine"),
                                          ("side", "newa"), ("main", "later")), 1):
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"2030-01-0{day}T00:00:00Z")
        session.run([f"git checkout -q {branch}", f"write a.md {text}", COMMIT])
    session.run(["git merge -q -s ours side"])
    past = session.clone.history(session.clone.commit("HEAD"), "notes/a.md")
    assert {session.text(blob) for blob in past} == {
        body(text).encode() for text in ("later", "mine", "newa", "olda")}


def test_many_amends_are_read_at_once(session, monkeypatch):
    session.run(["write b.md mb", COMMIT, "write a.md m0", COMMIT, "look", MINE, STASH, "look"])
    for number in range(12):
        session.run([f"write a.md m0 first{number}", AMEND])
    session.look()
    calls, run, run_bytes = [], notesedits.git.run, notesedits.git.run_bytes
    monkeypatch.setattr(notesedits.git, "run",
                        lambda args, **how: calls.append(args) or run(args, **how))
    monkeypatch.setattr(notesedits.git, "run_bytes",
                        lambda args, **how: calls.append(args) or run_bytes(args, **how))
    session.run([POP, "look"])
    assert session.at_home()["a.md"] == "first11/mine"
    assert len([args for args in calls if "--is-ancestor" in args]) < 12


def test_two_names_that_differ_in_case_only():
    home = notesedits.Home({"notes/Note.md": "1", "notes/Dir/x.md": "2"}, {}, {})
    assert home.free_path("notes/note.md") == "notes/note.md"
    home.ignores_case = True
    assert home.free_path("notes/note.md") == "notes/note.copy-2.md"
    assert home.free_path("notes/dir/y.md") == "notes/dir/y.md"


# -- the first look, and a memory that is lost ----------------------------------------------

def test_work_done_before_the_first_look_goes_home(session):
    session.run([MINE, COMMIT, "git push -q origin HEAD:refs/heads/pushed",
                 "git push -q origin HEAD:main", TO_OLDER, "write n.md new"])
    session.begin()
    session.look()
    assert session.at_home() == expected({"a.md": "mine", "n.md": "new"})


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
    [MINE, COMMIT, "look", "delete b.md", COMMIT, "look", TO_OLDER],
], ids=["a reset", "a stash", "two commits on an older branch", "a deletion reverted",
        "an older branch"])
def test_a_lost_memory_sends_nothing_a_second_time(session, steps):
    session.look()
    held = set(session.home.texts.items())
    for step in [*steps, "look"]:
        session.run([step])
        held |= set(session.home.texts.items())
    before = session.at_home()
    session.lose_memory(held)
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
    ([*FIRST, "write a.md newer"], "newer", {"a.md": "newer"}),
    ([*FIRST, "write a.md newer", COMMIT, "write a.md last"], "newer", {"a.md": "last"}),
], ids=["left", "left after two", "home has the base's", "home has the base's, two",
        "replaced in the file", "replaced and edited again"])
def test_a_lost_memory_puts_no_older_text_over_a_newer_one(session, steps, has, changes):
    if has:
        write(session.path / "newer", body(has))
        session.home.texts["notes/a.md"] = said(session.path, "hash-object", "-w",
                                                "newer").strip()
        (session.path / "newer").unlink()
    session.run(steps)
    texts = dict(session.home.texts)
    for held in (texts.items(), ()):
        session.home.texts = dict(texts)
        session.lose_memory(held)
        session.look()
        assert session.at_home() == expected(changes)


def test_a_lost_memory_knows_a_text_only_of_the_note_that_had_it(session):
    session.run([MINE, "look"])
    session.run(["git checkout -q -b save", COMMIT])
    tip = said(session.path, "rev-parse", "HEAD").strip()
    session.memory = notesedits.Memory.recovered(session.clone, session.memory.base, tip,
                                                 session.home.texts)
    session.run(["write n.md mine", "look"])
    assert session.at_home() == expected({"a.md": "mine", "n.md": "mine"})


def test_a_commit_pushed_before_the_first_look_is_new_under_every_name_of_the_branch(session):
    session.run(["git remote set-head origin main", MINE, COMMIT,
                 "git push -q origin HEAD:main"])
    (session.path / ".git/logs/refs/remotes/origin/HEAD").unlink(missing_ok=True)
    session.run([TO_OLDER])
    session.begin()
    session.look()
    assert session.at_home() == expected({"a.md": "mine"})


def test_what_a_session_commits_after_it_quit_a_rebase_is_judged_by_its_own_line(session):
    session.run([*RESOLVE, REBASE, "git rebase --quit", HARD,
                 "git checkout -qB fix origin/older", "write b.md side", COMMIT,
                 "git checkout -q main", REBASE, "look"])
    assert session.at_home() == expected({"a.md": "mine", "b.copy-2.md": "side"})


def test_a_deletion_cut_off_before_it_was_remembered_can_be_taken_back(session):
    session.look()
    remembered = session.memory
    session.run(["delete a.md", "look"])
    session.memory = remembered
    session.run(["look", HARD, "look"])
    assert session.at_home() == START


def test_a_deletion_of_a_text_home_never_had_is_named(session):
    session.look()
    session.run([TO_OLDER, "look", MIXED, "look", "delete a.md", "look"])
    assert session.at_home() == START and session.memory.refused["notes/a.md"] is None
    session.run([HARD, "look"])
    assert session.at_home() == START and "notes/a.md" not in session.memory.refused


def test_an_older_text_is_named_only_while_home_lacks_it(session):
    session.look()
    session.run([TO_OLDER, "look"])
    assert sorted(session.memory.refused) == ["notes/a.md", "notes/b.md", "notes/k.md"]
    session.run([TO_MAIN, "look"])
    assert session.memory.refused == {}


def test_what_an_aborted_rebase_left_is_not_named_once_the_next_command_stops(session):
    session.look()
    session.run([MINE, COMMIT, "write k.md mink", COMMIT, "look", "upstream a=ua",
                 "upstream k=uk", "git fetch -q", "git rebase -q --apply origin/main", "look",
                 ABORT, MERGE, "look"])
    assert session.memory.refused == {}


def test_a_kept_note_is_named_after_an_abort_and_the_next_rebase_in_one_look(session):
    session.look()
    session.run([*KEPT_ON, "git commit -qm s", *KEEP, ABORT, REBASE, "look"])
    assert session.at_home() == expected(RESCUED)
    assert session.memory.refused == {"notes/n.md": None}


def test_a_settled_note_is_named_after_an_abort_from_another_branch_that_has_the_older_text(session):
    session.look()
    session.run([*KEPT_ON, "git commit -qm s", "look", TO_MAIN, "look", ABORT, "look"])
    assert session.at_home()["a.md"] == "both"
    assert "notes/a.md" in session.memory.refused


def test_a_new_note_a_branch_keeps_comes_home_after_an_abort_though_deleted_before(session):
    session.look()
    session.run([*PICKS, "write n.md new", "git add -A",
                 "git -c core.editor=true cherry-pick --continue", "look", *KEEP,
                 "delete n.md", "look"])
    assert "n.md" not in session.at_home()
    session.run(["git cherry-pick --abort", "git commit -q --allow-empty -m more", "look"])
    assert session.at_home()["n.md"] == "new"


@pytest.mark.parametrize("change", ["rm -q", "checkout -q origin/older --"])
@pytest.mark.parametrize("pull, then", [
    (REBASE, []), (REBASE, ["git commit -q --allow-empty -m more"]), (REBASE, [MERGE]),
    (REBASE.replace("--rebase", "--rebase --autostash"), [])],
    ids=["the abort alone", "a commit", "a pull that stops", "an autostash"])
def test_a_note_changed_elsewhere_in_a_stopped_rebase_is_named_after_the_abort(
        session, change, pull, then):
    session.look()
    session.run([MINE, COMMIT, "git branch kept", "write b.md open", "look", "upstream a=ua"])
    if "--autostash" not in pull:
        session.run([STASH, "look"])
    session.run([pull, "look", "git checkout -qf kept", "look", f"git {change} notes/k.md", COMMIT,
                 "look"])
    changed = session.at_home().get("k.md")
    assert changed != START["k.md"]
    session.run([ABORT, *then, "look"])
    assert session.at_home().get("k.md") == changed
    assert session.memory.refused["notes/k.md"] == git(
        session.path, "rev-parse", "HEAD:notes/k.md").stdout.decode().strip()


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
    ("commit (initial): x", "commit", ""), ("commit (merge): x", "commit", ""),
    ("commit: x (start): y", "commit", ""), ("cherry-pick: x", "pick", ""),
    ("revert: Revert x", "pick", ""), ("am: x", "pick", ""), ("am --abort", "loose", ""),
    ("merge x: Merge made by the 'ort' strategy.", "move", ""),
    ("pull -q file:///x main: Fast-forward", "move", ""),
    ("pull -q origin main:main: Merge made by the 'ort' strategy.", "move", ""),
    ("checkout: moving from a to b", "move", ""), ("clone: from x", "move", ""),
    ("rebase (start): checkout x", "rebase", "start"),
    ("rebase -i (pick): x", "rebase", "pick"),
    ("pull --rebase file:///x main (finish): returning to x", "rebase", "finish"),
    ("reset: moving to HEAD", "loose", ""), ("", "loose", ""),
    ("Branch: renamed refs/heads/a to refs/heads/b", "renamed", "")])
def test_the_kinds_of_log_lines(message, kind, step):
    raw = f"{'0' * 40} {'2' * 40} A B <a@example.invalid> 1 +0000\t{message}".encode()
    line = notesedits.read_line(raw)
    assert (line.old, line.new, line.said) == (None, "2" * 40, message)
    assert (line.kind, line.step, line.loose) == (kind, step, kind == "loose")
