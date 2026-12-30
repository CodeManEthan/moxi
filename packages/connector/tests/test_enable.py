"""`moxi connector enable` leaves a server that answers: one that answers is left alone,
one that is stopped or hangs is started again once, and a restart that fails ends in 1
with what it said and the doctor."""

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
    monkeypatch.setattr(cli, "ASK_EVERY", 0.01)
    monkeypatch.setattr(origins, "tunnel_address", lambda: None)


class World:
    """The server as the control socket shows it, and the restarts asked of the core."""

    def __init__(self, monkeypatch, state: str, *, after: str = "answers",
                 lines: tuple[str, ...] = ("connector/server: restarted",), ok: bool = True):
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
