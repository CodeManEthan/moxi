"""Done-when lines: what a fold asks of them and keeps, the report's `[done_when]` table,
the `done-when` step a stage's `done_run` gives, finish's gate 12 for each owner, a
checker's wait as a waiting item, the round's own line at the close, and finish's gate
2 holding a build while a rejected decision of it owes its fix."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import design_kit
import pytest
from quiet_kit import begun_as, started_again_as, update  # noqa: F401 -- a fixture
from test_lane_check import lanes  # noqa: F401 -- a fixture

from moxi_rounds import (checking, cloud_check, commissioning, done_when, findings, finish_gates,
                         finishing, fixes, freezing, log, opening, quiet, ruling, steps, verdicts,
                         waits)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, BadBlock, Refused

ROUND = "proj-a/a-round"
CHECK = shlex.join([sys.executable, "-c", "print('the check passed')"])
FAILING = shlex.join([sys.executable, "-c", "import sys; sys.exit(1)"])
POINTER = "comms:1234567"
#: A `done_run` that says yes and prints its argument, the tip.
SAYS_YES = [sys.executable, "-c", "import sys; print('at', sys.argv[1])", "{tip}"]
#: A `done_run` that says no.
SAYS_NO = [sys.executable, "-c", "import sys; print('not yet'); sys.exit(3)"]
LINE = "a search for an archived note finds it on the page"
UNTIL = "a phone is at hand to look at the page"


# -- the fold ----------------------------------------------------------------------------

@pytest.fixture
def round_dir(tmp_path, add_project, capsys):
    """The folder of `a-round` of `proj-a`, opened on `full`."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="full")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-round"


def stage(id_, *lines, round_=None) -> str:
    """A `[[stage]]` of the block: a build in a repo of its own with `lines`, or the
    round `round_`."""
    rows = ["[[stage]]", f'id = "{id_}"']
    if round_ is not None:
        return "\n".join([*rows, f'round = "{round_}"', *lines])
    return "\n".join([*rows, f'repo = "repo-{id_.lower()}"',
                      f'branch = "branch-{id_.lower()}"', *lines])


def design(round_dir, *entries) -> None:
    (round_dir / "design.md").write_text(design_kit.with_rows(
        "# A design\n\nWhat the round builds.\n\n```toml rounds\n"
        + "\n\n".join(entries) + "\n```\n"), encoding="utf-8")


def fold():
    return freezing.freeze(ROUND, by="scout")


def folded(round_dir) -> states.State:
    return states.fold(log.read(log.round_log(round_dir)))


def refusals(round_dir, *entries) -> list[str]:
    design(round_dir, *entries)
    with pytest.raises(BadBlock) as refused:
        fold()
    return [f"{one.what} | {one.fix}" for one in refused.value.problems]


@pytest.mark.parametrize("line", ["tests", "Tests pass.", "the tests passed",
                                  "All tests are green", "TESTS: PASS"])
def test_the_tests_form_is_read_whatever_its_case_punctuation_and_filler(line):
    assert done_when.is_tests(line)


@pytest.mark.parametrize("line", ["the tests of the page pass", "tests fail",
                                  "a search finds the note", ""])
def test_a_line_that_says_more_than_the_tests_pass_is_no_tests_form(line):
    assert not done_when.is_tests(line)


@pytest.mark.parametrize(("more", "key"), [
    ('touches = ["fleet"]', "touches"), ('systems = ["windows"]', "systems")])
@pytest.mark.parametrize("line", ["tests", "The tests pass!", "all tests green"])
def test_a_stage_that_reaches_outside_is_refused_the_tests_form(round_dir, more, key,
                                                                line):
    said = refusals(round_dir, stage("B1", f'done_when = "{line}"', more))
    [refused] = [one for one in said if "says only that the tests pass" in one]
    assert f"names `{key}` and its `done_when`" in refused and "done_run" in refused


def test_a_stage_that_names_neither_touches_nor_systems_may_say_tests(round_dir):
    design(round_dir, stage("B1", 'done_when = "tests"'))
    fold()
    [recorded] = folded(round_dir).stages
    assert (recorded.done_when, done_when.owner(recorded)) == ("tests", done_when.CHECK)


def test_a_new_build_stage_with_no_line_is_refused_naming_the_key(round_dir):
    [said] = refusals(round_dir, stage("B1"))
    assert "the build stage B1 is new to the round and has no `done_when`" in said
    assert 'add done_when = "' in said


def test_a_stage_recorded_before_is_not_asked_for_a_line(round_dir):
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "repo-b1", "branch": "branch-b1"}, by="planner")
    design(round_dir, stage("B1"))
    assert fold().version == 1
    assert folded(round_dir).stages[0].done_when is None


def test_a_stage_of_an_earlier_version_is_not_asked_for_one_again(round_dir):
    design(round_dir, stage("B1", 'done_when = "tests"'))
    fold()
    design(round_dir, stage("B1", 'done_when = "tests"'))
    assert fold().plan.added == {}


@pytest.mark.parametrize("line", ['done_when = "tests"', 'touches = ["fleet"]',
                                  'done_run = ["moxi", "version"]'])
def test_a_child_round_takes_none_of_the_three_keys(round_dir, line):
    [said] = refusals(round_dir, stage("B1", line, round_="proj-a/a-child"))
    assert "done-when line" in said


def test_the_round_line_is_asked_where_the_version_first_plans_two_builds(round_dir):
    [said] = refusals(round_dir, stage("B1", 'done_when = "tests"'),
                      stage("B2", 'done_when = "tests"'))
    assert "the round plans 2 build stages and its block has no `done_when` at its top" in said

    design(round_dir, 'done_when = "both land"', stage("B1", 'done_when = "tests"'),
           stage("B2", 'done_when = "tests"'))
    fold()
    assert done_when.round_line(folded(round_dir)) == "both land"


def test_a_round_of_one_build_or_one_that_adds_no_build_is_not_asked(round_dir):
    design(round_dir, stage("B1", 'done_when = "tests"'))
    fold()
    # A second build stage recorded by hand: a version that adds none is not asked.
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B2", "repo": "repo-b2", "branch": "branch-b2"}, by="planner")
    design(round_dir, stage("B1", 'done_when = "tests"'))
    assert fold().version == 2


def test_the_three_fields_survive_the_log_on_both_paths(round_dir):
    design(round_dir, stage("B1", f'done_when = "{LINE}"', 'touches = ["harness"]',
                            'done_run = ["moxi", "{stage}"]'))
    fold()
    [frozen] = [one for one in log.read(log.round_log(round_dir))
                if one["type"] == "design.frozen"]
    [entry] = frozen["declared"]["stage"]
    assert {key: entry[key] for key in ("done_when", "touches", "done_run")} == {
        "done_when": LINE, "touches": ["harness"], "done_run": ["moxi", "{stage}"]}
    [recorded] = folded(round_dir).stages
    assert (recorded.done_when, recorded.touches, recorded.done_run) == (
        LINE, ("harness",), ("moxi", "{stage}"))

    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B2", "repo": "repo-b2", "branch": "branch-b2",
                "done_when": LINE, "touches": ["outside"], "done_run": ["moxi"]},
               by="planner")
    two = folded(round_dir).stages[1]
    assert (two.done_when, two.touches, two.done_run) == (LINE, ("outside",), ("moxi",))


def test_a_stage_whose_event_has_none_of_the_fields_reads_as_before(round_dir):
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "repo-b1", "branch": "branch-b1", "after": []},
               by="planner")
    [found] = folded(round_dir).stages
    assert (found.done_when, found.touches, found.done_run) == (None, (), None)
    assert done_when.owner(found) is None


@pytest.mark.parametrize(("again", "key"), [
    ('done_when = "the page shows it"', "done_when"),
    (f'done_when = "{LINE}"\ntouches = ["fleet"]', "touches"),
    (f'done_when = "{LINE}"\ndone_run = ["moxi"]', "done_run")])
def test_a_changed_line_on_a_commissioned_stage_is_refused_never_left_unread(
        round_dir, again, key):
    design(round_dir, stage("B1", f'done_when = "{LINE}"'))
    fold()
    commissioned(round_dir)
    [said] = refusals(round_dir, stage("B1", again))
    assert f"B1 is recorded with {key}" in said and "never change" in said


def commissioned(round_dir, stage_id: str = "B1") -> None:
    """A build of `stage_id` on record, as a commission writes it."""
    log.append(log.round_log(round_dir), "build.commissioned",
               {"stage": stage_id, "repo": f"repo-{stage_id.lower()}",
                "branch": f"branch-{stage_id.lower()}", "base": "0" * 40,
                "target": "main", "builder": "coder", "build": "0123456789abcdef"},
               by="planner")


@pytest.mark.parametrize("build", ["never-commissioned", "dropped"])
def test_a_stage_with_no_build_takes_a_changed_line_and_says_so(round_dir, capsys,
                                                                 build):
    design(round_dir, stage("B1", f'done_when = "{LINE}"'))
    fold()
    if build == "dropped":
        commissioned(round_dir)
        log.append(log.round_log(round_dir), "build.dropped",
                   {"stage": "B1", "by": "operator", "record": POINTER}, by="planner")
    design(round_dir, stage("B1", 'done_when = "the page shows it"',
                            'touches = ["fleet"]', 'done_run = ["moxi", "{tip}"]'))
    capsys.readouterr()

    assert main(["fold", ROUND, "--as", "scout"]) == 0

    out = capsys.readouterr().out
    assert f"changed: B1 done_when {LINE!r} to 'the page shows it'" in out
    assert "changed: B1 touches none to ['fleet']" in out
    assert "changed: B1 done_run none to ['moxi', '{tip}']" in out
    [frozen] = [one for one in log.read(log.round_log(round_dir))
                if one["type"] == "design.frozen" and one["version"] == 2]
    assert frozen["added"][done_when.CHANGED] == {"B1": {
        "done_when": {"was": LINE, "now": "the page shows it"},
        "touches": {"was": [], "now": ["fleet"]},
        "done_run": {"was": None, "now": ["moxi", "{tip}"]}}}
    [recorded] = folded(round_dir).stages
    assert (recorded.done_when, recorded.touches, recorded.done_run) == (
        "the page shows it", ("fleet",), ("moxi", "{tip}"))


def test_a_stage_with_no_build_never_drops_its_line(round_dir):
    design(round_dir, stage("B1", f'done_when = "{LINE}"'))
    fold()
    [said] = refusals(round_dir, stage("B1"))
    assert "B1 is recorded with done_when" in said and "never dropped" in said


def test_a_stage_recorded_with_no_line_gains_the_one_a_fold_gives_it(round_dir, capsys):
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "repo-b1", "branch": "branch-b1"}, by="planner")
    design(round_dir, stage("B1", f'done_when = "{LINE}"'))
    capsys.readouterr()

    assert main(["fold", ROUND, "--as", "scout"]) == 0

    assert "added: B1 now has the done-when line its block gives it" in (
        capsys.readouterr().out)
    assert folded(round_dir).stages[0].done_when == LINE


def test_a_round_line_on_record_is_never_dropped_unsaid(round_dir):
    two = (stage("B1", 'done_when = "tests"'), stage("B2", 'done_when = "tests"'))
    design(round_dir, 'done_when = "both land"', *two)
    fold()

    [said] = refusals(round_dir, *two)

    assert "the round has the done-when line 'both land' on record" in said
    assert 'put done_when = "both land" back at the top of the block' in said
    assert done_when.round_line(folded(round_dir)) == "both land"


def test_another_round_line_is_recorded_and_said(round_dir, capsys):
    two = (stage("B1", 'done_when = "tests"'), stage("B2", 'done_when = "tests"'))
    design(round_dir, 'done_when = "both land"', *two)
    fold()
    design(round_dir, 'done_when = "the page lists both"', *two)
    capsys.readouterr()

    assert main(["fold", ROUND, "--as", "scout"]) == 0

    assert ("changed: the round's done-when line 'both land' to 'the page lists both'"
            in capsys.readouterr().out)
    [frozen] = [one for one in log.read(log.round_log(round_dir))
                if one["type"] == "design.frozen" and one["version"] == 2]
    assert frozen["added"][done_when.ROUND_CHANGED] == {
        "was": "both land", "now": "the page lists both"}
    assert done_when.round_line(folded(round_dir)) == "the page lists both"


def test_the_round_line_is_the_newest_on_record(round_dir):
    path = log.round_log(round_dir)
    log.append(path, "design.frozen", {"version": 1, "digest": "0" * 64,
                                       "declared": {"done_when": "both land"}},
               by="scout")
    log.append(path, "design.frozen", {"version": 2, "digest": "1" * 64,
                                       "declared": {}}, by="scout")
    assert done_when.round_line(folded(round_dir)) == "both land"


# -- a stage built, checked and verified -------------------------------------------------

@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    # A finish's merge commit is the user's own, so the repo names who they are.
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    return git_repo


@pytest.fixture
def bare(tmp_path, add_project, capsys):
    """`bare(flow)`: the log of `a-round` of `proj-a` opened on `flow`, nothing more."""
    add_project("proj-a", notes_root=tmp_path / "notes")

    def open_it(flow: str) -> Path:
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow=flow)
        capsys.readouterr()
        return log.round_log(tmp_path / "notes" / "rounds" / "a-round")

    return open_it


@pytest.fixture
def configure(write_config):
    def write(check: str = CHECK) -> None:
        write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n")

    write()
    return write


@pytest.fixture
def opened(repo, configure, tmp_path, capsys):
    """`opened(flow="fix", **line)`: the round in `flow` with B1 declared on `work` with
    `line` (its `done_when`, `touches`, `done_run`), commissioned, one commit on it.
    Returns `(log, worktree repo)`."""

    def open_it(flow: str = "fix", **line):
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow=flow)
        path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
        log.append(path, "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": "work", "after": [], **line},
                   by="planner")
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        tree = type(repo)(made.worktree)
        tree.commit("work.txt", "the work")
        capsys.readouterr()
        return path, tree

    return open_it


def report(path: Path, head: str, *rows: str, name: str = "build-report.md",
           verdict: str = "publishable") -> Path:
    file = path.parent / name
    file.write_text(f"# {name}\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', f'verdict = "{verdict}"', 'pass = "full"',
        'by = "critic"', 'model = "a-model"', 'stage = "B1"', f'head = "{head}"', *rows])
        + "\n```\n", encoding="utf-8")
    return file


def answered(answer: str, until: str | None = None) -> tuple[str, ...]:
    rows = ["[done_when]", f'answer = "{answer}"', 'ran = "the page, opened by hand"',
            'saw = "the note listed"']
    return (*rows, f'until = "{until}"') if until is not None else tuple(rows)


def verify(path: Path, head: str, *rows: str, name: str = "build-report.md",
           verdict: str = "publishable"):
    return verdicts.record(
        ROUND, report(path, head, *rows, name=name, verdict=verdict), by="critic")


def folded_log(path: Path) -> states.State:
    return states.fold(log.read_round(path))


def gate_12(path: Path):
    state = folded_log(path)
    seen = checking.seen_of(state, ROUND, settings=own.load())["B1"]
    return [one for one in finish_gates.unmet(state, "B1", seen=seen, name=ROUND)
            if one.number == finish_gates.DONE_WHEN]


def runs(path: Path, step: str) -> list[dict]:
    return [one for one in log.read_round(path)
            if one["type"] == "check.ran" and one.get("step") == step]


def check(*more: str) -> int:
    return main(["check", ROUND, "B1", *more, "--as", "coder"])


RAN = "the page, opened by hand"
SAW = "the note listed"
#: A minor finding's id, built so the source holds no finding mark.
FINDING = "L" + "1"
MINOR = ("[[finding]]", f'id = "{FINDING}"', 'severity = "minor"', 'state = "open"',
         'text = "a name reads oddly"', 'goes = "later"')
BARE_FLOW = """\
[flows.bare-build]
steps = [
  { step = "build", by = "builder" },
  { step = "finish", by = "builder" },
]
"""
_PASS = json.dumps([sys.executable, "-c", "pass"])
RUN_FLOW = f"""\
[flows.with-run]
steps = [
  {{ step = "build", by = "builder" }},
  {{ step = "done-when", does = "command", before = "finish", argv = {_PASS} }},
  {{ step = "finish", by = "builder" }},
]
"""


def lead_mark(answer: str = "yes", *more: str, by: str = "planner") -> int:
    return main(["mark", ROUND, "B1", "--done-when", answer, "--ran", RAN, "--saw", SAW,
                 "--record", POINTER, *more, "--as", by])


def lead_answer(answer: str = "yes", *, until: str | None = None, by: str = "planner"):
    return done_when.answer(ROUND, "B1", answer, ran=RAN, saw=SAW, record=POINTER,
                            until=until, by=by)


def answered_events(path: Path) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == done_when.ANSWERED]


def with_flow(write_config, text: str) -> None:
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(CHECK)} }}\n\n{text}")


# -- the report's table ------------------------------------------------------------------

def test_a_checkers_line_needs_the_table_and_a_report_without_it_is_refused(opened):
    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")

    with pytest.raises(Refused) as refused:
        verify(path, tree.rev())
    assert "the report has no [done_when]" in str(refused.value)
    assert f"moxi rounds brief {ROUND} B1 --role check carries the line" in str(
        refused.value)

    verify(path, tree.rev(), *answered("yes"))
    assert folded_log(path).verdicts[-1].done_when == {
        "answer": "yes", "ran": "the page, opened by hand", "saw": "the note listed"}


@pytest.mark.parametrize("line", [{}, {"done_when": "tests"},
                                  {"done_when": LINE, "done_run": SAYS_YES}],
                         ids=["no-line", "tests", "done-run"])
def test_a_table_no_line_asked_the_checker_for_is_refused_as_not_asked(opened, line):
    path, tree = opened(**line)
    checking.check(ROUND, "B1", by="coder")

    with pytest.raises(Refused) as refused:
        verify(path, tree.rev(), *answered("yes"))
    assert "nothing asked for an answer" in str(refused.value)


def test_a_no_on_a_publishable_report_is_refused(opened):
    path, tree = opened(done_when=LINE)
    with pytest.raises(BadBlock, match="publishable"):
        verify(path, tree.rev(), *answered("no"))


@pytest.mark.parametrize(("rows", "said"), [
    (answered("wait"), "until"), ((*answered("yes"), 'until = "later"'), "until")])
def test_a_wait_needs_its_until_and_only_a_wait_has_one(opened, rows, said):
    path, tree = opened(done_when=LINE)
    with pytest.raises(BadBlock, match=said):
        verify(path, tree.rev(), *rows)


def test_an_old_report_without_the_table_is_read_again(opened):
    path, tree = opened()
    file = report(path, tree.rev())
    read = verdicts.report_block.read(file, reread=True)
    assert read.done_when is None


def test_the_template_shows_the_table_for_a_build_and_a_retro(capsys):
    for kind in ("build", "retro"):
        assert main(["next", "--schema", kind]) == 0
        assert "[done_when]" in capsys.readouterr().out


# -- the done-when step ------------------------------------------------------------------

def test_done_run_runs_right_after_the_check_passes_with_its_placeholders_filled(
        opened, capsys):
    path, tree = opened(done_when=LINE, done_run=SAYS_YES)

    assert check() == 0

    out = capsys.readouterr().out
    [ran] = runs(path, done_when.STEP)
    assert (ran["commit"], ran["exit_code"]) == (tree.rev(), 0)
    assert ran["argv"] == [*SAYS_YES[:-1], tree.rev()]
    assert f"done-when {ROUND} B1 at {tree.rev()[:12]}: yes" in out
    assert f"at {tree.rev()}" in Path(ran["output"]).expanduser().read_text(encoding="utf-8")
    assert gate_12(path) == []


def test_done_run_is_not_run_after_a_check_that_fails(opened, configure):
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)
    configure(FAILING)

    assert check() != 0

    assert runs(path, done_when.STEP) == []


def test_a_no_from_done_run_does_not_change_the_checks_exit_code(opened, capsys):
    path, tree = opened(done_when=LINE, done_run=SAYS_NO)

    assert check() == 0

    assert f"done-when {ROUND} B1 at {tree.rev()[:12]}: no, exit 3" in capsys.readouterr().out
    [gate] = gate_12(path)
    assert "its done_run said no at the tip: exit 3" in gate.unmet.reason
    assert gate.unmet.fix == f"moxi rounds check {ROUND} B1 --step done-when"


def check_alone(monkeypatch) -> None:
    """Run the check of B1 with no done-when run after it."""
    with monkeypatch.context() as patched:
        patched.setattr(checking, "done_when_after", lambda *_args, **_kwargs: None)
        checking.check(ROUND, "B1", by="coder")


def test_if_due_runs_done_run_and_after_a_pass_already_recorded_runs_it_once(
        opened, monkeypatch):
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)
    check_alone(monkeypatch)
    assert runs(path, done_when.STEP) == []

    assert check("--if-due") == 0
    assert len(runs(path, done_when.STEP)) == 1
    assert check("--if-due") == 0
    assert len(runs(path, done_when.STEP)) == 1


@pytest.fixture
def before_done_run(monkeypatch, update):  # noqa: F811 -- the fixture's value
    """The `update`, started once between the check's record and the run of `done_run`."""
    after = checking.done_when_after

    def as_it_comes(*args, **options):
        if not update.held:
            update.start()
        return after(*args, **options)

    monkeypatch.setattr(checking, "done_when_after", as_it_comes)
    return update


def test_an_install_before_done_run_never_runs_the_passed_check_twice(
        opened, capsys, before_done_run):
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)

    assert check() == 0

    assert before_done_run.held == []
    assert len(runs(path, checking.CHECK)) == 1 and runs(path, done_when.STEP) == []
    out = capsys.readouterr().out
    assert f"by hand: moxi rounds check {ROUND} B1 --step done-when" in out
    assert "an update of the install goes first" in out


def test_an_install_before_done_run_starts_a_check_if_due_again(
        opened, before_done_run):
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)

    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder", if_due=True)
    assert raised.value.code == before_done_run.code and before_done_run.was_met()
    assert len(runs(path, checking.CHECK)) == 1 and runs(path, done_when.STEP) == []

    # The fresh start, with the update through, yields to the pass and runs done_run.
    assert check("--if-due") == 0
    assert len(runs(path, checking.CHECK)) == 1 and len(runs(path, done_when.STEP)) == 1


def test_an_install_before_done_run_leaves_it_to_be_run_by_hand_after_a_run_on_a_lane(
        opened, lanes, before_done_run):  # noqa: F811 -- the fixture's value
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)
    lanes.configure()
    given: list = []

    assert checking.check(ROUND, "B1", by="coder", lane="far",
                          on_done_when=given.append).lane == "far"

    [refused] = given
    assert f"moxi rounds check {ROUND} B1 --step done-when" in refused.unmet[0].fix
    assert before_done_run.held == []
    assert len(runs(path, checking.CHECK)) == 1 and runs(path, done_when.STEP) == []


@pytest.mark.parametrize("more", [(), ("--aga",)], ids=["as given", "with --again"])
def test_a_check_if_due_on_a_lane_starts_again_with_its_own_words_less_again(
        opened, lanes, before_done_run, monkeypatch, more):  # noqa: F811 -- the same
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)
    lanes.configure()
    words = (ROUND, "B1", "--if-due", "--lane", "far")
    begun_as(monkeypatch, *words, *more)

    with pytest.raises(quiet.Restarted):
        checking.check(ROUND, "B1", by="coder", if_due=True, lane="far")

    assert before_done_run.was_met() and started_again_as(before_done_run, *words)
    [ran] = runs(path, checking.CHECK)
    assert ran["lane"] == "far" and runs(path, done_when.STEP) == []

    # The fresh start yields to the lane's pass and runs done_run here.
    assert check("--if-due", "--lane", "far") == 0
    assert len(runs(path, checking.CHECK)) == 1 and len(runs(path, done_when.STEP)) == 1


def test_an_install_before_done_run_makes_a_cloud_result_s_check_ask_no_fresh_session(
        opened, update):  # noqa: F811 -- the fixture's value
    path, tree = opened(done_when=LINE, done_run=SAYS_YES)
    green = cloud_check.CloudChecked(
        name=ROUND, stage="B1", commit=tree.rev(), merge_base=tree.rev(), branch="cloud/b1",
        state=cloud_check.GREEN, request={})
    update.start()

    with pytest.raises(quiet.Blocked) as raised:
        checking.done_when_after(green, by="coder", settings=own.load())

    assert raised.value.done == (cloud_check.AGAIN,)
    assert runs(path, done_when.STEP) == []


def test_step_done_when_runs_it_alone(opened):
    path, _tree = opened(done_when=LINE, done_run=SAYS_YES)

    assert check("--step", done_when.STEP) == 0

    assert len(runs(path, done_when.STEP)) == 1
    assert runs(path, checking.CHECK) == []


def test_a_moved_tip_needs_a_new_run(opened):
    path, tree = opened(done_when=LINE, done_run=SAYS_YES)
    assert check() == 0
    tree.commit("more.txt", "more work")

    [gate] = gate_12(path)
    assert "ran at" in gate.unmet.reason and "not at the tip" in gate.unmet.reason
    assert check() == 0
    assert gate_12(path) == []


def test_a_stage_without_done_run_has_no_done_when_step(opened):
    path, _tree = opened(done_when=LINE)
    state = folded_log(path)
    assert not done_when.has_step(state, "B1")
    assert done_when.STEP not in checking.command_steps(state)
    assert check() == 0
    assert runs(path, done_when.STEP) == []


# -- gate 12 -----------------------------------------------------------------------------

def test_gate_12_passes_where_the_stage_declares_no_line(opened):
    path, tree = opened()
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev())
    assert gate_12(path) == []


def test_gate_12_leaves_the_tests_form_to_the_check(opened):
    path, tree = opened(done_when="tests")
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev())
    assert gate_12(path) == []


def test_gate_12_holds_done_run_unrun_and_names_code_and_the_command(opened,
                                                                     monkeypatch):
    path, tree = opened(done_when=LINE, done_run=SAYS_YES)
    check_alone(monkeypatch)
    verify(path, tree.rev())

    [gate] = gate_12(path)
    assert "the owner is code" in gate.unmet.reason
    assert "has no run" in gate.unmet.reason
    assert gate.unmet.fix == f"moxi rounds check {ROUND} B1 --step done-when"


def test_gate_12_holds_a_checkers_line_until_answered_at_the_tip(opened, configure):
    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *answered("yes"))
    assert gate_12(path) == []

    tree.commit("more.txt", "more work")
    checking.check(ROUND, "B1", by="coder")
    [gate] = gate_12(path)
    assert "the owner is the checker" in gate.unmet.reason
    assert "the answer was given at an older tip" in gate.unmet.reason
    assert f"moxi rounds verdict {ROUND} <your report>" in gate.unmet.fix


def test_gate_12_holds_a_checkers_line_with_no_report(opened):
    path, _tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")

    [gate] = gate_12(path)
    assert "the owner is the checker" in gate.unmet.reason
    assert "gives no answer" in gate.unmet.reason


def test_gate_12_takes_a_wait_as_an_answer(opened):
    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *answered("wait", UNTIL))
    assert gate_12(path) == []


def test_lead_answers_a_skipped_verification_and_finish_passes(opened, capsys):
    path, tree = opened(done_when=LINE)
    assert check() == 0
    capsys.readouterr()
    assert main(["rule", ROUND, "skip:verify-build:B1", "--record", POINTER, "--as",
                 "planner"]) == 0

    [gate] = gate_12(path)
    assert "the owner is the lead" in gate.unmet.reason
    assert "the verification of B1 is skipped" in gate.unmet.reason
    assert gate.unmet.fix == (
        f"moxi rounds mark {ROUND} B1 --done-when yes --ran TEXT --saw TEXT --record PTR")
    assert main(["finish", ROUND, "B1", "--as", "coder"]) != 0
    assert "the owner is the lead" in capsys.readouterr().err
    assert main(["mark", ROUND, "B1", "--done-when", "yes", "--ran", RAN, "--saw", SAW,
                 "--record", POINTER, "--as", "coder"]) != 0
    assert "own builder" in capsys.readouterr().err
    assert answered_events(path) == []

    assert lead_mark() == 0
    assert f"{ROUND} B1: done-when yes at {tree.rev()[:12]}" in capsys.readouterr().out
    assert gate_12(path) == []
    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0
    capsys.readouterr()
    assert lead_mark() != 0
    assert "no open build" in capsys.readouterr().err


def test_lead_answers_where_the_flow_has_no_verify_build(opened, write_config):
    with_flow(write_config, BARE_FLOW)
    path, _tree = opened("bare-build", done_when=LINE)

    [gate] = gate_12(path)
    assert "the flow has no verify-build step" in gate.unmet.reason
    assert "the owner is the lead" in gate.unmet.reason
    lead_answer()
    assert gate_12(path) == []


def test_lead_answers_where_the_check_is_skipped(opened):
    path, _tree = opened(done_when="tests")
    rule("skip:check:B1")

    [gate] = gate_12(path)
    assert "the check of B1 is skipped" in gate.unmet.reason
    assert "the owner is the lead" in gate.unmet.reason
    lead_answer()
    assert gate_12(path) == []


def test_lead_answers_not_where_a_passed_check_stands(opened):
    path, _tree = opened(done_when="tests")
    assert check() == 0
    rule("skip:check:B1")
    assert gate_12(path) == []


def test_lead_answers_where_no_check_is_declared(opened, write_config):
    path, _tree = opened(done_when="tests")
    write_config("[projects.proj-a]\n")

    [gate] = gate_12(path)
    assert "proj-a declares no check" in gate.unmet.reason
    lead_answer()
    assert gate_12(path) == []


def test_lead_answers_where_done_when_is_skipped(opened, write_config):
    with_flow(write_config, RUN_FLOW)
    path, _tree = opened("with-run", done_when=LINE, done_run=SAYS_YES)
    rule("skip:done-when:B1")

    [gate] = gate_12(path)
    assert "the done-when step of B1 is skipped" in gate.unmet.reason
    assert "the owner is the lead" in gate.unmet.reason


def test_lead_answers_not_where_a_passed_done_run_stands(opened, write_config):
    with_flow(write_config, RUN_FLOW)
    path, tree = opened("with-run", done_when=LINE, done_run=SAYS_YES)
    assert check() == 0
    rule("skip:done-when:B1")
    assert gate_12(path) == []

    tree.commit("more.txt", "more work")
    [gate] = gate_12(path)
    assert "the owner is the lead" in gate.unmet.reason
    assert "the done-when step of B1 is skipped" in gate.unmet.reason


def test_lead_answers_not_while_the_owner_still_does(opened):
    path, _tree = opened(done_when=LINE)
    with pytest.raises(Refused, match="answered by its owner") as refused:
        lead_answer()
    assert "the checker" in str(refused.value)
    assert f"moxi rounds verdict {ROUND}" in refused.value.unmet[0].fix
    assert answered_events(path) == []


def test_a_checkers_answer_stands_until_the_tip_moves(opened):
    path, tree = opened(done_when=LINE)
    verify(path, tree.rev(), *answered("yes"))
    rule("skip:verify-build:B1")
    assert gate_12(path) == []

    tree.commit("more.txt", "more work")
    [gate] = gate_12(path)
    assert "the owner is the lead" in gate.unmet.reason
    assert "no answer is recorded" in gate.unmet.reason


def test_a_publishable_report_while_verification_is_skipped_answers(opened):
    path, tree = opened(done_when=LINE)
    rule("skip:verify-build:B1")
    verify(path, tree.rev(), *answered("yes"))
    assert gate_12(path) == []


def test_lead_answers_refuses_a_no_and_a_bad_wait(opened):
    opened(done_when=LINE)
    rule("skip:verify-build:B1")
    with pytest.raises(BadArgument, match="isn't met"):
        lead_answer("no")
    with pytest.raises(BadArgument, match="--until"):
        lead_answer("wait")
    with pytest.raises(BadArgument, match="--until"):
        lead_answer("yes", until="later")
    with pytest.raises(BadArgument, match="--ran"):
        done_when.answer(ROUND, "B1", "yes", ran="  ", saw=SAW, record=POINTER,
                         by="planner")


def test_lead_answers_refuses_a_stage_with_no_line(opened):
    opened()
    with pytest.raises(Refused, match="no done-when line"):
        lead_answer()


def test_lead_answers_refuses_a_dropped_build_and_a_dropped_round(opened):
    path, _tree = opened(done_when=LINE)
    assert main(["drop", ROUND, "B1", "--by", "operator", "--record", POINTER,
                 "--as", "planner"]) == 0
    with pytest.raises(Refused, match="no open build"):
        lead_answer()
    assert main(["drop", ROUND, "--by", "operator", "--record", POINTER,
                 "--as", "planner"]) == 0
    with pytest.raises(Refused, match="was dropped"):
        lead_answer()
    assert answered_events(path) == []


def test_lead_answers_flags_go_only_with_done_when(opened, capsys):
    opened(done_when=LINE)
    assert main(["mark", ROUND, "B1", "--ran", RAN, "--as", "planner"]) != 0
    assert "--done-when" in capsys.readouterr().err


def test_lead_answers_once_for_both_skips(opened):
    path, _tree = opened(done_when=LINE)
    rule("skip:check:B1")
    rule("skip:verify-build:B1")
    [gate] = gate_12(path)
    assert "the verification of B1 is skipped" in gate.unmet.reason
    lead_answer()
    assert gate_12(path) == []


def test_lead_answers_and_a_skip_taken_back_returns_the_owner(opened):
    path, _tree = opened(done_when=LINE)
    made = rule("skip:verify-build:B1")
    lead_answer()
    assert gate_12(path) == []
    rule(f"revoke:{made.id}")
    [gate] = gate_12(path)
    assert "the owner is the checker" in gate.unmet.reason
    assert "the owner is the lead" not in gate.unmet.reason


def test_lead_answers_with_a_wait_that_holds_the_close(opened, capsys):
    path, _tree = opened(done_when=LINE)
    assert check() == 0
    rule("skip:verify-build:B1")
    assert lead_mark("wait", "--until", UNTIL) == 0
    capsys.readouterr()

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0
    capsys.readouterr()
    assert main(["show", ROUND]) == 0
    assert "B1.W1" in capsys.readouterr().out
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1"]

    assert main(["mark", ROUND, "B1.W1", "--done", "--record", POINTER]) == 0
    assert waits.open_of(folded_log(path)) == ()


def test_lead_answers_keeps_a_wait_id(opened):
    path, _tree = opened(done_when=LINE)
    rule("skip:verify-build:B1")
    first = lead_answer("wait", until=UNTIL)
    again = lead_answer("wait", until=UNTIL)
    assert (first.event["wait"], again.event["wait"]) == ("W1", "W1")
    assert len(answered_events(path)) == 2
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1"]

    other = lead_answer("wait", until="a second thing")
    assert other.event["wait"] == "W2"
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1", "B1.W2"]
    lead_answer("yes")
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1", "B1.W2"]


def test_lead_answers_and_a_report_shares_the_id(opened):
    path, tree = opened(done_when=LINE)
    verify(path, tree.rev(), "[[wait]]", 'id = "W1"', 'text = "look on a phone"',
           *answered("yes"))
    assert "W1" in findings.taken(folded_log(path), "B1")
    rule("skip:verify-build:B1")
    marked = lead_answer("wait", until=UNTIL)
    assert marked.event["wait"] == "W2"
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1", "B1.W2"]

    verify(path, tree.rev(), "[[wait]]", 'id = "W2"', f'text = "{UNTIL}"',
           *answered("wait", UNTIL), name="restated.md")
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1", "B1.W2"]
    with pytest.raises(Refused, match="one item"):
        verify(path, tree.rev(), "[[wait]]", 'id = "W2"', 'text = "not the same"',
               *answered("yes"), name="clash.md")


def test_lead_answers_then_a_commit_asks_again(opened):
    path, tree = opened(done_when=LINE)
    verify(path, tree.rev(), *MINOR, *answered("yes"), verdict="fold-first")
    rule("skip:verify-build:B1")
    lead_answer()
    assert gate_12(path) == []

    tree.commit("more.txt", "more work")
    [gate] = gate_12(path)
    assert "the lead's answer" in gate.unmet.reason
    assert f"a new answer of the lead's at {tree.rev()[:7]} is owed" in gate.unmet.reason
    assert "re-check" not in gate.unmet.reason
    fixes.fix(ROUND, "B1." + FINDING, [tree.rev()], no_behaviour_change=True, by="planner")
    assert gate_12(path) == []


def test_a_leads_wait_may_be_marked_misfiled_while_the_build_is_open(opened):
    path, _tree = opened(done_when=LINE)
    rule("skip:verify-build:B1")
    lead_answer("wait", until=UNTIL)
    assert main(["mark", ROUND, "B1.W1", "--misfiled", "--record", POINTER,
                 "--as", "planner"]) == 0
    [one] = [item for item in waits.of_round(folded_log(path)) if item.key == "B1.W1"]
    assert one.open and one.misfiled == POINTER


# -- a checker's wait --------------------------------------------------------------------

def test_a_wait_is_the_next_free_waiting_item_beside_the_reports_own(opened):
    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), "[[wait]]", 'id = "W1"', 'text = "look on a phone"',
           *answered("wait", UNTIL))

    state = folded_log(path)
    assert [(one.key, one.text) for one in waits.open_of(state)] == [
        ("B1.W1", "look on a phone"), ("B1.W2", UNTIL)]
    assert state.verdicts[-1].done_when["wait"] == "W2"


def test_a_wait_lets_finish_pass_and_holds_the_close_until_marked_done(opened, capsys):
    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *answered("wait", UNTIL))

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0
    capsys.readouterr()
    assert main(["show", ROUND]) == 0
    assert "B1.W1" in capsys.readouterr().out
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1"]

    assert main(["mark", ROUND, "B1.W1", "--done", "--record", POINTER]) == 0
    assert waits.open_of(folded_log(path)) == ()


def test_a_recheck_restating_the_same_until_adds_no_waiting_item(opened):
    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *answered("wait", UNTIL))
    verify(path, tree.rev(), *answered("wait", UNTIL), name="recheck.md")

    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1"]


# -- the round's line at the close -------------------------------------------------------

def retro(path: Path, *rows: str) -> None:
    file = path.parent / "retro-report.md"
    file.write_text("# retro\n\n```toml rounds\n" + "\n".join([
        'kind = "retro"', 'by = "worker"', 'model = "a-model"', *rows]) + "\n```\n",
        encoding="utf-8")
    verdicts.record(ROUND, file, by="worker")


def line_frozen(path: Path, line: str) -> None:
    """A version of the design that declares the round's line `line`."""
    log.append(path, "design.frozen", {"version": 1, "digest": "0" * 64,
                                       "declared": {"done_when": line}}, by="scout")


def retro_answered(path: Path, answer: dict | None) -> None:
    """A retro report's verdict with `answer`, as its event holds it."""
    fields = {"kind": "retro", "by": "worker", "model": "a-model"}
    if answer is not None:
        fields["done_when"] = answer
    log.append(path, "verdict.recorded", fields, by="worker")


def test_a_round_line_holds_the_close_until_a_yes_or_a_wait(bare):
    path = bare("small")
    line_frozen(path, "both builds land")
    assert list(done_when.round_waits(folded_log(path))) == []

    retro_answered(path, {"answer": "no", "ran": "the page", "saw": "one build"})
    [said] = done_when.round_waits(folded_log(path))
    assert "answered yes or wait by a retro report" in said
    assert "answer no: one build" in said

    retro_answered(path, {"answer": "yes", "ran": "the page", "saw": "both"})
    assert list(done_when.round_waits(folded_log(path))) == []
    retro_answered(path, {"answer": "wait", "ran": "the page", "saw": "one",
                          "until": UNTIL})
    assert list(done_when.round_waits(folded_log(path))) == []
    assert done_when.shown_line(done_when.round_shown(folded_log(path))) == (
        f"done when: both builds land   waits until: {UNTIL}")


def test_a_round_with_no_line_or_no_retro_step_does_not_wait_on_one(bare):
    path = bare("small")
    retro_answered(path, None)
    assert list(done_when.round_waits(folded_log(path))) == []
    assert done_when.round_shown(folded_log(path)) is None


def test_a_round_line_with_its_retro_skipped_does_not_wait_forever(bare):
    path = bare("small")
    line_frozen(path, "both builds land")
    retro_answered(path, None)
    assert list(done_when.round_waits(folded_log(path)))
    assert main(["rule", ROUND, "skip:retro", "--record", POINTER, "--as",
                 "planner"]) == 0
    assert list(done_when.round_waits(folded_log(path))) == []


def test_a_round_line_on_a_flow_with_no_retro_step_does_not_wait(bare):
    path = bare("fix")
    line_frozen(path, "both builds land")
    retro_answered(path, None)
    assert list(done_when.round_waits(folded_log(path))) == []


def test_a_retro_of_a_round_with_no_line_is_refused_the_table(bare):
    path = bare("small")
    with pytest.raises(Refused, match="nothing asked for an answer"):
        retro(path, *answered("yes"))


# -- gate 2 and a rejected decision ------------------------------------------------------

DECISION = ("[[decision]]", 'id = "M1"', 'weight = "major"', "forecloses = false",
            'text = "the page is read again on each visit"')
OWED = "decision B1.M1 was rejected and its fix is owed"


def rule(item: str, **more):
    return ruling.rule(ROUND, item=item, record=POINTER, by="planner", **more)


@pytest.fixture
def rejected(opened):
    """B1 checked and verified at its tip with a decision M1, which a ruling rejected."""
    path, tree = opened()
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *DECISION)
    made = rule("B1.M1=reject")
    return path, tree, made


def findings_gate(path: Path):
    state = folded_log(path)
    seen = checking.seen_of(state, ROUND, settings=own.load())["B1"]
    return [one for one in finish_gates.unmet(state, "B1", seen=seen, name=ROUND)
            if one.number == finish_gates.FINDINGS]


def test_a_rejected_decision_holds_finish_naming_the_mark(rejected, capsys):
    path, _tree, _made = rejected

    [gate] = findings_gate(path)
    assert gate.unmet.reason == OWED
    assert gate.unmet.fix == (f"fix it, then moxi rounds mark {ROUND} B1.M1 --done "
                              "--record SHA")
    assert main(["finish", ROUND, "B1", "--as", "coder"]) != 0
    assert OWED in capsys.readouterr().err


def test_next_shows_finish_waiting_for_the_fix_with_its_command(rejected, capsys):
    path, tree, _made = rejected
    capsys.readouterr()

    assert main(["next", ROUND]) == 0

    out = capsys.readouterr().out
    assert OWED in out
    assert f"moxi rounds mark {ROUND} B1.M1 --done --record SHA" in out


def test_the_reread_after_the_actions_catches_a_rejection_made_during_them(
        opened, monkeypatch):
    path, tree = opened()
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *DECISION)
    real = finishing._found

    def then_reject(*args, **kwargs):
        made = real(*args, **kwargs)
        rule("B1.M1=reject")
        monkeypatch.setattr(finishing, "_found", real)
        return made

    monkeypatch.setattr(finishing, "_found", then_reject)
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")

    assert OWED in str(refused.value)
    assert not [one for one in log.read_round(path) if one["type"] == "finish.done"]


def test_a_fix_marked_done_lets_finish_pass(rejected):
    path, _tree, _made = rejected
    assert main(["mark", ROUND, "B1.M1", "--done", "--record", POINTER]) == 0
    assert findings_gate(path) == []


def test_a_rejection_taken_back_holds_nothing(rejected):
    path, _tree, made = rejected
    rule(f"revoke:{made.id}")
    assert findings_gate(path) == []


def test_a_rejection_replaced_by_an_acceptance_holds_nothing(rejected):
    path, _tree, made = rejected
    rule("B1.M1=accept", supersedes=made.id)
    assert findings_gate(path) == []


def test_a_decision_rejected_after_landing_holds_only_the_close(opened, capsys):
    path, tree = opened()
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev(), *DECISION)
    finishing.finish(ROUND, "B1", by="coder")
    rule("B1.M1=reject")

    # The build stays finished; the fix owed is a waiting item, which the close reads.
    assert [one["type"] for one in log.read_round(path)].count("finish.done") == 1
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.M1"]
    capsys.readouterr()
    assert main(["show", ROUND]) == 0
    shown = capsys.readouterr().out
    assert "B1.M1" in shown[shown.index("close"):]


def test_design_kit_adds_the_round_line_only_where_two_builds_are_planned():
    one = "```toml rounds\n" + stage("B1") + "\n```\n"
    two = "```toml rounds\n" + stage("B1") + "\n\n" + stage("B2") + "\n```\n"
    assert design_kit.with_round_line(one) == one
    assert design_kit.ROUND_LINE in design_kit.with_round_line(two)


# -- a wait told when it comes -----------------------------------------------------------

def test_a_wait_on_a_date_is_told_to_the_rounds_lead_once_after_it_comes(opened, capsys,
                                                                          monkeypatch):
    import time

    from test_later import Comms

    from moxi_rounds import later, later_look, leads

    path, tree = opened(done_when=LINE)
    leads.mark(ROUND, "lead-x", by="planner")
    checking.check(ROUND, "B1", by="coder")
    file = report(path, tree.rev(), *answered("wait", "2d"))
    assert main(["verdict", ROUND, str(file), "--as", "critic"]) == 0
    assert "code can't read this wait" not in capsys.readouterr().out
    monkeypatch.setattr(later, "_queue_owner", lambda: None)
    comms, now_s = Comms(), time.time()

    later_look.look(comms=comms, now_s=now_s + 3600, say=lambda line: None)
    assert comms.calls == []
    for hours in (49, 50, 72):
        later_look.look(comms=comms, now_s=now_s + hours * 3600, say=lambda line: None)

    [call] = comms.calls
    assert call["to"] == ["lead-x"]
    assert call["text"].startswith(f"Done-when waits of {ROUND} for lead-x:")
    assert "- B1.W1 (2d)" in call["text"]
    assert f"moxi rounds mark {ROUND} B<n>.W<k> --done --record PTR" in call["text"]
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1"]


def test_a_wait_in_other_words_prints_the_forms_it_could_take_and_is_refused_nothing(
        opened, capsys):
    from moxi_rounds import reaching

    path, tree = opened(done_when=LINE)
    checking.check(ROUND, "B1", by="coder")
    file = report(path, tree.rev(), *answered("wait", UNTIL))

    assert main(["verdict", ROUND, str(file), "--as", "critic"]) == 0

    out = capsys.readouterr().out
    assert "code can't read this wait, so no look tells the lead when it comes" in out
    assert reaching.FORMS in out
    assert [one.key for one in waits.open_of(folded_log(path))] == ["B1.W1"]
