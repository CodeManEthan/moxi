"""browsers' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

Each row is one entry of `CHECKS`, a name and a function of the account's places and
policy, which gives one row or, where its text below says so, none; a check that raises gives a `fail` row of its own and hides no other. No row
opens a browser, takes a profile's mutex or writes a profile's state.

- profiles: each registered profile that isn't retired: its store, its engine's binary
  and its copy checks. `ok` when every one passes; `warn` naming a missing store, a binary
  that can't be found, or a store or account that couldn't be compared; `fail` naming a
  copy signal or a store that can't be read; `off` with no profile.
- stores: the browser stores beside the engines' own (each folder holding a `Local
  State` in the folder above an own store) and in `doctor.scan_dirs`, and those folders
  themselves, that hold a sign-in and are neither registered nor the person's own
  (`guard.signed_in_stores`, which the guard's copy rule reads too). `warn`
  naming each, `ok` with none.
- holds: `ok` with no hold waiting; `warn` naming each held profile and its reasons,
  with the command the person runs at their own terminal, over SSH too; `fail` naming a
  hold file that can't be read, with `moxi browsers repair-audit`.
- locks: judged as `lock.recover` judges a record (`lock.examine`). `ok` naming each open
  in use; `warn` naming one left behind, which the next open recovers, one to close first
  because its session ended and its browser runs, or a record that can't be read, each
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
  for a recorded display that no longer runs or stays separate, and for a display
  folder no open record keeps, which nothing serves once its display has ended.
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
  a web route that can't be recorded, such as a full-tunnel VPN's; `off` with no
  profile.
- shim: the PATH shims (`shim`). `off` with none written, naming `moxi browsers shim`;
  `warn` when the shim folder isn't first on this process's PATH, with the line that puts
  it there, or a shim's program has gone or it runs another install's Moxi, with the
  command that writes them again; `ok` naming the shims and that a program run by its full path reaches none.
- places: `ok` naming the account's config, state and data folders; `warn` naming each
  one this process's environment moves, with the fact that browsers doesn't use moved
  folders in this version and refuses acts and opens until the variables are unset.

Rows that name a person act say how to do it: the person runs the command at their own
terminal, over SSH too. The holds and audit rows also name the other way while the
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

from . import audit, display, engines, guard, holds, launch, lock, requests, stores
from .places import Places, PlacesError, moved, of_account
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


def _person_runs() -> str:
    """How a person act is done: at the person's own terminal, and while an agent's
    request can reach the person, by an agent's request and the person's yes."""
    return f"{PERSON_RUNS}; {AGENT_ASKS}" if requests.reach()[0] else PERSON_RUNS


def _shut(fix: str) -> str:
    """`fix` for a profile the audit keeps shut, with `NO_TERMINAL` while no agent's
    request can reach the person."""
    return fix if requests.reach()[0] else f"{fix}; {NO_TERMINAL}"


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from . import settings

    try:
        places = of_account()
    except PlacesError as exc:
        yield Row(MODULE, "places", "fail", exc.reason, exc.fix)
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
            yield Row(MODULE, name, "fail", f"the check failed: {exc}")
            continue
        if row is not None:
            yield row


def _names(policy) -> list[str]:
    return [profile.name for profile in policy.profiles]


def _damaged(places: Places, names: list[str]) -> dict[str, holds.HoldFileDamaged]:
    found = {name: holds.damage(places, name) for name in names}
    return {name: one for name, one in found.items() if one is not None}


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
    if damaged:
        found = "; ".join(one.found for one in damaged.values())
        return Row(MODULE, "holds", "fail", f"{found}; held: {detail}" if detail else found,
                   f"{next(iter(damaged.values())).fix}: {_person_runs()}")
    if not waiting:
        return Row(MODULE, "holds", "ok", "no hold is waiting for the person")
    fix = " or ".join(holds.CLEAR_COMMAND.format(name=name) for name, _ in waiting)
    return Row(MODULE, "holds", "warn", f"held: {detail}", f"{fix}: {_person_runs()}")


def check_locks(places: Places, policy) -> Row:
    live, found, fixes = [], [], []
    lock_dir = places.state_dir / lock.LOCKS_DIR
    names = sorted(path.stem for path in lock_dir.glob("*.json")) if lock_dir.is_dir() else []
    for name in names:
        try:
            record, refused = lock.examine(places, name)
        except OSError as exc:
            found.append(f"profile {name}'s open record can't be read ({exc})")
            fixes.append(f"restore this account's access to {lock.record_path(places, name)}")
            continue
        if refused is not None and refused.kind == lock.BUSY:
            owner = "the person" if record.owner.kind == "person" else (
                record.owner.comms or f"session {record.owner.session}")
            live.append(f"{name} ({record.phase}, {owner})")
        elif refused is not None:
            found.append(refused.reason)
            fixes.append(refused.fix)
        elif record is not None:
            found.append(f"profile {name}'s {record.phase} open was left behind")
            fixes.append(f"the next open of {name} recovers it")
    if found:
        return Row(MODULE, "locks", "warn", "; ".join(found), "; ".join(fixes))
    if not live:
        return Row(MODULE, "locks", "off", "no profile is open")
    return Row(MODULE, "locks", "ok", "open: " + ", ".join(live))


def check_audit(places: Places, policy) -> Row:
    repair_fix = f"{audit.REPAIR_COMMAND}: {_person_runs()}"
    shut_fix = _shut(repair_fix)
    history = audit.read_history(places)
    if history.state == audit.UNREADABLE or (
            places.state_dir.is_dir() and not files.writable(places.state_dir)):
        detail = history.problem or f"{places.state_dir} can't be written"
        return Row(MODULE, "audit", "fail", detail,
                   _shut(f"restore this account's access to {places.state_dir}, then "
                         f"{repair_fix}"))
    names = _names(policy)
    found = [audit.problem(places, name, history) for name in names]
    found = [one for one in found if one]
    record = audit.read_repair(places)
    if record is not None or found or (not history.intact and history.state != audit.MISSING):
        detail = found[0] if found else (history.problem or record.reason)
        return Row(MODULE, "audit", "fail", detail, shut_fix)
    if history.state == audit.MISSING:
        return Row(MODULE, "audit", "off", "no audit yet: no profile is registered")
    damaged = _damaged(places, names)
    if damaged:
        first = next(iter(damaged.values()))
        return Row(MODULE, "audit", "fail", first.found,
                   _shut(f"{first.fix}: {_person_runs()}"))
    for name in names:
        listed = {one.hold for one in holds.read_file(places, name)}
        now = {one.hold for one in holds.standing(places, name, history)}
        if listed != now:
            return Row(MODULE, "audit", "warn",
                       f"profile {name}'s hold file is out of line with the audit",
                       "the next open or clear of the profile settles it")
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


def check_display(places: Places, policy) -> Row:
    found = display.status(places)
    if not found.available:
        return Row(MODULE, "display", "warn", found.detail, found.fix)
    used, problems, keep = [], [], []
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
        else:
            used.append(f"{name} ({shown})")
    left = display.abandoned(places, keep)
    if left:
        problems.append("display folders no open keeps: " + ", ".join(
            str(path) for path in left))
    if problems:
        return Row(MODULE, "display", "warn", "; ".join(problems),
                   "the next open of the profile recovers it and its display; a folder no open "
                   "keeps holds only a used key and can be removed by hand once its "
                   "display has ended")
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
               "on a computer other people have accounts on, don't let agents open a "
               "signed-in profile")


def check_network(places: Places, policy) -> Row:
    from . import machine, network

    live = [one for one in policy.profiles if not one.retired]
    if not live:
        return Row(MODULE, "network", "off", "no profile is registered")
    this = machine.read()
    links = frozenset().union(*(network.allowed_links(one) for one in live))
    reading = network.read(allowed=links, resolve=False)
    good, bad, fixes = [], [], []
    for profile in live:
        labels = ", ".join(one.label for one in profile.networks) or "none recorded"
        if not machine.granted(profile, this):
            bad.append(f"{profile.name}: this computer ("
                       + (this.id if this.known else this.problem) + ") isn't among its "
                       "machines")
            fixes.append(f"add this computer to {profile.name}'s machines: moxi browsers "
                         f"show {profile.name} --machine-id prints its id")
            continue
        problem = network.profile_problem(profile, reading)
        if problem:
            bad.append(f"{profile.name} (networks: {labels}): {problem}")
            if not reading.problems():
                fixes.append(f"{network.RECORD_COMMAND.format(name=profile.name)}: "
                             f"{PERSON_RUNS}")
            continue
        now = {one.link: one.label for one in profile.networks}
        good.append(f"{profile.name} on {now[reading.routes[0].link]}")
    if reading.problems():
        fixes.append("a VPN or exit node that carries all traffic can't be recorded: turn "
                     "it off while agents use a profile")
    if bad:
        return Row(MODULE, "network", "warn", "; ".join(bad), "; ".join(fixes) or None)
    shown = ", ".join(one.shown() for one in reading.routes)
    return Row(MODULE, "network", "ok", f"{'; '.join(good)} ({shown})")


def check_profiles(places: Places, policy) -> Row:
    live = [one for one in policy.profiles if not one.retired]
    if not live:
        return Row(MODULE, "profiles", "off", "no profile is registered")
    own = [path for _, path in engines.own_stores(places)]
    failed, warned, fixes = [], [], []
    for profile in live:
        try:
            accepted = [one.gaia for one in stores.accepted(places, profile.name)]
        except stores.StoreUnreadable as exc:
            failed.append(f"{profile.name}: {exc}")
            continue
        others = {one.name: one.store_dir for one in policy.profiles
                  if one.name != profile.name}
        check = stores.copy_check(profile.store_dir, own=own, others=others,
                                  accepted=accepted)
        if check.read.state == stores.NEW:
            warned.append(f"{profile.name}: its store {profile.store_dir} is empty or "
                          "missing")
            fixes.append(f"open {profile.name} yourself once and sign in by hand")
        failed.extend(f"{profile.name}: {one.detail}" for one in check.signals)
        warned.extend(f"{profile.name}: not compared, {one}" for one in check.unchecked)
        try:
            engines.binary(profile.engine, policy, places)
        except engines.EngineError as exc:
            warned.append(f"{profile.name}: {exc.reason}")
            fixes.append(exc.fix)
    if failed:
        return Row(MODULE, "profiles", "fail", "; ".join(failed),
                   "agents can't open a copied or unreadable store; register a store you "
                   "signed in to by hand, or, for an account you did sign in to by hand, "
                   f"moxi browsers clear NAME --signed-in-by-hand: {PERSON_RUNS}")
    if warned:
        return Row(MODULE, "profiles", "warn", "; ".join(warned), "; ".join(fixes) or None)
    return Row(MODULE, "profiles", "ok", f"{len(live)} profile{'' if len(live) == 1 else 's'}"
               ": stores, binaries and copy checks pass")


def check_stores(places: Places, policy) -> Row:
    found = [f"{store} ({', '.join(one.shown() for one in accounts)})"
             for store, accounts in guard.signed_in_stores(places, policy)]
    if found:
        return Row(MODULE, "stores", "warn", "signed-in stores no profile registers: "
                   + "; ".join(found),
                   "a copy of a signed-in store is never registered; remove a copy you "
                   "made, or leave a store of your own as it is")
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
                   "nothing enforces it", "moxi install turns")
    if problem is not None:
        return Row(MODULE, "guard", "fail",
                   f"the profile-open guard is on ({on}) but turns' guard loader reports: "
                   f"{problem}")
    if found is None:
        return Row(MODULE, "guard", "fail",
                   f"the profile-open guard is on ({on}) but turns doesn't run it")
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
        return Row(MODULE, "shim", "warn", what,
                   f"moxi browsers shim writes them again: {PERSON_RUNS}")
    if not shim.first_on_path(shim_dir):
        where, line = shim.path_lines(shim_dir)[0]
        return Row(MODULE, "shim", "warn",
                   f"the shims ({', '.join(names)}) are written, but {shim_dir} isn't first "
                   "on this process's PATH, so they check nothing here",
                   f"add to {where}: {line}")
    return Row(MODULE, "shim", "ok",
               f"{shim_dir} is first on PATH, with shims for {', '.join(names)}; a "
               "program run by its full path reaches none")


def check_places(places: Places, policy) -> Row:
    found = moved(places)
    if found:
        detail = "; ".join(f"this process's {one.kind} folder is {one.now}, not the "
                           f"account's {one.must}" for one in found)
        return Row(MODULE, "places", "warn", detail,
                   "browsers doesn't use moved folders in this version: acts and opens "
                   "refuse until the folder variables are unset, and unsetting them moves "
                   "no data")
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
