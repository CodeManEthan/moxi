"""Commands installed modules offer at a Claude Code terminal."""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from itertools import count
from typing import cast

from moxi import modules

GROUP = "moxi.turns.typed_commands"
WAIT_S = 20.0
POLL_WAIT_S = 0.5

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Call:
    """The argument text and the session in which the command was typed."""

    args: str
    session_id: str
    pid: int
    started_at: float
    cwd: str
    env: Mapping[str, str]


@dataclass(frozen=True)
class Result:
    """The person's text and separate context for the model."""

    text: str
    context: tuple[str, ...] = ()


@dataclass(frozen=True)
class Command:
    description: str
    argument_hint: str
    run: Callable[[Call], Result]


def load() -> dict[str, Command]:
    """Read each installed command once and omit all declarations of a duplicate."""
    entries = modules.extensions(GROUP)
    counts = Counter(entry.name.lower() for entry in entries)
    for name, total in counts.items():
        if total > 1:
            log.warning("omitting /%s: more than one entry declares it", name)
    found = {}
    for entry in entries:
        name = entry.name.lower()
        if counts[name] > 1:
            continue
        module, _, attr = entry.target.partition(":")
        try:
            handler = entry.load()
            source = sys.modules[module.strip()]
            description = getattr(source, "DESCRIPTION", None)
            argument_hint = getattr(source, "ARGUMENT_HINT", None)
            if not (attr.strip() and callable(handler) and isinstance(description, str)
                    and description.strip() and isinstance(argument_hint, str)):
                raise ValueError("expected a callable, DESCRIPTION and ARGUMENT_HINT")
        except (modules.ExtensionError, ValueError) as exc:
            log.warning("omitting /%s from %s: %s", entry.name, entry.distribution, exc)
            continue
        found[name] = Command(description, argument_hint, cast(Callable[[Call], Result], handler))
    return found


@dataclass
class _Task:
    deadline: float
    done: threading.Event = field(default_factory=threading.Event)
    result: Result | None = None


class Runs:
    """Run each handler on its own thread and hold its answer for the runner to collect."""

    def __init__(self, commands: dict[str, Command]):
        self.commands = commands
        self._ids = count(1)
        self._lock = threading.Lock()
        self._tasks: dict[int, _Task] = {}

    def start(self, name: str, call: Call) -> int:
        run = self.commands[name].run
        with self._lock:
            now = time.monotonic()
            self._tasks = {key: task for key, task in self._tasks.items() if now < task.deadline}
            request = next(self._ids)
            task = self._tasks[request] = _Task(now + WAIT_S)

        def answer() -> None:
            try:
                result = run(call)
                if not (isinstance(result, Result) and isinstance(result.text, str)
                        and isinstance(result.context, tuple)
                        and all(isinstance(text, str) for text in result.context)):
                    raise TypeError("expected a Result with text and a tuple of context strings")
                task.result = result
            except Exception as exc:  # noqa: BLE001 -- an extension failure belongs to its command
                log.warning("/%s failed: %s", name, exc)
            finally:
                task.done.set()

        threading.Thread(target=answer, daemon=True, name=f"turns-typed-{request}").start()
        return request

    def poll(self, request: int) -> dict:
        with self._lock:
            task = self._tasks.get(request)
        if task is None:
            return {"error": "unknown or expired command"}
        time_left_s = task.deadline - time.monotonic()
        task.done.wait(max(0.0, min(time_left_s, POLL_WAIT_S)))
        with self._lock:
            if time.monotonic() >= task.deadline:
                self._tasks.pop(request, None)
                return {"error": "command expired"}
            if not task.done.is_set():
                return {"pending": True}
            if self._tasks.pop(request, None) is None:
                return {"error": "unknown or expired command"}
        if task.result is None:
            return {"error": "command failed"}
        return {"text": task.result.text, "context": list(task.result.context)}
