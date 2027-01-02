"""projects' page in a browser, through a real shell that starts projects' real page server:
the contract check; a shell whose PATH has no git, where a create names the lasting fix;
a terminal whose last run placed the store elsewhere than the shell does, after which the
Add panel shows the store line above its button and its add refuses with it; a
contribution that won't load, named under the panel's `Kind`, which an add goes ahead
without and whose warning the panel shows beside the success; an add with create in a real
git; an add whose answer is lost, after which the page reads its list again and says it
may have been added; the Edit panel, which changes the folder and the kind, refuses a
relative folder, and sends only what the user changed when a terminal has changed the
project since it was opened. Edit stays open with the note when a new folder is missing,
and a list read between the save and the next press keeps the opened project's `Edit`.
The tests also cover setting, adding, taking off and clearing the lead and associated
agents, and check the page at 360 px.

Rows are seeded with `moxi projects add` run with the shell's own environment, so the
store is the one the page server reads, under the shell's home, and every check reads it
back the same way. Those runs have no keyboard, so they record nothing; each shell is
given the core's record of a terminal with its own environment before the page writes,
as a person's own terminal run would leave it. git runs with a global config of the
test's own and no system config.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

from projects_page_kit import turns_asked

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The event projects' page and components read their routes again on.
CHANGED = "moxi-projects-changed"
#: The paths a create from the page goes through, for a real-git row put back by a change.
MINT_GLOBS = ("packages/projects/src/moxi_projects/acts.py",
              "packages/projects/src/moxi_projects/pagehandlers.py",
              "packages/projects/web/src/panel.ts",
              "packages/projects/web/src/page.ts",
              "packages/projects/tests/test_browser_page.py")

BROKEN = "INTERFACE = 1\nimport fake_module_that_is_not_there\n"
#: The step ui's line names to restart the page on a changed environment.
UI_STEP = ("log out and back in" if sys.platform in ("darwin", "win32")
           else "moxi ui stop")
#: The empty list's sentence once every facts component in a test shell has reported.
FULL_SENTENCE = ("A project is a folder with a short name. "
                 "Its sessions, cost, services and git hooks are then gathered under that name.")


def fake_site(base: Path, package: str, entry: str, source: str) -> Path:
    """A site holding one fake distribution whose `moxi.projects` entry `entry` is
    `package.projects_link`, with `source` as its text."""
    site = base / "site"
    (site / package).mkdir(parents=True)
    (site / package / "__init__.py").write_text("", encoding="utf-8")
    (site / package / "projects_link.py").write_text(source, encoding="utf-8")
    name = package.replace("_", "-")
    info = site / f"{package}-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 0.1.0\n",
                                   encoding="utf-8")
    (info / "entry_points.txt").write_text(
        f"[moxi.projects]\n{entry} = {package}.projects_link\n", encoding="utf-8")
    return site


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    """git with the test's own global config and no system config."""
    gitconfig = tmp_path_factory.mktemp("git") / "gitconfig"
    gitconfig.write_text("[user]\n\tname = sample-bot\n\temail = bot@example.invalid\n"
                         "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    return {"env": {"GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1"}}


def moxi(shell, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """`moxi ARGS` as the user would run it in a terminal with the shell's environment."""
    done = subprocess.run([sys.executable, "-m", "moxi", *args], env=shell.env,
                          cwd=shell.env["HOME"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)
    if check and done.returncode != 0:
        raise AssertionError(f"moxi {' '.join(args)} failed ({done.returncode}):\n"
                             f"{done.stdout}{done.stderr}")
    return done


def record_terminal(shell, **changes: str) -> None:
    """The core's record of a terminal whose environment is the shell's with `changes`,
    written where the shell's page server reads it. A module's shell keeps the anchor of
    the test that started it, so the record goes there and not to this test's anchor."""
    from moxi import paths, terminal

    terminal.write({**shell.env, **changes}, path=paths.terminal_record(shell.env))


def store_of(env: dict) -> str:
    """The store file `moxi projects` resolves with environment `env`."""
    return subprocess.run([sys.executable, "-c",
                           "from moxi_projects import store; print(store.path())"],
                          env=env, capture_output=True, text=True, check=True,
                          timeout=60).stdout.strip()


def root(shell, name: str) -> str:
    return str(Path(shell.env["HOME"]) / "work" / name)


def shown(shell, key: str) -> dict | None:
    done = moxi(shell, "projects", "show", key, "--json", check=False)
    return json.loads(done.stdout) if done.returncode == 0 else None


def add(shell, key: str, *args: str) -> str:
    """Adds project `key` with its root under the shell's home made, and returns the root."""
    where = root(shell, key)
    Path(where).mkdir(parents=True, exist_ok=True)
    moxi(shell, "projects", "add", key, "--root", where, *args)
    return where


@pytest.fixture(scope="module")
def seeded(ui_shell) -> dict[str, str]:
    """Two projects: `alpha`, with a lead and an associated agent, and `scout-home`, an
    agent's. Returns each key's root."""
    roots = {"alpha": add(ui_shell, "alpha", "--lead", "lead-a"),
             "scout-home": add(ui_shell, "scout-home", "--kind", "agent")}
    moxi(ui_shell, "projects", "agents", "add", "alpha", "helper")
    record_terminal(ui_shell)
    return roots


def open_panel(page):
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def row(panel, key: str):
    return panel.locator(f'moxi-ui-row[data-key="{key}"]')


def open_row(panel, key: str):
    """Opens `key`'s row with its chevron, and gives the row."""
    item = row(panel, key)
    item.get_by_role("button", name=f"Open {key}").click()
    expect(item).to_have_attribute("open", "")
    return item


def edit_panel(panel, key: str):
    """Opens `key`'s row unless it is open, presses `Edit` in its foot, and gives the Edit
    panel."""
    item = row(panel, key)
    if item.get_attribute("open") is None:
        open_row(panel, key)
    # Pressed from the keyboard: the installed modules' rows of the opened project come in
    # above the foot as each one reports, some after the list's read, and move `Edit` down
    # the page, so a pointer aimed at it before a late report lands on the row above.
    item.locator('[data-part="foot"] [data-action="edit"]').press("Enter")
    aside = panel.locator('moxi-projects-panel [data-part="panel"]')
    expect(aside).to_have_attribute("data-panel", "edit")
    return aside


def panel_closed(panel) -> None:
    expect(panel.locator("moxi-projects-panel")).to_have_count(0)


def close_after_missing_root_note(panel, aside, root: str) -> None:
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "done")
    expect(said).to_contain_text(f"the root {root} doesn't exist yet")
    aside.get_by_role("button", name="Close", exact=True).click()
    panel_closed(panel)


def root_row(item):
    """The opened project's `Folder` row's words."""
    return item.locator('[data-part="opened"] [data-label="Folder"] .ol')


def tilde(shell, path: str) -> str:
    """`path` as the page shows a folder under the shell's home."""
    return "~/" + Path(path).relative_to(shell.env["HOME"]).as_posix()


def add_panel(panel):
    """Presses `Add a project`, and gives the panel."""
    panel.get_by_role("button", name="Add a project").click()
    aside = panel.locator('moxi-projects-panel [data-part="panel"]')
    expect(aside).to_be_visible()
    return aside


def fill_root(aside, path: str) -> None:
    """Types `path` in the panel's folder field and waits for what is there to be read."""
    aside.get_by_label("Folder", exact=True).fill(path)
    expect(aside.get_by_role("button", name="Add project")).to_be_enabled()


def press_create(aside, press) -> None:
    """Ticks create, then presses Add once the questions that tick reads are drawn.

    Those fields sit under Name and move Add. A click while that read is still out
    lands where the button was and never submits."""
    aside.get_by_label("Create the folder and run git init").check()
    press(aside.get_by_role("button", name="Add project"))


def changed(page) -> None:
    """Sends the event after which every projects component reads again."""
    page.evaluate("name => document.dispatchEvent(new Event(name))", CHANGED)


def posts_to(page, path: str) -> list:
    seen: list = []
    page.on("request", lambda request: seen.append(request)
            if request.method == "POST" and request.url.endswith(f"/m/projects/{path}") else None)
    return seen


def reads_of(page, path: str) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda request: seen.append(request.url)
            if request.method == "GET" and f"/m/projects/{path}" in request.url else None)
    return seen


# --- the contract, the store and the git -----------------------------------------------------

def test_the_page_keeps_the_contract(seeded, ui_page, ui_component_check):
    # With services, sessions, launcher, loadout and turns installed, the page places each
    # one's `project-facts` component, which reads that module's routes; of turns, only its
    # component's own script, route and topic.
    check = ui_component_check(ui_page, "projects", "page", keep=True, tokens=("text",),
                               allow=("services", "sessions", "launcher", "loadout", "turns", "usage",
                               "comms", "repo"))
    assert not turns_asked(check.requests), turns_asked(check.requests)
    assert check.element == "moxi-projects-page"
    for route in ("projects", "kinds"):
        assert any(url.endswith(f"/m/projects/api/{route}") for url in check.requests), check.requests
    for key in seeded:
        expect(check.locator.locator(f'moxi-ui-row[data-key="{key}"]')).to_have_count(1)
    # The add is the panel's, opened by `Add a project`; no add form is placed.
    expect(check.locator.locator("moxi-projects-add")).to_have_count(0)


def test_a_terminal_whose_store_is_elsewhere_refuses_the_add_with_the_store_line(
        ui_shells, ui_shell_options, ui_contexts, tmp_path_factory, ui_press):
    shell = ui_shells(**ui_shell_options)
    moved = str(tmp_path_factory.mktemp("terminal-data"))
    record_terminal(shell, MOXI_PROJECTS_DATA_HOME=moved)
    here = store_of(shell.env)
    there = store_of({**shell.env, "MOXI_PROJECTS_DATA_HOME": moved})
    assert here != there
    page = ui_contexts(shell).pages[0]
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    line = f"the projects store here is {here}, but the last run in a terminal used {there}"
    # The list still reads: the shell's store, which has no rows.
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "empty")
    # The empty sentence is whole once the facts components have reported.
    expect(panel.locator('[data-part="empty"]')).to_have_attribute("detail", FULL_SENTENCE)

    aside = add_panel(panel)
    # The panel says above its button that a change would be refused, and why.
    expect(aside.locator('[data-line="note"]')).to_contain_text(line)
    where_to = root(shell, "pagerow")
    fill_root(aside, where_to)
    expect(aside.get_by_label("Name", exact=True)).to_have_value("pagerow")
    # Once the questions an installed module puts are drawn, which move the button.
    ui_press(aside.get_by_role("button", name="Add project"))
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "refused")
    expect(said).to_contain_text(line)
    expect(said).to_contain_text(f"Set MOXI_PROJECTS_DATA_HOME to {moved}")
    expect(said).to_contain_text(UI_STEP)
    # Neither store was made, and the panel keeps what was typed.
    assert not os.path.exists(here) and not os.path.exists(there)
    expect(aside.get_by_label("Folder", exact=True)).to_have_value(where_to)


@pytest.mark.usefixtures("needs_symlinks")
def test_a_shell_with_no_git_refuses_a_create_with_the_lasting_fix(
        ui_shells, ui_shell_options, ui_contexts, tmp_path_factory, ui_press):
    tools = tmp_path_factory.mktemp("no-git-bin")
    for name in ("sh", "env", "uname", "cat"):
        found = shutil.which(name)
        if found is not None:
            (tools / name).symlink_to(found)
    shell = ui_shells(**{**ui_shell_options,
                         "env": {**ui_shell_options["env"], "PATH": str(tools)}})
    assert shutil.which("git", path=shell.env["PATH"]) is None
    record_terminal(shell)
    page = ui_contexts(shell).pages[0]
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "empty")

    aside = add_panel(panel)
    where_to = str(Path(shell.env["HOME"]) / "work" / "nogit")
    fill_root(aside, where_to)
    expect(aside.locator('[data-line="folder"]')).to_have_text("No folder there yet.")
    press_create(aside, ui_press)
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "refused")
    expect(said).to_contain_text("moxi ui stop")
    expect(said).to_contain_text(f"moxi projects add nogit --root {where_to} --create")
    assert not os.path.lexists(where_to)
    assert shown(shell, "nogit") is None


# --- the list ---------------------------------------------------------------------------------

def test_a_contribution_that_wont_load_is_named_and_an_add_goes_ahead_with_its_warning(
        ui_shells, ui_contexts, tmp_path_factory, ui_press):
    site = fake_site(tmp_path_factory.mktemp("broken"), "fake_broken", "broken", BROKEN)
    shell = ui_shells(site=[str(site)])
    record_terminal(shell)
    page = ui_contexts(shell).pages[0]
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "empty")
    aside = add_panel(panel)
    # The broken contribution is one dim line under `Kind`, behind `More`.
    aside.get_by_role("button", name=re.compile(r"More")).click()
    expect(aside.locator('[data-line="broken"]')).to_contain_text("broken:")
    where = root(shell, "skipping")
    Path(where).mkdir(parents=True)
    fill_root(aside, where)
    ui_press(aside.get_by_role("button", name="Add project"))
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "done")
    expect(said).to_contain_text("Added skipping at ~/work/skipping.")
    expect(said).to_contain_text("Warning: skipped broken, which won't load")
    expect(said).to_contain_text("defaults and checks were not applied")
    expect(said).to_contain_text("moxi uninstall broken")
    assert shown(shell, "skipping")["root"] == where


# --- add ----------------------------------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.touches(*MINT_GLOBS)
@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_an_add_with_create_makes_a_git_repository_that_the_list_then_shows(
        seeded, ui_shell, ui_page, ui_press):
    panel = open_panel(ui_page)
    aside = add_panel(panel)
    where = root(ui_shell, "minted")
    fill_root(aside, where)
    press_create(aside, ui_press)
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "done", timeout=30_000)
    expect(said).to_contain_text(f"Added minted at {tilde(ui_shell, where)}.")
    done = subprocess.run(["git", "-C", where, "rev-parse", "--is-inside-work-tree"],
                          env=ui_shell.env, capture_output=True, text=True, check=False)
    assert done.stdout.strip() == "true", done
    assert shown(ui_shell, "minted")["root"] == where
    # The panel sent CHANGED, and the page read its list again.
    expect(row(panel, "minted")).to_have_count(1)


def test_a_lost_add_answer_reads_the_list_again_and_says_it_may_have_been_added(
        seeded, ui_shell, ui_page, ui_press):
    panel = open_panel(ui_page)
    reads = reads_of(ui_page, "api/projects")

    def lost(route) -> None:
        route.fetch()               # the add is made, and its answer never arrives
        route.fulfill(status=504, json={"error": "timeout"})

    ui_page.route("**/m/projects/api/add", lost)
    aside = add_panel(panel)
    where = root(ui_shell, "lost-made")
    Path(where).mkdir(parents=True)
    fill_root(aside, where)
    ui_press(aside.get_by_role("button", name="Add project"))
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "unknown")
    expect(said).to_have_text("It may have been added.")
    ui_page.unroute("**/m/projects/api/add")
    # The page read its list again, which now holds it.
    expect(row(panel, "lost-made")).to_have_count(1)
    assert len(reads) >= 1, reads
    made = shown(ui_shell, "lost-made")
    assert made is not None and made["root"] == where, made


# --- edit ---------------------------------------------------------------------------------------

def test_the_edit_panel_changes_the_root_and_kind_and_refuses_a_relative_root(
        seeded, ui_shell, ui_page, ui_press):
    add(ui_shell, "editable")
    panel = open_panel(ui_page)
    aside = edit_panel(panel, "editable")
    save = aside.get_by_role("button", name="Save")
    expect(save).to_be_disabled()
    moved = root(ui_shell, "moved-away")
    aside.get_by_label("Folder", exact=True).fill(moved)
    aside.get_by_label("Kind", exact=True).select_option("agent")
    # Pressed once the panel's reads are in: its packages list comes in above `Save` and
    # moves it down the panel, so a pointer aimed at it before then lands where it was.
    ui_press(save)
    close_after_missing_root_note(panel, aside, moved)
    # The new folder doesn't exist yet, so the Folder row says so rather than the kind.
    item = row(panel, "editable")
    expect(root_row(item)).to_contain_text(f"{tilde(ui_shell, moved)} doesn't exist")
    after = shown(ui_shell, "editable")
    assert (after["root"], after["kind"]) == (moved, "agent"), after

    aside = edit_panel(panel, "editable")
    aside.get_by_label("Folder", exact=True).fill("work/relative")
    ui_press(aside.get_by_role("button", name="Save"))
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "refused")
    expect(said).to_contain_text("fix:")
    expect(aside.get_by_label("Folder", exact=True)).to_have_value("work/relative")
    assert shown(ui_shell, "editable")["root"] == moved


def test_a_list_read_between_the_save_and_the_press_keeps_the_edit_button(
        seeded, ui_shell, ui_page, ui_press):
    add(ui_shell, "read-again")
    panel = open_panel(ui_page)
    aside = edit_panel(panel, "read-again")
    moved = root(ui_shell, "read-again-away")
    aside.get_by_label("Folder", exact=True).fill(moved)
    ui_press(aside.get_by_role("button", name="Save"))
    close_after_missing_root_note(panel, aside, moved)
    item = row(panel, "read-again")
    expect(root_row(item)).to_contain_text(f"{tilde(ui_shell, moved)} doesn't exist")
    edit = item.locator('[data-part="foot"] [data-action="edit"]')
    edit.evaluate("button => { button.heldAcross = true; }")

    # The list is read and drawn again: the row and its `Edit` are the same elements, so a
    # press on them still reaches the page.
    with ui_page.expect_response(lambda answer: answer.url.endswith("/m/projects/api/projects")):
        changed(ui_page)
    panel.evaluate("page => page.updateComplete")
    assert edit.evaluate("button => button.heldAcross === true")
    expect(item).to_have_attribute("open", "")
    aside = edit_panel(panel, "read-again")
    expect(aside.get_by_label("Folder", exact=True)).to_have_value(tilde(ui_shell, moved))


def test_an_edit_after_a_terminal_change_sends_only_what_the_user_changed(
        seeded, ui_shell, ui_page, ui_press):
    first = add(ui_shell, "edited")
    second = root(ui_shell, "edited-moved")
    Path(second).mkdir(parents=True)
    panel = open_panel(ui_page)
    sets = posts_to(ui_page, "api/set")
    aside = edit_panel(panel, "edited")
    item = row(panel, "edited")
    save = aside.get_by_role("button", name="Save")
    field = aside.get_by_label("Folder", exact=True)
    stale = aside.locator('[data-line="stale"]')
    expect(field).to_have_value(tilde(ui_shell, first))

    # A terminal moves the folder while the panel is open, and the page reads again on the
    # changed event. Nothing was typed, so the panel starts again from what is stored, with
    # nothing to save.
    moxi(ui_shell, "projects", "set", "edited", "--root", second)
    changed(ui_page)
    expect(root_row(item)).to_have_text(f"{tilde(ui_shell, second)} · a code project")
    expect(field).to_have_value(tilde(ui_shell, second))
    expect(save).to_be_disabled()
    expect(stale).to_have_count(0)

    # Only the kind is changed, so only the kind is sent, and the terminal's folder stands.
    aside.get_by_label("Kind", exact=True).select_option("agent")
    ui_press(save)
    panel_closed(panel)
    expect(root_row(item)).to_have_text(f"{tilde(ui_shell, second)} · an agent's home")
    assert [json.loads(request.post_data) for request in sets] == [
        {"key": "edited", "kind": "agent"}]
    after = shown(ui_shell, "edited")
    assert (after["root"], after["kind"]) == (second, "agent"), after

    # Typed in, the panel keeps his folder when the terminal changes the kind, and says
    # the project has changed; the save sends the folder alone.
    third = root(ui_shell, "edited-typed")
    aside = edit_panel(panel, "edited")
    field = aside.get_by_label("Folder", exact=True)
    field.fill(third)
    moxi(ui_shell, "projects", "set", "edited", "--kind", "project")
    changed(ui_page)
    expect(root_row(item)).to_contain_text("a code project")
    expect(aside.locator('[data-line="stale"]')).to_have_text("This project has changed since you opened it.")
    expect(field).to_have_value(third)
    ui_press(aside.get_by_role("button", name="Save"))
    close_after_missing_root_note(panel, aside, third)
    expect(root_row(item)).to_contain_text(tilde(ui_shell, third))
    assert json.loads(sets[-1].post_data) == {"key": "edited", "root": third}
    after = shown(ui_shell, "edited")
    assert (after["root"], after["kind"]) == (third, "project"), after


# --- lead and agents ----------------------------------------------------------------------------

def test_the_lead_and_the_agents_are_set_added_taken_off_and_cleared(seeded, ui_shell, ui_page,
                                                                   ui_press):
    add(ui_shell, "crewed")
    panel = open_panel(ui_page)
    item = row(panel, "crewed")
    agents_row = item.locator('[data-part="opened"] [data-label="Agents"] .ol')
    aside = edit_panel(panel, "crewed")
    expect(aside.get_by_label("Lead", exact=True)).to_have_value("")
    expect(aside.locator("[data-agent]")).to_have_count(0)

    aside.get_by_label("Add an agent by name").fill("deckhand")
    sets = posts_to(ui_page, "api/set")
    save = aside.get_by_role("button", name="Save")
    preview_url = re.compile(r"/m/projects/api/questions\?.*&lead=captain(?:&|$)")
    held = []
    # Keep the real preview in flight for the first press, even if the server is fast.
    ui_page.route(preview_url, lambda route: held.append(route), times=1)
    with ui_page.expect_request(preview_url):
        aside.get_by_label("Lead", exact=True).fill("captain")
        save.click()
    pending = held[0]
    preview = pending.fetch()
    assert preview.ok, preview.status
    questions = preview.json()["questions"]
    pending.fulfill(response=preview)
    if questions:
        expect(aside.get_by_label(questions[0]["text"], exact=True)).to_be_focused()
        for question in questions:
            expect(aside.get_by_label(question["text"], exact=True)).to_have_value(question["suggested"])
        assert sets == []
        ui_press(save)
        expect(aside.locator('[data-line="said"]')).to_have_attribute("data-outcome", "done")
        aside.get_by_role("button", name="Close", exact=True).click()
    panel_closed(panel)
    assert len(sets) == 1
    sent = sets[0].post_data_json
    assert sent.get("answers", []) == [f"{q['module']}.{q['key']}={q['suggested']}" for q in questions]
    expect(agents_row).to_contain_text("captain leads")
    expect(agents_row).to_contain_text("deckhand also works here")

    # The lead can't also be one who works there: the verb's refusal, with its fix.
    aside = edit_panel(panel, "crewed")
    expect(aside.locator('[data-agent="deckhand"]')).to_have_count(1)
    agent = aside.get_by_label("Add an agent by name")
    agent.fill("captain")
    agent.press("Enter")
    ui_press(aside.get_by_role("button", name="Save"))
    said = aside.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-outcome", "refused")
    expect(said).to_contain_text("fix:")
    expect(said).not_to_contain_text("Saved")
    assert shown(ui_shell, "crewed")["associated"] == ["deckhand"]

    aside.get_by_role("button", name="Take off captain").click()
    aside.get_by_role("button", name="Take off deckhand").click()
    aside.get_by_label("Lead", exact=True).fill("")
    ui_press(aside.get_by_role("button", name="Save"))
    panel_closed(panel)
    expect(agents_row).to_have_text("no lead")
    after = shown(ui_shell, "crewed")
    assert (after["lead"], after["associated"]) == (None, []), after


# --- width --------------------------------------------------------------------------------------

def test_the_page_fits_a_phone(seeded, ui_shell, ui_page, ui_width_check):
    long_root = add(ui_shell, "a-project-with-a-rather-long-key-for-a-narrow-screen")
    assert len(long_root) > 60
    ui_width_check(ui_page, module="projects")
    panel = ui_page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    # A project opened, then one with a lead and an agent, and its Edit panel.
    for key in ("a-project-with-a-rather-long-key-for-a-narrow-screen", "alpha"):
        open_row(panel, key)
        ui_width_check(ui_page)
    row(panel, "alpha").locator('[data-part="foot"] [data-action="edit"]').click()
    expect(panel.locator('moxi-projects-panel [data-part="panel"]')).to_be_visible()
    ui_width_check(ui_page)


# --- name cell and pin --------------------------------------------------------------------------

def _name_box(item) -> tuple[list[dict[str, float]], float, float]:
    """The name's client rects relative to the row, the row's height, and the cell's inner
    width."""
    rects, height, inner = item.evaluate("""row => {
      const cell = row.querySelector('.c-project');
      const name = row.querySelector('[data-line="name"]');
      const range = document.createRange();
      range.selectNodeContents(name);
      const rowBox = row.getBoundingClientRect();
      const cellStyle = getComputedStyle(cell);
      const inner = cell.getBoundingClientRect().width
        - parseFloat(cellStyle.paddingLeft) - parseFloat(cellStyle.paddingRight);
      const rects = Array.from(range.getClientRects(), ({top, left, right, bottom}) => ({
        top: Math.round((top - rowBox.top) * 10) / 10,
        left: Math.round((left - rowBox.left) * 10) / 10,
        right: Math.round((right - rowBox.left) * 10) / 10,
        bottom: Math.round((bottom - rowBox.top) * 10) / 10,
      }));
      return [rects, Math.round(rowBox.height * 10) / 10, Math.round(inner * 10) / 10];
    }""")
    return rects, height, inner


@pytest.mark.parametrize("width", [1280, 390])
def test_the_name_uses_the_columns_width_and_stays_put_when_pin_shows(
        small_shell, ui_contexts, width):
    medium = "reviewer-home"
    wide_phone = "a-project-name-using-the-cell"
    long_key = "long-project-name-that-wraps-cleanly-across-narrow-widths"
    for key in (medium, wide_phone, long_key):
        if shown(small_shell, key) is None:
            add(small_shell, key)
    page = ui_contexts(small_shell, viewport={"width": width, "height": 900}).pages[0]
    panel = open_panel(page)
    single_line = medium if width == 1280 else wide_phone
    for key in (single_line, long_key):
        item = row(panel, key)
        pin = item.get_by_role("button", name=f"Pin {key}", exact=True)
        expect(pin).to_be_attached()
        page.mouse.move(1, 1)
        expect(pin).to_have_css("opacity", "0")
        idle_rects, idle_height, cell_inner = _name_box(item)
        idle_lines = sorted({r["top"] for r in idle_rects})
        if key == single_line:
            assert len(idle_lines) == 1, (key, width, idle_rects, cell_inner)
        else:
            # The wrapped name spans most of the cell's inner width rather than stopping
            # short to reserve room for the hidden Pin.
            span = max(r["right"] for r in idle_rects) - min(r["left"] for r in idle_rects)
            assert span > cell_inner - 50, (key, width, span, cell_inner, idle_lines)
        # Showing Pin by hover keeps the row's height and the name's place unchanged.
        item.locator('[data-line="name"]').hover()
        expect(pin).to_have_css("opacity", "1")
        assert _name_box(item) == (idle_rects, idle_height, cell_inner)
        # Showing Pin by keyboard focus keeps them unchanged too.
        page.mouse.move(1, 1)
        expect(pin).to_have_css("opacity", "0")
        pin.focus()
        expect(pin).to_be_focused()
        expect(pin).to_have_css("opacity", "1")
        assert _name_box(item) == (idle_rects, idle_height, cell_inner)


@pytest.mark.parametrize("width", [1280, 390])
def test_on_a_touch_screen_pin_shows_without_hover_and_keeps_the_name_in_place(
        small_shell, ui_contexts, width):
    medium = "reviewer-home"
    long_key = "long-project-name-that-wraps-cleanly-across-narrow-widths"
    for key in (medium, long_key):
        if shown(small_shell, key) is None:
            add(small_shell, key)
    page = ui_contexts(small_shell, has_touch=True, viewport={"width": width, "height": 900}).pages[0]
    panel = open_panel(page)
    assert page.evaluate('matchMedia("(hover: none)").matches')
    for key in ("atlas-api", medium, long_key):
        item = row(panel, key)
        pin = item.get_by_role("button", name=f"Pin {key}", exact=True)
        expect(pin).to_have_css("opacity", "1")
        before = _name_box(item)
        # Without hover Pin is always shown, clears the name, and stays inside its cell.
        pin_box = pin.bounding_box()
        cell_box = item.locator(".c-project").bounding_box()
        row_box = item.bounding_box()
        assert pin_box is not None and cell_box is not None and row_box is not None
        max_name_right = max(row_box["x"] + r["right"] for r in before[0])
        assert pin_box["x"] >= max_name_right + 3, (key, width, pin_box, max_name_right)
        assert pin_box["y"] >= cell_box["y"] - 1
        assert pin_box["y"] + pin_box["height"] <= cell_box["y"] + cell_box["height"] + 1
        pin.focus()
        expect(pin).to_be_focused()
        assert _name_box(item) == before
