"""Drive the timer without putting the host under memory pressure."""

from collections import Counter
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import pytest
from moxi import files, units

from moxi_launcher import cli, doctor, settings, watch
from moxi_launcher import memory_warning as warning
from moxi_launcher.memory_read import Holder, Holders, MachineMemory, ProcessMemory
from moxi_launcher.watch import Comms
from test_memory_rules import december, november


class Clock:
    at = 0.0
    cpu_s = 0.0

    def sleep(self, seconds):
        self.at += seconds

    def injected(self):
        return warning.Clock(lambda: self.at, lambda: self.at, self.sleep, lambda: self.cpu_s)


class Teller:
    def __init__(self, deliveries=(), *, owner=""):
        self.deliveries = dict(deliveries)
        self.owner = owner
        self.posts = {}
        self.calls = []

    def tell(self, module, sender, key, to, body, **kwargs):
        assert (module, sender) == ("launcher", "console")
        self.calls.append(key)
        self.posts.setdefault(key, (to, body, kwargs))
        delivery = self.deliveries.get(to, "live")
        send = SimpleNamespace(state="sent", deliveries={to: delivery})
        return SimpleNamespace(sends=(send,), already_told=False, state="sent")

    def tell_operator(self, module, sender, key, body, ring_line, *, ring):
        self.posts[key] = ("operator", body, {"ring": ring})
        return SimpleNamespace(told=SimpleNamespace(already_told=False, state="sent"))

    def queue_owner(self):
        return self.owner


@pytest.fixture
def record_path(tmp_path, monkeypatch):
    path = tmp_path / warning.FILE
    monkeypatch.setattr(warning, "record_path", lambda: path)
    return path


def machine(available, *, critical=False):
    return MachineMemory(total_mib=31 * 1024, available_mib=available * 1024,
                         critical=critical)


def holder(key, name, gib, **kwargs):
    return Holder(key=key, name=name, held_mib=gib * 1024, **kwargs)


def never(*args):
    pytest.fail("the switched-off or locked pass did work")


def run(clock, memory, holders, teller=None, names=("receiver",)):
    warning.run(current={"memory_warning.enabled": True, "memory_warning.to": names},
                clock=clock.injected(), read_memory=memory, read_holders=holders,
                read_comms=lambda: None if teller is None else Comms(teller, 7))


def test_switched_off_does_not_touch_the_record_or_read_anything(monkeypatch):
    current = settings.unchecked()
    assert units.switched_timers("launcher", "memory_warning.enabled") == ["memory"]
    assert current["memory_warning.enabled"] is False
    assert current["memory_warning.low_percent"] == 10
    assert current["memory_warning.to"] == []
    monkeypatch.setattr(warning, "record_path", never)
    warning.run(read_memory=never, read_holders=never, read_comms=never)


def test_memory_command_reads_the_saved_warning(record_path, capsys):
    assert cli.main(["memory"]) == 0
    assert "No memory reading has been saved." in capsys.readouterr().out
    assert not record_path.exists()

    run(Clock(), lambda: machine(2), lambda memory: None)
    before = record_path.read_bytes()
    assert cli.main(["memory"]) == 0
    output = capsys.readouterr().out
    assert "2.0 GB of 31.0 GB available" in output
    assert "Last shortage update:" in output
    assert "This computer is running out of memory" in output
    assert record_path.read_bytes() == before


def test_memory_command_reports_an_unreadable_record(record_path, capsys):
    record_path.write_text("{", encoding="utf-8")
    assert cli.main(["memory"]) == 1
    assert "could not read the saved memory record" in capsys.readouterr().err


def test_doctor_warns_that_an_enabled_warning_without_comms_stays_local(monkeypatch):
    assert doctor.memory_warning_row() is None
    monkeypatch.setattr(settings, "unchecked", lambda: {"memory_warning.enabled": True})
    monkeypatch.setattr(watch, "comms_of", lambda: None)
    row = doctor.memory_warning_row()
    assert (row.name, row.state) == ("memory.warning", "warn")
    assert "Nobody will hear memory warnings" in row.problem
    assert row.problem == "Nobody will hear memory warnings because comms is unavailable"
    assert "moxi launcher memory" in row.detail
    assert row.fix_words == "Install or update comms"
    assert row.fix_command == "moxi install comms"


def test_doctor_says_when_the_memory_warning_settings_cannot_be_read(monkeypatch):
    def unread():
        raise OSError("settings.toml: denied")

    monkeypatch.setattr(settings, "unchecked", unread)
    row = doctor.memory_warning_row()
    assert (row.name, row.state) == ("memory.warning", "warn")
    assert row.detail == "can't read memory warning settings: settings.toml: denied"
    assert row.problem == "The launcher can't read the memory warning settings"
    assert row.fix_words == "Check the launcher configuration"
    assert row.fix_command == "moxi config launcher check"


def test_pass_with_lock_held_does_not_read_anything(record_path, monkeypatch):
    def locked(path, *, timeout_s):
        assert path == record_path.with_suffix(".lock")
        assert timeout_s == 0
        raise files.LockTimeout(path, None)

    monkeypatch.setattr(files, "lock", locked)
    warning.run(current={"memory_warning.enabled": True},
                read_memory=never, read_holders=never, read_comms=never)
    assert not record_path.exists()


def test_december_warning_names_the_holders_and_recovery(record_path):
    values = {row.at: row.available_mib / 1024 for row in december()}
    clock = Clock()
    clock.at = -60
    teller = Teller()
    reads = []

    def memory():
        reads.append(clock.at)
        return replace(machine(values.get(clock.at, 9)), swap_used_mib=15_900)

    def holders(_memory):
        session = holder("session", "layout-agent", 0.8, session=True, to="layout-agent")
        if clock.at < 0:
            return Holders((session,), 0, 0)
        processes = tuple(ProcessMemory(pid, 1, -10, "systemd-userdbd", 1)
                          for pid in range(2, 2327))
        return Holders((
            session,
            holder("backup", "restic", 2.9, earliest=-55),
            holder("userdbd", "systemd-userdbd", 2.6, processes=processes, earliest=-10),
            holder("tmp", "files kept in memory under /tmp", 6),
        ), 512, 0)

    for at in range(-60, 601, 60):
        clock.at = at
        run(clock, memory, holders, teller)
    assert reads[1:13] == list(range(0, 60, 5))
    assert len(teller.posts) == 2
    (_, body, warning_args), (_, over, over_args) = teller.posts.values()
    assert "2.0 GB of 31.0 GB left" in body
    assert "Swap is full." in body
    assert "No agent session is behind it. The largest one is layout-agent, with 0.8 GB." in body
    assert "systemd-userdbd: 2.6 GB in 2,325 processes" in body
    assert "restic: 2.9 GB" in body and "files kept in memory under /tmp: 6.0 GB" in body
    assert "0.5 GB that Moxi can't name." in body
    assert warning_args == {"expires": "30m", "interrupt": True}
    assert over.startswith("Over: 9.0 GB of 31.0 GB are free again.")
    assert over_args == {"expires": "30m", "interrupt": False}
    assert warning.read_record(record_path).rules.shortage is None


def test_november_warns_the_session_and_falls_through_to_the_next_receiver(record_path):
    values = {row.at: row.available_mib / 1024 for row in november()}
    clock = Clock()
    teller = Teller({"build-agent": "held-cold", "first": "waiting"})

    def holders(_memory):
        if clock.at == 0:
            return Holders((), 0, 0)
        processes = tuple(
            ProcessMemory(pid, 1, 10, "bash" if pid < 2175 else "codex", 11)
            for pid in range(1, 2191)
        )
        return Holders((holder("core", "build-agent", 24, processes=processes, session=True,
                               to="build-agent", earliest=10, launch_word="codex exec"),), 0, 0)

    for at in (0, 60):
        clock.at = at
        run(clock, lambda: machine(values.get(clock.at, 2)), holders, teller,
            ("build-agent@global", "first", "second", "later"))
    assert [to for to, _, _ in teller.posts.values()] == ["build-agent", "first", "second"]
    body = list(teller.posts.values())[0][1]
    assert "build-agent's session: 24.0 GB in 2,190 processes, up 24.0 GB" in body
    assert "2,174 copies of bash, started by `codex exec`." in body
    assert "ask build-agent to stop that command" in body


@pytest.mark.parametrize("owner", ["", "owner"])
def test_owner_is_explicit_and_held_owner_falls_back_without_ring(owner):
    teller = Teller({"owner": "unbound"}, owner=owner)
    notice = warning.Notice(("memory-warning", "1", "warning"), "short", "", "warning")
    assert warning.tell(Comms(teller, 7), notice, ())
    assert list(teller.posts.values())[-1] == ("operator", "short", {"ring": False})
    if owner:
        assert list(teller.posts.values())[0] == (owner, "short", {
            "expires": "30m", "interrupt": True,
        })


def test_pending_warning_survives_an_interrupted_tell(record_path):
    clock = Clock()
    teller = Teller()
    original = teller.tell

    class Stopped(BaseException):
        pass

    def stop(*args, **kwargs):
        original(*args, **kwargs)
        raise Stopped

    teller.tell = stop
    with pytest.raises(Stopped):
        run(clock, lambda: machine(2), lambda _: None, teller)
    key, = teller.posts
    pending, = warning.read_record(record_path).pending
    assert key[:3] == pending.key
    teller.tell = original
    clock.at = 60
    run(clock, lambda: machine(2), lambda _: None, teller)
    assert list(teller.posts) == [key]
    assert teller.calls == [key, key]
    assert not warning.read_record(record_path).pending


def test_failed_send_retries_the_same_key_only_during_shortage(record_path):
    clock = Clock()
    teller = Teller()
    retried = []

    def offline(_module, _sender, key, _to, _body, **kwargs):
        already_told = key in teller.calls
        teller.calls.append(key)
        return SimpleNamespace(already_told=already_told, state="trying", sends=())

    def retry(_module, *, prefix):
        retried.append(prefix)
        return ()

    teller.tell = offline
    teller.tell_operator = lambda *args, **kwargs: SimpleNamespace(told=None)
    teller.retry_told = retry
    for minute in range(8):
        clock.at = minute * 60
        run(clock, lambda: machine(1 if minute == 0 else 10), lambda _: None, teller)

    calls = Counter(key[2] for key in teller.calls)
    assert calls == {"warning": 5, "over": 1}
    assert len(retried) == 4
    assert warning.read_record(record_path).pending == ()


def test_reader_over_deadline_does_not_hold_the_pass_or_duplicate_the_read(record_path):
    entered, release, exited = Event(), Event(), Event()
    calls = []

    def read(_memory, *, before):
        entered.set()
        try:
            release.wait(3)
            return Holders((), 0, 0) if before() else None
        finally:
            exited.set()

    def holders(memory):
        calls.append(memory)
        return reader(memory)

    reader = warning.HolderReader(read, timeout_s=0.05)
    clock = Clock()
    teller = Teller()
    try:
        run(clock, lambda: machine(1), holders, teller)
        assert entered.wait(1)
        assert not exited.is_set()
        assert len(calls) == 12
        assert "The process list was unavailable." in next(iter(teller.posts.values()))[1]
    finally:
        release.set()
        assert exited.wait(2)


def test_expensive_calm_reads_are_one_in_five_until_memory_falls(record_path):
    clock = Clock()
    reads = []

    def holders(_memory):
        reads.append(clock.at)
        clock.cpu_s += 0.6
        return Holders((), 0, 0)

    for minute in range(7):
        clock.at = minute * 60
        run(clock, lambda: machine(7 if minute == 6 else 10), holders)
    assert reads[:3] == [0, 300, 360]
    assert reads[3:] == list(range(365, 420, 5))
