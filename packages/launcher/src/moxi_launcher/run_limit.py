"""Run limits: the `run_limit_s` and `run_limit_calls` rows and turns' stamp.

A run limit is enforced or refused, never silently absent. A positive seconds or call
limit is taken only where the launch's tool calls reach turns' full endpoint and turns'
run-limit guard judges its harness (`unreachable`): an attended Claude Code launch, a
headless one while `headless_claude_full_endpoint()` holds, and a Codex launch the
composer resolves to `host` once turns' guard covers Codex. Every other limited launch
is refused with the code `run-limit-unreachable`, naming why. The launcher stamps both
numbers, and the launch's hand-off file when it has one, as JSON in turns'
`RUN_LIMIT_ENV`; turns counts the open turn's calls after every guard admits them, warns
once at its `run_limit.warn_percent`, and refuses later calls once either limit is
reached. Zero means no limit of that kind, and two zeroes write no stamp. A queued run's
settle asks turns whether a limited run's session had a refusal (`reached`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from . import catalog

LIMIT_S, LIMIT_CALLS = "run_limit_s", "run_limit_calls"
LIMITS = (LIMIT_S, LIMIT_CALLS)
#: The code for a run limit nothing would enforce on the launch it is set on.
UNREACHABLE = "run-limit-unreachable"


class RunLimitRefused(catalog.Refused):
    """A run limit this launcher cannot enforce, with its code."""

    def __init__(self, row: str | None, problem: str, hint: str, code: str = "refused"):
        self.code = code
        super().__init__(row, problem, hint)


def _turns():
    """turns' API, or None when turns cannot be used here."""
    from . import first

    return first.turns_api(quiet=True)


def values(settings: Mapping[str, object]) -> tuple[int, int]:
    """The seconds and call limits in `settings`, with absent values read as zero."""
    return int(settings.get(LIMIT_S) or 0), int(settings.get(LIMIT_CALLS) or 0)


def is_limited(settings: Mapping[str, object]) -> bool:
    """Whether `settings` sets either run limit."""
    return any(values(settings))


def headless_claude_full_endpoint() -> bool:
    """Whether a headless Claude Code session's tool calls reach turns' full endpoint, so
    its run limit is judged. The one place this is read: since subconscious-preset B4,
    turns' headless Claude host runs the full endpoint (`claude_endpoint --headless`),
    and a run's guards-only endpoint records its turn start, so it holds."""
    return True


def unreachable(harness: str, settings: Mapping[str, object]) -> str | None:
    """Why a run limit on a `harness` launch with `settings` (its `target` and `identity`
    read) would not be enforced here, or None when turns' full endpoint judges its
    calls."""
    from . import presets

    turns = _turns()
    if turns is None or not callable(getattr(turns, "run_limit_stamp", None)):
        return "turns is not installed here, so nothing would count this launch's calls"
    if catalog.traits(harness).turns == "none":
        return f"turns does not reach {harness} sessions"
    links = catalog.linked(harness)
    if links is not None and "turns" not in links:
        return f"a {harness} launch runs without turns"
    covers = getattr(turns, "run_limit_covers", None)
    if not callable(covers) or not covers(harness):
        return f"turns' run-limit guard does not judge {harness} calls yet"
    target = str(settings.get("target") or "terminal")
    identity = str(settings.get("identity") or "") or None
    try:
        mode, with_turns, _ = presets.mode_of(
            harness, target, identity=identity,
            available=lambda name: name == "turns" or presets._avail(None)(name))
    except catalog.Refused as exc:
        return f"this {harness} launch can't run here ({exc.problem})"
    except Exception as exc:  # noqa: BLE001 -- no mode resolves: nothing would judge
        return f"this {harness} launch resolves to no mode here ({exc})"
    if not with_turns:
        return f"this {harness} launch runs as {mode}, without turns"
    if harness == "codex" and mode != "host":
        return f"this Codex launch runs as {mode}, not under turns' Codex host"
    if harness == "claude" and target == "headless" and not headless_claude_full_endpoint():
        return "a headless Claude Code launch's endpoint runs turns' guards only"
    return None


def refuse(harness: str, settings: Mapping[str, object]) -> None:
    """Refuse a negative limit, or a limit nothing would enforce on this launch
    (`unreachable`, code `run-limit-unreachable`)."""
    for name, value in zip(LIMITS, values(settings), strict=True):
        if value < 0:
            raise catalog.BadValue(name, f"{name} cannot be negative ({value})",
                                   f"set {name} to zero or a positive integer")
    if not is_limited(settings):
        return
    why = unreachable(harness, settings)
    if why is not None:
        row = LIMIT_S if values(settings)[0] else LIMIT_CALLS
        raise RunLimitRefused(row, f"a run limit here would not be enforced: {why}",
                              f"leave {LIMIT_S} and {LIMIT_CALLS} out of this launch, or "
                              "launch where turns judges its calls",
                              code=UNREACHABLE)


def stamps(settings: Mapping[str, object]) -> dict[str, str]:
    """The run-limit stamp for a limited launch, naming its `handoff_to` file when it has
    one, or empty for no limit."""
    if not is_limited(settings):
        return {}
    turns = _turns()
    name = getattr(turns, "RUN_LIMIT_ENV", None) if turns is not None else None
    make = getattr(turns, "run_limit_stamp", None) if turns is not None else None
    if not isinstance(name, str) or not name or not callable(make):
        raise RunLimitRefused(LIMIT_S, "run limits need turns' run-limit guard",
                              "install or upgrade moxi-turns, or leave the run limits out")
    handoff_to = str(settings.get("handoff_to") or "") or None
    if handoff_to is None:
        return {name: str(make(*values(settings)))}
    try:
        stamp = make(*values(settings), handoff_to=handoff_to)
    except TypeError:  # a turns before interface 5: its warning names the report
        stamp = make(*values(settings))
    return {name: str(stamp)}


def reached(harness: str, session_ids: Iterable[str | None]) -> bool | None:
    """Whether turns refused a call of any of `session_ids` on `harness` for its run limit
    (turns' `run_limit_reached`): True when it did for one, False when turns reads none
    for each, None when turns can't tell (turns or its answer missing here, no session
    id, or an id turns can't read)."""
    turns = _turns()
    ask = getattr(turns, "run_limit_reached", None) if turns is not None else None
    ids = [one for one in dict.fromkeys(session_ids) if one]
    if not callable(ask) or not ids:
        return None
    answers = []
    for one in ids:
        try:
            answers.append(ask(harness, one))
        except Exception:  # noqa: BLE001 -- turns can't tell: the caller reads None
            answers.append(None)
    if True in answers:
        return True
    return False if all(answer is False for answer in answers) else None


__all__ = ["LIMIT_S", "LIMIT_CALLS", "LIMITS", "UNREACHABLE", "RunLimitRefused",
           "headless_claude_full_endpoint", "is_limited", "reached", "refuse", "stamps",
           "unreachable", "values"]
