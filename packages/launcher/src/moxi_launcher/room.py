"""The room question: whether a rotation entry's harness has room under its limit rule,
asked of usage.

usage answers through its room interface (`USAGE_INTERFACE`), with three calls:
`room(harness, rule)`, `check_rule(harness, rule)` and `windows(harness)`. The launcher
passes an entry's `limit` table unchanged and never reads a window or compares a percent
itself: it acts on the answer's `has_room` and `wrap`, and shows `why`, `window`,
`used_percent` and `room_at`.

- An entry with no rule (no `marks` and no `wrap_marks`) still asks usage when usage is
  installed so a recent `signed-out` account holds the queue entry; only `signed-out`
  holds such an entry, and without usage or on any other answer or failure it has room
  (`NO_RULE`) and never wraps.
- usage not installed, or loading without the interface: an entry with a rule has no room
  and no wrap, reason `usage-missing`.
- A call that raises (usage raises on a rule badly shaped) or runs past
  `ASK_S` seconds: no room and no wrap, reason `usage-error`.
- `at_limit(harness)` asks whether a window of the harness is at its limit, through one
  more `room` call with a rule of 100% marks on each window `windows(harness)` names: an
  answer of `at-mark` is yes, anything else no.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from moxi import modules
from moxi import times

#: The usage interface that offers `room`, `check_rule` and `windows`: the number usage
#: takes for them. None: no usage interface is named, so every entry with a rule reads
#: `usage-missing` and `presets check` says so.
USAGE_INTERFACE: int | None = 12
#: How long one call to usage may take, in seconds.
ASK_S = 10.0
USAGE_MISSING = "usage-missing"
USAGE_ERROR = "usage-error"
OWN_KEY = "own-key"


@dataclass(frozen=True)
class Answer:
    """What the queue acts on and shows of one room question."""

    has_room: bool
    wrap: bool
    reason: str
    why: str
    window: str | None = None
    used_percent: Any = None
    room_at: Any = None
    detail: Mapping[str, Any] = field(default_factory=dict)
    #: usage's window that decided a usage-point floor, as JSON, or None.
    floor_window: Mapping[str, Any] | None = None

    def as_json(self) -> dict[str, Any]:
        out = {"has_room": self.has_room, "wrap": self.wrap, "reason": self.reason,
               "why": self.why, "window": self.window,
               "used_percent": _plain(self.used_percent), "room_at": _plain(self.room_at)}
        if self.floor_window is not None:
            out["floor_window"] = dict(self.floor_window)
        return out


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    iso = getattr(value, "isoformat", None)
    return iso() if callable(iso) else str(value)


NO_RULE = Answer(has_room=True, wrap=False, reason="no-rule",
                 why="no limit rule: always room")
#: The answer for a lane whose runs bill the person's own API key: the plan's readings
#: aren't what they spend, so its marks neither hold a job nor wrap a run up.
BILLS_OWN_KEY = Answer(has_room=True, wrap=False, reason=OWN_KEY,
                       why="runs bill your own API key, so the plan's limits don't hold it")


def usage_api() -> Any | None:
    """usage's room API, or None when usage is missing or lacks the interface."""
    if USAGE_INTERFACE is None:
        return None
    found = modules.load("usage", interface=USAGE_INTERFACE)
    if found.state != modules.PRESENT or found.api is None:
        return None
    return found.api


class UsageMissing(LookupError):
    """usage is not installed, or offers no room interface."""


def _bounded(call: Callable[[], Any], timeout_s: float) -> Any:
    """Run `call` in a daemon thread; raise `TimeoutError` past `timeout_s`, leaving the
    thread to end on its own."""
    out: dict[str, Any] = {}

    def run() -> None:
        try:
            out["value"] = call()
        except BaseException as exc:  # noqa: BLE001 -- handed back to the asker
            out["error"] = exc

    worker = threading.Thread(target=run, name="moxi-launcher-room", daemon=True)
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        raise TimeoutError(f"usage did not answer within {timeout_s:g} s")
    if "error" in out:
        raise out["error"]
    return out.get("value")


def has_rule(limit: Mapping[str, object] | None) -> bool:
    """Whether a limit is a rule: marks, wrap marks or a usage-point floor."""
    limit = limit or {}
    return (bool(limit.get("marks")) or bool(limit.get("wrap_marks"))
            or has_floor(limit))


def has_floor(limit: Mapping[str, object] | None) -> bool:
    """Whether a limit sets `min_usage_points_left`."""
    return (limit or {}).get("min_usage_points_left") is not None


def ask(harness: str, limit: Mapping[str, object] | None, *,
        usage_account: str | None = None, work: str | None = None, api: Any = ...,
        timeout_s: float = ASK_S) -> Answer:
    """The room answer for one entry's rule. `work` is the job's work label, passed to
    usage only when the rule has a usage-point floor, so a rule without one asks as
    before."""
    ruled = has_rule(limit)
    if api is ...:
        api = usage_api()
    if api is None:
        if not ruled:
            return NO_RULE
        return Answer(has_room=False, wrap=False, reason=USAGE_MISSING,
                      why="usage is not installed or offers no room interface, so a rule "
                          "can't be read")
    rule = dict(limit) if ruled else {}
    extra: dict[str, Any] = {}
    if usage_account is not None:
        extra["usage_account"] = usage_account
    if has_floor(limit):
        extra["work"] = work
    try:
        call = lambda: api.room(harness, rule, **extra)
        room = _bounded(call, timeout_s)
    except BaseException as exc:  # noqa: BLE001 -- any failure of usage is no room
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        if not ruled:
            return NO_RULE
        return Answer(has_room=False, wrap=False, reason=USAGE_ERROR,
                      why=f"usage's room call failed: {exc}",
                      detail={"error": type(exc).__name__})
    get = (room.get if isinstance(room, Mapping)
           else (lambda name, default=None: getattr(room, name, default)))
    reason = str(get("reason", "") or "")
    if not ruled:
        if reason == "signed-out" and not bool(get("has_room", False)):
            return Answer(has_room=False, wrap=False, reason="signed-out",
                          why=str(get("why", "") or ""))
        return NO_RULE
    floor_window = get("floor_window")
    as_dict = getattr(floor_window, "as_dict", None)
    if callable(as_dict):
        floor_window = as_dict()
    return Answer(bool(get("has_room", False)), bool(get("wrap", False)),
                  reason, str(get("why", "") or ""),
                  get("window"), get("used_percent"), get("room_at"),
                  floor_window=floor_window if isinstance(floor_window, Mapping) else None)


def at_limit(harness: str, *, usage_account: str | None = None, api: Any = ...,
             timeout_s: float = ASK_S) -> bool:
    """Whether usage reads a window of `harness` at its limit (100%)."""
    return limit_reached(harness, usage_account=usage_account, api=api,
                         timeout_s=timeout_s) is not None


def limit_reached(harness: str, *, usage_account: str | None = None, api: Any = ...,
                  timeout_s: float = ASK_S) -> Answer | None:
    """usage's answer when it reads a window of `harness` at its limit (100%), its
    `room_at` saying when room is expected; None when it does not, or can't say."""
    if api is ...:
        api = usage_api()
    if api is None:
        return None
    try:
        names = _bounded(lambda: tuple(api.windows(harness)), timeout_s)
        if not names:
            return None
        full = {"marks": [{"window": name, "percent": 100} for name in names],
                "when_unknown": "wait"}
        if usage_account is not None:
            call = lambda: api.room(harness, full, usage_account=usage_account)
        else:
            call = lambda: api.room(harness, full)
        room = _bounded(call, timeout_s)
    except BaseException as exc:  # noqa: BLE001 -- not known to be at its limit
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return None
    get = (room.get if isinstance(room, Mapping)
           else (lambda name, default=None: getattr(room, name, default)))
    if get("reason") != "at-mark":
        return None
    return Answer(has_room=False, wrap=bool(get("wrap", False)), reason="at-mark",
                  why=str(get("why", "") or ""), window=get("window"),
                  used_percent=get("used_percent"), room_at=get("room_at"))


def no_readings(harness: str, limit: Mapping[str, object] | None, *,
                account: str) -> Answer:
    """Apply a limit rule to an unlisted account, whose every reading is unknown. With no
    reading there is no rate, so a usage-point floor never applies there: a rule with no
    marks but a floor has room, with the reason and words usage gives a floor that
    applies to no window."""
    rule = limit or {}
    marks = rule.get("marks")
    if not marks and has_floor(rule):
        return Answer(has_room=True, wrap=False, reason="no-rate",
                      why=f"The usage-point floor doesn't apply: {harness} account "
                          f"{account} has no readings, so no rate was ever known.")
    if not marks:
        return Answer(has_room=True, wrap=False, reason="no-rule",
                      why=f"{harness} account {account} has no marks to hold it")
    when_unknown = rule.get("when_unknown", "wait")
    has_room = when_unknown == "go"
    action = "has room" if has_room else "waits"
    return Answer(has_room=has_room, wrap=False, reason="unavailable",
                  why=f"{harness} account {account} has no readings and {action} because "
                      f"when_unknown is {when_unknown}")


def expected(room_at: Any) -> str:
    """`room_at` as the queue prints it: a time usage gives as epoch seconds (or a
    datetime), shown in the shown zone and clock; any other value as it is."""
    if isinstance(room_at, bool):
        return str(room_at)
    if isinstance(room_at, datetime):
        room_at = room_at.timestamp() if room_at.tzinfo else \
            room_at.replace(tzinfo=timezone.utc).timestamp()
    elif not isinstance(room_at, (int, float)):
        return str(room_at)
    return times.moment(room_at)


def pulls(harness: str, *, api: Any = ..., turns_installed: bool | None = None) -> bool:
    """Whether usage pulls readings for `harness` on its own, so an early clear such as
    a banked reset shows at the next tick. Checks an optional `pulls` hook on usage's
    API first; otherwise only Codex with turns installed is pulled."""
    if api is ...:
        api = usage_api()
    if api is None:
        return False
    hook = getattr(api, "pulls", None)
    if callable(hook):
        try:
            return bool(_bounded(lambda: hook(harness), ASK_S))
        except Exception:  # noqa: BLE001 -- unreadable hook counts as not pulled
            return False
    if harness != "codex":
        return False
    if turns_installed is None:
        from . import first

        turns_installed = first.turns_api(quiet=True) is not None
    return bool(turns_installed)


def rule_checker(api: Any = ...) -> Callable[[str, Mapping[str, object]], list[str]]:
    """usage's `check_rule`, bounded; raises `UsageMissing` when usage can't check."""
    if api is ...:
        api = usage_api()

    def check(harness: str, rule: Mapping[str, object]) -> list[str]:
        if api is None:
            raise UsageMissing("usage is not installed or offers no room interface")
        return [str(p) for p in _bounded(lambda: api.check_rule(harness, dict(rule)),
                                         ASK_S)]

    return check


__all__ = ["ASK_S", "BILLS_OWN_KEY", "NO_RULE", "OWN_KEY", "USAGE_ERROR",
           "USAGE_INTERFACE", "USAGE_MISSING", "Answer", "UsageMissing", "ask",
           "at_limit", "expected", "has_floor", "has_rule", "limit_reached", "no_readings",
           "pulls", "rule_checker", "usage_api"]
