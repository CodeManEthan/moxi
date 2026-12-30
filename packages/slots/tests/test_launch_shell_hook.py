"""A run window's shell hook: on a recorded tmux transcript, every run-window
creation sets one `pane-died` hook selecting that slot's shell window; against a real
tmux, a slot whose run ends shows its shell window.

Skipped, with the reason, where tmux 3.2 or newer is not on PATH, for the real-tmux
test.
"""

from __future__ import annotations

import os

import pytest

from moxi_slots import launch, panes, runs, slots, tmux
from moxi_slots.model import ENDED, Slot
from moxi_slots.panes import Pane

from slots_kit import wait_for

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/launch.py",
                                 "packages/slots/src/moxi_slots/runs.py",
                                 "packages/slots/src/moxi_slots/slots.py")


def pane(session, window, index, *, home=False, run=False) -> Pane:
    return Pane(session=session, session_id="$1", attached=0, window_id=window,
                window_index=index, home=home, run=run, pane_id=f"%{window[1:]}",
                pane_index=0, dead=False, dead_status=None, pid=100, shell="/bin/bash",
                command="bash", server_pid=900, server_start=1000)


def shell_hooks(args) -> list[tuple[str, str]]:
    """The (window, command) of every shell hook in one recorded tmux call."""
    found = []
    for at, arg in enumerate(args):
        if arg == launch.SHELL_HOOK:
            found.append((args[at - 1], args[at + 1]))
    return found


def recorded(monkeypatch, out="@9 %9 178"):
    calls = []

    def call(*args, **kw):
        calls.append(args)
        return tmux.Result(tuple(args), 0, out, "")

    def attempt(*args, **kw):
        calls.append(args)
        return tmux.Result(tuple(args), 0, out, "")

    monkeypatch.setattr(tmux, "call", call)
    monkeypatch.setattr(tmux, "attempt", attempt)
    return calls


def test_new_window_installs_one_shell_hook_for_that_slot(monkeypatch):
    calls = recorded(monkeypatch)
    seen = [pane("slot-1", "@1", 0, home=True), pane("slot-2", "@8", 0, home=True)]
    window, pane_id, pid = launch._new_window(1, seen, "script", "path", "agent", "tok")
    assert (window, pane_id, pid) == ("@9", "%9", 178)
    assert len(calls) == 1
    assert shell_hooks(calls[0]) == [("=slot-1:1", "select-window -t '@1'")]
    assert launch.SHELL_HOOK not in (launch.HOOK, runs.HOOK)
    assert calls[0].count(runs.HOOK) == 1


def test_respawn_installs_one_shell_hook_for_that_slot(monkeypatch):
    calls = recorded(monkeypatch, out="179\n")
    found = Slot(number=2, name=None, state=ENDED, hold=None, launchable=True,
                 idle=True, attached=0, label="agent", pane_id="%8", window_id="@8",
                 pane_pid=None, current_command=None, dead_status=0, last=None,
                 created=1.0)
    seen = [pane("slot-1", "@1", 0, home=True), pane("slot-2", "@7", 0, home=True),
            pane("slot-2", "@8", 1, run=True)]
    assert launch._respawn(2, found, "script", "path", "agent", "tok", seen) == 179
    assert len(calls) == 1 and calls[0][0] == "respawn-pane"
    assert shell_hooks(calls[0]) == [("@8", "select-window -t '@7'")]


def test_the_shell_target_is_quoted_as_one_tmux_word():
    args = launch.shell_hook_args("@2", "x'; kill-server; #")
    assert args == ["set-hook", "-w", "-t", "@2", launch.SHELL_HOOK,
                    "select-window -t 'x'\"'\"'; kill-server; #'"]
    assert launch._shell_target(3, []) == "=slot-3:^"
    assert launch.shell_hook_args("@2", "=slot-3:^")[-1] == \
        "select-window -t '=slot-3:^'"


def test_a_window_id_needing_quoting_stays_one_target(monkeypatch):
    calls = recorded(monkeypatch)
    odd = "@1'; kill-server; '"
    seen = [pane("slot-1", odd, 0, home=True)]
    launch._new_window(1, seen, "script", "path", "agent", "tok")
    assert shell_hooks(calls[0]) == [("=slot-1:1", "select-window -t "
                                      + runs.tmux_quoted(odd))]
    assert "'\"'\"'" in shell_hooks(calls[0])[0][1]


def test_creating_a_run_again_sets_the_same_one_hook_not_another(monkeypatch):
    calls = recorded(monkeypatch)
    seen = [pane("slot-1", "@1", 0, home=True)]
    for _ in range(2):
        launch._new_window(1, seen, "script", "path", "agent", "tok")
    assert len(calls) == 2
    for call in calls:
        assert shell_hooks(call) == [("=slot-1:1", "select-window -t '@1'")]
        assert list(call).count(launch.SHELL_HOOK) == 1


def test_shell_window_creation_is_unchanged(monkeypatch):
    calls = recorded(monkeypatch)
    slots.make_session(4)
    home = os.environ.get("HOME") or os.path.expanduser("~")
    assert calls == [("new-session", "-d", "-E", "-s", "slot-4", "-c", home,
                      ";", "set-option", "-t", "=slot-4:", "destroy-unattached", "off",
                      ";", "set-option", "-w", "-t", "=slot-4:", "@moxi_slot_home", "on",
                      ";", "set-option", "-w", "-t", "=slot-4:", "remain-on-exit", "on")]
    assert not any("set-hook" in call or launch.SHELL_HOOK in call for call in calls)


def active_window(number: int) -> str | None:
    out = tmux.call("list-windows", "-t", f"=slot-{number}", "-F",
                    "#{window_id} #{window_active}").out
    return next((line.split()[0] for line in out.splitlines()
                 if line.split()[1:] == ["1"]), None)


def home_window(number: int) -> str:
    return next(p.window_id for p in panes.read()
                if p.session == f"slot-{number}" and p.home)


def test_a_slot_whose_run_ends_shows_its_shell_window(server, tmp_path):
    base = {"PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
    slots.create(count=2)
    homes = {number: home_window(number) for number in (1, 2)}
    placed = launch.start(1, ["sh", "-c", "sleep 0.2; exit 0"], env=base,
                          cwd=str(tmp_path), label="agent")
    assert placed.window_id != homes[1]
    wait_for(lambda: active_window(1) == homes[1], what="slot 1's shell window")
    assert active_window(2) == homes[2]
    hooks = tmux.call("show-hooks", "-w", "-t", placed.window_id).out
    assert hooks.count(launch.SHELL_HOOK) == 1
    again = launch.respawn(1, ["sh", "-c", "sleep 0.2; exit 0"], env=base,
                           cwd=str(tmp_path), label="agent")
    assert again.window_id == placed.window_id
    wait_for(lambda: active_window(1) == homes[1], what="slot 1's shell window again")
    hooks = tmux.call("show-hooks", "-w", "-t", placed.window_id).out
    assert hooks.count(launch.SHELL_HOOK) == 1
