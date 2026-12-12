"""The install step a finish records when a landing changes a path a source names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from moxi import source
from test_finish import ROUND, build_of, configure, of_type, ready, repo  # noqa: F401

from moxi_rounds import builds, finishing, install_steps, places, state, switches
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

AT = "2026-12-09T03:09:12Z"
UPDATE = "update this environment from /home/you/src/proj"
UNREAD = "update this environment once its source record can be read"


def events(*more: dict) -> list[dict]:
    made = [{"type": "round.opened", "description": "a round", "flow": "full",
             "steps": [{"step": "build"}]},
            {"type": "stage.declared", "id": "B1", "repo": "proj-a", "branch": "b1",
             "after": []},
            {"type": "stage.declared", "id": "B2", "repo": "proj-a", "branch": "b2",
             "after": []},
            *more]
    return [{"v": 1, "n": n, "at": AT, "actor": "lead", **one}
            for n, one in enumerate(made, start=1)]


def folded(*more: dict) -> state.State:
    return state.fold(events(*more))


def recorded(**fields) -> dict:
    return {"type": switches.RECORDED, "id": "N1", "how": "moxi config set x y",
            "needs": "lead", **fields}


def install_event(switch_id="N1", landing="a" * 40, **fields) -> dict:
    return {"type": switches.RECORDED, "id": switch_id, "how": UPDATE, "needs": "director",
            "kind": "install", "stage": "B1", "what": "the install carries it",
            "landing": landing, "repo": "proj-a", "prefix": "/opt/py", "host": "build-host",
            **fields}


def verdict(*rows) -> dict:
    return {"type": "verdict.recorded", "kind": "build", "stage": "B1",
            "verdict": "publishable", "by": "critic", "report": "report.md",
            "switches": list(rows)}


def one(view: state.State, switch_id="N1") -> switches.Switch:
    found = switches.find(view, switch_id)
    assert found is not None
    return found


def record_body(*, repo: str, branch: str, paths: list[str], root: str | None = None,
                state_name: str = "done", update: str = UPDATE,
                extra: list[dict] | None = None) -> dict:
    source_row = {"root": repo if root is None else root, "repo": repo, "branch": branch,
                  "commit": "a" * 40, "dirty": False, "paths": paths}
    body = {"format": 1, "state": state_name, "at": AT, "host": "build-host",
            "update": update, "sources": [source_row, *(extra or [])]}
    if state_name != "done":
        body["since"] = "2026-12-09T03:00:00Z"
    return body


def write_record(prefix: Path, **kwargs) -> Path:
    prefix.mkdir(parents=True, exist_ok=True)
    path = prefix / source.FILE_NAME
    broken = kwargs.pop("broken", None)
    path.write_text(broken if broken is not None else json.dumps(record_body(**kwargs)),
                    encoding="utf-8")
    return path


def changed(git_repo):
    """Commit `work.txt` on `main` and give `(before, landing)`."""
    before = git_repo.rev()
    landing = git_repo.commit("work.txt", "the work")
    return before, landing


# -- the decision --------------------------------------------------------------------------

def test_no_source_record_owes_nothing(git_repo, tmp_path):
    before, landing = changed(git_repo)
    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                  prefix=str(tmp_path / "absent"))

    assert outcome.record is False
    assert outcome.why == "the finishing environment has no source record"


def test_a_finish_with_no_landing_does_not_read_the_record(git_repo, tmp_path):
    prefix = tmp_path / "py"
    write_record(prefix, broken="{", repo="unused", branch="main", paths=["work.txt"])

    outcome = install_steps.check("proj-a", "main", None, None, git_repo.root,
                                  prefix=str(prefix))

    assert outcome.record is False
    assert outcome.why == "the finish recorded no landing to check"


def test_a_change_under_a_recorded_path_is_owed(git_repo, tmp_path):
    before, landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"])

    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                  prefix=str(prefix))

    held = str(Path(prefix))
    assert outcome.record is True
    assert outcome.what == (f"the install at {held} on {places.host()} carries "
                            f"{landing[:12]}")
    assert outcome.how == UPDATE
    assert (outcome.repo, outcome.prefix, outcome.host, outcome.landing) == (
        "proj-a", held, places.host(), landing)


def test_a_source_whose_root_is_the_checkout_is_owed_when_its_repo_is_the_origin(
        git_repo, tmp_path):
    before, landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(tmp_path / "origin.git"), root=str(git_repo.root),
                 branch="main", paths=["work.txt"])

    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                  prefix=str(prefix))

    assert outcome.record is True
    assert outcome.what.endswith(f"carries {landing[:12]}")


def test_another_repo_or_another_branch_owes_nothing(git_repo, tmp_path):
    before, landing = changed(git_repo)
    elsewhere = tmp_path / "elsewhere"
    write_record(elsewhere, repo=str(tmp_path / "other"), branch="main", paths=["work.txt"])
    other_branch = tmp_path / "other-branch"
    write_record(other_branch, repo=str(git_repo.root), branch="origin/main",
                 paths=["work.txt"])

    missed = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                 prefix=str(elsewhere))
    remote = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                 prefix=str(other_branch))

    assert missed.record is False
    assert missed.why == "no source names proj-a on main"
    assert remote.record is False
    assert remote.why == "no source names proj-a on main"


def test_an_empty_diff_owes_nothing_and_a_failed_record_still_diffs(git_repo, tmp_path):
    before, landing = changed(git_repo)
    quiet = tmp_path / "quiet"
    write_record(quiet, repo=str(git_repo.root), branch="main", paths=["README"])
    failed = tmp_path / "failed"
    write_record(failed, repo=str(git_repo.root), branch="main", paths=["work.txt"],
                 state_name="failed")

    empty = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                prefix=str(quiet))
    owed = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                               prefix=str(failed))

    assert empty.record is False
    assert empty.why == "nothing under the recorded paths changed"
    assert owed.record is True


def test_paths_of_every_matching_source_are_diffed_together(git_repo, tmp_path):
    before, landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["README"],
                 extra=[{"root": str(git_repo.root), "repo": str(tmp_path / "origin.git"),
                         "branch": "main", "commit": "b" * 40, "dirty": False,
                         "paths": ["work.txt"]}])

    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                  prefix=str(prefix))

    assert outcome.record is True


def test_a_record_that_cannot_be_read_owes_a_step_naming_the_fault(git_repo, tmp_path):
    before, landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, broken="{", repo=str(git_repo.root), branch="main",
                 paths=["work.txt"])

    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                  prefix=str(prefix))

    assert outcome.record is True
    assert outcome.what.startswith(f"couldn't check the install at {prefix}:")
    assert outcome.how == UNREAD
    assert outcome.landing == landing


def test_a_diff_that_fails_owes_a_step_and_keeps_the_update_line(git_repo, tmp_path):
    before, _landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"])
    missing = "0123456789abcdef0123456789abcdef01234567"

    failed = install_steps.check("proj-a", "main", missing, before, git_repo.root,
                                 prefix=str(prefix))
    bare = install_steps.check("proj-a", "main", "not-a-commit", before, git_repo.root,
                               prefix=str(prefix))

    assert failed.record is True
    assert failed.what.startswith(f"couldn't check the install at {prefix}:")
    assert failed.how == UPDATE
    assert bare.record is True
    assert "not a full commit id" in bare.what
    assert bare.how == UPDATE


def test_the_line_names_the_step_or_why_there_is_none():
    outcome = install_steps.Outcome(record=False, why="nothing under the recorded paths changed")
    owed = install_steps.Outcome(record=True, why="", what="the install carries it",
                                 how=UPDATE, landing="a" * 40)
    done = [{"type": "finish.done", "stage": "B1"},
            {"type": "switch.recorded", "kind": "install", "id": "N1",
             "what": "the install carries it"}]

    assert install_steps.finish_line([], outcome, done="finish.done") is None
    assert install_steps.finish_line(done, owed, done="finish.done") == (
        "install step N1: the install carries it")
    assert install_steps.finish_line(done[:1], outcome, done="finish.done") == (
        "no install step: nothing under the recorded paths changed")
    assert install_steps.finish_line(done[:1], owed, done="finish.done") == (
        "no install step: an install step for this landing is already recorded")


# -- the fold ------------------------------------------------------------------------------

def test_an_install_step_is_open_and_due_once_its_stage_is_finished():
    view = folded(install_event(), {"type": "finish.done", "stage": "B1", "tip": "abc"})

    found = one(view)
    assert (found.kind, found.needs, found.repo, found.prefix, found.host) == (
        "install", "director", "proj-a", "/opt/py", "build-host")
    assert found.is_open and found.key is None
    assert switches.is_due(view, found)
    assert switches.open_of(view) == (found,)
    assert found.data()["kind"] == "install"
    assert "kind" not in one(folded(recorded(what="a step"))).data()


def test_a_report_row_does_not_record_an_install_step_and_a_restate_keeps_its_kind():
    made = folded(verdict({"id": "N1", "what": "a step", "how": "do it",
                           "needs": "director", "kind": "install"}))
    kept = folded(install_event(), verdict({"id": "N1", "how": "said again"}))

    assert one(made).kind is None
    assert one(made).needs == "lead"
    assert (one(kept).kind, one(kept).how, one(kept).needs) == (
        "install", "said again", "director")


def test_a_second_install_step_for_the_same_stage_and_landing_is_not_built():
    view = folded(install_event())

    assert switches.install_entry(
        view, stage="B1", landing="a" * 40, repo="proj-a", prefix="/opt/py",
        host="build-host", what="again", how=UPDATE) is None
    other = switches.install_entry(
        view, stage="B2", landing="a" * 40, repo="proj-a", prefix="/opt/py",
        host="build-host", what="the other stage", how=UPDATE)
    assert other is not None and other.fields["id"] == "N2"
    assert other.fields["needs"] == "director" and other.fields["kind"] == "install"


def test_recording_a_switch_refuses_needs_director():
    with pytest.raises(BadArgument) as raised:
        switches.record(ROUND, how="do it", needs="director", what="a step", by="builder")

    assert "lead" in raised.value.reason and "operator" in raised.value.reason


def test_the_switch_command_refuses_needs_director_and_its_help_keeps_the_choice(capsys):
    assert main(["switch", ROUND, "--what", "a step", "--how", "do it",
                 "--needs", "director", "--as", "builder"]) == 2
    assert "lead" in capsys.readouterr().err

    assert main(["switch", "--help"]) == 0
    assert "--needs lead|operator" in capsys.readouterr().out


# -- at finish -----------------------------------------------------------------------------

def _step(path):
    (step,) = of_type(path, switches.RECORDED)
    return step


def test_a_finish_records_the_install_step_and_does_not_close(ready, repo, tmp_path):
    path, tree = ready
    tip = tree.rev()
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["work.txt"])

    done = finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))

    (action,) = of_type(path, "finish.action")
    (finished,) = of_type(path, "finish.done")
    step = _step(path)
    landing = repo.rev("main")
    assert finished["n"] == action["n"] + 1
    assert step["n"] == finished["n"] + 1
    assert done.event == finished
    assert done.install == f"install step {step['id']}: {step['what']}"
    assert step["what"] == (f"the install at {prefix} on {places.host()} carries "
                            f"{landing[:12]}")
    assert (step["kind"], step["needs"], step["repo"], step["stage"], step["landing"],
            step["how"], step["host"]) == (
                "install", "director", "proj-a", "B1", landing, UPDATE, places.host())
    assert "key" not in step
    assert build_of(path).ended == builds.FINISHED
    assert of_type(path, "round.closed") == []
    held = path.read_bytes()
    with pytest.raises(Refused):
        finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))
    assert path.read_bytes() == held
    assert tip == done.tip


def test_a_finish_with_nothing_under_the_paths_closes_and_says_why(ready, repo, tmp_path):
    path, _tree = ready
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["README"])

    done = finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))

    assert of_type(path, switches.RECORDED) == []
    assert of_type(path, "round.closed")
    assert done.install == "no install step: nothing under the recorded paths changed"
    assert done.event["type"] == "finish.done"


def test_a_finish_with_no_source_record_closes_and_says_why(ready, tmp_path):
    path, _tree = ready
    prefix = tmp_path / "empty-prefix"

    done = finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))

    assert of_type(path, switches.RECORDED) == []
    assert of_type(path, "round.closed")
    assert done.install == "no install step: the finishing environment has no source record"


def test_a_finish_records_a_fault_when_the_record_cannot_be_read(ready, tmp_path):
    path, _tree = ready
    prefix = tmp_path / "py"
    write_record(prefix, broken="{", repo="unused", branch="main", paths=["work.txt"])

    done = finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))

    step = _step(path)
    assert done.event["type"] == "finish.done"
    assert step["n"] == done.event["n"] + 1
    assert step["what"].startswith(f"couldn't check the install at {prefix}:")
    assert step["how"] == UNREAD
    assert done.install.startswith(f"install step {step['id']}:")
    assert of_type(path, "round.closed") == []


def test_a_members_finish_records_the_install_step(ready, repo, tmp_path):
    path, tree = ready
    tip = tree.rev()
    repo.git("merge", "--no-ff", "-m", "Merge branch 'work'", "work")
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["work.txt"])

    done = finishing.finish_member(ROUND, "B1", tip=tip, by="lander", settings=own.load(),
                                   source_prefix=str(prefix))

    assert done is not None and done.install.startswith("install step N")
    step = _step(path)
    assert step["landing"] == repo.rev("main")
    assert step["kind"] == "install"
    assert of_type(path, "round.closed") == []


def test_the_finish_command_says_when_there_is_no_source_record(ready, capsys):
    assert ready
    capsys.readouterr()

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    out = capsys.readouterr().out
    assert "finished B1" in out
    assert "no install step: the finishing environment has no source record" in out


def test_the_finish_command_names_the_install_step(ready, repo, monkeypatch, capsys):
    assert ready
    monkeypatch.setattr(install_steps.source, "read",
                        lambda prefix=None: record_body(
                            repo=str(repo.root), branch="main", paths=["work.txt"]))
    capsys.readouterr()

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    out = capsys.readouterr().out
    assert "finished B1" in out
    assert "install step N" in out and "carries" in out
