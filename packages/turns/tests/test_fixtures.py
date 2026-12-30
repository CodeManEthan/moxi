"""The shared fixtures' own promises: where `turns_env` puts the runtime root, and that a
Codex app-server's socket under it fits Windows' limit."""

from __future__ import annotations

import os
from pathlib import PureWindowsPath

from moxi_dev.testing import short_root

from moxi_turns import protocol, unix_link


def test_turns_env_s_root_is_in_the_test_s_short_dir_not_pytest_s_temp_root(
        turns_env, tmp_path_factory, long_temp_root):
    # A socket under the runtime root must not grow with pytest's temp root, the user's
    # name or a run's counter, all of which are in the base temp's path.
    root = os.path.realpath(turns_env)
    short = os.path.realpath(long_temp_root or short_root())
    base = os.path.realpath(tmp_path_factory.getbasetemp())
    assert os.path.commonpath([root, short]) == short != root
    assert os.path.commonpath([root, base]) != base
    assert os.environ["MOXI_TURNS_RUNTIME_DIR"] == str(turns_env)
    assert os.environ["MOXI_TURNS_CONFIG_HOME"] == str(turns_env / "cfg")


def test_a_codex_socket_under_turns_env_fits_windows_limit_for_a_20_character_user(
        turns_env, make_endpoint, monkeypatch, long_temp_root):
    ep, harness = make_endpoint()
    codex_dir = ep.dir.with_name(ep.dir.name.replace(harness.name, "codex", 1))
    below = (codex_dir / protocol.CODEX_APP_SOCK).relative_to(
        os.path.realpath(long_temp_root or short_root()))
    # The short directory of a test there: the process's, the run's and the test's own; or
    # the one every root goes in when the run's TEMP is too long.
    short = ("mx-abc123", "r", "t") if long_temp_root is None else (long_temp_root.name,)
    path = PureWindowsPath("C:/Users", "u" * 20, "AppData/Local/Temp", *short, *below.parts)
    with monkeypatch.context() as patch:
        patch.setattr(unix_link, "_WINDOWS", True)
        assert unix_link.refusal(path) is None
