"""`queue add --counts-for BUILD`: the build a job nothing else ties names for its runs'
label in usage, kept over a replace and an `--again` copy, and its refusals."""

from __future__ import annotations

import pytest
from moxi import exit as codes
from moxi_launcher import cli, round_step
from test_queue_replace import (  # noqa: F401 -- the fixtures are used by name
    added, brief, change, entries, find, new_brief, quiet, refused, replaced, rounds, rounds_brief,
    run, step_job, worktree)

BUILD = "proj/work:B1"


def add_refused(capsys, *argv: str, code: str, exit_code: int = codes.REFUSED) -> str:
    assert run("add", *argv) == exit_code
    err = capsys.readouterr().err
    assert f"[{code}]" in err, err
    return err


def test_counts_for_names_the_build_of_its_runs_and_nothing_else(brief, capsys):
    plain = added(capsys, "--brief-file", str(brief), "--id", "plain")
    named = added(capsys, "--brief-file", str(brief), "--id", "j", "--counts-for", BUILD)
    job = find("j")
    assert job.settings[round_step.COUNTS_FOR] == BUILD
    assert round_step.run_label(job) == (BUILD, round_step.COUNTS_FOR_PART)
    differ = {k for k in {*plain["settings"], *named["settings"]}
              if plain["settings"].get(k) != named["settings"].get(k)}
    assert differ == {round_step.COUNTS_FOR}
    assert round_step.ROUND_STEP not in job.settings
    assert round_step.run_label(find("plain")) is None


@pytest.mark.parametrize("value", ["", "proj/work", "proj/work:", ":B1", "proj work:B1",
                                   "proj/work:B1:x"])
def test_a_counts_for_that_names_no_build_is_refused(brief, capsys, value):
    err = add_refused(capsys, "--brief-file", str(brief), "--id", "j", "--counts-for",
                      value, code="bad-value", exit_code=codes.USAGE)
    assert "ROUND:STAGE" in err


def test_counts_for_is_refused_beside_a_rounds_brief_line(tmp_path, capsys):
    tied = rounds_brief(tmp_path, "build", role="build")
    err = add_refused(capsys, "--brief-file", str(tied), "--id", "j", "--counts-for",
                      BUILD, code="counts-for-tied")
    assert "rounds line" in err


def test_counts_for_is_refused_beside_a_round_step(rounds, brief, capsys):
    assert run("add", "--brief-file", str(brief), "--id", "s", "--round", "p/r",
               "--stage", "B2", "--step", "build", "--harness", "claude",
               "--counts-for", BUILD) == codes.REFUSED
    assert "[counts-for-tied]" in capsys.readouterr().err


def test_counts_for_is_refused_for_a_command_job(capsys):
    add_refused(capsys, "--command", "--id", "c", "--counts-for", BUILD, "--", "echo",
                "hi", code="command-takes-no-counts-for", exit_code=codes.USAGE)


def test_a_replace_keeps_the_build_it_names(brief, new_brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j", "--counts-for", BUILD)
    data = replaced(capsys, "j", "--brief-file", str(new_brief))
    assert find("j").settings[round_step.COUNTS_FOR] == BUILD
    assert data["changed"] == []
    data = replaced(capsys, "j", "--brief-file", str(new_brief), "--counts-for",
                    "proj/work:B2")
    assert find("j").settings[round_step.COUNTS_FOR] == "proj/work:B2"
    assert data["changed"] == [round_step.COUNTS_FOR]


def test_a_replace_refuses_counts_for_on_a_tied_job(rounds, brief, new_brief, tmp_path,
                                                    capsys):
    step_job(capsys, brief)
    refused(capsys, "s", "s", "--brief-file", str(new_brief), "--counts-for", BUILD,
            code="counts-for-tied")
    added(capsys, "--brief-file", str(brief), "--id", "j", "--counts-for", BUILD)
    tied = rounds_brief(tmp_path, "build", role="build")
    refused(capsys, "j", "j", "--brief-file", str(tied), code="counts-for-tied")


def test_an_again_copy_keeps_the_build_it_names(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j", "--counts-for", BUILD)
    change("j", state="done")
    added(capsys, "--again", "j", "--id", "j2")
    assert find("j2").settings[round_step.COUNTS_FOR] == BUILD
    added(capsys, "--again", "j", "--id", "j3", "--counts-for", "proj/work:B2")
    assert find("j3").settings[round_step.COUNTS_FOR] == "proj/work:B2"


def test_queue_adds_help_names_counts_for(capsys):
    with pytest.raises(SystemExit):
        cli.main(["queue", "add", "--help"])
    assert "--counts-for BUILD" in capsys.readouterr().out

