"""The ONE rendering of the roster, in a module that pulls nothing behind it.

The `agents` verb and the session-start snapshot call the same function, so the injected
snapshot is the verb's output verbatim by construction rather than by a second rendering
kept in sync.

**Why it lives here rather than in `cli`.** If `adapters/shim_roster` imported it from
`cli`, then `cli`, and everything `cli` imports (the card reader among them), would sit
inside an adapter's import closure. Here, `cli` is a leaf -- nothing in the package
imports it -- and a shared renderer is substrate both surfaces use, while a CLI is not
something an adapter should have to import at all. Pinned by
`tests/test_cards.py::test_only_the_cli_imports_the_card_reader`.
"""

from __future__ import annotations

import time

#: The empty roster: no binding anyone can message.
NO_BINDINGS = "no live bindings — nothing is addressable right now."

#: The kind a reserved name has in the `agents` answer's `standing` list.
SEND_ONLY = "send-only"

#: A send-only name nothing holds: one an older comms kept.
UNOWNED_ROW = "send-only, nothing holds it (kept from an older comms)"
#: A send-only name a program registered (`moxi comms send-only add`).
REGISTERED_ROW = "send-only, registered"

#: What `--seats` adds to the row of a binding whose adapter told the daemon its session
#: takes no message mid-turn (`takes_steer` false): mail sent `--interrupt` waits for
#: idle there like any other.
IDLE_INTERRUPT = "interrupt delivers at idle"

#: What a row adds when its binding told who may steer it and that isn't nobody's
#: setting: `steered by <value>`, and on `--seats` the lead where it counts.
STEERED_BY = "steered by {value}"

#: What a binding's row adds when its name is a seat's and its bind showed no launch of
#: that seat (`name_holders.SeatMark`): formatted with the seat and the reason.
SEAT_MARK = "not launched as seat {seat}: {reason}"

#: The `--seats` waiting block's header: what one of its rows means.
WAITING_HEADER = ("waiting (queued for each name until its next session start, /clear, "
                  "compaction, or a turn of its own on a warm cache):")


def render_agents(info, *, seats: bool = False, now: float | None = None) -> str:
    """The ONE rendering of the roster: the `agents` verb and the launch snapshot
    (`moxi-comms-shim-roster`) both call this, so the injected snapshot is the verb's
    output verbatim by construction — one rendering exists and cannot drift from
    what an agent sees when it re-runs the verb.

    The default view is the names an agent can message, one row each (a binding with a
    `seat_mark` says why its seat's name is bound with no launch of it), then one row for
    each send-only name (`standing` entries of kind `send-only`): its holder sends
    under it and nobody mails it, and the row says which module holds it, or that a
    program registered it, or that nothing holds it. `seats=True` (the
    `--seats` flag, the operator's view) lists the same rows, then the mail waiting for
    each name (`waiting`) and the unanswered rows. A binding whose adapter told a
    setting of who may steer it (`steering_told`, a `steered_by` that isn't null) says
    `steered by <value>`; on `--seats`, `director` names the lead where one counts
    (`steered by director (planner)`). On `--seats` a binding that told its session takes
    no message mid-turn (`takes_steer` false) also says `interrupt delivers at idle`. A
    row from an adapter that told neither reads as it always has. The snapshot never
    asks for `--seats`. `now` (default: the wall clock) ages the waiting rows.
    """
    rows = info["bindings"]
    lines = [] if rows else [NO_BINDINGS]
    for b in rows:
        row = f"{b['qualified']:<24} {b['tier']:<10} adapter {b['adapter']}"
        mark = b.get("seat_mark")
        if isinstance(mark, dict) and mark.get("seat") and mark.get("reason"):
            row += ", " + SEAT_MARK.format(seat=mark["seat"], reason=mark["reason"])
        steered_by = b.get("steered_by") if b.get("steering_told") is True else None
        if isinstance(steered_by, str) and steered_by:
            row += ", " + STEERED_BY.format(value=steered_by)
            lead = b.get("lead")
            if seats and steered_by == "director" and isinstance(lead, str) and lead:
                row += f" ({lead})"
        if seats and b.get("takes_steer") is False:
            row += f", {IDLE_INTERRUPT}"
        lines.append(row)
    standing = info.get("standing")
    for s in standing if isinstance(standing, list) else ():
        if isinstance(s, dict) and s.get("kind") == SEND_ONLY:
            module = s.get("module")
            what = (REGISTERED_ROW if s.get("holder") == "program" else
                    f"send-only, reserved for {module}" if module else UNOWNED_ROW)
            lines.append(f"{s['qualified']:<24} {what}")
    if not seats:
        return "\n".join(lines)
    now = time.time() if now is None else now
    # One queue, one block: a row is the count waiting for the name, for whatever
    # reason (offline, cold, or flagged `--held`; none is stored), and the oldest's wait.
    if info["waiting"]:
        lines.append("")
        lines.append(WAITING_HEADER)
        for name, row in sorted(info["waiting"].items()):
            lines.append(f"  {name:<24} {row['count']} message(s), oldest waiting "
                         f"{waited(now - row['oldest'])}")
    # Ignored reminders: recorded where the owed party sees them, with no timer.
    for row in info["unanswered"]:
        lines.append(f"unanswered: {row['owing']} owes {row['author']} msg "
                     f"{row['message_id']}, {waited(row['for'])}")
    return "\n".join(lines)


def waited(seconds: float) -> str:
    """`42m`, `5h 12m`, `2d 3h`: how long the oldest waiting message has waited."""
    minutes = int(max(0.0, seconds) // 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"
