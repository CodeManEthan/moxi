"""Random histories of a session on real git, judged by an oracle that doesn't use the rule:
each note has three lines that are ever edited, and each edit gives its line a new id that
remembers the id it replaced. So whether a text holds another's work is read from the texts."""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess

import pytest

from moxi_cloud import notesedits


def git(cwd, *args, ok=True):
    ran = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
    assert not ok or ran.returncode == 0, (args, ran.stderr)
    return ran


def out(cwd, *args):
    return git(cwd, *args).stdout.decode()


class Watcher:
    """The rule on one clone, as the watcher runs it."""

    def __init__(self, path):
        self.path, self.clone = path, notesedits.Clone(path)
        base = notesedits.base_commit(self.clone, "refs/remotes/origin/main")
        self.memory = notesedits.Memory.first(self.clone, base)
        texts = self.clone.texts(base)
        self.home = notesedits.Home(dict(texts), texts, dict(texts))

    def commit(self, name):
        return self.clone.texts(self.clone.commit(name))

    def states(self):
        return {**self.clone.texts(self.memory.head), **self.memory.differs}

    def look(self):
        self.clone = notesedits.Clone(self.path)
        look = notesedits.read_look(self.clone, self.memory, self.home.texts)
        memory, _ = notesedits.judge(self.clone, look, self.memory, self.home)
        self.memory = notesedits.Memory(**json.loads(json.dumps(memory.__dict__)))


#: The lines of a note that are edited.
SLOTS = (0, 6, 11)
NAMES = ["a.md", "b.md", "k.md"]
#: What a session and its git do; a command named twice comes twice as often.
OLD = """
    edit edit edit edit edit edit rm undo commit commit amend switch switch switch new stash
    pop hard soft mixed pull rebase upstream merge abort resolve orphan revert unstage
""".split()
WIDE = (
    OLD
    + """
    detach rstart rstart abort resolve quit stash pop pop apply soft mixed switch uncache
""".split()
)
NEW = (
    WIDE
    + """
    helper helper helper helper clone2 clone2 rebranch rebranch rebranch autostash autostash
    autostash revert revertn am am abort ignore assume unassume oldtext oldtext softcommit
    pick pickn squash push stashpath stashpath stashpath restore rmcommit rmcommit orphanrm
    note note clean sparse unsparse sync edit edit edit commit part partcommit again part
    partcommit again part partcommit again part partcommit again
""".split()
)
#: Older texts and deletions by hand, and what takes them back.
BACK = """
    edit edit edit edit commit commit commit oldtext oldtext oldtext oldtext oldtext revert
    revert rm undo restore rmcommit note pull upstream switch new hard hard hard hard hard
    stash stash stashpath stashpath pop abort partcommit again partcommit again partcommit
    again
""".split()
#: Edits a commit leaves out, and a text written once more.
AGAIN = """
    edit edit edit commit commit part partcommit undo again again stash stashpath pop hard
    oldtext helper upstream pull detach back
""".split()


class History:
    def __init__(self, d, name, patch):
        self.merged = set()  # (note, text) that only a merge commit held
        self.gave = {}  # note -> (texts home gave up to the hand, what the hand put)
        self.d, self.o, self.c = d, d / "o", d / "c"
        self.up, self.n = {}, 0  # id -> the ids it was made from
        self.blobs = {}
        self.patch = patch
        self.withdrawn = set()  # (note, text) of a commit made elsewhere and reverted there
        self.past = {}  # note -> the texts it had
        self.back = set()  # (note, before, after): an older text put over another
        self.left = set()  # notes whose edit a commit of this look left out
        self.names = list(NAMES)
        o = self.o
        git(d, "init", "-q", "-b", "main", "o")
        (o / "notes").mkdir()
        rnd = random.Random(name)
        git(o, "config", "receive.denyCurrentBranch", "ignore")
        for v in range(3):
            for x in NAMES[:2] if v == 0 else NAMES:
                self.write(o / "notes" / x, "u", rnd)
            git(o, "add", ".")
            git(o, "commit", "-qm", f"v{v}")
        git(o, "branch", "older", "HEAD~2")
        git(o, "checkout", "-q", "--orphan", "bare")
        git(o, "rm", "-rfq", ".")
        (o / "x").write_text("x")
        git(o, "add", ".")
        git(o, "commit", "-qm", "no notes")
        git(o, "checkout", "-q", "main")
        git(d, "clone", "-q", "o", "c")
        self.w = Watcher(self.c)
        self.branches = ["main", "older", "bare"]
        self.owed = {}  # (note, text) -> the step it was first seen at
        self.takes = []  # (note, before, after): the session's hand
        self.renamed = {}  # a note's name -> the one it had before
        self.passing = set()  # texts HEAD's commits held since the last look
        self.anew = {}  # note -> the ids written anew over a hidden text
        self.dropped = {}  # what a reset to HEAD threw away in this look
        self.opened = None
        self.step = 0
        self.reverts = []  # an older state committed over a newer one
        self.hands, self.others = (
            {},
            set(),
        )  # since the last look: notes by hand; other commands
        self.look()

    # -- texts

    def parse(self, raw):
        lines = raw.split("\n")
        if len(lines) != 13 or "<<<<<<<" in raw or ">>>>>>>" in raw:
            return None
        return tuple(lines[i] for i in SLOTS)

    def blob(self, sha):
        if sha not in self.blobs:
            raw = out(self.c, "cat-file", "-p", sha)
            # a text with conflict markers holds each id in it
            self.blobs[sha] = self.parse(raw) or ("?", *re.findall(r"^[su]\d+$", raw, re.M))
        return self.blobs[sha]

    def fresh(self, who, made):
        self.n += 1
        i = f"{who}{self.n}"
        self.up[i] = set(made).union(*(self.up[x] for x in made))
        return i

    def dump(self, f, slots):
        lines = [f"line {i}" for i in range(12)]
        for i, x in zip(SLOTS, slots):
            lines[i] = x
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(lines) + "\n", newline="\n")

    def write(self, f, who="s", rnd=random):
        old = self.parse(f.read_text()) if f.is_file() else None
        if old is None:
            self.dump(f, [self.fresh(who, []) for _ in SLOTS])
        else:
            j = rnd.randrange(3)
            self.dump(f, [self.fresh(who, [x]) if i == j else x for i, x in enumerate(old)])

    def le(self, s, t):
        if t and t[0] == "?":
            return all(any(a == b or a in self.up[b] for b in t[1:]) for a in s)
        return t is not None and all(a == b or a in self.up[b] for a, b in zip(s, t))

    def under(self, a, b):
        return a == b or a in self.up[b]

    def file(self, p):
        f = self.c / "notes" / p
        return self.parse(f.read_text()) if f.is_file() else None

    def files(self):
        return {p: self.file(p) for p in self.names}

    def head(self):
        if git(self.c, "rev-parse", "-q", "--verify", "HEAD", ok=False).returncode:
            return {}
        return {
            x.split("\t")[1][6:]: self.blob(x.split()[2])
            for x in out(self.c, "ls-tree", "-r", "HEAD", "notes").splitlines()
        }

    def home(self):
        got = {}
        for q, sha in self.w.home.texts.items():
            p = re.sub(r"\.copy-\d+", "", q[6:])
            got.setdefault(p, {})[q[6:]] = self.blob(sha)
        return got

    # -- the commands

    def g(self, *a):
        r = git(self.c, *a, ok=False)
        return r.returncode == 0

    def tip(self):
        return git(self.c, "rev-parse", "-q", "--verify", "HEAD", ok=False).stdout

    def has(self, *names):
        return any((self.c / ".git" / n).exists() for n in names)

    def standing(self):
        return self.has(
            "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"
        )

    def unmerged(self):
        return sorted(
            {
                x.split("\t")[1][6:]
                for x in out(self.c, "ls-files", "-u", "--", "notes").splitlines()
            }
        )

    def settle(self, rnd):
        """The session resolves what stands unmerged, or carries conflict markers."""
        for p in self.unmerged():
            if self.file(p):  # written over by hand already
                self.g("add", "-A", "--", f"notes/{p}")
                continue
            sides = []
            for n in "23":
                r = git(self.c, "show", f":{n}:notes/{p}", ok=False)
                sides.append(self.parse(r.stdout.decode()) if r.returncode == 0 else None)
            ours, theirs = sides
            if ours and theirs:
                if rnd.random() < 0.15:
                    new = theirs
                    self.takes.append((p, ours, new))
                else:
                    new = [
                        a
                        if a == b or b in self.up[a]
                        else b
                        if a in self.up[b]
                        else self.fresh("s", [a, b])
                        for a, b in zip(ours, theirs)
                    ]
                self.dump(self.c / "notes" / p, new)
                if p in self.dropped:  # an edit in the look of a reset to HEAD
                    self.takes.append((p, self.dropped[p], tuple(new)))
            elif ours or theirs:
                self.dump(self.c / "notes" / p, ours or theirs)
            self.g("add", "-A", "--", f"notes/{p}")
        for p in self.names:
            f = self.c / "notes" / p
            if f.is_file() and self.parse(f.read_text()) is None:  # markers, no longer unmerged
                held = ("?", *re.findall(r"^[su]\d+$", f.read_text(), re.M))
                self.g("checkout", "-q", "HEAD", "--", f"notes/{p}") or f.unlink()
                self.takes.append((p, held, self.file(p)))

    def go_on(self, rnd):
        self.settle(rnd)
        if self.has("rebase-merge"):
            return self.g("add", "-A") and (
                self.g("rebase", "--continue")
                or not self.unmerged()
                and self.g("rebase", "--skip")
            )
        if self.has("rebase-apply"):
            return self.g("add", "-A") and self.g("am", "--continue")
        if self.has("CHERRY_PICK_HEAD"):
            return self.g("add", "-A") and self.g("commit", "-qm", "picked")
        if self.has("MERGE_HEAD", "REVERT_HEAD"):
            return self.g("add", "-A") and self.g("commit", "-qm", "settled")

    def commits(self, rnd):
        got = out(self.c, "rev-list", "--all", "--max-count=14").split()
        return rnd.choice(got)

    def do(self, op, seed):
        """Run one command. Returns what the oracle treats it as: hand, git, take or abort."""
        rnd = random.Random(seed)
        c, g = self.c, self.g
        x = rnd.choice(self.names)
        f, note = c / "notes" / x, f"notes/{x}"
        if op in ("edit", "note"):
            if op == "note":
                x = f"n{rnd.randrange(3)}.md"
                f = c / "notes" / x
                if x not in self.names:
                    self.names.append(x)
            if f.is_file() and self.parse(f.read_text()) is None:
                self.settle(rnd)
            if not f.exists() and out(c, "ls-files", "-v", "--", note)[:1].upper() == "S":
                self.look()  # hidden and written anew before a look: which the rule leaves out
                self.write(f, rnd=rnd)
                self.anew[x] = set(self.parse(f.read_text()))
                return "hand", x
            self.write(f, rnd=rnd)
            return "hand", x
        if op in ("part", "partcommit"):  # staged and edited again; the commit leaves the edit out
            if (
                not f.is_file()
                or self.parse(f.read_text()) is None
                or self.standing()
                or self.unmerged()
            ):
                return "hand", None
            self.write(f, rnd=rnd)
            g("add", "--", note)
            self.write(f, rnd=rnd)
            if op == "partcommit" and g("commit", "-qm", "part"):
                self.left.add(x)
            return "hand" if op == "part" or not self.others else "git", x
        if op == "again":  # a text the note had before, written once more
            if f.is_file() and self.past.get(x) and self.parse(f.read_text()):
                self.dump(f, rnd.choice(self.past[x][-3:]))
            return "hand", x
        if op == "rm":
            if f.is_file():
                if (
                    self.parse(f.read_text()) is None
                ):  # with conflict markers a reset made ordinary
                    self.takes.append(
                        (x, ("?", *re.findall(r"^[su]\d+$", f.read_text(), re.M)), None)
                    )
                f.unlink()
            return "hand", x
        if op == "undo":
            g("checkout", "-q", "--", note)
            return "hand", x
        if op == "oldtext":
            g("checkout", "-q", self.commits(rnd), "--", note)
            return "hand", x
        if op == "restore":
            g(
                *rnd.choice(
                    [
                        ("restore", "."),
                        ("checkout", "-q", "--", "notes"),
                        ("restore", "--staged", "--worktree", "notes"),
                        ("checkout", "-q", "HEAD", "--", note),
                    ]
                )
            )
            return "hand", None
        if op == "rmcommit":  # a deletion or a new name, committed at once
            if self.standing() or self.others:
                return "hand", None
            if rnd.random() < 0.6:
                g("rm", "-qf", "--", note)
            elif f.is_file() and self.parse(f.read_text()):
                y = f"m{self.step}.md"
                if g("mv", note, f"notes/{y}"):
                    self.names.append(y)
                    self.renamed[y] = x
            g("commit", "-qm", "gone")
            return "hand", x
        if op == "clean":
            g("clean", "-qfd", "--", "notes")
            return "hand", None
        if op == "commit":
            if self.has("rebase-merge", "rebase-apply"):
                return "git", None
            stood = self.standing()  # it closes a pick, merge or revert that stopped
            self.settle(rnd)
            g("add", "-A")
            g("commit", "-qm", "c")
            return "hand" if not self.others and not stood else "git", None
        if op == "amend":
            if (
                self.standing()
                or git(
                    c, "merge-base", "--is-ancestor", "HEAD", "origin/main", ok=False
                ).returncode
                == 0
            ):
                return "git", None
            self.settle(rnd)
            g("add", "-A")
            g("commit", "-q", "--amend", "-m", "am")
            return "hand", None
        if op == "new":
            stood = self.standing()  # it ends an open cherry-pick
            b = f"b{self.n}-{self.step}"
            if g("checkout", "-q", "-b", b):
                self.branches.append(b)
            return "git" if stood else "hand", None
        if op == "switch":
            g("checkout", "-q", rnd.choice(self.branches))
        elif op == "back":
            g("checkout", "-q", "-") if not self.standing() else None
        elif op == "stash":
            g("stash", "-u")
        elif op == "stashpath":
            g(
                "stash",
                "push",
                "-q",
                *rnd.choice(
                    [
                        ("--", note),
                        ("--", "notes"),
                        ("-u", "--", note),
                        ("--keep-index", "--", "notes"),
                    ]
                ),
            )
        elif op == "orphanrm":
            b = f"q{self.n}-{self.step}"
            if g("checkout", "-q", "--orphan", b):
                if rnd.random() < 0.6:
                    self.look()
                g("rm", "-rfq", ".")
                if rnd.random() < 0.5:
                    self.look()
                if rnd.random() < 0.5:
                    (c / "x").write_text("x")
                    if g("add", "x") and g("commit", "-qm", "o"):
                        self.branches.append(b)
        elif op == "pop":
            deep = rnd.random() < 0.2
            if not g("stash", "pop", *(["stash@{1}"] if deep else [])) and rnd.random() < 0.7:
                self.settle(rnd)
                g("reset", "-q")
        elif op == "apply":
            g("stash", "apply")
            self.settle(rnd) if rnd.random() < 0.7 else None
        elif op == "hard":
            stood = self.standing()  # which it ends, as an abort does
            to = rnd.choice(["HEAD", "HEAD", "HEAD~1", "origin/main"])
            was = self.files()
            at = self.tip()
            if g("reset", "-q", "--hard", to) and at == self.tip():
                self.dropped.update({p: t for p, t in was.items() if t})
            return "abort" if stood and at == self.tip() else "git", None
        elif op in ("soft", "mixed"):
            g("reset", "-q", f"--{op}", rnd.choice(["HEAD~1", "origin/main", "main"]))
        elif op == "softcommit":
            self.others.add(op)
            g("reset", "-q", "--soft", rnd.choice(["HEAD~1", "origin/main", "main"]))
            if rnd.random() < 0.5:
                self.look()
            g("commit", "-qm", "squashed")
        elif op == "unstage":
            g("reset", "-q")
        elif op == "uncache":
            g("rm", "-q", "--cached", note)
        elif op == "pull":
            if not g("pull", "-q", "--no-rebase", "origin", "main") and rnd.random() < 0.5:
                self.go_on(rnd)
        elif op == "sync":
            was = self.files()
            if g("stash", "-u"):
                if not g("pull", "-q", "--no-rebase", "origin", "main"):
                    self.go_on(rnd)
                if not g("stash", "pop"):
                    self.settle(rnd)
                    g("reset", "-q")
                    g("stash", "drop")
                    self.dropped.update({p: t for p, t in was.items() if t})
        elif op == "autostash":
            if (
                not g(
                    "pull",
                    "-q",
                    rnd.choice(["--no-rebase", "--rebase"]),
                    "--autostash",
                    "origin",
                    "main",
                )
                and rnd.random() < 0.4
            ):
                self.go_on(rnd)
        elif op == "rebase":
            stood = self.has("rebase-merge")
            if not g("pull", "-q", "--rebase", "origin", "main") and self.has("rebase-merge"):
                g("rebase", "--abort")
                return "abort" if stood else "git", None
        elif op == "rstart":
            g("pull", "-q", "--rebase", "origin", "main")
        elif op == "rebranch":
            g("fetch", "-q")
            if (
                not g(
                    "rebase",
                    "-q",
                    rnd.choice(["origin/main", "main"]),
                    rnd.choice(self.branches),
                )
                and rnd.random() < 0.5
            ):
                self.go_on(rnd)
        elif op == "quit":
            g("rebase" if self.has("rebase-merge") else "merge", "--quit")
        elif op == "abort":
            for n, cmd in (
                ("rebase-merge", "rebase"),
                ("rebase-apply", "am"),
                ("CHERRY_PICK_HEAD", "cherry-pick"),
                ("REVERT_HEAD", "revert"),
                ("MERGE_HEAD", "merge"),
            ):
                if self.has(n):
                    g(cmd, "--abort")
                    return "abort", None
        elif op == "resolve":
            self.go_on(rnd)
        elif op == "upstream":
            self.write(self.o / "notes" / rnd.choice(NAMES), "u", rnd)
            git(self.o, "commit", "-qam", "up")
        elif op == "merge":
            if not g("merge", "-q", rnd.choice(self.branches)) and rnd.random() < 0.5:
                self.go_on(rnd)
        elif op == "squash":
            g("merge", "-q", "--squash", rnd.choice(self.branches))
        elif op == "revert":
            stood = self.standing()  # a `revert -n` before it, which the abort ends too
            if not g("revert", "--no-edit", "HEAD") and rnd.random() < 0.5:
                if g("revert", "--abort") and stood:
                    return "abort", None
            return "take", None
        elif op == "revertn":
            g("revert", "-n", "HEAD")
            return "take", None
        elif op == "pick":
            g("cherry-pick", self.commits(rnd))
            return "take", None
        elif op == "pickn":
            g("cherry-pick", "-n", self.commits(rnd))
            return "take", None
        elif op == "am":
            if not self.standing():
                p = self.d / f"p{self.step}"
                g(
                    "format-patch",
                    "-q",
                    f"-{rnd.choice([1, 2])}",
                    "-o",
                    str(p),
                    self.commits(rnd),
                )
                g(
                    "am",
                    "-q",
                    *(["-3"] if rnd.random() < 0.5 else []),
                    *map(str, sorted(p.glob("*"))),
                )
                return "take", None
        elif op == "ignore":
            with open(c / ".gitignore", "a") as fh:
                fh.write(note + "\n")
        elif op == "assume":
            g("update-index", rnd.choice(["--assume-unchanged", "--skip-worktree"]), note)
        elif op == "unassume" and not self.has("info/sparse-checkout"):
            g("update-index", "--no-assume-unchanged", note)
            g("update-index", "--no-skip-worktree", note)
        elif op == "sparse":
            g("sparse-checkout", "set", "--no-cone", rnd.choice(["nothing", "notes/a.md"]))
            self.look()  # a note written anew before a look is which the rule leaves out
        elif op == "unsparse":
            g("sparse-checkout", "disable")
        elif op == "push":
            g("push", "-q", "origin", "HEAD:refs/heads/x")
        elif op == "detach":
            g("checkout", "-q", "--detach", rnd.choice(["HEAD", "origin/older", "origin/main"]))
        elif op == "orphan":
            b = f"o{self.n}-{self.step}"
            if g("switch", "-q", "--orphan", b):
                self.branches.append(b)
        elif op == "helper":
            w, b = self.d / f"w{self.step}", f"h{self.step}"
            if g("worktree", "add", "-q", str(w), "-b", b):
                self.elsewhere(w, rnd)
                how = rnd.choice(
                    [
                        ["merge", "-q"],
                        ["merge", "-q", "--no-ff"],
                        ["rebase", "-q"],
                        ["cherry-pick"],
                        ["switch", "-q"],
                    ]
                )
                if how[0] == "switch":
                    g("worktree", "remove", "--force", str(w))
                if g(*how, b) and how[0] == "switch":
                    self.branches.append(b)
                elif self.standing() and rnd.random() < 0.5:
                    self.go_on(rnd)
                g("worktree", "remove", "--force", str(w))
        elif op == "clone2":
            t = self.d / f"t{self.step}"
            git(self.d, "clone", "-q", "c", str(t))
            if (t / ".git").exists() and git(
                t, "rev-parse", "-q", "--verify", "HEAD", ok=False
            ).returncode == 0:
                git(t, "checkout", "-q", "-B", "tmp")
                self.elsewhere(t, rnd)
                if (
                    not g(
                        "pull",
                        "-q",
                        rnd.choice(["--no-rebase", "--rebase"]),
                        f"../t{self.step}",
                        "tmp",
                    )
                    and rnd.random() < 0.5
                ):
                    self.go_on(rnd)
            shutil.rmtree(t, ignore_errors=True)  # git may still tidy up in it
        return "git", None

    def elsewhere(self, top, rnd):
        for _ in range(rnd.choice([1, 1, 2])):
            self.write(top / "notes" / rnd.choice(self.names), rnd=rnd)
            git(top, "add", "-A", ok=False)
            git(top, "commit", "-qm", "h", ok=False)
        if rnd.random() < 0.25 and git(top, "revert", "--no-edit", "HEAD", ok=False).returncode == 0:
            for line in out(top, "diff-tree", "-r", "HEAD~1", "HEAD", "--", "notes").splitlines():
                meta, _, p = line.partition("\t")
                blob = meta.split()[2]
                if blob.strip("0"):
                    self.withdrawn.add((p[6:], self.parse(out(top, "cat-file", "-p", blob))))

    # -- the oracle

    def settled(self):
        """The texts that only a merge commit of HEAD's own holds."""
        got = set()
        for line in (
            git(
                self.c,
                "rev-list",
                "--merges",
                "--parents",
                "HEAD",
                "--not",
                "--remotes=origin",
                ok=False,
            )
            .stdout.decode()
            .splitlines()
        ):
            t, *ps = [self.w.commit(x) for x in line.split()]
            got |= {(p[6:], x) for p, x in t.items() if all(q.get(p) != x for q in ps)}
        return {(p, tuple(x)) for p, x in ((p, self.blob(x)) for p, x in got) if x}

    def act(self, op, seed):
        self.step += 1
        before = self.files()
        stood = self.standing()
        for who in ("AUTHOR", "COMMITTER"):
            self.patch.setenv(f"GIT_{who}_DATE", f"{1700000000 + self.step * 60} +0000")
        hd = self.head()
        # an older tree that a reset left under a newer commit: what git merges from it is which the rule leaves out
        self.reverts += [
            (p, t, before[p])
            for p, t in hd.items()
            if t and before.get(p) and not self.le(t, before[p])
        ]
        self.merged |= self.settled()
        clash = set(self.unmerged())
        how, x = self.do(op, seed)
        after = self.files()
        if op in (
            "pull",
            "rebase",
            "rstart",
            "autostash",
            "rebranch",
            "clone2",
            "helper",
            "resolve",
            "sync",
        ):
            still = self.settled()  # a rebase drops merge commits, and what only they held: which the rule leaves out
            self.takes += [
                (p, t, after.get(p))
                for p, t in self.merged - still
                if not self.le(t, after.get(p))
            ]
        now = self.head()
        self.reverts += [
            (p, t, now.get(p))
            for p, t in hd.items()
            if op in ("commit", "softcommit") and t != now.get(p)
        ]
        for (
            p,
            ids,
        ) in (
            self.anew.items()
        ):  # git merges it as an edit of the hidden text: which the rule leaves out
            f = self.c / "notes" / p
            held = set(re.findall(r"^[su]\d+$", f.read_text(), re.M)) if f.is_file() else set()
            if (
                how != "hand"
                and now.get(p)
                and after[p] != before.get(p)
                and held & ids
                and held - ids
            ):
                self.takes.append((p, now[p], ("?", *held)))
        for p, x0 in self.renamed.items():  # git merges what the hand did under the old name
            if (
                before.get(p)
                and after.get(p) != before[p]
                and (x0, before[p], after.get(p)) in self.takes
            ):
                self.takes.append((p, before[p], after[p]))
        for p in after:
            if how in ("hand", "take") and before.get(p) and after[p] != before.get(p):
                self.takes.append((p, before[p], after[p]))
            if how == "take" and hd.get(p) and after[p] != hd[p]:
                self.takes.append((p, hd[p], after[p]))
            if how in ("hand", "take") and p in self.dropped and after[p] != before.get(p):
                self.takes.append((p, self.dropped[p], after[p]))
            if how == "hand" and after[p] != before.get(p):
                self.hands.setdefault(p, before.get(p))
        if (
            how == "hand"
            and clash
            and not self.has("logs/refs/stash", "MERGE_AUTOSTASH", "rebase-merge/autostash")
        ):  # a clash settled by hand: what stands then is the hand's answer
            for p in clash - set(self.unmerged()):
                self.takes += [
                    (p, s, after.get(p))
                    for q, s in self.owed
                    if q == p and not self.le(s, after.get(p))
                ]
        for p, t in after.items():
            step = (p, before.get(p), t)
            if t and op in ("oldtext", "again", "undo", "restore", "revert"):
                # A text that holds the one it replaced is the newer one: home must keep it.
                if not before.get(p) or not self.le(before[p], t):
                    self.back.add(step)
            elif op in ("hard", "stash", "stashpath") and (p, t, before.get(p)) in self.back:
                self.takes.append(step)  # git takes that back, and home has the other again
            if t and t[0] != "?" and t != before.get(p):
                self.past.setdefault(p, []).append(t)
            if op == "hard" and p in self.left and before.get(p) and t != before[p]:
                # a commit that left the edit out and a hard reset in one look: which the rule leaves out
                self.takes.append((p, before[p], t))
        if how != "hand":
            self.others.add(op)
        if stood and self.opened is None:
            self.opened = self.step - 1
        if how == "abort":
            for (p, s), at in self.owed.items():
                if (
                    self.opened is not None
                    and at >= self.opened
                    and (not self.le(s, after.get(p)) or not any(i[0] == "s" for i in s))
                ):  # home has what it had before
                    self.takes.append(
                        (p, s, after.get(p) if any(i[0] == "s" for i in s) else None)
                    )
        if not self.standing():
            self.opened = None
        elif self.opened is None:
            self.opened = self.step
        if not self.has("rebase-merge"):
            self.passing |= {(p, t) for p, t in self.head().items() if t} - self.withdrawn

    def excused(self, p, s, home):
        merges = self.others & {
            "pull",
            "rebase",
            "rstart",
            "merge",
            "autostash",
            "rebranch",
            "sync",
            "helper",
            "clone2",
            "resolve",
            "am",
            "pick",
            "pickn",
            "squash",
            "revert",
            "revertn",
        }
        takes = [(a, b) for q, a, b in self.takes + (self.reverts if merges else []) if q == p]
        if any(self.le(s, a) and not self.le(s, b) for a, b in takes):
            return True

        def has(t, j):
            return bool(t) and (
                any(self.under(s[j], x) for x in t[1:])
                if t[0] == "?"
                else self.under(s[j], t[j])
            )

        def taken(j):  # git may since have merged what a hand took back
            return any(has(a, j) and not has(b, j) for a, b in takes)

        return any(all(has(t, j) or taken(j) for j in range(3)) for t in home.values())

    def look(self):
        old = {p: dict(v) for p, v in self.home().items()} if self.step else {}
        was = {p[6:]: self.blob(t) for p, t in self.w.states().items() if t}
        unborn = self.w.memory.head is None
        stood = (
            {}
            if unborn
            else {p[6:]: self.blob(t) for p, t in self.w.commit(self.w.memory.head).items()}
        )
        self.w.look()
        unborn = (
            unborn or self.w.memory.head is None
        )  # nothing done by hand there is proof: which the rule leaves out
        home = self.home()
        now = self.files()
        waits = set(self.unmerged())
        new = {
            x[6:]
            for x in out(
                self.c, "ls-files", "-oi", "--exclude-standard", "--", "notes"
            ).splitlines()
        }
        # a note git ignores from its first moment isn't watched
        for p, t in {
            *(
                (p, t)
                for p, t in now.items()
                if t and p not in waits and (p in home or p not in new)
            ),
            *self.passing,
        }:
            if t[0] != "?" and any(i[0] == "s" for i in t):
                self.owed.setdefault((p, t), self.step)
        for p, v in home.items():
            for t in v.values():
                if t[0] != "?":
                    self.owed.setdefault((p, t), self.step)
        for p, s in list(self.owed):
            if any(self.le(s, t) for t in home.get(p, {}).values() if t):
                continue
            if not self.excused(p, s, home.get(p, {})):
                raise AssertionError(
                    f"{p} {'/'.join(s)} isn't home (home {['/'.join(t or '?') for t in home.get(p, {}).values()]})"
                )
            del self.owed[p, s]  # what took its place is owed from here on
        detached = git(self.c, "symbolic-ref", "-q", "HEAD", ok=False).returncode != 0
        flagged = any(
            x[0] != "H" for x in out(self.c, "ls-files", "-v", "--", "notes").splitlines()
        )
        ignored = (self.c / ".gitignore").exists()
        if not self.others and not flagged and not ignored and not unborn:
            # there HEAD's own state is no proof: which the rule leaves out
            bare = detached or self.has(
                "MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply"
            )
            hd = self.head() if bare else {}
            held = [
                (
                    {x[6:]: t for x, t in self.w.commit(e).items()},
                    {x[6:]: t for x, t in self.w.commit(e + "^1").items()},
                )
                for e in out(self.c, "stash", "list", "--format=%H").split()
            ]
            for p, before in self.hands.items():
                f = self.c / "notes" / p
                sha = (
                    out(self.c, "hash-object", "--", f"notes/{p}").strip()
                    if f.is_file()
                    else None
                )
                if any(e.get(p) == sha != o.get(p) for e, o in held):
                    continue  # the state a stash entry holds is no proof, and stays out
                t, had = now.get(p), set(old.get(p, {}).values())
                if p in waits or bare and t == hd.get(p):
                    continue
                if (
                    t is None
                    and before in had
                    and before is not None
                    and before in home.get(p, {}).values()
                    and was.get(p)
                ):
                    raise AssertionError(f"{p} was deleted by hand and is home")
                own = home.get(p, {}).get(p)
                if (
                    t is None
                    and before
                    and was.get(p) == before
                    and stood.get(p) == before
                    and list(old.get(p, {})) == [p]
                    and own
                    and own[0] != "?"
                    and self.le(own, before)
                ):
                    raise AssertionError(
                        f"{p} was deleted by hand and an earlier text of it is home"
                    )
                if (
                    t is not None
                    and t not in home.get(p, {}).values()
                    and (t != was.get(p) or t in had)
                ):
                    raise AssertionError(f"{p} has {'/'.join(t)} by hand and home hasn't")
        # what home gave up for an older text or a deletion by hand comes back when a reset or a stash takes that back
        calm = not flagged and not ignored and not unborn and not self.standing()
        for p in {*old, *home}:
            had, own, (texts, put) = (
                old.get(p, {}).get(p),
                home.get(p, {}).get(p),
                self.gave.get(p, ((), None)),
            )
            if (
                calm
                and self.others
                and self.others <= {"hard", "stash", "stashpath"}
                and p not in self.hands
                and p not in waits
                and now.get(p) in texts
                and now.get(p) != was.get(p)
                and was.get(p) == put == had
            ):
                if own != now[p]:
                    raise AssertionError(
                        f"{p}: git took back what was put by hand, and home keeps it"
                    )
            if own != had:
                if (
                    not self.others
                    and had
                    and had[0] != "?"
                    and own == now.get(p)
                    and (own is None or own[0] != "?" and self.le(own, had))
                ):
                    self.gave[p] = (texts if put == had else ()) + (had,), own
                else:
                    self.gave.pop(p, None)
        self.passing, self.dropped, self.hands, self.others = set(), {}, {}, set()
        self.left = set()
        # what the hand once took away and has written again, and home has, is owed anew
        self.takes = [
            (p, a, b)
            for p, a, b in self.takes
            if not (a and a == now.get(p) and a in home.get(p, {}).values())
        ]


@pytest.fixture
def plain_git(monkeypatch):
    """git with no settings but the clone's own, and looks that wait for nothing."""
    for key, value in {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_EDITOR": "true",
        "GIT_AUTHOR_NAME": "a",
        "GIT_COMMITTER_NAME": "a",
        "GIT_AUTHOR_EMAIL": "a@example.invalid",
        "GIT_COMMITTER_EMAIL": "a@example.invalid",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(notesedits, "INDEX_STILL_S", 0.0)
    return monkeypatch


@pytest.mark.parametrize(
    "name, commands, seed",
    [
        *(("new", NEW, seed) for seed in range(8)),
        *(("back", BACK, seed) for seed in range(6)),
        *(("again", AGAIN, seed) for seed in range(6)),
    ],
)
def test_random_histories(tmp_path, plain_git, name, commands, seed):
    """Whatever the session wrote is home, and what it took back is not."""
    rnd = random.Random(f"{name}{seed}")
    ops = [
        (rnd.choice(commands), rnd.randrange(1 << 30), rnd.random() > 0.35)
        for _ in range(rnd.randint(6, 24))
    ]
    history, done = History(tmp_path, name, plain_git), []
    try:
        for op, op_seed, look in ops:
            done.append(op)
            history.act(op, op_seed)
            # Hidden and written anew before a look can't be told from an edit.
            if look or history.has("info/sparse-checkout"):
                done.append("look")
                history.look()
        history.look()
    except AssertionError as exc:
        raise AssertionError(f"{exc} after {' | '.join(done)}") from exc
