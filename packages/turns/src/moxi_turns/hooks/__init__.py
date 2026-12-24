"""What turns' hook commands share: the JSON in, the answer out, and the time limit.

A harness starts a hook command for one event, hands it JSON on stdin and reads its
stdout. This package reads that JSON and tolerates garbage in it, renders the
`additionalContext` envelope, writes it once and flushes, never raises, and bounds how
long the whole thing may take. It is turns' internal code: it is not in the announcement's
`API`, so no other module imports it.

The ping that asks a host (`codex_hooks`) runs its hook through `run`. The ping that judges
a call itself (`guards_ping`), a host's answer in Claude Code's form and the start text of
Muse's own window use `read_event` and `envelope` alone, with no time limit from here.

Five public names in two modules:

    moxi_turns.hooks.wire   read_event, envelope
    moxi_turns.hooks.run    guard, emit, run

- `read_event(stream=None, *, on_error=None)`: the harness's JSON as a dict, `{}` on every
  failure.
- `envelope(event, text)`: the `additionalContext` line, without a newline.
- `guard(body, *args, on_error=None, seconds=None, default=None, where="body")`: the value
  of `body(*args)` under an optional deadline, or `default` if it raised or the wall fired.
- `emit(line, out=None)`: one write of the line and its newline, then one flush.
- `run(event, body, *, stream, out, seconds, render, on_error, on_emitted)`: the whole
  hook, once: read, compose, render, emit, then `on_emitted`. Returns 0 on every path.

A `body` returns a `str` for "emit this" or `None` for silence. A body that decides its
payload must not be printed raises, and `run` prints nothing and returns 0.

Two rules shape the rest:

    The kit never swallows a failure silently. Every failure it absorbs is reported to
    the caller's `on_error(exc, *, where)` before it returns a degraded value, `where`
    being one of read, body, render, emit, deadline and emitted. What the report says to
    a human is the caller's. A broken `on_error` cannot break exit 0.

    The kit never selects a process exit code. `guard` makes a callable unable to
    raise; `run` returns 0 because it owns the whole hook; a command with its own
    exit-code contract composes `guard` and keeps its own `main`.

The deadline, and what it does not cover. `seconds` arms one wall with `signal.setitimer`,
which binds the main thread on POSIX only; without `seconds` there is none. Where `guard`
can't arm it (off the main thread, on a platform with no `SIGALRM`, or for a zero or
negative `seconds`, on which `setitimer` would disarm), it runs the body without one and
says so through `on_error` with `where="deadline"`, rather than pretending to hold a bound
it does not hold. `run` does the same, but says nothing on a platform with no `SIGALRM`.
Only the guard that armed a wall absorbs it: a deadline arriving in a frame that armed
nothing is re-raised untouched until it reaches its owner, so an inner `guard` around one
blocking call cannot eat the hook's bound.

The one thing the kit cannot keep off stderr. When the harness closes the read end of
the pipe early, `emit` raises `BrokenPipeError`, `run` absorbs it and exits 0, and
CPython then prints `Exception ignored while flushing sys.stdout: BrokenPipeError` on
stderr as the interpreter shuts down. A caller that needs a silent stderr closes or
redirects its own `sys.stdout` before the interpreter does.

The nine laws, each with a live gauge in turns' `tests/hooks/test_hooks_law.py`:

    1. Stateless: the timeout and the renderer arrive as arguments.
    2. Env-free: no module reads the environment or computes a default path.
    3. Standard library only: the package imports `json`, `sys` and `signal` and its
       own two modules, and nothing of Moxi's, the core and the rest of turns included.
       It opens no connection, starts no process and reads no file.
    4. Nothing imported eagerly: importing the package loads neither module, so a hook
       that needs `wire` alone doesn't load `run`.
    5. A hard per-hook time bound, when `seconds` is passed: the body is abandoned and
       nothing is written to stdout.
    6. The hook path cannot raise, and the kit never selects an exit code.
    7. Compose, then emit, once.
    8. stdout carries the payload or nothing; the kit writes no diagnostic itself.
    9. No module's words: the kit authors no string a reader sees, and holds no table of
       events.
"""

from __future__ import annotations
