"""The git calls moxi-dev's steps share, each through the core's `moxi.git.run`.

`ask` runs one git and returns its `moxi.git.Answer`. `read` is for a step that needs
git's output: the answer when git exited 0, else the step's own error. `answered` is for a
step that goes on where git says no: any answer git gave, and the step's error only when it
gave none. `place` asks where the repository is, and None is a folder in none. `files` lists the files git knows, which most steps start from.

Three things are the same for every call:

- git gets `TIMEOUT_S`, which only a git that hangs reaches.
- git keeps the caller's own git variables unless `clean_env=True`: a pre-commit hook that
  runs a step gives it the commit's index, in `GIT_INDEX_FILE`, and the step reads that one.
- git and ssh may ask a person, since in a partial clone a read may have to fetch. On Linux
  and macOS that takes a window or a helper (an askpass program, an ssh agent, a credential
  helper): git has no terminal there, so a question typed at one fails with git's words.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from moxi import git

#: The seconds one git gets: far more than any read here takes.
TIMEOUT_S = 600.0

#: Makes the error a step raises for an answer that isn't `ok`.
Refusal = Callable[[git.Answer], Exception]


def ask(root: str | os.PathLike, *args: str, stdin_data: bytes | None = None,
        clean_env: bool = False, tell_no_repo: bool = False) -> git.Answer:
    """What came of `git -C <root> <args>`; the options are `moxi.git.run`'s."""
    return git.run(root, *args, timeout_s=TIMEOUT_S, stdin_data=stdin_data,
                   clean_env=clean_env, asks=True, tell_no_repo=tell_no_repo)


def read(root: str | os.PathLike, *args: str, refusal: Refusal | None = None,
         stdin_data: bytes | None = None, clean_env: bool = False,
         tell_no_repo: bool = False) -> git.Answer:
    """`ask`'s answer when git exited 0. Any other raises what `refusal` makes of it, or
    without one what `subprocess.run(..., check=True)` raises: `CalledProcessError`,
    `TimeoutExpired`, or the `OSError` of a git that didn't start."""
    return _ok(ask(root, *args, stdin_data=stdin_data, clean_env=clean_env,
                   tell_no_repo=tell_no_repo), refusal)


def answered(root: str | os.PathLike, *args: str,
             refusal: Refusal | None = None) -> git.Answer:
    """`ask`'s answer when git gave one, a no included. A git that gave none (out of time,
    not started, ended before it finished) raises as `read` does."""
    answer = ask(root, *args)
    return answer if answer.answered else _ok(answer, refusal)


def place(root: str | os.PathLike, *args: str, refusal: Refusal | None = None) -> str | None:
    """What `git rev-parse <args>` says about where `root`'s repository is, without its line
    end, or None when `root` is in no repository. Any other failure raises as `read` does,
    a repository git refuses to read among them."""
    answer = ask(root, "rev-parse", *args, tell_no_repo=True)
    return None if answer.state == git.NO_REPO else _ok(answer, refusal).line


def _ok(answer: git.Answer, refusal: Refusal | None) -> git.Answer:
    if not answer.ok:
        if refusal is not None:
            raise refusal(answer)
        answer.completed().check_returncode()
    return answer


def words(answer: git.Answer) -> str:
    """Why `answer` isn't `ok`, for a step's error: all git wrote to stderr when it ran to
    its end and wrote something there, else `answer.said`."""
    wrote = answer.err.decode("utf-8", "replace").strip()
    return wrote if answer.answered and wrote else answer.said


def files(root: str | os.PathLike, *pathspecs: str, refusal: Refusal | None = None,
          clean_env: bool = False, walk: bool = False) -> list[str]:
    """The files git knows under `root`, tracked or untracked and not ignored, each once
    by its path from `root` with `/`, sorted; with `pathspecs`, those that match one.

    A git that doesn't list them raises as `read` does. With `walk`, one that answers
    that it can't (outside a repository, say) gives every file under `root` instead; one
    that gave no answer still raises."""
    answer = ask(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                 "--", *pathspecs, clean_env=clean_env)
    if walk and answer.answered and not answer.ok:
        root = Path(root)
        return sorted(path.relative_to(root).as_posix() for path in root.rglob("*")
                      if path.is_file())
    return sorted({path for path in _ok(answer, refusal).text.split("\0") if path})


__all__ = [
    # keep-sorted start
    "Refusal",
    "TIMEOUT_S",
    "answered",
    "ask",
    "files",
    "place",
    "read",
    "words",
    # keep-sorted end
]
