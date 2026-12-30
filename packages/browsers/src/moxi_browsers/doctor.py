"""browsers' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

Each row is one entry of `CHECKS`, a name and a function of the account's places and
policy, which gives one row or, where its text below says so, none; a check that raises gives a `fail` row of its own and hides no other. No row
opens a browser, takes a profile's mutex or writes a profile's state.

- profiles: each registered profile that isn't retired: its store, its engine's binary
  and its copy checks. `ok` when every one passes; `warn` naming a missing store, a binary
  that can't be found, or a store or account that couldn't be compared; `fail` naming a
  copy signal, a store that can't be read or a list of the accounts accepted by hand that
  can't be read, each with its own sentence and words; `off` with no profile.
- stores: the browser stores beside the engines' own (each folder holding a `Local
  State` in the folder above an own store) and in `doctor.scan_dirs`, and those folders
  themselves, that hold a sign-in and are neither registered nor the person's own
  (`guard.signed_in_stores`, which the guard's copy rule reads too). `warn`
  naming each, `ok` with none.
- holds: `ok` with no hold waiting; `warn` naming each held profile and its reasons,
  with `moxi browsers show` to see why and the clear the person runs at their own
  terminal, over SSH too (with one held profile `show` is the row's command, and with
  several the words name both for each); `fail` naming a hold file that can't be read,
  with `moxi browsers repair-audit`.
- locks: judged as `lock.recover` judges a record (`lock.examine`). `ok` naming each open
  in use; `warn` naming one left behind, which the next open recovers, a browser still
  running without a live owner, or a record that can't be read or is damaged, each
  with what to do; `off` with no open.
- audit: `ok` when the audit reads whole, browsers' state folder is writable and each
  registered profile has its history and hold file in line with it; `fail` for a
  missing, damaged or unreadable audit, a repair owed or unfinished, a profile with no
  history, a hold file that can't be read, or a state folder that can't be written,
  naming `moxi browsers repair-audit` and, where access is the cause, that it must be
  restored first; `warn` for a hold file out of line with the audit.
- requests: whether an agent's request for a person act can reach the person
  (`requests.reach`): `ok` with the launcher installed, offering its approval calls, and
  comms, by which its doors tell the person; `off` with the reason it can't, and what to
  install. The door itself is tried when a request is sent.
- display: whether this system's provider can make a separate display for an agent's
  browser, found without starting one (`display.status`). `ok` naming what it uses and
  each open's display in use; `warn` when it can't, saying why and what would let it,
  for a recorded display that can't be confirmed running and separate, and for a display
  folder no readable open record names.
- guard: the profile-open guard (`guard`). `off` with neither its switch nor turns'
  `guards.run` turning it on, naming the command the person runs; `fail` when it is on
  but turns is not installed, its loader reports a problem with it, or doesn't run it;
  `ok` naming the harnesses it covers, and that an agent on any other, on a Codex
  session Moxi's launcher didn't start, on Grok, whose session's toolset and route
  can't be read yet, or on Muse, whose running version isn't read yet, can't open a
  profile.
- open: `ok` when both a person's open and an agent's may go ahead; `off` saying that a
  person's open is available and an agent's is refused, naming each piece this computer
  lacks for any agent's open, with the command for each: the profile-open guard when it
  is off or not run (what `guard.guard_state` and `guard.profile_open` say, without a
  session), a module this install lacks (`launch.NOT_BUILT`), a reading of networks or
  a watch of pages this install can't make (each `ready` of `launch.READINESS` past the
  guard's, asked with no session) and a separate display it can't have (on macOS,
  `display_mac.REASON`); each profile's machines and networks are the network row's.
  Starts nothing and asks no session.
- accounts: a row only while an agent's open may go ahead (the open row is `ok`) for a
  registered profile that isn't retired. `warn` when this computer has more than one
  person's account (`count_people`), since an agent's open browser serves its DevTools
  port on this computer's loopback address, which asks for no password; `ok` saying the
  accounts can't be counted. No row with one account, or while agents' opens are off.
- network: for each registered profile that isn't retired, whether this computer is
  among its `machines`, the networks it records and whether this computer is on one of
  them now (`network.read` of the neighbour table as it is: the doctor sends nothing,
  so a router not seen lately can read as missing until an open asks it). `ok` when
  every one is; `warn` naming each that isn't, with `moxi browsers record-network`, and
  routes with a missing gateway or link address, with how to establish a readable route;
  a reading of the routes that fails gives no remedy; `off` with no profile.
- shim: the PATH shims (`shim`). `off` with none written, naming `moxi browsers shim`;
  `warn` when the shim folder isn't first on this process's PATH, with the line that puts
  it there, or a shim's program has gone or it runs another install's Moxi, with the
  command that writes them again; `ok` naming the shims and that a program run by its full path reaches none.
- places: `ok` naming the account's config, state and data folders; `warn` naming each
  one this process's environment moves, with the fact that browsers doesn't use moved
  folders in this version and refuses acts and opens until the variables are unset.

Each `warn` or `fail` row says what is wrong in one sentence (`problem`) and gives its
remedy as words and, where one command is safe to run alone, that command. The words
include any ready-made remedy the row uses. Rows that name a
person act say how to do it: the person runs the command at their own terminal, over SSH
too. Such a command stands apart as the row's command only while the requests row is
`ok`, when an agent may run it to ask the person; else the words name it. The holds and audit rows also name the other way while the
requests row is `ok`: an agent runs the command, which asks the person, and after their
yes runs it again with `--request ID`. Where the audit keeps a profile shut and the
requests row isn't `ok`, its row also says that the profile stays shut while the person
can't reach a terminal of their own on this computer.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

from moxi import files
from moxi.doctor import Row
from moxi.terminal import pasted_line

from . import audit, display, engines, guard, holds, launch, lock, requests, stores
from .places import Places, PlacesError, dir_variables, moved, of_account
from .records import RecordError

MODULE = "browsers"
PERSON_RUNS = "the person runs it at their own terminal, over SSH too"
#: What a row of a shut profile says of a computer whose person has no terminal of
#: their own to reach.
NO_TERMINAL = ("where the person can't reach a terminal of their own on this computer, the "
               "profile stays shut until they can")
#: The other way to do a person act, while an agent's request can reach the person.
AGENT_ASKS = ("or an agent runs it, which asks the person, and after their yes runs it "
              "again with --request ID")
#: The command that repairs the audit, as `audit.REPAIR_COMMAND` names it.
REPAIR = ["moxi", "browsers", "repair-audit"]


def _line(*words: str) -> str:
    """A `moxi browsers` command of `words`, as the line this system's shell runs."""
    return pasted_line(["moxi", "browsers", *words])


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _and(items: list[str]) -> str:
    """`a`, `a and b`, `a, b and c`."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _person_runs() -> str:
    """How a person act is done: at the person's own terminal, and while an agent's
    request can reach the person, by an agent's request and the person's yes."""
    return f"{PERSON_RUNS}; {AGENT_ASKS}" if requests.reach()[0] else PERSON_RUNS


def _shut(fix: str) -> str:
    """`fix` for a profile the audit keeps shut, with `NO_TERMINAL` while no agent's
    request can reach the person."""
    return fix if requests.reach()[0] else f"{fix}; {NO_TERMINAL}"


def _person_act(words: str, command: list[str]) -> tuple[str, list[str] | None]:
    """The words and the command of a person act. While an agent's request can reach the
    person, an agent may run the command to ask, so it stands apart, and the words say
    both ways; else only the person may run it, so the words name it and no command
    stands apart for an agent to take as its own next step."""
    if requests.reach()[0]:
        return f"{words}: {PERSON_RUNS}; {AGENT_ASKS}", command
    return f"{words} with {pasted_line(command)}: {PERSON_RUNS}", None


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from . import settings

    try:
        places = of_account()
    except PlacesError as exc:
        yield Row(MODULE, "places", "fail", exc.reason, exc.fix,
                  problem="Browsers can't use this account's folders, so it can't read its "
                          "profiles")
        return
    try:
        policy = settings.read_at(places)
    except ConfigError:
        # The core's settings row says what is wrong with the config.
        return
    for name, check in CHECKS:
        try:
            row = check(places, policy)
        except Exception as exc:  # noqa: BLE001 - one broken check never hides the rest
            yield Row(MODULE, name, "fail", f"the check failed: {exc}",
                      problem="This check stopped on an error, so what it checks is not "
                              "known",
                      fix_words=("Run the check again, and report the error the detail "
                                 "names if it comes back"),
                      fix_command=["moxi", "doctor", MODULE])
            continue
        if row is not None:
            yield row


def _names(policy) -> list[str]:
    return [profile.name for profile in policy.profiles]


def _damaged(places: Places, names: list[str]) -> dict[str, holds.HoldFileDamaged]:
    found = {name: holds.damage(places, name) for name in names}
    return {name: one for name, one in found.items() if one is not None}


def _repair_words(step: str, *, damaged_holds_only: bool = False) -> str:
    """The repair step, ways to approve it, its effects and how to reopen a profile."""
    held = ("Repair puts profiles with damaged hold files on hold for review if the audit "
            "is whole. A rebuilt audit puts every registered profile on hold for review."
            if damaged_holds_only else
            "Rebuilding the audit puts every registered profile on hold for review.")
    return _shut(f"{step}: {_person_runs()}. Repair closes every agent's open browser. "
                 f"{held} Review and clear each hold before reopening its profile")


def _damaged_words(damaged: dict[str, holds.HoldFileDamaged]) -> str:
    """Restore access where needed, then give the complete hold file repair remedy."""
    fixes = list(dict.fromkeys(one.fix for one in damaged.values()))
    repair = pasted_line(REPAIR)
    if len(fixes) == 1:
        step = _cap(fixes[0].removesuffix(audit.REPAIR_COMMAND)
                    + f"repair the audit with {repair}")
    else:
        step = ("Restore this account's access to each hold file that can't be opened, "
                f"then repair the audit with {repair}")
    return _repair_words(step, damaged_holds_only=True)


def _held_words(names: list[str]) -> str:
    """What to run for each held profile, all in words: see why, then clear it."""
    if len(names) == 1:
        name = names[0]
        return (f"see why {name} is held with {_line('show', name)}, then clear it with "
                f"{_line('clear', name)}: {_person_runs()}")
    pairs = "; ".join(f"for {name}, {_line('show', name)}, then {_line('clear', name)}"
                      for name in names)
    return f"see why each is held, then clear it: {pairs}; each clear: {_person_runs()}"


def check_holds(places: Places, policy) -> Row:
    history = audit.read_history(places)
    names = _names(policy)
    damaged = _damaged(places, names)
    waiting = []
    for name in names:
        if name in damaged:
            continue
        held = holds.standing(places, name, history)
        if held:
            reasons = "; ".join(one.reason or one.hold for one in held)
            waiting.append((name, reasons))
    detail = "; ".join(f"{name}: {reasons}" for name, reasons in waiting)
    held_names = [name for name, _ in waiting]
    if damaged:
        found = "; ".join(one.found for one in damaged.values())
        words = _damaged_words(damaged)
        if waiting:
            problem = ("A profile's hold file can't be read and other profiles are held, so "
                       "none of them opens" if len(damaged) == 1 else
                       "Some profiles' hold files can't be read and others are held, so none "
                       "of them opens")
            words = f"{words}. After the repair, {_held_words(held_names)}"
        else:
            problem = ("A profile's hold file can't be read, so that profile stays shut"
                       if len(damaged) == 1 else
                       "Some profiles' hold files can't be read, so those profiles stay shut")
        return Row(MODULE, "holds", "fail", f"{found}; held: {detail}" if detail else found,
                   problem=problem, fix_words=words)
    if not waiting:
        return Row(MODULE, "holds", "ok", "no hold is waiting for the person")
    if len(waiting) == 1:
        name = held_names[0]
        return Row(MODULE, "holds", "warn", f"held: {detail}",
                   problem="A profile is held, so it opens for no one until the person "
                           "clears it",
                   fix_words=(f"See why it is held, then clear it with {_line('clear', name)}"
                              f": {_person_runs()}"),
                   fix_command=["moxi", "browsers", "show", name])
    return Row(MODULE, "holds", "warn", f"held: {detail}",
               problem="Some profiles are held, so they open for no one until the person "
                       "clears them",
               fix_words=_cap(_held_words(held_names)))


#: Each kind of fault of an open record, alone and for several profiles, and what the
#: sentence for several kinds says of it.
_LOCK_FAULTS = {
    "unread": ("A profile's open record can't be read, so whether it is open is not known",
               "Some profiles' open records can't be read, so whether they are open is not "
               "known", "unreadable open records"),
    lock.UNCERTAIN: ("A profile's open record is damaged, so its next open is refused",
                     "Some profiles' open records are damaged, so their next opens are "
                     "refused", "damaged open records"),
    lock.NEEDS_CLOSE: ("An agent's browser is still running while its session or supervisor "
                       "is gone, so the profile can't open until the browser closes",
                       "Agents' browsers are still running while their sessions or "
                       "supervisors are gone, so those "
                       "profiles can't open until the browsers are closed",
                       "browsers still running without live owners"),
    "left": ("A profile's open was left behind, and its next open recovers it",
             "Some profiles' opens were left behind, and each one's next open recovers it",
             "opens left behind"),
}


def _locks_problem(kinds: list[str]) -> str:
    seen = list(dict.fromkeys(kinds))
    if len(seen) == 1:
        one, several, _ = _LOCK_FAULTS[seen[0]]
        return one if len(kinds) == 1 else several
    return "Profiles have " + _and([_LOCK_FAULTS[kind][2] for kind in seen])


def check_locks(places: Places, policy) -> Row:
    live, found, kinds, words = [], [], [], []
    lock_dir = places.state_dir / lock.LOCKS_DIR
    names = sorted(path.stem for path in lock_dir.glob("*.json")) if lock_dir.is_dir() else []
    for name in names:
        try:
            record, refused = lock.examine(places, name)
        except OSError as exc:
            found.append(f"profile {name}'s open record can't be read ({exc})")
            kinds.append("unread")
            words.append(f"restore this account's access to {lock.record_path(places, name)}")
            continue
        if refused is not None and refused.kind == lock.BUSY:
            owner = "the person" if record.owner.kind == "person" else (
                record.owner.comms or f"session {record.owner.session}")
            live.append(f"{name} ({record.phase}, {owner})")
        elif refused is not None:
            found.append(refused.reason)
            kinds.append(refused.kind)
            remedy = refused.fix
            if refused.kind == lock.NEEDS_CLOSE:
                remedy += (". The agent session that owns the open can close it directly "
                           "if it is still running. For a close from outside that session, "
                           f"{_person_runs()}")
            words.append(remedy)
        elif record is not None:
            found.append(f"profile {name}'s {record.phase} open was left behind")
            kinds.append("left")
            words.append(f"nothing needs doing for {name}: its next open recovers it")
    if found:
        return Row(MODULE, "locks", "warn", "; ".join(found),
                   problem=_locks_problem(kinds),
                   fix_words=_cap("; ".join(words)))
    if not live:
        return Row(MODULE, "locks", "off", "no profile is open")
    return Row(MODULE, "locks", "ok", "open: " + ", ".join(live))


def _audit_problem(record, history: audit.History) -> str:
    """The sentence for the fault the audit row's detail names: a repair owed or
    unfinished, a missing or damaged audit, or a profile with no history."""
    if record is not None:
        return "A repair of browsers' audit is owed or didn't finish, so the profiles stay shut"
    if history.state == audit.MISSING:
        return "Browsers' audit is missing though profiles are registered, so they stay shut"
    if not history.intact:
        return "Browsers' audit is damaged, so the profiles stay shut"
    return "A profile has no history in browsers' audit, so it stays shut"


def check_audit(places: Places, policy) -> Row:
    history = audit.read_history(places)
    unreadable = history.state == audit.UNREADABLE
    repair = f"repair the audit with {pasted_line(REPAIR)}"
    if unreadable or (places.state_dir.is_dir() and not files.writable(places.state_dir)):
        detail = history.problem or f"{places.state_dir} can't be written"
        access = audit.audit_path(places) if unreadable else places.state_dir
        return Row(MODULE, "audit", "fail", detail,
                   problem=("Browsers' audit can't be read, so the profiles stay shut"
                            if unreadable else
                            "Browsers' state folder can't be written, so its audit can't "
                            "take new lines"),
                   fix_words=(f"Restore this account's access to {access}, then "
                              "check again. If the audit still needs repair, "
                              + _repair_words(repair)))
    names = _names(policy)
    found = [audit.problem(places, name, history) for name in names]
    found = [one for one in found if one]
    record = audit.read_repair(places)
    if record is not None or found or (not history.intact and history.state != audit.MISSING):
        detail = found[0] if found else (history.problem or record.reason)
        return Row(MODULE, "audit", "fail", detail,
                   problem=_audit_problem(record, history),
                   fix_words=_repair_words(_cap(repair)))
    if history.state == audit.MISSING:
        return Row(MODULE, "audit", "off", "no audit yet: no profile is registered")
    damaged = _damaged(places, names)
    if damaged:
        first = next(iter(damaged.values()))
        return Row(MODULE, "audit", "fail", first.found,
                   problem="A profile's hold file can't be read, so that profile stays shut",
                   fix_words=_damaged_words(damaged))
    for name in names:
        listed = {one.hold for one in holds.read_file(places, name)}
        now = {one.hold for one in holds.standing(places, name, history)}
        if listed != now:
            return Row(MODULE, "audit", "warn",
                       f"profile {name}'s hold file is out of line with the audit",
                       problem="A profile's hold file doesn't match what the audit holds",
                       fix_words=(f"Check which holds still stand with {_line('show', name)}. "
                                  "It reads the audit and the hold file"))
    count = len(history.lines)
    return Row(MODULE, "audit", "ok",
               f"{count} line{'' if count == 1 else 's'}, readable and in line with the holds")


def check_requests(places: Places, policy) -> Row:
    ready, why = requests.reach()
    if ready:
        return Row(MODULE, "requests", "ok", f"an agent's person act can ask the person: {why}")
    return Row(MODULE, "requests", "off", f"an agent's person act can't ask the person "
               f"({why}); it is refused, naming the command the person runs at their own "
               "terminal", "moxi install launcher, with comms: to let an agent ask the "
               "person")


def _display_parts(stopped: list[str], left: list[Path]) -> tuple[str, str]:
    """Wording for recorded displays that fail the probe and folders no readable open
    record names."""
    said, words = [], []
    if stopped:
        said.append("The check couldn't confirm a profile's display still runs separately"
                    if len(stopped) == 1 else
                    "The check couldn't confirm some profiles' displays still run separately")
        words.append(f"check the display problem in the detail for {_and(stopped)}. "
                     "If a profile is still open, have its owner close it before trying "
                     "a new open")
    if left:
        said.append("A display folder is left without a readable open record naming it"
                    if len(left) == 1 else
                    "Some display folders have no readable open record naming them")
        words.append(f"remove {left[0]} by hand once you confirm its display has ended"
                     if len(left) == 1 else
                     "remove each display folder the detail names by hand once you "
                     "confirm its display has ended")
    if len(said) == 2:
        left_clause = "a display folder lacks" if len(left) == 1 else "some display folders lack"
        return f"{said[0]}, and {left_clause} a readable open record", ". ".join(map(_cap, words))
    return said[0], _cap(words[0])


def check_display(places: Places, policy) -> Row:
    found = display.status(places)
    if not found.available:
        return Row(MODULE, "display", "warn", found.detail, found.fix or None,
                   problem="This process can't provide a separate display, so an agent "
                           "opening a profile from here is refused")
    used, problems, keep, stopped = [], [], [], []
    lock_dir = places.state_dir / lock.LOCKS_DIR
    names = sorted(path.stem for path in lock_dir.glob("*.json")) if lock_dir.is_dir() else []
    for name in names:
        try:
            record = lock.read_open(places, name)
        except (OSError, RecordError):
            continue
        if record is None or record.display is None:
            continue
        keep.append(record.display.resources.get("generation", ""))
        problem = display.probe(record.display)
        shown = record.display.resources.get("display") or record.display.resources.get(
            "desktop", "")
        if problem:
            problems.append(f"profile {name}'s display: {problem}")
            stopped.append(name)
        else:
            used.append(f"{name} ({shown})")
    left = display.abandoned(places, keep)
    if left:
        problems.append("display folders no open keeps: " + ", ".join(
            str(path) for path in left))
    if problems:
        problem, words = _display_parts(stopped, list(left))
        return Row(MODULE, "display", "warn", "; ".join(problems), problem=problem,
                   fix_words=words)
    detail = found.detail + ("; in use: " + ", ".join(used) if used else "")
    return Row(MODULE, "display", "ok", detail)


def _guard_refusal(policy) -> tuple[str, str]:
    """Why the profile-open guard refuses every agent's open, read without a session,
    and what the person runs for it; ("", "") when it is on and turns runs it."""
    from moxi import modules

    turns = modules.available("turns")
    found, problem = guard.guard_state() if turns else (None, None)
    if not policy.guard_profile_open and not (found is not None and "list" in found.by):
        return ("the profile-open guard is off",
                f"moxi config set browsers {guard.SWITCH} true: {PERSON_RUNS}")
    if not turns:
        return "the profile-open guard is on but turns is not installed", "moxi install turns"
    if problem is not None:
        return (f"the profile-open guard is on but turns' guard loader reports: {problem}",
                "the guard row names the problem")
    if found is None:
        return ("the profile-open guard is on but turns doesn't run it",
                "moxi install turns writes turns' hooks again")
    return "", ""


def check_open(places: Places, policy) -> Row:
    missing, fixes = [], []
    refused, fix = _guard_refusal(policy)
    if refused:
        missing.append(refused)
        fixes.append(fix)
    missing += launch.install_missing(places)
    found = display.status(places)
    if not found.available:
        missing.append(found.detail)
        if found.fix:
            fixes.append(found.fix)
    if not missing:
        return Row(MODULE, "open", "ok", "a person's open and an agent's are available")
    return Row(MODULE, "open", "off", "a person's open is available; an agent's is "
               "refused: " + "; ".join(missing), "; ".join(fixes))


#: Where Linux keeps its accounts and the range of user ids it gives people.
PASSWD = Path("/etc/passwd")
LOGIN_DEFS = Path("/etc/login.defs")
#: The ProfileList key Windows keeps a profile under for each account that signed in.
PROFILE_LIST = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
#: The SID prefixes of a person's account: a local or domain one, and a Microsoft Entra one.
PERSON_SIDS = ("S-1-5-21-", "S-1-12-1-")
#: A shell that lets no one sign in, which marks a service's account.
NO_LOGIN = ("nologin", "false")
#: The user id macOS gives its first person; ids from `NOBODY_UID` up are no person's.
MAC_FIRST_UID = 501
NOBODY_UID = 65534


def _uid_range(text: str) -> tuple[int, int]:
    """The people's user ids `login.defs` text gives, as UID_MIN to UID_MAX inclusive;
    1000 to 60000 where it names neither."""
    found = {"UID_MIN": 1000, "UID_MAX": 60000}
    for line in text.splitlines():
        words = line.split()
        if len(words) >= 2 and words[0] in found and words[1].isdigit():
            found[words[0]] = int(words[1])
    return found["UID_MIN"], found["UID_MAX"]


def _is_person(name: str, uid: int, shell: str, first: int, last: int) -> bool:
    return (first <= uid <= last and not name.startswith("_")
            and not shell.rstrip().endswith(NO_LOGIN))


def passwd_people(text: str, first: int, last: int) -> list[str]:
    """The names of a passwd file's people: a user id from `first` to `last` and a shell
    that lets them sign in."""
    out = []
    for line in text.splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        if _is_person(fields[0], int(fields[2]), fields[6], first, last):
            out.append(fields[0])
    return sorted(set(out))


def profile_people(sids: list[str]) -> list[str]:
    """The SIDs of Windows' profile list that are a person's account."""
    return sorted({sid for sid in sids if sid.startswith(PERSON_SIDS)
                   and not sid.endswith(".bak")})


def _profile_list() -> list[str]:
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PROFILE_LIST, 0,
                        winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
        count = winreg.QueryInfoKey(key)[0]
        return [winreg.EnumKey(key, index) for index in range(count)]


def count_people(system: str | None = None) -> int | None:
    """How many people's accounts this computer has, read without starting a program:
    Linux's passwd file, macOS's accounts from user id 501, Windows' profile list. None
    when it can't tell."""
    system = sys.platform if system is None else system
    try:
        if system == "win32":
            return len(profile_people(_profile_list()))
        if system == "darwin":
            import pwd

            return len({one.pw_name for one in pwd.getpwall() if _is_person(
                one.pw_name, one.pw_uid, one.pw_shell, MAC_FIRST_UID, NOBODY_UID - 1)})
        try:
            defs = LOGIN_DEFS.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            defs = ""
        first, last = _uid_range(defs)
        return len(passwd_people(PASSWD.read_text(encoding="utf-8", errors="replace"),
                                 first, last))
    except (OSError, ImportError, ValueError):
        return None


def check_accounts(places: Places, policy) -> Row | None:
    if not any(not one.retired for one in policy.profiles):
        return None
    if check_open(places, policy).state != "ok":
        return None
    count = count_people()
    if count is None:
        return Row(MODULE, "accounts", "ok", "agents' opens are set up; this computer's "
                   "accounts can't be counted")
    if count <= 1:
        return None
    return Row(MODULE, "accounts", "warn",
               f"agents' opens are set up and this computer has {count} people's accounts: "
               "while an agent's browser is open, its DevTools port is on this computer's "
               "loopback address, which asks for no password",
               problem="Other people have accounts on this computer, and any of them can "
                       "reach an agent's open browser",
               fix_words="On a computer other people have accounts on, don't let agents "
                         "open a signed-in profile")


#: What the network row says of each kind of fault, alone or in a combined sentence.
_NETWORK_ONE = {
    "machine": "A profile doesn't list this computer among its machines, so agents can't "
               "open it here",
    "id": "This computer's id can't be read, so agents can't open a profile here",
    "network": "A profile has no recorded match for this computer's network, so an agent "
               "can't open it if it has any sites off this computer",
    "router": "agents may be refused when opening profiles with sites off this computer",
    "route": "The check found no default route, which agents need to open profiles with "
             "sites off this computer",
    "unread": "The check couldn't read this computer's network, so agents may be refused "
              "when opening profiles with sites off this computer",
}
_NETWORK_SEVERAL = {
    "machine": "Some profiles don't list this computer among their machines, so agents "
               "can't open them here",
    "network": "Some profiles have no recorded match for this computer's network, so an "
               "agent can't open those that have any sites off this computer",
}
_NETWORK_MIXED = {
    "machine": "some profiles omit this computer from their machines",
    "id": "this computer's id couldn't be read",
    "network": "some profiles have no recorded match for this computer's network",
    "route": "the check found no default route",
    "unread": "the check couldn't read the network",
}


def _reading_kind(reading) -> str:
    """Why a reading of this computer's routes can't be recorded or checked: it couldn't
    be made, it found no web route, or a route has no router with a link address."""
    if reading.problem:
        return "unread"
    return "router" if reading.routes else "route"


def _router_gaps(reading) -> list[str]:
    """The missing parts of the passive router reading."""
    gaps = []
    if any(not route.router for route in reading.routes):
        gaps.append("a default route has no router")
    if any(route.router and not route.link for route in reading.routes):
        gaps.append("a router's link address is missing")
    return gaps


def _network_words(kind: str, names: list[str], reading, *,
                   machine_command_in_parts: bool) -> str | None:
    """The words for one kind of the network row's faults, over the profiles `names`."""
    if kind == "machine":
        how = "" if machine_command_in_parts else f" with {_line('show', names[0], '--machine-id')}"
        return (f"Print this computer's id{how}, then add it to the machines of {_and(names)} "
                "in browsers' config")
    if kind == "id":
        return (f"Make this computer's id readable, then print it with "
                f"{_line('show', names[0], '--machine-id')} and add it to the machines "
                f"of {_and(names)} in browsers' config")
    if kind == "network":
        lines = _and([_line("record-network", name, "--label", "LABEL") for name in names])
        when = "Once the network can be identified, record" if reading.problems() else "Record"
        return (f"{when} this computer's network with {lines}, giving it a name in place "
                f"of LABEL. For {'this command' if len(names) == 1 else 'each command'}, "
                f"{PERSON_RUNS}")
    if kind == "router":
        words = []
        if any(not route.router for route in reading.routes):
            words.append("If a full-tunnel VPN or exit node is supplying the route without "
                         "a router, switch to a route with a router you can record")
        if any(route.router and not route.link for route in reading.routes):
            words.append("Check that the router is reachable. An agent's open asks the "
                         "router again if its link address is missing")
        return ". ".join(words)
    if kind == "route":
        return "Restore a default route through a router you can reach, then check again"
    return None


def check_network(places: Places, policy) -> Row:
    from . import machine, network

    live = [one for one in policy.profiles if not one.retired]
    if not live:
        return Row(MODULE, "network", "off", "no profile is registered")
    this = machine.read()
    links = frozenset().union(*(network.allowed_links(one) for one in live))
    reading = network.read(allowed=links, resolve=False)
    good, bad = [], []
    faults: dict[str, list[str]] = {}
    for profile in live:
        labels = ", ".join(one.label for one in profile.networks) or "none recorded"
        if not machine.granted(profile, this):
            bad.append(f"{profile.name}: this computer ("
                       + (this.id if this.known else this.problem) + ") isn't among its "
                       "machines")
            faults.setdefault("machine" if this.known else "id", []).append(profile.name)
            continue
        problem = network.profile_problem(profile, reading)
        if problem:
            bad.append(f"{profile.name} (networks: {labels}): {problem}")
            kind = ("network" if not profile.networks or not reading.problems()
                    else _reading_kind(reading))
            faults.setdefault(kind, []).append(profile.name)
            continue
        now = {one.link: one.label for one in profile.networks}
        good.append(f"{profile.name} on {now[reading.routes[0].link]}")
    if reading.problems() and "network" in faults:
        faults.setdefault(_reading_kind(reading), [])
    if bad:
        faults = {kind: faults[kind] for kind in _NETWORK_ONE if kind in faults}
        kinds = list(faults)
        command = None
        if kinds == ["machine"] and len(faults["machine"]) == 1:
            command = ["moxi", "browsers", "show", faults["machine"][0], "--machine-id"]
        if len(kinds) == 1:
            kind = kinds[0]
            several = len(faults[kind]) > 1 and kind in _NETWORK_SEVERAL
            problem = _NETWORK_SEVERAL[kind] if several else _NETWORK_ONE[kind]
            if kind == "router":
                problem = f"{_cap(_and(_router_gaps(reading)))}, so {problem}"
        else:
            facts = [_and(_router_gaps(reading)) if kind == "router" else _NETWORK_MIXED[kind]
                     for kind in kinds]
            problem = _cap(_and(facts))
        remedy_order = [kind for kind in kinds if kind != "network"]
        if "network" in faults:
            remedy_order.append("network")
        said = [_network_words(kind, faults[kind], reading,
                               machine_command_in_parts=command is not None)
                for kind in remedy_order]
        words = ". ".join(one for one in said if one) or None
        return Row(MODULE, "network", "warn", "; ".join(bad), problem=problem,
                   fix_words=words, fix_command=command)
    shown = ", ".join(one.shown() for one in reading.routes)
    return Row(MODULE, "network", "ok", f"{'; '.join(good)} ({shown})")


#: What the profiles row says of each kind of fault: alone, for several profiles, and
#: what a sentence for several kinds says of it.
_PROFILE_FAULTS = {
    "accepted": ("A profile's list of the accounts you accepted by hand can't be read, so it "
                 "can't be opened",
                 "Some profiles' lists of the accounts you accepted by hand can't be read, so "
                 "they can't be opened"),
    stores.UNREADABLE: ("A profile's browser store can't be read, so it can't be opened",
                        "Some profiles' browser stores can't be read, so they can't be "
                        "opened"),
    "copy": ("A profile's store looks like a copy of a signed-in store, so it can't be "
             "opened",
             "Some profiles' stores look like copies of signed-in stores, so they can't be "
             "opened"),
    "missing": ("A profile's browser store is empty or missing, so it holds no sign-in yet",
                "Some profiles' browser stores are empty or missing, so they hold no sign-in "
                "yet"),
    "unchecked": ("A profile's store couldn't be compared with another store, so its copy "
                  "check is incomplete",
                  "Some profiles' stores couldn't be compared with other stores, so their "
                  "copy checks are incomplete"),
    "binary": ("A profile's browser program can't be found or used, so it can't be opened",
               "Some profiles' browser programs can't be found or used, so they can't be "
               "opened"),
}
_PROFILE_FAILS = {
    "accepted": "unreadable accepted-accounts lists",
    stores.UNREADABLE: "unreadable browser stores",
    "copy": "signs of copied stores",
}
_PROFILE_WARNS = {
    "missing": "an empty or missing store",
    "unchecked": "an incomplete copy check",
    "binary": "no browser program found",
}


def _profile_words(kind: str, names: list[str], shared_only: list[str]) -> str | None:
    """The words for one kind of the profiles row's faults, over the profiles `names`."""
    shown = _and(names)
    if kind == "accepted":
        return f"Restore the accepted-accounts file the detail names for {shown}"
    if kind == stores.UNREADABLE:
        return (f"Make the browser store for {shown} readable again, as the detail says, "
                "or register a store you signed in to by hand in its place")
    if kind == "copy":
        replace = f"For {shown}, register a store you signed in to by hand in its place"
        if not shared_only:
            return replace
        accept = _and([_line("clear", name, "--signed-in-by-hand") for name in shared_only])
        return (f"{replace}. If the only signal for {_and(shared_only)} is an account "
                "also signed in to your own store, and you signed in to the profile by hand, "
                f"you can accept the overlapping account with {accept}. For this command, "
                f"{PERSON_RUNS}. It also clears the profile's standing holds")
    if kind == "missing":
        return f"Open {_and(names)} yourself once and sign in by hand"
    if kind == "unchecked":
        return f"For {shown}, make the comparison stores named in the detail readable"
    return None


def _profiles_parts(faults: dict[str, list[str]], remedies: list[str], *,
                    shared_only: list[str]) -> tuple[str, str]:
    """The sentence and the words for the profiles row's faults of `faults`' kinds, in
    the order `_PROFILE_FAULTS` lists them."""
    faults = {kind: faults[kind] for kind in _PROFILE_FAULTS if kind in faults}
    kinds = list(faults)
    if len(kinds) == 1:
        one, several = _PROFILE_FAULTS[kinds[0]]
        problem = several if len(faults[kinds[0]]) > 1 else one
    elif set(kinds) <= _PROFILE_FAILS.keys():
        problem = ("Some profiles can't open because of "
                   + _and([_PROFILE_FAILS[kind] for kind in kinds]))
    else:
        problem = "Some profiles have " + _and([_PROFILE_WARNS[kind] for kind in kinds])
    said = [_profile_words(kind, names, shared_only) for kind, names in faults.items()]
    words = ". ".join(dict.fromkeys(_cap(one) for one in [*said, *remedies] if one))
    return problem, words


def check_profiles(places: Places, policy) -> Row:
    live = [one for one in policy.profiles if not one.retired]
    if not live:
        return Row(MODULE, "profiles", "off", "no profile is registered")
    own = [path for _, path in engines.own_stores(places)]
    failed, warned, fixes, shared_only = [], [], [], []
    fails: dict[str, list[str]] = {}
    warns: dict[str, list[str]] = {}
    for profile in live:
        try:
            accepted = [one.gaia for one in stores.accepted(places, profile.name)]
        except stores.StoreUnreadable as exc:
            failed.append(f"{profile.name}: {exc}")
            fails.setdefault("accepted", []).append(profile.name)
            continue
        others = {one.name: one.store_dir for one in policy.profiles
                  if one.name != profile.name}
        check = stores.copy_check(profile.store_dir, own=own, others=others,
                                  accepted=accepted)
        if check.signals and all(one.kind == stores.SHARED_ACCOUNT for one in check.signals):
            shared_only.append(profile.name)
        if check.read.state == stores.NEW:
            warned.append(f"{profile.name}: its store {profile.store_dir} is empty or "
                          "missing")
            warns.setdefault("missing", []).append(profile.name)
        failed.extend(f"{profile.name}: {one.detail}" for one in check.signals)
        for one in check.signals:
            kind = stores.UNREADABLE if one.kind == stores.UNREADABLE else "copy"
            names = fails.setdefault(kind, [])
            if profile.name not in names:
                names.append(profile.name)
        warned.extend(f"{profile.name}: not compared, {one}" for one in check.unchecked)
        if check.unchecked:
            warns.setdefault("unchecked", []).append(profile.name)
        try:
            engines.binary(profile.engine, policy, places)
        except engines.EngineError as exc:
            warned.append(f"{profile.name}: {exc.reason}")
            warns.setdefault("binary", []).append(profile.name)
            fixes.append(exc.fix)
    if failed:
        problem, words = _profiles_parts(fails, [], shared_only=shared_only)
        return Row(MODULE, "profiles", "fail", "; ".join(failed), problem=problem,
                   fix_words=words)
    if warned:
        problem, words = _profiles_parts(warns, fixes, shared_only=[])
        return Row(MODULE, "profiles", "warn", "; ".join(warned),
                   problem=problem, fix_words=words)
    return Row(MODULE, "profiles", "ok", f"{len(live)} profile{'' if len(live) == 1 else 's'}"
               ": stores, binaries and copy checks pass")


def check_stores(places: Places, policy) -> Row:
    found = [f"{store} ({', '.join(one.shown() for one in accounts)})"
             for store, accounts in guard.signed_in_stores(places, policy)]
    if found:
        return Row(MODULE, "stores", "warn", "signed-in stores no profile registers: "
                   + "; ".join(found),
                   problem=("A browser store holds a sign-in, but no profile registers it"
                            if len(found) == 1 else
                            "Some browser stores hold a sign-in, but no profile registers "
                            "them"),
                   fix_words="If you recognize a copy you made of a signed-in store, remove "
                             "the copy. Leave a store of your own as it is")
    return Row(MODULE, "stores", "ok", "no unregistered signed-in store beside the "
               "engines' own or in doctor.scan_dirs")


def check_guard(places: Places, policy) -> Row:
    from moxi import modules

    by = ["browsers' guard.profile_open"] if policy.guard_profile_open else []
    turns = modules.available("turns")
    found, problem = guard.guard_state() if turns else (None, None)
    if found is not None and "list" in found.by:
        by.append("turns' guards.run")
    if not by:
        return Row(MODULE, "guard", "off",
                   "the profile-open guard is off, so no agent can open a profile; the "
                   "person turns it on",
                   f"moxi config set browsers {guard.SWITCH} true: {PERSON_RUNS}")
    on = " and ".join(by)
    if not turns:
        return Row(MODULE, "guard", "fail",
                   f"the profile-open guard is on ({on}) but turns is not installed, so "
                   "nothing enforces it",
                   problem="The profile-open guard is on, but without turns nothing runs "
                           "it, so agents' opens are refused",
                   fix_words="Install turns, which runs the guard",
                   fix_command=["moxi", "install", "turns"])
    if problem is not None:
        return Row(MODULE, "guard", "fail",
                   f"the profile-open guard is on ({on}) but turns' guard loader reports: "
                   f"{problem}",
                   problem="Turns can't load the profile-open guard, so agents' opens are "
                           "refused",
                   fix_words="Correct what turns' guard loader reports, which the detail "
                             "names")
    if found is None:
        return Row(MODULE, "guard", "fail",
                   f"the profile-open guard is on ({on}) but turns doesn't run it",
                   problem="The profile-open guard is on, but turns doesn't run it, so "
                           "agents' opens are refused",
                   fix_words="Check that turns' guard loader can read its settings and "
                             "select the browsers profile-open guard declaration")
    return Row(MODULE, "guard", "ok",
               f"the profile-open guard is on ({on}); turns judges "
               f"{', '.join(guard.COVERED)} calls, and an agent on any other harness, on "
               "Codex not started by Moxi's launcher, on Antigravity whose session turns "
               "can't say runs the guard, on Grok, whose session's toolset and route "
               "can't be read yet, or on Muse, whose running version isn't read yet, "
               "can't open a profile")


def check_shim(places: Places, policy) -> Row:
    from . import shim

    shim_dir = shim.shims_dir(places)
    try:
        mine = sorted(one for one in shim_dir.iterdir() if shim.ours(one))
    except OSError:
        mine = []
    if not mine:
        return Row(MODULE, "shim", "off", "no PATH shims are written",
                   f"moxi browsers shim writes them: {PERSON_RUNS}")
    names = sorted(one.stem if one.suffix.lower() == ".exe" else one.name for one in mine)
    gone = [name for name in names if shim.real_program(name, shim_dir) is None]
    stale = [one.name for one in mine if not shim.current(one)]
    if gone or stale:
        what = "; ".join(part for part in (
            f"no program past the shim folder for {', '.join(gone)}" if gone else "",
            f"{', '.join(stale)} no longer runs this install's Moxi" if stale else "")
            if part)
        if gone and stale:
            problem = "The shims have missing browser targets and outdated Moxi references"
        elif gone:
            problem = ("A shim finds no browser program to run past its folder"
                       if len(gone) == 1 else
                       "Some shims find no browser program to run past their folder")
        else:
            problem = ("A shim no longer runs this install's Moxi" if len(stale) == 1 else
                       "Some shims no longer run this install's Moxi")
        words, command = _person_act("Write the shims again", ["moxi", "browsers", "shim"])
        if gone:
            words += "; writing them again removes each shim whose program has gone"
        return Row(MODULE, "shim", "warn", what, problem=problem, fix_words=words,
                   fix_command=command)
    if not shim.first_on_path(shim_dir):
        where, line = shim.path_lines(shim_dir)[0]
        return Row(MODULE, "shim", "warn",
                   f"the shims ({', '.join(names)}) are written, but {shim_dir} isn't first "
                   "on this process's PATH, so they check nothing here",
                   problem="The shims aren't first on PATH, so a browser program may run "
                           "without going through them",
                   fix_words=f"Add `{line}` to {where}, then start a new shell of that kind")
    return Row(MODULE, "shim", "ok",
               f"{shim_dir} is first on PATH, with shims for {', '.join(names)}; a "
               "program run by its full path reaches none")


def check_places(places: Places, policy) -> Row:
    found = moved(places)
    if found:
        detail = "; ".join(f"this process's {one.kind} folder is {one.now}, not the "
                           f"account's {one.must}" for one in found)
        variables = ", ".join(dir_variables())
        unset = f"the folder variables ({variables})" if variables else "the folder variables"
        return Row(MODULE, "places", "warn", detail,
                   problem=("This process's environment moves one of browsers' folders, so "
                            "its acts and opens are refused" if len(found) == 1 else
                            "This process's environment moves some of browsers' folders, so "
                            "its acts and opens are refused"),
                   fix_words=(f"Unset {unset} and run again: "
                              "browsers doesn't use moved folders in this version, and "
                              "unsetting them moves no data"))
    return Row(MODULE, "places", "ok", f"config {places.config_file}, state "
               f"{places.state_dir}, data {places.data_dir}")


#: The checks, in the order their rows show.
CHECKS = (
    ("profiles", check_profiles),
    ("stores", check_stores),
    ("holds", check_holds),
    ("locks", check_locks),
    ("audit", check_audit),
    ("requests", check_requests),
    ("display", check_display),
    ("guard", check_guard),
    ("open", check_open),
    ("accounts", check_accounts),
    ("network", check_network),
    ("shim", check_shim),
    ("places", check_places),
)


__all__ = [
    "CHECKS",
    "check_accounts",
    "check_audit",
    "check_display",
    "check_guard",
    "check_holds",
    "check_locks",
    "check_network",
    "check_open",
    "check_places",
    "check_profiles",
    "check_requests",
    "check_shim",
    "check_stores",
    "count_people",
    "passwd_people",
    "profile_people",
    "rows",
]
