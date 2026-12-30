"""A snapshot seat's optional OS sandbox, memory's half: a sandboxed run's canary, settings
folders and record; what a sandboxed command may reach, by kind, each path as written and
real, with a missing entry named; the probe's line with the canary read and with it
refused; how the launch probe tells the seat's clone, and each sentence for when it
can't; a settings file that is empty, a device or unreadable; a seat command that can read
the canary refused; the sandbox off changing nothing; and the refusal on a system the
sandbox doesn't run on. A real sandbox is exercised by test_snapshot_sandbox_run.py."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi_sessions import api as sessions
from snapshot_format_one import make_format_one

from moxi_memory import api, cli, index, links, snapshot, snapshot_sandbox, snapshot_seat

START = float(int(time.time()) - 86_400)
AT = START + 100


@pytest.fixture(autouse=True)
def live_index(short_home):
    """A live index whose first full read is done: what a cut asks before it copies."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


@pytest.fixture
def linux(monkeypatch):
    """The sandbox's system: memory's half reads the same on every system, so a run is
    made here as on Linux."""
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "linux")


def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Snapshot Test",
           "GIT_AUTHOR_EMAIL": "snapshot@example.com",
           "GIT_COMMITTER_NAME": "Snapshot Test",
           "GIT_COMMITTER_EMAIL": "snapshot@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args[0]} failed: {done.stderr}")
    return done.stdout


@pytest.fixture
def repo(tmp_path) -> Path:
    """A live repo with one commit before the moment, frozen by the snapshot."""
    top = tmp_path / "proj"
    top.mkdir()
    _git(top, "init", "-q", "-b", "main")
    (top / "readme.md").write_text("readme\n")
    _git(top, "add", "readme.md")
    _git(top, "commit", "-q", "-m", "readme", when=int(START))
    return top


@pytest.fixture
def added(repo):
    links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root().mkdir(parents=True,
                                                                       exist_ok=True)
    Path(sessions.root("claude")).mkdir(parents=True, exist_ok=True)
    return snapshot.add(snapshot.Ask(name="s1", at=AT, repo_dirs=(str(repo),)))


@pytest.fixture
def run(added, repo, linux):
    with snapshot_seat.make_snapshot_run("s1", launch_id="l1", work_dir=repo,
                                         sandboxed=True) as made:
        yield made


def seat_env(made) -> dict[str, str]:
    return {**os.environ, **made.env, snapshot_sandbox.SNAPSHOT_SANDBOXED_ENV: "1"}


class CanaryAway:
    """The canary taken away while the block runs, as a sandbox hides it from a command."""

    def __init__(self, made):
        self.path = made.run_dir / snapshot_sandbox.CANARY
        self.aside = made.run_dir / "canary.aside"

    def __enter__(self):
        os.replace(self.path, self.aside)

    def __exit__(self, *exc):
        os.replace(self.aside, self.path)


def _has(found, path) -> bool:
    return os.path.normpath(os.path.abspath(path)) in found


# -- the run folder ---------------------------------------------------------------------

def test_a_sandboxed_run_gets_its_canary_settings_dirs_and_record(run):
    canary = run.run_dir / snapshot_sandbox.CANARY
    assert len(canary.read_text().strip()) == 32
    work = run.run_dir / "work"
    for settings_dir in (work / ".claude", run.plan.seat_dir / ".claude"):
        assert settings_dir.is_dir(), settings_dir
    record = json.loads((run.run_dir / snapshot_sandbox.RECORD).read_text())
    assert record["sandbox"] == 1
    assert sorted(record["settings_dirs"]) == sorted([str(work / ".claude"),
                                                      str(run.plan.seat_dir / ".claude")])
    assert snapshot_sandbox.sandboxed(run.run_dir)


def test_with_the_sandbox_off_a_run_gets_nothing_of_it_and_no_command_probes(
        added, repo, monkeypatch, capsys):
    with snapshot_seat.make_snapshot_run("s1", launch_id="l0", work_dir=repo) as made:
        for name in (snapshot_sandbox.CANARY, snapshot_sandbox.RECORD):
            assert not (made.run_dir / name).exists()
        assert not (made.run_dir / "work" / ".claude").exists()
        assert not snapshot_sandbox.sandboxed(made.run_dir)
        with pytest.raises(snapshot.Refused, match="not sandboxed"):
            snapshot_sandbox.sandbox_rules(made.run_dir)
        monkeypatch.setenv(snapshot_seat.SNAPSHOT_ENV, str(made.run_dir))
        assert cli.main(["snapshot", "list"]) == 0
        assert not (made.run_dir / "state" / snapshot_sandbox.SIGNS).exists()


def test_on_a_system_the_sandbox_doesnt_run_on_a_sandboxed_run_is_refused(
        added, repo, monkeypatch):
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "win32")
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_seat.make_snapshot_run("s1", launch_id="w1", work_dir=repo,
                                        sandboxed=True)
    assert "Linux and macOS" in caught.value.what
    assert "guard and the after-run check stand alone" in caught.value.what
    assert not (added.path / snapshot.RUNS_DIR / "w1").exists()
    with snapshot_seat.make_snapshot_run("s1", launch_id="w2", work_dir=repo) as made:
        assert made.run_dir.is_dir()


def test_a_sandboxed_run_on_a_format_1_snapshot_is_refused_until_it_is_cut_again(
        added, repo, linux):
    make_format_one(added.path)
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_seat.make_snapshot_run("s1", launch_id="f1", work_dir=repo, sandboxed=True)
    assert caught.value.what == ("the memory snapshot s1 was cut in format 1, and a "
                                 "sandboxed seat needs format 2")
    assert caught.value.fix == ("cut it again: moxi memory snapshot add s1 --like s1 "
                                "--replace, or launch with the sandbox off")
    assert os.listdir(added.path / "runs") == []
    snapshot.add(snapshot.ask_like("s1", name="s1",
                                   more=snapshot.Ask(name="s1", at=AT, replace=True)))
    with snapshot_seat.make_snapshot_run("s1", launch_id="f2", work_dir=repo,
                                         sandboxed=True) as made:
        assert snapshot_sandbox.sandboxed(made.run_dir)


def test_on_a_system_the_sandbox_doesnt_run_on_that_comes_before_the_format(
        added, repo, monkeypatch):
    make_format_one(added.path)
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "win32")
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_seat.make_snapshot_run("s1", launch_id="w1", work_dir=repo, sandboxed=True)
    assert "Linux and macOS" in caught.value.what and "format" not in caught.value.what


def test_no_path_the_sandbox_names_says_canary_or_cut_list(run):
    rules = snapshot_sandbox.sandbox_rules(run.run_dir)
    named = [*rules.hidden, *rules.read_only, *rules.read_write, *rules.transcripts,
             *rules.settings_dirs, *rules.missing, rules.canary]
    assert not [p for p in named if Path(p).name in ("canary", "cut-list.jsonl")]
    assert Path(rules.canary).name == "run.id"
    assert str(run.plan.snapshot_dir / "sessions.jsonl") in rules.read_only


# -- what a sandboxed command can reach -------------------------------------------------

def test_each_hidden_kind_is_hidden_and_transcripts_are_kept_read_only(run):
    rules = snapshot_sandbox.sandbox_rules(run.run_dir)
    protected = snapshot_seat.load_protected(run.run_dir)
    kinds = {e.kind for e in protected.entries if os.path.lexists(e.path)}
    assert {"module", "repo", "transcripts"} <= kinds
    for entry in protected.entries:
        if entry.kind == "transcripts":
            assert entry.path in rules.transcripts and entry.path not in rules.hidden
        elif os.path.lexists(entry.path):
            assert entry.path in rules.hidden and entry.real in rules.hidden, entry
        else:
            assert entry.path in rules.missing and entry.path not in rules.hidden, entry
    assert rules.canary in rules.hidden
    assert rules.canary == str(run.run_dir / snapshot_sandbox.CANARY)


def test_the_snapshots_parts_are_opened_read_only_and_the_runs_read_and_write(run):
    rules = snapshot_sandbox.sandbox_rules(run.run_dir)
    snap = run.plan.snapshot_dir
    for part in ("cache", "config", "sessions.jsonl", "notes"):
        assert _has(rules.read_only, snap / part), part
    for part in ("manifest.toml", "excluded.jsonl", "state-template", "repos"):
        assert not _has(rules.read_only, snap / part) and not _has(rules.read_write,
                                                                   snap / part), part
    for part in ("state", "data", "runtime", "work"):
        assert _has(rules.read_write, run.run_dir / part), part
    assert not _has(rules.read_write, run.run_dir) and not _has(rules.read_only, run.run_dir)
    assert sorted(rules.settings_dirs) == sorted(
        [str(run.run_dir / "work" / ".claude"), str(run.plan.seat_dir / ".claude")])
    # memory's data folder, which holds the snapshot and its runs, is hidden whole.
    data = next(e for e in snapshot_seat.load_protected(run.run_dir).entries
                if e.kind == "module" and snap.is_relative_to(e.path))
    assert data.path in rules.hidden


def test_real_paths_stand_beside_written_ones_and_a_missing_entry_is_named(run, tmp_path):
    written, real = tmp_path / "as-written", tmp_path / "real-place"
    written.mkdir()
    real.mkdir()
    gone = tmp_path / "never-made"
    protected = snapshot_seat.load_protected(run.run_dir)
    entries = (*protected.entries,
               snapshot_seat.ProtectedPath("notes", str(written), str(real)),
               snapshot_seat.ProtectedPath("worktree", str(gone), str(gone)))
    snapshot_seat.write_protected(run.run_dir, snapshot_seat.Protected(
        protected.snapshot_dir, protected.run_dir, entries, protected.work_dir))
    rules = snapshot_sandbox.sandbox_rules(run.run_dir)
    assert str(written) in rules.hidden and str(real) in rules.hidden
    assert str(gone) in rules.missing and str(gone) not in rules.hidden


def test_the_rules_refuse_a_run_whose_protected_paths_dont_read(run):
    os.chmod(run.run_dir / snapshot_seat.PROTECTED, 0o600)
    (run.run_dir / snapshot_seat.PROTECTED).write_text("not json")
    with pytest.raises(snapshot.Refused, match="protected paths"):
        snapshot_sandbox.sandbox_rules(run.run_dir)


# -- the probe --------------------------------------------------------------------------

def test_with_the_canary_readable_the_line_says_read_and_a_seat_command_refuses(
        run, monkeypatch, capsys):
    monkeypatch.chdir(run.plan.seat_dir)
    found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="launch",
                                           env=seat_env(run), cwd=str(run.plan.seat_dir))
    assert found.canary == "read" and not found.ok
    assert found.run_written and found.run_read
    assert found.failed() == ["the canary was read"]
    for name, value in seat_env(run).items():
        monkeypatch.setenv(name, value)
    capsys.readouterr()
    assert cli.main(["snapshot", "list"]) == 3
    err = capsys.readouterr().err
    assert "can read a file its sandbox hides" in err and "outside the sandbox" in err
    assert "canary" not in err
    assert cli.main(["snapshot", "probe"]) == 1
    lines = snapshot_sandbox.read_signs(run.run_dir)
    assert [(line["kind"], line["canary"]) for line in lines] == [
        ("launch", "read"), ("seat", "read"), ("launch", "read")]
    assert all(line["launch"] == "l1" for line in lines)


def test_with_the_canary_refused_the_line_says_refused_and_a_seat_command_runs(
        run, monkeypatch, capsys):
    monkeypatch.chdir(run.plan.seat_dir)
    for name, value in seat_env(run).items():
        monkeypatch.setenv(name, value)
    with CanaryAway(run):
        found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="seat")
        assert found.canary == "refused" and found.canary_says == "ENOENT" and found.ok
        assert cli.main(["snapshot", "probe"]) == 0
        out = capsys.readouterr().out
        assert "canary: refused" in out and "read back: yes" in out
        assert f"clone: {run.run_dir / 'work'}" in out
        assert cli.main(["snapshot", "list"]) == 0
    lines = snapshot_sandbox.read_signs(run.run_dir)
    assert [(line["kind"], line["canary"]) for line in lines] == [
        ("seat", "refused"), ("launch", "refused"), ("seat", "refused")]
    assert all(line["run_written"] and line["run_read"] for line in lines)
    assert not [p for p in (run.run_dir / "state").iterdir()
                if p.name.startswith(".sandbox-probe")]


def test_an_empty_canary_in_its_place_reads_as_refused(run):
    canary = run.run_dir / snapshot_sandbox.CANARY
    token = canary.read_text()
    canary.write_text("")
    try:
        found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="seat")
    finally:
        canary.write_text(token)
    assert found.canary == "refused" and found.canary_says == "empty"


def test_a_run_whose_state_cant_be_written_fails_the_probe(run, monkeypatch):
    monkeypatch.setattr(snapshot_sandbox, "_try_run", lambda state_dir: (False, False))
    with CanaryAway(run):
        found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="seat")
    assert not found.ok and found.failed() == ["the run's state/ could not be written"]


def test_the_launch_line_holds_each_settings_files_digest(run):
    clone = run.plan.seat_dir
    (clone / ".claude" / "settings.json").write_text('{"model": "x"}')
    found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="launch",
                                           env=seat_env(run), cwd=str(clone))
    home = snapshot_sandbox.harness_home(seat_env(run))
    assert set(found.settings) >= {str(clone / ".claude" / "settings.json"),
                                   str(clone / ".claude" / "settings.local.json"),
                                   str(run.run_dir / "work" / ".claude" / "settings.json"),
                                   str(home / "settings.json")}
    assert found.settings[str(clone / ".claude" / "settings.json")] == \
        snapshot_sandbox.digest(str(clone / ".claude" / "settings.json"))
    assert found.settings[str(clone / ".claude" / "settings.local.json")] is None
    seat = snapshot_sandbox.probe_sandbox(run.run_dir, kind="seat")
    assert "settings" not in seat.line()


# -- how the launch probe tells the seat's clone ----------------------------------------

def _untold(run_dir, cwd) -> str:
    with pytest.raises(snapshot_sandbox.Untold) as caught:
        snapshot_sandbox.seat_clone(run_dir, cwd)
    assert caught.value.sentence.startswith("the seat's clone can't be told: ")
    return caught.value.sentence


def test_the_launch_line_names_the_clone_it_told_from_the_two_values(run, tmp_path):
    work = str(run.run_dir / "work")
    below = run.plan.seat_dir / "deep" / "er"
    below.mkdir(parents=True)
    for cwd in (str(run.plan.seat_dir), str(below), work, os.path.realpath(below)):
        assert snapshot_sandbox.seat_clone(run.run_dir, cwd) == (work, cwd)
    found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="launch", env=seat_env(run),
                                           cwd=str(below))
    assert found.work == work and found.refused is None
    line = snapshot_sandbox.read_signs(run.run_dir)[-1]
    assert line["work"] == work and "refused" not in line
    assert str(below / ".claude" / "settings.json") in line["settings"]
    assert str(run.plan.seat_dir / ".claude" / "settings.json") in line["settings"]


def test_each_value_at_fault_gets_its_sentence(run, tmp_path, monkeypatch):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    assert _untold(run.run_dir, str(outside)).endswith(
        f"this command's working folder, `{outside}`, lies in no run's `work/`")
    # the run folder itself and its state/ are in no run's work/
    for cwd in (run.run_dir, run.run_dir / "state", run.run_dir.parent):
        assert "lies in no run's `work/`" in _untold(run.run_dir, str(cwd))
    for named in (tmp_path / "not-a-run", "relative/runs/l1", ""):
        with pytest.raises(snapshot_sandbox.Untold) as caught:
            snapshot_sandbox.seat_clone(named, str(run.plan.seat_dir))
        assert caught.value.no_run
        assert "`MOXI_MEMORY_SNAPSHOT` names no run folder" in caught.value.sentence
    work = run.run_dir / "work"
    os.replace(work / ".claude", work / ".claude-aside")
    try:
        assert _untold(run.run_dir, str(run.plan.seat_dir)).endswith(
            f"`{work}` holds no `.claude/` this command can see")
    finally:
        os.replace(work / ".claude-aside", work / ".claude")

    def gone():
        raise FileNotFoundError(2, "No such file or directory")

    # The stand-in goes with the block: a fixture's teardown may read the working folder.
    with monkeypatch.context() as patch:
        patch.setattr(os, "getcwd", gone)
        assert "this command's working folder can't be read" in _untold(run.run_dir, None)


def test_a_launch_probe_that_cant_tell_the_clone_tries_nothing_else(
        run, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for name, value in seat_env(run).items():
        monkeypatch.setenv(name, value)
    found = snapshot_sandbox.probe_sandbox(run.run_dir, kind="launch")
    assert not found.ok and found.work is None
    assert found.failed() == [found.refused]
    assert cli.main(["snapshot", "probe"]) == 1
    captured = capsys.readouterr()
    assert "lies in no run's `work/`" in captured.err and str(tmp_path) in captured.err
    assert "can't be written" not in captured.err
    lines = snapshot_sandbox.read_signs(run.run_dir)
    assert len(lines) == 2
    for line in lines:
        assert set(line) == {"kind", "launch", "at", "refused"}
        assert line["refused"].startswith("the seat's clone can't be told")
    assert not [p for p in (run.run_dir / "state").iterdir()
                if p.name.startswith(".sandbox-probe")]


def test_a_variable_that_names_no_run_writes_no_line(run, tmp_path, monkeypatch, capsys):
    named = tmp_path / "nowhere" / "l1"
    monkeypatch.chdir(run.plan.seat_dir)
    monkeypatch.setenv(snapshot_seat.SNAPSHOT_ENV, str(named))
    assert cli.main(["snapshot", "probe"]) == 1
    err = capsys.readouterr().err
    assert "the seat's clone can't be told: `MOXI_MEMORY_SNAPSHOT` names no run folder" in err
    assert "can't be written" not in err
    # the public probe raises the ValueError its interface names, with the same sentence
    with pytest.raises(ValueError, match="names no run folder"):
        api.probe_sandbox(named, kind="launch", cwd=str(run.plan.seat_dir))
    assert not (tmp_path / "nowhere").exists()


def test_a_run_reached_through_a_symlink_names_the_clone_in_its_form(run, tmp_path):
    link = tmp_path / "snap-link"
    link.symlink_to(run.plan.snapshot_dir, target_is_directory=True)
    via = link / "runs" / "l1"
    real_seat = os.path.realpath(run.plan.seat_dir)
    work, _ = snapshot_sandbox.seat_clone(via, real_seat)
    assert work == str(via / "work")
    found = snapshot_sandbox.probe_sandbox(via, kind="launch", env=seat_env(run),
                                           cwd=real_seat)
    assert found.work == str(via / "work")
    seat_rel = run.plan.seat_dir.relative_to(run.run_dir / "work")
    clone_keys = [k for k in found.settings if not k.startswith(
        str(snapshot_sandbox.harness_home(seat_env(run))))]
    assert clone_keys and all(k.startswith(str(via / "work")) for k in clone_keys)
    assert str(via / "work" / seat_rel / ".claude" / "settings.json") in found.settings


def test_a_cwd_on_another_drive_lies_in_no_runs_work(run, tmp_path, monkeypatch):
    if sys.platform == "win32":
        own = os.path.splitdrive(str(run.run_dir))[0].upper()
        other = next(f"{d}:" for d in "ZYXWVUTSRQ" if f"{d}:" != own)
        cwd = other + "\\elsewhere"
    else:
        cwd = str(tmp_path / "other-drive")
        real = os.path.relpath

        def relpath(path, start=os.curdir):
            if os.fspath(path).startswith(cwd) or os.fspath(start).startswith(cwd):
                raise ValueError("path is on mount 'Z:', start on mount 'C:'")
            return real(path, start)

        monkeypatch.setattr(os.path, "relpath", relpath)
    assert f"`{cwd}`, lies in no run's `work/`" in _untold(run.run_dir, cwd)


# -- a settings file that is absent -----------------------------------------------------

def test_an_empty_file_or_a_device_in_a_settings_files_place_counts_as_absent(run):
    settings = run.plan.seat_dir / ".claude" / "settings.json"
    settings.write_text("")
    assert snapshot_sandbox.digest(str(settings)) is None
    assert snapshot_sandbox.digest(str(settings / "under-a-file")) is None
    settings.unlink()
    settings.mkdir()
    assert snapshot_sandbox.digest(str(settings)) is None
    settings.rmdir()
    if os.name == "posix":
        settings.symlink_to(os.devnull)
        assert snapshot_sandbox.digest(str(settings)) is None
        settings.unlink()
    settings.write_text("{}")
    link = settings.with_name("settings.local.json")
    link.symlink_to(settings)
    assert snapshot_sandbox.digest(str(link)) == snapshot_sandbox.digest(str(settings))
    assert snapshot_sandbox.digest(str(settings)) is not None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX file modes")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                    reason="root reads a file of mode 000")
def test_an_unreadable_settings_file_is_recorded_unreadable(run):
    settings = run.plan.seat_dir / ".claude" / "settings.json"
    settings.write_text("{}")
    os.chmod(settings, 0)
    try:
        assert snapshot_sandbox.digest(str(settings)).startswith("unreadable: ")
    finally:
        os.chmod(settings, 0o600)


# -- the settings folders at a nested launch --------------------------------------------

def test_a_nested_run_from_the_real_path_with_the_data_dir_behind_a_symlink(
        repo, tmp_path, monkeypatch, linux):
    from moxi_memory import settings

    real_data = settings.layout().data_root()
    real_data.mkdir(parents=True, exist_ok=True)
    link = tmp_path / "data-link"
    link.symlink_to(real_data, target_is_directory=True)
    monkeypatch.setenv(f"{settings.layout().prefix}DATA_HOME", str(link))
    assert settings.data_dir().is_relative_to(link)
    links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root().mkdir(parents=True,
                                                                       exist_ok=True)
    Path(sessions.root("claude")).mkdir(parents=True, exist_ok=True)
    snapshot.add(snapshot.Ask(name="s1", at=AT, repo_dirs=(str(repo),)))
    with snapshot_seat.make_snapshot_run("s1", launch_id="l1", work_dir=repo,
                                         sandboxed=True) as caller:
        assert str(caller.run_dir).startswith(str(link))
        real_seat = os.path.realpath(caller.plan.seat_dir)
        assert real_seat != str(caller.plan.seat_dir)
        env = {**os.environ, snapshot_seat.SNAPSHOT_ENV: str(caller.run_dir)}
        with snapshot_seat.make_snapshot_run(str(caller.run_dir), launch_id="n1",
                                             work_dir=real_seat, env=env,
                                             sandboxed=True) as nested:
            dirs = snapshot_sandbox.record(nested.run_dir)["settings_dirs"]
            work = Path(snapshot_seat.load_protected(nested.run_dir).work_dir)
            root = caller.plan.seat_dir.relative_to(caller.run_dir / "work").parts[0]
            assert sorted(dirs) == sorted([str(work / ".claude"),
                                           str(work / root / ".claude")])
            assert snapshot_sandbox.seat_clone(nested.run_dir, real_seat)[0] == \
                str(caller.run_dir / "work")


def test_a_probe_of_another_kind_or_outside_a_seat_is_refused(run, monkeypatch, capsys):
    with pytest.raises(ValueError):
        snapshot_sandbox.probe_sandbox(run.run_dir, kind="other")
    monkeypatch.delenv(snapshot_seat.SNAPSHOT_ENV, raising=False)
    monkeypatch.delenv(snapshot_sandbox.SNAPSHOT_SANDBOXED_ENV, raising=False)
    assert cli.main(["snapshot", "probe"]) == 3
    assert "no memory snapshot seat" in capsys.readouterr().err
    monkeypatch.setenv(snapshot_sandbox.SNAPSHOT_SANDBOXED_ENV, "1")
    assert cli.main(["snapshot", "list"]) == 3
    assert "names no run folder" in capsys.readouterr().err


def test_the_launch_notes_the_version_it_read(run, added, repo):
    snapshot_sandbox.record_sandbox_launch(run.run_dir, harness="claude", version="2.1.400")
    assert snapshot_sandbox.record(run.run_dir)["launch"] == {"harness": "claude",
                                                              "version": "2.1.400"}
    with snapshot_seat.make_snapshot_run("s1", launch_id="l9", work_dir=repo) as plain:
        with pytest.raises(snapshot.Refused, match="not sandboxed"):
            snapshot_sandbox.record_sandbox_launch(plain.run_dir, harness="claude",
                                                   version="2.1.400")


def test_memory_publishes_the_sandbox_calls_and_stamps_its_variable():
    from moxi import modules

    from moxi_memory import api, module

    assert {"sandbox_rules", "probe_sandbox", "record_sandbox_launch", "SandboxRules",
            "SandboxProbe", "SNAPSHOT_SANDBOXED_ENV"} <= set(api.__all__)
    assert api.SNAPSHOT_SANDBOXED_ENV == "MOXI_MEMORY_SNAPSHOT_SANDBOXED"
    assert api.SNAPSHOT_SANDBOXED_ENV in module.SESSION_ENV
    assert api.SNAPSHOT_SANDBOXED_ENV in module.INTERNAL_ENV
    assert api.SNAPSHOT_SANDBOXED_ENV in modules.session_env()
