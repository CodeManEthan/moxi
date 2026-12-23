"""The profile-open guard on PowerShell shell calls: Pi's `powershell` tool on every
system, and on Windows Codex's shell call and Claude Code's Bash, which turns reads as
PowerShell there too."""

from __future__ import annotations

import sys

import pytest


@pytest.fixture
def ps(guarded):
    """`guarded` with a PowerShell tool call: Pi's `powershell`."""
    def decide(command, **kw):
        return guarded(command, harness="pi", tool="powershell", **kw)

    decide.home = guarded.home
    decide.store = guarded.store
    decide.places = guarded.places
    decide.register = guarded.register
    decide.config = f"'{guarded.places.config_file}'"
    decide.state = f"'{guarded.places.state_dir}'"
    return decide


def test_a_change_to_the_config_file_is_refused_and_a_read_passes(ps):
    assert "config file" in ps(f"Remove-Item {ps.config}")
    assert ps(f"Set-Content -Path {ps.config} -Value x")
    assert ps(f"ri {ps.config}")
    assert ps(f"Get-Content {ps.config}") is None
    assert ps(f"gc {ps.config} | Select-String profile") is None
    assert ps(f"Select-String -Path {ps.config} -Pattern work") is None


def test_a_write_redirect_into_state_is_refused(ps):
    assert ps(f"'x' > {ps.config}")
    assert ps(f"Get-Date *> {ps.config}")
    assert ps(f"'x' > '{ps.home / 'notes.txt'}'") is None


def test_a_recursive_removal_above_state_is_refused_and_home_work_passes(ps):
    home = ps.home
    assert ps(f"Remove-Item -Recurse -Force '{home}'")
    assert ps(f"Remove-Item '{home}' -Recurse")
    assert ps(f"Remove-Item -Recurse -Force '{home / 'project'}'") is None
    assert ps(f"Remove-Item '{home / 'notes.txt'}'") is None
    assert ps(f"Get-ChildItem '{home}'") is None


def test_a_copy_reaches_the_destination_joined_to_the_source_s_name(ps):
    home = ps.home
    above = home / ps.places.config_file.relative_to(home).parts[0]
    assert ps(f"Copy-Item -Recurse src/* '{above}'")
    assert ps(f"Move-Item '{above}' old-config")
    assert ps(f"Copy-Item notes.txt '{home}'") is None


def test_the_person_s_verbs_pass_and_config_changes_are_refused(ps):
    assert ps("moxi browsers open work https://example.com") is None
    assert ps("moxi browsers retire work") is None
    assert ps("moxi config set browsers guard.profile_open false")


def test_a_browsers_call_behind_a_loader_variable_is_refused(ps):
    assert ps("$env:PYTHONPATH = 'C:/x'; moxi browsers open work")
    assert ps("$env:PYTHONPATH = 'src'; pytest tests") is None


def test_an_engine_launch_on_a_registered_store_is_refused(ps):
    store = ps.store
    assert ps(f"Start-Process chrome -ArgumentList '--user-data-dir={store}'")
    assert ps(f"& chrome --user-data-dir='{store}'")
    assert ps("Start-Process chrome -ArgumentList '--user-data-dir=C:/throwaway'") is None


def test_an_archive_of_a_registered_store_is_refused(ps):
    assert ps(f"Compress-Archive -Path '{ps.store}' -DestinationPath out.zip")
    assert ps(f"Compress-Archive -Path '{ps.home / 'project'}' -DestinationPath out.zip") \
        is None


def test_inline_code_naming_the_config_is_refused(ps):
    assert ps(f"python -c \"import os; os.remove(r'{ps.places.config_file}')\"")
    assert ps("python -c 'print(1)'") is None


def test_every_call_of_a_session_is_judged_alike(ps):
    for _ in range(3):
        assert ps("Get-ChildItem") is None
        assert ps(f"Remove-Item {ps.config}")


@pytest.mark.skipif(sys.platform != "win32", reason="Codex and Claude read PowerShell on "
                    "Windows only")
def test_codex_and_claude_on_windows_are_read_as_powershell(guarded):
    config = f"'{guarded.places.config_file}'"
    assert guarded(f"Remove-Item {config}", harness="codex")
    assert guarded(f"Remove-Item {config}", harness="claude")
    assert guarded(f"Get-Content {config}", harness="codex") is None


def test_a_bare_launch_is_judged_on_the_engine_s_own_store(ps, make_store):
    from moxi_browsers import engines

    own = next(path for engine, path in engines.own_stores(ps.places) if engine == "chrome")
    assert ps("Start-Process chrome") is None
    ps.register("mine", make_store(own, {"Default": []}))
    assert "default store" in (ps("Start-Process chrome") or "")
    assert "default store" in (ps("& chrome --new-window") or "")
    assert ps("& chrome --version") is None
