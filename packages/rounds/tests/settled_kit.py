"""A repo whose own command settles a file in a merge, for the settled files' tests.

`news.txt` holds a line for each change, newest first, and git merges it by keeping both
sides' lines (union). The repo wants them sorted, so `settle.py MODE TARGET TIP`,
committed in it, writes them so, under a first line that names the two commits' own first
lines, target's first: a merge settled with its sides swapped reads otherwise. Other
modes: `fail` exits 3, `fail-on-bad` does while the build's news has the word "bad",
`nothing-or-bad` does so too and else writes nothing, `other` also writes a file outside
`paths`, and `nothing` writes nothing. Run with
`sys.executable`, so no tool of the machine's is assumed.
"""

from __future__ import annotations

import json
import shlex
import sys

SETTLE = r'''
import pathlib, subprocess, sys
mode, target, tip = sys.argv[1:]
def news(commit):
    return subprocess.run(["git", "show", commit + ":news.txt"], capture_output=True,
                          check=True).stdout.decode("utf-8").split("\n")
if mode == "fail" or mode.endswith("bad") and any("bad" in one for one in news(tip)):
    print("the news can't be sorted")
    sys.exit(3)
if mode.startswith("nothing"):
    sys.exit(0)
file = pathlib.Path("news.txt")
lines = {one for one in file.read_bytes().decode("utf-8").splitlines()
         if one and not one.startswith("#")}
head = f"# {news(target)[0]} | {news(tip)[0]}"
file.write_bytes("\n".join([head, *sorted(lines), ""]).encode("utf-8"))
if mode == "other":
    pathlib.Path("extra.txt").write_text("written by the settling\n", encoding="utf-8")
'''


def table(mode: str = "sort") -> str:
    """The `settled_files` line of a project's settings."""
    command = f"{shlex.quote(sys.executable)} settle.py {mode} {{target}} {{tip}}"
    return f'settled_files = {{ paths = ["news.txt"], commands = [{json.dumps(command)}] }}'


def start(repo) -> None:
    """Give the repo the command, the news and the merge rule for them, on `main`."""
    repo.git("config", "user.name", "coder")
    repo.git("config", "user.email", "coder@example.test")
    (repo.root / "settle.py").write_text(SETTLE, encoding="utf-8")
    (repo.root / ".gitattributes").write_bytes(b"news.txt merge=union text eol=lf\n")
    (repo.root / "news.txt").write_bytes(b"old\n")
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", "news")


def news(*lines: str) -> str:
    """The text of `news.txt` with `lines` above the old one, as a build writes it."""
    return "\n".join([*lines, "old", ""])
