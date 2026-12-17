"""Listener functions the listener tests register (stand-ins for a module's own)."""

import time

CALLS = []


def comms(event):
    CALLS.append(("comms", event.event, event.session_id, event.source))
    event.env["CHANGED"] = "by comms"
    return f"comms at {event.event}"


def cache(event):
    CALLS.append(("cache", event.event, event.env.get("CHANGED")))
    return "cache context"


def slow(event):
    time.sleep(1.0)
    return "too late"


def broken(event):
    raise RuntimeError("a bug in the listener")


def silent(event):
    return None


def not_text(event):
    return 42


BIG = ""


def big(event):
    return BIG


def after(event):
    CALLS.append(("after", event.tool, event.agent_id, event.is_error, event.point,
                  event.record_path, event.cwd))
    return f"after {event.tool}"


def deadline(event):
    """An after-tool row that answers its event's `deadline`."""
    return repr(event.deadline)


def seen(event):
    CALLS.append((event.event, event.cwd, event.text, event.origin, event.usage,
                  event.received_at))


#: What `floor` answers; a test sets it.
FLOOR = {"value": 0}
#: Set while `hang` should hold its thread.
HOLD = __import__("threading").Event()


def floor(event):
    CALLS.append(("floor", event.event))
    return FLOOR["value"]


#: What `floor_held` answers per event name, and the gate each read waits at (open when
#: set).
FLOOR_BY = {}
GATES = {}


def floor_held(event):
    CALLS.append(("floor", event.event, event.source))
    gate = GATES.get(event.event)
    if gate is not None:
        gate.wait(5.0)
    return FLOOR_BY.get(event.event, 0)


def floor_raises(event):
    raise RuntimeError("a bug in the floor")


def floor_text(event):
    return "12"


def floor_slow(event):
    time.sleep(1.0)
    return 7


def hang(event):
    HOLD.wait(5.0)
    return "too late"


def limits(event):
    CALLS.append(("codex_limits", event.kind, event.payload, event.received_at,
                  event.harness, event.session_id))


def gone_late(event):
    time.sleep(0.3)
    CALLS.append(("gone_late", event.session_id))


def hold_ms(env):
    """A prompt row's own wait: the session's `HOLD_MS`, or none."""
    value = env.get("HOLD_MS")
    return None if value is None else int(value)


def bad_wait(env):
    return "nine seconds"


def broken_wait(env):
    raise RuntimeError("a bug in the wait")


INVOCATIONS = []


def invocation(event):
    INVOCATIONS.append((event.invocation, event.child, event.end, event.reason))


def io(event):
    """An after-tool row that records the call's input, result and drop flag."""
    CALLS.append(("io", event.tool, event.tool_input, event.tool_response,
                  event.tool_io_dropped))
    return None


#: What `kept` answers: a list of text, `KeptText` and anything else, set by a test.
KEPT_ANSWER = None


def kept(event):
    """A start row whose answer the test sets in `KEPT_ANSWER`."""
    return KEPT_ANSWER
