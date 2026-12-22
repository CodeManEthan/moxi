"""The answer function: what a Codex says about terminal shells, and what it was asked with."""

from __future__ import annotations

import os
import sys
import time

import pytest
from moxi_dev.testing import console_script

from fake_codex import events, install
from moxi_turns import codex_tty
from moxi_turns.codex_tty import ABSENT, OFF, OFF_FLAGS, ON, UNKNOWN, Answer, terminal_shells


@pytest.fixture
def fake(tmp_path):
    """The stand-in Codex in homes of its own: `(program, env, its CODEX_HOME)`."""
    home = tmp_path / "codex-home"
    home.mkdir()
    env = {**os.environ, "CODEX_HOME": str(home), "FAKE_CODEX_DIR": str(tmp_path)}
    return str(install(tmp_path / "bin")), env, home


def test_the_answer_is_the_rows_value(fake, tmp_path):
    program, env, home = fake
    assert terminal_shells(program, env=env, cwd=tmp_path) == Answer(ON)
    (home / "config.toml").write_text("[features]\nunified_exec_tty = false\n")
    assert terminal_shells(program, env=env, cwd=tmp_path) == Answer(OFF)


def test_a_codex_that_lists_no_such_feature_is_absent(fake, tmp_path):
    program, env, _ = fake
    got = terminal_shells(program, env={**env, "FAKE_CODEX_TTY": "absent"}, cwd=tmp_path)
    assert got == Answer(ABSENT)


def test_it_is_asked_with_the_callers_flags_and_cwd(fake, tmp_path):
    program, env, _ = fake
    project = tmp_path / "project"
    project.mkdir()
    assert terminal_shells(program, env=env, cwd=project, flags=OFF_FLAGS).state == OFF
    asked, = events(tmp_path, "features")
    assert asked["flags"] == list(OFF_FLAGS)
    assert os.path.samefile(asked["cwd"], project)


def test_a_wrapper_can_put_its_cli_mode_before_the_features_command(tmp_path):
    program = console_script(tmp_path, "adapter", """
import sys
assert sys.argv[1:4] == ["cli", "features", "list"]
print("unified_exec_tty stable false")
""")
    got = terminal_shells(str(program), env=dict(os.environ), cwd=tmp_path,
                          program_args=("cli",))
    assert got == Answer(OFF)


def test_a_config_that_does_not_parse_is_unknown_with_codexs_reason(fake, tmp_path):
    program, env, home = fake
    (home / "config.toml").write_text("model = [\n")
    got = terminal_shells(program, env=env, cwd=tmp_path)
    assert got.state == UNKNOWN
    assert got.reason.startswith("Error: failed to load configuration Caused by:")
    assert "\n" not in got.reason


def test_a_codex_that_hangs_is_unknown_once_the_time_is_up(fake, tmp_path):
    program, env, _ = fake
    started = time.monotonic()
    got = terminal_shells(program, env={**env, "FAKE_CODEX_TTY": "hang"}, cwd=tmp_path,
                          timeout_s=0.5)
    assert got == Answer(UNKNOWN, "codex features list gave no answer within 0.5 s")
    assert time.monotonic() - started < 10


def test_no_codex_there_is_unknown(tmp_path):
    got = terminal_shells(str(tmp_path / "codex"), env=dict(os.environ), cwd=tmp_path)
    assert got.state == UNKNOWN and got.reason.startswith("codex did not start: ")


@pytest.mark.parametrize(("printed", "reason"), [
    ("", "printed no feature list"),
    ("Usage: codex [OPTIONS]", "printed no feature list"),
    ("hooks stable true\\nunified_exec_tty stable maybe", "no true or false"),
])
def test_output_that_is_no_list_is_unknown_and_never_absent(tmp_path, printed, reason):
    program = console_script(tmp_path, "codex", f"print('{printed}')\n")
    got = terminal_shells(str(program), env=dict(os.environ), cwd=tmp_path)
    assert got.state == UNKNOWN and reason in got.reason


@pytest.mark.parametrize(("config", "found"), [
    ({"features": {"unified_exec_tty": True}}, True),
    ({"features.unified_exec_tty": True}, True),
    ({"features": {"unified_exec_tty": False}}, False),
    ({"features.unified_exec_tty": False, "features": {"hooks": True}}, False),
    ({}, False),
    (None, False),
])
def test_both_forms_of_the_key_are_read(config, found):
    assert codex_tty.turned_on(config) is found


def test_every_answer_but_off_says_why_and_what_to_do():
    assert codex_tty.why_unjudged(Answer(OFF)) is None
    assert "update Codex" in codex_tty.why_unjudged(Answer(ABSENT))
    assert codex_tty.KEY in codex_tty.why_unjudged(Answer(ON))[1]
    assert "(it broke)" in codex_tty.why_unjudged(Answer(UNKNOWN, "it broke"))[0]


def test_it_needs_neither_the_host_nor_its_extra():
    import subprocess

    ran = subprocess.run([sys.executable, "-c", (
        "import sys; from moxi_turns import codex_tty\n"
        "assert 'moxi_turns.codex' not in sys.modules\n"
        "assert 'websockets' not in sys.modules")], capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
