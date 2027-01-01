"""Shut off's address step against the real tunnel module over a fake provider: every row
of its table, and the command each row gives run in that state, which ends it.

The fake stands in for Tailscale (and, for one row, Cloudflare's step) inside tunnel:
tunnel's own acts, record, locks and checks run as they are, in the test's home.
"""

from __future__ import annotations

import contextlib
import copy
import functools
import importlib

import pytest

from moxi import files, modules
from moxi_connector import uipageacts, uipagehandlers

# tunnel is an optional module of the connector: the test reaches it as the code does,
# through `moxi.modules.load`, and its parts by name once it loads.
if not modules.load("tunnel", interface=1).ok:
    pytest.skip("tunnel isn't installed", allow_module_level=True)


def _part(name: str):
    return importlib.import_module(f"moxi_tunnel.{name}")


tunnel_acts = _part("acts")
tunnel_cli = _part("cli")
cloudflare = _part("cloudflare")
locks = _part("locks")
provider = _part("provider")
record = _part("record")
ApplyError = _part("errors").ApplyError
ReadError = _part("errors").ReadError
Entry = record.Entry

KEY = "connector/mcp"
HOST = "box.tail1234.ts.net"
PORT = 443
TARGET = 8452


def live() -> dict:
    """The serve config that holds the connector's entry."""
    hp = f"{HOST}:{PORT}"
    return {"TCP": {str(PORT): {"HTTPS": True}},
            "Web": {hp: {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{TARGET}"}}}},
            "AllowFunnel": {hp: True}}


class FakeTailscale:
    """Tailscale as tunnel reads and changes it: a serve config in memory. `read_fails`
    raises on every read; `remove_fails` raises on a remove, after it took away half
    the port's config when `half` is set; `flip` makes each read alternate the config
    there and gone."""

    name = "tailscale"

    def __init__(self):
        self.serve = live()
        self.read_fails: BaseException | None = None
        self.remove_fails: BaseException | None = None
        self.half = False
        self.flip = False
        self._reads = 0

    def serve_config(self, *, fresh: bool = False) -> dict:
        if self.read_fails is not None:
            raise self.read_fails
        self._reads += 1
        if self.flip and self._reads % 2 == 0:
            return {"TCP": {}, "Web": {}, "AllowFunnel": {}}
        return copy.deepcopy(self.serve)

    def remove(self, entry) -> None:
        if self.remove_fails is not None:
            if self.half:
                self.serve = {"TCP": {}, "Web": {}, "AllowFunnel": {}}
            raise self.remove_fails
        self.serve = {"TCP": {}, "Web": {}, "AllowFunnel": {}}

    def host(self, entry=None) -> str:
        return HOST

    def heal(self) -> None:
        """Tailscale runs again and its removes work."""
        self.read_fails = self.remove_fails = None
        self.flip = False

    def __getattr__(self, name):
        raise AssertionError(f"tunnel asked the fake Tailscale for {name}")


@pytest.fixture
def ts(monkeypatch, config_file):
    config_file("enabled = true\n")
    fake = FakeTailscale()
    real = provider.get
    monkeypatch.setattr(provider, "get",
                        lambda name, **kw: fake if name == "tailscale" else real(name, **kw))
    # Tunnel's lock waits a minute; a held lock here gives up at once.
    monkeypatch.setattr(locks, "held", functools.partial(locks.held, timeout=0.2))
    return fake


def seed(provider_name: str = "tailscale", state: str = "on") -> None:
    with locks.held(core=provider_name == "cloudflare"):
        record.commit({KEY: Entry(reach="public", provider=provider_name, host=HOST, port=PORT,
                                  target=TARGET, state=state)})


def entry():
    return record.read().entries.get(KEY)


def step_of() -> tuple:
    got = uipageacts.address_step()
    return got["state"], got["code"]


def run(command: str) -> int:
    """Run one of the address table's commands as typed, as the person at their own
    terminal answering yes: the core's person test stands in for them while it runs."""
    from moxi import terminal

    words = command.split()
    assert words[:2] == ["moxi", "tunnel"] or words[:2] == ["moxi", "doctor"], command
    if words[1] == "doctor":
        from moxi import cli as core_cli

        return core_cli.main(words[1:])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(terminal, "person", lambda *args, **kwargs: True)
        return tunnel_cli.main([*words[2:], "--yes"])


def fixes(code: str) -> tuple[str, ...]:
    return uipageacts.ADDRESS_FIXES[code]


# -- the steps that end well ---------------------------------------------------------------

def test_an_entry_is_removed(ts):
    seed()
    assert step_of() == ("done", None)
    assert entry() is None and ts.serve["Web"] == {}


def test_no_entry_is_skipped(ts):
    assert step_of() == ("skipped", None)


def test_an_entry_gone_already_after_the_remove_raised_is_done(ts, monkeypatch):
    seed()
    real = tunnel_acts.remove

    def gone_meanwhile(text, **kw):
        with locks.tunnel():
            record.commit({KEY: None})
        return real(text, **kw)

    monkeypatch.setattr(tunnel_acts, "remove", gone_meanwhile)
    assert step_of() == ("done", "gone")


# -- each row of the table, and its command run in that state ----------------------------

def test_record_before(ts):
    record.record_path().parent.mkdir(parents=True, exist_ok=True)
    record.record_path().write_text("{not json")
    assert step_of() == ("failed", "record")
    assert fixes("record") == ("moxi doctor tunnel",)
    assert run("moxi doctor tunnel") != 0


def test_record_after(ts, monkeypatch):
    seed()
    ts.remove_fails = ApplyError("tailscale: refused")

    def broken(entry_):
        record.record_path().write_text("{not json")
        raise ts.remove_fails

    monkeypatch.setattr(ts, "remove", broken, raising=False)
    assert step_of() == ("failed", "record")


def test_unit_a_cloudflare_entry_gone_whose_unit_didnt_follow(ts, monkeypatch):
    """Cloudflare's step stands in for cloudflared and its unit: the rule leaves the file,
    and the unit act fails while `failing` holds."""
    failing = [False]

    def step(rec=None):
        rec = rec if rec is not None else record.read()
        if failing[0]:
            raise cloudflare.StepFailed("the cloudflared unit did not restart", rec=rec)
        return rec

    class Cloudflare:
        def remove(self, old):
            if failing[0]:
                raise cloudflare.StepFailed("the cloudflared unit did not restart")

    monkeypatch.setattr(cloudflare, "step", step)
    monkeypatch.setattr(cloudflare, "Cloudflare", Cloudflare)
    monkeypatch.setattr(cloudflare, "newer", lambda rec: [])
    seed("cloudflare")
    failing[0] = True
    assert step_of() == ("failed", "unit")
    assert entry() is None
    assert fixes("unit") == ("moxi tunnel repair",)
    failing[0] = False
    assert run(fixes("unit")[0]) == 0


def test_locked_another_change_holds_tunnel_s_lock(ts):
    import subprocess
    import sys

    seed()
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys\nfrom moxi_tunnel import locks\n"
         "with locks.tunnel():\n    print('held', flush=True)\n    sys.stdin.read()\n"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"held"
        assert step_of() == ("failed", "locked")
        assert entry() is not None
    finally:
        holder.stdin.close()
        holder.wait(10)
        holder.stdout.close()
    assert fixes("locked") == ("moxi tunnel remove connector/mcp",)
    assert run(fixes("locked")[0]) == 0 and entry() is None


def test_busy_what_the_act_would_do_changed_twice(ts):
    seed()
    ts.flip = True
    assert step_of() == ("failed", "busy")
    assert entry() is not None
    ts.heal()
    assert run(fixes("busy")[0]) == 0 and entry() is None


def test_half_the_entry_is_left_removing(ts):
    seed()
    ts.remove_fails = ApplyError("tailscale: lost the connection")
    ts.half = True
    assert step_of() == ("failed", "half")
    assert str(entry().state) == "removing"
    ts.heal()
    assert fixes("half") == ("moxi tunnel repair",)
    assert run(fixes("half")[0]) == 0 and entry() is None


def test_unread_tailscale_couldnt_be_read(ts):
    seed()
    ts.read_fails = ReadError("tailscale doesn't answer", timeout=True)
    assert step_of() == ("failed", "unread")
    assert str(entry().state) == "on"
    ts.heal()
    assert run(fixes("unread")[0]) == 0 and entry() is None


def test_kept_the_removal_failed_and_the_entry_stands(ts):
    seed()
    ts.remove_fails = ApplyError("tailscale: refused")
    assert step_of() == ("failed", "kept")
    assert str(entry().state) == "on" and ts.serve == live()
    ts.heal()
    assert run(fixes("kept")[0]) == 0 and entry() is None


def test_refused_the_live_config_no_longer_matches(ts):
    seed()
    ts.serve["Web"][f"{HOST}:{PORT}"]["Handlers"]["/"]["Proxy"] = "http://127.0.0.1:3000"
    assert step_of() == ("failed", "refused")
    assert entry() is not None
    assert fixes("refused") == ("moxi doctor tunnel", "moxi tunnel remove connector/mcp")
    with contextlib.suppress(SystemExit):
        run(fixes("refused")[0])
    # What the doctor and the refusal say: put the port back, or take it down by hand;
    # then the remove takes down what is left.
    ts.serve = live()
    assert run(fixes("refused")[1]) == 0 and entry() is None


def test_raised_anything_else(ts):
    seed()
    ts.read_fails = RuntimeError("a fault of its own")
    assert step_of() == ("failed", "raised")
    assert fixes("raised") == ("moxi doctor tunnel",)
    with contextlib.suppress(SystemExit):
        run(fixes("raised")[0])


def test_every_code_has_its_commands():
    codes = {"record", "unit", "locked", "busy", "half", "unread", "kept", "refused",
             "raised"}
    assert set(uipageacts.ADDRESS_FIXES) == codes
    for code, commands in uipageacts.ADDRESS_FIXES.items():
        assert commands and all(c.startswith("moxi ") for c in commands), code
    assert uipagehandlers.TUNNEL_REMOVE == "moxi tunnel remove connector/mcp"


def test_the_address_step_reads_a_lock_timeout_from_the_core_as_locked(ts, monkeypatch):
    seed()

    def remove(*a, **kw):
        raise files.LockTimeout(record.record_path(), 4321)

    monkeypatch.setattr(tunnel_acts, "remove", remove)
    assert step_of() == ("failed", "locked")


def test_a_posted_shut_off_takes_the_address_down(ts, monkeypatch):
    import uipage_kit
    from uipage_kit import post, seed_grants

    import moxi.config
    from moxi import ipc
    from moxi_connector import checks, grants, settings

    def nobody(method, params=None, *, wait=None):
        raise ipc.NotServing("nobody")

    lb = uipage_kit.loopback()
    runner = lb.jobs.Jobs(lb.busy, name="moxi.connector.page.test")
    monkeypatch.setattr(uipageacts, "JOBS", runner)
    monkeypatch.setattr(uipagehandlers, "elsewhere", lambda: None)
    monkeypatch.setattr(checks, "ask", nobody)
    monkeypatch.setattr(moxi.config, "apply_units", lambda module, key, **kw: [])
    seed_grants()
    seed()
    job = "0123456789abcdef0123456789abcdef"
    assert post("/api/shut-off", {"job": job})[0] == 202
    runner.close()
    got = uipage_kit.get("/api/status", job=job)
    assert got["phase"] == "done"
    assert [(s["step"], s["state"], s["code"]) for s in got["steps"]] == [
        ("revoke", "done", None), ("switch", "done", None), ("address", "done", None)]
    assert entry() is None and not settings.enabled()
    assert {g["revoked_by"] for g in grants.Store().view()["grants"].values()} == {"page"}
