"""The rulings made since a question was asked, carried on each open question: which
count for a round's question and for one on a project's list, which are left out, the
newest few and the line that says them."""

from __future__ import annotations

from test_list import (  # noqa: F401 -- the fixture
    A, B, OTHER, T1, T2, T3, T4, T5, T6, THIRD, ask, data, printed, rounds, rule)

from moxi_rounds import corrections, folders, index, since


def since_of(capsys, holder, question_id):
    found = data(capsys, "--waiting")
    return next(one["since"] for one in found["open"]
                if (one["holder"], one["id"]) == (holder, question_id))


def ids(found):
    return [(one["holder"], one["id"]) for one in found["newest"]]


def test_a_rounds_question_carries_its_rounds_and_its_projects_rulings_made_since(
        rounds, capsys):
    rule(text="Before it was asked.", at=T1)
    ask(at=T2)
    rule(text="The round's own.", at=T3)
    rule("proj-a", text="The project's standing one.", at=T4)
    rule(B, text="Another round's.", at=T5)

    found = since_of(capsys, A, "Q1")

    assert found["count"] == 2
    assert ids(found) == [("proj-a", "S1"), (A, "C2")]
    assert found["newest"][0]["text"] == "The project's standing one."


def test_a_lists_question_carries_the_projects_rulings_and_those_of_rounds_naming_it(
        rounds, capsys):
    ask("proj-a", text=THIRD, at=T1)
    rule("proj-a", text="A standing ruling.", at=T2)
    rule(A, text="Rows keep their format, as P1 asked.", at=T3)
    rule(B, text="Says moxi P1 is settled.", at=T4)
    rule(B, text="Names P12, not the question.", at=T5)
    rule(A, text="Names nothing.", at=T6)

    found = since_of(capsys, "proj-a", "P1")

    assert ids(found) == [(B, "C1"), (A, "C1"), ("proj-a", "S1")]
    assert found["count"] == 3


def test_a_ruling_replaced_or_taken_back_and_one_that_only_moves_the_process_are_left_out(
        rounds, capsys):
    ask(at=T1)
    ask(text=OTHER, at=T1)
    rule(text="First word.", at=T2)
    rule(text="Second word.", supersedes="C1", at=T3)
    rule(text="Taken back.", at=T3)
    rule(item="revoke:C3", at=T4)
    rule(item="park:Q2", until="B2", at=T5)

    found = since_of(capsys, A, "Q1")

    assert ids(found) == [(A, "C2")]


def test_an_answer_to_another_question_counts_and_a_narrowing_does_not(
        rounds, capsys):
    ask(at=T1)
    ask(text=OTHER, at=T1)
    ask(text=THIRD, at=T1)
    rule(item="Q2", text="The status line is not the place.", at=T2)
    rule(item="narrow:Q1=B2", at=T3)

    found = since_of(capsys, A, "Q1")

    assert ids(found) == [(A, "C1")]


def test_the_newest_three_are_carried_and_the_rest_counted(rounds, capsys):
    ask(at=T1)
    for n, at in enumerate((T2, T3, T4, T5, T6), start=1):
        rule(text=f"Ruling {n}." + " long" * (40 if n == 5 else 0), at=at)

    found = since_of(capsys, A, "Q1")
    out = printed(capsys, "--waiting")

    assert found["count"] == 5
    assert [one["id"] for one in found["newest"]] == ["C5", "C4", "C3"]
    assert len(found["newest"][0]["text"]) == since.TEXT_MAX_CHARS
    assert found["newest"][0]["text"].endswith("…")
    assert "    ruled since it was asked: a-round C5, C4, C3 (and 2 more)\n" in out


def test_the_line_names_a_holder_once_for_rulings_in_a_row():
    found = {"count": 3, "newest": [{"holder": "moxi/ui-pages", "id": "C38"},
                                    {"holder": "moxi/ui-pages", "id": "C36"},
                                    {"holder": "moxi", "id": "S4"}]}

    assert since.line(found) == "ruled since it was asked: ui-pages C38, C36, moxi S4"
    assert since.line({"count": 0, "newest": []}) is None


def test_the_export_says_the_rulings_made_since(rounds, capsys):
    ask(at=T1)
    rule(text="The round's own.", at=T3)

    markdown = printed(capsys, A, "--questions")
    exported = data(capsys, A, "--questions")

    assert "- ruled since it was asked: a-round C1\n" in markdown
    assert exported["entries"][0]["since"]["count"] == 1


def test_a_parked_question_carries_none(rounds, capsys):
    ask(at=T1)
    rule(item="park:Q1", until="B2", at=T2)
    rule(text="Later.", at=T3)

    [parked] = data(capsys, "--waiting")["parked"]

    assert "since" not in parked


def test_the_index_keeps_the_rulings_that_count(rounds):
    rule(text="Stands.", at=T2)
    rule(item="revoke:C1", at=T3)
    rule(text="Kept.", at=T4)

    home = folders.home("proj-a")
    kept = index.read(home.project, home.rounds_dir, "a-round").of(index.STANDING)

    assert [(item.id, item.body["text"]) for item in kept] == [("C3", "Kept.")]


def test_the_kinds_that_count_are_kinds_of_ruling():
    assert set(since.SAYING) <= {kind.name for kind in corrections.KINDS}
