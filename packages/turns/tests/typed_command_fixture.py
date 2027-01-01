"""An installed command used by the Claude endpoint tests."""

from threading import Event

DESCRIPTION = "Read back a typed command"
ARGUMENT_HINT = "WORDS"

entered = Event()
release = Event()
calls = []


def echo(call):
    from moxi_turns.typed_commands import Result

    calls.append(call)
    return Result(f"Typed {call.args}", ("A separate model note.",))


def broken(call):
    raise RuntimeError("fixture handler raised")


def held(call):
    entered.set()
    if not release.wait(5):
        raise TimeoutError("the test did not release its handler")
    return echo(call)
