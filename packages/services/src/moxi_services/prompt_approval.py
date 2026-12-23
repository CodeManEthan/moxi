"""The prompt-approval guard (`services.prompt-approval`): the operator approves a waiting
request by typing `approve` and its code to the Claude session that asked.

turns runs `judge` before an agent's shell call in a Claude session, with the prompts of
the current main turn (the guard `wants` them). It reads the call's command as turns'
shell reader does, and looks only at `moxi services enable ID...` and `moxi services add
NAME ... --enable`. For each row named there that has a waiting request, it records an
approval of the row as it stands when:

- a prompt of this turn holds the approval phrase with the request's code
  (`approvals.phrase_approves`: `approve` and the two code words, with no word of
  refusal);
- that prompt's origin is `composer` (keys or a paste at Claude Code's own terminal) or
  `bridge` (sent from the Claude apps through Remote Control). These two are fixed here,
  and turns' `prompt.own_origins` is never read: that list may hold `page`, which any
  signed-in page can send;
- the prompt is not the one the session was launched with: a prompt equal to a whole
  argument of the Claude Code process (the endpoint's parent), read only when a grant is
  in sight, as turns' question mode does;
- the call is the main loop's: a subagent's call records nothing;
- the row's digest, read again under the core lock (`acts.between_acts`), is still the
  digest the request was made for;
- a row behind a settings switch shows no change of it outside `moxi services` since the
  request (`approvals.switched_since`), as for a yes by every other way. Where it does,
  the request ends, nothing is recorded, and the turn-on asks again.

The approval's pointer is `<session id>@<UTC start of the turn>` (now, when turns gives no
start). The judge never refuses: it records, or not, and lets the call run, and services'
own turn-on then finds the approval or records nothing new. A break refuses the call
(`on_error = "deny"`), since what it would have run is a turn-on.

The origin says how the words came in, not who sent them: another program can type or
paste the words into an agent's terminal, and they are stamped `composer` all the same.

`typed_yes_works` is the one read that decides whether a refusal names this way: the run
is in a Claude session (`moxi.terminal.agent()`), and turns, at interface 13, finds that
session by the id Claude Code put in the run's environment, says it has a window and that
it runs this guard now. Anything else, a read that raises or overruns included, is a no.

The switch is `prompt_approval.enabled`, off in what ships. Importing this module imports
the standard library and the schedule guard's reader; services' acts and store are loaded
at the first call that may grant.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from . import schedule

#: The guard's name and id.
NAME = "prompt-approval"
GUARD_ID = f"services.{NAME}"
#: services' setting that turns the guard on.
SWITCH = "prompt_approval.enabled"
#: The prompt origins that count: Claude Code's own input, at its terminal or through
#: Remote Control. Fixed: never turns' `prompt.own_origins`.
ORIGINS = frozenset({"bridge", "composer"})
#: The calls it reads: Claude Code's shell calls alone.
CALLS = {"claude": schedule.CALLS["claude"]}
#: The pre-filter, read case-blind: a command that may hold a turn-on through moxi services.
MATCH = r"services[\s\S]*enable"
#: The judge's bound, in milliseconds (clamped to turns' `guards.max_wait_ms`).
DEADLINE_MS = 3000
#: Seconds the judge waits for the core lock before it gives up (and the call is refused).
LOCK_TIMEOUT_S = 1.0
#: The turns interface that has `Session.window` and `Session.guards`.
TURNS_INTERFACE = 13
#: Seconds the refusal's read of turns may take.
FIND_TIMEOUT_S = 1.0
#: The variable Claude Code sets to its session's id in the shells it runs.
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
#: Who a typed yes is recorded as given by.
BY_PROMPT = "the operator, in a prompt to the agent"


# --- the judge ------------------------------------------------------------------------------

def judge(call: Any) -> None:
    """turns' judge for `services.prompt-approval`: records what the turn's prompts approve
    (the module doc) and always lets the call run."""
    if getattr(call, "harness", None) != "claude" or getattr(call, "agent_id", None):
        return None
    tool = getattr(call, "tool", None)
    if tool not in CALLS["claude"]:
        return None
    command = schedule._command_of(call)
    if command is None:
        return None
    idents = list(turned_on(command, dialect=schedule.shell_dialect("claude", tool)))
    if not idents:
        return None
    prompts = [p for p in getattr(call, "prompts", ()) or ()
               if getattr(p, "origin", None) in ORIGINS
               and isinstance(getattr(p, "text", None), str)]
    if not prompts:
        return None
    from . import acts, approvals, store

    args: list[str] | None = None
    for ident in idents:
        try:
            row = acts.resolve(ident)
        except Exception:  # noqa: BLE001 - a name services doesn't hold has nothing waiting
            continue
        waiting = store.read_ledger().waiting(row.id)
        if waiting is None:
            continue
        said = [p.text for p in prompts if approvals.phrase_approves(p.text, waiting.code)]
        if not said:
            continue
        if args is None:
            # Read only now, when a grant is in sight.
            args = launch_args()
        if all(is_launch_prompt(text, args) for text in said):
            continue
        _record(row, waiting, pointer=pointer(call))
    return None


def _record(row, waiting, *, pointer: str) -> None:
    """Record the approval of `row` when its digest, read under the core lock, is still the
    one the waiting request `waiting` was made for, and its settings switch, if it has
    one, was changed by nothing else since that request; else that request ends."""
    from . import acts, approvals, store

    with acts.between_acts(LOCK_TIMEOUT_S):
        row = acts.resolve(row.id)
        ledger = store.read_ledger()
        now_waiting = ledger.waiting(row.id)
        if now_waiting is None or now_waiting.id != waiting.id:
            return
        digest = approvals.read_digest(row, decline=ledger.decline(row.id))
        if digest.value is None or digest.value != now_waiting.digest:
            return
        if approvals.switched_since(row, now_waiting.asked):
            # As for a yes by any other way: the request ends and the turn-on asks again.
            store.write(lambda conn: store.end_request(conn, row.id,
                                                       approvals.ENDED_SWITCHED))
            return
        approvals.record(row, digest.value, way="prompt", pointer=pointer, by=BY_PROMPT,
                         block=digest.block)


def pointer(call: Any) -> str:
    """`<session id>@<UTC time>`: the turn's start, or now when turns gives none."""
    started = getattr(call, "turn_started_at", None)
    moment = (datetime.fromtimestamp(started, UTC) if isinstance(started, int | float)
              else datetime.now(UTC))
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: MX7 -- a stored machine stamp
    session_id = getattr(call, "session_id", None) or "unknown"
    return f"{session_id}@{stamp}"  # noqa: MX7 -- a stored machine stamp


# --- reading the command --------------------------------------------------------------------

def turned_on(command: str, *, dialect: str = "sh") -> Iterator[str]:
    """The row ids a command turns on through `moxi services`: each ID of `enable ID...`
    without `--approved`, and the NAME of `add NAME ... --enable`. Read from each command's
    command word, as the schedule guard reads it; substitutions and scripts aren't read."""
    turns = schedule._turns()
    shell = turns.read_shell(command, dialect=dialect)
    for found in shell.commands:
        at = turns.command_word_index(found, dialect=dialect)
        if at is None:
            continue
        yield from _ids(tuple(w.text for w in found.words[at:]))


def _ids(words: Sequence[str]) -> Iterator[str]:
    if len(words) < 3 or schedule._program(words[0]) != "moxi" or words[1] != "services":
        return
    verb, rest = words[2], list(words[3:])
    if verb == "add" and "--" in rest:
        rest = rest[:rest.index("--")]  # what follows is the program the row runs
    if verb == "enable":
        if any(w == "--approved" or w.startswith("--approved=") for w in rest):
            return
        yield from (w for w in rest if not w.startswith("-") and not schedule._unread(w))
    elif verb == "add" and "--enable" in rest and rest and not rest[0].startswith("-") \
            and not schedule._unread(rest[0]):
        yield rest[0]


# --- the launch prompt ----------------------------------------------------------------------

def launch_args() -> list[str]:
    """The Claude Code process's arguments after the program: the endpoint's parent."""
    import psutil

    return list(psutil.Process(os.getppid()).cmdline())[1:]


def is_launch_prompt(text: str, args: Iterable[str]) -> bool:
    """The text is the prompt the session was launched with: equal, with leading and
    trailing whitespace stripped, to a whole argument stripped the same way."""
    t = text.strip()
    return t != "" and t in {a.strip() for a in args if isinstance(a, str)}


# --- the refusal's read ---------------------------------------------------------------------

def typed_yes_works(env: Mapping[str, str] | None = None) -> bool:
    """Whether a yes typed to the asking session approves here: the run is in a Claude
    session, and turns finds that session by its own id, with a window and with this guard
    among the guards it runs now. A read that raises or overruns is a no."""
    try:
        return _typed_yes_works(os.environ if env is None else env)
    except Exception:  # noqa: BLE001 - a read that fails says no
        return False


def _typed_yes_works(env: Mapping[str, str]) -> bool:
    import moxi.terminal
    from moxi import modules

    from .verdict import within

    if moxi.terminal.agent() != "claude":
        return False
    session_id = env.get(SESSION_ID_ENV)
    if not session_id:
        return False
    found = modules.load("turns", interface=TURNS_INTERFACE)
    if not found.ok or found.api is None:
        return False
    done, session_obj = within(lambda: found.api.find(session_id=session_id),
                               FIND_TIMEOUT_S)
    if not done or session_obj is None:
        return False
    return (session_obj.harness == "claude" and session_obj.window is True
            and GUARD_ID in (session_obj.guards or ()))


__all__ = [
    # keep-sorted start
    "BY_PROMPT",
    "CALLS",
    "DEADLINE_MS",
    "FIND_TIMEOUT_S",
    "GUARD_ID",
    "LOCK_TIMEOUT_S",
    "MATCH",
    "ORIGINS",
    "SESSION_ID_ENV",
    "SWITCH",
    "TURNS_INTERFACE",
    "is_launch_prompt",
    "judge",
    "launch_args",
    "pointer",
    "turned_on",
    "typed_yes_works",
    # keep-sorted end
]
