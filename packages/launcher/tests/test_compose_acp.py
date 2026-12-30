"""The ACP composer: a launch on the `acp` target runs turns' shared ACP host with only
the host's own flags, its first turn owed once the session is ready."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import api, catalog, compose, presets
from moxi_launcher.compose import Context, NotYet, acp, common

HOST = "/env/bin/moxi-turns-acp-host"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
IF = str(Path("/state/runs") / "r1.instructions.md")


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "actor": "ann", "runs_dir": "/state/runs", "moxi": "moxi",
            "acp_host": HOST}
    base.update(fields)
    return Context(**base)


def values(**more):
    return {"harness": "claude", "cwd": "/work", "target": "acp", **more}


def test_an_acp_launch_runs_the_host_with_no_session_id_and_its_brief_owed_first():
    got = compose.compose(values(posture="go"), ctx(brief="fix the build"))
    assert (got.harness, got.mode, got.target) == ("claude", "acp", "acp")
    assert list(got.argv) == [HOST, "--harness", "claude", "--cwd", "/work",
                              "--instructions-file", got.instructions_file.path]
    assert got.prompt is None and "fix the build" in got.first
    assert got.instructions_file.text.endswith("start posture: go")
    assert got.values["mode"] == "acp"


def test_a_resume_passes_the_stored_session_id():
    got = compose.compose(values(), ctx(session_id=SID, resume=True))
    assert list(got.argv[-2:]) == ["--resume", SID]


def test_codexs_acp_mode_goes_to_the_host_and_other_defaults_are_not_applied():
    got = compose.compose(values(harness="codex", access_mode="agent-full-access"),
                          ctx(chosen=frozenset({"access_mode"})))
    assert list(got.argv[:5]) == [HOST, "--harness", "codex", "--cwd", "/work"]
    assert list(got.argv[-2:]) == ["--mode", "agent-full-access"]
    assert {"sandbox", "approval"} <= set(got.not_applied)


def test_the_acp_target_wins_over_a_plain_harness_composer(monkeypatch):
    monkeypatch.setattr(catalog, "plain", lambda _harness: True)
    got = compose.compose(values(harness="grok"), ctx())
    assert got.argv[:3] == (HOST, "--harness", "grok")


@pytest.mark.parametrize("given, row", [({"model": "opus"}, "model"),
                                        ({catalog.EXTRA: ["--x"]}, catalog.EXTRA)])
def test_a_row_the_host_takes_no_flag_for_is_refused(given, row):
    with pytest.raises(acp.NotCarried) as caught:
        compose.compose(values(**given), ctx())
    assert caught.value.row == row


@pytest.mark.parametrize("harness", ["codex", "grok", "muse", "opencode"])
@pytest.mark.parametrize("chosen", [frozenset({"model"}), frozenset()])
def test_a_model_typed_or_from_defaults_goes_to_the_host(harness, chosen):
    got = compose.compose(values(harness=harness, model="made-up/one"), ctx(chosen=chosen))
    argv = list(got.argv)
    assert argv[argv.index("--model") + 1] == "made-up/one"
    assert "--agent-arg=--model" not in argv and "model" not in got.not_applied
    assert got.values["model"] == "made-up/one"


def test_the_help_check_of_opencode_acp_does_not_expect_the_hosts_model():
    from test_catalog import FakeHarness, expected_flags, help_text, matching

    helps = matching("opencode")
    own = ("opencode", "acp", "--help")
    helps[own] = help_text(expected_flags("opencode", "acp") - {"--model"}, "opencode")
    result = catalog.diff("opencode", read=FakeHarness(helps))
    assert result.clean, result


def test_a_plain_harness_refuses_skills_over_acp_as_elsewhere():
    with pytest.raises(acp.NotCarried) as caught:
        compose.compose(values(harness="muse", skills=["one"]), ctx())
    assert caught.value.row == "skills"


#: The options comms' ACP wrapper hands on to turns' ACP host, as comms' API gives them.
WRAPPER_FLAGS = frozenset({"--add-dir", "--agent-arg", "--effort", "--keep-stricter",
                           "--mode", "--model", "--needs-guards", "--off-posture",
                           "--resume"})
#: Every harness whose catalog has an `acp` mode.
ACP_HARNESSES = sorted(h for h in catalog.HARNESSES if "acp" in catalog.load(h).modes)


def named(**fields) -> Context:
    return ctx(**{"modules": frozenset({"comms", "turns"}), "comms_acp": WRAPPER_FLAGS,
                  "comms_has_policy": True, **fields})


@pytest.mark.parametrize("harness", ACP_HARNESSES)
def test_a_named_launch_runs_comms_wrapper_and_an_unnamed_one_the_host_as_before(harness):
    bare = compose.compose(values(harness=harness), ctx(brief="go"))
    assert list(bare.argv[:5]) == [HOST, "--harness", harness, "--cwd", "/work"]
    got = compose.compose(values(harness=harness, identity="agy-probe"), named(brief="go"))
    assert list(got.argv[:7]) == ["moxi", "comms", "acp", "--harness", harness,
                                  "--name", "agy-probe"]
    cwd = got.argv.index("--cwd")
    # The host's own words follow comms' word for word.
    assert list(got.argv[cwd:]) == list(bare.argv[3:])
    assert (got.target, got.mode, got.first) == ("acp", "acp", bare.first)
    assert got.values["identity"] == "agy-probe"


@pytest.mark.parametrize("harness", ["antigravity", "grok", "muse"])
def test_a_plain_harness_takes_its_comms_rows_posture_and_instructions_on_acp(harness):
    got = compose.compose(
        values(harness=harness, identity="agy-probe", scope="moxi", director=["lead"],
               posture="go", takes_policy_directors=False),
        named(instructions="answer agents", posture="go"))
    words = list(got.argv)
    assert words[7:12] == ["--scope", "moxi", "--director", "lead", "--no-policy-directors"]
    assert "answer agents" in got.instructions_file.text
    assert got.instructions_file.text.endswith("start posture: go")
    assert "posture" not in got.not_applied


@pytest.mark.parametrize("harness", ["antigravity", "grok", "muse"])
@pytest.mark.parametrize("row", ["identity", "scope", "director", "posture",
                                 "instructions", "instructions_file"])
def test_a_plain_harness_refuses_each_of_them_on_every_other_target(harness, row):
    from moxi_launcher.compose import plain

    assert plain.not_carried(harness, row, "acp") is None
    # A named Grok or Muse launch in a terminal or a slot carries them too.
    in_terminal = ("slot", "terminal") if harness in ("grok", "muse") else ()
    others = [t for t in catalog.launch_targets(harness)
              if t != "acp" and t not in in_terminal]
    assert others
    for target in in_terminal:
        assert plain.not_carried(harness, row, target) is None
    for target in others:
        problem, hint = plain.not_carried(harness, row, target)
        assert "Moxi's own screen (--target acp)" in problem
        assert hint == (f"leave {row} out, or launch with --target acp" if not in_terminal
                        else "leave identity out, or launch with --target terminal, slot "
                        "or acp" if row == "identity" else
                        f"leave {row} out, or name the launch (--identity) on --target "
                        "terminal, slot or acp")
    assert plain.not_carried(harness, "skills", "acp") is not None


def test_a_comms_with_no_acp_wrapper_is_refused_before_anything_starts():
    with pytest.raises(NotYet) as caught:
        compose.compose(values(harness="antigravity", identity="agy-probe"),
                        named(comms_acp=None))
    assert caught.value.row == "identity" and "moxi comms acp" in caught.value.problem
    with pytest.raises(NotYet) as caught:
        compose.compose(values(harness="antigravity", identity="agy-probe"), ctx())
    assert caught.value.row == "identity"


def test_a_wrapper_lacking_an_option_the_launch_needs_is_refused_naming_its_row():
    older = named(comms_acp=WRAPPER_FLAGS - {"--effort"},
                  chosen=frozenset({"effort"}))
    asked = values(harness="antigravity", identity="agy-probe", effort="high")
    with pytest.raises(NotYet) as caught:
        compose.compose(asked, older)
    assert caught.value.row == "effort" and "--effort" in caught.value.problem
    assert "--effort" in compose.compose(asked, named(chosen=frozenset({"effort"}))).argv


@pytest.mark.parametrize("harness", ACP_HARNESSES)
def test_a_resume_of_a_named_acp_launch_hands_resume_to_comms_acp_wrapper(harness):
    got = compose.compose(values(harness=harness, identity="agy-probe", scope="kestrel"),
                          named(session_id=SID, resume=True))
    argv = list(got.argv)
    assert argv[1:7] == ["comms", "acp", "--harness", harness, "--name", "agy-probe"]
    assert argv[argv.index("--scope") + 1] == "kestrel"
    assert argv[argv.index("--resume") + 1] == SID and argv.count("--resume") == 1
    assert got.values["identity"] == "agy-probe"


def test_a_named_acp_resume_from_a_comms_whose_wrapper_takes_no_resume_is_refused():
    with pytest.raises(NotYet) as caught:
        compose.compose(values(harness="antigravity", identity="agy-probe"),
                        named(session_id=SID, resume=True,
                              comms_acp=WRAPPER_FLAGS - {"--resume"}))
    assert caught.value.row == "resume" and "--resume" in caught.value.problem
    assert caught.value.hint == "upgrade moxi-comms, or start a new session with the name"


def test_a_named_acp_fork_is_still_refused():
    with pytest.raises(NotYet) as caught:
        compose.compose(values(harness="antigravity", identity="agy-probe"),
                        named(fork_of="r0"))
    assert caught.value.row == "fork"


def test_the_resolver_refuses_a_name_on_acp_from_a_comms_with_no_acp_wrapper(monkeypatch):
    monkeypatch.setattr(presets, "acp_profile", lambda _h: object())
    monkeypatch.setattr(presets, "acp_host", lambda: HOST)
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace())
    every = lambda _name: True  # noqa: E731
    assert presets.mode_of("antigravity", "acp", available=every)[0] == "acp"
    with pytest.raises(presets.NotYet) as caught:
        presets.mode_of("antigravity", "acp", identity="agy-probe", available=every)
    assert caught.value.row == "identity"
    monkeypatch.setattr(presets, "comms_api",
                        lambda: SimpleNamespace(ACP_WRAPPER_FLAGS=WRAPPER_FLAGS))
    assert presets.mode_of("antigravity", "acp", identity="agy-probe",
                           available=every)[0] == "acp"
    with pytest.raises(presets.NotYet):
        presets.mode_of("antigravity", "acp", identity="agy-probe",
                        available=lambda name: name != "comms")


def cache_problem(harness, row):
    return (f"{harness}'s ACP launch can't take {row}: turns' ACP host doesn't tell cache "
            "where the session is kept, so nothing would keep it warm or recycle it")


@pytest.mark.parametrize("harness", ["codex", "opencode", "claude"])
@pytest.mark.parametrize("row, value", [("keep_warm", "on"), ("recycle_on_expiry", "clear"),
                                        ("recycle_on_expiry", "compact")])
def test_a_cache_timer_row_set_for_an_acp_launch_is_refused(harness, row, value):
    with pytest.raises(acp.NotCarried) as caught:
        compose.compose(values(harness=harness, **{row: value}), ctx())
    assert caught.value.code == "not-carried"
    assert caught.value.row == row
    assert caught.value.problem == cache_problem(harness, row)
    assert caught.value.hint == f"leave {row} out, or launch with another target"


@pytest.mark.parametrize("harness", ["codex", "opencode", "claude"])
@pytest.mark.parametrize("given", [{"keep_warm": "off", "recycle_on_expiry": "off"}, {}])
def test_cache_timer_rows_off_or_unset_compose_with_no_keep_warm_line_or_stamp(harness,
                                                                               given):
    got = compose.compose(values(harness=harness, **given), ctx())
    assert got.argv[:3] == (HOST, "--harness", harness)
    assert "keep warm:" not in got.instructions_file.text
    assert common.KEEP_WARM_ENV not in got.env
    assert common.RECYCLE_ON_EXPIRY_ENV not in got.env


def test_a_fork_is_not_composed_yet():
    with pytest.raises(NotYet):
        compose.compose(values(), ctx(fork_of=SID))


def test_a_fresh_acp_launch_is_minted_no_session_id():
    resolved = SimpleNamespace(values={"harness": "claude", "target": "acp"})
    request = SimpleNamespace(replay=False)
    assert api._with_ids(request, "claude", api._target_of(resolved)).session_id is None
    assert api._with_ids(request, "claude", "slot").session_id


class _Profile:
    def __init__(self, reason):
        self.reason, self.seen = reason, None

    def launch_rule(self, launch, sign_in):
        self.seen = (dict(launch), sign_in)
        return self.reason


def test_the_posture_check_refuses_with_the_profiles_launch_rule(monkeypatch):
    profile = _Profile("bypass as root needs IS_SANDBOX")
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: profile)
    with pytest.raises(presets.LaunchRule) as caught:
        presets._check_posture_rows("claude", {"target": "acp"}, {}, {}, off_posture=True)
    assert "IS_SANDBOX" in caught.value.problem and caught.value.code == "launch-rule"
    assert profile.seen == ({"target": "acp"}, None)


def test_a_profile_with_no_rule_or_no_reason_lets_the_launch_on(monkeypatch):
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: _Profile(None))
    presets._check_posture_rows("claude", {"target": "acp"}, {}, {}, off_posture=True)
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    presets._check_posture_rows("claude", {"target": "acp"}, {}, {}, off_posture=True)


def test_another_target_never_asks_a_profile(monkeypatch):
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: pytest.fail("asked"))
    presets._check_posture_rows("claude", {"target": "slot"}, {}, {}, off_posture=True)


def test_the_acp_target_needs_turns_a_profile_and_the_host(monkeypatch):
    with pytest.raises(presets.NotYet, match="needs turns"):
        presets.mode_of("claude", "acp", available=lambda _name: False)
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: None)
    with pytest.raises(presets.NotYet, match="no ACP profile"):
        presets.mode_of("claude", "acp", available=lambda _name: True)
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    monkeypatch.setattr(presets, "acp_host", lambda: None)
    with pytest.raises(presets.NotYet, match="ACP host"):
        presets.mode_of("claude", "acp", available=lambda _name: True)
    monkeypatch.setattr(presets, "acp_host", lambda: HOST)
    assert presets.mode_of("claude", "acp", available=lambda _name: True) == (
        "acp", True, [])


@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
def test_a_replay_keeps_the_rows_values_target_and_off_posture(monkeypatch, kind):
    from moxi_launcher import store

    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    monkeypatch.setattr(presets, "acp_host", lambda: HOST)
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode", "codex"))
    conn = store.connect()
    try:
        row = store.insert(conn, request_id="r1", by="ann", harness="claude", target="acp",
                           cwd="/work", values={"mode": "acp", "posture": "go",
                                                "off_posture": True, "keep_warm": "on"},
                           argv=[HOST, "--harness", "claude"], env={}, posture="go",
                           session_id=SID).row
    finally:
        conn.close()
    replayed = api._replayed(api.ReplayRequest(row, request_id="r2", session_id=SID,
                                               actor="ann", **{kind: "r1"}))
    assert (replayed.target, replayed.mode, replayed.off_posture) == ("acp", "acp", True)
    assert replayed.values["keep_warm"] == "off"
    assert f"keep_warm on is not applied: {cache_problem('claude', 'keep_warm')}" in (
        replayed.warnings)
    assert replayed.posture == "go"
