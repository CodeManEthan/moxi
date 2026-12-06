"""The watch: which machines a pass asks, when the queue owner is told of a drop and a
return, the record it keeps, `moxi machines watch` and its `--dry-run` and `--json`, and
the timer the core reads. The check is faked, and so is comms' teller."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from machines_kit import FakeSsh, write_record
from moxi import files
from moxi_machines import cli, probe, settings, watch

NOW = 1_793_400_000.0
FIVE_MIN = 300.0

RECORD = """
[machines.win-a]
os = "windows"
shell = "powershell"
roles = ["test"]

[machines.lane-b]
os = "linux"
roles = ["lane"]

[machines.far-c]
os = "macos"
reach = "none"
roles = ["test"]

[machines.plain-d]
os = "linux"
"""


class Teller:
    """comms' teller as the watch calls it: each call kept, each key told once."""

    def __init__(self):
        self.calls = []
        self.retries = 0
        self.kept = set()

    def retry_told(self, module):
        assert module == "machines"
        self.retries += 1
        return ()

    def tell(self, module, name, **kw):
        self.calls.append((module, name, kw))
        key = tuple(kw["key"])
        again = key in self.kept and not kw.get("dry_run")
        if not kw.get("dry_run"):
            self.kept.add(key)
        return SimpleNamespace(key=key, lines=lambda: (f"told {key[0]}",),
                               already_told=again)

    def sent(self):
        return [(kw["key"], kw["text"]) for _, _, kw in self.calls
                if not kw.get("dry_run")]


class Answers:
    """`probe.check_many` faked: each machine answers as `down` says."""

    def __init__(self):
        self.down: dict[str, str] = {}
        self.asked: list[list[str]] = []

    def __call__(self, machines, *, on_checked=None):
        self.asked.append([m.name for m in machines])
        results = []
        for m in machines:
            if m.name in self.down:
                gone = probe.unreached(m, stderr=self.down[m.name])
                results.append(probe.Checked(m.name, asked=True, answered=False,
                                             reason=gone.reason, fix=gone.fix, ok=False))
            else:
                results.append(probe.Checked(m.name, asked=True, answered=True,
                                             seen_os=m.os, seen_shell=m.shell))
        return results


REFUSED = "ssh: connect to host win-a port 22: Connection refused"


@pytest.fixture
def answers(monkeypatch):
    found = Answers()
    monkeypatch.setattr(probe, "check_many", found)
    return found


@pytest.fixture
def teller(monkeypatch):
    found = Teller()
    monkeypatch.setattr(watch, "_comms", lambda: found)
    return found


def passes(n, *, start=NOW, say=None):
    lines = [] if say is None else say
    return [watch.run(now=start + i * FIVE_MIN, say=lines.append) for i in range(n)]


def test_one_failed_pass_is_not_told_two_are_told_once_and_a_return_once(answers, teller):
    write_record(RECORD)
    answers.down["win-a"] = REFUSED
    first, second, third = passes(3)
    assert first.tells == () and third.tells == ()
    [alert] = second.tells
    win = settings.read()[0]
    gone = probe.unreached(win, stderr=REFUSED)
    assert alert.key == ("machine-down", "win-a", watch.iso(NOW))
    assert gone.reason in alert.text and gone.fix in alert.text
    assert alert.text.startswith("machines: win-a (Windows, test) hasn't answered since ")
    assert "(2 checks)" in alert.text
    assert alert.text.endswith("\nCheck it: moxi machines check win-a")
    assert teller.sent() == [(alert.key, alert.text)]
    [(module, name, kw)] = teller.calls
    assert (module, name) == ("machines", "machines")
    assert kw["to_queue_owner"] is True and tuple(kw["to"]) == ()
    del answers.down["win-a"]
    back = watch.run(now=NOW + 3 * FIVE_MIN + 2400)
    [clear] = back.tells
    assert clear.key == ("machine-up", "win-a", watch.iso(NOW))
    assert clear.text == "machines: win-a answers again (down 55m)."
    assert len(teller.sent()) == 2
    assert watch.run(now=NOW + 4 * FIVE_MIN + 2400).tells == ()
    assert len(teller.sent()) == 2


def test_a_machine_that_comes_back_before_it_is_told_gets_no_clear_line(answers, teller):
    write_record(RECORD)
    answers.down["win-a"] = REFUSED
    passes(1)
    del answers.down["win-a"]
    assert passes(2, start=NOW + FIVE_MIN)[0].tells == ()
    assert teller.calls == []


def test_reach_none_and_an_unwatched_role_are_never_asked(answers, teller):
    write_record(RECORD)
    passes(1)
    assert answers.asked == [["win-a"]]


def test_a_machine_holding_only_an_added_role_is_asked(answers, teller):
    write_record(RECORD + '\n[watch]\nroles = ["test", "lane"]\n')
    answers.down["lane-b"] = "ssh: connect to host lane-b port 9: Connection refused"
    passes(2)
    assert answers.asked == [["win-a", "lane-b"]] * 2
    [(key, text)] = teller.sent()
    assert key[:2] == ("machine-down", "lane-b")
    assert text.startswith("machines: lane-b (Linux, lane) hasn't answered")


def test_the_threshold_is_a_setting_read_within_its_bounds(answers, teller):
    write_record(RECORD + "\n[watch]\nnotice_after_failures = 3\n")
    answers.down["win-a"] = REFUSED
    assert [len(one.tells) for one in passes(4)] == [0, 0, 1, 0]
    write_record(RECORD + "\n[watch]\nnotice_after_failures = 0\n")
    assert settings.watch().notice_after_failures == settings.FAILURES_MIN
    write_record(RECORD + "\n[watch]\nnotice_after_failures = 99\n")
    assert settings.watch().notice_after_failures == settings.FAILURES_MAX


def test_the_settings_defaults():
    write_record("")
    found = settings.watch()
    assert (found.enabled, found.roles, found.notice_after_failures) == (False, ("test",), 2)


def test_the_record_keeps_each_watched_machine(answers, teller):
    write_record(RECORD)
    answers.down["win-a"] = REFUSED
    passes(2)
    body = json.loads(watch.path().read_text())
    assert body["v"] == 1
    [entry] = body["machines"]
    assert entry == {"name": "win-a", "answers": False, "since": watch.iso(NOW),
                     "failures": 2, "reason": entry["reason"],
                     "told": ["machine-down", "win-a", watch.iso(NOW)]}
    assert "Connection refused" in entry["reason"]
    assert watch.read_record()["win-a"].failures == 2


def test_an_unreadable_record_starts_the_counts_again(answers, teller):
    write_record(RECORD)
    watch.path().parent.mkdir(parents=True, exist_ok=True)
    watch.path().write_text("not json")
    answers.down["win-a"] = REFUSED
    said = []
    found = watch.run(now=NOW, say=said.append)
    assert found.seen[0].failures == 1 and "counts start again" in said[0]
    assert watch.read_record()["win-a"].failures == 1


def test_a_pass_that_stops_after_its_send_tells_the_same_key_again(answers, teller,
                                                                     monkeypatch):
    write_record(RECORD)
    answers.down["win-a"] = REFUSED
    passes(1)

    def stop(seen, env):
        raise OSError("stopped before the record was written")

    monkeypatch.setattr(watch, "_write_record", stop)
    with pytest.raises(OSError, match="stopped"):
        watch.run(now=NOW + FIVE_MIN)
    monkeypatch.undo()
    monkeypatch.setattr(probe, "check_many", answers)
    monkeypatch.setattr(watch, "_comms", lambda: teller)
    watch.run(now=NOW + 2 * FIVE_MIN)
    keys = [kw["key"] for _, _, kw in teller.calls]
    assert len(keys) == 2 and keys[0] == keys[1]


def test_without_comms_nothing_is_sent_and_the_record_is_kept(answers, monkeypatch):
    monkeypatch.setattr(watch, "_comms", lambda: None)
    write_record(RECORD)
    answers.down["win-a"] = REFUSED
    said = []
    passes(3, say=said)
    would = [line for line in said if line.startswith("would tell the queue owner")]
    assert len(would) == 1 and "comms is not available" in would[0]
    assert watch.read_record()["win-a"].told is not None


def test_the_retry_of_earlier_sends_runs_first(answers, teller):
    write_record(RECORD)
    passes(1)
    assert teller.retries == 1


def test_another_pass_holding_the_lock_is_refused(answers, teller, capsys, monkeypatch):
    write_record(RECORD)
    taken = []

    def held(path, *, timeout_s=None, nested=False):
        taken.append((path, timeout_s))
        raise files.LockTimeout(path, 4242)

    monkeypatch.setattr(files, "lock", held)
    with pytest.raises(watch.WatchBusy, match="pid 4242"):
        watch.run(now=NOW)
    assert cli.main(["watch"]) == 75
    assert "another watch pass is running (pid 4242)" in capsys.readouterr().err
    assert taken[0] == (watch.lock_path(), 0) and answers.asked == []


# --- moxi machines watch -----------------------------------------------------------------

def test_dry_run_asks_and_says_but_writes_and_sends_nothing(answers, teller, capsys):
    write_record(RECORD + "\n[watch]\nnotice_after_failures = 1\n")
    answers.down["win-a"] = REFUSED
    assert cli.main(["watch", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert answers.asked == [["win-a"]]
    assert "told machine-down" in out and "win-a: hasn't answered since" in out
    assert not watch.path().exists() and not watch.lock_path().exists()
    assert teller.retries == 0
    assert [kw["dry_run"] for _, _, kw in teller.calls] == [True]


def test_json_prints_the_fields_of_each_machine_read(answers, teller, capsys):
    write_record(RECORD)
    answers.down["win-a"] = REFUSED
    assert cli.main(["watch", "--json"]) == 0
    out = capsys.readouterr().out
    [entry] = json.loads(out)
    assert set(entry) == {"name", "answers", "since", "failures", "reason", "told"}
    assert (entry["name"], entry["answers"], entry["failures"], entry["told"]) == (
        "win-a", False, 1, None)


def test_with_no_watched_machine_the_verb_says_so(answers, teller, capsys):
    write_record('[machines.far]\nos = "linux"\nreach = "none"\nroles = ["test"]\n')
    assert cli.main(["watch"]) == 0
    assert "no machine reached by ssh holds a watched role (watch.roles: test)" in (
        capsys.readouterr().out)


def test_a_real_check_gives_the_alert_ssh_own_words(tmp_path, teller, capsys):
    fake = FakeSsh(tmp_path, {"gone": {"fail": "connect"}})
    write_record(f'[machines.gone]\nos = "linux"\nroles = ["test"]\n{fake.toml()}'
                 "\n[watch]\nnotice_after_failures = 1\n")
    assert cli.main(["watch"]) == 0
    [(key, text)] = teller.sent()
    assert key[:2] == ("machine-down", "gone")
    assert "ssh could not reach gone: ssh: connect to host gone port 22: Connection " \
           "refused" in text
    assert "gone: hasn't answered since" in capsys.readouterr().out


# --- the announcement --------------------------------------------------------------------

def test_the_timer_and_its_switch_are_read_by_the_core():
    from moxi import units

    found = units.declarations("machines")
    assert found.timers["watch"]["command"] == "moxi-machines-watch"
    assert found.timers["watch"]["every"] == "5m"
    assert units.switched_timers("machines", "watch.enabled") == ["watch"]


def test_the_module_declares_its_link_name_store_and_script():
    from importlib.metadata import entry_points

    from moxi_machines import module

    assert "comms" in module.OPTIONAL and "turns" in module.OPTIONAL
    assert module.RESERVED_NAMES == ["machines"]
    assert module.STORES["watch"]["path"] == "watch.json"
    assert module.STORES["watch"]["rebuildable"] is True
    scripts = {entry.name: entry.value for entry in entry_points(group="console_scripts")}
    assert scripts["moxi-machines-watch"] == "moxi_machines.watch:main"


def test_the_timer_script_runs_a_pass(answers, teller, capsys):
    write_record(RECORD)
    assert watch.main([]) == 0
    assert capsys.readouterr().out.startswith("win-a: answers (since ")
