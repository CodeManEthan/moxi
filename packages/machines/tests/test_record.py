"""The record: each machine's table checked, its defaults filled, read through the api."""

from __future__ import annotations

import pytest
from moxi import config, names

from machines_kit import write_record
from moxi_machines import api, record, settings


def check(text: str) -> None:
    settings.check_text(text)


def refused(text: str) -> config.ConfigError:
    with pytest.raises(config.ConfigError) as caught:
        check(text)
    assert isinstance(caught.value, api.RecordError) or caught.value.key == "machines"
    return caught.value


def test_an_empty_file_is_an_empty_record():
    write_record("")
    assert api.machines() == []
    assert api.machine("box-a") is None


def test_the_defaults_are_filled_for_a_machine_reached_by_ssh():
    write_record('[machines.box-a]\nos = "linux"\n')
    [box] = api.machines()
    assert (box.name, box.reach, box.host, box.ssh, box.connect_timeout_s, box.moxi,
            box.os, box.shell, box.path_form, box.roles) == (
        "box-a", "ssh", "box-a", ("ssh",), 10, "moxi", "linux", "posix", None, ())
    assert box.by_ssh and not box.is_test
    assert box.defaults == {"reach", "host", "ssh", "connect_timeout_s", "moxi", "shell",
                            "roles"}


@pytest.mark.parametrize("shell, path_form", [(None, "windows"), ("cmd", "windows"),
                                              ("powershell", "windows"), ("posix", "posix")])
def test_a_windows_machine_takes_cmd_and_a_path_form_from_its_shell(shell, path_form):
    line = f'shell = "{shell}"\n' if shell else ""
    write_record(f'[machines.win-b]\nos = "windows"\n{line}')
    [win] = api.machines()
    assert win.shell == (shell or "cmd") and win.path_form == path_form
    assert "path_form" in win.defaults


def test_every_field_given_is_kept_as_given():
    write_record('[machines.win-b]\nos = "windows"\nhost = "tester@win-b.example"\n'
                 'ssh = ["C:\\\\Program Files\\\\OpenSSH\\\\ssh.exe", "-p", "2222"]\n'
                 'connect_timeout_s = 2.5\nmoxi = \'C:\\Users\\tester\\moxi.exe\'\n'
                 'shell = "powershell"\npath_form = "posix"\nroles = ["test", "gpu"]\n')
    win = api.machine("WIN-B")
    assert win.ssh == ("C:\\Program Files\\OpenSSH\\ssh.exe", "-p", "2222")
    assert win.moxi == "C:\\Users\\tester\\moxi.exe"
    assert (win.host, win.connect_timeout_s, win.shell, win.path_form, win.roles) == (
        "tester@win-b.example", 2.5, "powershell", "posix", ("test", "gpu"))
    assert win.is_test and win.defaults == {"reach"}


def test_a_machine_not_reached_holds_only_its_name_system_paths_and_roles():
    write_record('[machines.lab-c]\nreach = "none"\nos = "windows"\nroles = ["backup"]\n'
                 '[machines.lab-d]\nreach = "none"\nos = "macos"\n')
    lab_c, lab_d = api.machines()
    assert (lab_c.reach, lab_c.host, lab_c.ssh, lab_c.connect_timeout_s, lab_c.moxi,
            lab_c.shell, lab_c.path_form) == ("none", None, None, None, None, None,
                                              "windows")
    assert not lab_c.by_ssh and lab_d.path_form is None
    assert lab_d.defaults == {"roles"}


def test_the_record_keeps_its_order():
    write_record('[machines.zed]\nos = "linux"\n[machines.alpha]\nos = "macos"\n')
    assert [m.name for m in api.machines()] == ["zed", "alpha"]


@pytest.mark.parametrize("key", record.SSH_KEYS)
def test_an_ssh_key_on_a_machine_not_reached_is_refused(key):
    value = {"host": '"h"', "ssh": '["ssh"]', "connect_timeout_s": "5", "moxi": '"moxi"',
             "shell": '"posix"'}[key]
    exc = refused(f'[machines.lab-c]\nreach = "none"\nos = "linux"\n{key} = {value}\n')
    assert exc.key == f"machines.lab-c.{key}"
    assert "moxi machines set lab-c --reach ssh" in exc.fix


@pytest.mark.parametrize("body, key, says", [
    ('os = "linux"\ncolour = "red"\n', "machines.m.colour", "is not a key of a machine"),
    ('os = "linux"\nreach = "tailnet"\n', "machines.m.reach", "not ssh or none"),
    ('host = "h"\n', "machines.m.os", "is missing"),
    ('os = "bsd"\n', "machines.m.os", "not a system"),
    ('os = "linux"\nhost = ""\n', "machines.m.host", "is not an ssh destination"),
    ('os = "linux"\nhost = 3\n', "machines.m.host", "is not an ssh destination"),
    ('os = "linux"\nmoxi = " "\n', "machines.m.moxi", "is not the command line"),
    ('os = "linux"\nssh = []\n', "machines.m.ssh", "non-empty list"),
    ('os = "linux"\nssh = "ssh"\n', "machines.m.ssh", "non-empty list"),
    ('os = "linux"\nssh = ["ssh", ""]\n', "machines.m.ssh", "non-empty list"),
    ('os = "linux"\nconnect_timeout_s = nan\n', "machines.m.connect_timeout_s", "above 0"),
    ('os = "linux"\nconnect_timeout_s = inf\n', "machines.m.connect_timeout_s", "above 0"),
    ('os = "linux"\nconnect_timeout_s = 0\n', "machines.m.connect_timeout_s", "above 0"),
    ('os = "linux"\nconnect_timeout_s = 86400.1\n', "machines.m.connect_timeout_s", "at most 86400"),
    ('os = "linux"\nconnect_timeout_s = 1e12\n', "machines.m.connect_timeout_s", "at most 86400"),
    (f'os = "linux"\nconnect_timeout_s = {"1" + "0" * 300}\n', "machines.m.connect_timeout_s",
     "at most 86400"),
    ('os = "linux"\nconnect_timeout_s = true\n', "machines.m.connect_timeout_s", "above 0"),
    ('os = "linux"\nconnect_timeout_s = "5"\n', "machines.m.connect_timeout_s", "above 0"),
    ('os = "linux"\nshell = "fish"\n', "machines.m.shell", "not a shell"),
    ('os = "linux"\npath_form = "posix"\n', "machines.m.path_form", "isn't Windows"),
    ('os = "windows"\npath_form = "unc"\n', "machines.m.path_form", "not windows or posix"),
    ('os = "linux"\nroles = "test"\n', "machines.m.roles", "not a list of role words"),
    ('os = "linux"\nroles = ["Test"]\n', "machines.m.roles", "not a list of role words"),
    ('os = "linux"\nroles = ["a b"]\n', "machines.m.roles", "not a list of role words"),
    ('os = "linux"\nroles = ["test", "gpu", "test"]\n', "machines.m.roles",
     "names test more than once"),
])
def test_each_bad_value_is_refused_naming_its_key(body, key, says):
    exc = refused(f"[machines.m]\n{body}")
    assert exc.key == key and says in exc.problem and exc.fix


def test_a_machine_that_is_not_a_table_is_refused():
    exc = refused('machines = { m = 3 }\n')
    assert exc.key == "machines.m" and "not a table" in exc.problem


@pytest.mark.parametrize("name", ["con", "Nul.box", "-box", "box.", "a" * 65, "box a"])
def test_a_name_outside_the_rule_is_refused_with_the_cores_fault(name):
    exc = refused(f'[machines."{name}"]\nos = "linux"\n')
    assert exc.key == f"machines.{name}"
    fault = names.portable_fault(name) or "characters long, past 64"
    assert fault in exc.problem
    assert names.PORTABLE_RULE in exc.fix


def test_a_name_of_64_characters_passes():
    check(f'[machines.{"a" * 64}]\nos = "linux"\n')


@pytest.mark.parametrize("raw, expected", [("86400", 86400), ("86400.0", 86400.0)])
def test_a_connect_timeout_at_the_bound_passes(raw, expected):
    write_record(f'[machines.box-a]\nos = "linux"\nconnect_timeout_s = {raw}\n')
    assert api.machine("box-a").connect_timeout_s == expected


def test_two_names_equal_ignoring_case_are_refused():
    exc = refused('[machines.Box-A]\nos = "linux"\n[machines.box-a]\nos = "linux"\n')
    assert exc.key == "machines.box-a" and "[machines.Box-A]" in exc.problem


def test_a_record_that_does_not_read_raises_record_error_naming_the_file():
    path = write_record('[machines.m]\nos = "bsd"\n')
    with pytest.raises(api.RecordError) as caught:
        api.machines()
    assert caught.value.file == str(path) and caught.value.key == "machines.m.os"
    write_record("[machines\n")
    with pytest.raises(api.RecordError) as caught:
        api.machine("m")
    assert caught.value.file == str(path)
