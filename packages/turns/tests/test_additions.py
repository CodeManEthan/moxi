"""What a launch adds to its harness: turns' own additions, the contributors' group, the
tool-permission rendering, the doctor's rows, and the hosts' one call."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

import pytest
from moxi_dev.testing import console_script, toml_string

import moxi_turns as turns
from conftest import write_config
from moxi import doctor as moxi_doctor
from moxi import paths
from moxi_turns import additions, codex, opencode
from moxi_turns.additions import Contribution, LaunchAdditions, McpServer


class Entry:
    """A stand-in for one entry of the group: `target` is what loading it gives, or an
    exception to raise."""

    def __init__(self, name, target):
        self.name = name
        self._target = target

    def load(self):
        if isinstance(self._target, Exception):
            raise self._target
        return self._target


@pytest.fixture(autouse=True)
def roots(turns_env):
    """Every test keeps its runtime and config under the test's own roots."""
    return turns_env


@pytest.fixture
def group(monkeypatch):
    """The group `launch_additions` and the doctor read, set by the test."""
    holder = {"entries": []}
    real = additions.load

    def load(entries=None):
        return real(holder["entries"] if entries is None else entries)

    monkeypatch.setattr(additions, "load", load)
    return holder


def contributes(answer):
    seen = []

    def additions_fn(request):
        seen.append(request)
        return answer(request) if callable(answer) else answer

    additions_fn.seen = seen
    return additions_fn


def adds(harness, **kw):
    kw.setdefault("cwd", "/work")
    kw.setdefault("env", {"HOME": "/home/someone"})
    return turns.launch_additions(harness, **kw)


# -- turns' own additions --------------------------------------------------------------


def test_the_public_api_has_the_call_and_not_the_plugin_dirs():
    assert "launch_additions" in turns.__all__ and "claude_plugin_dirs" not in turns.__all__
    assert not hasattr(turns, "claude_plugin_dirs")
    assert turns.LaunchAdditions is LaunchAdditions and turns.Contribution is Contribution


def _tree(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_claude_gets_both_plugin_dirs_and_the_endpoint_and_writes_nothing(group, claude_root):
    before = _tree(claude_root)
    got = adds("claude")
    runner = (claude_root / "moxi-turns").resolve()
    gate = (claude_root / "moxi-turns-gate").resolve()
    assert got.argv == ("--plugin-dir", str(runner), "--plugin-dir", str(gate))
    from moxi_turns.guards import seen

    assert got.env == {"MOXI_TURNS_ENDPOINT": str(paths.script("moxi-turns-endpoint")),
                       "MOXI_TURNS_GUARDS_SEEN": str(seen.record_path())}
    assert Path(got.env["MOXI_TURNS_ENDPOINT"]).is_absolute()
    assert got.options == {} and got.notes == ()
    assert _tree(claude_root) == before
    assert not (runner / "endpoint.json").exists()


@pytest.mark.parametrize(("version", "loaded"), [
    ("2.1.351", True), ("2.1.358", True), ("2.2.0", True), ("2.1.350", False),
    ("2.1.296", False), ("unknown", False)])
def test_claude_gets_the_previous_plugin_only_on_a_claude_code_with_panes(
        group, claude_root, monkeypatch, version, loaded):
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", version)
    got = adds("claude")
    runner = (claude_root / "moxi-turns").resolve()
    gate = (claude_root / "moxi-turns-gate").resolve()
    previous = (claude_root / "moxi-turns-previous").resolve()
    both = ("--plugin-dir", str(runner), "--plugin-dir", str(gate))
    assert got.argv == (*both, "--plugin-dir", str(previous)) if loaded else both


def test_claude_reads_the_version_of_the_claude_on_the_launchs_path(group, claude_root,
                                                                    tmp_path):
    newer = tmp_path / "newer"
    newer.mkdir()
    console_script(newer, "claude", "print('2.1.358 (Claude Code)')\n")
    got = adds("claude", env={"HOME": "/home/someone", "PATH": str(newer)})
    assert str((claude_root / "moxi-turns-previous").resolve()) in got.argv
    assert len(adds("claude").argv) == 4, "this process's PATH finds an older one"


def test_claude_without_a_readable_version_gets_the_runner_and_the_gate(group, claude_root,
                                                                        tmp_path):
    broken = tmp_path / "broken"
    broken.mkdir()
    console_script(broken, "claude", "raise SystemExit(3)\n")
    got = adds("claude", env={"HOME": "/home/someone", "PATH": str(broken)})
    assert got.argv == ("--plugin-dir", str((claude_root / "moxi-turns").resolve()),
                        "--plugin-dir", str((claude_root / "moxi-turns-gate").resolve()))


def test_claude_launches_from_a_read_only_install(group, claude_root):
    plugin_dirs = [claude_root, claude_root / "moxi-turns", claude_root / "moxi-turns-gate"]
    for plugin_dir in plugin_dirs:
        plugin_dir.chmod(0o555)
    try:
        got = adds("claude")
    finally:
        for plugin_dir in plugin_dirs:
            plugin_dir.chmod(0o755)
    assert "MOXI_TURNS_ENDPOINT" in got.env
    assert not (claude_root / "moxi-turns" / "endpoint.json").exists()


def test_claude_launches_in_parallel_all_succeed(group, claude_root):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=16) as pool:
        got = list(pool.map(lambda _: adds("claude"), range(64)))
    want = str(paths.script("moxi-turns-endpoint"))
    assert all(g.env["MOXI_TURNS_ENDPOINT"] == want for g in got)
    assert len({g.argv for g in got}) == 1
    assert not list((claude_root / "moxi-turns").glob("*endpoint.json*"))


def test_claude_endpoint_names_the_configured_command(group, turns_env):
    elsewhere = os.path.abspath("/opt/elsewhere/moxi-turns-endpoint")
    write_config(turns_env, f'[claude]\nendpoint = {toml_string(elsewhere)}\n')
    assert adds("claude").env["MOXI_TURNS_ENDPOINT"] == elsewhere
    write_config(turns_env, '[claude]\nendpoint = "relative/endpoint"\n')
    with pytest.raises(turns.TurnsError, match="absolute"):
        adds("claude")


def test_claude_endpoint_reads_the_config_from_this_process_not_the_launch_env(
        group, turns_env, tmp_path):
    # The launch's env names another config home; the endpoint is still the one this
    # process's own environment gives, as turns' setup reads it.
    (tmp_path / "turns").mkdir()
    (tmp_path / "turns" / "config.toml").write_text(
        '[claude]\nendpoint = "/opt/other/moxi-turns-endpoint"\n')
    got = adds("claude", env={"MOXI_TURNS_CONFIG_HOME": str(tmp_path)})
    assert got.env["MOXI_TURNS_ENDPOINT"] == str(paths.script("moxi-turns-endpoint"))


def test_claude_raises_when_there_is_no_endpoint_script(group, monkeypatch):
    def missing(name):
        raise FileNotFoundError(f"no {name} in this environment")

    monkeypatch.setattr(paths, "script", missing)
    with pytest.raises(turns.TurnsError, match="moxi-turns-endpoint"):
        adds("claude")


def test_claude_raises_when_the_plugin_cannot_be_set_up(group, claude_root):
    import shutil

    shutil.rmtree(claude_root / "moxi-turns")
    with pytest.raises(turns.TurnsError):
        adds("claude")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_the_hosts_get_no_argv_and_no_options(group, harness, claude_root):
    got = adds(harness)
    assert got == LaunchAdditions(harness)
    assert not (claude_root / "moxi-turns" / "endpoint.json").exists()


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi"])
def test_commands_render_the_grant_in_a_fixed_order(group, harness):
    env = dict(adds(harness, commands=("compact", "exit", "compact")).env)
    if harness in ("claude", "pi"):
        assert env.pop("MOXI_TURNS_ENDPOINT") and env.pop("MOXI_TURNS_GUARDS_SEEN")
    assert env =={"MOXI_TURNS_COMMANDS": "exit,compact"}
    assert "MOXI_TURNS_COMMANDS" not in adds(harness, commands=()).env


def test_a_command_or_harness_turns_does_not_know_is_refused(group):
    with pytest.raises(ValueError, match="stop"):
        adds("codex", commands=("exit", "stop"))
    with pytest.raises(TypeError):
        adds("codex", commands="exit")
    with pytest.raises(ValueError, match="gemini"):
        adds("gemini")


# -- contributions ---------------------------------------------------------------------


def test_a_contributor_gets_the_launch_read_only(group):
    fn = contributes(None)
    group["entries"] = [Entry("mymod", fn)]
    got = adds("codex", cwd="/work/here", env={"A": "1"}, session_id="s-9")
    assert got.notes == ()
    (request,) = fn.seen
    assert (request.harness, request.cwd) == ("codex", "/work/here")
    assert request.session_id == "s-9"
    assert dict(request.env) == {"A": "1"}
    with pytest.raises(TypeError):
        request.env["B"] = "2"


def test_claude_rules_become_allowed_tools_words_after_the_plugin_dirs(group):
    group["entries"] = [
        Entry("zeta", contributes(Contribution(tool_permissions={
            "claude": ("Bash(git diff:*)",)}))),
        Entry("alpha", contributes({"tool_permissions": {
            "claude": ["mcp__alpha__read", "Read"], "opencode": ("read",)}})),
    ]
    got = adds("claude")
    assert got.argv[:4][0::2] == ("--plugin-dir", "--plugin-dir")
    assert got.argv[4:] == ("--allowedTools=mcp__alpha__read", "--allowedTools=Read",
                            "--allowedTools=Bash(git diff:*)")
    assert got.options == {} and got.notes == ()


def test_opencode_rules_become_one_permission_fragment(group):
    group["entries"] = [
        Entry("alpha", contributes(Contribution(tool_permissions={
            "opencode": ("bash git diff*", "bash git status", "webfetch")}))),
        Entry("beta", contributes(Contribution(tool_permissions={
            "opencode": ("bash ls *", "edit"), "claude": ("Edit",)}))),
        Entry("gamma", contributes(Contribution(tool_permissions={
            "opencode": ("webfetch https://example.org/*",)}))),
    ]
    got = adds("opencode")
    assert got.argv == () and got.notes == ()
    assert got.options == {"permission": {
        "bash": {"git diff*": "allow", "git status": "allow", "ls *": "allow"},
        "webfetch": "allow", "edit": "allow"}}


def test_a_refused_fragment_skips_that_module_alone_with_a_note_naming_it(group):
    group["entries"] = [
        Entry("alpha", contributes(Contribution(tool_permissions={
            "opencode": ("bash git diff*", "question")}))),
        Entry("comms", serves("comms", URL, TOKEN_ENV, tool_permissions={
            "opencode": ("comms_*",)})),
        Entry("zeta", contributes(Contribution(tool_permissions={"opencode": ("edit",)}))),
    ]
    seen = []

    def refuse(fragment):
        seen.append(fragment)
        if "question" in (fragment.options.get("permission") or {}):
            return "they set `permission.question`, which the launch sets"
        if "edit" in (fragment.options.get("permission") or {}):
            raise RuntimeError("boom")
        return None

    got = adds("opencode", env=with_token(), refuse=refuse)
    # Each module's fragment is checked alone, in the harness's form.
    assert [f.options for f in seen] == [
        {"permission": {"bash": {"git diff*": "allow"}, "question": "allow"}},
        {"permission": {"comms_*": "allow"},
         "mcp": {"comms": {"type": "remote", "url": URL, "enabled": True,
                           "headers": {"Authorization": f"Bearer {{env:{TOKEN_ENV}}}"}}}},
        {"permission": {"edit": "allow"}}]
    assert all(f.harness == "opencode" and f.env == {} and f.notes == () for f in seen)
    # Only comms' fragment goes in; the notes name each module left out and why.
    assert got.options == seen[1].options
    assert got.notes == (
        "additions of alpha skipped: the launcher refuses it: they set "
        "`permission.question`, which the launch sets",
        "additions of zeta skipped: the launcher refuses it: the launcher's check raised "
        "RuntimeError: boom")
    # Without a check, every module goes in.
    assert set(adds("opencode", env=with_token()).options["permission"]) == {
        "bash", "question", "comms_*", "edit"}


def test_codex_rules_skip_the_contribution_with_a_note_and_a_doctor_row(group):
    group["entries"] = [Entry("mymod", contributes(Contribution(tool_permissions={
        "codex": ("git diff",), "claude": ("Bash(git diff:*)",)})))]
    got = adds("codex")
    assert got == LaunchAdditions("codex", notes=got.notes)
    (note,) = got.notes
    assert "mymod" in note and "Codex" in note
    # The same contribution still goes in on Claude.
    assert adds("claude").argv[-1] == "--allowedTools=Bash(git diff:*)"
    row = {r.name: r for r in additions.rows()}["additions mymod"]
    assert row.state == "warn" and "codex:" in row.detail and "adds to claude" in row.detail
    assert row.problem == "A module's launch additions are skipped on a harness"
    assert row.fix is None


# -- MCP servers -----------------------------------------------------------------------

#: A token's value: no test output may hold it but the launch's own environment.
SECRET = "tok-s3cr3t-9f2a7c"
URL = "http://127.0.0.1:8450/mcp"
TOKEN_ENV = "MOXI_COMMS_MCP_TOKEN"


def serves(name="comms", url=URL, token_env=TOKEN_ENV, **more):
    """A contribution of one MCP server (and whatever else `more` names)."""
    return contributes(Contribution(mcp_servers={name: McpServer(url, token_env)}, **more))


def with_token(**more):
    return {"HOME": "/home/someone", TOKEN_ENV: SECRET, **more}


def mcp_config(argv):
    """The servers of the one `--mcp-config=` word in `argv`."""
    words = [w for w in argv if w.startswith("--mcp-config")]
    assert len(words) == 1, words
    word, = words
    assert word.startswith("--mcp-config=")
    return json.loads(word.removeprefix("--mcp-config="))["mcpServers"]


def test_claude_gets_one_joined_mcp_config_word_naming_the_variable(group):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "claude": ("mcp__comms__send",)}))]
    got = adds("claude", env=with_token())
    assert got.notes == () and got.options == {}
    assert got.argv[4] == "--allowedTools=mcp__comms__send"
    assert got.argv[5].startswith("--mcp-config=") and len(got.argv) == 6
    assert "--mcp-config" not in got.argv and "--strict-mcp-config" not in got.argv
    assert mcp_config(got.argv) == {"comms": {
        "type": "http", "url": URL,
        "headers": {"Authorization": "Bearer ${MOXI_COMMS_MCP_TOKEN}"}}}


def test_claude_takes_every_modules_servers_in_one_word(group):
    group["entries"] = [
        Entry("beta", serves("beta-two", "https://example.org/mcp", "BETA_TOKEN")),
        Entry("alpha", contributes({"mcp_servers": {
            "alpha": {"url": "http://localhost:9/mcp", "token_env": "ALPHA_TOKEN"},
            "alpha-open": {"url": "http://localhost:10/mcp"}}})),
    ]
    got = adds("claude", env=with_token(ALPHA_TOKEN="a", BETA_TOKEN="b"))
    assert got.notes == ()
    servers = mcp_config(got.argv)
    assert list(servers) == ["alpha", "alpha-open", "beta-two"]
    assert servers["alpha-open"] == {"type": "http", "url": "http://localhost:10/mcp"}
    assert servers["beta-two"]["headers"] == {"Authorization": "Bearer ${BETA_TOKEN}"}


def test_codex_gets_the_server_in_the_thread_config(group):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "claude": ("mcp__comms__send",)}))]
    got = adds("codex", env=with_token())
    assert got.argv == () and got.notes == ()
    assert got.options == {"config": {
        "mcp_servers": {"comms": {"url": URL, "bearer_token_env_var": TOKEN_ENV,
                                  "default_tools_approval_mode": "approve"}},
        "shell_environment_policy": {"filters": {TOKEN_ENV: "exclude"}},
        "features": {"shell_snapshot": False}}}


def test_codex_keeps_every_token_variable_out_of_the_shell_with_one_snapshot_switch(
        group):
    group["entries"] = [
        Entry("beta", serves("beta", "http://localhost:2/mcp", "BETA_TOKEN")),
        Entry("alpha", contributes(Contribution(mcp_servers={
            "alpha": McpServer("http://localhost:1/mcp", "ALPHA_TOKEN"),
            "open": McpServer("http://localhost:3/mcp")}))),
    ]
    config = adds("codex", env=with_token(ALPHA_TOKEN="a", BETA_TOKEN="b")
                  ).options["config"]
    assert config["shell_environment_policy"] == {
        "filters": {"ALPHA_TOKEN": "exclude", "BETA_TOKEN": "exclude"}}
    assert config["features"] == {"shell_snapshot": False}


def test_codex_adds_no_shell_setting_for_a_server_with_no_token_or_one_left_out(group):
    group["entries"] = [Entry("open", serves("open", token_env=None)),
                        Entry("comms", serves())]
    config = adds("codex").options["config"]
    assert set(config) == {"mcp_servers"} and list(config["mcp_servers"]) == ["open"]


def test_claude_and_opencode_get_no_codex_shell_setting(group):
    group["entries"] = [Entry("comms", serves())]
    assert "shell_snapshot" not in " ".join(adds("claude", env=with_token()).argv)
    assert set(adds("opencode", env=with_token()).options) == {"mcp"}


def test_a_callers_codex_option_goes_over_the_shell_settings(group, tmp_path, built):
    group["entries"] = [Entry("comms", serves())]
    _launch("codex", tmp_path, env={TOKEN_ENV: SECRET}, options={"config": {
        "features": {"shell_snapshot": True},
        "shell_environment_policy": {"filters": {"PATH": "include"}}}})
    config = built["harness"].options["config"]
    assert config["features"] == {"shell_snapshot": True}
    assert config["shell_environment_policy"] == {
        "filters": {TOKEN_ENV: "exclude", "PATH": "include"}}


@pytest.mark.parametrize("policy,keys", [
    ('exclude = ["AWS_*"]', "shell_environment_policy.exclude"),
    ('include_only = ["PATH"]', "shell_environment_policy.include_only"),
    ('exclude = ["A"]\ninclude_only = ["PATH"]',
     "shell_environment_policy.exclude and shell_environment_policy.include_only"),
])
def test_the_doctor_warns_for_a_codex_config_with_the_legacy_arrays(
        group, monkeypatch, tmp_path, policy, keys):
    (tmp_path / "config.toml").write_text(f"[shell_environment_policy]\n{policy}\n")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv(TOKEN_ENV, SECRET)
    group["entries"] = [Entry("comms", serves())]
    row = {r.name: r for r in additions.rows()}["additions comms: mcp_servers"]
    assert row.state == "warn"
    assert row.detail == (f"codex: the user's Codex config.toml sets {keys}, which the "
                          "token server's filters replace in a session that carries it")
    assert row.problem == "A Codex launch with an MCP token replaces the configured environment lists"
    assert row.fix_words == ("Write Codex's shell_environment_policy exclude and "
                             "include_only as filters")
    assert row.fix_command is None


def test_the_doctor_names_both_an_omitted_server_and_replaced_codex_lists(
        group, monkeypatch, tmp_path):
    (tmp_path / "config.toml").write_text('[shell_environment_policy]\nexclude = ["A"]\n')
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv(TOKEN_ENV, SECRET)
    monkeypatch.setattr(additions, "OPENCODE_SUBSTITUTES_ENV", False)
    group["entries"] = [Entry("comms", serves())]
    row = {r.name: r for r in additions.rows()}["additions comms: mcp_servers"]
    assert row.state == "warn"
    assert "opencode: MCP server 'comms' left out" in row.detail
    assert "codex: the user's Codex config.toml sets" in row.detail
    assert row.problem == ("Some launches omit an MCP server and a Codex launch replaces "
                           "the configured environment lists")
    assert row.fix_words == ("Correct a bad name or URL in comms; a launch through comms can "
                             "supply the token variable; write Codex's shell_environment_policy "
                             "exclude and include_only as filters")
    assert row.fix_command is None


@pytest.mark.parametrize("text", [
    '[shell_environment_policy.filters]\nAWS_SECRET = "exclude"\n',
    'model = "m"\n', "not toml [", None])
def test_the_doctor_is_quiet_for_a_codex_config_without_the_legacy_arrays(
        group, monkeypatch, tmp_path, text):
    if text is not None:
        (tmp_path / "config.toml").write_text(text)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv(TOKEN_ENV, SECRET)
    group["entries"] = [Entry("comms", serves())]
    assert "additions comms: mcp_servers" not in {r.name for r in additions.rows()}


def test_the_doctor_is_quiet_on_the_legacy_arrays_without_a_token_server(
        group, monkeypatch, tmp_path):
    (tmp_path / "config.toml").write_text('[shell_environment_policy]\nexclude = ["A"]\n')
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    group["entries"] = [Entry("open", serves("open", token_env=None))]
    assert "additions open: mcp_servers" not in {r.name for r in additions.rows()}


def test_opencode_gets_the_server_in_its_config_beside_the_permissions(group):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "opencode": ("comms_send",)}))]
    got = adds("opencode", env=with_token())
    assert got.argv == () and got.notes == ()
    assert got.options == {
        "permission": {"comms_send": "allow"},
        "mcp": {"comms": {"type": "remote", "url": URL, "enabled": True,
                          "headers": {"Authorization": "Bearer {env:MOXI_COMMS_MCP_TOKEN}"}}}}


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi"])
def test_a_server_with_no_token_gets_no_header(group, harness):
    group["entries"] = [Entry("open", serves("open", token_env=None))]
    got = adds(harness)
    assert got.notes == ()
    if harness == "pi":
        assert json.loads(got.env["MOXI_TURNS_PI_MCP"]) == {
            "open": {"url": URL, "token_env": None}}
    elif harness == "claude":
        assert mcp_config(got.argv) == {"open": {"type": "http", "url": URL}}
    elif harness == "codex":
        assert got.options["config"]["mcp_servers"]["open"] == {
            "url": URL, "default_tools_approval_mode": "approve"}
    else:
        assert got.options["mcp"]["open"] == {"type": "remote", "url": URL,
                                              "enabled": True}


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi"])
def test_a_server_whose_variable_is_absent_is_left_out_and_the_rest_goes_in(
        group, harness):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "claude": ("Read",), "opencode": ("read",)}))]
    got = adds(harness, env={"HOME": "/home/someone"})
    assert not any(w.startswith("--mcp-config") for w in got.argv)
    assert "mcp" not in got.options and "config" not in got.options
    assert "MOXI_TURNS_PI_MCP" not in got.env
    (note,) = got.notes
    assert note == ("additions of comms: MCP server 'comms' left out: "
                    "MOXI_COMMS_MCP_TOKEN is not in the launch's environment")
    if harness == "claude":
        assert got.argv[-1] == "--allowedTools=Read"
    elif harness == "opencode":
        assert got.options == {"permission": {"read": "allow"}}


def test_an_empty_variable_counts_as_there_since_turns_never_reads_it(group):
    group["entries"] = [Entry("comms", serves())]
    assert "comms" in mcp_config(adds("claude", env=with_token(**{TOKEN_ENV: ""})).argv)


class PresenceOnly(Mapping):
    """An environment that answers which names it holds and refuses every value read."""

    def __init__(self, names):
        self._names = frozenset(names)

    def __contains__(self, name):
        return name in self._names

    def __getitem__(self, name):
        raise AssertionError(f"the renderer read the value of {name}")

    def __iter__(self):
        return iter(self._names)

    def __len__(self):
        return len(self._names)


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi"])
def test_the_renderer_asks_only_whether_the_variable_is_there(harness):
    contribution = Contribution(mcp_servers={"comms": McpServer(URL, TOKEN_ENV)})
    rendered = additions.render(contribution, harness, PresenceOnly({TOKEN_ENV}))
    assert list(rendered.servers) == ["comms"] and rendered.left_out == ()
    rendered = additions.render(contribution, harness, PresenceOnly({"OTHER"}))
    assert rendered.servers == {} and len(rendered.left_out) == 1


def _files_holding(root, value):
    return [p for p in Path(root).rglob("*")
            if p.is_file() and value.encode() in p.read_bytes()]


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi"])
def test_the_value_is_in_no_argv_word_option_or_file(group, harness, turns_env,
                                                     claude_root):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "claude": ("mcp__comms__send",)}))]
    got = adds(harness, env=with_token(), session_id="s-1", commands=("exit",))
    assert got.argv or got.options
    assert not any(SECRET in word for word in got.argv)
    assert not any(SECRET in value for value in got.env.values())
    assert SECRET not in json.dumps(got.options)
    assert SECRET not in "".join(got.notes)
    assert TOKEN_ENV in (" ".join(got.argv) + json.dumps(got.options)
                         + json.dumps(dict(got.env)))
    for root in (turns_env, claude_root):
        assert _files_holding(root, SECRET) == []


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_host_carries_the_variable_and_puts_its_value_in_no_option(
        group, harness, tmp_path, built, turns_env):
    group["entries"] = [Entry("comms", serves())]
    _launch(harness, tmp_path, env={TOKEN_ENV: SECRET})
    host = built["harness"]
    assert host.env[TOKEN_ENV] == SECRET        # carried in the launch's environment
    assert SECRET not in json.dumps(host.options)
    if harness == "opencode":
        server_env = host.server_env()
        content = server_env["OPENCODE_CONFIG_CONTENT"]
        assert SECRET not in content
        assert json.loads(content)["mcp"]["comms"]["headers"] == {
            "Authorization": "Bearer {env:MOXI_COMMS_MCP_TOKEN}"}
        assert [k for k, v in server_env.items() if SECRET in v] == [TOKEN_ENV]
    else:
        assert host.options["config"]["mcp_servers"]["comms"][
            "bearer_token_env_var"] == TOKEN_ENV
    for root in (tmp_path, turns_env):
        assert _files_holding(root, SECRET) == []


@pytest.mark.parametrize("name,url,token_env,why", [
    ("Comms", URL, TOKEN_ENV, "lowercase letters, digits and hyphens"),
    ("comms_x", URL, TOKEN_ENV, "lowercase letters, digits and hyphens"),
    ("", URL, TOKEN_ENV, "lowercase letters, digits and hyphens"),
    ("comms", "ftp://127.0.0.1/mcp", TOKEN_ENV, "http or https"),
    ("comms", "/mcp", TOKEN_ENV, "http or https"),
    ("comms", "http:///mcp", TOKEN_ENV, "http or https"),
    ("comms", "http://127.0.0.1/${HOME}", TOKEN_ENV, "'$'"),
    ("comms", "http://127.0.0.1/{env:HOME}", TOKEN_ENV, "'$'"),
    ("comms", "http://127.0.0.1/ mcp", TOKEN_ENV, "whitespace"),
    ("comms", URL, "BAD-NAME", "not a variable name"),
    ("comms", URL, "X}${HOME", "not a variable name"),
])
def test_a_bad_name_url_or_variable_leaves_the_server_out(group, name, url, token_env,
                                                         why):
    group["entries"] = [Entry("comms", serves(name, url, token_env)),
                        Entry("other", serves("other"))]
    env = with_token(**{"BAD-NAME": "x", "X}${HOME": "x"})
    got = adds("claude", env=env)
    assert list(mcp_config(got.argv)) == ["other"]
    (note,) = got.notes
    assert note.startswith("additions of comms: MCP server") and why in note
    row = {r.name: r for r in additions.rows()}["additions comms: mcp_servers"]
    assert row.state == "warn" and why in row.detail


def test_a_server_name_an_earlier_module_has_is_left_out(group):
    group["entries"] = [Entry("beta", serves("shared", "http://localhost:2/mcp", None)),
                        Entry("alpha", serves("shared", "http://localhost:1/mcp", None))]
    for harness in ("claude", "codex", "opencode", "pi"):
        got = adds(harness)
        (note,) = got.notes
        assert note == ("additions of beta: MCP server 'shared' left out: alpha already "
                        "adds a server of that name")
    assert mcp_config(adds("claude").argv)["shared"]["url"] == "http://localhost:1/mcp"
    rows = {r.name: r for r in additions.rows()}
    assert "additions alpha: mcp_servers" not in rows
    assert rows["additions beta: mcp_servers"].detail.startswith(
        "claude, codex, opencode, pi: ")


def test_a_server_named_for_a_module_belongs_to_that_module(group):
    # `beta` sorts before `comms` and contributes a server named `comms`.
    group["entries"] = [Entry("comms", serves("comms", "http://localhost:3/mcp", None)),
                        Entry("beta", serves("comms", "http://localhost:2/mcp", None))]
    for harness in ("claude", "codex", "opencode", "pi"):
        got = adds(harness)
        (note,) = got.notes
        assert note == ("additions of beta: MCP server 'comms' left out: the name belongs "
                        "to the module comms")
    assert mcp_config(adds("claude").argv)["comms"]["url"] == "http://localhost:3/mcp"
    rows = {r.name: r for r in additions.rows()}
    assert "additions comms: mcp_servers" not in rows
    assert rows["additions beta: mcp_servers"].detail.startswith(
        "claude, codex, opencode, pi: ")
    # The name stays the module's while its own additions don't load, so no other module
    # takes it.
    group["entries"] = [Entry("comms", RuntimeError("gone")),
                        Entry("beta", serves("comms", "http://localhost:2/mcp", None))]
    got = adds("claude")
    assert not any(w.startswith("--mcp-config") for w in got.argv)
    assert any("the name belongs to the module comms" in n for n in got.notes)


@pytest.mark.parametrize("servers", [
    {"comms": URL},
    {"comms": {"url": URL, "token": TOKEN_ENV}},
    {"comms": {"token_env": TOKEN_ENV}},
    {"comms": McpServer(8450)},
    {"comms": McpServer(URL, 3)},
])
def test_a_malformed_server_refuses_the_contribution(group, servers):
    group["entries"] = [Entry("comms", contributes({"mcp_servers": servers,
                                                    "tool_permissions": {
                                                        "claude": ("Read",)}}))]
    got = adds("claude", env=with_token())
    assert not any(w.startswith(("--mcp-config", "--allowedTools")) for w in got.argv)
    (note,) = got.notes
    assert note.startswith("additions of comms skipped: its MCP server 'comms'")
    assert {r.name: r for r in additions.rows()}["additions comms"].state == "fail"


def test_codex_rules_still_skip_a_contribution_with_servers_on_codex(group):
    group["entries"] = [Entry("mymod", serves(tool_permissions={"codex": ("x",)}))]
    got = adds("codex", env=with_token())
    assert got.options == {}
    (note,) = got.notes
    assert note.startswith("additions of mymod skipped:") and "Codex" in note


def test_opencode_that_does_not_substitute_leaves_the_tokened_server_out(group,
                                                                        monkeypatch):
    monkeypatch.setattr(additions, "OPENCODE_SUBSTITUTES_ENV", False)
    group["entries"] = [Entry("comms", contributes(Contribution(mcp_servers={
        "comms": McpServer(URL, TOKEN_ENV), "open": McpServer(URL)})))]
    got = adds("opencode", env=with_token())
    assert list(got.options["mcp"]) == ["open"]
    (note,) = got.notes
    assert "{env:...}" in note and SECRET not in note
    # Claude and Codex are unaffected.
    assert list(mcp_config(adds("claude", env=with_token()).argv)) == ["comms", "open"]


def test_the_doctor_shows_a_server_left_out_and_none_when_all_go_in(group, monkeypatch):
    group["entries"] = [Entry("comms", serves(tool_permissions={"claude": ("Read",)}))]
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    rows = {r.name: r for r in additions.rows()}
    assert rows["additions comms"].state == "ok"
    assert rows["additions comms"].detail == "adds to claude"
    row = rows["additions comms: mcp_servers"]
    assert row.state == "warn" and row.module == "turns"
    assert row.detail == ("claude, codex, opencode, pi: MCP server 'comms' left out: "
                          "MOXI_COMMS_MCP_TOKEN is not in the launch's environment")
    assert row.problem == "An MCP server that a module offers is left out of some launches"
    assert row.fix_words == ("Correct a bad name or URL in comms; a launch through comms can "
                             "supply the token variable")
    assert row.fix_command is None
    monkeypatch.setenv(TOKEN_ENV, SECRET)
    rows = {r.name: r for r in additions.rows()}
    assert "additions comms: mcp_servers" not in rows
    assert rows["additions comms"].detail == "adds to claude, codex, opencode, pi"
    assert all(SECRET not in (r.detail or "") for r in rows.values())


def test_the_package_exports_mcp_server():
    assert turns.McpServer is McpServer and "McpServer" in turns.__all__


@pytest.mark.parametrize("permissions", [
    {"claude": ("",)},
    {"claude": ("Read", "   ")},
    {"claude": ("Read", 3)},
    {"claude": "Read"},
    {"gemini": ("Read",)},
])
def test_a_bad_rule_refuses_the_contribution_on_every_harness(group, permissions):
    group["entries"] = [
        Entry("bad", contributes(Contribution(tool_permissions={
            **permissions, "opencode": ("edit",)}))),
        Entry("good", contributes(Contribution(tool_permissions={"opencode": ("read",)}))),
    ]
    got = adds("opencode")
    assert got.options == {"permission": {"read": "allow"}}
    (note,) = got.notes
    assert note.startswith("additions of bad skipped")
    (note,) = adds("pi").notes
    assert note.startswith("additions of bad skipped")
    row = {r.name: r for r in additions.rows()}["additions bad"]
    assert row.state == "fail"


@pytest.mark.parametrize("answer", [
    {"tool_permissions": {}, "hooks": ["x"]},
    ("claude", "Read"),
    Contribution(tool_permissions=("Read",)),
])
def test_a_malformed_contribution_is_skipped(group, answer):
    group["entries"] = [Entry("mymod", contributes(answer))]
    (note,) = adds("codex").notes
    assert "mymod" in note


def test_a_contributor_that_raises_costs_only_its_own_additions(group):
    def boom(request):
        raise RuntimeError("no luck")

    group["entries"] = [Entry("bad", boom),
                        Entry("good", contributes(Contribution(tool_permissions={
                            "claude": ("Read",)})))]
    got = adds("claude")
    assert got.argv[-1] == "--allowedTools=Read"
    (note,) = got.notes
    assert "bad" in note and "no luck" in note
    row = {r.name: r for r in additions.rows()}["additions bad"]
    assert row.state == "fail" and "no luck" in row.detail


def test_entries_that_do_not_load_are_notes_and_failed_rows(group):
    group["entries"] = [Entry("broken", ImportError("no module named broken")),
                        Entry("notfn", {"tool_permissions": {}}),
                        Entry("twice", contributes(None)),
                        Entry("twice", contributes(None)),
                        Entry("Not A Name", contributes(None)),
                        Entry("fine", contributes(None))]
    got = adds("codex")
    assert len(got.notes) == 4
    assert all(note.startswith("additions of ") and " are off: " in note
               for note in got.notes)
    rows = {r.name: r for r in additions.rows()}
    for name in ("broken", "notfn", "twice", "Not A Name"):
        assert rows[f"additions {name}"].state == "fail", name
    assert rows["additions fine"].state == "ok"
    assert rows["additions fine"].detail == "adds nothing here"


def test_the_doctor_carries_the_additions_rows(group):
    from moxi_turns import doctor

    group["entries"] = [Entry("broken", ImportError("gone"))]
    rows = [r for r in doctor.check() if r.name == "additions broken"]
    assert len(rows) == 1 and isinstance(rows[0], moxi_doctor.Row)
    assert rows[0].module == "turns" and rows[0].state == "fail"


def test_the_group_reads_the_installed_entry_points(monkeypatch):
    from moxi import modules

    asked = []

    def extensions(name):
        asked.append(name)
        return [Entry("mymod", contributes(None))]

    monkeypatch.setattr(modules, "extensions", extensions)
    loaded = additions.load()
    assert asked == ["moxi.turns.additions"]
    assert [c.module for c in loaded.contributors] == ["mymod"]


# -- the hosts -------------------------------------------------------------------------


class _Stop(Exception):
    """Raised where a host would start its endpoint: what it was built with is all a
    test needs."""


@pytest.fixture
def calls(monkeypatch):
    """Counts the hosts' calls of `launch_additions`, answering with `answer`."""
    holder = {"count": 0, "asked": [], "answer": None}

    def launch_additions(harness, **kw):
        holder["count"] += 1
        holder["asked"].append((harness, kw))
        return holder["answer"] or LaunchAdditions(harness)

    monkeypatch.setattr(additions, "launch_additions", launch_additions)
    return holder


@pytest.fixture
def built(monkeypatch):
    """The harness each host built, its launch stopped before anything starts."""
    holder = {}

    class Endpoint:
        def __init__(self, harness, **kw):
            holder["harness"] = harness
            raise _Stop

    monkeypatch.setattr(codex, "Endpoint", Endpoint)
    monkeypatch.setattr(opencode, "Endpoint", Endpoint)
    return holder


def _launch(harness, tmp_path, **kw):
    host = codex if harness == "codex" else opencode
    with pytest.raises(_Stop):
        host.launch(tmp_path, **kw)


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_host_asks_once_without_additions(harness, tmp_path, calls, built):
    calls["answer"] = LaunchAdditions(harness, env={"MOXI_TURNS_COMMANDS": "compact"},
                                      notes=("additions of x skipped: why",))
    _launch(harness, tmp_path, env={"MINE": "1"})
    assert calls["count"] == 1
    (asked_harness, kw), = calls["asked"]
    assert asked_harness == harness and kw["cwd"] == tmp_path.resolve()
    assert kw["env"]["MINE"] == "1"
    assert built["harness"].env["MOXI_TURNS_COMMANDS"] == "compact"


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_host_never_asks_when_given_additions(harness, tmp_path, calls, built):
    given = LaunchAdditions(harness, env={"MOXI_TURNS_COMMANDS": "exit", "MINE": "theirs"})
    _launch(harness, tmp_path, env={"MINE": "mine"}, additions=given)
    assert calls["count"] == 0
    env = built["harness"].env
    assert env["MOXI_TURNS_COMMANDS"] == "exit" and env["MINE"] == "theirs"


def test_opencode_options_join_under_the_callers(tmp_path, calls, built):
    given = LaunchAdditions("opencode", options={"permission": {
        "edit": "allow", "bash": {"git diff*": "allow"}, "webfetch": "allow"}})
    mine = {"model": "p/m",
            "permission": {"external_directory": "allow", "webfetch": "deny"}}
    _launch("opencode", tmp_path, options=mine, additions=given)
    assert built["harness"].options == {"model": "p/m", "permission": {
        "external_directory": "allow", "webfetch": "deny", "edit": "allow",
        "bash": {"git diff*": "allow"}}}
    assert mine == {"model": "p/m", "permission": {"external_directory": "allow",
                                                   "webfetch": "deny"}}


def test_codex_options_join_under_the_callers(tmp_path, calls, built):
    given = LaunchAdditions("codex", options={"config": {"a": {"b": 1}, "c": 2}})
    _launch("codex", tmp_path, options={"sandbox": "read-only", "config": {"c": 3}},
            additions=given)
    assert built["harness"].options == {"sandbox": "read-only",
                                        "config": {"a": {"b": 1}, "c": 3}}


@pytest.mark.parametrize("harness,options", [("codex", {"threadId": "t"}),
                                             ("opencode", {"instructions": ["x"]})])
def test_a_key_turns_owns_in_the_additions_is_refused(harness, options, tmp_path, calls,
                                                     built):
    with pytest.raises(ValueError, match="turns owns"):
        (codex if harness == "codex" else opencode).launch(
            tmp_path, additions=LaunchAdditions(harness, options=options))
    assert "harness" not in built


def test_opencode_refuses_additions_naming_its_own_variables(tmp_path, calls, built):
    with pytest.raises(ValueError, match="OPENCODE_SERVER_PASSWORD"):
        opencode.launch(tmp_path, additions=LaunchAdditions(
            "opencode", env={"OPENCODE_SERVER_PASSWORD": "x"}))


@pytest.mark.parametrize("given,error", [
    (LaunchAdditions("claude"), ValueError),
    (LaunchAdditions("codex", argv=("--flag",)), ValueError),
    ({"env": {}}, TypeError),
])
def test_additions_a_host_cannot_apply_are_refused(given, error, tmp_path, calls, built):
    with pytest.raises(error):
        codex.launch(tmp_path, additions=given)
    assert calls["count"] == 0 and "harness" not in built


# -- Pi --------------------------------------------------------------------------------


@pytest.fixture
def pi_extension(tmp_path, monkeypatch):
    """A copy of the package's Pi extension that `extension_path` names, so no test
    changes the package's own folder."""
    from moxi_turns import pi_endpoint

    ext_dir = tmp_path / "pi-extension"
    ext_dir.mkdir()
    path = ext_dir / pi_endpoint.EXTENSION_FILE
    path.write_bytes(pi_endpoint.extension_path().read_bytes())
    monkeypatch.setattr(pi_endpoint, "extension_path", lambda: path)
    return path


def test_pi_gets_the_extension_with_e_first_and_the_endpoint_and_writes_nothing(
        group, turns_env, pi_extension):
    from moxi_turns import pi_endpoint
    from moxi_turns.guards import seen

    before = (_tree(turns_env), _tree(pi_extension.parent))
    got = adds("pi")
    assert got.argv == ("-e", str(pi_endpoint.extension_path()))
    assert Path(got.argv[1]).is_absolute()
    assert got.env == {"MOXI_TURNS_ENDPOINT": str(paths.script("moxi-turns-endpoint")),
                       "MOXI_TURNS_GUARDS_SEEN": str(seen.record_path())}
    assert got.options == {} and got.notes == ()
    assert (_tree(turns_env), _tree(pi_extension.parent)) == before


def test_pi_names_the_package_extension_without_a_stand_in(group):
    from moxi_turns import pi_endpoint

    got = turns.launch_additions("pi", cwd="/work", env={})
    assert got.argv == ("-e", str(pi_endpoint.extension_path()))
    assert pi_endpoint.extension_path().is_file()


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="needs POSIX modes that bind a non-root user")
def test_pi_launches_from_a_read_only_install(group, pi_extension):
    pi_extension.parent.chmod(0o555)
    try:
        got = adds("pi")
    finally:
        pi_extension.parent.chmod(0o755)
    assert got.argv == ("-e", str(pi_extension))
    assert "MOXI_TURNS_ENDPOINT" in got.env
    assert sorted(p.name for p in pi_extension.parent.iterdir()) == [pi_extension.name]


def test_pi_endpoint_reads_the_config_from_this_process_not_the_launch_env(
        group, turns_env, tmp_path):
    (tmp_path / "turns").mkdir()
    (tmp_path / "turns" / "config.toml").write_text(
        '[claude]\nendpoint = "/opt/other/moxi-turns-endpoint"\n')
    got = adds("pi", env={"MOXI_TURNS_CONFIG_HOME": str(tmp_path)})
    assert got.env["MOXI_TURNS_ENDPOINT"] == str(paths.script("moxi-turns-endpoint"))
    elsewhere = os.path.abspath("/opt/elsewhere/moxi-turns-endpoint")
    write_config(turns_env, f'[claude]\nendpoint = {toml_string(elsewhere)}\n')
    assert adds("pi").env["MOXI_TURNS_ENDPOINT"] == elsewhere


def test_pi_raises_when_there_is_no_endpoint_script(group, monkeypatch):
    def missing(name):
        raise FileNotFoundError(f"no {name} in this environment")

    monkeypatch.setattr(paths, "script", missing)
    with pytest.raises(turns.TurnsError, match="the Pi extension has no endpoint command"):
        adds("pi")


def test_pi_raises_when_the_extension_file_is_missing(group, pi_extension):
    pi_extension.unlink()
    with pytest.raises(turns.TurnsError, match="the Pi extension cannot be loaded"):
        adds("pi")


def test_pi_gets_the_servers_in_one_variable_naming_the_token_variable(group):
    group["entries"] = [
        Entry("comms", serves()),
        Entry("alpha", contributes(Contribution(mcp_servers={
            "alpha-open": McpServer("http://localhost:10/mcp"),
            "alpha": McpServer("http://localhost:9/mcp", "ALPHA_TOKEN")}))),
    ]
    got = adds("pi", env=with_token(ALPHA_TOKEN="a"))
    assert got.notes == () and got.options == {} and len(got.argv) == 2
    text = got.env["MOXI_TURNS_PI_MCP"]
    assert text == json.dumps(json.loads(text), separators=(",", ":"), sort_keys=True)
    assert json.loads(text) == {
        "alpha": {"url": "http://localhost:9/mcp", "token_env": "ALPHA_TOKEN"},
        "alpha-open": {"url": "http://localhost:10/mcp", "token_env": None},
        "comms": {"url": URL, "token_env": TOKEN_ENV}}
    assert SECRET not in text and "\"a\"" not in text


def test_pi_sets_no_server_variable_without_a_server(group):
    group["entries"] = [Entry("mymod", contributes(None))]
    assert "MOXI_TURNS_PI_MCP" not in adds("pi").env


def test_pi_rules_are_left_out_with_a_note_and_the_rest_goes_in(group):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "pi": ("bash", "read"), "claude": ("mcp__comms__send",),
        "codex": ("x",)}))]
    got = adds("pi", env=with_token(), commands=("exit",))
    assert got.notes == ("additions of comms: Pi has no permission system, so turns gives "
                         "Pi no tool rule; its 2 Pi tool rule(s) are left out",)
    assert json.loads(got.env["MOXI_TURNS_PI_MCP"]) == {
        "comms": {"url": URL, "token_env": TOKEN_ENV}}
    assert got.env["MOXI_TURNS_COMMANDS"] == "exit"
    assert got.argv[0] == "-e" and len(got.argv) == 2
    # Pi's rules change nothing on another harness.
    assert adds("claude", env=with_token()).argv[4] == "--allowedTools=mcp__comms__send"


def test_rules_for_other_harnesses_add_no_note_to_a_pi_launch(group):
    group["entries"] = [Entry("comms", serves(tool_permissions={
        "claude": ("mcp__comms__send",), "codex": ("x",)}))]
    got = adds("pi", env=with_token())
    assert got.notes == ()
    assert "comms" in json.loads(got.env["MOXI_TURNS_PI_MCP"])


@pytest.mark.parametrize("rules", [("",), ("bash", 3), "bash"])
def test_a_malformed_pi_rule_still_refuses_the_contribution(group, rules):
    group["entries"] = [Entry("comms", serves(tool_permissions={"pi": rules}))]
    got = adds("pi", env=with_token())
    assert "MOXI_TURNS_PI_MCP" not in got.env
    (note,) = got.notes
    assert note.startswith("additions of comms skipped: its pi tool permissions")
    assert {r.name: r for r in additions.rows()}["additions comms"].state == "fail"


def test_the_doctor_row_notes_the_pi_rules_left_out(group, monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, SECRET)
    group["entries"] = [Entry("comms", serves(tool_permissions={"pi": ("bash",)}))]
    row = {r.name: r for r in additions.rows()}["additions comms"]
    assert row.state == "ok"
    assert row.detail == ("adds to claude, codex, opencode, pi; pi: Pi has no permission "
                          "system, so turns gives Pi no tool rule; its 1 Pi tool rule(s) "
                          "are left out")


def test_a_refused_pi_fragment_is_checked_with_its_variable(group):
    group["entries"] = [Entry("comms", serves())]
    seen = []

    def refuse(fragment):
        seen.append(fragment)
        return "not this one"

    got = adds("pi", env=with_token(), refuse=refuse)
    (fragment,) = seen
    assert json.loads(fragment.env["MOXI_TURNS_PI_MCP"]) == {
        "comms": {"url": URL, "token_env": TOKEN_ENV}}
    assert "MOXI_TURNS_PI_MCP" not in got.env
    assert got.notes == ("additions of comms skipped: the launcher refuses it: not this one",)


def test_pi_has_no_host_options():
    with pytest.raises(ValueError):
        additions.for_host("pi", LaunchAdditions("pi", argv=("-e", "/x.ts")), cwd="/work",
                           env={}, options=None)


# -- the names a launch registers --------------------------------------------------------


def names(harness="pi", env=None):
    return turns.mcp_server_names(harness, cwd="/work",
                                  env=with_token() if env is None else env)


def test_the_reader_names_every_server_with_its_module(group):
    group["entries"] = [
        Entry("comms", serves()),
        Entry("mymod", serves("mymod-tools", "http://localhost:4/mcp", None)),
        Entry("alpha", contributes(Contribution(mcp_servers={
            "alpha": McpServer("http://localhost:1/mcp"),
            "alpha-two": McpServer("http://localhost:2/mcp")}))),
    ]
    found = names()
    # mymod's own name is answered too, though its one server goes by another name.
    assert found == {"alpha": "alpha", "alpha-two": "alpha", "comms": "comms",
                     "mymod": "mymod", "mymod-tools": "mymod"}
    for harness in additions.HARNESSES:
        assert names(harness) == found


def test_the_reader_leaves_out_a_skipped_contribution_and_a_left_out_server(group):
    def boom(request):
        raise RuntimeError("no luck")

    group["entries"] = [
        Entry("bad", boom),
        Entry("malformed", contributes({"mcp_servers": {"m": McpServer(URL)},
                                        "tool_permissions": {"pi": ("",)}})),
        Entry("codexish", serves("codexish", token_env=None,
                                 tool_permissions={"codex": ("x",)})),
        Entry("comms", serves()),
    ]
    # Each module's own name is answered whatever renders; their servers only as they do.
    own = {"bad": "bad", "codexish": "codexish", "comms": "comms", "malformed": "malformed"}
    assert names(env={}) == own
    assert names("codex") == own
    assert names() == own
    assert "m" not in names()


def test_the_reader_gives_a_contested_name_to_the_module_a_launch_gives_it_to(group):
    group["entries"] = [
        Entry("comms", serves("comms", "http://localhost:3/mcp", None)),
        Entry("beta", contributes(Contribution(mcp_servers={
            "comms": McpServer("http://localhost:2/mcp"),
            "shared": McpServer("http://localhost:2/mcp")}))),
        Entry("alpha", serves("shared", "http://localhost:1/mcp", None)),
    ]
    found = names()
    # beta adds no server of its own, but its own name is still its own.
    assert found == {"alpha": "alpha", "beta": "beta", "comms": "comms", "shared": "alpha"}
    got = adds("pi", env=with_token())
    assert json.loads(got.env["MOXI_TURNS_PI_MCP"])["shared"]["url"] == \
        "http://localhost:1/mcp"


def test_the_reader_asks_as_the_doctor_does(group):
    fn = contributes(None)
    group["entries"] = [Entry("mymod", fn)]
    assert names(env={"A": "1"}) == {"mymod": "mymod"}
    (request,) = fn.seen
    assert (request.harness, request.cwd, request.session_id) == ("pi", "/work", None)
    assert dict(request.env) == {"A": "1"}


def test_the_reader_answers_each_modules_own_name_in_a_plain_env(group):
    # A plain shell: comms renders no server without its token, memory registers none,
    # and a broken entry loads nothing. Each name is still its module's, since a launch
    # keeps a server of that name to that module.
    group["entries"] = [Entry("comms", serves()), Entry("memory", contributes(None)),
                        Entry("broken", ImportError("gone"))]
    plain = {"TERM": "dumb"}
    for harness in additions.HARNESSES:
        assert names(harness, env=plain) == {"broken": "broken", "comms": "comms",
                                             "memory": "memory"}
    # Under a launch's env comms' server answers under the same name, by the same module.
    assert names(env=with_token()) == {"broken": "broken", "comms": "comms",
                                       "memory": "memory"}
    # An env holding nothing at all answers the same.
    assert names(env={}) == names(env=plain)


def test_the_reader_refuses_a_harness_turns_does_not_know(group):
    with pytest.raises(ValueError, match="gemini"):
        names("gemini")


def test_the_package_exports_the_reader():
    assert "mcp_server_names" in turns.__all__ and "mcp_server_names" in additions.__all__
    assert turns.mcp_server_names is additions.mcp_server_names
