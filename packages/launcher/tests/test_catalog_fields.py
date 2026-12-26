"""The `[catalog]` table's fields: the modes and their words read from the files, a plain
harness's command, modes, links and pass-through, and what each changes in the catalog's
readers (the rows offered, the flags passed on, `[defaults]`, the `--help` diff)."""

from __future__ import annotations

import pytest

import launcher_fake_turns as fake_turns
import launcher_plain_kit as kit
from moxi_launcher import catalog, presets, store
from moxi_launcher.catalog import CatalogError, NeedsModule
from moxi_launcher.presets import Request


def everything(module: str) -> bool:
    return True


# -- the shipped files ------------------------------------------------------------------

def test_the_modes_and_their_words_are_read_from_the_shipped_files():
    assert dict(catalog.MODES) == {"claude": ("interactive", "print"),
                                   "codex": ("interactive", "exec", "host", "acp"),
                                   **{h: catalog.MODES[h] for h in catalog.HARNESSES
                                      if h not in ("claude", "codex")}}
    assert catalog.COMMANDS["claude", "interactive"] == "claude"
    assert catalog.COMMANDS["claude", "print"] == "claude -p"
    assert catalog.COMMANDS["codex", "interactive"] == "codex"
    assert catalog.COMMANDS["codex", "exec"] == "codex exec"
    assert catalog.COMMANDS["codex", "host"] == "turns' Codex host"


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_every_shipped_catalog_loads_with_a_words_line_per_mode(harness):
    cat = catalog.load(harness)
    assert tuple(cat.modes) == tuple(catalog.MODES[harness])
    assert all(mode.words.strip() for mode in cat.modes.values())


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_claude_and_codex_keep_their_own_composer_and_every_default(harness):
    cat = catalog.load(harness)
    assert not catalog.plain(harness)
    assert (cat.composer, cat.command, cat.links, cat.passthrough, cat.reach,
            cat.env_remove) == (None, None, None, True, None, ())
    assert catalog.linked(harness) is None and catalog.passes_on(harness)


def test_the_three_harness_lists_are_one():
    assert catalog.HARNESSES == store.HARNESSES
    assert catalog.launcher()["harness"].values == catalog.HARNESSES


def test_a_name_no_catalog_ships_is_not_plain():
    assert not catalog.plain("kilo")
    assert catalog.linked("kilo") is None


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_claude_and_codex_modes_name_no_prompt_flag_target_or_args(harness):
    cat = catalog.load(harness)
    assert all(mode.prompt_flag is None for mode in cat.modes.values())
    assert all(not mode.targets and not mode.args for mode in cat.modes.values())


# -- a plain harness's table ------------------------------------------------------------

def test_a_plain_catalog_parses_with_its_fields():
    cat = kit.parse(meta='passthrough = false\nenv_remove = ["TOY_KEY"]')
    assert cat.composer == catalog.PLAIN and cat.command == "toy"
    assert cat.links == ("slots", "projects")
    assert (cat.passthrough, cat.env_remove) == (False, ("TOY_KEY",))
    single = cat.modes["single"]
    assert (single.words, single.args, single.targets, single.prompt,
            single.prompt_flag) == ("toy --prompt-file", ("--quiet",), ("headless",),
                                    "file", "--prompt-file")
    assert cat.modes["interactive"].prompt == "argv"


REACH_ROW = """
[add_dir]
type = "list"
default = []
items = "path"
repeatable = true
doc = "Another workspace folder."
fork = "copy"
flag = "--add-dir"
modes = ["interactive"]
"""


def test_a_plain_catalog_takes_a_path_list_row_as_reach():
    cat = kit.parse(meta='reach = "add_dir"', rows=REACH_ROW)
    assert cat.reach == "add_dir"


@pytest.mark.parametrize(("reach", "rows", "said"), [
    ("missing", REACH_ROW, "names no harness row"),
    ("model", REACH_ROW, "is not a list of paths"),
    ("names", """
[names]
type = "list"
default = []
doc = "Some names."
fork = "copy"
flag = "--name"
modes = ["interactive"]
""", "is not a list of paths"),
])
def test_reach_must_name_a_path_list_row(reach, rows, said):
    with pytest.raises(CatalogError, match=said):
        kit.parse(meta=f'reach = "{reach}"', rows=rows)


def test_reach_is_only_for_a_plain_harness():
    rows = kit.parse().rows
    with pytest.raises(CatalogError, match="reach is only for a plain harness"):
        catalog._meta({"harness": "toy", "reach": "model"}, "toy", "toy.toml",
                      ("interactive",), rows)


TRUST_ROW = """
[settings]
type = "string"
default = ""
posture = true
doc = "Session settings."
fork = "copy"
flag = "--settings"
modes = ["interactive"]
"""


def test_a_plain_catalog_takes_exact_workspace_trust_metadata():
    cat = kit.parse(
        meta='[catalog.trust]\nflag = "--settings"\nkey = "trustedWorkspaces"\n'
             'saved = "~/.toy/settings.json"',
        rows=TRUST_ROW)
    assert cat.trust == catalog.Trust("--settings", "trustedWorkspaces",
                                      "~/.toy/settings.json")


def test_a_plain_catalog_takes_only_linked_worktree_reads_and_quiet_values():
    cat = kit.parse(
        meta='[catalog.trust]\nflag = "--settings"\nkey = "trustedWorkspaces"\n'
             'saved = "~/.toy/settings.json"\n'
             '[catalog.trust.git]\nkey = "permissions"\n'
             'allow = ["read_file({dotgit})", "read_file({common})"]\n'
             '[catalog.trust.quiet]\nshowFeedbackSurvey = false',
        rows=TRUST_ROW)
    assert cat.trust is not None
    assert cat.trust.git == catalog.TrustGit(
        "permissions", ("read_file({dotgit})", "read_file({common})"))
    assert dict(cat.trust.quiet) == {"showFeedbackSurvey": False}


@pytest.mark.parametrize(("extra", "said"), [
    ('deny = ["read_file({common})"]', "unknown field.*deny"),
    ('allow = ["write_file({common})"]', "not one read_file"),
    ('allow = ["read_file({dotgit}) read_file({common})"]', "not one read_file"),
    ('allow = ["read_file({dotgit})tail"]', "not one read_file"),
    ('allow = ["read_file({other})"]', "not one read_file"),
    ('allow = ["read_file({dotgit})\\n"]', "not one read_file"),
])
def test_linked_worktree_catalog_rules_cannot_name_another_act_or_target(extra, said):
    allow = "" if extra.startswith("allow") else 'allow = ["read_file({dotgit})"]\n'
    with pytest.raises(CatalogError, match=said):
        kit.parse(
            meta='[catalog.trust]\nflag = "--settings"\nkey = "trustedWorkspaces"\n'
                 'saved = "~/.toy/settings.json"\n'
                 f'[catalog.trust.git]\nkey = "permissions"\n{allow}{extra}',
            rows=TRUST_ROW)


@pytest.mark.parametrize(("quiet", "said"), [
    ("", "lacks field.*showFeedbackSurvey"),
    ("other = false", "unknown field.*other"),
    ('showFeedbackSurvey = "no"', "not a bool"),
])
def test_quiet_catalog_values_are_exact(quiet, said):
    with pytest.raises(CatalogError, match=said):
        kit.parse(
            meta='[catalog.trust]\nflag = "--settings"\nkey = "trustedWorkspaces"\n'
                 'saved = "~/.toy/settings.json"\n'
                 f"[catalog.trust.quiet]\n{quiet}",
            rows=TRUST_ROW)


@pytest.mark.parametrize(("trust", "said"), [
    ('flag = "--settings"\nkey = "trustedWorkspaces"', "lacks field.*saved"),
    ('flag = "--settings"\nkey = "trustedWorkspaces"\n'
     'saved = "~/.toy/settings.json"\nother = "x"', "unknown field.*other"),
    ('flag = "--settings"\nkey = "trustedWorkspaces"\n'
     'saved = ".toy/settings.json"', "saved.*absolute path.*starting with ~"),
    ('flag = "--other"\nkey = "trustedWorkspaces"\n'
     'saved = "~/.toy/settings.json"', "not expected by its help tables"),
])
def test_bad_workspace_trust_metadata_is_refused(trust, said):
    with pytest.raises(CatalogError, match=said):
        kit.parse(meta=f"[catalog.trust]\n{trust}", rows=TRUST_ROW)


def test_workspace_trust_requires_its_flag_row_in_the_slot_mode():
    trust_row = TRUST_ROW.replace('modes = ["interactive"]', 'modes = ["single"]')
    with pytest.raises(CatalogError, match="flag.*has no row in slot mode.*interactive"):
        kit.parse(
            meta='[catalog.trust]\nflag = "--settings"\nkey = "trustedWorkspaces"\n'
                 'saved = "~/.toy/settings.json"',
            rows=trust_row)


def test_a_plain_mode_may_take_its_first_turn_after_a_flag():
    text = kit.text().replace(
        'targets = ["terminal", "slot"]\nprompt = "argv"',
        'targets = ["terminal", "slot"]\nprompt = "flag"\n'
        'prompt_flag = "--prompt-interactive"')
    mode = catalog.parse_text(text, harness="toy", source="toy.toml").modes[
        "interactive"]
    assert (mode.prompt, mode.prompt_flag) == ("flag", "--prompt-interactive")


def test_a_plain_mode_may_fix_a_row_for_one_target():
    text = kit.text().replace(
        'targets = ["terminal", "slot"]\nprompt = "argv"',
        'targets = ["terminal", "slot"]\n'
        'target_values = { slot = { model = "slot-model" } }\n'
        'prompt = "argv"')
    cat = catalog.parse_text(text, harness="toy", source="toy.toml")
    assert dict(cat.modes["interactive"].target_values["slot"]) == {
        "model": "slot-model"}


@pytest.mark.parametrize(("replacement", "said"), [
    ('target_values = []', "target_values is not a table"),
    ('target_values = { headless = { model = \"x\" } }',
     "names target headless, which the mode does not take"),
    ('target_values = { slot = { missing = true } }', "names no harness row"),
    ('target_values = { slot = { permission_mode = \"plan\" } }',
     "cannot fix an owned or posture row"),
    ('target_values = { slot = { model = \"\" } }', "does not set the row"),
])
def test_a_bad_target_value_is_refused(replacement, said):
    text = kit.text().replace(
        'targets = ["terminal", "slot"]\nprompt = "argv"',
        f'targets = ["terminal", "slot"]\n{replacement}\nprompt = "argv"')
    with pytest.raises(CatalogError, match=said):
        catalog.parse_text(text, harness="toy", source="toy.toml")


@pytest.mark.parametrize(("meta", "said"), [
    ('launched_by = "agents"', "unknown field"),
    ('passthrough = "yes"', "passthrough is 'yes', not a bool"),
    ('env_remove = ["NOT-A-NAME"]', "env_remove is not a list of environment names"),
    ('background_stop_line = ""', "background_stop_line is not a regular expression"),
    ('background_stop_line = 3', "background_stop_line is not a regular expression"),
    ("background_stop_line = '('", "background_stop_line is not a regular expression"),
    ('reads = ["~/.toy/skills"]', "unknown field"),
    ('colour = "red"', "unknown field"),
])
def test_a_malformed_catalog_field_is_refused(meta, said):
    with pytest.raises(CatalogError, match=said):
        kit.parse(meta=meta)


def test_a_composer_other_than_plain_and_bad_links_are_refused():
    with pytest.raises(CatalogError, match="composer is 'own'"):
        catalog.parse_text(kit.text().replace('composer = "plain"', 'composer = "own"'),
                           harness="toy")
    with pytest.raises(CatalogError, match="links is not a list of distinct module names"):
        catalog.parse_text(kit.text().replace('links = ["slots", "projects"]',
                                              'links = ["slots", "slots"]'), harness="toy")


def plain_text(mode_tables: str, command: str = 'command = "toy"') -> str:
    return (kit.ROWS.replace('modes = ["interactive", "single"]', 'modes = ["one"]')
            .replace('modes = ["single"]', 'modes = ["one"]')
            + f'\n[catalog]\nharness = "toy"\ncomposer = "plain"\n{command}\n'
            + mode_tables
            + '\n[catalog.help.toy]\ncommand = ["toy", "--help"]\nmodes = ["one"]\n')


@pytest.mark.parametrize(("tables", "said"), [
    ('[catalog.modes.one]\nwords = "toy"\nprompt = "argv"\n', "targets is not a list"),
    ('[catalog.modes.one]\ntargets = ["terminal"]\n', "has no words"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\nprompt = "stdin"\n',
     "prompt is 'stdin'"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["headless"]\nprompt = "file"\n',
     "prompt_flag exactly when its prompt is file or flag"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\nprompt = "flag"\n',
     "prompt_flag exactly when its prompt is file or flag"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\nprompt = "argv"\n'
     'prompt_flag = "--prompt-file"\n',
     "prompt_flag exactly when its prompt is file or flag"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal", "slot"]\n'
     '[catalog.modes.two]\nwords = "toy x"\ntargets = ["slot"]\n', "names target slot"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\nhow = "x"\n',
     "takes only args, compaction_off, links, prompt, prompt_flag, target_values, "
     "targets, words"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\ncompaction_off = 1\n',
     "compaction_off is not a table of args and env"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
     'compaction_off = { flags = ["-x"] }\n', "compaction_off is not a table"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
     'compaction_off = { args = "-x" }\n', "compaction_off.args is not a list of words"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
     'compaction_off = { args = ["-x", " "] }\n', "compaction_off.args is not a list"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
     'compaction_off = { env = { "BAD NAME" = "1" } }\n',
     "compaction_off.env is not a table of environment names"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
     'compaction_off = { env = { TOY_COMPACT = 100 } }\n',
     "compaction_off.env is not a table of environment names to strings"),
    ('[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
     'compaction_off = { args = [], env = {} }\n', "sets neither args nor env"),
])
def test_a_malformed_plain_mode_table_is_refused(tables, said):
    with pytest.raises(CatalogError, match=said):
        catalog.parse_text(plain_text(tables), harness="toy", source="toy.toml")


def test_a_plain_modes_compaction_control_is_read_from_its_table():
    cat = catalog.parse_text(plain_text(
        '[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
        'compaction_off = { args = ["--compact", "never"], env = { TOY_COMPACT = "100" } }\n'
        '[catalog.modes.two]\nwords = "toy x"\ntargets = ["headless"]\nprompt = "argv"\n'
    ).replace('modes = ["one"]', 'modes = ["one", "two"]'), harness="toy")
    control = cat.modes["one"].compaction_off
    assert control == catalog.CompactionControl(args=("--compact", "never"),
                                                env={"TOY_COMPACT": "100"})
    assert cat.modes["two"].compaction_off is None


def test_a_harness_with_its_own_composer_reads_its_modes_compaction_control():
    cat = catalog.parse_text(codex_text('[catalog.modes.interactive]\nwords = "codex"\n'
                                        'compaction_off = { env = { TOY_COMPACT = "off" } }\n'),
                             harness="codex")
    assert cat.modes["interactive"].compaction_off == catalog.CompactionControl(
        env={"TOY_COMPACT": "off"})
    assert cat.modes["exec"].compaction_off is None
    with pytest.raises(CatalogError, match="sets neither args nor env"):
        catalog.parse_text(codex_text('[catalog.modes.interactive]\nwords = "codex"\n'
                                      'compaction_off = { args = [] }\n'), harness="codex")


def test_pis_modes_stamp_turns_compaction_variable():
    control = catalog.CompactionControl(env={"MOXI_TURNS_PI_COMPACTION": "off"})
    assert {name: mode.compaction_off for name, mode in catalog.load("pi").modes.items()} == {
        "interactive": control, "print": control}


def test_a_plain_harness_needs_its_command_and_its_modes():
    tables = '[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\n'
    with pytest.raises(CatalogError, match="command is not a program's name"):
        catalog.parse_text(plain_text(tables, command=""), harness="toy")
    with pytest.raises(CatalogError, match="command is not a program's name"):
        catalog.parse_text(plain_text(tables, command='command = "/usr/bin/toy"'),
                           harness="toy")


def codex_text(extra_meta: str) -> str:
    return ('[model]\ntype = "string"\ndefault = ""\ndoc = "d"\nfork = "copy"\n'
            'flag = "-m"\nmodes = ["interactive", "exec"]\n'
            '[catalog]\nharness = "codex"\n' + extra_meta
            + '[catalog.modes.exec]\nwords = "codex exec"\n'
              '[catalog.modes.host]\nwords = "host"\n'
              '[catalog.help.codex]\ncommand = ["codex", "--help"]\nmodes = ["interactive"]\n'
              '[catalog.help.exec]\ncommand = ["codex", "exec", "--help"]\nmodes = ["exec"]\n')


def test_a_harness_with_its_own_composer_takes_no_command_and_no_plain_mode_field():
    with pytest.raises(CatalogError, match="only a plain harness takes"):
        catalog.parse_text(codex_text('command = "codex"\n[catalog.modes.interactive]\n'
                                      'words = "codex"\n'), harness="codex")
    with pytest.raises(CatalogError, match="takes only compaction_off, words"):
        catalog.parse_text(codex_text('[catalog.modes.interactive]\nwords = "codex"\n'
                                      'targets = ["terminal"]\n'), harness="codex")


def test_a_rows_modes_are_the_files_own_mode_tables():
    with pytest.raises(CatalogError, match="names mode 'interactive'; toy's modes are one"):
        catalog.parse_text(plain_text('[catalog.modes.one]\nwords = "toy"\n'
                                      'targets = ["terminal"]\n')
                           .replace('modes = ["one"]\n\n[permission_mode]',
                                    'modes = ["interactive"]\n\n[permission_mode]'),
                           harness="toy")


# -- what the fields change -------------------------------------------------------------

def test_a_launcher_row_needing_a_module_outside_links_is_not_offered(monkeypatch):
    kit.install(monkeypatch)
    rows = catalog.offered("toy", everything)
    for name in ("director", "notes_dir", "warn_at", "keep_warm", "recycle_at_limit",
                 "headless_exit", "lead_fleet", "subconscious", "stop_at",
                 "stop_at_commit", "hand_in_root"):
        assert name not in rows, name
    assert "slot" in rows and "project" in rows and "model" in rows
    assert "director" in catalog.offered("claude", everything)
    why = catalog.launcher()["notes_dir"].unoffered(everything, "toy")
    assert why == ("notes_dir is not taken by toy launches",
                   "leave notes_dir out: a toy launch uses slots, projects")


def test_a_typed_row_outside_links_is_refused(monkeypatch):
    kit.install(monkeypatch)
    with pytest.raises(NeedsModule, match="notes_dir is not taken by toy launches"):
        catalog.parse(["--notes-dir", "/n"], "toy", available=everything)


def test_a_harness_that_passes_nothing_on_refuses_every_flag_passed_on(monkeypatch):
    kit.install(monkeypatch, meta="passthrough = false")
    with pytest.raises(catalog.NoPassthrough) as raised:
        catalog.parse(["--brand-new"], "toy", available=everything)
    assert raised.value.code == "no-passthrough" and raised.value.exit_code == 3
    with pytest.raises(catalog.NoPassthrough):
        catalog.refuse_passthrough("toy", ["--", "x"])
    catalog.refuse_passthrough("toy", [])
    assert catalog.parse(["--model", "m"], "toy", available=everything).extra == ()


def test_defaults_extra_flags_serve_the_others_and_are_left_out_of_a_no_passthrough_harness(
        monkeypatch, tmp_path):
    kit.install(monkeypatch, meta="passthrough = false")
    table = {"extra_flags": ["--verbose"]}
    assert not [p for p in presets.defaults_problems(table, available=everything)
                if p.key == "extra_flags" and p.level == presets.ERROR]
    found = presets.Presets(tmp_path / "presets.toml", table, {}, {})
    toy = presets.layered(Request(typed={"harness": "toy"}, cwd="/work"), presets=found,
                          available=everything)
    claude = presets.layered(Request(typed={"harness": "claude"}, cwd="/work"),
                             presets=found, available=everything)
    assert toy.values["extra_flags"] == [] and toy.sources["extra_flags"] == presets.SHIPPED
    assert claude.values["extra_flags"] == ["--verbose"]


def test_a_preset_passing_flags_to_a_no_passthrough_harness_is_refused(monkeypatch):
    kit.install(monkeypatch, meta="passthrough = false")
    preset = presets.Preset("project", "p", {"harness": "toy",
                                             "extra_flags": ["--verbose"]})
    found = [p for p in presets.check_preset(preset, available=everything)
             if p.level == presets.ERROR]
    assert [p.code for p in found] == ["no-passthrough"]


# -- what a launch takes, by harness and target -------------------------------------------

#: The toy harness with a mode for the `acp` target whose `links` add comms.
ACP_MODE = ('[catalog.modes.acp]\nwords = "toy acp"\ntargets = ["acp"]\n'
            'links = ["slots", "projects", "comms"]\n'
            '[catalog.help.acp]\ncommand = ["toy", "acp", "--help"]\nmodes = ["acp"]\n')
#: The `links` line the toy's terminal and slot mode takes in `install_terminal_links`.
TERMINAL_LINKS = 'links = ["slots", "projects", "comms"]\n'


def install_acp(monkeypatch) -> catalog.Catalog:
    """The toy harness with its `acp` mode (`ACP_MODE`)."""
    return kit.install(monkeypatch, meta=ACP_MODE)


def install_terminal_links(monkeypatch) -> catalog.Catalog:
    """The toy harness whose terminal and slot mode names `links` with comms, and whose
    headless mode names none of its own."""
    monkeypatch.setattr(kit, "META", kit.META.replace(
        'targets = ["terminal", "slot"]\nprompt = "argv"\n',
        'targets = ["terminal", "slot"]\nprompt = "argv"\n' + TERMINAL_LINKS, 1))
    return kit.install(monkeypatch)


def nothing(module: str) -> bool:
    return False


def test_a_modes_links_replace_the_files_for_the_targets_it_takes(monkeypatch):
    cat = install_acp(monkeypatch)
    assert cat.modes["acp"].links == ("slots", "projects", "comms")
    assert cat.modes["interactive"].links is None
    assert catalog.linked("toy") == ("slots", "projects")
    assert catalog.linked("toy", "acp") == ("slots", "projects", "comms")
    for target in ("terminal", "slot", "headless", "nowhere", 3):
        assert catalog.linked("toy", target) == ("slots", "projects"), target
    assert catalog.launch_targets("toy") == ("acp", "headless", "slot", "terminal")
    director = catalog.launcher()["director"]
    assert director.offered(everything, "toy", "acp")
    assert not director.offered(everything, "toy", "slot")
    assert director.unoffered(everything, "toy", "slot") == (
        "director is not taken by toy launches",
        "leave director out: a toy launch uses slots, projects")
    assert "director" in catalog.offered("toy", everything, "acp")
    assert "director" not in catalog.offered("toy", everything)
    assert director.taken_on(everything, "toy") == ("acp",)
    assert "director" in catalog.offered_somewhere("toy", everything)
    assert catalog.launcher()["notes_dir"].taken_on(everything, "toy") == ()


def test_the_parser_takes_a_row_some_target_takes(monkeypatch):
    install_acp(monkeypatch)
    for argv in (["--director", "d"], ["--target", "acp", "--director", "d"],
                 ["--target", "slot", "--director", "d"]):
        assert catalog.parse(argv, "toy", available=everything).values["director"] == ["d"]
    assert catalog.parse(["--identity", "x"], "toy", available=everything).values == {
        "identity": "x"}
    with pytest.raises(NeedsModule) as caught:
        catalog.parse(["--notes-dir", "/n"], "toy", available=everything)
    assert (caught.value.problem, caught.value.hint) == (
        "notes_dir is not taken by toy launches",
        "leave notes_dir out: a toy launch uses slots, projects")


def test_a_row_no_target_takes_for_want_of_its_module_says_so(monkeypatch):
    install_acp(monkeypatch)
    with pytest.raises(NeedsModule) as caught:
        catalog.parse(["--director", "d"], "toy", available=lambda m: m != "comms")
    assert caught.value.problem == "director needs comms"
    assert caught.value.hint.startswith("install ")
    assert catalog.launcher()["director"].untaken(nothing, "toy")[0] == (
        "director needs comms")


def test_without_a_modes_links_the_harness_and_its_targets_answer_alike(monkeypatch):
    install_terminal_links(monkeypatch)
    director = catalog.launcher()["director"]
    assert director.taken_on(everything, "toy") == ("slot", "terminal")
    assert director.unoffered(everything, "toy", "headless") == (
        "director is not taken by toy launches",
        "leave director out: a toy launch uses slots, projects")
    assert director.unoffered(everything, "toy") == director.unoffered(
        everything, "toy", "headless")
    assert director.unoffered(everything, "toy", "terminal") is None


@pytest.mark.parametrize(("links", "said"), [
    ("[]", r"\[catalog.modes.one\] links names no module"),
    ('["comms", "Not A Module"]',
     r"\[catalog.modes.one\] links is not a list of distinct module names"),
    ('["comms", "comms"]',
     r"\[catalog.modes.one\] links is not a list of distinct module names"),
    ('"comms"', r"\[catalog.modes.one\] links is not a list of distinct module names"),
])
def test_a_modes_links_are_checked_as_the_files_are(links, said):
    tables = f'[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\nlinks = {links}\n'
    with pytest.raises(CatalogError, match=said):
        catalog.parse_text(plain_text(tables), harness="toy", source="toy.toml")
    good = catalog.parse_text(plain_text(
        '[catalog.modes.one]\nwords = "toy"\ntargets = ["terminal"]\nlinks = ["comms"]\n'
        ).replace('composer = "plain"\n', 'composer = "plain"\nlinks = []\n'),
        harness="toy", source="toy.toml")
    assert good.links == () and good.modes["one"].links == ("comms",)


def test_a_harness_with_its_own_composer_takes_no_links_in_a_mode():
    with pytest.raises(CatalogError,
                       match=r"\[catalog.modes.interactive\] takes only compaction_off, "
                             "words"):
        catalog.parse_text(codex_text('[catalog.modes.interactive]\nwords = "codex"\n'
                                      'links = ["comms"]\n'), harness="codex")


def test_the_catalog_command_names_the_targets_that_take_a_row(monkeypatch, capsys):
    import json

    from moxi_launcher import cli, pagehandlers, slots

    install_acp(monkeypatch)
    monkeypatch.setattr(slots, "links", everything)
    assert cli.main(["catalog", "toy", "--json"]) == 0
    rows = {row["name"]: row for row in json.loads(capsys.readouterr().out)["launcher"]}
    assert rows["director"]["offered"] is True and rows["director"]["option"] == "--director"
    assert rows["director"]["targets"] == ["acp"]
    assert rows["notes_dir"]["offered"] is False and rows["notes_dir"]["targets"] is None
    assert rows["notes_dir"]["unoffered"] == "notes_dir is not taken by toy launches"
    # On the acp target a plain launch carries its comms rows as well.
    assert rows["identity"]["offered"] is True and rows["identity"]["targets"] == ["acp"]
    assert rows["skills"]["unoffered"].startswith("toy launches take no ")
    assert rows["brief"]["targets"] is None and rows["brief"]["offered"] is True
    assert cli.main(["catalog", "toy"]) == 0
    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()
             if line.startswith("  ")}
    assert "--director on acp" in lines["director"]
    assert "notes_dir is not taken by toy launches." in lines["notes_dir"]
    assert "--notes-dir" not in lines["notes_dir"]
    assert cli.main(["catalog"]) == 0
    left_out = next(line for line in capsys.readouterr().out.splitlines()
                    if line.startswith("  toy launches leave out"))
    assert " notes_dir," in left_out and "director" not in left_out
    field = next(f for f in pagehandlers.fields("toy", everything) if f["name"] == "director")
    assert field["needs_absent"] is True
    assert field["note"] == "director is not taken by toy launches"


#: The modules a launch may link to, for the comparisons below.
EVERY_LINK = frozenset({"cache", "comms", "fleet", "notes", "projects", "slots", "turns",
                        "usage"})


def no_acp_reads(monkeypatch) -> None:
    """turns' ACP host and its reads stood in for, so a context on the `acp` target is
    gathered without them."""
    monkeypatch.setattr(presets, "acp_command", lambda harness, env: ("acp-host",))
    monkeypatch.setattr(presets, "check_posture_files", lambda harness, cwd, env: None)
    monkeypatch.setattr(presets, "check_acp_guards", lambda harness, cwd, env: ())
    monkeypatch.setattr(presets, "acp_host", lambda: "acp-host")


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_a_target_whose_mode_names_no_links_answers_as_no_target(harness, tmp_path,
                                                                 monkeypatch):
    from moxi_launcher import compose, first
    from moxi_launcher.compose import plain

    no_acp_reads(monkeypatch)
    # turns is optional: a stand-in gives a Claude or Pi context its launch additions.
    monkeypatch.setenv(first.TURNS_ENV, "launcher_fake_turns")
    monkeypatch.setenv(fake_turns.DIR, str(tmp_path))

    cat = catalog.load(harness)
    own = {target for mode in cat.modes.values() if mode.links is not None
           for target in mode.targets}
    rows = [*catalog.launcher(), *cat]
    for available in (everything, nothing):
        parser = catalog.build_parser(harness, available=available)
        options = {a.dest for a in parser._actions}
        somewhere = catalog.offered_somewhere(harness, available)
        assert set(somewhere) - {catalog.EXTRA} <= options
        if not own:
            assert somewhere == catalog.offered(harness, available)
        for target in catalog.launcher()["target"].values:
            if target in own:
                continue
            assert catalog.linked(harness, target) == catalog.linked(harness), target
            assert (catalog.offered(harness, available, target)
                    == catalog.offered(harness, available)), target
            for row in rows:
                assert (row.unoffered(available, harness, target)
                        == row.unoffered(available, harness)), (target, row.name)
                assert (catalog.not_offered(row, available, harness, target)
                        == catalog.not_offered(row, available, harness)), (target, row.name)
                if row.harness is None and catalog.plain(harness):
                    assert (plain.not_carried(harness, row.name, target)
                            == plain.not_carried(harness, row.name)), (target, row.name)
            values = {"harness": harness, "target": target}
            ctx = compose.context(values, request_id="r1", modules=EVERY_LINK, env={})
            assert ctx.modules == EVERY_LINK & frozenset(
                catalog.linked(harness) or EVERY_LINK), target


# -- the --help diff --------------------------------------------------------------------

class Reader:
    def __init__(self, flags):
        self.flags = flags

    def __call__(self, argv):
        if argv[-1] == "--version":
            return "toy 1.0.0\n"
        return "Options:\n" + "".join(f"  {flag}  x\n" for flag in sorted(self.flags))


def test_a_modes_prompt_flag_is_a_flag_its_help_must_list(monkeypatch):
    kit.install(monkeypatch)
    listed = {"-m", "--permission-mode", "--output-format", "--cwd", "--help",
              "--prompt-file"}
    (clean,) = catalog.diff("toy", read=Reader(listed)).helps
    assert clean.removed == () and clean.added == ()
    (gone,) = catalog.diff("toy", read=Reader(listed - {"--prompt-file"})).helps
    assert gone.removed == ("--prompt-file",)
