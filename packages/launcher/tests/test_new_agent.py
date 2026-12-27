"""New agent's own folder through the page server: `GET /api/agents-dir` and
`POST /api/new-agent`, end to end with the real projects package, on real folders and a real
store, presets file and settings in the test's own folders.

One press makes the folder under the agents folder, a project of kind `agent` at it and
the seat preset that starts there; each refusal leaves the tree, the store and the presets
file as they were, and a failure of the preset's save takes back the folder and the
project. projects absent, older or broken is no own folder, and `/api/preset` stays as it
is. The gateway reaches neither route.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from types import SimpleNamespace

import moxi.paths
import pytest
from moxi import modules
from moxi_dev.testing import toml_string
from test_page import get, loopback, post, write_presets

from moxi_launcher import new_agent, page, pagehandlers, presets, slots

NAME_RULE = ("Use letters, digits, '.', '_' and '-', starting with a letter or a digit and "
             "not ending with '.'.")


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch, terminal_record):
    """Each test logs each failure class anew, reads projects alone as installed, and runs
    beside a terminal whose environment is this process's, so a page write may go
    ahead."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: name == "projects")
    modules.reset()
    terminal_record()


def set_agents_dir(value: str) -> None:
    config = moxi.paths.Layout("projects").config_dir()
    config.mkdir(parents=True, exist_ok=True)
    (config / "config.toml").write_text(f"agents_dir = {toml_string(value)}\n")


@pytest.fixture
def work(tmp_path) -> Path:
    base = tmp_path / "work"
    base.mkdir()
    return base


@pytest.fixture
def agents(work) -> str:
    where = work / "agents"
    where.mkdir()
    set_agents_dir(str(where))
    return str(where)


def projects_api():
    found = modules.load("projects", interface=4)
    assert found.ok, found.reason
    return found.api


def tree(base: Path) -> list[str]:
    return sorted(os.path.relpath(os.path.join(top, name), base)
                  for top, dirs, files in os.walk(base) for name in dirs + files)


def presets_bytes() -> bytes | None:
    where = presets.path()
    return where.read_bytes() if where.exists() else None


def state(work: Path) -> tuple:
    """The tree under `work`, the projects and the presets file's bytes."""
    return tree(work), [p.key for p in projects_api().list_projects()], presets_bytes()


def make(name: str) -> dict:
    status, said = post("/api/new-agent", {"name": name})
    assert status == 200, said
    return said


def refused(work: Path, name: str, code: str, problem: str, hint: str) -> dict:
    """The act refused with these words, leaving everything as it was."""
    before = state(work)
    said = make(name)
    assert said["refused"] == {"code": code, "row": None, "problem": problem, "hint": hint}
    assert (said["name"], said["path"], said["left"]) == (name, None, [])
    assert state(work) == before
    return said


# --- made ---------------------------------------------------------------------------------

def test_one_press_makes_the_dir_the_agent_project_and_the_seat_that_starts_there(agents):
    status, said, _ = get("/api/agents-dir")
    assert (status, said) == (200, {"state": "up", "detail": None, "own_folder": True,
                                    "path": agents, "exists": True, "problem": None,
                                    "hint": None})
    root = os.path.join(agents, "scout")
    assert make("scout") == {"refused": None, "name": "scout", "path": root, "left": [],
                             "warnings": []}
    assert os.path.isdir(root) and not os.path.exists(os.path.join(root, ".git"))
    project = projects_api().get("scout")
    assert (project.kind, project.root) == ("agent", root)
    seat = tomllib.loads(presets.path().read_text())["seat"]["scout"]
    assert seat == {"identity": "scout", "project": "scout"}
    resolved = presets.resolve(presets.Request(seat="scout"), available=slots.links,
                               draw_name=False)
    assert os.path.normcase(str(resolved.cwd)) == os.path.normcase(root)
    status, listed, _ = get("/api/agents")
    row = next(one for one in listed["agents"] if one["name"] == "scout")
    assert (row["works"], row["cwd"]) == ("own", root)


@pytest.mark.parametrize("given, saved", [(None, None), (["memory", "notes"], ["memory", "notes"]),
                                          ([], [])])
def test_start_text_off_goes_into_the_seat_preset_as_given(agents, given, saved):
    write_presets('[defaults]\nstart_text_off = ["machines"]\n')
    body = {"name": "scout", **({} if given is None else {"start_text_off": given})}
    status, said = post("/api/new-agent", body)
    assert status == 200 and said["refused"] is None, said
    seat = tomllib.loads(presets.path().read_text())["seat"]["scout"]
    expected = {"identity": "scout", "project": "scout"}
    if saved is not None:
        expected["start_text_off"] = saved
    assert seat == expected


def test_a_start_text_off_naming_the_launcher_is_refused_before_anything_is_made(agents, work):
    before = state(work)
    status, said = post("/api/new-agent", {"name": "scout",
                                           "start_text_off": ["memory", "launcher"]})
    assert status == 200 and said["refused"] is not None, said
    assert "launcher" in said["refused"]["problem"] and said["path"] is None
    assert state(work) == before


# --- the refusals before anything is made ------------------------------------------------------

def test_a_seat_holding_the_name_in_another_case_refuses(agents, work):
    write_presets('[seat.Scout]\nidentity = "someone"\n')
    refused(work, "scout", "agent-not-made", "The name scout is taken by the seat preset Scout.",
            "Pick another name.")


def test_a_seat_whose_identity_is_the_name_refuses(agents, work):
    write_presets('[seat.helper]\nidentity = "SCOUT"\n')
    refused(work, "scout", "agent-not-made",
            "The name scout is taken by the seat preset helper.", "Pick another name.")


def test_a_name_only_a_project_preset_knows_is_no_refusal(agents):
    write_presets('[project.crew]\ncwd = "/work"\nidentity = "scout"\n')
    assert make("scout")["refused"] is None


def test_a_presets_file_that_is_not_toml_refuses_and_nothing_is_made(agents, work):
    write_presets("[seat.broken\n")
    before = state(work)
    said = make("scout")
    assert said["refused"]["code"] == "bad-config"
    assert said["refused"]["problem"].startswith(
        "The agent's settings could not be saved: the presets file ")
    assert state(work) == before


@pytest.mark.parametrize(("name", "problem", "hint"), [
    ("", "An agent needs a name.", "Give it one."),
    ("a b", "The name a b can't be a folder's name on every system: it holds a character "
            "other than letters, digits, '.', '_' and '-'.", NAME_RULE),
    ("con", "The name con can't be a folder's name on every system: Windows keeps 'con' as "
            "a device name, with or without an extension.", NAME_RULE),
])
def test_a_name_projects_refuses_keeps_projects_words(agents, work, name, problem, hint):
    refused(work, name, "agent-not-made", problem, hint)


def test_no_agents_dir_set_is_said_by_the_read_and_refused_by_the_act(work):
    status, said, _ = get("/api/agents-dir")
    assert said == {"state": "up", "detail": None, "own_folder": True, "path": None,
                    "exists": False,
                    "problem": "No agents folder is set, so Moxi has no place for this "
                               "agent's folder.",
                    "hint": "Name one in Settings, under Projects."}
    refused(work, "scout", "agent-not-made",
            "No agents folder is set, so Moxi has no place for this agent's folder.",
            "Name one in Settings, under Projects.")


def test_a_dir_already_there_refuses_and_stays(agents, work):
    os.mkdir(os.path.join(agents, "Scout"))
    refused(work, "scout", "agent-not-made",
            "The agents folder already holds Scout, and Moxi leaves what it didn't make "
            "alone.", "Pick another name, or add that folder yourself on the Projects page.")
    assert os.path.isdir(os.path.join(agents, "Scout"))


@pytest.mark.parametrize("entry", ["scout", "Scout"])
def test_a_dir_with_notes_in_it_refuses_and_is_left_as_it_was(agents, work, entry):
    # An agents folder already in use holds a folder per agent, with notes in it.
    held = Path(agents) / entry
    (held / "notes").mkdir(parents=True)
    (held / "handoff.md").write_bytes(b"# kept\r\nline two\n")
    (held / "notes" / "today.md").write_bytes(b"kept too\n")

    def kept() -> list[tuple]:
        """Each entry under `work`, the agents folder included, with its bytes for a file
        and its modified time."""
        return [(path, (work / path).read_bytes() if (work / path).is_file() else None,
                 os.lstat(work / path).st_mtime_ns) for path in tree(work)]

    before = kept()
    refused(work, "scout", "agent-not-made",
            f"The agents folder already holds {entry}, and Moxi leaves what it didn't make "
            "alone.", "Pick another name, or add that folder yourself on the Projects page.")
    assert kept() == before


# --- the preset's save failing -----------------------------------------------------------------

@pytest.fixture
def kept_presets() -> bytes:
    """A presets file the act's failures must leave byte for byte."""
    write_presets("# mine\n[seat.other]   # a comment\nidentity = \"other\"\n")
    return presets_bytes()


def test_a_preset_save_refused_takes_back_the_dir_and_the_project(
        agents, kept_presets, monkeypatch):
    def save(*args, **kwargs):
        raise presets.PresetsBusy(None)

    monkeypatch.setattr(presets, "save", save)
    said = make("scout")
    assert said["refused"] == {
        "code": "busy", "row": None,
        "problem": "The agent's settings could not be saved: the presets file is locked by "
                   "another process.",
        "hint": "Try again in a moment."}
    assert said["left"] == []
    assert os.listdir(agents) == [] and projects_api().list_projects() == []
    assert presets_bytes() == kept_presets


def test_a_preset_save_that_raises_takes_back_both_and_is_answered_as_unexpected(
        agents, kept_presets, monkeypatch):
    def save(*args, **kwargs):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(presets, "save", save)
    said = make("scout")
    assert said["refused"]["code"] == "error"
    assert "RuntimeError" in said["refused"]["problem"]
    assert said["refused"]["hint"] == ("Try again; if it fails the same way, read the page "
                                       "server's log.")
    assert "disk on fire" not in str(said)
    assert os.listdir(agents) == [] and projects_api().list_projects() == []
    assert presets_bytes() == kept_presets


def test_an_interrupt_in_the_preset_save_takes_back_both_and_is_raised_again(
        agents, kept_presets, monkeypatch):
    def save(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(presets, "save", save)
    with pytest.raises(KeyboardInterrupt):
        new_agent.new_agent({"name": "scout"})
    assert os.listdir(agents) == [] and projects_api().list_projects() == []
    assert presets_bytes() == kept_presets


def test_a_seat_saved_by_another_between_the_project_and_the_preset_stays(
        agents, monkeypatch):
    api = projects_api()
    real = api.make_agent_project

    def first_the_other(name, *, from_page=False):
        made = real(name, from_page=from_page)
        presets.save("seat", name, {"identity": name}, create=True)
        return made

    monkeypatch.setattr(api, "make_agent_project", first_the_other)
    said = make("scout")
    assert said["refused"]["code"] == "preset-exists"
    assert said["refused"]["problem"] == ("The agent's settings could not be saved: a seat "
                                          "named 'scout' already exists.")
    assert os.listdir(agents) == [] and api.list_projects() == []
    assert tomllib.loads(presets.path().read_text())["seat"]["scout"] == {"identity": "scout"}


def test_what_the_take_back_leaves_comes_in_left(agents, monkeypatch):
    def save(kind, name, *args, **kwargs):
        Path(agents, name, "notes.md").write_text("mine")
        raise presets.PresetsBusy(None)

    monkeypatch.setattr(presets, "save", save)
    said = make("scout")
    root = os.path.join(agents, "scout")
    assert said["left"] == [f"The folder {root} is still there: it isn't empty. Remove it "
                            "yourself if you don't need it."]
    # A second try is refused while the folder stays, so no hint says to try again.
    assert said["refused"]["hint"] == ""
    assert projects_api().list_projects() == []
    assert os.listdir(root) == ["notes.md"]


# --- projects absent, older or broken ---------------------------------------------------------

def _older(monkeypatch) -> None:
    real = modules.load

    def load(name, **kwargs):
        if name == "projects" and kwargs.get("interface") == 4:
            return SimpleNamespace(ok=False, api=None, state="old",
                                   reason="projects offers interfaces 1 to 3")
        return real(name, **kwargs)

    monkeypatch.setattr(modules, "load", load)


def _broken(monkeypatch) -> None:
    real = modules.load

    def load(name, **kwargs):
        if name == "projects":
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason="ImportError: no module")
        return real(name, **kwargs)

    monkeypatch.setattr(modules, "load", load)


def _absent(monkeypatch) -> None:
    monkeypatch.setattr(slots, "links", lambda name: False)


@pytest.mark.parametrize("without", [_absent, _older, _broken], ids=["absent", "older",
                                                                       "broken"])
def test_without_projects_at_interface_4_there_is_no_own_dir_and_presets_save_as_before(
        agents, work, monkeypatch, without):
    without(monkeypatch)
    status, said, _ = get("/api/agents-dir")
    assert (status, said) == (200, {"state": "up", "detail": None, "own_folder": False,
                                    "path": None, "exists": False, "problem": None,
                                    "hint": None})
    before = tree(work), presets_bytes()
    said = make("scout")
    assert said["refused"] == {
        "code": "agent-not-made", "row": None,
        "problem": "An agent with its own folder needs Moxi's projects module, at a version "
                   "that can make one.",
        "hint": "Install or update it with moxi install projects."}
    assert (tree(work), presets_bytes()) == before
    status, saved = post("/api/preset", {"kind": "seat", "name": "scout",
                                         "values": {"identity": "scout"}})
    assert status == 200 and saved["refused"] is None, saved
    assert tomllib.loads(presets.path().read_text())["seat"]["scout"] == {"identity": "scout"}


# --- the routes ---------------------------------------------------------------------------

def test_the_gateway_reaches_neither_route_and_the_act_holds_the_preset_hold():
    exported = loopback().export(page.PAGE)
    routes = {route["path"]: route for route in exported["routes"]}
    assert (routes["/api/agents-dir"]["kind"], routes["/api/new-agent"]["kind"]) == (
        "read", "act")
    assert not routes["/api/agents-dir"]["gateway"] and not routes["/api/new-agent"]["gateway"]
    held = []

    class Call:
        body = {"name": "a b"}

        def busy(self, what):
            held.append(what)
            from contextlib import nullcontext
            return nullcontext()

    new_agent.save_new_agent(Call())
    new_agent.read_agents_dir(Call())
    assert held == ["preset", "read"]
