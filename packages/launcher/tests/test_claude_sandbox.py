"""A sandboxed memory snapshot seat on Claude Code: its row, the harness table, the
sandbox settings written from memory's rules, every settings source read, and a refusal
for each key that would widen the reach."""

from __future__ import annotations

import json
import ntpath
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, memory_seat
from moxi_launcher.compose import claude_sandbox as cs
from moxi_launcher.compose import common


@pytest.fixture
def rules(tmp_path):
    """Rules as memory's `sandbox_rules` gives them: memory's data folder hidden, with the
    snapshot's parts and the run's opened back inside it."""
    data = tmp_path / "memory-data"
    snap = data / "snapshots" / "s1"
    run = snap / "runs" / "r1"
    clone = run / "work"
    notes = tmp_path / "notes"
    transcripts = tmp_path / "harness" / "projects"
    for path in (snap / "cache", run / "state", clone / ".claude", notes, transcripts):
        path.mkdir(parents=True)
    return SimpleNamespace(
        run_dir=str(run), canary=str(run / "canary"),
        hidden=(str(data), str(notes), str(run / "canary")),
        read_only=(str(snap / "cache"), str(snap / "cut-list.jsonl")),
        read_write=(str(run / "state"), str(clone)),
        transcripts=(str(transcripts),),
        settings_dirs=(str(clone / ".claude"),), missing=())


def refused(rules, sandbox=None, *, home="/nowhere", seat_dir=None, add_dirs=(), **content):
    if sandbox is not None:
        content["sandbox"] = sandbox
    source = cs.Source("project settings", "/p/.claude/settings.json", content,
                       root=os.path.dirname(rules.run_dir))
    return cs.refusals([source], rules, home=home, seat_dir=seat_dir or rules.run_dir,
                       add_dirs=add_dirs)


def elsewhere(tmp_path) -> str:
    """A folder outside `tmp_path`: on Windows on another drive, which has no relative
    path to it."""
    if sys.platform != "win32":
        return "/elsewhere/b"
    return ("E:" if tmp_path.drive.upper() == "D:" else "D:") + "\\b"


# -- the row and the harness table ------------------------------------------------------

def test_the_row_is_a_bool_off_by_default_copied_by_a_fork():
    row = catalog.launcher()["memory_snapshot_sandboxed"]
    assert (row.type, row.default, row.fork, row.requires) == ("bool", False, "copy", "memory")
    assert (row.group, row.sub, row.label) == ("config", "Roots", "Memory snapshot sandboxed")
    assert row.condition == "memory-snapshot-sandboxed"
    assert row.option == "--memory-snapshot-sandboxed"


def test_the_row_is_offered_only_with_a_memory_that_publishes_its_sandbox_calls(monkeypatch):
    monkeypatch.setattr(memory_seat, "memory_api", lambda: SimpleNamespace())
    assert "sandbox calls" in catalog.CONDITIONS["memory-snapshot-sandboxed"]("claude")
    monkeypatch.setattr(memory_seat, "memory_api",
                        lambda: SimpleNamespace(sandbox_rules=lambda run_dir: None))
    assert catalog.CONDITIONS["memory-snapshot-sandboxed"]("claude") is None


def test_only_claude_codes_entry_in_the_harness_table_has_a_mechanism():
    assert common.SANDBOXES["claude"].minimum == "2.1.323"
    assert [h for h, row in common.SANDBOXES.items() if row.mechanism] == ["claude"]
    assert common.sandbox_of("grok") == common.NO_SANDBOX


def test_claude_on_linux_and_macos_is_taken():
    for system in ("linux", "darwin"):
        found = common.refuse_sandbox("claude", {}, system=system)
        assert found.minimum == "2.1.323"


@pytest.mark.parametrize(("harness", "words"), [
    ("codex", "leave reads open"), ("pi", "no command sandbox"),
    ("opencode", "no command sandbox"), ("grok", "no command sandbox")])
def test_every_other_harness_is_refused_naming_it(harness, words):
    with pytest.raises(common.SandboxRefused) as exc:
        common.refuse_sandbox(harness, {}, system="linux")
    assert harness in exc.value.problem and words in exc.value.problem


def test_windows_is_refused():
    with pytest.raises(common.SandboxRefused) as exc:
        common.refuse_sandbox("claude", {}, system="win32")
    assert "Linux and macOS" in exc.value.problem


def test_the_operators_own_shell_prefix_is_refused():
    with pytest.raises(common.SandboxRefused) as exc:
        common.refuse_sandbox("claude", {"CLAUDE_CODE_SHELL_PREFIX": "/usr/bin/wrap"},
                              system="linux")
    assert "CLAUDE_CODE_SHELL_PREFIX" in exc.value.problem
    assert common.refuse_sandbox("claude", {"CLAUDE_CODE_SHELL_PREFIX": " "},
                                 system="linux").mechanism


# -- the seat --------------------------------------------------------------------------

def _api(tmp_path, **more):
    found = SimpleNamespace(env={"MOXI_MEMORY_SNAPSHOT": str(tmp_path / "run")},
                            seat_dir=str(tmp_path / "run" / "work"),
                            run_dir=str(tmp_path / "run"), name="s1",
                            caller_run_dir=None, notes={})

    class Refused(Exception):
        pass

    return SimpleNamespace(SNAPSHOT_ENV="MOXI_MEMORY_SNAPSHOT",
                           SNAPSHOT_SANDBOXED_ENV="MOXI_MEMORY_SNAPSHOT_SANDBOXED",
                           SnapshotRefused=Refused,
                           snapshot_plan=lambda *a, **k: found, **more)


def test_the_row_without_a_snapshot_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(memory_seat, "memory_api", lambda: _api(tmp_path))
    with pytest.raises(memory_seat.SeatRefused) as exc:
        memory_seat.plan({"cwd": str(tmp_path), "memory_snapshot_sandboxed": True},
                         request_id="r1", env={}, links=frozenset(), harness="claude")
    assert exc.value.row == "memory_snapshot_sandboxed"
    assert "names no snapshot" in exc.value.problem


def test_a_sandboxed_seat_is_stamped_and_a_caller_sandboxed_seat_passes_it_on(
        monkeypatch, tmp_path):
    monkeypatch.setattr(memory_seat, "memory_api", lambda: _api(tmp_path))
    seat = memory_seat.plan({"cwd": str(tmp_path), "memory_snapshot": "s1",
                             "memory_snapshot_sandboxed": True},
                            request_id="r1", env={}, links=frozenset(), harness="claude")
    assert seat.sandboxed and seat.stamps["MOXI_MEMORY_SNAPSHOT_SANDBOXED"] == "1"
    assert seat.stamps["DISABLE_UPDATES"] == "1"
    plain = memory_seat.plan({"cwd": str(tmp_path), "memory_snapshot": "s1"},
                             request_id="r2", env={}, links=frozenset(), harness="claude")
    assert not plain.sandboxed and "MOXI_MEMORY_SNAPSHOT_SANDBOXED" not in plain.stamps
    assert "DISABLE_UPDATES" not in plain.stamps
    inside = memory_seat.plan({"cwd": str(tmp_path)}, request_id="r3",
                              env={"MOXI_MEMORY_SNAPSHOT": str(tmp_path / "run"),
                                   "MOXI_MEMORY_SNAPSHOT_SANDBOXED": "1"},
                              links=frozenset(), harness="claude")
    assert inside.sandboxed


def test_a_sandboxed_seat_asks_memory_for_a_sandboxed_run(monkeypatch, tmp_path):
    asked = []

    def make_snapshot_run(name, **kwargs):
        asked.append(kwargs.get("sandboxed"))
        return SimpleNamespace(lock_path=str(tmp_path / "lock"), run_dir=tmp_path / "run")

    monkeypatch.setattr(memory_seat, "memory_api",
                        lambda: _api(tmp_path, make_snapshot_run=make_snapshot_run))
    for sandboxed in (True, False):
        seat = memory_seat.Seat(name="s1", snapshot="s1", work_dir=str(tmp_path),
                                seat_dir=str(tmp_path), run_dir=str(tmp_path / "run"),
                                sandboxed=sandboxed)
        memory_seat.make_run(seat, request_id="r1", env={})
    assert asked == [True, None]


# -- the settings written ---------------------------------------------------------------

def test_the_settings_turn_the_sandbox_on_fail_closed_with_the_four_lists(rules, tmp_path):
    real = tmp_path / "real-seat"
    (real / ".claude").mkdir(parents=True)
    linked = tmp_path / "linked-seat"
    linked.symlink_to(real)
    block = cs.sandbox_settings(rules, settings_dirs=[str(linked / ".claude")])["sandbox"]
    assert (block["enabled"], block["failIfUnavailable"],
            block["allowUnsandboxedCommands"]) == (True, True, False)
    fs = block["filesystem"]
    assert fs["denyRead"] == list(rules.hidden) and rules.canary in fs["denyRead"]
    assert fs["allowRead"] == [*rules.read_only, *rules.read_write]
    assert fs["allowWrite"] == list(rules.read_write)
    assert fs["denyWrite"] == [*rules.read_only, *rules.transcripts, *rules.settings_dirs,
                               str(linked / ".claude"), str(real / ".claude")]


def test_the_block_is_laid_over_the_launchs_own_settings():
    base = {"model": "x", "sandbox": {"enabled": False, "filesystem": {
        "denyRead": ["/a"], "allowWrite": ["/w"]}, "autoAllowBashIfSandboxed": True}}
    ours = {"sandbox": {"enabled": True, "filesystem": {"denyRead": ["/b", "/a"]}}}
    assert cs.merged(base, ours) == {"model": "x", "sandbox": {
        "enabled": True, "autoAllowBashIfSandboxed": True,
        "filesystem": {"denyRead": ["/a", "/b"], "allowWrite": ["/w"]}}}
    assert cs.merged(None, ours) == ours


# -- what would widen the reach ---------------------------------------------------------

@pytest.mark.parametrize(("sandbox", "key"), [
    ({"enabled": False}, "sandbox.enabled"),
    ({"failIfUnavailable": False}, "sandbox.failIfUnavailable"),
    ({"allowUnsandboxedCommands": True}, "sandbox.allowUnsandboxedCommands"),
    ({"excludedCommands": ["docker"]}, "sandbox.excludedCommands"),
    ({"enableWeakerNestedSandbox": True}, "sandbox.enableWeakerNestedSandbox"),
    ({"enableWeakerNetworkIsolation": True}, "sandbox.enableWeakerNetworkIsolation"),
    ({"allowNestedUserNamespaces": True}, "sandbox.allowNestedUserNamespaces"),
    ({"ignoreViolations": {"*": ["/x"]}}, "sandbox.ignoreViolations"),
    ({"bwrapPath": "/opt/bwrap"}, "sandbox.bwrapPath"),
    ({"allowAppleEvents": True}, "sandbox.allowAppleEvents"),
    ({"aKeyFromALaterVersion": 1}, "sandbox.aKeyFromALaterVersion"),
    ({"filesystem": {"disabled": True}}, "sandbox.filesystem.disabled"),
    ({"filesystem": {"allowManagedReadPathsOnly": True}},
     "sandbox.filesystem.allowManagedReadPathsOnly"),
    ({"filesystem": {"ask": ["/x"]}}, "sandbox.filesystem.ask"),
    ({"credentials": {"preset": "none"}}, "sandbox.credentials.preset"),
    ({"credentials": {"files": [{"path": "~/.pgpass", "mode": "allow"}]}},
     "sandbox.credentials.files"),
    ({"network": {"allowUnixSockets": ["/var/run/docker.sock"]}},
     "sandbox.network.allowUnixSockets"),
    ({"network": {"allowAllUnixSockets": True}}, "sandbox.network.allowAllUnixSockets"),
    ("on", "sandbox is not an object"),
])
def test_each_widening_key_is_refused_naming_the_file_and_the_key(rules, sandbox, key):
    found = refused(rules, sandbox)
    assert len(found) == 1
    assert found[0].startswith("project settings /p/.claude/settings.json: ")
    assert key in found[0]


@pytest.mark.parametrize("value", ["/usr/bin/wrap", ["x"]])
def test_a_sources_env_that_sets_the_shell_prefix_is_refused(rules, value):
    [found] = refused(rules, env={"CLAUDE_CODE_SHELL_PREFIX": value})
    assert found.startswith("project settings /p/.claude/settings.json: ")
    assert "env.CLAUDE_CODE_SHELL_PREFIX" in found


def test_a_sources_env_without_the_shell_prefix_is_taken(rules):
    assert refused(rules, env={"CLAUDE_CODE_SHELL_PREFIX": " ", "FOO": "1"}) == []
    assert refused(rules, env="not an object") == []


def test_an_open_entry_at_under_or_above_a_hidden_entry_is_refused(rules, tmp_path):
    data = rules.hidden[0]
    for entry in (data, data + "/snapshots/**", str(tmp_path), "~/memory-data", "//" + data,
                  str(tmp_path) + "/*/x"):
        for key in ("allowRead", "allowWrite"):
            found = refused(rules, {"filesystem": {key: [entry]}}, home=str(tmp_path))
            assert found and f"sandbox.filesystem.{key} entry" in found[0], entry


def test_a_relative_open_entry_starts_from_the_sources_own_root(rules):
    # The source's root is the run folder's parent, so `./r1` names the run, in the hidden
    # memory data folder.
    assert refused(rules, {"filesystem": {"allowWrite": ["./r1"]}})
    assert refused(rules, {"filesystem": {"allowWrite": ["r1/state"]}})


def test_what_narrows_the_reach_or_leaves_it_alone_is_taken(rules, tmp_path):
    away = tmp_path / "elsewhere"
    assert refused(rules, {
        "enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
        "autoAllowBashIfSandboxed": True, "excludedCommands": [],
        "filesystem": {"denyRead": [str(tmp_path)], "denyWrite": ["/"],
                       "allowRead": [str(away)], "allowWrite": [str(away / "w"), "/tmp/b",
                                                     elsewhere(tmp_path)]},
        "credentials": {"files": [{"path": "~/.pgpass", "mode": "deny"}],
                        "envVars": [{"name": "TOKEN", "mode": "mask"}]},
        "network": {"allowedDomains": ["example.com"], "allowLocalBinding": True},
    }) == []
    assert refused(rules) == []


def test_an_edit_rule_or_an_added_dir_reaching_a_hidden_entry_is_refused(rules, tmp_path):
    data = rules.hidden[0]
    assert refused(rules, permissions={"allow": [f"Edit(/{data}/**)"]})
    assert refused(rules, permissions={"allow": [f"Edit({data})"]})
    assert refused(rules, permissions={"allow": ["Edit(~/memory-data/x)"]},
                   home=str(tmp_path))
    assert refused(rules, permissions={"allow": ["Edit(/r1/state)"]})
    assert refused(rules, permissions={"additionalDirectories": [str(tmp_path)]})
    assert refused(rules, add_dirs=[data + "/snapshots"])
    assert refused(rules, permissions={"allow": ["Edit", "Bash(ls)", "Edit(//tmp/x)"],
                                       "additionalDirectories": ["/tmp/other"]},
                   add_dirs=["/tmp/third", elsewhere(tmp_path)]) == []
    assert refused(rules, permissions={"allow": [f"Edit(//{data})"]})


def test_by_windows_rules_a_drive_after_the_slashes_is_kept_and_drives_dont_meet(
        monkeypatch):
    # Windows' own path rules on every system; on Windows they are the module's own.
    monkeypatch.setattr(cs, "os", SimpleNamespace(path=ntpath, pardir=ntpath.pardir,
                                                  sep=ntpath.sep))
    assert cs._resolve("//C:\\x\\memory-data", root="/", home="/h") == "C:\\x\\memory-data"
    assert cs._resolve("/C:\\x", root="/", home="/h") == "C:\\x"
    assert not cs._within("D:\\b", "C:\\x") and not cs._within("C:\\x", "D:\\b")
    assert cs._within("C:\\x\\y", "C:\\x") and not cs._within("C:\\y", "C:\\x")


# -- every source read ------------------------------------------------------------------

def test_the_managed_sources_are_named_for_each_system():
    assert cs.managed_paths("linux") == [Path("/etc/claude-code/managed-settings.json"),
                                         Path("/etc/claude-code/managed-settings.d")]
    mac = cs.managed_paths("darwin", user="you")
    assert Path("/Library/Application Support/ClaudeCode/managed-settings.json") in mac
    assert Path("/Library/Application Support/ClaudeCode/managed-settings.d") in mac
    assert Path("/Library/Managed Preferences/com.anthropic.claudecode.plist") in mac
    assert Path("/Library/Managed Preferences/you/com.anthropic.claudecode.plist") in mac
    managed_dir = Path("C:\\Program Files\\ClaudeCode")
    assert cs.managed_paths("win32") == [managed_dir / "managed-settings.json",
                                         managed_dir / "managed-settings.d"]


def _write(path: Path, content) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    return path


def test_every_source_claude_code_loads_is_read(tmp_path, rules):
    managed = tmp_path / "managed"
    _write(managed / "managed-settings.json", {"sandbox": {"bwrapPath": "/b"}})
    _write(managed / "managed-settings.d" / "10-team.json", {"sandbox": {"ignoreViolations": {"*": ["/x"]}}})
    _write(managed / "managed-settings.d" / "notes.txt", "not read")
    home = tmp_path / "harness-home"
    _write(home / "settings.json", {"sandbox": {"excludedCommands": ["docker"]}})
    _write(home / "remote-settings.json", {"sandbox": {"filesystem": {"disabled": True}}})
    clone_root = Path(rules.settings_dirs[0]).parent
    seat_dir = clone_root / "sub"
    _write(clone_root / ".claude" / "settings.local.json",
           {"sandbox": {"allowUnsandboxedCommands": True}})
    _write(seat_dir / ".claude" / "settings.json", {"sandbox": {"enabled": False}})
    sources = cs.read_sources(
        seat_dir=str(seat_dir), settings_dirs=rules.settings_dirs, home_dir=str(home),
        given={"sandbox": {"allowNestedUserNamespaces": True}},
        managed=[managed / "managed-settings.json", managed / "managed-settings.d"])
    found = cs.refusals(sources, rules, home=str(tmp_path), seat_dir=str(seat_dir))
    want = [("managed settings", "managed-settings.json", "bwrapPath"),
            ("managed settings", "10-team.json", "ignoreViolations"),
            ("server-managed cache", "remote-settings.json", "filesystem.disabled"),
            ("user settings", "settings.json", "excludedCommands"),
            ("project settings", "settings.local.json", "allowUnsandboxedCommands"),
            ("project settings", os.path.join("sub", ".claude", "settings.json"),
             "sandbox.enabled"),
            ("the launch's settings value", "--settings", "allowNestedUserNamespaces")]
    assert len(found) == len(want)
    for line, (label, path, key) in zip(found, want, strict=True):
        assert line.startswith(label) and path in line.split(": ")[0] and key in line


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="file modes don't refuse a read on Windows or to root")
def test_a_source_that_is_there_and_cant_be_read_is_refused(tmp_path, rules):
    managed = _write(tmp_path / "managed-settings.json", "{}")
    managed.chmod(0)
    managed_dir = tmp_path / "managed-settings.d"
    managed_dir.mkdir()
    managed_dir.chmod(0)
    broken = _write(tmp_path / "home" / "settings.json", "{not json")
    try:
        sources = cs.read_sources(seat_dir=str(tmp_path / "seat"), settings_dirs=(),
                                  home_dir=str(broken.parent), managed=[managed, managed_dir])
        found = cs.refusals(sources, rules, home=str(tmp_path), seat_dir=str(tmp_path))
    finally:
        managed.chmod(0o600)
        managed_dir.chmod(0o700)
    assert len(found) == 3
    assert "can't be read" in found[0] and "can't be read" in found[1]
    assert "isn't JSON" in found[2]
    assert all("can't be checked" in line for line in found)


def test_sources_that_arent_there_are_left_out(tmp_path):
    assert cs.read_sources(seat_dir=str(tmp_path), settings_dirs=(), home_dir=str(tmp_path),
                           managed=[tmp_path / "managed-settings.json",
                                    tmp_path / "managed-settings.d",
                                    tmp_path / "com.anthropic.claudecode.plist"]) == []
