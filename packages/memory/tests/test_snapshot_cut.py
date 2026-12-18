"""Cutting a memory snapshot: its folder and files, the part folder and its lock, the
config copies, the state template, the notes as they stood, the name's rules and the
command."""

import json
import os
import stat
import sys
import time
import tomllib

import pytest
from moxi.paths import Layout

from moxi_memory import cli, module, recalls, settings, snapshot, state

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")


def write_config(module_name, text):
    path = Layout(module_name).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def notes_root():
    from moxi_notes import api

    root = api.root()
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
                           snapshot.STATE_TEMPLATE_DIR, snapshot.CONFIG_DIR,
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
    assert sessions["claude"]["archives"] == [] and sessions["claude"]["account_dirs"] == []
    assert sessions["codex"]["archives"] == [] and sessions["cowork"]["enabled"] is False
    assert sessions["guard"]["transcript_read"] is True
    assert sessions["cut_list"] == str(added.path / snapshot.CUT_LIST)
    notes = read("notes")
    assert notes["root"] == str(added.path / snapshot.NOTES_DIR / snapshot.NOTES_ROOT_DIR)
    assert notes["snapshot"] == {"timer": False, "session_end": False}
    assert notes["export"]["after_snapshot"] is False
    assert not [n for n in os.listdir(config_dir) if n.endswith(".lock")]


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
    for table in snapshot.EMPTIED_TABLES:
        assert template_conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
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
