"""memory's registration with turns for session events (the `moxi.turns.listeners` group).

Standard library only, and it imports nothing else of memory: turns' endpoint reads this
module when it starts, and imports each function from `moxi_memory.listener` in its own
thread at the function's first ask.

Four rows, in this order:

- `start` answers each session start, resume, clear and compaction with the start line,
  which says the search exists and names this session's project.
- `lists` answers the same events with the agent's last sessions and the line kept for
  each, or, for a session with no name, the project's recent sessions. turns joins a
  module's start answers in the order its rows are declared, so the list follows the
  line.
- `prompt` answers each main-loop prompt with the prompt note when its switch covers the
  session, otherwise the short reminder (or nothing when config `reminder.enabled` is
  off, or when the session's launch goes without memory's start text, which also opens
  the note without the reminder's sentence). Its `wait_ms` option raises the session's
  prompt bound when either prompt-note switch is set at the endpoint's start.
- `fire` starts the ingest child, detached, when a main-loop turn ends and when the
  session's endpoint is ending.

memory is on turns' default start list, so installing it sets nothing. turns' start
count reads what `start` and `lists` would give from `moxi_memory.start_preview`, in its
own entry-point group.
"""

import importlib

LISTENERS = (
    (("start",), "moxi_memory.listener:start"),
    (("start",), "moxi_memory.listener:lists"),
    (("prompt",), "moxi_memory.listener:prompt",
     {"wait_ms": "moxi_memory.listeners:prompt_wait_ms"}),
    (("turn", "gone"), "moxi_memory.listener:fire"),
)

_kept_prompt_wait_ms = None


def prompt_wait_ms(env):
    """The prompt bound memory asks turns to keep for this endpoint, or None when both
    prompt-note switches are off. A config memory can't read leaves the note off."""
    global _kept_prompt_wait_ms

    try:
        settings = importlib.import_module("moxi_memory.settings")

        config = settings.read(env or None)
        if not (config["prompt_note.enabled"] or config["prompt_note.identities"]):
            _kept_prompt_wait_ms = None
        else:
            _kept_prompt_wait_ms = int(config["prompt_note.wait_ms"]) + 500
    except Exception:  # noqa: BLE001 - a config memory can't read leaves the note off
        _kept_prompt_wait_ms = None
    return _kept_prompt_wait_ms


def kept_prompt_wait_ms():
    """The bound `prompt_wait_ms` kept at this endpoint's start, or None."""
    return _kept_prompt_wait_ms


__all__ = ["LISTENERS", "kept_prompt_wait_ms", "prompt_wait_ms"]
