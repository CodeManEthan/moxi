"""A queue project's check by CI (`check_by = "ci"`): the setting and its refusals, the
`build_workflows` class, the records a check by CI writes, the check gate and join's
gate 3 reading the `check.ran` by CI, no pre-check gate for such a build, the branches it
refuses, and a project checked here left as it was."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest
from moxi.config import ConfigError
from quiet_kit import (begun_as, comes_with_the_place, started_again_as,  # noqa: F401
                       update)
from test_ci import Stub, bare_remote, run
from test_queue_join import no_lander_process, repo, verify  # noqa: F401 -- fixtures

from moxi_rounds import (checking, ci, commission_block, commissioning, doctor,
                         finish_gates, joining, log, opening, quiet, settings, steps)
from moxi_rounds import state as states
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
PY = sys.executable
FLOW = ".github/workflows/ci.yml"
BUILD = ".github/workflows/check.yml"
OTHER_BUILD = ".github/workflows/build.yml"
IDS = {FLOW: 11, BUILD: 13, OTHER_BUILD: 14}
REFUSE = shlex.join([PY, "-c", "raise SystemExit(3)"])


def marker_command(marker: Path, *more: str) -> str:
    """A command line that writes `marker` when it runs."""
    return shlex.join([PY, "-c", f"from pathlib import Path; "
                                 f"Path({str(marker)!r}).write_text('ran')", *more])


@pytest.fixture
def stub(tmp_path):
    found = Stub(tmp_path / "stub")
    found.ids(IDS)
    return found


@pytest.fixture
def configure(write_config, stub, tmp_path):
    """`configure(check_by="ci", build=(BUILD,), precheck=False)`: a queue project
    whose `ci` reads the stub and pushes to `ci/{branch}`; its scoped check and
    `ci.local` write a marker file each when they run. With `precheck`, the check table
    names a pre-check gate that refuses every run."""

    def write(check_by: str = "ci", *, build=(BUILD,), precheck: bool = False) -> None:
        full = shlex.join([PY, "-c", "print('full ran')"])
        scoped = marker_command(tmp_path / "scoped-ran", "--base", "{base}")
        gate = (f", precheck = {json.dumps(REFUSE)}, precheck_run = {json.dumps(REFUSE)}, "
                f"settings = {json.dumps(REFUSE)}" if precheck else "")
        table = (f'workflows = ["{FLOW}"], build_workflows = {json.dumps(list(build))}, '
                 f"local = {{ command = {json.dumps(marker_command(tmp_path / 'local-ran'))} }}, "
                 f'remote = "origin", ref = "ci/{{branch}}", '
                 f"status = {json.dumps(stub.argv('status', '{tip}'))}, "
                 f"ids = {json.dumps(stub.argv('ids'))}, "
                 f"jobs = {json.dumps(stub.argv('jobs', '{run}'))}")
        write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "{check_by}"\n'
                     f"check = {{ command = {json.dumps(full)}, "
                     f"scoped = {json.dumps(scoped)}{gate} }}\n"
                     f"ci = {{ {table} }}\n")

    write()
    return write


@pytest.fixture
def made(repo, configure, tmp_path, capsys):  # noqa: F811 -- repo is a fixture
    """`made(branch="work", **line)`: the round opened with B1, declared with `line`,
    commissioned on `branch` and one commit of work on it, a bare `origin` beside the
    repo. Returns `(round log, worktree
    repo, the bare remote)`."""

    def make(branch: str = "work", **line):
        bare = bare_remote(repo, tmp_path)
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow="fix")
        path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
        log.append(path, "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": branch, "after": [], **line},
                   by="planner")
        done = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        tree = type(repo)(done.worktree)
        tree.commit("work.txt", "the work")
        capsys.readouterr()
        return path, tree, bare

    return make


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == kind]


def at(stub: Stub, tip: str, **fields) -> None:
    stub.runs([run(**{"headSha": tip, "workflowDatabaseId": IDS[BUILD],
                      "databaseId": 77, **fields})])


def seen_and_state(path: Path):
    state = states.fold(log.read_round(path))
    return state, checking.seen_of(state, ROUND, settings=settings.load())


def check_step(path: Path) -> steps.Step:
    state, seen = seen_and_state(path)
    return steps.one(state, "check", "B1", name=ROUND, seen=seen)


# -- the setting -------------------------------------------------------------------------

CHECK = 'check = { command = "make check", scoped = "make check --base {base}" }\n'
CI = ('ci = { workflows = ["ci.yml"], build_workflows = ["check.yml"], local = "none", '
      'remote = "origin", ref = "ci/{branch}" }\n')


def test_check_by_reads_local_unless_set_and_ci_where_set():
    settings.check_text(f'[projects.proj-a]\nland = "queue"\ncheck_by = "ci"\n{CHECK}{CI}')
    assert settings.build_setting(settings.load(), "proj-a", "check_by") == "local"


@pytest.mark.parametrize("table, key, said", [
    (f'land = "queue"\ncheck_by = "github"\n{CHECK}{CI}', "check_by", "cannot be"),
    (f'check_by = "ci"\n{CHECK}{CI}', "check_by", 'whose land is not "queue"'),
    (f'land = "queue"\ncheck_by = "ci"\n{CHECK}'
     'ci = { workflows = ["ci.yml"], build_workflows = ["check.yml"], local = "none" }\n',
     "check_by", "names no ref"),
    (f'land = "queue"\ncheck_by = "ci"\n{CHECK}'
     'ci = { workflows = ["ci.yml"], local = "none", remote = "origin", '
     'ref = "ci/{branch}" }\n', "check_by", "names no build_workflows"),
    (f'land = "queue"\n{CHECK}'
     'ci = { workflows = ["ci.yml"], build_workflows = [], local = "none" }\n',
     "ci.build_workflows", "names no workflow"),
    (f'land = "queue"\n{CHECK}'
     'ci = { workflows = ["ci.yml"], build_workflows = "check.yml", local = "none" }\n',
     "ci.build_workflows", "not a list"),
    (f'land = "queue"\n{CHECK}'
     'ci = { workflows = ["ci.yml"], build_workflows = [{ path = "check.yml", '
     'jobs = ["a"], reads_candidates = true }], local = "none" }\n',
     "ci.build_workflows.reads_candidates", "only a ci.workflows entry"),
    (f'land = "queue"\n{CHECK}'
     'ci = { workflows = ["ci.yml"], build_workflows = ["../check.yml"], local = "none" }\n',
     "ci.build_workflows", "not a path inside the repo"),
])
def test_the_config_check_refuses_a_check_by_ci_it_can_t_read(table, key, said):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f"[projects.proj-a]\n{table}")

    assert key in str(caught.value) and said in str(caught.value)


def test_the_build_workflows_are_a_class_of_their_own(write_config):
    write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "ci"\n{CHECK}'
                 'ci = { workflows = ["ci.yml", { path = "queue.yml", jobs = ["pick"], '
                 'reads_candidates = true }], build_workflows = [{ path = "check.yml", '
                 'jobs = ["pick", "web"], matrix = ["scoped (*)"], pick = "pick" }], '
                 'local = "none", remote = "origin", ref = "ci/{branch}" }\n')
    found = ci.declared(settings.load(), "proj-a")

    assert [one.path for one in found.full_workflows] == ["ci.yml"]
    assert [one.path for one in found.candidate_workflows] == ["queue.yml"]
    assert found.build_workflows == (ci.Workflow("check.yml", ("pick", "web"),
                                                 ("scoped (*)",), "pick"),)
    assert ci.now_of(found, {}, is_build=True) == ci.Now(found.build_workflows, None)
    assert checking.by_ci(settings.load(), "proj-a")


def test_the_doctor_s_ci_row_names_a_check_by_ci_and_its_build_workflows(
        repo, configure):  # noqa: F811 -- repo is a fixture
    [row] = [one for one in doctor.rows() if one.name == "ci proj-a"]

    assert row.state == "ok"
    assert f"Its builds are checked by CI, read under {BUILD}." in row.detail


# -- the check and its records -----------------------------------------------------------

def test_a_green_check_by_ci_pushes_and_records_the_read_and_a_check_ran_by_ci(
        made, stub, repo, tmp_path):  # noqa: F811 -- repo is a fixture
    path, tree, bare = made()
    at(stub, tree.rev())

    done = checking.check(ROUND, "B1", by="coder")

    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()
    [read] = events(path, ci.READ)
    [ran] = events(path, checking.RAN)
    pushed = {"remote": "origin", "ref": "ci/work"}
    assert (read["reading"], read["run"], read["pushed"]) == (ci.GREEN, [77], pushed)
    assert [one["path"] for one in read["workflows"]] == [BUILD]
    assert (ran["step"], ran["by"], ran["commit"], ran["merge_base"], ran["exit_code"]) == (
        checking.CHECK, checking.BY_CI, tree.rev(), repo.rev("main"), 0)
    assert ran["place"] == "ci" and "declared" not in ran
    assert (ran["run"], ran["pushed"], ran["workflows"]) == ([77], pushed,
                                                             read["workflows"])
    assert "argv" not in ran
    assert done.passed and done.ran == ran and done.local is None
    assert not (tmp_path / "scoped-ran").exists() and not (tmp_path / "local-ran").exists()
    assert check_step(path).state == steps.DONE


def test_a_run_by_ci_is_read_by_its_own_gate_beside_runs_here(made, stub):
    from moxi_rounds import api

    path, tree, _bare = made()
    at(stub, tree.rev())
    checking.check(ROUND, "B1", by="coder")
    [green] = events(path, checking.RAN)

    def record(**fields) -> None:
        log.append(path, checking.RAN, {
            **{key: value for key, value in green.items()
               if key not in (*log.events.ENVELOPE, "by", "place")}, **fields},
            by="coder")

    # A red run here takes no green by CI away, and a later red by CI hides both a green
    # by CI and one here.
    record(argv=["make"], exit_code=1)
    assert check_step(path).state == steps.DONE
    record(**{"by": checking.BY_CI}, exit_code=1)
    assert check_step(path).state != steps.DONE
    assert api.check_due(ROUND, "B1")["reason"] == "check-passed-at-tip"
    assert checking.check(ROUND, "B1", by="coder", full=True).passed
    assert check_step(path).state == steps.DONE
    record(**{"by": checking.BY_CI}, exit_code=1)
    assert check_step(path).state != steps.DONE


def test_a_red_check_by_ci_records_exit_1_and_leaves_the_check_owed(made, stub):
    path, tree, _bare = made()
    at(stub, tree.rev(), conclusion="failure")

    checking.check(ROUND, "B1", by="coder")

    [ran] = events(path, checking.RAN)
    assert (ran["by"], ran["exit_code"]) == (checking.BY_CI, 1)
    step = check_step(path)
    assert step.state != steps.DONE
    assert step.owes == ("by CI: the check by CI at "
                         f"{tree.rev()[:12]} exited 1: CI read red there",)


@pytest.mark.parametrize("runs", [[{"status": "in_progress", "conclusion": None}], []])
def test_a_pending_or_absent_run_is_read_and_no_check_ran_is_written(made, stub, runs):
    path, tree, _bare = made()
    stub.runs([run(**{"headSha": tree.rev(), "workflowDatabaseId": IDS[BUILD], **one})
               for one in runs])

    checking.check(ROUND, "B1", by="coder")

    [read] = events(path, ci.READ)
    assert read["reading"] in (ci.PENDING, ci.ABSENT)
    assert not events(path, checking.RAN)
    assert check_step(path).state != steps.DONE


@pytest.mark.parametrize("comes", ["before the push", "with the ticket"])
def test_an_update_of_the_install_goes_before_a_check_by_ci(
        made, stub, repo, update, monkeypatch, comes):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    at(stub, tree.rev())
    if comes == "before the push":
        update.start()
    else:
        comes_with_the_place(monkeypatch, update)

    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder")

    assert raised.value.code == update.code and update.was_met()
    pushed = repo.git("--git-dir", str(bare), "for-each-ref", "refs/heads/ci")
    assert bool(pushed) == (comes == "with the ticket")
    assert events(path, ci.READ) == events(path, checking.RAN) == []


@pytest.mark.parametrize("more", [(), ("--aga",)], ids=["as given", "with --again"])
def test_an_update_before_done_run_has_a_check_by_ci_read_its_pass_again(
        made, stub, update, monkeypatch, more):  # noqa: F811 -- fixtures
    path, tree, _bare = made(done_when="a search finds the note",
                             done_run=[PY, "-c", "print('yes')"])
    at(stub, tree.rev())
    begun_as(monkeypatch, ROUND, "B1", *more)
    after = checking.done_when_after

    def as_it_comes(*args, **options):
        if not update.held:
            update.start()
        return after(*args, **options)

    monkeypatch.setattr(checking, "done_when_after", as_it_comes)

    def done_runs() -> list[dict]:
        return [one for one in events(path, checking.RAN) if one["step"] == "done-when"]

    with pytest.raises(quiet.Restarted):
        checking.check(ROUND, "B1", by="coder")
    assert update.was_met() and started_again_as(update, ROUND, "B1")
    assert done_runs() == []

    # The fresh start reads the same run of CI and runs done_run.
    assert checking.check(ROUND, "B1", by="coder").passed
    assert [one["exit_code"] for one in done_runs()] == [0]


def test_a_check_by_ci_holds_a_ticket_from_its_read_to_its_record(made, stub, monkeypatch):
    path, tree, _bare = made()
    at(stub, tree.rev())
    seen: list[tuple[str, int]] = []
    read_runs, remove = ci.read_runs, quiet.remove

    def read(*args, **options):
        seen.append(("read", len(quiet.live_tickets())))
        return read_runs(*args, **options)

    def removed(ticket_path):
        seen.append(("let go", len(events(path, checking.RAN))))
        return remove(ticket_path)

    monkeypatch.setattr(ci, "read_runs", read)
    monkeypatch.setattr(quiet, "remove", removed)
    assert checking.check(ROUND, "B1", by="coder").passed
    assert seen == [("read", 1), ("let go", 1)] and quiet.live_tickets() == []


def test_the_gate_reads_the_build_workflows_named_now(made, stub, configure):
    path, tree, _bare = made()
    at(stub, tree.rev())
    checking.check(ROUND, "B1", by="coder")
    assert check_step(path).state == steps.DONE

    configure(build=(OTHER_BUILD,))

    step = check_step(path)
    assert step.state != steps.DONE
    assert f"the workflows named now are {OTHER_BUILD}" in step.owes[0]


def test_a_check_by_ci_at_an_older_tip_does_not_meet_the_gate(made, stub):
    path, tree, _bare = made()
    at(stub, tree.rev())
    checking.check(ROUND, "B1", by="coder")
    tree.commit("more.txt", "more work")

    assert "not at the tip" in check_step(path).owes[0]


def test_a_green_check_by_ci_meets_join_s_gate_3(made, stub, repo):  # noqa: F811
    path, tree, _bare = made()
    at(stub, tree.rev())
    checking.check(ROUND, "B1", by="coder")
    verify(path, "B1", tree.rev())
    state, seen = seen_and_state(path)

    assert finish_gates.CHECKED not in [
        one.number for one in finish_gates.unmet(state, "B1", seen=seen["B1"], name=ROUND)]
    assert joining.join(ROUND, "B1", by="coder").tip == tree.rev()


def test_a_red_check_by_ci_holds_the_join(made, stub):
    path, tree, _bare = made()
    at(stub, tree.rev(), conclusion="failure")
    checking.check(ROUND, "B1", by="coder")
    verify(path, "B1", tree.rev())

    with pytest.raises(Refused) as caught:
        joining.join(ROUND, "B1", by="coder")

    assert any("the check of B1 has not passed" in one.reason
               for one in caught.value.unmet)


# -- no pre-check gate -------------------------------------------------------------------

def test_no_pre_check_gate_runs_for_a_build_checked_by_ci(made, stub, configure):
    configure(precheck=True)
    path, tree, _bare = made()
    at(stub, tree.rev())

    checking.check(ROUND, "B1", by="coder")
    assert checking.check(ROUND, "B1", by="coder", full=True).exit_code == 0

    assert all(checking.PRECHECK not in one for one in events(path, checking.RAN))
    assert all(checking.PRECHECK not in one for one in events(path, ci.READ))


def test_the_pre_check_gate_still_holds_a_build_checked_here(made, configure, tmp_path):
    configure("local", precheck=True)
    _path, _tree, _bare = made()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    # The gate reads the check's settings first, and that read refuses here.
    assert "the check's settings could not be read" in str(caught.value)
    assert not (tmp_path / "scoped-ran").exists()


def test_the_commission_block_names_no_pre_check_for_a_build_checked_by_ci(configure):
    configure(precheck=True)
    assert not commission_block._gated(settings.load(), "proj-a", "HEAD")
    configure("local", precheck=True)
    assert commission_block._gated(settings.load(), "proj-a", "HEAD")


# -- the branches a check by CI refuses ----------------------------------------------------

@pytest.mark.parametrize("branch, said", [
    ("main", "it is named main"),
    ("queue-0123abcd-1", "it starts queue-, as a queue candidate's branch does"),
    ("queue-", "it starts queue-, as a queue candidate's branch does"),
])
def test_a_held_branch_is_named(branch, said):
    assert checking._held_branch(branch) == said


@pytest.mark.parametrize("branch", ["mainline", "work", "my-queue-1"])
def test_any_other_branch_is_not_held(branch):
    assert checking._held_branch(branch) is None


def test_a_candidate_shaped_branch_is_refused_before_any_push(made, stub, repo):  # noqa: F811
    path, tree, bare = made("queue-0123abcd-1")
    at(stub, tree.rev())
    before = path.read_bytes()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    said = str(caught.value)
    assert "queue-0123abcd-1 can't be checked by CI" in said
    assert "ci/queue-0123abcd-1 falls to another workflow" in said
    assert "commission the stage on a branch of another name" in said
    assert repo.git("--git-dir", str(bare), "for-each-ref") == ""
    assert path.read_bytes() == before


# -- a project checked here --------------------------------------------------------------

def test_a_queue_project_checked_here_runs_the_scoped_check_and_reads_no_ci(
        made, stub, configure, repo, tmp_path):  # noqa: F811
    configure("local")
    path, tree, bare = made()
    at(stub, tree.rev())

    ran = checking.check(ROUND, "B1", by="coder")

    assert ran.exit_code == 0 and (tmp_path / "scoped-ran").exists()
    assert not events(path, ci.READ) and "by" not in events(path, checking.RAN)[-1]
    assert repo.git("--git-dir", str(bare), "for-each-ref") == ""
    _state, seen = seen_and_state(path)
    assert (seen["B1"].ci, seen["B1"].check_by) == (None, settings.CHECK_BY_LOCAL)
    assert check_step(path).state == steps.DONE
