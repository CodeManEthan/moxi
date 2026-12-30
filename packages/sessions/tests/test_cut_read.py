"""Reading through a cut list: with `cut_list` set, every listing, find and read-by-id
gives only the list's entries, never a byte past an entry's byte; an entry that no longer
checks out is refused with why; an archive folder is tested before anything in it is
opened."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import write_config
from moxi_dev.testing import toml_string

from moxi import archives as core_archives
from moxi.config import ConfigError
from moxi_sessions import (api, archives, cli, cutlist, doctor, find, locate, read,
                           readguard, source)
from moxi_sessions.errors import Unreadable
from moxi_sessions.testing import ClaudeTranscript, CodexRollout
from moxi_sessions.testing.claude import START

SESSION_A = "0190b000-0000-7000-8000-0000000000a1"
SESSION_B = "0190b000-0000-7000-8000-0000000000b2"
THREAD = "0190a000-0000-7000-8000-00000000c0d1"
#: The moment the lists here are cut at: after a session's first two records.
AT = START + 1.5
#: A short answer wait for a folder that never answers, and what a call may take past it.
WAIT_S = 0.6
SLACK_S = 1.5


@pytest.fixture(autouse=True)
def fresh():
    archives.forget()
    readguard.reset()
    yield
    archives.forget()
    readguard.reset()


@pytest.fixture
def roots(tmp_path, monkeypatch, own_config):
    """Each harness's live root under the test's own folders, and an archive folder for
    Claude Code configured."""
    return own_roots(tmp_path, monkeypatch, own_config)


def own_roots(tmp_path, monkeypatch, own_config) -> dict:
    """`roots` for a test file of its own: the roots, the archive folder, the cut list's
    path and the config root, by name."""
    home = tmp_path / "own-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(tmp_path / "pi"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    for name in ("GROK_HOME", "MUSE_SESSIONS_DIR", "PI_CODING_AGENT_DIR"):
        monkeypatch.delenv(name, raising=False)
    out = {"claude": tmp_path / "claude" / "projects", "codex": tmp_path / "codex" / "sessions",
           "archive": tmp_path / "archive", "list": tmp_path / "snap" / "cut-list.jsonl",
           "config": own_config}
    configure(out)
    return out


def configure(roots, *, cut: bool = False, wait_s: float | None = None) -> None:
    """sessions' config: the archive folder, and with `cut` the cut list."""
    text = f"[claude]\narchives = [{str(roots['archive'])!r}]\n"
    if wait_s is not None:
        text += f"[archives]\nanswer_wait_s = {wait_s}\n"
    if cut:
        text = f"cut_list = {str(roots['list'])!r}\n" + text
    write_config(roots["config"], text.replace("'", '"'))
    archives.forget()


def never_answers(monkeypatch) -> None:
    """Swap the archive answer test for a child that never answers."""
    monkeypatch.setattr(core_archives, "_argv", lambda archive_dir: [
        sys.executable, "-I", "-S", "-c", "import time; time.sleep(60)", archive_dir])


def claude_session(root: Path, session: str = SESSION_A, *, start: float = START,
                   texts=("one", "two", "three after the moment", "four after it")):
    """A transcript whose line n is dated `start + n - 1`, a user and an assistant line
    in turn."""
    t = ClaudeTranscript(root, session_id=session, start=start)
    for number, text in enumerate(texts):
        (t.user if number % 2 == 0 else t.assistant)(text)
    return t


def cut(roots, *, at: float = AT) -> None:
    """Make the cut list at `at` from the live roots, then name it in the config."""
    configure(roots)
    api.make_cut_list(at, roots["list"])
    configure(roots, cut=True)


def texts(item) -> list[str]:
    with read.records(item) as got:
        return [record.text for record in got if record.kind == "message"]


# --- listings and finds give the list's entries ------------------------------------------------

def test_with_a_cut_list_find_sources_and_corpus_give_only_its_entries_with_their_bytes(roots):
    a = claude_session(roots["claude"])
    path = a.write()
    claude_session(roots["claude"], SESSION_B, start=AT + 10).write()
    cut(roots)
    byte = a.offset(3)

    found = find.find("claude", SESSION_A)
    assert found.found and found.held_in == "cut"
    assert [(h.source.path, h.size) for h in found.hits] == [(str(path), byte)]
    assert not find.find("claude", SESSION_B).found

    listing = find.sources("claude")
    assert listing.ok and listing.held_in == "cut"
    assert [(e.source.session_id, e.size) for e in listing] == [(SESSION_A, byte)]
    assert listing.entries[0].mtime_ns <= AT * 1_000_000_000
    assert [[e.source.session_id for e in each] for each in find.corpus("claude")] == [
        [SESSION_A]]
    assert texts(listing.entries[0]) == ["one", "two"]


def test_a_bare_source_read_while_a_cut_list_is_set_stops_at_its_entrys_byte(roots):
    path = claude_session(roots["claude"]).write()
    cut(roots)

    assert texts(source.Source("claude", str(path), SESSION_A)) == ["one", "two"]
    assert texts(locate.locate("claude", SESSION_A)) == ["one", "two"]


def test_the_roots_are_the_lists_roots_of_kind_cut_and_the_guard_keeps_the_live_ones(
        roots, tmp_path):
    claude_session(roots["claude"]).write()
    cut(roots)

    assert source.roots("claude") == (
        source.HarnessRoot(roots["claude"], "cut", cut_from="live"),)
    assert source.roots("opencode") == ()
    assert source.root_kind("claude", roots["claude"]) == "cut"
    guarded = readguard.transcript_roots()
    assert ("claude", str(roots["claude"])) in guarded
    assert ("opencode", str(tmp_path / "data" / "opencode" / "opencode.db")) in guarded


def test_a_root_the_list_doesnt_hold_and_a_harness_it_leaves_out_are_refused(roots, tmp_path):
    claude_session(roots["claude"]).write()
    other = tmp_path / "other-projects"
    claude_session(other, SESSION_B).write()
    cut(roots)

    listing = find.sources("claude", root=other)
    assert not listing.ok and "is not among the sessions shown here" in listing.reason
    probe = find.find("claude", SESSION_B, root=other).probes[0]
    assert probe.outcome.startswith("refused: ") and f"listed in {roots['list']}" in probe.outcome
    left_out = find.sources("opencode")
    assert not left_out.ok
    assert "no opencode session is among those shown here" in left_out.reason
    assert [listing.ok for listing in find.corpus("opencode")] == [False]
    with pytest.raises(Unreadable, match="is not among the sessions shown here"):
        texts(source.Source("claude", str(other / "-work-project" / f"{SESSION_B}.jsonl"),
                            SESSION_B))


# --- an entry that no longer checks out -----------------------------------------------------

def test_an_entry_whose_file_changed_is_refused_with_why_and_never_read_whole(roots):
    a = claude_session(roots["claude"])
    path = a.write()
    cut(roots)
    path.write_bytes(path.read_bytes().replace(b'"one"', b'"ONE"'))

    listing = find.sources("claude")
    assert listing.ok and list(listing) == []
    assert [why for _, why in listing.unreadable] == [
        "changed since it was listed: the file's bytes before its cut differ"]
    found = find.find("claude", SESSION_A)
    assert not found.found and found.unknown
    assert found.probes[0].outcome.startswith("unreadable: changed since it was listed")
    at = locate.locate("claude", SESSION_A)
    assert at.source is None and at.refused[0][1].startswith("changed since it was listed")
    with pytest.raises(Unreadable, match="changed since it was listed"):
        texts(source.Source("claude", str(path), SESSION_A))


def test_a_gone_live_file_is_read_from_its_archive_copy_up_to_its_byte(roots):
    a = claude_session(roots["claude"])
    path = a.write()
    copy = roots["archive"] / "-work-project" / f"{SESSION_A}.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(path.read_bytes())
    cut(roots)
    path.unlink()

    hit = find.find("claude", SESSION_A).hits[0]
    assert (hit.source.path, hit.size) == (str(copy), a.offset(3))
    assert texts(hit) == ["one", "two"]
    assert texts(source.Source("claude", str(path), SESSION_A)) == ["one", "two"]
    copy.unlink()
    listing = find.sources("claude")
    assert [why for _, why in listing.unreadable] == [
        "changed since it was listed: the file is gone, and its archive copy is gone"]


def test_an_archive_that_doesnt_answer_is_refused_within_one_wait_never_opened(
        roots, monkeypatch):
    a = claude_session(roots["claude"])
    path = a.write()
    copy = roots["archive"] / "-work-project" / f"{SESSION_A}.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(path.read_bytes())
    cut(roots)
    configure(roots, cut=True, wait_s=WAIT_S)
    never_answers(monkeypatch)
    path.unlink()

    began = time.monotonic()
    found = find.find("claude", SESSION_A)
    listings = find.corpus("claude")
    took = time.monotonic() - began
    assert took < 2 * WAIT_S + SLACK_S
    assert not found.found and found.unknown
    assert "is offline: no answer within" in found.probes[0].outcome
    assert [why for _, why in listings[0].unreadable] == [
        f"the file is gone, and the archive folder {roots['archive']} it is read from is "
        f"offline: no answer within {WAIT_S:g} s"]
    with pytest.raises(Unreadable, match="is offline"):
        texts(source.Source("claude", str(path), SESSION_A))


def test_the_doctor_row_tests_an_archive_before_it_opens_anything_there(roots, monkeypatch):
    a = claude_session(roots["claude"])
    path = a.write()
    copy = roots["archive"] / "-work-project" / f"{SESSION_A}.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(path.read_bytes())
    cut(roots)
    configure(roots, cut=True, wait_s=WAIT_S)
    never_answers(monkeypatch)
    path.unlink()
    opened: list[str] = []
    hashed = cutlist.tail_sha256
    monkeypatch.setattr(cutlist, "tail_sha256",
                        lambda named, byte: opened.append(str(named)) or hashed(named, byte))

    began = time.monotonic()
    row = doctor.cut_list_row()
    assert time.monotonic() - began < WAIT_S + SLACK_S
    assert row.state == "warn"
    assert "checks out" not in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Files on the cut list are in an archive folder that does not answer, so they "
        "cannot be read",
        "Make the archive folder the detail names answer, for example by connecting its "
        "drive", None)
    assert (f"1 of the 1 files in {roots['list']} can't be checked or read: the file is "
            f"gone, and the archive folder {roots['archive']} it is read from is offline: "
            f"no answer within {WAIT_S:g} s") in row.detail
    assert opened == []


# --- the transcript-read guard ------------------------------------------------------------------

def read_call(path) -> SimpleNamespace:
    """Claude Code's `Read` of `path`, as turns hands the guard a call."""
    return SimpleNamespace(harness="claude", tool="Read", input={"file_path": str(path)},
                           cwd=str(Path(path).parent), env=dict(os.environ))


def archive_cut(roots) -> tuple[Path, Path]:
    """A cut list holding one live session and one listed from the archive folder, named in
    a config that names no archive folder, as a seat's does: the two files."""
    live = claude_session(roots["claude"]).write()
    archived = claude_session(roots["archive"], SESSION_B).write()
    cut(roots)
    write_config(roots["config"], f"cut_list = {toml_string(str(roots['list']))}\n")
    archives.forget()
    return live, archived


def test_a_root_listed_from_an_archive_is_guarded_as_written_never_resolved(roots,
                                                                           monkeypatch):
    live, archived = archive_cut(roots)
    assert source.roots("claude") == (
        source.HarnessRoot(roots["claude"], "cut", cut_from="live"),
        source.HarnessRoot(roots["archive"], "cut", cut_from="archive"))
    resolved: list[str] = []
    real = os.path.realpath
    monkeypatch.setattr(os.path, "realpath",
                        lambda p, *a, **kw: resolved.append(os.fspath(p)) or real(p, *a, **kw))

    said = readguard.decide(read_call(archived))
    assert said is not None and f"transcript root {roots['archive']}." in said
    assert readguard.decide(read_call(live)) is not None
    assert readguard.decide(read_call(roots["config"])) is None
    top = os.path.normcase(str(roots["archive"]))
    assert not [p for p in resolved if os.path.normcase(p).startswith(top)]
    assert ("claude", str(roots["archive"])) in readguard.archive_roots()
    assert all(root != str(roots["archive"]) for _, root in readguard.transcript_roots())


def test_a_cut_list_that_cant_be_read_makes_the_guard_refuse_every_path(roots):
    live, archived = archive_cut(roots)
    roots["list"].write_text("not a cut list\n", encoding="utf-8")

    for path in (archived, live, roots["config"]):
        said = readguard.decide(read_call(path))
        assert said is not None
        assert f"cut list {roots['list']} (cut_list) can't be read" in said
        assert "`moxi doctor sessions`" in said
    shell = SimpleNamespace(harness="claude", tool="Bash",
                            input={"command": "moxi doctor sessions"}, cwd=None,
                            env=dict(os.environ))
    assert readguard.decide(shell) is None


# --- subagents and locate ---------------------------------------------------------------------

def test_subagents_are_the_sessions_subagent_entries_with_their_bytes(roots):
    a = claude_session(roots["claude"], texts=("one", "two"))
    early = a.subagent("a0190b0000000001")
    early.clock = START
    early.user("look")                                    # START
    early.assistant("seen")                               # START + 1
    early.user("after the moment")                        # START + 2
    late = a.subagent("a0190b0000000002")
    late.clock = AT + 5
    late.user("spawned after the moment")
    a.write()
    cut(roots)

    listing = find.subagents(find.find("claude", SESSION_A).hits[0])
    assert listing.state == "listed"
    assert [(e.agent_id, e.size) for e in listing] == [("a0190b0000000001", early.offset(3))]
    assert texts(listing.entries[0]) == ["look", "seen"]
    bare = find.subagents(source.Source("claude", str(a.path), SESSION_A))
    assert [e.agent_id for e in bare] == ["a0190b0000000001"]


def test_locate_returns_the_cut_entry_with_its_bound(roots):
    a = claude_session(roots["claude"])
    path = a.write()
    rollout = CodexRollout(roots["codex"], thread_id=THREAD, start=START)
    rollout.user("one")
    rollout.assistant("two")
    rollout.user("three after the moment")
    rollout.write()
    cut(roots)

    at = locate.locate(None, SESSION_A)
    assert (at.harness, at.source.path, at.size, at.held_in) == (
        "claude", str(path), a.offset(3), "cut")
    codex = locate.locate("codex", THREAD)
    assert (codex.harness, codex.size, codex.held_in) == ("codex", rollout.offset(3), "cut")
    assert texts(codex) == ["one"]


# --- the list itself ----------------------------------------------------------------------------

def test_a_cut_list_that_cant_be_read_refuses_every_read_and_the_guard_keeps_the_live_roots(
        roots):
    path = claude_session(roots["claude"]).write()
    cut(roots)
    roots["list"].write_text("not a cut list\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="not a cut list"):
        source.roots("claude")
    with pytest.raises(ConfigError, match="not a cut list"):
        find.sources("claude")
    with pytest.raises(Unreadable, match="not a cut list"):
        texts(source.Source("claude", str(path), SESSION_A))
    assert ("claude", str(roots["claude"])) in readguard.transcript_roots()


def test_sessions_root_prints_the_lists_roots_while_it_is_set(roots, capsys, tmp_path):
    claude_session(roots["claude"]).write()
    cut(roots)

    assert cli.main(["root"], prog="moxi sessions") == 0
    out = capsys.readouterr().out
    assert f"claude: only the sessions listed in {roots['list']} are read here\n" in out
    assert f"  listed: {roots['claude']}\n    listed when it was live\n" in out
    assert f"opencode: only the sessions listed in {roots['list']} are read here, and" in out
    assert "cut" not in out.replace(str(roots["list"]), "").replace(str(tmp_path), "")
    assert cli.main(["root", "--json"], prog="moxi sessions") == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["claude"]["roots"] == [{"root": str(roots["claude"]), "held_in": "cut",
                                         "from": "cut_list", "cut_from": "live"}]
