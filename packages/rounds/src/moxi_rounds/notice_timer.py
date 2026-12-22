"""One timer pass: close the install steps this environment carries, retry the lander
notices of each repo that has one owed (`_owed`) and the Landed lines, start the stages
the self-start finds ready, make the due groups of small fixes in each project whose
`small_fixes` setting is `grouped` and tell its lead of each, then, while
`notices.tell_stalls` is true, record and tell round stalls.

A stall is told to the queue owner with the round's lead as a named copy. An install
that is behind is told once for each owner of its steps (the project's director, or the
round's lead when none is set), to the queue owner with that owner as the named copy,
each notice naming every step the install lacks. Where comms
offers the heads-up (`telling.HEADS_UP_INTERFACE`), the tell passes the stall's subject,
`<round> <stage> <step> ready, not started` (`subject`), so comms sends one heads-up
when the lead's copy is held because its session is cold, or no session holds it.
"""

from __future__ import annotations

import hashlib
import sys
import time

from . import (checking, folders, landed, leads, log, needs, next_step, notices, queue_file,
               showing, small_fixes, starting, telling, write)
from . import settings as own
from .errors import RoundsError, UnfencedTest


def _lander_retries(*, env=None, comms=telling.LOAD, settings=None) -> None:
    root = queue_file.queue_dir("placeholder", env).parent
    if not root.is_dir():
        return
    loaded = own.load() if settings is None else settings
    api = telling.comms_api() if comms is telling.LOAD else comms
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if not entry.is_dir():
            continue
        try:
            telling.handover(entry.name, env=env, comms=api)
            if _owed(entry.name, env=env, comms=api):
                _retry_repo(entry.name, env=env, comms=api, settings=loaded)
        except UnfencedTest:
            raise
        except Exception:  # a later pass retries this repo's durable notices
            continue


def _owed(repo: str, *, env=None, comms) -> bool:
    """Whether a retry of `repo`'s lander notices has anything to do, from one read of its
    queue file and one of the lander notices comms keeps for it. True when:

    - comms still has a send to try or to finish;
    - a result comms holds is not the newest queue row of its recipient (`_unwritten`);
    - an unresolved queue row with a teller key was never submitted to comms;
    - comms can't say what it keeps.

    Whether a lander runs is not asked, so one that hangs doesn't silence its notices.
    False with no comms, which leaves nothing to retry with."""
    if comms is None:
        return False
    try:
        kept = tuple(comms.told_records(telling.MODULE, prefix=("lander", repo)))
    except UnfencedTest:
        raise
    except Exception:  # what comms keeps is unknown, so the retry looks for itself
        return True
    if any(getattr(told, "state", "") == "trying" for told in kept):
        return True
    queue = queue_file.read(repo, env)
    if any(telling._needs_submission(row) and _has_teller_key(row)
           for row in telling.unresolved(queue)):
        return True
    newest = {str(row.get("key")): row for row in queue.told}
    return any(_unwritten(newest.get(key), result)
               for told in kept for key, result in _results(told))


def _has_teller_key(row: dict) -> bool:
    """Whether a queue row holds a teller key `Teller.retry` can submit it under."""
    key = row.get("teller_key")
    return isinstance(key, list) and all(isinstance(one, str) for one in key)


def _results(told) -> list[tuple[str, tuple[str, int, str]]]:
    """Each queue row key `Teller.reconcile` gives a settled teller record, with the
    delivery, try number and reason it writes there: one for each recipient, or the
    owner's row of a notice that resolved none. Empty for a record that names no source,
    which the retry passes over."""
    source = str((getattr(told, "fields", None) or {}).get("source_key") or "")
    if not source:
        return []
    sends = tuple(getattr(told, "sends", ()) or ())
    if not sends:
        why = getattr(told, "why", "") or "no recipient resolved"
        return [(f"{source}:owner", (telling.NOBODY, 0, why))]
    found = []
    for send in sends:
        tries = tuple(getattr(send, "tries", ()) or ())
        last = tries[-1] if tries else None
        state = str(getattr(send, "state", "unknown"))
        delivery = (telling.ERROR if getattr(last, "outcome", None) == telling.ERROR
                    else {"unknown": telling.NOT_SENT}.get(state, state))
        why = str(getattr(send, "why", "") or getattr(last, "why", "") or "")
        deliveries = getattr(send, "deliveries", {}) or {}
        found += [(f"{source}:{name}", (str(deliveries.get(name) or delivery), len(tries), why))
                  for name in tuple(getattr(send, "to", ()) or ())]
    return found


def _unwritten(newest: dict | None, result: tuple[str, int, str]) -> bool:
    """Whether the queue's newest row of a key lacks comms' `result` (delivery, try
    number, reason). A person closed a key whose newest row reads `dropped`, so there
    only a result that reached someone is lacking."""
    if newest is None:
        return True
    if newest.get("delivery") == telling.DROPPED and result[0] in (
            *telling.NOT_DELIVERED, *telling.IGNORED):
        return False
    return (newest.get("delivery"), newest.get("teller_try"), newest.get("why")) != result


def _retry_repo(repo: str, *, env=None, comms, settings) -> None:
    """Retry one repo's lander notices with the lander's own follow-up rules."""
    from . import batching

    passer = object.__new__(batching._Pass)
    passer.repo, passer.settings, passer.env = repo, settings, env
    passer.say = lambda _line: None
    passer.clock = time.time
    passer.lock_wait_s = write.WAIT_S
    passer.teller = telling.Teller(repo, env=env, comms=comms,
                                   say=lambda _line: None)
    try:
        retried = passer.teller.retry(reread=passer.reread_owner)
    except UnfencedTest:
        raise
    except Exception:  # a later lander pass retries the same durable keys
        telling.Teller(repo, env=env, comms=comms, say=lambda _line: None).retry()
        return
    for ended in retried:
        if ended.get("delivery") == telling.UNSENT:
            passer.tell_unsent(ended)


def _comms(comms, interface: int) -> tuple:
    """comms' API and its interface: loaded for `LOAD`, else `comms` at `interface`."""
    return telling.comms_at() if comms is telling.LOAD else (comms, interface)


def _retry_stalls(comms, *, env=None, now: float | None = None) -> list[dict]:
    if comms is None:
        return []
    found = []
    try:
        found.extend(comms.retry_told(telling.MODULE, prefix=("stall",)))
        comms.retry_told(telling.MODULE, prefix=("lander-handover",))
        landed.retry(comms)
    except UnfencedTest:
        raise
    except Exception:  # a later timer pass retries the same durable teller keys
        pass
    records = getattr(comms, "told_records", None)
    if records is not None:
        try:
            found.extend(records(telling.MODULE, prefix=("stall",)))
        except UnfencedTest:
            raise
        except Exception:  # the source record remains for the next pass
            pass
    by_key = {tuple(getattr(one, "key", ())): one for one in found}
    current = notices.folded(env=env)
    written = []
    for told in by_key.values():
        fields = getattr(told, "fields", {}) or {}
        key = (str(fields.get("round_name") or ""), str(fields.get("scope") or ""),
               str(fields.get("step") or ""))
        revision = str(fields.get("revision") or "")
        row = current.get(key)
        if not all(key) or not revision or row is None or row.get("revision") != revision:
            continue
        delivery = _deliveries(comms, told)
        if delivery == (row.get("sent") or {}).get("delivery"):
            continue
        event = notices.append({"event": notices.SENT, "obligation": list(key),
                                "revision": revision, "delivery": delivery},
                               env=env, now=now)
        written.append(event)
        row["sent"] = event
    return written


def _deliveries(comms, told) -> list[dict]:
    """One shared teller result as the rounds notice record keeps it."""
    try:
        owner = str(comms.queue_owner() or "")
    except UnfencedTest:
        raise
    except Exception:
        owner = ""
    rows = []
    for send in getattr(told, "sends", ()) or ():
        tries = getattr(send, "tries", ()) or ()
        last = tries[-1] if tries else None
        delivery = (telling.ERROR if getattr(last, "outcome", None) == telling.ERROR
                    else {"trying": telling.OFFLINE, "refused": telling.REFUSED,
                          "unsent": telling.UNSENT}.get(send.state, send.state))
        for name in send.to:
            rows.append({"to": name, "delivery": send.deliveries.get(name, delivery),
                         "owner": bool(owner and name == owner),
                         "why": send.why or getattr(last, "why", ""),
                         "message_id": send.message_id})
    return rows or [{"to": None, "delivery": telling.NOT_SENT, "owner": True,
                     "why": getattr(told, "why", "") or "no recipient resolved",
                     "message_id": None}]


def subject(key) -> str:
    """The heads-up subject of the stall of obligation `key` (round, scope, step): the
    scope left out for a whole round's step."""
    name, scope, step = key
    return " ".join(one for one in (name, "" if scope == "whole" else scope, step)
                    if one) + " ready, not started"


def _tell_stall(comms, key, revision: str, lead: str | None, text: str, *,
                interface: int = telling.HEADS_UP_INTERFACE) -> list[dict]:
    if comms is None:
        return [{"to": None, "delivery": telling.NOT_SENT, "owner": True,
                 "why": "comms is not installed"}]
    heads_up = ({"heads_up": subject(key)}
                if lead and interface >= telling.HEADS_UP_INTERFACE else {})
    told = comms.tell(telling.MODULE, telling.SENDER, ("stall", *key, revision),
                      [lead] if lead else [], text, to_queue_owner=True, split=True,
                      retry_reserved=True,
                      fields={"round_name": key[0], "scope": key[1],
                              "step": key[2], "revision": revision}, **heads_up)
    return _deliveries(comms, told)


def _lead(name: str, settings) -> str | None:
    found = showing.show(name, settings=settings, refresh=False)
    lead = leads.of(found.state, found.project_lead)
    return None if lead is None else str(lead["name"])


def _director(name: str, settings) -> str | None:
    """The project's director, or the round's lead when no director is set."""
    project = name.split("/", 1)[0]
    return own.build_setting(settings, project, "director") or _lead(name, settings)


def _install_current(found: dict[tuple[str, str], list[tuple]], settings,
                     prior: dict) -> dict:
    """One stall obligation for each owner of a step of each install that is behind.

    Every step's owner is its project's director, or its round's lead when no
    director is set. Each owner's obligation is keyed by the install and that owner,
    and its clock runs from the owner's oldest open step there. An owner's obligation
    still open from an earlier pass keeps its key and revision, so a later landing
    for that owner tells nothing more; an owner who joins tells once. Each carries
    the install's whole list of steps, each with its owner."""
    current = {}
    owners_of: dict[str, str | None] = {}
    for (prefix, host), rows in found.items():
        rows.sort(key=lambda row: (str(row[0].get("recorded_at") or ""), row[1],
                                   int(row[0].get("recorded_n") or 0)))
        owned: dict[str | None, list[tuple]] = {}
        steps = []
        for row in rows:
            one, round_name = row[0], row[1]
            if round_name not in owners_of:
                owners_of[round_name] = _director(round_name, settings)
            owner = owners_of[round_name]
            owned.setdefault(owner, []).append(row)
            steps.append({**one, "round_name": round_name, "owner": owner})
        for owner, theirs in owned.items():
            first, name, state, seen = theirs[0]
            identity = "\0".join((prefix, host, owner or "", name,
                                   str(first.get("id") or ""),
                                   str(first.get("recorded_at") or ""),
                                   str(first.get("recorded_n") or 0)))
            revision = hashlib.sha256(identity.encode()).hexdigest()
            group = {"step": "update", "stage": None, "state": "ready",
                     "by": "director", "questions": [], "waits": [], "causes": [],
                     "install_steps": steps, "install_prefix": prefix,
                     "install_host": host, "install_owner": owner}
            existing = next(((key, row) for key, row in prior.items()
                             if row.get("cleared") is None
                             and _same_install(row.get("group") or {}, group)), None)
            if existing is None:
                key = (name, f"install at {prefix}",
                       host if owner is None else f"{host} for {owner}")
            else:
                key = existing[0]
                revision = str(existing[1].get("revision") or revision)
            current[key] = (group, state, seen, revision, owner)
    return current


def _same_install(held: dict, group: dict) -> bool:
    """Whether the stored obligation `held` is `group`'s install and owner."""
    return ("install_steps" in held
            and all(held.get(field) == group[field]
                    for field in ("install_prefix", "install_host", "install_owner")))


def _missing(installs) -> str:
    """The install's steps as a notice lists them, each with its owner when they are
    not all one owner's."""
    owners = {one.get("owner") for one in installs}
    named = len(owners) > 1

    def owed(one) -> str:
        whose = f", owed by {one['owner']}" if named and one.get("owner") else ""
        stage = f" {one['stage']}" if one.get("stage") else ""
        return f"{one['round_name']}{stage} ({one['id']}{whose})"

    return ", ".join(owed(one) for one in installs)


def _start_ready(*, settings, env, comms) -> None:
    """The self-start's pass: every stage that reads ready in a project where it is on
    is started (`starting.start_ready`), before the obligations are read, so a stage
    it commissions is no stall."""
    try:
        starting.start_ready(by=telling.SENDER, settings=settings, comms=comms, env=env)
    except UnfencedTest:
        raise
    except Exception:  # one failed start cannot hide the round stalls this pass tells
        pass


def _group_small_fixes(*, settings, env, comms, now: float) -> None:
    """The small fixes' pass: each due group of a project whose setting is `grouped`
    is made and its lead told (`small_fixes.pass_due`). A failure in it stops nothing
    else this pass does."""
    try:
        small_fixes.pass_due(settings=settings, comms=comms, env=env,
                             now=log.stamp(now))
    except UnfencedTest:
        raise
    except Exception:  # one failed group cannot hide the round stalls this pass tells
        pass


def _close_installed(*, settings) -> None:
    """Close the install steps this environment carries. A failure is left for the
    next pass and does not stop the stalls this pass tells."""
    from . import install_steps

    try:
        install_steps.installed(by=telling.SENDER, settings=settings)
    except UnfencedTest:
        raise
    except Exception:  # one failed close cannot hide the stalls this pass tells
        pass


def scan(*, settings=None, env=None, comms=telling.LOAD,
         interface: int = telling.HEADS_UP_INTERFACE, clock=time.time) -> list[dict]:
    """Run one pass: close the install steps this environment carries, retry lander
    notices, start the stages the self-start finds ready, make the due groups of small
    fixes, then record the round
    stalls and tell the due ones; return the notice events this pass appended. While
    `notices.tell_stalls` is false it reads no round for stalls and records none.
    `comms` is comms' API at `interface` (None for none), `LOAD` to load it. The whole
    pass reads each needed round's log once while it is unchanged."""
    with needs.reading():
        return _scan(settings=settings, env=env, comms=comms, interface=interface,
                     clock=clock)


def _scan(*, settings, env, comms, interface: int, clock) -> list[dict]:
    """`scan`'s pass, inside its block."""
    settings = own.load() if settings is None else settings
    now = clock()
    _close_installed(settings=settings)
    api, interface = _comms(comms, interface)
    _lander_retries(env=env, comms=api, settings=settings)
    written = _retry_stalls(api, env=env, now=now)
    _start_ready(settings=settings, env=env, comms=api)
    _group_small_fixes(settings=settings, env=env, comms=api, now=now)
    if not settings["notices.tell_stalls"]:
        return written
    prior = notices.folded(env=env)
    current: dict[tuple[str, str, str], tuple[dict, object, object, str | None,
                                              str | None]] = {}
    install_current: dict[tuple[str, str], list[tuple]] = {}
    for home in folders.homes(settings)[0]:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                found = showing.show(name, settings=settings, refresh=False)
                if found.state is None:
                    continue
                data = next_step.read(name, settings=settings)
                seen = checking.seen_of(found.state, name, settings=settings)
            except RoundsError:
                continue
            for group in data.get("groups") or ():
                if notices.operator_wait(group, found.state):
                    continue
                install = group.get("switch") or {}
                if install.get("kind") == "install":
                    place = (str(install.get("prefix") or ""),
                             str(install.get("host") or ""))
                    install_current.setdefault(place, []).append(
                        (install, name, found.state, seen.get(group.get("stage"))))
                    continue
                current[notices.obligation(name, group)] = (
                    group, found.state, seen.get(group.get("stage")), None, None)

    current.update(_install_current(install_current, settings, prior))
    for key, row in prior.items():
        if row.get("cleared") is None and key not in current:
            written.append(notices.append({"event": notices.CLEARED,
                                           "obligation": list(key),
                                           "revision": row.get("revision")},
                                          env=env, now=now))

    for key, (group, state, seen, held_revision, copy) in current.items():
        minutes = own.round_setting(settings, key[0].split("/", 1)[0],
                                    "stall_notice_minutes")
        revision = (held_revision or
                    notices.revision(group, state, name=key[0], seen=seen, env=env))
        row = prior.get(key)
        if row is None or row.get("revision") != revision or row.get("cleared") is not None:
            row = notices.append({"event": notices.SEEN, "obligation": list(key),
                                  "revision": revision, "group": group}, env=env, now=now)
            row = {**row, "due": None, "sent": None, "cleared": None}
            written.append(row)
        if notices.elapsed(str(row.get("at")), now) < minutes * 60:
            continue
        if row.get("due") is None:
            due = notices.append({"event": notices.DUE, "obligation": list(key),
                                  "revision": revision}, env=env, now=now)
            written.append(due)
            row["due"] = due
        delivery = (row.get("sent") or {}).get("delivery") or []
        needs_attempt = row.get("sent") is None or (
            api is not None and delivery
            and all(one.get("to") is None
                    and one.get("delivery") in (telling.NOT_SENT, telling.ERROR)
                    for one in delivery))
        if not needs_attempt:
            continue
        elapsed = max(minutes, int(notices.elapsed(str(row.get("at")), now) // 60))
        installs = group.get("install_steps") or ()
        if installs:
            missing = _missing(installs)
            how = "; ".join(dict.fromkeys(
                str(one.get("how") or "update the install").rstrip(".")
                for one in installs))
            text = (f"The install at {group['install_prefix']} on "
                    f"{group['install_host']} has been behind for {elapsed} minutes. "
                    f"It does not carry: {missing}. {how}. Then close the steps with: "
                    "moxi rounds installed")
        else:
            waits = "; ".join(str(one.get("reason"))
                              for one in group.get("waits") or ())
            text = (f"{key[0]} {key[1]} step {key[2]} has been unchanged for {elapsed} "
                    f"minutes" + (f": {waits}." if waits else ".")
                    + f" Read it with: moxi rounds next {key[0]}")
        lead = copy or _lead(key[0], settings)
        try:
            delivery = _tell_stall(api, key, revision, lead, text, interface=interface)
        except UnfencedTest:
            raise
        except Exception as exc:  # one failed source cannot hide later due obligations
            delivery = [{"to": None, "delivery": telling.ERROR, "owner": True,
                         "why": str(exc) or type(exc).__name__, "message_id": None}]
        sent = notices.append({"event": notices.SENT, "obligation": list(key),
                               "revision": revision, "delivery": delivery},
                              env=env, now=now)
        written.append(sent)
    return written


def main() -> int:
    """Run one timer pass."""
    try:
        scan()
    except UnfencedTest:
        raise
    except Exception as exc:  # timer logs need a concise actionable failure
        print(f"round notices: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "scan", "subject"]
