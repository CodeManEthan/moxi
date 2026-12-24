"""What a session works on, as the board's `work` gives it, gathered by rounds' page from
rounds written through rounds' own write path: a session's claim on an open build, and a
lead's open rounds.

In the project `wren`, whose own lead is `pat`:

- `alpha`, led by `ann`: B1 claimed by session S1, which claims `beta`'s B1 later; B2
  claimed by S2 through a subagent; B3 claimed by S3 and landed; B4 claimed by S6's main
  loop.
- `beta`, led by `ann`: B1 claimed by S1, by a harness that found no session, and by S4
  and then S5 in one role, so S4's record ended.
- `gamma` and `delta`, led by `gus`, with no build.
- `epsilon`, with no lead of its own, so `pat` leads it: B1, unclaimed. `zeta`, the same,
  with no build.
- `eta`, led by `ivy`: B1 commissioned a day ago and claimed then by S7, quiet since.
- `theta`, led by `ivy`: B1 claimed by S8, and an event of B1 whose time does not read.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from moxi_rounds import board, build_count, builds, ci_times, leads, log, opening

ph = pytest.importorskip("moxi_rounds.pagehandlers")

PROJECT = "wren"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Each test gathers on a board of its own."""
    monkeypatch.setattr(ph, "BOARD", ph.Board())
    monkeypatch.setattr(ph, "_logged", set())


def ago(hours: float) -> str:
    return ci_times.iso(datetime.now(timezone.utc) - timedelta(hours=hours))


def add(rounds_dir: Path, slug: str, event_type: str, hours: float, **fields) -> None:
    log.append(log.round_log(rounds_dir / slug), event_type, fields, by="lead", at=ago(hours))


def commission(rounds_dir: Path, slug: str, stage: str, build: str, hours: float) -> None:
    add(rounds_dir, slug, "build.commissioned", hours, stage=stage, repo=PROJECT,
        branch=f"{slug}-{stage.lower()}", base="0" * 40, target="main", builder="builder-1",
        build=build, worktree=f"/w/{slug}-{stage}")


def claim(rounds_dir: Path, slug: str, stage: str, build: str, hours: float, *,
          session: str | None, role: str = "builder", act: str | None = None,
          harness: str = "claude") -> None:
    fields = {"stage": stage, "build": build, "role": role, "harness": harness,
              "act": act or f"act-{slug}-{stage}-{role}-{session}"}
    if session is not None:
        fields["session"] = session
    add(rounds_dir, slug, "build.claimed", hours, **fields)


def open_round(slug: str, lead: str | None = None) -> None:
    opening.open_round(f"{PROJECT}/{slug}", description=f"the {slug} round", by="planner")
    if lead is not None:
        leads.mark(f"{PROJECT}/{slug}", lead, by="planner")


@pytest.fixture
def wren(add_project, tmp_path) -> Path:
    from moxi import cli

    add_project(PROJECT, tmp_path / "notes")
    assert cli.main(["projects", "set", PROJECT, "--lead", "pat"]) == 0
    rounds_dir = tmp_path / "notes" / "rounds"
    for slug, lead in (("alpha", "ann"), ("beta", "ann"), ("gamma", "gus"), ("delta", "gus"),
                       ("epsilon", None), ("zeta", None), ("eta", "ivy"), ("theta", "ivy")):
        open_round(slug, lead)
    for stage in ("B1", "B2", "B3", "B4"):
        commission(rounds_dir, "alpha", stage, f"alpha-{stage}", 3)
    claim(rounds_dir, "alpha", "B1", "alpha-B1", 2, session="S1")
    claim(rounds_dir, "alpha", "B2", "alpha-B2", 2, session="S2", act="act-2")
    add(rounds_dir, "alpha", "act.agent", 2, act="act-2", agent="helper")
    claim(rounds_dir, "alpha", "B3", "alpha-B3", 2, session="S3")
    add(rounds_dir, "alpha", "finish.done", 1.5, stage="B3", tip="1" * 40)
    claim(rounds_dir, "alpha", "B4", "alpha-B4", 2, session="S6", act="act-6")
    add(rounds_dir, "alpha", "act.agent", 2, act="act-6", agent=None)
    commission(rounds_dir, "beta", "B1", "beta-B1", 3)
    claim(rounds_dir, "beta", "B1", "beta-B1", 1, session="S1")
    claim(rounds_dir, "beta", "B1", "beta-B1", 1, session=None, role="checker",
          harness="codex")
    claim(rounds_dir, "beta", "B1", "beta-B1", 2, session="S4", role="reviewer")
    claim(rounds_dir, "beta", "B1", "beta-B1", 1.5, session="S5", role="reviewer")
    commission(rounds_dir, "epsilon", "B1", "epsilon-B1", 1)
    commission(rounds_dir, "eta", "B1", "eta-B1", 24)
    claim(rounds_dir, "eta", "B1", "eta-B1", 24, session="S7")
    commission(rounds_dir, "theta", "B1", "theta-B1", 3)
    claim(rounds_dir, "theta", "B1", "theta-B1", 2, session="S8")
    log.append(log.round_log(rounds_dir / "theta"), "verdict.recorded",
               {"kind": "build", "stage": "B1", "verdict": "publishable"}, by="critic",
               at="not a time")
    return rounds_dir


def column(name: str, stage: str) -> str:
    """The step the round's open build of `stage` is on, as the page's strip has it."""
    part = ph.BOARD.parts[name].part
    return board.build_on(part, builds.current(part.state, stage))["step"]


def test_each_session_shows_the_open_build_it_holds_and_each_lead_its_rounds(wren):
    value = ph.BOARD.current()
    assert value["state"] == "up"
    name = lambda slug: f"{PROJECT}/{slug}"  # noqa: E731
    assert value["work"] == [
        # S1 claimed beta's B1 after alpha's: the newest shows.
        {"key": "claude/S1", "text": "beta B1 · building", "round": name("beta"),
         "column": column(name("beta"), "B1"), "stage": "B1"},
        {"key": "claude/S5", "text": "beta B1 · building", "round": name("beta"),
         "column": column(name("beta"), "B1"), "stage": "B1"},
        # Its main loop's claim, the agent known to be none.
        {"key": "claude/S6", "text": "alpha B4 · building", "round": name("alpha"),
         "column": column(name("alpha"), "B4"), "stage": "B4"},
        {"key": "claude/S7", "text": "eta B1 · quiet", "round": name("eta"),
         "column": column(name("eta"), "B1"), "stage": "B1"},
        # Of ann's two rounds, every build that hasn't ended: alpha's B1, B2, B4 and
        # beta's B1.
        {"key": "@ann", "text": "2 rounds · 4 builds", "round": None, "column": None,
         "stage": None},
        {"key": "@gus", "text": "2 rounds", "round": None, "column": None, "stage": None},
        # eta's one build is quiet, and theta can't be read.
        {"key": "@ivy", "text": "eta", "round": name("eta"), "column": None, "stage": None},
        # The project's lead, of its rounds with a build: epsilon, not zeta.
        {"key": "@pat", "text": "epsilon · 1 build", "round": name("epsilon"), "column": None,
         "stage": None},
    ]
    keys = [one["key"] for one in value["work"]]
    # A subagent's claim, a landed build's, one with no session, one whose record
    # ended and one of a round that can't be read are no session's work.
    for gone in ("claude/S2", "claude/S3", "claude/S4", "claude/S8"):
        assert gone not in keys
    assert not any(key.startswith("codex/") for key in keys)
    # theta's history can't be gone over, and the gather went on: its round is on the
    # board.
    assert ph.BOARD.parts[name("theta")].work is None
    assert name("theta") in {one["name"] for one in value["rounds"]}


def test_a_lead_of_one_round_with_one_build_says_it_in_the_singular(wren):
    leads.mark(f"{PROJECT}/zeta", "zed", by="planner")
    commission(wren, "zeta", "B1", "zeta-B1", 1)
    work = {one["key"]: one for one in ph.BOARD.current()["work"]}
    assert work["@zed"] == {"key": "@zed", "text": "zeta · 1 build", "round": f"{PROJECT}/zeta",
                            "column": None, "stage": None}
    assert work["@pat"]["text"] == "epsilon · 1 build"


def test_a_round_s_history_is_gone_over_again_only_when_its_part_is_made_again(
        wren, monkeypatch):
    read: list[str] = []
    real = build_count.builds_of

    def counting(name, events, **kwargs):
        read.append(name)
        return real(name, events, **kwargs)

    monkeypatch.setattr(build_count, "builds_of", counting)
    ph.BOARD.current()
    assert sorted(read) == sorted(f"{PROJECT}/{slug}" for slug in (
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"))
    read.clear()
    add(wren, "gamma", "lead.changed", 0, lead="gwen")
    work = {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}
    assert read == [f"{PROJECT}/gamma"]
    assert (work["@gwen"], work["@gus"]) == ("gamma", "delta")


def test_a_build_that_turns_quiet_says_so_at_the_next_gather(wren, monkeypatch):
    first = {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}
    assert first["claude/S6"] == "alpha B4 · building"
    later = datetime.now(timezone.utc) + timedelta(hours=build_count.QUIET_HOURS)
    monkeypatch.setattr(ph.log, "stamp", lambda *_args: ci_times.iso(later))
    ph.BOARD.git_at = None
    work = {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}
    assert work["claude/S6"] == "alpha B4 · quiet"
    # With no build that is not quiet, every round a name leads counts.
    assert (work["@ann"], work["@pat"]) == ("2 rounds", "2 rounds")
