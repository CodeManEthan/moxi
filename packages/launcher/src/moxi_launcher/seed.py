"""The folder-trust seed: Claude Code's trust of a slot launch's folder, written before the
session starts, so its folder-trust screen does not show.

Claude Code keeps the folders a person has trusted in its own config file, as
`projects[<folder>].hasTrustDialogAccepted`. With `startup.trust_dialog` on, a Claude slot
launch sets that key for its own folder just before slots starts the session, and the
startup watch answers the screen if it shows anyway (`startup`). A refused launch never
gets this far, so it writes nothing.

- The key is the launch folder's git root (`git rev-parse --show-toplevel`), else the
  folder itself, resolved. Never a folder above that.
- The file is `$CLAUDE_CONFIG_DIR/.claude.json` when the launch's environment sets
  `CLAUDE_CONFIG_DIR`, else `.claude.json` in the launch's home folder: the two places
  Claude Code reads.
- The write sets that one key and nothing else. The file is read and parsed, its
  modification time and size noted, and the new text made. Just before it is written, the
  time and size are read again, and the bytes too, since two writes in one step of the
  system's clock (about 15 ms on Windows) share a time, and a write of the same size
  would pass for no change. Unchanged, the text goes to a temporary file in the same
  folder with the original's file mode, renamed over the original (`moxi.files`).
  Changed (a running session wrote the file meanwhile), the temporary file is dropped and
  the read, change and check are done once more; changed again, nothing is written. This
  narrows the window in which a running session's write could be lost, but can't close
  it: Claude Code takes no lock the launcher could share, and the screen answer covers
  what the seed misses.
- A missing file, one that doesn't parse, or a top level, `projects` table or folder entry
  that isn't an object is left untouched, and the outcome says why.
- The home folder is never written: Claude Code keeps trust of the home folder for one
  session only, so the screen answer covers it.

`seed` returns a `Seeded`: the folder, the file, and one of `already`, `seeded`,
`seed-refused(<why>)` or `home-dir`. The caller records it as a `trust-seed` event.

`read_trust` writes nothing: it says whether the same file already trusts a launch's
folder, for a launch the run queue made with `startup.trust_dialog` off, which is refused
before it takes a slot when it does not. Only `untrusted` refuses, so the read leans to
`trusted`: an entry that trusts the launch folder, any folder above it, or, in a linked
git worktree, the main checkout (whose trust Claude Code carries to its worktrees) or any
folder above that, counts. A file that can't be read or has another shape, or git giving
no answer about a folder no entry trusts, is `unknown`. A folder wrongly read as trusted
only lets the trust screen show, and the startup watch finds it there.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath, PureWindowsPath

from moxi import files, git, harnesses as harness_table, paths

from . import folder_trust

#: The `events` kind of a seed's outcome.
EVENT = "trust-seed"
#: The key Claude Code reads a folder's trust from.
KEY = "hasTrustDialogAccepted"
#: The outcomes.
ALREADY = "already"
SEEDED = "seeded"
HOME_DIR = "home-dir"
REFUSED = "seed-refused({why})"
#: The file Claude Code keeps folder trust in, in its config folder or the home folder.
CONFIG_FILE = ".claude.json"
#: The `events` kind of what `read_trust` found.
CHECK_EVENT = "trust-check"
#: What `read_trust` says of a folder.
TRUSTED = "trusted"
UNTRUSTED = "untrusted"
UNKNOWN = "unknown"
#: Why a home folder no entry trusts is `untrusted`.
HOME_WHY = "Claude Code keeps trust of the home folder for one session only"
#: How long the git root is waited for, in seconds.
GIT_WAIT_S = 5.0


@dataclass(frozen=True)
class Seeded:
    """What one seed did: the folder it keyed (`root_dir`), the file (`file`) and the
    outcome."""

    root_dir: str
    file: str
    outcome: str

    @property
    def written(self) -> bool:
        return self.outcome == SEEDED

    def detail(self) -> dict:
        return {"folder": self.root_dir, "file": self.file, "outcome": self.outcome}


@dataclass(frozen=True)
class TrustRead:
    """Whether Claude Code already trusts a launch's folder: the `verdict` (`trusted`,
    `untrusted` or `unknown`), the folder the seed would key (`root_dir`), the file read
    (`file`) and why."""

    verdict: str
    root_dir: str
    file: str
    why: str

    def detail(self) -> dict:
        return {"folder": self.root_dir, "file": self.file, "verdict": self.verdict,
                "why": self.why}


class _Changed(Exception):
    """The file changed between the read and the rename."""


class _Refused(Exception):
    """The file is left untouched, for the reason given."""


def home_of(env: Mapping[str, str]) -> Path:
    """The launch's home folder, as the core resolves it from `env`."""
    return paths.home(env)


def _config_dir(env: Mapping[str, str]) -> Path | None:
    """Claude Code's own folder when its home variable is set in `env`."""
    variable = harness_table.built_in()["claude"].own_dir_env
    if not env.get(variable):
        return None
    return harness_table.own_dir("claude", env)


def config_file(env: Mapping[str, str]) -> Path:
    """The file Claude Code keeps folder trust in, for a session with environment `env`."""
    config_dir = _config_dir(env)
    return (config_dir if config_dir is not None else home_of(env)) / CONFIG_FILE


def settings_file(env: Mapping[str, str]) -> Path:
    """Claude Code's user settings file, for a session with environment `env`: where it
    writes its consent after the bypass warning is answered."""
    base = harness_table.own_dir("claude", env)
    assert base is not None
    return base / "settings.json"


def trust_root(cwd: str | os.PathLike) -> Path:
    """The folder Claude Code keys `cwd`'s trust by: its git root, else itself,
    resolved."""
    here = Path(cwd).resolve()
    found = git.run(here, "rev-parse", "--show-toplevel", timeout_s=GIT_WAIT_S)
    top = found.line.strip() if found.ok else ""
    return Path(top).resolve() if top else here


def seed(cwd: str | os.PathLike, env: Mapping[str, str], *,
         between: Callable[[Path], None] | None = None) -> Seeded:
    """Mark `cwd`'s trust root trusted in Claude Code's config file for a session with
    environment `env`; see the module's text for the rule. `between` is called with the
    file's path just before the second look at it: a test's stand-in for a session
    writing the file meanwhile."""
    root = trust_root(cwd)
    path = config_file(env)
    done = _done(root, path)
    try:
        home = home_of(env).resolve()
    except OSError:
        home = None
    if root == home:
        return done(HOME_DIR)
    for attempt in range(2):
        try:
            return done(_write(path, str(root), between))
        except _Refused as exc:
            return done(REFUSED.format(why=str(exc)))
        except _Changed:
            if attempt:
                return done(REFUSED.format(why="changed"))
    raise AssertionError("unreachable")  # pragma: no cover


def read_trust(cwd: str | os.PathLike, env: Mapping[str, str], *,
               is_windows: bool = os.name == "nt") -> TrustRead:
    """Whether Claude Code's config file already trusts `cwd` for a session with
    environment `env`; see the module's text for the rule. Writes nothing."""
    root = trust_root(cwd)
    path = config_file(env)

    def read(verdict: str, why: str) -> TrustRead:
        return TrustRead(verdict, str(root), str(path), why)

    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
    except FileNotFoundError:
        return read(UNTRUSTED, "no such file")
    except OSError as exc:
        return read(UNKNOWN, f"unreadable: {type(exc).__name__}")
    except ValueError:
        return read(UNKNOWN, "not JSON")
    if not isinstance(doc, dict):
        return read(UNKNOWN, "top level is not an object")
    projects = doc.get("projects", {})
    if not isinstance(projects, dict):
        return read(UNKNOWN, "projects is not an object")
    trusting = [key for key, entry in projects.items()
                if isinstance(entry, dict) and entry.get(KEY) is True]

    def entry_for(checked_dir: str) -> str | None:
        kind = PureWindowsPath if is_windows else PurePath
        above = [str(part) for form in folder_trust._forms(checked_dir)
                 for part in (kind(form), *kind(form).parents)]
        return next((key for key in trusting for part in above
                     if folder_trust._same(key, part, is_windows=is_windows)), None)

    # The root is `cwd` or above it, but for a `cwd` reached through a symlink.
    found = entry_for(os.fspath(cwd)) or entry_for(str(root))
    if found is not None:
        return read(TRUSTED, f"the entry for {found}")
    if trusting:
        shared = common_dir_of(Path(cwd).resolve())
        if isinstance(shared, git.Answer) and not shared.answered:
            return read(UNKNOWN, shared.said)
        common = None if isinstance(shared, git.Answer) else Path(shared).resolve()
        found = entry_for(str(common)) if common is not None else None
        if found is not None:
            return read(TRUSTED, f"the entry for {found}, above the worktree's git folder")
    try:
        is_home = root == home_of(env).resolve()
    except OSError:
        is_home = False
    return read(UNTRUSTED, HOME_WHY if is_home else "no entry trusts it")


def common_dir_of(cwd: str | os.PathLike, *,
                  timeout_s: float = GIT_WAIT_S) -> str | git.Answer:
    """The git folder `cwd`'s checkout shares with its main checkout (`git rev-parse
    --git-common-dir`), as git names it joined to `cwd`, in the case git gives, or git's
    answer when it names none: outside a repository, a git that refused, or one that
    gave no answer (not `answered`). Its two readers make what they need of the path:
    `_common_dir` resolves it, `forkbase.common_dir` folds its case too."""
    found = git.run(cwd, "rev-parse", "--git-common-dir", timeout_s=timeout_s)
    common = found.line.strip() if found.ok else ""
    return os.path.join(os.fspath(cwd), common) if common else found


def _common_dir(cwd: str | os.PathLike) -> Path | None:
    """The git folder `cwd`'s checkout shares with its main checkout, resolved, or None
    where `common_dir_of` names none."""
    shared = common_dir_of(Path(cwd).resolve())
    return None if isinstance(shared, git.Answer) else Path(shared).resolve()


def _done(root: Path, path: Path) -> Callable[[str], Seeded]:
    return lambda outcome: Seeded(str(root), str(path), outcome)


def _stamp(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_mtime_ns, info.st_size


def _unchanged(path: Path, before: tuple[int, int], data: bytes) -> bool:
    """Whether `path` still has the time, size and bytes it had when it was read."""
    try:
        return _stamp(path) == before and path.read_bytes() == data
    except OSError:
        return False


def _write(path: Path, key: str, between: Callable[[Path], None] | None) -> str:
    """One read, change and check: the outcome word, or `_Refused` or `_Changed`."""
    try:
        before = _stamp(path)
        info = path.stat()
        data = path.read_bytes()
    except FileNotFoundError:
        raise _Refused("no such file") from None
    except OSError as exc:
        raise _Refused(f"unreadable: {type(exc).__name__}") from None
    try:
        raw = data.decode("utf-8")
        doc = json.loads(raw)
    except ValueError:
        raise _Refused("not JSON") from None
    if not isinstance(doc, dict):
        raise _Refused("top level is not an object")
    projects = doc.get("projects", {})
    if not isinstance(projects, dict):
        raise _Refused("projects is not an object")
    entry = projects.get(key, {})
    if not isinstance(entry, dict):
        raise _Refused("the folder's entry is not an object")
    if entry.get(KEY) is True:
        return ALREADY
    doc["projects"] = {**projects, key: {**entry, KEY: True}}
    text = json.dumps(doc, indent=2, ensure_ascii=False)
    if raw.endswith("\n"):
        text += "\n"
    if between is not None:
        between(path)
    if not _unchanged(path, before, data):
        raise _Changed()
    try:
        files.atomic_write(path, text.encode("utf-8"), mode=info.st_mode & 0o7777)
    except OSError as exc:
        raise _Refused(f"unwritable: {type(exc).__name__}") from None
    return SEEDED


__all__ = ["ALREADY", "CHECK_EVENT", "CONFIG_FILE", "EVENT", "HOME_DIR", "HOME_WHY", "KEY",
           "REFUSED", "SEEDED", "Seeded", "TRUSTED", "TrustRead", "UNKNOWN", "UNTRUSTED",
           "config_file", "home_of", "read_trust", "seed", "settings_file", "trust_root"]
