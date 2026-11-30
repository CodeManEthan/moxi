"""One timer pass: retry lander notices, then record and tell round stalls."""

from __future__ import annotations

import sys
import time

from . import folders, leads, next_step, notices, queue_file, showing, telling
from . import settings as own
from .errors import RoundsError, UnfencedTest


def _lander_retries(*, env=None, comms=telling.LOAD) -> None:
    root = queue_file.queue_dir("placeholder", env).parent
    if not root.is_dir():
        return
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if entry.is_dir():
            telling.handover(entry.name, env=env, comms=comms)
            telling.Teller(entry.name, env=env, comms=comms, say=lambda _line: None).retry()


def _comms(comms):
    return telling.comms_api() if comms is telling.LOAD else comms


def _retry_stalls(comms) -> None:
    if comms is None:
        return
    try:
        comms.retry_told(telling.MODULE, prefix=("stall",))
        comms.retry_told(telling.MODULE, prefix=("lander-handover",))
    except UnfencedTest:
        raise
    except Exception:  # a later timer pass retries the same durable teller keys
        pass


def _tell_stall(comms, key, revision: str, lead: str | None, text: str) -> list[dict]:
    if comms is None:
        return [{"to": None, "delivery": telling.NOT_SENT, "owner": True,
                 "why": "comms is not installed"}]
    told = comms.tell(telling.MODULE, telling.SENDER, ("stall", *key, revision),
                      [lead] if lead else [], text, to_queue_owner=True, split=True,
                      retry_reserved=True,
                      fields={"round_name": key[0], "scope": key[1],
                              "step": key[2], "revision": revision})
    try:
        owner = str(comms.queue_owner() or "")
    except UnfencedTest:
        raise
    except Exception:
        owner = ""
    rows = []
    for send in told.sends:
        last = send.tries[-1] if send.tries else None
        delivery = (telling.ERROR if getattr(last, "outcome", None) == telling.ERROR
                    else {"trying": telling.OFFLINE, "refused": telling.REFUSED,
                          "unsent": telling.UNSENT}.get(send.state, send.state))
        for name in send.to:
            rows.append({"to": name, "delivery": send.deliveries.get(name, delivery),
                         "owner": bool(owner and name == owner),
                         "why": send.why or getattr(last, "why", ""),
                         "message_id": send.message_id})
    return rows or [{"to": None, "delivery": telling.NOT_SENT, "owner": True,
                     "why": told.why or "no recipient resolved"}]


def _lead(name: str, settings) -> str | None:
    found = showing.show(name, settings=settings, refresh=False)
    lead = leads.of(found.state, found.project_lead)
    return None if lead is None else str(lead["name"])


def scan(*, settings=None, env=None, comms=telling.LOAD,
         clock=time.time) -> list[dict]:
    """Run one read-only scan and return the notice events this pass appended."""
    settings = own.load() if settings is None else settings
    now = clock()
    api = _comms(comms)
    _lander_retries(env=env, comms=api)
    _retry_stalls(api)
    current: dict[tuple[str, str, str], tuple[dict, object]] = {}
    for home in folders.homes(settings)[0]:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                found = showing.show(name, settings=settings, refresh=False)
                if found.state is None:
                    continue
                data = next_step.read(name, settings=settings)
            except RoundsError:
                continue
            for group in data.get("groups") or ():
                if notices.operator_wait(group, found.state):
                    continue
                current[notices.obligation(name, group)] = (group, found.state)

    prior = notices.folded(env=env)
    written: list[dict] = []
    for key, row in prior.items():
        if row.get("cleared") is None and key not in current:
            written.append(notices.append({"event": notices.CLEARED,
                                           "obligation": list(key),
                                           "revision": row.get("revision")},
                                          env=env, now=now))

    for key, (group, _state) in current.items():
        revision = notices.revision(group)
        row = prior.get(key)
        if row is None or row.get("revision") != revision or row.get("cleared") is not None:
            row = notices.append({"event": notices.SEEN, "obligation": list(key),
                                  "revision": revision, "group": group}, env=env, now=now)
            row = {**row, "sent": None, "cleared": None}
            written.append(row)
        minutes = own.round_setting(settings, key[0].split("/", 1)[0],
                                    "stall_notice_minutes")
        if row.get("sent") is not None or notices.elapsed(str(row.get("at")), now) < minutes * 60:
            continue
        waits = "; ".join(str(one.get("reason")) for one in group.get("waits") or ())
        elapsed = max(minutes, int(notices.elapsed(str(row.get("at")), now) // 60))
        text = (f"{key[0]} {key[1]} step {key[2]} has been unchanged for {elapsed} "
                f"minutes" + (f": {waits}." if waits else ".")
                + f" Read it with: moxi rounds next {key[0]}")
        lead = _lead(key[0], settings)
        delivery = _tell_stall(api, key, revision, lead, text)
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


__all__ = ["main", "scan"]
