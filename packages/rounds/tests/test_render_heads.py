"""A render of a round's note reads each repo's branch heads once, however many open
builds it shows, and still reads a branch where it is at each write."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi import proc
from moxi_rounds import asking, gitreads, log, opening, rendering

A = "proj-a/a-round"
T1 = "2026-01-02T03:04:01Z"
BUILDS = 4


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo, with its rounds under a
    notes folder of its own. Returns the repo."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def round_dir(repo, tmp_path) -> Path:
    opening.open_round(A, description="a placeholder round", by="planner", flow="fix",
                       at=T1)
    return tmp_path / "notes" / "rounds" / "a-round"


@pytest.fixture
def counted(monkeypatch):
    calls = []
    real_run = proc.run

    def counting(argv, **kwargs):
        calls.append(list(argv))
        return real_run(argv, **kwargs)

    monkeypatch.setattr(gitreads.proc, "run", counting)
    return calls


def commission(round_dir: Path, stage: str, branch: str, base: str) -> None:
    log.append(log.round_log(round_dir), "build.commissioned",
               {"stage": stage, "repo": "proj-a", "branch": branch, "base": base,
                "target": "main", "builder": "coder"}, by="planner")


def render(round_dir: Path) -> str:
    return rendering.note("proj-a", "a-round", log.read(log.round_log(round_dir)))


def branch_reads(calls: list[list[str]]) -> list[list[str]]:
    return [call for call in calls if any(word.startswith("refs/heads/") for word in call)]


def test_one_render_of_open_builds_in_one_repo_reads_branch_heads_once(
        repo, round_dir, counted):
    base = repo.rev("main")
    for number in range(1, BUILDS + 1):
        repo.switch(f"work-{number}", new_from="main")
        repo.commit(f"feature-{number}.txt")
        commission(round_dir, f"B{number}", f"work-{number}", base)
    repo.switch("main")
    counted.clear()

    text = render(round_dir)

    assert text.count("; building") == BUILDS, text
    assert branch_reads(counted) == [], branch_reads(counted)
    assert sum("for-each-ref" in call for call in counted) == 1, counted


def test_a_branch_moved_between_two_writes_shows_in_the_note_after_the_second(
        repo, round_dir):
    commission(round_dir, "B1", "work", repo.rev("main"))
    asking.ask(A, "Is the build there yet?", by="scout", origin="comms:11", at=T1)
    note = round_dir / rendering.NOTE_FILE
    assert "B1: proj-a on work" in note.read_text(encoding="utf-8")
    assert "; building" not in note.read_text(encoding="utf-8")

    repo.switch("work", new_from="main")
    repo.commit("feature.txt")
    asking.ask(A, "And now?", by="scout", origin="comms:12", at=T1)

    text = note.read_text(encoding="utf-8")
    assert "; building" in text
    assert text == render(round_dir)
