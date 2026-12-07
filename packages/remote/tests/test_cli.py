from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from moxi import paths

from moxi_remote import cli, settings

FAKE_SSH = Path(__file__).with_name("fake_ssh.py")


def write(module: str, text: str) -> Path:
    path = paths.Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def machine_text(tmp_path: Path, *, os_name: str | None = None,
                 reach: str = "ssh") -> tuple[str, Path]:
    log = tmp_path / "ssh.log"
    system = os_name or ("windows" if sys.platform == "win32" else
                         "macos" if sys.platform == "darwin" else "linux")
    ssh = json.dumps([sys.executable, str(FAKE_SSH), str(log)])
    return (f"[machines.box]\nos = {system!r}\nreach = {reach!r}\nssh = {ssh}\n", log)


def test_unknown_machine_is_refused_before_remote_settings_are_read(tmp_path, monkeypatch,
                                                                    capsys):
    write("machines", "")
    monkeypatch.setattr(settings, "read", lambda machine: pytest.fail("read remote config"))
    assert cli.main(["run", "missing", "--no-tree", "--", "true"]) == 125
    assert "moxi machines add missing" in capsys.readouterr().err


def test_machine_with_reach_none_names_the_fix(tmp_path, capsys):
    text, _ = machine_text(tmp_path, reach="none")
    text = "[machines.box]\nos = 'linux'\nreach = 'none'\n"
    write("machines", text)
    assert cli.main(["run", "box", "--no-tree", "--", "true"]) == 125
    assert "--reach ssh" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["work", "../moxi-work", "./moxi-work", "~/other"])
def test_work_dir_guard_refuses_unsafe_values(tmp_path, value):
    text, _ = machine_text(tmp_path)
    write("machines", text)
    write("remote", f"[machines.box]\nwork_dir = {value!r}\n")
    with pytest.raises(Exception) as found:
        settings.read(__import__("moxi_machines.api", fromlist=["machine"]).machine("box"))
    assert "work_dir" in str(found.value)


def test_remote_tables_match_the_canonical_machine_name_ignoring_case(tmp_path):
    text, _ = machine_text(tmp_path)
    write("machines", text)
    work_dir = tmp_path / "chosen" / "moxi-work"
    write("remote", f"[machines.BOX]\nwork_dir = {json.dumps(str(work_dir))}\n"
                    "[sweep]\nage_hours = 7\n")
    machine = __import__("moxi_machines.api", fromlist=["machine"]).machine("box")
    found = settings.read(machine)
    assert found.work_dir == str(work_dir)
    assert found.age_hours == 7


def test_command_forms_are_mutually_exclusive(capsys):
    assert cli.main(["run", "box", "--no-tree"]) == 2
    assert cli.main(["run", "box", "--no-tree", "--line", "x", "--", "x"]) == 2
    assert "give one of them" in capsys.readouterr().err


def test_env_name_is_portable(capsys):
    assert cli.main(["run", "box", "--no-tree", "--env", "not-a-name=x",
                     "--", "true"]) == 2
    assert "KEY=VALUE" in capsys.readouterr().err


def test_sweep_roles_defaults_to_test_and_takes_role_words(tmp_path):
    assert settings.sweep_roles() == ("test",)
    write("remote", '[sweep]\nroles = ["lane", "test", "lane"]\n')
    assert settings.sweep_roles() == ("lane", "test")
    settings.check_text('[sweep]\nroles = []\n')
    for bad in ('["Test"]', '["a b"]', '"test"'):
        with pytest.raises(Exception) as found:
            settings.check_text(f"[sweep]\nroles = {bad}\n")
        assert "sweep.roles" in str(found.value)


def test_sweep_takes_no_command_words(capsys):
    assert cli.main(["sweep", "box", "--", "true"]) == 2
    assert "takes no command" in capsys.readouterr().err
