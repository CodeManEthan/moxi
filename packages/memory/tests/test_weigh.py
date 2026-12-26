"""Prompt parts: token cuts, units, glue, candidates, counts and choosing."""

import pytest
from moxi import files

from moxi_memory import index, settings, state, weigh


def make_index(rows):
    """Write `(harness, session, project, time, text)` rows and their session records."""
    with index.writer() as writer:
        conn = writer.connect()
        conn.executemany(
            "INSERT INTO rows (key, harness, session_id, label, time, kind, text) "
            "VALUES (?, ?, ?, ?, ?, 'user', ?)",
            [(f"row-{number}", harness, session_id, project, at, text)
             for number, (harness, session_id, project, at, text) in enumerate(rows)])
        index.meta_set(conn, "first_read", "1")
        conn.commit()
        conn.close()
    sessions = {(harness, session_id, project) for harness, session_id, project, _, _ in rows}
    conn = state.connect()
    conn.executemany(
        "INSERT INTO sessions (harness, session_id, label, newest, written, settled) "
        "VALUES (?, ?, ?, 1, 1, 1)", sessions)
    conn.commit()
    conn.close()


def test_the_cut_uses_searchs_token_test_keeps_separators_and_stops_at_120():
    tokens = weigh.cut("café—fleet-lead\n" + " ".join(f"w{n}" for n in range(200)))
    assert [(token.text, token.before) for token in tokens[:4]] == [
        ("café", ""), ("fleet", "—"), ("lead", "-"), ("w0", "\n")]
    assert len(tokens) == weigh.MAX_TOKENS
    assert search_token_chars("á中_-") == [True, True, True, False, False]


def search_token_chars(text):
    from moxi_memory.search import token_char

    return [token_char(ch) for ch in text]


def test_short_joiners_make_units_and_other_separators_start_clauses():
    found = weigh.units(weigh.cut("fleet-lead moxi_memory.cli ~/tmp, next\tpart\nlast"))
    assert [(unit.tokens, unit.text) for unit in found[:3]] == [
        (("fleet", "lead"), "fleet-lead"),
        (("moxi", "memory", "cli"), "moxi_memory.cli"),
        (("tmp",), "~/tmp"),
    ]
    assert [unit.clause for unit in found] == [True, False, False, True, True, True]


def test_glue_ends_content_runs_and_technical_verbs_are_content():
    glue = weigh.load_glue()
    assert all(word not in glue for word in
               ("open", "point", "read", "run", "start", "supposed", "test"))
    found = weigh.candidates(weigh.units(weigh.cut(
        "pause point and clip producer; launcher was supposed to run test")), glue)
    texts = [candidate.text for candidate in found]
    assert "pause point" in texts and "clip producer" in texts
    assert "launcher was" not in texts and "was supposed" not in texts
    assert "run test" in texts


def test_candidates_are_probed_words_first_then_counted_rarest_first(monkeypatch):
    rows = []
    for number in range(2):
        rows.append(("claude", f"rare-{number}", "one", 10 + number, "rare common"))
    for number in range(2, 10):
        rows.append(("claude", f"common-{number}", "one", 10 + number, "common"))
    make_index(rows)
    probed = []
    counted = []
    real_probe = weigh._probe
    real_count = weigh._session_count

    def probe(conn, candidate):
        probed.append(candidate.text)
        return real_probe(conn, candidate)

    def count(conn, candidate, filters, session_id):
        counted.append(candidate.text)
        return real_count(conn, candidate, filters, session_id)

    monkeypatch.setattr(weigh, "_probe", probe)
    monkeypatch.setattr(weigh, "_session_count", count)
    result = weigh.count("rare common absent", glue=frozenset())
    assert probed[:3] == ["rare", "common", "absent"]
    assert "common absent" not in probed and "rare common absent" not in probed
    assert counted == ["rare common", "rare", "common"]
    assert [(part.candidate.text, len(part.count.sessions)) for part in result.parts] == [
        ("rare common", 2)]
    assert [(item.candidate.text, item.sessions) for item in result.new] == [("absent", 0)]


def candidate(text, *, start, unit_count, tokens, order):
    return weigh.Candidate(start=start, unit_count=unit_count, tokens=tokens,
                           text=text, order=order)


def matched(prefix, count, *, newest=100.0):
    return weigh.Count(sessions=tuple(
        weigh.SessionMatch(harness="claude", session_id=f"{prefix}-{number}",
                           at=newest - number)
        for number in range(count)))


def test_choosing_uses_both_caps_and_scores_phrases_instead_of_words():
    topic = candidate("topic", start=0, unit_count=1, tokens=("topic",), order=0)
    niche = candidate("niche", start=1, unit_count=1, tokens=("niche",), order=1)
    broad = candidate("broad phrase", start=2, unit_count=2,
                      tokens=("broad", "phrase"), order=2)
    specific = candidate("specific phrase", start=4, unit_count=2,
                         tokens=("specific", "phrase"), order=3)
    counts = {
        topic.key: matched("topic", weigh.WORD_COMMON),
        niche.key: matched("niche", weigh.WORD_COMMON - 1),
        broad.key: matched("broad", weigh.PHRASE_COMMON),
        specific.key: matched("specific", 2, newest=300.0),
    }
    parts, new, common, closest = weigh._pick(
        (topic, niche, broad, specific), counts, total_sessions=1000)
    assert [part.candidate.text for part in parts] == ["niche", "specific phrase"]
    assert new == () and common == 2
    assert [item.session.session_id for item in closest] == ["specific-0", "specific-1"]


def test_a_counted_zero_or_one_session_subpart_skips_a_larger_run(monkeypatch):
    make_index([("claude", "one", "p", 1.0, "alpha beta gamma")])
    counted = []
    real_count = weigh._session_count

    def count(conn, candidate, filters, session_id):
        counted.append(candidate.text)
        return real_count(conn, candidate, filters, session_id)

    monkeypatch.setattr(weigh, "_session_count", count)
    weigh.count("alpha beta gamma", glue=frozenset())
    assert "alpha beta" in counted
    assert "alpha beta gamma" not in counted


def test_session_scope_leaves_out_the_named_session_and_default_launch_kinds():
    rows = [
        ("claude", "main-1", "p", 1.0, "zebra"),
        ("claude", "main-2", "p", 2.0, "zebra"),
        ("claude", "scratch", "p", 3.0, "zebra"),
        ("claude", "fork", "p", 4.0, "zebra"),
    ]
    make_index(rows)
    conn = state.connect()
    conn.execute("UPDATE sessions SET kind = 'scratch' WHERE session_id = 'scratch'")
    conn.execute("UPDATE sessions SET kind = 'fork' WHERE session_id = 'fork'")
    conn.commit()
    conn.close()
    default = weigh.count("zebra", glue=frozenset(), session_id="main-1")
    assert [(item.candidate.text, item.sessions) for item in default.new] == [("zebra", 1)]
    included = weigh.count("zebra", glue=frozenset(), session_id="main-1",
                           scratch=True, forks=True)
    assert [(item.candidate.text, len(item.count.sessions)) for item in included.parts] == [
        ("zebra", 3)]


def test_a_project_and_subagent_rows_follow_search_scope():
    make_index([
        ("claude", "one", "alpha", 1.0, "ibis"),
        ("claude", "two", "beta", 2.0, "ibis"),
    ])
    with index.open_read() as reader:
        reader.conn.execute("PRAGMA query_only = 0")
        reader.conn.execute("UPDATE rows SET agent_id = 'agent' WHERE session_id = 'two'")
        reader.conn.commit()
    only_alpha = weigh.count("ibis", glue=frozenset(), project="alpha")
    assert [(item.candidate.text, item.sessions) for item in only_alpha.new] == [("ibis", 1)]
    every = weigh.count("ibis", glue=frozenset(), subagents=True)
    assert [(item.candidate.text, len(item.count.sessions)) for item in every.parts] == [
        ("ibis", 2)]


def test_the_packaged_glue_file_is_utf8_data_inside_the_package():
    glue = weigh.load_glue()
    assert len(glue) == 355
    assert {"the", "was", "yourself"} <= glue


def test_weigh_reads_a_replacement_glue_file_at_use(tmp_path):
    replacement = tmp_path / "glue.txt"
    replacement.write_text("# local words\nalpha\n")
    config = settings.layout().config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f"[weigh]\nglue = '{replacement}'\n")
    found = weigh.weigh("alpha")
    assert found.parts == [] and found.new == [] and found.weighed_tokens == 1


def test_an_unreadable_replacement_glue_file_is_an_error(tmp_path):
    replacement = tmp_path / "glue.txt"
    replacement.write_bytes(b"\xff")
    config = settings.layout().config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f"[weigh]\nglue = '{replacement}'\n")
    with pytest.raises(OSError, match="glue.txt"):
        weigh.weigh("alpha")


def test_the_test_database_is_read_only_to_the_counter():
    make_index([("claude", "one", "p", 1.0, "heron")])
    before = index.db_path(index.current()).stat().st_mtime_ns
    weigh.count("heron", glue=frozenset())
    after = index.db_path(index.current()).stat().st_mtime_ns
    assert before == after


def test_a_missing_index_raises_searchs_exception():
    with pytest.raises(index.IndexMissing):
        weigh.count("heron", glue=frozenset())


def test_a_broken_index_raises_searchs_exception():
    make_index([("claude", "one", "p", 1.0, "heron")])
    path = index.db_path(index.current())
    for suffix in ("-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).unlink()
        except FileNotFoundError:
            pass
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(index.IndexUnreadable):
        weigh.count("heron", glue=frozenset())


def test_session_rows_can_have_no_time_and_still_count():
    make_index([("claude", "one", "p", None, "tern"),
                ("claude", "two", "p", None, "tern")])
    result = weigh.count("tern", glue=frozenset())
    assert len(result.parts[0].count.sessions) == 2
    assert all(item.at == 0.0 for item in result.parts[0].count.sessions)


def test_two_rows_of_one_session_count_as_one_session():
    rows = [("claude", "one", "p", 1.0, "owl"),
            ("claude", "one", "p", 2.0, "owl")]
    make_index(rows)
    result = weigh.count("owl", glue=frozenset())
    assert [(item.candidate.text, item.sessions) for item in result.new] == [("owl", 1)]


def test_an_unreadable_state_store_raises_searchs_exception():
    make_index([("claude", "one", "p", 1.0, "swift")])
    path = state.path()
    for suffix in ("-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).unlink()
        except FileNotFoundError:
            pass
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(index.StateUnreadable):
        weigh.count("swift", glue=frozenset())


def test_weigh_names_parts_new_units_and_the_closest_sessions():
    make_index([
        ("claude", "one", "p", 100.0, "clip producer stalled"),
        ("codex", "two", "p", 200.0, "clip producer again"),
        ("claude", "three", "p", 50.0, "unrelated"),
    ])
    found = weigh.weigh("clip producer, flimflam")
    assert [(part.text, part.sessions, part.last_at) for part in found.parts] == [
        ("clip producer", 2, 200.0)]
    assert [(unit.text, unit.sessions) for unit in found.new] == [("flimflam", 0)]
    assert found.common == 0 and found.common_at_least == weigh.WORD_COMMON
    assert not found.partial and found.uncounted == 0 and found.notes == ()
    assert found.weighed_tokens == 3
    assert [(item.session_id, item.around, item.read_command) for item in found.closest] == [
        ("two", 200.0,
         "moxi sessions read two --harness codex --around 1970-01-01T00:03:20Z"),
        ("one", 100.0, "moxi sessions read one --around 1970-01-01T00:01:40Z"),
    ]


def weighing(**fields):
    values = {"parts": [], "new": [], "common": 0, "common_at_least": weigh.WORD_COMMON,
              "uncounted": 0, "partial": False, "closest": (), "weighed_tokens": 3,
              "elapsed_ms": 1, "notes": ()}
    values.update(fields)
    return weigh.Weighing(**values)


def test_the_note_has_the_heading_and_each_line_only_when_it_has_something():
    from moxi_memory.clock import day
    from moxi_memory.listener import REMINDER

    long_text = "x" * 60
    text = weigh.note(weighing(
        parts=[weigh.Part(text="clip producer", sessions=12, last_at=1000.0),
               weigh.Part(text=long_text, sessions=3, last_at=None)],
        new=[weigh.NewUnit(text="160GB", sessions=0), weigh.NewUnit(text="300GB", sessions=0),
             weigh.NewUnit(text="flimflam", sessions=1)],
        common=5, uncounted=3, partial=True,
        closest=(weigh.Closest(session_id="a", harness="claude", around=1.0,
                               read_command="moxi sessions read a"),
                 weigh.Closest(session_id="b", harness="codex", around=2.0,
                               read_command="moxi sessions read b --harness codex"))))
    assert text.splitlines() == [
        f"{REMINDER} {weigh.HEADING}",
        f'  "clip producer" 12, last {day(1000.0)}; "{"x" * 39}…" 3',
        '  new: in no past session: "160GB", "300GB"; in one: "flimflam"',
        "  common: 5 other parts came up in 50 or more sessions each; not counted in time: 3",
        "  closest past sessions: moxi sessions read a; "
        "moxi sessions read b --harness codex",
    ]
    assert "important" not in text and "decided" not in text


def test_only_common_parts_give_the_heading_and_the_common_line():
    from moxi_memory.listener import REMINDER

    assert weigh.note(weighing(common=1)).splitlines() == [
        f"{REMINDER} {weigh.HEADING}",
        "  common: 1 part came up in 50 or more sessions"]
    assert weigh.note(weighing(common=2)).splitlines()[1] == (
        "  common: 2 parts came up in 50 or more sessions each")


def test_an_incomplete_index_calls_nothing_new():
    text = weigh.note(weighing(new=[weigh.NewUnit(text="heron", sessions=0)],
                               notes=("index still filling: 1 of 3 sources read",)))
    assert "heron" not in text and "new:" not in text
    assert text.splitlines()[1] == "  index incomplete, so no part is called new"


def test_nothing_to_weigh_gives_no_note_and_opens_no_index():
    found = weigh.weigh("the and, of it 42")
    assert found.parts == [] and found.new == [] and found.common == 0
    assert weigh.note(found) is None


def test_a_weighing_with_no_time_left_is_partial_and_never_raises_late():
    make_index([("claude", "one", "p", 1.0, "heron egret")])
    found = weigh.weigh("heron egret", timeout_s=0)
    assert found.partial and found.uncounted == 3
    assert found.parts == [] and found.new == []
    assert weigh.note(found).splitlines()[1] == "  not counted in time: 3"


def test_running_out_mid_count_keeps_what_was_counted(monkeypatch):
    make_index([("claude", "one", "p", 1.0, "heron"),
                ("claude", "two", "p", 2.0, "heron"),
                ("claude", "two", "p", 3.0, "egret egret")])
    real_count = weigh._session_count
    calls = []

    def count(conn, candidate, filters, session_id):
        calls.append(candidate.text)
        if len(calls) > 1:
            raise state.Late("deadline")
        return real_count(conn, candidate, filters, session_id)

    monkeypatch.setattr(weigh, "_session_count", count)
    found = weigh.weigh("egret, heron", timeout_s=30)
    assert calls == ["egret", "heron"]
    assert found.partial and found.uncounted == 1
    assert [(unit.text, unit.sessions) for unit in found.new] == [("egret", 1)]


def test_an_index_lock_held_past_the_deadline_is_a_partial_weighing():
    make_index([("claude", "one", "p", 1.0, "heron")])
    with files.lock(index.lock_path(index.current()), timeout_s=0):
        found = weigh.weigh("heron", timeout_s=0.05)
    assert found.partial and found.uncounted == 1


def test_the_api_exports_weigh_and_note():
    from moxi_memory import api

    assert api.weigh is weigh.weigh and api.note is weigh.note
    assert api.Weighing is weigh.Weighing


def test_a_note_without_the_reminder_opens_with_its_own_heading_and_keeps_its_lines():
    found = weighing(parts=[weigh.Part(text="capybara", sessions=3, last_at=None)],
                     common=2)
    whole = weigh.note(found)
    alone = weigh.note(found, opens_with_reminder=False)
    assert whole.splitlines()[0] == (
        "memory: search past sessions if this turn needs them. Parts of this prompt they "
        "mention (sessions, last time; a count, not a decision):")
    assert alone.splitlines()[0] == (
        "memory: parts of this prompt that past sessions mention (sessions, last time; a "
        "count, not a decision):")
    assert alone.splitlines()[1:] == whole.splitlines()[1:]
    assert weigh.note(weighing(), opens_with_reminder=False) is None
