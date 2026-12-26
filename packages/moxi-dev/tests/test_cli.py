"""The `moxi-dev` command reads the verb and hands the rest to that verb's module."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from moxi_dev import (cap, check, cli, contract, new, precheck, settle_changelogs, shots,
                      stamp, timed)


def test_help_lists_every_verb():
    exe = shutil.which("moxi-dev")
    assert exe, "moxi-dev is not installed in this environment"
    proc = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert all(verb in proc.stdout for verb in ("cap", "check", "contract", "new",
                                                "precheck", "settle-changelogs", "shots",
                                                "stamp", "timed"))


@pytest.mark.parametrize("verb, module", [("cap", cap), ("check", check),
                                          ("contract", contract),
                                          ("new", new), ("precheck", precheck),
                                          ("settle-changelogs", settle_changelogs),
                                          ("shots", shots), ("stamp", stamp),
                                          ("timed", timed)])
def test_each_verb_gets_the_arguments_after_it(monkeypatch, verb, module):
    seen = []
    monkeypatch.setattr(module, "main", lambda argv: seen.append(argv) or 7)
    assert cli.main([verb, "a", "--b"]) == 7
    assert seen == [["a", "--b"]]


def test_no_verb_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main([])
    assert stop.value.code == 2


@pytest.mark.parametrize("verb", ["rename", "nope"])
def test_an_unknown_verb_is_a_usage_error(capsys, verb):
    with pytest.raises(SystemExit) as stop:
        cli.main([verb, "--dry-run"])
    assert stop.value.code == 2
    assert f"invalid choice: '{verb}'" in capsys.readouterr().err


def test_contract_checks_a_module_dir_from_the_shell(tmp_path):
    exe = shutil.which("moxi-dev")
    assert exe, "moxi-dev is not installed in this environment"
    proc = subprocess.run([exe, "contract", "--staged", str(tmp_path)], capture_output=True,
                          text=True, timeout=60)
    assert proc.returncode == 2
    assert proc.stderr.startswith("moxi-dev contract: ")


def test_python_m_moxi_dev_is_the_command(tmp_path):
    """The scope's inner starts the check as `python -P -m moxi_dev check`."""
    proc = subprocess.run([sys.executable, "-P", "-m", "moxi_dev", "--help"],
                          capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "cap" in proc.stdout and "check" in proc.stdout


def test_the_command_loads_the_core_first_on_windows(tmp_path):
    """On Windows every verb runs with the core loaded, also one that starts `git` before
    it imports the core; elsewhere the command imports only what its verb needs."""
    shown = subprocess.run([sys.executable, "-P", "-c",
                            "import sys, moxi_dev.cli; print('moxi' in sys.modules)"],
                           capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.strip() == str(sys.platform == "win32")
