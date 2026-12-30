"""`/api/names`: the names typed for the newest Claude Code sessions, by claim, as Home's
facts about sessions read them; and `lists.named_sessions`, which answers it.
"""

from __future__ import annotations

import time

from moxi_sessions import catalog as catalog_module, lists
from moxi_sessions.testing import ClaudeTranscript, CodexRollout

from test_page import LB, ROUTES, read
from test_page_list import HOUR, changed_at, claude, fresh_catalog, roots, sid, tid  # noqa: F401

ROUTE = "/api/names"


def named(roots, n: int, name: str | None, at: float, *, program: bool = False) -> str:
    """A Claude Code session changed at `at`, named `name` in its last turn when given;
    its claim."""
    t = ClaudeTranscript(roots["claude"], session_id=sid(n), cwd="/work/proj-a",
                         project="-work-proj-a", entrypoint="sdk-cli" if program else "cli")
    t.user("Do the thing.", origin=None if program else "human")
    if name is not None:
        t.title(name)
    t.assistant("Done.")
    changed_at(t.write(), at)
    return f"claude/{sid(n)}"


def test_the_route_is_a_read_with_no_query_and_the_name_is_redact():
    route = {r["path"]: r for r in LB.export(ROUTES)["routes"]}[ROUTE]
    assert route["kind"] == "read" and not route["query"]
    assert not (route["gateway"] or route["stream"] or route["confirmed"])
    row = route["returns"]["names"]["items"]["items"]
    assert row["claim"].get("mark") is None
    assert row["name"]["mark"] == "redact"
    assert set(route["returns"]) == {"shape", "now", "names"}


def test_each_named_session_by_claim_newest_first_and_no_unnamed_one(roots):
    now = time.time()
    older = named(roots, 1, "release notes", now - 2 * HOUR)
    named(roots, 2, None, now - HOUR)
    newest = named(roots, 3, "planner", now - 60)
    program = named(roots, 4, "a launcher's name", now - 30, program=True)

    answer = read(ROUTE)

    assert answer["shape"] == 1 and abs(answer["now"] - time.time()) < 60
    assert answer["names"] == [{"claim": program, "name": "a launcher's name"},
                               {"claim": newest, "name": "planner"},
                               {"claim": older, "name": "release notes"}]


def test_a_name_made_up_by_the_harness_is_no_name_and_the_newest_typed_one_wins(roots):
    now = time.time()
    t = ClaudeTranscript(roots["claude"], session_id=sid(1), cwd="/work/proj-a",
                         project="-work-proj-a")
    t.user("Do the thing.", origin="human")
    t.title("made up", ai=True)
    t.assistant("Done.")
    changed_at(t.write(), now - 60)
    assert read(ROUTE)["names"] == []

    t.title("first name")
    t.title("second name")
    changed_at(t.write(), now - 30)
    catalog_module.reset()   # past the catalog's reuse of its last listing
    assert read(ROUTE)["names"] == [{"claim": f"claude/{sid(1)}", "name": "second name"}]


def test_codex_sessions_are_not_read_and_hold_no_place(roots):
    now = time.time()
    rollout = CodexRollout(roots["codex"], thread_id=tid(1), cwd="/work/proj-b")
    rollout.turn()
    rollout.user("Do the thing.")
    changed_at(rollout.write(), now - 10)
    claim = named(roots, 1, "planner", now - 60)

    assert lists.named_sessions(limit=1) == [{"claim": claim, "name": "planner"}]


def test_only_the_newest_sessions_up_to_the_limit_are_read(roots):
    now = time.time()
    for n in range(1, 6):
        named(roots, n, f"name {n}", now - n * 60)

    assert [item["name"] for item in lists.named_sessions(limit=3)] == ["name 1", "name 2",
                                                                       "name 3"]
    assert lists.named_sessions(limit=0) == []
    assert lists.NAMED_MAX == 100
    assert len(read(ROUTE)["names"]) == 5


def test_a_session_that_cannot_be_read_has_no_name_and_refuses_nothing(roots):
    now = time.time()
    claim = named(roots, 1, "planner", now - 60)
    t = named(roots, 2, "broken", now - 30)
    path = next(roots["claude"].rglob(f"{sid(2)}.jsonl"))
    path.write_bytes(b"\xff\xfe not json\n")
    changed_at(path, now - 30)

    assert read(ROUTE)["names"] == [{"claim": claim, "name": "planner"}]
    assert t == f"claude/{sid(2)}"
