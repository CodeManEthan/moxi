"""An agent's own folder (interface 4): the folder and the project made together on real
folders and a real store in the test's own folders, every refusal leaving the tree and the
store as they were, and `take_back` undoing what one act made and nothing else."""

from __future__ import annotations

import errno
import os
import sqlite3
import threading
import time
from pathlib import Path

import moxi.modules
import moxi.paths
import pytest
from moxi_dev.testing import toml_string

from moxi_projects import agent_projects, api, pagecheck, settings, store
from moxi_projects.errors import Broken, Refused

NAME_RULE = ("Use letters, digits, '.', '_' and '-', starting with a letter or a digit and "
             "not ending with '.'.")


def set_agents_dir(value: str) -> None:
    """projects' setting `agents_dir`, written to the test's own config file."""
    config = moxi.paths.Layout("projects").config_dir()
    config.mkdir(parents=True, exist_ok=True)
    (config / "config.toml").write_text(f"agents_dir = {toml_string(value)}\n")


@pytest.fixture
def work(tmp_path) -> Path:
    """A folder of the test's own, which holds the agents folder."""
    base = tmp_path / "work"
    base.mkdir()
    return base


@pytest.fixture
def agents(work) -> str:
    """The agents folder, there and named in the setting."""
    where = work / "agents"
    where.mkdir()
    set_agents_dir(str(where))
    return str(where)


def tree(base: Path) -> list[tuple[str, str]]:
    """Every entry under `base`, relative, with what it is."""
    found = []
    for top, dirs, files in os.walk(base):
        for name in dirs + files:
            path = os.path.join(top, name)
            what = ("link" if os.path.islink(path) else "dir" if os.path.isdir(path)
                    else "file")
            found.append((os.path.relpath(path, base), what))
    return sorted(found)


def kept(base: Path) -> list[tuple]:
    """Every entry under `base` with what it is, its bytes for a file and its modified
    time, to show that nothing in it changed."""
    found = []
    for path, what in tree(base):
        full = os.path.join(base, path)
        data = Path(full).read_bytes() if what == "file" else None
        found.append((path, what, data, os.lstat(full).st_mtime_ns))
    return found


def stored() -> tuple[bool, list[api.Project]]:
    where = store.path()
    return os.path.exists(where), (api.list_projects() if os.path.exists(where) else [])


def refused_with(work: Path, key: str, reason: str, fix: str | None, *,
                 kind: type = Refused) -> None:
    """`make_agent_project(key)` refuses with `reason` and `fix`, and the tree under `work`
    and the store are as they were."""
    before = tree(work), stored()
    with pytest.raises(kind) as caught:
        agent_projects.make_agent_project(key)
    assert (caught.value.reason, caught.value.fix) == (reason, fix)
    assert (tree(work), stored()) == before


# --- made ---------------------------------------------------------------------------------

def test_one_act_makes_the_dir_and_an_agent_project_at_it_and_no_repository(agents):
    made = api.make_agent_project("Tax-Helper")
    root = os.path.join(agents, "Tax-Helper")
    assert os.path.isdir(root) and os.listdir(root) == []
    assert not os.path.exists(os.path.join(root, ".git"))
    assert made.project == api.get("tax-helper")
    assert (made.project.key, made.project.kind, made.project.root) == ("Tax-Helper", "agent",
                                                                       root)
    assert made.made_agents_dir is False and made.warnings == ()
    with pytest.raises(AttributeError):
        made.warnings = ("x",)


def test_a_contributions_notes_default_applies_and_its_preset_answer_is_not_acted_on(
        agents, site, work):
    site.module("notes")
    notes = os.path.join(str(work), "notes", "scout")
    asked = os.path.join(str(work), "asked")
    site.contribution("helper", f"""
        INTERFACE = 3
        def prepare(fields):
            return {{"notes_root": {notes!r}}}
        def questions(fields):
            return [{{"key": "keep", "text": "Keep its history?", "later": "moxi helper keep",
                      "choices": ["yes", "no"], "preset": "yes"}}]
        def answer(project, key, value):
            open({asked!r}, "w").close()
        """)
    moxi.modules.reset()
    made = agent_projects.make_agent_project("scout")
    assert made.project.notes_root == notes
    assert not os.path.exists(asked)


def test_a_contribution_whose_defaults_raise_stops_the_act_before_anything_is_made(
        agents, site, work):
    site.contribution("helper", """
        INTERFACE = 2
        def prepare(fields):
            raise RuntimeError("no defaults today")
        """)
    before = tree(work), stored()
    with pytest.raises(Broken) as caught:
        agent_projects.make_agent_project("scout")
    assert "helper's prepare raised RuntimeError: no defaults today" in caught.value.reason
    assert (tree(work), stored()) == before


def test_an_absent_agents_dir_is_made_when_its_parent_is_there(work):
    where = os.path.join(str(work), "agents")
    set_agents_dir(where)
    assert api.agents_dir() == api.AgentsDir(path=where, exists=False, reason=None, fix=None)
    made = api.make_agent_project("scout")
    assert made.made_agents_dir is True
    assert os.listdir(where) == ["scout"]
    assert api.agents_dir().exists is True


def test_an_agents_dir_whose_parent_is_absent_is_not_made(work):
    where = os.path.join(str(work), "unplugged", "agents")
    set_agents_dir(where)
    refused_with(work, "scout",
                 f"The agents folder {where} isn't there, and neither is the folder it "
                 "would go in.",
                 "Make that folder or connect its drive, or name another in Settings, "
                 "under Projects.")


def test_a_tilde_in_the_setting_is_the_home_dir(work, monkeypatch):
    monkeypatch.setenv("HOME", str(work))
    monkeypatch.setenv("USERPROFILE", str(work))
    set_agents_dir("~/agents")
    assert settings.agents_dir() == os.path.join(str(work), "agents")


# --- the refusals -------------------------------------------------------------------------

def test_no_setting_is_no_agents_dir_and_nothing_is_made(work):
    assert api.agents_dir() == api.AgentsDir(
        path=None, exists=False,
        reason="No agents folder is set, so Moxi has no place for this agent's folder.",
        fix="Name one in Settings, under Projects.")
    refused_with(work, "scout",
                 "No agents folder is set, so Moxi has no place for this agent's folder.",
                 "Name one in Settings, under Projects.")


def test_a_setting_that_cant_be_read_is_refused_in_its_own_words(work):
    set_agents_dir(os.path.join("relative", "agents"))
    said = repr(os.path.join("relative", "agents"))
    refused_with(work, "scout",
                 "The agents folder can't be read from projects' settings: agents_dir is "
                 f"the relative path {said}.",
                 "Correct it in Settings, under Projects.")


def test_an_agents_dir_that_is_a_file_is_refused(work):
    where = work / "agents"
    where.write_text("not a folder")
    set_agents_dir(str(where))
    assert api.agents_dir().exists is False
    refused_with(work, "scout", f"The agents folder {where} is not a folder.",
                 "Name another in Settings, under Projects.")


def test_an_agents_dir_that_is_a_link_to_nothing_is_refused_by_the_read_and_the_act(work):
    where = work / "agents"
    try:
        os.symlink(work / "unplugged" / "agents", where, target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no symbolic link for this user")
    set_agents_dir(str(where))
    reason = f"The agents folder {where} is a link to a folder that isn't there."
    fix = "Connect its drive, or name another in Settings, under Projects."
    assert api.agents_dir() == api.AgentsDir(path=str(where), exists=False, reason=reason,
                                             fix=fix)
    refused_with(work, "scout", reason, fix)
    assert os.path.islink(where)


def test_the_read_of_the_agents_dir_waits_at_most_its_bound(agents, monkeypatch):
    from moxi_projects import pagestat

    held = threading.Event()
    real = pagestat._what

    def hangs(stat, path):
        if path == agents:
            held.wait(10)
        return real(stat, path)

    monkeypatch.setattr(pagestat, "_what", hangs)
    try:
        started = time.monotonic()
        found = api.agents_dir()
        waited = time.monotonic() - started
    finally:
        held.set()
    assert found.reason == f"The agents folder {agents} can't be read now."
    assert waited < pagestat.BOUND_S + 2.0, waited


def test_an_agents_dir_that_doesnt_answer_is_refused(agents, work, monkeypatch):
    from moxi_projects import pagestat

    real = pagestat._what
    # A stat that can't say, as one with no right to read or past the bound reads.
    monkeypatch.setattr(pagestat, "_what",
                        lambda stat, path: None if path == agents else real(stat, path))
    reason = f"The agents folder {agents} can't be read now."
    fix = ("Check its drive and your access to it, or name another in Settings, under "
           "Projects.")
    assert api.agents_dir() == api.AgentsDir(path=agents, exists=False, reason=reason, fix=fix)
    refused_with(work, "scout", reason, fix)


def test_no_name_is_refused(agents, work):
    for key in ("", "   "):
        refused_with(work, key, "An agent needs a name.", "Give it one.")


@pytest.mark.parametrize("key", ["../x", "a/b", "a\\b", "C:x", "two words", "con", "nul.txt",
                                 "x.", ".x"])
def test_a_name_that_cant_be_a_dir_on_every_system_is_refused(agents, work, key):
    from moxi import names

    refused_with(work, key, f"The name {key} can't be a folder's name on every system: "
                            f"{names.portable_fault(key)}.", NAME_RULE)


def test_a_root_outside_the_agents_dir_is_refused_by_the_check(agents):
    with pytest.raises(Refused) as caught:
        agent_projects.check_inside(agents, os.path.join(agents, "a", "b"))
    assert caught.value.fix == NAME_RULE
    with pytest.raises(Refused):
        agent_projects.check_inside(agents, os.path.join(os.path.dirname(agents), "x"))
    agent_projects.check_inside(agents, os.path.join(agents, "x"))


def test_a_name_a_project_holds_in_another_case_is_refused(agents, work):
    store.write(lambda conn: store.insert(conn, key="Scout", root=os.path.join(str(work), "s")))
    refused_with(work, "scout", "The name scout is taken by the project Scout.",
                 "Pick another name.")


def test_a_root_a_project_holds_is_refused(agents, work):
    store.write(lambda conn: store.insert(conn, key="other",
                                          root=os.path.join(agents, "scout")))
    refused_with(work, "scout", "The name scout is taken by the project other.",
                 "Pick another name.")


@pytest.mark.parametrize("what", ["empty folder", "file", "broken link"])
def test_an_entry_of_the_agents_dir_in_another_case_is_refused_and_stays(
        agents, work, what):
    entry = os.path.join(agents, "SCOUT")
    if what == "empty folder":
        os.mkdir(entry)
    elif what == "file":
        Path(entry).write_text("kept")
    else:
        try:
            os.symlink(os.path.join(agents, "nowhere"), entry)
        except OSError:
            pytest.skip("this system makes no symbolic link for this user")
    # Only a folder can be added on the Projects page.
    fix = ("Pick another name, or add that folder yourself on the Projects page."
           if what == "empty folder" else "Pick another name.")
    refused_with(work, "scout", "The agents folder already holds SCOUT, and Moxi leaves what "
                                "it didn't make alone.", fix)
    assert os.path.lexists(entry)


@pytest.mark.parametrize("entry", ["scout", "SCOUT"])
def test_an_agent_dir_with_notes_in_it_is_refused_and_left_as_it_was(agents, work, entry):
    # An agents folder already in use holds a folder per agent, with notes in it.
    held = Path(agents) / entry
    (held / "notes").mkdir(parents=True)
    (held / "handoff.md").write_bytes(b"# kept\r\nline two\n")
    (held / "notes" / "today.md").write_bytes(b"kept too\n")
    before = kept(work)
    refused_with(work, "scout", f"The agents folder already holds {entry}, and Moxi leaves "
                                "what it didn't make alone.",
                 "Pick another name, or add that folder yourself on the Projects page.")
    assert kept(work) == before


@pytest.mark.parametrize("what", ["folder", "file"])
def test_an_entry_made_at_the_last_moment_is_refused_by_what_it_is(agents, work, monkeypatch,
                                                                    what):
    root = os.path.join(agents, "scout")
    real = os.mkdir

    def mkdir(path, *args, **kwargs):
        if os.fspath(path) == root:
            # Another process makes the name while the checks are done.
            if what == "folder":
                real(path, *args, **kwargs)
            else:
                Path(root).write_text("kept")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(agent_projects.os, "mkdir", mkdir)
    with pytest.raises(Refused) as caught:
        agent_projects.make_agent_project("scout")
    assert caught.value.fix == ("Pick another name, or add that folder yourself on the "
                                "Projects page." if what == "folder" else "Pick another name.")
    assert os.path.lexists(root) and api.list_projects() == []
    # What the other process made stays as it made it, and so does the agents folder.
    assert tree(work) == [("agents", "dir"),
                          (os.path.join("agents", "scout"), "dir" if what == "folder"
                           else "file")]
    if what == "folder":
        assert os.listdir(root) == []


def _mkdir_failing(monkeypatch, target: str, exc: OSError) -> None:
    real = os.mkdir

    def mkdir(path, *args, **kwargs):
        if os.fspath(path) == target:
            raise exc
        return real(path, *args, **kwargs)

    monkeypatch.setattr(agent_projects.os, "mkdir", mkdir)


@pytest.mark.parametrize("exc", [
    PermissionError(errno.EACCES, "Permission denied"),
    OSError(errno.ENOSPC, "No space left on device"),
    OSError(errno.ENAMETOOLONG, "File name too long"),
], ids=["permission", "no-space", "too-long"])
def test_a_dir_that_cant_be_made_is_refused_with_the_systems_words(
        agents, work, monkeypatch, exc):
    root = os.path.join(agents, "scout")
    _mkdir_failing(monkeypatch, root, exc)
    refused_with(work, "scout", f"The folder {root} could not be made: {exc.strerror}.",
                 f"Check your access to {agents}, or name another in Settings, under "
                 "Projects.")


def test_an_agents_dir_that_cant_be_made_is_refused_and_nothing_is_made(work, monkeypatch):
    where = os.path.join(str(work), "agents")
    set_agents_dir(where)
    _mkdir_failing(monkeypatch, where, PermissionError(errno.EACCES, "Permission denied"))
    refused_with(work, "scout", f"The folder {where} could not be made: Permission denied.",
                 f"Check your access to {work}, or name another in Settings, under "
                 "Projects.")


# --- the insert failing ---------------------------------------------------------------------

@pytest.fixture(params=["there", "made"])
def agents_place(request, work) -> tuple[str, bool]:
    """The agents folder there before the act, or absent with its parent there."""
    where = os.path.join(str(work), "agents")
    if request.param == "there":
        os.mkdir(where)
    set_agents_dir(where)
    return where, request.param == "there"


def _lock_store():
    """A connection holding the store's write lock."""
    store.write(lambda conn: None)
    conn = sqlite3.connect(store.path(), timeout=0.1)
    conn.execute("BEGIN IMMEDIATE")
    return conn


def test_a_locked_store_takes_the_dir_back(agents_place, work, monkeypatch):
    where, there = agents_place
    monkeypatch.setattr(store, "TIMEOUT", 0.2)
    conn = _lock_store()
    try:
        before = tree(work)
        with pytest.raises(api.Busy) as caught:
            agent_projects.make_agent_project("scout")
    finally:
        conn.rollback()
        conn.close()
    assert (caught.value.reason, caught.value.fix) == (
        "The projects list is in use by another process.", "Try again in a moment.")
    assert tree(work) == before
    assert os.path.isdir(where) is there
    assert api.list_projects() == []


def test_a_name_taken_at_the_last_moment_takes_the_dir_back(agents_place, work, monkeypatch):
    where, there = agents_place
    root = os.path.join(where, "scout")
    real = os.mkdir

    def mkdir(path, *args, **kwargs):
        real(path, *args, **kwargs)
        if os.fspath(path) == root:
            # The command line adds the name, elsewhere, while the folder is being made.
            store.write(lambda conn: store.insert(conn, key="SCOUT",
                                                  root=os.path.join(str(work), "elsewhere")))

    monkeypatch.setattr(agent_projects.os, "mkdir", mkdir)
    with pytest.raises(Refused) as caught:
        agent_projects.make_agent_project("scout")
    assert caught.value.reason == "The name scout is taken by the project SCOUT."
    assert not os.path.exists(root)
    assert os.path.isdir(where) is there
    assert [p.key for p in api.list_projects()] == ["SCOUT"]


def test_an_interrupt_in_the_insert_takes_the_dir_back_and_is_raised_again(
        agents_place, work, monkeypatch):
    where, there = agents_place

    def interrupted(fn, where=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(agent_projects.store, "write", interrupted)
    with pytest.raises(KeyboardInterrupt):
        agent_projects.make_agent_project("scout")
    assert not os.path.exists(os.path.join(where, "scout"))
    assert os.path.isdir(where) is there


# --- two at once ---------------------------------------------------------------------------

def test_twenty_acts_at_once_with_one_name_in_two_spellings_make_one(agents):
    store.write(lambda conn: None)
    start = threading.Barrier(20)
    results: list[object] = [None] * 20

    def act(i: int) -> None:
        key = "Tax-Helper" if i % 2 else "tax-helper"
        start.wait()
        try:
            results[i] = agent_projects.make_agent_project(key)
        except Exception as exc:  # noqa: BLE001 - each refusal is what the test counts
            results[i] = exc

    threads = [threading.Thread(target=act, args=(i,)) for i in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    made = [r for r in results if isinstance(r, api.MadeProject)]
    refused = [r for r in results if isinstance(r, Refused)]
    assert len(made) == 1 and len(refused) == 19, results
    winner = made[0].project
    assert os.listdir(agents) == [winner.key]
    assert api.list_projects() == [winner]
    for one in refused:
        assert "taken by the project" in one.reason or "already holds" in one.reason, one


# --- take back -------------------------------------------------------------------------------

def test_take_back_takes_the_project_and_its_dir(agents):
    made = api.make_agent_project("scout")
    assert api.take_back(made) == ()
    assert os.listdir(agents) == [] and api.list_projects() == []


def test_take_back_leaves_a_dir_with_something_in_it_and_says_so(agents):
    made = api.make_agent_project("scout")
    Path(made.project.root, "notes.md").write_text("mine")
    assert api.take_back(made) == (
        f"The folder {made.project.root} is still there: it isn't empty. Remove it "
        "yourself if you don't need it.",)
    assert api.list_projects() == []
    assert os.listdir(made.project.root) == ["notes.md"]


def test_take_back_leaves_a_row_changed_since_with_its_dir(agents):
    made = api.make_agent_project("scout")
    store.write(lambda conn: store.update(conn, "scout", lead="boss"))
    assert api.take_back(made) == (
        "The project scout is still in projects: it has changed since it was made. Remove "
        "it on the Projects page.",
        f"The folder {made.project.root} is still there: its project is still there. "
        "Remove it yourself if you don't need it.")
    assert api.get("scout").lead == "boss"
    assert os.path.isdir(made.project.root)


def test_take_back_on_a_locked_store_keeps_both(agents, monkeypatch):
    made = api.make_agent_project("scout")
    monkeypatch.setattr(store, "TIMEOUT", 0.2)
    conn = _lock_store()
    try:
        left = api.take_back(made)
    finally:
        conn.rollback()
        conn.close()
    assert left == (
        "The project scout is still in projects: the projects list is in use by another "
        "process. Remove it on the Projects page.",
        f"The folder {made.project.root} is still there: its project is still there. "
        "Remove it yourself if you don't need it.")
    assert api.get("scout") == made.project
    assert os.path.isdir(made.project.root)


def test_take_back_of_a_row_already_gone_takes_the_dir(agents):
    made = api.make_agent_project("scout")
    store.write(lambda conn: store.delete(conn, "scout"))
    assert api.take_back(made) == ()
    assert os.listdir(agents) == []


def test_take_back_leaves_an_agents_dir_it_made_that_holds_another_agent(work):
    where = os.path.join(str(work), "agents")
    set_agents_dir(where)
    first = api.make_agent_project("scout")
    second = api.make_agent_project("ranger")
    assert first.made_agents_dir and not second.made_agents_dir
    assert api.take_back(first) == ()
    assert os.listdir(where) == ["ranger"]
    assert [p.key for p in api.list_projects()] == ["ranger"]
    assert api.take_back(second) == ()
    assert os.listdir(where) == []


# --- the page check and the API ---------------------------------------------------------------

def test_from_the_page_a_terminal_whose_config_dir_differs_refuses(
        agents, work, terminal_record):
    env = dict(os.environ)
    env["MOXI_PROJECTS_CONFIG_HOME"] = os.path.join(str(work), "elsewhere")
    terminal_record(env)
    before = tree(work), stored()
    with pytest.raises(Refused) as caught:
        api.make_agent_project("scout", from_page=True)
    assert "projects' config folder" in caught.value.reason, caught.value.reason
    assert (tree(work), stored()) == before
    terminal_record()
    assert api.make_agent_project("scout", from_page=True).project.key == "scout"


def test_without_from_page_the_page_check_is_not_asked(agents, monkeypatch):
    def asked(modules=()):
        raise AssertionError("the page check was asked")

    monkeypatch.setattr(pagecheck, "line", asked)
    assert api.make_agent_project("scout").project.key == "scout"


def test_the_module_offers_interface_4_with_the_agent_calls():
    moxi.modules.reset()
    found = moxi.modules.load("projects", interface=4)
    assert found.ok, found.reason
    for name in ("agents_dir", "make_agent_project", "take_back"):
        assert getattr(found.api, name) is getattr(api, name)
