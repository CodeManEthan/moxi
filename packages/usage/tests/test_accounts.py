"""Usage-account config, root attribution and plans."""

import json
import os
from pathlib import Path

import pytest

import moxi.harnesses
import moxi.paths
from moxi.config import ConfigError, check_text
from moxi_usage import accounts, client, index, limits, readings, settings

from conftest import write_config


def parsed(text, env):
    value = check_text("usage", settings.schema(), text)
    return accounts.configured(value, env=env)


def toml_path(path):
    return json.dumps(str(path))


def home_env():
    """The test process environment without a harness home override."""
    env = dict(os.environ)
    for facts in moxi.harnesses.built_in().values():
        if facts.own_dir_env:
            env.pop(facts.own_dir_env, None)
    return env


def test_default_home_ignores_the_process_harness_override(tmp_path):
    env = home_env()
    env["CLAUDE_CONFIG_DIR"] = str(tmp_path / "queue")
    home_dir = moxi.paths.home(env)
    text = ('[[usage_account]]\nid = "ultra"\nname = "Ultra"\n'
            'harness = "claude"\nhome = "default"\ndefault = true\n')
    (account,) = parsed(text, env)
    assert account.source_root == accounts.normalize(
        home_dir / ".claude" / "projects", env)


def test_a_pi_account_home_is_its_agent_dir(tmp_path):
    """A Pi account's home is the folder `PI_CODING_AGENT_DIR` names, and its sessions
    root is `sessions` under it, as Pi keeps them there by default; `home = "default"`
    is Pi's own folder, whatever the process's variable says."""
    env = home_env()
    env["PI_CODING_AGENT_DIR"] = str(tmp_path / "queue")
    home_dir = moxi.paths.home(env)
    text = (f'[[usage_account]]\nid = "work"\nname = "Work"\nharness = "pi"\n'
            f'home = {toml_path(tmp_path / "work")}\n'
            '[[usage_account]]\nid = "own"\nname = "Own"\nharness = "pi"\n'
            'home = "default"\ndefault = true\n')
    work, own = parsed(text, env)
    assert work.source_root == accounts.normalize(tmp_path / "work" / "sessions", env)
    assert own.source_root == accounts.normalize(
        home_dir / ".pi" / "agent" / "sessions", env)


def test_launcher_account_home_names_pis_own_dir_variable(tmp_path):
    write_config(f'[[usage_account]]\nid = "work"\nname = "Work"\nharness = "pi"\n'
                 f'home = {toml_path(tmp_path / "work")}\n')
    selected = client.account_home("pi", "work")
    assert (selected.usage_account_id, selected.variable, selected.value) == (
        "work", "PI_CODING_AGENT_DIR", accounts.normalize(tmp_path / "work"))
    assert selected.source_root == accounts.normalize(tmp_path / "work" / "sessions")


def test_alternate_home_and_plan_are_checked_and_fingerprinted(tmp_path):
    text = (f'[[usage_account]]\nid = "max"\nname = "Max"\nharness = "claude"\n'
            f'home = {toml_path(tmp_path / "max")}\n'
            'plan = {tier = "Max 10x", source = "configured", windows = ['
            '{id = "plan", name = "5h", minutes = 300}, '
            '{id = "plan", name = "7d", minutes = 10080}] }\n')
    (account,) = parsed(text, home_env())
    assert account.source_root == accounts.normalize(tmp_path / "max" / "projects")
    assert account.plan is not None and account.plan.complete
    same = accounts.Plan(account.plan.tier, account.plan.windows,
                         account.plan.provider_plan_id, "detected", 123)
    assert same.fingerprint == account.plan.fingerprint
    reordered = accounts.Plan(account.plan.tier, tuple(reversed(account.plan.windows)),
                              account.plan.provider_plan_id)
    assert reordered.fingerprint == account.plan.fingerprint


def test_a_relative_alternate_expands_under_home_and_a_sole_row_is_default():
    text = ('[[usage_account]]\nid = "max"\nname = "Max"\nharness = "claude"\n'
            'home = "accounts/max"\n')
    env = home_env()
    home_dir = moxi.paths.home(env)
    (account,) = parsed(text, env)
    assert account.source_root == accounts.normalize(
        home_dir / "accounts" / "max" / "projects", env)
    assert account.default


@pytest.mark.parametrize("text, problem", [
    ('[[usage_account]]\nid = "a"\nname = "A"\nharness = "claude"\n'
     'home = "/x"\n[[usage_account]]\nid = "a"\nname = "B"\nharness = "codex"\n'
     'home = "/y"\n', "repeats the id"),
    ('[[usage_account]]\nid = "a"\nname = "A"\nharness = "claude"\n'
     'home = "/x"\n[[usage_account]]\nid = "b"\nname = "B"\nharness = "claude"\n'
     'home = "/x/projects"\n', "overlaps"),
    ('[[usage_account]]\nid = "a"\nname = "A"\nharness = "claude"\n'
     'home = "/x"\ndefault = true\n[[usage_account]]\nid = "b"\nname = "B"\n'
     'harness = "claude"\nhome = "/y"\ndefault = true\n', "second default"),
    ('[[usage_account]]\nid = "a"\nname = "A"\nharness = "wrong"\nhome = "/x"\n',
     "harness"),
    ('[[usage_account]]\nid = "a"\nname = "A"\nharness = "claude"\nhome = "/x"\n'
     'plan = {tier = "Max", windows = [{id = "plan", name = "5h", minutes = 0}]}\n',
     "minutes"),
    ('[[usage_account]]\nid = "a"\nname = "A"\nharness = "claude"\nhome = "/x"\n'
     'plan = {tier = "Max", windows = [{id = "plan", name = "5h", minutes = 300, '
     'allowance = 10, unit = "credit"}]}\n', "remove allowance and unit"),
])
def test_bad_rows_are_refused(text, problem):
    with pytest.raises(ConfigError, match=problem):
        settings.check(text)


@pytest.mark.parametrize("unit", ["usage_point", "credit", "x"])
def test_an_allowance_in_an_undocumented_unit_is_refused_naming_the_row_window_and_fix(unit):
    text = ('[[usage_account]]\nid = "first"\nname = "First"\nharness = "codex"\n'
            'home = "/x"\n'
            '[[usage_account]]\nid = "work"\nname = "Work"\nharness = "claude"\n'
            'home = "/y"\nplan = {tier = "Max", windows = ['
            '{id = "plan", name = "5h", minutes = 300}, '
            f'{{id = "plan", name = "7d", minutes = 10080, allowance = 900, unit = "{unit}", '
            'period = "7d", reset_anchor = 1000}]}\n')
    assert accounts.DOCUMENTED_COUNTERS == {}
    with pytest.raises(ConfigError) as caught:
        settings.check(text)
    message = str(caught.value)
    assert "row 2" in message and "'work'" in message
    assert "plan window 2 ('7d')" in message and repr(unit) in message
    assert "remove allowance and unit from plan window 2" in message


def test_an_allowance_is_refused_on_a_row_the_core_list_decides(monkeypatch):
    from moxi import accounts as core

    listed = [type("Listed", (), {"id": "work", "harness": "claude", "name": "Work",
                                  "home": "default", "default": True})()]
    monkeypatch.setattr(core, "configured", lambda env=None: listed)
    text = ('[[usage_account]]\nid = "work"\nplan = {tier = "Max", windows = ['
            '{id = "plan", name = "7d", minutes = 10080, allowance = 9, '
            'unit = "usage_point"}]}\n')
    with pytest.raises(ConfigError, match="remove allowance and unit"):
        settings.check(text)


def test_implicit_accounts_and_exact_root_resolution(tmp_path):
    # USERPROFILE too: on Windows Pi's home is it, else the profile folder, never HOME.
    env = home_env()
    home_dir = moxi.paths.home(env)
    env["USERPROFILE"] = str(home_dir)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    found = accounts.all_accounts(check_text("usage", settings.schema(), ""), env=env)
    assert {account.id for account in found} == {
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi", "copilot"}
    pi = next(account for account in found if account.harness == "pi")
    assert pi.source_root == accounts.normalize(
        home_dir / ".pi" / "agent" / "sessions", env)
    claude = next(account for account in found if account.harness == "claude")
    assert accounts.resolve("claude", claude.source_root,
                            check_text("usage", settings.schema(), ""), env=env) == claude
    assert accounts.resolve("claude", tmp_path / "other",
                            check_text("usage", settings.schema(), ""), env=env) is None


def test_configured_plan_wins_and_mismatch_is_explicit():
    configured = accounts.Plan("Max", (accounts.PlanWindow("plan", "5h", 300),),
                               provider_plan_id="team")
    same = accounts.Plan(None, (accounts.PlanWindow("plan", "5h", 300),),
                         provider_plan_id="team", source="detected")
    changed = accounts.Plan(None, (accounts.PlanWindow("plan", "7d", 10080),),
                            provider_plan_id="pro", source="detected")
    assert accounts.effective_plan(configured, same) == (configured, False)
    assert accounts.effective_plan(configured, changed) == (configured, True)


def test_configured_accounts_become_separate_source_root_lanes(tmp_path):
    write_config(
        f'[[usage_account]]\nid = "one"\nname = "One"\nharness = "claude"\n'
        f'home = {toml_path(tmp_path / "one")}\ndefault = true\n'
        f'[[usage_account]]\nid = "two"\nname = "Two"\nharness = "claude"\n'
        f'home = {toml_path(tmp_path / "two")}\n')
    lanes = [lane for lane in index.configured_lanes() if lane.harness == "claude"]
    assert [(lane.id, lane.usage_account_id, lane.source_root) for lane in lanes] == [
        ("account:one", "one", accounts.normalize(tmp_path / "one" / "projects")),
        ("account:two", "two", accounts.normalize(tmp_path / "two" / "projects"))]


def test_limits_and_room_select_before_picking_a_window(tmp_path):
    one = tmp_path / "one" / "sessions"
    two = tmp_path / "two" / "sessions"
    write_config(
        f'[[usage_account]]\nid = "one"\nname = "One"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "one")}\ndefault = true\n'
        f'[[usage_account]]\nid = "two"\nname = "Two"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "two")}\n')
    conn = readings.open_store()
    try:
        readings.store(conn, [
            readings.Reading("codex", "codex", 300, "primary", 10, 200, 100,
                             "rollout", source_root=str(one), usage_account_id="one"),
            readings.Reading("codex", "codex", 300, "primary", 80, 200, 100,
                             "rollout", source_root=str(two), usage_account_id="two"),
        ], now=100, days=8)
    finally:
        conn.close()
    default = limits.limits(harness="codex", now=110, pull=False)
    selected = limits.limits(harness="codex", usage_account="two", now=110, pull=False)
    assert next(row for row in default.rows if row.window_minutes == 300).used_percent == 10
    assert next(row for row in selected.rows if row.window_minutes == 300).used_percent == 80
    answer = limits.room("codex", {"marks": [{"window": "5h", "percent": 50}]},
                         usage_account="two", now=110, pull=False)
    assert not answer.has_room and answer.usage_account_id == "two"


def test_room_refuses_an_accountless_ambiguous_harness(tmp_path):
    write_config(
        f'[[usage_account]]\nid = "one"\nname = "One"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "one")}\n'
        f'[[usage_account]]\nid = "two"\nname = "Two"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "two")}\n')
    with pytest.raises(accounts.AmbiguousAccount, match="several usage accounts"):
        limits.room("codex", None, now=100, pull=False)


def test_launcher_account_home_selects_only_the_harness_own_home(tmp_path):
    alternate = tmp_path / "alternate"
    write_config(
        f'[[usage_account]]\nid = "ultra"\nname = "Ultra"\nharness = "claude"\n'
        'home = "default"\ndefault = true\n'
        f'[[usage_account]]\nid = "max"\nname = "Max"\nharness = "claude"\n'
        f'home = {toml_path(alternate)}\n')
    with pytest.raises(accounts.AmbiguousAccount):
        client.account_home("claude")
    default_selected = client.account_home("claude", "ultra")
    assert (default_selected.variable, default_selected.value) == (
        "CLAUDE_CONFIG_DIR", None)
    selected = client.account_home("claude", "max")
    assert (selected.usage_account_id, selected.variable, selected.value) == (
        "max", "CLAUDE_CONFIG_DIR", accounts.normalize(alternate))
    with pytest.raises(ValueError, match="belongs to claude"):
        client.account_home("codex", "max")


def test_detected_plan_changes_close_the_old_epoch(tmp_path):
    root = tmp_path / "codex" / "sessions"
    write_config(
        f'[[usage_account]]\nid = "main"\nname = "Main"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "codex")}\ndefault = true\n')
    conn = readings.open_store()
    try:
        first = readings.Reading(
            "codex", "codex", 300, "primary", 10, 200, 100, "app-server",
            plan_type="pro", source_root=str(root), usage_account_id="main")
        second = first._replace(observed_at=110, used_percent=20, plan_type="team")
        assert readings.store(conn, [first], now=100, days=8) == 1
        assert readings.store(conn, [first._replace(observed_at=105)], now=105, days=8) == 1
        assert readings.store(conn, [second], now=110, days=8) == 1
        epochs = conn.execute(
            "SELECT provider_plan_id, started_at, ended_at FROM account_plan_epochs "
            "ORDER BY id").fetchall()
        assert epochs == [("pro", 100, 110), ("team", 110, None)]
        ids = [row[0] for row in conn.execute(
            "SELECT plan_epoch_id FROM readings ORDER BY observed_at")]
        assert ids[0] == ids[1] and ids[2] != ids[1]
    finally:
        conn.close()


# --- once the core accounts list has rows ------------------------------------------------

PLAN = ('plan = {tier = "Ultra", source = "configured", windows = ['
        '{id = "plan", name = "7d", minutes = 10080}] }\n')


@pytest.fixture
def core_list(tmp_path, monkeypatch):
    """The core list gives Claude two accounts: `main` at its own folder, `spare` at a
    folder of its own and the default."""
    import moxi.config

    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    spare = tmp_path / "spare"
    moxi.config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": "default"},
        {"id": "spare", "harness": "claude", "name": "Spare", "home": str(spare),
         "default": True}], by="test")
    return spare


def test_the_core_list_decides_and_a_usage_row_adds_only_its_plan(core_list):
    write_config('[[usage_account]]\nid = "main"\nname = "Old"\nharness = "claude"\n'
                 'home = "/nowhere"\ndefault = true\n' + PLAN)
    found = [account for account in accounts.all_accounts() if account.harness == "claude"]
    assert [(a.id, a.name, a.default, a.configured) for a in found] == [
        ("main", "Main", False, True), ("spare", "Spare", True, True)]
    main, spare = found
    assert main.plan is not None and main.plan.tier == "Ultra"
    assert spare.plan is None
    assert spare.source_root == accounts.normalize(core_list / "projects")
    assert main.source_root == accounts.normalize(
        moxi_home() / ".claude" / "projects")
    lanes = [lane for lane in index.configured_lanes() if lane.harness == "claude"]
    assert [lane.id for lane in lanes] == ["account:main", "account:spare"]


def moxi_home():
    import moxi.paths

    return moxi.paths.home()


def test_a_row_of_only_id_and_plan_is_a_claude_row(core_list):
    write_config('[[usage_account]]\nid = "spare"\n' + PLAN)
    spare = accounts.by_id("spare")
    assert spare.plan is not None and spare.home == str(core_list)


def test_a_usage_row_whose_id_the_core_list_lacks_is_refused(core_list):
    with pytest.raises(ConfigError, match="'gone'"):
        settings.check('[[usage_account]]\nid = "gone"\n' + PLAN)
    with pytest.raises(ConfigError, match="no claude account"):
        settings.check('[[usage_account]]\nid = "codex"\nharness = "claude"\n')


def test_a_legacy_row_may_not_repeat_a_core_account_id(core_list):
    with pytest.raises(ConfigError, match="repeats the id 'main'"):
        settings.check('[[usage_account]]\nid = "main"\nname = "Muse"\n'
                       'harness = "muse"\nhome = "default"\n')


def test_an_unreadable_harness_value_is_a_config_error(core_list):
    with pytest.raises(ConfigError, match="has no harness"):
        settings.check('[[usage_account]]\nid = "main"\nname = "Main"\n'
                       'harness = []\nhome = "default"\n')


def test_ignored_keys_are_named_in_doctor_as_removable(core_list):
    from moxi_usage import doctor

    write_config('[[usage_account]]\nid = "main"\nname = "Main"\nharness = "claude"\n'
                 'home = "default"\n[[usage_account]]\nid = "spare"\n' + PLAN)
    current = settings.current()
    assert accounts.ignored(current) == [(1, "main", ("harness", "home", "name"))]
    row = doctor.accounts_row()
    assert row.state == "ok"
    assert "row 1 (main): harness, home, name" in row.detail and "removable" in row.detail


def test_the_launcher_gets_the_core_default_and_its_variable(core_list):
    write_config("")
    selected = client.account_home("claude")
    assert (selected.usage_account_id, selected.variable, selected.value) == (
        "spare", "CLAUDE_CONFIG_DIR", accounts.normalize(core_list))
    main = client.account_home("claude", "main")
    assert (main.variable, main.value) == ("CLAUDE_CONFIG_DIR", None)


def test_the_launcher_and_source_root_use_the_windows_profile(tmp_path, monkeypatch):
    from moxi import accounts as core

    monkeypatch.setattr(moxi.paths, "_WINDOWS", True)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(tmp_path / "local"))
    moxi.config.set_value("moxi", "accounts", [{
        "id": "spare", "harness": "claude", "name": "Spare",
        "home": "~/.claude-backup",
    }], by="test")
    write_config("")

    env = home_env()
    env[moxi.paths.LOCATORS[0]] = str(tmp_path / "shell-home")
    selected = client.account_home("claude", env=env)
    account = core.by_id("spare", env)
    assert account is not None
    ((variable, value),) = core.env_for(account).items()
    assert (selected.variable, selected.value) == (variable, accounts.normalize(value, env))
    assert selected.source_root == accounts.normalize(Path(selected.value) / "projects", env)


def test_a_root_belongs_to_the_account_whose_home_holds_it(core_list):
    found = accounts.resolve("claude", core_list / "projects")
    assert found is not None and found.id == "spare"
    assert accounts.resolve("claude", core_list.parent / "elsewhere" / "projects") is None


def test_a_home_whose_sessions_dont_follow_a_variable_is_its_own_root(tmp_path):
    env = home_env()
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    (account,) = parsed(f'[[usage_account]]\nid = "o"\nname = "O"\nharness = "opencode"\n'
                        f'home = {toml_path(tmp_path / "o")}\n', env)
    assert account.source_root == accounts.normalize(tmp_path / "o", env)


def test_a_legacy_row_may_spell_the_harness_default_home():
    env = home_env()
    home_dir = moxi.paths.home(env)
    (account,) = parsed('[[usage_account]]\nid = "c"\nname = "C"\nharness = "claude"\n'
                        'home = "~/.claude"\n', env)
    assert account.source_root == accounts.normalize(home_dir / ".claude" / "projects", env)


# --- the account a launch is observed under ----------------------------------------------

def observing_env(tmp_path):
    """A process environment with no harness home set, its data root in the test's tmp,
    and Windows' profile at the same home."""
    env = home_env()
    env["USERPROFILE"] = str(moxi.paths.home(env))
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env.pop(client.ACCOUNT_ENV, None)
    return env


def two_codex_rows(tmp_path, *, default=True):
    write_config(
        f'[[usage_account]]\nid = "one"\nname = "One"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "one")}\n'
        + ("default = true\n" if default else "")
        + f'[[usage_account]]\nid = "two"\nname = "Two"\nharness = "codex"\n'
        f'home = {toml_path(tmp_path / "two")}\n')


@pytest.mark.parametrize("harness", accounts.harnesses.SESSIONS)
def test_an_observed_launch_with_no_rows_is_the_implicit_account(tmp_path, harness):
    from moxi_sessions import api as sessions

    env = observing_env(tmp_path)
    found = client.observed_account(harness, env=env)
    held = accounts.resolve(harness, sessions.root(harness, env), env=env)
    assert held is not None and held.id == harness
    assert found == client.AccountHome(harness, harness, None, None, held.source_root)


def test_an_observed_launch_is_the_account_its_home_names_not_the_default(tmp_path):
    env = observing_env(tmp_path)
    two_codex_rows(tmp_path)
    launch = {**env, "CODEX_HOME": str(tmp_path / "two")}
    found = client.observed_account("codex", env=env, launch_env=launch)
    assert found is not None
    assert (found.usage_account_id, found.variable, found.value) == ("two", None, None)
    assert found.source_root == accounts.normalize(tmp_path / "two" / "sessions", env)


def test_an_observed_launch_needs_no_default_where_account_home_refuses(tmp_path):
    env = observing_env(tmp_path)
    two_codex_rows(tmp_path, default=False)
    with pytest.raises(accounts.AmbiguousAccount):
        client.account_home("codex", env=env)
    launch = {**env, "CODEX_HOME": str(tmp_path / "one")}
    found = client.observed_account("codex", env=env, launch_env=launch)
    assert found is not None and found.usage_account_id == "one"


def test_a_launch_home_no_row_names_is_observed_under_no_account(tmp_path):
    env = observing_env(tmp_path)
    two_codex_rows(tmp_path)
    launch = {**env, "CODEX_HOME": str(tmp_path / "three")}
    assert client.observed_account("codex", env=env, launch_env=launch) is None


def test_a_launch_into_another_home_is_never_the_implicit_account(tmp_path):
    env = observing_env(tmp_path)
    launch = {**env, "CODEX_HOME": str(tmp_path / "elsewhere")}
    assert client.observed_account("codex", env=env) is not None
    assert client.observed_account("codex", env=env, launch_env=launch) is None


def test_a_launch_stamp_that_names_another_account_leaves_none(tmp_path):
    env = observing_env(tmp_path)
    two_codex_rows(tmp_path)
    launch = {**env, "CODEX_HOME": str(tmp_path / "two")}
    other = {**launch, client.ACCOUNT_ENV: "one"}
    agreeing = {**launch, client.ACCOUNT_ENV: "two"}
    assert client.observed_account("codex", env=env, launch_env=other) is None
    assert (client.observed_account("codex", env=env, launch_env=agreeing)
            == client.observed_account("codex", env=env, launch_env=launch))


def test_a_stamp_in_the_process_env_is_not_read(tmp_path, monkeypatch):
    for facts in moxi.harnesses.built_in().values():
        if facts.own_dir_env:
            monkeypatch.delenv(facts.own_dir_env, raising=False)
    monkeypatch.setenv(client.ACCOUNT_ENV, "someone-else")
    found = client.observed_account("codex")
    assert found is not None and found.usage_account_id == "codex"


def test_a_harness_usage_reads_no_sessions_of_is_never_observed(tmp_path, monkeypatch):
    from moxi_sessions import api as sessions

    def refuse(*args, **kwargs):
        raise AssertionError("sessions was asked")

    monkeypatch.setattr(sessions, "root", refuse)
    assert client.observed_account("madeup", env=observing_env(tmp_path)) is None


def test_a_root_set_in_sessions_config_is_followed_without_a_launch_env(
        tmp_path, monkeypatch):
    import moxi.config

    monkeypatch.delenv("CODEX_HOME", raising=False)
    configured_root = tmp_path / "kept" / "sessions"
    moxi.config.set_value("sessions", "codex.sessions", str(configured_root), by="test")
    found = client.observed_account("codex")
    assert found is not None and found.usage_account_id == "codex"
    assert found.source_root == accounts.normalize(configured_root)


def test_a_root_set_in_sessions_config_holds_for_a_launch_env_that_moves_no_root(
        tmp_path, monkeypatch):
    import moxi.config

    monkeypatch.delenv("CODEX_HOME", raising=False)
    configured_root = tmp_path / "kept" / "sessions"
    moxi.config.set_value("sessions", "codex.sessions", str(configured_root), by="test")
    launch = {**os.environ, client.STATE_HOME_ENV: str(tmp_path / "state")}
    found = client.observed_account("codex", launch_env=launch)
    assert found is not None and found.usage_account_id == "codex"
    assert found.source_root == accounts.normalize(configured_root)
    moved = {**launch, "CODEX_HOME": str(tmp_path / "elsewhere")}
    assert client.observed_account("codex", launch_env=moved) is None


def test_with_core_rows_the_launch_is_the_account_whose_home_holds_its_root(
        core_list, tmp_path):
    write_config("")
    env = observing_env(tmp_path)
    spare = client.observed_account(
        "claude", env=env, launch_env={**env, "CLAUDE_CONFIG_DIR": str(core_list)})
    assert spare is not None and spare.usage_account_id == "spare"
    assert (spare.variable, spare.value) == (None, None)
    main = client.observed_account("claude", env=env)
    assert main is not None and main.usage_account_id == "main"
    outside = {**env, "CLAUDE_CONFIG_DIR": str(tmp_path / "outside")}
    assert client.observed_account("claude", env=env, launch_env=outside) is None


def test_observing_a_launch_opens_no_store_and_changes_no_env(
        tmp_path, monkeypatch):
    import sqlite3

    from moxi.paths import Layout

    def refuse(*args, **kwargs):
        raise AssertionError("a store was opened")

    monkeypatch.setattr(sqlite3, "connect", refuse)
    two_codex_rows(tmp_path)
    env = observing_env(tmp_path)
    launch = {**env, "CODEX_HOME": str(tmp_path / "two")}
    given_env, given_launch, process = dict(env), dict(launch), dict(os.environ)
    state_dir = Layout("usage").state_dir()
    before = state_dir.exists() and sorted(state_dir.iterdir())
    assert client.observed_account("codex", env=env, launch_env=launch) is not None
    assert client.observed_account("codex", env=env) is None
    assert (env, launch, dict(os.environ)) == (given_env, given_launch, process)
    assert (state_dir.exists() and sorted(state_dir.iterdir())) == before
