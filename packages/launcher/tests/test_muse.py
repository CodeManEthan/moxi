"""Muse's plain-harness entry, its terminal and headless modes, and its doctor helps."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config

from moxi_launcher import (api, catalog, compose, doctor, own_key, presets, startup, store,
                           targets)
from moxi_launcher.compose import Context, common, plain
from moxi_launcher.presets import Request

from test_grok import refused, words_of
from test_presets import NONE, write


PROMPT = str(Path("/state/runs") / "r1.brief.md")
DEFAULTS = ["--approval-mode", "on-request", "--approval-judge", "on",
            "--sandbox-network", "proxy-only"]


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def resolve(text: str = "", **request):
    found = presets.read(write(text))
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=found, available=NONE)


def composed(work: Path, text: str = "", brief: str | None = None, *,
             off_posture: bool = False, **typed):
    resolved = resolve(text, typed={"harness": "muse", **typed}, cwd=str(work),
                       off_posture=off_posture)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief=brief,
                  mode=resolved.mode, chosen=frozenset(resolved.chosen))
    return compose.compose(resolved.values, ctx)


def test_muse_is_in_the_three_harness_lists():
    assert "muse" in catalog.HARNESSES and "muse" in store.HARNESSES
    assert "muse" in catalog.launcher()["harness"].values
    assert catalog.plain("muse")
    cat = catalog.load("muse")
    assert cat.command == "muse"
    assert cat.links == ("slots", "projects") and cat.passthrough
    assert cat.env_remove == ("META_API_KEY",)
    assert list(cat.modes) == ["interactive", "exec", "acp"]
    assert cat.modes["interactive"].targets == ("terminal", "slot")
    assert dict(cat.modes["interactive"].target_values["slot"]) == {"trust_cwd": True}
    assert [help_.name for help_ in cat.helps] == ["muse", "exec", "acp"]
    assert catalog.MODES["muse"] == ("interactive", "exec", "acp")
    assert catalog.COMMANDS["muse", "interactive"] == "muse"
    assert catalog.COMMANDS["muse", "exec"] == "muse exec"


def over_acp(work, *, chosen=(), compaction_enabled=True, **typed):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                  chosen=frozenset(chosen), acp_host="/bin/moxi-turns-acp-host",
                  modules=frozenset({"turns"}), compaction_enabled=compaction_enabled)
    return compose.compose({"harness": "muse", "cwd": str(work), "target": "acp", **typed},
                           ctx)


def test_an_acp_launch_passes_trust_to_muse_and_the_mode_to_the_host(work):
    plain = over_acp(work)
    assert plain.mode == "acp" and plain.unset_env == ("META_API_KEY",)
    assert list(plain.argv)[-3:] == ["--mode", "on-request", "--keep-stricter"]
    assert not any(w.startswith("--agent-arg") for w in plain.argv)
    got = list(over_acp(work, chosen=("session_mode",), trust_cwd=True,
                        session_mode="deny-unmatched").argv)
    assert "--keep-stricter" not in got
    assert "--agent-arg=--trust-workspace" in got
    assert got[got.index("--mode") + 1] == "deny-unmatched"


def test_an_acp_launch_refuses_a_chosen_row_it_does_not_take(work):
    with pytest.raises(catalog.NotTaken):
        over_acp(work, chosen=("disable_sandbox",), disable_sandbox=True)
    assert "disable_sandbox" in over_acp(work, disable_sandbox=True).values["not_applied"]


def test_compaction_off_reaches_muse_over_acp(work):
    got = over_acp(work, compaction_enabled=False)
    assert "--agent-arg=context_compaction.hard_threshold=1.0" in got.argv


def test_a_headless_launch_runs_muse_exec_with_its_first_turn_in_the_brief_run_file(work):
    got = composed(work, brief="hi", target="headless")
    assert got.mode == "exec" and got.prompt is None
    assert got.unset_env == ("META_API_KEY",)
    assert list(got.argv) == ["muse", "exec", "--prompt-file", PROMPT, *DEFAULTS]


def test_every_row_composes_in_file_order_headless(work):
    got = composed(work, brief="hi", target="headless", off_posture=True,
                   model="muse-wonder-1.0", effort="high", approval_mode="never",
                   approval_judge="off", permission_profile="p", disable_approval=True,
                   disable_sandbox=True, trust_cwd=True, disable_request_user_input=True,
                   emit_json=True, max_model_steps=600)
    assert list(got.argv) == [
        "muse", "exec", "--prompt-file", PROMPT,
        "--model", "muse-wonder-1.0", "--reasoning-effort", "high",
        "--approval-mode", "never", "--approval-judge", "off",
        "--permission-profile", "p", "--disable-approval", "--disable-sandbox",
        "--sandbox-network", "proxy-only", "--trust-workspace",
        "--disable-request-user-input", "--json", "--max-model-steps", "600",
    ]


def test_max_model_steps_zero_composes_no_flag(work):
    assert "--max-model-steps" not in composed(work, brief="hi", target="headless").argv
    assert "--max-model-steps" not in composed(
        work, brief="hi", target="headless", max_model_steps=0).argv


def test_a_terminal_launch_puts_the_first_turn_after_muse(work):
    got = composed(work, brief="hi", target="terminal")
    text = common.first_turn("ann", brief="hi")
    assert got.mode == "interactive" and got.prompt == text and got.brief_file is None
    assert got.unset_env == ("META_API_KEY",)
    assert list(got.argv) == ["muse", text, *DEFAULTS]


def test_a_terminal_launch_without_a_brief_runs_muse_alone(work):
    got = composed(work, target="terminal")
    assert got.prompt is None and list(got.argv) == ["muse", *DEFAULTS]


def test_every_row_composes_in_file_order_in_a_terminal(work):
    text = common.first_turn("ann", brief="hi")
    got = composed(work, brief="hi", target="terminal", off_posture=True,
                   model="muse-wonder-1.0", effort="high", approval_mode="never",
                   approval_judge="off", permission_profile="p", disable_approval=True,
                   disable_sandbox=True, trust_cwd=True, disable_request_user_input=True)
    assert list(got.argv) == [
        "muse", text, "--model", "muse-wonder-1.0", "--reasoning-effort", "high",
        "--approval-mode", "never", "--approval-judge", "off",
        "--permission-profile", "p", "--disable-approval", "--disable-sandbox",
        "--sandbox-network", "proxy-only", "--trust-workspace",
        "--disable-request-user-input",
    ]


@pytest.mark.parametrize(("row", "value"), [("emit_json", True),
                                               ("max_model_steps", 600)])
def test_a_headless_only_row_is_not_taken_in_a_terminal(work, row, value):
    with pytest.raises(catalog.NotTaken):
        composed(work, target="terminal", **{row: value})


@pytest.mark.parametrize("target", ["terminal", "headless"])
@pytest.mark.parametrize(("row", "value"), [
    ("approval_mode", "never"), ("approval_judge", "off"),
    ("permission_profile", "p"),
    ("disable_approval", True), ("disable_sandbox", True),
    ("sandbox_network", "enabled"),
])
def test_a_posture_row_off_its_default_needs_off_posture(work, target, row, value):
    with pytest.raises(presets.OffPosture):
        composed(work, brief="hi", target=target, **{row: value})
    composed(work, brief="hi", target=target, off_posture=True, **{row: value})


def test_a_slot_launch_settles_workspace_trust_on_its_argv(work):
    got = composed(work, brief="hi", target="slot")
    text = common.first_turn("ann", brief="hi")
    assert got.mode == "interactive" and got.target == "slot"
    assert list(got.argv) == ["muse", text, *DEFAULTS, "--trust-workspace"]
    assert got.values["trust_cwd"] is True


def test_a_slot_launch_refuses_an_explicit_no_trust_choice(work):
    with pytest.raises(plain.FixedTargetValue) as caught:
        composed(work, brief="hi", target="slot", trust_cwd=False)
    assert caught.value.code == "not-taken"
    assert caught.value.row == "trust_cwd"
    assert caught.value.hint == "leave trust_cwd out, or launch muse in another target"


def test_a_muse_slot_launch_has_no_screen_left_to_watch():
    assert startup.listed("muse", object(), {}) == []
    assert "muse" not in startup.SCREENS


def test_a_headless_launch_takes_muse_cmd(monkeypatch, work):
    monkeypatch.setattr(targets.shutil, "which",
                        lambda command, path=None: "C:\\npm\\muse.cmd")
    assert targets.command_of(composed(work, brief="hi", target="headless"),
                              {"PATH": ""}) == "C:\\npm\\muse.cmd"


def test_a_terminal_launch_with_a_brief_to_muse_cmd_is_refused_batch_prompt(
        monkeypatch, work):
    monkeypatch.setattr(targets.shutil, "which",
                        lambda command, path=None: "C:\\npm\\muse.cmd")
    got = composed(work, brief="hi", target="terminal")
    with pytest.raises(targets.BatchPrompt) as caught:
        targets.command_of(got, {"PATH": ""})
    assert caught.value.code == "batch-prompt"
    assert caught.value.hint == ("launch with --target headless, which passes the first "
                                 "turn in a file")
    with pytest.raises(targets.BatchPrompt):
        targets.get("terminal").prepare(got, {"PATH": ""})


def test_a_terminal_launch_without_a_brief_takes_muse_cmd(monkeypatch, work):
    monkeypatch.setattr(targets.shutil, "which",
                        lambda command, path=None: "C:\\npm\\muse.cmd")
    got = composed(work, target="terminal")
    assert targets.command_of(got, {"PATH": ""}) == "C:\\npm\\muse.cmd"
    assert targets.get("terminal").prepare(got, {"PATH": ""}) == "C:\\npm\\muse.cmd"


@pytest.mark.parametrize("target", ["terminal", "headless"])
def test_a_callers_meta_api_key_never_reaches_the_child(work, target):
    got = composed(work, brief="hi", target=target)
    env = common.child_env({"META_API_KEY": "k", "PATH": "/bin"}, got,
                           is_windows=False)
    assert "META_API_KEY" not in env and env["PATH"] == "/bin"
    assert "meta_api_key" not in common.child_env({"meta_api_key": "k"}, got,
                                                   is_windows=True)
    base = common.replay_env({"PATH": "/bin"}, {"META_API_KEY": "k"},
                             ["META_API_KEY"])
    assert base["META_API_KEY"] == "k"
    assert "META_API_KEY" not in common.child_env(base, got, is_windows=False)


def test_nothing_sets_muse_no_auto_update_or_contributor_mode(work):
    got = composed(work, brief="hi", target="headless")
    assert not any(name.startswith("MUSE_") for name in got.env)
    env = common.child_env({"MUSE_CONTRIBUTOR_MODE": "1", "PATH": "/bin"}, got,
                           is_windows=False)
    assert env["MUSE_CONTRIBUTOR_MODE"] == "1"


def test_yolo_passed_on_is_refused_standing_in_for_disable_approval():
    with pytest.raises(catalog.PostureFlag) as caught:
        catalog.refuse_passthrough("muse", ["--yolo"])
    assert caught.value.row == "disable_approval"


@pytest.mark.parametrize(("tokens", "row"), [
    (["--approval-mode", "never"], "approval_mode"),
    (["--disable-approval"], "disable_approval"),
    (["--disable-sandbox"], "disable_sandbox"),
    (["--sandbox-network=enabled"], "sandbox_network"),
    (["--permission-profile", "p"], "permission_profile"),
])
def test_a_posture_rows_flag_passed_on_is_refused(tokens, row):
    with pytest.raises(catalog.Owned) as caught:
        catalog.refuse_passthrough("muse", tokens)
    assert caught.value.row == row


def test_muse_session_id_passes_on():
    catalog.refuse_passthrough("muse", ["--session-id", "abc"])


@pytest.mark.parametrize("tokens", [
    ["--contributor-mode", "off"], ["--contributor-mode=off"],
    ["--contributor-mode", "OFF"],
])
def test_contributor_mode_off_is_refused_in_either_spelling(tokens):
    with pytest.raises(catalog.HeldValue) as caught:
        catalog.refuse_passthrough("muse", tokens)
    assert caught.value.code == "owned"
    assert "contributor mode stays as you set it in Muse" in str(caught.value)
    assert "--contributor-mode on" in caught.value.hint


@pytest.mark.parametrize("tokens", [
    ["--contributor-mode", "on"], ["--contributor-mode=on"],
])
def test_contributor_mode_on_passes_on(tokens):
    catalog.refuse_passthrough("muse", tokens)


@pytest.mark.parametrize("tokens", [
    ["-c", "contributor_mode=false"],
    ["--config", "contributor.enabled=false"],
    ["-c", 'Contributor_x="on"'],
    ["--config=contributor=1"],
    ["-ccontributor.mode=false"],
])
def test_a_config_key_starting_contributor_is_refused(tokens):
    with pytest.raises(catalog.HeldValue):
        catalog.refuse_passthrough("muse", tokens)


@pytest.mark.parametrize(("tokens", "row"), [
    (["-c", "permissions.x=1"], "permission_profile"),
    (["--config", 'Permissions.default_profile="p"'], "permission_profile"),
    (["-c", "permissions={default_profile=\"p\"}"], "permission_profile"),
    (["--config=Permissions=1"], "permission_profile"),
    (["-c", "PERMISSIONS.x=1"], "permission_profile"),
    (["-c", "approval_x=1"], "approval_mode"),
    (["-c", "sandbox.x=1"], "disable_sandbox"),
])
def test_a_config_key_that_sets_a_posture_row_is_refused(tokens, row):
    with pytest.raises(catalog.PostureKey) as caught:
        catalog.refuse_passthrough("muse", tokens)
    assert caught.value.row == row


@pytest.mark.parametrize("tokens", [
    ["-c", "model_verbosity=1"], ["-c", "permissionsx=1"],
])
def test_other_config_keys_pass_on(tokens):
    catalog.refuse_passthrough("muse", tokens)


def test_codex_posture_keys_still_match_whole_keys_only():
    with pytest.raises(catalog.PostureKey):
        catalog.refuse_posture_keys("codex", ["sandbox_mode=1"])
    catalog.refuse_posture_keys("codex", ["sandbox_mode_x=1"])
    catalog.refuse_posture_keys("codex", ["SANDBOX_MODE=1"])


def test_key_matches():
    assert catalog.key_matches("approval*", "Approval_X")
    assert not catalog.key_matches("approval*", "xapproval")
    assert catalog.key_matches("permissions.*", "Permissions")
    assert catalog.key_matches("permissions.*", "permissions.x")
    assert not catalog.key_matches("permissions.*", "permissionsx")
    assert catalog.key_matches("sandbox_mode", "sandbox_mode")
    assert not catalog.key_matches("sandbox_mode", "SANDBOX_MODE")


def help_text(first_line, usage, options, safety):
    return (f"{first_line}\n\nUsage: {usage}\n\nOptions:\n"
            + "".join(f"      {flag}\n" for flag in options)
            + "\nSafety (approval and the sandbox are ON by default):\n"
            + "".join(f"      {flag}\n" for flag in safety))


SAFETY = [
    "--yolo", "--disable-request-user-input", "--trust-workspace",
    "--disable-approval", "--disable-sandbox", "--sandbox-network",
    "--disable-write", "--disable-shell", "--enable-shell-tool",
]
MUSE_HELP = help_text(
    "muse — interactive terminal coding agent", "muse [OPTIONS] [PROMPT]",
    [
        "--model", "--reasoning-effort", "--approval-mode", "--approval-judge",
        "--permission-profile", "--agents", "--base-url", "--config",
        "--contributor-mode", "--echo-delay-ms", "--help", "--image",
        "--no-parallel-tool-calls", "--no-session-log", "--parallel-tool-calls",
        "--preset", "--provider", "--subagent-worktree-isolation", "--version",
        "--workspace", "--worktree", "--worktree-base", "--worktree-existing",
        "-V", "-c", "-h", "-w",
    ],
    SAFETY,
)
SAFETY_EXEC = [
    "--yolo", "--trust-workspace", "--disable-approval", "--disable-sandbox",
    "--sandbox-network", "--disable-write", "--disable-shell", "--enable-shell-tool",
]
MUSE_EXEC_HELP = help_text(
    "muse exec — run one prompt non-interactively (headless)",
    "muse exec [OPTIONS] [PROMPT]",
    [
        "--model", "--reasoning-effort", "--approval-mode", "--approval-judge",
        "--permission-profile", "--disable-request-user-input", "--json",
        "--max-model-steps", "--prompt-file", "--allow-workspace-switch",
        "--api-key-stdin", "--base-url", "--config",
        "--context-compaction-hard-threshold", "--context-compaction-soft-threshold",
        "--context-compaction-strategy", "--contributor-mode", "--disable-reminders",
        "--disable-web-tools", "--help", "--image", "--list-models",
        "--max-tool-output-bytes", "--no-foreign-personal-context",
        "--no-parallel-tool-calls", "--no-session-log", "--output-schema",
        "--parallel-tool-calls", "--preset", "--provider", "--session-id",
        "--subagent-worktree-isolation", "--user-input-auto-resolve", "--workspace",
        "--worktree", "--worktree-base", "--worktree-existing", "-c", "-h", "-w",
    ],
    SAFETY_EXEC,
)


MUSE_ACP_HELP = """\
Options:
  -h, --help
      --no-session-log
  -c, --config <KEY=VALUE>
      --preset <PRESET>
      --provider <PROVIDER>
      --model <MODEL>
      --contributor-mode <on|off>
      --disable-request-user-input
      --disable-sandbox
      --sandbox-network <MODE>
      --disable-write
      --disable-shell
      --trust-workspace
"""


def fake_help(seen):
    def fake(argv, *, remove=()):
        seen.append((list(argv), tuple(remove)))
        if argv[-1] == "--version":
            return "Muse Code 1.4.25 (1.4.25-R9361.1)"
        if argv[1:2] == ["acp"]:
            return MUSE_ACP_HELP
        if argv[1:2] == ["exec"]:
            return MUSE_EXEC_HELP
        return MUSE_HELP
    return fake


def test_the_doctor_runs_both_helps_and_the_version_without_meta_api_key(monkeypatch):
    seen = []
    monkeypatch.setattr(catalog, "_run_help", fake_help(seen))
    catalog.diff("muse")
    assert seen == [
        (["muse", "--help"], ("META_API_KEY",)),
        (["muse", "--version"], ("META_API_KEY",)),
        (["muse", "exec", "--help"], ("META_API_KEY",)),
        (["muse", "acp", "--help"], ("META_API_KEY",)),
    ]


def test_the_doctor_reads_the_safety_flags_of_both_helps(monkeypatch):
    seen = []
    monkeypatch.setattr(catalog, "_run_help", fake_help(seen))
    diff = catalog.diff("muse")
    assert diff.clean
    assert [help_.help.name for help_ in diff.helps] == ["muse", "exec", "acp"]
    for help_ in diff.helps:
        assert help_.version == "1.4.25"
        assert help_.removed == help_.added == help_.gone == ()


# -- the person's own Meta API key -------------------------------------------------------

KEYED = {"META_API_KEY": "k-value", "PATH": "/bin"}


def use_key(*, is_on: bool = True) -> None:
    config.set_value("launcher", own_key.SETTING, value=is_on, by="test")


def built(work, target: str, env: dict[str, str]):
    """One Muse launch composed from `env` through the launch's own context."""
    values = {"harness": "muse", "cwd": str(work), "target": target, "brief": "hi"}
    return compose.compose(values, compose.context(
        values, request_id="r1", env=env, by="ann", modules=frozenset()))


@pytest.fixture
def acp_muse(monkeypatch):
    monkeypatch.setattr(presets, "acp_command", lambda harness, env: ("/bin/muse",))
    monkeypatch.setattr(presets, "acp_host", lambda: "/bin/moxi-turns-acp-host")


EVERY_TARGET = pytest.mark.parametrize("target", ["terminal", "slot", "headless", "acp"])


@EVERY_TARGET
def test_with_the_setting_off_the_key_is_taken_out(work, acp_muse, target):
    got = built(work, target, KEYED)
    assert got.unset_env == ("META_API_KEY",)
    assert own_key.LINE not in got.warnings and own_key.RECORD not in got.values
    assert "META_API_KEY" not in common.child_env(KEYED, got, is_windows=False)


@EVERY_TARGET
def test_with_the_setting_on_the_run_keeps_the_key_and_says_it_bills_it(
        work, acp_muse, target):
    use_key()
    got = built(work, target, KEYED)
    assert got.unset_env == ()
    assert common.child_env(KEYED, got, is_windows=False)["META_API_KEY"] == "k-value"
    assert got.warnings.count(own_key.LINE) == 1
    assert own_key.LINE.startswith("this run bills your Meta API key")
    assert got.values["own_key"] == {"name": "META_API_KEY", "line": own_key.LINE}
    assert "k-value" not in repr(got)


@EVERY_TARGET
@pytest.mark.parametrize("env", [{"PATH": "/bin"}, {"PATH": "/bin", "META_API_KEY": " "}],
                         ids=["unset", "blank"])
def test_with_the_setting_on_and_no_key_the_run_uses_the_account(
        work, acp_muse, target, env):
    use_key()
    got = built(work, target, env)
    assert got.unset_env == ("META_API_KEY",)
    assert own_key.LINE not in got.warnings and own_key.RECORD not in got.values


def test_the_key_is_for_muse_alone_and_found_case_blind_on_windows():
    use_key()
    assert own_key.kept("codex", KEYED) is None
    assert own_key.kept("muse", {"meta_api_key": "k"}, is_windows=True) == "META_API_KEY"
    assert own_key.kept("muse", {"meta_api_key": "k"}, is_windows=False) is None


@pytest.mark.parametrize("passed", [[], ["META_API_KEY"]], ids=["not-listed", "listed"])
def test_a_replay_gets_the_key_only_by_its_listed_name(passed):
    use_key()
    config.set_value("launcher", "relaunch.pass_env", value=passed, by="test")
    request = SimpleNamespace(replay=True, fork_of=None, resume_of=None, director=False,
                              row=SimpleNamespace(base_env=common.base_env(KEYED),
                                                  target="acp"))
    child, base = api._child_base(request, KEYED)
    assert own_key.kept("muse", child) == ("META_API_KEY" if passed else None)
    # The key was there at launch: a resume that nothing passed it to says so.
    assert base == ("row" if passed else "no-credentials")
    # The old run's record is worked out again, never copied.
    assert own_key.RECORD in api._NOT_REPLAYED


def test_the_doctor_says_who_pays_while_the_setting_is_on_or_a_key_is_set():
    assert doctor.own_key_row({}) is None
    off = doctor.own_key_row(KEYED)
    assert (off.name, off.state) == ("muse.api-key", "warn")
    assert "signed in to an account" in off.detail
    assert off.problem == ("A Meta API key is set here, but Muse launches don't get it and "
                           "use the signed-in account")
    assert off.fix_words == "Only if Muse runs should bill the key, turn that on"
    assert off.fix_command == f"moxi config set launcher {own_key.SETTING} true"
    use_key()
    with_key, without = doctor.own_key_row(KEYED), doctor.own_key_row({})
    assert with_key.state == without.state == "ok"
    assert "bills your Meta API key" in with_key.detail
    assert with_key.detail.endswith("is set here")
    assert without.detail.endswith("is not set here")
    assert "k-value" not in repr((off, with_key, without))


# -- a named Muse launch in its own terminal ------------------------------------------


def test_each_muse_refusal_comes_in_its_own_words():
    assert refused("muse") is None
    assert words_of(lambda: refused("muse", platform="win32")) == (
        "Muse has no session messages on Windows, so a named Muse session can't run in "
        "its own terminal there. Leave the name out, or start it with --target acp.")
    assert words_of(lambda: refused("muse", platform="darwin")) == (
        "A named Muse session in its own terminal hasn't been tried on macOS, so Moxi "
        "doesn't start one there. Leave the name out, or start it with --target acp.")
    assert words_of(lambda: refused("muse", run=lambda argv, env: (0, "muse 1.5.0"))) == (
        "Muse 1.5.0 can't take agents' messages in its terminal: 1.5.1 or newer is "
        "needed. Update Muse, or leave the name out, or start it with --target acp.")
    assert refused("muse", {"sandbox_profile": "x"}) is None
