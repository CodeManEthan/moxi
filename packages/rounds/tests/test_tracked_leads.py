"""The lead's reading: whether a session's agent is the lead of a project in
`tracked_projects`, by the agent's comms name alone, any `@scope` left off on both
sides."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_rounds import start_lines, tracked_leads

NAME = start_lines.COMMS_NAME_ENV


def add(key: str, *, lead: str | None, root_name: str | None = None) -> None:
    """The project `key`, its root a new folder named `root_name` (the key when None),
    led by `lead`."""
    from moxi import cli

    root = Path.home() / "roots" / (root_name or key)
    root.mkdir(parents=True)
    assert cli.main(["projects", "add", key, "--root", str(root)]
                    + (["--lead", lead] if lead else [])) == 0


@pytest.fixture
def tracked(write_config, capsys):
    """`proj-a` led by `lead-a` and tracked; `proj-b` led by `lead-b` and not."""
    add("proj-a", lead="lead-a")
    add("proj-b", lead="lead-b")
    write_config('tracked_projects = ["proj-a"]\n')
    capsys.readouterr()


def asks(name: str | None) -> bool:
    return tracked_leads.is_tracked_lead({} if name is None else {NAME: name})


def test_the_lead_of_a_tracked_project_is_yes(tracked):
    assert asks("lead-a")


def test_another_agent_there_is_no(tracked):
    assert not asks("coder")


def test_the_lead_of_a_project_off_the_list_is_no(tracked):
    assert not asks("lead-b")


def test_a_tracked_project_with_no_lead_is_no(write_config, capsys):
    add("proj-a", lead=None)
    write_config('tracked_projects = ["proj-a"]\n')

    assert not asks("lead-a")
    assert not asks("")


def test_without_projects_it_is_no(tracked, monkeypatch):
    from moxi import modules

    available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: name != "projects" and available(name))

    assert not asks("lead-a")


def test_without_comms_it_is_no(tracked, monkeypatch):
    from moxi import modules

    available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: name != "comms" and available(name))

    assert not asks("lead-a")


@pytest.mark.parametrize("name", [None, "", "two words", "@scope"])
def test_no_comms_name_or_one_that_is_not_a_name_is_no(tracked, name):
    assert not asks(name)


def test_a_lead_whose_project_s_key_differs_from_its_root_s_name_is_yes(
        write_config, capsys, tmp_path, monkeypatch):
    # The session's folder is read nowhere: a lead working in another folder is yes.
    add("arm", lead="arm-lead", root_name="robot-arm")
    write_config('tracked_projects = ["ARM"]\n')
    monkeypatch.chdir(tmp_path)

    assert asks("arm-lead")
    assert not asks("robot-arm")


@pytest.mark.parametrize(("name", "lead"), [
    ("lead-a@team", "lead-a"),
    ("lead-a", "lead-a@team"),
    ("lead-a@team", "lead-a@other"),
])
def test_a_scope_is_left_off_on_both_sides(write_config, capsys, name, lead):
    add("proj-a", lead=lead)
    write_config('tracked_projects = ["proj-a"]\n')

    assert asks(name)
    assert not asks("lead@team")


def test_names_are_compared_as_written(tracked):
    assert not asks("Lead-A")


def test_an_empty_list_or_an_unreadable_config_is_no(write_config, capsys):
    add("proj-a", lead="lead-a")
    write_config("")
    assert not asks("lead-a")
    write_config("tracked_projects = 3\n")
    assert not asks("lead-a")


def test_the_process_env_is_read_when_none_is_given(tracked, monkeypatch):
    monkeypatch.setenv(NAME, "lead-a@team")
    assert tracked_leads.is_tracked_lead()
    monkeypatch.delenv(NAME)
    assert not tracked_leads.is_tracked_lead()
