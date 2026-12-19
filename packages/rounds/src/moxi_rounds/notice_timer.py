"""One timer pass: close the install steps this environment carries, retry lander
notices and Landed lines, start the stages the self-start finds ready, then, while
`notices.tell_stalls` is true, record and tell round stalls.

A stall is told to the queue owner with the round's lead as a named copy. Where comms
offers the heads-up (`telling.HEADS_UP_INTERFACE`), the tell passes the stall's subject,
`<round> <stage> <step> ready, not started` (`subject`), so comms sends one heads-up
when the lead's copy is held because its session is cold, or no session holds it.
"""

from __future__ import annotations

import sys
import time

from . import (checking, folders, landed, leads, next_step, notices, queue_file, showing,
               starting, telling, write)
from . import settings as own
from .errors import RoundsError, UnfencedTest


def _lander_retries(*, env=None, comms=telling.LOAD, settings=None) -> None:
    root = queue_file.queue_dir("placeholder", env).parent
    if not root.is_dir():
        return
    loaded = own.load() if settings is None else settings
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if entry.is_dir():
            telling.handover(entry.name, env=env, comms=comms)
            _retry_repo(entry.name, env=env, comms=comms, settings=loaded)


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
    notices, start the stages the self-start finds ready, then record the round
    stalls and tell the due ones; return the notice events this pass appended. While
    `notices.tell_stalls` is false it reads no round for stalls and records none.
    `comms` is comms' API at `interface` (None for none), `LOAD` to load it."""
    settings = own.load() if settings is None else settings
    now = clock()
    _close_installed(settings=settings)
    api, interface = _comms(comms, interface)
    _lander_retries(env=env, comms=api, settings=settings)
    written = _retry_stalls(api, env=env, now=now)
    _start_ready(settings=settings, env=env, comms=api)
    if not settings["notices.tell_stalls"]:
        return written
    current: dict[tuple[str, str, str], tuple[dict, object, object]] = {}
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
                current[notices.obligation(name, group)] = (
                    group, found.state, seen.get(group.get("stage")))

    prior = notices.folded(env=env)
    for key, row in prior.items():
        if row.get("cleared") is None and key not in current:
            written.append(notices.append({"event": notices.CLEARED,
                                           "obligation": list(key),
                                           "revision": row.get("revision")},
                                          env=env, now=now))

    for key, (group, state, seen) in current.items():
        minutes = own.round_setting(settings, key[0].split("/", 1)[0],
                                    "stall_notice_minutes")
        revision = notices.revision(group, state, name=key[0], seen=seen, env=env)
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
        waits = "; ".join(str(one.get("reason")) for one in group.get("waits") or ())
        elapsed = max(minutes, int(notices.elapsed(str(row.get("at")), now) // 60))
        text = (f"{key[0]} {key[1]} step {key[2]} has been unchanged for {elapsed} "
                f"minutes" + (f": {waits}." if waits else ".")
                + f" Read it with: moxi rounds next {key[0]}")
        lead = _lead(key[0], settings)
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
