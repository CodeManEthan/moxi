"""`queue first`, the pick order and positions printed by `queue list` and `queue show`."""

from __future__ import annotations

import json

import pytest
from moxi import exit as codes

from moxi_launcher import cli, presets, queue, queue_store, store


@pytest.fixture(autouse=True)
def no_comms(monkeypatch):
    """comms is not installed in these command-line tests."""
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)


@pytest.fixture(autouse=True)
def entry():
    """The presets hold an entry in rotation, so a job can run."""
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[rotation.claude]\nharness = "claude"\n')


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def run(*argv: str) -> int:
    return cli.main(["queue", *argv])


def jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return queue_store.jobs(conn)
    finally:
        conn.close()


def added(capsys, *argv: str) -> dict:
    assert run("add", *argv, "--json") == codes.OK
    return json.loads(capsys.readouterr().out)["job"]


def refused(capsys, *argv: str, code: str, exit_code: int = codes.REFUSED) -> str:
    before = len(jobs())
    assert run(*argv) == exit_code
    err = capsys.readouterr().err
    assert f"[{code}]" in err
    assert len(jobs()) == before
    return err


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def set_state(job_id: str, state: str, *, reason: str | None = None) -> queue_store.Job:
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        return queue_store.update(conn, job.seq, state=state, reason=reason)
    finally:
        conn.close()


def setup_jobs(brief, capsys) -> None:
    for job_id in ("cont-1", "a", "fix-typo-1", "b", "flake-hunt-1", "docs-pass-1"):
        added(capsys, "--brief-file", str(brief), "--id", job_id)
    set_state("cont-1", "continuing")
    assert run("hold", "docs-pass-1") == codes.OK
    capsys.readouterr()


def moved_example(capsys) -> None:
    assert run("first", "flake-hunt-1", "fix-typo-1", "docs-pass-1") == codes.OK
    capsys.readouterr()


def waiting_lines(output: str) -> list[str]:
    return output.split("waiting:\n", 1)[1].split("\nended:", 1)[0].splitlines()


def test_queue_first_prints_each_jobs_position_and_clear_puts_one_back(
        brief, capsys):
    setup_jobs(brief, capsys)
    assert run("first", "flake-hunt-1", "fix-typo-1", "docs-pass-1") == codes.OK
    assert capsys.readouterr().out == (
        "moved first: flake-hunt-1 (position 2 of 5), "
        "fix-typo-1 (position 3 of 5), docs-pass-1 (held, no position)\n")
    assert run("first", "--clear", "fix-typo-1") == codes.OK
    assert capsys.readouterr().out == (
        "fix-typo-1 back in added order (position 4 of 5)\n")
    assert run("first", "flake-hunt-1", "fix-typo-1", "--json") == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert data["outcome"] == "moved-first"
    assert all({"first_rank", "position", "walked", "changed"} <= item.keys()
               for item in data["jobs"])
    conn = store.connect()
    try:
        b = queue_store.find(conn, "b")
        before = len(queue_store.events(conn, b.seq))
    finally:
        conn.close()
    assert run("first", "--clear", "b") == codes.OK
    assert capsys.readouterr().out == "b was not moved first: left in added order\n"
    conn = store.connect()
    try:
        b = queue_store.find(conn, "b")
        assert len(queue_store.events(conn, b.seq)) == before
    finally:
        conn.close()


def test_queue_list_prints_the_walk_with_positions_and_held_jobs_in_their_group(
        brief, capsys):
    setup_jobs(brief, capsys)
    moved_example(capsys)
    assert run("list") == codes.OK
    assert waiting_lines(capsys.readouterr().out) == [
        "  cont-1  continuing, position 1 of 5, work build, any harness, project (none)",
        "  flake-hunt-1  waiting, first, position 2 of 5, work build, any harness, "
        "project (none)",
        "  fix-typo-1  waiting, first, position 3 of 5, work build, any harness, "
        "project (none)",
        "  docs-pass-1  held, first, no position, work build, any harness, project (none): "
        "held by hand",
        "  a  waiting, position 4 of 5, work build, any harness, project (none)",
        "  b  waiting, position 5 of 5, work build, any harness, project (none)",
    ]
    assert run("release", "docs-pass-1") == codes.OK
    capsys.readouterr()
    assert run("list") == codes.OK
    released = waiting_lines(capsys.readouterr().out)
    assert any("docs-pass-1  waiting, first, position 4 of 6" in line for line in released)
    assert any("a  waiting, position 5 of 6" in line for line in released)
    assert run("hold", "cont-1") == codes.OK
    capsys.readouterr()
    assert run("list", "--json") == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert data["walked"] == 5
    assert data["waiting"][0]["job_id"] == "cont-1"
    assert data["waiting"][0]["state"] == "held"
    assert data["waiting"][0]["position"] is None
    assert data["waiting"][1]["job_id"] == "flake-hunt-1"
    assert data["waiting"][1]["position"] == 1
    moved = [item for item in data["waiting"] if item["moved_first"]]
    assert all("first_rank" in item["settings"] for item in moved)
    set_state("b", "running")
    assert run("list", "--json") == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert any(item["job_id"] == "b" for item in data["running"])
    assert all(item["job_id"] != "b" for item in data["waiting"])


def test_queue_show_prints_a_jobs_position_and_whether_it_was_moved(brief, capsys):
    setup_jobs(brief, capsys)
    moved_example(capsys)
    added(capsys, "--brief-file", str(brief), "--id", "r")
    set_state("r", "running")
    for job_id, words in (
        ("flake-hunt-1", "  order: position 2 of 5, moved first (1st)"),
        ("a", "  order: position 4 of 5, added order"),
        ("docs-pass-1", "  order: held, no position, moved first (3rd)"),
    ):
        assert run("show", job_id) == codes.OK
        out = capsys.readouterr().out
        assert words in out
        assert "settings:" not in out or "first_rank" not in next(
            line for line in out.splitlines() if "settings:" in line)
    assert run("show", "r") == codes.OK
    assert "  order:" not in capsys.readouterr().out
    assert run("show", "flake-hunt-1", "--json") == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert (data["position"], data["walked"], data["moved_first"]) == (2, 5, True)


def test_queue_first_refusals_name_the_state_and_write_nothing(brief, capsys):
    for job_id in ("a", "r", "e"):
        added(capsys, "--brief-file", str(brief), "--id", job_id)
    set_state("r", "running")
    assert run("remove", "e") == codes.OK
    capsys.readouterr()
    refused(capsys, "first", "a", "a", code="named-twice", exit_code=codes.USAGE)
    refused(capsys, "first", "a", "nope", code="no-job")
    assert "running" in refused(capsys, "first", "a", "r", code="not-waiting")
    refused(capsys, "first", "a", "e", code="ended")
    refused(capsys, "first", "--clear", "e", code="ended")
    a = find("a")
    assert a.first_rank is None
    conn = store.connect()
    try:
        assert not any(event.kind == "moved-first"
                       for event in queue_store.events(conn, a.seq))
    finally:
        conn.close()


def test_again_of_a_moved_job_adds_one_in_added_order(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "t")
    assert run("first", "t") == codes.OK
    capsys.readouterr()
    assert run("remove", "t") == codes.OK
    capsys.readouterr()
    copied = added(capsys, "--again", "t")
    assert "first_rank" not in copied["settings"]
    assert "first_rank" in queue.NOT_COPIED


def test_an_urgent_job_walks_ahead_of_the_rest_and_ranks_order_each_group(brief, capsys):
    setup_jobs(brief, capsys)
    moved_example(capsys)
    added(capsys, "--brief-file", str(brief), "--id", "late-fix", "--urgent")
    added(capsys, "--brief-file", str(brief), "--id", "later-fix", "--urgent")
    assert run("first", "later-fix") == codes.OK
    capsys.readouterr()
    assert run("list") == codes.OK
    waiting = [line.split()[0] for line in waiting_lines(capsys.readouterr().out)]
    assert waiting == ["cont-1", "later-fix", "late-fix", "flake-hunt-1", "fix-typo-1",
                       "docs-pass-1", "a", "b"]
    assert run("list") == codes.OK
    assert "  late-fix  waiting, urgent, position 3 of" in capsys.readouterr().out
    assert run("show", "late-fix") == codes.OK
    assert "  order: position 3 of 7, urgent, added order" in capsys.readouterr().out


def test_an_again_copy_of_an_urgent_job_is_urgent(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "plain")
    first = added(capsys, "--brief-file", str(brief), "--id", "fix-1", "--urgent")
    assert first["settings"]["urgent"] is True
    set_state("fix-1", "done")
    copy = added(capsys, "--again", "fix-1", "--id", "fix-2")
    assert copy["settings"]["urgent"] is True
    assert [job.job_id for job in queue_store.walk_order(jobs())] == ["fix-2", "plain"]
    assert run("add", "--brief-file", str(brief), "--id", "fix-3", "--urgent") == codes.OK
    assert "urgent); 1 ahead of it" in capsys.readouterr().out
