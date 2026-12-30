"""notes' one committer spec, built from notes' config at every pass notes starts.

`build()` gives the repo `Spec` named `notes/snapshot`: the whole notes root, notes'
prepare step, the interval, the push remote and the size cap from config, and an author
of this device's own. It also says what runs the spec, for repo's Git hooks page: its
one line (`commits and pushes your notes on its own`, or `commits your notes on its own`
without a push remote; none while neither a session's end nor the timer starts a
snapshot), and the timer `notes/snapshot` while `snapshot.timer` is on. The author is per device because the committer's cadence reads
this author's last commit on any ref, so a snapshot fetched from another machine never
throttles this one. The email's `.invalid` domain is never a real address.

`words(root, name)` answers repo's Git hooks page for the spec, through notes' entry in
repo's `moxi.repo.specs` group: the line and timer notes' config gives now, so the page
never shows words a config change has made untrue before the next pass saves the spec.

`ensure_saved(spec)` compares the spec with the one saved in the notes repo (one
`git config` read) and saves it when they differ, so a config edit takes effect at the
next pass notes starts. `moxi repo commit` runs the spec as it was last saved.

The committer's names come from `moxi_repo.api`, the one place notes reaches repo.
"""

from __future__ import annotations

import dataclasses
import os
import re
from pathlib import Path

from . import settings as _settings

#: The spec's name in the notes repo's git config.
NAME = "notes/snapshot"
#: The git hook pieces notes registers in its root.
PIECES = ("notes/secret-gate", "notes/push-gate")
#: notes' prepare step, which judges each staged file before the commit.
PREPARE = "moxi_notes.prepare:prepare"
#: The whole tree.
PATHS = (".",)
#: The timer that runs a snapshot outside agent sessions, as the Services page names it:
#: notes' `TIMERS` entry `snapshot`.
TIMER = "notes/snapshot"
#: What the spec does for its user, with a push remote and without one.
DOC_PUSHED = "commits and pushes your notes on its own"
DOC = "commits your notes on its own"
#: Seconds in one minute of `snapshot.interval_minutes`; tests shorten it.
MINUTE = 60
MIB = 1024 * 1024
# The IDs in repo's local Git config. One read covers both pieces and the saved spec.
_REGISTRATIONS = (
    r"^moxi-repo\.("
    + "|".join(re.escape(name) for name in (f"spec.{NAME}", *(f"piece.{p}" for p in PIECES)))
    + r")\.[^.]+$"
)


class AgreementUnreadable(Exception):
    """Git could not say whether notes looks after this root."""


def agreed(root: str | os.PathLike) -> bool:
    """Whether this root holds a notes gate or the saved snapshot spec, by ID alone."""
    from moxi import git

    try:
        (Path(root) / ".git").lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as exc:
        raise AgreementUnreadable(str(exc)) from exc
    answer = git.run(root, "--git-dir=.git", "config", "--local", "--name-only",
                     "--get-regexp", _REGISTRATIONS, timeout_s=2, keep_config=False)
    if answer.code == 1 and not answer.out and not answer.err:
        return False
    if not answer.ok:
        raise AgreementUnreadable(answer.said)
    return True


def author(settings) -> tuple[str, str]:
    """The snapshot author: `snapshot.author_name`, and `snapshot.author_email` or
    `notes+<first 8 of this device's id>@moxi.invalid`."""
    email = settings["snapshot.author_email"]
    if not email:
        from moxi import paths

        email = f"notes+{paths.device_id()[:8]}@moxi.invalid"
    return settings["snapshot.author_name"], email


def doc(settings) -> str | None:
    """The spec's one line: what notes does with the notes on its own, or None when
    nothing but `moxi notes snapshot` starts a snapshot."""
    if not (settings["snapshot.session_end"] or settings["snapshot.timer"]):
        return None
    return DOC_PUSHED if settings["snapshot.push"] else DOC


def build(places=None):
    """The spec notes' config gives now. Raises `moxi.config.ConfigError`."""
    from moxi_repo.api import Spec

    places = places or _settings.read()
    s = places.settings
    return Spec(name=NAME, root=places.root, paths=PATHS, author=author(s),
                min_interval_s=s["snapshot.interval_minutes"] * MINUTE, message=None,
                prepare=PREPARE, push=s["snapshot.push"] or None,
                max_bytes=s["max_mib"] * MIB, doc=doc(s),
                timer=TIMER if s["snapshot.timer"] else None)


def words(root, name: str) -> dict[str, str | None] | None:
    """The `doc` and `timer` notes' config gives now for the spec `name` at `root`, or
    None when that isn't notes' spec. Raises `moxi.config.ConfigError` when notes' config
    can't be read."""
    current = build()
    if current.name != name or os.path.realpath(current.root) != os.path.realpath(root):
        return None
    return {"doc": current.doc, "timer": current.timer}


def _plain(spec):
    return dataclasses.replace(spec, root=os.path.realpath(spec.root))


def same(a, b) -> bool:
    """True when two specs run the same, their roots compared by real path."""
    return a is not None and b is not None and _plain(a) == _plain(b)


def ensure_saved(spec) -> bool:
    """Save `spec` in its repo unless the saved one is the same; True when it saved.

    The committer's lock is tried once: `moxi.files.LockTimeout` when a pass holds it.
    Raises `SpecError` when the root is no work tree's top or the spec can't be saved."""
    from moxi_repo.api import SpecError, save_spec, saved_spec

    try:
        saved = saved_spec(spec.root, spec.name)
    except SpecError:
        # A section that can't be read is replaced whole; a root that is no work tree's
        # top makes save_spec raise the same error.
        saved = None
    if same(saved, spec):
        return False
    save_spec(spec, wait_s=0)
    return True


__all__ = [
    "NAME",
    "PATHS",
    "PIECES",
    "PREPARE",
    "TIMER",
    "AgreementUnreadable",
    "agreed",
    "author",
    "build",
    "doc",
    "ensure_saved",
    "same",
    "words",
]
