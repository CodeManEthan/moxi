"""`moxi comms doctor`: read-only, every fact in one place.

It prints the device and comms' five directories under Moxi's roots, the config file,
the backend and where it came from, the secrets chain, the
adapter binaries on PATH with their versions, and whether the daemon answers. It writes
nothing and exits 0 unless the daemon is configured and down.
"""

from __future__ import annotations

import io
import os
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import console_script

from moxi import exit as moxi_exit
from moxi_comms import checks, cli, config, paths

#: A reason turns' `codex_host_refusal` might give: the wrapper and the doctor repeat it
#: and decide nothing about the system themselves.
STAND_IN_REFUSAL = "the app-server's socket path is too long here"


def doctor(env=None, socket_path=None):
    """One doctor run with this test's environment (the rig's tmp roots) under `env`."""
    out = io.StringIO()
    ctx = cli.Context(record=object(), env=dict(os.environ, **(env or {})),
                      socket_path=socket_path, out=out, db_path=Path("/nonexistent/db"))
    code = cli.main(["doctor"], ctx=ctx)
    return code, out.getvalue()


def rows(out: str) -> dict:
    found = {}
    for line in out.splitlines():
        if line[:1] != " " and "  " in line:
            label, _, value = line.partition("  ")
            found[label.strip()] = value.strip()
        elif line.startswith("  ") and not line.startswith("            "):
            label, _, value = line.strip().partition("  ")
            found[label.strip()] = value.strip()
    return found


def tree(root: Path) -> list:
    return sorted((str(p.relative_to(root)), p.stat().st_mtime_ns)
                  for p in root.rglob("*")) if root.exists() else []


def test_a_box_with_its_daemon_up(rig):
    code, out = rig.cli(["doctor"])
    assert code == 0, out
    r = rows(out)
    assert r["device"] == "testbox"
    home = Path(os.environ["MOXI_COMMS_HOME"])
    assert r["DATA"] == str(home / "data" / "comms") == str(paths.data_dir())
    assert r["STATE"] == str(home / "state" / "comms")
    assert r["CACHE"] == str(home / "cache" / "comms")
    assert r["CONFIG"] == str(home / "config" / "comms") == str(paths.config_dir())
    assert r["RUNTIME"] == str(paths.runtime_dir())
    assert r["backend"] == "local (the default)"
    skipped = ("keychain (skipped: this comms home is not the account's default: "
               f"{paths.state_dir()}), store (the default)")
    assert r["credentials"] == f"env, {skipped}"
    assert r["daemon"].startswith("answers at ")
    assert set(r) == {"device", "DATA", "STATE", "CACHE", "CONFIG", "RUNTIME", "config",
                      "backend", "credentials", "queue owner", "directors", "cache",
                      "claude", "codex", "opencode", "daemon", "waiting"}, out


def test_adapter_binaries_and_their_versions(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = console_script(bin_dir, "claude", "print('9.9.9 (Claude Code)')\n")
    _, out = doctor(env={"PATH": str(bin_dir)})
    r = rows(out)
    assert os.path.normcase(r["claude"]) == os.path.normcase(f"{fake}, 9.9.9 (Claude Code)")
    assert r["codex"] == "not on PATH"


def test_it_writes_nothing_and_a_down_daemon_with_no_config_is_exit_0(tmp_path):
    home = Path(os.environ["MOXI_COMMS_HOME"])
    runtime = paths.runtime_dir()
    before, before_rt = tree(tmp_path), tree(runtime)
    code, out = doctor(env={"PATH": ""})
    assert code == 0, out
    assert rows(out)["daemon"].startswith("not answering at ")
    assert rows(out)["config"].startswith("none (")
    assert tree(tmp_path) == before and tree(runtime) == before_rt
    assert not home.exists()


def test_a_configured_box_whose_daemon_is_down_exits_offline(tmp_path):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text('backend = "local"\n')
    code, out = doctor(env={"PATH": ""})
    assert code == moxi_exit.TEMPFAIL
    assert rows(out)["config"] == str(path)
    assert rows(out)["backend"] == "local (the config file)"
    code, _ = doctor(env={"PATH": "", "MOXI_COMMS_BACKEND": "local"})
    assert code == moxi_exit.TEMPFAIL
    path.unlink()
    code, _ = doctor(env={"PATH": "", "MOXI_COMMS_BACKEND": "mock"})
    assert code == moxi_exit.TEMPFAIL                         # the env var configures it too


def test_a_bad_config_is_reported_not_raised(tmp_path):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("[credentials]\nchain = [\"vault\"]\n")
    code, out = doctor(env={"PATH": ""})
    assert rows(out)["config"].startswith("ERROR: ")
    assert code == 0                    # nothing configured it as far as doctor could read


def test_a_real_doctor_process_runs_as_moxi_comms(tmp_path):
    """A real process: the usage line names `moxi comms`, and doctor writes nothing."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "CLAUDE"))}
    env.update(HOME=str(tmp_path / "u"), PATH=os.path.dirname(sys.executable))
    proc = subprocess.run([sys.executable, "-m", "moxi_comms.cli", "doctor"], env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert rows(proc.stdout)["device"] == "testbox"
    usage = subprocess.run([sys.executable, "-m", "moxi_comms.cli", "--help"], env=env,
                           capture_output=True, text=True, timeout=60)
    assert usage.stdout.startswith("usage: moxi comms ")
    assert not (tmp_path / "u").exists()


@pytest.fixture
def no_device(tmp_path, monkeypatch):
    """No device variable, and the core's roots under a tmp `MOXI_HOME`; returns the
    core's state root."""
    monkeypatch.delenv("MOXI_COMMS_DEVICE")
    monkeypatch.delenv("MOXI_DEVICE", raising=False)
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "moxi"))
    return tmp_path / "moxi" / "state"


def test_with_no_device_id_yet_it_says_so_and_writes_none(no_device):
    code, out = doctor(env={"PATH": ""})
    assert code == 0, out
    assert rows(out)["device"].startswith("none set yet (")
    assert not no_device.exists()


def test_it_shows_a_device_id_that_exists(no_device):
    (no_device / "moxi").mkdir(parents=True)
    (no_device / "moxi" / "device-id").write_text("0123abcd\n")
    _, out = doctor(env={"PATH": ""})
    assert rows(out)["device"] == "0123abcd"


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="POSIX modes, which root ignores")
@pytest.mark.parametrize("mode", [stat.S_IRUSR | stat.S_IXUSR, 0])
def test_a_state_root_it_cannot_write_or_read_is_a_row(no_device, mode):
    (no_device / "moxi").mkdir(parents=True)
    no_device.chmod(mode)
    try:
        code, out = doctor(env={"PATH": ""})
    finally:
        no_device.chmod(stat.S_IRWXU)
    assert code == 0, out
    device = rows(out)["device"]
    assert device.startswith("none set yet (" if mode else "ERROR: "), device
    assert sorted(p.name for p in no_device.iterdir()) == ["moxi"]
    assert list((no_device / "moxi").iterdir()) == []


def _deny(path: Path, rights: str) -> None:
    """Deny this user `rights` on `path` and what it holds (icacls), or with `rights`
    empty take the denial off again."""
    import csv

    whoami = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True,
                            text=True, check=True).stdout
    sid = next(csv.reader(io.StringIO(whoami)))[1]
    argv = (["/deny", f"*{sid}:(OI)(CI)({rights})"] if rights else ["/remove:d", f"*{sid}"])
    subprocess.run(["icacls", str(path), *argv], check=True, capture_output=True)


@pytest.mark.skipif(sys.platform != "win32",
                    reason="a denial in the access list (icacls) is Windows's; Linux and "
                           "macOS take the mode away in the test above")
@pytest.mark.parametrize(("rights", "has_id"), [("WD,AD", False), ("RD", True)])
def test_on_windows_a_state_root_it_cannot_write_or_read_is_a_row(no_device, rights,
                                                                   has_id):
    """The twin of the mode test. Write denied (no new file or folder): the row says no
    id yet and nothing is written. Read denied: the row is an error. Windows lets every
    user pass through a folder it can't list, so an id that isn't there reads as missing
    either way; the read case has an id to be refused."""
    (no_device / "moxi").mkdir(parents=True)
    if has_id:
        (no_device / "moxi" / "device-id").write_text("0123abcd\n")
    _deny(no_device, rights)
    try:
        code, out = doctor(env={"PATH": ""})
    finally:
        _deny(no_device, "")
    assert code == 0, out
    device = rows(out)["device"]
    assert device.startswith("ERROR: " if has_id else "none set yet ("), device
    assert sorted(p.name for p in no_device.iterdir()) == ["moxi"]
    assert sorted(p.name for p in (no_device / "moxi").iterdir()) == (
        ["device-id"] if has_id else [])


# --------------------------------------------------------------------------- send-only tokens

def test_locked_keyring_is_one_doctor_warning_across_reserved_and_scoped(profile,
                                                                       monkeypatch):
    from types import SimpleNamespace

    from test_secrets import LockedKeychain

    from moxi_comms import reserved, secrets

    declared = {"comms": ["ticker", "notices", "operator"]}
    words = {"comms": {"digest": "a digest"}}
    store = secrets.build(["store"], env={}, store=profile / "tokens")
    reserved.register("program", chain=store)
    reserved.reconcile(declared=declared, words=words, chain=store)
    locked = secrets.build(["keychain", "store"], env={}, store=profile / "tokens",
                           keychain=LockedKeychain())
    monkeypatch.setattr(secrets, "sys", SimpleNamespace(platform="linux"))
    rows = reserved.doctor_rows(declared=declared, words=words, chain=locked)
    row, = [each for each in rows if each.name == "keyring"]
    assert row.state == "warn"
    assert row.detail == "The keyring is locked."
    assert "unlock the desktop keyring" in row.fix and "renew" not in row.fix
    conflict, = [each for each in rows if each.name != "keyring"]
    assert "operator isn't reserved" in conflict.detail
    assert conflict.problem == "A module asked to reserve a name that Comms keeps"
    assert conflict.fix_command == "moxi doctor"


def test_a_programs_name_whose_token_this_process_cant_read_says_renew_where_it_sends(
        profile):
    from moxi_comms import reserved, secrets
    from moxi_comms.tokens import TokenStore

    store = TokenStore(profile / "tokens")
    reserved.register("ticker", chain=secrets.build(["store"], env={}, store=store))
    assert reserved.token_rows(chain=secrets.build(["store"], env={}, store=store)) == []
    (row,) = reserved.token_rows(chain=secrets.build(["env"], env={}))
    assert row.state == "warn"
    assert "a program registered it, and sends under it from its own" in row.detail
    assert row.problem == "This process cannot find the token for a program's send-only name"
    assert row.fix_words == (
        "If the program cannot read its token either, run moxi comms send-only renew ticker "
        "from the program's environment"
    )
    assert row.fix_command is None


def test_a_stale_copy_of_a_programs_token_is_named_by_the_step_that_holds_it(profile):
    """Renewing from the shell the doctor runs in would take the token from the program;
    removing the stale copy is the cure."""
    from test_secrets import FakeKeychain

    from moxi_comms import reserved, secrets
    from moxi_comms.tokens import TokenStore

    store, keychain = TokenStore(profile / "tokens"), FakeKeychain()
    reserved.register("ticker", chain=secrets.build(["store"], env={}, store=store))
    keychain.set_password(secrets.KEYCHAIN_SERVICE, "send-only:comms/send-only/ticker",
                          "an-old-token")
    (row,) = reserved.token_rows(chain=secrets.build(
        ["keychain", "store"], env={}, store=store, keychain=keychain))
    assert row.detail.startswith("the keychain (service moxi-comms, user "
                                 "send-only:comms/send-only/ticker) holds a stale token "
                                 "for ticker")
    assert row.problem == "This process reads a stale token for a program's send-only name first"
    assert row.fix_words == (
        "Remove the stale copy from the location shown, and renew ticker only where it sends from"
    )
    assert row.fix_command is None


def test_the_daemon_records_why_it_could_not_open_the_store(monkeypatch):
    from test_send_as import doctor_records

    from moxi_comms import daemon, record, store

    def refuse(*args, **kwargs):
        raise store.StoreRefused(store.path(), "the files cannot be moved")

    monkeypatch.setattr(record, "open_record", refuse)
    with pytest.raises(SystemExit, match="the files cannot be moved"):
        daemon.main([])
    entry = doctor_records()[daemon.STORE_RECORD]
    assert entry["text"].startswith("the daemon didn't start: ")
    assert entry["problem"] == "The Comms delivery daemon did not start because it could not open its store"
    assert entry["fix_command"] == ["moxi", "comms", "migrate", "--dry-run"]
    assert entry["fix"] == (
        "Check what the store upgrade would do. Run: moxi comms migrate --dry-run"
    )


def test_the_policy_directors_and_a_warning_for_each_not_provisioned(tmp_path):
    from conftest import write_config
    from moxi_comms.mock_record import MockRecord
    from moxi_comms.provision import provision

    write_config(None, '[policy]\ndirectors = ["fleet-lead", "ops@acme"]\n')
    code, out = doctor(socket_path=tmp_path / "none.sock")
    assert rows(out)["directors"] == ("policy: fleet-lead (not provisioned), "
                                      "ops@acme (not provisioned)")
    assert ("warning: fleet-lead is not provisioned, so it directs nobody; provision it "
            "with `moxi-comms-provision --standing fleet-lead`, or check the spelling") in out
    provision(MockRecord(), paths.comms_db(), standing=[("fleet-lead", "global")])
    code, out = doctor(socket_path=tmp_path / "none.sock")
    assert rows(out)["directors"] == "policy: fleet-lead, ops@acme (not provisioned)"
    assert "warning: fleet-lead" not in out and "warning: ops@acme is not" in out


def test_an_empty_policy_says_so(tmp_path):
    from conftest import write_config

    write_config(None, "[policy]\ndirectors = []\n")
    _code, out = doctor(socket_path=tmp_path / "none.sock")
    assert rows(out)["directors"] == "policy: none ([policy] directors is empty)"
    assert "warning:" not in out


def test_queue_owner_doctor_rows_cover_empty_invalid_and_not_standing(tmp_path):
    from conftest import write_config

    empty = checks.queue_owner_rows()[0]
    assert empty.state == "off" and "policy.queue_owner is empty" in empty.detail

    write_config(None, '[policy]\nqueue_owner = "bad name"\n')
    invalid = checks.queue_owner_rows()[0]
    assert invalid.state == "fail" and "setting is invalid" in invalid.detail
    assert invalid.problem == "Comms' queue owner setting is invalid"
    assert invalid.fix == ("write one name or name@scope (letters, digits, "
                           "dots, dashes and underscores), or leave it empty")
    assert invalid.fix_words == f"For policy.queue_owner, {invalid.fix}"
    assert invalid.fix_command is None

    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')
    missing = checks.queue_owner_rows()[0]
    assert missing.state == "warn" and "not a standing identity" in missing.detail
    assert missing.problem == ("The queue owner is not a standing identity, so "
                               "anyone could take the name")
    assert missing.fix_words == "Make queue-lead a standing identity"
    assert missing.fix_command == "moxi-comms-provision --standing queue-lead"


def test_queue_owner_row_reports_a_config_fault_in_another_setting():
    from conftest import write_config

    write_config(None, '[mcp]\nport = "abc"\n')
    (row,) = checks.queue_owner_rows()
    assert row.name == "queue owner" and row.state == "fail"
    assert "mcp.port" in row.detail
    assert row.problem == "Comms could not load its configuration"
    assert row.fix == "set it to an int"
    assert row.fix_words == "For mcp.port, set it to an int"
    assert row.fix_command is None
    assert checks.ring_account_rows() == []


def test_the_ring_account_row_names_an_account_the_core_does_not_list(tmp_path):
    from conftest import write_config
    from moxi.config import set_value

    assert checks.ring_account_rows() == []
    set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(tmp_path / "m")}],
        by="test")
    write_config(None, '[connector]\naccount = "gone"\n')
    (row,) = checks.ring_account_rows()
    assert row.state == "fail" and "names no listed Claude account" in row.detail
    assert row.problem == ("The Claude account named for rings is not one the core "
                           "lists, so no ring runs")
    assert row.fix_words == ("Use moxi config set comms connector.account with a "
                             "Claude account's id from moxi config moxi, or set it "
                             "empty for the default")
    assert row.fix_command is None
    write_config(None, '[connector]\naccount = "main"\n')
    (row,) = checks.ring_account_rows()
    assert (row.state, row.detail) == ("ok", "main, a listed Claude account")
    assert [found.name for found in checks.doctor_rows()].count("ring account") == 1


def test_the_ring_account_row_reports_an_unreadable_accounts_list(monkeypatch):
    from conftest import write_config
    from moxi import accounts

    def unreadable(harness, env):
        raise OSError("cannot read accounts")

    monkeypatch.setattr(accounts, "listed", unreadable)
    write_config(None, '[connector]\naccount = "main"\n')
    (row,) = checks.ring_account_rows()
    assert row.name == "ring account" and row.state == "fail"
    assert "the core's accounts list can't be read" in row.detail
    assert row.problem == "Comms could not read Moxi's Claude accounts, so no ring runs"
    assert row.fix_words == "Use the error in the details to fix Moxi's accounts settings"
    assert row.fix_command is None


def test_queue_owner_doctor_accepts_a_standing_identity(tmp_path):
    from conftest import write_config
    from moxi_comms.mock_record import MockRecord
    from moxi_comms.provision import provision

    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')
    provision(MockRecord(), paths.comms_db(), standing=[("queue-lead", "global")])
    found = checks.queue_owner_rows()[0]
    assert found.state == "ok" and found.detail == "queue-lead, a standing identity"

    _code, out = doctor(socket_path=tmp_path / "none.sock")
    assert rows(out)["queue owner"] == "queue-lead, a standing identity"


def test_the_announcement_gives_the_short_line_and_the_daemons_words():
    from moxi import modules, units

    from moxi_comms import module as announcement

    assert announcement.SHORT_SUMMARY == "messages between agent sessions"
    assert announcement.ANNOUNCES == 6
    daemon = announcement.DAEMONS["daemon"]
    assert daemon["title"] == "Comms delivery daemon"
    assert daemon["purpose"] == ("Delivers messages between agent sessions and "
                                 "serves Comms' tools to live sessions.")
    assert daemon["needed_by"] == ("Messages between sessions wait and sessions "
                                   "lose Comms' tools until it runs again.")
    assert modules.words_schema_problem("DAEMONS['daemon']", "daemon", daemon, 6) is None
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in daemon.items() if k not in ("title", "purpose", "needed_by")}
    assert units.digest(daemon) == units.digest(bare)


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
def test_the_codex_row_prints_both_windows_sandbox_notes_only_on_windows(
        tmp_path, monkeypatch, platform):
    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform=platform))
    _, out = doctor(env={"PATH": str(tmp_path)})
    for note in cli.CODEX_WINDOWS_SANDBOX:
        assert (note in out) is (platform == "win32")


def test_the_codex_row_repeats_turns_host_refusal(tmp_path, monkeypatch):
    import moxi_turns

    seen = {}

    def host_refusal(env=None):
        seen["env"] = env
        return STAND_IN_REFUSAL

    monkeypatch.setattr(moxi_turns, "codex_host_refusal", host_refusal, raising=False)
    _, out = doctor(env={"PATH": str(tmp_path), "STAMPED_FOR_TEST": "yes"})
    lines = out.splitlines()
    codex_row = next(i for i, line in enumerate(lines) if line.startswith("codex"))
    assert lines[codex_row + 1].strip() == (
        f"moxi comms codex is refused here, as turns' Codex host can't start: "
        f"{STAND_IN_REFUSAL}")
    assert seen["env"]["STAMPED_FOR_TEST"] == "yes"


def test_the_codex_row_says_nothing_of_a_refusal_where_turns_gives_none(
        tmp_path, monkeypatch):
    """Where turns' host can start, on Windows as on Linux and macOS, the doctor has no
    refusal line for the wrapper. The sandbox notes appear only on Windows."""
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "codex_host_refusal", lambda env=None: None,
                        raising=False)
    _, out = doctor(env={"PATH": str(tmp_path)})
    assert "moxi comms codex is refused here" not in out
    lines = out.splitlines()
    codex_row = next(i for i, line in enumerate(lines) if line.startswith("codex"))
    notes = tuple(line.strip() for line in lines[codex_row + 1:codex_row + 3])
    if sys.platform == "win32":
        assert notes == cli.CODEX_WINDOWS_SANDBOX
    else:
        assert all(note not in out for note in cli.CODEX_WINDOWS_SANDBOX)


def test_the_codex_row_beside_an_older_turns_keeps_its_current_lines(
        tmp_path, monkeypatch):
    import moxi_turns

    monkeypatch.delitem(moxi_turns._WHERE, "codex_host_refusal", raising=False)  # noqa: SLF001 -- turns loads its names from this table
    monkeypatch.delattr(moxi_turns, "codex_host_refusal", raising=False)
    assert not hasattr(moxi_turns, "codex_host_refusal")
    _, out = doctor(env={"PATH": str(tmp_path)})
    assert "moxi comms codex is refused here" not in out


def test_a_binarys_version_is_read_with_a_copy_of_this_env(monkeypatch):
    seen: dict = {}

    def run(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout="tool 1.2.3\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert cli._binary_version("tool") == "tool 1.2.3"
    assert seen["env"] == dict(os.environ) and seen["env"] is not os.environ
