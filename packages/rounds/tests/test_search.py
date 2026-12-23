"""The ruling search: what matches (words as prefixes, folded; every word; tags by any;
words or tags; untagged), what stands (a replaced ruling found as what stands in its
place, one taken back left out, `--all`), which logs are read and in what order, the
hits' ids and data, the refusals, the index it reads, `list --tags` and the note that
names a tag new to a project."""

from __future__ import annotations

import json
import sqlite3

import pytest

from moxi_rounds import (asking, dropping, folders, index, log, opening, paths,
                         searching, state)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument

PROJECT = "proj-a"
A = "proj-a/a-round"
B = "proj-a/b-round"
SAID = "the operator's words"
T0 = "2026-01-01T00:00:00Z"
T1 = "2026-01-02T00:00:00Z"
T2 = "2026-01-03T00:00:00Z"


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of `proj-a`, with `b-round` opened before `a-round`, so the
    order they opened in is not the order of their names."""
    add_project(PROJECT, notes_root=tmp_path / "notes")
    opening.open_round(B, description="the first round opened", by="planner",
                       flow="fix", at=T0)
    opening.open_round(A, description="the second round opened", by="planner",
                       flow="fix", at=T1)
    capsys.readouterr()
    return tmp_path / "notes" / "rounds"


def rule(target, *argv):
    return main(["rule", target, *argv, "--record", "comms:12"])


def worded(target, text, *argv):
    assert rule(target, "--text", text, "--said", SAID, *argv) == 0


def ask(target, text, **more):
    return asking.ask(target, text, origin="comms:11", by="scout", **more).id


def search(capsys, *argv):
    capsys.readouterr()
    code = main(["search", *argv, "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return json.loads(captured.out)


def ids(capsys, *argv):
    return [hit["id"] for hit in search(capsys, PROJECT, *argv)["hits"]]


def printed(capsys, *argv):
    capsys.readouterr()
    code = main(list(argv))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return captured.out


# -- words ---------------------------------------------------------------------------------

def test_a_query_word_matches_the_start_of_a_word(rounds, capsys):
    worded(A, "Every ruling carries tags.")

    assert ids(capsys, "tag") == ids(capsys, "carr", "rul") == [f"{A}:C1"]
    assert ids(capsys, "ags") == ids(capsys, "tagsx") == []


def test_case_and_accents_are_folded_on_both_sides(rounds, capsys):
    worded(A, "Le café est fermé l'Été.")

    assert ids(capsys, "CAFE", "Fermé") == ids(capsys, "ete") == [f"{A}:C1"]
    assert ids(capsys, "Ét") == [f"{A}:C1"]


def test_a_ruling_matches_only_when_every_word_does(rounds, capsys):
    worded(A, "The trace check counts rows.")
    worded(A, "The trace is printed.")

    assert ids(capsys, "trace") == [f"{A}:C1", f"{A}:C2"]
    assert ids(capsys, "trace", "check") == [f"{A}:C1"]
    assert ids(capsys, "trace check") == [f"{A}:C1"]


def test_words_match_the_tags_and_the_answered_questions_sentence_not_said(rounds,
                                                                         capsys):
    question = ask(A, "Where do the pages live?")
    assert rule(A, question, "--text", "In the shell.", "--said",
                "the operator said marmalade") == 0
    worded(A, "Something else.", "--tags", "page-acts")

    assert ids(capsys, "pages", "live") == [f"{A}:C1"]
    assert ids(capsys, "acts") == [f"{A}:C2"]
    assert ids(capsys, "marmalade") == []


# -- tags, words or tags, untagged ----------------------------------------------------------

def test_tags_match_a_ruling_carrying_any_of_them(rounds, capsys):
    worded(A, "One.", "--tags", "comms")
    worded(A, "Two.", "--tags", "page-acts,ui")
    worded(A, "Three.", "--tags", "other")

    assert ids(capsys, "--tags", "comms,ui") == [f"{A}:C1", f"{A}:C2"]
    assert ids(capsys, "--tags", "comm") == []


def test_words_and_tags_given_both_find_a_ruling_matching_either(rounds, capsys):
    worded(A, "Words about the gate.")
    worded(A, "Unrelated.", "--tags", "comms")
    worded(A, "Neither.")

    assert ids(capsys, "gate", "--tags", "comms") == [f"{A}:C1", f"{A}:C2"]


def test_untagged_lists_every_ruling_of_substance_that_stands_with_no_tags(rounds,
                                                                         capsys):
    worded(A, "Untagged one.")
    worded(A, "Tagged.", "--tags", "comms")
    worded(A, "Replaced.")
    worded(A, "Replacing.", "--supersedes", "C3")
    question = ask(A, "Park it?")
    assert rule(A, f"park:{question}") == 0
    worded(PROJECT, "A standing one.")

    assert ids(capsys, "--untagged") == ["S1", f"{A}:C1", f"{A}:C4"]


# -- what stands -----------------------------------------------------------------------------

def test_a_replaced_ruling_is_found_as_what_stands_in_its_place_once(rounds, capsys):
    worded(A, "Alpha first.")
    worded(A, "Beta second.", "--supersedes", "C1")
    worded(A, "Gamma third, alpha again.", "--supersedes", "C2")

    assert ids(capsys, "alpha") == [f"{A}:C3"]
    assert ids(capsys, "beta") == [f"{A}:C3"]
    [hit] = search(capsys, PROJECT, "beta")["hits"]
    assert hit["text"] == "Gamma third, alpha again."
    assert (hit["replaced_by"], hit["revoked_by"]) == (None, None)


def test_a_ruling_replaced_by_its_tags_alone_is_found_as_what_stands(rounds, capsys):
    worded(A, "Old.", "--tags", "comms")
    worded(A, "New.", "--supersedes", "C1")

    assert ids(capsys, "--tags", "comms") == [f"{A}:C2"]
    assert ids(capsys, "--untagged") == [f"{A}:C2"]


def test_a_ruling_taken_back_is_left_out_and_so_is_a_chain_ending_in_one(rounds,
                                                                       capsys):
    worded(A, "Delta.")
    assert rule(A, "revoke:C1") == 0
    worded(A, "Epsilon.")
    worded(A, "Zeta.", "--supersedes", "C3")
    assert rule(A, "revoke:C4") == 0

    assert ids(capsys, "delta") == ids(capsys, "epsilon") == ids(capsys, "zeta") == []


def test_all_lists_replaced_and_taken_back_rulings_marked_with_what_did_it(rounds,
                                                                         capsys):
    worded(A, "Alpha first.")
    worded(A, "Alpha second.", "--supersedes", "C1")
    worded(A, "Alpha dropped.")
    assert rule(A, "revoke:C3") == 0

    found = search(capsys, PROJECT, "alpha", "--all")

    assert [(hit["id"], hit["replaced_by"], hit["revoked_by"])
            for hit in found["hits"]] == [
        (f"{A}:C1", f"{A}:C2", None), (f"{A}:C2", None, None),
        (f"{A}:C3", None, f"{A}:C4")]
    assert found["all"] is True
    out = printed(capsys, "search", PROJECT, "alpha", "--all")
    assert f"  replaced by {A}:C2\n" in out
    assert f"  taken back by {A}:C4\n" in out
    assert out.endswith("3 rulings found in proj-a\n")


def test_acts_on_the_process_are_not_found(rounds, capsys):
    question = ask(A, "Should the widget glow?")
    assert rule(A, f"park:{question}") == 0
    other = ask(A, "Should the gadget hum?")
    assert rule(A, f"withdraw:{other}") == 0

    assert ids(capsys, "widget") == ids(capsys, "gadget") == ids(capsys, "park") == []
    assert ids(capsys, "--untagged") == ids(capsys, "--untagged", "--all") == []


# -- the logs read, their order and the hits -----------------------------------------------

def test_the_register_comes_first_then_the_rounds_by_when_they_opened(rounds, capsys):
    worded(A, "Order in a.")
    worded(B, "Order in b.")
    worded(PROJECT, "Order in the register.")
    worded(A, "Order in a again.")

    assert ids(capsys, "order") == ["S1", f"{B}:C1", f"{A}:C1", f"{A}:C2"]


@pytest.mark.parametrize("how", [state.CLOSED, state.DROPPED])
def test_a_round_that_ended_is_searched_and_shows_its_status(rounds, capsys, how):
    worded(B, "Ended words.")
    if how == state.DROPPED:
        dropping.drop(B, by="operator", record="comms:30", run_by="planner")
    else:
        log.append(log.round_log(rounds / "b-round"), f"round.{how}", {}, by="planner")
    worded(A, "Open words.")

    found = search(capsys, PROJECT, "words")["hits"]

    assert [(hit["id"], hit["status"]) for hit in found] == [
        (f"{B}:C1", how), (f"{A}:C1", state.OPEN)]


def test_a_hit_carries_its_data_in_json(rounds, capsys):
    question = ask(A, "Which colour is the sky?", options=("a=blue", "b=grey"))
    assert rule(A, question, "--chose", "a", "--said", SAID, "--tags", "sky") == 0
    worded(PROJECT, "A register ruling.", "--tags", "rulings")

    found = search(capsys, PROJECT, "--tags", "sky,rulings")

    assert found["query"] == {"words": [], "tags": ["sky", "rulings"], "untagged": False}
    register, answer = found["hits"]
    assert register["id"] == "S1"
    assert (register["status"], register["log"]) == ("register", PROJECT)
    assert register["question"] is None
    assert answer == {
        "id": f"{A}:C1", "log": A, "status": "open", "tags": ["sky"],
        "text": "blue", "at": answer["at"], "record": "comms:12", "said": SAID,
        "said_from": "message", "question": {"id": "Q1", "text": "Which colour is the sky?"},
        "replaced_by": None, "revoked_by": None}
    assert answer["at"]
    assert found["count"] == 2


def test_a_hit_says_where_its_words_came_from_in_json(rounds, capsys):
    assert main(["rule", A, "--text", "Typed words.", "--said", SAID,
                 "--record", "https://example.test/said"]) == 0
    worded(A, "Copied words.")
    log.append(log.round_log(rounds / "a-round"), "ruling.recorded",
               {"id": "C3", "text": "Older words.", "record": "comms:12",
                "kind": "substance", "stages": "all", "said": SAID}, by="planner")

    found = search(capsys, PROJECT, "words")["hits"]

    assert [(hit["text"], hit["said"], hit["said_from"]) for hit in found] == [
        ("Typed words.", SAID, "typed"), ("Copied words.", SAID, "message"),
        ("Older words.", SAID, None)]


def test_the_text_output_is_a_block_per_hit_and_a_count(rounds, capsys):
    worded(PROJECT, "Standing words.", "--tags", "comms")
    worded(A, "Round words.")

    assert printed(capsys, "search", PROJECT, "words") == (
        "S1   register   tags: comms\n"
        "  Standing words.\n"
        f"{A}:C1   open   tags: none\n"
        "  Round words.\n"
        "2 rulings found in proj-a\n")
    assert printed(capsys, "search", PROJECT, "nothing") == "0 rulings found in proj-a\n"


# -- refusals ------------------------------------------------------------------------------

@pytest.mark.parametrize("argv", [["..."], ["--", "-- !!"], [""]])
def test_words_that_cut_to_nothing_are_refused_with_the_fix(rounds, capsys, argv):
    assert main(["search", PROJECT, *argv]) == 2
    err = capsys.readouterr().err
    assert "hold no letter or digit" in err
    assert searching.NO_WORDS_FIX in err


def test_a_search_with_nothing_to_search_by_is_refused(rounds, capsys):
    assert main(["search", PROJECT]) == 2
    assert searching.NOTHING_FIX in capsys.readouterr().err
    assert main(["search", PROJECT, "--tags", ""]) == 2
    assert "--tags names no tag" in capsys.readouterr().err
    assert main(["search", PROJECT, "--tags", "Comms"]) == 2


def test_a_round_is_refused_with_its_project_named(rounds, capsys):
    assert main(["search", A, "words"]) == 3
    assert "moxi rounds search proj-a" in capsys.readouterr().err


def test_has_words_and_query():
    assert searching.has_words("trace check")
    assert searching.has_words("é")
    assert not searching.has_words("... --")
    assert not searching.has_words("")
    assert not searching.has_words(None)
    assert searching.query(["Trace", "CHECK"]) == searching.Query(("trace", "check"))
    assert searching.query("a b a", ["x"]) == searching.Query(("a", "b"), ("x",))
    assert searching.query(untagged=True) == searching.Query(untagged=True)
    with pytest.raises(BadArgument):
        searching.query([], [])


# -- the index -----------------------------------------------------------------------------

def test_the_index_keeps_kind_tags_the_questions_sentence_and_what_was_replaced(
        rounds):
    question = ask(A, "Where?")
    assert rule(A, question, "--text", "Here.", "--said", SAID, "--tags", "place") == 0
    worded(A, "Old.", "--tags", "old")
    worded(A, "New.", "--supersedes", "C2")

    home = folders.home(PROJECT)
    kept = {item.id: item.body for item in
            index.read(home.project, home.rounds_dir, "a-round").of(index.STANDING)}

    assert set(kept) == {"C1", "C3"}
    assert (kept["C1"]["kind"], kept["C1"]["tags"], kept["C1"]["asked"]) == (
        "substance", ["place"], "Where?")
    assert kept["C3"]["replaced"] == [
        {"id": "C2", "text": "Old.", "tags": ["old"], "asked": None}]
    assert "replaced" not in kept["C1"]


def test_rows_of_an_older_derivation_are_made_again_by_the_search(rounds, capsys):
    worded(A, "Indexed words.", "--tags", "comms")
    with sqlite3.connect(paths.index_file()) as conn:
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
        conn.execute("UPDATE items SET body = '{}' WHERE kind = 'standing'")

    assert ids(capsys, "indexed", "--tags", "comms") == [f"{A}:C1"]

    with sqlite3.connect(paths.index_file()) as conn:
        assert {derived for (derived,) in conn.execute("SELECT derived FROM logs")} == {
            index.DERIVED}
        [(body,)] = conn.execute("SELECT body FROM items WHERE kind = 'standing' "
                                 "AND slug = 'a-round'").fetchall()
    assert json.loads(body)["tags"] == ["comms"]


def test_with_no_index_the_logs_answer_the_same(rounds, capsys):
    worded(PROJECT, "Same words.")
    worded(A, "Same words, replaced.")
    worded(A, "Other.", "--supersedes", "C1")
    with_index = ids(capsys, "same")
    paths.index_file().unlink()

    home = folders.home(PROJECT)
    found = searching.search(PROJECT, searching.query("same"), refresh=False)
    assert list(found.ids) == with_index == ["S1", f"{A}:C2"]
    assert not paths.index_file().exists()
    logs = searching.search_logs(home.project, home.rounds_dir, searching.query("same"))
    assert logs.ids == found.ids
    assert not paths.index_file().exists()


def test_search_logs_reads_the_logs_as_they_stand_and_writes_nothing(rounds):
    worded(A, "Gate words.")
    home = folders.home(PROJECT)
    before = paths.index_file().read_bytes()
    log.append(log.round_log(rounds / "a-round"), "ruling.recorded",
               {"id": "C2", "text": "Gate words, appended by hand.",
                "record": "comms:13", "kind": "substance", "stages": "all"},
               by="planner")

    found = searching.search_logs(home.project, home.rounds_dir,
                                  searching.query("gate"))

    assert found.ids == (f"{A}:C1", f"{A}:C2")
    assert [hit.data()["said"] for hit in found.hits] == [SAID, None]
    assert paths.index_file().read_bytes() == before


def test_a_log_that_cant_be_read_is_named_and_the_rest_searched(rounds, capsys):
    worded(A, "Readable words.")
    worded(B, "Broken words.")
    with open(log.round_log(rounds / "b-round"), "ab") as fh:
        fh.write(b"not json\n")

    found = search(capsys, PROJECT, "words")

    assert [hit["id"] for hit in found["hits"]] == [f"{A}:C1"]
    assert len(found["unreadable"]) == 1
    assert "b-round" in found["unreadable"][0]


# -- list --tags ---------------------------------------------------------------------------

def test_list_tags_counts_the_rulings_and_questions_carrying_each(rounds, capsys):
    worded(A, "One.", "--tags", "comms,ui")
    worded(A, "Two.", "--tags", "comms")
    worded(A, "Three.", "--supersedes", "C2", "--tags", "comms")
    worded(PROJECT, "Four.", "--tags", "comms")
    ask(B, "Asked?", tags=["asked-only", "ui"])

    assert printed(capsys, "list", PROJECT, "--tags") == (
        "proj-a\n"
        "  asked-only   1 question\n"
        "  comms        4 rulings\n"
        "  ui           1 ruling, 1 question\n")
    found = json.loads(printed(capsys, "list", "--tags", "--json"))
    assert found["projects"] == [{"project": PROJECT, "tags": [
        {"tag": "asked-only", "rulings": 0, "questions": 1},
        {"tag": "comms", "rulings": 4, "questions": 0},
        {"tag": "ui", "rulings": 1, "questions": 1}]}]


def test_list_tags_says_when_none_is_in_use_and_refuses_a_round(rounds, capsys):
    assert printed(capsys, "list", PROJECT, "--tags") == "no tag is in use in proj-a\n"
    assert main(["list", A, "--tags"]) == 3
    assert main(["list", PROJECT, "--tags", "--questions"]) == 2


# -- the note on a new tag -----------------------------------------------------------------

def notes(capsys):
    return [line for line in capsys.readouterr().err.splitlines() if "is new to" in line]


def test_rule_notes_a_tag_new_to_the_project(rounds, capsys):
    capsys.readouterr()
    worded(A, "One.", "--tags", "comms,ui")
    assert notes(capsys) == [
        "moxi rounds rule: note: the tag comms is new to proj-a; moxi rounds list "
        "proj-a --tags lists the tags in use",
        "moxi rounds rule: note: the tag ui is new to proj-a; moxi rounds list "
        "proj-a --tags lists the tags in use"]

    worded(PROJECT, "Two.", "--tags", "comms,register")
    assert [line.split(" the tag ")[1].split()[0] for line in notes(capsys)] == [
        "register"]


def test_a_tag_a_question_carries_is_not_new_to_its_answer(rounds, capsys):
    question = ask(A, "Which?", tags=["picked"])
    capsys.readouterr()

    assert rule(A, question, "--text", "This.", "--said", SAID) == 0

    assert notes(capsys) == []


def test_mark_notes_a_tag_new_to_the_project_and_not_one_it_had(rounds, capsys):
    worded(A, "One.", "--tags", "comms")
    worded(B, "Two.")
    capsys.readouterr()

    assert main(["mark", B, "C1", "--tags", "comms,fresh"]) == 0
    assert notes(capsys) == [
        "moxi rounds mark: note: the tag fresh is new to proj-a; moxi rounds list "
        "proj-a --tags lists the tags in use"]

    assert main(["mark", B, "C1", "--tags", "fresh,comms"]) == 0
    assert notes(capsys) == []
