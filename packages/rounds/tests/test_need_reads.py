"""One read of a needed round per call: a round whose stages need another round's
builds reads that round's log once in one command, one call of the read API, one
notice-timer pass or one page gather while the log is unchanged, however many needs,
steps or past events ask; a log that changes is read again, and nothing is kept past
the call but by a caller that hands in its own `needs.Kept`, as the page's board does."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import design_kit
import pytest

from moxi_rounds import (answering, api, folders, freezing, log, needs, notice_timer, numbers,
                         opening, pagehandlers, ruling, step_workers)
from moxi_rounds import state as states
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
PTR = "comms:1234567"
LEAD = "lead-1"
STAGES = 4
VERSIONS = 30
BASE = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


def round_dir(tmp_path, name) -> Path:
    return tmp_path / "notes" / "rounds" / name.split("/")[1]


def append(where: Path, kind: str, body: dict, by: str = "planner") -> None:
    log.append(log.round_log(where), kind, body, by=by)


def stage(n: int, *, prefix: str, why: str = "it lands") -> dict:
    return {"id": f"B{n}", "repo": "proj-a", "branch": f"{prefix}{n}", "after": [],
            "why": why}


def needed_round(tmp_path, versions: int) -> Path:
    """`OTHER`, with `versions` frozen versions whose blocks grow by one stage each."""
    opening.open_round(OTHER, description="the needed round", by="planner", flow="full")
    where = round_dir(tmp_path, OTHER)
    declared: list[dict] = []
    for n in range(1, versions + 1):
        declared.append(stage(n, prefix="o", why=f"stage {n}, " + "x" * 200))
        append(where, "design.frozen", {
            "version": n, "digest": f"{n:064x}", "declared": {"stage": list(declared)},
            "added": {"stages": [f"B{n}"]}}, by="scout")
    return where


def block(rows: list[str]) -> str:
    return "# A design\n\n```toml rounds\n" + "\n".join(rows) + "\n```\n"


def needing_round(tmp_path) -> Path:
    """`ROUND`, its `STAGES` stages each needing `OTHER`'s B1 and B2, its verification
    skipped."""
    opening.open_round(ROUND, description="the needing round", by="planner", flow="full",
                       lead=LEAD)
    where = round_dir(tmp_path, ROUND)
    rows: list[str] = []
    for n in range(1, STAGES + 1):
        rows += ["[[stage]]", f'id = "B{n}"', 'repo = "proj-a"', f'branch = "w{n}"',
                 'done_when = "tests"', "after = []", 'why = "it lands"',
                 f'needs = ["{OTHER}:B1", "{OTHER}:B2"]', ""]
    (where / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(block(rows))), encoding="utf-8")
    freezing.freeze(ROUND, by="scout")
    ruling.rule(ROUND, item="skip:verify-design", record=PTR, by="planner")
    return where


@pytest.fixture
def planned(repo, tmp_path, capsys, write_config):
    """The needed round of `VERSIONS` versions and the needing round; returns their
    folders, the needing round's first."""
    write_config("")
    other = needed_round(tmp_path, VERSIONS)
    own = needing_round(tmp_path)
    capsys.readouterr()
    return own, other


@pytest.fixture
def reads(monkeypatch):
    """How many times a need read the needed round's log, and how many times anything
    read it, by `log.read_round`."""
    counted = SimpleNamespace(needs=0, all=0)
    real = log.read_round

    def reading(path):
        if Path(path).parent.name == OTHER.split("/")[1]:
            counted.all += 1
        return real(path)

    def need_reading(path):
        if Path(path).parent.name == OTHER.split("/")[1]:
            counted.needs += 1
        return reading(path)

    monkeypatch.setattr(log, "read_round", reading)
    monkeypatch.setattr(needs, "log", SimpleNamespace(read_round=need_reading,
                                                      round_log=log.round_log,
                                                      read=log.read))
    return counted


def at_retro(own: Path, other: Path, *, waited: int) -> None:
    """`waited` events while the needing round's stages waited, then the needed builds
    and every stage of the needing round finished."""
    for n in range(waited):
        append(own, "lock.cleared", {"ref": f"ref-{n}", "holder": "a holder line"})
    for stage_id in ("B1", "B2"):
        append(other, "finish.done", {"stage": stage_id, "tip": BASE})
    for n in range(1, STAGES + 1):
        append(own, "build.commissioned",
               {"stage": f"B{n}", "repo": "proj-a", "branch": f"w{n}", "base": BASE,
                "target": "main", "builder": "coder", "build": f"{n:016x}"})
        append(own, "finish.done", {"stage": f"B{n}", "tip": BASE})


# -- one read per call -------------------------------------------------------------------


def test_next_reads_the_needed_round_once(planned, reads, capsys):
    assert main(["next", ROUND]) == 0
    assert "needs-unfinished" in capsys.readouterr().out
    assert (reads.needs, reads.all) == (1, 1)


def test_next_at_the_retro_reads_the_needed_round_once_through_the_replay(
        planned, reads, capsys):
    own, other = planned
    at_retro(own, other, waited=20)
    reads.needs = reads.all = 0
    assert main(["next", ROUND]) == 0
    assert "retro" in capsys.readouterr().out
    assert (reads.needs, reads.all) == (1, 1)


def test_the_numbers_inside_one_block_read_the_needed_round_once(planned, reads):
    own, _other = planned
    for n in range(3):
        append(own, "lock.cleared", {"ref": f"ref-{n}", "holder": "a holder line"})
    state = states.fold(log.read_round(log.round_log(own)))
    reads.needs = reads.all = 0
    with needs.reading():
        numbers.of(state)
    assert (reads.needs, reads.all) == (1, 1)


def test_queue_work_reads_the_needed_round_once_for_its_needs(planned, reads, tmp_path):
    body = tmp_path / "body.md"
    body.write_text("# The brief\n\nDo it.\n", encoding="utf-8")
    step_workers.mark(ROUND, "retro", queued=True, brief=body, by="planner")
    reads.needs = reads.all = 0
    api.queue_work()
    assert reads.needs == 1


def test_check_due_reads_the_needed_round_once(planned, reads):
    own, _other = planned
    append(own, "build.commissioned",
           {"stage": "B1", "repo": "proj-a", "branch": "w1", "base": BASE,
            "target": "main", "builder": "coder", "build": "0123456789abcdef"})
    reads.needs = reads.all = 0
    assert api.check_due(ROUND, "B1")["due"] is False
    assert reads.needs == 1


def test_a_timer_pass_reads_the_needed_round_once_for_its_needs(planned, reads):
    # A stage nobody has started is not asked, so the pass reads nothing until a
    # build of the needing round is open.
    own, _other = planned
    append(own, "build.commissioned",
           {"stage": "B1", "repo": "proj-a", "branch": "w1", "base": BASE,
            "target": "main", "builder": "coder", "build": "0123456789abcdef"})
    reads.needs = reads.all = 0
    notice_timer.scan(comms=None)
    assert reads.needs == 1


def test_a_page_gather_reads_the_needed_round_once_for_its_needs(planned, reads):
    reads.needs = reads.all = 0
    pagehandlers.Board(clock=lambda: 0.0).current()
    assert reads.needs == 1


# -- the same answer, nothing kept -------------------------------------------------------


def test_a_log_appended_inside_a_block_is_read_again(planned, reads):
    _own, other = planned
    reads.needs = 0
    with needs.reading():
        assert needs.read(f"{OTHER}:B1") == needs.WAITING
        assert needs.read(f"{OTHER}:B1") == needs.WAITING
        append(other, "finish.done", {"stage": "B1", "tip": BASE})
        assert needs.read(f"{OTHER}:B1") == needs.FINISHED
        assert needs.read(f"{OTHER}:B2") == needs.WAITING
    assert reads.needs == 2


def test_two_commands_read_the_log_once_each_and_the_second_sees_the_change(
        planned, reads, capsys):
    _own, other = planned
    assert main(["next", ROUND]) == 0
    first = capsys.readouterr().out
    for stage_id in ("B1", "B2"):
        append(other, "finish.done", {"stage": stage_id, "tip": BASE})
    assert main(["next", ROUND]) == 0
    second = capsys.readouterr().out
    assert reads.needs == 2
    assert "needs-unfinished" in first and "needs-unfinished" not in second


def test_outside_any_block_each_read_reads_the_log(planned, reads):
    for _ in range(3):
        assert needs.read(f"{OTHER}:B1") == needs.WAITING
    assert reads.needs == 3


def test_a_block_resolves_the_needed_project_home_once(planned, monkeypatch):
    real = folders.home
    calls: list[str] = []

    def counting(project, settings=None):
        calls.append(project)
        return real(project, settings)

    monkeypatch.setattr(folders, "home", counting)
    with needs.reading():
        for _ in range(3):
            assert needs.read(f"{OTHER}:B1") == needs.WAITING
        with needs.reading():
            assert needs.read(f"{OTHER}:B2") == needs.WAITING
    assert calls == ["proj-a"]
    with needs.reading():
        assert needs.read(f"{OTHER}:B1") == needs.WAITING
    assert calls == ["proj-a", "proj-a"]
    assert needs.read(f"{OTHER}:B1") == needs.WAITING
    assert calls == ["proj-a", "proj-a", "proj-a"]


def test_a_fold_let_go_leaves_what_a_need_and_a_citation_read(repo, tmp_path,
                                                              monkeypatch):
    """What a citation reads of a round is what its whole fold gives, and stays with the
    need's reading once the fold is let go; the fold itself is read again."""
    where = needed_round(tmp_path, 1)
    append(where, "question.asked", {"id": "Q1", "text": "Which?", "from": "lead",
                                     "blocks": "all", "state": "open",
                                     "options": {"a": "the first", "b": "the second"},
                                     "asked_by": "scout", "asked_at": "2026-01-01T00:00:00Z"})
    append(where, "ruling.recorded", {"id": "C9", "text": "the second", "rules": "Q1",
                                      "chose": "b", "kind": "answer", "record": "comms:1"})
    path = log.round_log(where)
    whole = states.fold(log.read_round(path))
    count = []
    real = log.read_round
    monkeypatch.setattr(log, "read_round", lambda one: count.append(one) or real(one))
    with needs.reading():
        needs.round_state(path)
        needs.let_go(path)
        needs.let_go(path)
        cited = needs.cited(path)
        assert needs._needed(path).status == whole.status
        assert len(count) == 1
        needs.round_state(path)
        assert len(count) == 2
    assert list(cited.rulings) == list(whole.rulings) and cited.rulings
    assert [answering.of(one, cited) for one in cited.rulings] == [
        answering.of(one, whole) for one in whole.rulings]
    assert answering.of(cited.rulings[-1], cited)["line"] == "the second"


def test_what_a_need_and_a_citation_read_stays_in_the_kept_handed_in(planned, reads):
    _own, other = planned
    path, kept = log.round_log(other), needs.Kept()

    def ask() -> str:
        with needs.reading(kept):
            needs.cited(path)
            return needs.read(f"{OTHER}:B1")

    assert ask() == ask() == needs.WAITING
    assert reads.needs == 1
    append(other, "finish.done", {"stage": "B1", "tip": BASE})
    assert ask() == ask() == needs.FINISHED
    assert reads.needs == 2
    kept.keep_only({str(path)})
    assert ask() == needs.FINISHED and reads.needs == 2
    kept.keep_only(set())
    assert not kept.needed and not kept.cited
    assert ask() == needs.FINISHED and reads.needs == 3


def test_a_block_inside_another_shares_the_outer_one_s_reads(planned, reads):
    with needs.reading():
        needs.read(f"{OTHER}:B1")
        with needs.reading():
            needs.read(f"{OTHER}:B2")
        needs.read(f"{OTHER}:B1")
    with needs.reading():
        needs.read(f"{OTHER}:B1")
    assert reads.needs == 2


def test_a_missing_log_reads_waiting_and_is_read_again(planned, reads):
    _own, other = planned
    moved = other.parent / "moved-away"
    other.rename(moved)
    with needs.reading():
        assert needs.read(f"{OTHER}:B1") == needs.WAITING
        moved.rename(other)
        assert needs.read(f"{OTHER}:B1") == needs.WAITING
        assert needs.read(f"{OTHER}:B2") == needs.WAITING
    # The missing log's try, then one read of the log once it is back.
    assert reads.needs == 2


def test_no_reader_writes_into_the_events_a_fold_holds(planned, capsys, monkeypatch):
    own, _other = planned
    design = own / "design.md"
    design.write_text(design.read_text(encoding="utf-8").replace("it lands", "it ships"),
                      encoding="utf-8")
    freezing.freeze(ROUND, by="scout")
    real = log.read_round
    shared: dict[Path, list[dict]] = {}

    def once(path):
        # Every fold of a log in the call holds the same event objects.
        return shared.setdefault(Path(path), real(path))

    monkeypatch.setattr(log, "read_round", once)
    assert main(["next", ROUND]) == 0
    assert main(["show", ROUND]) == 0
    assert main(["show", ROUND, "--json"]) == 0
    capsys.readouterr()
    assert shared
    for path, held in shared.items():
        assert held == real(path)


# -- within a fixed time -----------------------------------------------------------------


def test_next_on_a_big_needed_round_at_the_retro_reads_it_once_in_time(
        repo, tmp_path, capsys, write_config, reads):
    write_config("")
    other = needed_round(tmp_path, 150)
    own = needing_round(tmp_path)
    at_retro(own, other, waited=100)
    capsys.readouterr()
    reads.needs = reads.all = 0
    began = time.monotonic()
    assert main(["next", ROUND]) == 0
    took = time.monotonic() - began
    assert "retro" in capsys.readouterr().out
    assert (reads.needs, reads.all) == (1, 1)
    assert took < 10, f"next took {took:.1f} s"
