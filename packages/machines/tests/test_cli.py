"""`moxi machines`: add, set, remove, list, show and check, with `--json` and the exit
codes. Every write goes through `moxi.config`. A stand-in ssh answers for the hosts."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib

import pytest

from machines_kit import (FakeSsh, config_file, history, linux, macos, powershell,
                          short_lock_wait, write_record)
from moxi_machines import acts, api, cli


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


@pytest.fixture
def fake(tmp_path):
    return FakeSsh(tmp_path, {"box-a": linux(), "mac-b": macos(),
                              "win-c": powershell(), "gone": {"fail": "connect"}})


def ssh_flags(fake) -> list[str]:
    return [flag for word in fake.words for flag in ("--ssh", word)]


# --- add -------------------------------------------------------------------------------

def test_add_fills_os_and_shell_from_the_machine(capsys, fake):
    code, out, err = run(capsys, "add", "win-c", *ssh_flags(fake), "--role", "test")
    assert code == 0, err
    win = api.machine("win-c")
    assert (win.os, win.shell, win.path_form, win.roles) == ("windows", "powershell",
                                                            "windows", ("test",))
    assert out.startswith("win-c\n") and "  os " in out
    text = config_file().read_text()
    assert "[machines.win-c]" in text and 'os = "windows"' in text
    assert 'shell = "powershell"' in text and "path_form" not in text
    assert [line["key"] for line in history()][-1:] == ["machines"]


def test_a_flag_that_differs_from_the_machine_is_kept_with_a_warning(capsys, fake):
    code, _, err = run(capsys, "add", "mac-b", *ssh_flags(fake), "--os", "linux")
    assert code == 0
    assert "warning: --os linux is kept, but mac-b answered macos" in err
    assert api.machine("mac-b").os == "linux"


def test_a_machine_that_does_not_answer_is_added_with_os_and_refused_without(capsys, fake):
    code, _, err = run(capsys, "add", "gone", *ssh_flags(fake))
    assert code == 3
    assert "gone doesn't answer: ssh could not reach gone" in err
    assert "fix: give --os, or fix the reach and add again" in err
    assert api.machine("gone") is None
    code, _, err = run(capsys, "add", "gone", *ssh_flags(fake), "--os", "linux", "--json")
    assert code == 0
    assert "note: gone didn't answer" in err
    assert api.machine("gone").os == "linux"


def test_no_check_asks_nothing_and_needs_os(capsys, fake):
    code, _, err = run(capsys, "add", "box-a", *ssh_flags(fake), "--no-check")
    assert code == 2 and "--no-check needs --os" in err
    code, _, _ = run(capsys, "add", "box-a", *ssh_flags(fake), "--no-check", "--os", "linux")
    assert code == 0 and fake.calls() == []


def test_add_refuses_a_name_the_record_holds_ignoring_case(capsys, fake):
    write_record('[machines.box-a]\nos = "linux"\n')
    code, _, err = run(capsys, "add", "BOX-A", "--no-check", "--os", "linux")
    assert code == 3 and "already holds machine box-a" in err
    assert "moxi machines set box-a" in err


def test_add_refuses_a_name_outside_the_rule(capsys):
    code, _, err = run(capsys, "add", "con", "--no-check", "--os", "linux")
    assert code == 2 and "is not a machine name" in err
    assert not config_file().exists()


def test_add_reach_none_asks_nothing_needs_os_and_refuses_ssh_flags(capsys, fake):
    code, _, err = run(capsys, "add", "lab-pc", "--reach", "none")
    assert code == 2 and "--reach none needs --os" in err
    for flags in (["--host", "lab"], ["--moxi", "moxi"], ["--shell", "cmd"],
                  ["--connect-timeout-s", "3"], ["--ssh", "ssh"], ["--no-check"]):
        code, _, err = run(capsys, "add", "lab-pc", "--reach", "none", "--os", "windows",
                           *flags)
        assert code == 2, flags
        assert f"{flags[0]} say how ssh reaches a machine" in err
    code, out, _ = run(capsys, "add", "lab-pc", "--reach", "none", "--os", "windows",
                       "--role", "backup", "--json")
    assert code == 0 and fake.calls() == []
    shown = json.loads(out)
    assert (shown["reach"], shown["host"], shown["path_form"], shown["roles"]) == (
        "none", None, "windows", ["backup"])


def test_a_refused_write_leaves_the_file_as_it_was(capsys):
    path = write_record('# mine\n[machines.box-a]\nos = "linux"\n')
    before = path.read_bytes()
    code, _, err = run(capsys, "add", "box-b", "--no-check", "--os", "linux", "--role",
                       "Not A Role")
    assert code == 2 and "roles" in err
    assert path.read_bytes() == before


HOLD = ("import sys, time\nfrom moxi import files\n"
        "with files.lock(sys.argv[1]):\n    print('held', flush=True)\n    time.sleep(30)\n")


def test_a_locked_file_exits_75(capsys, monkeypatch):
    path = write_record('[machines.box-a]\nos = "linux"\n')
    before = path.read_bytes()
    short_lock_wait(monkeypatch)
    holder = subprocess.Popen([sys.executable, "-c", HOLD, f"{path}.lock"],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline() == "held\n"
        code, _, err = run(capsys, "set", "box-a", "--role", "test")
    finally:
        holder.kill()
        holder.wait()
    assert code == 75 and "locked" in err
    assert path.read_bytes() == before


# --- set and remove --------------------------------------------------------------------

def test_set_changes_only_the_fields_given(capsys):
    write_record('# kept\n[machines.box-a]\nos = "linux"\nhost = "tester@box-a.example"\n'
                 'roles = ["test", "gpu"]\n')
    code, out, _ = run(capsys, "set", "BOX-A", "--role", "backup", "--json")
    assert code == 0
    shown = json.loads(out)
    assert (shown["name"], shown["host"], shown["roles"]) == (
        "box-a", "tester@box-a.example", ["backup"])
    assert config_file().read_text().startswith("# kept")
    code, _, _ = run(capsys, "set", "box-a", "--no-roles")
    assert code == 0 and api.machine("box-a").roles == ()


def test_set_with_nothing_to_change_or_an_unknown_name(capsys):
    write_record('[machines.box-a]\nos = "linux"\n')
    assert run(capsys, "set", "box-a")[0] == 2
    code, _, err = run(capsys, "set", "box-z", "--os", "linux")
    assert code == 3 and "has no machine box-z" in err
    assert run(capsys, "set", "box-a", "--role", "x", "--no-roles")[0] == 2


def test_set_reach_none_drops_the_ssh_keys_and_reach_ssh_gives_their_defaults(capsys):
    write_record('[machines.win-c]\nos = "windows"\nhost = "tester@win-c.example"\n'
                 'shell = "powershell"\nconnect_timeout_s = 3\n')
    assert run(capsys, "set", "win-c", "--reach", "none")[0] == 0
    win = api.machine("win-c")
    assert (win.reach, win.host, win.shell, win.path_form) == ("none", None, None,
                                                              "windows")
    code, _, err = run(capsys, "set", "win-c", "--host", "x")
    assert code == 2 and "--host say how ssh reaches a machine" in err
    assert run(capsys, "set", "win-c", "--reach", "ssh", "--host", "win-c.example")[0] == 0
    win = api.machine("win-c")
    assert (win.reach, win.host, win.shell, win.connect_timeout_s) == (
        "ssh", "win-c.example", "cmd", 10)


def test_set_off_windows_drops_the_path_form(capsys):
    write_record('[machines.box-a]\nos = "windows"\npath_form = "posix"\nshell = "posix"\n')
    assert run(capsys, "set", "box-a", "--os", "linux")[0] == 0
    assert "path_form" not in config_file().read_text()


def test_remove_prints_the_machine_as_it_was(capsys):
    write_record('[machines.box-a]\nos = "linux"\n[machines.box-b]\nos = "macos"\n')
    code, out, _ = run(capsys, "remove", "Box-A")
    assert code == 0 and out.startswith("removed machine box-a, which was:\nbox-a\n")
    assert [m.name for m in api.machines()] == ["box-b"]
    code, out, _ = run(capsys, "remove", "box-b", "--json")
    assert code == 0 and json.loads(out)["os"] == "macos"
    assert api.machines() == []
    assert run(capsys, "remove", "box-b")[0] == 3


# --- list and show ---------------------------------------------------------------------

RECORD = ('[machines.box-a]\nos = "linux"\nroles = ["test"]\n'
          '[machines.win-c]\nos = "windows"\nshell = "powershell"\n'
          'ssh = ["C:\\\\Program Files\\\\OpenSSH\\\\ssh.exe"]\nroles = ["test", "gpu"]\n'
          '[machines.lab-pc]\nreach = "none"\nos = "windows"\n')


def test_list_names_each_machine_with_its_command(capsys):
    write_record(RECORD)
    code, out, _ = run(capsys, "list")
    lines = out.splitlines()
    assert code == 0 and [line.split()[0] for line in lines] == ["box-a", "win-c", "lab-pc"]
    assert lines[0].split() == ["box-a", "Linux", "posix", "shell", "test", "ssh", "box-a"]
    assert lines[1].endswith('"C:\\Program Files\\OpenSSH\\ssh.exe" win-c')
    assert lines[2].endswith("not reached from here")
    code, out, _ = run(capsys, "list", "--role", "gpu", "--json")
    assert [m["name"] for m in json.loads(out)] == ["win-c"]
    code, out, _ = run(capsys, "list", "--role", "none-such")
    assert out == "no machine has the role none-such\n"


def test_list_with_no_machines(capsys):
    assert run(capsys, "list") == (0, "no machines recorded; moxi machines add NAME adds "
                                      "one\n", "")
    assert run(capsys, "list", "--json")[1] == "[]\n"


def test_show_marks_each_default(capsys):
    write_record(RECORD)
    code, out, _ = run(capsys, "show", "box-a")
    assert code == 0
    assert "  host              box-a  (default)" in out
    assert "  os                linux\n" in out
    code, out, _ = run(capsys, "show", "win-c", "--json")
    assert json.loads(out)["defaults"] == ["connect_timeout_s", "host", "moxi", "path_form",
                                          "reach"]
    assert run(capsys, "show", "box-z")[0] == 3


def test_a_record_that_does_not_read_is_an_error(capsys):
    write_record('[machines.box-a]\nos = "plan9"\n')
    for argv in (["list"], ["show", "box-a"], ["check"], ["remove", "box-a"],
                 ["set", "box-a", "--os", "linux"],
                 ["add", "box-b", "--no-check", "--os", "linux"]):
        code, _, err = run(capsys, *argv)
        assert code == 1, argv
        assert "moxi config machines check names the fix" in err


def test_asked_wrongly_exits_2(capsys):
    assert run(capsys, "add")[0] == 2
    assert run(capsys, "add", "box-a", "--connect-timeout-s", "0")[0] == 2
    assert run(capsys, "add", "box-a", "--no-check", "--os", "linux",
               "--connect-timeout-s", "86401")[0] == 2
    assert run(capsys, "add", "box-a", "--os", "plan9")[0] == 2


def test_connect_timeout_at_the_bound_round_trips_and_runs_in_check(capsys, fake):
    write_record(f'[machines.box-a]\nos = "linux"\n{fake.toml()}')
    for given, expected in (("86400", 86400), ("86399.5", 86399.5)):
        code, _, err = run(capsys, "set", "box-a", "--connect-timeout-s", given)
        assert code == 0, err
        raw = tomllib.loads(config_file().read_text())["machines"]["box-a"]["connect_timeout_s"]
        assert raw == expected and raw < 2**63
        assert api.machine("box-a").connect_timeout_s == expected
        code, out, err = run(capsys, "check", "box-a")
        assert code == 0, err
        assert out.startswith("box-a: answers in ")

    before = config_file().read_bytes()
    for bad in ("86400.1", "86401", "1e12", "1e300", "inf", "nan"):
        code, _, err = run(capsys, "set", "box-a", "--connect-timeout-s", bad)
        assert code == 2, bad
        assert config_file().read_bytes() == before


# --- check -----------------------------------------------------------------------------

def test_check_prints_a_line_each_and_fails_on_one_that_does_not_answer(capsys, fake):
    write_record(f'[machines.box-a]\nos = "linux"\n{fake.toml()}'
                 f'[machines.gone]\nos = "linux"\n{fake.toml()}'
                 '[machines.lab-pc]\nreach = "none"\nos = "windows"\n')
    code, out, _ = run(capsys, "check")
    lines = out.splitlines()
    assert code == 1
    assert lines[0].startswith("box-a: answers in ")
    assert lines[1].startswith("gone: doesn't answer: ssh could not reach gone")
    assert lines[2] == "lab-pc: not reached from here (reach none); not asked"
    code, out, _ = run(capsys, "check", "BOX-A", "lab-pc", "--json")
    assert code == 0
    assert [(r["name"], r["ok"]) for r in json.loads(out)] == [("box-a", True),
                                                              ("lab-pc", True)]
    assert run(capsys, "check", "box-z")[0] == 3


def test_check_with_no_machines(capsys):
    assert run(capsys, "check")[:2] == (0, "no machines recorded; moxi machines add NAME "
                                           "adds one\n")


def test_acts_are_not_the_read_api():
    assert not hasattr(api, "add") and callable(acts.add)
