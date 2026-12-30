"""A pull of a cloud Claude Code session, with the fake `claude` of `cloud_kit`: the command,
the environment, the folder, the copy, the answers, the list's side, the locks and the store.
What stops pulls is test_cloud_proof.py's.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from cloud_kit import (ANSWER, CALLER, KEY, KEY_B, SHORT_WAIT_S, WAIT_S, WINDOWS, Fake, alive,
                       build_copy, cloud_line, cloud_session, no_claude_path, project_name,
                       pull, stored_lines, uuids)
from conftest import write_config
from moxi import config as core_config
from moxi import git as core_git
from moxi import modules, proc, terminal
from moxi import paths as core_paths
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_sessions import cli, cloud, cloudpull, cloudrepo, cloudstop


# --- the command ------------------------------------------------------------------------

def test_a_pull_runs_the_fixed_command_in_the_pull_dir_with_stdin_closed(fake):
    first = pull(KEY)
    fake.scenario(cloud=cloud_session("d"))
    second = pull(KEY_B)
    assert first.answer == second.answer == cloud.OK
    starts = fake.calls("start")
    assert len(starts) == 2
    for call, key in zip(starts, (KEY, KEY_B), strict=True):
        assert call["argv"] == ["-p", "--teleport", key, "--safe-mode",
                                "--strict-mcp-config", "--tools", "", "--model", "haiku",
                                "--output-format", "json", "/model"]
        assert cloud._same_place(call["cwd"], cloud.pull_dir())
        if not WINDOWS:
            assert call["stdin_closed"] is True
    assert starts[0]["argv"][-1] == starts[1]["argv"][-1] == cloudpull.PROMPT


def test_purge_runs_the_same_way_before_and_after_and_its_exit_1_is_nothing_to_remove(fake):
    pulled = pull()
    assert pulled.answer == cloud.OK and pulled.leftover is None
    calls = [call for call in fake.calls() if call["event"] in ("purge", "start")]
    assert [call["event"] for call in calls] == ["purge", "start", "purge"]
    for call in (calls[0], calls[2]):
        assert call["argv"][0] == "purge" and call["argv"][2] == "-y"
        assert cloud._same_place(call["argv"][1], cloud.pull_dir())
        assert cloud._same_place(call["cwd"], cloud.pull_dir())
        assert call["env"] == calls[1]["env"]
    assert list(fake.projects.glob("*/*.jsonl")) == []
    assert cloud.read_list()["leftover"] is None


def test_the_store_keeps_the_clouds_lines_with_the_store_id_and_no_pull_cwd_or_entrypoint(
        fake):
    lines = cloud_session("c", 4)
    fake.scenario(cloud=lines)
    pulled = pull()
    assert (pulled.answer, pulled.new_lines, pulled.lines_stored) == (cloud.OK, 5, 5)
    sid = cloud.store_id(KEY)
    bare = [{k: v for k, v in line.items() if k != "entrypoint"} for line in lines]
    assert stored_lines() == [{**line, "sessionId": sid} for line in bare]
    entry = cloud.entry_for(KEY)
    assert entry["state"] == cloud.LIVE and entry["lines_stored"] == 5
    assert entry["newest_line_at"] == "2026-12-01T10:04:30.000Z"
    assert cloud.store_dir().is_dir()


# --- the environment --------------------------------------------------------------------

def test_the_fake_lies_only_on_the_records_path_and_the_copy_is_looked_for_there(
        fake, monkeypatch, tmp_path):
    unit_path = "C:\\Windows\\System32" if WINDOWS else "/usr/bin:/bin"
    monkeypatch.setenv("PATH", no_claude_path(unit_path))
    own_config = tmp_path / "own-claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(own_config))
    pulled = pull()
    assert pulled.answer == cloud.OK
    call = fake.calls("start")[0]
    assert call["env"]["PATH"] == str(fake.bin_dir)
    assert call["env"]["CLAUDE_CONFIG_DIR"] == str(fake.config_dir)
    assert all(Path(path).parent.parent == fake.projects
               for path in fake.calls("wrote")[0]["copies"])
    assert not own_config.exists()


def test_with_no_claude_on_the_records_path_the_pull_fails_and_runs_nothing(fake, tmp_path):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    fake.record(PATH=str(empty))
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_CLAUDE)
    assert fake.calls() == []
    assert cloud.entry_for(KEY)["last_answer_line"] == cloudpull.NO_CLAUDE


def test_the_pull_env_drops_moxi_and_session_names_and_takes_the_record(
        fake, monkeypatch):
    for name, value in {"MOXI_COMMS_AGENT": "agent-x", "MOXI_LAUNCH_ID": "l-1",
                        "MOXI_SUBCONSCIOUS_TURN": "t", "CLAUDECODE": "1",
                        "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_SSE_PORT": "1234",
                        "CLAUDE_CODE_OAUTH_TOKEN": "made-up-token",
                        "AI_AGENT": "claude-code", "CODEX_HOME": "/made/up/codex",
                        "UNRELATED_NAME": "kept"}.items():
        monkeypatch.setenv(name, value)
    record = fake.record(CODEX_HOME=None, XDG_CACHE_HOME=None)
    assert pull().answer == cloud.OK
    env = fake.calls("start")[0]["env"]
    # The core's fence hands its real places to a child that carries MOXI_STARTED_BY when
    # the test's process is a clean one (a wheel's run); that name is the core's, not a
    # name the pull lets through.
    assert {name for name in env if name.upper().startswith("MOXI_")
            and name != core_paths.REAL_PLACES_ENV} == {"MOXI_STARTED_BY"}
    assert {name for name in env if name.upper().startswith("CLAUDE")} == {
        "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN"}
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "made-up-token"
    assert "AI_AGENT" not in env
    assert "CODEX_HOME" not in env and "XDG_CACHE_HOME" not in env
    assert env["UNRELATED_NAME"] == "kept"
    for name, value in record.items():
        if not name.startswith("MOXI_"):
            assert env[name] == value


def test_pull_env_removes_every_moxi_name_and_sets_the_records_names(tmp_path):
    base = {"MOXI_HOME": "/m", "MOXI_SESSIONS_HOME": "/s", "MOXI_STARTED_BY": "x",
            "MOXI_ANYTHING_AT_ALL": "y", "CLAUDECODE": "1", "CLAUDE_CONFIG_DIR": "/mine",
            "AI_AGENT": "a", "PATH": "/unit/bin", "HOME": "/home/you", "KEEP": "k",
            "XDG_STATE_HOME": "/home/you/.state"}
    record = terminal.Record(tmp_path / "terminal.json",
                             {"PATH": "/term/bin", "HOME": "/home/you",
                              "MOXI_SESSIONS_HOME": "/record/s"}, "0.0.0")
    env = cloudpull.pull_env(base, record=record, is_windows=False)
    assert env == {"PATH": "/term/bin", "HOME": "/home/you", "KEEP": "k",
                   "GIT_ALLOW_PROTOCOL": "none"}


def test_pull_env_folds_case_on_windows(tmp_path):
    base = {"Path": "C:\\unit", "moxi_comms_agent": "a", "Claude_Code_Entrypoint": "cli",
            "claude_config_dir": "C:\\mine", "ai_agent": "x", "Codex_Home": "C:\\codex",
            "SystemRoot": "C:\\Windows", "MOXI_HOME": str(tmp_path / "moxi")}
    record = terminal.Record(tmp_path / "terminal.json",
                             {"PATH": "C:\\term", "CLAUDE_CONFIG_DIR": "C:\\term-claude"},
                             "0.0.0")
    env = cloudpull.pull_env(base, record=record, is_windows=True)
    assert env == {"PATH": "C:\\term", "CLAUDE_CONFIG_DIR": "C:\\term-claude",
                   "SystemRoot": "C:\\Windows", "GIT_ALLOW_PROTOCOL": "none"}


def test_pull_env_with_no_record_keeps_the_processs_own_values(tmp_path):
    base = {"PATH": "/own/bin", "CLAUDE_CONFIG_DIR": "/own/claude", "MOXI_HOME": "/m",
            "CLAUDECODE": "1", "XDG_DATA_HOME": "/own/data"}
    assert isinstance(terminal.read(), terminal.NoRecord)
    expected = {"PATH": "/own/bin", "CLAUDE_CONFIG_DIR": "/own/claude",
                "XDG_DATA_HOME": "/own/data", "GIT_ALLOW_PROTOCOL": "none"}
    assert cloudpull.pull_env(base, is_windows=False) == expected
    assert cloudpull.pull_env(base, record=None, use_record=False,
                              is_windows=False) == expected


def test_with_no_record_a_pull_uses_its_own_path_and_config_dir(
        fake, monkeypatch, short_base_dir):
    terminal.read().path.unlink()
    monkeypatch.setenv("PATH", str(fake.bin_dir) + os.pathsep + os.environ["PATH"])
    own_config = short_base_dir / "own-claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(own_config))
    assert pull().answer == cloud.OK
    call = fake.calls("start")[0]
    assert call["env"]["CLAUDE_CONFIG_DIR"] == str(own_config)
    assert Path(fake.calls("wrote")[0]["copies"][0]).parent.parent == own_config / "projects"


# --- the folder -------------------------------------------------------------------------

def test_every_pull_runs_in_an_empty_repository_of_its_own(fake):
    pull_dir = cloud.pull_dir()
    (pull_dir / "old" / "deep").mkdir(parents=True)
    (pull_dir / "old" / "deep" / "left.txt").write_text("made up", encoding="utf-8")
    assert pull().answer == cloud.OK
    [call] = fake.calls("start")
    assert (call["names"], call["origin"]) == ([".git"], "")


def test_the_repository_claude_code_asks_for_is_kept_and_named_once_more(fake):
    fake.scenario(wants="made-up-owner/made-up.repo")
    assert pull().answer == cloud.OK
    url = "https://github.com/made-up-owner/made-up.repo"
    assert [call["origin"] for call in fake.calls("start")] == ["", url]
    assert cloud.entry_for(KEY)["repo"] == "made-up-owner/made-up.repo"
    assert pull(add=False).answer == cloud.OK
    assert [call["origin"] for call in fake.calls("start")] == ["", url, url]
    assert all(call["names"] == [".git"] for call in fake.calls("start"))


def test_a_repository_that_is_refused_again_is_no_checkout_and_sets_the_session_aside(fake):
    fake.refuse(f"Run claude --teleport {KEY} from a checkout of owner/repo.\n")
    pulled = pull()
    assert pulled.answer == cloud.NO_CHECKOUT and "owner/repo" in pulled.line
    assert len(fake.calls("start")) == 2
    for _ in range(cloud.IN_A_ROW - 1):
        assert pull(add=False).answer == cloud.NO_CHECKOUT
    assert len(fake.calls("start")) == cloud.IN_A_ROW + 1
    assert cloud.entry_for(KEY)["state"] == cloud.UNPULLABLE
    assert cloudstop.stopped() is None


@pytest.mark.parametrize(("said", "repo", "url"), [
    ("from a checkout of owner/repo.", "owner/repo", "https://github.com/owner/repo"),
    ("from a checkout of git.example.com/team/sub/repo.", "git.example.com/team/sub/repo",
     "https://git.example.com/team/sub/repo"),
    ("from a checkout of owner/repo.js.", "owner/repo.js", "https://github.com/owner/repo.js"),
    ("from a checkout of --upload-pack=x/y.", None, None),
    ("from somewhere else", None, None),
])
def test_the_asked_repository_is_read_from_the_words(said, repo, url):
    assert cloudrepo.asked_repo(f"Run claude --teleport x {said}\n") == repo
    if repo is not None:
        assert cloudrepo.remote_url(repo) == url


def test_with_no_git_on_the_records_path_the_pull_fails_and_runs_nothing(fake):
    for path in fake.bin_dir.glob("git*"):
        path.unlink()
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_GIT)
    assert fake.calls() == [] and cloudstop.stopped() is None


@pytest.mark.skipif(WINDOWS, reason="a link needs a right most Windows accounts lack")
def test_a_pull_dir_that_is_a_link_is_never_emptied(fake, tmp_path):
    kept_dir = tmp_path / "kept"
    kept_dir.mkdir()
    (kept_dir / "work.txt").write_text("made up", encoding="utf-8")
    cloud.pull_dir().parent.mkdir(parents=True, exist_ok=True)
    cloud.pull_dir().symlink_to(kept_dir)
    assert pull().answer == cloud.FAILED
    assert (kept_dir / "work.txt").exists() and fake.calls() == []


def test_a_pull_from_a_git_hook_never_touches_the_hooks_repository(fake, monkeypatch, tmp_path):
    hook_dir = tmp_path / "hook-repo"
    monkeypatch.setenv("GIT_DIR", str(hook_dir))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path))
    fake.scenario(wants="owner/repo")
    assert pull().answer == cloud.OK
    assert not hook_dir.exists()
    env = fake.calls("start")[0]["env"]
    assert "GIT_DIR" not in env and "GIT_WORK_TREE" not in env
    assert env["GIT_ALLOW_PROTOCOL"] == "none"


def test_a_pull_runs_without_the_variables_that_say_where_git_looks(tmp_path):
    leaked = dict.fromkeys((*core_git.LOCAL_VARS, "GIT_NAMESPACE", "GIT_TEMPLATE_DIR"), "x")
    base = {**leaked, "PATH": "/own/bin", "GIT_SSH_COMMAND": "ssh -v",
            "MOXI_HOME": str(tmp_path / "moxi")}
    env = cloudpull.pull_env(base, use_record=False, is_windows=False)
    assert env == {"PATH": "/own/bin", "GIT_SSH_COMMAND": "ssh -v",
                   "GIT_ALLOW_PROTOCOL": "none"}


@pytest.mark.parametrize(("answer", "said"), [
    (subprocess.TimeoutExpired("git", 30.0), "git gave no answer in 30 seconds"),
    (PermissionError(13, "made-up reason"), "git could not run: made-up reason"),
    (subprocess.CompletedProcess([], 3, b"", b""), "git exited 3"),
    (subprocess.CompletedProcess([], 128, b"", b"fatal: made up\nand more\n"),
     "fatal: made up and more"),
], ids=["out-of-time", "not-started", "silent", "refused"])
def test_a_pull_dir_git_cannot_make_says_what_git_did(fake, monkeypatch, answer, said):
    def run(argv, **kwargs):
        assert "init" in argv, "nothing else may start"
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(proc, "run", run)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, f"git init failed: {said}")
    assert cloudstop.stopped() is None


# --- the account ------------------------------------------------------------------------

def test_a_claude_account_row_names_the_home_whatever_the_record_says(fake, short_base_dir):
    named_dir = short_base_dir / "named-claude"
    named_dir.mkdir()
    core_config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(named_dir)}],
        by="test")
    assert pull().answer == cloud.OK
    assert fake.calls("start")[0]["env"]["CLAUDE_CONFIG_DIR"] == str(named_dir)


# --- finding the copy -------------------------------------------------------------------

def test_two_copies_or_none_fail_the_pull_and_store_nothing(fake):
    fake.scenario(copies=2)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.MANY_COPIES)
    fake.scenario(copies=0)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_COPY)
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert cloud.entry_for(KEY)["failures"] == 2
    assert list(fake.projects.glob("*/*.jsonl")) == []


def test_a_copy_with_no_cloud_line_fails_the_pull(fake):
    fake.scenario(cloud=[])
    pulled = pull()
    assert (pulled.answer, pulled.line) == (cloud.FAILED, cloudpull.NO_CLOUD_LINE)


def test_a_copy_whose_answer_is_an_error_is_still_merged(fake):
    fake.scenario(answer={**ANSWER, "is_error": True}, exit=1, stderr="made-up failure\n")
    pulled = pull()
    assert (pulled.answer, pulled.new_lines, pulled.stop) == (cloud.OK, 5, None)


def test_the_answers_result_text_is_never_logged_or_kept(fake, enabled, logged, capsys):
    secret = "RESULT-TEXT-made-up-41"
    fake.scenario(answer={**ANSWER, "is_error": True, "result": secret})
    assert cli.main(["cloud", "pull", KEY]) == 0
    assert cli.main(["cloud", "pull", KEY, "--json"]) == 0
    assert cli.main(["cloud", "list", "--json"]) == 0
    fake.scenario(answer={**ANSWER, "is_error": True, "result": secret},
                  copies=0, stderr="made-up failure\n")
    assert cli.main(["cloud", "pull", KEY]) == 1
    out = capsys.readouterr()
    assert secret not in out.out and secret not in out.err
    assert not any(secret in line for line in logged)
    kept = [cloud.list_path(), cloud.store_path(cloud.store_id(KEY))]
    for path in kept:
        assert secret not in path.read_text(encoding="utf-8")
    state = Path(cloud.state_dir())
    for path in state.rglob("*"):
        if path.is_file():
            assert secret.encode() not in path.read_bytes()


@pytest.mark.parametrize(("stderr", "answer"), [
    ("Error: Session not found\n", cloud.NOT_FOUND),
    ("Couldn't load the history of cloud session session_x: made up\n", cloud.NO_HISTORY),
    ("Error: invalid session ID\n", cloud.REFUSED),
    ("made-up words of a later Claude Code\n", cloud.REFUSED),
    ("You have uncommitted changes. Commit or stash them.\n", cloud.NO_CHECKOUT),
    ("Cloud sessions need a claude.ai sign-in\n", cloud.FAILED),
])
def test_claude_codes_errors_are_kept_as_their_answers(fake, stderr, answer):
    fake.refuse(stderr)
    pulled = pull()
    assert (pulled.answer, pulled.line) == (answer, stderr.strip())
    assert pulled.stop is None and cloudstop.stopped() is None
    assert cloud.entry_for(KEY)["last_answer"] == answer


def test_an_error_is_kept_with_its_first_line_cut_at_200_characters(fake):
    long_line = "made-up failure " + "x" * 300
    fake.refuse(f"\n{long_line}\nsecond line\n")
    pulled = pull()
    assert pulled.answer == cloud.REFUSED
    assert pulled.line == long_line[:200]


def test_a_pull_is_stopped_at_the_bound_with_its_whole_process_tree(fake):
    fake.scenario(copies=0, child=True, sleep_before_s=120)
    began = time.monotonic()
    pulled = pull(wait_s=SHORT_WAIT_S)
    assert time.monotonic() - began < 60
    assert pulled.answer == cloud.FAILED
    assert pulled.line == f"no exit within {SHORT_WAIT_S} s"
    child = fake.child_pid()
    wait_for(lambda: not alive(child), PROC_WAIT_S, what="the fake's own child to end")
    assert not alive(fake.calls("start")[0]["pid"])


def test_a_killed_pulls_copy_is_merged_and_its_cut_line_skipped(fake):
    first = cloud_session("c", 4, summary=False)
    placeholder = cloud_line("c-held", "c-003", minute=4, text="in-flight placeholder")
    fake.scenario(cloud=[*first, placeholder])
    assert pull().answer == cloud.OK
    path = cloud.store_path(cloud.store_id(KEY))
    before = path.read_bytes()
    changed = [dict(line) for line in first[:3]]
    changed[2]["message"] = {"role": "user", "content": "cut"}
    newer = cloud_session("c", 2, start=10, parent="c-002", summary=False)
    fake.scenario(cloud=[*changed, *newer], own=False, cut_last=True, sleep_after_s=120)
    pulled = pull(wait_s=SHORT_WAIT_S, add=False)
    assert (pulled.answer, pulled.written, pulled.new_lines) == (cloud.OK, "append", 2)
    after = path.read_bytes()
    assert after.startswith(before)
    assert uuids(stored_lines()) == ["c-000", "c-001", "c-002", "c-003", "c-held",
                                     "c-010", "c-011"]
    assert "cut-line" not in after.decode()


# --- leftovers --------------------------------------------------------------------------

def leftover_copy(fake: Fake, lines: list[dict]) -> Path:
    """A copy a killed pull left in the record's projects root."""
    left_dir = fake.projects / project_name(str(cloud.pull_dir()))
    left_dir.mkdir(parents=True)
    path = left_dir / "1f0e0000-0000-4000-8000-00000000dead.jsonl"
    path.write_text("\n".join(build_copy(lines, cwd=str(cloud.pull_dir()),
                                         local_id="1f0e0000-dead", caller=CALLER))
                    + "\n", encoding="utf-8")
    old = time.time() - 3600
    os.utime(path, (old, old))
    return path


def test_a_killed_pulls_data_is_purged_first(fake):
    cloud.pull_dir().mkdir(parents=True, exist_ok=True)
    left = leftover_copy(fake, cloud_session("old", 2))
    pulled = pull()
    assert pulled.answer == cloud.OK and pulled.leftover is None
    assert not left.exists()
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert fake.calls()[0]["event"] == "purge"


def test_a_leftover_copy_is_warned_of_and_the_pull_goes_on(fake, logged):
    cloud.pull_dir().mkdir(parents=True, exist_ok=True)
    left = leftover_copy(fake, cloud_session("old", 2))
    fake.scenario(purge_keeps=True)
    pulled = pull()
    assert pulled.answer == cloud.OK
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert left.exists()
    assert cloud.read_list()["leftover"] is not None
    assert any("left at" in line for line in logged)
    fake.scenario()
    pulled = pull(add=False)
    assert pulled.leftover is None and cloud.read_list()["leftover"] is None
    assert not left.exists()


def test_only_project_dirs_that_may_hold_a_copy_are_read(fake, monkeypatch):
    """A folder named from another path is never opened; one named from the pull folder,
    or long enough for Claude Code to have shortened it, is.

    Claude Code shortens a name of more than 200 characters. A transcript in a folder of
    such a name has a path past Windows' 260, so the pull runs with the bound at 100."""
    assert cloud.may_hold_pull_copies("x" * 201) and not cloud.may_hold_pull_copies("x" * 200)
    monkeypatch.setattr(cloud, "_PROJECT_NAME_CHARS", 100)
    other = fake.projects / project_name("/home/you/work")
    shortened = fake.projects / ("-made-up" * 13)
    for project_dir in (other, shortened):
        project_dir.mkdir(parents=True)
        transcript = project_dir / f"{CALLER}.jsonl"
        transcript.write_text(json.dumps({"cwd": "/home/you/work"}) + "\n", encoding="utf-8")
    read: list[str] = []
    head_cwd = cloud.head_cwd
    monkeypatch.setattr(cloud, "head_cwd",
                        lambda path: read.append(Path(path).parent.name) or head_cwd(path))
    pulled = pull()
    assert pulled.answer == cloud.OK
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert other.name not in read
    assert shortened.name in read
    assert any(cloud.PULL_DIR_NAME in name for name in read)


# --- the list's side and the timer ------------------------------------------------------

def test_a_pull_that_wrote_tells_the_hearers_its_store_id(fake, enabled, monkeypatch):
    told: list[tuple] = []

    class Hearer:
        name = "made-up"

        def load(self):
            return lambda harness, sessions: told.append((harness, sessions))

    monkeypatch.setattr(modules, "extensions",
                        lambda group: [Hearer()] if group == "moxi.sessions.stored" else [])
    cloudpull.cloud_pull(KEY)
    cloudpull.cloud_pull(KEY)
    assert told == [("claude", (cloud.store_id(KEY),))]


def test_a_hand_pull_records_an_unlisted_session_with_the_form_given(fake, enabled):
    given = "cse_" + KEY.removeprefix("session_")
    [pulled] = cloudpull.cloud_pull(given)
    assert pulled.answer == cloud.OK
    entry = cloud.entry_for(KEY)
    assert (entry["form"], entry["sources"]) == ("cse", ["hand"])


@pytest.mark.parametrize("state", [cloud.UNPULLABLE, cloud.FAILING, cloud.SETTLED])
def test_a_hand_pull_brings_a_session_back_to_live(fake, enabled, state):
    cloud.cloud_add(KEY, source="startup")

    def mark(doc):
        entry = doc["sessions"][cloud.HARNESS][KEY]
        entry.update(state=state, misses=3 if state == cloud.UNPULLABLE else 0,
                     failures=3 if state == cloud.FAILING else 0,
                     interval_s=cloud.INTERVAL_MAX_S)

    cloud.change(mark)
    [pulled] = cloudpull.cloud_pull(KEY)
    assert pulled.answer == cloud.OK
    entry = cloud.entry_for(KEY)
    assert (entry["state"], entry["misses"], entry["failures"]) == (cloud.LIVE, 0, 0)
    assert entry["interval_s"] == cloud.INTERVAL_MIN_S


def test_the_timers_run_pulls_every_due_session(fake, enabled):
    cloud.cloud_add(KEY, source="startup")
    cloud.cloud_add(KEY_B, source="startup")
    assert cli.main(["cloud", "pull"]) == 0
    assert sorted(call["session"] for call in fake.calls("start")) == sorted([KEY, KEY_B])
    assert cli.main(["cloud", "pull"]) == 0
    assert len(fake.calls("start")) == 2


def test_a_failed_pull_exits_1(fake, enabled, capsys):
    fake.scenario(copies=0, stderr="made-up failure\n", exit=1, answer=None)
    assert cli.main(["cloud", "pull", KEY]) == 1
    assert "refused" in capsys.readouterr().out
    fake.scenario(copies=0, stderr="Session not found\n", exit=1, answer=None)
    assert cli.main(["cloud", "pull", KEY]) == 0


def test_the_timers_script_exits_1_when_a_pull_failed(fake, enabled):
    from moxi_sessions import cloudcli

    cloud.cloud_add(KEY, source="startup")
    fake.scenario(copies=0, stderr="made-up failure\n", exit=1, answer=None)
    assert cloudcli.timer_main(["--due"]) == 1


# --- the locks --------------------------------------------------------------------------

def _pull_child(key: str) -> subprocess.Popen:
    """`moxi sessions cloud pull KEY` in a process of its own."""
    code = "import sys\nfrom moxi_sessions import cli\nsys.exit(cli.main(sys.argv[1:]))\n"
    return subprocess.Popen([sys.executable, "-c", code, "cloud", "pull", key],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_one_pull_runs_at_a_time(fake, enabled):
    fake.scenario(sleep_after_s=1.0)
    children = [_pull_child(KEY), _pull_child(KEY_B)]
    try:
        for child in children:
            out, err = child.communicate(timeout=60)
            assert child.returncode == 0, err
    finally:
        for child in children:
            child.kill()
    spans = {}
    for call in fake.calls():
        if call["event"] in ("start", "end"):
            spans.setdefault(call["session"], {})[call["event"]] = call["at"]
    (a_start, a_end), (b_start, b_end) = sorted(
        (span["start"], span["end"]) for span in spans.values())
    assert a_end <= b_start


def test_a_list_write_completes_while_a_pull_holds_the_pull_lock(fake, enabled):
    cloud.cloud_add(KEY, source="startup")
    fake.scenario(sleep_after_s=3.0)
    done: list[cloudpull.Pulled] = []
    puller = threading.Thread(target=lambda: done.append(cloudpull.pull(KEY, wait_s=WAIT_S)))
    puller.start()
    try:
        wait_for(lambda: fake.calls("wrote"), PROC_WAIT_S, what="the fake to write its copy")
        began = time.monotonic()
        cloud.cloud_add(KEY_B, source="hand")
        cloud.cloud_add(KEY, source="hand")
        assert time.monotonic() - began < 2.0
        assert not done
    finally:
        puller.join(60)
    assert done[0].answer == cloud.OK
    assert cloud.entry_for(KEY)["sources"] == ["startup", "hand"]
    assert cloud.entry_for(KEY_B) is not None


def test_remove_waits_for_a_merge_of_the_same_session(fake, enabled):
    cloud.cloud_add(KEY, source="hand")
    fake.scenario(sleep_after_s=2.0)
    child = _pull_child(KEY)
    try:
        wait_for(lambda: fake.calls("wrote"), PROC_WAIT_S, what="the fake to write its copy")
        entry = cloudpull.remove(KEY)
        assert entry is not None and entry["key"] == KEY
        assert child.wait(60) == 0
    finally:
        child.kill()
        child.communicate()
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert cloud.entry_for(KEY) is None


def test_a_leftover_the_last_purge_removes_is_no_leftover(fake):
    cloud.pull_dir().mkdir(parents=True, exist_ok=True)
    left = leftover_copy(fake, cloud_session("old", 2))
    fake.scenario(purge_keeps=1)
    pulled = pull()
    assert pulled.answer == cloud.OK
    assert uuids(stored_lines()) == uuids(cloud_session())
    assert not left.exists()
    assert pulled.leftover is None and cloud.read_list()["leftover"] is None


def test_a_copy_is_found_by_the_systems_clock_whatever_clock_keeps_the_list(fake):
    cloud.cloud_add(KEY, source="hand")
    later = time.time() + 86400
    pulled = cloudpull.pull(KEY, wait_s=WAIT_S, now=lambda: later)
    assert pulled.answer == cloud.OK
    assert cloud.entry_for(KEY)["last_pull_at"] == cloud.now_stamp(later)


def test_a_refused_pull_exits_1(fake, enabled):
    fake.scenario(copies=0, stderr="Error: invalid session ID\n", exit=1, answer=None)
    assert cli.main(["cloud", "pull", KEY]) == 1


# --- the store --------------------------------------------------------------------------

def test_both_forms_and_every_pull_reach_one_stored_copy(fake, enabled):
    suffix = KEY.removeprefix("session_")
    assert cloudpull.cloud_pull(f"cse_{suffix}")[0].answer == cloud.OK
    fake.scenario(cloud=cloud_session("c", 6))
    [second] = cloudpull.cloud_pull(f"https://claude.ai/code/{KEY}?from=made-up")
    assert (second.answer, second.written, second.new_lines) == (cloud.OK, "rewrite", 2)
    [third] = cloudpull.cloud_pull(KEY)
    assert (third.answer, third.written, third.new_lines) == (cloud.OK, "same", 0)
    assert [call["session"] for call in fake.calls("start")] == [KEY, KEY, KEY]
    local_ids = {Path(call["copies"][0]).stem for call in fake.calls("wrote")}
    assert len(local_ids) == 3
    assert cloud.parse(f"cse_{suffix}") == (KEY, "cse")
    assert list(cloud.store_dir().glob("*.jsonl")) == [cloud.store_path(cloud.store_id(KEY))]
    assert uuids(stored_lines()) == uuids(cloud_session("c", 6))
    assert {line["sessionId"] for line in stored_lines()} == {cloud.store_id(KEY)}
    assert [(entry["key"], entry["form"]) for entry in cloud.entries()] == [(KEY, "cse")]


def test_a_store_that_cant_be_replaced_fails_the_pull_and_stays_as_it_was(fake, monkeypatch):
    from moxi import files

    fake.scenario(cloud=[*cloud_session("c", 2, summary=False),
                         cloud_line("c-wait", "c-001", minute=2)])
    assert pull().answer == cloud.OK
    path = cloud.store_path(cloud.store_id(KEY))
    before = path.read_bytes()
    fake.scenario(cloud=[*cloud_session("c", 2, summary=False),
                         cloud_line("c-wait", "c-001", minute=2,
                                    text="made-up text, and more of it")])

    replace = files.replace

    def refuse(src, dst):
        if Path(dst) == path:
            raise PermissionError(13, "made-up: a reader holds the file", str(dst))
        replace(src, dst)

    monkeypatch.setattr(files, "replace", refuse)
    pulled = pull(add=False)
    assert pulled.answer == cloud.FAILED
    assert pulled.line.startswith("the store couldn't be written")
    assert path.read_bytes() == before
    assert list(fake.projects.glob("*/*.jsonl")) == []


def test_a_session_removed_before_its_pull_is_not_pulled_or_stored(fake, enabled,
                                                                    monkeypatch):
    cloud.cloud_add(KEY, source="startup")
    cloud.cloud_add(KEY_B, source="startup")
    settle_due = cloudpull.settle_due

    def then_remove(**kwargs):
        due = settle_due(**kwargs)
        cloudpull.remove(KEY)
        return due

    monkeypatch.setattr(cloudpull, "settle_due", then_remove)
    pulled = cloudpull.cloud_pull()
    assert [p.key for p in pulled] == [KEY_B]
    assert [call["session"] for call in fake.calls("start")] == [KEY_B]
    assert not cloud.store_path(cloud.store_id(KEY)).exists()
    assert cloud.entry_for(KEY) is None
    gone = cloudpull.pull(KEY, wait_s=WAIT_S)
    assert (gone.answer, gone.line) == (cloud.FAILED, cloudpull.NOT_LISTED)
