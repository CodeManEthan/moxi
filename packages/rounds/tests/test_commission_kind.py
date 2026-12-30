"""`commission ROUND B<n> --kind KIND [--rank N] [--unblocks REF] [--reason TEXT]`: the
kind's guards run once the stage may be commissioned, the build goes in at its kind's level
(the round's kind's, or what the operator's answers give), the commission and a level line
after it record it, the block names it in one line and `brief` re-renders it the same; a
level that asks puts its question and does what its `unanswered` declares; a commission
with no kind is what it was before kinds."""

from __future__ import annotations

import shlex
import shutil
from types import SimpleNamespace

import pytest
from test_level_mark import LEVELS
from test_queue_join import (  # noqa: F401 -- fixtures
    ROUND, configure, events, no_lander_process, read_state, repo, round_log)

from moxi import modules
from moxi_rounds import (briefing, checking, commissioning, dropping, finishing, index,
                         joining, levels, log, marking, needs, on_hold, places, queue_file,
                         ruling)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import _parser, main
from moxi_rounds.errors import BadArgument, Refused


#: A ruling's pointer, and the operator's words it needs with a sentence.
PTR = "https://example.com/said/1"
SAID = 'Asked: "Should the export go in?" Said: "Yes, do it."'


@pytest.fixture(autouse=True)
def _finished_line(round_log):
    """The round's finished line, recorded ahead, so a typed commission here is not
    refused for want of one."""
    log.append(round_log, "finished.line",
               {"line": "quiet", "by": "lead", "source": "finished"}, by="lead")


@pytest.fixture
def declare(round_log, _git_template, tmp_path):
    """`declare(log, stage)`: the stage declared in a repo of its own, since a round of
    the flow `fix` builds one stage in a repo; B1 is in proj-a."""
    from moxi import cli

    def make(_log=None, stage: str = "B1") -> None:
        project = "proj-a"
        if stage != "B1":
            project = f"proj-{stage.lower()}"
            root = tmp_path / f"repo-{stage.lower()}"
            shutil.copytree(_git_template, root, symlinks=True)
            assert cli.main(["projects", "add", project, "--root", str(root)]) == 0
        log.append(round_log, "stage.declared",
                   {"id": stage, "repo": project, "branch": f"work-{stage.lower()}",
                    "after": []}, by="planner")

    return make


def give_kind(kind: str, text: str = "Build the export.") -> ruling.Ruled:
    return ruling.rule(ROUND, text=text, said=SAID, record=PTR, by="lead",
                       build_kind=kind)


def commission(stage: str = "B1", **given) -> commissioning.Commissioned:
    return commissioning.commission(ROUND, stage, builder="coder", by="lead", **given)


def refused(stage: str = "B1", **given) -> list[str]:
    with pytest.raises(Refused) as caught:
        commission(stage, **given)
    return [one.reason for one in caught.value.unmet]


def lines(round_log) -> list[dict]:
    return events(round_log, levels.LEVEL)


def made(round_log) -> list[dict]:
    return events(round_log, "build.commissioned")


def asked(round_log) -> list[dict]:
    return events(round_log, "question.asked")


def no_branch(repo, branch: str = "work-b1") -> bool:
    return repo.git("branch", "--list", branch).strip() == ""


# -- no kind, and the kind's line ------------------------------------------------------------

@pytest.fixture(params=["planned", "declaration"])
def commission_words(request, declare):
    options = ["commission", "--builder", "coder", "--as", "lead"]
    if request.param == "planned":
        declare()
        return options, [ROUND, "B1"]
    return [*options, "--repo", "proj-a", "--branch", "work-b1"], [ROUND]


@pytest.mark.parametrize("planned", [True, False])
def test_cli_needs_a_kind_and_prints_a_retry_before_writing(
        repo, declare, round_log, capsys, planned):
    if planned:
        declare(round_log)
        form = ["B1"]
    else:
        form = ["--repo", "proj-a", "--branch", "work-b1",
                "--slice", "1a=export", "--minutes", "10"]
    before = round_log.read_bytes()
    worktrees = repo.git("worktree", "list", "--porcelain")
    argv = ["commission", ROUND, *form, "--builder", "coder", "--as", "lead"]
    capsys.readouterr()

    assert main(argv) == 2

    said = capsys.readouterr().err
    assert "give --kind for the build" in said
    assert "work (normal):" in said and "red-main (critical):" in said
    assert round_log.read_bytes() == before
    assert no_branch(repo)
    assert repo.git("worktree", "list", "--porcelain") == worktrees
    assert not places.scratch_root().exists()
    retry = shlex.split(said.split("  fix: ", 1)[1])
    assert retry == ["moxi", "rounds", *argv, "--kind", "KIND"]
    assert main([*retry[2:-1], "work"]) == 0
    assert made(round_log)[0]["level"] == "normal"


def test_cli_lists_custom_kinds_and_names_the_rounds_kind_in_the_retry(
        repo, declare, round_log, configure, capsys, monkeypatch):
    configure('[levels.steady]\norder = 1\nruns = "batched"\nplain = true\n'
              '[levels.waiting]\norder = 2\nruns = "never"\n'
              '[kinds.tidy]\nlevel = "steady"\ndoc = "Routine cleanup."\n')
    declare(round_log)
    give_kind("tidy")
    capsys.readouterr()

    def unexpected_read(*args, **kwargs):
        pytest.fail("the retry reads only the round log")

    with monkeypatch.context() as patch:
        patch.setattr(index, "read", unexpected_read)
        patch.setattr(needs, "project_state", unexpected_read)
        assert main(["commission", ROUND, "B1", "--builder", "coder"]) == 2

    reason, fix = capsys.readouterr().err.splitlines()
    assert "tidy (steady): Routine cleanup." in reason
    assert "work (normal)" not in reason
    assert "red-main" not in reason
    retry = shlex.split(fix.removeprefix("  fix: "))
    assert retry[-2:] == ["--kind", "tidy"]
    assert main(retry[2:]) == 0
    assert made(round_log)[0]["kind"] == "tidy"


def test_cli_retry_for_red_target_kind_never_reads_the_queue(
        commission_words, configure, capsys, monkeypatch):
    configure('[kinds.repair]\nlevel = "critical"\nneeds_target_red = true\n')
    give_kind("repair")
    queue_path = queue_file.queue_file("proj-a")
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    queue_path.write_bytes(b'{"event":\n')
    read_queue = queue_file.read
    queue_reads = []

    def record_read(repo, *args, **kwargs):
        queue_reads.append(repo)
        return read_queue(repo, *args, **kwargs)

    monkeypatch.setattr(queue_file, "read", record_read)
    options, positionals = commission_words
    capsys.readouterr()

    assert main([*options, *positionals]) == 2

    reason, fix = capsys.readouterr().err.splitlines()
    assert "repair (critical)" in reason
    assert fix.endswith(" --kind KIND")
    assert queue_reads == []


@pytest.mark.parametrize("blocked_read", [False, True])
def test_cli_retry_lists_kinds_if_the_round_log_cannot_be_read(
        commission_words, round_log, configure, capsys, monkeypatch, blocked_read):
    configure('[kinds.tidy]\nlevel = "normal"\n')
    give_kind("tidy")
    if blocked_read:
        def unreadable(path):
            raise PermissionError(path)

        monkeypatch.setattr(log, "read_round", unreadable)
    else:
        with round_log.open("ab") as fh:
            fh.write(b'{"event":')
    options, positionals = commission_words
    capsys.readouterr()

    assert main([*options, *positionals]) == 2

    reason, fix = capsys.readouterr().err.splitlines()
    assert "tidy (normal)" in reason
    assert fix.endswith(" --kind KIND")


@pytest.mark.parametrize("unblocks", [None, "Q2"])
def test_cli_retry_options_go_before_separator(
        commission_words, configure, capsys, unblocks):
    configure('[kinds.clear-path]\nlevel = "priority"\nnames_unblocked = true\n')
    give_kind("clear-path")
    options, positionals = commission_words
    supplied = [] if unblocks is None else ["--unblocks", unblocks]
    capsys.readouterr()

    assert main([*options, *supplied, "--", *positionals]) == 2

    fix = capsys.readouterr().err.splitlines()[-1]
    retry = shlex.split(fix.removeprefix("  fix: "))[2:]
    filled = ["Q2" if word == "REF" else word for word in retry]
    parsed = _parser("moxi rounds").parse_args(filled)
    assert (parsed.kind, parsed.unblocks) == ("clear-path", "Q2")
    assert retry.count("--unblocks") == 1
    assert retry[retry.index("--") + 1:] == positionals


@pytest.mark.parametrize(("os_name", "quoted_slice"), [
    ("posix", "'1a=two words'"),
    ("nt", '"1a=two words"'),
])
def test_cli_declaration_retry_quotes_each_word_for_its_shell(
        round_log, capsys, monkeypatch, os_name, quoted_slice):
    # Exercise both shell renderings with the built-in fallback, even without repo.
    load = modules.load

    def without_repo(name, **kwargs):
        if name == "repo":
            return SimpleNamespace(ok=False)
        return load(name, **kwargs)

    monkeypatch.setattr(modules, "load", without_repo)
    monkeypatch.setattr(checking, "os", SimpleNamespace(name=os_name))
    capsys.readouterr()

    assert main(["commission", ROUND, "--builder", "coder", "--repo", "proj-a",
                 "--branch", "work-b1", "--slice", "1a=two words", "--minutes", "10"]) == 2

    fix = capsys.readouterr().err.splitlines()[-1]
    assert fix == (f"  fix: moxi rounds commission {ROUND} --builder coder --repo proj-a "
                   f"--branch work-b1 --slice {quoted_slice} --minutes 10 --kind KIND")


def test_no_kind_writes_no_field_no_level_line_and_no_block_line(repo, declare, round_log):
    declare(round_log)
    done = commission()
    assert done.level is None and done.notes == ()
    assert not {"kind", "level", "rank", "as_set"} & set(made(round_log)[0])
    assert lines(round_log) == []
    assert levels.plain_facts(levels.of_build(states.fold(log.read(round_log)), "B1"))
    assert not any(line.startswith("level:") for line in done.block.lines)
    assert briefing.block_lines(ROUND, "B1") == list(done.block.lines)


def test_a_kind_is_recorded_twice_and_named_in_one_line_brief_renders_alike(
        repo, declare, round_log, capsys):
    declare(round_log)
    capsys.readouterr()
    assert main(["commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
                 "--reason", "plain work", "--as", "lead"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[2] == "level: normal, kind work, rank 0"
    one = made(round_log)[0]
    assert (one["kind"], one["level"], one["rank"], one["reason"]) == (
        "work", "normal", 0, "plain work")
    assert one["as_set"]["runs"] == "batched"
    record = log.read_round(round_log)
    assert [event["type"] for event in record[-2:]] == ["build.commissioned", levels.LEVEL]
    line = record[-1]
    assert (line["stage"], line["build"], line["kind"], line["level"], line["by"]) == (
        "B1", one["build"], "work", "normal", "lead")
    assert levels.recorded(read_state(round_log), "B1")["level"] == "normal"
    block = briefing.block_lines(ROUND, "B1")
    assert block[2] == "level: normal, kind work, rank 0"
    assert block == out[:len(block)]


def test_rank_unblocks_or_reason_without_a_kind_is_refused_before_anything(repo, declare, round_log):
    declare(round_log)
    for given in ({"rank": "3"}, {"unblocks": "B2"}, {"reason": "why"}):
        with pytest.raises(BadArgument, match="goes with a kind"):
            commission(**given)
    assert made(round_log) == [] and no_branch(repo)


def test_an_unknown_kind_and_a_bad_rank_are_refused_with_nothing_made(repo, declare, round_log):
    declare(round_log)
    assert refused(kind="wip")[0].startswith("no kind wip; the kinds are: red-main")
    assert refused(kind="work", rank="200") == [
        "rank must be a whole number from -99 to 99"]
    assert made(round_log) == [] and no_branch(repo)
    assert commission(kind="low", rank="-4").level["rank"] == -4


def test_the_guards_run_only_once_the_stage_may_be_commissioned(repo, declare, round_log):
    assert refused("B7", kind="wip") == [f"B7 is not a stage of {ROUND}"]


def test_the_refusal_repeats_the_flags_quoted(repo, declare, round_log):
    declare(round_log)
    repo.git("branch", "work-b1")
    with pytest.raises(Refused) as caught:
        commission(kind="work", rank="4", unblocks='the "old" one', reason="it's red; $HOME")
    [again] = [one.fix for one in caught.value.unmet if one.fix.endswith(" --existing")]
    assert shlex.split(again) == [
        "moxi", "rounds", "commission", ROUND, "B1", "--builder", "coder", "--kind", "work",
        "--rank", "4", "--unblocks", 'the "old" one', "--reason", "it's red; $HOME",
        "--existing"]


def test_a_refusal_the_same_command_cant_cure_repeats_none(repo, declare, round_log):
    declare(round_log)
    with pytest.raises(Refused) as caught:
        commission(kind="red-main", reason="it's red")
    assert caught.value.unmet[0].fix == "give another kind"
    declare(round_log, "B2")
    commission("B2")
    with pytest.raises(Refused) as caught:
        commission("B2", kind="work", reason="it's red")
    assert caught.value.unmet[0].fix == f"moxi rounds show {ROUND}"


# -- the guards ----------------------------------------------------------------------------

def test_red_main_with_the_target_green_is_refused_naming_the_read(repo, declare, round_log):
    declare(round_log)
    queue_file.append("proj-a", {"event": queue_file.GREEN, "head": "a" * 40})
    assert refused(kind="red-main") == [
        "kind red-main needs proj-a's target red, and the lander's newest read of its "
        "target is green at commit aaaaaaa"]
    assert no_branch(repo)
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "b" * 40})
    done = commission(kind="red-main")
    assert (done.level["level"], done.question, done.asked) == ("priority", "Q1", True)


def test_unblocks_against_a_normal_build_a_priority_build_and_a_question(
        repo, declare, round_log):
    declare(round_log, "B2")
    commission("B2", kind="work")
    declare(round_log, "B3")
    assert refused("B3", kind="unblocks", unblocks="B2") == [
        f"kind unblocks needs what it unblocks at priority or higher, and {ROUND} B2 "
        "stands at normal"]
    assert refused("B3", kind="unblocks", unblocks="B3") == ["B3 can't unblock itself"]
    assert refused("B3", kind="work", unblocks="B2")[0].startswith(
        "kind work names nothing it unblocks")
    marking.set_level(ROUND, "B2", level="priority", reason="first", by="lead")
    assert commission("B3", kind="unblocks", unblocks="B2").level["unblocks"] == "B2"
    log.append(round_log, "question.asked",
               {"id": "Q9", "text": "Which way?", "from": "comms:1", "blocks": ["B2"],
                "state": "open", "asked_by": "lead", "asked_at": "2026-12-24T00:00:00Z"}, by="lead")
    declare(round_log, "B4")
    assert commission("B4", kind="unblocks", unblocks="Q9").level["level"] == "priority"


def test_a_ruled_kind_needs_the_ruling(repo, declare, round_log):
    declare(round_log)
    assert refused(kind="ruled")[0].startswith("kind ruled needs the operator's ruling")
    ruling.rule(ROUND, item="kind:ruled", record="comms:21", by="lead")
    assert commission(kind="ruled").level["level"] == "priority"


# -- a level that asks ---------------------------------------------------------------------

@pytest.mark.parametrize("unanswered, reason, level", [
    ("below", None, "priority"), ("reason", None, "priority"),
    ("reason", "a red fix", "critical"), ("target-red", None, "critical")])
def test_each_unanswered_value_places_the_build_and_asks(
        repo, declare, round_log, configure, unanswered, reason, level):
    configure(LEVELS.format(unanswered=unanswered))
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "b" * 40})
    declare(round_log)
    done = commission(kind="red-main", reason=reason)
    assert (done.level["level"], done.level["asked"], done.asked) == (level, "Q1", True)
    question = asked(round_log)[0]
    assert question["about"] == "level:critical" and question["blocks"] == "none"
    assert question["from"] == f"build:B1@{made(round_log)[0]['base']}"
    assert done.notes[0].startswith("asked the operator as Q1; ")
    declare(round_log, "B2")
    second = commission("B2", kind="lander", record="comms:5")
    assert (second.question, second.asked) == ("Q1", False)
    assert second.notes[0].startswith("the operator's question is open: Q1; ")
    assert len(asked(round_log)) == 1


def test_wait_puts_the_question_alone_and_refuses_then_names_it(repo, declare, round_log,
                                                               configure, tmp_path):
    configure(LEVELS.format(unanswered="wait"))
    declare(round_log)
    with pytest.raises(Refused) as caught:
        commission(kind="lander")
    unmet = caught.value.unmet[0]
    assert "asked the operator as Q1" in unmet.reason
    assert unmet.fix == f"after a yes to Q1: moxi rounds commission {ROUND} B1 --builder coder --kind lander"
    assert len(asked(round_log)) == 1 and made(round_log) == [] and no_branch(repo)
    assert asked(round_log)[0]["from"].startswith("build:B1@")
    assert refused(kind="lander")[0].endswith("to Q1, so nothing is commissioned yet")
    assert len(asked(round_log)) == 1
    ruling.rule(ROUND, item="Q1", chose="a", record="comms:9", by="operator")
    done = commission(kind="lander")
    assert done.level["level"] == "critical" and done.question is None


def test_wait_with_a_stage_declared_here_needs_a_record_and_names_no_stage(
        repo, round_log, configure):
    configure(LEVELS.format(unanswered="wait"))
    path = round_log
    with pytest.raises(Refused, match="needs a pointer"):
        commissioning.commission(ROUND, repo="proj-a", branch="fix-1", builder="coder",
                                 by="lead", kind="lander")
    with pytest.raises(Refused, match="asked the operator as Q1"):
        commissioning.commission(ROUND, repo="proj-a", branch="fix-1", builder="coder",
                                 by="lead", kind="lander", record="comms:3")
    record = log.read_round(path)
    assert [one["type"] for one in record if one["type"] in (
        "stage.declared", "build.commissioned")] == []
    question = [one for one in record if one["type"] == "question.asked"][0]
    assert "B1 now" not in question["text"] and question["from"] == "comms:3"


def test_a_yes_on_record_asks_nothing_and_a_no_holds_for_later_commissions(
        repo, declare, round_log):
    declare(round_log)
    commission(kind="lander")
    no = ruling.rule(ROUND, item="Q1", chose="b", record="comms:9", by="operator")
    assert lines(round_log)[-1]["level"] == "priority"
    declare(round_log, "B2")
    later = commission("B2", kind="lander")
    assert (later.level["level"], later.level["agreed"], later.question) == (
        "priority", no.id, None)
    assert later.notes[0].startswith(f"agreed: {no.id}; the operator said no to critical")
    assert len(asked(round_log)) == 1
    marking.set_level(ROUND, "B2", level="low", reason="x", by="lead")
    assert marking.set_level(ROUND, "B2", kind="lander", reason="again",
                             by="lead").asked is True
    yes = ruling.rule(ROUND, item="Q2", chose="a", record="comms:10", by="operator")
    declare(round_log, "B3")
    assert commission("B3", kind="lander").level["agreed"] == yes.id


# -- the round's kind ----------------------------------------------------------------------

def test_the_rounds_kind_gives_its_level_and_no_kind_is_told_it(repo, declare, round_log):
    ruling.rule(ROUND, item="kind:ruled", record="comms:2", by="lead")
    give_kind("ruled", "Build the export.")
    declare(round_log)
    assert commission().notes == (
        f"the round's kind is ruled (priority), and this build has no kind: moxi rounds "
        f"mark {ROUND} B1 --kind ruled --reason TEXT",)
    declare(round_log, "B2")
    assert commission("B2", kind="ruled").level["level"] == "priority"


def test_an_open_hurry_question_rides_on_the_build_and_its_answer_moves_it(
        repo, declare, round_log):
    give_kind("work", "Do the export asap.")
    declare(round_log)
    done = commission(kind="work")
    assert (done.level["level"], done.level["asked"]) == ("normal", "Q1")
    declare(round_log, "B2")
    other = commission("B2", kind="low", reason="it can wait")
    assert "asked" not in other.level
    answer = ruling.rule(ROUND, item="Q1", chose="b", record="comms:2", by="operator")
    line = lines(round_log)[-1]
    assert (line["stage"], line["level"], line["agreed"]) == ("B1", "priority", answer.id)
    declare(round_log, "B3")
    assert commission("B3", kind="work").level["agreed"] == answer.id


def test_a_kind_at_another_level_needs_a_reason_and_the_rounds_own_does_not(
        repo, declare, round_log):
    give_kind("work", "Do the export asap.")
    declare(round_log)
    commission(kind="work")
    declare(round_log, "B2")
    assert refused("B2", kind="low") == [
        "kind low gives low, and the round's kind work goes in at normal: a kind at "
        "another level needs --reason TEXT"]
    assert refused("B2", kind="low", reason="  ") == [
        "kind low gives low, and the round's kind work goes in at normal: a kind at "
        "another level needs --reason TEXT"]
    assert commission("B2", kind="low", reason="it can wait").level["level"] == "low"
    ruling.rule(ROUND, item="Q1", chose="b", record="comms:2", by="operator")
    declare(round_log, "B3")
    assert commission("B3", kind="work").level["level"] == "priority"
    declare(round_log, "B4")
    assert refused("B4", kind="lander") == [
        "kind lander gives critical, and the round's kind work goes in at priority: a "
        "kind at another level needs --reason TEXT"]
    assert commission("B4", kind="lander", reason="the queue is stuck").level["kind"] == "lander"


def test_a_kind_at_the_rounds_level_needs_no_reason(repo, declare, round_log):
    give_kind("red-main", "Build the export.")
    declare(round_log)
    done = commission(kind="lander")
    assert (done.level["kind"], done.level["level"]) == ("lander", "priority")
    declare(round_log, "B2")
    assert all("--reason" not in one and "another level" not in one
               for one in refused("B2", kind="red-main"))


def test_a_release_gives_the_level_the_commission_would(repo, declare, round_log):
    give_kind("work", "Do the export asap.")
    declare(round_log)
    commission(kind="work")
    ruling.rule(ROUND, item="Q1", chose="b", record="comms:2", by="operator")
    marking.set_hold(ROUND, "B1", held=True, reason="later", by="lead")
    assert lines(round_log)[-1]["level"] == "parked"
    marking.set_hold(ROUND, "B1", held=False, reason="now", by="lead")
    assert lines(round_log)[-1]["level"] == "priority"


# -- parked --------------------------------------------------------------------------------

def test_a_never_level_cuts_the_branch_and_says_how_it_is_released(repo, declare, round_log):
    declare(round_log)
    done = commission(kind="backlog")
    assert done.block.lines[2:4] == (
        "level: parked, kind backlog, rank 0",
        "parked: nothing launches and the lander takes nothing of it until a lead "
        f"releases it: moxi rounds mark {ROUND} B1 --kind KIND --reason TEXT")
    assert not no_branch(repo) and done.worktree.is_dir()
    state = read_state(round_log)
    assert on_hold.of(state, None, "B1").whose == on_hold.LEVEL
    assert briefing.block_lines(ROUND, "B1")[2:4] == list(done.block.lines[2:4])


def test_a_stage_parked_by_its_mark_is_released_or_kept_parked_by_its_level(
        repo, declare, round_log):
    declare(round_log)
    declare(round_log, "B2")
    marking.set_hold(ROUND, "B1", held=True, reason="later", by="lead")
    marking.set_hold(ROUND, "B2", held=True, reason="later", by="lead")
    commission(kind="work")
    commission("B2", kind="backlog")
    state = read_state(round_log)
    assert on_hold.of(state, None, "B1") is None
    assert on_hold.of(state, None, "B2").whose == on_hold.LEVEL


# -- again, after a drop, and the self-start -----------------------------------------------

def test_a_dropped_build_leaves_its_kind_behind_and_its_question_is_named(
        repo, declare, round_log):
    declare(round_log)
    commission(kind="lander", rank="5")
    dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654321",
                        run_by="lead")
    again = commission(existing=True)
    assert again.level is None and levels.recorded(read_state(round_log), "B1") is None
    assert "kind" not in made(round_log)[-1]
    dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654322",
                        run_by="lead")
    third = commission(existing=True, kind="lander")
    assert (third.question, third.asked, third.level["rank"]) == ("Q1", False, 0)
    assert len(asked(round_log)) == 1


def test_a_kind_after_the_self_start_names_the_mark(repo, declare, round_log):
    declare(round_log)
    commissioning.commission(ROUND, "B1", builder="coder", by="rounds", self_start=True)
    with pytest.raises(Refused) as caught:
        commission(kind="work")
    assert caught.value.unmet[0].fix == (
        f"moxi rounds mark {ROUND} B1 --kind work --reason TEXT")
    [line] = lines(round_log)
    assert (line["kind"], line["level"]) == ("work", "normal")


# -- brief after a mark --------------------------------------------------------------------

def test_brief_keeps_the_block_and_says_the_level_now(repo, declare, round_log):
    declare(round_log)
    done = commission(kind="work")
    marking.set_level(ROUND, "B1", level="low", rank="2", reason="x", by="operator")
    it = briefing._open_build(ROUND, "B1", own.load())
    assert briefing._block_lines(it) == list(done.block.lines)
    assert briefing._changed_lines(it)[0] == "level now: low, kind work, rank 2"


def test_a_hurry_option_no_longer_configured_moves_nothing(repo, declare, round_log,
                                                          configure):
    give_kind("work", "Do the export asap.")
    declare(round_log)
    commission(kind="work")
    configure(LEVELS.format(unanswered="below").replace("[levels.priority]\norder = 2",
                                                        "[levels.first]\norder = 2")
              + '[kinds.work]\nlevel = "normal"\n')
    ruling.rule(ROUND, item="Q1", chose="b", record="comms:2", by="operator")
    assert [line["level"] for line in lines(round_log)] == ["normal"]


# -- printed commission lines --------------------------------------------------------------

def test_no_build_refusals_for_brief_finish_join_and_mark_carry_the_kind(
        repo, declare, round_log):
    declare(round_log)
    told = commissioning.printed_kind(states.State(), settings=own.load())
    assert told.kinds is not None and told.kinds.startswith("the kinds are: red-main")

    with pytest.raises(Refused) as brief_caught:
        briefing.block_lines(ROUND, "B1")
    assert brief_caught.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind KIND; {told.kinds}")

    with pytest.raises(Refused) as finish_caught:
        finishing.finish(ROUND, "B1", by="coder")
    assert finish_caught.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind KIND; {told.kinds}")

    with pytest.raises(Refused) as join_caught:
        joining.join(ROUND, "B1", by="coder")
    assert join_caught.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind KIND; {told.kinds}")

    with pytest.raises(Refused) as mark_caught:
        marking.set_level(ROUND, "B1", level="priority", reason="now", by="lead")
    assert mark_caught.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --kind KIND; {told.kinds}")

    give_kind("work")

    with pytest.raises(Refused) as brief_kind:
        briefing.block_lines(ROUND, "B1")
    assert brief_kind.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind work")

    with pytest.raises(Refused) as finish_kind:
        finishing.finish(ROUND, "B1", by="coder")
    assert finish_kind.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind work")

    with pytest.raises(Refused) as join_kind:
        joining.join(ROUND, "B1", by="coder")
    assert join_kind.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind work")

    with pytest.raises(Refused) as mark_kind:
        marking.set_level(ROUND, "B1", level="priority", reason="now", by="lead")
    assert mark_kind.value.unmet[0].fix == (
        f"moxi rounds commission {ROUND} B1 --kind work")


def test_declare_refusals_carry_kind_and_the_kinds_sentence(repo, declare, round_log):
    told = commissioning.printed_kind(states.State(), settings=own.load())
    assert told.kinds is not None and told.kinds.startswith("the kinds are: red-main")

    with pytest.raises(BadArgument) as mixed:
        commissioning.commission(ROUND, "B1", repo="proj-a", builder="coder", by="lead")
    assert mixed.value.fix == (
        f"moxi rounds commission {ROUND} B1 --builder NAME --kind KIND, or leave the "
        f"stage out to declare one; {told.kinds}")

    with pytest.raises(BadArgument) as missing:
        commissioning.commission(ROUND, repo="proj-a", builder="coder", by="lead")
    assert missing.value.fix == (
        f"moxi rounds commission {ROUND} --repo KEY --branch NAME --builder NAME --kind "
        f"KIND, or name a stage of the plan: moxi rounds commission {ROUND} B<n> "
        f"--builder NAME --kind KIND; {told.kinds}")


# -- the level a ruling says the round's work goes in at, against the commission's --------

def goes_in(line: str) -> str:
    """The level a ruling's `goes in at` line names first: what a commission gives now."""
    assert line.startswith("goes in at: ") and line.endswith(
        "the round's kind); say another level to change it")
    return line.removeprefix("goes in at: ").split(" ")[0].rstrip(",")


def test_a_kind_that_does_not_ask_goes_in_at_the_level_the_line_says(
        repo, declare, round_log):
    declare(round_log)
    line = give_kind("work").goes_in_at
    assert line == "goes in at: normal (kind work, the round's kind); say another level to change it"
    commission(kind="work")
    assert made(round_log)[0]["level"] == goes_in(line) == "normal"


@pytest.mark.parametrize("chose, line", [
    (None, "priority, and critical once Q1 is answered yes"),
    ("a", "critical"), ("b", "priority")])
def test_a_kind_that_asks_goes_in_where_the_line_says_before_and_after_the_answer(
        repo, declare, round_log, chose, line):
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "b" * 40})
    declare(round_log)
    given = give_kind("red-main")
    if chose is not None:
        given = ruling.rule(ROUND, item="Q1", chose=chose, record="comms:9", by="operator")
    assert given.goes_in_at == (f"goes in at: {line} (kind red-main, the round's kind); say "
                                "another level to change it")
    commission(kind="red-main")
    assert made(round_log)[0]["level"] == goes_in(given.goes_in_at)


@pytest.mark.parametrize("unanswered, kind, reason, also, level", [
    ("below", "lander", None, "", "priority"),
    # Under target-red the line says both: the kind that needs its target red takes
    # critical at once with the target red, the one that does not takes priority.
    ("target-red", "red-main", None, " or while its target reads red", "critical"),
    ("target-red", "lander", None, "", "priority"),
    # Under reason, a commission with a reason takes critical at once.
    ("reason", "lander", None, " or when its commission gives a reason", "priority"),
    ("reason", "lander", "a red fix", " or when its commission gives a reason", "critical"),
])
def test_each_unanswered_value_reads_in_the_line_as_the_commission_places_it(
        repo, declare, round_log, configure, unanswered, kind, reason, also, level):
    configure(LEVELS.format(unanswered=unanswered))
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "b" * 40})
    declare(round_log)
    line = give_kind(kind).goes_in_at
    assert line == (f"goes in at: priority, and critical once Q1 is answered yes{also} "
                    f"(kind {kind}, the round's kind); say another level to change it")
    commission(kind=kind, reason=reason)
    assert made(round_log)[0]["level"] == level
    # The line names what a commission takes now, and with a case it can't read, the
    # level that case gives at once.
    assert level in ({goes_in(line), "critical"} if also else {goes_in(line)})


def test_under_wait_the_line_says_the_level_waits_and_the_commission_is_refused(
        repo, declare, round_log, configure):
    configure(LEVELS.format(unanswered="wait"))
    declare(round_log)
    line = give_kind("lander").goes_in_at
    assert line == ("goes in at: critical, once Q1 is answered yes (kind lander, the "
                    "round's kind); say another level to change it")
    assert refused(kind="lander")[0].endswith("to Q1, so nothing is commissioned yet")
    yes = ruling.rule(ROUND, item="Q1", chose="a", record="comms:9", by="operator")
    commission(kind="lander")
    assert made(round_log)[0]["level"] == goes_in(yes.goes_in_at) == "critical"
