"""The profile-open guard on cmd: OpenCode's shell call on Windows, which turns reads as
both PowerShell and cmd, so a refusal in either dialect refuses the call."""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="cmd is read on Windows only")


@pytest.fixture
def cmd(guarded):
    """`guarded` with OpenCode's shell call."""
    def decide(command, **kw):
        return guarded(command, harness="opencode", tool="bash", **kw)

    decide.home = guarded.home
    decide.store = guarded.store
    decide.config = f'"{guarded.places.config_file}"'
    return decide


def test_a_change_to_the_config_file_is_refused_and_a_read_passes(cmd):
    assert "config file" in cmd(f"del {cmd.config}")
    assert cmd(f"echo x > {cmd.config}")
    assert cmd(f"type {cmd.config}") is None
    assert cmd(f"findstr profile {cmd.config}") is None


def test_a_recursive_removal_above_state_is_refused_and_home_work_passes(cmd):
    home = cmd.home
    assert cmd(f'rd /s /q "{home}"')
    assert cmd(f'rmdir /s /q "{home / "AppData"}"')
    assert cmd(f'del /s /q "{home}\\*"')
    assert cmd(f'rd /s /q "{home / "project"}"') is None
    assert cmd(f'del "{home / "notes.txt"}"') is None


def test_a_mirror_or_a_nameless_copy_above_state_is_refused(cmd):
    home = cmd.home
    assert cmd(f'robocopy src "{home}" /MIR')
    assert cmd(f'xcopy src "{home / "AppData"}" /s /e')
    assert cmd(f'robocopy src "{home / "out"}" /MIR') is None


def test_the_person_s_verbs_pass_and_loader_variables_are_refused(cmd):
    assert cmd("moxi browsers open work https://example.com") is None
    assert cmd("set PYTHONPATH=C:\\x && moxi browsers open work")
    assert cmd("moxi config set browsers guard.profile_open false")


def test_an_engine_start_on_a_registered_store_is_refused(cmd):
    assert cmd(f'start chrome --user-data-dir="{cmd.store}"')
    assert cmd('start chrome --user-data-dir="C:\\throwaway"') is None


def test_a_copy_of_a_registered_store_is_refused(cmd):
    assert cmd(f'copy "{cmd.store / "Local State"}" C:\\copy')
    assert cmd(f'xcopy "{cmd.store}" C:\\copy /s /e')
