"""The doctor's rows against the fake `tailscale`: every row in each state it can take, the
Tailscale rows off while no Tailscale target is recorded, a bad declaration and a record of
another format as `fail` rows, and the deadline rule with short waits."""

from __future__ import annotations

import json
import shutil
import socket
import sys
import time
import types

import pytest
from moxi import proc
from moxi.terminal import pasted_line
from moxi_dev.testing import timed_slack

from fake_tailscale import HOST, FakeTailscale, status
from moxi_tunnel import acts, doctor, record
from moxi_tunnel import tailscale as ts_
from moxi_tunnel.doctor import TAILSCALE_ROWS


def by_name(rows) -> dict:
    return {r.name: r for r in rows}


def states(rows) -> dict[str, str]:
    return {r.name: r.state for r in rows}


def said(row) -> tuple:
    """A row's sentence, its whole words and its command, as the person reads them."""
    return row.problem, row.fix_words, row.fix_command


def line(*words: str) -> str:
    """The line a row holds for `words`, quoted for this system's shell."""
    return pasted_line(list(words))


def path_binary(fake: FakeTailscale) -> str:
    """Use the PATH lookup's spelling, which can take the suffix from PATHEXT."""
    binary = shutil.which("tailscale")
    assert binary is not None and fake.script.samefile(binary)
    return binary


#: What a row behind a read the deadline cut says: no remedy.
RAN_OUT = ("Not checked, as the doctor's time ran out before this check", None, None)
#: A path in a remedy keeps its space and backslash, whether part of a name or a separator.
ODD = "a dir\\b" if sys.platform != "win32" else "a dir"


def hung(binary: str) -> tuple:
    """What the row that owns a hung `tailscale` read says."""
    return ("Tailscale did not answer in time, so the doctor stopped asking it",
            "See whether Tailscale answers when asked by hand", line(binary, "status"))


def behind_hung(row: str) -> tuple:
    """What a row skipped behind the hung read row `row` owns says."""
    return ("Not checked, as Tailscale did not answer an earlier question",
            f"Try again once Tailscale answers, as the {row} row says", None)


#: Whether the operator row applies: only Linux keeps an operator for the serve config,
#: and elsewhere the row is off whatever the reads say.
OPERATOR = sys.platform.startswith("linux")
OPERATOR_ROW = "may change serve config"


def checked(names: tuple[str, ...]) -> tuple[str, ...]:
    """`names` without the operator row where it is off on this system."""
    return names if OPERATOR else tuple(n for n in names if n != OPERATOR_ROW)


#: The wait a test that hangs a read gives every read: 1 s, not the doctor's 2 s. The
#: reads that answer must answer inside it, and on Windows a stand-in's start alone takes
#: about 0.2 s.
HUNG_READ_S = 1.0


def quick(**kw):
    """One run with the doctor's own waits, which a read that answers never comes near.
    Only a test that hangs a read cuts the wait, with `read_wait=HUNG_READ_S`, so the
    hung read costs 1 s, not 2 s."""
    return doctor.rows(**kw)


@pytest.fixture
def listening():
    """A socket listening on a free loopback port; yields the port."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    yield sock.getsockname()[1]
    sock.close()


def test_with_nothing_recorded_the_tailscale_rows_are_off_and_tailscale_is_not_run(
        alpha, tailscale):
    got = by_name(quick())
    assert [got[n].state for n in TAILSCALE_ROWS] == ["off"] * len(TAILSCALE_ROWS)
    assert got["tailscale CLI"].detail == "no Tailscale target is recorded"
    assert tailscale.calls == []
    assert got["record"].state == "ok" and got["record"].detail == "nothing recorded yet"
    assert got["cloudflare"].state == "off"
    assert got["cloudflare in step"].state == "ok"


def test_a_recorded_tailscale_target_turns_its_rows_on(alpha, tailscale, yes, config_file,
                                                       listening):
    config_file("alpha", f"port = {listening}\n")
    acts.add("alpha/gateway", ask=yes)
    tailscale.edit(lambda s: s.update(calls=[]))
    rows = quick()
    got = by_name(rows)
    assert states(rows) == {
        "record": "ok", "tailscale CLI": "ok", "certificate renewal": "ok",
        "logged in": "ok", "HTTPS certificates": "ok",
        "Funnel allowed": "off", OPERATOR_ROW: "ok" if OPERATOR else "off",
        "shields up": "off",
        "alpha/gateway": "ok", "alpha/gateway answers": "ok", "cloudflare": "off",
        "cloudflare in step": "ok"}
    assert got["tailscale CLI"].detail.startswith("tailscale 1.104.1 at ")
    assert got["alpha/gateway"].detail == f"https://{HOST}:{listening}/ (tailscale) is " \
                                          "live as recorded"
    # Each read ran once, shared by every row and by the entry's comparison; the prefs
    # (`debug`) only where the operator row reads them.
    assert sorted(c[0] for c in tailscale.calls) == \
        ["debug"] * OPERATOR + ["serve", "status", "version"]


def test_a_target_that_does_not_answer_is_a_warning_naming_its_module(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    row = by_name(quick())["alpha/gateway answers"]
    assert row.state == "warn" and "alpha is not serving it" in row.detail
    assert said(row) == ("Nothing answers on the local port this address forwards to",
                         "See why alpha is not serving it", line("moxi", "doctor", "alpha"))
    assert row.fix == f"See why alpha is not serving it. Run: {line('moxi', 'doctor', 'alpha')}"


def test_a_public_target_checks_funnel_and_shields(alpha, tailscale, yes):
    acts.add("alpha/connector", ask=yes)
    got = by_name(quick())
    assert (got["Funnel allowed"].state, got["shields up"].state) == ("ok", "ok")
    assert "443, 8443, 10000" in got["Funnel allowed"].detail

    tailscale.edit(lambda s: s["prefs"].update(ShieldsUp=True))
    tailscale.edit(lambda s: s["status"]["Self"].update(CapMap={"https": None}))
    got = by_name(quick())
    assert got["shields up"].state == "fail"
    assert said(got["shields up"]) == (
        "Tailscale's shields are up, so Funnel can't take connections",
        "Lower the shields, which lets other devices on the tailnet, and Funnel, connect to "
        "this machine", line(path_binary(tailscale), "set", "--shields-up=false"))
    assert got["Funnel allowed"].state == "fail"
    assert said(got["Funnel allowed"]) == (
        "This machine may not use Funnel, which a recorded Funnel address needs",
        "Add the funnel node attribute for this machine to the tailnet policy file, at "
        f"{ts_.ADMIN_POLICY}, which lets the machine serve addresses anyone on the internet "
        "can reach", None)


@pytest.mark.parametrize("version, cli, renewal", [
    ("1.104.1", "ok", "ok"), ("1.102.5", "ok", "ok"), ("1.100.0", "ok", "warn"),
    ("1.50.2", "fail", "warn"), ("v-unknown", "fail", "warn")])
def test_the_version_floor_and_certificate_renewal(alpha, tailscale, yes, version, cli,
                                                   renewal):
    acts.add("alpha/gateway", ask=yes)
    tailscale.edit(lambda s: s.update(version=version))
    got = by_name(quick())
    assert (got["tailscale CLI"].state, got["certificate renewal"].state) == (cli, renewal)
    update = f"Update Tailscale, from {ts_.INSTALL}"
    if version == "v-unknown":
        assert said(got["tailscale CLI"]) == (
            "Tunnel can't tell which version of Tailscale this is", update, None)
        assert said(got["certificate renewal"]) == (
            "Tunnel can't tell whether this Tailscale renews its HTTPS certificates by "
            "itself", update, None)
        return
    if cli == "fail":
        assert said(got["tailscale CLI"]) == (
            "This Tailscale is too old for the serve and funnel commands tunnel runs",
            update, None)
    if renewal == "warn":
        assert said(got["certificate renewal"]) == (
            "This Tailscale does not renew its HTTPS certificates by itself, so an address "
            "can stop working", update, None)


def test_logged_out_and_no_https_are_failures_with_their_fixes(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    tailscale.edit(lambda s: s.update(status=status(
        BackendState="NeedsLogin", CertDomains=[],
        CurrentTailnet={"MagicDNSEnabled": False})))
    got = by_name(quick())
    assert got["logged in"].state == "fail"
    assert said(got["logged in"]) == (
        "Tailscale is not logged in and running, so tunnel can't serve through it",
        "Bring Tailscale up, which logs this machine in to your tailnet and connects it",
        line(path_binary(tailscale), "up"))
    assert got["HTTPS certificates"].state == "fail"
    assert "MagicDNS is off" in got["HTTPS certificates"].detail
    https = ("The tailnet gives this machine no HTTPS certificates, which tunnel's "
             "Tailscale addresses need",
             "Turn on MagicDNS and HTTPS certificates in the tailnet's admin console, at "
             f"{ts_.ADMIN_DNS}", None)
    assert said(got["HTTPS certificates"]) == https
    # MagicDNS on but no certificate domain: the same sentence holds.
    tailscale.edit(lambda s: s.update(status=status(CertDomains=[])))
    got = by_name(quick())
    assert got["HTTPS certificates"].detail == "the machine has no certificate domain"
    assert said(got["HTTPS certificates"]) == https


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux keeps an operator")
def test_another_operator_is_a_failure_and_no_operator_key_skips_the_row(alpha, tailscale,
                                                                          yes, monkeypatch):
    acts.add("alpha/gateway", ask=yes)
    tailscale.edit(lambda s: s["prefs"].update(OperatorUser="someone-else"))
    row = by_name(quick())["may change serve config"]
    user = ts_._this_user()
    binary = path_binary(tailscale)
    gives = "which lets that user change Tailscale's settings and what it serves without root"
    problem = ("This user is not Tailscale's operator, so tunnel can't change what Tailscale "
               "serves")
    assert row.state == "fail"
    assert said(row) == (problem, f"Make {user} Tailscale's operator, {gives}. "
                                  "The current operator, someone-else, loses that role", None)
    tailscale.edit(lambda s: s["prefs"].update(OperatorUser=""))
    row = by_name(quick())["may change serve config"]
    assert row.state == "fail"
    assert said(row) == (problem, f"Make {user} Tailscale's operator, {gives}",
                         line("sudo", binary, "set", f"--operator={user}"))
    # With no user's name to give, the command stays in the words with its variable.
    monkeypatch.setattr(ts_, "_this_user", lambda: None)
    monkeypatch.setenv("USER", "test-operator")
    row = by_name(quick())["may change serve config"]
    command = f"{line('sudo', binary, 'set')} --operator=$USER"
    assert said(row) == (problem, f"Make this user Tailscale's operator with {command}, "
                                  f"{gives}", None)
    _run_fix(command, sudo=True)
    assert tailscale.calls[-1] == ["set", "--operator=test-operator"]
    tailscale.edit(lambda s: s["prefs"].pop("OperatorUser"))
    assert by_name(quick())["may change serve config"].state == "off"


def _run_fix(command: str, *, sudo: bool = False) -> None:
    """Paste the command into the shell. A stand-in for sudo runs the fake without root."""
    if sys.platform == "win32":
        argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        if sudo:
            command = 'sudo() { "$@"; }\n' + command
        argv = ["/bin/sh", "-c", command]
    got = proc.run(argv, timeout_s=10)
    assert got.returncode == 0, got.stderr


@pytest.mark.parametrize("source", ["setting", "platform"])
def test_tailscale_remedies_run_the_program_tunnel_read(alpha, yes, config_file, tmp_path,
                                                       monkeypatch, source):
    fake = FakeTailscale(tmp_path / ODD)
    binary = str(fake.script)
    if source == "setting":
        config_file("tunnel", f"[tailscale]\nbinary = '{binary}'\n")
    else:
        monkeypatch.setattr(ts_, "shutil", types.SimpleNamespace(which=lambda _: None))
        monkeypatch.setattr(ts_, "PLATFORM_PATHS", {sys.platform: binary})
    monkeypatch.setattr(ts_, "_is_root", lambda: False)
    acts.add("alpha/connector", ask=yes)
    fake.edit(lambda s: s["status"].update(BackendState="NeedsLogin"))
    fake.edit(lambda s: s["prefs"].update(ShieldsUp=True, OperatorUser=""))
    got = by_name(quick())
    commands = {
        "logged in": ["up"],
        "shields up": ["set", "--shields-up=false"],
    }
    for name, args in commands.items():
        command = got[name].fix_command
        assert command == line(binary, *args)
        assert got[name].state == "fail"
        _run_fix(command)
        assert fake.calls[-1] == args
    if OPERATOR:
        args = ["set", f"--operator={ts_._this_user()}"]
        command = got[OPERATOR_ROW].fix_command
        assert command == line("sudo", binary, *args)
        assert got[OPERATOR_ROW].state == "fail"
        _run_fix(command, sudo=True)
        assert fake.calls[-1] == args

    fake.edit(lambda s: s.update(hang=["version"]))
    row = by_name(quick(read_wait=HUNG_READ_S))["tailscale CLI"]
    assert row.state == "fail" and said(row) == hung(binary)
    _run_fix(row.fix_command)
    assert fake.calls[-1] == ["status"]

    fake.edit(lambda s: s.update(hang=[]))
    fake.fail("status", "failed to connect to local tailscaled\n")
    row = by_name(quick())["logged in"]
    up = line(binary, "up")
    assert row.state == "fail" and row.fix_command is None
    assert row.fix_words == (f"Start Tailscale, then run {up}, which logs this machine in to "
                             "your tailnet and connects it")
    _run_fix(up)
    assert fake.calls[-1] == ["up"]


def test_an_unrecognized_entry_check_gives_the_generic_sentence(alpha, tailscale, yes,
                                                                 monkeypatch):
    acts.add("alpha/gateway", ask=yes)
    entry = record.read().entries["alpha/gateway"]
    state = acts.EntryState("alpha/gateway", "unrecognized", entry, "unknown check",
                            "inspect the address")
    monkeypatch.setattr(acts, "_state", lambda *_: state)
    row = by_name(quick())["alpha/gateway"]
    assert row.state == "fail"
    assert said(row) == ("This address is not as tunnel recorded it", None, None)
    assert row.fix == "inspect the address"


def test_an_entry_that_changed_by_hand_is_a_failure_naming_the_way_out(alpha, tailscale,
                                                                       yes):
    acts.add("alpha/gateway", ask=yes)
    tailscale.foreign(8461, "http://127.0.0.1:9999")
    row = by_name(quick())["alpha/gateway"]
    assert row.state == "fail" and row.detail.startswith("changed: ")
    assert row.fix == ("tailscale serve --https=8461 off, then moxi tunnel remove "
                       "alpha/gateway --forget")
    assert row.problem == ("What Tailscale serves for this address no longer matches what "
                           "tunnel applied")
    assert (row.fix_words, row.fix_command) == (None, None)


def test_a_renamed_machine_shows_its_entries_renamed(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    tailscale.rename("laptop.tail1234.ts.net")
    row = by_name(quick())["alpha/gateway"]
    assert (row.state, row.fix) == ("fail", "moxi tunnel repair")
    assert row.detail.startswith("renamed")
    assert said(row) == ("This machine's name changed, so the address still uses the old "
                         "name", None, None)


def test_a_bad_declaration_is_a_failure(site, tailscale):
    site.module("alpha", {"gateway": "GATEWAY", "alpha.ok": "GATEWAY"},
                values='GATEWAY = {"reach": "own-devices", "port_setting": "port"}\n')
    rows = quick()
    got = by_name(rows)
    row = got["declaration gateway"]
    assert row.state == "fail" and "not <module>.<name>" in row.detail
    assert "moxi-alpha" in row.fix
    assert said(row) == ("An installed package declares a tunnel target tunnel can't use",
                         None, None)
    assert "declaration alpha.ok" not in got


def test_a_record_of_another_format_is_a_failure(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    raw = json.loads(record.record_path().read_text())
    raw["format"] = 2
    record.record_path().write_text(json.dumps(raw))
    got = by_name(quick())
    assert got["record"].state == "fail" and "format 2" in got["record"].detail
    words = "Upgrade moxi-tunnel to a version that writes this format"
    assert said(got["record"]) == (
        "Tunnel's record is in a format this version doesn't write, so tunnel changes "
        "nothing in it", words, None)
    assert got["record"].fix == words


def test_a_record_that_is_not_one_is_a_failure_and_the_rest_still_runs(alpha, tailscale):
    record.record_path().parent.mkdir(parents=True, exist_ok=True)
    record.record_path().write_text("not json")
    got = by_name(quick())
    assert got["record"].state == "fail" and "not JSON" in got["record"].detail
    # The record's refusal brings its own fix.
    assert said(got["record"]) == ("Tunnel's record of the addresses it applied can't be "
                                   "read", None, None)
    assert got["record"].fix.startswith("restore the file from a backup")
    for name in (*TAILSCALE_ROWS, "cloudflare", "cloudflare in step"):
        assert got[name].state == "warn", name
        assert got[name].detail == "not checked: the record can't be read"
        assert said(got[name]) == ("Not checked, as tunnel's record of what it applied "
                                   "can't be read",
                                   "Mend the record first, as the record row says", None)


def test_an_entry_a_newer_tunnel_wrote_is_a_failure(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    raw = json.loads(record.record_path().read_text())
    raw["entries"]["alpha/gateway"]["form"] = "tcp"
    record.record_path().write_text(json.dumps(raw))
    row = by_name(quick())["alpha/gateway"]
    assert row.state == "fail" and record.NEWER in row.detail
    assert said(row) == ("A newer tunnel recorded this address, so this version can't "
                         "check it", None, None)
    assert row.fix == "upgrade moxi-tunnel"


def test_no_tailscale_cli_fails_its_row_and_checks_nothing_else(alpha, tailscale, yes,
                                                                config_file, tmp_path,
                                                                monkeypatch):
    acts.add("alpha/gateway", ask=yes)
    config_file("tunnel", f"[tailscale]\nbinary = '{tmp_path / 'gone'}'\n")
    rows = quick()
    got = by_name(rows)
    assert got["tailscale CLI"].state == "fail"
    assert "tailscale.binary" in got["tailscale CLI"].detail
    # The provider's own fix, which names the setting.
    assert said(got["tailscale CLI"]) == (
        "The tailscale program that tunnel's settings name is not there", None, None)
    assert got["tailscale CLI"].fix == ("install Tailscale, or moxi config set tunnel "
                                        "tailscale.binary <path>")
    for name in checked(("certificate renewal", "logged in", "HTTPS certificates",
                         OPERATOR_ROW, "alpha/gateway")):
        assert (got[name].state, got[name].detail) == ("warn", "not checked: no tailscale CLI")
        assert said(got[name]) == ("Not checked, as the tailscale program is missing",
                                   "Install Tailscale first, as the tailscale CLI row says",
                                   None)
    # With no setting, the program is not installed.
    config_file("tunnel", "")
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    monkeypatch.setattr(ts_, "PLATFORM_PATHS", {})
    row = by_name(quick())["tailscale CLI"]
    assert row.state == "fail"
    assert said(row) == ("Tunnel can't find the tailscale program, so it can't use "
                         "Tailscale", None, None)


def test_a_read_that_fails_at_once_fails_its_row_and_the_others_go_on(alpha, tailscale,
                                                                       yes):
    acts.add("alpha/gateway", ask=yes)
    tailscale.fail("status", "failed to connect to local tailscaled\n")
    got = by_name(quick())
    assert got["logged in"].state == "fail"
    assert "failed to connect to local tailscaled" in got["logged in"].detail
    assert said(got["logged in"]) == (
        "Tailscale could not say whether it is logged in and running",
        f"Start Tailscale, then run {line(path_binary(tailscale), 'up')}, which logs this "
        "machine in to your tailnet and connects it", None)
    assert got["HTTPS certificates"].state == "warn"
    assert got["tailscale CLI"].state == "ok"
    assert got["alpha/gateway"].state == "warn"
    for name in ("HTTPS certificates", "alpha/gateway"):
        assert said(got[name]) == ("Not checked, as Tailscale's status could not be read",
                                   "Mend the logged in row first, which says why", None)
    assert ["serve", "status", "--json"] in tailscale.calls


# -- the deadline ---------------------------------------------------------------------------

#: How long the quick doctor may take while tailscale hangs: only the one read's wait.
QUICK_HUNG_S = 2.0
#: How long the doctor with its real waits may take while tailscale hangs: the core's ten
#: seconds.
REAL_HUNG_S = 10.0
#: The land-check tests' bounds are five times the timed ones, so load alone doesn't fail
#: them and a wait that never fired does (the fake tailscale hangs for an hour).
LOOSE = 5


def _quick_with_tailscale_hung(alpha, tailscale, yes, monkeypatch, *,
                               hold_lock: bool = False) -> float:
    """Run the quick doctor while `tailscale version` hangs, check the first read fails
    and the rest are not checked, and return how long the doctor took.

    The doctor's asks are recorded here, as it asks, because the fake records
    its call in its own process only once that process has started, and the
    kill at the read's wait can end that start first. With `hold_lock`, the
    fake's state lock is held while the doctor runs, so the stand-in waits
    in its lock until the kill and never records at all."""
    acts.add("alpha/connector", ask=yes)
    tailscale.edit(lambda s: s.update(hang=["version"], calls=[]))
    asks: list[list[str]] = []
    real_run = ts_.Tailscale.run

    def recording(instance, *args: str):
        asks.append(list(args))
        return real_run(instance, *args)

    monkeypatch.setattr(ts_.Tailscale, "run", recording)
    start = time.monotonic()
    if hold_lock:
        with tailscale.holding():
            rows = quick(read_wait=HUNG_READ_S)
    else:
        rows = quick(read_wait=HUNG_READ_S)
    took = time.monotonic() - start
    got = by_name(rows)
    assert got["tailscale CLI"].state == "fail"
    assert got["tailscale CLI"].detail == f"tailscale did not answer in {HUNG_READ_S:g} s"
    remedy = hung(path_binary(tailscale))
    assert said(got["tailscale CLI"]) == remedy
    assert got["tailscale CLI"].fix == f"{remedy[1]}. Run: {remedy[2]}"
    for name in checked(("certificate renewal", "logged in", "HTTPS certificates",
                         "Funnel allowed", OPERATOR_ROW, "shields up", "alpha/connector")):
        assert (got[name].state, got[name].detail) == \
            ("warn", "not checked: tailscale did not answer"), name
    # The renewal row waited on the read that hung; the others were skipped after it.
    assert said(got["certificate renewal"]) == (
        "Not checked, as Tailscale did not answer in time",
        "Try again once Tailscale answers, as the tailscale CLI row says", None)
    for name in checked(("logged in", "HTTPS certificates", "Funnel allowed", OPERATOR_ROW,
                         "shields up", "alpha/connector")):
        assert said(got[name]) == behind_hung("tailscale CLI"), name
    assert asks == [["version"]]
    if hold_lock:
        assert tailscale.calls == []
    else:
        assert tailscale.calls in ([], [["version"]])
    assert got["cloudflare in step"].state == "ok" and got["record"].state == "ok"
    return took


def test_a_hung_tailscale_fails_the_first_read_and_leaves_the_rest_not_checked(
        alpha, tailscale, yes, monkeypatch):
    took = _quick_with_tailscale_hung(alpha, tailscale, yes, monkeypatch)
    assert took < LOOSE * QUICK_HUNG_S, took


@pytest.mark.timed
def test_a_hung_tailscale_fails_the_first_read_and_leaves_the_rest_not_checked_in_time(
        alpha, tailscale, yes, monkeypatch, timed_reading):
    """As above, with only the one read's wait: it fired, and nothing waited after it."""
    took = _quick_with_tailscale_hung(alpha, tailscale, yes, monkeypatch)
    timed_reading(took, QUICK_HUNG_S, "s")
    assert took < QUICK_HUNG_S * timed_slack(), took


def test_a_hung_tailscale_fails_the_first_read_when_the_standin_never_records(
        alpha, tailscale, yes, monkeypatch):
    """As the hung row, with the stand-in held off the state lock until the
    kill: it never records, on every system and without timing, and the
    doctor's asks still read as the one version read."""
    took = _quick_with_tailscale_hung(alpha, tailscale, yes, monkeypatch,
                                      hold_lock=True)
    assert took < LOOSE * QUICK_HUNG_S, took


def test_a_hung_serve_status_fails_the_first_entry_and_skips_the_prefs(alpha, tailscale,
                                                                       yes):
    acts.add("alpha/gateway", ask=yes)
    acts.add("alpha/connector", ask=yes)
    tailscale.edit(lambda s: s.update(hang=["serve-status"], calls=[]))
    got = by_name(quick(read_wait=HUNG_READ_S))
    assert (got["logged in"].state, got["tailscale CLI"].state) == ("ok", "ok")
    assert got["alpha/connector"].state == "fail"
    assert got["alpha/connector"].detail == f"tailscale did not answer in {HUNG_READ_S:g} s"
    assert said(got["alpha/connector"]) == hung(path_binary(tailscale))
    assert got["alpha/gateway"].state == "warn"
    assert said(got["alpha/gateway"]) == (
        "Not checked, as Tailscale did not answer in time",
        "Try again once Tailscale answers, as the alpha/connector row says", None)
    assert got[OPERATOR_ROW].detail == ("not checked: tailscale did not answer" if OPERATOR
                                        else "only Linux keeps an operator for the serve "
                                        "config")
    if OPERATOR:
        assert said(got[OPERATOR_ROW]) == behind_hung("alpha/connector")
    assert not any(c[0] == "debug" for c in tailscale.calls)


def test_reads_the_deadline_has_passed_are_not_checked_and_never_run(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    tailscale.edit(lambda s: s.update(calls=[]))

    def clock():
        # Time runs out once tailscale has answered its first read.
        return 100.0 if tailscale.calls else 0.0

    got = by_name(doctor.rows(clock=clock))
    assert got["tailscale CLI"].state == "ok"
    for name in checked(("logged in", "HTTPS certificates", OPERATOR_ROW, "alpha/gateway")):
        assert (got[name].state, got[name].detail) == \
            ("warn", "not checked: the doctor's 8 s ran out"), name
        assert said(got[name]) == RAN_OUT, name
    assert tailscale.calls == [["version"]]


def test_a_read_cut_short_by_the_deadline_is_not_checked_not_failed(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    tailscale.edit(lambda s: s.update(hang=["version"]))
    got = by_name(doctor.rows(budget=0.2, read_wait=2.0, connect_wait=0.05))
    assert got["tailscale CLI"].state == "warn"
    assert got["tailscale CLI"].detail == "not checked: the doctor's 0.2 s ran out"
    assert said(got["tailscale CLI"]) == RAN_OUT


def test_connects_after_the_deadline_are_not_checked(alpha, tailscale, yes):
    acts.add("alpha/gateway", ask=yes)
    row = by_name(doctor.rows(clock=iter([0.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0,
                                          9.0, 9.0]).__next__))["alpha/gateway answers"]
    assert (row.state, row.detail) == ("warn", "not checked: the doctor's 8 s ran out")
    assert said(row) == RAN_OUT


def _doctor_with_status_hung(alpha, tailscale, yes) -> float:
    """Run the doctor with its real waits while `tailscale status` hangs, check the read
    says so, and return how long the doctor took."""
    acts.add("alpha/connector", ask=yes)
    tailscale.edit(lambda s: s.update(hang=["status"]))
    start = time.monotonic()
    got = by_name(doctor.rows())
    took = time.monotonic() - start
    assert got["logged in"].detail == "tailscale did not answer in 2 s"
    assert said(got["logged in"]) == hung(path_binary(tailscale))
    return took


@pytest.mark.slow
def test_with_the_real_waits_a_hung_tailscale_still_returns_inside_the_cores_ten_seconds(
        alpha, tailscale, yes):
    took = _doctor_with_status_hung(alpha, tailscale, yes)
    assert took < LOOSE * REAL_HUNG_S, took


@pytest.mark.slow
@pytest.mark.timed
def test_with_the_real_waits_a_hung_tailscale_still_returns_inside_the_cores_ten_seconds_in_time(
        alpha, tailscale, yes, timed_reading):
    """As above, inside the core's ten seconds."""
    took = _doctor_with_status_hung(alpha, tailscale, yes)
    timed_reading(took, REAL_HUNG_S, "s")
    assert took < REAL_HUNG_S * timed_slack(), took


# -- Cloudflare -----------------------------------------------------------------------------

def test_a_recorded_cloudflare_target_turns_its_row_on(alpha, cf, tailscale, yes):
    acts.add("alpha/gateway", provider_name="cloudflare", hostname="a.example.com", ask=yes)
    rows = quick()
    got = by_name(rows)
    assert got["cloudflare"].state == "ok"
    assert got["cloudflare in step"].state == "ok"
    assert got["alpha/gateway"].state == "ok"
    assert [got[n].state for n in TAILSCALE_ROWS] == ["off"] * len(TAILSCALE_ROWS)
    assert tailscale.calls == []


SET_ID = ("Set the id that cloudflared tunnel list shows, with moxi config set tunnel "
          "cloudflare.tunnel_id <id>")
SET_CREDENTIALS = "moxi config set tunnel cloudflare.credentials <path>"


def _cloudflare_row(alpha, yes, config_file, text: str):
    acts.add("alpha/gateway", provider_name="cloudflare", hostname="a.example.com", ask=yes)
    config_file("tunnel", "[cloudflare]\nenabled = true\n" + text)
    return by_name(quick())["cloudflare"]


def test_the_cloudflare_row_names_each_fault_when_its_setup_is_gone(alpha, cf, tailscale,
                                                                    yes, config_file):
    row = _cloudflare_row(alpha, yes, config_file, "tunnel_id = 'not-a-uuid'\n")
    assert row.state == "fail"
    # Two faults: one sentence true of both, the words of each, and each in the detail.
    assert row.detail == ("the Cloudflare tunnel id 'not-a-uuid' is not a UUID; the "
                          "Cloudflare credentials path is not set")
    assert said(row) == (
        "Several things the Cloudflare tunnel needs are missing or wrong",
        f"{SET_ID}; set the path of the tunnel's credentials file with {SET_CREDENTIALS}",
        None)


@pytest.mark.parametrize("tunnel_id, problem", [
    ("", "No Cloudflare tunnel id is set, so cloudflared can't tell which tunnel to run"),
    ("not-a-uuid", "The Cloudflare tunnel id in tunnel's settings is not a tunnel id")])
def test_the_cloudflare_row_on_a_tunnel_id_alone(alpha, cf, tailscale, yes, config_file,
                                                 tunnel_id, problem):
    row = _cloudflare_row(alpha, yes, config_file,
                          f"tunnel_id = '{tunnel_id}'\ncredentials = '{cf}'\n")
    assert said(row) == (problem, SET_ID, None)


def test_the_cloudflare_row_on_the_credentials_alone(alpha, cf, tailscale, yes, config_file,
                                                     tmp_path):
    from conftest import TUNNEL_ID

    gone = tmp_path / ODD / "c.json"
    row = _cloudflare_row(alpha, yes, config_file,
                          f"tunnel_id = '{TUNNEL_ID}'\ncredentials = '{gone}'\n")
    assert said(row) == (
        "The Cloudflare credentials file can't be reached, so cloudflared can't run the "
        "tunnel",
        f"Put the tunnel's credentials file at {gone}, where you can reach it, or set where "
        f"it is with {SET_CREDENTIALS}", None)
    creds_dir = tmp_path / ODD
    creds_dir.mkdir()
    row = _cloudflare_row(alpha, yes, config_file,
                          f"tunnel_id = '{TUNNEL_ID}'\ncredentials = '{creds_dir}'\n")
    assert said(row) == (
        "The Cloudflare credentials path is not a file, so cloudflared can't use it",
        f"Set the path of the tunnel's credentials file in place of {creds_dir}, with "
        f"{SET_CREDENTIALS}", None)
    row = _cloudflare_row(alpha, yes, config_file, f"tunnel_id = '{TUNNEL_ID}'\n")
    assert said(row) == (
        "No Cloudflare credentials file is set, so cloudflared can't run the tunnel",
        f"Set the path of the tunnel's credentials file with {SET_CREDENTIALS}", None)


def test_the_cloudflare_row_on_the_program_alone(alpha, cf, tailscale, yes, config_file,
                                                 tmp_path, monkeypatch):
    from conftest import TUNNEL_ID

    from moxi_tunnel import cloudflare

    keys = f"[cloudflare]\nenabled = true\ntunnel_id = '{TUNNEL_ID}'\ncredentials = '{cf}'\n"
    acts.add("alpha/gateway", provider_name="cloudflare", hostname="a.example.com", ask=yes)
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    config_file("tunnel", keys)
    row = by_name(quick())["cloudflare"]
    assert said(row) == (
        "The cloudflared program is not on this system's PATH, so the Cloudflare tunnel "
        "can't run",
        f"Install cloudflared, from {cloudflare.INSTALL}, or set where it is with moxi "
        "config set tunnel cloudflare.binary <path>", None)
    binary = tmp_path / ODD / "cloudflared"
    config_file("tunnel", f"{keys}binary = '{binary}'\n")
    row = by_name(quick())["cloudflare"]
    assert said(row) == (
        "The cloudflared program that tunnel's settings name is not there",
        f"Install cloudflared at {binary}, or set where it is with moxi config set tunnel "
        "cloudflare.binary <path>", None)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps no file mode")
def test_the_cloudflare_row_on_the_files_mode_gives_its_chmod(alpha, cf, tailscale, yes,
                                                              tmp_path, monkeypatch):
    from moxi_tunnel import cloudflare

    acts.add("alpha/gateway", provider_name="cloudflare", hostname="a.example.com", ask=yes)
    # A path with a space and a backslash: the command keeps it one word.
    path = tmp_path / ODD / "cloudflared.yml"
    path.parent.mkdir()
    path.write_text("x")
    path.chmod(0o644)
    monkeypatch.setattr(cloudflare, "config_path", lambda: path)
    row = cloudflare.setup_row()
    assert row.detail == f"tunnel can't write {path}: its mode is 0644, not 0600"
    assert said(row) == (
        "Tunnel's cloudflared.yml no longer has mode 0600, so tunnel won't write it",
        "Give the file mode 0600 again, then run moxi tunnel repair",
        line("chmod", "600", str(path)))
    assert row.fix_command.endswith(" " + pasted_line([str(path)]))
    path.unlink()
    path.mkdir()
    row = cloudflare.setup_row()
    assert said(row) == (
        "Tunnel's cloudflared.yml is not a file, so tunnel can't write it",
        f"Move {path} aside, then run moxi tunnel repair, which writes the file from the "
        "record", None)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows reads no owner here")
def test_the_cloudflare_row_on_files_of_another_user(alpha, cf, tailscale, yes,
                                                     monkeypatch):
    import os

    from moxi_tunnel import cloudflare

    acts.add("alpha/gateway", provider_name="cloudflare", hostname="a.example.com", ask=yes)
    path = cloudflare.config_path()
    monkeypatch.setattr(cloudflare.os, "getuid", lambda: os.stat(path).st_uid + 1)
    row = cloudflare.setup_row()
    assert row.detail == (f"the Cloudflare credentials {cf} belongs to another user; tunnel "
                          f"can't write {path}: it belongs to another user")
    assert said(row) == (
        "Several things the Cloudflare tunnel needs are missing or wrong",
        f"Make {cf} yours, or set the path of a copy you own with {SET_CREDENTIALS}; "
        f"delete {path} or make it yours again, then run moxi tunnel repair, which writes "
        "it from the record", None)
    monkeypatch.setattr(cloudflare, "_credentials_why", lambda path: None)
    assert said(cloudflare.setup_row()) == (
        "Tunnel's cloudflared.yml belongs to another user, so tunnel won't write it",
        f"Delete {path} or make it yours again, then run moxi tunnel repair, which writes "
        "it from the record", None)


# -- the platforms, as far as Linux can show them ------------------------------------------

@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_off_linux_the_cli_is_found_in_the_platforms_place_and_no_operator_is_asked(
        alpha, tailscale, yes, monkeypatch, tmp_path, platform):
    acts.add("alpha/gateway", ask=yes)
    app = tmp_path / "app" / f"Tailscale{tailscale.script.suffix}"
    app.parent.mkdir()
    shutil.copy(tailscale.script, app)
    tailscale.edit(lambda st: st.update(calls=[]))
    shutil.copy(tailscale.path, app.parent / tailscale.path.name)
    monkeypatch.setenv("PATH", "/nowhere")
    monkeypatch.setitem(ts_.PLATFORM_PATHS, platform, str(app))
    # Only tunnel's reading of the platform changes; Python's own stays Linux's.
    seen = types.SimpleNamespace(platform=platform)
    monkeypatch.setattr(ts_, "sys", seen)
    monkeypatch.setattr(doctor, "sys", seen)
    got = by_name(quick())
    assert got["tailscale CLI"].state == "ok" and str(app) in got["tailscale CLI"].detail
    assert got["may change serve config"].state == "off"
    # An own-devices target there needs no prefs: debug prefs is not run.
    calls = json.loads((app.parent / tailscale.path.name).read_text())["calls"]
    assert ["debug", "prefs"] not in calls


def test_a_unit_state_that_does_not_come_back_leaves_its_row_not_checked(alpha, cf, units,
                                                                        yes, monkeypatch):
    import threading

    acts.add("alpha/gateway", provider_name="cloudflare", hostname="a.example.com",
             ask=yes)
    release = threading.Event()
    real = units.status

    def hung(*args, **kwargs):
        release.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(units, "status", hung)
    try:
        got = by_name(quick(read_wait=HUNG_READ_S))
    finally:
        release.set()
    row = got["cloudflare in step"]
    assert row.state == "warn" and row.detail.startswith("not checked")
    assert said(row) == ("Not checked, as the user's unit manager did not say in time "
                         "whether cloudflared is installed",
                         "Run moxi doctor tunnel again once the user's unit manager answers",
                         None)
    assert got["alpha/gateway"].state == "ok"
