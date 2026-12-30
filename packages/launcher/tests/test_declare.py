"""`moxi launcher declare`: the name's facts, the owner, the refusals, the record, the rule
lines, and the declarations table's listing and prune."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from moxi import exit as codes

from moxi_launcher import cli, declare, identity, presets, settings, store

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


class DaemonError(Exception):
    pass


def comms(states=None, *, asked=None, raises=None):
    """A stand-in for comms' API: `states` maps a qualified name to its state (free when
    missing), `asked` collects each (name, scope) asked, `raises` is raised for every
    name."""
    states = states or {}

    def identity_state(name, scope=None):
        if asked is not None:
            asked.append((name, scope))
        if raises is not None:
            raise raises
        qualified = identity.shown(name, scope)
        state = states.get(qualified, "free")
        holder = SimpleNamespace(adapter="claude", session_id=SID) if state == "held" else None
        return SimpleNamespace(state=state, qualified=qualified, holder=holder,
                               module="mail" if state == "reserved" else None,
                               reason="comms is down" if state == "offline" else None,
                               registered=False)

    return SimpleNamespace(identity_state=identity_state, DaemonError=DaemonError)


def launched(request_id, *, identity_name=None, scope=None, seat=None):
    conn = store.connect()
    try:
        store.insert(conn, request_id=request_id, by="ann", harness="claude",
                     target="terminal", cwd="/work", values={}, argv=["claude"], env={},
                     posture="", session_id=f"{request_id}-0000-4000-8000-000000000000",
                     identity=identity_name, scope=scope,
                     preset_kind="seat" if seat else None, preset_name=seat)
    finally:
        conn.close()


def declared(name="ops-helper", *, owner="none", kind="one-off", api=False, seats=(),
             rules=(), env=None, **kwargs):
    return declare.declare(name, owner=owner, kind=kind, comms=api,
                           seats=lambda: {s: object() for s in seats}, rules=rules,
                           env=env, **kwargs)


def rows():
    conn = store.connect()
    try:
        return store.declarations_log(conn)
    finally:
        conn.close()


# -- the name's facts ----------------------------------------------------------------------


def test_a_free_name_never_launched_is_new_and_gets_a_mark():
    done = declared(api=comms())
    assert done.row.new and not done.row.seat and done.row.comms == "free"
    assert done.lines[:2] == [
        "declare ops-helper",
        "  name: new (no launch has used it); no seat ops-helper in presets.toml; "
        "comms: free"]
    assert done.lines[-1] == f"--declaration {done.row.declaration_id}"
    assert len(done.row.declaration_id) == 12
    int(done.row.declaration_id, 16)
    assert rows() == [done.row]


def test_a_seat_never_launched_reads_new():
    done = declared("infra-lead", kind="lead", api=comms(), seats=("infra-lead",))
    assert done.row.new and done.row.seat
    assert "seat infra-lead is in presets.toml" in done.lines[1]


def test_the_queue_records_only_the_lane_facts_and_job_ownership():
    done = declare.declare_queued(
        "worker-b", owner="queue-lead", by="builder",
        seats=lambda: {"worker-b": object()})
    assert (done.name, done.owner, done.kind, done.actor) == (
        "worker-b", "queue-lead", "one-off", "builder")
    assert done.seat and done.new
    assert (done.comms, done.actor_request_id, done.approved, done.request_id) == (
        None, None, None, None)
    assert rows() == [done]


def test_a_name_a_launch_used_is_not_new():
    launched("r1", identity_name="ops-helper")
    launched("r2", seat="docs-lead")
    assert not declared(api=comms()).row.new
    done = declared("docs-lead", api=comms(), seats=("docs-lead",))
    assert not done.row.new
    assert done.lines[1].startswith("  name: a launch has used it;")


def test_a_scoped_name_is_new_while_the_same_name_launched_in_another_scope():
    launched("r1", identity_name="ops-helper", scope="b")
    launched("r2", identity_name="ops-helper")
    assert declared("ops-helper@a", api=comms()).row.new
    assert not declared("ops-helper@b", api=comms()).row.new


def test_a_scoped_name_is_asked_of_comms_as_a_launch_with_that_scope_asks_it():
    # The name splits at its `@` as `identity.shown` joins it, so a declaration of
    # `ops-helper@a` asks comms what a launch with identity ops-helper, scope a asks, and
    # matches the launch log however its identity and scope were typed.
    asked = []
    done = declared("ops-helper@a", api=comms(asked=asked))
    assert asked == [("ops-helper", "a")]
    assert identity.shown(*declare.split("ops-helper@a")) == "ops-helper@a"
    launched("r1", identity_name="ops-helper@a")
    assert not declared("ops-helper@a", api=comms()).row.new
    assert done.row.name == "ops-helper@a"


@pytest.mark.parametrize("state, code", [("held", "identity-taken"),
                                         ("reserved", "identity-taken"),
                                         ("retired", "identity-taken")])
def test_a_taken_name_is_refused_with_no_mark(state, code):
    with pytest.raises(identity.IdentityTaken) as caught:
        declared(api=comms({"ops-helper": state}))
    assert caught.value.code == code and caught.value.exit_code == codes.REFUSED
    if state == "held":
        assert "held by" in caught.value.problem
    assert rows() == []


def test_a_name_comms_refuses_is_refused():
    with pytest.raises(identity.IdentityRefused) as caught:
        declared(api=comms(raises=ValueError("not a name")))
    assert caught.value.exit_code == codes.REFUSED
    assert rows() == []


@pytest.mark.parametrize("api", [comms({"ops-helper": "offline"}),
                                 comms(raises=DaemonError("garbled"))])
def test_comms_offline_or_unreadable_is_a_try_again_with_no_mark(api):
    with pytest.raises(identity.Refused) as caught:
        declared(api=api)
    assert caught.value.exit_code == codes.TEMPFAIL
    assert rows() == []


@pytest.mark.parametrize("api", [False, SimpleNamespace()])
def test_without_comms_the_state_reads_absent_and_nothing_is_refused_on_it(api):
    done = declared(api=api)
    assert done.row.comms is None and done.data["comms"] == "absent"
    assert done.lines[1].endswith("comms: absent")


# -- the owner -----------------------------------------------------------------------------


def test_an_owner_no_one_knows_is_refused():
    with pytest.raises(declare.UnknownOwner) as caught:
        declared(owner="ghost-lead", api=comms())
    assert caught.value.exit_code == codes.REFUSED and "ghost-lead" in caught.value.problem
    assert rows() == []


def test_owner_none_a_seat_a_launched_name_and_a_standing_name_pass():
    launched("r1", identity_name="old-lead")
    api = comms({"standing-lead": "standing"})
    assert declared(owner="none", api=api).lines[3] == "  owner: none"
    assert declared(owner="ops-lead", api=api, seats=("ops-lead",)).row.owner == "ops-lead"
    assert declared(owner="old-lead", api=api).row.owner == "old-lead"
    assert declared(owner="standing-lead", api=api).row.owner == "standing-lead"


def test_a_running_owner_other_than_the_name_gets_the_hand_over_line():
    done = declared(owner="ops-lead", api=comms({"ops-lead": "held"}))
    assert done.owner_running
    assert done.lines[3] == ("  owner: ops-lead is running; hand the work to it instead, "
                             "unless ops-helper is a second agent under it")


def test_without_comms_the_owner_is_read_from_the_seats_and_the_launch_log():
    launched("r1", seat="ops-lead")
    assert declared(owner="ops-lead").row.owner == "ops-lead"
    with pytest.raises(declare.UnknownOwner):
        declared(owner="ghost-lead")


def test_a_bad_kind_is_a_bad_argument():
    with pytest.raises(declare.BadKind) as caught:
        declared(kind="worker")
    assert caught.value.exit_code == codes.USAGE


# -- the rule lines and the record ---------------------------------------------------------


def test_the_rule_lines_print_as_written_after_the_kind():
    done = declared(rules=("A lead is <lane>-lead.", "  indented as typed"))
    assert done.lines[4:] == ["  kind: one-off", "rules:", "  A lead is <lane>-lead.",
                              "    indented as typed",
                              f"--declaration {done.row.declaration_id}"]


def test_nothing_prints_under_empty_rules():
    done = declared()
    assert "rules:" not in done.lines
    assert done.lines[-2:] == ["  kind: one-off", f"--declaration {done.row.declaration_id}"]


def test_the_rules_come_from_the_setting(monkeypatch):
    monkeypatch.setattr(settings, "current", lambda: {"declare.rules": ["one rule"],
                                                      "declare.new_name": "note",
                                                      "declare.names": []})
    done = declare.declare("ops-helper", owner="none", kind="lead", comms=False,
                           seats=lambda: {})
    assert done.rules == ("one rule",)


def test_the_record_holds_who_declared_and_from_which_launch():
    done = declared(env={**os.environ, "MOXI_LAUNCHER_REQUEST": "r-parent"})
    assert done.row.actor_request_id == "r-parent"
    assert done.row.request_id is None and done.row.used_at is None


# -- a new name: declare.new_name ---------------------------------------------------------

NOTE_LINE = "  note: ops-helper has never launched; test it against the rules below"


def test_a_new_name_gets_the_mark_and_the_note_under_the_shipped_default():
    assert settings.current()["declare.new_name"] == "note"
    done = declared()
    assert done.lines[2] == NOTE_LINE
    assert done.lines[-1] == f"--declaration {done.row.declaration_id}"
    assert done.data["note"] == NOTE_LINE.removeprefix("  note: ")


def test_a_launched_name_gets_no_note():
    launched("r1", identity_name="ops-helper")
    done = declared(new_name="note")
    assert not any(line.startswith("  note:") for line in done.lines)
    assert done.data["note"] is None


def test_under_approval_a_new_name_without_a_pointer_is_refused_and_nothing_recorded():
    with pytest.raises(declare.NeedsApproval) as caught:
        declared("infra-lead", new_name="approval")
    assert caught.value.exit_code == codes.REFUSED
    assert str(caught.value) == (
        "infra-lead has never launched; declare.new_name asks for --approved POINTER "
        "(comms:<id> or <session>@<UTC time>) naming where it was agreed")
    assert rows() == []


@pytest.mark.parametrize("pointer", ["comms:4521", "planner@2026-11-26T14:05Z",
                                     "build-lead@2026-11-26T14:05:09.25Z"])
def test_under_approval_a_new_name_with_a_pointer_gets_the_mark_and_keeps_it(pointer):
    done = declared(new_name="approval", approved=pointer)
    assert done.row.approved == pointer and rows()[0].approved == pointer
    assert not any(line.startswith("  note:") for line in done.lines)
    assert done.lines[-1] == f"--declaration {done.row.declaration_id}"


def test_under_approval_a_launched_name_needs_no_pointer():
    launched("r1", identity_name="ops-helper")
    done = declared(new_name="approval")
    assert done.row.approved is None and not done.row.new


@pytest.mark.parametrize("new_name", ["note", "approval"])
@pytest.mark.parametrize("pointer", ["yes", "comms:", "comms:12a", "planner@yesterday",
                                     "planner@2026-11-26 14:05Z", "@2026-11-26T14:05Z",
                                     "planner@2026-11-26T14:05",
                                     "ops-lead@a@2026-11-26T14:05Z"])
def test_a_malformed_pointer_is_a_bad_argument_under_either_value(new_name, pointer):
    with pytest.raises(declare.BadPointer) as caught:
        declared(new_name=new_name, approved=pointer)
    assert caught.value.exit_code == codes.USAGE
    assert rows() == []


def test_the_new_name_rule_comes_from_the_setting(monkeypatch):
    monkeypatch.setattr(settings, "current", lambda: {"declare.rules": [],
                                                      "declare.new_name": "approval",
                                                      "declare.names": []})
    with pytest.raises(declare.NeedsApproval):
        declare.declare("ops-helper", owner="none", kind="lead", comms=False,
                        seats=lambda: {})


# -- the command ---------------------------------------------------------------------------


def run(argv, capsys):
    code = cli.main(argv)
    seen = capsys.readouterr()
    return code, seen.out, seen.err


@pytest.fixture
def no_comms(monkeypatch):
    monkeypatch.setattr(presets, "comms_api", lambda: None)


def test_the_command_prints_the_step_and_the_json(no_comms, capsys):
    code, out, _ = run(["declare", "ops-helper", "--owner", "none", "--kind", "lead"], capsys)
    assert code == codes.OK
    lines = out.splitlines()
    assert lines[0] == "declare ops-helper" and lines[-1].startswith("--declaration ")
    code, out, _ = run(["declare", "ops-helper", "--owner", "none", "--kind", "one-off",
                        "--json"], capsys)
    data = json.loads(out)
    assert data["outcome"] == "declared" and data["new"] and data["comms"] == "absent"


def test_the_command_refuses_an_unknown_owner_with_exit_3(no_comms, capsys):
    code, out, err = run(["declare", "ops-helper", "--owner", "ghost", "--kind", "lead"],
                         capsys)
    assert code == codes.REFUSED and out == "" and "[unknown-owner]" in err


def test_the_command_passes_approved_on_and_refuses_without_it(no_comms, capsys):
    from moxi import cli as core_cli

    assert core_cli.main(["config", "set", "launcher", "declare.new_name",
                          "approval"]) == 0
    capsys.readouterr()
    code, out, err = run(["declare", "ops-helper", "--owner", "none", "--kind", "lead"],
                         capsys)
    assert code == codes.REFUSED and out == "" and "[needs-approval]" in err
    assert "--approved POINTER" in err
    code, out, _ = run(["declare", "ops-helper", "--owner", "none", "--kind", "lead",
                        "--approved", "comms:4521", "--json"], capsys)
    assert code == codes.OK and json.loads(out)["approved"] == "comms:4521"
    code, out, _ = run(["declare", "ops-helper", "--owner", "none", "--kind", "lead",
                        "--approved", "soon"], capsys)
    assert code == codes.USAGE and out == ""


def test_the_command_takes_only_the_two_kinds(no_comms, capsys):
    with pytest.raises(SystemExit) as caught:
        cli.main(["declare", "ops-helper", "--owner", "none", "--kind", "worker"])
    assert caught.value.code == codes.USAGE


def test_log_lists_declarations_newest_first(no_comms, capsys):
    first = declared("one-helper")
    second = declared("two-helper")
    code, out, _ = run(["log", "--table", "declarations"], capsys)
    lines = out.splitlines()
    assert second.row.declaration_id in lines[0] and first.row.declaration_id in lines[1]
    assert lines[0].endswith("unused") and "two-helper (one-off, new)" in lines[0]
    code, out, _ = run(["log", "--table", "declarations", "--json"], capsys)
    assert [json.loads(line)["name"] for line in out.splitlines()] == ["two-helper",
                                                                       "one-helper"]


def test_the_prune_drops_unused_declarations_past_keep_days_and_keeps_used_ones(tmp_path):
    old = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = store.connect()
    try:
        store.add_declaration(conn, name="a", by="ann", owner="none", kind="lead",
                              seat=False, new=True, at=old, declaration_id="aaaaaaaaaaaa")
        store.add_declaration(conn, name="b", by="ann", owner="none", kind="lead",
                              seat=False, new=True, declaration_id="bbbbbbbbbbbb")
        store.add_declaration(conn, name="c", by="ann", owner="none", kind="lead",
                              seat=False, new=True, approved="comms:7", at=old,
                              declaration_id="cccccccccccc")
        store.insert(conn, request_id="r-c", by="ann", harness="claude", target="terminal",
                     cwd=str(tmp_path), values={}, argv=["claude"], env={}, posture="",
                     session_id=SID, identity="c", declaration="cccccccccccc", at=old)
        gone = store.prune(conn, 30)
        assert gone["declarations"] == 1
        assert [d.declaration_id for d in store.declarations_log(conn)] == [
            "bbbbbbbbbbbb", "cccccccccccc"]
        used = store.get_declaration(conn, "cccccccccccc")
        assert (used.request_id, used.approved) == ("r-c", "comms:7")
        assert store.get(conn, "r-c").declaration == "cccccccccccc"
    finally:
        conn.close()


# -- the allow list ------------------------------------------------------------------------


class Door:
    """comms at interface 9 as far as `declare` sends a request through it."""

    def __init__(self):
        self.sent = []
        self.Sender = SimpleNamespace(session=lambda: "session")

    def caller_identity(self, env=None):
        return "asker-a"

    def chat_link(self, identity=None):
        return SimpleNamespace(identity="claude-app")

    def send(self, sender, to, text, *, posture, reply_to=None, **kwargs):
        self.sent.append((to, posture))
        return SimpleNamespace(message_id="4611686018427387905", outcome="sent", refusal=None)

    def ring_chat(self, *, by, what, identity=None):
        return SimpleNamespace(state="rung", why="", wait_s=None)


@pytest.fixture
def listing(monkeypatch, no_comms):
    from moxi.paths import Layout

    from moxi_launcher import allow

    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[allow]\nenabled = true\nagents = ["ops-lead"]\n', encoding="utf-8")
    monkeypatch.setattr(allow, "_WHO", allow.Who("claude"))
    return allow


def test_an_unlisted_name_prints_the_held_line_before_the_mark(listing, monkeypatch,
                                                               capsys):
    door = Door()
    monkeypatch.setattr(listing, "comms_api", lambda: (door, ""))
    code, out, err = run(["declare", "ops-helper", "--owner", "none", "--kind", "one-off"],
                         capsys)
    assert code == codes.OK and err == ""
    lines = out.splitlines()
    assert lines[-3] == ("held: ops-helper is not on the allow list; the request went to "
                         "claude-app as comms:4611686018427387905; launch with this mark "
                         "once the answer is yes")
    assert lines[-2] == "  the chat was rung"
    assert lines[-1].startswith("--declaration ") and door.sent == [("claude-app", "open")]
    code, out, _ = run(["declare", "ops-lead", "--owner", "none", "--kind", "one-off",
                        "--json"], capsys)
    data = json.loads(out)
    assert data["allow"] == "listed" and "held" not in data


def test_with_no_door_the_declaration_is_refused_and_kept_untold(listing, monkeypatch,
                                                                 capsys):
    monkeypatch.setattr(listing, "comms_api", lambda: (None, "comms is not installed"))
    code, out, err = run(["declare", "ops-helper", "--owner", "none", "--kind", "one-off"],
                         capsys)
    assert code == codes.REFUSED and out == "" and "[no-door]" in err
    [row] = rows()
    assert row.allow == "untold" and "comms is not installed" in row.allow_why
    assert f"--declaration {row.declaration_id}" in err
