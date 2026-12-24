"""An agent's request for a person act, carried to the person by the launcher.

A person act (`approval.PERSON_ACTS`) needs the person's approval of that one act with
its exact arguments, in the state it was asked in. The person's own command at their own
terminal is that approval (`approval.gate`) and never reaches this module. An agent's
command asks the person through the launcher's shared approval, `moxi.modules.load(
"launcher", interface=LAUNCHER_INTERFACE)`, here and nowhere else:

1. The verb reads the state the act depends on into a `State`: the act's words after
   `moxi browsers`, and each part of the state by name, with the lines that show it
   (`add_state`, `retire_state`, `clear_state`, `open_state`, `close_state`,
   `network_state`, `repair_state`, `shim_state`). `State.digest()` is a hash of the
   words and every part.
2. `ask` writes the words the person is asked (`words_of`): what the act does, its
   command, each part of the state, the agent's session, and a last `check:` line with a
   short hash of the act and of each part. The launcher adds who asks, from which folder
   and computer, the id and until when it waits. It sends them with the digest and the
   command (`ask_approval`), prints the id and that nothing has changed yet, and exits
   75. A refused line in the audit keeps the request's id.
3. With `--request ID` the verb reads the answer (`read`): no answer yet exits 75; a
   no, a request not answered in time, a yes past its time, one used already, one ended
   and an id that is no request of browsers' exit 3 with that reason. An id for another
   act or other arguments exits 3 before anything is read again.
4. On a yes the verb takes its mutexes and reads the state again; `Granted.take`
   compares it with the request's digest. One that differs exits 3 naming what differs
   (from the `check:` line), with a refused line in the audit. Else it marks the yes used
   (`use_approval`; of two callers at once, one gets it) and gives the `audit.Who` the
   act's lines keep: `by` the agent, the approval the request's id, the person's words,
   where they gave them, who answered and when. A change refused before anything was
   written gives the yes back (`Ticket.free`, `free_approval`).

No launcher, one too old to offer `CALLS`, words longer than it takes, or a request no
door could tell the person: nothing is asked, and the refusal is the person's command
alone, as without this module, with the reason (`approval.Withheld`, exit 3). A request
this call kept `untold`, because comms is down or the send failed, is ended then, so no
later yes acts by surprise. When the launcher says another call is sending this
request's parts now, that request is left as it is and the command exits 75.
`reach()` says whether an agent's request can reach the person, for the doctor.

These checks guide agents that follow their rules; they are not a security boundary.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from moxi import exit as exit_codes

from . import audit
from . import caller as caller_mod
from .records import Approval

#: The module the request goes through, the interface whose calls it uses, and the name
#: browsers' requests are kept under.
LAUNCHER = "launcher"
LAUNCHER_INTERFACE = 12
ASKER = "browsers"
#: The launcher's calls a request needs.
CALLS = (
    "ask_approval",
    "end_approval",
    "free_approval",
    "read_approval",
    "use_approval",
    "words_limit",
)
#: The start of a request's digest, and of the words' last line of hashes.
DIGEST_PREFIX = "browsers:"
CHECK_PREFIX = "check: "
#: How many hex characters of each part's hash the `check:` line keeps.
PART_HASH = 12
#: The audit act of each verb.
ACT_OF = {
    "add": "register",
    "clear": "clear",
    "close": "close",
    "open": "open",
    "record-network": "record-network",
    "repair-audit": "repair",
    "retire": "retire",
    "shim": "shim",
}
#: What each verb does, as the request says it.
DOES = {
    "add": "register browser profile {name}",
    "clear": "lift the holds on browser profile {name}",
    "close": "close browser profile {name}'s browser",
    "open": "open browser profile {name} on the person's own screen",
    "record-network": "let agents open browser profile {name} on the network this "
                      "computer is on now",
    "repair-audit": "keep the damaged browsers audit and start a new one",
    "retire": "retire browser profile {name}",
    "shim": "write the PATH shims that check each browser run",
}
#: Each part of a state, in words, as a refusal names what differs.
PARTS = {
    "accepts": "the accounts it accepts as signed in by hand",
    "accounts": "the accounts signed in to the store",
    "act": "the act or its arguments",
    "audit": "the audit's state",
    "config": "the profile's config entry",
    "copy_check": "the store's copy check",
    "damaged_holds": "the profiles whose hold file is damaged",
    "engine": "the engine",
    "files": "the files in the shim folder",
    "folder": "the shim folder",
    "holds": "the holds that stand",
    "machine": "this computer's id",
    "name_free": "whether the name is free",
    "networks": "the profile's recorded networks",
    "open": "the open that is live",
    "profiles": "the registered profiles",
    "routes": "the router of each web route",
    "store": "the store's folder",
}
#: What a refusal of a request's answer says, by the state that stopped it.
STOPPED = {
    "asked": "it waits for the person's answer",
    "ended": "it was ended",
    "expired": "it is no longer in time",
    "other-digest": "it was asked for another act, or the state it was asked in has "
                    "changed",
    "refused": "the person said no",
    "unchecked": "its yes was quoted without the person's message found",
    "unknown": "it is no request of browsers'",
    "untold": "it waits for the person's answer",
    "used": "its yes was used already",
}


@dataclass(frozen=True)
class State:
    """What a person act depends on: its words after `moxi browsers`, each part of the
    state by name (plain JSON values), and the lines that show it to the person."""

    words: tuple[str, ...]
    parts: Mapping[str, object]
    shown: tuple[str, ...] = ()

    def digest(self) -> str:
        return DIGEST_PREFIX + _hash({"act": list(self.words), "state": dict(self.parts)})

    def hashes(self) -> dict[str, str]:
        """A short hash of the act and of each part, by name."""
        out = {"act": _hash(list(self.words))[:PART_HASH]}
        out.update({name: _hash(value)[:PART_HASH] for name, value in self.parts.items()})
        return out

    def command(self) -> list[str]:
        from .approval import PROGRAM

        return [*PROGRAM, *self.words]


def _hash(value: object) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# -- each act's state ----------------------------------------------------------------------

def profile_entry(profile) -> dict | None:
    """A profile's config entry as plain values, or None for no profile."""
    return None if profile is None else json.loads(json.dumps(dataclasses.asdict(profile)))


def _entry_line(profile) -> str:
    if profile is None:
        return "config entry: none"
    return (f"config entry: engine {profile.engine}, store {profile.store_dir}, sites "
            f"{', '.join(profile.sites)}, brand {profile.brand or '-'}, agents "
            f"{', '.join(profile.agents) or 'any'}, machines "
            f"{', '.join(one.machine_id for one in profile.machines) or 'none'}, networks "
            f"{', '.join(one.link for one in profile.networks) or 'none'}"
            + (", retired" if profile.retired else ""))


def _accounts(accounts: Iterable) -> list[str]:
    return sorted({one.gaia for one in accounts})


def _accounts_line(what: str, accounts: Sequence) -> str:
    return f"{what}: " + (", ".join(one.shown() for one in accounts) or "no account")


def store_accounts(store_dir) -> tuple[object, str]:
    """The accounts signed in to the store at `store_dir` as a state part, and its line:
    the gaia ids, or why the store can't be read."""
    from . import stores

    read = stores.read(store_dir)
    if read.state == stores.UNREADABLE:
        return {"unreadable": read.problem}, f"accounts signed in there: can't be read " \
                                             f"({read.problem})"
    found = tuple({one.gaia: one for one in read.accounts}.values())
    return _accounts(found), _accounts_line("accounts signed in there", found)


def add_state(words: Sequence[str], *, free: bool, store: str, engine: str, check,
              machine_id: str) -> State:
    """`add`'s state: the name free, the store's folder and engine, the accounts signed in
    there, the copy check's result and this computer's id."""
    copy = {"passed": check.passed,
            "signals": [[one.kind, one.detail] for one in check.signals],
            "unchecked": list(check.unchecked), "store": check.read.state}
    shown = (f"the name: {'free' if free else 'registered already'}",
             f"store: {store}", f"engine: {engine}",
             _accounts_line("accounts signed in there", check.read.accounts),
             "copy check: " + ("passed" if check.passed else "; ".join(
                 one.detail for one in check.signals)),
             f"this computer's id: {machine_id or 'unknown'}")
    return State(tuple(words), {"name_free": free, "store": store, "engine": engine,
                                "accounts": _accounts(check.read.accounts),
                                "copy_check": copy, "machine": machine_id}, shown)


def retire_state(words: Sequence[str], profile) -> State:
    """`retire`'s state: the profile's config entry."""
    return State(tuple(words), {"config": profile_entry(profile)}, (_entry_line(profile),))


def clear_state(words: Sequence[str], profile, standing: Sequence, *,
                accepts: Sequence | None = None) -> State:
    """`clear`'s state: the ids of the holds that stand, the config entry, the accounts
    signed in to the store, and with `--signed-in-by-hand` the accounts it accepts."""
    from moxi import times

    from .records import stamp_seconds

    accounts, line = store_accounts(profile.store_dir)
    parts: dict[str, object] = {"holds": sorted(one.hold for one in standing),
                                "config": profile_entry(profile), "accounts": accounts}
    shown = ["holds that stand: " + ("; ".join(
        f"{one.hold} ({one.reason or 'no reason given'}, set "
        f"{times.moment(stamp_seconds(one.at))})"
        for one in standing) or "none"), _entry_line(profile), line]
    if accepts is not None:
        parts["accepts"] = _accounts(accepts)
        shown.append(_accounts_line("accepted as signed in by hand", accepts))
    return State(tuple(words), parts, tuple(shown))


def _open_part(record) -> dict | None:
    if record is None:
        return None
    if isinstance(record, str):
        return {"unreadable": record}
    owner = record.owner
    return {"generation": record.generation, "phase": record.phase, "owner": owner.kind,
            "session": owner.session, "comms": owner.comms}


def _open_line(record) -> str:
    if record is None:
        return "open: none"
    if isinstance(record, str):
        return f"open record: {record}"
    owner = record.owner
    who = "the person" if owner.kind == "person" else (
        owner.comms or f"session {owner.session}")
    return f"open: {record.phase}, generation {record.generation}, by {who}"


def open_state(words: Sequence[str], profile, record) -> State:
    """`open --person`'s state: the config entry and which open, if any, is live
    (`record` an open record, None, or why the record can't be read)."""
    return State(tuple(words), {"config": profile_entry(profile),
                                "open": _open_part(record)},
                 (_entry_line(profile), _open_line(record)))


def close_state(words: Sequence[str], record) -> State:
    """`close`'s state: which open is live, by its generation, and who has it."""
    return State(tuple(words), {"open": _open_part(record)}, (_open_line(record),))


def network_state(words: Sequence[str], profile, reading) -> State:
    """`record-network`'s state: the router read now for each web route, and the
    profile's recorded networks."""
    routes = [[one.family, one.interface, one.router, one.link, one.problem]
              for one in reading.routes]
    networks = [[one.label, one.link, list(one.routers)] for one in profile.networks]
    shown = ["routes now: " + ("; ".join(one.shown() for one in reading.routes) or "none"),
             "recorded networks: " + (", ".join(f"{one.label} ({one.link})"
                                                for one in profile.networks) or "none")]
    return State(tuple(words), {"routes": routes + [reading.problem],
                                "networks": networks}, tuple(shown))


def repair_state(words: Sequence[str], history, record, names: Sequence[str],
                 damaged: Sequence[str], lost: Sequence[str]) -> State:
    """`repair-audit`'s state: whether the audit is missing or damaged (or which
    profiles have no history in a whole one), the damaged file's digest, a repair owed or
    unfinished, the registered profiles' names and every profile whose hold file is
    damaged."""
    whole = history.intact
    state = {"state": history.state, "digest": "" if whole else history.digest,
             "lost": list(lost) if whole else [],
             "repair": None if record is None else [record.phase, record.repair]}
    shown = [f"the audit: {history.state}" + ("" if whole else
                                              f" ({history.problem}), digest "
                                              f"{history.digest or 'none'}"),
             "registered profiles: " + (", ".join(names) or "none"),
             "damaged hold files: " + (", ".join(damaged) or "none")]
    if whole and lost:
        shown.append("no history of: " + ", ".join(lost))
    if record is not None:
        shown.append(f"a repair is owed or unfinished ({record.reason})")
    return State(tuple(words), {"audit": state, "profiles": sorted(names),
                                "damaged_holds": sorted(damaged)}, tuple(shown))


def shim_state(words: Sequence[str], shim_dir) -> State:
    """`shim`'s state: the shim folder and the files in it now, each with its size and a
    hash of its bytes."""
    from pathlib import Path

    shim_dir = Path(shim_dir)
    found = []
    try:
        entries = sorted(shim_dir.iterdir()) if shim_dir.is_dir() else []
    except OSError as exc:
        entries, found = [], [["can't be read", str(exc)]]
    for one in entries:
        try:
            data = one.read_bytes() if one.is_file() else b""
        except OSError as exc:
            found.append([one.name, f"can't be read ({exc.strerror or exc})"])
            continue
        found.append([one.name, len(data), hashlib.sha256(data).hexdigest()])
    shown = (f"shim folder: {shim_dir}",
             "files there now: " + (", ".join(str(one[0]) for one in found) or "none"))
    return State(tuple(words), {"folder": str(shim_dir), "files": found}, shown)


# -- the words -----------------------------------------------------------------------------

def words_of(state: State, found) -> str:
    """The words the person is asked for `state`'s act by the caller `found`."""
    from .approval import command_line

    verb = state.words[0]
    name = state.words[1] if len(state.words) > 1 else ""
    does = DOES.get(verb, verb).format(name=name)
    lines = [f"May an agent {does}?", f"command: {command_line(state.command())}"]
    lines += [line for line in state.shown]
    if isinstance(found, caller_mod.AgentSession):
        lines.append(f"asked from {found.harness} session {found.session}")
    else:
        lines.append(f"asked from a command Moxi can't place in a session "
                     f"({getattr(found, 'detail', 'no session found')})")
    lines.append("A yes covers this act once, with these arguments, while this state "
                 "holds; nothing changes before it.")
    lines.append(CHECK_PREFIX + " ".join(f"{key}={value}"
                                         for key, value in state.hashes().items()))
    return "\n".join(lines)


def hashes_in(words: str | None) -> dict[str, str] | None:
    """The hashes of the `check:` line of a request's words, or None without one."""
    for line in reversed(str(words or "").splitlines()):
        if line.startswith(CHECK_PREFIX):
            out = {}
            for item in line[len(CHECK_PREFIX):].split():
                key, _, value = item.partition("=")
                if key and value:
                    out[key] = value
            return out
    return None


def differs(asked: str | None, now: State) -> list[str]:
    """What of `now` differs from the state request words `asked` were written for, in
    words; ["the state it was asked in"] when the words hold no `check:` line."""
    before = hashes_in(asked)
    if before is None:
        return ["the state it was asked in"]
    after = now.hashes()
    names = sorted(set(before) | set(after), key=lambda key: (key != "act", key))
    return [PARTS.get(key, key) for key in names if before.get(key) != after.get(key)]


# -- the launcher --------------------------------------------------------------------------

def launcher() -> tuple[object | None, str]:
    """The launcher's API at `LAUNCHER_INTERFACE` with every one of `CALLS`, or None with
    why; a test replaces it."""
    from moxi import modules
    from moxi.paths import UnfencedTest

    try:
        found = modules.load(LAUNCHER, interface=LAUNCHER_INTERFACE)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - a launcher that won't load asks nothing
        return None, f"the launcher can't be loaded ({_line(exc)})"
    if not found.ok or found.api is None:
        if found.state == modules.ABSENT:
            return None, "the launcher is not installed"
        return None, (f"the launcher doesn't offer interface {LAUNCHER_INTERFACE} "
                      f"({found.reason}); upgrade it")
    missing = [name for name in CALLS if not callable(getattr(found.api, name, None))]
    if missing:
        return None, f"the launcher offers no {', '.join(missing)}; upgrade it"
    return found.api, ""


def reach() -> tuple[bool, str]:
    """Whether an agent's request for a person act can reach the person: the launcher
    installed and offering `CALLS`, and comms, by which every door of the launcher's
    tells the person, installed. The door itself is tried when a request is sent. Else
    False with why."""
    from moxi import modules

    api, why = launcher()
    if api is None:
        return False, why
    if not modules.available("comms"):
        return False, "comms is not installed, so the launcher has no door to the person"
    return True, (f"the launcher (interface {LAUNCHER_INTERFACE}) carries an agent's "
                  "request to the person through comms")


def _line(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return text[0] if text else type(exc).__name__


# -- the tickets -----------------------------------------------------------------------------

@dataclass
class Ticket:
    """The approval an act goes ahead on. `take(state)` gives the `audit.Who` its lines
    keep, once the state under the act's mutexes holds (a `State`, or a function that
    reads one, which the person's own command never calls); `free()` gives back a yes a
    change refused before anything was written used."""

    def take(self, state) -> audit.Who:
        raise NotImplementedError

    def free(self) -> str:
        return ""


@dataclass
class Person(Ticket):
    """The person's own command at their own terminal: it acts at once."""

    approval: Approval

    def take(self, state) -> audit.Who:
        return audit.Who.person(self.approval)


@dataclass
class Granted(Ticket):
    """An agent's request with the person's yes, read and not yet used."""

    request: str
    answer: object
    caller: object
    agent: audit.Who
    places: object = None
    api: object = None
    used: bool = field(default=False)

    def take(self, state) -> audit.Who:
        """Use the yes for `state`, read under the act's mutexes: the `audit.Who` of the
        agent with the request's approval, or `approval.Withheld` (exit 3) naming what
        differs or what stopped the use. Nothing changes on a refusal."""
        from .approval import Withheld, command_line

        state = state() if callable(state) else state
        if state.digest() != getattr(self.answer, "digest", None):
            what = differs(getattr(self.answer, "question", None), state)
            why = "what differs since it was asked: " + "; ".join(what)
            log(self.places, state, self.agent, self.request, "stale: " + why)
            raise Withheld(f"moxi browsers: request {self.request} doesn't cover this "
                           f"{state.words[0]} now, {why}. Nothing has changed. Run the "
                           "command without --request to ask for it as it is:\n  "
                           + command_line(state.command()),
                           code=exit_codes.REFUSED, command=command_line(state.command()),
                           caller=self.caller)
        try:
            used = self.api.use_approval(ASKER, self.request, state.digest())
        except Exception as exc:  # noqa: BLE001 - a use that fails changes nothing
            raise _refused(self.request, state, self.caller,
                           f"it can't be used ({_line(exc)})") from None
        if getattr(used, "outcome", None) != "used":
            stopped = (getattr(used, "stopped", None) or getattr(used, "state", None)
                       or "unknown")
            log(self.places, state, self.agent, self.request, f"not used: {stopped}")
            raise _refused(self.request, state, self.caller, STOPPED.get(stopped, stopped))
        self.used = True
        return dataclasses.replace(self.agent, approval=approval_of(self.request, used))

    def free(self) -> str:
        if not self.used:
            return ""
        try:
            freed = self.api.free_approval(ASKER, self.request)
        except Exception as exc:  # noqa: BLE001 - the change is refused all the same
            return f"request {self.request} could not be given back ({_line(exc)}); ask again"
        if getattr(freed, "outcome", None) == "freed":
            self.used = False
            return f"request {self.request} is unused again: run the command with it once more"
        return f"request {self.request} was not given back; ask again"


def approval_of(request: str, answer) -> Approval:
    """The audit's approval of a yes to `request`: the person's words, where they gave
    them, who answered and when."""
    from .records import stamp

    at = getattr(answer, "at", None) or stamp(time.time())  # noqa: MX7 -- a stored stamp
    return Approval(kind="request", pointer=str(getattr(answer, "reply", None)
                                                or f"request:{request}"),
                    request=request, words=str(getattr(answer, "words", None) or "yes"),
                    answered_by=str(getattr(answer, "by", None) or audit.UNKNOWN),
                    answered_at=_stamp(at))


def _stamp(text: str) -> str:
    """A launcher's stamp as the audit keeps one, to the millisecond."""
    from .records import RecordError, stamp, stamp_seconds

    try:
        return stamp(stamp_seconds(text))
    except RecordError:
        return stamp(time.time())  # noqa: MX7 -- a stored stamp


def agent_who(found, comms: str) -> audit.Who:
    """Who an agent's act is by: its comms name, else its session, else `agent`; its
    session and harness where turns found them."""
    if isinstance(found, caller_mod.AgentSession):
        return audit.Who(by=comms or f"session:{found.session}", session=found.session,
                         harness=found.harness)
    return audit.Who(by=comms or "agent")


def log(places, state: State, who: audit.Who, request: str, why: str) -> None:
    """A refused line in the audit for a request, a refusal of one or a stale one, while
    the audit is whole; a line that can't be written changes no answer."""
    if places is None:
        return
    try:
        if audit.read_repair(places) is not None or not audit.read_history(places).intact:
            return
        verb = state.words[0]
        name = state.words[1] if len(state.words) > 1 and verb not in (
            "repair-audit", "shim") else ""
        # A refused register line names no profile: the audit's history of a profile
        # starts with a done one.
        profile = "" if verb == "add" else name
        detail = {"request": request or "", "why": why}
        if verb == "add":
            detail["name"] = name
        audit.append(places, audit.line(ACT_OF[verb], "refused",
                                        dataclasses.replace(who, approval=None),
                                        profile=profile, detail=detail))
    except Exception:  # noqa: BLE001, S110 - the refusal stands without its line
        pass


def _refused(request: str, state: State, found, why: str):
    from .approval import Withheld, command_line

    line = command_line(state.command())
    return Withheld(f"moxi browsers: request {request} can't be used for this "
                    f"{state.words[0]}: {why}. Nothing has changed. Run the command "
                    f"without --request to ask again:\n  {line}",
                    code=exit_codes.REFUSED, command=line, caller=found)


# -- asking and reading ----------------------------------------------------------------------

#: The launcher's lines when another call is still sending this request's parts.
#: A failed send is also a no-door answer marked for later, and its lines are the
#: door's own reason and hint, so these lines are what tells the two apart.
_SENDING_NOW = (
    "no-door: another call is sending this request's parts now",
    "ask again in a minute",
)


def _sending_now(asked) -> bool:
    """Whether `asked` is another call still sending this request, not a send that failed."""
    lines = tuple(getattr(asked, "lines", ()) or ())
    return (getattr(asked, "outcome", None) == "no-door"
            and bool(getattr(asked, "later", False))
            and all(line in lines for line in _SENDING_NOW))


def ask(state: State, refusal, *, places=None, comms: str | None = None) -> None:
    """Ask the person for `state`'s act through the launcher; always raises
    `approval.Withheld`: exit 75 with the request's id once it was sent, or exit 75
    with nothing changed when another call is still sending the same request; else
    `refusal`, the person's command alone (exit 3), with why nothing was asked."""
    from .approval import Withheld, command_line

    found = refusal.caller
    api, why = launcher()
    if api is None:
        raise _not_asked(refusal, why)
    words = words_of(state, found)
    try:
        limit = int(api.words_limit())
    except Exception as exc:  # noqa: BLE001 - a launcher that can't say asks nothing
        raise _not_asked(refusal, f"the launcher can't say how long a request may be "
                                  f"({_line(exc)})") from None
    if len(words) > limit:
        raise _not_asked(refusal, f"the request would be {len(words)} characters, and the "
                                  f"launcher takes {limit}")
    try:
        asked = api.ask_approval(ASKER, words, state.digest(), state.command())
    except Exception as exc:  # noqa: BLE001 - the launcher's refusal, said as no ask
        raise _not_asked(refusal, f"the launcher refused the request ({_line(exc)})") \
            from None
    rid = getattr(asked, "id", None)
    lines = [str(one) for one in getattr(asked, "lines", ()) or ()]
    if _sending_now(asked):
        raise Withheld("moxi browsers: the same act is being asked for right now. "
                       "Nothing has changed. Ask again in a minute.",
                       code=exit_codes.TEMPFAIL, command=refusal.command, caller=found)
    if getattr(asked, "outcome", None) == "no-door" or not rid:
        # The row's own reason, when there is a row: the no-door line goes on to say the
        # request waits untold, which the end below makes no longer so.
        reason = (rid and getattr(asked, "why", None)) or next(
            (one.removeprefix("no-door: ") for one in lines if one.startswith("no-door: ")),
            None) or "no door could tell the person"
        if rid:
            _end(api, rid, "no door could tell the person; they run the command themselves")
        raise _not_asked(refusal, reason)
    who = agent_who(found, _comms(comms))
    log(places, state, who, rid, "asked the person")
    after = [*state.command(), "--request", rid]
    text = [f"moxi browsers: {state.words[0]} is the person's to approve. Nothing has "
            f"changed yet: request {rid} asks them."]
    text += [f"  {one}" for one in lines]
    if getattr(asked, "state", None) == "allowed":
        text.append("The person said yes already.")
    elif getattr(asked, "replies", False):
        text.append("They can answer there with a plain yes.")
    if _typed_yes_works(api):
        text.append(f"They can say yes to you here. Then run: moxi launcher answer {rid} "
                    'yes --said "THEIR WORDS"')
    text.append("Or they run it in a terminal window they opened themselves:\n  "
                + command_line(state.command()))
    text.append("After their yes, run:\n  " + command_line(after))
    raise Withheld("\n".join(text), code=exit_codes.TEMPFAIL, command=command_line(after),
                   caller=found)


def read(request: str, state: State, refusal, *, places=None,
         comms: str | None = None) -> Granted:
    """The yes to `request` for `state`'s act, read and not yet used, or
    `approval.Withheld`: exit 75 while it waits, exit 3 for a no, a request not answered
    in time, a yes past its time, one used or ended, another act or other arguments, an
    id that is no request of browsers', or no launcher to read it."""
    from .approval import Withheld, command_line

    found = refusal.caller
    api, why = launcher()
    if api is None:
        raise _not_asked(refusal, f"request {request} can't be read: {why}")
    who = agent_who(found, _comms(comms))
    try:
        answer = api.read_approval(ASKER, request)
    except Exception as exc:  # noqa: BLE001 - a read that fails changes nothing
        raise _refused(request, state, found, f"it can't be read ({_line(exc)})") from None
    current = getattr(answer, "state", None) or "unknown"
    if current in ("asked", "untold"):
        raise Withheld(f"moxi browsers: request {request} has no answer yet; nothing has "
                       "changed. Run the same command again once the person has answered:"
                       f"\n  {command_line([*state.command(), '--request', request])}",
                       code=exit_codes.TEMPFAIL, command=refusal.command, caller=found)
    if current == "unknown":
        raise _refused(request, state, found, "it is no request of browsers' (another "
                                              "module's, or none)")
    if current != "allowed":
        why = STOPPED.get(current, current)
        if current == "refused":
            why += f", in their words: {getattr(answer, 'words', None) or '(none given)'}"
        elif current == "expired" and getattr(answer, "by", None):
            why = "the person's yes is past its time"
        elif current == "expired":
            why = "it was not answered in time"
        log(places, state, who, request, f"not used: {current}")
        raise _refused(request, state, found, why)
    asked = hashes_in(getattr(answer, "question", None)) or {}
    if asked.get("act") != state.hashes()["act"]:
        log(places, state, who, request, "not used: another act or other arguments")
        raise _refused(request, state, found, "it was asked for another act or other "
                                              "arguments; a changed argument needs a new "
                                              "request")
    return Granted(request=request, answer=answer, caller=found, agent=who, places=places,
                   api=api)


def _end(api, request: str, why: str) -> str:
    try:
        ended = api.end_approval(ASKER, request, why)
    except Exception as exc:  # noqa: BLE001 - the answer stands without the end
        return f"request {request} could not be ended ({_line(exc)})"
    if getattr(ended, "outcome", None) == "ended":
        return f"request {request} is ended: {why}"
    return ""


def _comms(comms: str | None) -> str:
    """The comms name the caller's session holds, read once a launcher is there."""
    return caller_mod.comms_name() if comms is None else comms


def _not_asked(refusal, why: str):
    from .approval import Withheld

    return Withheld(f"{refusal.text}\nNo request was made: {why}.", code=refusal.code,
                    command=refusal.command, caller=refusal.caller)


def _typed_yes_works(api) -> bool:
    """Whether a yes the person types in this session can be found and they can type in
    it (the launcher's `typed_yes()`); a read that raises is a no."""
    try:
        typed = api.typed_yes()
    except Exception:  # noqa: BLE001 - a read that raises is a no
        return False
    return bool(getattr(typed, "found", False) and getattr(typed, "window", False))


__all__ = [
    "ACT_OF",
    "ASKER",
    "CALLS",
    "LAUNCHER",
    "LAUNCHER_INTERFACE",
    "Granted",
    "Person",
    "State",
    "Ticket",
    "add_state",
    "ask",
    "clear_state",
    "close_state",
    "differs",
    "launcher",
    "network_state",
    "open_state",
    "reach",
    "read",
    "repair_state",
    "retire_state",
    "shim_state",
    "words_of",
]
