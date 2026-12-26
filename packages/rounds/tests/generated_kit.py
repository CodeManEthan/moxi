"""A repo whose generated files conflict, for the rebuild's tests.

`build.py`, committed in the repo, writes `out/<name>.gen` from each `src/<name>.txt` and
`out/stämp`, a digest of every source, as a web build writes its bundles and stamp. Two
branches that change different sources merge those sources cleanly and conflict on the
stamp alone. Its first argument picks what else it does: `source` also writes a source,
`nothing` writes nothing, `append` adds a line to the stamp and writes nothing else,
`stage-source` also writes a source and stages it, `add` builds and stages the outputs,
`fail` exits 3, `sleep` sleeps, and `fail-on-b` writes an
untracked output and exits 4 while `src/b.txt` holds "round b". Run with
`sys.executable`, so no tool of the machine's is assumed.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys

from moxi_rounds import gitreads

BUILD = r'''
import hashlib, pathlib, sys, time
mode = sys.argv[1] if len(sys.argv) > 1 else "build"
if mode == "nothing":
    sys.exit(0)
if mode == "fail":
    print("broken build: src/a.txt does not parse")
    sys.exit(3)
if mode == "sleep":
    time.sleep(600)
if mode == "append":
    with open("out/stämp", "a", encoding="utf-8") as fh:
        fh.write("appended\n")
    sys.exit(0)
out = pathlib.Path("out")
out.mkdir(exist_ok=True)
if mode == "fail-on-b" and "round b" in pathlib.Path("src/b.txt").read_text("utf-8"):
    (out / "junk.gen").write_text("left by a failed build\n", encoding="utf-8")
    print("b does not build")
    sys.exit(4)
digest = hashlib.sha256()
for src in sorted(pathlib.Path("src").glob("*.txt")):
    text = src.read_text(encoding="utf-8")
    digest.update(src.name.encode() + b"\0" + text.encode())
    (out / (src.stem + ".gen")).write_text(text.upper(), encoding="utf-8")
(out / "stämp").write_bytes((digest.hexdigest() + "\n").encode("utf-8"))
if mode in ("source", "stage-source"):
    pathlib.Path("src/extra.txt").write_text("written by the build\n", encoding="utf-8")
if mode in ("add", "stage-source"):
    import subprocess
    subprocess.run(["git", "add", "--all"], check=True)
'''

STAMP = "out/stämp"
MESSAGE = "Merge branch 'side'"


def command(mode: str = "build") -> str:
    return f"{shlex.quote(sys.executable)} build.py {mode}"


def generated_files(*modes: str, timeout_s: int = 60) -> dict:
    """A `generated_files` table, as `settings.generated_files` gives one."""
    return {"paths": ["out/*"], "commands": [command(one) for one in modes or ("build",)],
            "timeout_s": timeout_s}


def build(repo) -> None:
    subprocess.run([sys.executable, "build.py"], cwd=repo.root, check=True)


def edit(repo, name: str, text: str) -> str:
    """Change `src/<name>`, rebuild, and commit both: the new commit."""
    (repo.root / "src" / name).write_text(text + "\n", encoding="utf-8")
    build(repo)
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", f"change {name}")
    return repo.rev()


def start(repo) -> None:
    """Give the repo the build script, two sources and their outputs, on `main`."""
    repo.git("config", "user.name", "coder")
    repo.git("config", "user.email", "coder@example.test")
    (repo.root / "build.py").write_text(BUILD, encoding="utf-8")
    (repo.root / "src").mkdir()
    for name in ("a.txt", "b.txt"):
        (repo.root / "src" / name).write_text(f"{name} one\n", encoding="utf-8")
    build(repo)
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", "sources and outputs")


def diverge(repo, *, same_source: bool = False) -> str:
    """A branch `side` and `main` that each change a source and rebuild: different
    sources, or the same one when `same_source`. Leaves `main` checked out; gives
    `side`'s tip."""
    start(repo)
    base = repo.rev()
    repo.switch("side", new_from=base)
    side = edit(repo, "a.txt", "side's a")
    repo.switch("main")
    edit(repo, "a.txt" if same_source else "b.txt", "main's change")
    return side


def merge(repo, ref: str, message: str = MESSAGE) -> int:
    """`git merge --no-ff` of `ref` into the checked-out branch, as rounds runs it: the
    exit code."""
    done = subprocess.run(["git", "-C", str(repo.root), "merge", "--no-ff", "--no-edit",
                           "-m", message, ref], env=repo.env(), capture_output=True,
                          text=True, encoding="utf-8", check=False)
    return done.returncode


def status(repo) -> str:
    return repo.git("status", "--porcelain", "--untracked-files=all")


def product_git(*args: str) -> str:
    """Run git as rounds runs it, in `gitreads.git_env`, and give what it printed,
    stripped: it reads the machine's and the account's git config, whose
    `core.autocrlf` (true in Git for Windows' own config) decides what rounds' checkout
    writes."""
    done = subprocess.run(["git", *args], env=gitreads.git_env(), capture_output=True,
                          text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout.strip()


def place_status(place) -> str:
    """`status` of a folder only rounds' git writes (the lander's place), read with the
    git config that git reads, so a line-ending conversion its checkout made reads as
    no change."""
    return product_git("-C", str(place), "status", "--porcelain", "--untracked-files=all")


def hook(repo, event: str, body: str) -> None:
    """Install a git hook `event` that runs the Python `body`."""
    hooks = repo.root / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    path = hooks / event
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    os.chmod(path, 0o755)
