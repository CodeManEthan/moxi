"""The render step's owed item: the first build under a repo key with no render command
to finish with web files opens one project question, in the write of its
`finish.done`, its web files read against the target before the build's merge."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_rounds import (asking, checking, commissioning, dropping, finishing, flows,
                         log, opening, pointers, render_step, verdicts, write)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused, Unmet
from moxi_rounds.gitreads import Git, GitError

ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
THIRD = "proj-a/c-round"
CHECK = shlex.join([sys.executable, "-c", "print('the check passed')"])
POINTER = "comms:1234567"
README = Path(__file__).resolve().parents[1] / "README.md"


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    # A second repo key of the project, its own copy of the repo, made before any work.
    shutil.copytree(git_repo.root, tmp_path / "repo-b", symlinks=True)
    for key, root in (("proj-a", git_repo.root), ("proj-b", tmp_path / "repo-b")):
        assert cli.main(["projects", "add", key, "--root", str(root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    for root in (git_repo.root, tmp_path / "repo-b"):
        type(git_repo)(root).git("config", "user.name", "coder")
        type(git_repo)(root).git("config", "user.email", "coder@example.test")
    return git_repo


@pytest.fixture
def configure(write_config):
    """`configure(extra="")`: both repo keys' check, with `extra` keys of proj-a's
    table."""

    def write_it(extra: str = "") -> None:
        check = f"check = {{ command = {json.dumps(CHECK)} }}\n"
        write_config(f"[projects.proj-a]\n{check}{extra}\n[projects.proj-b]\n{check}")

    write_it()
    return write_it


@pytest.fixture
def rounds(repo, configure, tmp_path):
    """Opens a round on demand; gives its log."""
    made: dict[str, Path] = {}

    def open_one(name: str = ROUND) -> Path:
        if name not in made:
            opening.open_round(name, description="a placeholder round", by="planner",
                               flow="fix")
            made[name] = log.round_log(tmp_path / "notes" / "rounds" / name.split("/")[1])
            # A stage never built, so a finish does not close the round.
            log.append(made[name], "stage.declared",
                       {"id": "B9", "repo": "proj-a", "branch": "later", "after": []},
                       by="planner")
        return made[name]

    return open_one


def build(rounds, repo, *, name: str = ROUND, stage: str = "B1", key: str = "proj-a",
          files: tuple[str, ...] = ("page.html",), pages: tuple[str, ...] = ()):
    """A stage of `name` under the repo `key`, commissioned, with one commit of each of
    `files`, checked and verified at its tip. Gives `(log, worktree repo)`."""
    path = rounds(name)
    declared = {"id": stage, "repo": key, "branch": f"work-{name[-7:]}-{stage}",
                "after": []}
    if pages:
        declared["render_pages"] = list(pages)
    log.append(path, "stage.declared", declared, by="planner")
    made = commissioning.commission(name, stage, builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    for one in files:
        tree.commit(one, f"{one} of {stage}")
    ready(path, name, stage, tree, pages=pages)
    return path, tree


def ready(path: Path, name: str, stage: str, tree, *, pages: tuple[str, ...] = ()) -> None:
    """`stage` checked and verified at its tip by a report with its reviewer's look at
    each of `pages`, else at the page it changed."""
    checking.check(name, stage, by="coder")
    looks = [line for page in pages or ("page.html",)
             for line in ("", "[[look]]", f'page = "{page}"',
                          'saw = "the page is whole at 390 and 1280 wide"')]
    report = path.parent / f"build-report-{stage}.md"
    report.write_text("# report\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"',
        'pass = "full"', 'by = "critic"', 'model = "a-model"', f'stage = "{stage}"',
        f'head = "{tree.rev()}"', *looks]) + "\n```\n", encoding="utf-8")
    verdicts.record(name, report, by="critic")


def project_events(tmp_path) -> list[dict]:
    path = log.project_log(tmp_path / "notes" / "rounds")
    return log.read(path) if log.exists(path) else []


def asked(tmp_path) -> list[dict]:
    return [one for one in project_events(tmp_path) if one["type"] == "question.asked"]


def project_state(tmp_path) -> states.State:
    return states.fold(project_events(tmp_path))


# -- opening it ----------------------------------------------------------------------------

def test_a_first_finished_build_with_web_files_opens_the_question_naming_every_part(
        rounds, repo, tmp_path, capsys):
    path, tree = build(rounds, repo, files=("page.html", "work.txt", "site.css"),
                       pages=("rounds",))
    tip = tree.rev()

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    (question,) = asked(tmp_path)
    assert question["id"] == "P1" and question["about"] == "render.command:proj-a"
    assert question["text"] == (
        "proj-a sets no render.command, so no pictures were taken of the pages of "
        f"{ROUND} B1, finished at {tip[:12]}, which changed page.html, site.css (pages: "
        "rounds); "
        "should proj-a get a render command that writes the index.json contract "
        f"({render_step.CONTRACT}), or should its render judge be turned off?")
    assert question["from"] == pointers.build_origin("B1", tip)
    assert question["see"] == [render_step.CONTRACT]
    assert set(question["options"]) == {"command", "off"}
    assert "projects.proj-a.render.command" in question["options"]["command"]
    assert question["options"]["off"] == (
        "Set projects.proj-a.render.enabled = false, so nobody looks at its builds' pages, "
        "in pictures or in a browser")
    assert (question["blocks"], question["state"], question["asked_by"]) == (
        "none", "open", "coder")
    (open_one,) = project_state(tmp_path).questions
    assert open_one.about == "render.command:proj-a" and open_one.blocks == "none"
    (done,) = [one for one in log.read_round(path) if one["type"] == "finish.done"]
    assert done["tip"] == tip
    assert "render: opened proj-a:P1" in capsys.readouterr().out


def test_finished_event_is_the_finish_done_written_after_the_question(rounds, repo,
                                                                      tmp_path):
    build(rounds, repo)
    seen: list[write.Written] = []
    with write.watching() as writes:
        done = finishing.finish(ROUND, "B1", by="coder")
        seen.extend(writes)

    assert done.event["type"] == "finish.done" and done.owed == "opened proj-a:P1"
    (both,) = [one for one in seen if len(one.events) == 2]
    assert [one["type"] for one in both.events] == ["question.asked", "finish.done"]
    assert both.events[-1] == done.event


def test_the_pages_say_why_none_are_named_and_files_past_twenty_are_counted(
        rounds, repo, tmp_path):
    files = tuple(f"p{number:02}.html" for number in range(23))
    build(rounds, repo, files=files)

    finishing.finish(ROUND, "B1", by="coder")

    (question,) = asked(tmp_path)
    named = ", ".join(files[:20])
    assert f"which changed {named} and 3 more (pages: {render_step.NO_PAGES})" in (
        question["text"])


def test_a_later_build_under_the_key_in_another_round_opens_none_and_names_the_first(
        rounds, repo, tmp_path):
    # A round on the fix flow builds one stage in a repo, so each later build under
    # the key is in a round of its own; the project's log is the same for every round.
    build(rounds, repo)
    finishing.finish(ROUND, "B1", by="coder")
    build(rounds, repo, name=OTHER, files=("other.css",))
    here = finishing.finish(OTHER, "B1", by="coder")
    build(rounds, repo, name=THIRD, files=("third.tsx",))
    there = finishing.finish(THIRD, "B1", by="coder")

    assert [one["id"] for one in asked(tmp_path)] == ["P1"]
    said = "proj-a:P1 already asks for a render command for proj-a"
    assert here.owed == there.owed == said
    assert here.event["type"] == there.event["type"] == "finish.done"


def test_a_build_under_a_second_repo_key_opens_that_keys_own(rounds, repo, tmp_path):
    build(rounds, repo)
    finishing.finish(ROUND, "B1", by="coder")
    build(rounds, repo, stage="B2", key="proj-b")

    done = finishing.finish(ROUND, "B2", by="coder")

    assert [(one["id"], one["about"]) for one in asked(tmp_path)] == [
        ("P1", "render.command:proj-a"), ("P2", "render.command:proj-b")]
    assert done.owed == "opened proj-a:P2"
    assert asked(tmp_path)[1]["text"].startswith("proj-b sets no render.command")


def test_its_number_is_one_past_a_project_question_already_on_the_log(rounds, repo,
                                                                      tmp_path):
    rounds()
    asking.ask("proj-a", "Is this a question of the project?", by="planner",
               record=POINTER)
    build(rounds, repo)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert [one["id"] for one in asked(tmp_path)] == ["P1", "P2"]
    assert done.owed == "opened proj-a:P2"


@pytest.mark.parametrize("ended", ["ruled", "withdrawn"])
def test_one_ruled_or_withdrawn_still_counts(rounds, repo, tmp_path, ended):
    build(rounds, repo)
    finishing.finish(ROUND, "B1", by="coder")
    log.append(log.project_log(tmp_path / "notes" / "rounds"), "question.changed",
               {"id": "P1", "state": ended, "by": "planner", "record": POINTER},
               by="planner")
    build(rounds, repo, name=OTHER, files=("other.css",))

    done = finishing.finish(OTHER, "B1", by="coder")

    assert [one["id"] for one in asked(tmp_path)] == ["P1"]
    assert done.owed == "proj-a:P1 already asks for a render command for proj-a"


# -- builds that open none -----------------------------------------------------------------

def test_a_dropped_build_opens_none_and_the_next_finish_still_opens_it(rounds, repo,
                                                                       tmp_path):
    build(rounds, repo)
    dropping.drop_build(ROUND, "B1", by="operator", record=POINTER, run_by="planner")
    assert asked(tmp_path) == []
    build(rounds, repo, name=OTHER)

    assert finishing.finish(OTHER, "B1", by="coder").owed == "opened proj-a:P1"


def _recorded_render(path: Path, change) -> None:
    """Rewrite the render settings the round's one commission recorded."""
    lines = path.read_text(encoding="utf-8").splitlines()
    for place, line in enumerate(lines):
        event = json.loads(line)
        if event.get("type") == "build.commissioned":
            change(event)
            lines[place] = json.dumps(event)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("change", [
    lambda event: event.pop("render"),
    lambda event: event["render"].update(enabled=False),
], ids=["no render settings", "enabled false"])
def test_a_build_with_no_render_settings_or_the_judge_off_opens_none(rounds, repo,
                                                                     tmp_path, change):
    path, _tree = build(rounds, repo)
    _recorded_render(path, change)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert asked(tmp_path) == [] and done.owed is None


def test_a_build_whose_commission_recorded_a_command_has_no_owed_item(rounds, repo):
    path, tree = build(rounds, repo)
    _recorded_render(path, lambda event: event["render"].update(command_set=True))
    state = states.fold(log.read_round(path))
    found = finishing.open_build(state, ROUND, "B1")

    assert render_step.owed_item(state, found, Git(repo.root), tip=tree.rev(),
                                 target_before=None) is None


def test_a_build_with_no_web_files_opens_none(rounds, repo, tmp_path):
    build(rounds, repo, files=("work.txt",))

    done = finishing.finish(ROUND, "B1", by="coder")

    assert asked(tmp_path) == [] and done.owed is None


# -- the web files -------------------------------------------------------------------------

def _target_brings(repo, tree, name: str) -> None:
    """A commit of `name` on the target, merged into the build's branch."""
    repo.commit(name, "the target's own")
    tree.git("merge", "--no-ff", "--no-edit", "main")


def test_web_files_a_merge_of_the_target_brought_are_not_named(rounds, repo, tmp_path):
    path, tree = build(rounds, repo)
    _target_brings(repo, tree, "theirs.css")
    ready(path, ROUND, "B1", tree)

    finishing.finish(ROUND, "B1", by="coder")

    (question,) = asked(tmp_path)
    assert "which changed page.html (pages:" in question["text"]
    assert "theirs.css" not in question["text"]


def test_web_files_a_merge_of_the_target_brought_alone_open_none(rounds, repo, tmp_path):
    path, tree = build(rounds, repo, files=("work.txt",))
    _target_brings(repo, tree, "theirs.css")
    ready(path, ROUND, "B1", tree)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert asked(tmp_path) == [] and done.owed is None


def test_a_finish_retried_after_its_merge_is_on_record_reads_the_records_target_before(
        rounds, repo, tmp_path, monkeypatch):
    path, tree = build(rounds, repo)
    # The target moves before the merge, with a web file the merge of it into the
    # build's branch brings into the build's tip: the merge base of the tip and
    # the target before the finish's merge is that moved target, not the base.
    _target_brings(repo, tree, "theirs.css")
    ready(path, ROUND, "B1", tree)
    tip = tree.rev()
    real = finishing._record_done

    def stopped(*_args, **_kwargs):
        raise Refused([Unmet("stopped after the merge", "finish again")])

    monkeypatch.setattr(finishing, "_record_done", stopped)
    with pytest.raises(Refused):
        finishing.finish(ROUND, "B1", by="coder")
    monkeypatch.setattr(finishing, "_record_done", real)
    # The target moves past the merge, with a web file of its own: it is not the
    # build's, so the question does not name it.
    repo.commit("later.css", "after the merge")

    done = finishing.finish(ROUND, "B1", by="coder")

    assert [one.ran for one in done.actions] == [False]
    (question,) = asked(tmp_path)
    assert "which changed page.html (pages:" in question["text"]
    assert "theirs.css" not in question["text"]
    assert "later.css" not in question["text"]
    assert done.owed == "opened proj-a:P1" and done.event["type"] == "finish.done"
    assert question["from"] == pointers.build_origin("B1", tip)


def test_a_queue_members_finish_opens_it_with_its_files(rounds, repo, tmp_path):
    path, tree = build(rounds, repo, files=("page.html", "work.txt"))
    # The target moves before the lander's merge, with a web file the merge of
    # it into the build's branch brings into the build's tip: the merge base of
    # the tip and the target before the lander's merge is that moved target,
    # not the base.
    _target_brings(repo, tree, "theirs.css")
    ready(path, ROUND, "B1", tree)
    repo.git("merge", "--no-ff", "-m", "Merge a member", tree.rev())

    done = finishing.finish_member(ROUND, "B1", tip=tree.rev(), by="lander",
                                   settings=own.load())

    (question,) = asked(tmp_path)
    assert "which changed page.html (pages:" in question["text"]
    assert "theirs.css" not in question["text"]
    assert question["asked_by"] == "lander"
    assert done.owed == "opened proj-a:P1" and done.event["type"] == "finish.done"


def test_a_repo_whose_finish_has_no_merge_reads_from_the_builds_base(rounds, repo,
                                                                     tmp_path, configure):
    argv = [sys.executable, "-c", "print('done')"]
    configure(f'finish = [ {{ do = "command", id = "note", argv = {json.dumps(argv)} }} ]')
    path, tree = build(rounds, repo)
    _target_brings(repo, tree, "theirs.css")
    ready(path, ROUND, "B1", tree)

    finishing.finish(ROUND, "B1", by="coder")

    (question,) = asked(tmp_path)
    assert "which changed page.html, theirs.css (pages:" in question["text"]


def _criss_cross(repo) -> tuple[str, str, str]:
    """Two lines from main's commit that each merged the other: their two tips have two
    merge bases. Gives `(base, one tip, other tip)`."""
    base = repo.rev("main")
    repo.git("checkout", "-q", "-b", "one")
    one = repo.commit("one.css", "one")
    repo.git("checkout", "-q", "-b", "other", base)
    other = repo.commit("other.css", "other")
    repo.git("merge", "-q", "--no-ff", "--no-edit", one)
    other_tip = repo.rev()
    repo.git("checkout", "-q", "one")
    repo.git("merge", "-q", "--no-ff", "--no-edit", other)
    return base, repo.rev(), other_tip


def test_a_criss_cross_with_two_merge_bases_reads_from_the_builds_base(repo,
                                                                       monkeypatch):
    base, tip, before = _criss_cross(repo)
    git = Git(repo.root)
    assert len(git.merge_bases(tip, before)) == 2
    settings = {"enabled": True, "command_set": False, "paths": ["*.css"]}
    monkeypatch.setattr(render_step, "recorded", lambda _state, _build: settings)
    found = SimpleNamespace(base=base, repo="proj-a", stage="B1")

    judged = SimpleNamespace(steps=flows.BUILT_IN["fix"])

    item = render_step.owed_item(judged, found, git, tip=tip, target_before=before)

    assert item.files == ("one.css", "other.css") and item.problem is None


def test_a_git_read_that_fails_opens_nothing_and_the_finish_stands(rounds, repo,
                                                                   tmp_path, monkeypatch,
                                                                   capsys):
    path, _tree = build(rounds, repo)

    class Failing(Git):
        def changed_paths(self, start, end):
            raise GitError(["git", "diff-tree"], "the repo could not be read")

    monkeypatch.setattr(finishing, "Git", Failing)

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    assert asked(tmp_path) == []
    assert [one["type"] for one in log.read_round(path)].count("finish.done") == 1
    assert "render: the owed item could not be read:" in capsys.readouterr().out


def test_two_finishes_racing_open_one(rounds, repo, tmp_path, monkeypatch):
    build(rounds, repo)
    other_log, other_tree = build(rounds, repo, name=OTHER, files=("other.css",))
    real = finishing._record_done
    raced: list[write.Written] = []

    def after_the_other(*args, **kwargs):
        # Both finishes read their files before their writes; the other one's write
        # takes the project's lock first.
        if not raced:
            state = states.fold(log.read_round(other_log))
            other = finishing.open_build(state, OTHER, "B1")
            tip = other_tree.rev()
            item = render_step.owed_item(state, other, Git(repo.root), tip=tip,
                                         target_before=None)
            where = write.Where("proj-a", tmp_path / "notes" / "rounds", "b-round")
            raced_written, _ = real(
                where, OTHER, "B1", tip, {"B1": tip}, settings=own.load(), by="coder",
                wait_s=write.WAIT_S, at=None, env=None, build=other, root=repo.root,
                landed=None, source_prefix=None, item=item)
            raced.append(raced_written)
        return real(*args, **kwargs)

    monkeypatch.setattr(finishing, "_record_done", after_the_other)
    done = finishing.finish(ROUND, "B1", by="coder")

    assert [one["id"] for one in asked(tmp_path)] == ["P1"]
    assert "pages of proj-a/b-round B1" in asked(tmp_path)[0]["text"]
    assert [one["type"] for one in raced[0].events] == ["question.asked", "finish.done"]
    assert done.owed == "proj-a:P1 already asks for a render command for proj-a"


# -- the contract's link -------------------------------------------------------------------

def _anchor(heading: str) -> str:
    """The anchor a heading gets on the repository's host: lower case, punctuation
    dropped, spaces as hyphens."""
    return re.sub(r"[^a-z0-9 _-]", "", heading.strip().lower()).replace(" ", "-")


def test_the_readme_has_a_heading_that_gives_the_contracts_anchor():
    anchor = render_step.CONTRACT.rsplit("#", 1)[1]
    headings = [line.lstrip("#").strip()
                for line in README.read_text(encoding="utf-8").splitlines()
                if re.match(r"#{1,6} ", line)]

    assert anchor in {_anchor(one) for one in headings}
    assert render_step.CONTRACT.startswith("https://github.com/")
