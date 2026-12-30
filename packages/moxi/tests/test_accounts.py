"""The accounts list (`moxi.accounts`): the setting's checks, the implicit accounts, the
readers, the path rule; and its uses in the core: the shipped harness facts, the binary
finder, the placer, the guard's places and the doctor's rows.

The home is under tmp (the test fence), CLAUDE_CONFIG_DIR and CODEX_HOME are unset, and the core's own
roots are under tmp (conftest), so no real harness folder or config is read or written.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

import moxi.config
import moxi.paths
from conftest import DIR_LINK, WINDOWS, link_text
from moxi import _guard_impl, accounts, harnesses, place
from moxi.doctor import _run
from moxi.place import Item
from moxi_dev.testing import can_symlink, need_symlinks


@pytest.fixture(autouse=True)
def home(monkeypatch):
    """The test's own home, which the test fence places under tmp."""
    home = moxi.paths.home()
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    if WINDOWS:
        moxi.config.set_value("moxi", "skills.form", "link", by="test")
    return home


def set_accounts(*rows):
    moxi.config.set_value("moxi", "accounts", list(rows), by="test")


def row(account_id, home, harness="claude", **more):
    return {"id": account_id, "harness": harness, "name": account_id.title(),
            "home": home, **more}


def refusal(*rows) -> str:
    set_accounts(*rows)
    with pytest.raises(moxi.config.ConfigError) as caught:
        accounts.listed()
    return caught.value.problem


# -- the implicit accounts -------------------------------------------------------------------

def test_with_no_rows_each_harness_has_one_account_at_its_own_dir(home):
    found = {a.harness: a for a in accounts.listed()}
    assert list(found) == list(harnesses.built_in())
    claude = found["claude"]
    assert (claude.id, claude.name, claude.home, claude.home_dir) == (
        "claude", "Claude Code", "default", home / ".claude")
    assert claude.default and not claude.configured
    assert found["codex"].home_dir == home / ".codex"
    assert found["muse"].home_dir is None
    assert accounts.env_for(claude) == {"CLAUDE_CONFIG_DIR": None}
    assert accounts.env_for(found["muse"]) == {}


def test_the_implicit_account_is_at_the_dir_this_process_s_variable_gives(
        tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cc"))
    claude = accounts.default("claude")
    assert (claude.home, claude.home_dir) == (str(tmp_path / "cc"), tmp_path / "cc")
    assert accounts.env_for(claude) == {"CLAUDE_CONFIG_DIR": str(tmp_path / "cc")}
    assert accounts.by_id("claude") == claude


# -- configured rows -------------------------------------------------------------------------

def test_configured_rows_replace_the_implicit_account_of_their_harness(home, tmp_path):
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True),
                 row("side", "side-codex", harness="codex"))
    claude = accounts.listed("claude")
    assert [(a.id, a.home_dir, a.default) for a in claude] == [
        ("work", home / ".claude", False),
        ("personal", home / ".claude-personal", True)]
    assert all(a.configured for a in claude)
    assert accounts.default("claude").id == "personal"
    # A harness's only row is its default; a relative home joins the home.
    side = accounts.default("codex")
    assert (side.id, side.home_dir) == ("side", home / "side-codex")
    assert accounts.default("grok").configured is False
    assert accounts.by_id("work").harness == "claude"
    assert accounts.by_id("nobody") is None
    assert accounts.env_for(claude[0]) == {"CLAUDE_CONFIG_DIR": None}
    assert accounts.env_for(claude[1]) == {
        "CLAUDE_CONFIG_DIR": str(home / ".claude-personal")}
    assert accounts.env_for(side) == {"CODEX_HOME": str(home / "side-codex")}


def test_default_home_is_the_shipped_dir_whatever_this_process_s_variable_says(
        home, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "elsewhere"))
    set_accounts(row("work", "default"))
    assert accounts.default("claude").home_dir == home / ".claude"


@pytest.mark.parametrize("rows, words", [
    ([row("-bad", "default")], "row 1 has id '-bad'"),
    ([row("a b", "default")], "row 1 has id 'a b'"),
    ([row("one", "default"), row("one", "~/x")], "row 2 repeats the id 'one'"),
    ([row("claude", "~/c", harness="codex")],
     "row 1 has id 'claude', the id claude keeps for its one account while it has no row"),
    ([row("one", "default", harness="opencode")],
     "row 1 has harness opencode: its home variable does not separate transcripts and "
     "sign-in"),
    ([row("one", "default", harness="grok")], "its home variable does not separate"),
    ([row("one", "default", harness="kilo")],
     "row 1 has harness 'kilo', which Moxi does not ship"),
    ([row("one", "default", default=True), row("two", "~/x", default=True)],
     "row 2 sets a second default for claude"),
    ([row("one", "default"), row("two", "~/x")],
     "claude has several accounts (one, two) and none is the default"),
    ([row("one", "~/x", default=True), row("two", "~/x")], "row 2 has home '~/x'"),
    ([row("one", "~/x", default=True), row("two", "~/x/inner")], "row 2 has home"),
    ([row("one", "~/x/inner", default=True), row("two", "~/x")], "row 2 has home"),
    ([row("one", "default", default=True), row("two", "~/.claude/")], "row 2 has home"),
    ([row("one", "default", plan={})], "row 1 has unknown keys: plan"),
    ([row("one", "default", default="yes")], "row 1 has default 'yes'"),
    ([{"id": "one", "harness": "claude", "home": "default"}], "row 1 has no name"),
    (["one"], "row 1 is not a table"),
])
def test_a_row_that_breaks_a_check_refuses_the_setting(rows, words):
    assert words in refusal(*rows)


def test_an_id_may_be_a_harness_s_name_when_that_harness_has_rows(home):
    set_accounts(row("codex", "~/c", harness="claude"), row("claude", "~/x", harness="codex"))
    assert [(a.id, a.harness) for a in accounts.listed() if a.configured] == [
        ("codex", "claude"), ("claude", "codex")]
    assert accounts.by_id("claude").harness == "codex"


def test_homes_of_two_harnesses_are_never_compared(home):
    set_accounts(row("one", "~/x"), row("two", "~/x", harness="codex"))
    assert [a.id for a in accounts.configured()] == ["one", "two"]


def test_homes_reached_through_a_link_are_the_same_home(home):
    need_symlinks()
    (home / "real").mkdir()
    os.symlink(home / "real", home / "linked", target_is_directory=True)
    assert "row 2 has home '~/linked'" in refusal(
        row("one", "~/real", default=True), row("two", "~/linked"))


# -- the path rule ---------------------------------------------------------------------------

def test_path_key_places_tilde_makes_absolute_and_resolves_links(home, tmp_path,
                                                                 monkeypatch):
    def folded(path):
        found = os.path.realpath(path)
        return found.casefold() if accounts._CASELESS else found

    assert accounts.path_key("~/a") == folded(home / "a")
    monkeypatch.chdir(tmp_path)
    assert accounts.path_key("rel") == folded(tmp_path / "rel")
    if can_symlink():
        (home / "real").mkdir()
        os.symlink(home / "real", home / "linked", target_is_directory=True)
        assert accounts.path_key(home / "linked" / "x") == accounts.path_key(
            home / "real" / "x")


def test_path_key_folds_case_where_the_system_does(home, monkeypatch):
    monkeypatch.setattr(accounts, "_CASELESS", True)
    assert accounts.path_key(home / "Mixed") == accounts.path_key(home / "mixed")
    monkeypatch.setattr(accounts, "_CASELESS", False)
    assert accounts.path_key(home / "Mixed") != accounts.path_key(home / "mixed")


def test_the_shipped_rule_folds_case_on_windows_and_macos_only():
    assert accounts._CASELESS == (WINDOWS or sys.platform == "darwin")


def test_account_for_path_finds_the_home_that_holds_it_and_no_layout(home):
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    inside = home / ".claude-personal" / "anything" / "at" / "all.jsonl"
    assert accounts.account_for_path("claude", inside).id == "personal"
    assert accounts.account_for_path("claude", home / ".claude").id == "work"
    assert accounts.account_for_path("claude", "~/.claude/projects/x").id == "work"
    assert accounts.account_for_path("claude", home / ".claude-other" / "x") is None
    assert accounts.account_for_path("codex", inside) is None


def test_account_for_path_follows_a_link_into_a_home(home):
    need_symlinks()
    set_accounts(row("personal", "~/.claude-personal"))
    (home / ".claude-personal").mkdir()
    os.symlink(home / ".claude-personal", home / "shortcut", target_is_directory=True)
    assert accounts.account_for_path("claude", home / "shortcut" / "f").id == "personal"


# -- the shipped harness facts ---------------------------------------------------------------

def test_only_claude_and_codex_may_have_accounts_and_only_claude_reads_its_sign_in():
    rows = harnesses.built_in()
    assert [name for name, facts in rows.items() if facts.accounts] == ["claude", "codex"]
    assert {name for name, facts in rows.items() if facts.signin_status} == {"claude"}
    status = rows["claude"].signin_status
    assert (status.args, status.signed_in, status.tier, status.plan_id, status.who) == (
        ("auth", "status"), "loggedIn", "subscriptionType", "planTier", "email")


def test_claudes_sign_in_names_its_account_by_email_and_no_other_row_reads_one():
    rows = harnesses.built_in()
    assert rows["claude"].signin_status.who == "email"
    assert all(facts.signin_status is None for name, facts in rows.items()
               if name != "claude")


def test_a_setting_row_gives_no_sign_in_command_nor_its_who():
    rows, _ = harnesses.table(settings={"harnesses": [
        {"name": "mine", "display_name": "Mine", "programs": ["mine"],
         "signin_status": {"args": ["whoami"], "signed_in": "ok", "tier": "t",
                           "plan_id": "p", "who": "email"}},
        {"name": "claude", "display_name": "CC",
         "signin_status": {"args": ["x"], "signed_in": "y", "tier": "z", "plan_id": "w",
                           "who": "name"}}]})
    assert rows["mine"].signin_status is None
    assert rows["claude"].signin_status.who == "email"
    assert rows["claude"].signin_status.args == ("auth", "status")


def test_a_sign_in_command_built_without_who_names_nobody():
    status = harnesses.SigninStatus(("status",), "signedIn", "tier", "plan")
    assert status.who is None


def test_a_setting_row_gives_no_harness_accounts():
    rows, _ = harnesses.table(settings={"harnesses": [
        {"name": "claude", "display_name": "CC"},
        {"name": "copilot", "programs": ["copilot"], "accounts": True}]})
    assert rows["claude"].accounts and rows["claude"].signin_status is not None
    assert not rows["copilot"].accounts and rows["copilot"].signin_status is None


# -- the binary --------------------------------------------------------------------------------

def make_program(bin_dir: Path, name: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    program = bin_dir / (name + (".exe" if WINDOWS else ""))
    program.write_text("")
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    return program


def test_binary_is_on_path_else_at_the_install_place_else_none(home, tmp_path):
    env = {**os.environ, "PATH": str(tmp_path / "empty")}
    assert harnesses.install_place("claude", env) == home / ".local" / "bin" / (
        "claude.exe" if WINDOWS else "claude")
    assert harnesses.binary("claude", env) is None
    installed = make_program(home / ".local" / "bin", "claude")
    assert harnesses.install_place("claude", env) == installed
    assert harnesses.binary("claude", env) == str(installed)
    on_path = make_program(tmp_path / "bin", "claude")
    env["PATH"] = str(tmp_path / "bin")
    assert Path(harnesses.binary("claude", env)) == on_path


def test_a_harness_with_no_install_place_is_found_on_path_alone(home, tmp_path):
    env = {**os.environ, "PATH": str(tmp_path / "empty")}
    make_program(home / ".local" / "bin", "codex")
    assert harnesses.install_place("codex", env) is None
    assert harnesses.binary("codex", env) is None
    assert harnesses.binary("nothing-of-the-kind", env) is None


# -- the placer --------------------------------------------------------------------------------

@pytest.fixture
def skill(tmp_path):
    skill_dir = tmp_path / "pkg" / "skills" / "comms-send"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# send\n")
    return skill_dir


def test_a_skill_is_placed_into_every_listed_account_s_dir(home, skill):
    (home / ".claude-personal").mkdir()
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    items = [Item(skill, "claude", "comms-send")]
    steps = place.plan("comms", items)
    assert [(s.action, s.target) for s in steps] == [
        ("add", home / ".claude" / "skills" / "comms-send"),
        ("add", home / ".claude-personal" / "skills" / "comms-send")]
    assert all(s.item == items[0] and s.form == DIR_LINK for s in steps)
    place.apply(steps)
    for account_dir in (".claude", ".claude-personal"):
        assert link_text(home / account_dir / "skills" / "comms-send") == str(skill)
    assert [s.action for s in place.plan("comms", items)] == ["keep", "keep"]
    # An account taken out of the list has its placement removed.
    set_accounts(row("work", "default"))
    assert [(s.action, s.target) for s in place.plan("comms", items)] == [
        ("keep", home / ".claude" / "skills" / "comms-send"),
        ("remove", home / ".claude-personal" / "skills" / "comms-send")]


def test_an_account_dir_linked_to_another_is_placed_into_once(home, skill):
    need_symlinks()
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    (home / ".claude" / "skills").mkdir(parents=True)
    (home / ".claude-personal").mkdir()
    os.symlink(home / ".claude" / "skills", home / ".claude-personal" / "skills",
               target_is_directory=True)
    steps = place.plan("comms", [Item(skill, "claude", "comms-send")])
    assert [s.target for s in steps] == [home / ".claude" / "skills" / "comms-send"]
    place.apply(steps)
    assert os.path.islink(home / ".claude-personal" / "skills")


def test_a_row_s_own_dir_gets_no_account_dirs(home, skill, tmp_path):
    (home / ".claude-personal").mkdir()
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    moxi.config.set_value("moxi", "harnesses", [
        {"name": "claude", "skills": str(tmp_path / "mine"), "agents": ""},
        {"name": "codex", "skills": "", "agents": ""}], by="test")
    rows, _ = place.harnesses()
    assert rows["claude"].account_dirs("skill") == ()
    assert rows["claude"].account_dirs("agent") == (
        home / ".claude-personal" / "agents",)
    assert rows["codex"].account_dirs("skill") == ()


def test_a_refused_accounts_setting_places_as_before(home, skill):
    set_accounts(row("one", "default"), row("two", "~/x"))
    steps = place.plan("comms", [Item(skill, "claude", "comms-send")])
    assert [s.target for s in steps] == [home / ".claude" / "skills" / "comms-send"]


def test_a_gone_account_home_gets_no_placement_and_stays_named(home, skill):
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-bakup", default=True))
    steps = place.plan("comms", [Item(skill, "claude", "comms-send")])
    assert [(s.action, s.target) for s in steps] == [
        ("add", home / ".claude" / "skills" / "comms-send")]
    place.apply(steps)
    assert not (home / ".claude-bakup").exists()
    assert [r.name for r in _run._account_rows()] == ["account personal"]


def test_a_refused_setting_leaves_other_accounts_placements_as_they_stand(home, skill):
    (home / ".claude-personal").mkdir()
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    items = [Item(skill, "claude", "comms-send")]
    place.apply(place.plan("comms", items))
    personal = home / ".claude-personal" / "skills" / "comms-send"
    assert link_text(personal) == str(skill)
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True),
                 row("a typo", "~/.claude-typo"))
    steps = place.plan("comms", items)
    assert [(s.action, s.target) for s in steps] == [
        ("keep", home / ".claude" / "skills" / "comms-send")]
    place.apply(steps)
    assert link_text(personal) == str(skill)
    # Once the setting reads again, the other account's placement is its own again.
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    assert [s.action for s in place.plan("comms", items)] == ["keep", "keep"]


# -- the guard ---------------------------------------------------------------------------------

def test_the_guard_s_harness_places_cover_every_listed_account(home):
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    found = _guard_impl.places_of(dict(os.environ), account=False)
    listed = [p for p in found if p.why == _guard_impl._LISTED_WHY]
    assert [(p.name, p.group) for p in listed] == [
        ("Claude Code's account work", _guard_impl.HARNESS),
        ("Claude Code's account personal", _guard_impl.HARNESS)]
    assert listed[1].path == _guard_impl.resolved(home / ".claude-personal")
    guarded = _guard_impl.place_of(str(home / ".claude-personal" / "settings.json"),
                                   found)
    assert guarded is not None and guarded.group == _guard_impl.HARNESS


def test_the_guard_reads_no_listed_place_from_a_refused_setting(home):
    set_accounts(row("one", "default"), row("two", "~/x"))
    found = _guard_impl.places_of(dict(os.environ), account=False)
    assert not [p for p in found if p.why == _guard_impl._LISTED_WHY]


# -- the doctor --------------------------------------------------------------------------------

def test_the_doctor_says_nothing_of_accounts_with_no_rows():
    assert _run._account_rows() == []


def test_the_doctor_names_an_account_home_it_cannot_place(monkeypatch):
    set_accounts(row("personal", "default"))
    monkeypatch.setattr(accounts, "_home_dir", lambda *args: None)
    [found] = _run._account_rows()
    assert found.state == "warn"
    assert found.problem == "Moxi could not find where to look for the Personal account"
    assert found.fix_words.startswith("Edit that row of accounts in ")
    assert found.fix_command is None


def test_the_doctor_names_a_gone_account_dir_and_never_fails(home):
    (home / ".claude").mkdir()
    set_accounts(row("work", "default"),
                 row("personal", "~/.claude-personal", default=True))
    rows = _run._account_rows()
    assert [(r.module, r.name, r.state) for r in rows] == [
        ("moxi", "account personal", "warn")]
    assert rows[0].detail == (f"account personal's folder {home / '.claude-personal'} is "
                              "gone, so it is skipped")
    assert rows[0].problem == "The Personal account's home folder is missing"
    assert rows[0].fix_command is None
    assert rows[0].fix_words.startswith(f"Recreate {home / '.claude-personal'}, or edit")


def test_the_doctor_names_an_account_path_that_is_a_file(home):
    (home / ".claude-personal").write_text("")
    set_accounts(row("personal", "~/.claude-personal"))
    [found] = _run._account_rows()
    assert found.state == "warn" and "is not a folder" in found.detail
    assert found.problem == "The Personal account has a home path that does not lead to a folder"
    assert found.fix_command is None
    assert found.fix_words.startswith(f"Recreate {home / '.claude-personal'}, or edit")


@pytest.mark.skipif(WINDOWS, reason="a folder's mode bits don't refuse a read on Windows")
def test_the_doctor_names_an_unreadable_account_dir(home):
    locked = home / ".claude-personal"
    locked.mkdir()
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("this account reads any folder (root)")
        set_accounts(row("personal", "~/.claude-personal"))
        [found] = _run._account_rows()
        assert found.state == "warn" and "can't be read" in found.detail
        assert found.problem == "Moxi could not read the home folder for the Personal account"
        assert found.fix_command is None
        assert found.fix_words.startswith(f"Give this account read access to {locked}")
    finally:
        locked.chmod(0o700)


def test_the_doctor_warns_of_a_refused_setting(home):
    set_accounts(row("one", "default"), row("two", "~/x"))
    [found] = _run._account_rows()
    assert (found.name, found.state) == ("accounts", "warn")
    assert "claude has several accounts (one, two) and none is the default" in found.detail
    assert found.problem == "Moxi could not load the configured accounts"
    assert found.fix_command is None
    assert found.fix_words.startswith("Set default = true on one of them in ")
