"""The one look (`moxi rounds find`): ideas, open and ended rounds, put-off items,
waiting small fixes and open questions together, ranked by matched words, capped at
eight rows with a total count, reading rounds' index in under a second on 1,000 rounds,
and `search`'s help beginning with "rulings only"."""

from __future__ import annotations

import json
import sqlite3
import time

import pytest

from moxi_rounds import (acts, asking, dropping, finding, folders, ideas, index, later,
                         log, opening, paths, ruling, small_fixes, state, switches)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

POINTER = "page:rounds/find-act-01@2026-01-02T03:04:05Z"
T0 = "2026-01-01T00:00:00Z"
T1 = "2026-01-02T00:00:00Z"
T2 = "2026-01-03T00:00:00Z"


@pytest.fixture
def workspace(tmp_path, add_project, monkeypatch, capsys):
    """Two scratch projects (`proj-a` and `proj-b`), with no live session stamp."""
    add_project("proj-a", notes_root=tmp_path / "notes-a")
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    monkeypatch.setattr(acts, "caller", lambda *a, **k: acts.NO_SESSION)
    monkeypatch.setattr(acts, "launch_id", lambda *a, **k: None)
    capsys.readouterr()
    return tmp_path


def find_json(capsys, *argv) -> dict:
    capsys.readouterr()
    code = main(["find", *argv, "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return json.loads(captured.out)


def find_text(capsys, *argv) -> str:
    capsys.readouterr()
    code = main(["find", *argv])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return captured.out


def add_idea(name: str, description: str, said: str, *, so_far: str | None = None,
             next_: str | None = None, new: bool = False, at: str = T1):
    return ideas.note(name, words_=ideas.Words(said, POINTER, typed=True),
                      by="an-agent", description=description, so_far=so_far,
                      next_=next_, new=new, at=at)


# -- finding every kind in one look ---------------------------------------------------------

def test_find_returns_ideas_rounds_put_off_fixes_and_questions_with_standing(
        workspace, capsys):
    add_idea("proj-a/audio-export", "Export audio streams cleanly",
             "I want audio export to keep metadata",
             so_far="first version settled", next_="does it need its own page?")
    opening.open_round("proj-a/audio-design", description="Audio pipeline redesign",
                       by="planner", flow="full", at=T0)
    opening.open_round("proj-a/audio-done", description="Finished audio codec",
                       by="planner", flow="fix", at=T0)
    log.append(log.round_log(workspace / "notes-a" / "rounds" / "audio-done"),
               "round.closed", {}, by="planner", at=T1)
    opening.open_round("proj-a/audio-dropped", description="Dropped audio experiment",
                       by="planner", flow="fix", at=T0)
    dropping.drop("proj-a/audio-dropped", by="operator", record="comms:12",
                  run_by="planner", at=T1)
    later.add("proj-a", "Revisit audio latency budget", until=["2028-01-15"],
              by="planner", at=T1)
    small_fixes.add("proj-a", "audio-clip", packages=["rounds"],
                    files_given=["src/audio.py"], text="Audio clips at fade-out",
                    by="planner", at=T1)
    asking.ask("proj-a", "Should audio default to mono?", origin="comms:15",
               by="scout", at=T1)
    asking.ask("proj-a/audio-design", "Which audio samplerate?", origin="comms:16",
               by="scout", at=T1)

    found = find_json(capsys, "audio")
    by_name = {hit["name"]: hit for hit in found["hits"]}

    assert by_name["proj-a/audio-export"]["kind"] == finding.IDEA
    assert (by_name["proj-a/audio-export"]["standing"]
            == "idea: first version settled. Next: does it need its own page?")

    assert by_name["proj-a/audio-design"]["kind"] == finding.ROUND
    assert by_name["proj-a/audio-design"]["standing"] == "being designed, waits for you: Q1"

    assert by_name["proj-a/audio-done"]["kind"] == finding.ROUND
    assert by_name["proj-a/audio-done"]["standing"] == "done"

    assert by_name["proj-a/audio-dropped"]["kind"] == finding.ROUND
    assert by_name["proj-a/audio-dropped"]["standing"].startswith("dropped")

    assert by_name["proj-a:D1"]["kind"] == finding.LATER
    assert "put off" in by_name["proj-a:D1"]["standing"]
    assert "Revisit audio latency budget" in by_name["proj-a:D1"]["standing"]

    assert by_name["proj-a:audio-clip"]["kind"] == finding.FIX
    assert "waiting small fix (rounds)" in by_name["proj-a:audio-clip"]["standing"]

    assert by_name["proj-a:P1"]["kind"] == finding.QUESTION
    assert "open question, waits for you" in by_name["proj-a:P1"]["standing"]

    assert by_name["proj-a/audio-design:Q1"]["kind"] == finding.QUESTION
    assert "open question on proj-a/audio-design" in by_name["proj-a/audio-design:Q1"]["standing"]
    assert found["total"] == 8 and found["count"] == 8


def test_find_searches_all_projects_or_one_with_project_flag(workspace, capsys):
    add_idea("proj-a/voice-note", "Voice memo capture", "capture voice notes")
    add_idea("proj-b/voice-ring", "Voice ring alerts", "ring on voice alerts")

    all_hits = find_json(capsys, "voice")
    assert {hit["name"] for hit in all_hits["hits"]} == {
        "proj-a/voice-note", "proj-b/voice-ring"}
    assert all_hits["project"] is None

    one_proj = find_json(capsys, "voice", "--project", "proj-a")
    assert [hit["name"] for hit in one_proj["hits"]] == ["proj-a/voice-note"]
    assert one_proj["project"] == "proj-a"

    text = find_text(capsys, "voice", "--project", "proj-a")
    assert "1 match found in proj-a\n" in text


def test_find_matches_any_word_ranks_most_matches_first_and_caps_at_eight(
        workspace, capsys):
    add_idea("proj-a/one-hit", "Alpha only", "alpha")
    add_idea("proj-a/two-hits", "Alpha beta together", "alpha beta")
    add_idea("proj-a/three-hits", "Alpha beta gamma all", "alpha beta gamma")
    for n in range(1, 9):
        add_idea(f"proj-a/extra-{n}", f"Gamma filler {n}", f"gamma {n}", new=True)

    found = find_json(capsys, "alpha", "beta", "gamma")
    names = [hit["name"] for hit in found["hits"]]

    assert found["count"] == 8 and found["total"] == 11
    assert names[:3] == ["proj-a/three-hits", "proj-a/two-hits", "proj-a/one-hit"] or (
        names[:2] == ["proj-a/three-hits", "proj-a/two-hits"])
    assert len(found["hits"][0]["matched"]) == 3
    assert len(found["hits"][1]["matched"]) == 2
    assert len(found["hits"][2]["matched"]) == 1

    text = find_text(capsys, "alpha", "beta", "gamma")
    assert text.splitlines()[-1] == "showing 8 of 11 matches"


def test_find_searches_notes_rulings_questions_and_folds_case_and_accents(
        workspace, capsys):
    add_idea("proj-a/first-idea", "Short title", "initial words",
             so_far="café prototype", next_="check latency")
    ideas.note("proj-a/first-idea",
               words_=ideas.Words("second visit mentions marmalade", POINTER, typed=True),
               by="an-agent")
    opening.open_round("proj-a/ruled-one", description="Neutral title", by="planner",
                       flow="fix")
    ruling.rule("proj-a/ruled-one", text="Keep the kaleidoscope palette.",
                said="use bright prism colours", record="comms:21", by="planner",
                tags=["spectrum"])

    # Earlier note's words and accented words match.
    assert [h["name"] for h in find_json(capsys, "CAFE")["hits"]] == ["proj-a/first-idea"]
    assert [h["name"] for h in find_json(capsys, "marmalade")["hits"]] == ["proj-a/first-idea"]
    # Ruling text, ruling tags and operator's said words all match.
    assert [h["name"] for h in find_json(capsys, "kaleidoscope")["hits"]] == ["proj-a/ruled-one"]
    assert [h["name"] for h in find_json(capsys, "prism")["hits"]] == ["proj-a/ruled-one"]
    assert [h["name"] for h in find_json(capsys, "spect")["hits"]] == ["proj-a/ruled-one"]


def test_find_shows_landed_still_off_standing(workspace, capsys):
    opening.open_round("proj-a/grouped-fixes", description="Group small fixes",
                       by="planner", flow="fix")
    round_log = log.round_log(workspace / "notes-a" / "rounds" / "grouped-fixes")
    log.append(round_log, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "fixes-1"}, by="planner")
    switches.record("proj-a/grouped-fixes", key="rounds:small_fixes",
                    how="turn on in config", needs="operator", stage="B1", by="builder")
    log.append(round_log, "round.closed", {}, by="planner", at=T2)

    found = find_json(capsys, "grouped")
    (hit,) = found["hits"]
    assert hit["name"] == "proj-a/grouped-fixes"
    assert "landed" in hit["standing"] and "still off: rounds:small_fixes" in hit["standing"]


def test_find_excludes_taken_off_and_landed_small_fixes(workspace, capsys):
    small_fixes.add("proj-a", "still-waits", packages=["rounds"],
                    files_given=["src/a.py"], text="Zircon waiting fault", by="planner")
    small_fixes.add("proj-a", "removed-fix", packages=["rounds"],
                    files_given=["src/b.py"], text="Zircon removed fault", by="planner")
    small_fixes.take_off("proj-a", "removed-fix", reason="duplicate", by="planner")

    found = find_json(capsys, "zircon")
    assert [hit["name"] for hit in found["hits"]] == ["proj-a:still-waits"]


def test_find_with_no_words_returns_newest_ideas_and_refuses_bad_inputs(
        workspace, capsys):
    add_idea("proj-a/older-idea", "Older idea", "older", at=T0)
    add_idea("proj-a/newer-idea", "Newer idea", "newer", at=T2)
    opening.open_round("proj-a/not-an-idea", description="Open round", by="planner")

    found = find_json(capsys)
    assert [hit["name"] for hit in found["hits"]] == [
        "proj-a/newer-idea", "proj-a/older-idea"]

    with pytest.raises(BadArgument):
        finding.find("... --")
    with pytest.raises(Refused):
        finding.find("voice", project="proj-a/older-idea")


def test_find_refreshes_stale_index_rows(workspace, capsys):
    add_idea("proj-a/stale-idea", "Stale obsidian entry", "obsidian")
    with sqlite3.connect(paths.index_file()) as conn:
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
        conn.execute("DELETE FROM words")

    found = find_json(capsys, "obsidian")
    assert [hit["name"] for hit in found["hits"]] == ["proj-a/stale-idea"]
    with sqlite3.connect(paths.index_file()) as conn:
        assert {row[0] for row in conn.execute("SELECT derived FROM logs")} == {
            index.DERIVED}


# -- search help begins with "rulings only" ------------------------------------------------

def test_search_help_begins_with_rulings_only(capsys):
    assert main(["search", "--help"]) == 0
    out = capsys.readouterr().out
    assert "rulings only" in out
    after_usage = out.split("\n\n", 1)[1].lstrip()
    assert after_usage.startswith("rulings only")

    assert main(["--help"]) == 0
    top = capsys.readouterr().out
    search_line = next(line for line in top.splitlines() if line.lstrip().startswith("search"))
    assert "rulings only" in search_line


# -- performance on 1,000 rounds ------------------------------------------------------------

def test_find_runs_in_under_a_second_on_1000_rounds_without_reading_logs(
        workspace, monkeypatch):
    rounds_dir = workspace / "notes-a" / "rounds"
    rounds_dir.mkdir(parents=True, exist_ok=True)
    # Create 1,000 round logs directly and index them once.
    for n in range(1000):
        slug = f"round-{n:04d}"
        round_dir = rounds_dir / slug
        round_dir.mkdir()
        log_path = log.round_log(round_dir)
        is_idea = n % 5 == 0
        opened = {
            "v": 1, "n": 1, "at": T0, "actor": "planner", "type": "round.opened",
            "description": f"Synthetic work item number {n}"
                           + (" target-needle-quasar" if n in (42, 500, 999) else ""),
            "flow": "full", "steps": [{"step": "design", "by": "planner"}],
            **({"idea": True, "whose": "person"} if is_idea else {}),
        }
        lines = [json.dumps(opened)]
        if is_idea:
            lines.append(json.dumps({
                "v": 1, "n": 2, "at": T1, "actor": "planner", "type": "idea.noted",
                "said": f"words for idea {n}", "record": POINTER, "typed": True,
            }))
        elif n % 3 == 0:
            lines.append(json.dumps({
                "v": 1, "n": 2, "at": T1, "actor": "planner", "type": "round.closed",
            }))
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    home = folders.home("proj-a")
    index.rebuild([home])

    # Prove `find` reads rounds' index and never reads any of the 1,000 round logs.
    def no_log_read(*args, **kwargs):
        raise AssertionError("find must read the index, not the round logs")

    monkeypatch.setattr(log, "read", no_log_read)
    monkeypatch.setattr(log, "read_round", no_log_read)

    started = time.perf_counter()
    found = finding.find(["target", "needle", "quasar"])
    elapsed_s = time.perf_counter() - started

    assert elapsed_s < 1.0, f"find took {elapsed_s:.3f}s on 1,000 rounds"
    assert found.total == 3
    assert {hit.name for hit in found.hits} == {
        "proj-a/round-0042", "proj-a/round-0500", "proj-a/round-0999"}


# -- doubles: refusal, both sides of the line, --new, and list --ideas ----------------------

def test_double_look_refuses_above_half_and_allows_at_or_below_half(workspace, capsys):
    # Standing entry has words: voice, package, talk, plugin.
    add_idea("proj-a/voice-package", "The talk plugin as a package",
             "make talk plugin a package")

    # 4 content words, 3 shared (3/4 > 1/2): refused, naming the existing entry.
    assert main(["idea", "proj-a/plugin-talk", "--description",
                 "voice package talk migration", "--said", "try again"]) == 3
    err = capsys.readouterr().err
    assert "This looks like proj-a/voice-package" in err
    assert "moxi rounds idea proj-a/voice-package --said TEXT" in err
    assert "--new" in err
    assert not (workspace / "notes-a" / "rounds" / "plugin-talk").exists()

    # 4 content words, 2 shared (2/4 == 1/2, not most): allowed.
    assert main(["idea", "proj-a/voice-theme", "--description",
                 "voice plugin dark palette", "--said", "dark palette"]) == 0
    assert (workspace / "notes-a" / "rounds" / "voice-theme").exists()

    # 3 content words, 2 shared (2/3 > 1/2): refused.
    assert main(["idea", "proj-a/talk-box", "--description",
                 "talk plugin", "--said", "box"]) == 3
    assert "This looks like proj-a/voice-package" in capsys.readouterr().err

    # 3 content words, 1 shared (1/3 <= 1/2): allowed.
    assert main(["idea", "proj-a/export-colour", "--description",
                 "package colour export", "--said", "colours"]) == 0
    assert (workspace / "notes-a" / "rounds" / "export-colour").exists()


def test_double_look_checks_open_rounds_and_ignores_ended_or_other_project(
        workspace, capsys):
    opening.open_round("proj-a/voice-design", description="Voice package design work",
                       by="planner", flow="full")
    opening.open_round("proj-a/retired-widget", description="Cobalt widget archive",
                       by="planner", flow="fix")
    dropping.drop("proj-a/retired-widget", by="operator", record="comms:22",
                  run_by="planner")
    add_idea("proj-b/other-voice", "Voice package design work", "same in proj-b")

    # Open round in same project refuses with standing and show command.
    assert main(["idea", "proj-a/voice-again", "--description",
                 "Voice package design", "--said", "voice"]) == 3
    err = capsys.readouterr().err
    assert "This looks like proj-a/voice-design, being designed." in err
    assert "moxi rounds show proj-a/voice-design" in err

    # --new goes past the double check.
    assert main(["idea", "proj-a/voice-again", "--description",
                 "Voice package design", "--said", "voice", "--new"]) == 0
    assert (workspace / "notes-a" / "rounds" / "voice-again").exists()

    # --new is refused on an existing idea.
    assert main(["idea", "proj-a/voice-again", "--said", "more", "--new"]) == 2

    # A dropped round in the same project does not stand, so no refusal.
    assert main(["idea", "proj-a/new-widget", "--description",
                 "Cobalt widget archive", "--said", "fresh try"]) == 0

    # Different project does not conflict either.
    assert main(["idea", "proj-b/fresh-cobalt", "--description",
                 "Cobalt widget archive", "--said", "in proj-b"]) == 0


def test_list_ideas_marks_two_doubles_written_before(workspace, capsys):
    add_idea("proj-a/voice-one", "The talk plugin as a package", "first mention")
    add_idea("proj-a/voice-two", "The talk plugin as a package", "written meanwhile",
             new=True)
    add_idea("proj-a/unrelated-export", "Export spreadsheets with colours", "spreadsheets")
    capsys.readouterr()

    assert main(["list", "--ideas"]) == 0
    out = capsys.readouterr().out
    lines = {line.split()[0]: line for line in out.splitlines()}
    assert "looks like: proj-a/voice-two" in lines["proj-a/voice-one"]
    assert "looks like: proj-a/voice-one" in lines["proj-a/voice-two"]
    assert "looks like:" not in lines["proj-a/unrelated-export"]

    assert main(["list", "--ideas", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    by_name = {row["name"]: row for row in data["rounds"]}
    assert by_name["proj-a/voice-one"]["doubles"] == ["proj-a/voice-two"]
    assert by_name["proj-a/voice-two"]["doubles"] == ["proj-a/voice-one"]
    assert by_name["proj-a/unrelated-export"]["doubles"] == []
