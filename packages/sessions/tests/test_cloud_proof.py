"""No pull starts unless the one before it was proved to have run no model turn.

Each test pulls with the fake `claude` of `cloud_kit`, whose answer or end is what the test
is about, and then shows that nothing starts `claude` again until a person ends the stop.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from cloud_kit import (ANSWER, KEY, KEY_B, SHORT_WAIT_S, SPENT, WINDOWS, cloud_session, pull,
                       stored_lines, uuids)
from moxi import files
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_sessions import cli, cloud, cloudcli, cloudpull, cloudstop


def without(name: str) -> dict:
    return {key: value for key, value in ANSWER.items() if key != name}


def assert_nothing_starts(fake) -> dict:
    """Every way to a pull starts no `claude`, not even a purge; returns the stop."""
    before = len(fake.calls())
    with pytest.raises(cloudstop.Stopped):
        cloudpull.cloud_pull(KEY_B)
    with pytest.raises(cloudstop.Stopped):
        cloudpull.cloud_pull()
    with pytest.raises(cloudstop.Stopped):
        cloudpull.pull(KEY_B, wait_s=SHORT_WAIT_S)
    assert cli.main(["cloud", "pull", KEY_B]) == 3
    assert cloudcli.timer_main(["--due"]) == 0
    assert len(fake.calls()) == before
    stop = cloudstop.stopped()
    assert stop is not None
    return stop


# --- what stops every pull --------------------------------------------------------------

@pytest.mark.parametrize("scenario", [
    {"answer": SPENT, "exit": 0},
    {"answer": {**ANSWER, "num_turns": 1}},
    {"answer": {**ANSWER, "total_cost_usd": 0.0001}},
    {"answer": {**ANSWER, "modelUsage": {"claude-model-x": {}}}},
    {"answer": without("num_turns")},
    {"answer": without("total_cost_usd")},
    {"answer": without("modelUsage")},
    {"answer": {**ANSWER, "num_turns": None}},
    {"answer": {**ANSWER, "total_cost_usd": "0"}},
    {"answer": {**ANSWER, "modelUsage": []}},
    {"answer": "made-up words, no JSON"},
    {"answer": [ANSWER]},
    {"answer": None},
    {"answer": None, "copies": 0},
    {"answer": None, "exit": 1},
    {"answer": None, "exit": 1, "no_cwd": True},
    {"answer": SPENT, "copies": 0, "exit": 1, "stderr": "Session not found\n"},
], ids=lambda scenario: json.dumps(scenario)[:70])
def test_a_pull_that_isnt_proved_free_stops_every_pull(fake, enabled, scenario):
    fake.scenario(**scenario)
    pulled = pull()
    assert pulled.stop is not None and pulled.stop["why"]
    fake.scenario()
    stop = assert_nothing_starts(fake)
    assert stop == pulled.stop and stop["session"] == KEY


def test_a_pull_ended_at_its_bound_stops_every_pull(fake, enabled):
    fake.scenario(sleep_after_s=120)
    pulled = pull(wait_s=SHORT_WAIT_S)
    assert "still running" in pulled.stop["why"]
    fake.scenario()
    assert_nothing_starts(fake)


@pytest.mark.skipif(WINDOWS, reason="Windows has no signals")
def test_a_claude_ended_by_a_signal_stops_every_pull(fake, enabled):
    fake.scenario(copies=0, answer=None, is_killed=True)
    assert "cut off" in pull().stop["why"]
    fake.scenario()
    assert_nothing_starts(fake)


def test_a_moxi_killed_in_the_middle_of_a_pull_stops_every_pull(fake, enabled):
    fake.scenario(sleep_after_s=PROC_WAIT_S)
    code = "import sys\nfrom moxi_sessions import cli\nsys.exit(cli.main(sys.argv[1:]))\n"
    child = subprocess.Popen([sys.executable, "-c", code, "cloud", "pull", KEY],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(lambda: fake.calls("wrote"), PROC_WAIT_S, what="the fake to write its copy")
        assert cloudstop.stopped() is None
    finally:
        child.kill()
        child.wait(60)
    fake.scenario()
    stop = assert_nothing_starts(fake)
    assert stop["why"] is None
    assert cloudstop.NEVER_CAME_BACK in cloudstop.words(stop)


def test_a_projects_folder_that_cant_be_listed_proves_no_refusal(fake, enabled, monkeypatch):
    fake.refuse("Session not found\n")
    monkeypatch.setattr(cloudpull, "transcripts",
                        lambda env: cloudpull.Transcripts({}, {}, is_complete=False))
    assert "couldn't be read" in pull().stop["why"]
    monkeypatch.undo()


def test_a_stop_file_that_cant_be_removed_stops_every_pull(fake, enabled, monkeypatch):
    def refuse():
        raise PermissionError(13, "made up")

    with monkeypatch.context() as patch:
        patch.setattr(cloudstop, "clear", refuse)
        assert "its own stop file" in pull().stop["why"]
    assert_nothing_starts(fake)


def test_a_pull_that_cant_write_the_stop_file_starts_nothing(fake, monkeypatch):
    def refuse(_doc):
        raise PermissionError(13, "made up")

    monkeypatch.setattr(cloudstop, "_write", refuse)
    pulled = pull()
    assert pulled.answer == cloud.FAILED and pulled.line.startswith(cloudpull.NO_STOP_FILE)
    assert fake.calls() == []


# --- what doesn't -----------------------------------------------------------------------

def test_the_stop_file_is_there_while_claude_runs_and_gone_once_it_is_proved_free(
        fake, monkeypatch):
    seen = []
    run = cloudpull._run

    def look(argv, env, cwd, wait_s):
        seen.append((argv[1], cloudstop.read_stop() is not None))
        return run(argv, env, cwd, wait_s)

    monkeypatch.setattr(cloudpull, "_run", look)
    assert pull().stop is None
    assert seen == [("purge", True), ("-p", True), ("purge", False)]
    assert cloudstop.read_stop() is None


def test_a_refusal_stops_nothing_and_the_next_session_is_pulled(fake, enabled):
    cloud.cloud_add(KEY, source="startup", now=time.time() - 60)
    cloud.cloud_add(KEY_B, source="startup")
    fake.scenario(sessions={KEY: {"copies": 0, "answer": None, "exit": 1,
                                  "stderr": "Session not found\n"}})
    assert [p.answer for p in cloudpull.cloud_pull()] == [cloud.NOT_FOUND, cloud.OK]
    assert cloudstop.stopped() is None


def test_each_run_of_a_pull_that_names_the_repository_is_proved(fake, enabled):
    """The second run spends: the first one's refusal doesn't cover it."""
    fake.scenario(wants="owner/repo", answer=SPENT)
    assert pull().stop["is_spent"]
    assert len(fake.calls("start")) == 2
    fake.scenario()
    assert_nothing_starts(fake)


def test_the_two_lines_a_running_calls_copy_makes_up_are_never_stored(fake):
    fake.scenario(made_up=True)
    first, second = pull(), pull(add=False)
    assert (first.answer, first.new_lines) == (cloud.OK, 5)
    assert (second.answer, second.new_lines) == (cloud.OK, 0)
    assert uuids(stored_lines()) == uuids(cloud_session())


# --- a stopped pull's copy, and the run it was part of ----------------------------------

def test_the_copy_of_a_pull_that_stopped_is_merged_and_purged(fake, enabled):
    fake.scenario(answer=SPENT)
    pulled = pull()
    assert (pulled.answer, pulled.new_lines) == (cloud.OK, 5)
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert list(fake.projects.glob("*/*.jsonl")) == []
    assert cloud.entry_for(KEY)["state"] == cloud.LIVE


def test_a_run_ends_at_the_pull_that_stops_it(fake, enabled):
    cloud.cloud_add(KEY, source="startup")
    cloud.cloud_add(KEY_B, source="startup")
    fake.scenario(answer=SPENT)
    [pulled] = cloudpull.cloud_pull()
    assert pulled.stop is not None
    assert len(fake.calls("start")) == 1
    assert_nothing_starts(fake)


def test_turning_the_switch_off_and_on_or_losing_the_list_ends_no_stop(fake, enabled):
    fake.scenario(answer=SPENT)
    pull()
    fake.scenario()
    held = enabled.read_text(encoding="utf-8")
    enabled.write_text(held.replace("true", "false"), encoding="utf-8")
    enabled.write_text(held, encoding="utf-8")
    cloud.list_path().write_text("{cut", encoding="utf-8")
    assert_nothing_starts(fake)


# --- who hears --------------------------------------------------------------------------

@pytest.fixture
def comms(monkeypatch) -> list:
    """A stand-in for comms' teller; every call it got."""
    calls = []
    api = SimpleNamespace(
        tell=lambda *args, **fields: calls.append(("tell", args, fields)),
        retry_told=lambda *args, **fields: calls.append(("retry", args, fields)))
    monkeypatch.setattr(cloudstop, "_comms", lambda: api)
    return calls


def test_the_queue_owner_is_told_under_one_key_a_stop(fake, enabled, comms):
    fake.scenario(answer=SPENT)
    cloudpull.cloud_pull(KEY)
    cloudcli.timer_main(["--due"])
    told = [(args, fields) for kind, args, fields in comms if kind == "tell"]
    assert len(told) == 2 and told[0] == told[1]
    (module, sender), fields = told[0]
    stop = cloudstop.stopped()
    assert (module, sender) == ("sessions", "sessions")
    assert fields["key"] == ("cloud-stop", stop["stop"]) and fields["to_queue_owner"]
    assert fields["text"] == cloudstop.words(stop)


def test_a_notice_that_cant_be_sent_changes_nothing(fake, enabled, monkeypatch):
    def broken():
        raise RuntimeError("made up")

    monkeypatch.setattr(cloudstop, "_comms", broken)
    fake.scenario(answer=SPENT)
    [pulled] = cloudpull.cloud_pull(KEY)
    assert pulled.answer == cloud.OK
    assert_nothing_starts(fake)


def test_the_commands_say_the_words(fake, enabled, capsys, logged):
    fake.scenario(answer=SPENT)
    assert cli.main(["cloud", "pull", KEY]) == 3
    words = cloudstop.words(cloudstop.stopped())
    assert "used a model: 1 turn, $0.0034, on claude-model-x" in words
    assert words in capsys.readouterr().err and words in logged
    assert cli.main(["cloud", "pull", KEY, "--json"]) == 3
    assert json.loads(capsys.readouterr().out)["stop"]["words"] == words
    assert cli.main(["cloud", "add", KEY_B]) == 0
    assert words in capsys.readouterr().out and cloud.entry_for(KEY_B) is not None
    assert cli.main(["cloud", "list"]) == 0
    assert capsys.readouterr().out.startswith(words)
    assert cli.main(["cloud", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["stop"]["words"] == words
    assert cli.main(["cloud", "remove", KEY]) == 0


# --- turning it on again ----------------------------------------------------------------

@pytest.fixture
def stopped(fake, enabled) -> dict:
    fake.scenario(answer=SPENT)
    pull()
    fake.scenario()
    return cloudstop.stopped()


def answer_with(monkeypatch, said: str) -> None:
    monkeypatch.setattr(cloudcli, "_is_person", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _question: said)


def test_a_persons_yes_turns_copying_on_again(fake, stopped, monkeypatch, capsys):
    answer_with(monkeypatch, "y")
    assert cli.main(["cloud", "enable"]) == 0
    assert cloudstop.words(stopped) in capsys.readouterr().out
    assert cloudstop.stopped() is None
    assert pull(KEY_B).answer == cloud.OK
    assert cli.main(["cloud", "enable"]) == 0
    assert cloudcli.NOT_STOPPED_LINE in capsys.readouterr().out


@pytest.mark.parametrize("said", ["", "n", "maybe"])
def test_anything_but_a_yes_leaves_it_stopped(fake, stopped, monkeypatch, said):
    answer_with(monkeypatch, said)
    assert cli.main(["cloud", "enable"]) == 1
    assert_nothing_starts(fake)


def test_enable_without_a_terminal_changes_nothing(fake, stopped):
    code = "import sys\nfrom moxi_sessions import cli\nsys.exit(cli.main(sys.argv[1:]))\n"
    done = subprocess.run([sys.executable, "-c", code, "cloud", "enable"], input="y\n",
                          capture_output=True, text=True, timeout=PROC_WAIT_S, check=False)
    assert done.returncode == 3 and cloudcli.PERSON_LINE in done.stderr
    assert_nothing_starts(fake)


def test_enable_in_an_agents_terminal_changes_nothing(fake, stopped, monkeypatch):
    monkeypatch.setattr(cloudcli.terminal, "keyboard", lambda *_stream: True)
    monkeypatch.setattr(cloudcli.terminal, "agent", lambda: "claude")
    assert cli.main(["cloud", "enable"]) == 3
    assert_nothing_starts(fake)


def test_enable_ends_a_stop_whose_file_cant_be_read(fake, stopped, monkeypatch):
    files.atomic_write(cloudstop.stop_path(), "{cut")
    answer_with(monkeypatch, "yes")
    assert cli.main(["cloud", "enable"]) == 0
    assert cloudstop.stopped() is None
