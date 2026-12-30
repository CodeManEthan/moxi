"""The trial merge of a queue project whose `drift_merge` is `"on_conflict"`: a re-check
the drift rule owes is met with no merge when a trial merge of the tip and the target is
clean or conflicts only on generated files, and owed as before on any other conflict or
a trial git gave no answer for; the readers that decide a finish run it and keep git's
answer, and every other reader reads what is kept."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys

import pytest
from moxi_dev.testing import time_settings

from moxi import files, times
from moxi_rounds import (api, builds, checking, commissioning, doctor, drift,
                         finishing, joining, listing, log, next_step, open_builds,
                         opening, pagehandlers, paths, rendering, showing, step_workers,
                         trial, verdicts, write)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import Refused
from moxi_rounds.gitreads import Git

ROUND = "proj-a/a-round"
REVIEW = "security-review"
FULL = shlex.join([sys.executable, "-c", "print('the full check')"])
SCOPED = shlex.join([sys.executable, "-c", "import sys; print(sys.argv)", "--base",
                     "{base}"])
REMAKE = shlex.join([sys.executable, "-c", "print('remade')"])
STORY = "story.txt"
LINES = ["one", "two", "three", "four", "five", "six"]
LEDGER = "docs/ledger.tsv"
NOTES = "NOTES.md"
STAMP = "web/out/stamp.txt"
FLOW = """
[flows.mine]
steps = [
  { step = "build", by = "builder" },
  { step = "verify-build", by = "checker" },
  { step = "security-review", does = "report", before = "finish", by = "checker" },
  { step = "finish", by = "builder" },
]
"""


def story(first: str = "one", last: str = "six") -> str:
    return "\n".join([first, *LINES[1:-1], last])


@pytest.fixture
def configure(write_config):
    """`configure(merge, land, generated)`: proj-a's settings, a queue project by
    default, with `drift_merge = merge`, `LEDGER` and `NOTES` its bookkeeping globs and
    `generated` its generated files' globs."""

    def write(merge: str = "on_conflict", *, land: str = "queue",
              generated: tuple[str, ...] = ("web/out/*",)) -> None:
        write_config(FLOW + f"\n[projects.proj-a]\nland = {json.dumps(land)}\n"
                     f"check = {{ command = {json.dumps(FULL)}, "
                     f"scoped = {json.dumps(SCOPED)} }}\n"
                     f"drift_merge = {json.dumps(merge)}\n"
                     f"bookkeeping = {{ paths = {json.dumps([LEDGER, NOTES])} }}\n"
                     f"generated_files = {{ paths = {json.dumps(list(generated))}, "
                     f"commands = [{json.dumps(REMAKE)}] }}\n")

    write()
    return write


@pytest.fixture
def repo(git_repo, tmp_path, configure):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    git_repo.commit(STORY, story())
    return git_repo


@pytest.fixture
def round_dir(repo, tmp_path):
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="mine")
    found = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(found), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    return found


def report(round_dir, head, *, step: str | None = None):
    kind = 'kind = "build"\nswitches = "none"' if step is None else f'kind = "step"\nstep = "{step}"'
    path = round_dir / f"report-{step or 'build'}.md"
    path.write_text("# report\n\n```toml rounds\n" + "\n".join([
        kind, 'verdict = "publishable"', 'pass = "full"', 'by = "critic"',
        'model = "a-model"', 'stage = "B1"', f'head = "{head}"']) + "\n```\n",
        encoding="utf-8")
    verdicts.record(ROUND, path, by="critic")


@pytest.fixture
def ready(repo, round_dir, capsys):
    """`ready(**written)`: B1 commissioned, the first line of `STORY` changed on its
    branch with each path of `written` holding its text, checked and verified at its
    tip by a build report and a report of `REVIEW`. Returns the worktree's repo."""

    def make(**written):
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        tree = type(repo)(made.worktree)
        tree.commit(STORY, story(first="one, the build's"))
        for path, text in written.items():
            tree.commit(path, text)
        checking.check(ROUND, "B1", by="coder")
        report(round_dir, tree.rev())
        report(round_dir, tree.rev(), step=REVIEW)
        capsys.readouterr()
        return tree

    return make


def folded(round_dir) -> states.State:
    return states.fold(log.read(log.round_log(round_dir)))


def drift_gates(round_dir) -> list[str]:
    """Gate 5's lines of what B1's finish waits for, read as finish reads them."""
    return [one for one in verdicts.finish_waits(folded(round_dir), "B1", name=ROUND,
                                                 settings=own.load())
            if one.startswith("gate 5,")]


def read_drift(round_dir, *, run: bool) -> drift.Drift:
    """B1's drift against its build report, its trial run now with `run`."""
    found = folded(round_dir)
    [build] = builds.builds(found)
    now = open_builds.of_round(ROUND, ["proj-a"])["B1"]
    read = drift.of_build(found, build, now.status, Git(_root()),
                          settings=own.load(), run_trial=run)
    assert read is not None
    return read


def _root():
    from moxi_rounds import folders

    return folders.root("proj-a")[1]


def rows() -> list[dict]:
    return files.read_records(trial.trial_file())


def join_refused() -> list:
    with pytest.raises(Refused) as caught:
        joining.join(ROUND, "B1", by="coder")
    return [one for one in caught.value.unmet if "the target moved" in one.reason]


# -- gate 5 under each trial state ----------------------------------------------------------

def test_a_clean_trial_meets_gate_5_for_the_build_and_the_review_with_no_merge(
        repo, ready, round_dir):
    tree = ready()
    repo.commit(STORY, story(last="six, main's"))
    main_head = repo.rev("main")

    assert drift_gates(round_dir) == []
    joined = joining.join(ROUND, "B1", by="coder")

    # Gate 3 is met at the unmerged tip by the check that ran there before main moved.
    assert (joined.tip, joined.main) == (tree.rev(), main_head)
    assert tree.git("rev-list", "--merges", f"{main_head}..{tree.rev()}", "--") == ""
    assert len([one for one in log.read(log.round_log(round_dir))
                if one["type"] == checking.RAN]) == 1
    read = read_drift(round_dir, run=False)
    assert (read.rule, read.owed, read.meeting) == (drift.OWED, False, (STORY,))
    assert read.trial["state"] == drift.TRIAL_CLEAN and read.trial["paths"] == []
    assert "trial merge clean: left to the lander" in read.why
    assert read.data()["trial"]["tree"] == read.trial["tree"]


def test_a_trial_whose_conflicts_are_all_generated_meets_gate_5(repo, ready, round_dir):
    ready(**{STAMP: "the build's stamp"})
    repo.commit(STORY, story(last="six, main's"))
    repo.commit(STAMP, "main's stamp")

    assert drift_gates(round_dir) == []
    read = read_drift(round_dir, run=False)
    assert (read.owed, read.trial["state"], read.trial["paths"]) == (
        False, drift.TRIAL_GENERATED, [STAMP])
    assert "trial merge: only generated files conflict" in drift.line("B1", read.data())


def test_a_conflict_owes_the_merge_and_the_recheck_with_the_fix_text_as_always(
        repo, ready, round_dir, configure):
    ready()
    repo.commit(STORY, story(first="one, main's"))

    [build, review] = drift_gates(round_dir)
    assert "verify-build" in build and REVIEW in review
    assert "trial merge conflicts on 1 path (story.txt)" in build
    on_conflict = join_refused()
    configure("always")
    always = join_refused()

    assert [one.fix for one in on_conflict] == [one.fix for one in always]
    assert on_conflict[0].fix.startswith("merge the target into the branch")
    read = read_drift(round_dir, run=False)
    assert (read.owed, read.trial) == (True, None)


def test_a_conflict_only_on_a_bookkeeping_file_reads_as_a_conflict(repo, ready,
                                                                  round_dir):
    ready(**{LEDGER: "the build's row"})
    repo.commit(STORY, story(last="six, main's"))
    repo.commit(LEDGER, "main's row")

    read = read_drift(round_dir, run=True)

    assert LEDGER in read.ignored and read.meeting == (STORY,)
    assert (read.owed, read.trial["state"], read.trial["paths"]) == (
        True, drift.TRIAL_CONFLICT, [LEDGER])
    assert len(drift_gates(round_dir)) == 2


def test_a_git_too_old_for_the_trial_reads_not_read_and_owes_as_before(
        repo, ready, round_dir, monkeypatch):
    ready()
    repo.commit(STORY, story(last="six, main's"))
    monkeypatch.setattr(trial, "git_version", lambda: ((2, 39, 5), "git version 2.39.5"))

    read = read_drift(round_dir, run=True)

    assert (read.owed, read.trial["state"]) == (True, drift.TRIAL_NOT_READ)
    assert "older than 2.40" in read.trial["why"]
    assert "trial merge not read" in drift.line("B1", read.data())
    assert join_refused()[0].fix.startswith("merge the target into the branch")
    assert rows() == []


def test_a_merge_tree_git_gives_no_answer_for_reads_not_read(repo, monkeypatch):
    monkeypatch.setattr(trial, "GIT_TIMEOUT_S", 0)
    answer = trial.run(repo.root, repo.rev(), repo.rev())
    assert (answer["exit"], answer["paths"]) == (None, [])
    assert answer["why"] == "git merge-tree gave no answer in 0 seconds"


def test_a_merge_tree_that_fails_reads_not_read(repo):
    answer = trial.run(repo.root, repo.rev(), "0" * 40)
    assert answer["exit"] is None and "git merge-tree exited" in answer["why"]
    assert trial.keep("proj-a", repo.rev(), "0" * 40, answer) is None
    assert rows() == []


def test_with_drift_merge_always_no_trial_runs(repo, ready, round_dir, configure,
                                               monkeypatch):
    configure("always")
    ready()
    repo.commit(STORY, story(last="six, main's"))
    monkeypatch.setattr(trial, "run", _no_run)

    read = read_drift(round_dir, run=True)

    assert (read.owed, read.trial) == (True, None)
    assert len(drift_gates(round_dir)) == 2


def test_with_the_file_rule_owing_nothing_no_trial_runs(repo, ready, round_dir,
                                                        monkeypatch):
    ready()
    repo.commit("other.txt", "apart from the build")
    monkeypatch.setattr(trial, "run", _no_run)

    read = read_drift(round_dir, run=True)

    assert (read.rule, read.owed, read.trial) == (drift.APART, False, None)
    assert drift_gates(round_dir) == []


def test_a_tip_holding_a_hand_edited_merge_of_the_target_owes_with_no_trial(
        repo, ready, round_dir, monkeypatch):
    tree = ready()
    repo.commit(STORY, story(last="six, main's"))
    tree.git("merge", "-q", "--no-ff", "--no-commit", "main")
    (tree.root / STORY).write_text(story(first="one, edited in the merge", last="six")
                                   + "\n", encoding="utf-8")
    tree.git("add", STORY)
    tree.git("commit", "-q", "--no-edit")
    monkeypatch.setattr(trial, "run", _no_run)

    read = read_drift(round_dir, run=True)

    assert (read.merged_in, read.owed, read.trial) == (True, True, None)
    assert rows() == []


def _no_run(*_args, **_kwargs):
    raise AssertionError("the trial merge ran for a reader that only reads what is kept")


# -- the trial merges as the lander would ----------------------------------------------------

def test_a_both_sides_changelog_addition_reads_clean_through_the_union_attribute(
        repo, round_dir, ready):
    repo.commit(".gitattributes", "CHANGELOG.md merge=union")
    repo.commit("CHANGELOG.md", "# changes")
    ready(**{"CHANGELOG.md": "# changes\n- the build's"})
    repo.commit("CHANGELOG.md", "# changes\n- main's")

    read = read_drift(round_dir, run=True)

    assert read.meeting == ("CHANGELOG.md",)
    assert (read.owed, read.trial["state"]) == (False, drift.TRIAL_CLEAN)


def test_the_target_s_attributes_are_read_whatever_the_root_has_checked_out(
        repo, round_dir, ready):
    repo.commit("CHANGELOG.md", "# changes")
    base = repo.rev("main")
    ready(**{"CHANGELOG.md": "# changes\n- the build's"})
    repo.commit(".gitattributes", "CHANGELOG.md merge=union")
    repo.commit("CHANGELOG.md", "# changes\n- main's")
    repo.git("checkout", "-q", "--detach", base)
    assert not (repo.root / ".gitattributes").exists()

    read = read_drift(round_dir, run=True)

    assert (read.owed, read.trial["state"]) == (False, drift.TRIAL_CLEAN)


def commit_paths(repo, parent: str, written: dict[str, str]) -> str:
    """A commit on `parent` with each path of `written` holding its text, made through a
    scratch index of its own, so a path no file system takes is never written. Git for
    Windows keeps such a path out of an index unless `core.protectNTFS` is off, which
    only these commands set; the trial reads the commits with git's own settings."""
    env = {**repo.env(), "GIT_INDEX_FILE": str(repo.root.parent / "scratch-index")}

    def git(*args: str, data: str | None = None) -> str:
        done = subprocess.run(["git", "-c", "core.protectNTFS=false", "-C", str(repo.root),
                               *args], env=env, input=data,
                              capture_output=True, text=True, check=True,
                              encoding="utf-8")
        return done.stdout.strip()

    git("read-tree", parent)
    entries = "".join(f"100644 {git('hash-object', '-w', '--stdin', data=text)}\t{path}\0"
                      for path, text in written.items())
    git("update-index", "-z", "--index-info", data=entries)
    tree = git("write-tree")
    os.remove(env["GIT_INDEX_FILE"])
    return git("commit-tree", tree, "-p", parent, "-m", "paths")


@pytest.mark.parametrize("name", ["with\ta tab.js", "café.js"])
def test_a_generated_path_with_a_tab_or_non_ascii_name_reads_generated(repo, name):
    path = f"web/out/{name}"
    base = commit_paths(repo, repo.rev(), {path: "base\n", STORY: story() + "\n"})
    tip = commit_paths(repo, base, {path: "the build's\n",
                                    STORY: story(first="one, the build's") + "\n"})
    target = commit_paths(repo, base, {path: "main's\n",
                                       STORY: story(last="six, main's") + "\n"})
    owed = drift.Drift(drift.OWED, owed=True, head=tip, merge_base=base, tip=tip,
                       target_before=target, meeting=(STORY,), build_from=base,
                       why="the target changed 1 path the build changes")

    read = drift.with_trial(owed, Git(repo.root), repo="proj-a",
                            generated=("web/out/*",), run=True)

    assert (read.owed, read.trial["state"], read.trial["paths"]) == (
        False, drift.TRIAL_GENERATED, [path])
    [kept] = rows()
    assert kept["paths"] == [path] and kept["exit"] == 1


# -- who runs it, and what is kept -----------------------------------------------------------

def test_readers_that_only_read_never_run_the_trial_and_say_not_read_yet(
        repo, ready, round_dir, monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    tree = ready()
    repo.commit(STORY, story(last="six, main's"))
    real = trial.run
    monkeypatch.setattr(trial, "run", _no_run)

    [row] = showing.data(showing.show(ROUND))["builds"]
    assert (row["drift"]["owed"], row["drift"]["trial"]["state"]) == (
        True, drift.TRIAL_NOT_READ_YET)
    assert "trial not read yet: re-check owed" in showing.as_text(showing.show(ROUND))
    listing.rounds()
    pagehandlers._make(ROUND, own.load(), lambda _name: False,
                       read=open_builds.of_round(ROUND, ["proj-a"]))
    view = write.look(write.Where("proj-a", round_dir.parent, "a-round"))
    seen = finishing.seen_now(view, ROUND, "B1", own.load(), tips={"B1": tree.rev()})
    assert seen.drift.owed and seen.drift.trial["state"] == drift.TRIAL_NOT_READ_YET
    assert rows() == []

    monkeypatch.setattr(trial, "run", real)
    joining.join(ROUND, "B1", by="coder")
    joined = len(rows())
    assert joined >= 1 and {one["exit"] for one in rows()} == {0}
    monkeypatch.setattr(trial, "run", _no_run)

    [row] = showing.data(showing.show(ROUND))["builds"]
    assert (row["drift"]["owed"], row["drift"]["trial"]["state"]) == (
        False, drift.TRIAL_CLEAN)
    assert row["drift"]["trial"]["at"] == rows()[-1]["at"]
    assert (f"trial merge clean: left to the lander "
            f"(read {times.moment(rows()[-1]['at'])})"
            in showing.as_text(showing.show(ROUND)))
    seen = finishing.seen_now(view, ROUND, "B1", own.load(), tips={"B1": tree.rev()})
    assert not seen.drift.owed

    monkeypatch.setattr(trial, "run", real)
    # One run for each such reading, shared by the build's report and the review's.
    next_step.read(ROUND)
    assert len(rows()) == joined + 1
    verdicts.finish_waits(folded(round_dir), "B1", name=ROUND, settings=own.load())
    assert len(rows()) == joined + 2
    assert {(one["repo"], one["tip"], one["target"]) for one in rows()} == {
        ("proj-a", tree.rev(), repo.rev("main"))}


def test_the_round_note_keeps_the_trial_s_time_utc_where_show_formats_it(
        repo, ready, round_dir, monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    ready()
    repo.commit(STORY, story(last="six, main's"))
    joining.join(ROUND, "B1", by="coder")
    monkeypatch.setattr(trial, "run", _no_run)
    kept = rows()[-1]["at"]
    assert times.moment(kept) != kept

    note = rendering.note("proj-a", "a-round", log.read(log.round_log(round_dir)))
    assert f"trial merge clean: left to the lander (read {kept})" in note
    assert times.moment(kept) not in note
    assert (f"trial merge clean: left to the lander (read {times.moment(kept)})"
            in showing.as_text(showing.show(ROUND)))


def test_queue_work_never_runs_the_trial_and_reads_the_kept_answer(
        repo, ready, round_dir, monkeypatch):
    ready()
    repo.commit(STORY, story(last="six, main's"))
    brief = round_dir / "finish-brief.md"
    brief.write_text('# Brief\n\n```toml rounds\nstage = "B1"\n```\n', encoding="utf-8")
    step_workers.mark(ROUND, "finish", stage="B1", queued=True, brief=brief,
                      by="planner")
    real = trial.run
    monkeypatch.setattr(trial, "run", _no_run)

    # Nothing kept: the drift is owed, so finish is not ready, and nothing is written.
    assert api.queue_work() == []
    assert rows() == []

    monkeypatch.setattr(trial, "run", real)
    next_step.read(ROUND)
    [kept] = rows()
    assert kept["exit"] == 0
    monkeypatch.setattr(trial, "run", _no_run)

    # A clean answer kept: queue_work reads it, owes nothing for drift, and runs no trial.
    assert [(one["stage"], one["step"]) for one in api.queue_work()] == [("B1", "finish")]
    assert rows() == [kept]


def test_a_kept_row_is_classified_when_it_is_read(repo, ready, round_dir, configure,
                                                  monkeypatch):
    ready(**{"web/gen/page.js": "the build's page"})
    repo.commit(STORY, story(last="six, main's"))
    repo.commit("web/gen/page.js", "main's page")
    assert read_drift(round_dir, run=True).trial["state"] == drift.TRIAL_CONFLICT
    monkeypatch.setattr(trial, "run", _no_run)

    configure(generated=("web/out/*", "web/gen/*"))
    [row] = showing.data(showing.show(ROUND))["builds"]

    assert (row["drift"]["owed"], row["drift"]["trial"]["state"]) == (
        False, drift.TRIAL_GENERATED)
    assert len(rows()) == 1


def test_the_kept_rows_are_in_rounds_cache(repo):
    assert trial.trial_file() == paths.cache_dir() / "trial.jsonl"
    answer = {"exit": 0, "tree": "t" * 40, "paths": [], "git": "2.50", "why": None}
    kept = trial.keep("proj-a", "a" * 40, "b" * 40, answer)
    assert kept == trial.kept("proj-a", "a" * 40, "b" * 40)
    assert trial.kept("proj-a", "a" * 40, "c" * 40) is None
    assert set(kept) == {"at", "repo", "tip", "target", "git", "exit", "tree", "paths"}


# -- the setting and the doctor --------------------------------------------------------------

def test_on_conflict_is_refused_outside_a_queue_project(configure):
    from moxi.config import ConfigError

    with pytest.raises(ConfigError) as caught:
        configure(land="finish")
        own.load()
    assert caught.value.key == "projects.proj-a.drift_merge"
    configure("always", land="finish")
    assert own.build_setting(own.load(), "proj-a", "drift_merge") == "always"


def test_drift_merge_takes_only_its_two_values(configure):
    from moxi.config import ConfigError

    configure("sometimes")
    with pytest.raises(ConfigError) as caught:
        own.load()
    assert caught.value.key == "projects.proj-a.drift_merge"


def test_the_doctor_s_git_row_names_the_version_a_trial_needs(configure, monkeypatch):
    monkeypatch.setattr(doctor, "_git_version", lambda: ((2, 39, 5), "git version 2.39.5", None))
    row = doctor._git()
    assert row.problem == "This version of Git is too old to try a merge without changing the build branch"
    assert row.fix_words == "Install Git 2.40 or later and put it first on PATH"
    assert row.fix_command is None
    assert row.state == "warn" and "proj-a" in row.detail and "2.40" in row.detail
    configure("always", land="finish")
    assert doctor._git().state == "ok"
    configure()
    monkeypatch.setattr(doctor, "_git_version", lambda: ((2, 40, 0), "git version 2.40.0", None))
    assert doctor._git().state == "ok"


# -- a meeting of bookkeeping files alone ----------------------------------------------------

def notes_met(repo, ready, *, build: str, main: str):
    """`NOTES` on main, then changed by B1 as `build` and on main as `main`; nothing else
    of the build's meets."""
    repo.commit(NOTES, "# notes\n\nline two")
    tree = ready(**{NOTES: build})
    repo.commit(NOTES, main)
    return tree


@pytest.mark.parametrize("merge", ["on_conflict", "always"])
def test_a_bookkeeping_meeting_alone_is_read_by_the_trial_whatever_drift_merge_says(
        repo, ready, round_dir, configure, merge):
    configure(merge)
    notes_met(repo, ready, build="# notes, the build's\n\nline two",
              main="# notes\n\nline two, main's")

    read = read_drift(round_dir, run=True)

    assert (read.rule, read.owed, read.meeting) == (drift.APART, False, ())
    assert read.bookkeeping_meeting == (NOTES,) and NOTES in read.ignored
    assert read.trial["state"] == drift.TRIAL_CLEAN
    assert drift_gates(round_dir) == []
    assert rows() and {one["exit"] for one in rows()} == {0}


@pytest.mark.parametrize("merge", ["on_conflict", "always"])
def test_a_conflicted_bookkeeping_meeting_owes_the_recheck_naming_its_files(
        repo, ready, round_dir, configure, merge):
    configure(merge)
    notes_met(repo, ready, build="# notes, the build's", main="# notes, main's")

    read = read_drift(round_dir, run=True)

    assert (read.rule, read.owed, read.meeting) == (drift.OWED, True, ())
    assert (read.trial["state"], read.trial["paths"]) == (drift.TRIAL_CONFLICT, [NOTES])
    assert read.why == ("the target changed 1 bookkeeping file the build changes "
                        f"({NOTES}); trial merge conflicts on 1 path ({NOTES})")
    assert f"re-check owed: {read.why}" in drift.line("B1", read.data())
    assert len(drift_gates(round_dir)) == 2


def test_a_bookkeeping_meeting_whose_trial_conflicts_only_on_generated_owes_nothing(
        repo, ready, round_dir):
    repo.commit(NOTES, "# notes\n\nline two")
    ready(**{NOTES: "# notes, the build's\n\nline two", STAMP: "the build's stamp"})
    repo.commit(NOTES, "# notes\n\nline two, main's")
    repo.commit(STAMP, "main's stamp")

    read = read_drift(round_dir, run=True)

    assert (read.rule, read.owed, read.bookkeeping_meeting) == (drift.APART, False, (NOTES,))
    assert (read.trial["state"], read.trial["paths"]) == (drift.TRIAL_GENERATED, [STAMP])


def test_a_bookkeeping_meeting_not_read_owes_and_a_reader_without_the_trial_says_not_yet(
        repo, ready, round_dir, monkeypatch):
    notes_met(repo, ready, build="# notes, the build's\n\nline two",
              main="# notes\n\nline two, main's")
    monkeypatch.setattr(trial, "run", _no_run)

    unread = read_drift(round_dir, run=False)

    assert (unread.rule, unread.owed, unread.trial["state"]) == (
        drift.OWED, True, drift.TRIAL_NOT_READ_YET)
    assert unread.why.endswith("; trial not read yet")
    [row] = showing.data(showing.show(ROUND))["builds"]
    assert row["drift"]["owed"] and row["drift"]["bookkeeping_meeting"] == [NOTES]

    monkeypatch.undo()
    monkeypatch.setattr(trial, "git_version", lambda: ((2, 39, 5), "git version 2.39.5"))
    read = read_drift(round_dir, run=True)
    assert (read.rule, read.owed, read.trial["state"]) == (
        drift.OWED, True, drift.TRIAL_NOT_READ)
    assert rows() == []


def test_beside_a_counted_meeting_the_one_trial_decides_as_before(
        repo, ready, round_dir, configure, monkeypatch):
    configure("always")
    notes_met(repo, ready, build="# notes, the build's\n\nline two",
              main="# notes\n\nline two, main's")
    repo.commit(STORY, story(last="six, main's"))
    monkeypatch.setattr(trial, "run", _no_run)

    read = read_drift(round_dir, run=True)

    assert (read.owed, read.meeting, read.trial) == (True, (STORY,), None)
    configure()
    monkeypatch.undo()
    read = read_drift(round_dir, run=True)
    assert (read.owed, read.trial["state"]) == (False, drift.TRIAL_CLEAN)
    assert read.why.startswith("the target changed 1 path the build changes; ")


def test_a_project_that_lands_by_finish_runs_no_trial_for_a_bookkeeping_meeting(
        repo, ready, round_dir, configure, monkeypatch):
    configure("always", land="finish")
    notes_met(repo, ready, build="# notes, the build's", main="# notes, main's")
    monkeypatch.setattr(trial, "run", _no_run)

    read = read_drift(round_dir, run=True)

    assert (read.rule, read.owed, read.trial) == (drift.APART, False, None)
    assert read.bookkeeping_meeting == (NOTES,)


def test_the_doctor_s_git_row_names_a_queue_project_with_bookkeeping_files(
        write_config, monkeypatch):
    monkeypatch.setattr(doctor, "_git_version", lambda: ((2, 39, 5), "git version 2.39.5", None))
    write_config('[projects.proj-a]\nland = "queue"\n'
                 f"check = {{ command = {json.dumps(FULL)}, "
                 f"scoped = {json.dumps(SCOPED)} }}\n"
                 'bookkeeping = { paths = ["NOTES.md"] }\n')
    row = doctor._git()
    assert row.problem == "This version of Git is too old to try a merge without changing the build branch"
    assert row.fix_words == "Install Git 2.40 or later and put it first on PATH"
    assert row.fix_command is None
    assert row.state == "warn" and "proj-a" in row.detail
    write_config('[projects.proj-a]\nbookkeeping = { paths = ["NOTES.md"] }\n')
    assert doctor._git().state == "ok"
