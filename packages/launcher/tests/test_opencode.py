"""OpenCode's entry as a plain harness: its catalog file, read by the general composer;
each row composed in the modes it names and refused in the others; the flags a launch
never passes on; and the environment names a launch takes out of the child's."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from moxi_launcher import catalog, compose, presets, store
from moxi_launcher.compose import Context, common, plain
from moxi_launcher.presets import Request

from test_presets import NONE, write

HARNESS = "opencode"
#: The target each mode composes in.
TARGET = {"interactive": "terminal", "run": "headless"}
#: The OpenCode names a caller's copy of which would set what a row, the permission
#: posture or the plugin load owns: a whole config object, more config files, more
#: permission keys, or no plugin at all.
OWNED_ENV = ("OPENCODE_CONFIG", "OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR",
             "OPENCODE_PERMISSION", "OPENCODE_PURE")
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


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def composed(work: Path, brief: str | None = None, *, extra=(), resume: bool = False,
             fork_of: str | None = None, **typed):
    found = presets.read(write(""))
    resolved = presets.resolve(
        Request(typed={"harness": HARNESS, **typed}, cwd=str(work), off_posture=True,
                extra=tuple(extra)), presets=found, available=NONE)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief=brief,
                  mode=resolved.mode, chosen=frozenset(resolved.chosen), resume=resume,
                  fork_of=fork_of)
    return compose.compose(resolved.values, ctx)


def in_mode(work: Path, mode: str, **typed):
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
    return f"{row.name}-value"


# -- the file -----------------------------------------------------------------------------

def test_opencode_is_a_plain_harness_in_the_three_lists():
    assert HARNESS in catalog.HARNESSES and HARNESS in store.HARNESSES
    assert HARNESS in catalog.launcher()["harness"].values
    cat = catalog.load(HARNESS)
    assert catalog.plain(HARNESS) and cat.command == "opencode"
    assert cat.links is None and cat.passthrough and cat.signin is None
    assert not hasattr(cat, "launched_by")
    assert list(cat.modes) == ["interactive", "run"]
    assert cat.modes["interactive"].targets == ("terminal", "slot")
    assert cat.modes["interactive"].prompt is None and cat.modes["interactive"].args == ()
    assert cat.modes["run"].targets == ("headless",)
    assert cat.modes["run"].prompt == "argv" and cat.modes["run"].args == ("run",)
    assert [help_.name for help_ in cat.helps] == ["opencode", "run"]
    # OpenCode reads Claude Code's folders too, as well as its own.
    assert {"~/.config/opencode", ".opencode", "~/.claude", ".claude"} <= set(cat.reads)


def test_each_system_searches_where_opencodes_installers_put_it():
    search = catalog.load(HARNESS).search
    assert set(search) == {"linux", "macos", "windows"}
    assert all(paths and paths[0].endswith(".opencode/bin")
               for name, paths in search.items() if name != "windows")
    assert search["windows"][0] == "%USERPROFILE%\\.opencode\\bin"
    assert "%APPDATA%\\npm" in search["windows"]


def test_the_catalog_matches_opencodes_help():
    read = {("opencode", "--help"): HELP, ("opencode", "run", "--help"): RUN_HELP,
            ("opencode", "--version"): "1.19.5\n"}
    found = catalog.diff(HARNESS, read=lambda argv: read[tuple(argv)])
    for one in found.helps:
        assert (one.removed, one.added, one.gone, one.error) == ((), (), (), None), one


# -- rows and modes -------------------------------------------------------------------------

ROW_MODES = [(row.name, mode) for row in catalog.load(HARNESS)
             for mode in catalog.MODES[HARNESS]]


@pytest.mark.parametrize(("name", "mode"), ROW_MODES)
def test_every_row_composes_in_its_modes_and_is_refused_in_the_others(work, name, mode):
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


def test_a_bare_launch_runs_opencode_alone(work):
    assert list(composed(work, target="terminal").argv) == ["opencode"]
    assert list(composed(work, target="slot").argv) == ["opencode"]


def test_a_headless_launch_takes_its_first_turn_as_the_message(work):
    got = composed(work, brief="hi", target="headless", model="opencode/big-pickle",
                   agent="build", variant="high", output_format="json")
    text = common.first_turn("ann", brief="hi")
    assert got.mode == "run" and got.prompt == text and got.brief_file is None
    assert list(got.argv) == ["opencode", "run", text, "-m", "opencode/big-pickle",
                              "--variant", "high", "--agent", "build", "--format", "json"]


@pytest.mark.parametrize("kind", ["brief", "handoff"])
def test_the_tui_takes_no_first_turn(work, kind):
    typed = {}
    if kind == "handoff":
        handoff = work / "handoff.md"
        handoff.write_text("continue")
        typed["handoff"] = str(handoff)
    with pytest.raises(plain.NoFirstTurn) as caught:
        composed(work, brief="do it" if kind == "brief" else None, target="terminal",
                 **typed)
    assert caught.value.code == "no-first-turn"


def test_a_headless_launch_needs_a_first_turn(work):
    with pytest.raises(common.NoBrief):
        composed(work, target="headless")


def test_auto_approve_is_the_posture_and_needs_off_posture(work):
    rows = catalog.load(HARNESS)
    assert [row.name for row in rows if row.posture] == ["auto_approve"]
    assert not any(row.owned for row in rows)
    found = presets.read(write(""))
    with pytest.raises(presets.OffPosture):
        presets.resolve(Request(typed={"harness": HARNESS, "auto_approve": True},
                                cwd=str(work)), presets=found, available=NONE)


@pytest.mark.parametrize(("act", "kw"), [("resume", {"resume": True}),
                                         ("fork", {"fork_of": "ses_1"})])
def test_a_resume_or_a_fork_is_refused_naming_the_act(work, act, kw):
    with pytest.raises(catalog.PlainHarness) as caught:
        composed(work, target="terminal", **kw)
    assert caught.value.code == "plain-harness" and caught.value.act == act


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
      for spelling in row.modes.values()),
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
    catalog.refuse_passthrough("codex", ["--dangerouslyBypassApprovalsAndSandbox"])
    with pytest.raises(catalog.PostureFlag):
        catalog.refuse_passthrough("codex", ["--dangerously-bypass-approvals-and-sandbox"])


def test_another_flag_passes_on_last(work):
    got = composed(work, target="terminal", extra=["--mini"])
    assert list(got.argv) == ["opencode", "--mini"]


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
    assert caught.value.hint == catalog.HELD_FLAGS[HARNESS]["--dir"]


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
    ["--log-level", "DEBUG"], ["--prompt", "fix the build"], ["--mini", "false"],
    ["--replay-limit", "5", "--mini"], ["models"], ["pr", "12"], ["--", "/some/other"],
    ["--mini", "--", "serve"], ["--PRINT-LOGS", "/some/other"],
    ["--print-Logs", "serve"], ["-vm", "/some/other"],
])
def test_a_flags_value_another_command_or_a_word_after_a_dash_dash_passes_on_in_the_tui(
        work, extra):
    got = composed(work, target="terminal", extra=extra)
    assert list(got.argv) == ["opencode", *extra]


def test_a_held_flag_after_dash_dash_sets_no_yargs_key_and_passes_on(work):
    got = composed(work, target="terminal", extra=["--", "--yolo"])
    assert list(got.argv) == ["opencode", "--", "--yolo"]


@pytest.mark.parametrize("word", ["/some/other", "serve", "web", "attach"])
def test_a_headless_launch_passes_a_word_on_as_the_messages(work, word):
    got = composed(work, brief="hi", target="headless", extra=[word])
    assert got.mode == "run" and list(got.argv)[-1] == word


def test_the_held_and_passed_commands_are_the_ones_opencodes_help_lists():
    assert WORDS.commands | set(WORDS.held) == COMMANDS
    assert not WORDS.commands & set(WORDS.held)
    assert {"serve", "web", "attach"} <= set(WORDS.held)


# -- the environment -------------------------------------------------------------------------

@pytest.mark.parametrize("mode", list(TARGET))
@pytest.mark.parametrize("windows", [False, True])
def test_a_callers_owned_opencode_names_never_reach_the_child(work, mode, windows):
    got = in_mode(work, mode)
    assert set(OWNED_ENV) <= set(got.unset_env)
    assert got.unset_env == catalog.load(HARNESS).env_remove
    caller = {"PATH": "/bin", **{name: "x" for name in OWNED_ENV}}
    if windows:
        caller = {name.lower() if name != "PATH" else name: value
                  for name, value in caller.items()}
    env = common.child_env(caller, got, is_windows=windows)
    assert env["PATH"] == "/bin"
    assert not {name.upper() for name in env} & set(OWNED_ENV)
