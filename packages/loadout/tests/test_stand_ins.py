"""No test of loadout's starts a real harness: a stand-in for every program the core's
harness rows name comes first on `PATH`, and starting one fails the test."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from moxi import harnesses

PROGRAMS = [program for facts in harnesses.built_in().values() for program in facts.programs]


@pytest.mark.parametrize("program", PROGRAMS)
def test_a_harnesses_program_is_the_stand_in(stand_ins, program):
    assert Path(shutil.which(program)).parent == stand_ins.path


def test_starting_a_stand_in_fails_the_test(stand_ins):
    done = subprocess.run([shutil.which("claude"), "mcp", "list"], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 1
    assert "stand-in claude: no test starts a real harness" in done.stderr
    assert stand_ins.started() == ["claude mcp list"]
    with pytest.raises(pytest.fail.Exception, match="claude mcp list"):
        stand_ins.check()
    # Reported once: the test after this one starts clean.
    stand_ins.check()
