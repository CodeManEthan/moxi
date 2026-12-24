"""Running git the same way everywhere, with an answer that says what happened.

`run(root, *args)` runs `git -C <root> <args>` through `moxi.proc.run` and returns an
`Answer`. It raises nothing for what git did. The answer's `state` is one of five:

- `OK`: git exited 0.
- `FAILED`: git exited with another code. Many commands say "no" with 1, so a caller that
  asks such a question reads `code`.
- `NO_REPO`: git exited 128 because the folder is in no repository. Only a call with
  `tell_no_repo=True` finds this out; without it, it is `FAILED`.
- `TIMED_OUT`: the time limit passed, and git and everything it started was ended.
- `NOT_RUN`: no git is on `PATH`, or the system couldn't start it.

In the last two git gave no answer, so what was asked is not known. Nor is it for a
`FAILED` git that was ended before it finished: by a signal on Linux and macOS (a negative
`code`), by a crash or a closed console on Windows (a `code` of 0xC0000000 or above).
`answered` is false for all three.

**The environment.** git always gets an environment built here, in this order: `env`, or
this process's when none is given; less git's own variables (`LOCAL_VARS` and
`PATHSPEC_VARS`), so the folder given decides the repository and not the shell or git hook
this process was started from; plus the settings that stop questions; plus `extra_env`,
which wins over all of it. `clean_env=False` keeps git's variables, for a caller in a git
hook that needs the hook's index. The two variables that carry settings (`CONFIG_VARS`)
are kept unless `keep_config=False`: a host may hold its proxy or its sign-in there.

**Questions.** git asks none unless `asks=True`. The terminal prompt is off, and before a
command that reaches a remote ssh runs in batch mode, unless the user set their own ssh:
`GIT_SSH_COMMAND` or `GIT_SSH` in the environment, a `-c core.sshCommand=...`, or the
repository's `core.sshCommand`, read with one `git config` call first. `BATCH_SSH` itself,
in `env` or `extra_env`, is never taken for the user's: before such a command it gives way
to a `core.sshCommand` or a `GIT_SSH`.

A command that fetches by itself, such as a checkout in a partial clone, isn't seen as
reaching a remote, so ssh isn't put in batch mode there and may ask. On Windows such a
question would wait unseen until the time limit, so a caller where that can happen passes
`asks=True`.

On Linux and macOS git runs in a session of its own, so that all it started can be ended
at the time limit, and so it has no terminal. With `asks=True` a question reaches a person
there only through a window or a helper (an askpass program, an ssh agent, a credential
helper); one that would be typed at a terminal can't be asked, and git fails with its
words. On Windows a git run with `asks=True` keeps the caller's console.

**Finding git.** `find` looks on the `PATH` of the environment git will get, and gives a
full path. When it finds none, nothing is started: the bare name is never tried, which on
Windows would run a git in the current folder.

**On Windows** git opens no console window, except where a question would then wait
unseen: with `asks`, before a command that reaches a remote with the user's own ssh, and
before one that can make a commit or a tag, or push, which may start a signing program.

git's words are translated, so they are for showing (`Answer.said`), never for deciding.

`env` and `without_repo` give an environment to code that can't use `run`: `env` the one
`run` builds, for a conversation with a running git, and `without_repo` the caller's less
git's variables, for a program that isn't git.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field

_WINDOWS = sys.platform == "win32"

#: The variables that tie a git to one repository or one call: the names `git rev-parse
#: --local-env-vars` gives, and `GIT_INTERNAL_SUPER_PREFIX`, which older gits give too.
LOCAL_VARS = (
    # keep-sorted start
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_DIR",
    "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_INTERNAL_SUPER_PREFIX",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
    # keep-sorted end
)
#: The two of `LOCAL_VARS` that carry settings and name no repository.
CONFIG_VARS = ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS")
#: git's global pathspec variables, which `--local-env-vars` does not list.
PATHSPEC_VARS = ("GIT_GLOB_PATHSPECS", "GIT_ICASE_PATHSPECS", "GIT_LITERAL_PATHSPECS",
                 "GIT_NOGLOB_PATHSPECS")

#: The seconds a call gets unless it gives its own.
TIMEOUT_S = 30.0
#: The ssh command git runs when the user set none of their own: one that asks nothing.
BATCH_SSH = "ssh -o BatchMode=yes"
#: The most characters `Answer.said` holds.
SAID_CHARS = 200

#: What an answer's `state` can be.
OK, FAILED, NO_REPO = "ok", "failed", "no-repo"
TIMED_OUT, NOT_RUN = "timed-out", "not-run"

_NAME = "git.exe" if _WINDOWS else "git"
#: The exit code git dies with, outside a repository and for many other faults.
_DIED = 128
#: The lowest of the statuses Windows gives a program that crashed or was ended with its
#: console.
_ENDED_STATUS = 0xC0000000

#: The commands that can reach a remote (`remote` only with one of `_REMOTE_VERBS`, or an
#: `add` that fetches).
_REMOTE_COMMANDS = frozenset({"archive", "clone", "fetch", "ls-remote", "pull", "push",
                              "remote", "submodule"})
_REMOTE_VERBS = frozenset({"prune", "set-head", "show", "update"})
#: The commands that can sign a commit, a tag or a push, so start a signing program.
_SIGNING_COMMANDS = frozenset({"am", "cherry-pick", "commit", "commit-tree", "merge",
                               "pull", "push", "rebase", "revert", "tag"})
#: The commands that do their work outside a repository too, where an exit 128 says
#: nothing about the folder.
_NO_REPO_NEEDED = frozenset({
    "apply", "bugreport", "check-ref-format", "column", "config", "credential", "diagnose",
    "for-each-repo", "get-tar-commit-id", "hash-object", "help", "index-pack", "init",
    "init-db", "interpret-trailers", "mailinfo", "mailsplit", "merge-file", "patch-id",
    "shortlog", "show-index", "stripspace", "var", "verify-pack", "version"})
#: git's own options that take their value as the next argument.
_VALUED = frozenset({"--attr-source", "--config-env", "--git-dir", "--namespace",
                     "--work-tree", "-C", "-c"})


# -- the answer ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Answer:
    """What came of one git call.

    `argv` is the command as it was started, `state` one of `OK`, `FAILED` (a git that was
    ended before it finished included), `NO_REPO`, `TIMED_OUT` and `NOT_RUN`, `code` the
    exit code the system gave (None for a `TIMED_OUT` or a `NOT_RUN`), `out` and `err` the
    bytes it wrote, and `timeout_s` the call's time limit. `error` is the `OSError` behind
    a `NOT_RUN`, else None."""

    argv: tuple[str, ...]
    state: str
    code: int | None
    out: bytes
    err: bytes
    timeout_s: float
    error: OSError | None = field(default=None, repr=False, compare=False)

    @property
    def ok(self) -> bool:
        """Whether git exited 0."""
        return self.state == OK

    @property
    def answered(self) -> bool:
        """Whether git ran to its end, whatever it said. False for a `TIMED_OUT`, a
        `NOT_RUN`, and a `FAILED` git that a signal, a crash or a closed console ended."""
        return self.state in (OK, FAILED, NO_REPO) and not _was_ended(self.code)

    @property
    def text(self) -> str:
        """`out` as UTF-8, with bytes that aren't kept as surrogates: for a path that will
        be opened."""
        return self.out.decode("utf-8", "surrogateescape")

    @property
    def shown(self) -> str:
        """`out` as UTF-8, with bytes that aren't replaced: for what is stored, sent or
        printed."""
        return self.out.decode("utf-8", "replace")

    @property
    def line(self) -> str:
        """`text` without its line end."""
        text = self.text
        if _WINDOWS and text.endswith("\r\n"):
            return text[:-2]
        return text.removesuffix("\n")

    @property
    def said(self) -> str:
        """One line for a person, of at most `SAID_CHARS` characters: all git wrote to
        stderr, or why there is no answer; for a git that was ended before it finished,
        that and then its words. Empty for a git that exited 0 and wrote nothing
        there."""
        if self.state == TIMED_OUT:
            unit = "second" if self.timeout_s == 1 else "seconds"
            return f"git gave no answer in {self.timeout_s:g} {unit}"
        if self.state == NOT_RUN:
            if not os.path.dirname(self.argv[0]):
                return "no git is on PATH"
            why = "" if self.error is None else self.error.strerror or str(self.error)
            return _one_line(f"git could not run: {why or 'the system gave no reason'}")
        words = _one_line(self.err.decode("utf-8", "replace"))
        if _was_ended(self.code):
            how = f"git was ended {_ended_by(self.code)}"
            return _one_line(f"{how}: {words}" if words else how)
        return words or ("" if self.ok else f"git exited {self.code}")

    def completed(self, *, binary: bool = False):
        """The answer as a `subprocess.CompletedProcess`, its `stderr` text and its
        `stdout` text or, with `binary`, bytes; both as `text` decodes. Raises the
        `OSError` behind a `NOT_RUN` and `subprocess.TimeoutExpired` for a `TIMED_OUT`."""
        import subprocess

        if self.state == TIMED_OUT:
            raise subprocess.TimeoutExpired(list(self.argv), self.timeout_s,
                                            output=self.out, stderr=self.err)
        if self.state == NOT_RUN:
            raise self.error or OSError(self.said)
        return subprocess.CompletedProcess(
            list(self.argv), self.code, self.out if binary else self.text,
            self.err.decode("utf-8", "surrogateescape"))


def _was_ended(code: int | None) -> bool:
    """Whether `code` is the system's for a program that was ended before it finished: a
    signal's negative number, or on Windows a status of 0xC0000000 or above."""
    if code is None:
        return False
    return code >= _ENDED_STATUS if _WINDOWS else code < 0


def _ended_by(code: int) -> str:
    """What ended a program with this `code`: "by SIGKILL", "with code 0xC000013A"."""
    if _WINDOWS:
        return f"with code 0x{code:08X}"
    import signal

    try:
        return f"by {signal.Signals(-code).name}"
    except ValueError:
        return f"by signal {-code}"


def _one_line(text: str) -> str:
    """`text` with each run of white space, line breaks included, one space, cut at
    `SAID_CHARS`."""
    words = " ".join(text.encode("utf-8", "replace").decode("utf-8").split())
    return words if len(words) <= SAID_CHARS else words[:SAID_CHARS - 1] + "…"


# -- the environment ----------------------------------------------------------------------

def _copy(env: Mapping[str, str] | None) -> dict[str, str]:
    """A new dict of `env` (None: this process's). On Windows, where a variable's name is
    the same whatever its case, each name is in capitals, as `os.environ` has it."""
    given = os.environ if env is None else env
    return {name.upper(): value for name, value in given.items()} if _WINDOWS \
        else dict(given)


def without_repo(env: Mapping[str, str] | None = None, *,
                 keep_config: bool = True) -> dict[str, str]:
    """A new environment: `env` (None: this process's) less `LOCAL_VARS` and
    `PATHSPEC_VARS`, for a program that isn't git but may run one. `CONFIG_VARS` stay
    unless `keep_config=False`."""
    built = _copy(env)
    for name in (*LOCAL_VARS, *PATHSPEC_VARS):
        if not (keep_config and name in CONFIG_VARS):
            built.pop(name, None)
    return built


def env(env: Mapping[str, str] | None = None, *, extra_env: Mapping[str, str] | None = None,
        clean_env: bool = True, keep_config: bool = True, asks: bool = False
        ) -> dict[str, str]:
    """The environment `run` gives a git that reaches no remote, as a new dict, for a
    conversation with a running git. The options are `run`'s."""
    built = without_repo(env, keep_config=keep_config) if clean_env else _copy(env)
    if not asks:
        built["GIT_TERMINAL_PROMPT"] = "0"
    if extra_env:
        built.update(_copy(extra_env))
    return built


# `run` has a parameter of this name.
_env = env


def find(env: Mapping[str, str] | None = None) -> str | None:
    """The full path of the git on `env`'s `PATH` (None: this process's), or None. On
    Windows only a `git.exe` counts, as for a start by the bare name."""
    return _find(_NAME, _copy(env))


def _find(name: str, env: Mapping[str, str]) -> str | None:
    from . import paths

    found = paths.which(name, env)
    return None if found is None else os.path.abspath(found)


# -- the call -----------------------------------------------------------------------------

def _split(args: list[str]) -> tuple[list[str], str | None, list[str]]:
    """git's own options, the command (None without one) and the command's arguments."""
    position = 0
    while position < len(args) and args[position].startswith("-"):
        position += 2 if args[position] in _VALUED else 1
    if position >= len(args):
        return args, None, []
    return args[:position], args[position], args[position + 1:]


def _reaches_remote(command: str | None, rest: list[str]) -> bool:
    if command == "remote":
        verb = next((arg for arg in rest if not arg.startswith("-")), None)
        # `-f` may have another option joined to it: `-ft main`.
        return verb in _REMOTE_VERBS or (verb == "add" and any(
            arg == "--fetch" or arg.startswith("-f") for arg in rest))
    return command in _REMOTE_COMMANDS


def _names_ssh(lead: list[str], env: Mapping[str, str]) -> bool:
    """Whether the environment or a `-c core.sshCommand=...` in git's own options sets an
    ssh. The caller has taken `BATCH_SSH` out of `env`."""
    if env.get("GIT_SSH_COMMAND") or env.get("GIT_SSH"):
        return True
    return any(option == "-c" and value.partition("=")[0].lower() == "core.sshcommand"
               for option, value in zip(lead, lead[1:], strict=False))


def run(root: str | os.PathLike | None, *args: str | os.PathLike,
        timeout_s: float = TIMEOUT_S, stdin_data: bytes | str | None = None,
        env: Mapping[str, str] | None = None, extra_env: Mapping[str, str] | None = None,
        clean_env: bool = True, keep_config: bool = True, asks: bool = False,
        tell_no_repo: bool = False, grace_s: float | None = None,
        program: str | os.PathLike | None = None) -> Answer:
    """Run `git -C <root> <args>` to its end and return its `Answer`; with `root` None,
    git gets no `-C`. The module's text says how the environment is built (`env`,
    `extra_env`, `clean_env`, `keep_config`) and what `asks` changes. Pass `asks=True` when
    a person may answer git's questions, and on Windows also for a command that fetches by
    itself, such as a checkout in a partial clone, where ssh may ask one. On Linux and
    macOS git has no terminal, so there a question reaches a person only through a window
    or a helper, and one typed at a terminal fails with git's words.

    stdin is closed, or fed `stdin_data` (a str as UTF-8). `timeout_s` bounds the whole
    call, any `git config` read or look at the folder included; with none of it left,
    nothing is started. `grace_s` is how long git gets between being asked to stop at the
    limit and being ended, on Linux and macOS (`moxi.proc.run`'s when None).

    With `tell_no_repo`, an exit 128 is followed by one look, `git rev-parse --git-dir`
    with the same folder, options and environment but in the C locale, and the answer is
    `NO_REPO` when git says there that it found no repository. A look that fails another
    way, or that runs out of time, leaves the answer `FAILED`. A command that reaches a
    remote or needs no repository dies for reasons of its own, so with one of those
    `tell_no_repo` raises `ValueError`.

    `program` is the path of a git the caller has found; without it, git is looked up as
    `find` does.
    """
    import subprocess
    import time

    from . import proc

    given = [os.fspath(arg) for arg in args]
    lead, command, rest = _split(given)
    remote = _reaches_remote(command, rest)
    if tell_no_repo and (remote or command is None or command in _NO_REPO_NEEDED
                         or "--no-index" in rest):
        raise ValueError(f"tell_no_repo takes no git {command or 'without a command'}: it "
                         "reaches a remote or needs no repository")
    built = _env(env, extra_env=extra_env, clean_env=clean_env, keep_config=keep_config,
                 asks=asks)
    at_root = [] if root is None else ["-C", os.fspath(root)]
    if program is not None and os.path.dirname(program):
        found = os.path.abspath(program)
    else:
        found = _find(_NAME if program is None else os.fspath(program), built)
    if found is None:
        import errno

        name = "git" if program is None else os.fspath(program)
        return Answer((name, *at_root, *given), NOT_RUN, None, b"", b"", timeout_s,
                      FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), name))
    deadline = time.monotonic() + timeout_s

    def call(wanted: list[str], left_s: float, env: Mapping[str, str], *,
             data: bytes | None = None, no_window: bool = True) -> Answer:
        argv = (found, *at_root, *wanted)
        if left_s <= 0:
            return Answer(argv, TIMED_OUT, None, b"", b"", timeout_s)
        try:
            done = proc.run(list(argv), timeout_s=left_s, stdin_data=data, env=env,
                            grace_s=grace_s, no_window=no_window)
        except subprocess.TimeoutExpired as exc:
            return Answer(argv, TIMED_OUT, None, exc.output or b"", exc.stderr or b"",
                          timeout_s)
        except OSError as exc:
            return Answer(argv, NOT_RUN, None, b"", b"", timeout_s, exc)
        return Answer(argv, OK if done.returncode == 0 else FAILED, done.returncode,
                      done.stdout or b"", done.stderr or b"", timeout_s)

    left_s = timeout_s
    users_ssh = False
    if remote and not asks:
        if built.get("GIT_SSH_COMMAND") == BATCH_SSH:
            del built["GIT_SSH_COMMAND"]
        users_ssh = _names_ssh(lead, built)
        if not users_ssh:
            held = call([*lead, "config", "--get", "core.sshCommand"], left_s, built)
            if not held.answered:
                return Answer((found, *at_root, *given), held.state, held.code, b"", held.err,
                              timeout_s, held.error)
            users_ssh = held.ok and bool(held.out.strip())
            left_s = deadline - time.monotonic()
        if not users_ssh:  # an empty one in `extra_env` stays
            built["GIT_SSH_COMMAND"] = _copy(extra_env or {}).get("GIT_SSH_COMMAND", BATCH_SSH)
    data = (stdin_data.encode("utf-8", "surrogateescape") if isinstance(stdin_data, str)
            else stdin_data)
    answer = call(given, left_s, built, data=data,
                  no_window=not (asks or users_ssh or command in _SIGNING_COMMANDS))
    if not tell_no_repo or answer.code != _DIED:
        return answer
    look = call([*lead, "rev-parse", "--git-dir"], deadline - time.monotonic(),
                {**built, "LC_ALL": "C"}, no_window=not asks)
    if look.code == _DIED and b"not a git repository" in look.err:
        from dataclasses import replace

        return replace(answer, state=NO_REPO)
    return answer


__all__ = [
    # keep-sorted start
    "Answer",
    "BATCH_SSH",
    "CONFIG_VARS",
    "FAILED",
    "LOCAL_VARS",
    "NOT_RUN",
    "NO_REPO",
    "OK",
    "PATHSPEC_VARS",
    "SAID_CHARS",
    "TIMED_OUT",
    "TIMEOUT_S",
    "env",
    "find",
    "run",
    "without_repo",
    # keep-sorted end
]
