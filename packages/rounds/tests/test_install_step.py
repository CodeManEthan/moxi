"""The install step a finish records when a landing changes a path a source names."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from moxi import source
from test_finish import ROUND, build_of, configure, of_type, ready, repo  # noqa: F401
from test_landed import FakeComms

from moxi_rounds import (builds, finishing, folders, gitreads, index, install_steps, listing, log,
                         opening, paths, places, state, switches, write)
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
                extra: list[dict] | None = None, commit: str | None = None) -> dict:
    source_row = {"root": repo if root is None else root, "repo": repo, "branch": branch,
                  "commit": "a" * 40 if commit is None else commit, "dirty": False,
                  "paths": paths}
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


@pytest.mark.parametrize("branch", ["main", "origin/main"])
def test_a_source_whose_root_is_the_checkout_matches_the_target_branch(
        git_repo, tmp_path, branch):
    before, landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(tmp_path / "origin.git"), root=str(git_repo.root),
                 branch=branch, paths=["work.txt"])

    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                  prefix=str(prefix))

    assert outcome.record is True
    assert outcome.what.endswith(f"carries {landing[:12]}")


def test_another_repo_or_another_branch_owes_nothing(git_repo, tmp_path):
    before, landing = changed(git_repo)
    elsewhere = tmp_path / "elsewhere"
    write_record(elsewhere, repo=str(tmp_path / "other"), branch="main", paths=["work.txt"])
    other_branch = tmp_path / "other-branch"
    write_record(other_branch, repo=str(git_repo.root), branch="origin/release",
                 paths=["work.txt"])

    missed = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                 prefix=str(elsewhere))
    remote = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                                 prefix=str(other_branch))

    assert missed.record is False
    assert missed.why == "no source names proj-a on main"
    assert remote.record is False
    assert remote.why == "no source names proj-a on main"


def test_the_default_source_record_is_inside_the_test_fence(git_repo, source_prefix):
    before, landing = changed(git_repo)

    outcome = install_steps.check("proj-a", "main", landing, before, git_repo.root)

    assert install_steps._held(None) == str(source_prefix)
    assert outcome.record is False
    assert outcome.why == "the finishing environment has no source record"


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


def test_a_diff_git_gives_no_answer_for_owes_a_step_that_says_so(
        git_repo, tmp_path, monkeypatch):
    before, landing = changed(git_repo)
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"])
    monkeypatch.setattr(gitreads, "GIT_TIMEOUT_S", 0)

    owed = install_steps.check("proj-a", "main", landing, before, git_repo.root,
                               prefix=str(prefix))

    assert owed.record is True
    assert owed.what.endswith("git diff gave no answer in 0 seconds")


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
    assert step["n"] == action["n"] + 1
    assert finished["n"] == step["n"] + 1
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
    assert done.event["n"] == step["n"] + 1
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


# -- closing -------------------------------------------------------------------------------

POINTER = "comms:1234567"


def add_project(key: str, root: Path, notes: Path) -> None:
    from moxi import cli

    notes.mkdir(parents=True, exist_ok=True)
    assert cli.main(["projects", "add", key, "--root", str(root)]) == 0
    assert cli.main(["projects", "set", key, "--notes-root", str(notes)]) == 0


def put_switch(name: str, *, landing: str, prefix: Path, repo: str = "proj-a",
               host: str | None = None, stage: str = "B1") -> Path:
    """Open `name` when it is not open yet, append one install switch, and return
    its log."""
    project, slug = name.split("/", 1)
    home = folders.home(project)
    log_path = log.round_log(home.rounds_dir / slug)
    if not log_path.is_file():
        opening.open_round(name, description="a round", by="planner", flow="fix")
    held = str(Path(prefix))
    where = write.Where(home.project, home.rounds_dir, slug)

    def recorded(view, _result):
        return switches.install_entry(
            view.state, stage=stage, landing=landing, repo=repo, prefix=held,
            host=host if host is not None else places.host(),
            what="the install carries it", how=UPDATE)

    write.record(where, by="lead", gates=[], event=recorded, on_append=())
    return log_path


def marked_of(path: Path) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == switches.MARKED]


def test_installed_writes_nothing_without_a_done_record(tmp_path):
    absent = install_steps.installed(by="lead", prefix=str(tmp_path / "absent"))
    broken = tmp_path / "py"
    write_record(broken, broken="{", repo="unused", branch="main", paths=["."])
    unreadable = install_steps.installed(by="lead", prefix=str(broken))

    assert absent.marked == () and absent.pending == (
        "this environment has no source record")
    assert unreadable.marked == () and "not JSON" in unreadable.pending


def test_installed_closes_a_carried_landing_and_tells_it_once(
        git_repo, tmp_path, write_config, monkeypatch):
    switch_id = "N" + "1"
    head = git_repo.rev()
    landing = git_repo.commit("work.txt", "the work")
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"],
                 commit=landing)
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    path = put_switch("proj-a/a-round", landing=head, prefix=prefix)
    write_config('[defaults]\nlanded_to = ["fleet-lead"]\n')
    comms = FakeComms()
    monkeypatch.setattr(
        install_steps.landed, "tell_on",
        lambda *_args, **_kwargs: pytest.fail("an install close sent an On line"))

    closed = install_steps.installed(by="lead", prefix=str(prefix), comms=comms)
    again = install_steps.installed(by="lead", prefix=str(prefix), comms=comms)

    assert [(one.name, one.switch_id, one.commit) for one in closed.marked] == [
        ("proj-a/a-round", "N1", landing)]
    assert again.marked == () and again.pending == ""
    (event,) = marked_of(path)
    assert event["read"] is True and event["value"] == landing
    assert event["host"] == places.host() and event["turn"] == "on"
    assert "record" not in event
    assert comms.to("fleet-lead") == [
        f"Installed: proj-a/a-round B1 ({switch_id}); the install at {prefix} is at "
        f"{landing[:12]}."]


def test_installed_leaves_a_step_the_record_does_not_carry_and_one_for_another_install(
        git_repo, tmp_path):
    head = git_repo.rev()
    landing = git_repo.commit("work.txt", "the work")
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"],
                 commit=head, state_name="updating")
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    behind = put_switch("proj-a/behind", landing=landing, prefix=prefix)
    other = put_switch("proj-a/other-host", landing=head, prefix=prefix,
                       host="other-host")
    held = behind.read_bytes()

    result = install_steps.installed(by="lead", prefix=str(prefix))

    assert result.marked == () and result.pending == "the source record is updating"
    assert behind.read_bytes() == held and marked_of(other) == []
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"],
                 commit=landing)
    done = install_steps.installed(by="lead", prefix=str(prefix))
    assert [one.name for one in done.marked] == ["proj-a/behind"]
    assert marked_of(other) == []


def test_installed_closes_an_open_round_of_any_project(git_repo, tmp_path):
    landing = git_repo.rev()
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["README"],
                 commit=landing)
    add_project("proj-a", git_repo.root, tmp_path / "notes-a")
    (tmp_path / "other-root").mkdir()
    add_project("proj-b", tmp_path / "other-root", tmp_path / "notes-b")
    ours = put_switch("proj-a/a-round", landing=landing, prefix=prefix)
    theirs = put_switch("proj-b/b-round", landing=landing, prefix=prefix, repo="proj-a")
    missed = put_switch("proj-a/missed", landing=landing, prefix=prefix, repo="proj-b",
                        stage="B2")

    result = install_steps.installed(by="lead", prefix=str(prefix))

    assert {one.name for one in result.marked} == {"proj-a/a-round", "proj-b/b-round"}
    assert marked_of(ours) and marked_of(theirs) and marked_of(missed) == []


def test_installed_names_each_closed_step_with_its_own_source_commit(
        git_repo, tmp_path, write_config, monkeypatch):
    landing = git_repo.rev()
    other_root = tmp_path / "other-root"
    other_root.mkdir()
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["README"],
                 commit="a" * 40,
                 extra=[{"root": str(other_root), "repo": str(other_root),
                         "branch": "main", "commit": "b" * 40, "dirty": False,
                         "paths": ["."]}])
    monkeypatch.setattr(install_steps.source, "carries",
                        lambda _repo, _landing, prefix=None: True)
    add_project("proj-a", git_repo.root, tmp_path / "notes-a")
    add_project("proj-b", other_root, tmp_path / "notes-b")
    put_switch("proj-a/one", landing=landing, prefix=prefix)
    put_switch("proj-b/two", landing=landing, prefix=prefix, repo="proj-b")
    put_switch("proj-a/three", landing=landing, prefix=prefix, stage="B2")
    write_config('[defaults]\nlanded_to = ["fleet-lead"]\n')
    comms = FakeComms()

    closed = install_steps.installed(by="lead", prefix=str(prefix), comms=comms)

    assert sorted((one.name, one.commit[0]) for one in closed.marked) == [
        ("proj-a/one", "a"), ("proj-a/three", "a"), ("proj-b/two", "b")]
    (line,) = comms.to("fleet-lead")
    switch_id = "N" + "1"
    groups = {
        "a": (f"proj-a/one B1 ({switch_id}), proj-a/three B2 ({switch_id}) at "
              "aaaaaaaaaaaa"),
        "b": f"proj-b/two B1 ({switch_id}) at bbbbbbbbbbbb"}
    order = list(dict.fromkeys(one.commit[0] for one in closed.marked))
    assert line == (f"Installed: {'; '.join(groups[one] for one in order)}; the install "
                    f"at {prefix} carries each at that commit.")


def test_a_local_origin_is_closed_through_the_sources_repo(git_repo, tmp_path):
    landing = git_repo.rev()
    checkout = tmp_path / "checkout"
    git_repo.git("clone", "--quiet", str(git_repo.root), str(checkout))
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root.resolve()), root=str(checkout.resolve()),
                 branch="main", paths=["README"], commit=landing)
    add_project("proj-a", checkout, tmp_path / "notes")
    path = put_switch("proj-a/a-round", landing=landing, prefix=prefix)

    (marked,) = install_steps.installed(by="lead", prefix=str(prefix)).marked

    assert marked.commit == landing
    assert marked_of(path)[0]["value"] == landing


#: The count main's index rows were made under before install rows carried their kind.
MAIN_DERIVED = 37


def test_an_install_row_indexed_by_main_is_made_again_as_the_directors(
        git_repo, tmp_path):
    landing = git_repo.rev()
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    put_switch("proj-a/a-round", landing=landing, prefix=tmp_path / "py")
    rounds_dir = folders.home("proj-a").rounds_dir
    index.refresh("proj-a", rounds_dir, "a-round")
    # As main's code left the row, under its count: needs director, none of the install
    # fields.
    conn = sqlite3.connect(paths.index_file())
    with conn:
        (body,) = conn.execute("SELECT body FROM items WHERE kind = ?",
                               (index.SWITCH,)).fetchone()
        old = {key: value for key, value in json.loads(body).items()
               if key not in {"kind", "landing", "repo", "prefix", "host"}}
        conn.execute("UPDATE items SET body = ? WHERE kind = ?",
                     (json.dumps(old), index.SWITCH))
        conn.execute("UPDATE logs SET derived = ?", (MAIN_DERIVED,))
    conn.close()
    assert old["needs"] == "director"

    (item,) = index.read("proj-a", rounds_dir, "a-round").of(index.SWITCH)

    read = switches.from_body(item.id, item.body)
    assert (read.kind, read.needs, read.landing) == ("install", "director", landing)
    assert switches.owner(read, fenced=False) == switches.DIRECTOR
    assert listing.operator_owes({**item.body, "due": True}) is None


def _read_as(monkeypatch, body: dict) -> dict:
    """`source.read` answers `body`, which the test replaces to change the record."""
    held = {"body": body}
    monkeypatch.setattr(install_steps.source, "read",
                        lambda prefix=None: held["body"])
    return held


def test_mark_done_refuses_while_the_record_does_not_carry_the_landing(
        git_repo, tmp_path, monkeypatch, source_prefix):
    head = git_repo.rev()
    landing = git_repo.commit("work.txt", "the work")
    held = _read_as(monkeypatch, record_body(
        repo=str(git_repo.root), branch="main", paths=["work.txt"], commit=head))
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    path = put_switch("proj-a/a-round", landing=landing, prefix=source_prefix)
    before = path.read_bytes()

    with pytest.raises(Refused) as raised:
        switches.mark("proj-a/a-round", "N1", by="lead")

    assert path.read_bytes() == before
    reason = raised.value.unmet[0].reason
    assert head in reason and landing in reason
    assert "elsewhere" in reason
    held["body"] = record_body(repo=str(git_repo.root), branch="main", paths=["work.txt"],
                              commit=head, state_name="updating")
    with pytest.raises(Refused) as updating:
        switches.mark("proj-a/a-round", "N1", by="lead")
    assert "updating" in updating.value.unmet[0].reason and head in (
        updating.value.unmet[0].reason)
    assert path.read_bytes() == before


def test_mark_done_records_the_source_commit_when_the_record_carries_it(
        git_repo, tmp_path, monkeypatch, capsys, source_prefix):
    parent = git_repo.rev()
    landing = git_repo.commit("work.txt", "the work")
    _read_as(monkeypatch, record_body(
        repo=str(git_repo.root), branch="main", paths=["work.txt"], commit=landing))
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    put_switch("proj-a/a-round", landing=parent, prefix=source_prefix)

    assert main(["mark", "proj-a/a-round", "N1", "--done", "--as", "lead"]) == 0

    out = capsys.readouterr().out
    assert f"read the install at {landing[:12]} on {places.host()}" in out
    assert main(["installed", "--as", "lead"]) == 0
    assert capsys.readouterr().out.strip() == "nothing closed"


def test_mark_record_marks_an_install_step_not_read(git_repo, tmp_path, capsys):
    landing = git_repo.commit("work.txt", "later")
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(git_repo.root), branch="main", paths=["work.txt"],
                 commit=git_repo.rev("HEAD~1"))
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    path = put_switch("proj-a/a-round", landing=landing, prefix=prefix)

    assert main(["mark", "proj-a/a-round", "N1", "--done", "--record", POINTER,
                 "--as", "lead"]) == 0

    (event,) = marked_of(path)
    assert event["read"] is False and event["record"] == POINTER
    assert "value" not in event
    assert "record:" in capsys.readouterr().out


def test_the_installed_command_prints_what_it_closed(git_repo, tmp_path, monkeypatch,
                                                     capsys, source_prefix):
    landing = git_repo.rev()
    _read_as(monkeypatch, record_body(
        repo=str(git_repo.root), branch="main", paths=["README"], commit=landing))
    add_project("proj-a", git_repo.root, tmp_path / "notes")
    put_switch("proj-a/a-round", landing=landing, prefix=source_prefix)
    capsys.readouterr()

    assert main(["installed", "--as", "lead"]) == 0

    assert capsys.readouterr().out.strip() == (
        f"closed proj-a/a-round N1 B1: the install at {source_prefix} on "
        f"{places.host()} is at {landing[:12]}")


def test_installed_help_names_the_record(capsys):
    assert main(["installed", "--help"]) == 0
    assert "source record" in capsys.readouterr().out
    assert main(["mark", "--help"]) == 0
    mark_help = " ".join(capsys.readouterr().out.split())
    assert ("an install switch is read from this environment's source record"
            in mark_help)


# -- the step before finish.done, manual installs and queue landings no finish follows ----

def test_a_write_cut_before_finish_done_leaves_the_step_and_the_retry_reuses_it(
        ready, repo, tmp_path, monkeypatch):
    path, _tree = ready
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["work.txt"])
    appended = write.log.append

    def cut(log_path, kind, *args, **kwargs):
        if kind == "finish.done":
            raise OSError("the machine went down")
        return appended(log_path, kind, *args, **kwargs)

    monkeypatch.setattr(write.log, "append", cut)
    with pytest.raises(OSError):
        finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))
    monkeypatch.setattr(write.log, "append", appended)

    step = _step(path)
    assert of_type(path, "finish.done") == []
    assert build_of(path).ended is None
    assert main(["mark", ROUND, step["id"], "--done", "--record", POINTER,
                 "--as", "lead"]) == 0

    done = finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))

    assert of_type(path, switches.RECORDED) == [step]
    assert done.event["type"] == "finish.done"
    assert done.install == ("no install step: an install step for this landing is "
                            "already recorded")
    assert build_of(path).ended == builds.FINISHED


def test_a_manual_project_owes_a_step_for_every_landing_that_only_a_pointer_closes(
        ready, repo, configure, tmp_path, capsys):
    path, _tree = ready
    configure("manual_install = true")
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["README"])

    done = finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))

    step = _step(path)
    landing = repo.rev("main")
    assert done.event["n"] == step["n"] + 1
    assert (step["kind"], step["manual"], step["stage"], step["landing"]) == (
        "install", True, "B1", landing)
    assert "prefix" not in step and "host" not in step
    assert step["what"] == f"deploy B1's landing {landing[:12]} of proj-a where proj-a runs"
    assert step["how"] == (
        f"deploy {landing} of proj-a, then moxi rounds mark {ROUND} {step['id']} --done "
        f"--record PTR, PTR naming the installation and showing it carries "
        f"{landing[:12]}")
    assert done.install == f"install step {step['id']}: {step['what']}"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["README"],
                 commit=landing)
    assert install_steps.installed(by="lead", prefix=str(prefix)).marked == ()
    assert marked_of(path) == []
    capsys.readouterr()
    assert main(["mark", ROUND, step["id"], "--done", "--as", "lead"]) == 3
    assert "marked with a pointer" in capsys.readouterr().err
    assert main(["mark", ROUND, step["id"], "--done", "--record", POINTER,
                 "--as", "lead"]) == 0
    (marked,) = marked_of(path)
    assert marked["record"] == POINTER and marked["read"] is False


def test_manual_install_is_a_projects_true_or_false(write_config):
    write_config("[projects.proj-a]\nmanual_install = true\n")
    assert install_steps.is_manual(own.load(), "proj-a") is True
    assert install_steps.is_manual(own.load(), "proj-b") is False
    from moxi import config

    with pytest.raises(config.ConfigError) as caught:
        own.check_text('[projects.proj-a]\nmanual_install = "yes"\n')
    assert caught.value.key == "projects.proj-a.manual_install"


def _land_by_queue(path: Path, repo, tree) -> str:
    """Merge `work` as the lander's member merge and record its `queue.landed`, with
    no finish after it; give the landing."""
    tip = tree.rev()
    repo.git("merge", "--no-ff", "-m", "Merge branch 'work'", "work")
    landing = repo.rev("main")
    home = folders.home("proj-a")
    where = write.Where(home.project, home.rounds_dir, "a-round")
    write.record(where, by="lander", event=lambda _view, _result: write.Entry(
        "queue.landed", {"stage": "B1", "tip": tip, "batch": "b-1", "landing": landing}))
    return landing


@pytest.mark.parametrize("owed", [True, False], ids=["install owed", "none owed"])
def test_a_queue_landing_in_a_round_dropped_before_its_finish_is_checked_once(
        ready, repo, tmp_path, owed):
    from moxi_rounds import dropping

    path, tree = ready
    landing = _land_by_queue(path, repo, tree)
    dropping.drop(ROUND, by="operator", record=POINTER, run_by="planner")
    assert [one.landing for one in install_steps.unchecked(
        state.fold(log.read_round(path)))] == [landing]
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main",
                 paths=["work.txt" if owed else "README"],
                 commit=repo.rev("main~1"))

    first = install_steps.installed(by="lead", prefix=str(prefix), opened=[])
    install_steps.installed(by="lead", prefix=str(prefix))

    (checked,) = of_type(path, install_steps.CHECKED)
    assert (checked["stage"], checked["landing"]) == ("B1", landing)
    assert install_steps.unchecked(state.fold(log.read_round(path))) == ()
    assert first.marked == ()
    if not owed:
        assert of_type(path, switches.RECORDED) == []
        assert checked["why"] == "nothing under the recorded paths changed"
        return
    step = _step(path)
    assert checked["switch"] == step["id"] and step["n"] == checked["n"] - 1
    assert step["landing"] == landing and step["prefix"] == str(prefix)
    write_record(prefix, repo=str(repo.root), branch="main", paths=["work.txt"],
                 commit=landing)

    closed = install_steps.installed(by="lead", prefix=str(prefix), opened=[])

    assert [(one.name, one.switch_id) for one in closed.marked] == [(ROUND, step["id"])]
    view = state.fold(log.read_round(path))
    assert view.status == state.DROPPED and switches.open_of(view) == ()
    assert of_type(path, "round.opened")[0]["n"] == 1
    assert len(of_type(path, "round.dropped")) == 1


def test_a_queue_landing_whose_build_is_still_open_waits_for_its_finish(
        ready, repo, tmp_path):
    path, tree = ready
    _land_by_queue(path, repo, tree)

    assert install_steps.unchecked(state.fold(log.read_round(path))) == ()
    install_steps.installed(by="lead", prefix=str(tmp_path / "absent"))
    assert of_type(path, install_steps.CHECKED) == []


def test_an_install_step_is_marked_in_a_closed_round_and_reopens_nothing(
        ready, repo, tmp_path):
    path, _tree = ready
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["work.txt"])
    finishing.finish(ROUND, "B1", by="coder", source_prefix=str(prefix))
    step = _step(path)
    home = folders.home("proj-a")
    where = write.Where(home.project, home.rounds_dir, "a-round")
    write.record(where, by="lead", event=lambda _view, _result: write.Entry(
        "round.closed", {}))
    assert state.fold(log.read_round(path)).status == state.CLOSED
    with pytest.raises(Refused):
        switches.record(ROUND, how="moxi config set x y", needs="lead", by="lead",
                        what="a new switch")
    write_record(prefix, repo=str(repo.root), branch="main", paths=["work.txt"],
                 commit=repo.rev("main"))

    closed = install_steps.installed(by="lead", prefix=str(prefix), opened=[])

    assert [one.switch_id for one in closed.marked] == [step["id"]]
    assert state.fold(log.read_round(path)).status == state.CLOSED


def test_an_install_step_stays_owed_when_its_stage_leaves_the_plan():
    left = switches.Switch(id="N1", key=None, what="w", how="h", needs="director",
                           stage="B1", by=None, at=None, raised=0, left=True,
                           kind=switches.INSTALL, landing="a" * 40)
    other = switches.Switch(id="N2", key=None, what="w", how="h", needs="lead",
                            stage="B1", by=None, at=None, raised=0, left=True)
    assert left.is_open and other.state == switches.LEFT
