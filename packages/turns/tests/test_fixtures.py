"""The shared fixtures' own promises: where `turns_env` puts the runtime root."""

from __future__ import annotations

import os

from moxi_dev.testing import short_root


def test_turns_env_s_root_is_in_the_test_s_short_dir_not_pytest_s_temp_root(
        turns_env, tmp_path_factory):
    # A socket under the runtime root must not grow with pytest's temp root, the user's
    # name or a run's counter, all of which are in the base temp's path.
    root = os.path.realpath(turns_env)
    short = os.path.realpath(short_root())
    base = os.path.realpath(tmp_path_factory.getbasetemp())
    assert os.path.commonpath([root, short]) == short != root
    assert os.path.commonpath([root, base]) != base
    assert os.environ["MOXI_TURNS_RUNTIME_DIR"] == str(turns_env / "rt")
    assert os.environ["MOXI_TURNS_CONFIG_HOME"] == str(turns_env / "cfg")
