"""A round's finished line: its three sources, the typed first commission refused
without one, and every program that goes ahead."""

from __future__ import annotations

import json
import shlex

import design_kit
import pytest
from test_commission_block import STAGE, repo, round_dir, rule  # noqa: F401 -- fixtures

from moxi_rounds import commissioning, dropping, finished, freezing, log
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument

ROUND = "proj-a/a-round"
FIX = "proj-a/a-fix"
SAYS = "Search finds archived notes on the notes page."


def logged(round_dir, kind=None) -> list[dict]:
    found = log.read_round(log.round_log(round_dir))
    return found if kind is None else [one for one in found if one["type"] == kind]


def state_of(round_dir) -> states.State:
    return states.fold(logged(round_dir))


def frozen(round_dir, *, line: str | None = None) -> None:
    """The design frozen with B1 and B2, its block giving `line` as its finished line,
    or none, as a design frozen before the field existed."""
    top = [] if line is None else [f"finished_line = {line!r}".replace("'", '"')]
    text = ("# A design\n\n```toml rounds\n" + "\n\n".join([*top, STAGE]) + "\n```\n")
    (round_dir / "design.md").write_text(
        design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    freezing.freeze(ROUND, by="scout")
    rule("skip:verify-design")


@pytest.fixture
def fix_dir(repo, tmp_path, capsys):  # noqa: F811 -- the fixture
    """`a-fix` opened in the flow `fix`, which has no design."""
    from moxi_rounds import opening

    opening.open_round(FIX, description="mend the export", by="planner", flow="fix")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-fix"


def refused_then_retried(capsys, argv: list[str], round_dir) -> dict:
    """`argv` typed is refused before a build is made; the command it prints, with the
    sentence for its TEXT, then commissions. Gives the line recorded."""
    before = log.round_log(round_dir).read_bytes()
    capsys.readouterr()
    assert main(argv) != 0
    said = capsys.readouterr().err
    assert "first commission needs its finished line" in said
    assert log.round_log(round_dir).read_bytes() == before
    retry = shlex.split(said.split("  run: ", 1)[1].splitlines()[0])
    assert retry[:3] == ["moxi", "rounds", argv[0]]
    assert retry[-2:] == [finished.OPTION, finished.TEXT_WORD]
    assert main([*retry[2:-1], SAYS]) == 0
    [made] = logged(round_dir, "build.commissioned")
    [line] = logged(round_dir, finished.EVENT)
    assert line["n"] > made["n"]
    return line


def test_a_typed_first_commission_under_a_design_frozen_without_the_field_is_refused(
        round_dir, capsys):
    frozen(round_dir)
    line = refused_then_retried(
        capsys, ["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--as", "lead"], round_dir)
    assert (line["line"], line["by"], line["source"]) == (SAYS, "lead", "commission")
    assert finished.recorded(state_of(round_dir))["line"] == SAYS


def test_a_typed_first_commission_in_a_flow_with_no_design_is_refused(fix_dir, capsys):
    line = refused_then_retried(
        capsys, ["commission", FIX, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work", "--as", "lead"], fix_dir)
    assert line["source"] == "commission"


def test_the_designs_field_counts_and_is_recorded_with_its_author(round_dir, capsys):
    frozen(round_dir, line=SAYS)
    assert main(["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--as", "lead"]) == 0
    [line] = logged(round_dir, finished.EVENT)
    assert (line["line"], line["by"], line["source"], line["version"]) == (
        SAYS, "scout", "design", 1)


def test_a_line_recorded_ahead_counts_and_the_commission_records_nothing_more(
        round_dir, capsys):
    frozen(round_dir)
    assert main(["finished", ROUND, "--line", "quiet", "--as", "queue-keeper"]) == 0
    assert main(["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--as", "lead"]) == 0
    [line] = logged(round_dir, finished.EVENT)
    assert (line["line"], line["by"], line["source"]) == ("quiet", "queue-keeper",
                                                          "finished")


def test_a_sentence_given_later_replaces_the_one_recorded(round_dir, capsys):
    frozen(round_dir, line=SAYS)
    assert main(["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--as", "lead"]) == 0
    assert main(["finished", ROUND, "--line", "Export runs from the menu.",
                 "--as", "lead"]) == 0
    assert finished.recorded(state_of(round_dir))["line"] == "Export runs from the menu."


@pytest.mark.parametrize("text", ["", "two\nlines", "x" * (finished.MOST + 1)])
def test_a_sentence_that_is_not_one_is_refused_in_each_way_of_giving_it(
        round_dir, capsys, text):
    frozen(round_dir)
    before = log.round_log(round_dir).read_bytes()
    assert main(["finished", ROUND, "--line", text, "--as", "lead"]) != 0
    assert main(["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--finished-line", text, "--as", "lead"]) != 0
    assert log.round_log(round_dir).read_bytes() == before


def test_a_designs_field_that_is_not_a_sentence_is_refused_at_the_fold(round_dir):
    with pytest.raises(Exception, match="finished line"):
        frozen(round_dir, line="x" * (finished.MOST + 1))


def test_fold_notes_a_missing_field_and_refuses_nothing(round_dir, capsys):
    text = ("# A design\n\n```toml rounds\n" + STAGE + "\n```\n")
    (round_dir / "design.md").write_text(
        design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    assert main(["fold", ROUND, "--as", "lead"]) == 0
    err = capsys.readouterr().err
    assert "note: the block gives no finished_line" in err
    assert f"moxi rounds finished {ROUND} --line TEXT" in err


def test_a_program_calling_commission_without_a_sentence_goes_ahead_and_records_it(
        round_dir):
    frozen(round_dir)
    made = commissioning.commission(ROUND, "B1", builder="coder", by="a-program",
                                    kind="work")
    assert made.build
    [line] = logged(round_dir, finished.EVENT)
    assert line["missing"] is True and "line" not in line and "self_start" not in line
    assert finished.missing_recorded(state_of(round_dir))


class Keeper:
    """comms' teller as the request for a sentence uses it."""

    def __init__(self):
        self.calls: list[tuple] = []

    def queue_owner(self):
        return "keeper"

    def tell(self, _module, _name, key, to, text, **_options):
        self.calls.append((tuple(key), list(to), text))


def test_the_self_start_commissions_without_a_sentence_and_records_that(fix_dir):
    told = Keeper()
    commissioning.commission(FIX, repo="proj-a", branch="work", builder="coder",
                             by="starter", self_start=True, comms=told)
    [line] = logged(fix_dir, finished.EVENT)
    assert line["missing"] is True and line["self_start"] is True
    assert [(key, to) for key, to, _text in told.calls] == [
        ((finished.ASK_KEY, FIX), ["keeper"])]
    assert f"moxi rounds finished {FIX} --line TEXT" in told.calls[0][2]
    assert [one["to"] for one in logged(fix_dir, finished.ASKED)] == [["keeper"]]


def test_the_self_start_commissions_a_designed_round_without_a_sentence(round_dir):
    frozen(round_dir)
    told = Keeper()
    commissioning.commission(ROUND, "B1", builder="coder", by="starter",
                             self_start=True, comms=told)
    [line] = logged(round_dir, finished.EVENT)
    assert line["missing"] is True and line["self_start"] is True
    # Its second stage records nothing more, and asks nothing more.
    assert finished.at_commission(state_of(round_dir), given=None, by="starter") == []
    assert finished.ask(ROUND, by="starter", comms=told) is False
    assert len(told.calls) == 1 and len(logged(round_dir, finished.ASKED)) == 1


def test_a_round_whose_first_commission_is_on_record_is_refused_nowhere(
        round_dir, capsys):
    # As a round commissioned before the upgrade: a build and no line on record.
    frozen(round_dir)
    commissioning.commission(ROUND, "B1", builder="coder", by="lead", kind="work")
    log_path = log.round_log(round_dir)
    kept = [one for one in log.read_round(log_path) if one["type"] != finished.EVENT]
    log_path.write_text("".join(
        json.dumps(dict(one, n=number)) + "\n" for number, one in enumerate(kept, 1)),
        encoding="utf-8")
    dropping.drop_build(ROUND, "B1", by="lead", record="https://example.com/drop/1",
                        run_by="lead")
    assert main(["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--existing", "--as", "lead"]) == 0
    assert len(logged(round_dir, "build.commissioned")) == 2
    assert logged(round_dir, finished.EVENT) == []


def test_a_line_is_recorded_on_a_dropped_round(round_dir):
    frozen(round_dir)
    dropping.drop(ROUND, by="operator", record="https://example.com/drop/1",
                  run_by="operator")
    event = finished.write_line(ROUND, SAYS, by="queue-keeper")
    assert (event["line"], event["by"]) == (SAYS, "queue-keeper")


def test_checked_refuses_with_the_fix_given():
    with pytest.raises(BadArgument):
        finished.checked(" ", "the fix")
    assert finished.checked("  quiet ", "the fix") == "quiet"


def test_a_refusal_that_prints_a_commission_names_the_option_until_a_line_is_there(
        fix_dir):
    from moxi_rounds import finishing
    from moxi_rounds.errors import Refused

    log.append(log.round_log(fix_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")

    def printed() -> str:
        with pytest.raises(Refused, match="has no build in") as refused:
            finishing.finish(FIX, "B1", by="coder")
        [unmet] = refused.value.unmet
        return unmet.fix

    assert printed().startswith(f"moxi rounds commission {FIX} B1 --builder NAME --kind "
                                "KIND --finished-line TEXT")
    finished.write_line(FIX, "quiet", by="lead")
    assert finished.OPTION not in printed()


def test_next_names_the_option_until_a_line_is_there(fix_dir, capsys):
    capsys.readouterr()
    assert main(["next", FIX]) == 0
    assert (f"moxi rounds commission {FIX} --repo KEY --branch NAME --builder NAME "
            "--kind KIND --finished-line TEXT") in capsys.readouterr().out
    finished.write_line(FIX, "quiet", by="lead")
    assert main(["next", FIX]) == 0
    assert "--finished-line" not in capsys.readouterr().out
