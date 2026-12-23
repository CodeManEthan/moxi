"""The ruling search a design must run: the `[[search]]` the freezing runs and stores,
what the trace check finds of it, the rounds it holds, and the trace rows that cite a
ruling of another round of the project."""

from __future__ import annotations

import json

import design_kit
import pytest

from moxi_rounds import design_block, freezing, log, opening, ruling, state, tracing, versions
from moxi_rounds.cli import main
from moxi_rounds.errors import BadBlock, NoLog

ROUND = "proj-a/a-round"
OTHER = "proj-a/other"
PTR = "comms:1234567"
HUSHED = "Hushed hours hold every alert."


@pytest.fixture
def rounds(tmp_path, add_project, write_config):
    """The rounds folder of `proj-a`, whose rounds are asked for the trace check."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    write_config("""\
        [projects.proj-a]
        trace = true
        """)
    return tmp_path / "notes" / "rounds"


def open_round(name, capsys):
    opening.open_round(name, description="a placeholder round", by="planner",
                       flow="full")
    capsys.readouterr()


@pytest.fixture
def round_dir(rounds, capsys):
    """`a-round` and `other`, both opened; returns the folder of `a-round`."""
    open_round(ROUND, capsys)
    open_round(OTHER, capsys)
    return rounds / "a-round"


def rule(target=ROUND, text=HUSHED, **more):
    more.setdefault("said", "the operator's words")
    return ruling.rule(target, record=PTR, by="planner", text=text, **more).id


def cited(target, ruling_id):
    return f"{target}:{ruling_id}"


def search(words=None, tags=None, passed=None) -> str:
    lines = ["[[search]]"]
    if words is not None:
        lines.append(f"words = {json.dumps(words)}")
    if tags is not None:
        lines.append(f"tags = {json.dumps(list(tags))}")
    if passed is not None:
        lines.append(f"passed = {json.dumps(list(passed))}")
    return "\n".join(lines)


def row(id_, *, stages=None, how="carried") -> str:
    lines = ["[[trace]]", f'id = "{id_}"', f'as = "{how}"', 'where = "the gate"']
    if stages is not None:
        lines.append(f"stages = {json.dumps(list(stages))}")
    return "\n".join(lines)


def stage(id_) -> str:
    return "\n".join(["[[stage]]", f'id = "{id_}"', 'repo = "proj-a"',
                      f'branch = "branch-{id_.lower()}"', 'done_when = "tests"', "after = []"])


PLAN = (stage("B1"), stage("B2"))
_folds = iter(range(1, 1000))


def design(round_dir, *entries) -> str:
    text = (f"# A design\n\nDraft {next(_folds)}.\n\n```toml rounds\n"
            + "\n\n".join([*PLAN, *entries]) + "\n```\n")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    return text


def fold(round_dir, *entries, name=ROUND):
    design(round_dir, *entries)
    return freezing.freeze(name, by="scout")


def folded(round_dir):
    return state.fold(log.read(log.round_log(round_dir)))


def register(round_dir):
    try:
        return state.fold(log.read(log.project_log(round_dir.parent)))
    except NoLog:
        return state.State()


def result(round_dir) -> tracing.Result:
    return tracing.recorded(versions.current(folded(round_dir)))


def others(round_dir):
    return tracing.rounds_of("proj-a", round_dir.parent)


# -- the block ---------------------------------------------------------------------------

def test_a_block_reads_its_searches_in_order(tmp_path):
    path = tmp_path / "design.md"
    path.write_text("```toml rounds\n" + "\n\n".join([
        search("quiet hours", ["alerts"], ["S1", "proj-a/other:C2"]),
        search(tags=["alerts"]), row("proj-a/other:C3", stages=["B1"])]) + "\n```\n",
        encoding="utf-8")

    read = design_block.read(path)

    assert [(one.words, one.tags, one.passed) for one in read.searches] == [
        ("quiet hours", ("alerts",), ("S1", "proj-a/other:C2")),
        (None, ("alerts",), ())]
    assert read.traces[0].id == "proj-a/other:C3"
    assert read.searches[1].line == 7


@pytest.mark.parametrize(("entry", "said"), [
    (search(), "gives no words and no tags, so it searches for nothing"),
    (search("  "), "gives no words and no tags"),
    (search(tags=[]), "gives no words and no tags"),
    ('[[search]]\nwords = "x"\nkind = "y"', "`kind` is not a key of this `[[search]]`"),
    (search(words=3), "`words` is 3, not text"),
    ('[[search]]\nwords = "x"\ntags = "alerts"', '`tags` is "alerts", not a list of tags'),
    (search("x", tags=["Alerts"]), "`tags` can't be searched for"),
    (search("x", tags=["a", "a"]), "'a' is given twice"),
    (search("x", passed=["C3"]), '`passed` holds "C3", which is not S<n> or'),
    (search("x", passed=["R1"]), '`passed` holds "R1"'),
    (search("x", passed=["S1", "S1"]), "`passed` names S1 twice"),
    (row("proj-a/other:B3"), "which is not S<n>, C<n>, <project>/<slug>:C<n> or R<n>"),
    (row("proj-a/Other:C3"), "which is not S<n>, C<n>"),
])
def test_a_search_or_row_that_does_not_fit_is_refused(tmp_path, entry, said):
    path = tmp_path / "design.md"
    path.write_text(f"```toml rounds\n{entry}\n```\n", encoding="utf-8")

    with pytest.raises(BadBlock) as refused:
        design_block.read(path)

    assert any(said in problem.what for problem in refused.value.problems), \
        refused.value.problems


# -- the gate ----------------------------------------------------------------------------

def test_an_opening_holds_the_round_to_the_search(round_dir):
    opened = log.read(log.round_log(round_dir))[0]
    assert opened["ruling_search"] is True
    assert folded(round_dir).ruling_search


def test_a_block_with_no_search_fails(round_dir):
    fold(round_dir)

    assert result(round_dir) == tracing.Result(unsearched=tracing.NO_SEARCH)
    assert tracing.said(versions.current(folded(round_dir))) == (
        "trace: v1 fails: no ruling search declared")


@pytest.mark.parametrize("searches", [
    (search(tags=["alerts"]),),
    (search("!!! ..."),),
    (search(tags=["alerts"]), search("--")),
], ids=["tags-only", "no-words", "both"])
def test_a_block_with_no_search_by_words_fails(round_dir, searches):
    fold(round_dir, *searches)

    assert result(round_dir) == tracing.Result(unsearched=tracing.NO_WORDS)
    assert tracing.said(versions.current(folded(round_dir))) == (
        "trace: v1 fails: no ruling search by words declared")


def test_a_hit_no_row_cites_and_none_passes_fails(round_dir):
    standing = rule(target="proj-a", standing=True)
    other = cited(OTHER, rule(target=OTHER))

    frozen = fold(round_dir, search("hushed hours"))

    assert result(round_dir) == tracing.Result(unread=(standing, other))
    assert tracing.lines(frozen.trace)[0] == (
        f"trace: v1 fails: found by a search and not read: {standing}, {other}")
    assert frozen.event["searches"] == [
        {"words": "hushed hours", "tags": [], "passed": [], "hits": [standing, other]}]
    assert versions.current(folded(round_dir)).searches == tuple(frozen.event["searches"])


def test_a_hit_a_row_cites_or_a_search_passes_passes(round_dir):
    standing = rule(target="proj-a", standing=True)
    other = cited(OTHER, rule(target=OTHER))
    tagged = cited(OTHER, rule(target=OTHER, text="Pages load fast.", tags="speed"))

    fold(round_dir, row(standing), search("hushed", passed=[other]),
         search(tags=["speed"], passed=[tagged]))

    assert result(round_dir) == tracing.Result()


def test_show_gives_each_version_s_searches_with_their_hits(round_dir, capsys):
    other = cited(OTHER, rule(target=OTHER))
    fold(round_dir, row(other), search("hushed", tags=["alerts"]))

    assert main(["show", ROUND, "--json"]) == 0

    shown = json.loads(capsys.readouterr().out)
    assert shown["versions"][-1]["searches"] == [
        {"words": "hushed", "tags": ["alerts"], "passed": [], "hits": [other]}]


def test_the_rounds_own_rulings_are_never_unread(round_dir):
    own = rule()

    fold(round_dir, row(own), search("hushed"))
    assert folded(round_dir).versions[0].searches[0]["hits"] == [cited(ROUND, own)]
    assert result(round_dir) == tracing.Result()

    fold(round_dir, search("hushed"))
    assert result(round_dir) == tracing.Result(missing=(own,))


def test_a_ruling_recorded_after_the_draft_is_found_at_the_next_fold(round_dir):
    fold(round_dir, search("hushed"))
    assert result(round_dir).passes

    later = cited(OTHER, rule(target=OTHER))
    fold(round_dir, search("hushed"))

    assert result(round_dir) == tracing.Result(unread=(later,))


def test_a_passed_id_no_search_found_is_noted_and_fails_nothing(round_dir):
    frozen = fold(round_dir, search("hushed", passed=["S9", "proj-a/other:C4"]))

    assert result(round_dir) == tracing.Result(unfound=("S9", "proj-a/other:C4"))
    assert result(round_dir).passes
    assert tracing.lines(frozen.trace) == [
        "trace: v1 passes",
        "note: passed lists S9, proj-a/other:C4, which no search found"]


def test_a_round_opened_before_the_search_is_not_held(round_dir):
    rule(target=OTHER)
    path = log.round_log(round_dir)
    events = log.read(path)
    del events[0]["ruling_search"]
    path.write_text("".join(json.dumps(one) + "\n" for one in events), encoding="utf-8")
    assert not folded(round_dir).ruling_search

    frozen = fold(round_dir, search("hushed"))

    assert result(round_dir) == tracing.Result()
    # The searches are run and stored all the same.
    assert frozen.event["searches"][0]["hits"] == [cited(OTHER, "C1")]


def test_a_project_that_does_not_ask_for_the_trace_check_is_not_held(
        round_dir, write_config):
    write_config("")
    rule(target=OTHER)

    fold(round_dir)

    assert result(round_dir) == tracing.NOT_ASKED


def test_a_result_stored_before_the_search_still_reads():
    old = {"asked": True, "passes": True, "missing": [], "commitments": [],
           "unrecorded": [], "unplaced": [], "stale": []}
    version = state.Version(n=1, digest=None, records_only=False, record=None, trace=old,
                            declared={}, pending=(), actor="scout", at="2026-01-02T03:04:05Z")

    assert tracing.recorded(version) == tracing.Result()
    assert tracing.outcome(version) == tracing.PASSES


def test_a_stored_result_reads_back_as_it_was():
    found = tracing.Result(unsearched=tracing.NO_WORDS, unread=("S1",), unfound=("S2",))
    version = state.Version(n=1, digest=None, records_only=False, record=None,
                            trace=found.stored(), declared={}, pending=(), actor="scout",
                            at="2026-01-02T03:04:05Z")

    assert tracing.recorded(version) == found
    assert not found.passes


def test_the_fold_prints_what_the_search_fails(round_dir, capsys):
    rule(target=OTHER)
    design(round_dir, search("hushed"))

    assert main(["fold", ROUND]) == 0

    assert capsys.readouterr().out.splitlines()[-1] == (
        "trace: v1 fails: found by a search and not read: proj-a/other:C1")


# -- a row of another round's ruling -----------------------------------------------------

def staged(round_dir):
    """Freeze a design of `other` that plans its own B1 and B2, so a ruling of it may
    name them; they are that round's stages, not this one's."""
    fold(round_dir.parent / "other", search("zebrafinch"), name=OTHER)

@pytest.mark.parametrize(("id_", "said"), [
    ("proj-a/gone:C1", "the row proj-a/gone:C1 cites proj-a/gone, which is no round of "
                       "proj-a"),
    ("proj-b/other:C1", "the row proj-b/other:C1 cites a ruling of proj-b, and a row "
                        "cites only rulings of proj-a"),
    ("proj-a/a-round:C1", "the row proj-a/a-round:C1 cites a ruling of this round by "
                          "its full id"),
])
def test_a_row_of_a_round_that_cannot_be_read_is_refused(round_dir, id_, said):
    with pytest.raises(BadBlock) as refused:
        fold(round_dir, row(id_), search("hushed"))

    assert any(said in problem.what for problem in refused.value.problems)
    assert versions.current(folded(round_dir)) is None


def test_a_cited_ruling_of_another_round_is_given_to_every_stage(round_dir):
    staged(round_dir)
    other = cited(OTHER, rule(target=OTHER, stages="B2"))

    fold(round_dir, row(other), search("hushed"))
    now, held = folded(round_dir), register(round_dir)

    assert result(round_dir) == tracing.Result()
    for one in ("B1", "B2"):
        [given] = tracing.given(now, held, one, others=others(round_dir))
        assert (given.ruling.id, given.replaces, given.ruling.text) == (other, None, HUSHED)
        assert given.held is not None and given.held.description == "a placeholder round"
    # With no reader, another round's ruling is found nowhere.
    assert tracing.given(now, held, "B1") == ()
    assert other not in tracing.trace_set(now, held)


def test_a_row_that_names_stages_gives_it_to_those_alone(round_dir):
    staged(round_dir)
    other = cited(OTHER, rule(target=OTHER, stages="B2"))

    fold(round_dir, row(other, stages=["B1"]), search("hushed"))
    now, held = folded(round_dir), register(round_dir)

    assert [one.ruling.id for one in tracing.given(now, held, "B1",
                                                   others=others(round_dir))] == [other]
    assert tracing.given(now, held, "B2", others=others(round_dir)) == ()


def test_its_replacement_is_followed_in_its_own_log_and_given_under_its_full_id(
        round_dir):
    staged(round_dir)
    rule()  # this round's own C1, which the chain never reaches
    first = rule(target=OTHER)
    rule(target=OTHER, text="Rows are sorted by name.")
    fold(round_dir, row("C1"), row(cited(OTHER, first)),
         search("hushed", passed=[cited(OTHER, first)]))
    later = rule(target=OTHER, text="Quiet hours hold alerts.", supersedes=first,
                 stages="B2")
    now, held, reader = folded(round_dir), register(round_dir), others(round_dir)

    assert [(one.ruling.id, one.replaces) for one in tracing.given(
        now, held, "B1", others=reader)] == [
        ("C1", None), (cited(OTHER, later), cited(OTHER, first))]
    assert tracing.stale(now, held, others=reader) == (
        tracing.Stale(cited(OTHER, first), replaced_by=cited(OTHER, later)),)
    replaced = tracing.find(now, held, cited(OTHER, later), others=reader)
    assert tracing.follows(now, held, replaced, "B1", others=reader)


def test_a_cited_ruling_taken_back_is_stale_and_not_given(round_dir):
    first = rule(target=OTHER)
    fold(round_dir, row(cited(OTHER, first)), search("hushed"))
    taken = ruling.rule(OTHER, item=f"revoke:{first}", record=PTR, by="planner").id
    now, held, reader = folded(round_dir), register(round_dir), others(round_dir)

    assert tracing.given(now, held, "B1", others=reader) == ()
    assert tracing.stale(now, held, others=reader) == (
        tracing.Stale(cited(OTHER, first), revoked_by=cited(OTHER, taken)),)

    fold(round_dir, row(cited(OTHER, first)), search("hushed"))
    assert result(round_dir) == tracing.Result(
        stale=(tracing.Stale(cited(OTHER, first), revoked_by=cited(OTHER, taken)),))
    assert (f"stale row: {cited(OTHER, first)}, taken back by {cited(OTHER, taken)}"
            in tracing.lines(tracing.shown(folded(round_dir), register(round_dir),
                                           others=reader)))
