"""browsers' test fixtures. Each test gives browsers its config file and environment in
code, under the test fence: nothing reads the account's own places."""

from __future__ import annotations

import pytest


@pytest.fixture
def doctor_terminal(monkeypatch, capsys):
    """Print a browsers row through the public doctor command and return its fix line."""
    from moxi import cli

    from moxi_browsers import doctor

    def rendered(row):
        with monkeypatch.context() as patch:
            patch.setattr(doctor, "rows", lambda: iter([row]))
            cli.main(["doctor", "browsers"])
        out = capsys.readouterr().out
        return next(line for line in out.splitlines()
                    if line.startswith(f"{row.state:<4}  browsers  {row.name}  "))

    return rendered


@pytest.fixture(autouse=True)
def no_launcher(monkeypatch):
    """No test reaches the launcher installed beside browsers: an agent's request finds
    none unless a test gives it a stand-in (`launcher_stand_in`). Gives `requests.launcher`
    as shipped."""
    from moxi_browsers import requests

    shipped = requests.launcher
    monkeypatch.setattr(requests, "launcher", lambda: (None, "the launcher is not installed"))
    return shipped


@pytest.fixture
def launcher_stand_in(monkeypatch):
    """A stand-in for the launcher's calls (`FakeLauncher`), given to browsers' requests;
    no request it keeps reaches anybody."""
    from moxi_browsers import caller, requests

    fake = FakeLauncher()
    monkeypatch.setattr(requests, "launcher", lambda: (fake, ""))
    monkeypatch.setattr(caller, "comms_name", lambda: "agent-a")
    return fake


class FakeLauncher:
    """The launcher's approval calls as browsers makes them, over requests kept in memory:
    `answer` gives one the person's answer, `age` moves its times past the wait, and
    `door` false answers `no-door` and keeps the row `untold`."""

    WAIT_S = 24 * 3600.0

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.door = True
        self.limit = 5000
        self.calls: list = []
        self.next = 0

    def words_limit(self):
        return self.limit

    def typed_yes(self):
        from types import SimpleNamespace

        return SimpleNamespace(found=False, window=False)

    def _approval(self, row, *, outcome, stopped=None, lines=()):
        from types import SimpleNamespace

        state = self._state(row)
        return SimpleNamespace(
            id=row["id"], module=row["module"], state=state, outcome=outcome,
            stopped=stopped, digest=row["digest"], question=row["words"],
            words=row.get("answer"), reply=row.get("reply"), by=row.get("by"),
            at=row.get("at"), command=" ".join(row["command"]), why=row.get("why"),
            lines=tuple(lines), replies=state == "asked", door="claude-app")

    def _state(self, row):
        import time

        if row.get("used"):
            return "used"
        if row["state"] == "asked" and time.time() - row["asked"] > self.WAIT_S:
            return "expired"
        if row["state"] == "allowed" and time.time() - row["given"] > self.WAIT_S:
            return "expired"
        return row["state"]

    def ask_approval(self, module, words, digest, command):
        import time

        self.calls.append(("ask", module, digest))
        for row in self.rows.values():
            if (row["module"], row["digest"]) == (module, digest) and self._state(row) in (
                    "asked", "allowed", "untold"):
                if row["state"] == "untold" and self.door:
                    row["state"] = "asked"
                return self._approval(row, outcome="again")
        self.next += 1
        rid = f"r{self.next}"
        row = {"id": rid, "module": module, "words": words, "digest": digest,
               "command": list(command), "state": "asked" if self.door else "untold",
               "asked": time.time()}
        self.rows[rid] = row
        if not self.door:
            return self._approval(row, outcome="no-door",
                                  lines=("no-door: no connector identity is set",
                                         "set one"))
        return self._approval(row, outcome="asked", lines=(f"request {rid}: sent to "
                                                           "claude-app",))

    def answer(self, rid, word, words=None, *, by="claude-app", reply="4611686018427387901"):
        import time

        row = self.rows[rid]
        row.update(state="allowed" if word == "yes" else "refused", answer=words or word,
                   by=by, reply=reply, at="2026-12-24T10:00:00.000000Z", given=time.time())

    def age(self, rid, seconds=None):
        row = self.rows[rid]
        back = self.WAIT_S + 60 if seconds is None else seconds
        row["asked"] -= back
        if "given" in row:
            row["given"] -= back

    def _row(self, module, rid):
        row = self.rows.get(rid)
        return row if row is not None and row["module"] == module else None

    def _unknown(self, module, rid, outcome):
        from types import SimpleNamespace

        return SimpleNamespace(id=rid, module=module, state="unknown", outcome=outcome,
                               stopped="unknown" if outcome == "refused" else None,
                               digest=None, question=None, words=None, reply=None, by=None,
                               at=None, lines=(f"{module} has no request {rid}",))

    def read_approval(self, module, rid):
        self.calls.append(("read", module, rid))
        row = self._row(module, rid)
        if row is None:
            return self._unknown(module, rid, "read")
        return self._approval(row, outcome="read")

    def use_approval(self, module, rid, digest):
        self.calls.append(("use", module, rid))
        row = self._row(module, rid)
        if row is None:
            return self._unknown(module, rid, "refused")
        state = self._state(row)
        if state != "allowed":
            return self._approval(row, outcome="refused", stopped=state)
        if row["digest"] != digest:
            return self._approval(row, outcome="refused", stopped="other-digest")
        row["used"] = True
        return self._approval(row, outcome="used")

    def free_approval(self, module, rid):
        self.calls.append(("free", module, rid))
        row = self._row(module, rid)
        if row is None:
            return self._unknown(module, rid, "refused")
        if not row.get("used"):
            return self._approval(row, outcome="refused", stopped="unused")
        row["used"] = False
        return self._approval(row, outcome="freed")

    def end_approval(self, module, rid, why):
        self.calls.append(("end", module, rid))
        row = self._row(module, rid)
        if row is None:
            return self._unknown(module, rid, "refused")
        if self._state(row) not in ("asked", "untold", "allowed"):
            return self._approval(row, outcome="refused", stopped=self._state(row))
        row.update(state="ended", why=why)
        return self._approval(row, outcome="ended")


@pytest.fixture
def config_file(tmp_path):
    """The path of a browsers config file in the test's own folder, not yet written."""
    return tmp_path / "config" / "browsers" / "config.toml"


@pytest.fixture
def places_env(tmp_path):
    """An environment whose home and folder variables point into the test's own folder."""
    home = tmp_path / "home"
    return {"HOME": str(home), "USERPROFILE": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "XDG_DATA_HOME": str(home / ".local" / "share")}


@pytest.fixture
def write_config(config_file):
    """Writes the text it is given to `config_file` and returns the path."""
    def write(text: str):
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(text, encoding="utf-8")
        return config_file
    return write


@pytest.fixture
def store_root(tmp_path):
    """An absolute folder, made up for the test, that profiles' stores sit under."""
    root = tmp_path / "stores"
    root.mkdir()
    return root


@pytest.fixture
def make_store():
    """The function `lay_out_store`."""
    return lay_out_store


def lay_out_store(store_dir, profiles=None, *, info=None, local_state=True):
    """Lays out a made-up browser store at `store_dir`: each user folder `profiles` names,
    with a `Preferences` listing the gaia ids it maps to, and a `Local State` whose
    `profile.info_cache` names `info` (the folders themselves by default). No real
    store's files are copied; returns the folder."""
    import json
    from pathlib import Path

    store_dir = Path(store_dir)
    store_dir.mkdir(parents=True, exist_ok=True)
    profiles = {"Default": []} if profiles is None else profiles
    for name, gaias in profiles.items():
        (store_dir / name).mkdir(parents=True, exist_ok=True)
        accounts = [{"gaia": gaia, "email": f"{gaia}@example.test"} for gaia in gaias]
        (store_dir / name / "Preferences").write_text(json.dumps({"account_info": accounts}),
                                                   encoding="utf-8")
    if local_state:
        names = list(profiles) if info is None else info
        (store_dir / "Local State").write_text(json.dumps({"profile": {"info_cache": {
            name: {} for name in names}}}), encoding="utf-8")
    return store_dir


@pytest.fixture
def account_places(tmp_path):
    """browsers' places for a made-up account whose home is under the test's folder."""
    from moxi_browsers import places

    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


@pytest.fixture
def guarded(account_places, make_store):
    """The profile-open guard over the made-up account, with one registered profile,
    `work`, whose store is `home/stores/work`: a function of a shell command (or `input`)
    that gives `guard.decide`'s refusal, or None. A call's harness, tool, working directory
    and session are its keywords; `associations` maps an MCP server to a profile."""
    import importlib
    import json

    from moxi_browsers import guard

    home = account_places.home
    store = make_store(home / "stores" / "work", {"Default": []})
    account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
    account_places.config_file.write_text(
        "[profiles.work]\nengine = \"chrome\"\n"
        f"dir = {json.dumps(str(store))}\nsites = [\"example.com\"]\n", encoding="utf-8")
    tool_call = importlib.import_module("moxi_turns.guards").ToolCall

    def decide(command=None, *, harness="claude", tool="Bash", cwd=None, session="s-1",
               associations=None, **tool_input):
        if command is not None:
            tool_input["command"] = command
        call = tool_call(harness=harness, session_id=session, agent_id=None, tool=tool,
                         input=tool_input, cwd=str(cwd or home / "work"))
        return guard.decide(call, places=account_places, associations=associations)

    def register(name, store_dir, engine="chrome"):
        """Registers one more profile, `name`, whose store is `store_dir`."""
        with account_places.config_file.open("a", encoding="utf-8") as fh:
            fh.write(f"\n[profiles.{name}]\nengine = {json.dumps(engine)}\n"
                     f"dir = {json.dumps(str(store_dir))}\nsites = [\"example.com\"]\n")

    decide.home = home
    decide.store = store
    decide.places = account_places
    decide.register = register
    return decide


_SITE = '''import os

_HOME = os.environ.get("BROWSERS_SHIM_TEST_ACCOUNT")
if _HOME:
    from moxi_browsers import places as _places

    def _account():
        if os.name == "nt":
            return _places.Account(home=_HOME,
                                   roaming=os.path.join(_HOME, "AppData", "Roaming"),
                                   local=os.path.join(_HOME, "AppData", "Local"))
        return _places.Account(home=_HOME)

    _places.account = _account
'''


@pytest.fixture
def shim_env(account_places, tmp_path):
    """The environment a shim run in a child process needs to be judged on the made-up
    account: a `sitecustomize` on `PYTHONPATH` that hands `places.account` that account,
    which the child would otherwise read from the system."""
    import os

    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "sitecustomize.py").write_text(_SITE, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(site_dir), *filter(None, [os.environ.get("PYTHONPATH")])])
    env["BROWSERS_SHIM_TEST_ACCOUNT"] = str(account_places.home)
    return env
