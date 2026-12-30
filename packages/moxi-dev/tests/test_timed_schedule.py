"""`moxi-dev timed schedule` and `unschedule` (`moxi_dev.schedule`).

Every run uses an environment whose PATH holds one directory: stand-ins for `systemctl`,
`systemd-analyze`, `loginctl`, `uv`, the Python it finds and `moxi`, which log each call,
and a link to the real git. The stand-in `moxi` answers `services show NAME --json` from
a table of rows the test sets (`rows.json`: exit 0 with the row, exit 3 for none, or the
exit `show_exit` names, as for no services), and `services add` and `remove` with a set
exit, adding or removing the row when it is 0. The unit and cache directories are under
tmp, so no test reaches the user's own manager, units, services store or cache.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from moxi_dev import schedule, tick, timed
from moxi_dev.testing import need_symlinks
from test_check import git

#: The timer is Linux only (`moxi_dev.schedule`), and its run lock is held with flock.
fcntl = pytest.importorskip("fcntl", reason="Windows has no flock; the timer is Linux only")

FAKE = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
here = Path(__file__).parent
prog = Path(sys.argv[0]).name
args = sys.argv[1:]
conf = json.loads((here / "fake.json").read_text()).get(prog, {{}})
with open(here / "calls.jsonl", "a") as fh:
    fh.write(json.dumps({{"prog": prog, "args": args, "cwd": os.getcwd()}}) + "\\n")
active_file = here / "active.json"
active = set(json.loads(active_file.read_text())) if active_file.exists() else set()
if prog == "systemctl" and "is-active" in args:
    unit = args[-1]
    print("active" if unit in active else "inactive")
    sys.exit(0 if unit in active else 3)
if prog == "systemctl" and args[1:3] in (["enable", "--now"], ["disable", "--now"]):
    units = set(args[3:])
    active = active | units if args[1] == "enable" else active - units
    active_file.write_text(json.dumps(sorted(active)))
if prog == "uv" and args[:2] == ["python", "find"]:
    print(conf.get("python", str(here / "python3.12")))
    sys.exit(0)
if prog.startswith("python") and args == ["--version"]:
    print("Python " + conf.get("version", "3.12.99"))
    sys.exit(0)
if prog == "uv" and args[:1] == ["sync"]:
    conf = conf.get("sync", {{}})
if prog == "moxi":
    rows_file = here / "rows.json"
    rows = json.loads(rows_file.read_text()) if rows_file.exists() else {{}}
    verb, name = args[1], args[2]
    if verb == "show":
        if "show_exit" in conf:
            sys.stderr.write("moxi: no module named services\\n")
            sys.exit(conf["show_exit"])
        if name not in rows:
            sys.stderr.write(f"no service is named {{name}}\\n")
            sys.exit(3)
        print(json.dumps({{"id": "services/" + name, "flag": rows[name]["flag"],
                          "row": {{"name": name, "unit": rows[name]["unit"]}}}}))
        sys.exit(0)
    code = conf.get(verb + "_exit", 0)
    if code:
        sys.stdout.write(conf.get(verb + "_stdout", ""))
        sys.stderr.write(conf.get(verb + "_stderr", ""))
        sys.exit(code)
    if verb == "add":
        rows[name] = {{"unit": args[args.index("--unit") + 1], "flag": False}}
    elif verb == "remove":
        rows.pop(name, None)
    rows_file.write_text(json.dumps(rows))
    sys.exit(0)
sys.stdout.write(conf.get("stdout", ""))
sys.stderr.write(conf.get("stderr", ""))
sys.exit(conf.get("exit", 0))
"""
PROGRAMS = ("systemctl", "systemd-analyze", "loginctl", "moxi", "uv", "python3.12")


class Fakes:
    def __init__(self, bin_dir: Path):
        self.bin_dir = bin_dir
        self.conf: dict = {"loginctl": {"stdout": "Linger=yes\n"}}
        self.save()

    def save(self):
        (self.bin_dir / "fake.json").write_text(json.dumps(self.conf))

    def answer(self, prog, reply):
        """What the stand-in `prog` answers from now on, merged into what it answered."""
        self.conf[prog] = {**self.conf.get(prog, {}), **reply}
        self.save()

    def calls(self, prog=None):
        log = self.bin_dir / "calls.jsonl"
        rows = [json.loads(line) for line in log.read_text().splitlines()] \
            if log.exists() else []
        return [row for row in rows if prog is None or row["prog"] == prog]

    def clear(self):
        (self.bin_dir / "calls.jsonl").unlink(missing_ok=True)

    def active(self):
        held = self.bin_dir / "active.json"
        return set(json.loads(held.read_text())) if held.exists() else set()

    def arm(self, *units):
        """Arm `units` as a person's `systemctl --user enable --now` would."""
        (self.bin_dir / "active.json").write_text(json.dumps(sorted(self.active() | set(units))))

    def rows(self):
        held = self.bin_dir / "rows.json"
        return json.loads(held.read_text()) if held.exists() else {}

    def set_row(self, name, unit, *, is_on):
        """A row of the stand-in registry, `unit` with its flag on or off."""
        rows = self.rows()
        rows[name] = {"unit": unit, "flag": is_on}
        (self.bin_dir / "rows.json").write_text(json.dumps(rows))

    def services(self, verb=None):
        """The stand-in `moxi services` calls' arguments after `services`."""
        return [row["args"][1:] for row in self.calls("moxi")
                if verb is None or row["args"][1] == verb]


@pytest.fixture
def fakes(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "fake"
    script.write_text(FAKE)
    script.chmod(0o755)
    need_symlinks()
    for name in PROGRAMS:
        (bin_dir / name).symlink_to(script)
    (bin_dir / "git").symlink_to(shutil.which("git"))
    return Fakes(bin_dir)


@pytest.fixture
def env(tmp_path, fakes):
    return {"PATH": str(fakes.bin_dir), "HOME": str(tmp_path / "home"),
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
            "XDG_CONFIG_HOME": str(tmp_path / "config"), "USER": "tester",
            "GIT_CONFIG_NOSYSTEM": "1"}


WORKSPACE = '[project]\nname = "ws"\nversion = "0"\n\n[tool.uv.workspace]\nmembers = []\n'


@pytest.fixture
def clone(tmp_path):
    root = tmp_path / "clone"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("/.moxi-dev/\n/.moxi-dev-stamp.json\n")
    (root / "pyproject.toml").write_text(WORKSPACE)
    (root / "a.txt").write_text("alpha\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    return root


@pytest.fixture
def synced(tmp_path, clone):
    """A copy of the clone with no git, holding the clone's stamp."""
    tick.write_stamp("git", clone)
    root = tmp_path / "synced"
    shutil.copytree(clone, root, ignore=shutil.ignore_patterns(".git", ".moxi-dev"))
    return root


def units_dir(env):
    return Path(env["XDG_CONFIG_HOME"]) / "systemd" / "user"


def unit_files(env):
    where = units_dir(env)
    return sorted(path.name for path in where.iterdir() if path.is_file()) \
        if where.exists() else []


def run_dir(source, env):
    return schedule.run_dir_of(source, env)


def do_schedule(source, env, *args, machine="host-a"):
    return schedule.schedule_main(["--machine", machine, *args], env=env, start=source)


def unit_values(text, key):
    return [line.split("=", 1)[1] for line in text.splitlines() if line.startswith(key + "=")]


def exec_argv(value):
    """An `ExecStart=` value as systemd splits it: words quoted with `"` and backslash
    escapes, and `$$` and `%%` read back as one character."""
    words = []
    for quoted, bare in re.findall(r'"((?:[^"\\]|\\.)*)"|(\S+)', value):
        word = re.sub(r"\\(.)", r"\1", quoted) if quoted or not bare else bare
        words.append(word.replace("$$", "$").replace("%%", "%"))
    return words


def snapshot(*paths):
    """Each file's bytes and mtime under each path, to show nothing changed."""
    out = {}
    for root in paths:
        if not root.exists():
            continue
        for path in sorted([root, *root.rglob("*")]):
            if path.is_file() and not path.is_symlink():
                stat = path.stat()
                out[str(path)] = (path.read_bytes(), stat.st_mtime_ns)
    return out


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(schedule, "_system", lambda: "linux")


# --- schedule --------------------------------------------------------------------------

def test_schedule_on_a_clone_makes_the_worktree_and_writes_the_timer_and_service(
        clone, env, fakes, capsys):
    assert do_schedule(clone, env) == 0
    out = capsys.readouterr().out
    where = run_dir(clone, env)
    tree = where / "tree"
    assert where.parent == Path(env["XDG_CACHE_HOME"]) / "moxi-dev" / "timed"
    assert re.fullmatch(r"[0-9a-f]{12}", where.name)
    assert str(tree) in git(clone, "worktree", "list")
    assert git(tree, "rev-parse", "HEAD") == git(clone, "rev-parse", "main")
    assert unit_files(env) == [schedule.SERVICE, schedule.TIMER]
    timer = (units_dir(env) / schedule.TIMER).read_text()
    assert timer.startswith(f"{schedule.MARK}{where}\n")
    assert unit_values(timer, "OnCalendar") == ["*-*-* 08..11:00:00"]
    assert unit_values(timer, "Persistent") == ["false"]
    service = (units_dir(env) / schedule.SERVICE).read_text()
    assert unit_values(service, "Type") == ["oneshot"]
    assert unit_values(service, "WorkingDirectory") == [str(where)]
    assert unit_values(service, "SuccessExitStatus") == []
    assert unit_values(service, "TimeoutStartSec") == ["40min"]
    argv = exec_argv(unit_values(service, "ExecStart")[0])
    python = str(fakes.bin_dir / "python3.12")
    assert argv[:2] == ["/bin/sh", "-c"]
    assert argv[3:] == [python, str(where / "tick.py"), "host-a", "3.12.99"]
    assert (where / "tick.py").read_bytes() == Path(tick.__file__).read_bytes()
    sync = [row for row in fakes.calls("uv") if row["args"][:1] == ["sync"]]
    assert [(row["args"], row["cwd"]) for row in sync] == [
        (["sync", "--locked", "--python", python], str(tree))]
    verified = [row["args"][-1] for row in fakes.calls("systemd-analyze")]
    assert sorted(verified) == sorted(str(units_dir(env) / name)
                                      for name in (schedule.TIMER, schedule.SERVICE))
    assert all(row["args"][:2] == ["--user", "verify"] for row in fakes.calls("systemd-analyze"))
    assert [row["args"] for row in fakes.calls("systemctl")] == [["--user", "daemon-reload"]]
    assert fakes.active() == set()
    assert fakes.services() == [
        ["show", "moxidev-timed", "--json"],
        ["add", "moxidev-timed", "--unit", "moxidev-timed.timer", "--timer", "--disable",
         "--at", "08:00,09:00,10:00,11:00"]]
    assert fakes.rows() == {"moxidev-timed": {"unit": "moxidev-timed.timer", "flag": False}}
    assert ("the row moxidev-timed is off; to turn it on: moxi services enable "
            "moxidev-timed") in out
    assert "systemctl --user start --no-block moxidev-timed.service" in out
    assert "systemctl --user is-active moxidev-timed.service" in out
    assert "journalctl --user -u moxidev-timed -n 5" in out.splitlines()[-1]


def test_schedule_again_over_a_run_dir_removed_by_hand_makes_the_tree_again(
        clone, env, fakes, tmp_path):
    stale = tmp_path / "stale"
    git(clone, "worktree", "add", "--detach", str(stale), "main")
    shutil.rmtree(stale)
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    tree = where / "tree"
    shutil.rmtree(where)
    assert str(tree) in git(clone, "worktree", "list")
    assert do_schedule(clone, env) == 0
    assert git(tree, "rev-parse", "HEAD") == git(clone, "rev-parse", "main")
    listed = git(clone, "worktree", "list", "--porcelain").splitlines()
    assert listed.count(f"worktree {tree}") == 1
    # Another stale entry in the clone is left as it was.
    assert listed.count(f"worktree {stale}") == 1


def test_schedule_json_holds_the_ticks_fields_and_reads_back_through_the_tick(
        clone, env, fakes, tmp_path):
    results = tmp_path / "results-b"
    results.mkdir()
    assert do_schedule(clone, env, "--slack", "2.5", "--idle-line", "1.5",
                       "--take", f"host-b={results}") == 0
    where = run_dir(clone, env)
    data = json.loads((where / tick.SCHEDULE_JSON).read_text())
    assert set(data) == {"format", "machine", "source", "has_git", "record_dir", "slack",
                         "idle_line", "takes", "writes_stamp", "uv", "git", "python",
                         "python_version"}
    assert data["python_version"] == "3.12.99"
    assert data["python"] == str(fakes.bin_dir / "python3.12")
    assert data["uv"] == str(fakes.bin_dir / "uv")
    assert data["git"] == str(fakes.bin_dir / "git")
    settings = tick.read_settings(where)
    assert settings.machine == "host-a" and settings.source == clone
    assert settings.has_git and settings.record_dir is None
    assert settings.slack == 2.5 and settings.idle_line == 1.5
    assert settings.takes == {"host-b": results}
    assert not settings.writes_stamp
    assert settings.tree == where / "tree"


def test_tick_and_settings_are_written_part_file_then_rename(clone, env, monkeypatch):
    renamed = []
    real_replace = os.replace
    monkeypatch.setattr(schedule.os, "replace",
                        lambda src, dst: (renamed.append((Path(src).name, Path(dst))),
                                          real_replace(src, dst))[1])
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    pid = os.getpid()
    assert (f"tick.py.{pid}.part", where / "tick.py") in renamed
    assert (f"schedule.json.{pid}.part", where / "schedule.json") in renamed
    assert not list(where.glob("*.part"))


def test_schedule_stamp_adds_the_stamp_timer_every_5_minutes(clone, env, fakes):
    assert do_schedule(clone, env, "--stamp") == 0
    where = run_dir(clone, env)
    assert unit_files(env) == sorted(schedule.UNITS) == [
        "moxidev-timed-stamp.service", "moxidev-timed-stamp.timer",
        "moxidev-timed.service", "moxidev-timed.timer"]
    stamp_timer = (units_dir(env) / schedule.STAMP_TIMER).read_text()
    assert stamp_timer.startswith(f"{schedule.MARK}{where}\n")
    assert unit_values(stamp_timer, "OnCalendar") == ["*:0/5"]
    assert unit_values(stamp_timer, "Persistent") == ["false"]
    assert unit_values(stamp_timer, "Unit") == [schedule.STAMP_SERVICE]
    stamp_service = (units_dir(env) / schedule.STAMP_SERVICE).read_text()
    argv = exec_argv(unit_values(stamp_service, "ExecStart")[0])
    assert argv[2].endswith('exec "$0" -I "$1" --stamp-only')
    assert argv[4] == str(where / "tick.py")
    assert fakes.active() == set()
    assert tick.read_settings(where).writes_stamp


def test_schedule_on_a_tree_with_no_git_makes_the_first_verified_copy(
        synced, clone, env, tmp_path):
    record = tmp_path / "results"
    assert do_schedule(synced, env, "--record-dir", str(record)) == 0
    where = run_dir(synced, env)
    tree = where / "tree"
    commit = git(clone, "rev-parse", "main").strip()
    assert json.loads((tree / tick.TREE_COMMIT).read_text()) == {"format": 1,
                                                                 "commit": commit}
    assert (tree / "a.txt").read_text() == "alpha\n"
    assert not (tree / tick.STAMP_NAME).exists()
    settings = tick.read_settings(where)
    assert not settings.has_git and settings.git is None
    assert settings.record_dir == record
    assert unit_files(env) == [schedule.SERVICE, schedule.TIMER]


@pytest.mark.parametrize("args, says", [
    ((), "--record-dir"),
    (("--record-dir", "results", "--stamp"), "--stamp needs a git clone"),
])
def test_a_tree_with_no_git_requires_record_dir_and_refuses_stamp(
        synced, env, fakes, capsys, args, says):
    assert do_schedule(synced, env, *args) == 2
    assert says in capsys.readouterr().err
    assert unit_files(env) == [] and not run_dir(synced, env).exists()
    assert fakes.calls("systemctl") == []


def test_a_synced_tree_off_its_stamp_exits_2_and_leaves_nothing(synced, env, fakes, capsys,
                                                                tmp_path):
    (synced / "a.txt").write_text("half synced\n")
    assert do_schedule(synced, env, "--record-dir", str(tmp_path / "r")) == 2
    err = capsys.readouterr().err
    assert "the synced tree doesn't match its stamp yet (differs a.txt)" in err
    assert "run schedule again once the sync is idle" in err
    assert unit_files(env) == [] and not run_dir(synced, env).exists()


def _no_workspace(clone, env, fakes, tmp_path):
    (clone / "pyproject.toml").write_text('[project]\nname = "x"\n')
    return clone


def _below_top(clone, env, fakes, tmp_path):
    inner = clone / "inner"
    inner.mkdir()
    (inner / "pyproject.toml").write_text(WORKSPACE)
    return inner


def _no_uv(clone, env, fakes, tmp_path):
    (fakes.bin_dir / "uv").unlink()
    return clone


def _no_git(clone, env, fakes, tmp_path):
    (fakes.bin_dir / "git").unlink()
    return clone


def _python_311(clone, env, fakes, tmp_path):
    fakes.answer("python3.12", {"version": "3.11.9"})
    return clone


def _uv_sync_fails(clone, env, fakes, tmp_path):
    fakes.answer("uv", {"sync": {"exit": 1, "stderr": "error: lock out of date\n"}})
    return clone


def _verify_fails(clone, env, fakes, tmp_path):
    fakes.answer("systemd-analyze", {"exit": 1, "stderr": "bad unit\n"})
    return clone


@pytest.mark.parametrize("arrange, args, says", [
    (_no_workspace, (), "is not a uv workspace root"),
    (_below_top, (), "is not its clone's top level"),
    (_no_uv, (), "uv is not on PATH"),
    (_no_git, (), "git is not on PATH"),
    (_python_311, (), "is not Python 3.12"),
    (None, ("--take", "host-b=/nonexistent/results"), "is not a folder"),
    (_uv_sync_fails, (), "lock out of date"),
    (_verify_fails, ("--stamp",), "bad unit"),
])
def test_each_check_that_fails_exits_2_and_leaves_no_unit(
        clone, env, fakes, tmp_path, capsys, arrange, args, says):
    source = arrange(clone, env, fakes, tmp_path) if arrange else clone
    assert do_schedule(source, env, *args) == 2
    assert says in capsys.readouterr().err
    assert unit_files(env) == []
    assert not run_dir(source, env).exists()
    assert str(run_dir(source, env)) not in git(clone, "worktree", "list")
    assert [row for row in fakes.calls("systemctl")] == []
    assert fakes.services("add") == []


def test_a_failed_verify_on_schedule_again_puts_the_units_back(clone, env, fakes):
    assert do_schedule(clone, env) == 0
    before = snapshot(units_dir(env))
    fakes.answer("systemd-analyze", {"exit": 1, "stderr": "bad unit\n"})
    fakes.clear()
    assert do_schedule(clone, env, "--slack", "3", "--stamp") == 2
    assert {path: data for path, (data, _) in snapshot(units_dir(env)).items()} == \
        {path: data for path, (data, _) in before.items()}
    assert tick.read_settings(run_dir(clone, env)).slack == 1
    assert fakes.calls("systemctl") == []


def write_machines(text: str) -> None:
    """Write `text` as the machines record of this test's Moxi home."""
    from moxi import paths

    path = paths.Layout("machines").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


RECORD = ('[machines.host-b]\nreach = "none"\nos = "windows"\n'
          '[machines.box-c]\nhost = "box-c"\nos = "linux"\n')


@pytest.fixture
def needs_machines():
    """Skip a test of the check `--take` makes against the machines record where the
    machines module, an extra of moxi-dev, doesn't load: without it there is no check."""
    from moxi import modules

    found = modules.load("machines", interface=1)
    if not found.ok:
        pytest.skip(f"needs the machines module, moxi-dev's machines extra: {found.reason}")


@pytest.mark.parametrize("name", ["host-b", "HOST-B", "box-c"])
def test_take_naming_a_recorded_machine_is_accepted_whatever_its_reach(
        clone, env, fakes, tmp_path, name):
    write_machines(RECORD)
    results = tmp_path / "results"
    results.mkdir()
    assert do_schedule(clone, env, "--take", f"{name}={results}") == 0


def test_take_naming_a_machine_the_record_lacks_exits_2_and_writes_nothing(
        clone, env, fakes, tmp_path, capsys, needs_machines):
    write_machines(RECORD)
    results = tmp_path / "results"
    results.mkdir()
    assert do_schedule(clone, env, "--take", f"host-x={results}") == 2
    assert capsys.readouterr().err.strip() == (
        "moxi-dev timed schedule: --take host-x: the machines record has no machine "
        "host-x (its machines: host-b, box-c); fix: moxi machines add host-x --reach none "
        "--os <its system>, or take one of those")
    assert unit_files(env) == [] and not run_dir(clone, env).exists()
    assert fakes.calls("uv") == []


def test_take_with_the_record_unreadable_exits_2_with_its_reason(
        clone, env, fakes, tmp_path, capsys, needs_machines):
    write_machines('[machines.host-b]\nos = "plan9"\n')
    results = tmp_path / "results"
    results.mkdir()
    assert do_schedule(clone, env, "--take", f"host-b={results}") == 2
    assert "--take: the machines record can't be read: " in capsys.readouterr().err
    assert unit_files(env) == []


@pytest.mark.parametrize("absent", ["empty record", "machines not installed"])
def test_take_checks_no_name_with_machines_absent_or_the_record_empty(
        clone, env, fakes, tmp_path, monkeypatch, absent):
    from moxi import modules

    if absent == "empty record":
        write_machines("")
    else:
        write_machines(RECORD)
        real = modules.load
        monkeypatch.setattr(modules, "load", lambda name, **kw: (
            real("no-such-module", **kw) if name == "machines" else real(name, **kw)))
    results = tmp_path / "results"
    results.mkdir()
    assert do_schedule(clone, env, "--take", f"host-x={results}") == 0


def test_machine_is_not_checked_against_the_record(clone, env, fakes):
    write_machines(RECORD)
    assert do_schedule(clone, env, machine="here-box") == 0


@pytest.mark.parametrize("held, says", [("Linger=no\n", True), ("Linger=yes\n", False)])
def test_linger_off_prints_its_line_and_goes_on(clone, env, fakes, capsys, held, says):
    fakes.answer("loginctl", {"stdout": held})
    assert do_schedule(clone, env) == 0
    assert (schedule.LINGER_LINE in capsys.readouterr().out) is says
    assert fakes.calls("loginctl")[0]["args"] == ["show-user", "tester", "--property=Linger"]


@pytest.mark.parametrize("verb", ["schedule", "unschedule"])
def test_macos_refuses(clone, env, fakes, monkeypatch, capsys, verb):
    monkeypatch.setattr(schedule, "_system", lambda: "darwin")
    if verb == "schedule":
        code = do_schedule(clone, env)
    else:
        code = schedule.unschedule_main([], env=env, start=clone)
    assert code == 2
    err = capsys.readouterr().err
    assert "on macOS run `moxi-dev timed` by hand" in err
    assert fakes.calls() == [] and unit_files(env) == []


def test_schedule_again_rewrites_its_own_files_and_leaves_a_drop_in(clone, env, fakes):
    assert do_schedule(clone, env, "--stamp") == 0
    drop_in = units_dir(env) / f"{schedule.SERVICE}.d"
    drop_in.mkdir()
    (drop_in / "50-note.conf").write_text("[Unit]\nOnFailure=note.service\n")
    held = snapshot(drop_in)
    where = run_dir(clone, env)
    (where / "tick.py").write_text("# an older tick\n")
    fakes.clear()
    assert do_schedule(clone, env, "--slack", "3.1") == 0
    assert (where / "tick.py").read_bytes() == Path(tick.__file__).read_bytes()
    assert tick.read_settings(where).slack == 3.1
    assert snapshot(drop_in) == held
    # without --stamp, the stamp units it wrote before are stopped and removed, the
    # stamp's row first
    assert unit_files(env) == [schedule.SERVICE, schedule.TIMER]
    calls = [(row["prog"], row["args"]) for row in fakes.calls()
             if row["prog"] in ("moxi", "systemctl")]
    removal = calls.index(("moxi", ["services", "remove", "moxidev-timed-stamp"]))
    assert calls.index(("systemctl", ["--user", "disable", "--now",
                                      schedule.STAMP_TIMER])) > removal
    assert fakes.active() == set()
    assert set(fakes.rows()) == {"moxidev-timed"}


def test_schedule_from_another_source_takes_the_timer_over_and_says_so(
        clone, synced, env, capsys, tmp_path):
    assert do_schedule(synced, env, "--record-dir", str(tmp_path / "results")) == 0
    old = run_dir(synced, env)
    capsys.readouterr()
    assert do_schedule(clone, env) == 0
    out = capsys.readouterr().out
    assert f"the timer ran from {old}" in out
    service = (units_dir(env) / schedule.SERVICE).read_text()
    assert service.startswith(f"{schedule.MARK}{run_dir(clone, env)}\n")
    assert old.exists()


def hold_run_lock(source, env, *, has_git):
    if has_git:
        lock = Path(git(source, "rev-parse", "--path-format=absolute",
                        "--git-common-dir").strip()) / "moxi-dev" / "timed" / ".run-lock"
    else:
        lock = run_dir(source, env) / "tree" / timed.TREE_TIMED_DIR / timed.RUN_LOCK
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return fd


@pytest.mark.parametrize("kind", ["clone", "synced"])
def test_schedule_again_with_the_run_lock_held_exits_2_and_writes_nothing(
        request, env, fakes, capsys, tmp_path, kind):
    source = request.getfixturevalue(kind)
    extra = () if kind == "clone" else ("--record-dir", str(tmp_path / "results"))
    assert do_schedule(source, env, *extra) == 0
    where = run_dir(source, env)
    fd = hold_run_lock(source, env, has_git=kind == "clone")
    before = snapshot(where, units_dir(env))
    fakes.clear()
    capsys.readouterr()
    try:
        assert do_schedule(source, env, *extra, "--slack", "2") == 2
    finally:
        os.close(fd)
    assert "a timed run is measuring here" in capsys.readouterr().err
    assert snapshot(where, units_dir(env)) == before
    assert [row for row in fakes.calls() if row["prog"] != "loginctl"
            and row["args"][:2] != ["python", "find"]
            and row["args"] != ["--version"]
            and row["args"][:2] != ["services", "show"]] == []
    assert fakes.active() == set()


def test_the_service_runs_the_tick_and_with_its_interpreter_gone_says_so(
        clone, env, fakes, tmp_path):
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    service = (units_dir(env) / schedule.SERVICE).read_text()
    argv = exec_argv(unit_values(service, "ExecStart")[0])
    fakes.clear()
    ran = subprocess.run(argv, cwd=where, capture_output=True, text=True, env=env,
                         check=False)
    assert ran.returncode == 0
    assert [row["args"] for row in fakes.calls("python3.12")] == [
        ["-I", str(where / "tick.py")]]
    python = fakes.bin_dir / "python3.12"
    python.unlink()
    ran = subprocess.run(argv, cwd=where, capture_output=True, text=True, env=env,
                         check=False)
    assert ran.returncode == 2
    assert ran.stdout == (f"moxi-dev timed tick: host-a: interpreter missing: {python} "
                          f"(Python 3.12.99); run schedule again\n")


def test_unit_words_keep_spaces_quotes_and_systemd_marks():
    tricky = '/opt/a dir/100% "py"$HOME\\x'
    line = schedule.exec_line(tricky, Path("/r/tick.py"), "host-a", "3.12.1")
    assert exec_argv(line)[3] == tricky


# --- unschedule ------------------------------------------------------------------------

def test_unschedule_removes_the_units_and_the_run_dir_and_leaves_the_record(
        clone, env, fakes, capsys):
    assert do_schedule(clone, env, "--stamp") == 0
    common = Path(git(clone, "rev-parse", "--path-format=absolute",
                      "--git-common-dir").strip())
    record = common / "moxi-dev" / "timed" / "host-a" / ("0" * 40 + ".json")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("{}")
    drop_in = units_dir(env) / f"{schedule.SERVICE}.d" / "50-note.conf"
    drop_in.parent.mkdir()
    drop_in.write_text("[Unit]\n")
    where = run_dir(clone, env)
    fakes.clear()
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert unit_files(env) == []
    assert not where.exists()
    assert str(where) not in git(clone, "worktree", "list")
    assert record.read_text() == "{}" and drop_in.read_text() == "[Unit]\n"
    assert (clone / "a.txt").read_text() == "alpha\n"
    calls = [(row["prog"], row["args"]) for row in fakes.calls()
             if row["prog"] in ("moxi", "systemctl")]
    assert calls == [
        ("moxi", ["services", "show", "moxidev-timed", "--json"]),
        ("moxi", ["services", "remove", "moxidev-timed"]),
        ("moxi", ["services", "show", "moxidev-timed-stamp", "--json"]),
        ("moxi", ["services", "remove", "moxidev-timed-stamp"]),
        ("systemctl", ["--user", "disable", "--now", schedule.TIMER, schedule.STAMP_TIMER]),
        ("systemctl", ["--user", "daemon-reload"])]
    assert fakes.active() == set() and fakes.rows() == {}


def test_unschedule_on_a_tree_with_no_git_removes_the_copy(synced, env, tmp_path):
    results = tmp_path / "results"
    assert do_schedule(synced, env, "--record-dir", str(results)) == 0
    assert schedule.unschedule_main([], env=env, start=synced) == 0
    assert not run_dir(synced, env).exists() and unit_files(env) == []
    assert (synced / "a.txt").exists()


@pytest.mark.parametrize("kind", ["clone", "synced"])
def test_unschedule_with_the_run_lock_held_exits_2_and_leaves_the_timer_active(
        request, env, fakes, capsys, tmp_path, kind):
    source = request.getfixturevalue(kind)
    extra = () if kind == "clone" else ("--record-dir", str(tmp_path / "results"))
    assert do_schedule(source, env, *extra) == 0
    fakes.arm(schedule.TIMER)
    where = run_dir(source, env)
    fd = hold_run_lock(source, env, has_git=kind == "clone")
    before = snapshot(where, units_dir(env))
    fakes.clear()
    try:
        assert schedule.unschedule_main([], env=env, start=source) == 2
    finally:
        os.close(fd)
    assert "a timed run is measuring here" in capsys.readouterr().err
    assert fakes.calls("systemctl") == [] and fakes.calls("moxi") == []
    is_active = subprocess.run([str(fakes.bin_dir / "systemctl"), "--user", "is-active",
                                schedule.TIMER], capture_output=True, text=True, check=False)
    assert is_active.stdout.strip() == "active"
    assert snapshot(where, units_dir(env)) == before


def test_unschedule_leaves_units_another_source_wrote(clone, synced, env, tmp_path, capsys):
    assert do_schedule(synced, env, "--record-dir", str(tmp_path / "results")) == 0
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert "nothing is scheduled from" in capsys.readouterr().out
    assert unit_files(env) == [schedule.SERVICE, schedule.TIMER]


# --- schedule and unschedule on Windows -------------------------------------------------

from types import SimpleNamespace

CORE_WIN_PY = Path(__file__).resolve().parents[2] / "moxi" / "src" / "moxi" / "_win.py"
TASK = "\\moxi-dev-timed-S-1-5-21-9"


class FakeTasks:
    def __init__(self):
        self.registered = []
        self.removed = []
        self.earlier_mark = None
        self.error = None
        self.remove_result = True

    def register(self, key, command, *, at, mark, cwd, limit_minutes, enabled):
        self.registered.append({"key": key, "command": list(command), "at": list(at),
                                "mark": mark, "cwd": cwd,
                                "limit_minutes": limit_minutes, "enabled": enabled})
        if self.error is not None:
            raise self.error
        return SimpleNamespace(task=TASK, earlier_mark=self.earlier_mark)

    def remove(self, key, *, mark, on_owned=None):
        self.removed.append({"key": key, "mark": mark})
        if self.remove_result and on_owned is not None:
            on_owned()
        return self.remove_result


@pytest.fixture
def windows(monkeypatch, tmp_path, fakes, env):
    tasks = FakeTasks()
    local = tmp_path / "LocalAppData"
    local.mkdir()
    (fakes.bin_dir / "pythonw.exe").write_text("")
    monkeypatch.setattr(schedule, "_system", lambda: "win32")
    monkeypatch.setattr(schedule, "_local_app_data", lambda: local)
    monkeypatch.setattr(schedule, "register_task", tasks.register)
    monkeypatch.setattr(schedule, "remove_task", tasks.remove)
    monkeypatch.setattr(schedule, "task_path", lambda: TASK)
    monkeypatch.setattr(schedule, "read_winlogon", lambda: ("1", "tester"))
    win_env = {**env, "USERNAME": "tester"}
    return tasks, local, win_env


def no_schtasks(fakes):
    return all(row["prog"] != "schtasks" and "schtasks" not in row["args"]
               for row in fakes.calls())


def test_windows_schedule_registers_one_task_and_writes_the_tick_files(
        clone, windows, fakes, capsys):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    out = capsys.readouterr().out
    where = run_dir(clone, env)
    assert where.parent == local / "moxi-dev" / "timed"
    pythonw = str(fakes.bin_dir / "pythonw.exe")
    assert tasks.registered == [{
        "key": "moxi-dev-timed",
        "command": [pythonw, "-I", str(where / "tick.py")],
        "at": [(8, 0), (9, 0), (10, 0), (11, 0)],
        "mark": f"moxi-dev timed: {where}", "cwd": str(where), "limit_minutes": 40,
        "enabled": False}]
    assert schedule.TASK_KEY == "moxi-dev-timed"
    assert (where / "tick.py").read_bytes() == Path(tick.__file__).read_bytes()
    assert (where / "tick_win.py").read_bytes() == CORE_WIN_PY.read_bytes()
    assert tick.read_settings(where).machine == "host-a"
    sync = [row for row in fakes.calls("uv") if row["args"][:1] == ["sync"]]
    assert [(row["args"], row["cwd"]) for row in sync] == [
        (["sync", "--locked", "--link-mode", "copy", "--python",
          str(fakes.bin_dir / "python3.12")], str(where / "tree"))]
    assert f"schtasks /run /tn {TASK}" in out
    assert str(where / "tick.log") in out
    assert f"schtasks /query /tn {TASK} /v /fo list" in out
    assert schedule.SIGNIN_LINE not in out
    assert no_schtasks(fakes)


def test_windows_schedule_without_pythonw_exits_2_before_any_registration(
        clone, windows, fakes, capsys):
    tasks, local, env = windows
    (fakes.bin_dir / "pythonw.exe").unlink()
    assert do_schedule(clone, env) == 2
    assert "pythonw.exe is missing" in capsys.readouterr().err
    assert tasks.registered == [] and not run_dir(clone, env).exists()


def test_windows_schedule_says_the_signin_line_unless_signed_in_automatically(
        clone, windows, monkeypatch, capsys):
    tasks, local, env = windows
    monkeypatch.setattr(schedule, "read_winlogon", lambda: ("0", None))
    assert do_schedule(clone, env) == 0
    assert schedule.SIGNIN_LINE in capsys.readouterr().out


def test_windows_schedule_says_when_it_took_the_task_over(clone, windows, capsys):
    tasks, local, env = windows
    other = local / "moxi-dev" / "timed" / "0123456789ab"
    tasks.earlier_mark = f"moxi-dev timed: {other}"
    assert do_schedule(clone, env) == 0
    assert f"the task ran from {other}" in capsys.readouterr().out


def test_windows_schedule_puts_back_a_run_dir_it_made_when_registration_raises(
        clone, windows, capsys):
    tasks, local, env = windows
    tasks.error = OSError("schtasks: access refused")
    assert do_schedule(clone, env) == 2
    assert "schtasks: access refused" in capsys.readouterr().err
    where = run_dir(clone, env)
    assert not where.exists() and not (where / "tick.py").exists()


def test_windows_schedule_with_stamp_stamps_at_ticks_only(clone, windows, capsys):
    tasks, local, env = windows
    assert do_schedule(clone, env, "--stamp") == 0
    out = capsys.readouterr().out
    assert schedule.STAMP_TICKS_LINE in out
    assert tick.read_settings(run_dir(clone, env)).writes_stamp


def test_windows_unschedule_removes_the_task_by_its_mark_and_the_run_dir(
        clone, windows, fakes, capsys):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    capsys.readouterr()
    fakes.clear()
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert tasks.removed == [{"key": "moxi-dev-timed",
                              "mark": f"moxi-dev timed: {where}"}]
    assert not where.exists()
    assert no_schtasks(fakes)


def test_windows_unschedule_keeps_another_owners_task(clone, windows, fakes, capsys):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    tasks.remove_result = False
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    out = capsys.readouterr().out
    assert tasks.removed[0]["mark"] == f"moxi-dev timed: {where}"
    assert "the task is another source's and stays" in out
    assert fakes.rows() == {"moxidev-timed": {"unit": TASK, "flag": False}}
    assert fakes.services("remove") == []
    assert not where.exists()


def test_windows_unschedule_with_the_run_lock_held_exits_2(clone, windows, capsys):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    fd = hold_run_lock(clone, env, has_git=True)
    try:
        assert schedule.unschedule_main([], env=env, start=clone) == 2
    finally:
        os.close(fd)
    assert "a timed run is measuring here" in capsys.readouterr().err
    assert tasks.removed == [] and run_dir(clone, env).exists()


class FakeMsvcrt:
    """`msvcrt`'s byte-range lock, standing in: records lock and unlock calls on byte 0."""

    LK_NBLCK, LK_UNLCK = 2, 0

    def __init__(self, events):
        self.events = events
        self.fds = set()

    def locking(self, fd, mode, nbytes):
        offset = os.lseek(fd, 0, os.SEEK_CUR)
        kind = "lock" if mode == self.LK_NBLCK else "unlock"
        self.events.append((kind, nbytes, offset))
        if mode == self.LK_NBLCK:
            self.fds.add(fd)


def test_windows_unschedule_on_a_synced_source_releases_the_lock_before_removing_the_run_dir(
        synced, windows, fakes, tmp_path, monkeypatch, capsys):
    tasks, local, env = windows
    assert do_schedule(synced, env, "--record-dir", str(tmp_path / "results")) == 0
    where = run_dir(synced, env)
    events = []
    fake = FakeMsvcrt(events)
    monkeypatch.setattr(timed, "fcntl", None)
    monkeypatch.setattr(timed, "msvcrt", fake)
    real_close = os.close
    real_rmtree = shutil.rmtree

    def close_spy(fd):
        if fd in fake.fds:
            fake.fds.remove(fd)
            events.append(("close",))
        real_close(fd)

    def rmtree_spy(path, *args, **kw):
        if Path(path) == where:
            events.append(("rmtree",))
        return real_rmtree(path, *args, **kw)

    monkeypatch.setattr(schedule.os, "close", close_spy)
    monkeypatch.setattr(schedule.shutil, "rmtree", rmtree_spy)
    capsys.readouterr()
    fakes.clear()
    assert schedule.unschedule_main([], env=env, start=synced) == 0
    assert events == [("lock", 1, 0), ("unlock", 1, 0), ("close",), ("rmtree",)]
    assert tasks.removed == [{"key": "moxi-dev-timed",
                              "mark": f"moxi-dev timed: {where}"}]
    assert not where.exists()
    assert (synced / "a.txt").exists()
    assert f"removed the task and {where}" in capsys.readouterr().out
    assert no_schtasks(fakes)


def test_windows_schedule_again_unlocks_the_msvcrt_byte_before_closing_the_lock(
        clone, windows, monkeypatch):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    events = []
    fake = FakeMsvcrt(events)
    monkeypatch.setattr(timed, "fcntl", None)
    monkeypatch.setattr(timed, "msvcrt", fake)
    real_close = os.close

    def close_spy(fd):
        if fd in fake.fds:
            fake.fds.remove(fd)
            events.append(("close",))
        real_close(fd)

    monkeypatch.setattr(schedule.os, "close", close_spy)
    assert do_schedule(clone, env, "--slack", "2") == 0
    assert events == [("lock", 1, 0), ("unlock", 1, 0), ("close",)]


# --- the core call's refusals, and no pytest in a real run --------------------------------

def _refusals():
    from moxi.units._fence import SupervisorRefused
    return [OSError("schtasks: access refused"),
            NotImplementedError("Task Scheduler is Windows only"),
            SupervisorRefused("a real supervisor call under pytest")]


@pytest.mark.parametrize("error", _refusals(), ids=lambda exc: type(exc).__name__)
def test_windows_core_call_refusals_exit_2_with_their_text(clone, windows, capsys,
                                                            monkeypatch, error):
    tasks, local, env = windows
    tasks.error = error
    assert do_schedule(clone, env) == 2
    assert str(error) in capsys.readouterr().err
    where = run_dir(clone, env)
    assert not where.exists() and not (where / "tick.py").exists()
    assert str(where) not in git(clone, "worktree", "list")

    def refuse(key, *, mark, on_owned=None):
        raise error

    monkeypatch.setattr(schedule, "remove_task", refuse)
    assert schedule.unschedule_main([], env=env, start=clone) == 2
    assert str(error) in capsys.readouterr().err


def test_windows_core_call_value_error_still_raises_after_the_clean_up(clone, windows):
    tasks, local, env = windows
    tasks.error = ValueError("a bad trigger")
    with pytest.raises(ValueError, match="a bad trigger"):
        do_schedule(clone, env)
    assert not run_dir(clone, env).exists()


DRIVER = """
import json, sys
from pathlib import Path
from types import SimpleNamespace
import moxi.paths
from moxi.units import _fence
from moxi_dev import schedule
bin_dir, local, clone, out, env = sys.argv[1:4] + [sys.argv[4], json.loads(sys.argv[5])]
seen = []

def at_call(verb):
    real = moxi.paths.running_under_pytest
    moxi.paths.running_under_pytest = lambda *a, **k: None
    try:
        seen.append({"verb": verb, "pytest": "pytest" in sys.modules,
                     "fenced": _fence.under_pytest()})
    finally:
        moxi.paths.running_under_pytest = real

def register(key, command, **kw):
    at_call("register")
    return SimpleNamespace(task="\\\\moxi-dev-timed-S-1", earlier_mark=None)

def remove(key, *, mark, on_owned=None):
    at_call("remove")
    if on_owned is not None:
        on_owned()
    return True

schedule._system = lambda: "win32"
schedule._local_app_data = lambda: Path(local)
schedule.read_winlogon = lambda: ("1", "tester")
schedule.register_task = register
schedule.remove_task = remove
schedule.task_path = lambda: "\\\\moxi-dev-timed-S-1"
codes = [schedule.schedule_main(["--machine", "host-a"], env=env, start=Path(clone)),
         schedule.unschedule_main([], env=env, start=Path(clone))]
Path(out).write_text(json.dumps({"codes": codes, "seen": seen}))
"""


def test_schedule_and_unschedule_reach_the_core_call_with_no_pytest_loaded(
        clone, windows, fakes, tmp_path):
    tasks, local, env = windows
    out = tmp_path / "driver.json"
    done = subprocess.run([sys.executable, "-c", DRIVER, str(fakes.bin_dir), str(local),
                           str(clone), str(out), json.dumps(env)],
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(out.read_text())
    assert result["codes"] == [0, 0], done.stderr
    assert result["seen"] == [{"verb": "register", "pytest": False, "fenced": False},
                              {"verb": "remove", "pytest": False, "fenced": False}]


# --- leftovers ------------------------------------------------------------------------------

GIT_LOG = """#!{python}
import json, os, sys
from pathlib import Path
with open(Path(__file__).parent / "calls.jsonl", "a") as fh:
    fh.write(json.dumps({{"prog": "git", "args": sys.argv[1:], "cwd": os.getcwd()}}) + "\\n")
os.execv({real!r}, [{real!r}, *sys.argv[1:]])
"""


@pytest.fixture
def git_log(fakes):
    """git on PATH as a wrapper that logs each call's argv and runs the real git."""
    wrapper = fakes.bin_dir / "git"
    real = os.path.realpath(wrapper)
    wrapper.unlink()
    wrapper.write_text(GIT_LOG.format(python=sys.executable, real=real))
    wrapper.chmod(0o755)
    return fakes


def no_force(fakes):
    return all("--force" not in row["args"] and "-f" not in row["args"]
               for row in fakes.calls("git"))


def listed_count(clone, tree):
    return git(clone, "worktree", "list", "--porcelain").splitlines().count(
        f"worktree {tree}")


def add_tree(clone, tree):
    git(clone, "worktree", "add", "--detach", str(tree), "main")
    (tree / ".venv").mkdir()
    (tree / ".venv" / "junk").write_text("junk\n")


def make_leftover(kind, clone, synced, env):
    """A leftover of `kind` (no `schedule.json`) and the source it belongs to."""
    source = synced if kind == "copy" else clone
    where = run_dir(source, env)
    tree = where / "tree"
    if kind == "copy":
        (tree / ".venv").mkdir(parents=True)
        (tree / ".venv" / "junk").write_text("junk\n")
        (tree / "a.txt").write_text("alpha\n")
        return source
    add_tree(clone, tree)
    if kind == "unlisted":
        common = Path(git(clone, "rev-parse", "--path-format=absolute",
                          "--git-common-dir").strip())
        shutil.rmtree(common / "worktrees" / "tree")
        assert listed_count(clone, tree) == 0 and tree.exists()
    elif kind == "no .git file":
        (tree / ".git").unlink()
    elif kind == "run dir gone":
        shutil.rmtree(where)
    if kind != "unlisted":
        assert listed_count(clone, tree) == 1
    return source


KINDS = ["listed", "unlisted", "no .git file", "run dir gone", "copy"]


@pytest.fixture(params=["linux", "windows"])
def system_env(request, env):
    if request.param == "windows":
        return request.getfixturevalue("windows")[2]
    return env


@pytest.mark.parametrize("kind", KINDS)
def test_schedule_removes_every_kind_of_leftover_and_makes_the_run_dir(
        clone, synced, git_log, system_env, tmp_path, kind):
    env = system_env
    source = make_leftover(kind, clone, synced, env)
    where = run_dir(source, env)
    extra = ("--record-dir", str(tmp_path / "results")) if kind == "copy" else ()
    git_log.clear()
    assert do_schedule(source, env, *extra) == 0
    tree = where / "tree"
    assert not (tree / ".venv" / "junk").exists()
    assert (where / tick.SCHEDULE_JSON).exists()
    assert (tree / "a.txt").read_text() == "alpha\n"
    sync = [row for row in git_log.calls("uv") if row["args"][:1] == ["sync"]]
    copies = ["--link-mode", "copy"] if schedule._is_windows() else []
    assert [row["args"] for row in sync] == [
        ["sync", "--locked", *copies, "--python", str(git_log.bin_dir / "python3.12")]]
    if kind != "copy":
        assert listed_count(clone, tree) == 1
    assert no_force(git_log)


@pytest.mark.parametrize("kind", KINDS)
def test_unschedule_removes_every_kind_of_leftover(
        request, clone, synced, git_log, system_env, capsys, kind):
    env = system_env
    source = make_leftover(kind, clone, synced, env)
    where = run_dir(source, env)
    tree = where / "tree"
    git_log.clear()
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=source) == 0
    assert not where.exists()
    windows = "windows" in request.fixturenames
    if kind == "run dir gone" and not windows:
        assert "nothing is scheduled from" in capsys.readouterr().out
        assert listed_count(clone, tree) == 1
    elif kind != "copy":
        assert listed_count(clone, tree) == 0
    assert no_force(git_log)


def test_a_read_only_tree_dir_does_not_stop_a_removal(clone, synced, env, tmp_path):
    source = make_leftover("listed", clone, synced, env)
    held = run_dir(source, env) / "tree" / "held"
    held.mkdir()
    (held / "file").write_text("x\n")
    held.chmod(0o555)
    try:
        assert do_schedule(source, env) == 0
    finally:
        if held.exists():
            held.chmod(0o755)
    assert not held.exists()
    other = tmp_path / "other"
    (other / "ro").mkdir(parents=True)
    (other / "ro" / "file").write_text("x\n")
    (other / "ro").chmod(0o555)
    stayed = []
    from moxi_dev import temp
    temp._remove_tree(other, stayed=stayed)
    assert stayed == [] and not other.exists()


def test_remove_tree_moves_a_refused_path_into_the_trash_unless_its_rename_is_refused(
        tmp_path, refuse, refuse_rename):
    from moxi_dev import temp
    tree, trash = tmp_path / "tree", tmp_path / "trash"
    (tree / "sub").mkdir(parents=True)
    (tree / "sub" / "held.pyd").write_bytes(b"image")
    (tree / "other").write_text("x\n")
    refuse("held.pyd")
    stayed = []
    temp._remove_tree(tree, stayed=stayed, trash=trash)
    assert stayed == [] and not tree.exists()
    [moved] = trash.iterdir()
    assert is_trash_name(moved.name) and moved.read_bytes() == b"image"
    (tree / "sub").mkdir(parents=True)
    (tree / "sub" / "held.pyd").write_bytes(b"image")
    refuse_rename("held.pyd")
    temp._remove_tree(tree, stayed=stayed, trash=trash)
    assert [(path, type(exc)) for path, exc in stayed][:1] == [
        (tree / "sub" / "held.pyd", PermissionError)]
    assert (tree / "sub" / "held.pyd").exists() and len(list(trash.iterdir())) == 1


def test_remove_tree_adds_bits_to_nothing_above_its_root(tmp_path, monkeypatch):
    from moxi_dev import temp
    tree = tmp_path / "tree"
    (tree / "sub").mkdir(parents=True)
    (tree / "sub" / "file").write_text("x\n")
    real_chmod, real_rmdir, real_unlink = os.chmod, os.rmdir, os.unlink
    chmodded, refused = [], {"root": True, "file": True}

    def chmod(path, mode, *args, **kwargs):
        chmodded.append(Path(path))
        return real_chmod(path, mode, *args, **kwargs)

    def rmdir(path, *args, **kwargs):
        if refused["root"] and Path(path) == tree:
            raise PermissionError(13, "held", str(path))
        return real_rmdir(path, *args, **kwargs)

    def unlink(path, *args, **kwargs):
        if refused["file"] and Path(path).name == "file":
            refused["file"] = False
            raise PermissionError(13, "held", str(path))
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "chmod", chmod)
    monkeypatch.setattr(os, "rmdir", rmdir)
    monkeypatch.setattr(os, "unlink", unlink)
    stayed = []
    temp._remove_tree(tree, stayed=stayed)
    assert [path for path, _exc in stayed] == [tree]
    assert set(chmodded) == {tree / "sub", tree, tree / "sub" / "file"}
    chmodded.clear()
    stayed.clear()
    temp._remove_tree(tree, stayed=stayed)
    assert chmodded == [tree] and [path for path, _exc in stayed] == [tree]
    refused["root"] = False
    temp._remove_tree(tree, stayed=stayed)
    assert not tree.exists()


def _refused(held, path):
    name = held["name"]
    return name(Path(path).name) if callable(name) else name == Path(path).name


@pytest.fixture
def refuse(monkeypatch):
    """`refuse(name)`: every `os.unlink` of a file named `name` (or whose name `name`,
    a callable, says yes to) raises PermissionError, the read-only step's second try
    included; `refuse(None)` lifts it."""
    real = os.unlink
    held = {"name": None}

    def unlink(path, *args, **kw):
        if held["name"] is not None and _refused(held, path):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kw)

    monkeypatch.setattr(os, "unlink", unlink)
    return lambda name: held.update(name=name)


@pytest.fixture
def refuse_rename(monkeypatch):
    """`refuse_rename(name)`: every `os.rename` of a file named `name` raises
    PermissionError; `refuse_rename(None)` lifts it."""
    real = os.rename
    held = {"name": None}

    def rename(src, dst, *args, **kw):
        if held["name"] is not None and _refused(held, src):
            raise PermissionError(13, "Access is denied", str(src))
        return real(src, dst, *args, **kw)

    monkeypatch.setattr(os, "rename", rename)
    return lambda name: held.update(name=name)


def trashed(env):
    """The names the trash beside the run directories holds; None when there is none."""
    trash = schedule.timed_root(env) / schedule.TRASH
    return sorted(path.name for path in trash.iterdir()) if trash.exists() else None


def is_trash_name(name):
    return re.fullmatch(r"[0-9a-f]{16}", name) is not None


def test_a_removal_that_leaves_a_file_says_so_and_the_next_finishes_it(
        clone, env, fakes, refuse, capsys):
    where = run_dir(clone, env)
    tree = where / "tree"
    fakes.answer("uv", {"sync": {"exit": 1, "stderr": "error: lock out of date\n"}})
    refuse("a.txt")
    assert do_schedule(clone, env) == 2
    err = capsys.readouterr().err
    assert "lock out of date" in err
    assert (f"{where} could not be removed: {tree / 'a.txt'}: Permission denied; run "
            f"schedule again once nothing holds it, or remove it") in err
    assert not (where / tick.SCHEDULE_JSON).exists()
    assert tree.exists() and listed_count(clone, tree) == 1
    assert trashed(env) is None
    refuse(None)
    fakes.answer("uv", {"sync": {"exit": 0}})
    assert do_schedule(clone, env) == 0
    assert listed_count(clone, tree) == 1


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_unschedule_removes_schedule_json_first(request, clone, env, refuse, refuse_rename,
                                                capsys, system):
    if system == "windows":
        env = request.getfixturevalue("windows")[2]
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    refuse("a.txt")
    refuse_rename("a.txt")      # on Windows, a refused path whose rename is refused too
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=clone) == 2
    err = capsys.readouterr().err
    assert f"{where / 'tree' / 'a.txt'}: Permission denied" in err
    assert ("removed the task; " if system == "windows" else
            f"removed {schedule.TIMER}, {schedule.SERVICE}; ") in err
    assert not (where / tick.SCHEDULE_JSON).exists()
    assert trashed(env) in (None, [])
    refuse(None)
    assert do_schedule(clone, env) == 0
    assert (where / tick.SCHEDULE_JSON).exists()


def test_on_windows_a_refused_path_goes_to_the_trash_and_a_later_call_empties_it(
        clone, windows, refuse, capsys):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    refuse("a.txt")
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert f"removed the task and {where}" in capsys.readouterr().out
    assert not where.exists()
    names = trashed(env)
    assert len(names) == 1 and is_trash_name(names[0])
    trash = where.parent / schedule.TRASH
    assert (trash / names[0]).read_text() == "alpha\n"
    # Still refused: the next schedule leaves it and goes on.
    refuse(is_trash_name)
    assert do_schedule(clone, env) == 0
    assert trashed(env) == names
    # The hold ends: the next call empties the trash.
    refuse(None)
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert trashed(env) is None and not where.exists()


def test_on_linux_a_refused_path_stays_and_nothing_goes_to_the_trash(clone, env, refuse,
                                                                     capsys):
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    refuse("a.txt")
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=clone) == 2
    assert f"{where / 'tree' / 'a.txt'}: Permission denied" in capsys.readouterr().err
    assert trashed(env) is None


@pytest.mark.parametrize("verb", ["schedule", "unschedule"])
def test_schedule_and_unschedule_empty_a_trash_on_every_system(clone, verb, system_env):
    env = system_env
    trash = schedule.timed_root(env) / schedule.TRASH
    (trash / "0123456789abcdef" / "deep").mkdir(parents=True)
    (trash / "0123456789abcdef" / "deep" / "x.pyd").write_bytes(b"x")
    (trash / "fedcba9876543210").write_bytes(b"y")
    if verb == "schedule":
        assert do_schedule(clone, env) == 0
    else:
        assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert not trash.exists()


def test_emptying_the_trash_never_fails(monkeypatch, windows):
    tasks, local, env = windows
    trash = schedule.timed_root(env) / schedule.TRASH
    trash.mkdir(parents=True)

    def refused(*args, **kw):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(schedule.temp, "_remove_tree", refused)
    schedule.empty_trash(env)

    def no_known_place():
        raise OSError("no profile loaded")

    monkeypatch.setattr(schedule, "_local_app_data", no_known_place)
    schedule.empty_trash(env)


def test_a_schedule_json_that_refuses_removal_stops_the_removal(clone, env, refuse,
                                                                capsys):
    assert do_schedule(clone, env) == 0
    where = run_dir(clone, env)
    refuse(tick.SCHEDULE_JSON)
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=clone) == 2
    assert (f"{where} could not be removed: {where / tick.SCHEDULE_JSON}: Permission "
            f"denied") in capsys.readouterr().err
    assert (where / "tree" / "a.txt").exists() and (where / tick.SCHEDULE_JSON).exists()


# --- the names --------------------------------------------------------------------------

def test_no_unit_is_in_moxis_namespace_and_none_is_a_path_unit(clone, env, fakes):
    assert do_schedule(clone, env, "--stamp") == 0
    names = unit_files(env)
    assert names == ["moxidev-timed-stamp.service", "moxidev-timed-stamp.timer",
                     "moxidev-timed.service", "moxidev-timed.timer"]
    assert not any(name.startswith("moxi-") or name.endswith(".path") for name in names)
    for name in names:
        text = (units_dir(env) / name).read_text()
        assert text.startswith(f"{schedule.MARK}{run_dir(clone, env)}\n")
        assert unit_values(text, "SuccessExitStatus") == []
    stamp_service = (units_dir(env) / schedule.STAMP_SERVICE).read_text()
    assert exec_argv(unit_values(stamp_service, "ExecStart")[0])[2].endswith("--stamp-only")


@pytest.mark.skipif(shutil.which("systemd-analyze") is None,
                    reason="systemd-analyze is not installed here")
def test_each_unit_passes_the_real_systemd_analyze_verify(tmp_path):
    plan = schedule.Plan(machine="host-a", source=tmp_path / "src", has_git=True,
                         run_dir=tmp_path / "run", record_dir=None, slack=1.0,
                         idle_line=None, takes={}, writes_stamp=True, uv="/bin/true",
                         git="/bin/true", python="/bin/sh", python_version="3.12.1")
    where = tmp_path / "units"
    where.mkdir()
    (tmp_path / "run").mkdir()
    for name, text in plan.units().items():
        (where / name).write_text(text)
    paths = [str(where / name) for name in plan.units()]
    runtime = tmp_path / "runtime"         # the tool reads a user manager's runtime folder
    runtime.mkdir(mode=0o700)
    done = subprocess.run([shutil.which("systemd-analyze"), "--user", "verify", *paths],
                          capture_output=True, text=True, check=False, timeout=60,
                          env={**os.environ, "SYSTEMD_UNIT_PATH": f"{where}:",
                               "XDG_RUNTIME_DIR": str(runtime)})
    assert done.returncode == 0, done.stdout + done.stderr


# --- the rows on Linux ----------------------------------------------------------------------

def ordered(fakes, *progs):
    """Each call of `progs`, in the order made, as (prog, args)."""
    return [(row["prog"], row["args"]) for row in fakes.calls() if row["prog"] in progs]


ADD_TIMED = ["services", "add", "moxidev-timed", "--unit", "moxidev-timed.timer", "--timer",
             "--disable", "--at", "08:00,09:00,10:00,11:00"]
ADD_STAMP = ["services", "add", "moxidev-timed-stamp", "--unit", "moxidev-timed-stamp.timer",
             "--timer", "--disable", "--every", "5m"]


def test_schedule_reads_each_row_before_it_writes_and_adds_them_after_the_reload(
        clone, env, fakes, capsys):
    assert do_schedule(clone, env, "--stamp") == 0
    calls = [call for call in ordered(fakes, "moxi", "systemctl", "systemd-analyze", "uv")
             if call[1][:2] != ["python", "find"]]
    shows = [("moxi", ["services", "show", name, "--json"])
             for name in ("moxidev-timed", "moxidev-timed-stamp")]
    # both reads come before the run tree's sync and any unit's write and verify
    assert calls[:2] == shows and calls[2][0] == "uv"
    reload = calls.index(("systemctl", ["--user", "daemon-reload"]))
    assert calls[reload + 1:] == [("moxi", ADD_TIMED), ("moxi", ADD_STAMP)]
    assert all(args[1] not in ("enable", "start") for _, args in ordered(fakes, "systemctl"))
    assert fakes.active() == set()
    assert fakes.rows() == {
        "moxidev-timed": {"unit": "moxidev-timed.timer", "flag": False},
        "moxidev-timed-stamp": {"unit": "moxidev-timed-stamp.timer", "flag": False}}
    out = capsys.readouterr().out
    assert "moxi services enable moxidev-timed\n" in out
    assert "moxi services enable moxidev-timed-stamp\n" in out


@pytest.mark.parametrize("is_on", [True, False])
def test_a_row_that_exists_gets_no_add_and_no_enable_or_disable(clone, env, fakes, capsys,
                                                                 is_on):
    fakes.set_row("moxidev-timed", "moxidev-timed.timer", is_on=is_on)
    fakes.set_row("moxidev-timed-stamp", "moxidev-timed-stamp.timer", is_on=is_on)
    if is_on:
        fakes.arm(schedule.TIMER, schedule.STAMP_TIMER)
    assert do_schedule(clone, env, "--stamp") == 0
    assert [args[0] for args in fakes.services()] == ["show", "show"]
    assert [row["args"] for row in fakes.calls("systemctl")] == [["--user", "daemon-reload"]]
    # an armed timer stays armed across the rewrite and the reload
    assert fakes.active() == ({schedule.TIMER, schedule.STAMP_TIMER} if is_on else set())
    out = capsys.readouterr().out
    assert ("the row moxidev-timed reads on" in out) is is_on
    assert ("moxi services enable moxidev-timed\n" in out) is not is_on


def test_a_row_that_is_another_unit_exits_2_with_nothing_written(clone, env, fakes, capsys):
    fakes.set_row("moxidev-timed", "backup.timer", is_on=False)
    assert do_schedule(clone, env) == 2
    err = capsys.readouterr().err
    assert "the row moxidev-timed is backup.timer, and schedule writes moxidev-timed.timer" \
        in err
    assert unit_files(env) == [] and not run_dir(clone, env).exists()
    assert fakes.calls("uv") == [] or all(row["args"][:1] != ["sync"]
                                          for row in fakes.calls("uv"))
    assert fakes.services("add") == [] and fakes.calls("systemctl") == []


def test_a_failed_add_exits_2_with_the_units_written_and_off(clone, env, fakes, capsys):
    fakes.answer("moxi", {"add_exit": 2, "add_stderr": "moxi services: --at is unknown\n"})
    assert do_schedule(clone, env, "--stamp") == 2
    err = capsys.readouterr().err
    assert "moxi services: --at is unknown" in err
    assert "the units are written and off; run again: moxi services add moxidev-timed " \
        "--unit moxidev-timed.timer --timer --disable --at 08:00,09:00,10:00,11:00; moxi " \
        "services add moxidev-timed-stamp" in err
    assert unit_files(env) == sorted(schedule.UNITS)
    assert fakes.active() == set() and fakes.rows() == {}
    assert all(args[1] not in ("enable", "start") for _, args in ordered(fakes, "systemctl"))


def test_unschedule_removes_each_row_before_its_units(clone, env, fakes):
    assert do_schedule(clone, env, "--stamp") == 0
    fakes.set_row("moxidev-timed", "moxidev-timed.timer", is_on=True)
    fakes.clear()
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    calls = ordered(fakes, "moxi", "systemctl")
    disable = calls.index(("systemctl", ["--user", "disable", "--now", schedule.TIMER,
                                         schedule.STAMP_TIMER]))
    removes = [calls.index(("moxi", ["services", "remove", name]))
               for name in ("moxidev-timed", "moxidev-timed-stamp")]
    assert max(removes) < disable
    assert fakes.rows() == {} and unit_files(env) == []


def test_unschedule_leaves_a_row_that_is_another_unit(clone, env, fakes, capsys):
    assert do_schedule(clone, env) == 0
    fakes.set_row("moxidev-timed", "backup.timer", is_on=False)
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert "the row moxidev-timed is backup.timer, not moxidev-timed.timer, and stays" in \
        capsys.readouterr().out
    assert fakes.services("remove") == [] and unit_files(env) == []


# --- no registry ------------------------------------------------------------------------------

def no_moxi(fakes):
    (fakes.bin_dir / "moxi").unlink()


def no_services(fakes):
    fakes.answer("moxi", {"show_exit": 2})


@pytest.mark.parametrize("arrange", [no_moxi, no_services], ids=["no moxi", "show exits 2"])
def test_with_no_registry_the_units_are_written_unarmed_and_the_lines_printed(
        clone, env, fakes, capsys, arrange):
    arrange(fakes)
    assert do_schedule(clone, env, "--stamp") == 0
    out = capsys.readouterr().out
    assert unit_files(env) == sorted(schedule.UNITS)
    assert fakes.active() == set()
    assert [row["args"] for row in fakes.calls("systemctl")] == [["--user", "daemon-reload"]]
    assert all(args[0] == "show" for args in fakes.services())
    assert "no services registry here (" in out
    assert ("once services is installed: moxi services add moxidev-timed --unit "
            "moxidev-timed.timer --timer --disable --at 08:00,09:00,10:00,11:00") in out
    assert ("once services is installed: moxi services add moxidev-timed-stamp --unit "
            "moxidev-timed-stamp.timer --timer --disable --every 5m") in out
    assert ("to turn the run on by hand without services: systemctl --user enable --now "
            "moxidev-timed.timer moxidev-timed-stamp.timer") in out


@pytest.mark.parametrize("arrange", [no_moxi, no_services], ids=["no moxi", "show exits 2"])
def test_with_no_registry_the_windows_task_is_registered_disabled(
        clone, windows, fakes, capsys, arrange):
    tasks, local, env = windows
    arrange(fakes)
    assert do_schedule(clone, env) == 0
    assert [entry["enabled"] for entry in tasks.registered] == [False]
    out = capsys.readouterr().out
    assert (f"once services is installed: moxi services add moxidev-timed --unit {TASK} "
            f"--timer --disable --at 08:00,09:00,10:00,11:00") in out
    assert f"schtasks /change /tn {TASK} /enable" in out
    assert fakes.services("add") == []


def test_unschedule_with_no_registry_removes_the_units_and_says_rows_stay(clone, env, fakes,
                                                                          capsys):
    assert do_schedule(clone, env) == 0
    no_services(fakes)
    capsys.readouterr()
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert unit_files(env) == []
    assert "any row moxidev-timed or moxidev-timed-stamp stays" in capsys.readouterr().out
    assert fakes.services("remove") == []


# --- the rows on Windows --------------------------------------------------------------------

@pytest.mark.parametrize("is_on", [False, True])
def test_windows_schedule_again_follows_the_rows_switch(clone, windows, fakes, is_on):
    tasks, local, env = windows
    fakes.set_row("moxidev-timed", TASK, is_on=is_on)
    assert do_schedule(clone, env) == 0
    assert [entry["enabled"] for entry in tasks.registered] == [is_on]
    assert [args[0] for args in fakes.services()] == ["show"]


def test_windows_schedule_with_no_row_registers_disabled_then_adds_the_task(
        clone, windows, fakes):
    tasks, local, env = windows
    assert do_schedule(clone, env, "--stamp") == 0
    assert [entry["enabled"] for entry in tasks.registered] == [False]
    assert fakes.services() == [
        ["show", "moxidev-timed", "--json"],
        ["add", "moxidev-timed", "--unit", TASK, "--timer", "--disable", "--at",
         "08:00,09:00,10:00,11:00"]]
    # a re-run keeps a row that reads off off
    assert do_schedule(clone, env) == 0
    assert [entry["enabled"] for entry in tasks.registered] == [False, False]
    assert "enable" not in [args[0] for args in fakes.services()]


def test_windows_a_row_that_is_another_task_exits_2_before_registering(
        clone, windows, fakes, capsys):
    tasks, local, env = windows
    fakes.set_row("moxidev-timed", "\\backup-S-1", is_on=True)
    assert do_schedule(clone, env) == 2
    assert "the row moxidev-timed is \\backup-S-1" in capsys.readouterr().err
    assert tasks.registered == [] and not run_dir(clone, env).exists()


def test_windows_unschedule_removes_the_row_before_the_task(clone, windows, fakes):
    tasks, local, env = windows
    assert do_schedule(clone, env) == 0
    seen = []
    real_remove = tasks.remove

    def remove(key, *, mark, on_owned=None):
        assert fakes.rows()
        result = real_remove(key, mark=mark, on_owned=on_owned)
        seen.append(fakes.rows())
        return result

    tasks.remove = remove
    schedule.remove_task = remove
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert seen == [{}]
    assert fakes.services("remove") == [["remove", "moxidev-timed"]]


# --- the old units ---------------------------------------------------------------------------

def put_old_units(env, mark_dir, names=schedule.OLD_UNITS):
    """Old-named units as an earlier `schedule --stamp` wrote them, under `mark_dir`'s
    mark (None: no moxi-dev mark)."""
    where = units_dir(env)
    where.mkdir(parents=True, exist_ok=True)
    for name in names:
        first = f"{schedule.MARK}{mark_dir}\n" if mark_dir is not None else ""
        (where / name).write_text(f"{first}[Unit]\nDescription=old\n")


@pytest.mark.parametrize("whose", ["this", "another"])
def test_schedule_replaces_the_old_units_after_the_rows_are_added(
        clone, env, fakes, capsys, tmp_path, whose):
    held = run_dir(clone, env) if whose == "this" else tmp_path / "cache" / "elsewhere"
    put_old_units(env, held)
    drop_in = units_dir(env) / "moxi-dev-timed.service.d"
    drop_in.mkdir()
    (drop_in / "50-note.conf").write_text("[Unit]\nOnFailure=note.service\n")
    kept = snapshot(drop_in)
    fakes.arm(schedule.OLD_TIMER, schedule.OLD_STAMP_PATH)
    assert do_schedule(clone, env, "--stamp") == 0
    assert unit_files(env) == sorted(schedule.UNITS)
    assert fakes.active() == set()
    calls = ordered(fakes, "moxi", "systemctl")
    disable = calls.index(("systemctl", ["--user", "disable", "--now", schedule.OLD_TIMER,
                                         schedule.OLD_STAMP_PATH]))
    assert disable > calls.index(("moxi", ADD_STAMP))
    assert calls[-1] == ("systemctl", ["--user", "daemon-reload"])
    out = capsys.readouterr().out
    assert (f"the timer ran from {held}" in out) is (whose == "another")
    assert snapshot(drop_in) == kept


def test_an_old_named_file_with_no_moxi_dev_mark_stays_with_one_line(clone, env, fakes,
                                                                    capsys):
    put_old_units(env, None, (schedule.OLD_TIMER, schedule.OLD_SERVICE))
    assert do_schedule(clone, env) == 0
    assert (units_dir(env) / schedule.OLD_TIMER).exists()
    assert (units_dir(env) / schedule.OLD_SERVICE).exists()
    lines = [line for line in capsys.readouterr().out.splitlines() if "no moxi-dev mark" in line]
    assert lines == ["moxi-dev timed schedule: moxi-dev-timed.timer, moxi-dev-timed.service "
                     "carry no moxi-dev mark; they are not moxi-dev's and stay"]
    assert all(args[1] != "disable" for _, args in ordered(fakes, "systemctl"))


@pytest.mark.parametrize("fail", ["add", "verify"])
def test_a_schedule_that_fails_at_or_before_its_adds_leaves_the_old_units_armed(
        clone, env, fakes, tmp_path, fail):
    put_old_units(env, tmp_path / "cache" / "elsewhere")
    fakes.arm(schedule.OLD_TIMER, schedule.OLD_STAMP_PATH)
    if fail == "add":
        fakes.answer("moxi", {"add_exit": 1})
    else:
        fakes.answer("systemd-analyze", {"exit": 1, "stderr": "bad unit\n"})
    assert do_schedule(clone, env, "--stamp") == 2
    assert all((units_dir(env) / name).exists() for name in schedule.OLD_UNITS)
    assert fakes.active() == {schedule.OLD_TIMER, schedule.OLD_STAMP_PATH}


def test_unschedule_removes_old_units_under_its_mark_and_lists_anothers(
        clone, env, fakes, capsys, tmp_path):
    where = run_dir(clone, env)
    put_old_units(env, where, (schedule.OLD_TIMER, schedule.OLD_SERVICE))
    put_old_units(env, tmp_path / "cache" / "elsewhere",
                  (schedule.OLD_STAMP_PATH, schedule.OLD_STAMP_SERVICE))
    fakes.arm(schedule.OLD_TIMER)
    assert schedule.unschedule_main([], env=env, start=clone) == 0
    assert unit_files(env) == [schedule.OLD_STAMP_PATH, schedule.OLD_STAMP_SERVICE]
    assert [row["args"] for row in fakes.calls("systemctl")] == [
        ["--user", "disable", "--now", schedule.OLD_TIMER], ["--user", "daemon-reload"]]
    assert fakes.active() == set()
    out = capsys.readouterr().out
    assert ("moxi-dev-timed-stamp.path, moxi-dev-timed-stamp.service serve another "
            "source's run directory and stay") in out
    assert fakes.services("remove") == []
