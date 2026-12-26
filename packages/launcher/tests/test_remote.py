"""A launch, and a read, on another machine: `run --machine`, `show`, `log` and `signins`
with `--machine`, through the stand-in ssh (`launcher_fake_ssh.py`), which runs the far
`serve` for real under a root of its own and fails in ssh's ways. No test reaches a host."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys

import pytest
from moxi import modules
from moxi_dev.testing import wait_for

import launcher_fake_turns as fake_turns
from launcher_remote_kit import Machines, far_db, write_harness
from moxi_launcher import cli, listing, remote, store

posix_harness = pytest.mark.skipif(
    sys.platform == "win32", reason="the far headless run starts the stand-in harness "
    "through its waiter, whose .cmd shim this test doesn't follow on Windows")

#: The system's name as a report of this machine prints it: the rig's far machine is this
#: one.
HERE_SYSTEM = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Linux")


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    found = Machines(tmp_path)
    bin_dir = tmp_path / "bin"
    write_harness(bin_dir, "codex")
    write_harness(bin_dir, "claude")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_HARNESS_RUNS", str(tmp_path / "runs-seen"))
    return found


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def far_rows(there):
    conn = sqlite3.connect(far_db(there))
    try:
        return conn.execute("SELECT request_id, state, values_json FROM launches").fetchall()
    finally:
        conn.close()


@posix_harness
def test_a_headless_launch_runs_there_and_its_log_reads_it(rig, capsys, tmp_path):
    there = rig.add("box-a")
    work = there / "work"
    work.mkdir(parents=True)
    brief = tmp_path / "fix.md"
    brief.write_text("quotes \" ' % ^ & $ and café", encoding="utf-8")
    did = declared()
    code, out, err = run(capsys, "run", "--machine", "BOX-A", "--harness", "codex",
                         "--target", "headless", "--declaration", did, "--cwd", str(work),
                         "--brief-file", str(brief), "--request-id", "r-remote-1")
    assert code == 0, err
    assert out.splitlines() == [
        f"launched on box-a: headless, codex, request r-remote-1, pid "
        f"{out.split('pid ')[1].split()[0]}",
        "follow it: moxi launcher log --machine box-a"]
    [call] = rig.calls()
    sent = json.loads(call["stdin"])
    assert sent["words"] == ["--harness", "codex", "--target", "headless", "--cwd",
                             str(work), "--brief"]
    assert sent["brief"] == brief.read_text(encoding="utf-8")
    assert sent["request_id"] == "r-remote-1" and sent["v"] == 1 and sent["verb"] == "run"
    assert set(sent) == {"v", "verb", "words", "brief", "request_id", "from", "to"}
    assert did not in call["stdin"] and declaration(did).request_id == "r-remote-1"
    assert sent["to"] == "box-a"
    words = call["words"]
    assert words[-2:] == ["box-a.host", "moxi launcher serve"]
    assert "ServerAliveInterval=15" in words and "ServerAliveCountMax=4" in words
    [(rid, state, values)] = far_rows(there)
    assert rid == "r-remote-1" and state == "started"
    assert json.loads(values)["from_machine"]
    # The far side hides the installed turns as this one does: codex exec, not turns' host.
    assert json.loads(values)["mode"] == "exec"
    wait_for(lambda: "ended" in run(capsys, "log", "--machine", "box-a")[1], timeout=30)
    code, out, err = run(capsys, "log", "--machine", "box-a", "--json")
    [row] = [json.loads(line) for line in out.splitlines()]
    assert row["machine"] == "box-a" and row["run"] == "ended" and row["run_status"] == 0
    code, out, err = run(capsys, "show", "r-remote-1", "--machine", "box-a", "--json")
    assert code == 0, err
    assert json.loads(out)["request_id"] == "r-remote-1"
    # The same id again, with its declaration, starts nothing twice.
    code, out, err = run(capsys, "run", "--machine", "box-a", "--harness", "codex",
                         "--target", "headless", "--cwd", str(work), "--brief", "x",
                         "--declaration", did, "--request-id", "r-remote-1")
    assert code == 0 and "nothing started again" in out
    assert len(far_rows(there)) == 1


def declared(name: str = "far-helper") -> str:
    """A declaration made here, unused; its id."""
    conn = store.connect()
    try:
        return store.add_declaration(conn, name=name, by="lead", owner="none",
                                     kind="one-off", seat=False, new=True).declaration_id
    finally:
        conn.close()


def declaration(did: str):
    conn = store.connect()
    try:
        return store.get_declaration(conn, did)
    finally:
        conn.close()


# -- this side's refusals, before any session -----------------------------------------------


def test_machines_absent_is_refused_naming_its_install(rig, capsys, monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        real("no-such-module-here") if name == "machines" else real(name, **kw)))
    code, _, err = run(capsys, "run", "--machine", "box-a", "--target", "headless")
    assert code == 3 and "[no-machines]" in err and "hint: moxi install machines" in err


@pytest.mark.parametrize("argv, code, mark", [
    (["run", "--machine", "nope", "--brief", "x"], 3, "[no-machine]"),
    (["run", "--machine", "lab", "--brief", "x"], 3, "[not-reached]"),
    (["run", "--machine", "box-a", "--target", "terminal"], 2, "[remote-terminal]"),
    (["run", "--machine", "box-a", "--target=terminal"], 2, "[remote-terminal]"),
    (["run", "--request-id", "r1", "--brief", "x"], 2, "--request-id goes with --machine"),
    (["log", "--machine", "lab"], 3, "[not-reached]"),
    (["signins", "--machine", "nope"], 3, "[no-machine]"),
    (["show", "r1", "--machine", "nope"], 3, "[no-machine]"),
])
def test_what_the_record_and_the_words_show_is_refused_before_any_session(
        rig, capsys, argv, code, mark):
    rig.add("box-a")
    rig.add("lab", reach="none")
    got, _, err = run(capsys, *argv)
    assert got == code and mark in err
    assert rig.calls() == []


def test_a_declaration_unknown_or_used_here_is_refused_before_any_session(rig, capsys):
    rig.add("box-a")
    code, _, err = run(capsys, "run", "--machine", "box-a", "--declaration", "nosuch",
                       "--brief", "x")
    assert code == 3 and "[declaration-unknown]" in err
    did = declared()
    conn = store.connect()
    try:
        assert store.use_declaration(conn, did, "r-other")
    finally:
        conn.close()
    code, _, err = run(capsys, "run", "--machine", "box-a", f"--declaration={did}",
                       "--brief", "x")
    assert code == 3 and "[declaration-used]" in err and "launch r-other" in err
    assert rig.calls() == []


def test_show_there_takes_an_id_and_names_the_log_there_for_one_it_lacks(rig, capsys):
    rig.add("box-a")
    with pytest.raises(SystemExit) as raised:
        cli.main(["show", "--machine", "box-a"])
    assert raised.value.code == 2
    assert "moxi launcher log --machine box-a lists them" in capsys.readouterr().err
    assert rig.calls() == []
    code, _, err = run(capsys, "show", "no-such-launch", "--machine", "box-a")
    assert code == 3 and "[not-launched]" in err, err
    assert "hint: moxi launcher log --machine box-a lists box-a's launches" in err


def test_a_record_that_cant_be_read_is_bad_config(rig, capsys):
    rig.tables = ["[machines.box-a]\nos = 'plan9'\n"]
    rig.save()
    code, _, err = run(capsys, "run", "--machine", "box-a", "--brief", "x")
    assert code == 3 and "[bad-config]" in err


def test_no_ssh_client_here_is_refused(rig, capsys):
    rig.tables = ['[machines.box-a]\nos = "linux"\nssh = ["/no/such/ssh-client"]\n']
    rig.save()
    code, _, err = run(capsys, "run", "--machine", "box-a", "--brief", "x")
    assert code == 3 and "[no-ssh-client]" in err


def test_the_words_read_a_brief_file_here_and_warn_of_a_home_path(tmp_path):
    brief = tmp_path / "b.md"
    brief.write_text("do it", encoding="utf-8")
    home = tmp_path / "home"
    work = home / "w"
    added = home / "x"
    later = home / "z"
    got = remote.run_words(["--cwd", str(work), "--brief-file", str(brief),
                            f"--add-dir={added}", "--", "--cwd", str(later)],
                           "mac-c", home=str(home))
    assert got.words == ("--cwd", str(work), "--brief", f"--add-dir={added}", "--",
                         "--cwd", str(later))
    assert got.brief == "do it"
    assert got.warnings == tuple(
        f"{v} is a path under this machine's home folder; if you meant mac-c's home, "
        "quote the ~ (--cwd '~/work')" for v in (work, added))


def test_split_machine_takes_out_only_its_two_flags():
    assert remote.split_machine(["--machine", "a", "--x", "--request-id=r", "--", "--machine",
                                 "b"]) == ("a", "r", ["--x", "--", "--machine", "b"])


# -- the exchange ---------------------------------------------------------------------------


@pytest.fixture
def short(monkeypatch):
    monkeypatch.setattr(remote, "END_AFTER_S", 1)


@pytest.mark.parametrize("entry, code, mark", [
    ({"fail": "connect"}, 75, "[not-answering]"),
    ({"hang": True}, 75, "[not-answering]"),
    ({"cut": "ack"}, 75, "[answer-lost]"),
    ({"cut": "ack-hang"}, 75, "[answer-lost]"),
    ({"no_moxi": True}, 3, "[no-moxi-there]"),
    ({"no_launcher": True}, 3, "[no-launcher-there]"),
    ({"old": True}, 3, "[launcher-too-old-there]"),
    ({"cut": "quiet", "old_version": "0.1.2"}, 3, "[launcher-too-old-there]"),
    ({"cut": "quiet"}, 1, "[no-answer-there]"),
    ({"speaks": 2}, 3, "[launcher-too-new-there]"),
])
def test_each_end_of_a_run_session_reads_as_the_rule_says(rig, capsys, short, entry, code,
                                                          mark):
    rig.add("box-a", timeout_s=0.5, **entry)
    got, _, err = run(capsys, "run", "--machine", "box-a", "--target", "headless",
                      "--brief", "x", "--cwd", "/srv/w", "--request-id", "r-9")
    assert got == code and mark in err, err
    if mark in ("[not-answering]", "[answer-lost]"):
        assert "request r-9" in err and "--request-id r-9" in err


@pytest.mark.parametrize("entry, words, used", [
    ({"fail": "connect"}, ["--cwd", "/srv/w"], False),
    ({"cut": "ack"}, ["--cwd", "/srv/w"], True),
    ({}, ["--harness", "codex", "--cwd", "relative/w"], False),
])
def test_a_declaration_is_not_sent_and_stays_used_only_where_a_launch_may_be(
        rig, capsys, short, entry, words, used):
    rig.add("box-a", timeout_s=0.5, **entry)
    did = declared()
    code, _, err = run(capsys, "run", "--machine", "box-a", "--declaration", did,
                       "--target", "headless", "--brief", "x", *words,
                       "--request-id", "r-d1")
    assert code != 0, err
    [call] = rig.calls()[:1]
    assert "--declaration" not in json.loads(call["stdin"])["words"]
    assert did not in call["stdin"] and "takes no --declaration" not in err
    assert declaration(did).request_id == ("r-d1" if used else None)


def test_a_read_that_loses_its_answer_names_no_request(rig, capsys, short):
    rig.add("box-a", timeout_s=0.5, cut="ack")
    code, _, err = run(capsys, "log", "--machine", "box-a")
    assert code == 75 and "[answer-lost]" in err and "--request-id" not in err


def test_a_banner_and_crlf_lines_are_read_past(rig, capsys):
    rig.add("box-a", banner="Welcome to box-a {not json}", crlf=True)
    code, out, err = run(capsys, "log", "--machine", "box-a")
    assert code == 0, err


def test_read_line_skips_what_is_not_the_answer():
    assert remote.read_line(b'{"v": 1, "ack": "r"}\r\n') == {"v": 1, "ack": "r"}
    assert remote.read_line(b"Last login: today\r\n") is None
    assert remote.read_line(b'{"no": "v"}\n') is None


def test_the_ssh_session_starts_with_a_copy_of_this_process_s_env(monkeypatch):
    """The ssh client gets the environment the command was given, as a mapping of its
    own, as when the user types ssh."""
    import subprocess

    seen = []
    real = subprocess.Popen

    def popen(argv, *args, **kwargs):
        seen.append(kwargs.get("env"))
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setenv("REMOTE_SESSION_NOTE", "from-the-caller")
    code = ("import json, os, sys\nsys.stdin.read()\n"
            "print(json.dumps({'v': 1, 'note': os.environ.get('REMOTE_SESSION_NOTE')}))\n")
    with remote._Session([sys.executable, "-c", code], b"{}") as session:
        found = session.next_object(30)
        assert session.wait() == 0
    assert seen == [dict(os.environ)] and seen[0] is not os.environ
    assert found == {"v": 1, "note": "from-the-caller"}


# -- the far side ---------------------------------------------------------------------------


def test_serve_refuses_a_version_it_does_not_speak():
    from moxi_launcher import serve

    with pytest.raises(serve.Refused) as raised:
        serve.read_request(b'{"v": 2, "verb": "log", "words": []}')
    assert raised.value.answer["refused"] == "version"
    assert raised.value.answer["speaks"] == 1 and raised.value.answer["sent"] == 2


def test_serve_acknowledges_first_and_answers_in_ascii_on_the_kept_descriptor(tmp_path):
    import subprocess

    code = ("import subprocess, sys\nfrom moxi_launcher import serve\n"
            "kept = serve._answer_channel()\n"
            "subprocess.run([sys.executable, '-c', 'print(\"a child writes\")'])\n"
            "print('this process writes')\n"
            "serve._write(kept, {'v': 1, 'ack': 'r'})\n"
            "serve._write(kept, {'v': 1, 'exit_code': 0, 'out': ['caf\\u00e9']})\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60)
    assert done.stdout.decode("ascii").splitlines() == [
        '{"v": 1, "ack": "r"}', '{"v": 1, "exit_code": 0, "out": ["caf\\u00e9"]}']
    assert b"a child writes" in done.stderr and b"this process writes" in done.stderr


@pytest.mark.parametrize("value, system, ok", [
    ("C:\\work", "windows", True), ("\\\\srv\\share\\w", "windows", True),
    ("~\\work", "windows", True), ("/c/work", "windows", False),
    ("work", "windows", False), ("C:work", "windows", False),
    ("/srv/work", "linux", True), ("~/work", "macos", True), ("work", "linux", False),
    ("C:\\work", "linux", False),
])
def test_a_path_is_judged_against_the_far_system(value, system, ok):
    from moxi_launcher import serve

    assert serve.full_path(value, system) is ok
    fault = serve.path_fault(["--cwd", value], system=system)
    assert (fault is None) is ok
    if not ok:
        assert "[remote-path]" in fault[0] and f"({system})" in fault[0]


def test_the_far_lines_name_the_machine_as_the_request_calls_it(monkeypatch):
    from moxi_launcher import api, serve

    monkeypatch.setattr("platform.node", lambda: "host-7")
    asked = remote.request("run", ["--harness", "codex", "--cwd", "rel", "--brief", "x"],
                           to="box-a")
    assert asked["to"] == "box-a" and "to" not in remote.request("log", [])
    answer = serve.answer_request(serve.read_request(json.dumps(asked).encode()))
    assert "on box-a (" in answer["err"][0] and "[remote-path]" in answer["err"][0]
    del asked["to"]
    answer = serve.answer_request(asked)
    assert "on host-7 (" in answer["err"][0]
    assert api.here_name() == "host-7"
    with pytest.raises(serve.Refused):
        serve.read_request(json.dumps({**asked, "to": 7}).encode())


def test_the_brief_goes_where_the_words_left_its_place():
    from moxi_launcher import serve

    assert serve.with_brief(["--x", "--brief", "--y"], "b") == ["--x", "--brief", "b", "--y"]
    assert serve.with_brief(["--x", "--", "z"], "b") == ["--x", "--brief", "b", "--", "z"]


@pytest.mark.parametrize("words, mark", [
    (["--target", "headless", "--brief", "x"], "[remote-place]"),
    (["--cwd", "relative/w", "--brief", "x"], "[remote-path]"),
])
def test_serve_refuses_a_launch_with_no_place_or_a_relative_path(rig, capsys, words, mark):
    there = rig.add("box-a")
    code, _, err = run(capsys, "run", "--machine", "box-a", "--harness", "codex", *words)
    assert code == 3 and mark in err and "on box-a" in err, err
    assert not far_db(there).exists() or far_rows(there) == []


@pytest.mark.parametrize("presets, words, source", [
    ('[defaults]\ntarget = "terminal"\n', [], "[defaults] there"),
    ('[seat.far]\nharness = "codex"\ntarget = "terminal"\n', ["--seat", "far"],
     "a preset there"),
    (None, [], "the launcher's shipped default"),
])
def test_a_terminal_target_there_is_refused_naming_where_it_came_from(
        rig, capsys, presets, words, source):
    there = rig.add("box-a")
    (there / "work").mkdir(parents=True)
    if presets is not None:
        path = there / "moxi" / "config" / "launcher" / "presets.toml"
        path.parent.mkdir(parents=True)
        path.write_text(presets, encoding="utf-8")
    code, _, err = run(capsys, "run", "--machine", "box-a", "--harness", "codex", *words,
                       "--cwd", str(there / "work"))
    assert code == 3 and "[remote-terminal]" in err, err
    assert f"(the target came from {source})" in err


@pytest.mark.parametrize("state, code, mark", [
    ("out", 3, "[signed-out-there]"), ("in", 0, None)])
@pytest.mark.skipif(sys.platform == "win32" and shutil.which("node") is None,
                    reason="an npm shim runs node, which isn't on PATH")
def test_the_sign_in_is_read_at_launch_there(rig, capsys, monkeypatch, tmp_path, state,
                                             code, mark):
    write_harness(tmp_path / "bin", "codex", npm=True)
    there = rig.add("box-a")
    (there / "w").mkdir(parents=True)
    monkeypatch.setenv("FAKE_SIGNIN", state)
    got, out, err = run(capsys, "run", "--machine", "box-a", "--harness", "codex",
                        "--target", "headless", "--cwd", str(there / "w"), "--brief", "x")
    assert got == code, err
    if mark:
        assert "codex is not signed in on box-a:" in err and mark in err
        assert "user required: sign in to codex on box-a as" in err
        assert "run codex login there" in err
        assert not far_db(there).exists() or far_rows(there) == []


@posix_harness
def test_signins_there_finds_a_harness_in_its_search_dir(rig, capsys, monkeypatch,
                                                           tmp_path):
    there = rig.add("box-a")
    write_harness(there / ".local" / "bin", "grokless")
    search_dir = there / ".local" / "bin"
    write_harness(search_dir, "codex")
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable))
    code, out, err = run(capsys, "signins", "--machine", "box-a", "--harness", "codex",
                         "--harness", "claude", "--json")
    assert code == 0, err
    report = json.loads(out)
    by = {item["harness"]: item for item in report["harnesses"]}
    assert by["codex"]["state"] == "signed-in" and by["codex"]["search_dir"] == str(search_dir)
    assert by["claude"]["state"] == "not-installed"
    code, out, _ = run(capsys, "signins", "--machine", "box-a", "--harness", "claude")
    assert out.splitlines()[0] == f"box-a ({HERE_SYSTEM}):"
    assert "not installed" in out and str(search_dir) in out


# -- the list -------------------------------------------------------------------------------


def test_the_list_merges_machines_and_lines_those_that_did_not_answer(rig, capsys, short):
    rig.add("box-a")
    rig.add("win-b", timeout_s=0.5, fail="connect")
    rig.add("lab", reach="none")
    code, out, err = run(capsys, "log", "--all-machines")
    assert code == 0, err
    lines = out.splitlines()
    assert any(line.startswith("win-b  not answering: ssh could not reach win-b.host")
               for line in lines)
    assert "lab  not reached from here (reach none); not asked" in lines
    code, out, _ = run(capsys, "log", "--all-machines", "--json")
    items = [json.loads(line) for line in out.splitlines()]
    assert {"machine": "lab", "answered": False, "code": "not-reached"}.items() <= \
        next(i for i in items if i["machine"] == "lab").items()
    assert next(i for i in items if i["machine"] == "win-b")["code"] == "not-answering"


@posix_harness
def test_the_list_merges_here_and_two_answering_machines_newest_first(rig, capsys,
                                                                     tmp_path):
    work = tmp_path / "here-w"
    work.mkdir()
    code, _, err = run(capsys, "run", "--harness", "codex", "--target", "headless",
                       "--cwd", str(work), "--brief", "x")
    assert code == 0, err
    for name in ("box-a", "box-b"):
        there = rig.add(name)
        (there / "w").mkdir(parents=True)
        code, _, err = run(capsys, "run", "--machine", name, "--harness", "codex",
                           "--target", "headless", "--cwd", str(there / "w"), "--brief",
                           "x", "--request-id", f"r-{name}")
        assert code == 0, err
    code, out, err = run(capsys, "log", "--all-machines", "--json")
    assert code == 0, err
    items = [json.loads(line) for line in out.splitlines()]
    assert [(i["machine"], i["request_id"]) for i in items][:2] == [
        ("box-b", "r-box-b"), ("box-a", "r-box-a")]
    assert [i["machine"] for i in items[2:]] == [None]
    assert all(set(i) == set(listing.FIELDS) for i in items)
    code, out, _ = run(capsys, "log", "--all-machines")
    assert [line.split()[0] for line in out.splitlines()] == ["box-b", "box-a", "here"]
