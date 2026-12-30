"""`steered_by` on a `[codex.agents."<name>"]` and an `[opencode.agents."<name>"]` row:
what a roster launch hands its agent, its environment and its printout, who leads the
row that is launched, the refusals of a bad value and of the key in the defaults, and, for
Codex, which message goes into a running turn.
"""

from __future__ import annotations

import io

import pytest
from conftest import write_config
from test_steered_adapters import (  # noqa: F401 -- `_warm` and `launched` are fixtures
    LEAD,
    OTHER,
    WORKER,
    _warm,
    after_the_turn,
    interrupt,
    is_waiting,
    launched,
    steered,
)
from test_steered_launch import _outside_any_session, asked  # noqa: F401 -- fixtures

from moxi_comms import api, config, directors
from moxi_comms.adapters import (codex_roster, codex_wrapper, opencode_roster,
                                 opencode_wrapper, roster_rows)
from moxi_dev.testing import toml_string

STAMPS = (api.STEERED_BY_ENV, api.LEAD_ENV)
TABLES = ["codex", "opencode"]
WRAPPERS = {"codex": codex_wrapper, "opencode": opencode_wrapper}
ROSTERS = {"codex": codex_roster, "opencode": opencode_roster}
#: What a row's harness adds to the line: OpenCode's host takes no message mid-turn.
ADDS = {"codex": "", "opencode": "; takes no message mid-turn"}
#: Each value as a row writes it, and what the launch prints after `  steered by `.
PRINTED = {"anyone": "anyone; verified messages only",
           "director": "director: fleet-lead (policy, not provisioned)",
           "nobody": "nobody but the operator"}
#: Values a row may not hold, as TOML writes them.
BAD = ['"Director"', '"everyone"', '""', '["director"]', "true", "1"]


@pytest.fixture
def backend():
    return "local"


def row(table: str, cwd, extra: str = "", name: str = WORKER) -> str:
    return f'[{table}.agents."{name}"]\ncwd = {toml_string(cwd)}\n{extra}'


@pytest.fixture
def roster(tmp_path):
    """`roster(table, extra, *more)`: a roster file whose row for WORKER carries `extra`,
    followed by the rows in `more`; returns its path."""
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)

    def write(table: str, extra: str = "", *more: str) -> str:
        path = tmp_path / f"{table}-roster.toml"
        path.write_text("\n".join([row(table, work, extra), *more]), encoding="utf-8")
        return str(path)

    return write


def launched_from(table: str, path: str):
    """A roster launch of WORKER from `path`: its agent, environment and printout."""
    wrapper = WRAPPERS[table]
    launch = wrapper.plan(wrapper.build_parser().parse_args([WORKER, "--config", path]))
    out = io.StringIO()
    wrapper.print_plan(launch, ["host"], out)
    return launch, out.getvalue().splitlines()


def stamps(env) -> tuple:
    return tuple(env.get(var) for var in STAMPS)


def steering(lines) -> list[str]:
    return [line for line in lines if "steered by" in line]


# --------------------------------------------------------------------------- each value

@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("value", sorted(PRINTED))
def test_a_rows_value_reaches_the_agent_the_env_and_the_printout(roster, table, value):
    launch, lines = launched_from(table, roster(table, f'steered_by = "{value}"\n'))
    assert (launch.agent.steered_by, launch.agent.lead) == (value, None)
    assert stamps(launch.env()) == (value, None)
    assert steering(lines) == [f"  steered by {PRINTED[value]}{ADDS[table]}"]


@pytest.mark.parametrize("table", TABLES)
def test_a_row_without_the_key_stamps_and_prints_the_default(roster, asked, table):  # noqa: F811
    launch, lines = launched_from(table, roster(table, 'directors = ["main"]\n'))
    assert (launch.agent.steered_by, launch.agent.lead) == ("director", None)
    assert stamps(launch.env()) == ("director", None)
    assert steering(lines) == [
        f"  steered by director: main, fleet-lead (policy, not provisioned){ADDS[table]}"]
    assert asked == []
    assert not [word for word in launch.host_argv("host")
                if word in ("--steered-by", "--lead")]


@pytest.mark.parametrize("table", TABLES)
def test_a_roster_launch_still_refuses_both_flags(roster, table):
    wrapper, path = WRAPPERS[table], roster(table, 'steered_by = "nobody"\n')
    for flags in (("--steered-by", "anyone"), ("--lead", "planner")):
        with pytest.raises(wrapper.Refused, match=f"{flags[0]}: a roster launch takes"):
            wrapper.plan(wrapper.build_parser().parse_args([WORKER, "--config", path,
                                                            *flags]))


# --------------------------------------------------------------------------- the lead

@pytest.mark.parametrize("table", TABLES)
def test_a_row_with_its_own_director_asks_for_no_lead(roster, asked, table):  # noqa: F811
    launch, _ = launched_from(table, roster(
        table, 'steered_by = "director"\ndirectors = ["main"]\n'))
    assert launch.agent.lead is None and asked == []
    assert stamps(launch.env()) == ("director", None)


@pytest.mark.parametrize("table", TABLES)
def test_a_row_with_only_machine_wide_directors_asks_once_and_both_steer(
        roster, asked, table):  # noqa: F811
    launch, lines = launched_from(table, roster(table))
    agent = launch.agent
    assert (agent.directors, agent.policy_directors) == (["fleet-lead"], ["fleet-lead"])
    assert agent.lead == "planner" and len(asked) == 1
    assert stamps(launch.env()) == ("director", "planner")
    assert steering(lines) == [
        f"  steered by director: planner (lead), fleet-lead (policy, not provisioned)"
        f"{ADDS[table]}"]

    def steers(name: str) -> bool:
        author = {"name": name, "tier": "standing", "attribution": "verified"}
        return directors.may_steer(author, agent.steered_by, directors=agent.directors,
                                   policy=agent.policy_directors, lead=agent.lead)

    assert steers("planner") and steers("fleet-lead") and not steers("herald")


@pytest.mark.parametrize("table", TABLES)
def test_loading_the_roster_and_checking_config_text_ask_nobody(
        roster, asked, tmp_path, table):  # noqa: F811
    text = row(table, tmp_path, 'steered_by = "director"\n')
    write_config(None, text)
    loaded = ROSTERS[table].load().require(WORKER)
    assert (loaded.steered_by, loaded.lead) == ("director", None)
    config.check_text(text)
    assert asked == []


def test_the_row_lead_asks_nothing_for_a_row_without_the_key(asked):  # noqa: F811
    agent = codex_roster.CodexAgent(qualified=WORKER, name="worker", scope="proj-a",
                                    cwd="/w", thread_file=None)
    assert roster_rows.row_lead(agent) is None and asked == []


# --------------------------------------------------------------------------- a bad value

@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("value", BAD)
def test_a_bad_value_is_refused_by_the_config_check(tmp_path, table, value):
    with pytest.raises(config.ConfigError) as caught:
        config.check_text(row(table, tmp_path, f"steered_by = {value}\n"))
    said = str(caught.value)
    assert f'[{table}.agents."{WORKER}"]' in said
    assert "steered_by must be one of anyone, director, nobody" in said
    assert repr(config.tomllib.loads(f"v = {value}")["v"]) in said


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("value", BAD)
def test_a_bad_value_refuses_the_launch_naming_the_file_and_the_row(roster, table, value):
    wrapper, path = WRAPPERS[table], roster(table, f"steered_by = {value}\n")
    with pytest.raises(wrapper.Refused) as caught:
        launched_from(table, path)
    said = str(caught.value)
    assert path in said and f'[{table}.agents."{WORKER}"]' in said
    assert "steered_by must be one of anyone, director, nobody" in said


@pytest.mark.parametrize("table", TABLES)
def test_the_key_in_the_defaults_is_refused(table):
    with pytest.raises(config.ConfigError) as caught:
        config.check_text(f'[{table}.defaults]\nsteered_by = "director"\n')
    assert "steered_by name(s) one identity's own" in str(caught.value)


@pytest.mark.parametrize("table", TABLES)
def test_another_rows_bad_value_starts_nothing_and_a_send_still_goes(
        rig, roster, tmp_path, table):
    other = row(table, tmp_path, 'steered_by = "all"\n', name="other@proj-a")
    with pytest.raises(WRAPPERS[table].Refused, match="other@proj-a"):
        launched_from(table, roster(table, 'steered_by = "nobody"\n', other))
    write_config(None, other)
    rig.shim(name="reader", scope="proj-a")
    code, out = rig.send("reader@proj-a", "still goes",
                         sender={"name": "lead", "scope": "proj-a"})
    assert code == 0, out


# --------------------------------------------------------------------------- to a running turn

def test_a_codex_rows_lead_steers_and_another_agent_waits(rig, roster, launched):  # noqa: F811
    launch, _ = launched_from("codex", roster(
        "codex", f'directors = ["{LEAD}"]\n'))
    at = launched("codex", of=launch.agent)
    interrupt(rig, OTHER, "from another agent")
    assert is_waiting(at)
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")
    after_the_turn(at, "from another agent", before=1)


def test_a_codex_row_with_nobody_keeps_its_director_out(rig, roster, launched):  # noqa: F811
    launch, _ = launched_from("codex", roster(
        "codex", f'steered_by = "nobody"\ndirectors = ["{LEAD}"]\n'))
    at = launched("codex", of=launch.agent)
    interrupt(rig, LEAD, "from the lead")
    assert is_waiting(at)
    after_the_turn(at, "from the lead")


def test_a_codex_row_with_anyone_lets_another_agent_in(rig, roster, launched):  # noqa: F811
    launch, _ = launched_from("codex", roster("codex", 'steered_by = "anyone"\n'))
    at = launched("codex", of=launch.agent)
    interrupt(rig, OTHER, "from another agent")
    steered(at, "from another agent")
