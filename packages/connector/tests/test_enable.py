"""`moxi connector enable` leaves a server that answers: one that answers is left alone,
one that is stopped or hangs is started again once, one whose unit runs is given time to
start, and a restart that fails ends in 1 with what it said and the doctor."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi import ipc
from moxi_connector import checks, cli
from moxi_connector import origin as origins


@pytest.fixture
def applied(monkeypatch):
    import moxi.config

    def apply_units(module, key, **kw):
        print(f"{module}: applying units for {key}")
        return []

    monkeypatch.setattr(moxi.config, "apply_units", apply_units)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(cli, "ENABLE_WAIT", 0.3)
    monkeypatch.setattr(cli, "RESTART_WAIT", 0.3)
    monkeypatch.setattr(cli, "STARTING_WAIT", 0.6)
    monkeypatch.setattr(cli, "ASK_EVERY", 0.01)
    monkeypatch.setattr(origins, "tunnel_address", lambda: None)


class World:
    """The server as the control socket shows it, and the restarts asked of the core."""

    def __init__(self, monkeypatch, state: str, *, after: str = "answers",
                 lines: tuple[str, ...] = ("connector/server: restarted",), ok: bool = True,
                 unit: str | None = None):
        self.state = state
        self.after = after
        self.restarts: list[tuple] = []
        self.asked = 0
        from moxi import units

        def ask(method, params=None, *, wait=None):
            self.asked += 1
            if self.state == "answers":
                return {"pid": 4321}
            if self.state == "stopped":
                raise ipc.NotServing("nobody listens")
            raise ipc.IpcError("no answer in time")

        def restart(module, names, **kw):
            self.restarts.append((module, list(names)))
            self.state = self.after
            return [SimpleNamespace(module=module, name="server", act="restart", ok=ok,
                                    lines=lines)]

        monkeypatch.setattr(checks, "ask", ask)
        monkeypatch.setattr(units, "restart", restart)
        unit_state(monkeypatch, unit or ("active" if state == "hangs" else "inactive"))


def unit_state(monkeypatch, state: str | None, *, read=None) -> None:
    """The server's unit as `moxi.units.status` reads it: `state` for its daemon row, or a
    read that raises when `state` is None. `read` is called at each read."""
    from moxi import units

    def status(modules=None, **kw):
        if read is not None:
            read()
        if state is None:
            raise OSError("Cannot connect to CIM server. Access denied")
        return [SimpleNamespace(module="connector", name="server", kind="daemon",
                                state=state),
                SimpleNamespace(module="connector", name="server", kind="socket",
                                state="active")]

    monkeypatch.setattr(units, "status", status)


def enabled() -> bool:
    from moxi_connector import settings

    return settings.enabled()


def test_a_server_that_answers_is_never_restarted(config_file, applied, monkeypatch, capsys):
    config_file("enabled = true\n")
    world = World(monkeypatch, "answers")
    assert cli.main(["enable"]) == 0
    assert world.restarts == []
    out = capsys.readouterr().out
    assert cli.STARTED_AGAIN not in out
    assert out.splitlines()[:2] == ["connector: applying units for enabled",
                                    "The connector is on."]


@pytest.mark.parametrize("state", ["stopped", "hangs"])
def test_a_server_stopped_or_hung_is_started_again_once(config_file, applied, monkeypatch,
                                                        capsys, state):
    config_file("enabled = true\n")
    world = World(monkeypatch, state)
    assert cli.main(["enable"]) == 0
    assert world.restarts == [("connector", ["server"])]
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [cli.STARTED_AGAIN, "connector: applying units for enabled",
                       "The connector is on."]


def test_with_the_switch_off_before_it_turns_it_on_and_starts_the_server(
        config_file, applied, monkeypatch, capsys):
    config_file("")
    world = World(monkeypatch, "stopped")
    assert not enabled()
    assert cli.main(["enable"]) == 0
    assert enabled() and world.restarts == [("connector", ["server"])]
    assert capsys.readouterr().out.splitlines()[0] == cli.STARTED_AGAIN


@pytest.mark.parametrize(("ok", "lines"), [
    (False, ("connector/server: no supervisor on this system; nothing to restart",)),
    (True, ("connector/server: restarted",))])
def test_a_restart_that_fails_ends_in_1_with_its_words_and_the_doctor(
        config_file, applied, monkeypatch, capsys, ok, lines):
    config_file("enabled = true\n")
    world = World(monkeypatch, "stopped", after="stopped", lines=lines, ok=ok)
    assert cli.main(["enable"]) == 1
    assert world.restarts == [("connector", ["server"])]
    got = capsys.readouterr()
    assert cli.STARTED_AGAIN not in got.out and "The connector is on." not in got.out
    assert got.err.splitlines() == [*lines, cli.STILL_DOWN, "  fix: moxi doctor connector"]
    assert enabled()


def test_a_restart_that_raises_ends_in_1(config_file, applied, monkeypatch, capsys):
    from moxi import units

    config_file("enabled = true\n")
    World(monkeypatch, "stopped")

    def restart(module, names, **kw):
        raise RuntimeError("the core lock is gone")

    monkeypatch.setattr(units, "restart", restart)
    assert cli.main(["enable"]) == 1
    err = capsys.readouterr().err.splitlines()
    assert err == ["connector/server: the restart failed: the core lock is gone",
                   cli.STILL_DOWN, "  fix: moxi doctor connector"]


def test_the_doctor_names_enable_as_the_fix_of_a_server_down(monkeypatch):
    def ask(method, params=None, *, wait=None):
        raise ipc.NotServing("nobody listens")

    monkeypatch.setattr(checks, "ask", ask)
    row = checks.health()
    assert (row.state, row.fix) == ("fail", "moxi connector enable")


# -- a server still starting, with the clock and the unit's state stood in for ----------------

class Slow:
    """A server that starts answering `first` seconds after `enable` set the switch (None:
    never), and `again` seconds after a restart (None: never). The clock moves only when
    `enable` sleeps between asks."""

    def __init__(self, monkeypatch, *, first: float | None, again: float | None = 1.0,
                 unit: str | None = "active"):
        from moxi import units

        monkeypatch.setattr(cli, "ENABLE_WAIT", 5.0)
        monkeypatch.setattr(cli, "STARTING_WAIT", 30.0)
        monkeypatch.setattr(cli, "RESTART_WAIT", 30.0)
        monkeypatch.setattr(cli, "ASK_EVERY", 0.1)
        self.now = 0.0
        self.answer_from = first
        self.again = again
        self.restarts: list[float] = []
        self.reads: list[float] = []
        #: When set, the server answers the second ask made at or after this time, the
        #: first being the last of a wait that ends there.
        self.late: float | None = None
        self.late_asks = 0
        monkeypatch.setattr(cli, "_now", lambda: self.now)
        monkeypatch.setattr(cli, "_sleep", self.sleep)

        def ask(method, params=None, *, wait=None):
            if self.late is not None and self.now >= self.late:
                self.late_asks += 1
                if self.late_asks == 2:
                    self.answer_from = self.now
            if self.answer_from is not None and self.now >= self.answer_from:
                return {"pid": 4321}
            raise ipc.NotServing("nobody listens")

        def restart(module, names, **kw):
            self.restarts.append(self.now)
            self.answer_from = None if again is None else self.now + again
            return [SimpleNamespace(module=module, name="server", act="restart", ok=True,
                                    lines=("connector/server: restarted",))]

        monkeypatch.setattr(checks, "ask", ask)
        monkeypatch.setattr(units, "restart", restart)
        unit_state(monkeypatch, unit, read=lambda: self.reads.append(self.now))

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_a_running_unit_that_answers_after_12_s_is_left_alone(config_file, applied,
                                                               monkeypatch, capsys):
    config_file("")
    slow = Slow(monkeypatch, first=12.0)
    assert cli.main(["enable"]) == 0
    assert slow.restarts == []
    assert len(slow.reads) == 1 and 5.0 <= slow.reads[0] < 5.2
    assert 12.0 <= slow.now < 12.2
    got = capsys.readouterr()
    assert cli.STARTED_AGAIN not in got.out and "The connector is on." in got.out
    assert got.err.splitlines() == [cli.STILL_STARTING]


def test_a_stopped_unit_is_started_again_after_5_s(config_file, applied, monkeypatch,
                                                    capsys):
    config_file("")
    slow = Slow(monkeypatch, first=None, unit="inactive")
    assert cli.main(["enable"]) == 0
    assert len(slow.restarts) == 1 and 5.0 <= slow.restarts[0] < 5.2
    got = capsys.readouterr()
    assert got.out.splitlines()[0] == cli.STARTED_AGAIN
    assert cli.STILL_STARTING not in got.err


def test_a_running_unit_that_never_answers_is_started_again_once_after_30_s(
        config_file, applied, monkeypatch, capsys):
    config_file("")
    slow = Slow(monkeypatch, first=None, again=None)
    assert cli.main(["enable"]) == 1
    assert len(slow.restarts) == 1 and 30.0 <= slow.restarts[0] < 30.2
    assert 60.0 <= slow.now < 60.4
    got = capsys.readouterr()
    assert got.err.splitlines() == [cli.STILL_STARTING, "connector/server: restarted",
                                    cli.STILL_DOWN, "  fix: moxi doctor connector"]


def test_a_unit_whose_state_cant_be_read_is_taken_as_running(config_file, applied,
                                                             monkeypatch, capsys):
    config_file("")
    slow = Slow(monkeypatch, first=12.0, unit=None)
    assert cli.main(["enable"]) == 0
    assert slow.restarts == []
    assert capsys.readouterr().err.splitlines() == [cli.STILL_STARTING]


@pytest.mark.parametrize("unit", ["inactive", "active"])
def test_a_server_that_answers_just_before_the_restart_is_left_alone(
        config_file, applied, monkeypatch, capsys, unit):
    config_file("")
    slow = Slow(monkeypatch, first=None, unit=unit)
    if unit == "inactive":
        # It begins to answer while its unit is read, after the last of the first asks.
        unit_state(monkeypatch, unit, read=lambda: setattr(slow, "answer_from", slow.now))
    else:
        # It begins to answer after the last ask of the 30 s, before the restart.
        slow.late = 30.0
    assert cli.main(["enable"]) == 0
    assert slow.restarts == []
    assert cli.STARTED_AGAIN not in capsys.readouterr().out


def test_a_restarted_server_that_answers_after_20_s_ends_in_0(config_file, applied,
                                                              monkeypatch, capsys):
    config_file("")
    slow = Slow(monkeypatch, first=None, again=20.0, unit="inactive")
    assert cli.main(["enable"]) == 0
    assert len(slow.restarts) == 1
    assert 25.0 <= slow.now < 25.4
    got = capsys.readouterr()
    assert got.out.splitlines()[0] == cli.STARTED_AGAIN
    assert cli.STILL_DOWN not in got.err
