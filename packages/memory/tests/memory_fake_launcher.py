"""One fake launcher at interface 5 for memory's tests, reached as memory reaches the
real one: through `moxi.modules`. Tests that use it skip when the installed launcher
doesn't offer interface 5, so memory never runs against an interface it can't have."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import modules

#: The launcher interface the fake stands in for.
INTERFACE = 5


def _offers_interface() -> bool:
    try:
        found = modules.load("launcher")
    except Exception:  # noqa: BLE001 -- a launcher that can't load offers nothing
        return False
    return found.state == modules.PRESENT and INTERFACE in found.interfaces


#: Skips a test when the installed launcher doesn't offer interface 5.
needs_interface = pytest.mark.skipif(not _offers_interface(),
                                     reason="the launcher doesn't offer interface 5")


class Refused(Exception):
    """A launcher refusal: its `problem`, as the real launcher's refusals carry one."""

    def __init__(self, problem: str):
        super().__init__(problem)
        self.problem = problem


class FakeLauncher:
    """`launch_child` and `wait_report`. Each launch is recorded and gets the request id
    `launch-<n>` and its child the session id `session-<n>`; its report is `pending`
    until a test sets one with `report`. `refuse` makes the next launches raise; `end`
    makes them end at once with `reason`. It has no `alive`: a test that needs the
    launcher's answer on whether a session runs sets one."""

    Refusal = Refused

    def __init__(self):
        self.launched: list[SimpleNamespace] = []
        self.reports: dict[str, SimpleNamespace] = {}
        self.read: list[str] = []
        self.refuse: str | None = None
        self.end: str | None = None
        self.reason: str | None = None

    def launch_child(self, name, *, parent=None, text=None, cwd=None, env=None):
        if self.refuse is not None:
            raise Refused(self.refuse)
        number = len(self.launched) + 1
        request_id, session_id = f"launch-{number}", f"session-{number}"
        self.launched.append(SimpleNamespace(name=name, parent=parent, text=text, cwd=cwd,
                                             request_id=request_id, session_id=session_id))
        return SimpleNamespace(request_id=request_id, session_id=session_id,
                               invocation=f"inv-{request_id}", end=self.end,
                               reason=self.reason)

    def report(self, request_id: str, outcome: str, text: str | None = None) -> None:
        self.reports[request_id] = SimpleNamespace(outcome=outcome, text=text, reason=None,
                                                   request_id=request_id)

    def wait_report(self, request_id, *, timeout_s, env=None):
        self.read.append(request_id)
        if request_id not in {launch.request_id for launch in self.launched}:
            raise Refused(f"launch {request_id} is no child a caller launched")
        return self.reports.pop(request_id, SimpleNamespace(
            outcome="pending", text=None, reason=None, request_id=request_id))


def install(monkeypatch, fake: FakeLauncher | None) -> None:
    """Make `moxi.modules` give `fake` as the launcher at interface 5 (None: a launcher
    that is not installed)."""
    real_available, real_load = modules.available, modules.load

    def available(name):
        return fake is not None if name == "launcher" else real_available(name)

    def load(name, **kw):
        if name != "launcher":
            return real_load(name, **kw)
        if fake is None:
            return SimpleNamespace(state=modules.ABSENT, reason="launcher not installed",
                                   ok=False, api=None, interfaces=frozenset(), version="")
        return SimpleNamespace(state=modules.PRESENT, reason="", ok=True, api=fake,
                               interfaces=frozenset({1, 2, 3, 4, INTERFACE}),
                               version="fake")

    monkeypatch.setattr(modules, "available", available)
    monkeypatch.setattr(modules, "load", load)
