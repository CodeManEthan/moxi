"""The optional link to repo: the two git hook pieces that reinstall the loadout folder.

repo is reached in process, never by a subprocess: `moxi.modules.available("repo")`
first, then `load("repo", interface=1)` and its API, at the point of use, so nothing of
repo is imported unless the link is used.

`sync(folder, on)` is what `install` and `SETUP` run. With repo installed and the folder
in a git work tree, it registers each piece the work tree lacks while `on`
(`reinstall_on_commit`) is true, one piece per call, and removes each registered one
while it is false. A piece the user disabled through repo stays registered and disabled.
Without repo it does nothing: the user runs `moxi loadout install` after a commit, and
the doctor reads the link `off`. Repo's own listener rewrites the pieces when loadout is
upgraded and removes them when loadout is uninstalled.

`state(folder, on)` is the doctor's reading of the same: one `moxi.doctor.Row`.

What it says goes through `say`; a failure is a line, never an exit code, since the
reinstall is a convenience the doctor reports on, not part of what install applies. That
holds for repo's own failures and for its git calls that run out of time or can't run.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable

#: The repo interface loadout reads.
INTERFACE = 1
#: The two pieces, by id, in the order they are registered.
PIECES = ("loadout/reinstall-commit", "loadout/reinstall-merge")
#: The setting that switches them.
SETTING = "reinstall_on_commit"


def api():
    """repo's API, or a line saying why there is none (`(api, None)` or `(None, line)`).
    `None` for the line means repo is not installed."""
    from moxi import modules

    if not modules.available("repo"):
        return None, None
    found = modules.load("repo", interface=INTERFACE)
    if found.state == "absent":
        return None, None
    if not found.ok or found.api is None:
        return None, f"repo can't be loaded ({found.reason}); moxi doctor says more"
    return found.api, None


def in_work_tree(loadout_dir: str | os.PathLike) -> bool:
    """Whether `loadout_dir` is an existing folder inside a git work tree: it, or a folder
    above it, holds a `.git` (a folder, or the file a linked worktree or a submodule
    has). It runs no git, so it is cheap enough for every install and the doctor; repo
    reads the work tree itself when it registers."""
    here = os.path.abspath(loadout_dir)
    if not os.path.isdir(here):
        return False
    while True:
        if os.path.lexists(os.path.join(here, ".git")):
            return True
        up = os.path.dirname(here)
        if up == here:
            return False
        here = up


def registered(link, loadout_dir) -> dict[str, dict]:
    """loadout's pieces registered in the repo holding `loadout_dir`, by id, each as repo's
    status lists it. Raises the link's `Failure`."""
    listed = link.status(loadout_dir)
    found = listed[0]["pieces"] if listed else []
    return {p["id"]: p for p in found if p.get("id") in PIECES}


def sync(loadout_dir: str | os.PathLike, *, enabled: bool, say: Callable[[str], object] = print) -> None:
    """Register the pieces in the work tree holding `loadout_dir` while `enabled`, or remove them
    while not. See the module's docs."""
    if not in_work_tree(loadout_dir):
        return
    link, why = api()
    if link is None:
        if why:
            say(f"the git hook pieces weren't checked: {why}")
        return
    try:
        have = registered(link, loadout_dir)
        if enabled:
            for pid in PIECES:
                if pid not in have:
                    _report(link.add(loadout_dir, pid), say)
        else:
            for pid in PIECES:
                if pid in have:
                    _report(link.remove(loadout_dir, pid), say)
    except link.Failure as exc:
        say(f"the git hook pieces weren't {_verb(enabled=enabled)}: {exc.text}")
        for line in exc.lines:
            say(f"  {line}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        say(f"the git hook pieces weren't {_verb(enabled=enabled)}: {_git_failed(exc)}")


def _verb(*, enabled: bool) -> str:
    return "registered" if enabled else "removed"


def _git_failed(exc: BaseException) -> str:
    """One line for a git call of repo's that ran out of time or couldn't run."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return f"git did not answer in {exc.timeout:g} s"
    return f"git couldn't run ({exc})"


def _report(report, say) -> None:
    """Say what one of repo's verbs did, as loadout's lines."""
    for line in report.lines:
        say(line)
    for root, event, hook, line, present in report.chain:
        if not present:
            say(f"{root}: {event}: git runs the reinstall only once this line is "
                f"in {hook}, before any line that reads stdin:\n  {line}")
    for problem in report.problems:
        say(str(problem))


def state(loadout_dir: str | os.PathLike, *, enabled: bool, seconds: float | None = None):
    """The doctor's row for the link: `off` when the folder is in no git work tree, when
    repo is absent (with repo, a commit reinstalls; this one alone needs repo) or when the
    setting is off; `warn` when repo can't be loaded or read, or a piece is unregistered
    or disabled while the setting is on; else `ok`. With `seconds`, repo's reading of the
    work tree is waited on that long, and a `warn` row says git did not answer past it."""
    from moxi.doctor import Row

    name = "git hook"
    if not in_work_tree(loadout_dir):
        return Row("loadout", name, "off", f"the loadout folder {loadout_dir} is in no git "
                   "work tree, so no git hook reinstalls it")
    link, why = api()
    if link is None and why is None:
        return Row("loadout", name, "off", "the loadout folder is in git, and repo is not "
                   "installed: with repo, a commit reinstalls",
                   "moxi install loadout --with repo", needs="repo")
    if link is None:
        return Row("loadout", name, "warn", why,
                   problem="The repo module is installed but loadout cannot use it, so "
                           "a change to the folder will not reinstall",
                   fix_words="See why repo will not load",
                   fix_command=["moxi", "doctor"])
    if not enabled:
        return Row("loadout", name, "off", f"{SETTING} is off, so a commit to the loadout "
                   "folder doesn't reinstall it",
                   f"moxi config set loadout {SETTING} true")
    unread = "repo can't read the work tree holding the loadout folder"
    try:
        have = registered(link, loadout_dir) if seconds is None else _within(
            seconds, registered, link, loadout_dir)
    except link.Failure as exc:
        return _unreadable(name, f"{unread}: {exc.text}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _unreadable(name, f"{unread}: {_git_failed(exc)}")
    missing = [pid for pid in PIECES if pid not in have]
    if missing:
        return Row("loadout", name, "warn", f"{SETTING} is on, and the git hook "
                   f"piece{'s' * (len(missing) != 1)} {', '.join(missing)} "
                   f"{'are' if len(missing) != 1 else 'is'} not registered, so a commit "
                   "doesn't reinstall",
                   problem="A commit or a merge that changes the loadout folder does not "
                           "reinstall it",
                   fix_words="Register the git hook pieces",
                   fix_command=["moxi", "loadout", "install"])
    off = [pid for pid in PIECES if have[pid].get("enabled") is False]
    if off:
        return Row("loadout", name, "warn", f"the git hook piece{'s' * (len(off) != 1)} "
                   f"{', '.join(off)} {'are' if len(off) != 1 else 'is'} disabled in repo",
                   problem="A git hook piece that reinstalls the loadout folder is "
                           "switched off",
                   fix_words=_enable_words(len(off)),
                   fix_command=_enable_command(loadout_dir, off[0]))
    return Row("loadout", name, "ok", "a commit or a merge that changes the loadout folder "
               "reinstalls it")


def _within(seconds: float, fn, *args):
    """`fn(*args)` in a daemon thread, waited on for `seconds`: its value, or what it
    raised; `subprocess.TimeoutExpired` when it is still running. The thread is left to
    finish on its own; repo bounds each of its git calls."""
    import threading

    box: list = []

    def work():
        try:
            box.append((True, fn(*args)))
        except BaseException as exc:  # the caller reads what it raised
            box.append((False, exc))

    thread = threading.Thread(target=work, name="loadout git hook row", daemon=True)
    thread.start()
    thread.join(seconds)
    if not box:
        raise subprocess.TimeoutExpired(["git"], seconds)
    done, value = box[0]
    if not done:
        raise value
    return value


def _unreadable(name: str, detail: str):
    """The warn row when repo cannot read the work tree, whatever stopped it."""
    from moxi.doctor import Row

    return Row("loadout", name, "warn", detail,
               problem="Loadout cannot read the git work tree, so it cannot tell "
                       "whether a change reinstalls",
               fix_words="List the git hook pieces to see why",
               fix_command=["moxi", "repo", "git-hooks", "list"])


def _enable_words(count: int) -> str:
    """How to turn a switched-off piece back on, and the setting that stops the reinstall."""
    turn = ("Turn that piece back on" if count == 1 else
            "Turn each switched-off piece back on the same way")
    return (f"{turn}, or turn reinstall on commit off with moxi config set loadout "
            f"{SETTING} false")


def _enable_command(loadout_dir, pid: str) -> list[str]:
    """The first piece's enable command. Later pieces are the same command with their
    own id, named in the row's detail; enabling one leaves the others no worse."""
    return ["moxi", "repo", "git-hooks", "enable", os.fspath(loadout_dir), pid]


__all__ = ["INTERFACE", "PIECES", "SETTING", "api", "in_work_tree", "registered", "sync",
           "state"]
