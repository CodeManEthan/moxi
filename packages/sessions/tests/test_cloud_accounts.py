"""A pull where the core's `accounts` setting has several rows for Claude Code: each is asked
in turn, the account that held a session is kept, "not found" counts once a round, and a try
under any account obeys the stop. The fake `claude` of `cloud_kit` answers by the folder its
`CLAUDE_CONFIG_DIR` names.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cloud_kit import (KEY, KEY_B, SPENT, assert_nothing_starts, cloud_session, pull,
                       stored_lines, uuids)
from moxi import config as core_config

from moxi_sessions import cli, cloud, cloudpull, cloudstop

#: Claude Code's refusal of a session its account doesn't hold.
NOT_FOUND = {"copies": 0, "answer": None, "exit": 1, "stderr": "Error: Session not found\n"}
#: The made-up accounts: `usual` is the default one, listed second, in the folder `a`.
USUAL, SPARE = "usual", "spare"


def set_accounts(base_dir: Path, *rows: tuple[str, str, bool]) -> None:
    """Write the core's `accounts` rows for Claude Code: each an id, the name of its folder
    under `base_dir`, and whether it is the default."""
    core_config.set_value("moxi", "accounts", [
        {"id": account_id, "harness": "claude", "name": account_id.title(),
         "home": str(base_dir / name), "default": is_default}
        for account_id, name, is_default in rows], by="test")


@pytest.fixture
def two(fake, short_base_dir) -> Path:
    """Two accounts: `spare` in the folder `b`, then the default `usual` in `a`."""
    set_accounts(short_base_dir, (SPARE, "b", False), (USUAL, "a", True))
    return short_base_dir


def homes(fake, event: str | None = "start") -> list[str]:
    """The name of the account folder each of the fake's calls ran under, in order."""
    return [Path(call["env"]["CLAUDE_CONFIG_DIR"]).name for call in fake.calls(event)]


# --- the environments -------------------------------------------------------------------

def test_the_accounts_environments_are_the_default_first_and_differ_in_the_home_alone(two):
    envs = cloudpull.account_envs()
    assert [account_id for account_id, _ in envs] == [USUAL, SPARE]
    assert [env["CLAUDE_CONFIG_DIR"] for _, env in envs] == [str(two / "a"), str(two / "b")]
    bare = [{name: value for name, value in env.items() if name != "CLAUDE_CONFIG_DIR"}
            for _, env in envs]
    assert bare[0] == bare[1]
    assert cloudpull.pull_env() == envs[0][1]


# --- which account holds it -------------------------------------------------------------

def test_a_session_only_the_second_account_holds_is_copied_and_its_account_kept(fake, two):
    fake.scenario(homes={"a": NOT_FOUND})
    pulled = pull()
    assert (pulled.answer, pulled.new_lines, pulled.account) == (cloud.OK, 5, SPARE)
    assert pulled.stop is None and cloudstop.stopped() is None
    assert homes(fake) == ["a", "b"]
    first, second = fake.calls("start")
    assert first["argv"] == second["argv"] == cloudpull.command("claude", KEY)[1:]
    assert all(Path(path).parent.parent == two / "b" / "projects"
               for path in fake.calls("wrote")[0]["copies"])
    assert uuids(stored_lines()) == uuids(cloud_session())
    entry = cloud.entry_for(KEY)
    assert (entry[cloud.ACCOUNT], entry["state"], entry["misses"]) == (SPARE, cloud.LIVE, 0)
    assert list(two.glob("*/projects/*/*.jsonl")) == []


def test_a_later_pull_asks_only_the_account_that_held_the_session(fake, two):
    fake.scenario(homes={"a": NOT_FOUND})
    assert pull().account == SPARE
    assert pull(add=False).answer == cloud.OK
    assert homes(fake) == ["a", "b", "b"]
    fake.refuse("Error: Session not found\n")
    assert pull(add=False).answer == cloud.NOT_FOUND
    assert homes(fake) == ["a", "b", "b", "b"]
    assert cloud.entry_for(KEY)[cloud.ACCOUNT] == SPARE


def test_a_session_the_default_account_holds_asks_no_other(fake, two):
    pulled = pull()
    assert (pulled.answer, pulled.account) == (cloud.OK, USUAL)
    assert homes(fake) == ["a"]
    assert cloud.entry_for(KEY)[cloud.ACCOUNT] == USUAL


def test_an_account_whose_row_is_gone_is_forgotten_and_every_account_asked(
        fake, two, short_base_dir):
    fake.scenario(homes={"a": NOT_FOUND})
    assert pull().account == SPARE
    set_accounts(short_base_dir, (USUAL, "a", True), ("later", "b", False))
    pulled = pull(add=False)
    assert (pulled.answer, pulled.account) == (cloud.OK, "later")
    assert homes(fake) == ["a", "b", "a", "b"]
    assert cloud.entry_for(KEY)[cloud.ACCOUNT] == "later"


def test_the_timers_run_finds_each_session_under_its_account(fake, enabled, two):
    cloud.cloud_add(KEY, source="startup")
    cloud.cloud_add(KEY_B, source="startup")
    fake.scenario(homes={"a": NOT_FOUND})
    assert cli.main(["cloud", "pull"]) == 0
    assert homes(fake) == ["a", "b", "a", "b"]
    assert {entry[cloud.ACCOUNT] for entry in cloud.entries()} == {SPARE}
    assert all(entry["state"] == cloud.LIVE for entry in cloud.entries())


# --- not found ---------------------------------------------------------------------------

def test_a_session_no_account_holds_is_set_aside_after_three_rounds_not_three_answers(
        fake, two):
    fake.refuse("Error: Session not found\n")
    for count in range(1, cloud.IN_A_ROW + 1):
        entry = cloud.entry_for(KEY) if count > 1 else None
        assert entry is None or entry["state"] == cloud.NEW
        pulled = pull(add=count == 1)
        assert (pulled.answer, pulled.account) == (cloud.NOT_FOUND, None)
        assert pulled.stop is None and cloudstop.stopped() is None
        assert cloud.entry_for(KEY)["misses"] == count
        assert len(fake.calls("start")) == 2 * count
    assert homes(fake) == ["a", "b"] * cloud.IN_A_ROW
    entry = cloud.entry_for(KEY)
    assert entry["state"] == cloud.UNPULLABLE and cloud.ACCOUNT not in entry


@pytest.mark.parametrize(("stderr", "answer"), [
    ("Error: invalid session ID\n", cloud.REFUSED),
    ("Couldn't load the history of cloud session session_x: made up\n", cloud.NO_HISTORY),
    ("Cloud sessions need a claude.ai sign-in\n", cloud.FAILED),
])
def test_any_answer_but_not_found_ends_the_round_at_its_account(fake, two, stderr, answer):
    fake.scenario(homes={"a": {**NOT_FOUND, "stderr": stderr}})
    pulled = pull()
    assert (pulled.answer, pulled.account) == (answer, None)
    assert homes(fake) == ["a"]
    assert cloud.ACCOUNT not in cloud.entry_for(KEY)


# --- the stop ----------------------------------------------------------------------------

@pytest.mark.parametrize("spender", ["a", "b"])
def test_a_spending_answer_trips_the_stop_under_the_second_account_as_under_the_first(
        fake, enabled, two, spender):
    fake.scenario(homes={"a": {"answer": SPENT}} if spender == "a"
                  else {"a": NOT_FOUND, "b": {"answer": SPENT}})
    pulled = pull()
    assert homes(fake) == (["a"] if spender == "a" else ["a", "b"])
    assert pulled.answer == cloud.OK
    stop = dict(pulled.stop)
    assert len(stop.pop("stop")) == 32 and stop.pop("began_at")
    assert stop == {"format": cloudstop.STOP_FORMAT, "session": KEY, "is_spent": True,
                    "why": "the answer says a model ran", "turns": 1, "cost_usd": 0.0034,
                    "models": ["claude-model-x"]}
    fake.scenario()
    assert assert_nothing_starts(fake) == pulled.stop


def test_a_spending_not_found_under_the_first_account_asks_no_second(fake, enabled, two):
    fake.scenario(homes={"a": {**NOT_FOUND, "answer": SPENT}})
    pulled = pull()
    assert pulled.answer == cloud.NOT_FOUND and pulled.stop["is_spent"]
    assert homes(fake) == ["a"]
    fake.scenario()
    assert assert_nothing_starts(fake) == pulled.stop


def test_the_stop_file_is_there_through_each_accounts_try_and_gone_between_only_on_proof(
        fake, two, monkeypatch):
    seen = []
    run = cloudpull._run

    def look(argv, env, cwd, wait_s):
        seen.append((Path(env["CLAUDE_CONFIG_DIR"]).name, argv[1],
                     cloudstop.read_stop() is not None))
        return run(argv, env, cwd, wait_s)

    monkeypatch.setattr(cloudpull, "_run", look)
    begun = []
    begin = cloudstop.begin
    monkeypatch.setattr(cloudstop, "begin",
                        lambda key, *, now: begun.append(len(seen)) or begin(key, now=now))
    fake.scenario(homes={"a": NOT_FOUND})
    assert pull().stop is None
    assert seen == [("a", "purge", True), ("a", "-p", True),
                    ("b", "purge", True), ("b", "-p", True), ("b", "purge", False)]
    assert begun == [0, 2]
    assert cloudstop.read_stop() is None


def test_while_pulls_are_stopped_no_account_is_asked(fake, enabled, two):
    fake.scenario(homes={"a": NOT_FOUND, "b": {"answer": SPENT}})
    pull()
    asked = len(fake.calls())
    fake.scenario()
    with pytest.raises(cloudstop.Stopped):
        pull(add=False)
    assert len(fake.calls()) == asked


# --- one account, or none ----------------------------------------------------------------

@pytest.mark.parametrize("rows", [(), ((USUAL, "a", True),)], ids=["no-row", "one-row"])
def test_with_one_account_or_no_row_nothing_changes(fake, short_base_dir, rows):
    if rows:
        set_accounts(short_base_dir, *rows)
    envs = cloudpull.account_envs()
    assert [account_id for account_id, _ in envs] == [USUAL if rows else None]
    assert envs[0][1] == cloudpull.pull_env()
    home = "a" if rows else fake.config_dir.name
    pulled = pull()
    assert (pulled.answer, pulled.account) == (cloud.OK, None)
    assert [call["event"] for call in fake.calls() if call["event"] != "wrote"] == [
        "purge", "start", "end", "purge"]
    assert set(homes(fake, None)) == {home}
    assert cloud.ACCOUNT not in cloud.entry_for(KEY)
    assert set(cloud.entry_for(KEY)) == set(cloud.new_entry(KEY, "session", "hand", 0.0))
    fake.refuse("Error: Session not found\n")
    for _ in range(cloud.IN_A_ROW):
        assert pull(add=False).answer == cloud.NOT_FOUND
    assert len(fake.calls("start")) == 1 + cloud.IN_A_ROW
    assert cloud.entry_for(KEY)["state"] == cloud.UNPULLABLE
    assert cloudstop.stopped() is None
