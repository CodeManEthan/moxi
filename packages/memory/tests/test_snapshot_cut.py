"""Cutting a memory snapshot: its folder and files, the part folder and its lock, the
config copies, the state template, the notes as they stood, the name's rules, the command,
and the index copy: the catch-up it needs, its trims, its records, the purge and the seal,
with no word made at or after the moment left in any byte of the snapshot."""

import json
import os
import re
import stat
import subprocess
import sys
import time
import tomllib

import pytest
from moxi.paths import Layout
from moxi_sessions import api

from moxi_memory import (cli, index, ingest, links, module, recalls, roots, settings, snapshot,
                         snapshot_index, state)



def first_read():
    """A live index whose first full read is done, with no folder to wait on: what a cut
    asks of the index before it copies it."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


@pytest.fixture(autouse=True)
def live_index():
    first_read()


def write_config(module_name, text):
    path = Layout(module_name).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def notes_root():
    link = links.load(links.NOTES, snapshot.NOTES_INTERFACE)
    root = link.api.root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def ask(name="p5", at=None, **kw):
    return snapshot.Ask(name=name, at=time.time() + 100 if at is None else at, **kw)


def manifest(added):
    with open(added.path / snapshot.MANIFEST, "rb") as fh:
        return tomllib.load(fh)


# -- the store and the settings -----------------------------------------------------------

def test_the_snapshots_store_is_data_an_uninstall_asks_about():
    store = module.STORES["snapshots"]
    assert store["root"] == "data" and store["path"] == snapshot.SNAPSHOTS_DIR
    assert store["rebuildable"] is False and store["retention"] == "keep"
    assert snapshot.snapshots_dir() == settings.data_dir() / "snapshots"


def test_the_snapshot_keys_and_their_defaults():
    read = settings.read()
    assert read["snapshot.exclude_notes"] == [] and read["snapshot.notes_dirs"] == []
    assert read["snapshot.repo_dirs"] == []
    assert read["snapshot.marker_files"] == [] and read["snapshot.marker_min_words"] == 8
    assert read["snapshot.review_days"] == 7 and read["snapshot.review_shown"] == 30


# -- names --------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["P5", "-p5", "p_5", "p5/x", "", "a" * 41])
def test_a_name_that_is_not_a_slug_is_refused(name):
    with pytest.raises(snapshot.Refused, match="not a snapshot name"):
        snapshot.add(ask(name))
    assert not snapshot.snapshots_dir().exists() or not os.listdir(snapshot.snapshots_dir())


def test_a_name_in_use_is_refused_and_the_path_names_nothing():
    first = snapshot.add(ask("msg4"))
    assert first.path.parent == snapshot.snapshots_dir()
    assert len(first.snapshot_id) == 12 and int(first.snapshot_id, 16) >= 0
    assert "msg4" not in str(first.path)
    with pytest.raises(snapshot.Refused, match="named msg4 exists"):
        snapshot.add(ask("msg4"))
    assert snapshot.names() == {"msg4": first.snapshot_id}


# -- the folder ------------------------------------------------------------------------

def test_a_cut_makes_the_snapshots_parts_read_only_but_runs_and_leaves_no_part():
    (notes_root() / "a.md").write_text("a note\n")
    added = snapshot.add(ask())
    held = sorted(os.listdir(added.path))
    assert held == sorted([snapshot.MANIFEST, snapshot.EXCLUDED, snapshot.CUT_LIST,
                           snapshot.CACHE_DIR, snapshot.STATE_TEMPLATE_DIR, snapshot.CONFIG_DIR,
                           snapshot.NOTES_DIR, snapshot.RUNS_DIR])
    for here, dirs, names in os.walk(added.path):
        if os.path.commonpath([here, added.path / snapshot.RUNS_DIR]) == str(
                added.path / snapshot.RUNS_DIR):
            assert os.stat(here).st_mode & stat.S_IWUSR
            continue
        assert not os.stat(here).st_mode & stat.S_IWUSR, here
        for name in names:
            assert not os.stat(os.path.join(here, name)).st_mode & 0o222, name
    assert sorted(os.listdir(snapshot.snapshots_dir())) == [added.snapshot_id,
                                                            snapshot.SNAPSHOTS_LOCK]


def test_the_manifest_says_what_was_cut_and_holds_no_record_text():
    at = time.time() + 100
    added = snapshot.add(ask("p5", at=at, exclude_sessions=("0190b000-dead",)))
    got = manifest(added)
    assert got["format"] == snapshot.FORMAT and got["name"] == "p5"
    assert got["id"] == added.snapshot_id and got["at"] == at
    from moxi_memory import index

    assert got["schema"] == len(index.SCHEMA)
    assert "moxi-memory" in got["versions"] and "moxi-sessions" in got["versions"]
    assert got["params"]["exclude_sessions"] == ["0190b000-dead"]
    assert got["cut_list"]["entries"] == 0 and "opencode" in got["cut_list"]["harnesses_left_out"]
    head = json.loads((added.path / snapshot.CUT_LIST).read_text().splitlines()[0])
    assert head["cut_list"] == 1 and head["at"] == at


def test_a_new_snapshot_holds_its_cut_list_as_sessions_jsonl_in_format_2():
    added = snapshot.add(ask())
    held = os.listdir(added.path)
    assert "sessions.jsonl" in held and "cut-list.jsonl" not in held
    assert manifest(added)["format"] == 2
    with open(added.path / "config" / "sessions" / "config.toml", "rb") as fh:
        assert tomllib.load(fh)["cut_list"] == str(added.path / "sessions.jsonl")
    assert snapshot.cut_list_file(added.path) == added.path / "sessions.jsonl"


def test_a_cut_that_fails_removes_its_part_and_its_lock(monkeypatch):
    def broken(*_a, **_kw):
        raise OSError("disk full")

    monkeypatch.setattr(snapshot, "write_config_copies", broken)
    with pytest.raises(OSError, match="disk full"):
        snapshot.add(ask())
    assert os.listdir(snapshot.snapshots_dir()) == []


def test_a_part_no_cut_holds_is_removed_and_one_held_is_kept():
    from moxi import files

    snaps = snapshot.snapshots_dir()
    snaps.mkdir(parents=True)
    stale = snaps / ".0123456789ab.part"
    (stale / "notes").mkdir(parents=True)
    (stale / "notes" / "a.md").write_text("x")
    os.chmod(stale / "notes" / "a.md", 0o400)
    os.chmod(stale / "notes", 0o500)
    held = snaps / ".abcdefabcdef.part"
    held.mkdir()
    with files.lock(snaps / ".abcdefabcdef.part.lock", timeout_s=0):
        assert snapshot.remove_stale_parts() == ["0123456789ab"]
        assert held.is_dir() and not stale.exists()
    assert snapshot.remove_stale_parts() == ["abcdefabcdef"]
    assert os.listdir(snaps) == []


# -- the config copies --------------------------------------------------------------------

def test_the_config_copies_keep_the_operators_keys_and_set_the_snapshots():
    write_config("memory", "[recall]\nmax_points = 3\n[ingest.timer]\nenabled = true\n")
    write_config("sessions", '[claude]\narchives = ["/srv/archive"]\n[cowork]\nenabled = true\n')
    write_config("notes", "[snapshot]\ntimer = true\n")
    notes_root()
    added = snapshot.add(ask())
    config_dir = added.path / snapshot.CONFIG_DIR

    def read(name):
        with open(config_dir / name / "config.toml", "rb") as fh:
            return tomllib.load(fh)

    memory = read("memory")
    assert memory["recall"]["max_points"] == 3 and memory["ingest"]["timer"]["enabled"] is False
    sessions = read("sessions")
    assert sessions["claude"]["archives"] == []
    assert sessions["codex"]["archives"] == [] and sessions["cowork"]["enabled"] is False
    assert sessions["guard"]["transcript_read"] is True
    assert sessions["cut_list"] == str(added.path / snapshot.CUT_LIST)
    notes = read("notes")
    assert notes["root"] == str(added.path / snapshot.NOTES_DIR / snapshot.NOTES_ROOT_DIR)
    assert notes["snapshot"] == {"timer": False, "session_end": False}
    assert notes["export"]["after_snapshot"] is False
    assert not [n for n in os.listdir(config_dir) if n.endswith(".lock")]


@pytest.mark.parametrize(("form", "text"), [
    ("table", '[snapshot]\nexclude_notes = ["hand-tests/**"]\nmarker_files = ["{d}/prompt-p5.md"]\n'
    'notes_dirs = ["{d}/hand-notes"]\nrepo_dirs = ["{d}/hand-repo"]\n'),
    ("dotted", 'snapshot.exclude_notes = ["hand-tests/**"]\nsnapshot.marker_files = ["{d}/prompt-p5.md"]\n'
    'snapshot.notes_dirs = ["{d}/hand-notes"]\nsnapshot.repo_dirs = ["{d}/hand-repo"]\n'
    "snapshot.near_hours = 5\n"),
])
def test_the_memory_config_copy_names_no_hand_test_notes_repo_or_marker(
        tmp_path, monkeypatch, short_home, form, text):
    stand_in = tmp_path / "stand-in"
    stand_in.mkdir()
    (stand_in / "prompt-p5.md").write_text("a marker line that names the hand test here\n")
    repo = stand_in / "hand-repo"
    repo.mkdir()
    (stand_in / "hand-notes").mkdir()
    for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                  "commit", "-q", "--allow-empty", "-m", "first"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                       env={**os.environ, "GIT_COMMITTER_DATE": "2000-01-01T00:00:00",
                            "GIT_AUTHOR_DATE": "2000-01-01T00:00:00"})
    write_config("memory", text.replace("{d}", stand_in.as_posix()))
    notes_root()
    first_read()  # in the short home, where the clone stays under Windows' 260 characters
    added = snapshot.add(ask())
    copy = added.path / snapshot.CONFIG_DIR / "memory" / "config.toml"
    held = copy.read_text(encoding="utf-8")
    for word in ("hand-tests", "prompt-p5", "hand-notes", "hand-repo", stand_in.as_posix(),
                 "exclude_notes", "marker_files", "notes_dirs", "repo_dirs"):
        assert word not in held
    with open(copy, "rb") as fh:
        kept = tomllib.load(fh).get("snapshot")
    assert kept == ({"near_hours": 5} if form == "dotted" else None)
    monkeypatch.setenv("MOXI_MEMORY_CONFIG_HOME", str(added.path / snapshot.CONFIG_DIR))
    read = settings.read()
    for key in snapshot.CONFIG_LEFT_OUT["memory"]:
        assert read[key] == [] and read.source(key) == "default"
    assert read["guard.snapshot_read"] is True


LIVE_WITH_COMMENTS = {
    "memory": (
        "# the top: hand test p5 is cut here\n"
        'index.tail_chars = 500\n'
        'redact.sets = ["credentials", "broad"]  # after a kept key: hand test p5\n'
        "# after a kept key, on its own line: hand test p5\n"
        "[recall]\nmax_points = 3\n"
        '[export.dirs]\n"/srv/proj" = "/srv/export"\n'
        "[snapshot]\n"
        "# the prompts of hand test p5\n"
        'exclude_notes = ["held-out/**"]\n'
        "# the marker of hand test p5\n"
        'marker_files = ["/srv/marker.md"]\n'
        "# the notes of hand test p5\n"
        'notes_dirs = ["/srv/n"]\n'
        "# the repo of hand test p5\n"
        'repo_dirs = ["/srv/r"]\n'
        "near_hours = 5\n"),
    "sessions": (
        "# the top: hand test p5 is cut here\n"
        "list.recent_s = 60  # after a kept key: hand test p5\n"
        "# above a kept key: hand test p5\n"
        '[cowork]\ndesktop_dirs = ["/srv/desktop"]\n'
        '[claude]\nprojects = "/srv/projects"\n'),
    "notes": (
        "# the top: hand test p5 is cut here\n"
        "snapshot.interval_minutes = 30\n"
        "# above a kept key: hand test p5\n"
        'exclude = ["/srv/private"]  # after a kept key: hand test p5\n'
        '[export]\ninline_files = 4\n'),
}


def test_the_config_copies_hold_no_comment_and_every_kept_key_reads_as_live(tmp_path):
    live = {}
    for name, text in LIVE_WITH_COMMENTS.items():
        write_config(name, text)
        live[name] = tomllib.loads(text)
    snapshot.write_config_copies(tmp_path / "config", final=tmp_path / "final", notes_root=None)

    def read(name):
        held = (tmp_path / "config" / name / "config.toml").read_text(encoding="utf-8")
        assert "#" not in held and "hand test" not in held, held
        return tomllib.loads(held)

    memory = read("memory")
    assert {key: memory[key] for key in ("index", "redact", "recall", "export")} == {
        key: live["memory"][key] for key in ("index", "redact", "recall", "export")}
    assert memory["snapshot"] == {"near_hours": 5}
    sessions = read("sessions")
    for key in ("list", "cowork"):
        assert {k: v for k, v in sessions[key].items() if k != "enabled"} == live["sessions"][key]
    assert sessions["claude"] == {**live["sessions"]["claude"], "archives": []}
    notes = read("notes")
    assert notes["exclude"] == ["/srv/private"] and notes["export"]["inline_files"] == 4
    assert notes["snapshot"]["interval_minutes"] == 30


# -- the notes ----------------------------------------------------------------------------

def test_the_notes_root_and_a_named_notes_dir_are_frozen_with_exclusions(tmp_path):
    root = notes_root()
    (root / "plans").mkdir()
    (root / "plans" / "idea.md").write_text("an idea\n")
    (root / "hand-tests").mkdir()
    (root / "hand-tests" / "prompts.md").write_text("the test prompts\n")
    other = tmp_path / "project-notes"
    other.mkdir()
    (other / "design.md").write_text("a design\n")
    write_config("memory", '[snapshot]\nexclude_notes = ["hand-tests/**"]\n')
    added = snapshot.add(ask(notes_dirs=(str(other),)))
    frozen = added.path / snapshot.NOTES_DIR
    assert (frozen / "root" / "plans" / "idea.md").read_text() == "an idea\n"
    assert not (frozen / "root" / "hand-tests" / "prompts.md").exists()
    assert (frozen / "1" / "design.md").read_text() == "a design\n"
    got = manifest(added)["notes"]
    assert got["held"] is True and got["root_held"] is True
    assert [(f["live"], f["copy"]) for f in got["folders"]] == [
        (str(root), "notes/root"), (str(other), "notes/1")]
    assert ["hand-tests/prompts.md", "excluded"] in got["folders"][0]["left_out"]
    excluded = [json.loads(line) for line in
                (added.path / snapshot.EXCLUDED).read_text().splitlines()]
    assert {"notes": f"{root}/hand-tests/prompts.md", "why": "excluded"} in excluded


def test_a_notes_dir_that_isnt_there_is_refused_before_anything_is_cut(tmp_path):
    with pytest.raises(snapshot.Refused, match="no notes folder"):
        snapshot.add(ask(notes_dirs=(str(tmp_path / "gone"),)))
    assert not snapshot.snapshots_dir().exists() or os.listdir(snapshot.snapshots_dir()) == []


# -- the state template ------------------------------------------------------------------

def test_the_state_template_keeps_the_kept_sessions_empties_the_queues_and_the_log(tmp_path):
    at = 1_700_000_000.0
    conn = state.connect()
    conn.executemany("INSERT INTO sessions (harness, session_id, label, newest, written) "
                     "VALUES (?, ?, 'proj', ?, ?)",
                     [("claude", "kept", at + 50, at + 60), ("claude", "gone", at - 9, at - 9)])
    state.ask(conn, "walk", at + 5)
    state.ask_removal(conn, at + 5)
    conn.close()
    log = recalls.recall_dir() / recalls.LOG
    log.mkdir(parents=True)
    (log / "kept.jsonl").write_text(json.dumps({"at": at - 5, "fork": "f1"}) + "\n"
                                    + json.dumps({"at": at + 5, "fork": "f2"}) + "\n"
                                    + json.dumps({"fork": "f3"}) + "\n")
    template = tmp_path / "template"
    snapshot.copy_state(template / state.STATE_DB)
    snapshot.make_state_template(template, at=at, kept={("claude", "kept"): at - 1})
    from moxi import store

    template_conn = store.connect(template / state.STATE_DB, create=False)
    assert template_conn.execute("SELECT session_id, newest, written FROM sessions").fetchall() == [
        ("kept", at - 1, at)]
    tables = {name for (name,) in template_conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    # Every table that may hold a row is named here. sessions keeps the cut's
    # sessions, first_setup is the schema's one setup row, and _moxi_store_owner
    # is the claim the core writes when it migrates the copied store. Every other
    # table, a later one too, is empty, and removal above all.
    for table in tables - {"_moxi_store_owner", "first_setup", "sessions"}:
        count = template_conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        assert count == 0, table
    template_conn.close()
    lines = (template / recalls.DIR_NAME / recalls.LOG / "kept.jsonl").read_text().splitlines()
    assert [json.loads(x)["fork"] for x in lines] == ["f1"]
    live = state.connect()
    assert live.execute("SELECT count(*) FROM sessions").fetchone()[0] == 2
    live.close()


# -- the command ---------------------------------------------------------------------------

def test_the_command_cuts_one_and_names_its_path(capsys):
    code = cli.main(["snapshot", "add", "p5", "--at", str(time.time() + 100)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "snapshot p5 cut at" in out and str(snapshot.snapshots_dir()) in out
    assert list(snapshot.names()) == ["p5"]


def test_the_command_refuses_a_moment_it_cant_read_and_a_name_in_use(capsys):
    assert cli.main(["snapshot", "add", "p5", "--at", "whenever"]) == 2
    assert "--at" in capsys.readouterr().err
    assert cli.main(["snapshot", "add", "p5", "--at", str(time.time() + 100)]) == 0
    assert cli.main(["snapshot", "add", "p5", "--at", str(time.time() + 100)]) == 3
    assert "named p5 exists" in capsys.readouterr().err


# -- the index copy ------------------------------------------------------------------------

T = api.testing
#: When the made-up transcripts start, a day before the test runs.
START = float(int(time.time()) - 86_400)
#: The moment the index tests cut at, a little after they start.
AT = START + 100
KEPT, EXCLUDED, LATER, MARKED = ("0190b000-0000-7000-8000-00000000a001",
                                 "0190b000-0000-7000-8000-00000000a002",
                                 "0190b000-0000-7000-8000-00000000a003",
                                 "0190b000-0000-7000-8000-00000000a004")
#: Words made up for the test that the snapshot must not hold in any byte: text dated at
#: or after the moment, text dated before it that sits after a later-dated line, a
#: subagent's file the cut list holds none of, a session left out by name, a session
#: begun after the moment, and a marker line with what follows it in its session.
GONE = ("vorplenty", "glimbrask", "skelvane", "quorvex", "fennastrel", "plimsoddle",
        "drevanick", "cindertak", "morrowisk")
#: Words dated before the moment, which the snapshot's index keeps: the last of them in
#: the lead-up of the session cut at a marker.
KEEP = ("brackenfold", "tillowmere", "haspelune")
#: A marker line, as a hand-test set holds one.
MARKER = "please compare the cindertak wording against the narrow one we used before"


def walk():
    config = {"harnesses": ["claude", "codex", "pi"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    report = ingest.run("walk", None, None, config=config, launcher=links.Link(links.NONE),
                        then=lambda args: None)
    assert not report.busy


def plant():
    """Three sessions under Claude Code's root, each with words made up for the test,
    then a walk, so the live index holds every word. Each transcript numbers its lines
    from its own place, since a Claude Code line's id is its key in the index."""
    root = api.root("claude")
    t = T.ClaudeTranscript(root, session_id=KEPT, start=START)
    t.user("brackenfold is the word to keep")
    request = t.request()
    call = request.tool_use("Read", {"file_path": "/work/project/a.py"})
    t.tool_result(call, "tillowmere kept output")
    sub = t.subagent("a0190b00000000a1")
    sub._count = 1000
    sub.clock = AT + 10
    sub.user("a subagent begun after the moment")
    sub.clock = AT - 3
    sub.user("fennastrel was written after a later line of its file")
    t.clock = AT + 600
    t.user("skelvane queued after the moment")
    t.clock = AT - 5
    t.user("quorvex is dated before the moment and sits after a later line")
    t.clock = AT + 30
    t.user("vorplenty came after the moment")
    request = t.request()
    call = request.tool_use("Bash", {"command": "ls"})
    t.tool_result(call, "glimbrask output after the moment")
    t.write()
    left = T.ClaudeTranscript(root, session_id=EXCLUDED, start=START)
    left._count = 2000
    left.user("plimsoddle is in a session left out by name")
    left.write()
    later = T.ClaudeTranscript(root, session_id=LATER, start=AT + 50)
    later._count = 3000
    later.user("drevanick began after the moment")
    later.write()
    marked = T.ClaudeTranscript(root, session_id=MARKED, start=START)
    marked._count = 4000
    marked.user("haspelune is the lead-up to the marker")
    marked.assistant(f"the plan: {MARKER}")
    request = marked.request()
    call = request.tool_use("Bash", {"command": "ls"})
    marked.tool_result(call, "morrowisk followed the marker before the moment")
    marked.write()
    walk()


#: A writer that commits one write to the index at argv[1] and stops without closing, so
#: the write waits in the index's write-ahead log for a checkpoint.
PENDING_WRITER = """
import os, sqlite3, sys
conn = sqlite3.connect(sys.argv[1], isolation_level=None)
conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('first_read', '1')")
os._exit(0)
"""


def leave_a_pending_wal():
    """Leave a write in the live index's write-ahead log, as a writer stopped before its
    checkpoint does, so a connection whose close checkpoints it changes the live files."""
    path = index.db_path(index.current())
    subprocess.run([sys.executable, "-c", PENDING_WRITER, str(path)], check=True,
                   timeout=60)
    assert os.path.getsize(f"{path}-wal") > 0


def live_files():
    n = index.current()
    return {suffix: (index.db_path(n).with_name(index.db_path(n).name + suffix).read_bytes()
                     if index.db_path(n).with_name(index.db_path(n).name + suffix).exists()
                     else b"")
            for suffix in ("", "-wal")}


def found_words(top, words):
    """Each of `words` found whole, case folded, in the raw bytes of a file under `top`,
    with the file. A word lies whole where it is kept as text; the full-text index keeps
    its terms stemmed and prefix-compressed, each dropping the front it shares with the
    term before it, so this finds only some of those. No test of the bytes around a word,
    since a record's header byte before its text can read as a letter."""
    out = []
    for here, _dirs, names in os.walk(top):
        for name in names:
            with open(os.path.join(here, name), "rb") as fh:
                data = fh.read().lower()
            out.extend((w, os.path.join(here, name)) for w in words if w.encode() in data)
    return out


def frozen_env(added):
    return {**os.environ, "MOXI_MEMORY_CACHE_HOME": str(added.path / snapshot.CACHE_DIR)}


def test_no_word_made_at_or_after_the_moment_is_in_any_byte_of_the_snapshot(tmp_path):
    plant()
    assert {w for w, _ in found_words(index.index_dir(), GONE + KEEP)} == set(GONE + KEEP)
    markers = tmp_path / "prompts.md"
    markers.write_text(MARKER + "\n")
    leave_a_pending_wal()
    before = live_files()
    added = snapshot.add(ask("p5", at=AT, exclude_sessions=(EXCLUDED,),
                             markers=(str(markers),)))
    assert found_words(added.path, GONE) == []
    assert live_files() == before
    with index.open_read(frozen_env(added)) as reader:
        for word in KEEP:
            assert reader.conn.execute(
                "SELECT count(*) FROM rows_fts WHERE rows_fts MATCH ? UNION ALL "
                "SELECT count(*) FROM tails_fts WHERE tails_fts MATCH ?",
                (word, word)).fetchall() != [(0,), (0,)], word
        sessions = {r[0] for r in reader.conn.execute("SELECT session_id FROM rows")}
        assert sessions == {KEPT, MARKED}
        assert reader.conn.execute("SELECT max(time) FROM rows").fetchone()[0] < AT


def test_the_marker_and_what_follows_it_leave_the_index_where_placement_cant_see_them(
        monkeypatch, tmp_path):
    """The time trim at a marker's moment keeps the marker and what follows it out of the
    index copy on its own when placement against the cut list keeps the session's records,
    as it does for a record whose index time and line time differ."""
    plant()
    place = snapshot_index._place

    def blind(conn, key, by_path, out):
        return True if key == ("claude", MARKED) else place(conn, key, by_path, out)

    monkeypatch.setattr(snapshot_index, "_place", blind)
    markers = tmp_path / "prompts.md"
    markers.write_text(MARKER + "\n")
    added = snapshot.add(ask("p5", at=AT, exclude_sessions=(EXCLUDED,),
                             markers=(str(markers),)))
    assert found_words(added.path, ("cindertak", "morrowisk")) == []
    with index.open_read(frozen_env(added)) as reader:
        assert reader.conn.execute("SELECT count(*) FROM rows_fts WHERE rows_fts MATCH ?",
                                   ("haspelune",)).fetchone()[0] == 1


def test_the_purge_leaves_no_old_file_beside_the_index_copy_or_the_template():
    plant()
    added = snapshot.add(ask("p5", at=AT, exclude_sessions=(EXCLUDED,)))
    index_dir = added.path / snapshot.CACHE_DIR / settings.MODULE / index.INDEX_DIR
    assert sorted(os.listdir(index_dir)) == ["index-1.db", "index-1.db-shm",
                                             "index-1.db-wal", "index-1.lock",
                                             index.POINTER]
    assert (index_dir / "index-1.db-wal").stat().st_size == 0
    template = added.path / snapshot.STATE_TEMPLATE_DIR
    assert sorted(n for n in os.listdir(template) if (template / n).is_file()) == [
        state.STATE_DB, f"{state.STATE_DB}-shm", f"{state.STATE_DB}-wal"]


def test_the_index_copy_records_the_moment_and_its_roots_answered_at_it():
    plant()
    added = snapshot.add(ask("p5", at=AT, exclude_sessions=(EXCLUDED,)))
    with index.open_read(frozen_env(added)) as reader:
        conn = reader.conn
        assert float(index.meta_get(conn, index.SNAPSHOT_AT_KEY)) == AT
        assert index.meta_get(conn, "snapshot_name") == "p5"
        assert index.meta_get(conn, "snapshot_schema") == str(len(index.SCHEMA))
        assert float(index.meta_get(conn, "last_walk.claude")) == AT
        assert conn.execute("SELECT max(read) FROM sources").fetchone()[0] <= AT
        held = {r[0] for r in conn.execute("SELECT DISTINCT session_id FROM sources")}
        assert held == {KEPT, MARKED}
        assert conn.execute("SELECT DISTINCT cursor, reuse FROM sources").fetchall() == [
            (None, None)]
        claude = roots.read(conn, "claude")
        assert [r.path for r in claude] == [str(api.root("claude"))]
        assert all(r.answered and r.listed_whole and r.last_walk_at == AT and not r.retry
                   for r in claude)
    template = added.path / snapshot.STATE_TEMPLATE_DIR / state.STATE_DB
    from moxi import store

    conn = store.connect_read_only(template)
    try:
        got = conn.execute("SELECT session_id, newest FROM sessions").fetchall()
    finally:
        conn.close()
    assert sorted(sid for sid, _ in got) == [KEPT, MARKED] and all(n < AT for _, n in got)
    got = manifest(added)["index"]
    assert got["sessions"] == 2 and got["sessions_left_out"] >= 2


def test_the_records_clear_each_sources_read_keys_but_a_compressed_rollouts_mark(tmp_path):
    """A source's cursor and reuse keys say how far a writer read its file and how the
    file stood then, which was after the moment; a compressed rollout's mark says neither."""
    from moxi import store

    db = tmp_path / "index-1.db"
    conn = store.connect(db)
    try:
        store.migrate(conn, index.SCHEMA)
        compressed = json.dumps("compressed")
        conn.executemany(
            "INSERT INTO sources (harness, source, session_id, cursor, reuse, read) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [("claude", "/a.jsonl", KEPT, json.dumps({"offset": 4640}),
              json.dumps([4640, int((AT + 86_400) * 1e9), 1, 2]), AT + 86_400),
             ("codex", "/b.jsonl.zst", MARKED, None, compressed, AT - 10)])
    finally:
        conn.close()
    cut_list = tmp_path / "cut-list.jsonl"
    cut_list.write_text(json.dumps({"cut_list": 1, "at": AT, "harnesses": ["claude", "codex"],
                                    "left_out": []}) + "\n")
    snapshot_index.write_records(db, at=AT, name="p5", cut_list=cut_list)
    conn = store.connect_read_only(db)
    try:
        got = conn.execute("SELECT source, cursor, reuse, read FROM sources "
                           "ORDER BY source").fetchall()
    finally:
        conn.close()
    assert got == [("/a.jsonl", None, None, AT), ("/b.jsonl.zst", None, compressed, AT - 10)]


def test_the_snapshots_index_refuses_a_writer():
    plant()
    added = snapshot.add(ask("p5", at=AT, exclude_sessions=(EXCLUDED,)))
    with pytest.raises(index.SnapshotIndex):
        with index.writer(frozen_env(added)) as w:
            w.connect()


def test_a_cut_refuses_an_index_that_has_not_caught_up_to_the_moment():
    plant()
    with pytest.raises(snapshot.Refused, match="last read before the moment") as refused:
        snapshot.add(ask("p5", at=time.time() + 100))
    assert str(api.root("claude")) in refused.value.what
    assert "moxi memory ingest" in refused.value.fix
    assert not snapshot.snapshots_dir().exists()


@pytest.mark.parametrize("change", ["unanswered", "retry", "waiting"])
def test_a_root_not_caught_up_refuses_the_cut_and_names_it(change):
    plant()
    root_path = str(api.root("claude"))
    if change == "waiting":
        conn = state.connect()
        conn.execute("INSERT INTO waiting (harness, source, session_id, lookup, root_dir, "
                     "why, since) VALUES ('claude', ?, 's', 'x', ?, 'busy', 1)",
                     (f"{root_path}/-work-project/s.jsonl", root_path))
        conn.close()
    else:
        with index.writer() as w:
            conn = w.connect()
            records = roots.read(conn, "claude")
            for record in records:
                if change == "unanswered":
                    record.answered, record.why = False, roots.OFFLINE
                else:
                    record.retry = (f"{root_path}/-work-project/s.jsonl",)
            roots.write(conn, "claude", records)
            conn.close()
    with pytest.raises(snapshot.Refused, match=re.escape(root_path)) as refused:
        snapshot.add(ask("p5", at=AT))
    assert "moxi memory ingest" in refused.value.fix
    assert not snapshot.snapshots_dir().exists()


def test_a_cut_with_no_live_index_is_refused():
    for n in index.generations():
        for suffix in ("", "-wal", "-shm"):
            index.db_path(n).with_name(index.db_path(n).name + suffix).unlink(missing_ok=True)
    index.pointer_path().unlink()
    with pytest.raises(snapshot.Refused, match="no memory index") as refused:
        snapshot.add(ask("p5"))
    assert "moxi memory ingest" in refused.value.fix


def test_a_session_whose_transcript_cant_be_read_again_leaves_the_index_whole(monkeypatch):
    from moxi_memory import snapshot_index

    plant()

    def unreadable(*_a, **_kw):
        raise api.Unreadable("gone mid-read")

    monkeypatch.setattr(api, "records", unreadable)
    added = snapshot.add(ask("p5", at=AT, exclude_sessions=(EXCLUDED, MARKED)))
    assert found_words(added.path, GONE + KEEP) == []
    excluded = [json.loads(line) for line in
                (added.path / snapshot.EXCLUDED).read_text().splitlines()]
    assert {"harness": "claude", "session": KEPT, "why": snapshot_index.UNPLACED} in excluded
    assert {"session": EXCLUDED, "why": "excluded"} in excluded
    assert manifest(added)["index"]["sessions"] == 0
