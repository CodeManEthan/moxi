"""The NOTE a send that carries the operator's words gets when they won't count as the
operator's: asked at the send, with the sender's name and the tier it has now, of the
test `api.operator_words` reads by. The message goes out all the same; where the test
can't be asked (a binding history that can't be read), there is no NOTE. By the command
(`--message-file`, `--check`) and by comms' tools alike."""

from __future__ import annotations

import json
import sqlite3

import pytest
from conftest import projects_root, warm_session, write_config

from moxi_comms import api, attribution, directory, message_file, name_holders, sending
from moxi_comms.mcp import tokens
from moxi_comms.mcp import tools as mcp_tools
from moxi_comms.paths import comms_db

APP, RELAY = "claude-app", "relay"
PLANNER = "planner@proj-a"
CLAIM = "note-planner-1"
SAID = ["Yes, B first."]
NOTE = "NOTE: these words won't count as the operator's: "


@pytest.fixture
def backend():
    return "local"


@pytest.fixture
def reviewer(rig):
    return rig.shim(name="reviewer", scope="proj-a")


def _store(sql: str, *params) -> None:
    conn = directory.connect(comms_db())
    try:
        with conn:
            conn.execute(sql, params)
    finally:
        conn.close()


def stand(name: str, scope: str = "global") -> None:
    _store("INSERT INTO identities(name, scope, status, created_at, kind) "
           "VALUES (?, ?, 'active', '2026-01-01T00:00:00+00:00', 'agent')", name, scope)


def relays(*names) -> None:
    listed = ", ".join(f'"{name}"' for name in names)
    write_config(None, f"[words]\nfrom = [{listed}]\n")


def held(rig, name: str):
    """A session holding the global `name`, bound without the connector module, so a
    name the connector acts for binds too."""
    with pytest.MonkeyPatch.context() as absent:
        absent.setattr(name_holders, "connector_installed", lambda: False)
        return rig.shim(name=name, global_=True)


def file_send(rig, tmp_path, *, check=False, **who):
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"mark": message_file.MARK, "text": "B.", "said": SAID}),
                    encoding="utf-8")
    argv = ["send", "--posture", "none", "reviewer@proj-a", "--message-file", str(path)]
    return rig.cli(argv + (["--check"] if check else []), **who)


def notes(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith(NOTE)]


# --------------------------------------------------------------------------- the command

@pytest.mark.parametrize("check", [False, True])
def test_an_agents_words_get_the_note_and_go_out(rig, reviewer, tmp_path, check):
    before = len(rig.record.history(rig.names_channel))
    code, out = file_send(rig, tmp_path, check=check, name="planner", scope="proj-a")
    assert code == 0, out
    assert notes(out) == [f"{NOTE}{PLANNER} sent it, and only {APP} may carry the "
                          "operator's words. Point at a message of theirs."], out
    assert len(rig.record.history(rig.names_channel)) == before + (0 if check else 1)


def test_a_standing_name_in_words_from_gets_no_note(rig, reviewer, tmp_path):
    relays(RELAY)
    stand(RELAY)
    held(rig, RELAY)
    code, out = file_send(rig, tmp_path, name=RELAY)
    assert code == 0, out
    assert notes(out) == [], out
    (sent,) = [line for line in out.splitlines() if line.startswith("sent ")]
    got = api.operator_words(sent.split()[1])
    assert (got.said, got.why) == (tuple(SAID), None), "the reader counts them too"


def test_a_name_in_words_from_that_doesnt_stand_gets_the_note(rig, reviewer, tmp_path):
    relays(RELAY)
    held(rig, RELAY)
    code, out = file_send(rig, tmp_path, name=RELAY)
    assert code == 0, out
    (note,) = notes(out)
    assert note.startswith(f"{NOTE}{RELAY} was not bound as a standing identity"), note


def test_the_connectors_name_gets_no_note(rig, reviewer, tmp_path):
    stand(APP)
    held(rig, APP)
    code, out = file_send(rig, tmp_path, name=APP)
    assert code == 0, out
    assert notes(out) == [], out


def test_the_operators_terminal_gets_no_note(rig, reviewer, tmp_path):
    code, out = file_send(rig, tmp_path, env={"MOXI_COMMS_OPERATOR":
                                              rig.prov.operator_user_id})
    assert code == 0, out
    assert notes(out) == [], out


def test_a_history_that_cant_be_read_gives_no_note(rig, reviewer, tmp_path, monkeypatch):
    def unreadable(*_a, **_k):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(attribution, "tier_at", unreadable)
    code, out = file_send(rig, tmp_path, name="planner", scope="proj-a")
    assert code == 0, out
    assert notes(out) == [] and "NOTE" not in out, out


def test_a_send_without_words_gets_no_note(rig, reviewer):
    code, out = rig.cli(["send", "--posture", "none", "reviewer@proj-a", "plain"],
                        name="planner", scope="proj-a")
    assert code == 0 and "NOTE" not in out, out


# --------------------------------------------------------------------------- the tools

@pytest.fixture
def tools(rig):
    return mcp_tools.Tools(rig.daemon)


def _bind_planner(bind_answered):
    client, _answer = bind_answered(
        name="planner", scope="proj-a", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim=CLAIM)
    client.mcp_token(tokens.digest(tokens.mint()))


def tool_send(tools, **kw):
    params = {"to": ["reviewer@proj-a"], "text": "B.", "posture": "none", "expires": None,
              "interrupt": False, "reply_to": None, "new": False, "new_name": False,
              "words": SAID, "asked": None}
    params.update(kw)
    got = tools.send(PLANNER, CLAIM, params)
    assert not got.is_error, got.content[0].text
    return got.content[0].text


def test_the_tools_give_an_agents_words_the_note(rig, reviewer, tools, bind_answered):
    _bind_planner(bind_answered)
    text = tool_send(tools)
    assert f"{NOTE}{PLANNER} sent it, and only {APP} may carry" in text, text
    assert "NOTE" not in tool_send(tools, words=None)


def test_the_tools_give_a_standing_relay_no_note(rig, reviewer, tools, bind_answered):
    relays(PLANNER)
    stand("planner", "proj-a")
    _bind_planner(bind_answered)
    assert rig.daemon.bindings[PLANNER].tier == "standing"
    text = tool_send(tools)
    assert NOTE not in text, text


def test_the_note_asks_the_reader_test_imported_when_it_is_asked(monkeypatch):
    """The one place a send asks the test: `_words_note` imports it from the api when it
    runs, so the send follows the test wherever the api takes it from."""
    import inspect

    source = inspect.getsource(sending._words_note)
    assert "from .api import _tier_at, _words_refusal" in source
    asked = []
    monkeypatch.setattr(api, "_words_refusal", lambda *a: asked.append(a) or "why not")
    monkeypatch.setattr(api, "_tier_at", lambda name, at: "standing")
    ctx = sending.Context(env={})
    args = type("Args", (), {"words": SAID, "asked": None})()
    sender = sending.SenderIdentity.for_agent("planner", "proj-a")
    assert sending._words_note(args, ctx, sender, operator=False) == f"{NOTE}why not"
    (call,) = asked
    assert call[:3] == (PLANNER, "standing", attribution.VERIFIED)
