"""A queue run's label in usage: its build's group and its part there, given where the
run's usage record begins, from the job's round step or rounds' brief line."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import config, modules
from moxi_launcher import queue_store, rotation, round_step, store, usage_client
from test_tick import (  # noqa: F401 -- the fixtures are used by name
    CALLER_HOMES, Composing, Watching, add, brief, end_row, find, quiet, run_tick)

ROUND = "p/r"
ROUND_LINE = (f"Brief for round {ROUND}, stage B3, role check; lead lead-a; "
              "round folder /home/you/notes/p/r.\n")
GROUP = "p/r:B3"


def job_of(settings=None, brief=""):
    return SimpleNamespace(settings=settings or {}, brief=brief)


def step_of(stage="B3", step="build", role="builder"):
    return {round_step.ROUND_STEP: {"round": "p/r", "stage": stage, "step": step,
                                    "role": role}}


def test_a_round_step_on_a_stage_labels_its_run_by_role_and_step():
    assert round_step.run_label(job_of(step_of())) == (GROUP, "builder/build")
    assert round_step.run_label(job_of(step_of(role=None))) == (GROUP, "build")


def test_the_round_step_wins_over_the_brief_line():
    assert round_step.run_label(job_of(step_of(), ROUND_LINE)) == (GROUP, "builder/build")


def test_a_rounds_brief_line_labels_its_run_by_its_role():
    assert round_step.run_label(job_of(brief="Read this.\n" + ROUND_LINE)) == (
        GROUP, "check")


def test_a_rounds_own_step_and_a_job_with_no_tie_have_no_label():
    assert round_step.run_label(job_of(step_of(stage=None), ROUND_LINE)) is None
    assert round_step.run_label(job_of(brief="Do the work.\n")) is None
    assert round_step.run_label(job_of(brief="  " + ROUND_LINE)) is None


class Labelled(Watching):
    """`Watching` whose `begin_job` takes a label, keeping the label it is given."""

    def begin_job(self, run_id, entry, harness, account, work, model, started_at,
                  *, group=None, part=None, env=None):
        found = super().begin_job(run_id, entry, harness, account, work, model,
                                  started_at, env=env)
        self.begun[-1]["label"] = (group, part)
        return found


def test_usage_without_labels_begins_the_run_as_before(brief, tmp_path, monkeypatch):
    rotation_entry()
    monkeypatch.setattr(usage_client, "offers_labels", lambda api: False)
    usage = Watching()
    brief.write_text(ROUND_LINE + "Do the work.\n")
    add(brief, tmp_path, "--id", "j")
    run_tick(usage, Composing())
    job = find("j")
    assert job.state == "running", job.reason
    assert len(usage.begun) == 1 and "usage_error" not in job.runs[0]


def test_only_usage_at_the_label_interface_is_given_labels(monkeypatch):
    real = modules.load("usage", interface=usage_client.LABEL_INTERFACE)
    if not real.ok:
        pytest.skip("usage with labels is not installed")
    assert usage_client.offers_labels(real.api)
    assert not usage_client.offers_labels(Watching())
    assert not usage_client.offers_labels(None)
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: SimpleNamespace(
        ok=interface != usage_client.LABEL_INTERFACE, api=real.api))
    assert not usage_client.offers_labels(real.api)


def test_a_job_with_no_tie_begins_with_no_label(brief, tmp_path, monkeypatch):
    rotation_entry()
    monkeypatch.setattr(usage_client, "offers_labels", lambda api: True)
    usage = Labelled()
    add(brief, tmp_path, "--id", "j")
    run_tick(usage, Composing())
    assert [one["label"] for one in usage.begun] == [(None, None)]


def rotation_entry(**values) -> None:
    from test_tick import write_rotation

    write_rotation(("e1", "claude", 1), rules=False)
    if values:
        rotation.save("e1", values, check_account=lambda harness, account: [])


class Installed:
    """The installed usage at the label interface, each begin kept; the tick is given
    this, so `offers_labels` is asked of the installed usage behind it."""

    def __init__(self):
        found = modules.load("usage", interface=usage_client.LABEL_INTERFACE)
        if not found.ok:
            pytest.skip("usage with labels is not installed")
        self.real = found.api
        self.begun = []

    def __getattr__(self, name):
        return getattr(self.real, name)

    def room(self, harness, rule, *, usage_account=None):
        return {"has_room": True, "wrap": False, "reason": "room", "why": "room"}

    def begin_job(self, *args, **kwargs):
        self.begun.append(kwargs)
        return self.real.begin_job(*args, **kwargs)


def tie(job: queue_store.Job, how: str, tmp_path) -> None:
    """Give `job` its tie: a round step on stage B3, rounds' brief line, or the build
    `--counts-for` names."""
    conn = store.connect()
    try:
        if how == "round step":
            queue_store.update(conn, job.seq, settings={
                **job.settings, **step_of(),
                round_step.ROUND_TIER: {"tier": "t", "models": {"claude": "model-a"},
                                        "default_model": None}})
        elif how == "brief line":
            queue_store.update(conn, job.seq, brief=ROUND_LINE + "Do the work.\n")
        elif how == "counts for":
            queue_store.update(conn, job.seq, settings={
                **job.settings, round_step.COUNTS_FOR: GROUP})

    finally:
        conn.close()


@pytest.mark.parametrize("place", ["selected", "observed"])
@pytest.mark.parametrize(("how", "part"), [("round step", "builder/build"),
                                           ("brief line", "check"),
                                           ("counts for", "other")])
def test_a_queue_run_has_its_group_and_part_in_usages_log_from_both_places(
        brief, tmp_path, monkeypatch, place, how, part):
    usage = Installed()
    monkeypatch.setattr(usage_client, "offers_labels",
                        lambda api: api is usage and modules.load(
                            "usage", interface=usage_client.LABEL_INTERFACE).ok)
    monkeypatch.setattr(round_step, "stage_build_api", lambda: None)
    monkeypatch.setattr(round_step, "rounds_api", lambda: None)
    home = tmp_path / "named-home"
    monkeypatch.setenv(CALLER_HOMES["claude"], str(home))
    config.set_value("usage", "usage_account", [
        {"id": "named", "name": "Named", "harness": "claude", "home": str(home)}],
        by="test")
    if place == "selected":
        rotation_entry(usage_account="named")
    else:
        rotation_entry()
    usage.real.open_group(GROUP, 0.0)
    job = add(brief, tmp_path, "--id", "j")
    tie(job, how, tmp_path)
    run_tick(usage, Composing())
    job = find("j")
    assert job.state == "running", job.reason
    assert job.runs[0]["usage_job"]["usage_account_id"] == "named"
    assert [(one["group"], one["part"]) for one in usage.begun] == [(GROUP, part)]
    end_row(job.request_id, 0)
    run_tick(usage)
    found = usage.real.group_usage_points(GROUP)
    assert [(one.run_id, one.part) for one in found.runs] == [(job.request_id, part)]
