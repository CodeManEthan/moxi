"""The list over roots the test kit writes: filters and their counts, the groups, the next
rows of each, the folders, one session opened, and the resume commands."""

from __future__ import annotations

import calendar
import dataclasses
import json
import os
import shlex
import time

import pytest
from moxi_dev.testing import time_settings

from moxi_sessions import resume as resume_module
from moxi_sessions.catalog import Catalog, Gathered
from moxi_sessions.lists import (DAY_ROWS, EARLIER, FOUND, MORE_ROWS, RECENT, RECENT_ROWS,
                                 SUBAGENTS_MAX, TYPED, UNDATED, list_work_dirs,
                                 list_projects, list_sessions, shown_day, more_sessions,
                                 newest_sessions, open_session, parse_position, position)
from moxi_sessions.resume import resume
from moxi_sessions.shape import CLAUDE, CODEX, OPENCODE, PI
from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb, PiSession

HOUR = 3600.0
DAY = 24 * HOUR


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> float:
    return float(calendar.timegm((year, month, day, hour, minute, 0)))


#: The time every list here is cut at: a Tuesday afternoon.
NOW = utc(2026, 11, 10, 15)


def sid(n: int) -> str:
    return f"0190b000-0000-7000-8000-{n:012x}"


def tid(n: int) -> str:
    return f"0190c000-0000-7000-8000-{n:012x}"


def set_zone(zone: str) -> None:
    time_settings(zone, "24-hour")


@pytest.fixture(autouse=True)
def zone():
    """Every test cuts days in UTC, the time settings' zone, unless it sets another."""
    set_zone("UTC")
    return set_zone


@pytest.fixture
def roots(tmp_path):
    """A root per harness, each empty: a projects root, a sessions root and a database."""
    projects = tmp_path / "projects"
    rollouts = tmp_path / "codex" / "sessions"
    projects.mkdir()
    rollouts.mkdir(parents=True)
    database = OpenCodeDb(tmp_path / "opencode").write()
    return {CLAUDE: projects, CODEX: rollouts, OPENCODE: database}


def changed_at(path, at: float) -> None:
    stamp = int(at * 1_000_000_000)
    os.utime(path, ns=(stamp, stamp))


def claude(roots, n: int, at: float, *, program: bool = False, cwd: str = "/work/proj-a",
           project: str = "-work-proj-a", session: str | None = None) -> ClaudeTranscript:
    """A Claude session that last changed at `at`: one started in a terminal, or one a
    program ran."""
    t = ClaudeTranscript(roots[CLAUDE], session_id=session or sid(n), cwd=cwd,
                         project=project, entrypoint="sdk-cli" if program else "cli")
    t.user("Do the thing.", origin=None if program else "human")
    t.assistant("Done.")
    changed_at(t.write(), at)
    return t


def codex(roots, n: int, at: float, *, cwd: str = "/work/proj-a") -> CodexRollout:
    r = CodexRollout(roots[CODEX], thread_id=tid(n), cwd=cwd)
    r.turn()
    r.user("Do the thing.")
    r.assistant("Done.")
    changed_at(r.write(), at)
    return r


def catalog(roots) -> Catalog:
    return Catalog(roots, reuse_s=0)


def listed(roots, **kw):
    return list_sessions(catalog(roots), recent_s=HOUR, now=NOW, **kw)


def group(answer, key):
    return next(g for g in answer["groups"] if g["key"] == key)


def keys(answer) -> list[str]:
    return [g["key"] for g in answer["groups"]]


def ids(rows) -> list[str]:
    return [row["session"] for row in rows]


def test_live_list_json(roots):
    transcript = claude(roots, 1, NOW - 10)
    answer = listed(roots, find="proj-a", typed={(CLAUDE, sid(1)): (None, "matched")})
    row = group(answer, FOUND)["rows"][0]
    assert row["path"] == str(transcript.path)
    row["path"] = "<transcript>"
    assert json.dumps(answer, separators=(",", ":"), ensure_ascii=False) == (
        '{"now":1794322800.0,"today":"2026-11-10","all":1,"total":1,"unreadable":0,'
        '"roots":[],"harnesses":[{"harness":"claude","count":1},'
        '{"harness":"codex","count":0},{"harness":"opencode","count":0}],"groups":'
        '[{"key":"found","count":1,"rows":[{"harness":"claude",'
        '"session":"0190b000-0000-7000-8000-000000000001","path":"<transcript>",'
        '"held_in":"live","is_cloud":false,"link":null,"gaps":[],"changed":1794322790.0,'
        '"size":1235,"subagents":0,"folder":"/work/proj-a","started":1793354400.0,'
        '"by_program":false,"name":null,"model":"claude-model-x","activity":'
        '{"at":1793354401.0,"who":"agent","text":"Done."},"prompt":'
        '{"at":1793354400.0,"text":"Do the thing.","truncated":false},"recent":true,'
        '"typed":{"at":null,"text":"matched"}}],"before":null},'
        '{"key":"typed","count":0,"rows":[],"before":null}]}'
    )


def test_live_ids_include_the_compressed_rollouts_kept_in_the_listing(roots):
    transcript = claude(roots, 1, NOW - 10)
    rollout = codex(roots, 2, NOW - 10)
    rollout.path.rename(rollout.path.with_name(rollout.path.name + ".zst"))
    cat = catalog(roots)

    assert cat.kept_gather() is None
    gathered = cat.gather()
    assert gathered.unreadable == 1
    assert gathered.live_ids() == {(CLAUDE, sid(1)), (CODEX, tid(2))}
    transcript.path.unlink()
    assert cat.kept_gather() is gathered
    assert cat.gather().live_ids() == {(CODEX, tid(2))}


# --- filters and counts --------------------------------------------------------------------

def shared_dir(roots):
    """Two folders whose sessions sit in one Claude project directory, and a Codex
    session in the first folder."""
    claude(roots, 1, NOW - 10, cwd="/work/proj-a", project="-work-proj")
    claude(roots, 2, NOW - 2 * DAY, cwd="/work/proj-a", project="-work-proj")
    claude(roots, 3, NOW - 20, cwd="/work/proj-b", project="-work-proj")
    codex(roots, 4, NOW - 3 * DAY, cwd="/work/proj-a")


def test_a_work_dir_counts_its_own_sessions_where_two_work_dirs_share_a_dir(roots):
    shared_dir(roots)

    everything = listed(roots)
    one = listed(roots, work_dir="/work/proj-a")
    other = listed(roots, work_dir="/work/proj-b")

    assert (everything["all"], everything["total"]) == (4, 4)
    assert (one["all"], one["total"]) == (4, 3)
    assert one["harnesses"] == [{"harness": CLAUDE, "count": 2},
                                {"harness": CODEX, "count": 1},
                                {"harness": OPENCODE, "count": 0}]
    assert (other["all"], other["total"]) == (4, 1)
    assert ids(group(other, RECENT)["rows"]) == [sid(3)]
    assert listed(roots, work_dir="/work/proj")["total"] == 0


def test_a_work_dir_is_the_same_work_dir_with_or_without_a_slash_at_its_end(roots):
    shared_dir(roots)
    claude(roots, 9, NOW - 30, cwd="/work/proj-a/")       # a record that wrote the slash

    plain = listed(roots, work_dir="/work/proj-a")
    slashed = listed(roots, work_dir="/work/proj-a/")

    assert plain["total"] == slashed["total"] == 4
    assert ids(group(slashed, RECENT)["rows"]) == ids(group(plain, RECENT)["rows"])
    work_dirs = {f["folder"]: f["count"] for f in list_work_dirs(catalog(roots))["folders"]}
    assert work_dirs == {"/work/proj-a": 4, "/work/proj-b": 1}
    assert listed(roots, work_dir="/work/proj-A")["total"] == 0     # nothing else is folded


def test_a_work_dir_in_windows_form_drops_its_end_slashes(roots):
    claude(roots, 1, NOW - 10, cwd="C:\\work\\proj-a")
    claude(roots, 2, NOW - 20, cwd="C:\\work\\proj-a\\")
    claude(roots, 3, NOW - 30, cwd="C:\\")
    claude(roots, 4, NOW - 40, cwd="\\\\srv\\share\\proj-b")

    assert listed(roots, work_dir="C:\\work\\proj-a")["total"] == 2
    assert listed(roots, work_dir="C:\\work\\proj-a\\/")["total"] == 2
    assert listed(roots, work_dir="C:\\")["total"] == 1
    assert listed(roots, work_dir="\\\\srv\\share\\proj-b\\")["total"] == 1
    assert listed(roots, work_dir="C:/work/proj-a")["total"] == 0   # nothing else is folded
    assert ids(group(listed(roots, find="proj-b"), "found")["rows"]) == [sid(4)]
    for relative in ("work\\proj-a", "C:work", "\\work\\proj-a"):
        with pytest.raises(ValueError, match="absolute path"):
            listed(roots, work_dir=relative)


def test_a_harness_filter_leaves_the_harness_counts_as_they_were(roots):
    shared_dir(roots)

    answer = listed(roots, work_dir="/work/proj-a", harness=CLAUDE)

    assert answer["total"] == 2
    assert [h["count"] for h in answer["harnesses"]] == [2, 1, 0]
    assert sum(g["count"] for g in answer["groups"]) == 2


def test_since_and_until_cut_on_the_last_change(roots):
    shared_dir(roots)

    assert listed(roots, since=NOW - DAY)["total"] == 2
    assert listed(roots, until=NOW - DAY)["total"] == 2
    answer = listed(roots, since=NOW - 2.5 * DAY, until=NOW - DAY)
    assert answer["total"] == 1 and answer["all"] == 4
    assert [h["count"] for h in answer["harnesses"]] == [1, 0, 0]


def test_entry_level_filters_read_no_head_but_the_ones_the_groups_show(roots):
    claude(roots, 1, NOW - 10)
    claude(roots, 2, NOW - 2 * DAY)
    for n in range(3, 12):                      # nine older days: two of them are earlier
        claude(roots, n, NOW - n * DAY)
    cat = catalog(roots)

    answer = list_sessions(cat, recent_s=HOUR, now=NOW, harness=CLAUDE, since=0)

    assert answer["total"] == 11 and group(answer, EARLIER)["count"] == 3
    assert cat.head_reads == 8                  # `recent` and the seven days
    list_sessions(cat, recent_s=HOUR, now=NOW, work_dir="/work/proj-a")
    assert cat.head_reads == 11                 # a folder asks for every head, once
    list_sessions(cat, recent_s=HOUR, now=NOW, find="proj")
    list_work_dirs(cat)
    assert cat.head_reads == 11


def test_work_dirs_are_counted_under_the_other_filters_newest_first(roots):
    shared_dir(roots)
    cat = catalog(roots)

    answer = list_work_dirs(cat)

    assert answer == {"folders": [
        {"folder": "/work/proj-a", "count": 3, "changed": NOW - 10},
        {"folder": "/work/proj-b", "count": 1, "changed": NOW - 20}], "more": 0}
    assert list_work_dirs(cat, harness=CODEX) == {"folders": [
        {"folder": "/work/proj-a", "count": 1, "changed": NOW - 3 * DAY}], "more": 0}
    assert list_work_dirs(cat, since=NOW - HOUR, limit=1) == {"folders": [
        {"folder": "/work/proj-a", "count": 1, "changed": NOW - 10}], "more": 1}
    assert list_work_dirs(cat, find="proj-b")["folders"][0]["folder"] == "/work/proj-b"


def test_a_filter_that_is_not_one_is_refused(roots):
    cat = catalog(roots)
    for bad in ({"harness": "other"}, {"work_dir": "proj-a"}, {"find": "a"},
                {"find": " a "}, {"since": "today"}):
        with pytest.raises(ValueError):
            list_sessions(cat, recent_s=HOUR, now=NOW, **bad)


# --- find -------------------------------------------------------------------------------------

def test_find_matches_an_id_start_or_the_work_dir_last_segment_and_nothing_else(roots):
    claude(roots, 1, NOW - 10, session="abc10000-0000-7000-8000-000000000001",
           cwd="/work/other")
    claude(roots, 2, NOW - 2 * DAY, program=True, cwd="/work/Atlas-Api",
           project="-work-atlas")
    codex(roots, 3, NOW - 3 * DAY, cwd="/atlas/elsewhere")
    claude(roots, 4, NOW - 20 * DAY, session="ffabc000-0000-7000-8000-000000000004",
           cwd="/work/third", project="-work-third")
    cat = catalog(roots)

    def find(text):
        return list_sessions(cat, recent_s=HOUR, now=NOW, find=text)

    by_id = find("ABC1")
    assert keys(by_id) == [FOUND]
    assert ids(group(by_id, FOUND)["rows"]) == ["abc10000-0000-7000-8000-000000000001"]
    assert (by_id["total"], by_id["all"]) == (1, 4)
    by_work_dir = find("las-a")
    assert ids(group(by_work_dir, FOUND)["rows"]) == [sid(2)]
    assert group(by_work_dir, FOUND)["rows"][0]["by_program"] is True
    assert find("atlas")["total"] == 1          # a segment that is not the last is not read
    assert find("abc")["total"] == 1            # nor the middle of an id
    assert find("Done")["total"] == 0           # nor what was said


def named(roots, n: int, at: float, *titles: str, cwd: str = "/work/proj-a",
          ai: str | None = None) -> ClaudeTranscript:
    """A Claude session started in a terminal, given each of `titles` in turn as a name
    typed in the harness, the last one in its last turn; `ai` adds a title Claude Code
    made up after them."""
    t = ClaudeTranscript(roots[CLAUDE], session_id=sid(n), cwd=cwd,
                         project="-" + cwd.strip("/").replace("/", "-"), entrypoint="cli")
    for title in titles:
        t.user("Do the thing.", origin="human")
        t.title(title)
        t.assistant("Done.")
    if ai is not None:
        t.title(ai, ai=True)
    changed_at(t.write(), at)
    return t


def test_find_matches_part_of_the_typed_name_without_regard_to_case(roots):
    named(roots, 1, NOW - 10, "Billing Export fix")
    named(roots, 2, NOW - 3 * DAY, "kestrel review")
    claude(roots, 3, NOW - 5 * DAY)
    cat = catalog(roots)

    def find(text):
        return list_sessions(cat, recent_s=HOUR, now=NOW, find=text)

    found = group(find("export"), FOUND)
    assert ids(found["rows"]) == [sid(1)] and found["count"] == 1
    assert found["rows"][0]["name"] == "Billing Export fix"
    assert ids(group(find("LING EX"), FOUND)["rows"]) == [sid(1)]
    assert ids(group(find("kestrel"), FOUND)["rows"]) == [sid(2)]
    assert find("thing")["total"] == 0          # what was typed at the prompt is not a name


def test_find_matches_the_name_a_row_shows_and_no_other_title(roots):
    named(roots, 1, NOW - 10, "given at launch", "renamed later")
    named(roots, 2, NOW - 20, ai="made up by the harness")
    t = CodexRollout(roots[CODEX], thread_id=tid(3), cwd="/work/proj-a")
    t.turn()
    t.user("named nowhere")
    changed_at(t.write(), NOW - 30)
    db = OpenCodeDb(roots[OPENCODE].parent)
    db.session(title="an opencode title", work_dir="/work/proj-a",
               at=NOW - 40).user("hello")
    db.write()
    cat = catalog(roots)

    def find(text):
        return list_sessions(cat, recent_s=HOUR, now=NOW, find=text)

    assert ids(group(find("renamed"), FOUND)["rows"]) == [sid(1)]
    assert find("given at")["total"] == 0       # the row's name is the later one
    assert find("made up")["total"] == 0        # a title the harness made up is no name
    assert find("named nowhere")["total"] == 0
    assert find("opencode title")["total"] == 0  # whose hand wrote it is not known


def test_a_name_is_read_only_where_the_id_and_work_dir_did_not_match_and_once(roots):
    named(roots, 1, NOW - 10, "atlas work", cwd="/work/atlas")
    named(roots, 2, NOW - 20, "kestrel work", cwd="/work/kestrel")
    cat = catalog(roots)

    assert list_sessions(cat, recent_s=HOUR, now=NOW, find="atlas")["total"] == 1
    assert cat.name_reads == 1                  # kestrel's: atlas matched by its folder
    assert list_sessions(cat, recent_s=HOUR, now=NOW, find="work")["total"] == 2
    assert list_sessions(cat, recent_s=HOUR, now=NOW, find="kestrel w")["total"] == 1
    assert cat.name_reads == 1                  # kept, or read with the row it shows


def test_more_and_the_work_dirs_find_by_the_name_too(roots):
    for n in range(1, 41):
        named(roots, n, NOW - n * HOUR, f"builder-{n} pass", cwd=f"/work/proj-{n % 2}")
    cat = catalog(roots)

    found = group(list_sessions(cat, recent_s=HOUR, now=NOW, find="BUILDER"), FOUND)

    assert found["count"] == 40 and len(found["rows"]) == 30
    seen = page_through(cat, found["rows"], found["before"], group=FOUND, find="BUILDER")
    assert seen == [sid(n) for n in range(1, 41)]
    assert list_work_dirs(cat, find="builder-3 pass")["folders"] == [
        {"folder": "/work/proj-1", "count": 1, "changed": NOW - 3 * HOUR}]


def test_find_lists_both_kinds_in_one_group_and_marks_the_recent_rows(roots):
    claude(roots, 1, NOW - 10)
    claude(roots, 2, NOW - 20, program=True)
    claude(roots, 3, NOW - 30 * DAY)
    codex(roots, 4, NOW - 40 * DAY)

    found = group(listed(roots, find="proj-a"), FOUND)

    assert found["count"] == 4 and found["before"] is None
    assert ids(found["rows"]) == [sid(1), sid(2), sid(3), tid(4)]
    assert [row["recent"] for row in found["rows"]] == [True, False, False, False]


# --- the groups -------------------------------------------------------------------------------

def test_a_day_counts_the_sessions_started_in_a_terminal_and_a_programs_apart(roots):
    day = utc(2026, 11, 8, 12)
    for n in (1, 2, 3):
        claude(roots, n, day + n)
    for n in (4, 5):
        claude(roots, n, day + n, program=True)
    codex(roots, 6, day + 6)

    answer = listed(roots)

    assert keys(answer) == [RECENT, "2026-11-08"]
    assert group(answer, RECENT) == {"key": RECENT, "count": 0, "rows": [],
                                     "before": None}
    a_day = group(answer, "2026-11-08")
    assert a_day["count"] == 4 and a_day["program"] == {"count": 2}
    assert ids(a_day["rows"]) == [tid(6), sid(3), sid(2), sid(1)]
    assert a_day["before"] is None
    assert [row["by_program"] for row in a_day["rows"]] == [None, False, False, False]
    assert [row["recent"] for row in a_day["rows"]] == [False] * 4
    assert answer["total"] == 6 and answer["today"] == "2026-11-10"


def test_a_day_with_only_program_sessions_has_no_rows(roots):
    claude(roots, 1, utc(2026, 11, 7, 9), program=True)
    claude(roots, 2, utc(2026, 11, 7, 10), program=True)

    answer = listed(roots)

    assert group(answer, "2026-11-07") == {"key": "2026-11-07", "count": 0, "rows": [],
                                           "before": None, "program": {"count": 2}}


def test_a_program_session_changed_in_the_last_hour_is_in_its_day_not_in_recent(roots):
    claude(roots, 1, NOW - 60)
    claude(roots, 2, NOW - 30, program=True)
    cat = catalog(roots)

    answer = list_sessions(cat, recent_s=HOUR, now=NOW)

    assert ids(group(answer, RECENT)["rows"]) == [sid(1)]
    assert group(answer, RECENT)["rows"][0]["recent"] is True
    today = group(answer, "2026-11-10")
    assert today["count"] == 0 and today["program"] == {"count": 1}
    shown = more_sessions(cat, group="2026-11-10", kind="program", recent_s=HOUR, now=NOW)
    assert ids(shown["rows"]) == [sid(2)] and shown["kind"] == "program"
    assert shown["rows"][0]["recent"] is False
    assert shown["rows"][0]["activity"]["who"] is None


def test_recent_ends_where_the_setting_says(roots):
    claude(roots, 1, NOW - 50 * 60)
    claude(roots, 2, NOW - 70 * 60)
    cat = catalog(roots)

    assert group(list_sessions(cat, recent_s=HOUR, now=NOW), RECENT)["count"] == 1
    assert group(list_sessions(cat, recent_s=2 * HOUR, now=NOW), RECENT)["count"] == 2
    assert group(list_sessions(cat, recent_s=60, now=NOW), RECENT)["count"] == 0


def test_seven_days_are_shown_and_the_rest_is_earlier_and_each_session_is_in_one(roots):
    claude(roots, 1, NOW - 10)
    for n in range(2, 12):                      # one session a day, ten days back
        claude(roots, n, NOW - (n - 1) * DAY, program=n % 2 == 0)
    codex(roots, 12, NOW - 30 * DAY)

    answer = listed(roots)

    assert keys(answer) == [RECENT, "2026-11-09", "2026-11-08", "2026-11-07",
                            "2026-11-06", "2026-11-05", "2026-11-04", "2026-11-03",
                            EARLIER]
    earlier = group(answer, EARLIER)
    assert earlier == {"key": EARLIER, "count": 4, "oldest": NOW - 30 * DAY,
                       "before": earlier["before"]}
    assert parse_position(earlier["before"])[2] == sid(8)
    counted = sum(g["count"] + g.get("program", {}).get("count", 0)
                  for g in answer["groups"])
    assert counted == answer["total"] == answer["all"] == 12


def test_recent_past_thirty_rows_gives_the_place_to_go_on_from(roots):
    for n in range(1, 36):
        claude(roots, n, NOW - n)
    cat = catalog(roots)

    recent = group(list_sessions(cat, recent_s=HOUR, now=NOW), RECENT)

    assert recent["count"] == 35 and len(recent["rows"]) == RECENT_ROWS
    assert ids(recent["rows"]) == [sid(n) for n in range(1, 31)]
    rest = more_sessions(cat, group=RECENT, before=recent["before"], recent_s=HOUR,
                         now=NOW)
    assert ids(rest["rows"]) == [sid(n) for n in range(31, 36)]
    assert rest == {"group": RECENT, "kind": "main", "rows": rest["rows"],
                    "before": None}


def test_a_day_the_clocks_change_on_is_one_day(roots, zone):
    zone("America/New_York")
    # The clocks went back on 1 November 2026: that local day ran 25 hours.
    claude(roots, 1, utc(2026, 11, 1, 4, 30))   # 00:30 on the 1st, before the change
    claude(roots, 2, utc(2026, 11, 2, 4, 30))   # 23:30 on the 1st, after it
    claude(roots, 3, utc(2026, 11, 2, 5, 10))   # 00:10 on the 2nd
    # They went forward on 8 March 2026: that local day ran 23 hours.
    claude(roots, 4, utc(2026, 3, 8, 5, 30))    # 00:30 on the 8th
    claude(roots, 5, utc(2026, 3, 9, 3, 30))    # 23:30 on the 8th
    claude(roots, 6, utc(2026, 3, 9, 4, 10))    # 00:10 on the 9th

    answer = list_sessions(catalog(roots), recent_s=HOUR, now=utc(2026, 11, 3, 3))

    assert answer["today"] == "2026-11-02"      # 22:00 the evening before, there
    assert keys(answer) == [RECENT, "2026-11-02", "2026-11-01", "2026-03-09",
                            "2026-03-08"]
    assert ids(group(answer, "2026-11-01")["rows"]) == [sid(2), sid(1)]
    assert ids(group(answer, "2026-11-02")["rows"]) == [sid(3)]
    assert ids(group(answer, "2026-03-08")["rows"]) == [sid(5), sid(4)]
    assert shown_day(utc(2026, 11, 2, 4, 59)) == "2026-11-01"


def test_a_session_with_no_change_time_sorts_last_and_is_earlier(roots):
    db = OpenCodeDb(roots[OPENCODE].parent)
    session = db.session(at=NOW - 2 * DAY)
    session.user("Do the thing.")
    db.write()
    claude(roots, 1, NOW - 3 * DAY)
    cat = catalog(roots)
    real = cat.gather()
    timeless = [dataclasses.replace(e, changed_ns=None) if e.harness == OPENCODE else e
                for e in real.entries]
    timeless.sort(key=lambda e: e.order)
    cat.gather = lambda: Gathered(tuple(timeless), at=real.at)

    answer = list_sessions(cat, recent_s=HOUR, now=NOW)

    assert keys(answer) == [RECENT, "2026-11-07", EARLIER]
    assert group(answer, EARLIER)["count"] == 1
    assert group(answer, EARLIER)["oldest"] is None
    older = more_sessions(cat, group=EARLIER, before=group(answer, EARLIER)["before"],
                          recent_s=HOUR, now=NOW)
    assert [g["key"] for g in older["groups"]] == [UNDATED] and older["left"] == 0
    assert ids(older["groups"][0]["rows"]) == [session.id]
    assert older["groups"][0]["rows"][0]["changed"] is None


# --- more -------------------------------------------------------------------------------------

def page_through(cat, first, before, **ask) -> list[str]:
    """The ids of `first` and of every further page of the group, asked for in turn."""
    seen = ids(first)
    while before is not None:
        answer = more_sessions(cat, before=before, recent_s=HOUR, now=NOW, **ask)
        assert 0 < len(answer["rows"]) <= MORE_ROWS
        seen += ids(answer["rows"])
        before = answer["before"]
    return seen


def test_paging_a_day_gives_each_session_of_each_kind_once(roots):
    day = utc(2026, 11, 8, 12)
    people = [sid(n) for n in range(1, 46)]
    programs = [sid(n) for n in range(101, 136)]
    for n in range(1, 46):
        claude(roots, n, day - n // 3)           # several share one change time
    for n in range(101, 136):
        claude(roots, n, day - n // 3, program=True)
    cat = catalog(roots)

    a_day = group(list_sessions(cat, recent_s=HOUR, now=NOW), "2026-11-08")

    assert a_day["count"] == 45 and a_day["program"] == {"count": 35}
    assert len(a_day["rows"]) == DAY_ROWS
    seen = page_through(cat, a_day["rows"], a_day["before"], group="2026-11-08")
    assert seen == people
    first = more_sessions(cat, group="2026-11-08", kind="program", recent_s=HOUR, now=NOW)
    assert len(first["rows"]) == MORE_ROWS
    seen = page_through(cat, first["rows"], first["before"], group="2026-11-08",
                        kind="program")
    assert seen == programs


def test_paging_found_gives_each_match_of_either_kind_once(roots):
    for n in range(1, 41):
        claude(roots, n, NOW - n * HOUR, program=n % 2 == 0)
    for n in range(41, 71):
        codex(roots, n, NOW - n * HOUR)
    claude(roots, 99, NOW - 5, cwd="/work/proj-b", project="-work-proj-b")
    cat = catalog(roots)

    found = group(list_sessions(cat, recent_s=HOUR, now=NOW, find="proj-a"), FOUND)

    assert found["count"] == 70 and len(found["rows"]) == 30
    seen = page_through(cat, found["rows"], found["before"], group=FOUND, find="proj-a")
    assert seen == [sid(n) for n in range(1, 41)] + [tid(n) for n in range(41, 71)]


def test_earlier_answers_whole_days_until_they_hold_thirty_sessions(roots):
    n = 0
    for back in range(1, 8):                    # the seven days a list shows
        n += 1
        claude(roots, n, NOW - back * DAY)
    sizes = {8: 20, 9: 15, 10: 5, 11: 3}        # days back: sessions that day
    for back, size in sizes.items():
        for i in range(size):
            n += 1
            claude(roots, n, NOW - back * DAY - i, program=i % 5 == 0)
    cat = catalog(roots)

    earlier = group(list_sessions(cat, recent_s=HOUR, now=NOW), EARLIER)
    first = more_sessions(cat, group=EARLIER, before=earlier["before"], recent_s=HOUR,
                          now=NOW)
    second = more_sessions(cat, group=EARLIER, before=first["before"], recent_s=HOUR,
                           now=NOW)

    assert earlier["count"] == 43
    assert [g["key"] for g in first["groups"]] == ["2026-11-02", "2026-11-01"]
    assert [(g["count"], g["program"]["count"]) for g in first["groups"]] == [
        (16, 4), (12, 3)]
    assert len(first["groups"][0]["rows"]) == DAY_ROWS
    assert first["groups"][0]["before"] is not None
    assert first["left"] == 8 and first["before"] is not None
    assert [g["key"] for g in second["groups"]] == ["2026-10-31", "2026-10-30"]
    assert second["left"] == 0 and second["before"] is None
    assert set(second["groups"][0]) == {"key", "count", "rows", "before", "program"}


def test_a_session_that_changes_between_two_calls_is_not_answered_twice(roots):
    files = {n: claude(roots, n, NOW - n) for n in range(1, 51)}
    cat = catalog(roots)

    recent = group(list_sessions(cat, recent_s=HOUR, now=NOW), RECENT)
    changed_at(files[5].path, NOW + 1)           # one already shown
    changed_at(files[40].path, NOW + 2)          # one not shown yet
    rest = more_sessions(cat, group=RECENT, before=recent["before"], recent_s=HOUR,
                         now=NOW + 3)

    assert ids(recent["rows"]) == [sid(n) for n in range(1, 31)]
    assert ids(rest["rows"]) == [sid(n) for n in range(31, 51) if n != 40]
    assert rest["before"] is None
    again = group(list_sessions(cat, recent_s=HOUR, now=NOW + 3), RECENT)
    assert ids(again["rows"])[:3] == [sid(40), sid(5), sid(1)]
    assert again["count"] == 50


def paged(cat, first: dict, **asked) -> list[str]:
    """The ids `more_sessions` answers after `first`'s place, call by call to the end."""
    out, before = [], first["before"]
    while before is not None:
        answer = more_sessions(cat, before=before, recent_s=HOUR, **asked)
        out += ids(answer["rows"])
        before = answer["before"]
    return out


def test_a_file_changing_while_a_days_main_rows_are_paged_is_not_answered_twice(roots):
    noon = NOW - 2 * DAY - 3 * HOUR                 # two days back, in UTC
    day = shown_day(noon)
    files = {n: claude(roots, n, noon - n) for n in range(1, 51)}
    for n in range(51, 56):
        claude(roots, n, noon - n, program=True)
    cat = catalog(roots)

    shown = group(list_sessions(cat, recent_s=HOUR, now=NOW), day)
    changed_at(files[3].path, NOW + 1)              # shown already; now recent
    changed_at(files[20].path, NOW + 2)             # not shown yet; now recent
    changed_at(files[45].path, noon + 60)           # not shown yet; now first in the day
    rest = paged(cat, shown, group=day, now=NOW + 3)

    assert ids(shown["rows"]) == [sid(n) for n in range(1, 9)]
    assert rest == [sid(n) for n in range(9, 51) if n not in (20, 45)]
    again = list_sessions(cat, recent_s=HOUR, now=NOW + 3)
    assert ids(group(again, RECENT)["rows"]) == [sid(20), sid(3)]
    assert ids(group(again, day)["rows"])[:2] == [sid(45), sid(1)]
    assert (group(again, day)["count"], group(again, day)["program"]["count"]) == (48, 5)


def test_a_file_changing_while_a_days_program_rows_are_paged_is_not_answered_twice(
        roots):
    noon = NOW - 2 * DAY - 3 * HOUR
    day = shown_day(noon)
    claude(roots, 99, noon)
    files = {n: claude(roots, n, noon - n, program=True) for n in range(1, 51)}
    cat = catalog(roots)

    first = more_sessions(cat, group=day, kind="program", recent_s=HOUR, now=NOW)
    changed_at(files[3].path, NOW + 1)              # answered already
    changed_at(files[40].path, NOW + 2)             # not answered yet
    rest = paged(cat, first, group=day, kind="program", now=NOW + 3)

    assert ids(first["rows"]) == [sid(n) for n in range(1, 31)]
    assert rest == [sid(n) for n in range(31, 51) if n != 40]
    # A program's session is never recent: both are counted under the day they moved to.
    again = list_sessions(cat, recent_s=HOUR, now=NOW + 3)
    assert group(again, RECENT)["count"] == 0
    assert group(again, shown_day(NOW))["program"]["count"] == 2
    assert group(again, day)["program"]["count"] == 48
    moved = more_sessions(cat, group=shown_day(NOW), kind="program", recent_s=HOUR,
                          now=NOW + 3)
    assert ids(moved["rows"]) == [sid(40), sid(3)]


def test_a_file_changing_while_found_is_paged_is_not_answered_twice(roots):
    files = {n: claude(roots, n, NOW - 2 * DAY - n, program=n % 2 == 0,
                       cwd="/work/proj-find") for n in range(1, 51)}
    claude(roots, 99, NOW - 5, cwd="/work/proj-b")              # no match
    cat = catalog(roots)

    found = group(list_sessions(cat, recent_s=HOUR, now=NOW, find="find"), FOUND)
    changed_at(files[5].path, NOW + 1)              # shown already
    changed_at(files[40].path, NOW + 2)             # not shown yet
    rest = paged(cat, found, group=FOUND, find="find", now=NOW + 3)

    assert found["count"] == 50
    assert ids(found["rows"]) == [sid(n) for n in range(1, 31)]
    assert rest == [sid(n) for n in range(31, 51) if n != 40]
    again = group(list_sessions(cat, recent_s=HOUR, now=NOW + 3, find="find"), FOUND)
    assert again["count"] == 50 and ids(again["rows"])[:3] == [sid(40), sid(5), sid(1)]


def test_a_file_changing_while_earlier_is_paged_is_in_no_later_day(roots):
    files = {}
    for back in range(1, 8):                        # the seven days a list shows
        claude(roots, 9000 + back, NOW - back * DAY)
    for back in range(8, 12):                       # four earlier days of 16 sessions
        for n in range(16):
            files[(back, n)] = claude(roots, back * 100 + n, NOW - back * DAY - n)
    cat = catalog(roots)

    earlier = group(list_sessions(cat, recent_s=HOUR, now=NOW), EARLIER)
    first = more_sessions(cat, group=EARLIER, before=earlier["before"], recent_s=HOUR,
                          now=NOW)
    changed_at(files[(8, 2)].path, NOW + 1)         # in a day answered already
    changed_at(files[(10, 3)].path, NOW + 2)        # in a day not answered yet
    second = more_sessions(cat, group=EARLIER, before=first["before"], recent_s=HOUR,
                           now=NOW + 3)

    days = [shown_day(NOW - back * DAY) for back in range(8, 12)]
    assert earlier["count"] == 64
    assert [(g["key"], g["count"]) for g in first["groups"]] == [(days[0], 16),
                                                                 (days[1], 16)]
    assert first["left"] == 32
    assert [(g["key"], g["count"]) for g in second["groups"]] == [(days[2], 15),
                                                                  (days[3], 16)]
    assert (second["left"], second["before"]) == (0, None)
    third = second["groups"][0]
    rows = ids(third["rows"]) + paged(cat, third, group=days[2], now=NOW + 3)
    assert rows == [sid(1000 + n) for n in range(16) if n != 3]
    again = list_sessions(cat, recent_s=HOUR, now=NOW + 3)
    assert ids(group(again, RECENT)["rows"]) == [sid(1003), sid(802)]
    assert group(again, EARLIER)["count"] == 62


def test_a_new_session_between_two_calls_moves_no_row(roots):
    for n in range(1, 41):
        claude(roots, n, NOW - n)
    cat = catalog(roots)

    recent = group(list_sessions(cat, recent_s=HOUR, now=NOW), RECENT)
    claude(roots, 99, NOW + 1)
    rest = more_sessions(cat, group=RECENT, before=recent["before"], recent_s=HOUR,
                         now=NOW + 2)

    assert ids(recent["rows"]) + ids(rest["rows"]) == [sid(n) for n in range(1, 41)]


def test_a_before_that_does_not_parse_is_refused_with_what_one_is(roots):
    claude(roots, 1, NOW - 10)
    cat = catalog(roots)

    for bad in ("", "soon", "12:other:abc", "x:claude:abc", "12:claude:", "-5:claude:a",
                17):
        with pytest.raises(ValueError, match="nanoseconds, its harness and its id"):
            more_sessions(cat, group=RECENT, before=bad, recent_s=HOUR, now=NOW)
    entry = cat.gather().entries[0]
    assert parse_position(position(entry)) == entry.order


def test_a_group_or_kind_that_is_not_one_is_refused(roots):
    cat = catalog(roots)

    def ask(**kw):
        return more_sessions(cat, recent_s=HOUR, now=NOW, **kw)

    for bad in ({"group": "tomorrow"}, {"group": "2026-13-01"},
                {"group": RECENT, "kind": "program"}, {"group": RECENT, "kind": "both"},
                {"group": FOUND}, {"group": RECENT, "find": "proj"},
                {"group": EARLIER, "kind": "program"}):
        with pytest.raises(ValueError):
            ask(**bad)
    assert ask(group="2026-11-08") == {"group": "2026-11-08", "kind": "main",
                                       "rows": [], "before": None}


# --- prompt matches ---------------------------------------------------------------------------

def line(n: int) -> tuple[float, str]:
    return (NOW - n, f"the line of prompt {n}")


def typed_root(roots):
    """Sessions `find=alpha` meets: by folder (1), by folder and by a prompt (2), by a
    prompt alone (3, 4 and Codex's 5), and not at all (6); and the prompt matches,
    with one for a session no root holds."""
    claude(roots, 1, NOW - 10, cwd="/work/alpha", project="-work-alpha")
    claude(roots, 2, NOW - 2 * DAY, cwd="/work/alpha", project="-work-alpha")
    claude(roots, 3, NOW - 20, cwd="/work/beta", project="-work-beta")
    claude(roots, 4, NOW - 3 * DAY, program=True, cwd="/work/gamma",
           project="-work-gamma")
    codex(roots, 5, NOW - 4 * DAY, cwd="/work/beta")
    claude(roots, 6, NOW - 30, cwd="/work/delta", project="-work-delta")
    return {(CLAUDE, sid(2)): line(2), (CLAUDE, sid(3)): line(3), (CLAUDE, sid(4)): line(4),
            (CODEX, tid(5)): line(5), (CLAUDE, sid(99)): line(99)}


def test_prompt_matches_are_a_second_group_after_found_and_count_in_the_totals(roots):
    typed = typed_root(roots)

    answer = listed(roots, find="alpha", typed=typed)

    assert keys(answer) == [FOUND, TYPED]
    found, by_prompt = group(answer, FOUND), group(answer, TYPED)
    assert set(found) == set(by_prompt) == {"key", "count", "rows", "before"}
    assert ids(found["rows"]) == [sid(1), sid(2)] and found["count"] == 2
    assert [row["typed"] for row in found["rows"]] == [
        None, {"at": NOW - 2, "text": "the line of prompt 2"}]
    assert ids(by_prompt["rows"]) == [sid(3), sid(4), tid(5)]
    assert by_prompt["count"] == 3 and by_prompt["before"] is None
    assert by_prompt["rows"][0]["typed"] == {"at": NOW - 3, "text": "the line of prompt 3"}
    assert answer["total"] == found["count"] + by_prompt["count"] == 5
    assert answer["all"] == 6
    assert answer["harnesses"] == [{"harness": CLAUDE, "count": 4},
                                   {"harness": CODEX, "count": 1},
                                   {"harness": OPENCODE, "count": 0}]


def test_not_asked_for_is_todays_answer_and_asked_for_with_none_found_is_an_empty_group(
        roots):
    typed_root(roots)
    cat = catalog(roots)

    def ask(**kw):
        return list_sessions(cat, recent_s=HOUR, now=NOW, **kw)

    today = ask(find="alpha")
    assert keys(today) == [FOUND] and today["total"] == 2
    assert all("typed" not in row for row in group(today, FOUND)["rows"])

    empty = ask(find="alpha", typed={})
    assert keys(empty) == [FOUND, TYPED] and empty["total"] == 2
    assert group(empty, TYPED) == {"key": TYPED, "count": 0, "rows": [], "before": None}
    assert all(row["typed"] is None for row in group(empty, FOUND)["rows"])
    assert {**group(empty, FOUND), "rows": None} == {**group(today, FOUND), "rows": None}

    # Without `find` the groups are today's; each row carries its `typed`.
    plain, with_typed = ask(), ask(typed={(CLAUDE, sid(1)): line(1)})
    assert keys(with_typed) == keys(plain)
    assert {row["session"]: row["typed"] for g in with_typed["groups"]
            for row in g.get("rows", ())}[sid(1)] == {"at": NOW - 1,
                                                       "text": "the line of prompt 1"}
    assert with_typed["total"] == plain["total"] == 6


def test_the_filters_and_the_counts_work_on_prompt_matches_alike(roots):
    typed = typed_root(roots)
    cat = catalog(roots)

    def asked(**kw):
        answer = list_sessions(cat, recent_s=HOUR, now=NOW, find="alpha", typed=typed,
                               **kw)
        return ids(group(answer, FOUND)["rows"]), ids(group(answer, TYPED)["rows"])

    assert asked(harness=CODEX) == ([], [tid(5)])
    assert asked(since=NOW - HOUR) == ([sid(1)], [sid(3)])
    assert asked(until=NOW - HOUR) == ([sid(2)], [sid(4), tid(5)])
    assert asked(work_dir="/work/beta") == ([], [sid(3), tid(5)])
    beta = {"/work/beta": "beta"}
    assert asked(project="beta", for_paths=lambda paths: {p: beta.get(p) for p in paths}
                 ) == ([], [sid(3), tid(5)])

    assert list_work_dirs(cat, find="alpha", typed=typed)["folders"] == [
        {"folder": "/work/alpha", "count": 2, "changed": NOW - 10},
        {"folder": "/work/beta", "count": 2, "changed": NOW - 20},
        {"folder": "/work/gamma", "count": 1, "changed": NOW - 3 * DAY}]
    assert list_work_dirs(cat, find="alpha")["folders"] == [
        {"folder": "/work/alpha", "count": 2, "changed": NOW - 10}]
    held = {"/work/alpha": "one", "/work/beta": "one", "/work/gamma": "two"}
    assert list_projects(cat, for_paths=lambda paths: {p: held.get(p) for p in paths},
                         find="alpha", typed=typed) == [
        {"key": "one", "count": 4, "changed": NOW - 10},
        {"key": "two", "count": 1, "changed": NOW - 3 * DAY}]


def test_more_pages_the_typed_group_and_each_session_stands_in_one_group(roots):
    typed = {}
    for n in range(1, 41):
        claude(roots, n, NOW - n * HOUR, cwd=f"/work/other-{n % 3}",
               project=f"-work-other-{n % 3}")
        typed[(CLAUDE, sid(n))] = line(n)
    claude(roots, 50, NOW - 30, cwd="/work/alpha", project="-work-alpha")
    typed[(CLAUDE, sid(50))] = line(50)
    cat = catalog(roots)

    answer = list_sessions(cat, recent_s=HOUR, now=NOW, find="alpha", typed=typed)
    found, by_prompt = group(answer, FOUND), group(answer, TYPED)

    assert ids(found["rows"]) == [sid(50)] and found["before"] is None
    assert by_prompt["count"] == 40 and len(by_prompt["rows"]) == 30
    seen = page_through(cat, by_prompt["rows"], by_prompt["before"], group=TYPED,
                        find="alpha", typed=typed)
    assert seen == [sid(n) for n in range(1, 41)]
    more = more_sessions(cat, group=TYPED, before=by_prompt["before"], recent_s=HOUR,
                         now=NOW, find="alpha", typed=typed)
    assert more["kind"] is None and more["rows"][0]["typed"] == {
        "at": NOW - 31, "text": "the line of prompt 31"}
    assert ids(more_sessions(cat, group=FOUND, recent_s=HOUR, now=NOW, find="alpha",
                             typed=typed)["rows"]) == [sid(50)]


def test_the_typed_group_is_refused_without_find_and_without_matches(roots):
    cat = catalog(roots)

    def ask(**kw):
        return more_sessions(cat, recent_s=HOUR, now=NOW, **kw)

    with pytest.raises(ValueError, match="groups of a list with `find`"):
        ask(group=TYPED, typed={})
    with pytest.raises(ValueError, match="groups of a list with `find`"):
        ask(group=RECENT, find="alpha", typed={})
    with pytest.raises(ValueError, match="group is"):
        ask(group=TYPED, find="alpha")
    with pytest.raises(ValueError, match="typed is a mapping"):
        ask(group=FOUND, find="alpha", typed=["not", "a", "mapping"])
    assert ask(group=RECENT, typed={}) == {"group": RECENT, "kind": "main", "rows": [],
                                           "before": None}


# --- one session, opened --------------------------------------------------------------------

def opened(roots, session: str, harness: str = CLAUDE):
    return open_session(catalog(roots), harness=harness, session=session, recent_s=HOUR,
                        now=NOW)


def test_an_opened_session_carries_its_row_and_the_reply_to_the_last_prompt(roots):
    t = ClaudeTranscript(roots[CLAUDE], session_id=sid(1), cwd="/work/proj-a")
    t.user("First.", origin="human")
    t.assistant("An old answer.")
    asked = t.clock
    t.user("Second.", origin="human")
    t.assistant("Halfway.")
    t.assistant("The new answer.")
    changed_at(t.write(), NOW - 10)

    row = opened(roots, sid(1))

    assert row["reply"] == {"at": asked + 2, "text": "The new answer."}
    assert row["prompt"] == {"at": asked, "text": "Second.", "truncated": False}
    assert row["harness"] == CLAUDE and row["session"] == sid(1)
    assert row["folder"] == "/work/proj-a" and row["recent"] is True
    assert row["subagents"] == [] and row["more"] == 0
    assert row["resume"] == {"command": f"claude --resume {sid(1)}",
                             "folder": "/work/proj-a"}


def test_a_rows_prompt_is_the_newest_typed_message_of_the_whole_session(roots):
    typed = ClaudeTranscript(roots[CLAUDE], session_id=sid(1))
    asked = typed.clock
    typed.user("Typed long ago.", origin="human")
    typed.assistant("An answer.")
    for n in range(12):
        typed.user(f"Notice {n}.", origin="task-notification")
        typed.assistant(f"Reply {n}.")
    changed_at(typed.write(), NOW - 10)
    fed = ClaudeTranscript(roots[CLAUDE], session_id=sid(2))
    fed.user("A delivery.", origin="channel", isMeta=True)
    fed.assistant("An answer.")
    last = fed.clock
    fed.user("who sent this")
    changed_at(fed.write(), NOW - 20)
    codex(roots, 3, NOW - 30)
    cat = catalog(roots)

    rows = {r["session"]: r
            for r in newest_sessions(cat, recent_s=HOUR, now=NOW)["rows"]}

    assert rows[sid(1)]["prompt"] == {"at": asked, "text": "Typed long ago.",
                                      "truncated": False}
    assert rows[sid(1)]["activity"]["who"] == "agent"
    assert rows[sid(2)]["prompt"] is None
    assert rows[sid(2)]["activity"] == {"at": last, "who": None,
                                        "text": "who sent this"}
    assert rows[tid(3)]["prompt"] is None
    assert opened(roots, sid(1))["prompt"]["text"] == "Typed long ago."
    assert opened(roots, sid(2))["prompt"] is None

    newest_sessions(cat, recent_s=HOUR, now=NOW + 5)
    assert cat.prompt_reads == 2                     # the two Claude sessions, once each


def test_there_is_no_reply_when_a_user_message_is_the_newest(roots):
    unanswered = ClaudeTranscript(roots[CLAUDE], session_id=sid(1))
    unanswered.user("First.", origin="human")
    unanswered.assistant("An old answer.")
    unanswered.user("Second.", origin="human")
    unanswered.write()
    injected = ClaudeTranscript(roots[CLAUDE], session_id=sid(2))
    injected.user("First.", origin="human")
    injected.assistant("An answer.")
    injected.user("A task finished.", new_prompt=False, origin="task-notification")
    injected.write()
    made_up = ClaudeTranscript(roots[CLAUDE], session_id=sid(3))
    made_up.user("First.", origin="human")
    made_up.synthetic()
    made_up.write()

    assert opened(roots, sid(1))["reply"] is None
    assert opened(roots, sid(2))["reply"] is None
    assert opened(roots, sid(3))["reply"] is None
    assert opened(roots, sid(9)) is None


def test_an_opened_session_lists_its_eight_newest_subagents_and_counts_the_rest(roots):
    t = ClaudeTranscript(roots[CLAUDE], session_id=sid(1))
    t.user("Look into it.", origin="human")
    starts = {}
    for n in range(1, 12):
        child = t.subagent(f"a{n:02d}", agent_type="scout", description=f"Look at {n}")
        starts[n] = child.clock
        child.user("look")
        child.assistant(f"Found {n}.")
        if n == 2:
            child.tool_result("call_1", "ok")   # its newest record is not a message
    quiet = t.subagent("a00", agent_type=None, description=None)
    quiet.add_raw("not a line")
    t.assistant("Done.")
    t.write()
    agents = t.path.with_suffix("") / "subagents"
    # By path the first eight are a00 to a07. By last change: a02 newest, then the quiet
    # a00, then a11 down to a03; a01 is the oldest.
    for age, n in enumerate((2, 0, 11, 10, 9, 8, 7, 6, 5, 4, 3, 1)):
        changed_at(agents / f"agent-a{n:02d}.jsonl", NOW - 60 * age)

    row = opened(roots, sid(1))

    assert len(row["subagents"]) == SUBAGENTS_MAX and row["more"] == 4
    assert row["subagents"][0] == {"description": "Look at 2", "agent_type": "scout",
                                   "started": starts[2], "last_at": starts[2] + 2,
                                   "last": "Found 2."}
    assert row["subagents"][1] == {"description": None, "agent_type": None,
                                   "started": None, "last_at": None, "last": None}
    assert [s["description"] for s in row["subagents"][2:]] == [
        f"Look at {n}" for n in (11, 10, 9, 8, 7, 6)]
    assert row["subagents"][2] == {"description": "Look at 11", "agent_type": "scout",
                                   "started": starts[11], "last_at": starts[11] + 1,
                                   "last": "Found 11."}


def test_an_opencode_session_lists_its_children_newest_change_first(roots):
    db = OpenCodeDb(roots[OPENCODE].parent)
    session = db.session(work_dir="/work/proj-a", at=NOW - 900)
    session.user("Do the thing.")
    for n in range(1, 11):
        # Made oldest first; the lower the number, the later its last change.
        child = session.child(title=f"child {n}", at=NOW - 800 + n)
        child.user("look")
        child.update(at=NOW - 10 * n)
    db.write()

    row = opened(roots, session.id, OPENCODE)

    assert [s["description"] for s in row["subagents"]] == [
        f"child {n}" for n in range(1, 9)]
    assert row["more"] == 2


def test_a_codex_and_an_opencode_session_open_with_their_resume_commands(roots):
    codex(roots, 1, NOW - 10, cwd="/work/proj-b")
    db = OpenCodeDb(roots[OPENCODE].parent)
    session = db.session(work_dir="/work/proj-a", at=NOW - 20)
    session.user("Do the thing.")
    session.child()
    db.write()

    thread = opened(roots, tid(1), CODEX)
    row = opened(roots, session.id, OPENCODE)

    assert thread["reply"]["text"] == "Done."
    assert thread["resume"] == {"command": f"codex resume {tid(1)}", "folder": None}
    assert thread["folder"] == "/work/proj-b"
    assert row["resume"] == {"command": f"opencode --session {session.id}",
                             "folder": "/work/proj-a"}
    assert row["reply"] is None and len(row["subagents"]) == 1 and row["more"] == 0


# --- the resume commands ----------------------------------------------------------------------

def test_each_harness_has_its_resume_command():
    assert resume(CLAUDE, "abc", "/work/proj-a") == {"command": "claude --resume abc",
                                                     "folder": "/work/proj-a"}
    assert resume(CODEX, "abc", "/work/proj-a") == {"command": "codex resume abc",
                                                    "folder": None}
    assert resume(OPENCODE, "ses_1", "/work/proj-a") == {
        "command": "opencode --session ses_1", "folder": "/work/proj-a"}
    assert resume(PI, "abc", "/work/proj-a") == {"command": "pi --session abc",
                                                 "folder": "/work/proj-a"}


def test_an_id_a_shell_would_read_is_quoted():
    assert resume(CODEX, "a b; rm x")["command"] == "codex resume 'a b; rm x'"
    assert resume(CLAUDE, "it's", "/w")["command"] == "claude --resume 'it'\"'\"'s'"
    assert resume(CODEX, "") is None and resume(CODEX, None) is None


def test_a_command_that_needs_the_sessions_dir_is_not_given_without_it(roots):
    assert resume(CLAUDE, "abc") is None and resume(CLAUDE, "abc", "") is None
    assert resume(OPENCODE, "ses_1") is None
    assert resume(PI, "abc") is None and resume(PI, "abc", "") is None
    assert resume(CODEX, "abc") == {"command": "codex resume abc", "folder": None}

    silent = ClaudeTranscript(roots[CLAUDE], session_id=sid(1))
    silent.other("mode", mode="default")
    silent.write()
    headless = CodexRollout(roots[CODEX], thread_id=tid(1), meta=False)
    headless.user("Do the thing.")
    headless.write()

    row = opened(roots, sid(1))
    assert row["folder"] is None and row["resume"] is None
    thread = opened(roots, tid(1), CODEX)
    assert thread["folder"] is None
    assert thread["resume"] == {"command": f"codex resume {tid(1)}", "folder": None}


def test_an_opened_pi_session_resumes_in_its_headers_work_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    root = tmp_path / "agent" / "sessions"
    session = PiSession(root, session_id="pi-one", cwd="/work/proj-a", start=NOW - 60)
    session.user("Do the thing.")
    session.assistant("Done.")
    session.write()
    headless = PiSession(root, session_id="pi-two", cwd="/work/proj-b", start=NOW - 50)
    del headless.header["cwd"]
    headless.user("Do the thing.")
    headless.write()
    roots = {PI: root}

    row = opened(roots, "pi-one", PI)
    assert row["resume"] == {"command": "pi --session pi-one",
                             "folder": "/work/proj-a"}
    row = opened(roots, "pi-two", PI)
    assert row["folder"] is None and row["resume"] is None


def test_a_pi_session_pi_would_not_find_by_its_id_resumes_by_its_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    # Under a root of sessions' own, where Pi doesn't look for an id.
    elsewhere = tmp_path / "kept runs"
    session = PiSession(elsewhere, session_id="pi-one", cwd="/work/proj-a", start=NOW - 60)
    session.user("Do the thing.")
    session.write()

    row = opened({PI: elsewhere}, "pi-one", PI)
    assert row["resume"] == {"command": f"pi --session {shlex.quote(str(session.path))}",
                             "folder": "/work/proj-a"}


def test_a_pi_session_in_the_session_dir_pi_is_set_to_resumes_by_its_id(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    session = PiSession(tmp_path / "set", session_id="pi-one", cwd="/work/proj-a",
                        start=NOW - 60)
    session.user("Do the thing.")
    session.write()
    flat = session.path.parent
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(flat))
    assert opened({PI: flat}, "pi-one", PI)["resume"]["command"] == "pi --session pi-one"
    # The same file, with Pi set to look in another folder, is picked up by its path.
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(tmp_path / "other"))
    assert opened({PI: flat}, "pi-one", PI)["resume"]["command"] == (
        f"pi --session {shlex.quote(str(session.path))}")


def test_a_harness_left_out_of_the_table_is_rejected(roots, monkeypatch):
    monkeypatch.delitem(resume_module.LINES, CODEX)
    codex(roots, 1, NOW - 10)

    with pytest.raises(ValueError):
        resume(CODEX, "abc")
    with pytest.raises(ValueError):
        resume("other", "abc")
    with pytest.raises(ValueError):
        opened(roots, tid(1), CODEX)


# --- the sessions as one run ----------------------------------------------------------------

def test_the_newest_sessions_are_one_run_of_both_kinds_with_the_lists_counts(roots):
    claude(roots, 1, NOW - 10 * 60)
    claude(roots, 2, NOW - 20 * 60, program=True)
    codex(roots, 3, NOW - 3 * DAY, cwd="/work/proj-b")
    claude(roots, 4, NOW - 40 * DAY)
    cat = catalog(roots)

    answer = newest_sessions(cat, recent_s=HOUR, now=NOW, limit=3)

    assert [r["session"] for r in answer["rows"]] == [sid(1), sid(2), tid(3)]
    assert [r["recent"] for r in answer["rows"]] == [True, False, False]
    assert (answer["all"], answer["total"]) == (4, 4)
    assert answer["before"] == position(cat.gather().entries[2])
    whole = list_sessions(cat, recent_s=HOUR, now=NOW)
    for key in ("now", "today", "all", "total", "unreadable", "roots", "harnesses"):
        assert answer[key] == whole[key], key
    assert cat.head_reads == 4 and cat.tail_reads == 4

    some = newest_sessions(cat, recent_s=HOUR, now=NOW, harness=CLAUDE,
                           work_dir="/work/proj-a", since=NOW - DAY)
    assert [r["session"] for r in some["rows"]] == [sid(1), sid(2)]
    assert (some["total"], some["before"]) == (2, None)
    for limit in (0, -1, True, "3"):
        with pytest.raises(ValueError, match="limit is a number of sessions"):
            newest_sessions(cat, recent_s=HOUR, now=NOW, limit=limit)


# -- a harness that is not there, and a root that was not read ---------------------------------

@pytest.fixture
def bare_home(tmp_path, monkeypatch):
    """A home with no harness in it, and an environment that names no root."""
    home = tmp_path / "bare-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    return home


def test_a_machine_with_no_harness_answers_an_empty_list_and_no_failure(bare_home):
    answer = list_sessions(Catalog(), recent_s=HOUR, now=NOW)

    assert (answer["all"], answer["total"]) == (0, 0)
    assert answer["roots"] == [] and answer["harnesses"] == []
    assert answer["unreadable"] is None
    assert answer["groups"] == [{"key": RECENT, "count": 0, "rows": [], "before": None}]


def test_a_harness_that_is_not_there_has_no_row_and_no_failure(bare_home):
    claude({CLAUDE: bare_home / ".claude" / "projects"}, 1, NOW - 60)

    answer = list_sessions(Catalog(), recent_s=HOUR, now=NOW)

    assert answer["all"] == 1 and answer["roots"] == []
    assert answer["harnesses"] == [{"harness": CLAUDE, "count": 1}]
    assert answer["unreadable"] is None


def test_a_root_that_failed_has_no_count_and_no_zero(roots, tmp_path):
    claude(roots, 1, NOW - 60)
    roots[CODEX] = tmp_path / "nowhere"

    answer = list_sessions(Catalog(roots), recent_s=HOUR, now=NOW)

    assert [r["harness"] for r in answer["roots"]] == [CODEX]
    assert answer["harnesses"] == [{"harness": CLAUDE, "count": 1},
                                   {"harness": OPENCODE, "count": 0}]
    assert answer["unreadable"] is None


not_root = pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                              reason="Windows has no POSIX modes to take a read away with, "
                                     "and root lists a folder without permission")


@pytest.fixture
def locked():
    """`locked(path)` takes every permission off a folder until the test ends."""
    taken = []

    def lock(path):
        taken.append((path, path.stat().st_mode))
        path.chmod(0)

    yield lock
    for path, mode in reversed(taken):
        path.chmod(mode)


@not_root
def test_a_part_that_could_not_be_listed_is_said_beside_the_counts(roots, locked):
    claude(roots, 1, NOW - 60)
    hidden = claude(roots, 2, NOW - 120, project="-work-proj-b")
    locked(hidden.path.parent)

    answer = list_sessions(Catalog(roots), recent_s=HOUR, now=NOW)

    assert answer["all"] == 1
    assert answer["roots"] == [{"harness": CLAUDE, "root": str(roots[CLAUDE]),
                                "reason": None, "parts": 1}]
    assert answer["harnesses"][0] == {"harness": CLAUDE, "count": 1}


def test_a_root_that_failed_has_a_reason_and_no_number_of_parts(roots, tmp_path):
    roots[CODEX] = tmp_path / "nowhere"

    failed, = list_sessions(Catalog(roots), recent_s=HOUR, now=NOW)["roots"]

    assert failed["harness"] == CODEX and failed["reason"] and failed["parts"] is None


@not_root
def test_a_row_whose_subagents_dir_cannot_be_listed_has_no_count(roots, locked):
    t = ClaudeTranscript(roots[CLAUDE], session_id=sid(1), cwd="/work/proj-a")
    t.user("Do the thing.", origin="human")
    t.subagent("a0190b0000000001").user("look")
    changed_at(t.write(), NOW - 60)
    locked(t.path.with_suffix("") / "subagents")
    cat = Catalog(roots)

    row, = group(list_sessions(cat, recent_s=HOUR, now=NOW), RECENT)["rows"]
    opened = open_session(cat, harness=CLAUDE, session=sid(1), recent_s=HOUR, now=NOW)

    assert row["subagents"] is None
    assert opened["subagents"] is None and opened["more"] is None


@not_root
def test_an_opened_session_with_an_unlisted_part_does_not_count_what_is_left(roots,
                                                                             locked):
    t = ClaudeTranscript(roots[CLAUDE], session_id=sid(1), cwd="/work/proj-a")
    t.user("Do the thing.", origin="human")
    t.subagent("a0190b0000000001").user("look")
    changed_at(t.write(), NOW - 60)
    workflows = t.path.with_suffix("") / "subagents" / "workflows"
    workflows.mkdir()
    locked(workflows)

    opened = open_session(Catalog(roots), harness=CLAUDE, session=sid(1), recent_s=HOUR,
                          now=NOW)

    assert len(opened["subagents"]) == 1 and opened["more"] is None
