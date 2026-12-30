"""A new project's GitHub repo, made with `gh`, GitHub's own command, on github.com only.

    find_gh()                                  where `gh` is, and the PATH it was found on
    run_gh(words, *, timeout_s, found=None)    one `gh` run: the one function that starts it
    account(*, timeout_s=READ_S)               the signed-in account's name, or None
    name_state(name, *, timeout_s=READ_S)      `yes`, `no` or `unknown`: has the account a
                                               repo of that name
    create(root, name, *, visibility, ...)     make ACCOUNT/NAME and connect `root` to it

**Finding `gh`.** It is looked up on this process's PATH first, then on the PATH in the
core's record of the person's terminal (`moxi.terminal.read()`), through
`moxi.paths.which`, since a page server's PATH can be the service manager's. It runs with
the PATH it was found on. Neither has it: nothing is run, and every answer is the one for
no `gh`.

**How it is started.** `run_gh` is the one place `gh` starts: a list of words, no shell,
standard input closed, within `timeout_s`, and with `GH_HOST` set to `GITHUB_HOST` whatever
the environment or `gh`'s own default host says, and `GH_PROMPT_DISABLED=1`, so it never
waits on a question. When the core's `moxi.terminal.desktop_keyring_locked` says the
desktop's keyring is locked, `gh` runs with `DBUS_SESSION_BUS_ADDRESS` naming a place where
nothing answers, so a token in the locked keyring reads as none and no password window comes
up; a token in the environment or in `gh`'s own file works as always. Unlocked, or a state
that can't be read (every system but a Linux with the library), it runs as it is. The check
is made once per `Gh`, so the three acts each ask it once.

**What leaves here.** No token: `gh` holds the sign-in, and every line of its output that
goes into an answer has anything shaped like a GitHub token taken out (`scrub`).

**The act.** `create` checks that `root` is the top of its own Git repository and has no
`origin`, reads the account, then runs `gh repo create ACCOUNT/NAME --private|--public
--source ROOT --remote origin`. It never pushes: without `--push`, `gh` uploads nothing.
All of it, the keyring check included, holds to one limit, `CREATE_S`; `gh repo create` is
stopped when `CREATE_S - REREAD_S` are gone, so the last `REREAD_S` are kept for a second
read of the name after a failure or a timeout, which tells a refusal from a repo made but not
connected. Asked to, with a public repo made and connected, it calls `mark` (projects'
contributions' `mark_public`), only when `MARK_S` are left after `gh repo create` answered;
`gh repo create` is then stopped `MARK_S` sooner. `mark` runs in this process and can't be
stopped. Whatever it raises is caught: the repo stays, and the outcome says the check is off.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

#: The one GitHub host a repo is made on and every `gh` call here is pointed at.
GITHUB_HOST = "github.com"
#: How long a read of the account or of a name may take, in seconds.
READ_S = 5.0
#: How long the whole act of `create` may take, in seconds: 5 under the shell's 30.
CREATE_S = 25.0
#: The seconds of `CREATE_S` kept for the second read of the name.
REREAD_S = 5.0
#: The seconds that must be left after `gh repo create` for the public mark to start.
MARK_S = 3.0
#: The most seconds the keyring check may take.
KEYRING_S = 2.0
#: Where `gh`'s D-Bus is pointed while the keyring is locked: nothing answers there.
NO_BUS = f"unix:path={os.devnull}"

DBUS_ENV = "DBUS_SESSION_BUS_ADDRESS"
GH_HOST_ENV = "GH_HOST"
GH_PROMPT_DISABLED_ENV = "GH_PROMPT_DISABLED"

# The outcomes of `create`.
#: The repo was made and the folder connected to it.
MADE = "made"
#: GitHub refused, and no repo of the name is there.
REFUSED = "refused"
#: The repo is there and the folder isn't connected to it.
NOT_CONNECTED = "not_connected"
#: `gh` gave no answer in time, and the repo may or may not be there.
TIMEOUT = "timeout"
#: The folder has an `origin` already, so nothing was made.
CONNECTED_ALREADY = "connected_already"
#: The folder is not the top of a Git repository of its own, so nothing was made.
NO_REPO = "no_repo"
#: No `gh`, or it isn't signed in to github.com, so nothing was made.
NO_ACCOUNT = "no_account"

#: A GitHub account's name.
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
#: What a GitHub token looks like, in any of its forms.
_TOKEN = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")


def scrub(text: str) -> str:
    """`text` with anything shaped like a GitHub token put as `[token]`."""
    return _TOKEN.sub("[token]", text)


def last_line(text: str) -> str:
    """The last line of `text` that holds anything, scrubbed: what `gh` says it failed
    on. Empty for nothing."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return scrub(lines[-1]) if lines else ""


@dataclass(frozen=True)
class Found:
    """Where `gh` is (`path`) and the PATH it was found on (`search`)."""

    path: str
    search: str


@dataclass(frozen=True)
class Ran:
    """One `gh` run: `state` `ran`, `missing` (no `gh` was found) or `timeout`; `code`,
    `out` and `err` of a run that ended."""

    state: str
    code: int | None = None
    out: str = ""
    err: str = ""

    @property
    def ok(self) -> bool:
        return self.state == "ran" and self.code == 0


def _terminal_path() -> str | None:
    """The PATH in the core's record of the person's terminal, or None."""
    try:
        from moxi import terminal

        found = terminal.read()
    except Exception:  # noqa: BLE001 - a record that can't be read places nothing
        return None
    env = getattr(found, "env", None)
    if not isinstance(env, Mapping):
        return None
    search = env.get("PATH")
    return search if isinstance(search, str) and search else None


def find_gh(env: Mapping[str, str] | None = None) -> Found | None:
    """`gh` on this process's PATH (`env`'s, given one), else on the recorded terminal's,
    with the PATH it was found on; None when neither has it."""
    import moxi.paths

    own = dict(os.environ if env is None else env)
    for search in (own.get("PATH"), _terminal_path()):
        if not search:
            continue
        path = moxi.paths.which("gh", {**own, "PATH": search})
        if path:
            return Found(path, search)
    return None


def keyring_locked(*, timeout_s: float = KEYRING_S) -> bool:
    """Whether the core says the desktop's keyring is locked; False when it can't say."""
    try:
        from moxi import terminal

        return terminal.desktop_keyring_locked(timeout_s=max(timeout_s, 0.1)) is True
    except Exception:  # noqa: BLE001 - a state that can't be read is not locked
        return False


def gh_env(found: Found, *, locked: bool, env: Mapping[str, str] | None = None
           ) -> dict[str, str]:
    """The environment `gh` runs with: this process's, with `found`'s PATH, `GH_HOST`
    and `GH_PROMPT_DISABLED`, and the D-Bus out of reach while `locked`."""
    out = dict(os.environ if env is None else env)
    out["PATH"] = found.search
    out[GH_HOST_ENV] = GITHUB_HOST
    out[GH_PROMPT_DISABLED_ENV] = "1"
    if locked:
        out[DBUS_ENV] = NO_BUS
    return out


class Gh:
    """`gh` as one act finds it: looked up and its keyring checked once, on first use."""

    def __init__(self, *, deadline: float):
        self.deadline = deadline
        self._found: Found | None | bool = False
        self._locked: bool | None = None

    def left_s(self) -> float:
        return self.deadline - time.monotonic()

    def found(self) -> Found | None:
        if self._found is False:
            self._found = find_gh()
        return self._found  # type: ignore[return-value]

    def run(self, words: Sequence[str], *, until: float | None = None) -> Ran:
        """`gh` with `words`, stopped at `until` (a `time.monotonic()` moment, the act's
        deadline without one)."""
        found = self.found()
        if found is None:
            return Ran("missing")
        if self._locked is None:
            self._locked = keyring_locked(timeout_s=min(KEYRING_S, self.left_s() / 2))
        return run_gh(words, timeout_s=(until or self.deadline) - time.monotonic(),
                      found=found, locked=self._locked)


def run_gh(words: Sequence[str], *, timeout_s: float, found: Found | None = None,
           locked: bool | None = None) -> Ran:
    """Run `gh` with `words` (the words after `gh`) within `timeout_s`: the one function
    that starts `gh` (the module's docs). `found` and `locked` are looked up when not
    given."""
    found = find_gh() if found is None else found
    if found is None:
        return Ran("missing")
    if locked is None:
        locked = keyring_locked(timeout_s=min(KEYRING_S, timeout_s / 2))
    if timeout_s <= 0:
        return Ran("timeout")
    try:
        done = subprocess.run([found.path, *words], env=gh_env(found, locked=locked),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout_s,
                              check=False)
    except subprocess.TimeoutExpired:
        return Ran("timeout")
    except OSError as exc:
        return Ran("ran", 127, "", str(exc))
    return Ran("ran", done.returncode, done.stdout or "", done.stderr or "")


def _account(gh: Gh) -> str | None:
    ran = gh.run(["api", "user", "--jq", ".login"])
    if not ran.ok:
        return None
    login = ran.out.strip()
    return login if _LOGIN.fullmatch(login) else None


def account(*, timeout_s: float = READ_S) -> str | None:
    """The name of the account `gh` is signed in to on github.com, from `gh api user`, or
    None: no `gh`, not signed in, or no answer within `timeout_s`."""
    return _account(Gh(deadline=time.monotonic() + timeout_s))


def _name_state(gh: Gh, owner: str, name: str, *, until: float | None = None) -> str:
    ran = gh.run(["api", f"repos/{owner}/{name}", "--jq", ".full_name"], until=until)
    if ran.ok:
        return "yes"
    if ran.state == "ran" and "404" in ran.err:
        return "no"
    return "unknown"


def name_state(name: str, *, timeout_s: float = READ_S) -> str:
    """Whether the signed-in account has a repo named `name` on github.com: `yes`, `no`, or
    `unknown` (no `gh`, not signed in, another failure, or no answer within
    `timeout_s`)."""
    gh = Gh(deadline=time.monotonic() + timeout_s)
    owner = _account(gh)
    if owner is None:
        return "unknown"
    return _name_state(gh, owner, name)


@dataclass
class Outcome:
    """What `create` came to: `state`, one of the outcomes above; `repo` the
    `ACCOUNT/NAME` asked for (or the one the folder is connected to, for
    `connected_already`), else None; `line`, what `gh` said it failed on; `marked`, True
    for a repo the public mark was set on, False where it was asked for and isn't on,
    None where it wasn't asked for or can't be known; `lines`, what the mark gave back."""

    state: str
    repo: str | None = None
    line: str = ""
    marked: bool | None = None
    lines: list[str] = field(default_factory=list)


def _git_top(root: str, timeout_s: float) -> bool:
    import moxi.git

    if timeout_s <= 0:
        return False
    at = moxi.git.run(root, "rev-parse", "--is-inside-work-tree", "--show-prefix",
                      timeout_s=timeout_s)
    return bool(at.ok and at.shown.split() == ["true"])


def _origin(root: str, timeout_s: float) -> str | None:
    """The address of `root`'s `origin`, or None for none; `""` when git didn't say
    within `timeout_s`, which both of its git calls share."""
    import moxi.git

    if timeout_s <= 0:
        return ""
    deadline = time.monotonic() + timeout_s
    url = moxi.git.run(root, "remote", "get-url", "origin", timeout_s=timeout_s)
    if url.ok:
        return url.shown.strip()
    left_s = deadline - time.monotonic()
    if left_s <= 0:
        return ""
    listed = moxi.git.run(root, "remote", timeout_s=left_s)
    if listed.ok and "origin" not in listed.shown.split():
        return None
    return ""


def _named(url: str) -> str | None:
    from moxi import github

    try:
        return github.repo_of_remote(url, resolve_alias=False)
    except Exception:  # noqa: BLE001 - an address that can't be read names nothing
        return None


def create(root: str, name: str, *, visibility: str, mark: Callable[[str], list[str]]
           | None = None, timeout_s: float = CREATE_S) -> Outcome:
    """Make the repo `name` under the signed-in account on github.com, `visibility`
    `private` or `public`, and connect `root` to it as `origin` (the module's docs).
    `mark`, given only for a public repo whose check was ticked, is called with
    `ACCOUNT/NAME` once it is made and connected."""
    if visibility not in ("private", "public"):
        raise ValueError(f"visibility is {visibility!r}, not private or public")
    start = time.monotonic()
    deadline = start + timeout_s
    gh = Gh(deadline=deadline)
    asked = mark is not None and visibility == "public"
    if not _git_top(root, gh.left_s()):
        return Outcome(NO_REPO)
    held = _origin(root, gh.left_s())
    if held:
        return Outcome(CONNECTED_ALREADY, repo=_named(held))
    if held == "":
        return Outcome(TIMEOUT if gh.left_s() <= 0 else NO_REPO)
    owner = _account(gh)
    if owner is None:
        return Outcome(TIMEOUT if gh.left_s() <= 0 else NO_ACCOUNT)
    repo = f"{owner}/{name}"
    stop_at = deadline - REREAD_S - (MARK_S if asked else 0.0)
    ran = gh.run(["repo", "create", repo, f"--{visibility}", "--source", root,
                  "--remote", "origin"], until=stop_at)
    missed = False if asked else None
    if ran.ok:
        connected = _named(_origin(root, gh.left_s()) or "")
        if connected is None or connected.lower() != repo.lower():
            return Outcome(NOT_CONNECTED, repo=repo, marked=missed)
        if not asked:
            return Outcome(MADE, repo=repo)
        if gh.left_s() < MARK_S:
            return Outcome(MADE, repo=repo, marked=False)
        try:
            lines = mark(repo)  # type: ignore[misc]
        except Exception:  # noqa: BLE001 - a mark that fails leaves the repo as it is
            return Outcome(MADE, repo=repo, marked=False)
        return Outcome(MADE, repo=repo, marked=True, lines=[scrub(line) for line in lines])
    line = last_line(ran.err or ran.out)
    there = _name_state(gh, owner, name)
    connected = _named(_origin(root, gh.left_s()) or "") if there == "yes" else None
    if there == "yes" and connected is not None and connected.lower() == repo.lower():
        # Made and connected, but `gh` didn't say so in time: the mark was never started.
        return Outcome(MADE, repo=repo, line=line, marked=missed)
    if there == "yes":
        return Outcome(NOT_CONNECTED, repo=repo, line=line, marked=missed)
    if ran.state == "timeout" or there == "unknown":
        return Outcome(TIMEOUT, repo=repo, line=line, marked=missed)
    return Outcome(REFUSED, repo=repo, line=line)


def url_of(repo: str) -> str:
    """The address of `repo` (`ACCOUNT/NAME`) on `GITHUB_HOST`."""
    return f"https://{GITHUB_HOST}/{repo}"


def _line(words: Sequence[str]) -> str:
    from moxi import terminal

    return terminal.pasted_line(words)


def answer_of(outcome: Outcome, *, root: str, visibility: str,
              asked: bool) -> dict[str, object]:
    """`outcome` as `POST /api/github-create` answers it (`moxi_projects.page`'s
    `GITHUB_CREATED`): with the line that tries again after a refusal, the
    `git remote add` line for a repo made and not connected, and the
    `moxi publishing enable` line where the check was `asked` for and isn't on, or may
    not be."""
    repo = outcome.repo
    command = None
    if outcome.state == REFUSED and repo:
        command = _line(["gh", "repo", "create", repo, f"--{visibility}", "--source", root,
                         "--remote", "origin"])
    elif outcome.state == NOT_CONNECTED and repo:
        command = _line(["git", "-C", root, "remote", "add", "origin",
                         url_of(repo) + ".git"])
    enable = None
    if (asked and repo and outcome.marked is not True
            and outcome.state in (MADE, NOT_CONNECTED, TIMEOUT)):
        enable = _line(["moxi", "publishing", "enable", root, "--github", repo])
    return {"state": outcome.state, "repo": repo, "url": url_of(repo) if repo else None,
            "line": outcome.line, "command": command, "marked": outcome.marked,
            "enable": enable, "lines": list(outcome.lines)}


__all__ = ["CONNECTED_ALREADY", "CREATE_S", "DBUS_ENV", "GH_HOST_ENV",
           "GH_PROMPT_DISABLED_ENV", "GITHUB_HOST", "KEYRING_S", "MADE", "MARK_S", "NO_ACCOUNT",
           "NO_BUS", "NO_REPO", "NOT_CONNECTED", "READ_S", "REFUSED", "REREAD_S", "TIMEOUT",
           "Found", "Gh", "Outcome", "Ran", "account", "answer_of", "create", "find_gh",
           "gh_env", "keyring_locked", "last_line", "name_state", "run_gh", "scrub", "url_of"]
