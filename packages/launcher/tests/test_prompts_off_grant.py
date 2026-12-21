"""The prompts-off grant: an unattended ACP launch whose preset sets the mode where the
harness asks nobody runs without `--off-posture` only where turns' profile, the system,
the row's source, the page's mark and the guard table all allow it; the host then gets
`--needs-guards`, which the row records and a replay passes again."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from moxi_launcher import api, compose, job, pagehandlers, presets, rotation
from moxi_launcher.compose import Context
from moxi_launcher.presets import Request

from test_presets import only, write

HOST = "/env/bin/moxi-turns-acp-host"
#: Absolute on every system: on Windows a path from the root takes this drive.
WORK = os.path.abspath("/work")
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


def profile(**fields):
    base = {"pre_tool_complete": True, "prompts_off_proved": True,
            "hooks": SimpleNamespace(systems=(sys.platform,)),
            "no_ask_modes": ("autopilot", "allow-all")}
    base.update(fields)
    return SimpleNamespace(**base)


@pytest.fixture
def turns(monkeypatch):
    """A turns whose Copilot profile passes every harness condition, and a guard table
    with one call-step guard that judges its calls at the hook."""
    state = SimpleNamespace(profile=profile(), judging=("turns.shell",), asks_only=(),
                            asked=[])
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: state.profile)
    monkeypatch.setattr(presets, "acp_host", lambda: HOST)

    def call_guards(harness, env):
        state.asked.append(harness)
        return SimpleNamespace(judging=state.judging, asks_only=state.asks_only)

    monkeypatch.setattr(presets, "_call_guards", call_guards)
    return state


PRESET = '[seat.q]\nharness = "copilot"\ntarget = "acp"\nsession_mode = "allow-all"\n'


def resolve(text: str = PRESET, **request):
    found = presets.read(write(text))
    request.setdefault("cwd", WORK)
    request.setdefault("seat", "q")
    return presets.resolve(Request(**request), presets=found, available=only("turns"))


def test_the_no_ask_row_is_the_acp_mode_row_at_a_mode_where_nothing_asks(turns):
    asks = {"target": "acp", "session_mode": "agent"}
    assert presets.no_ask_row("copilot", {**asks, "session_mode": "autopilot"}) \
        == "session_mode"
    assert presets.no_ask_row("copilot", asks) is None
    assert presets.no_ask_row("copilot", {"target": "slot", "session_mode": "allow-all"}) \
        is None
    assert presets.no_ask_row("codex", {"target": "acp", "access_mode": "allow-all"}) \
        == "access_mode"
    turns.profile = profile(no_ask_modes=())
    assert presets.no_ask_row("copilot", {**asks, "session_mode": "allow-all"}) is None


def test_a_granted_launch_runs_without_off_posture_and_needs_guards(turns):
    got = resolve()
    assert got.values["session_mode"] == "allow-all"
    assert got.needs_guards and not got.off_posture
    assert got.values_json()["needs_guards"] is True
    assert turns.asked == ["copilot"]


def test_an_off_posture_launch_is_not_judged_by_the_grant(turns):
    got = resolve(off_posture=True)
    assert got.off_posture and not got.needs_guards
    assert "needs_guards" not in got.values_json()
    assert turns.asked == []


@pytest.mark.parametrize(("change", "said"), [
    ({"pre_tool_complete": False}, "pre-tool hook wasn't shown to see every call"),
    ({"prompts_off_proved": False}, "tests haven't shown copilot's guards"),
    ({"hooks": SimpleNamespace(systems=("no-such-system",))}, "no hook path on this system"),
    ({"hooks": None}, "no hook path on this system"),
])
def test_a_harness_condition_that_fails_is_named_with_the_guard_reason(turns, change, said):
    turns.profile = profile(**change)
    with pytest.raises(presets.OffPosture) as caught:
        resolve()
    assert caught.value.row == "session_mode"
    assert said in caught.value.problem
    assert "guards that cover its calls (turns.shell) wouldn't see every call" \
        in caught.value.problem


def test_the_guard_reason_is_left_out_where_no_guard_covers_the_harness(turns):
    turns.profile, turns.judging = profile(prompts_off_proved=False), ()
    with pytest.raises(presets.OffPosture) as caught:
        resolve()
    assert "wouldn't see every call" not in caught.value.problem


def test_a_typed_mode_is_not_granted(turns):
    with pytest.raises(presets.OffPosture, match="the mode is typed, and only a preset's"):
        resolve('[seat.q]\nharness = "copilot"\ntarget = "acp"\n',
                typed={"session_mode": "allow-all"})


def test_a_launch_from_the_page_is_not_granted(turns):
    with pytest.raises(presets.OffPosture, match="launched from the launcher page"):
        resolve(from_page=True)
    assert resolve(from_page=True, off_posture=True).values["session_mode"] == "allow-all"


def test_a_launch_with_no_call_step_guard_is_not_granted(turns):
    turns.judging = ()
    with pytest.raises(presets.OffPosture, match="no call-step guard covers copilot's calls"):
        resolve()


def test_a_guard_by_kind_alone_on_a_hook_with_no_kind_is_not_granted(turns):
    turns.judging, turns.asks_only = (), ("rounds.edit",)
    with pytest.raises(presets.OffPosture) as caught:
        resolve()
    assert "rounds.edit name only ACP kinds of call" in caught.value.problem


def test_a_turns_without_the_guard_table_is_not_granted(turns, monkeypatch):
    monkeypatch.setattr(presets, "_call_guards", lambda _harness, _env: None)
    with pytest.raises(presets.OffPosture, match="no guard table"):
        resolve()


def test_every_other_posture_row_off_its_default_still_needs_off_posture(turns):
    values = {"target": "acp", "session_mode": "allow-all", "approval_judge": "off"}
    sources = dict.fromkeys(values, presets.PRESET)
    with pytest.raises(presets.OffPosture) as caught:
        presets._check_posture_rows("muse", values, sources, {}, off_posture=False)  # noqa: SLF001
    assert caught.value.row == "approval_judge" and caught.value.why is None
    assert presets._check_posture_rows(  # noqa: SLF001
        "muse", {**values, "approval_judge": "on"}, sources, {}, off_posture=False) is True


def test_a_granted_launch_passes_the_host_needs_guards_and_records_it(turns):
    got = resolve()
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", moxi="moxi",
                  acp_host=HOST, acp_needs_guards=True, chosen=frozenset(got.chosen))
    composed = compose.compose(dict(got.values_json()), ctx)
    assert "--needs-guards" in composed.argv
    assert composed.values["needs_guards"] is True
    plain = compose.compose(dict(got.values_json()),
                            Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                                    moxi="moxi", acp_host=HOST))
    assert "--needs-guards" not in plain.argv


def stored_row(request_id="r1"):
    from moxi_launcher import store

    conn = store.connect()
    try:
        return store.insert(conn, request_id=request_id, by="ann", harness="copilot",
                            target="acp", cwd=WORK,
                            values={"mode": "acp", "harness": "copilot", "target": "acp",
                                    "cwd": WORK, "off_posture": False,
                                    "needs_guards": True, "session_mode": "allow-all"},
                            argv=[HOST, "--harness", "copilot"], env={}, posture="",
                            session_id=SID).row
    finally:
        conn.close()


@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
def test_a_replay_carries_the_needs_guards_mark_without_judging_again(turns, kind,
                                                                      monkeypatch):
    from moxi_launcher import store

    # The replay works its mode out again for the modules installed now; turns is one,
    # whatever the test's own environment has installed.
    monkeypatch.setattr(presets, "_avail", lambda available: available or only("turns"))
    conn = store.connect()
    try:
        row = store.insert(conn, request_id="r1", by="ann", harness="copilot", target="acp",
                           cwd=WORK, values={"mode": "acp", "off_posture": False,
                                                "needs_guards": True,
                                                "session_mode": "allow-all"},
                           argv=[HOST, "--harness", "copilot"], env={}, posture="",
                           session_id=SID).row
    finally:
        conn.close()
    turns.profile = profile(prompts_off_proved=False)
    replayed = api._replayed(api.ReplayRequest(row, request_id="r2", session_id=SID,  # noqa: SLF001
                                               actor="ann", **{kind: "r1"}))
    assert replayed.needs_guards and not replayed.off_posture
    assert "needs_guards" not in replayed.values
    assert turns.asked == []


def test_only_the_page_request_file_paths_mark_the_launch_from_the_page():
    assert api.LaunchRequest().from_page is False
    assert job.launch_request("r1", {"seat": "q"}).from_page is True


def test_the_pages_own_request_is_marked_and_its_words_are_not(monkeypatch):
    found = presets.read(write(""))
    monkeypatch.setattr(presets, "read", lambda *a, **k: found)
    request, words = pagehandlers.launch_request({"values": {"harness": "claude"}}, "r1")
    assert request.from_page is True
    assert "--from-page" not in words


def test_the_queue_checks_read_the_grant_only_for_an_acp_launch(turns):
    held = presets.read(write(PRESET)).table("seat")["q"]
    assert rotation.ungranted_rows(held, {}, "copilot", "acp") == []
    assert rotation.ungranted_rows(held, {}, "copilot", "headless") == ["session_mode"]
    turns.profile = profile(prompts_off_proved=False)
    assert rotation.ungranted_rows(held, {}, "copilot", "acp") == ["session_mode"]


@pytest.fixture
def built(turns, monkeypatch):
    """`turns`, with turns' command for the ACP host and its availability stood in, so a
    launch builds whole whether or not turns is installed beside the launcher."""
    monkeypatch.setattr(presets, "acp_command", lambda _harness, _env=None: ("copilot",))
    monkeypatch.setattr(presets, "_avail", lambda available: available or only("turns"))
    return turns


def test_a_granted_launch_built_whole_gives_the_host_needs_guards(built):
    got = resolve()
    composed = compose.build(SimpleNamespace(request_id="r1", actor="ann"), got,
                             modules=frozenset({"turns"}))
    assert composed.argv[0] == HOST and "--needs-guards" in composed.argv
    assert composed.values["needs_guards"] is True
    refused = resolve(off_posture=True)
    plain = compose.build(SimpleNamespace(request_id="r2", actor="ann"), refused,
                          modules=frozenset({"turns"}))
    assert "--needs-guards" not in plain.argv


@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
def test_a_replay_built_whole_gives_the_host_needs_guards_again(built, kind):
    request = api.ReplayRequest(stored_row(), request_id="r2", session_id=SID, actor="ann",
                                **{kind: "r1"})
    composed = compose.build(request, api._replayed(request),  # noqa: SLF001
                             modules=frozenset({"turns"}))
    assert "--needs-guards" in composed.argv
    assert composed.values["needs_guards"] is True
