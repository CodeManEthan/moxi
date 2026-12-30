"""The placing of a queued build (`build_place.place`), made by the one mark every queued
build goes through (`step_workers.mark`): recorded before the mark, once; a free cloud
place taken by one add to the project's own count, a full count placing here; the week
read before the round's lock; rows a killed command left taken over or swept; and with
`cloud_build.start` empty, every build placed here and nothing else read or made. No
test reads a real account: cloud and usage are stood in for."""

from __future__ import annotations

import json
import subprocess
import sys
import time

import design_kit
import pytest
from test_build_place import Usage, neighbours  # noqa: F401 -- neighbours is a fixture
from test_self_start import (ON, body_file, comms, finished, planned,  # noqa: F401
                             repo, start)

from moxi_rounds import (build_place, cloud_send, commissioning, freezing, log, opening,
                         paths, ruling, step_workers, write)
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
CLOUD_ON = 'cloud_build = { start = "build", at_once = 2 }'
PTR = "comms:1234567"


@pytest.fixture
def rounds(git_repo, tmp_path, capsys, write_config):
    """`proj-a` rooted at the test's git repo, with `ROUND` holding B1, B2 and B3, each
    commissioned to `coder`; `rounds.open(name)` opens another the same way. Returns the
    folders by round."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    round_dirs = {}

    def open_one(name):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="full", lead="lead-a")
        round_dir = tmp_path / "notes" / "rounds" / name.split("/")[1]
        rows = []
        for stage in ("B1", "B2", "B3"):
            rows += ["[[stage]]", f'id = "{stage}"', 'repo = "proj-a"',
                     f'branch = "{name.split("/")[1]}-{stage.lower()}"',
                     'done_when = "tests"', "after = []", 'why = "it lands alone"', ""]
        (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
            "# A design\n\n```toml rounds\n" + "\n".join(rows) + "\n```\n")),
            encoding="utf-8")
        freezing.freeze(name, by="scout")
        ruling.rule(name, item="skip:verify-design", record="comms:1234567", by="planner")
        for stage in ("B1", "B2", "B3"):
            commissioning.commission(name, stage, builder="coder", by="planner")
        round_dirs[name] = round_dir
        capsys.readouterr()
        return round_dir

    round_dirs["open"] = open_one
    open_one(ROUND)
    return round_dirs


def configure(write_config, table: str = CLOUD_ON) -> None:
    write_config(f"[projects.proj-a]\n{table}\n")


def brief(round_dir, stage: str):
    path = round_dir / f"brief-{stage.lower()}-build-1.md"
    path.write_text(f'# Brief\n\nWork.\n\n```toml rounds\nstage = "{stage}"\n```\n',
                    encoding="utf-8")
    return path


def queue(rounds, stage: str, name: str = ROUND) -> None:
    assert main(["mark", name, stage, "--step", "build", "--queued", "--brief",
                 str(brief(rounds[name], stage)), "--as", "lead-a"]) == 0


def records(round_dir, *kinds) -> list[dict]:
    return [one for one in log.read(log.round_log(round_dir)) if one["type"] in kinds]


def placed(round_dir, stage: str) -> list[dict]:
    return [one for one in records(round_dir, build_place.PLACED) if one["stage"] == stage]


def build_place_state(rounds, name: str = ROUND):
    from moxi_rounds import state as states

    return states.fold(log.read_round(log.round_log(rounds[name])))


def row_of(stage: str, name: str = ROUND) -> str:
    return build_place.branch_of({"branch": "claude/cloud-build-{slug}-{stage}"},
                                 name=name, stage=stage)


# -- with start empty, as it ships -----------------------------------------------------------

def test_with_start_empty_a_mark_places_here_once_before_it_and_reads_nothing_more(
        rounds, neighbours, capsys):
    queue(rounds, "B1")
    queue(rounds, "B1")

    kinds = [one["type"] for one in records(rounds[ROUND], build_place.PLACED,
                                            step_workers.EVENT)]
    assert kinds == [build_place.PLACED, step_workers.EVENT, step_workers.EVENT]
    [one] = placed(rounds[ROUND], "B1")
    assert (one["place"], one["line"], one["branch"]) == ("here", 1, None)
    assert one["why"] == ("its project sets no cloud_build.start, so no build goes to the "
                          "cloud by itself")
    assert neighbours["asked"] == [], "neither cloud nor usage is loaded"
    assert not build_place.count("proj-a").file.exists(), "no count file is made"
    assert not (paths.state_dir() / build_place.SESSIONS_DIR).exists()


def test_a_self_start_places_its_build_before_its_mark(planned, comms, tmp_path,  # noqa: F811
                                                       write_config, neighbours):
    own_dir = planned()
    write_config(ON + f"\n[projects.proj-a]\n{CLOUD_ON}\n")
    from moxi_rounds import starting

    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by="lead-1")
    finished(own_dir)

    [done] = start(comms)

    assert done.outcome == starting.QUEUED
    kinds = [one["type"] for one in records(own_dir, build_place.PLACED,
                                            step_workers.EVENT)]
    assert kinds == [build_place.PLACED, step_workers.EVENT]
    [one] = placed(own_dir, "B2")
    assert (one["place"], one["branch"]) == ("cloud", row_of("B2"))
    assert build_place.count("proj-a").going() == (row_of("B2"),)


# -- the count -------------------------------------------------------------------------------

def test_three_builds_marked_in_one_tick_with_two_places_give_two_cloud_and_one_here(
        rounds, neighbours, write_config):
    configure(write_config)

    for stage in ("B1", "B2", "B3"):
        queue(rounds, stage)

    places = [(one["stage"], one["place"]) for one in records(rounds[ROUND],
                                                              build_place.PLACED)]
    assert places == [("B1", "cloud"), ("B2", "cloud"), ("B3", "here")]
    assert placed(rounds[ROUND], "B3")[0]["why"] == build_place.NO_PLACE
    rows = json.loads(build_place.count("proj-a").file.read_text())
    assert set(rows) == {row_of("B1"), row_of("B2")}
    assert all(set(row) == {"added_s", "round", "stage"} for row in rows.values())


def test_a_note_that_the_cloud_takes_nothing_places_here(rounds, neighbours, write_config):
    configure(write_config)
    build_place.count("proj-a").note_nothing_taken("a connector was read", after_s=600,
                                                   wait_s=14400)

    queue(rounds, "B1")

    [one] = placed(rounds[ROUND], "B1")
    assert one["place"] == "here"
    assert one["why"] == (f"{build_place.NO_PLACE}: the cloud takes nothing now (a "
                          "connector was read)")


def test_a_count_that_can_t_be_written_places_here_and_the_mark_goes_on(
        rounds, neighbours, write_config):
    configure(write_config)
    paths.state_dir().mkdir(parents=True, exist_ok=True)
    (paths.state_dir() / build_place.SESSIONS_DIR).write_text("not a folder")

    queue(rounds, "B1")

    [one] = placed(rounds[ROUND], "B1")
    assert one["place"] == "here"
    assert "could not be written" in one["why"]
    assert records(rounds[ROUND], step_workers.EVENT)[-1]["queued"] is True


def test_a_check_s_count_with_rows_from_before_is_unchanged_by_a_build_s_add(
        rounds, neighbours, write_config):
    configure(write_config)
    checks = cloud_send.Sessions("proj-a")
    checks.file.parent.mkdir(parents=True, exist_ok=True)
    before = json.dumps({"check/a": time.time() + 500.0, "check/b": time.time() + 900.0}
                        ).encode()
    checks.file.write_bytes(before)

    queue(rounds, "B1")

    assert placed(rounds[ROUND], "B1")[0]["place"] == "cloud"
    assert checks.file.read_bytes() == before


def test_the_row_of_a_killed_command_is_taken_over_by_the_next_mark_of_its_stage(
        rounds, neighbours, write_config):
    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    places = build_place.count("proj-a")
    assert places.add(row_of("B1"), wait_s=14400, at_once=1,
                      placed={"round": ROUND, "stage": "B1"})

    queue(rounds, "B2")
    queue(rounds, "B1")

    assert placed(rounds[ROUND], "B2")[0]["place"] == "here"
    [one] = placed(rounds[ROUND], "B1")
    assert (one["place"], one["branch"]) == ("cloud", row_of("B1"))
    assert places.going() == (row_of("B1"),)


def test_a_row_never_recorded_is_kept_ten_minutes_and_swept_after(
        rounds, neighbours, write_config, monkeypatch):
    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    now = {"s": time.time()}
    monkeypatch.setattr(cloud_send, "_now", lambda: now["s"])
    places = build_place.count("proj-a")
    assert places.add(row_of("B2"), wait_s=14400, at_once=1,
                      placed={"round": ROUND, "stage": "B2"})

    now["s"] += cloud_send.UNTIMED_SWEEP_S - 1
    queue(rounds, "B1")
    now["s"] += 1
    queue(rounds, "B3")

    assert placed(rounds[ROUND], "B1")[0]["place"] == "here"
    assert placed(rounds[ROUND], "B3")[0]["place"] == "cloud"
    assert places.going() == (row_of("B3"),)


def test_a_row_whose_stage_still_holds_its_place_is_not_swept(
        rounds, neighbours, write_config, monkeypatch):
    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    now = {"s": time.time()}
    monkeypatch.setattr(cloud_send, "_now", lambda: now["s"])
    queue(rounds, "B1")

    now["s"] += 2 * cloud_send.UNTIMED_SWEEP_S
    queue(rounds, "B2")

    assert [one["place"] for one in records(rounds[ROUND], build_place.PLACED)] == [
        "cloud", "here"]
    assert build_place.count("proj-a").going() == (row_of("B1"),)


# -- the week and the lock -------------------------------------------------------------------

def test_the_week_is_read_once_with_usage_s_pull_on_and_no_lock_held(
        rounds, neighbours, write_config):
    configure(write_config, 'cloud_build = { start = "build", week_stop = 75, '
                            'account = "backup" }')
    usage = neighbours["usage"].api
    real = usage.room
    got_through = []

    def room(*args, **options):
        # Another writer of the same round, while the reading takes long.
        step_workers.mark(ROUND, "build", stage="B2", worker="coder-2", by="other",
                          wait_s=1.0)
        got_through.append(True)
        return real(*args, **options)

    usage.room = room
    queue(rounds, "B1")

    assert got_through == [True]
    assert usage.pulls == [True]
    [one] = placed(rounds[ROUND], "B1")
    assert one["place"] == "cloud"
    assert one["week"] == "the week of backup reads 40% under cloud_build.week_stop (75%)"


def test_at_the_week_s_stop_a_build_is_placed_here_and_takes_no_place(
        rounds, neighbours, write_config):
    configure(write_config, 'cloud_build = { start = "build", week_stop = 75, '
                            'account = "backup" }')
    neighbours["usage"].api = Usage(has_room=False, reason="at-mark", used_percent=80.0)

    queue(rounds, "B1")

    [one] = placed(rounds[ROUND], "B1")
    assert one["place"] == "here"
    assert one["why"] == "the week of backup reads 80% at or past cloud_build.week_stop (75%)"
    assert not build_place.count("proj-a").file.exists()


def test_a_fit_that_changed_under_the_lock_counts(rounds, neighbours, write_config,
                                                  monkeypatch):
    configure(write_config)
    real = build_place.fit_of
    calls = []

    def fit_of(table, stage, **options):
        calls.append(stage.id)
        if len(calls) > 1:
            return build_place.Fit(fits=False, line=3, why="it came to touch a kept word")
        return real(table, stage, **options)

    monkeypatch.setattr(build_place, "fit_of", fit_of)
    queue(rounds, "B1")

    [one] = placed(rounds[ROUND], "B1")
    assert (one["place"], one["line"], one["why"]) == ("here", 3,
                                                       "it came to touch a kept word")
    assert not build_place.count("proj-a").file.exists()


# -- two rounds at the same moment ---------------------------------------------------------

CHILD = """
import sys, time
from pathlib import Path
from types import SimpleNamespace
from moxi_rounds import build_place
from moxi_rounds.cli import main

shared, name, brief = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
load = build_place.modules.load
build_place.modules.load = lambda one, *, interface=None: (
    SimpleNamespace(ok=True, api=SimpleNamespace(), state="present", reason="")
    if one == "cloud" else load(one, interface=interface))
(shared / ("ready-" + name.replace("/", "-"))).write_text("")
while not (shared / "go").exists():
    time.sleep(0.005)
sys.exit(main(["mark", name, "B1", "--step", "build", "--queued", "--brief", brief,
               "--as", "lead-a"]))
"""


def test_two_rounds_placing_at_the_same_moment_with_one_place_left_get_one_each(
        rounds, write_config, tmp_path):
    configure(write_config, 'cloud_build = { start = "build", at_once = 2 }')
    rounds["open"](OTHER)
    build_place.count("proj-a").add("claude/cloud-build-elsewhere-b9", wait_s=14400,
                                    at_once=2)
    shared = tmp_path / "shared"
    shared.mkdir()
    (tmp_path / "child.py").write_text(CHILD)
    running = [subprocess.Popen([sys.executable, str(tmp_path / "child.py"), str(shared),
                                 name, str(brief(rounds[name], "B1"))],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
               for name in (ROUND, OTHER)]
    try:
        deadline = time.monotonic() + 60
        while len(list(shared.glob("ready-*"))) < 2:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        (shared / "go").write_text("")
        outs = [one.communicate(timeout=60)[0].decode() for one in running]
    finally:
        for one in running:
            if one.poll() is None:
                one.kill()
                one.wait()
    assert [one.returncode for one in running] == [0, 0], outs
    got = sorted(placed(rounds[name], "B1")[0]["place"] for name in (ROUND, OTHER))
    assert got == ["cloud", "here"]
    assert len(build_place.count("proj-a").going()) == 2


# -- moving a placing, and giving its place back --------------------------------------------

def test_here_and_cloud_are_refused_under_a_queued_mark_and_taken_after_it_is_off(
        rounds, neighbours, write_config, capsys):
    configure(write_config)
    queue(rounds, "B1")
    capsys.readouterr()

    for flag in ("--here", "--cloud"):
        assert main(["place", ROUND, "B1", flag, "--record", PTR]) == 3
        said = capsys.readouterr().err
        assert "marked for the queue" in said
        assert f"--step build --worker NAME, then place {ROUND} B1 {flag}" in said
    assert len(placed(rounds[ROUND], "B1")) == 1

    assert main(["mark", ROUND, "B1", "--step", "build", "--worker", "coder"]) == 0
    assert build_place.count("proj-a").going() == (), "the mark taken off drops the row"
    assert main(["place", ROUND, "B1", "--here", "--record", PTR]) == 0
    assert capsys.readouterr().out.splitlines()[-2:] == [
        f"{ROUND} B1: placed here, on this computer", f"why: {build_place.MARKED_HERE}"]
    last = placed(rounds[ROUND], "B1")[-1]
    assert (last["place"], last["line"], last["here_marked"], last["record"]) == (
        "here", 5, True, PTR)

    queue(rounds, "B1")
    assert len(placed(rounds[ROUND], "B1")) == 2, "the mark keeps the placing by hand"


def test_taking_the_mark_off_keeps_a_later_queued_mark_s_place(
        rounds, neighbours, write_config, monkeypatch):
    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    queue(rounds, "B1")
    record = write.record

    def requeue_after_write(*args, **kwargs):
        written = record(*args, **kwargs)
        # The mark is off and the round lock is free. Run the next mark before the
        # caller of record can do any work after the write.
        monkeypatch.setattr(write, "record", record)
        queue(rounds, "B1")
        return written

    monkeypatch.setattr(write, "record", requeue_after_write)
    assert main(["mark", ROUND, "B1", "--step", "build", "--worker", "coder"]) == 0

    standing = build_place.placed_of(build_place_state(rounds), "B1")
    assert standing is not None and standing["place"] == "cloud"
    assert len(placed(rounds[ROUND], "B1")) == 2
    queue(rounds, "B2")
    assert placed(rounds[ROUND], "B2")[0]["why"] == build_place.NO_PLACE
    assert build_place.count("proj-a").going() == (row_of("B1"),)


def test_place_is_refused_while_a_claim_holds_the_build(rounds, neighbours, write_config,
                                                        capsys):
    configure(write_config)
    assert main(["claim", ROUND, "B1", "--as", "coder", "--no-session"]) == 0
    capsys.readouterr()

    assert main(["place", ROUND, "B1", "--cloud", "--record", PTR]) == 3
    assert "claimed B1's build" in capsys.readouterr().err
    assert placed(rounds[ROUND], "B1") == []


def test_place_with_a_flag_needs_a_record(rounds, capsys):
    assert main(["place", ROUND, "B1", "--here"]) == 2
    assert "--here needs --record PTR" in capsys.readouterr().err


def test_cloud_takes_the_mark_to_build_here_off(rounds, neighbours, write_config, capsys):
    configure(write_config)
    assert main(["place", ROUND, "B1", "--here", "--record", PTR]) == 0
    queue(rounds, "B2")
    assert build_place.marked_here(build_place_state(rounds), "B1")

    assert main(["place", ROUND, "B1", "--cloud", "--record", PTR]) == 0
    assert "placed in a cloud session" in capsys.readouterr().out

    last = placed(rounds[ROUND], "B1")[-1]
    assert (last["place"], last["here_marked"], last["branch"]) == ("cloud", False,
                                                                    row_of("B1"))
    assert not build_place.marked_here(build_place_state(rounds), "B1")
    queue(rounds, "B1")
    assert len(placed(rounds[ROUND], "B1")) == 2, "the mark keeps the placing it finds"
    assert set(build_place.count("proj-a").going()) == {row_of("B1"), row_of("B2")}


def test_a_dropped_build_gives_its_place_back(rounds, neighbours, write_config, capsys):
    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    queue(rounds, "B1")
    assert build_place.count("proj-a").going() == (row_of("B1"),)

    assert main(["drop", ROUND, "B1", "--by", "lead", "--record", PTR, "--as",
                 "lead-a"]) == 0

    assert build_place.count("proj-a").going() == ()
    queue(rounds, "B2")
    assert placed(rounds[ROUND], "B2")[0]["place"] == "cloud"


def test_a_row_whose_stage_was_dropped_is_swept_at_the_next_placing(
        rounds, neighbours, write_config, monkeypatch):
    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    now = {"s": time.time()}
    monkeypatch.setattr(cloud_send, "_now", lambda: now["s"])
    queue(rounds, "B1")
    monkeypatch.setattr(build_place, "let_go", lambda *_args, **_options: None)
    assert main(["drop", ROUND, "B1", "--by", "lead", "--record", PTR, "--as",
                 "lead-a"]) == 0
    assert build_place.count("proj-a").going() == (row_of("B1"),)

    now["s"] += cloud_send.UNTIMED_SWEEP_S
    queue(rounds, "B2")

    assert placed(rounds[ROUND], "B2")[0]["place"] == "cloud"
    assert build_place.count("proj-a").going() == (row_of("B2"),)


# -- what is read of a placing -------------------------------------------------------------

def test_queue_work_writes_nothing_and_gives_the_command_for_a_cloud_placing(
        rounds, neighbours, write_config, tmp_path):
    from moxi_rounds import api
    from test_step_launch import snapshot

    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    queue(rounds, "B1")
    queue(rounds, "B2")
    before = snapshot(tmp_path)

    work = {one["stage"]: one for one in api.queue_work() if one["step"] == "build"}

    assert snapshot(tmp_path) == before
    assert work["B1"]["place"] == "cloud"
    assert work["B1"]["command"] == ["moxi", "rounds", "build", ROUND, "B1", "--cloud",
                                     "--wait"]
    assert "place" not in work["B2"] and "command" not in work["B2"], (
        "a build placed here is given as before")


def test_show_and_the_board_name_the_place_and_the_reason(rounds, neighbours, write_config,
                                                          capsys):
    from moxi_rounds import board

    configure(write_config, 'cloud_build = { start = "build", at_once = 1 }')
    queue(rounds, "B1")
    queue(rounds, "B2")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    text = capsys.readouterr().out
    assert "    placed in a cloud session: it fits a cloud session" in text
    assert f"    placed here, on this computer: {build_place.NO_PLACE}" in text
    assert main(["show", ROUND, "--json"]) == 0
    shown = {one["stage"]: one for one in json.loads(capsys.readouterr().out)["builds"]}
    assert (shown["B1"]["placed"]["place"], shown["B1"]["placed"]["branch"]) == (
        "cloud", row_of("B1"))
    assert shown["B3"]["placed"] is None

    from moxi_rounds import settings, showing

    made = board.part(showing.show(ROUND, refresh=False), {},
                      models=settings.load()["models"])
    facts = {one["key"]: one["value"]
             for one in board.record(made, "build", "B2", board.Items())["facts"]}
    assert facts["placed"] == f"here: {build_place.NO_PLACE}"
