"""Antigravity's catalog, which every launcher path and agent may start, its first turn,
and its plain-composer refusals."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from moxi_launcher import catalog, compose, presets, store
from moxi_launcher.compose import Context, common
from moxi_launcher.presets import Request

from test_presets import NONE, write

POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="native Windows has no slot target or POSIX git paths")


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
             off_posture: bool = False, extra: Sequence[str] = (), **typed):
    resolved = resolve(text, typed={"harness": "antigravity", **typed}, cwd=str(work),
                       off_posture=off_posture, extra=extra)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief=brief,
                  mode=resolved.mode, chosen=frozenset(resolved.chosen))
    return compose.compose(resolved.values, ctx)


def test_antigravity_is_a_plain_harness_anyone_may_start_in_the_three_lists():
    assert catalog.HARNESSES == store.HARNESSES
    assert catalog.HARNESSES == tuple(catalog.launcher()["harness"].values)
    assert "antigravity" in catalog.HARNESSES
    cat = catalog.load("antigravity")
    assert catalog.plain("antigravity") and cat.command == "agy"
    assert not hasattr(cat, "launched_by") and cat.links == ("slots",)
    assert not cat.passthrough and cat.reach == "add_dir" and cat.trust is not None
    assert (cat.trust.flag, cat.trust.key, cat.trust.saved) == (
        "--settings", "trustedWorkspaces",
        "~/.gemini/antigravity-cli/settings.json")
    assert cat.trust.git == catalog.TrustGit(
        "permissions", ("read_file({dotgit})", "read_file({common})"))
    assert dict(cat.trust.quiet) == {"showFeedbackSurvey": False}
    assert list(cat.modes) == ["interactive", "acp"]
    assert cat.modes["acp"].words == "agy acp" and cat.modes["acp"].targets == ("acp",)
    mode = cat.modes["interactive"]
    assert mode.args == () and mode.targets == ("terminal", "slot")
    assert (mode.prompt, mode.prompt_flag) == ("flag", "--prompt-interactive")
    assert cat.checked == "1.5.29"
    assert [help_.name for help_ in cat.helps] == ["agy", "acp"]
    assert "--prompt-interactive" not in cat.helps[0].others
    assert "-i" in cat.helps[0].others


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_launch_runs_bare_agy_with_only_set_rows_in_file_order(work, target):
    other = work / "other"
    other.mkdir()
    got = composed(work, target=target, off_posture=True, model="gemini-3-pro",
                   effort="high", mode="plan", terminal_sandbox=True,
                   skip_permissions=True, add_dir=[str(work), str(other)])
    assert got.mode == "interactive" and got.target == target
    assert got.prompt is None and got.brief_file is None
    assert list(got.argv) == [
        "agy", "--model", "gemini-3-pro", "--effort", "high", "--mode", "plan",
        "--sandbox", "--dangerously-skip-permissions", "--add-dir", str(work),
        "--add-dir", str(other),
    ]
    assert not any(row.danger for row in catalog.load("antigravity"))


def test_an_unset_launch_runs_agy_alone(work):
    got = composed(work, target="terminal")
    assert list(got.argv) == ["agy"]
    assert got.prompt is None and got.brief_file is None


def trust_context(work: Path, *, brief: str | None = None,
                  user_settings=None, git=False) -> Context:
    record, forms, saved = compose.folder_trust.settle(
        str(work), dict(HOME=str(work / "home"), USERPROFILE=str(work / "home")),
        catalog.load("antigravity").trust)
    git_paths = None
    git_line = None
    if git:
        git_paths, git_line = compose.folder_trust.git_dirs(str(work))
        assert git_paths is not None
    return Context(request_id="r1", actor="ann", runs_dir=str(work / "runs"),
                   brief=brief, mode="interactive", plain_trust=record,
                   trusted_workspaces=forms, user_settings=user_settings,
                   saved_settings=saved, git_dirs=git_paths, git_line=git_line)


def link_worktree(work: Path) -> tuple[Path, Path]:
    common = work.parent / "main" / ".git"
    gitdir = common / "worktrees" / "one"
    (common / "objects").mkdir(parents=True)
    (common / "refs").mkdir()
    gitdir.mkdir(parents=True)
    dotgit = work / ".git"
    dotgit.write_text(f"gitdir: {gitdir}\n")
    (gitdir / "HEAD").write_text("ref: refs/heads/main\n")
    (gitdir / "gitdir").write_text(f"{dotgit}\n")
    (gitdir / "commondir").write_text("../..\n")
    return dotgit, common


@pytest.mark.parametrize("brief", [None, "do it"])
def test_a_slot_launch_puts_one_inline_settings_word_after_its_first_turn(
        work, brief):
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(work))
    got = compose.compose(resolved.values, trust_context(work, brief=brief))
    assert got.settings_file is None
    settings_at = got.argv.index("--settings")
    assert got.argv.count("--settings") == 1
    if brief is None:
        assert settings_at == 1
    else:
        assert got.argv[1] == "--prompt-interactive" and settings_at == 3
    settings = json.loads(got.argv[settings_at + 1])
    assert settings["trustedWorkspaces"] == [str(work)]
    assert settings["showFeedbackSurvey"] is False
    assert got.values["trust"]["case"] == "no-entry"


def test_a_slot_launch_merges_the_settings_row_without_recording_the_merge(work):
    own = work / "own.json"
    own.write_text(json.dumps({"theme": "dark", "trustedWorkspaces": ["/kept"]}))
    before = own.read_bytes()
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": str(own)}, cwd=str(work), off_posture=True)
    user = common.settings_content(catalog.read_settings(
        "antigravity", {"settings": str(own)}, cwd=str(work)))
    got = compose.compose(resolved.values, trust_context(work, user_settings=user))
    assert got.argv.count("--settings") == 1
    assert json.loads(got.argv[got.argv.index("--settings") + 1]) == {
        "theme": "dark", "trustedWorkspaces": ["/kept", str(work)],
        "showFeedbackSurvey": False}
    assert got.settings_file is None
    assert got.values["settings"] == str(own)
    assert own.read_bytes() == before


@POSIX
def test_a_linked_worktree_keeps_both_permission_sets_then_adds_only_reads(work):
    link_worktree(work)
    saved = work / "home" / ".gemini" / "antigravity-cli" / "settings.json"
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({
        "trustedWorkspaces": [str(work)],
        "permissions": {
            "allow": ["same", "saved-allow"],
            "deny": ["saved-deny"],
            "ask": ["saved-ask"],
            "savedOnly": 1,
            "shared": "saved",
        },
    }))
    before = (saved.read_bytes(), saved.stat().st_mtime_ns)
    user = {
        "permissions": {
            "allow": ["row-allow", "same"],
            "deny": ["row-deny"],
            "ask": ["row-ask"],
            "rowOnly": 2,
            "shared": "row",
        },
        "showFeedbackSurvey": True,
    }
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": json.dumps(user)}, cwd=str(work),
                       off_posture=True)
    got = compose.compose(resolved.values, trust_context(
        work, user_settings=user, git=True))
    settings = json.loads(got.argv[got.argv.index("--settings") + 1])
    git_paths, _ = compose.folder_trust.git_dirs(str(work))
    assert git_paths is not None
    assert settings["permissions"] == {
        "allow": [
            "row-allow", "same", "saved-allow",
            *[f"read_file({path})" for path in git_paths.dotgit],
            *[f"read_file({path})" for path in git_paths.common],
        ],
        "deny": ["row-deny", "saved-deny"],
        "ask": ["row-ask", "saved-ask"],
        "savedOnly": 1,
        "rowOnly": 2,
        "shared": "row",
    }
    assert settings["showFeedbackSurvey"] is True
    assert not any(rule.startswith("write_file(")
                   for rule in settings["permissions"]["allow"])
    assert got.values["trust"]["git"]["dotgit"] == list(git_paths.dotgit)
    assert "git: reads" in got.values["trust"]["git"]["line"]
    assert (saved.read_bytes(), saved.stat().st_mtime_ns) == before


@POSIX
@pytest.mark.parametrize(("source", "permissions", "said"), [
    ("row", [], "settings row.*not a JSON object"),
    ("row", {"allow": "one"}, "settings row.*permissions.allow"),
    ("saved", [], "saved settings file.*not a JSON object"),
    ("saved", {"deny": [1]}, "saved settings file.*permissions.deny"),
])
def test_a_malformed_permission_set_refuses_without_dropping_its_rules(
        work, source, permissions, said):
    link_worktree(work)
    user = {"permissions": permissions} if source == "row" else {}
    before = None
    if source == "saved":
        saved = work / "home" / ".gemini" / "antigravity-cli" / "settings.json"
        saved.parent.mkdir(parents=True)
        saved.write_text(json.dumps({"permissions": permissions}))
        before = (saved.read_bytes(), saved.stat().st_mtime_ns)
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(work))
    with pytest.raises(catalog.Refused, match=said) as caught:
        compose.compose(resolved.values, trust_context(
            work, user_settings=user, git=True))
    assert caught.value.code == "trust-unsettled"
    if before is not None:
        assert (saved.read_bytes(), saved.stat().st_mtime_ns) == before


@POSIX
def test_a_linked_worktree_keeps_only_the_saved_permission_set_then_adds_reads(work):
    link_worktree(work)
    saved = work / "home" / ".gemini" / "antigravity-cli" / "settings.json"
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({
        "trustedWorkspaces": [str(work)],
        "permissions": {
            "allow": ["saved-allow"], "deny": ["saved-deny"], "ask": ["saved-ask"],
            "savedOnly": 1,
        },
    }))
    before = (saved.read_bytes(), saved.stat().st_mtime_ns)
    user: dict = {}
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(work))
    got = compose.compose(resolved.values, trust_context(
        work, user_settings=user, git=True))
    settings = json.loads(got.argv[got.argv.index("--settings") + 1])
    git_paths, _ = compose.folder_trust.git_dirs(str(work))
    assert git_paths is not None
    assert settings["permissions"] == {
        "allow": [
            "saved-allow",
            *[f"read_file({path})" for path in git_paths.dotgit],
            *[f"read_file({path})" for path in git_paths.common],
        ],
        "deny": ["saved-deny"], "ask": ["saved-ask"], "savedOnly": 1,
    }
    assert settings["showFeedbackSurvey"] is False
    assert (saved.read_bytes(), saved.stat().st_mtime_ns) == before


@POSIX
def test_a_linked_worktree_keeps_only_the_row_permission_set_then_adds_reads(work):
    link_worktree(work)
    saved = work / "home" / ".gemini" / "antigravity-cli" / "settings.json"
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({"trustedWorkspaces": [str(work)]}))
    before = (saved.read_bytes(), saved.stat().st_mtime_ns)
    user = {"permissions": {
        "allow": ["row-allow"], "deny": ["row-deny"], "ask": ["row-ask"],
        "rowOnly": 2,
    }}
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(work))
    got = compose.compose(resolved.values, trust_context(
        work, user_settings=user, git=True))
    settings = json.loads(got.argv[got.argv.index("--settings") + 1])
    git_paths, _ = compose.folder_trust.git_dirs(str(work))
    assert git_paths is not None
    assert settings["permissions"] == {
        "allow": [
            "row-allow",
            *[f"read_file({path})" for path in git_paths.dotgit],
            *[f"read_file({path})" for path in git_paths.common],
        ],
        "deny": ["row-deny"], "ask": ["row-ask"], "rowOnly": 2,
    }
    assert (saved.read_bytes(), saved.stat().st_mtime_ns) == before


def _git(*args, cwd: Path) -> None:
    subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True,
        env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
             "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
             "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})


@POSIX
def test_a_slot_launch_in_a_real_git_worktree_carries_only_reads(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.txt").write_text("x\n")
    _git("init", "-q", cwd=repo)
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "one", cwd=repo)
    linked = tmp_path / "linked"
    _git("worktree", "add", "-q", str(linked), cwd=repo)
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(linked))
    got = compose.compose(resolved.values, trust_context(linked, git=True))
    settings = json.loads(got.argv[got.argv.index("--settings") + 1])
    git_paths, _ = compose.folder_trust.git_dirs(str(linked))
    assert git_paths is not None
    assert git_paths.common == (str((repo / ".git").resolve()),)
    assert settings["permissions"] == {"allow": [
        *[f"read_file({path})" for path in git_paths.dotgit],
        *[f"read_file({path})" for path in git_paths.common],
    ]}
    assert not any(rule.startswith(("write_file(", "deny", "ask"))
                   for rule in settings["permissions"]["allow"])


def test_without_a_tied_git_set_saved_permissions_are_not_read(work):
    saved = work / "home" / ".gemini" / "antigravity-cli" / "settings.json"
    saved.parent.mkdir(parents=True)
    saved.write_text('{"permissions": [], "theme": "saved"}')
    before = (saved.read_bytes(), saved.stat().st_mtime_ns)
    user = {"theme": "row"}
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(work))
    got = compose.compose(resolved.values, trust_context(work, user_settings=user))
    settings = json.loads(got.argv[got.argv.index("--settings") + 1])
    assert "permissions" not in settings and settings["theme"] == "row"
    assert (saved.read_bytes(), saved.stat().st_mtime_ns) == before


def test_a_non_list_trusted_workspaces_row_value_is_refused(work):
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": '{"trustedWorkspaces": {}}'},
                       cwd=str(work), off_posture=True)
    with pytest.raises(catalog.Refused) as caught:
        compose.compose(resolved.values, trust_context(
            work, user_settings={"trustedWorkspaces": {}}))
    assert caught.value.code == "trust-unsettled" and caught.value.row == "settings"


def test_context_settles_a_slot_and_reads_its_settings_row(work, monkeypatch):
    own = work / "own.json"
    own.write_text('{"theme": "dark"}')
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": str(own)}, cwd=str(work), off_posture=True)
    monkeypatch.setattr(compose.settings, "current",
                        lambda: {"compaction.enabled": True})
    context = compose.context(
        resolved.values, request_id="r1", by="ann", modules=frozenset(),
        env=dict(HOME=str(work / "home"), USERPROFILE=str(work / "home"),
                 MOXI_HOME=str(work / "moxi")))
    assert context.plain_trust is not None
    assert context.plain_trust.case == "no-entry"
    assert context.trusted_workspaces == (str(work),)
    assert context.user_settings == {"theme": "dark"}
    assert dict(context.saved_settings) == {}
    assert context.git_dirs is None and context.git_line is not None


def test_context_maps_an_unreadable_slot_settings_row_to_trust_unsettled(
        work, monkeypatch):
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": "{not json"}, cwd=str(work),
                       off_posture=True)
    monkeypatch.setattr(compose.settings, "current",
                        lambda: {"compaction.enabled": True})
    with pytest.raises(catalog.Refused) as caught:
        compose.context(
            resolved.values, request_id="r1", by="ann", modules=frozenset(),
            env=dict(HOME=str(work / "home"), USERPROFILE=str(work / "home"),
                     MOXI_HOME=str(work / "moxi")))
    assert caught.value.code == "trust-unsettled" and caught.value.row == "settings"
    assert caught.value.hint == "fix the value, or launch agy in a terminal"


def test_a_terminal_settings_row_stays_as_given_without_launcher_trust(work):
    settings = '{"trustedWorkspaces": ["/mine"]}'
    got = composed(work, target="terminal", off_posture=True, settings=settings)
    assert got.argv[-2:] == ("--settings", settings)
    assert got.settings_file is None and "trust" not in got.values


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_launch_takes_its_brief_as_the_prompt_interactive_value(work, target):
    got = composed(work, brief="do it", target=target)
    text = common.first_turn("ann", brief="do it")
    assert got.argv[:3] == ("agy", "--prompt-interactive", text)
    assert got.prompt == text and got.brief_file is None


@pytest.mark.parametrize("kind", ["brief", "handoff"])
def test_a_launch_takes_a_brief_or_handoff_as_its_first_turn(work, kind):
    brief = "do it" if kind == "brief" else None
    typed = {}
    if kind == "handoff":
        handoff = work / "handoff.md"
        handoff.write_text("continue")
        typed["handoff"] = str(handoff)
    got = composed(work, brief=brief, target="terminal", **typed)
    assert got.argv[:2] == ("agy", "--prompt-interactive")
    assert got.argv[2] == got.prompt and got.brief_file is None
    expected = "do it" if kind == "brief" else "Handoff from launcher"
    assert expected in got.prompt


def test_a_launch_refuses_standing_instructions(work):
    with pytest.raises(catalog.Refused) as caught:
        composed(work, target="terminal", instructions="stay quiet")
    assert caught.value.code == "not-carried"


@pytest.mark.parametrize("extra", [
    ["--prompt", "do it"], ["--settings", "settings.json"], ["--new-flag"],
])
def test_every_extra_flag_is_refused_no_passthrough(work, extra):
    with pytest.raises(catalog.NoPassthrough) as caught:
        composed(work, target="terminal", extra=extra)
    assert caught.value.code == "no-passthrough" and caught.value.exit_code == 3


@pytest.mark.parametrize(("row", "value"), [
    ("mode", "plan"), ("terminal_sandbox", True), ("skip_permissions", True),
])
def test_a_posture_row_off_its_default_needs_off_posture(work, row, value):
    with pytest.raises(presets.OffPosture):
        composed(work, target="terminal", **{row: value})
    composed(work, target="terminal", off_posture=True, **{row: value})


@pytest.mark.parametrize("harness,tool", [
    ("claude", "Bash"), ("claude", "PowerShell"), ("codex", "Bash"), ("opencode", "bash"),
])
@pytest.mark.parametrize("command", [
    "agy", "agy -p 'review the diff'", "tmux new-window agy", "open -a Antigravity",
    "moxi launcher run --harness antigravity --target slot --declaration d1",
])
def test_an_agent_s_call_that_starts_agy_passes_every_launcher_guard(harness, tool,
                                                                     command):
    from moxi_launcher.guards import GUARDS

    turns_guards = importlib.import_module("moxi_turns.guards")
    run = importlib.import_module("moxi_turns.guards.run")
    ids = [f"launcher.{guard.name}" for guard in GUARDS]
    loaded = turns_guards.load(on=ids, sessions=lambda target: (False, None))
    runner = run.GuardRunner(harness, settings=lambda: ([], 3000), load=lambda on: loaded,
                             record=lambda *args: None, clear=lambda key: None)
    try:
        runner.reload()
        made = turns_guards.ToolCall(harness=harness, session_id="s", agent_id=None,
                                     tool=tool, input={"command": command}, env={})
        assert runner.ask(made, ids).deny is None
    finally:
        runner.close()
    assert {guard.name for guard in GUARDS} == {
        "declare",
        "queue-foreground",
        "scope-leave",
        "wake",
        "writing-rules",
    }


# -- the acp target ----------------------------------------------------------------------

ACP_BIN = "/bin/moxi-turns-acp-host"


def over_acp(work: Path, *, chosen=(), instructions=None, resume=False, **typed):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="fix it",
                  chosen=frozenset(chosen), acp_host=ACP_BIN, instructions=instructions,
                  session_id="s-1" if resume else None, resume=resume)
    return compose.compose({"harness": "antigravity", "cwd": str(work), "target": "acp",
                            **typed}, ctx)


def test_an_acp_launch_that_names_no_mode_runs_where_commands_ask(work):
    got = over_acp(work)
    assert (got.mode, got.target) == ("acp", "acp")
    assert got.instructions_file is not None
    assert list(got.argv) == [ACP_BIN, "--harness", "antigravity", "--cwd", str(work),
                              "--instructions-file", got.instructions_file.path,
                              "--mode", "default"]
    assert got.values["mode"] == "acp" and got.values["agent_mode"] == "default"
    assert "fix it" in got.first


def test_an_acp_launch_carries_the_rows_the_host_takes(work):
    got = over_acp(work, model="gemini-4-neon", effort="low", mode="plan",
                   add_dir=["/a", "/b"], chosen=("model", "effort", "mode", "add_dir"))
    assert list(got.argv[7:]) == ["--model", "gemini-4-neon", "--effort", "low", "--mode",
                                  "plan", "--add-dir", "/a", "--add-dir", "/b"]


def test_an_acp_resume_keeps_the_recorded_mode(work):
    first = over_acp(work, mode="plan", chosen=("mode",))
    replayed = {key: value for key, value in first.values.items()
                if key not in ("mode", "not_applied")}
    got = over_acp(work, resume=True, **{key: value for key, value in replayed.items()
                                         if key not in ("harness", "cwd", "target")})
    assert got.argv[got.argv.index("--mode") + 1] == "plan"
    assert got.values["agent_mode"] == "plan"


def test_an_acp_launch_gives_its_instructions_and_posture_to_the_host(work):
    got = over_acp(work, posture="go", instructions="be brief")
    assert got.instructions_file is not None
    assert got.argv[got.argv.index("--instructions-file") + 1] == got.instructions_file.path
    assert "be brief" in got.instructions_file.text
    assert "start posture: go" in got.instructions_file.text
    assert "start posture" not in (got.first or "")
    assert "posture" not in got.not_applied


def test_an_acp_resume_keeps_giving_the_host_its_instructions_file(work):
    got = over_acp(work, resume=True, instructions="be brief")
    assert got.instructions_file is not None
    assert got.argv[got.argv.index("--instructions-file") + 1] == got.instructions_file.path
    assert "be brief" in got.instructions_file.text


@pytest.mark.parametrize("row, value", [("terminal_sandbox", True),
                                        ("skip_permissions", True),
                                        ("settings", "{}")])
def test_a_row_agy_acp_does_not_take_is_refused_when_chosen(work, row, value):
    with pytest.raises(catalog.NotTaken) as caught:
        over_acp(work, chosen=(row,), **{row: value})
    assert caught.value.row == row and "agy acp" in str(caught.value)
    defaulted = over_acp(work, **{row: value})
    assert row in defaulted.not_applied and row in defaulted.values["not_applied"]


@pytest.mark.parametrize("mode", ["auto", "accept-edits", "plan"])
def test_an_acp_mode_off_its_default_needs_off_posture(work, monkeypatch, mode):
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    with pytest.raises(presets.OffPosture) as caught:
        presets._check_posture_rows(
            "antigravity", {"target": "acp", "mode": mode}, {"mode": presets.TYPED}, {},
            off_posture=False)
    assert caught.value.row == "mode"


# -- the acp mode's links ------------------------------------------------------------------


def test_the_acp_mode_links_comms_and_the_files_own_links_stay():
    assert catalog.linked("antigravity", "acp") == ("slots", "comms")
    for target in ("terminal", "slot", None):
        assert catalog.linked("antigravity", target) == ("slots",)


@pytest.mark.parametrize("target", ["terminal", pytest.param("slot", marks=POSIX)])
def test_terminal_and_slot_argv_are_unchanged_by_this_build(monkeypatch, work, target):
    # The acp mode's links are the only catalog change; with them taken away the
    # terminal and slot launches compose word for word as they do with them.
    now = composed(work, brief="go", target=target)
    real = catalog.linked
    monkeypatch.setattr(catalog, "linked", lambda harness, where=None: real(
        harness, None if where == "acp" else where))
    before = composed(work, brief="go", target=target)
    assert (now.argv, now.env, now.warnings) == (before.argv, before.env, before.warnings)


@pytest.mark.parametrize("target", ["terminal", pytest.param("slot", marks=POSIX)])
def test_a_comms_name_off_the_acp_target_is_refused_naming_moxis_own_screen(work, target):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="go",
                  modules=frozenset({"comms", "slots"}))
    with pytest.raises(catalog.Refused) as caught:
        compose.compose({"harness": "antigravity", "target": target, "cwd": str(work),
                         "identity": "agy-probe"}, ctx)
    assert caught.value.row == "identity"
    assert "Moxi's own screen (--target acp)" in caught.value.problem
    assert caught.value.hint == "leave identity out, or launch with --target acp"
