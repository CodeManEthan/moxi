"""Settling a memory snapshot's moment: the markers that cut a session just before their
first record or leave a notes file out, a typed message holding one that waits on the
person, the transcript sweep on request, and the review of the records most likely to
carry the prompt or its plan, which refuses the cut until each one listed is settled."""

import hashlib
import json
import os
import subprocess
import sys
import time
import tomllib

import pytest
from moxi_sessions import api

from moxi_memory import cli, index, ingest, links, recalls, settings, snapshot, snapshot_review, state

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")

T = api.testing
#: When the made-up transcripts start, a day before the test runs.
START = float(int(time.time()) - 86_400)
#: The moment the tests cut at, a little after the transcripts start.
AT = START + 100
AGENT, TYPED, SWEPT, PLAIN, RARE, COMMON = (f"0190c000-0000-7000-8000-00000000b00{n}"
                                            for n in range(1, 7))
#: A marker line: a hand-test prompt, with a word made up for the test.
MARKER = "compare the two quillocrat configurations of the fork brief side by side"


@pytest.fixture(autouse=True)
def live_index():
    """A live index whose first full read is done, with no folder to wait on."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


def walk():
    config = {"harnesses": ["claude", "codex", "pi"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    report = ingest.run("walk", None, None, config=config, launcher=links.Link(links.NONE),
                        then=lambda args: None)
    assert not report.busy


def transcript(session, count):
    t = T.ClaudeTranscript(api.root("claude"), session_id=session, start=START)
    t._count = count
    return t


def text_file(tmp_path, name, *lines):
    path = tmp_path / name
    path.write_text("".join(f"{line}\n" for line in lines))
    return path


def write_config(text):
    from moxi.paths import Layout

    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def ask(name="p5", at=AT, **kw):
    return snapshot.Ask(name=name, at=at, **kw)


def manifest(added):
    with open(added.path / snapshot.MANIFEST, "rb") as fh:
        return tomllib.load(fh)


def excluded(added):
    return [json.loads(line) for line in
            (added.path / snapshot.EXCLUDED).read_text().splitlines()]


def found_words(top, words):
    """Each of `words` found whole, case folded, in the raw bytes of a file under `top`."""
    out = []
    for here, _dirs, names in os.walk(top):
        for name in names:
            with open(os.path.join(here, name), "rb") as fh:
                data = fh.read().lower()
            out.extend((w, os.path.join(here, name)) for w in words if w.encode() in data)
    return out


def frozen_hits(added, word):
    env = {**os.environ, "MOXI_MEMORY_CACHE_HOME": str(added.path / snapshot.CACHE_DIR)}
    with index.open_read(env) as reader:
        return sum(n for (n,) in reader.conn.execute(
            "SELECT count(*) FROM rows_fts WHERE rows_fts MATCH ? UNION ALL "
            "SELECT count(*) FROM tails_fts WHERE tails_fts MATCH ?", (word, word)))


def nothing_cut():
    return snapshot.names() == {}


def cut_list_byte(added, session):
    lines = (added.path / snapshot.CUT_LIST).read_text().splitlines()[1:]
    return [json.loads(line) for line in lines if json.loads(line)["session"] == session]


# -- markers -----------------------------------------------------------------------------

def test_a_marker_in_agent_text_cuts_its_session_just_before_that_record(tmp_path):
    t = transcript(AGENT, 100)
    t.user("ashwindle opens the session")
    t.assistant(f"we could {MARKER}")
    marked_at = START + 1
    t.user("brindleplume came after the marker")
    path = t.write()
    walk()
    log = recalls.recall_dir() / recalls.LOG
    log.mkdir(parents=True)
    (log / f"{AGENT}.jsonl").write_text(json.dumps({"at": START + 0.5, "fork": "f1"}) + "\n"
                                        + json.dumps({"at": START + 5, "fork": "f2"}) + "\n")
    markers = text_file(tmp_path, "prompts.md", MARKER)
    added = snapshot.add(ask(markers=(str(markers),)))
    assert frozen_hits(added, "ashwindle") == 1
    assert found_words(added.path, ("brindleplume", "quillocrat")) == []
    [entry] = cut_list_byte(added, AGENT)
    assert 0 < entry["byte"] < path.stat().st_size
    got = manifest(added)["markers"]
    assert got["files"] == [{"path": str(markers), "lines": 1,
                             "sha256": hashlib.sha256(markers.read_bytes()).hexdigest()}]
    assert got["sweep_transcripts"] is False
    assert [(s["session"], s["at"], s["settled"]) for s in got["sessions"]] == [
        (AGENT, marked_at, "cut")]
    template = added.path / snapshot.STATE_TEMPLATE_DIR
    lines = (template / recalls.DIR_NAME / recalls.LOG / f"{AGENT}.jsonl").read_text()
    assert [json.loads(x)["fork"] for x in lines.splitlines()] == ["f1"]
    from moxi import store

    conn = store.connect_read_only(template / state.STATE_DB)
    try:
        newest = conn.execute("SELECT newest FROM sessions WHERE session_id = ?",
                              (AGENT,)).fetchone()
    finally:
        conn.close()
    assert newest is None or newest[0] < marked_at


def typed_session():
    t = transcript(TYPED, 200)
    t.user("dorvanel is the lead-up")
    t.user(MARKER, origin="human")
    t.assistant("glossamerk answered it")
    t.write()
    walk()


def test_a_marker_the_person_typed_refuses_the_cut_until_it_is_settled(tmp_path):
    typed_session()
    markers = text_file(tmp_path, "prompts.md", MARKER)
    with pytest.raises(snapshot.Refused) as refused:
        snapshot.add(ask(markers=(str(markers),)))
    assert any(TYPED in line for line in refused.value.lines)
    assert "--cut-session" in refused.value.fix and "--keep-session" in refused.value.fix
    assert nothing_cut()


@pytest.mark.parametrize("how", ["cut", "kept", "excluded"])
def test_a_typed_marker_settles_by_a_cut_a_keep_or_leaving_the_session_out(tmp_path, how):
    typed_session()
    markers = text_file(tmp_path, "prompts.md", MARKER)
    flag = {"cut": "cut_sessions", "kept": "keep_sessions", "excluded": "exclude_sessions"}
    added = snapshot.add(ask(markers=(str(markers),), **{flag[how]: (TYPED,)}))
    assert frozen_hits(added, "glossamerk") == (1 if how == "kept" else 0)
    assert frozen_hits(added, "dorvanel") == (0 if how == "excluded" else 1)
    got = manifest(added)["markers"]["sessions"]
    assert [(s["session"], s["settled"], s["kind"]) for s in got] == [(TYPED, how, "typed")]


def test_a_cut_session_with_no_marker_hit_is_refused(tmp_path):
    typed_session()
    with pytest.raises(snapshot.Refused, match="no marker"):
        snapshot.add(ask(cut_sessions=(TYPED,)))
    assert nothing_cut()


def swept_session():
    """A tool result whose opening holds the marker, beyond what the index keeps of it."""
    t = transcript(SWEPT, 300)
    t.user("read the notes")
    request = t.request()
    call = request.tool_use("Read", {"file_path": "/work/project/notes.md"})
    t.tool_result(call, MARKER + " " + "filler " * 400)
    t.user("wendlequist came after the result")
    t.write()
    walk()


def test_the_transcript_sweep_finds_a_marker_the_index_holds_no_part_of(tmp_path):
    swept_session()
    markers = text_file(tmp_path, "prompts.md", MARKER)
    plain = snapshot.add(ask("plain", markers=(str(markers),)))
    assert frozen_hits(plain, "wendlequist") == 1
    assert manifest(plain)["markers"]["sessions"] == []
    swept = snapshot.add(ask("swept", markers=(str(markers),), sweep_transcripts=True))
    assert found_words(swept.path, ("wendlequist",)) == []
    got = manifest(swept)["markers"]
    assert got["sweep_transcripts"] is True
    assert [(s["session"], s["found_in"], s["settled"]) for s in got["sessions"]] == [
        (SWEPT, "transcript", "cut")]


def test_a_marker_line_shorter_than_the_least_words_is_refused_naming_it(tmp_path):
    markers = text_file(tmp_path, "prompts.md", MARKER, "", "Expected:")
    with pytest.raises(snapshot.Refused, match="Expected") as refused:
        snapshot.add(ask(markers=(str(markers),)))
    assert f"{markers} line 3" in refused.value.what
    assert "snapshot.marker_min_words" in refused.value.fix
    assert nothing_cut()


def test_a_marker_file_in_config_applies_and_a_name_a_marker_holds_is_refused(tmp_path):
    markers = text_file(tmp_path, "prompts.md", MARKER)
    write_config(f'[snapshot]\nmarker_files = ["{markers}"]\n')
    with pytest.raises(snapshot.Refused, match="marker"):
        snapshot.add(ask("quillocrat", at=time.time() + 100))
    assert nothing_cut()


def test_a_notes_file_holding_a_marker_is_left_out(tmp_path):
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    (root / "plans").mkdir(parents=True)
    (root / "plans" / "test-plan.md").write_text(f"# Plan\n\nWe will {MARKER.upper()}.\n")
    (root / "plans" / "other.md").write_text("nothing of the test\n")
    markers = text_file(tmp_path, "prompts.md", MARKER)
    added = snapshot.add(ask(at=time.time() + 100, markers=(str(markers),)))
    frozen = added.path / snapshot.NOTES_DIR / snapshot.NOTES_ROOT_DIR / "plans"
    assert sorted(os.listdir(frozen)) == ["other.md"]
    assert {"notes": f"{root}/plans/test-plan.md", "why": "marker"} in excluded(added)
    assert found_words(added.path, ("quillocrat",)) == []
    assert manifest(added)["markers"]["notes_left_out"] == 1


# -- the review ----------------------------------------------------------------------------

#: The prompt a test is about to say; its last word is made up and said nowhere else.
PROMPT = ("what did we decide about the marrowgast ledger and its sprindle lock "
          "when the zentrobyl came up")


def review_sessions():
    """PLAIN said the prompt's opening; RARE shares its rarest words; COMMON shares one
    word said in many records."""
    t = transcript(PLAIN, 400)
    t.user("what did we decide about the marrowgast ledger and its sprindle lock")
    t.assistant("we decided nothing yet")
    t.write()
    t = transcript(RARE, 500)
    t.assistant("the sprindle lock guards the marrowgast ledger")
    t.write()
    t = transcript(COMMON, 600)
    for _ in range(6):
        t.assistant("the ledger again")
    t.write()
    walk()


def prompt_file(tmp_path):
    return text_file(tmp_path, "prompt.md", PROMPT)


def test_the_review_lists_the_records_likeliest_to_carry_the_prompt_and_refuses(tmp_path):
    review_sessions()
    with pytest.raises(snapshot.Refused, match="settle") as refused:
        snapshot.add(ask(prompt_file=str(prompt_file(tmp_path))))
    said = "\n".join(refused.value.lines)
    assert PLAIN in said and RARE in said
    assert "--keep-session" in refused.value.fix and "--at" in refused.value.fix
    assert nothing_cut()


def test_rarer_prompt_words_weigh_more_than_common_ones(tmp_path):
    t = transcript(RARE, 500)
    t.assistant("a sprindle was named once")
    t.write()
    t = transcript(COMMON, 600)
    for _ in range(6):
        t.assistant("the ledger again")
    t.write()
    walk()
    write_config("[snapshot]\nreview_shown = 1\n")
    prompt = text_file(tmp_path, "prompt.md", "tell me about the ledger and the sprindle")
    with pytest.raises(snapshot.Refused) as refused:
        snapshot.add(ask(prompt_file=str(prompt)))
    said = "\n".join(refused.value.lines)
    assert RARE in said and COMMON not in said


def test_settled_review_records_go_in_the_manifest_with_no_text_of_the_prompt(tmp_path):
    review_sessions()
    prompt = prompt_file(tmp_path)
    write_config("[snapshot]\nreview_shown = 2\n")
    added = snapshot.add(ask(prompt_file=str(prompt), keep_sessions=(PLAIN,),
                             exclude_sessions=(RARE,)))
    got = manifest(added)["review"]
    assert got["ran"] is True and got["days"] == 7 and got["shown"] == 2
    assert got["prompt_sha256"] == hashlib.sha256(prompt.read_bytes()).hexdigest()
    settled = {(r["session"], r["settled"]) for r in got["listed"]}
    assert settled == {(PLAIN, "kept"), (RARE, "excluded")}
    assert all(r["time"] < AT and r["score"] > 0 for r in got["listed"])
    assert [s["session"] for s in manifest(added)["markers"]["sessions"]] == [PLAIN]
    assert found_words(added.path, ("zentrobyl",)) == []
    assert frozen_hits(added, "sprindle") == 1


#: A writer that commits one write to the index at argv[1] and stops without closing, so
#: the write waits in the index's write-ahead log for a checkpoint.
PENDING_WRITER = """
import os, sqlite3, sys
conn = sqlite3.connect(sys.argv[1], isolation_level=None)
conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('first_read', '1')")
os._exit(0)
"""


def test_the_review_reads_the_live_index_and_leaves_its_files_as_they_were(tmp_path):
    review_sessions()
    path = index.db_path(index.current())
    subprocess.run([sys.executable, "-c", PENDING_WRITER, str(path)], check=True,
                   timeout=60)
    files = (path, path.with_name(f"{path.name}-wal"))
    before = [f.read_bytes() for f in files]
    assert before[1]
    review = snapshot_review.prepare(ask(prompt_file=str(prompt_file(tmp_path))),
                                     settings.read())
    assert {r.session for r in review.listed} >= {PLAIN, RARE}
    assert [f.read_bytes() if f.exists() else b"" for f in files] == before


def test_a_cut_with_no_prompt_file_says_no_review_ran():
    added = snapshot.add(ask(at=time.time() + 100))
    assert manifest(added)["review"] == {"ran": False}


def test_the_review_lists_a_notes_file_and_keep_notes_settles_it(tmp_path):
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    (root / "plans").mkdir(parents=True)
    (root / "plans" / "ledger.md").write_text("the marrowgast ledger needs its sprindle lock\n")
    (root / "plans" / "other.md").write_text("nothing shared here\n")
    prompt = prompt_file(tmp_path)
    at = time.time() + 100
    with pytest.raises(snapshot.Refused) as refused:
        snapshot.add(ask(at=at, prompt_file=str(prompt)))
    said = "\n".join(refused.value.lines)
    assert f"{root}/plans/ledger.md" in said and "other.md" not in said
    assert "--keep-notes" in refused.value.fix
    added = snapshot.add(ask(at=at, prompt_file=str(prompt), keep_notes=("plans/ledger.md",)))
    got = manifest(added)["review"]["listed"]
    assert [(r["notes"], r["settled"]) for r in got] == [(f"{root}/plans/ledger.md", "kept")]


def test_the_command_takes_the_settling_flags(tmp_path, capsys):
    review_sessions()
    prompt = str(prompt_file(tmp_path))
    at = str(AT)
    assert cli.main(["snapshot", "add", "p5", "--at", at, "--prompt-file", prompt]) == 3
    err = capsys.readouterr().err
    assert PLAIN in err and RARE in err and "settle" in err
    assert cli.main(["snapshot", "add", "p5", "--at", at, "--prompt-file", prompt,
                     "--keep-session", PLAIN, "--keep-session", RARE,
                     "--keep-session", COMMON]) == 0
    assert "p5" in snapshot.names()


def test_the_review_reads_notes_in_git_as_the_snapshot_freezes_them(tmp_path):
    review_sessions()
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    (root / "plans").mkdir(parents=True)
    (root / "plans" / "ledger.md").write_text("the marrowgast ledger needs a sprindle lock\n")
    env = {**os.environ, "GIT_AUTHOR_DATE": f"@{int(AT) - 50}",
           "GIT_COMMITTER_DATE": f"@{int(AT) - 50}", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "plans"]):
        subprocess.run(["git", "-C", str(root), *args], check=True, env=env)
    with pytest.raises(snapshot.Refused) as refused:
        snapshot.add(ask(prompt_file=str(prompt_file(tmp_path)),
                         keep_sessions=(PLAIN, RARE, COMMON)))
    assert f"{root}/plans/ledger.md" in "\n".join(refused.value.lines)
