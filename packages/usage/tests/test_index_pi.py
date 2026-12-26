"""Pi in the token index: its lane's files are read and reused, a fork's copied requests
count once, the claim's order on a fork, and the archive ranks Pi's lane moved one on,
which keep every claim. After every pass a test makes, the stored claims agree with the
`claimed` view."""

import shutil
from pathlib import Path

import pytest
from moxi_dev.testing import toml_string

from moxi_sessions import api as sessions
from moxi_usage import api, index, reports, store

from conftest import stored, write_config

ClaudeTranscript = sessions.testing.ClaudeTranscript
PiSession = sessions.testing.PiSession
pi_usage = sessions.testing.pi_usage
research_pair = sessions.testing.research_pair
usage = sessions.testing.usage

NOW = 1796900000.0
SESSION_A = "0190b000-0000-7000-8000-0000000000a1"
PARENT_COST = sessions.testing.pi.PARENT_COST
FORK_OWN_COST = sessions.testing.pi.FORK_OWN_COST


class Readings:
    """Stands for the readings store: Pi gives no limits records."""

    def add_codex(self, records, *, now, env=None, source_root=None,
                  usage_account_id=None):
        return len(list(records))

    def prune(self, *, now, env=None):
        return 0


@pytest.fixture
def pi_root():
    return Path(sessions.root("pi"))


def run(**kw):
    kw.setdefault("projects", None)
    kw.setdefault("now", NOW)
    kw.setdefault("workers", 1)
    result = index.pass_(readings=Readings(), **kw)
    conn = store.connect()
    try:
        assert store.check(conn) == []
    finally:
        conn.close()
    return result


def rows(sql, *args):
    conn = store.connect()
    try:
        return [dict(row) for row in conn.execute(sql, args)]
    finally:
        conn.close()


def files(lane=None):
    if lane is None:
        return rows("SELECT * FROM files ORDER BY lane, path, part")
    return rows("SELECT * FROM files WHERE lane = ? ORDER BY path, part", lane)


def requests():
    return rows("SELECT f.lane, f.path, f.session_id, r.key, r.seq, r.model, r.provider, "
                "r.output, r.harness_cost, r.carried, r.won FROM requests r "
                "JOIN files f ON f.id = r.file_id ORDER BY f.path, r.seq")


def won():
    return [row for row in requests() if row["won"]]


# --- the pi lane ------------------------------------------------------------------------

def test_a_pi_lanes_files_are_indexed_and_reused(pi_root):
    session = PiSession(pi_root)
    session.user("go")
    session.assistant("one", usage=pi_usage(output=11), response_id="msg_one")
    session.user("more")
    session.assistant("two", usage=pi_usage(output=22), response_id="msg_two")
    session.write()

    result = run()
    assert result.lanes["pi"]["state"] == "online" and result.lanes["pi"]["rank"] == 6
    assert (result.read, result.reused) == (1, 0)
    [row] = files("pi")
    assert (row["harness"], row["rank"], row["kind"], row["session_id"], row["path"]) == (
        "pi", 6, "main", session.session_id, stored(session.path))
    assert row["parent_session"] is None and row["cwd"] == session.cwd
    # the model is kept as Pi names it, provider and id apart
    assert [(r["output"], r["model"], r["provider"], r["carried"], r["won"])
            for r in requests()] == [(11, "claude-haiku-5-5", "anthropic", 0, 1),
                                     (22, "claude-haiku-5-5", "anthropic", 0, 1)]

    result = run()
    assert (result.read, result.reused) == (0, 1)

    session.user("again")
    session.assistant("three", usage=pi_usage(output=33), response_id="msg_three")
    session.write()
    result = run()
    assert (result.read, result.reused) == (1, 0)
    assert sorted(r["output"] for r in won()) == [11, 22, 33]


def test_a_pi_fork_counts_its_parents_requests_once(pi_root):
    parent, child = research_pair(pi_root)
    run()
    by_path = {}
    for row in requests():
        by_path.setdefault(row["path"], []).append(row)
    copied = by_path[stored(child.path)]
    original = by_path[stored(parent.path)]
    # the fork's file holds the parent's two requests, carried, then its own
    assert [r["carried"] for r in original] == [0, 0]
    assert [r["carried"] for r in copied] == [1, 1, 0]
    assert [r["key"] for r in copied[:2]] == [r["key"] for r in original]
    # each request is counted once: the parent's spend and the fork's own, no more
    assert len(won()) == 3
    assert sum(r["harness_cost"] for r in won()) == pytest.approx(PARENT_COST + FORK_OWN_COST)
    assert sum(r["output"] for r in won()) == 92 + 5 + 5

    # a second pass reuses both files and counts the same
    result = run()
    assert (result.read, result.reused) == (0, 2)
    assert sum(r["harness_cost"] for r in won()) == pytest.approx(PARENT_COST + FORK_OWN_COST)


def test_the_claim_on_a_pi_fork_and_what_its_lookups_find(pi_root):
    """The claim's order is unchanged for Pi: the earliest first request, then the larger
    file. A fork shares its parent's first request time and its file is larger, so the
    parent's requests are claimed under the fork's file, carried; the total still counts
    each once. The fork's file names its parent's session, so the index files it under
    the parent's session as a child, as it does a Codex fork, and a lookup of the fork's
    own id finds no session. The parent's context reads its main file's newest claimed
    request, and the fork holds them all, so it finds none either."""
    parent, child = research_pair(pi_root)
    run()
    by_file = {row["session_id"]: row for row in files("pi")}
    assert set(by_file) == {"parent1", "fork1"}
    assert by_file["fork1"]["first_ts"] == by_file["parent1"]["first_ts"]
    assert by_file["fork1"]["size"] > by_file["parent1"]["size"]
    assert by_file["fork1"]["parent_session"] == "parent1"
    assert by_file["parent1"]["parent_session"] is None
    assert [(r["session_id"], r["carried"]) for r in won()] == [
        ("fork1", 1), ("fork1", 1), ("fork1", 0)]

    conn = store.connect()
    try:
        assert reports.session_context(conn, "pi", "fork1") is None
        assert reports.session_context(conn, "pi", "parent1") is None
    finally:
        conn.close()
    assert reports.session_origins([("pi", "fork1"), ("pi", "parent1")]) == {
        ("pi", "fork1"): None,
        ("pi", "parent1"): {"harness": "pi", "cwd": parent.cwd,
                            "first_ts": by_file["parent1"]["first_ts"]}}
    found = api.report("sessions", harness="pi", fresh=False)
    [row] = found.rows
    assert (row["session_id"], row["requests"], row["output"]) == ("parent1", 3, 102)
    assert row["subagent_cost"] == row["cost"] == pytest.approx(PARENT_COST + FORK_OWN_COST)


# --- the archive ranks after the live lanes ---------------------------------------------

def transcript(root, session):
    t = ClaudeTranscript(root, session_id=session)
    t.user("go")
    t.assistant("one", usage=usage(output=11))
    t.user("more")
    t.assistant("two", usage=usage(output=22))
    return t


def claims():
    """Each won key with the lane and path whose copy holds it."""
    return {row["key"]: (row["lane"], row["path"]) for row in won()}


def two_archives(tmp_path, *, first, second):
    """The same session in two archive roots, the copies alike in time and size; `first`
    comes first in the config. Returns the two roots."""
    one, two = tmp_path / first, tmp_path / second
    for archive in (one, two):
        transcript(archive / "projects", SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(one)}\nid = "one"\n'
                 f'[[claude.archive_roots]]\npath = {toml_string(two)}\nid = "two"\n')
    return one, two


def test_a_store_indexed_under_the_old_archive_rank_keeps_its_claims(
        tmp_path, pi_root, monkeypatch):
    """Archives ranked from 6 by an older usage move to `ARCHIVE_RANK` on and keep
    every claim."""
    two_archives(tmp_path, first="b-one", second="a-two")
    with monkeypatch.context() as old:
        old.setattr(index, "ARCHIVE_RANK", 6)
        run()
    assert {r["lane"]: r["rank"] for r in files() if r["lane"].startswith("archive:")} == {
        "archive:one": 6, "archive:two": 7}
    before = claims()
    assert {lane for lane, _ in before.values()} == {"archive:one"}

    session = PiSession(pi_root)
    session.user("go")
    session.assistant("one", usage=pi_usage(output=5), response_id="msg_pi")
    session.write()
    result = run()
    assert result.read == 1 and result.reused == 2
    assert {r["lane"]: r["rank"] for r in files()} == {
        "pi": 6, "archive:one": index.ARCHIVE_RANK, "archive:two": index.ARCHIVE_RANK + 1}
    after = claims()
    assert {key: place for key, place in after.items() if place[0] != "pi"} == before


def test_an_archive_between_passes_keeps_its_claims_when_the_ranks_move(
        tmp_path, monkeypatch):
    """An archive offline when the ranks move, or not in the pass that runs, takes its
    new rank with the others: two archives holding the same session never tie on an old
    rank and a new one."""
    one, two = two_archives(tmp_path, first="b-one", second="a-two")
    with monkeypatch.context() as old:
        old.setattr(index, "ARCHIVE_RANK", 6)
        run()
    before = claims()
    assert {lane for lane, _ in before.values()} == {"archive:one"}

    # the second archive's drive is unplugged: its rows are held, not read again, and
    # its copy would win a tie on rank, since its path sorts first
    shutil.move(two, tmp_path / "away")
    result = run()
    assert result.lanes["archive:two"]["state"] == "offline"
    by_lane = {r["lane"]: r for r in files() if r["session_id"] == SESSION_A}
    assert "could not be listed" in by_lane["archive:two"]["held"]
    assert claims() == before
    assert (by_lane["archive:one"]["rank"], by_lane["archive:two"]["rank"]) == (
        index.ARCHIVE_RANK, index.ARCHIVE_RANK + 1)


def test_a_pass_of_one_lane_moves_every_archives_rank(tmp_path, monkeypatch):
    two_archives(tmp_path, first="b-one", second="a-two")
    with monkeypatch.context() as old:
        old.setattr(index, "ARCHIVE_RANK", 6)
        run()
    before = claims()

    result = run(lanes=["claude"])
    assert set(result.lanes) == {"claude"}
    assert claims() == before
    assert {r["lane"]: r["rank"] for r in files()} == {
        "archive:one": index.ARCHIVE_RANK, "archive:two": index.ARCHIVE_RANK + 1}
