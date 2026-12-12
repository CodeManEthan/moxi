"""Usage-account config, root attribution and plans."""

import json

import pytest

from moxi.config import ConfigError, check_text
from moxi_usage import accounts, client, index, limits, readings, settings

from conftest import write_config


def parsed(text, env):
    value = check_text("usage", settings.schema(), text)
    return accounts.configured(value, env=env)


def toml_path(path):
    return json.dumps(str(path))


def test_default_home_ignores_the_process_harness_override(tmp_path):
    env = {"HOME": str(tmp_path / "home"), "CLAUDE_CONFIG_DIR": str(tmp_path / "queue")}
    text = ('[[usage_account]]\nid = "ultra"\nname = "Ultra"\n'
            'harness = "claude"\nhome = "default"\ndefault = true\n')
    (account,) = parsed(text, env)
    assert account.source_root == accounts.normalize(
        tmp_path / "home" / ".claude" / "projects", env)


def test_a_pi_account_home_is_its_agent_dir(tmp_path):
    """A Pi account's home is the folder `PI_CODING_AGENT_DIR` names, and its sessions
    root is `sessions` under it, as Pi keeps them there by default; `home = "default"`
    is Pi's own folder, whatever the process's variable says."""
    env = {"HOME": str(tmp_path / "home"),
           "PI_CODING_AGENT_DIR": str(tmp_path / "queue")}
    text = (f'[[usage_account]]\nid = "work"\nname = "Work"\nharness = "pi"\n'
            f'home = {toml_path(tmp_path / "work")}\n'
            '[[usage_account]]\nid = "own"\nname = "Own"\nharness = "pi"\n'
            'home = "default"\ndefault = true\n')
    work, own = parsed(text, env)
    assert work.source_root == accounts.normalize(tmp_path / "work" / "sessions", env)
    assert own.source_root == accounts.normalize(
        tmp_path / "home" / ".pi" / "agent" / "sessions", env)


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
            '{id = "plan", name = "7d", minutes = 10080, allowance = 10, unit = "x"}] }\n')
    (account,) = parsed(text, {"HOME": str(tmp_path)})
    assert account.source_root == accounts.normalize(tmp_path / "max" / "projects")
    assert account.plan is not None and account.plan.complete
    same = accounts.Plan(account.plan.tier, account.plan.windows,
                         account.plan.provider_plan_id, "detected", 123)
    assert same.fingerprint == account.plan.fingerprint
    reordered = accounts.Plan(account.plan.tier, tuple(reversed(account.plan.windows)),
                              account.plan.provider_plan_id)
    assert reordered.fingerprint == account.plan.fingerprint


def test_a_relative_alternate_expands_under_home_and_a_sole_row_is_default(tmp_path):
    text = ('[[usage_account]]\nid = "max"\nname = "Max"\nharness = "claude"\n'
            'home = "accounts/max"\n')
    (account,) = parsed(text, {"HOME": str(tmp_path)})
    assert account.source_root == accounts.normalize(
        tmp_path / "accounts" / "max" / "projects")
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
])
def test_bad_rows_are_refused(text, problem):
    with pytest.raises(ConfigError, match=problem):
        settings.check(text)


def test_implicit_accounts_and_exact_root_resolution(tmp_path):
    # USERPROFILE too: on Windows Pi's home is it, else the profile folder, never HOME.
    env = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
           "XDG_DATA_HOME": str(tmp_path / "data")}
    found = accounts.all_accounts(check_text("usage", settings.schema(), ""), env=env)
    assert {account.id for account in found} == {
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi"}
    pi = next(account for account in found if account.harness == "pi")
    assert pi.source_root == accounts.normalize(
        tmp_path / ".pi" / "agent" / "sessions", env)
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
