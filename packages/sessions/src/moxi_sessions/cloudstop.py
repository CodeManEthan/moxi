"""The proof that a pull ran no model turn, and the stop that holds every pull when one
can't be proved.

**The rule.** No pull starts unless the one before it was proved to have run no model turn,
and only a person ends a stop.

**The proof** (`proof_of`), read after every run of `claude --teleport`. One of two things
proves a run free, and nothing else does:

* its JSON answer holds `num_turns` 0, `total_cost_usd` 0 and an empty `modelUsage`; or
* it refused before a session began: Claude Code ended by itself with an exit other than 0
  (`REFUSAL_EXIT_MAX` at most, so not by a signal or a crash), printed nothing on stdout and
  left no transcript for the pull folder. A command that never started counts here too.

Any other run is not free: a number that isn't 0, one that is missing or of another type,
an answer that can't be read, a run ended at its bound, an exit 0 with no answer.

**The stop file** (`stop_path`), `<sessions state dir>/cloud-stop.json`. Under the pull lock
a pull writes it before it starts `claude` (`begin`), removes it once the run is proved free
(`clear`), and otherwise writes the reason into it and leaves it (`keep`). While the file is
there no pull starts, whatever it holds (`read_stop`), so a stop outlasts a restart, a pull
that never came back, a damaged list and `cloud.enabled` turned off and on. `stopped` is what
everyone but a pull asks: a file with no reason while the pull lock is held is a pull at
work, not a stop.

**The words** (`words`) say what happened and the one command that turns pulls on again.
`tell` sends them once per stop to comms' queue owner, and tries an owed send again; without
comms it does nothing. `end` removes the file, for `moxi sessions cloud enable` alone.
"""

from __future__ import annotations

import json
import logging
import math
import os
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import files, modules, times

from . import cloud

STOP_NAME = "cloud-stop.json"
STOP_FORMAT = 1
ENABLE_ARGS = ["moxi", "sessions", "cloud", "enable"]
ENABLE_COMMAND = " ".join(ENABLE_ARGS)
#: The largest exit code that is Claude Code ending by itself: a shell reports a signal as
#: 128 and more, `subprocess` as a negative code, and Windows a crash as a huge one.
REFUSAL_EXIT_MAX = 127
NEVER_CAME_BACK = "the copy never finished, so its answer was never read"
#: The comms interface whose teller has the queue owner route.
COMMS_INTERFACE = 5
MODULE = "sessions"
#: The first segment of the notice's key; the stop's own id is the second.
KEY_HEAD = "cloud-stop"
#: How long comms remembers that a stop was told, so a stop left for months is told once.
TOLD_KEEP_DAYS = 3650

_log = logging.getLogger("moxi.sessions")


class Stopped(Exception):  # noqa: N818 -- a refusal, named by what it says
    """Copying is stopped. `stop` is the stop file's content."""

    def __init__(self, stop: Mapping):
        super().__init__(words(stop))
        self.stop = dict(stop)


# --- the proof -----------------------------------------------------------------------

@dataclass(frozen=True)
class Proof:
    """What one run showed: `free` when it is proved to have run no model turn, else `why`
    it isn't. `is_refusal` says it was proved by refusing, with no answer. `turns`,
    `cost_usd` and `models` are the answer's, None or empty where it didn't say."""

    free: bool
    why: str | None = None
    is_refusal: bool = False
    turns: int | None = None
    cost_usd: float | None = None
    models: tuple[str, ...] = ()

    @property
    def spent(self) -> bool:
        """Whether the answer itself says a model ran."""
        return bool(self.turns or self.cost_usd or self.models)


def _numbers(stdout: str) -> Proof:
    """The proof a printed answer gives."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        return Proof(free=False, why="Claude Code's answer couldn't be read")
    turns, cost, usage = (doc.get(name) for name in ("num_turns", "total_cost_usd",
                                                      "modelUsage"))
    unread = []
    if not isinstance(turns, int) or isinstance(turns, bool) or turns < 0:
        turns = None
        unread.append("num_turns")
    if (not isinstance(cost, (int, float)) or isinstance(cost, bool)
            or not math.isfinite(cost) or cost < 0):
        cost = None
        unread.append("total_cost_usd")
    if not isinstance(usage, dict):
        usage = {}
        unread.append("modelUsage")
    why = None
    if turns or cost or usage:
        why = "the answer says a model ran"
    elif unread:
        why = "Claude Code's answer gave no usable " + ", ".join(unread)
    return Proof(free=why is None, why=why, turns=turns, cost_usd=cost,
                 models=tuple(sorted(str(name) for name in usage)))


def proof_of(stdout: str, *, exit_code: int | None, was_ended: bool = False,
             has_transcript: bool | None = False, wait_s: float = 0.0) -> Proof:
    """The proof one run of `claude --teleport` gives (module docstring). `exit_code` is
    None when the command never started; `was_ended` says it was stopped at its bound of
    `wait_s`; `has_transcript` that it left a transcript for the pull folder, None that this
    couldn't be told."""
    if was_ended:
        found = _numbers(stdout)
        return found if found.spent else Proof(
            free=False, why=f"it was still running after {wait_s:g} s and was ended")
    if stdout.strip():
        return _numbers(stdout)
    if has_transcript:
        return Proof(free=False, why="it left a transcript and no answer")
    if exit_code is None:
        return Proof(free=True, is_refusal=True)
    if has_transcript is None:
        return Proof(free=False, why="it gave no answer, and Claude Code's projects folder "
                                     "couldn't be read to see whether it left a transcript")
    if exit_code == 0:
        return Proof(free=False, why="Claude Code gave no answer")
    if not 0 < exit_code <= REFUSAL_EXIT_MAX:
        return Proof(free=False, why=f"Claude Code was cut off (exit {exit_code})")
    return Proof(free=True, is_refusal=True)


# --- the stop file -------------------------------------------------------------------

def stop_path(env: Mapping[str, str] | None = None) -> Path:
    """The stop file."""
    return cloud.state_dir(env) / STOP_NAME


def read_stop(env: Mapping[str, str] | None = None) -> dict | None:
    """The stop file's content, an empty dict for one that can't be read, or None when
    there is no file. Anything but a file that is surely absent counts as there."""
    path = stop_path(env)
    try:
        os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return {}
    try:
        doc = json.loads(path.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def stopped(env: Mapping[str, str] | None = None) -> dict | None:
    """The stop in force, or None. A pull at work, which holds the pull lock and hasn't
    written a reason, is no stop."""
    first = read_stop(env)
    if first is None or first.get("why"):
        return first
    if files.lock_held(cloud.pull_lock_path(env)):
        return None
    # The lock was free: the same file still there means its pull is gone.
    return first if read_stop(env) == first else None


def _write(doc: Mapping) -> None:
    path = stop_path()
    files.private_dir(path.parent)
    files.atomic_write(path, json.dumps(doc, indent=1, sort_keys=True) + "\n")


def begin(key: str, *, now: float) -> dict:
    """Write the stop file for a pull of `key` about to start `claude`, and return its
    content. The caller holds the pull lock. Raises `OSError` when it can't be written:
    the pull must not start then."""
    doc = {"format": STOP_FORMAT, "stop": uuid.uuid4().hex, "session": key,
           "began_at": cloud.now_stamp(now), "why": None}
    _write(doc)
    return doc


def clear() -> None:
    """Remove the stop file; the caller holds the pull lock. It is moved aside first, since
    a move waits out a reader on Windows. Raises `OSError` when it stays."""
    path = stop_path()
    aside = path.with_name(f".{STOP_NAME}.{uuid.uuid4().hex[:8]}.tmp")
    files.replace(path, aside)
    try:
        os.unlink(aside)
    except OSError as exc:
        _log.warning("cloud pull: %s couldn't be removed: %s", aside, exc)


def keep(stop: Mapping, proof: Proof) -> dict:
    """Write `proof`'s reason into the stop file and leave it there; returns its content.
    A write that fails leaves the file `begin` wrote, which stops pulls just the same."""
    doc = {**stop, "why": proof.why or NEVER_CAME_BACK, "is_spent": proof.spent,
           "turns": proof.turns, "cost_usd": proof.cost_usd, "models": list(proof.models)}
    try:
        _write(doc)
    except OSError as exc:
        _log.warning("cloud pull: the reason for the stop couldn't be written: %s", exc)
    return doc


def end(stop: Mapping) -> bool:
    """Remove the stop file if it still holds `stop`, the one a person said yes to. Takes
    the pull lock. False when another is there now; raises `OSError` when it stays."""
    with files.lock(cloud.pull_lock_path(), timeout_s=None):
        found = read_stop()
        if found is None:
            return True
        if found != dict(stop):
            return False
        clear()
        return True


def as_dict(stop: Mapping | None) -> dict | None:
    """The stop as `--json` prints it: its fields and its `words`; None for no stop."""
    return None if stop is None else {**stop, "words": words(stop)}


# --- the words and the notice --------------------------------------------------------

def _cost(cost_usd) -> str:
    if not cost_usd:
        return "$0"
    return f"${cost_usd:.4f}" if cost_usd >= 0.0001 else "less than $0.0001"


def words(stop: Mapping) -> str:
    """A stop in plain words: which copy, what it used or why that isn't known, and the
    command that turns copying on again."""
    key = stop.get("session")
    which = f"the copy of {cloud.link(key)}" if isinstance(key, str) else "a copy"
    began = cloud.stamp_seconds(stop.get("began_at")
                                if isinstance(stop.get("began_at"), str) else None)
    if began is not None:
        which += f" at {times.moment(began)}"
    if stop.get("is_spent"):
        turns = stop.get("turns")
        used = [("turns unknown" if turns is None
                 else f"{turns} turn{'' if turns == 1 else 's'}")]
        used.append("cost unknown" if stop.get("cost_usd") is None
                    else _cost(stop["cost_usd"]))
        models = ", ".join(str(name) for name in stop.get("models") or ())
        said = (f"{which[0].upper()}{which[1:]} used a model: {', '.join(used)}"
                + (f", on {models}" if models else ""))
    else:
        said = (f"Moxi couldn't check whether {which} used a model: "
                f"{stop.get('why') or NEVER_CAME_BACK}")
    return (f"Moxi stopped copying your cloud Claude Code sessions. {said}. Nothing more is "
            f"copied until you turn it on again: {ENABLE_COMMAND}")


def _comms():
    """comms' teller with the queue owner route, or None without it."""
    found = modules.load("comms", interface=COMMS_INTERFACE)
    api = found.api if found.ok else None
    if api is None or not all(callable(getattr(api, name, None))
                              for name in ("tell", "retry_told")):
        return None
    return api


def tell(stop: Mapping) -> None:
    """Tell comms' queue owner of `stop` once, and try again a send still owed. Whatever
    goes wrong is logged: a notice that can't go changes nothing about the stop."""
    try:
        comms = _comms()
        if comms is None:
            return
        named = str(stop.get("stop") or stop.get("began_at") or "unread")
        comms.retry_told(MODULE, prefix=(KEY_HEAD, named))
        comms.tell(MODULE, MODULE, key=(KEY_HEAD, named), to=(), text=words(stop),
                   to_queue_owner=True, retry_reserved=True, keep_days=TOLD_KEEP_DAYS)
    except Exception as exc:  # noqa: BLE001 -- the stop holds whether or not it is told
        _log.warning("cloud pull: the stop's notice couldn't be sent: %s", exc)


__all__ = ["COMMS_INTERFACE", "ENABLE_COMMAND", "NEVER_CAME_BACK", "Proof", "STOP_NAME",
           "Stopped", "as_dict", "begin", "clear", "end", "keep", "proof_of", "read_stop",
           "stop_path", "stopped", "tell", "words"]
