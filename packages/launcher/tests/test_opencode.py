"""OpenCode's catalog and its own composer: each flag row composed in the modes it
names and refused in the others, each config row present in the one config object,
the `config` row's refused keys, the flags a launch never passes on, and the
environment names a launch takes out of the child's."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import modules
from moxi_launcher import catalog, compose, presets, skills, store
from moxi_launcher.compose import Context, common, opencode
from moxi_launcher.presets import Request

from test_presets import NONE, write

HARNESS = "opencode"
#: The target each mode composes in.
TARGET = {"interactive": "terminal", "run": "headless"}
#: The OpenCode names a caller's copy of which would set what a row, the permission
#: posture or the plugin load owns: a whole config object, more config files, more
#: permission keys, or no plugin at all, and the names that would contradict the
#: read_claude_code row.
OWNED_ENV = (
    "OPENCODE_CONFIG",
    "OPENCODE_CONFIG_CONTENT",
    "OPENCODE_CONFIG_DIR",
    "OPENCODE_DISABLE_AUTOCOMPACT",
    "OPENCODE_DISABLE_CLAUDE_CODE",
    "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT",
    "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS",
    "OPENCODE_PERMISSION",
    "OPENCODE_PURE",
    "OPENCODE_SERVER_PASSWORD",
    "OPENCODE_SERVER_USERNAME",
)
#: The option lists of OpenCode 1.19.5's two `--help` commands the catalog is checked
#: against, as it prints them.
HELP = """\
Options:
  -h, --help          show help                                                            [boolean]
  -v, --version       show version number                                                  [boolean]
      --print-logs    print logs to stderr                                                 [boolean]
      --log-level     log level                 [string] [choices: "DEBUG", "INFO", "WARN", "ERROR"]
      --pure          run without external plugins                                         [boolean]
      --port          port to listen on                                        [number] [default: 0]
      --hostname      hostname to listen on                          [string] [default: "127.0.0.1"]
      --mdns          enable mDNS service discovery (defaults hostname to 0.0.0.0)
                                                                          [boolean] [default: false]
      --mdns-domain   custom domain name for mDNS service (default: opencode.local)
                                                                [string] [default: "opencode.local"]
      --cors          additional domains to allow for CORS                     [array] [default: []]
  -m, --model         model to use in the format of provider/model                          [string]
  -c, --continue      continue the last session                                            [boolean]
  -s, --session       session id to continue                                                [string]
      --fork          fork the session when continuing (use with --continue or --session)  [boolean]
      --prompt        prompt to use                                                         [string]
      --agent         agent to use                                                          [string]
      --auto          auto-approve permissions that are not explicitly denied (dangerous!)
                                                                          [boolean] [default: false]
      --mini          start the minimal interactive interface             [boolean] [default: false]
      --no-replay     disable mini session history replay on resume and after resize       [boolean]
      --replay-limit  cap visible mini replay to the newest N messages                      [number]
"""
RUN_HELP = """\
Options:
  -h, --help         show help                                                             [boolean]
  -v, --version      show version number                                                   [boolean]
      --print-logs   print logs to stderr                                                  [boolean]
      --log-level    log level                  [string] [choices: "DEBUG", "INFO", "WARN", "ERROR"]
      --pure         run without external plugins                                          [boolean]
      --command      the command to run, use message for args                               [string]
  -c, --continue     continue the last session                                             [boolean]
  -s, --session      session id to continue                                                 [string]
      --fork         fork the session before continuing (requires --continue or --session) [boolean]
  -m, --model        model to use in the format of provider/model                           [string]
      --agent        agent to use                                                           [string]
      --format       format: default (formatted) or json (raw JSON events)
                                          [string] [choices: "default", "json"] [default: "default"]
  -f, --file         file(s) to attach to message                                            [array]
      --title        title for the session (uses truncated prompt if no value provided)     [string]
      --attach       attach to a running opencode server (e.g., http://localhost:4096)      [string]
  -p, --password     basic auth password (defaults to OPENCODE_SERVER_PASSWORD)             [string]
  -u, --username     basic auth username (defaults to OPENCODE_SERVER_USERNAME or 'opencode')
                                                                                            [string]
      --dir          directory to run in, path on remote server if attaching                [string]
      --port         port for the local server (defaults to random port if no value provided)
                                                                                            [number]
      --variant      model variant (provider-specific reasoning effort, e.g., high, max, minimal)
                                                                                            [string]
      --thinking     show thinking blocks                                                  [boolean]
  -i, --interactive  run in direct interactive split-footer mode          [boolean] [default: false]
      --auto         auto-approve permissions that are not explicitly denied (dangerous!)
                                                                          [boolean] [default: false]
"""

ACP_HELP = """\
Options:
  -h, --help         show help                                                             [boolean]
  -v, --version      show version number                                                   [boolean]
      --print-logs   print logs to stderr                                                  [boolean]
      --log-level    log level                  [string] [choices: "DEBUG", "INFO", "WARN", "ERROR"]
      --pure         run without external plugins                                          [boolean]
      --port         port to listen on                                         [number] [default: 0]
      --hostname     hostname to listen on                           [string] [default: "127.0.0.1"]
      --mdns         enable mDNS service discovery (defaults hostname to 0.0.0.0)
                                                                          [boolean] [default: false]
      --mdns-domain  custom domain name for mDNS service (default: opencode.local)
                                                                [string] [default: "opencode.local"]
      --cors         additional domains to allow for CORS                      [array] [default: []]
      --cwd          working directory                                [string] [default: "/work"]
"""


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def composed(work: Path, brief: str | None = None, *, extra=(), resume: bool = False,
             fork_of: str | None = None, compaction_enabled: bool = True, **typed):
    found = presets.read(write(""))
    resolved = presets.resolve(
        Request(typed={"harness": HARNESS, **typed}, cwd=str(work), off_posture=True,
                extra=tuple(extra)), presets=found, available=NONE)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                  skills_dir="/state/skills", brief=brief,
                  mode=resolved.mode, chosen=frozenset(resolved.chosen), resume=resume,
                  fork_of=fork_of, compaction_enabled=compaction_enabled)
    return compose.compose(resolved.values, ctx)


HOST_BIN = "/bin/moxi-turns-opencode-host"


def hosted(work: Path, brief: str | None = None, *, target: str = "terminal",
           extra=(), resume: bool = False, fork_of: str | None = None,
           session_id: str | None = None, instructions: str | None = None,
           runs_dir: str = "/state/runs", compaction_enabled: bool = True,
           **typed):
    found = presets.read(write(""))
    resolved = presets.resolve(
        Request(typed={"harness": HARNESS, "target": target, **typed},
                cwd=str(work), off_posture=True, extra=tuple(extra)),
        presets=found, available=NONE)
    ctx = Context(request_id="r1", actor="ann", runs_dir=runs_dir,
                  skills_dir=str(Path(runs_dir).parent / "skills"), brief=brief,
                  mode="host", chosen=frozenset(resolved.chosen), resume=resume,
                  fork_of=fork_of, session_id=session_id, host=HOST_BIN,
                  modules=frozenset({"turns"}), instructions=instructions,
                  compaction_enabled=compaction_enabled)
    return compose.compose(resolved.values, ctx)


def in_mode(work: Path, mode: str, **typed):
    if mode == "host":
        return hosted(work, brief="hi", target="slot", **typed)
    return composed(work, brief="hi" if mode == "run" else None, target=TARGET[mode],
                    **typed)


def camel(name: str) -> str:
    """A dashed yargs key in its camelCase form."""
    return re.sub(r"-(.)", lambda found: found[1].upper(), name)


def kebab(name: str) -> str:
    """A camelCase yargs key in its dashed form."""
    return re.sub(r"(?<!^)([A-Z])", r"-\1", name).lower()


def long_key(flag: str) -> str:
    """The long key for a source-table flag, expanding a short alias."""
    key = flag.lstrip("-")
    return catalog.OPENCODE_YARGS_ALIASES.get(key, key)


def expansion_forms(flag: str) -> list[tuple[str, str]]:
    """Every yargs key expansion form that applies to a held, posture or owned key."""
    key = kebab(long_key(flag))
    forms = [
        ("long", f"--{key}"),
        ("attached", f"--{key}=x"),
        ("dotted", f"--{key}.x"),
        ("negated", f"--no-{key}"),
    ]
    if "-" in key:
        forms += [
            ("camel", f"--{camel(key)}"),
            ("upper", f"--{key.upper()}"),
            ("mixed-hyphen", "--" + re.sub(
                r"-(.)", lambda found: "-" + found[1].upper(), key)),
        ]
    short = next((short for short, long in catalog.OPENCODE_YARGS_ALIASES.items()
                  if long == key), None)
    if short is not None:
        forms += [
            ("short-alias", f"-{short}"),
            ("short-attached", f"-{short}=x"),
            ("short-dotted", f"-{short}.x"),
            ("short-group", f"-z{short}q"),
        ]
    return forms


def sample(row: catalog.Row) -> object:
    """A value of `row` other than its default."""
    if row.type == "bool":
        return not row.default
    if row.type == "enum":
        return next(value for value in row.values if value != row.default)
    if row.type == "int":
        return 3
    if row.type == "list":
        return {"permission": ["edit=deny"], "config": ["tool_output.max_lines=2000"],
                "mcp_off": ["srv"], "instruction_files": ["/inst.md"]}[row.name]
    return f"{row.name}-value"


def config_of(got) -> dict:
    """The config object a composition hands OpenCode, as data."""
    if got.mode == "host":
        assert got.options_file is not None
        return json.loads(got.options_file.text)
    return json.loads(got.env[opencode.CONFIG_ENV])


def at_path(obj: dict, parts) -> object:
    """The value at a dotted path's parts in a composed config object."""
    for part in parts:
        obj = obj[part]
    return obj


# -- the file -----------------------------------------------------------------------------

def test_opencode_has_a_composer_of_its_own_in_the_three_lists():
    assert HARNESS in catalog.HARNESSES and HARNESS in store.HARNESSES
    assert HARNESS in catalog.launcher()["harness"].values
    assert HARNESS in skills.HARNESSES
    cat = catalog.load(HARNESS)
    assert not catalog.plain(HARNESS) and cat.composer is None and cat.command is None
    assert "opencode" in compose.COMPOSERS
    assert cat.links is None and cat.passthrough and cat.signin is None
    assert not hasattr(cat, "launched_by")
    assert list(cat.modes) == ["interactive", "run", "host", "acp"]
    assert cat.modes["interactive"].words == "opencode"
    assert cat.modes["run"].words == "opencode run"
    assert cat.modes["host"].words == "turns' OpenCode host"
    assert cat.traits == catalog.Traits(cache=True, fork=True, identity="wrapper",
                                        resume=True, turns="host")
    assert [help_.name for help_ in cat.helps] == ["opencode", "run", "acp"]


def test_each_system_searches_where_opencodes_installers_put_it():
    search = catalog.load(HARNESS).search
    assert set(search) == {"linux", "macos", "windows"}
    assert all(paths and paths[0].endswith(".opencode/bin")
               for name, paths in search.items() if name != "windows")
    assert search["windows"][0] == "%USERPROFILE%\\.opencode\\bin"
    assert "%APPDATA%\\npm" in search["windows"]


def test_the_catalog_matches_opencodes_help():
    read = {("opencode", "--help"): HELP, ("opencode", "run", "--help"): RUN_HELP,
            ("opencode", "acp", "--help"): ACP_HELP,
            ("opencode", "--version"): "1.19.5\n"}
    found = catalog.diff(HARNESS, read=lambda argv: read[tuple(argv)])
    for one in found.helps:
        assert (one.removed, one.added, one.gone, one.error) == ((), (), (), None), one


# -- rows and modes -------------------------------------------------------------------------

FLAG_ROWS = [row for row in catalog.load(HARNESS)
             if any(spelling.flag for spelling in row.modes.values())
             and row.name not in ("cwd", "variant")]
ROW_MODES = [(row.name, mode) for row in FLAG_ROWS
             for mode in ("interactive", "run")]


@pytest.mark.parametrize(("name", "mode"), ROW_MODES)
def test_every_flag_row_composes_in_its_modes_and_is_refused_in_the_others(
        work, name, mode):
    row = catalog.row(HARNESS, name)
    value = sample(row)
    if mode in row.modes:
        got = in_mode(work, mode, **{name: value})
        assert got.mode == mode
        tokens = row.tokens(mode, value, cwd=str(work))
        assert tokens and list(got.argv[-len(tokens):]) == list(tokens)
    else:
        with pytest.raises(catalog.NotTaken) as caught:
            in_mode(work, mode, **{name: value})
        assert caught.value.row == name and caught.value.mode == mode


def expected_at(row: catalog.Row, agent: str = "build") -> tuple[tuple[str, ...], object]:
    """The config-object path and value a config row's sample composes."""
    parts = tuple(agent if part == "<agent>" else part
                  for part in row.config_path.split("."))
    value = sample(row)
    if "<item>" in parts:
        return tuple("srv" if part == "<item>" else part for part in parts), False
    if row.name == "permission":
        return parts, {"edit": "deny"}
    return parts, value


CONFIG_ROWS = [row for row in catalog.load(HARNESS) if row.config_path]


@pytest.mark.parametrize("row", CONFIG_ROWS, ids=[row.name for row in CONFIG_ROWS])
@pytest.mark.parametrize("mode", [*TARGET, "host"])
def test_every_config_row_is_present_in_the_object_in_each_mode(work, row, mode):
    got = in_mode(work, mode, agent="build", **{row.name: sample(row)})
    parts, want = expected_at(row)
    if row.name == "variant" and mode == "run":
        assert "--variant" in got.argv and "agent" not in config_of(got)
    elif row.name == "instruction_files" and mode == "host":
        assert "instructions" not in config_of(got)
        assert list(got.argv)[-2:] == ["--instruction-file", "/inst.md"]
    else:
        assert at_path(config_of(got), parts) == want


def test_a_row_wins_over_the_config_rows_own_path(work):
    got = in_mode(work, "interactive", agent="build", variant="high",
                  config=['agent={build={temperature=0.5}}',
                          "tool_output.max_lines=2000"])
    obj = config_of(got)
    assert obj["agent"] == {"build": {"variant": "high", "temperature": 0.5}}
    assert obj["tool_output"] == {"max_lines": 2000}


@pytest.mark.parametrize(("pattern", "owner"), catalog.config_refusals(HARNESS),
                         ids=[".".join(p) for p, _ in catalog.config_refusals(HARNESS)])
def test_every_refused_config_path_is_refused_naming_its_owner(work, pattern, owner):
    key = ".".join("build" if part == "*" else part for part in pattern)
    with pytest.raises(catalog.ConfigKey) as caught:
        in_mode(work, "run", config=[f"{key}=1"])
    assert owner in caught.value.problem


def _concrete(pattern) -> list[str]:
    """A refused pattern's parts with each `*` as one concrete name."""
    return ["build" if part == "*" else part for part in pattern]


def _refused_forms(pattern) -> list[str]:
    """The three items that set a refused path: its exact key, a key under it,
    and a shorter key whose table value holds it."""
    parts = _concrete(pattern)
    exact = ".".join(parts)
    forms = [f"{exact}=1", f"{exact}.under=1"]
    if len(parts) == 1:
        forms.append(f"{exact}={{inner=1}}")
    else:
        last = "bash" if pattern[-1] == "*" else parts[-1]
        forms.append(f"{'.'.join(parts[:-1])}={{{last}=1}}")
    return forms


@pytest.mark.parametrize(("pattern", "owner"), catalog.config_refusals(HARNESS),
                         ids=[".".join(p) for p, _ in catalog.config_refusals(HARNESS)])
def test_a_refused_config_path_is_refused_in_every_form(work, pattern, owner):
    del owner  # naming is the exact-key test's; overlapping paths may name either
    for item in _refused_forms(pattern):
        with pytest.raises(catalog.ConfigKey):
            in_mode(work, "run", config=[item])


@pytest.mark.parametrize("item", [
    'agent.build.permission.bash=allow',
    'agent.build={permission={bash="allow"}}',
    "compaction.auto=false",
    "server.port=4096",
    "mcp.foo={enabled=true}",
    'agent.build={model="a/b"}',
])
def test_the_named_refused_config_items_are_refused(work, item):
    with pytest.raises(catalog.ConfigKey):
        in_mode(work, "run", config=[item])


@pytest.mark.parametrize("item", [
    'agent.build={prompt="be brief"}', "mcp.foo={other=true}",
    "compactionx.auto=false",
])
def test_a_table_or_key_outside_the_refused_paths_passes(work, item):
    got = in_mode(work, "run", config=[item])
    assert got.mode == "run"


@pytest.mark.parametrize("item", [
    "small_model=a/b", "plugin=x", "agent.build.permission.bash=allow",
    "server.port=4096", 'agent.build={model="a/b"}',
])
def test_a_preset_config_key_a_row_posture_or_owner_sets_is_refused_at_check(item):
    problems = presets.check(
        write(f"[seat.checker]\nharness = \"opencode\"\nconfig = ['{item}']\n"),
        available=NONE)
    assert [(p.key, p.code) for p in problems if p.key == "config"] == [
        ("config", "config-key")]


@pytest.mark.parametrize("item", ["agent.build.prompt=be brief",
                                  "experimental.continue_loop_on_deny=true",
                                  "share=manual", "tool_output.max_lines=2000"])
def test_a_config_key_no_row_posture_or_owner_sets_passes(work, item):
    got = in_mode(work, "run", config=[item])
    parts, value = catalog.parse_setting(item)
    assert at_path(config_of(got), parts) == value


@pytest.mark.parametrize("name", ["steps", "variant"])
def test_an_agent_row_refuses_its_config_row_without_an_agent(work, name):
    with pytest.raises(opencode.NeedsAgent) as caught:
        in_mode(work, "interactive", **{name: sample(catalog.row(HARNESS, name))})
    assert caught.value.code == "needs-agent" and caught.value.row == name


def test_variant_in_run_needs_no_agent(work):
    got = in_mode(work, "run", variant="high")
    assert list(got.argv[-2:]) == ["--variant", "high"]


@pytest.mark.parametrize("bad", ["no-equals", "bad key=1", "a..b=1"])
def test_a_setting_item_that_does_not_parse_is_refused_naming_the_item(bad):
    with pytest.raises(catalog.BadValue) as caught:
        catalog.row(HARNESS, "config").check([bad])
    assert caught.value.code == "bad-value" and bad in caught.value.problem


def test_a_permission_item_takes_only_allow_ask_or_deny():
    row = catalog.row(HARNESS, "permission")
    assert row.check(["edit=deny", 'bash."*"=ask']) == ["edit=deny", 'bash."*"=ask']
    with pytest.raises(catalog.BadValue):
        row.check(["edit=maybe"])
    with pytest.raises(catalog.BadValue):
        catalog.parse(["--permission", "edit=maybe"], HARNESS, available=NONE)


def test_setting_items_are_checked_where_a_launch_reads_them(work):
    del work
    problems = presets.check(
        write('[seat.checker]\nharness = "opencode"\npermission = ["edit=maybe"]\n'),
        available=NONE)
    assert [(p.key, p.code) for p in problems if p.key == "permission"] == [
        ("permission", "bad-value")]


def test_every_env_names_owner_is_in_env_remove(work):
    assert opencode.DISABLE_AUTOCOMPACT_ENV in catalog.load(HARNESS).env_remove
    assert opencode.DISABLE_CLAUDE_CODE_ENV in catalog.load(HARNESS).env_remove
    assert opencode.CONFIG_ENV in catalog.load(HARNESS).env_remove
    got = in_mode(work, "interactive", read_claude_code=False)
    assert got.env[opencode.DISABLE_CLAUDE_CODE_ENV] == "1"
    got = in_mode(work, "interactive")
    assert opencode.DISABLE_CLAUDE_CODE_ENV not in got.env
    assert opencode.DISABLE_CLAUDE_CODE_ENV in got.unset_env


@pytest.mark.parametrize("mode", [*TARGET, "host"])
@pytest.mark.parametrize("compaction_enabled", [False, True], ids=["off", "on"])
def test_every_mode_takes_the_one_compaction_setting(work, mode, compaction_enabled):
    got = in_mode(work, mode, compaction_enabled=compaction_enabled)
    control = catalog.load(HARNESS).modes[mode].compaction_off
    assert control is not None
    assert dict(control.env) == {opencode.DISABLE_AUTOCOMPACT_ENV: "1"}
    assert "model_context_window" not in config_of(got)
    assert "model_auto_compact_token_limit" not in config_of(got)
    if compaction_enabled:
        assert opencode.DISABLE_AUTOCOMPACT_ENV not in got.env
        assert "compaction" not in config_of(got)
        assert opencode.DISABLE_AUTOCOMPACT_ENV in got.unset_env
        assert not got.compaction_controlled
    else:
        assert got.env[opencode.DISABLE_AUTOCOMPACT_ENV] == "1"
        assert config_of(got)["compaction"] == {"auto": False}
        assert opencode.DISABLE_AUTOCOMPACT_ENV not in got.unset_env
        assert got.compaction_controlled


def test_mode_of_is_opencodes_own():
    assert opencode.mode_of("terminal") == ("interactive", False, [])
    assert opencode.mode_of("headless") == ("run", False, [])
    assert opencode.mode_of("terminal", turns=True) == (
        "interactive", False, [opencode.HOST_WARNING])
    assert opencode.mode_of("terminal", turns=True, host_available=True) == (
        "host", True, [])
    assert opencode.mode_of("headless", turns=True, host_available=True) == (
        "host", True, [])
    assert opencode.mode_of("terminal", identity="name") == ("host", True, [])
    assert opencode.mode_of("headless", identity="name") == ("host", True, [])
    assert presets.mode_of(HARNESS, "headless", available=NONE) == ("run", False, [])


def named(work: Path, brief: str | None = None, *, target: str = "terminal",
          comms_wrapper: bool = True, comms_headless: bool = True,
          host: str | None = HOST_BIN, resume: bool = False,
          fork_of: str | None = None, session_id: str | None = None, **typed):
    """A launch with a comms name, composed straight at the composer: comms and
    turns linked, comms offering its OpenCode wrapper."""
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                  skills_dir="/state/skills", brief=brief, host=host,
                  modules=frozenset({"turns", "comms"}),
                  comms_wrapper=comms_wrapper, comms_headless=comms_headless,
                  resume=resume, fork_of=fork_of, session_id=session_id)
    values = {"harness": HARNESS, "cwd": str(work), "target": target,
              "identity": "ann", **typed}
    return opencode.compose(values, ctx)


def test_a_launch_with_a_name_runs_comms_opencode_wrapper(work):
    got = named(work, brief="hi", scope="proj", director=["lead"], model="prov/m")
    assert got.mode == "host"
    argv = list(got.argv)
    assert argv[:4] == ["moxi", "comms", "opencode", "--name"]
    assert argv[4] == "ann"
    assert argv[5:9] == ["--scope", "proj", "--director", "lead"]
    assert "--model" in argv and argv[argv.index("--model") + 1] == "prov/m"
    assert "--cwd" not in argv
    assert "--options-file" in argv and "--instructions-file" in argv
    assert got.options_file is not None and got.instructions_file is not None
    assert got.first is not None and got.prompt is None


def test_a_headless_launch_with_a_name_gives_the_wrapper_its_flags(work):
    got = named(work, brief="do it", target="headless", headless_exit=["done"])
    argv = list(got.argv)
    assert argv[:4] == ["moxi", "comms", "opencode", "--name"]
    assert "--no-window" not in argv
    assert argv[argv.index("--headless") + 1:argv.index("--headless") + 4] == \
        ["--exit", "done", "--brief"]
    assert argv[argv.index("--brief") + 1] == got.prompt
    assert got.first is None and got.prompt is not None


def test_a_named_launch_resume_and_fork_go_through_the_wrapper(work):
    resumed = named(work, brief="hi", resume=True, session_id="ses_1")
    assert list(resumed.argv)[-2:] == ["--resume", "ses_1"]
    forked = named(work, brief="hi", fork_of="ses_1")
    assert list(forked.argv)[-2:] == ["--fork", "ses_1"]


def test_a_named_launch_is_refused_where_comms_or_the_host_cant_take_it(work):
    with pytest.raises(common.NotYet) as caught:
        named(work, brief="hi", comms_wrapper=False)
    assert "moxi-comms" in caught.value.hint
    with pytest.raises(common.NotYet, match="OpenCode host"):
        named(work, brief="hi", host=None)
    with pytest.raises(common.NotYet, match="headless"):
        named(work, brief="hi", target="headless", comms_headless=False)


def test_a_named_launch_passes_no_extra_flags_on(work):
    with pytest.raises(catalog.WrapperFlags) as caught:
        named(work, brief="hi", **{catalog.EXTRA: ["--mini"]})
    assert caught.value.harness == "opencode"
    assert "moxi comms opencode" in caught.value.hint


def test_a_name_without_comms_is_ignored_with_one_warning(work):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                  skills_dir="/state/skills", modules=frozenset({"turns"}),
                  host=HOST_BIN)
    got = opencode.compose({"harness": HARNESS, "cwd": str(work),
                            "target": "terminal", "identity": "ann"}, ctx)
    assert got.argv[0] == HOST_BIN
    assert any("identity ann is ignored" in line for line in got.warnings)


def test_mode_of_a_named_launch_refuses_what_it_needs(monkeypatch):
    monkeypatch.setattr(presets, "_opencode_host_installed", lambda: True)
    monkeypatch.setattr(presets, "comms_wrapper", lambda harness, api=None: True)
    monkeypatch.setattr(presets, "comms_headless",
                        lambda api: frozenset({"opencode"}))
    assert presets.mode_of(HARNESS, "terminal", identity="ann",
                           available=lambda name: True) == ("host", True, [])
    monkeypatch.setattr(presets, "comms_wrapper", lambda harness, api=None: False)
    with pytest.raises(presets.NotYet, match="OpenCode wrapper"):
        presets.mode_of(HARNESS, "terminal", identity="ann",
                        available=lambda name: True)


def test_a_launch_with_unhosted_instructions_is_refused(work):
    found = presets.read(write(""))
    resolved = presets.resolve(
        Request(typed={"harness": HARNESS}, cwd=str(work), off_posture=True),
        presets=found, available=NONE)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                  mode=resolved.mode, chosen=frozenset(resolved.chosen),
                  instructions="stand here")
    with pytest.raises(opencode.NotCarried):
        compose.compose(resolved.values, ctx)


def test_a_bare_launch_starts_opencode_at_its_cwd(work):
    assert list(composed(work, target="terminal").argv) == ["opencode", str(work)]
    assert list(composed(work, target="slot").argv) == ["opencode", str(work)]
    assert config_of(composed(work, target="terminal")) == {}


@pytest.mark.parametrize("mode", ["interactive", "run", "host"])
def test_skills_keep_list_maps_to_permission_and_hashes_the_whole_object(work, mode):
    got = in_mode(work, mode, skills=["review", "commit"],
                  config=["tool_output.max_lines=2000"])
    obj = config_of(got)
    assert obj["permission"]["skill"] == {
        "*": "deny", "commit": "allow", "review": "allow"}
    text = json.dumps(obj, sort_keys=True)
    assert got.skills_hash == skills.digest(text)
    assert got.values[skills.DIGEST] == got.skills_hash


def test_a_bare_launch_hashes_its_empty_config_object(work):
    got = composed(work, target="terminal")
    assert got.skills_hash == skills.digest("{}")
    assert got.values[skills.DIGEST] == got.skills_hash


def test_two_hosted_sessions_of_one_role_share_one_hash_and_file(work):
    first = hosted(work, "hi", target="slot", session_id="s1", instructions="one",
                   skills=["review"])
    second = hosted(work, "hi", target="slot", session_id="s2", instructions="two",
                    skills=["review"])
    assert first.skills_hash == second.skills_hash
    assert first.options_file is not None and second.options_file is not None
    assert first.options_file.path == second.options_file.path
    assert first.options_file.text == second.options_file.text


@pytest.mark.parametrize("permission", [
    "skill.review=deny",
    "skill.foo=allow",
    "skill=ask",
])
def test_permission_skill_and_skills_keep_list_are_refused_together(work, permission):
    with pytest.raises(catalog.Refused) as caught:
        composed(work, permission=[permission], skills=["review"])
    assert caught.value.row == "skills"
    assert caught.value.problem == (
        "the skills row and the permission row both set permission.skill")


def test_a_headless_launch_takes_its_first_turn_as_the_message(work):
    got = composed(work, brief="hi", target="headless", model="opencode/big-pickle",
                   agent="build", variant="high", output_format="json")
    text = common.first_turn("ann", brief="hi")
    assert got.mode == "run" and got.prompt == text and got.brief_file is None
    assert list(got.argv) == ["opencode", "run", text, "--dir", str(work),
                              "-m", "opencode/big-pickle", "--variant", "high",
                              "--agent", "build", "--format", "json"]


def test_the_tui_takes_its_first_turn_on_prompt(work):
    got = composed(work, brief="do it", target="terminal")
    text = common.first_turn("ann", brief="do it")
    assert list(got.argv) == ["opencode", str(work), "--prompt", text]


def test_a_headless_launch_needs_a_first_turn(work):
    with pytest.raises(common.NoBrief):
        composed(work, target="headless")


def test_the_posture_rows_need_off_posture(work):
    rows = catalog.load(HARNESS)
    assert [row.name for row in rows if row.posture] == ["auto_approve", "permission"]
    assert [row.name for row in rows if row.owned] == ["cwd"]
    found = presets.read(write(""))
    with pytest.raises(presets.OffPosture):
        presets.resolve(Request(typed={"harness": HARNESS, "auto_approve": True},
                                cwd=str(work)), presets=found, available=NONE)


@pytest.mark.parametrize(("act", "kw"), [("resume", {"resume": True}),
                                         ("fork", {"fork_of": "ses_1"})])
def test_a_resume_or_a_fork_is_refused_naming_the_act(work, act, kw):
    with pytest.raises(common.NotYet) as caught:
        composed(work, target="terminal", **kw)
    assert caught.value.code == "not-yet" and caught.value.row == act


# -- flags a launch never passes on ------------------------------------------------------------

HELD = sorted(catalog.HELD_FLAGS[HARNESS])


@pytest.mark.parametrize("flag", HELD)
def test_every_held_flag_is_refused_with_what_to_do_instead(work, flag):
    with pytest.raises(catalog.HeldFlag) as caught:
        composed(work, target="terminal", extra=[flag, "x"])
    assert caught.value.token == flag and caught.value.code == "owned"
    assert caught.value.hint == catalog.HELD_FLAGS[HARNESS][flag]
    assert "a flag of OpenCode" in caught.value.problem
    with pytest.raises(catalog.HeldFlag):
        catalog.parse(["--", f"{flag}=x" if flag.startswith("--") else flag], HARNESS,
                      available=NONE)


def test_every_held_flag_is_one_opencodes_help_lists():
    others = {flag for help_ in catalog.load(HARNESS).helps for flag in help_.others}
    assert set(HELD) <= others


def test_a_resume_flag_names_the_launchers_resume_and_a_fork_flag_its_fork():
    held = catalog.HELD_FLAGS[HARNESS]
    for flag in ("--continue", "--session", "-c", "-s"):
        assert "moxi launcher resume" in held[flag]
    assert "moxi launcher fork" in held["--fork"]


@pytest.mark.parametrize("flag", sorted(catalog.POSTURE_FLAGS[HARNESS]) + ["--auto"])
def test_a_flag_that_approves_every_ask_is_refused_naming_auto_approve(work, flag):
    with pytest.raises(catalog.Owned) as caught:
        composed(work, target="terminal", extra=[flag])
    assert caught.value.row == "auto_approve" and caught.value.code == "owned"


REFUSED_KEYS = [
    *(("held", flag, catalog.HeldFlag) for flag in catalog.HELD_FLAGS[HARNESS]),
    *(("posture", flag, catalog.PostureFlag) for flag in catalog.POSTURE_FLAGS[HARNESS]),
    *(("owned", spelling.flag, catalog.Owned)
      for row in catalog.load(HARNESS) if row.owned or row.posture
      for spelling in row.modes.values() if spelling.flag),
]
REFUSED_EXPANSIONS = [
    (kind, flag, form, token, error)
    for kind, flag, error in REFUSED_KEYS
    for form, token in expansion_forms(flag)
]


@pytest.mark.parametrize(("kind", "flag", "form", "token", "error"), REFUSED_EXPANSIONS,
                         ids=[f"{kind}-{flag}-{form}"
                              for kind, flag, form, _, _ in REFUSED_EXPANSIONS])
def test_every_held_posture_and_owned_key_is_refused_in_every_yargs_expansion(
        kind, flag, form, token, error):
    del kind, flag, form
    with pytest.raises(error):
        catalog.refuse_passthrough(HARNESS, [token], "interactive")


def test_opencodes_yargs_alias_table_is_the_one_in_the_binary():
    assert catalog.OPENCODE_YARGS_ALIASES == {
        "c": "continue",
        "f": "file",
        "h": "help",
        "i": "interactive",
        "m": "model",
        "p": "password",
        "s": "session",
        "u": "username",
        "v": "version",
    }


def test_an_opencode_flag_form_the_classifier_does_not_cover_is_refused():
    with pytest.raises(catalog.UnclassifiedFlag):
        catalog.refuse_passthrough(HARNESS, ["---future-flag"])


def test_a_harness_whose_command_reads_no_camelcase_compares_flags_as_spelled():
    catalog.refuse_passthrough(
        "codex", ["--dangerouslyBypassApprovalsAndSandbox"], off_posture=True)
    with pytest.raises(catalog.PostureFlag):
        catalog.refuse_passthrough("codex", ["--dangerously-bypass-approvals-and-sandbox"])


def test_another_flag_passes_on_last(work):
    got = composed(work, target="terminal", extra=["--mini"])
    assert list(got.argv) == ["opencode", str(work), "--mini"]


# -- words a launch never passes on ----------------------------------------------------------

#: The commands OpenCode 1.19.5's `opencode --help` lists, aliases included, without its
#: `[project]`.
COMMANDS = {"completion", "acp", "mcp", "attach", "run", "debug", "providers", "auth",
            "agent", "upgrade", "uninstall", "serve", "web", "models", "stats", "export",
            "import", "github", "pr", "session", "plugin", "plug", "db"}
WORDS = catalog.HELD_POSITIONALS[HARNESS]["interactive"]


@pytest.mark.parametrize("extra", [
    ["/some/other"], ["other"], ["--mini", "/some/other"], ["--mini", "true", "/some/other"],
    ["--no-replay", "/some/other"], ["--log-level", "INFO", "/some/other"],
    ["--log-level=INFO", "/some/other"], ["--printLogs", "/some/other"],
    ["--noReplay", "/some/other"], ["--demo", "/some/other"],
    ["--replay", "/some/other"], ["-mv", "/some/other"],
])
def test_a_project_word_is_refused_in_the_tui_naming_why_dir_is_held(work, extra):
    word = extra[-1]
    with pytest.raises(catalog.HeldPositional) as caught:
        composed(work, target="terminal", extra=extra)
    assert caught.value.token == word and caught.value.code == "owned"
    assert caught.value.problem == (f"{word} would be the project folder OpenCode starts "
                                    "in, which a launch does not pass on")
    assert caught.value.hint == WORDS.project


@pytest.mark.parametrize("group", ["-m5", "-vm5", "-m1e5"])
def test_a_numeric_value_ends_a_short_group_before_the_project_word(work, group):
    with pytest.raises(catalog.HeldPositional) as caught:
        composed(work, target="terminal", extra=[group, "/some/other"])
    assert caught.value.token == "/some/other"


@pytest.mark.parametrize("value", ["true", "false"])
def test_a_negated_switch_takes_no_boolean_value_before_the_project_word(work, value):
    with pytest.raises(catalog.HeldPositional) as caught:
        composed(work, target="terminal", extra=["--no-mini", value])
    assert caught.value.token == value


@pytest.mark.parametrize(("word", "flag"), [("serve", "--port"), ("web", "--port"),
                                            ("attach", "--attach")])
def test_a_command_that_serves_or_attaches_is_refused_naming_why_its_flags_are_held(
        work, word, flag):
    with pytest.raises(catalog.HeldPositional) as caught:
        composed(work, target="slot", extra=[word, "http://localhost:4096"])
    assert caught.value.token == word
    assert caught.value.problem == f"{word} is a command of OpenCode that a launch does not pass on"
    reason = catalog.HELD_FLAGS[HARNESS][flag].partition("; ")[0]
    assert caught.value.hint == f"{reason}; leave {word} out"


@pytest.mark.parametrize("spelled", ["--print-logs", "--printLogs", "--replay", "--demo"])
def test_a_command_after_a_known_switch_is_still_refused(work, spelled):
    with pytest.raises(catalog.HeldPositional) as caught:
        composed(work, target="terminal", extra=[spelled, "serve"])
    assert caught.value.token == "serve"


@pytest.mark.parametrize("extra", [
    ["--log-level", "DEBUG"], ["--mini", "false"],
    ["--replay-limit", "5", "--mini"], ["models"],
    ["--PRINT-LOGS", "/some/other"],
    ["--print-Logs", "serve"], ["-vm", "/some/other"],
])
def test_a_flags_value_another_command_or_a_word_after_a_dash_dash_passes_on_in_the_tui(
        work, extra):
    got = composed(work, target="terminal", extra=extra)
    assert list(got.argv) == ["opencode", str(work), *extra]


@pytest.mark.parametrize("extra", [
    ["--prompt", "fix the build"], ["pr", "12"], ["--", "/some/other"],
    ["--mini", "--", "serve"], ["--", "--yolo"],
])
def test_a_prompt_or_second_separator_is_refused_in_the_tui(work, extra):
    with pytest.raises(catalog.PassedPrompt):
        composed(work, target="terminal", extra=extra)


@pytest.mark.parametrize("word", ["/some/other", "serve", "web", "attach"])
def test_a_headless_launch_refuses_a_passed_on_message(work, word):
    with pytest.raises(catalog.PassedPrompt):
        composed(work, brief="hi", target="headless", extra=[word])


def test_the_held_and_passed_commands_are_the_ones_opencodes_help_lists():
    assert WORDS.commands | set(WORDS.held) == COMMANDS
    assert not WORDS.commands & set(WORDS.held)
    assert {"serve", "web", "attach"} <= set(WORDS.held)


# -- the environment -------------------------------------------------------------------------

@pytest.mark.parametrize("mode", list(TARGET))
@pytest.mark.parametrize("windows", [False, True])
def test_a_callers_owned_opencode_names_never_reach_the_child(work, mode, windows):
    got = in_mode(work, mode)
    assert set(catalog.load(HARNESS).env_remove) == set(OWNED_ENV)
    assert set(got.unset_env) == set(OWNED_ENV) - {opencode.CONFIG_ENV}
    caller = {"PATH": "/bin", **{name: "x" for name in OWNED_ENV}}
    if windows:
        caller = {name.lower() if name != "PATH" else name: value
                  for name, value in caller.items()}
    env = common.child_env(caller, got, is_windows=windows)
    assert env["PATH"] == "/bin"
    assert not {name.upper() for name in env} & (set(OWNED_ENV) - {opencode.CONFIG_ENV})
    assert env[opencode.CONFIG_ENV] == got.env[opencode.CONFIG_ENV] != "x"


# -- host mode -----------------------------------------------------------------------------

HOST_FLAG_ROWS = [row for row in catalog.load(HARNESS)
                  if "host" in row.modes and row.modes["host"].flag
                  and row.name != "cwd"]
HOST_REFUSED_ROWS = [row for row in catalog.load(HARNESS)
                     if any(spelling.flag for spelling in row.modes.values())
                     and "host" not in row.modes]


@pytest.mark.parametrize("row", HOST_FLAG_ROWS, ids=[row.name for row in HOST_FLAG_ROWS])
def test_every_host_flag_row_composes_its_host_spelling(work, row):
    got = hosted(work, target="slot", **{row.name: sample(row)})
    tokens = row.tokens("host", sample(row), cwd=str(work))
    argv = list(got.argv)
    assert got.mode == "host" and argv[0] == HOST_BIN
    start = argv.index(tokens[0])
    assert argv[start:start + len(tokens)] == list(tokens)


@pytest.mark.parametrize("row", HOST_FLAG_ROWS, ids=[row.name for row in HOST_FLAG_ROWS])
def test_every_host_spelling_parses(row):
    value = sample(row)
    tokens = row.tokens("host", value, cwd="/work")
    parsed = catalog.parse(tokens, HARNESS, available=NONE)
    assert parsed.values[row.name] == value


@pytest.mark.parametrize("row", HOST_REFUSED_ROWS,
                         ids=[row.name for row in HOST_REFUSED_ROWS])
def test_every_row_the_host_refuses_is_refused(work, row):
    with pytest.raises(catalog.NotTaken) as caught:
        hosted(work, target="slot", **{row.name: sample(row)})
    assert caught.value.row == row.name and caught.value.mode == "host"


def test_a_host_launch_spells_its_cwd_as_the_host_cwd(work):
    got = hosted(work, target="slot")
    argv = list(got.argv)
    assert argv[argv.index("--cwd") + 1] == str(work)


def test_a_host_launch_hands_its_config_object_in_a_sorted_private_file(work):
    got = hosted(work, target="slot", agent="build", steps=3,
                 config=["tool_output.max_lines=2000"])
    assert got.prompt is None and got.options_file is not None
    assert opencode.CONFIG_ENV not in got.env
    obj = config_of(got)
    assert obj == {"agent": {"build": {"steps": 3}},
                   "tool_output": {"max_lines": 2000}}
    assert got.options_file.text == json.dumps(obj, sort_keys=True)
    assert got.options_file.path == str(
        Path("/state/skills") / f"{got.skills_hash}.json")
    assert "--options-file" in got.argv


def test_a_host_launch_writes_identity_instructions_and_posture_to_its_file(work):
    got = hosted(work, target="slot", instructions="stand here")
    assert got.instructions_file is not None
    assert got.instructions_file.path == str(Path("/state/runs") / "r1.opencode.md")
    assert "stand here" in got.instructions_file.text
    assert str(work) in got.instructions_file.text
    argv = list(got.argv)
    assert argv[argv.index("--instructions-file") + 1] == got.instructions_file.path


def test_host_instruction_files_follow_turns_own_file(work, tmp_path):
    found = modules.load("turns", interface=compose.TURNS_INTERFACE)
    if not found.ok:
        pytest.skip("needs a turns that offers the interface the launcher calls")

    extra = [str(tmp_path / "one.md"), str(tmp_path / "two.md")]
    runs_dir = tmp_path / "runs"
    got = hosted(work, target="slot", instruction_files=extra,
                 runs_dir=str(runs_dir))
    assert got.options_file is not None and got.instructions_file is not None
    common.write_prompt(got.options_file)
    common.write_prompt(got.instructions_file)
    parsed = found.api.opencode.launch_args(got.argv[1:])
    assert "instructions" not in parsed["options"]
    assert parsed["instruction_files"] == extra


def test_a_host_launch_takes_its_first_turn_through_turns(work):
    got = hosted(work, brief="do it", target="slot")
    text = common.first_turn("ann", brief="do it")
    assert got.first == text and got.prompt is None
    assert text not in got.argv


def test_a_windowless_host_launch_ends_with_its_first_turn(work):
    from moxi_launcher import first, store as launch_store

    got = hosted(work, brief="do it", target="headless")
    assert list(got.argv)[-1] == "--no-window"
    row = launch_store.LaunchRow(
        **{**dict.fromkeys(launch_store.COLUMNS), "request_id": "r1",
           "harness": HARNESS, "target": "headless",
           "values_json": json.dumps(got.values), "argv_json": json.dumps(got.argv)})
    assert first.ends_with_its_turn(row)


def test_a_host_launch_with_no_first_turn_in_a_window_owes_none(work):
    got = hosted(work, target="terminal")
    assert got.first is None and "--no-window" not in got.argv


def test_a_headless_host_launch_needs_a_first_turn(work):
    with pytest.raises(common.NoBrief):
        hosted(work, target="headless")


def test_a_host_resume_and_fork_go_through_the_host(work):
    resumed = hosted(work, target="slot", resume=True, session_id="ses_1")
    assert list(resumed.argv)[-2:] == ["--resume", "ses_1"]
    forked = hosted(work, target="slot", fork_of="ses_1")
    assert list(forked.argv)[-2:] == ["--fork", "ses_1"]


def test_a_host_launch_refuses_flags_passed_on(work):
    with pytest.raises(opencode.NotCarried) as caught:
        hosted(work, target="slot", extra=["--mini"])
    assert caught.value.code == "not-carried"


def test_a_host_launch_falls_back_with_one_warning_when_the_host_cant_start(work):
    assert opencode.mode_of("terminal", turns=True, host_available=False) == (
        "interactive", False, [opencode.HOST_WARNING])
    got = composed(work, target="terminal")
    assert got.mode == "interactive"


def test_every_b3_env_name_is_in_env_remove():
    for name in ("OPENCODE_SERVER_PASSWORD", "OPENCODE_SERVER_USERNAME"):
        assert name in catalog.load(HARNESS).env_remove


def test_the_tick_learns_a_run_launchs_session_id_from_its_json_log(tmp_path):
    from moxi_launcher import store as launch_store, tick

    log = tmp_path / "run.log"
    log.write_text('not json\n{"type":"step_start","sessionID":"ses_42"}\n',
                   encoding="utf-8")
    assert tick.opencode_run_session_id(log) == "ses_42"
    log.write_text('{"type":"x","properties":{"sessionID":"ses_43"}}\n',
                   encoding="utf-8")
    assert tick.opencode_run_session_id(log) == "ses_43"
    assert tick.opencode_run_session_id(tmp_path / "missing.log") is None
    conn = launch_store.connect(tmp_path / "launcher.db")
    try:
        launch_store.insert(
            conn, request_id="r9", by="ann", harness="opencode", target="headless",
            cwd="/work", values={"mode": "run", "output_format": "json"},
            argv=["opencode", "run", "hi"], env={}, posture="")
        row = launch_store.get(conn, "r9")
        # Point the run log read at the file just written.
        import moxi_launcher.tick as tick_mod

        original = tick_mod._run_log
        tick_mod._run_log = lambda rid, env=None: str(log)
        try:
            tick._learn_opencode_run_session(conn, row, env={})
        finally:
            tick_mod._run_log = original
        assert launch_store.get(conn, "r9").session_id == "ses_43"
    finally:
        conn.close()


# -- keep-warm and recycle on expiry ----------------------------------------------------


def direct(work: Path, *, mode: str = "host", target: str = "headless", **typed):
    """A launch composed straight at the composer in `mode`, turns linked."""
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                  skills_dir="/state/skills", brief="do it", mode=mode,
                  host=HOST_BIN if mode == "host" else None,
                  modules=frozenset({"turns", "cache"}))
    values = {"harness": HARNESS, "cwd": str(work), "target": target, **typed}
    return opencode.compose(values, ctx)


@pytest.mark.parametrize("expiry, want", [("off", ("exit",)), ("clear", ("exit", "clear")),
                                          ("compact", ("exit", "compact"))])
def test_a_host_launch_grants_turns_the_command_its_recycle_row_names(
        work, monkeypatch, expiry, want):
    real, seen = common.stamps, []

    def stamps(*args, **kwargs):
        seen.append(kwargs.get("granted"))
        return real(*args, **kwargs)

    monkeypatch.setattr(common, "stamps", stamps)
    direct(work, recycle_on_expiry=expiry)
    assert seen == [want]


def test_a_headless_host_launch_takes_keep_warm_and_recycle_on_expiry(work):
    got = direct(work, keep_warm="on", recycle_on_expiry="clear")
    assert got.mode == "host" and "--no-window" in got.argv
    assert got.values["keep_warm"] == "on"
    assert got.values["recycle_on_expiry"] == "clear"


def test_a_named_headless_launch_takes_keep_warm(work):
    got = named(work, brief="do it", target="headless", headless_exit=["done"],
                keep_warm="on")
    assert got.mode == "host"


@pytest.mark.parametrize("mode, target", [("interactive", "terminal"), ("run", "headless")])
@pytest.mark.parametrize("row, value", [("keep_warm", "on"), ("recycle_on_expiry", "clear"),
                                        ("recycle_on_expiry", "compact")])
def test_outside_host_mode_the_cache_rows_are_refused_naming_the_host(
        work, mode, target, row, value):
    with pytest.raises(opencode.NotCarried) as caught:
        direct(work, mode=mode, target=target, **{row: value})
    assert caught.value.code == "not-carried" and caught.value.row == row
    assert "turns' OpenCode host" in caught.value.problem
    assert "moxi-turns" in caught.value.hint


@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("row, value", [("keep_warm", "on"), ("recycle_on_expiry", "clear"),
                                        ("recycle_on_expiry", "compact")])
def test_a_host_launch_with_a_window_refuses_the_cache_rows_naming_why(
        work, target, row, value):
    with pytest.raises(opencode.NotCarried) as caught:
        direct(work, target=target, **{row: value})
    assert caught.value.row == row
    assert "half-typed prompt" in caught.value.problem
    assert "headless" in caught.value.hint
    with pytest.raises(opencode.NotCarried):
        named(work, brief="do it", target=target, **{row: value})


def test_the_cache_rows_off_are_taken_in_every_mode_and_window(work):
    for mode, target in (("interactive", "terminal"), ("run", "headless"),
                         ("host", "terminal"), ("host", "slot")):
        direct(work, mode=mode, target=target, keep_warm="off", recycle_on_expiry="off")


# -- the line for a model the cache rows can't act on ---------------------------------------


@pytest.fixture
def lifetimes(monkeypatch):
    """cache's answers by model: no row, a free row, a short lifetime and a long one. The
    list returned holds each call."""
    table = {("google", "gemini-a"): None, ("openrouter", "maker/model-a"): None,
             ("opencode", "free-a"): 0, ("anthropic", "claude-a"): 300,
             ("edge", "at-360"): 360, ("openai", "gpt-a"): 1800}
    asked = []

    def lifetime_s(harness, provider, model):
        asked.append((harness, provider, model))
        return table[provider, model]

    cache_is(monkeypatch, SimpleNamespace(lifetime_s=lifetime_s))
    return asked


def cache_is(monkeypatch, api, *, ok: bool = True) -> None:
    """Make `api` the cache a composer loads; every other module loads as it is."""
    real = modules.load

    def load(name, **kwargs):
        if name == "cache":
            return SimpleNamespace(ok=ok, api=api, reason="")
        return real(name, **kwargs)

    monkeypatch.setattr(modules, "load", load)


BOTH = {"keep_warm": "on", "recycle_on_expiry": "clear"}
NO_ROW = ("cache has no lifetime for that model (a [[lifetime]] row in cache's config "
          "adds one)")
FREE = "the model is free, so cache counts no lifetime for it"


def short(seconds: int) -> str:
    return (f"its cache lasts {seconds} s, and acting before it expires needs more than "
            "360 s")


@pytest.mark.parametrize("model, rows, named_rows, why", [
    ("google/gemini-a", {"keep_warm": "on"}, "keep_warm", NO_ROW),
    ("google/gemini-a", {"recycle_on_expiry": "clear"}, "recycle_on_expiry", NO_ROW),
    ("google/gemini-a", {"recycle_on_expiry": "compact"}, "recycle_on_expiry", NO_ROW),
    ("openrouter/maker/model-a", BOTH, "keep_warm and recycle_on_expiry", NO_ROW),
    ("opencode/free-a", {"keep_warm": "on"}, "keep_warm", FREE),
    ("opencode/free-a", BOTH, "keep_warm and recycle_on_expiry", FREE),
    ("anthropic/claude-a", {"keep_warm": "on"}, "keep_warm", short(300)),
    ("anthropic/claude-a", {"recycle_on_expiry": "compact"}, "recycle_on_expiry compact",
     short(300)),
    ("anthropic/claude-a", {"keep_warm": "on", "recycle_on_expiry": "compact"},
     "keep_warm and recycle_on_expiry compact", short(300)),
    ("anthropic/claude-a", BOTH, "keep_warm", short(300)),
    ("edge/at-360", {"keep_warm": "on"}, "keep_warm", short(360)),
])
def test_a_model_a_cache_row_cant_act_on_gets_one_line_and_launches(
        work, lifetimes, model, rows, named_rows, why):
    got = direct(work, model=model, **rows)
    assert got.warnings == (f"{named_rows} can't act on {model}: {why}",)
    assert got.mode == "host" and model in got.argv
    assert {name: got.values[name] for name in rows} == rows
    provider, _, name = model.partition("/")
    assert lifetimes == [(HARNESS, provider, name)]


@pytest.mark.parametrize("typed", [
    {"model": "openai/gpt-a", "keep_warm": "on", "recycle_on_expiry": "compact"},
    {"model": "openai/gpt-a", **BOTH},
    {"model": "anthropic/claude-a", "recycle_on_expiry": "clear"},
    {"model": "google/gemini-a", "keep_warm": "off", "recycle_on_expiry": "off"},
    {"model": "google/gemini-a"},
    BOTH,
])
def test_a_launch_whose_cache_rows_can_act_are_off_or_name_no_model_gets_no_line(
        work, lifetimes, typed):
    assert direct(work, **typed).warnings == ()


def test_a_named_headless_launch_gets_the_line_too(work, lifetimes):
    got = named(work, brief="do it", target="headless", headless_exit=["done"],
                keep_warm="on", model="google/gemini-a")
    assert got.warnings == (f"keep_warm can't act on google/gemini-a: {NO_ROW}",)


def unreadable(harness, provider, model):
    raise ValueError("the table does not load")


@pytest.mark.parametrize("api, ok", [
    (None, False), (SimpleNamespace(), True), (SimpleNamespace(lifetime_s=unreadable), True),
], ids=["absent", "older", "unreadable-table"])
def test_a_cache_that_cant_say_gives_no_line(work, monkeypatch, api, ok):
    cache_is(monkeypatch, api, ok=ok)
    assert direct(work, model="google/gemini-a", keep_warm="on").warnings == ()


def test_the_line_reads_the_installed_caches_own_table(work):
    modules.reset()
    for model, why in (("google/no-such-model", NO_ROW), ("opencode/big-pickle", FREE),
                       ("anthropic/any-model", short(300))):
        got = direct(work, model=model, keep_warm="on")
        assert got.warnings == (f"keep_warm can't act on {model}: {why}",)
    assert direct(work, model="openai/gpt-6-astra", keep_warm="on").warnings == ()


# -- the acp target ----------------------------------------------------------------------

ACP_BIN = "/bin/moxi-turns-acp-host"


def over_acp(work: Path, *, chosen=(), compaction_enabled: bool = True, **typed):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                  chosen=frozenset(chosen), acp_host=ACP_BIN,
                  modules=frozenset({"turns"}), compaction_enabled=compaction_enabled)
    return compose.compose({"harness": HARNESS, "cwd": str(work), "target": "acp",
                            **typed}, ctx)


def test_an_acp_launch_runs_turns_acp_host_with_its_cwd_alone(work):
    got = over_acp(work)
    assert (got.mode, got.target) == ("acp", "acp")
    assert got.argv[:5] == (ACP_BIN, "--harness", HARNESS, "--cwd", str(work))
    assert not [word for word in got.argv if word.startswith("--agent-arg")]
    assert catalog.load(HARNESS).modes["acp"].words == "opencode acp"
    kept = {"OPENCODE_CONFIG", "OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR",
            "OPENCODE_PERMISSION"}
    assert set(OWNED_ENV) - kept <= set(got.unset_env)
    assert kept.isdisjoint(got.unset_env)
    child = common.child_env({name: f"person-{name}" for name in kept}, got)
    assert {name: child[name] for name in kept} == {
        name: f"person-{name}" for name in kept}


@pytest.mark.parametrize("row, value", [("agent", "plan"), ("auto_approve", True),
                                        ("permission", ["bash=deny"])])
def test_a_row_the_acp_mode_does_not_take_is_refused_when_chosen(work, row, value):
    with pytest.raises(catalog.NotTaken) as caught:
        over_acp(work, chosen=(row,), **{row: value})
    assert caught.value.row == row and "opencode acp" in str(caught.value)
    # Only a default, it is left out and the launch's row says so.
    defaulted = over_acp(work, **{row: value})
    assert row in defaulted.values["not_applied"]
    assert row in defaulted.not_applied


def test_the_compaction_setting_reaches_an_acp_launch(work):
    off = over_acp(work, compaction_enabled=False)
    assert off.env["OPENCODE_DISABLE_AUTOCOMPACT"] == "1"
    assert "OPENCODE_DISABLE_AUTOCOMPACT" not in off.unset_env and not off.warnings
    assert "OPENCODE_DISABLE_AUTOCOMPACT" not in over_acp(work).env
