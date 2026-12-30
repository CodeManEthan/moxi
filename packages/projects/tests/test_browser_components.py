"""projects' three components and its page in a browser, through a real shell that starts
projects' real page server: the contract check on all four (the page opening its add
in its panel; the page in full is test_browser_page.py's); the picker listing every
project with its root, or only those of a kind, and sending its host a bubbling, composed
`moxi-change` whose detail is the key and nothing else; the card for a key and for a key
that names no project; and the add form hiding "create" for a kind whose mint is
`refuse`, saying what a folder that exists is called and when its name can't be used or is
taken, then making a new folder with its Git repo, which a placed picker then lists, and
showing a refused add's fix; and the add form on a
shell whose site holds a contribution that won't load, which adds the row and shows the
warning beside the success.

Rows are seeded with `moxi projects add` run with the shell's own environment, so the
store is the one the page server reads, under the shell's home. Those runs have no
keyboard, so they record nothing; each shell is given the core's record of a terminal
with its own environment before the page writes. A fake module on the
shell's site contributes the kind `shelf`, whose mint is `refuse`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit
from projects_page_kit import turns_asked

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' components are checked in a browser on "
                                        "Linux; the Windows and macOS runs are owed")]

#: The event the picker sends its host on a choice.
PICKED = "moxi-change"
#: The event projects' components read their routes again on.
CHANGED = "moxi-projects-changed"

SHELF = textwrap.dedent('''\
    INTERFACE = 2
    KINDS = {"shelf": ("a place made somewhere else, never by create", lambda fields: None,
                       "refuse")}
''')

BROKEN = "INTERFACE = 1\nimport fake_module_that_is_not_there\n"

# Each placed picker records every event it sends to the document, so a test reads
# what a host would have got.
_LISTEN = """(name) => {
  window.__picked = [];
  document.addEventListener(name, (event) => {
    window.__picked.push({detail: event.detail, bubbles: event.bubbles,
                          composed: event.composed, from: event.target.localName});
  });
}"""


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    """A site holding a fake module that contributes the `refuse` kind `shelf`, and a
    `gh` signed in nowhere first on the shell's PATH, for the add form's account read."""
    site = tmp_path_factory.mktemp("site")
    (site / "fake_shelves").mkdir()
    (site / "fake_shelves" / "__init__.py").write_text("", encoding="utf-8")
    (site / "fake_shelves" / "projects_link.py").write_text(SHELF, encoding="utf-8")
    info = site / "fake_shelves-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: fake-shelves\nVersion: 0.1.0\n",
                                   encoding="utf-8")
    (info / "entry_points.txt").write_text(
        "[moxi.projects]\nshelves = fake_shelves.projects_link\n", encoding="utf-8")
    return {"site": [str(site)],
            "env": {"PATH": os.pathsep.join([str(kit.signed_out_gh(site / "gh-bin")),
                                             os.environ.get("PATH", "")])}}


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


def moxi(shell, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """`moxi ARGS` as the user would run it in a terminal with the shell's environment."""
    done = subprocess.run([sys.executable, "-m", "moxi", *args], env=shell.env,
                          cwd=shell.env["HOME"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)
    if check and done.returncode != 0:
        raise AssertionError(f"moxi {' '.join(args)} failed ({done.returncode}):\n"
                             f"{done.stdout}{done.stderr}")
    return done


def record_terminal(shell) -> None:
    """The core's record of a terminal whose environment is the shell's, written where the
    shell's page server reads it (a module's shell keeps the anchor of the test that
    started it)."""
    from moxi import paths, terminal

    terminal.write(shell.env, path=paths.terminal_record(shell.env))


def root(shell, name: str) -> str:
    return str(Path(shell.env["HOME"]) / "work" / name)


@pytest.fixture(scope="module")
def seeded(ui_shell) -> dict[str, str]:
    """Two projects, each with a root under the shell's home: `alpha`, a project with a
    lead and an associated agent, and `scout-home`, an agent's. Returns each key's root."""
    roots = {"alpha": root(ui_shell, "alpha"), "scout-home": root(ui_shell, "scout")}
    moxi(ui_shell, "projects", "add", "alpha", "--root", roots["alpha"], "--lead", "lead-a")
    moxi(ui_shell, "projects", "agents", "add", "alpha", "helper")
    moxi(ui_shell, "projects", "add", "scout-home", "--root", roots["scout-home"],
         "--kind", "agent")
    record_terminal(ui_shell)
    return roots


def shown(shell, key: str) -> dict | None:
    done = moxi(shell, "projects", "show", key, "--json", check=False)
    return json.loads(done.stdout) if done.returncode == 0 else None


# --- the contract --------------------------------------------------------------------------

def test_the_page_keeps_the_contract_and_opens_its_add_in_the_panel(seeded, ui_page,
                                                                    ui_component_check):
    # With services, sessions, launcher, loadout and turns installed, the page places each
    # one's `project-facts` component, which reads that module's routes; of turns, only its
    # component's own script, route and topic.
    check = ui_component_check(ui_page, "projects", "page", keep=True, tokens=("text",),
                               allow=("services", "sessions", "launcher", "loadout", "turns", "usage",
                               "comms", "repo"))
    assert not turns_asked(check.requests), turns_asked(check.requests)
    assert check.element == "moxi-projects-page"
    # The page draws its own header in the kit's frame.
    expect(check.locator.locator("h1.moxi-title")).to_have_text("Projects")
    expect(check.locator.locator('moxi-ui-row[data-key="alpha"]')).to_have_count(1)
    # No add form is placed on it: `Add a project` opens the panel.
    expect(check.locator.locator("moxi-projects-add")).to_have_count(0)
    check.locator.get_by_role("button", name="Add a project").click()
    expect(check.locator.locator('moxi-projects-panel [data-part="panel"]')).to_be_visible()


@pytest.mark.parametrize(("name", "attrs", "route", "allow"), [
    ("home-projects", {}, "/m/projects/api/projects", ("launcher",)),
    ("picker", {}, "/m/projects/api/projects", ()),
    ("picker", {"kind": "agent"}, "/m/projects/api/projects?kind=agent", ()),
    ("card", {"key": "alpha"}, "/m/projects/api/project?key=alpha", ()),
    ("add", {}, "/m/projects/api/kinds", ()),
])
def test_each_component_keeps_the_contract(seeded, ui_page, ui_component_check, name, attrs,
                                           route, allow):
    check = ui_component_check(ui_page, "projects", name, attrs, allow=allow)
    assert check.element == f"moxi-projects-{name}"
    assert any(url.endswith(route) for url in check.requests), check.requests


# --- the picker ----------------------------------------------------------------------------

def test_the_picker_shows_each_key_and_root_and_sends_the_key_only(seeded, ui_page,
                                                                     ui_component_check):
    ui_page.evaluate(_LISTEN, PICKED)
    picker = ui_component_check(ui_page, "projects", "picker", keep=True).locator
    for key, where in seeded.items():
        choice = picker.locator(f'button.choice[data-key="{key}"]')
        expect(choice).to_contain_text(key)
        expect(choice.locator("code")).to_have_text(where)
    choice = picker.get_by_role("button", name="alpha")
    choice.click()
    expect(choice).to_have_attribute("aria-pressed", "true")
    picked = ui_page.evaluate("() => window.__picked")
    assert picked == [{"detail": {"key": "alpha"}, "bubbles": True, "composed": True,
                       "from": "moxi-projects-picker"}]


def test_the_picker_by_kind_lists_only_that_kind(seeded, ui_page, ui_component_check):
    ui_page.evaluate(_LISTEN, PICKED)
    picker = ui_component_check(ui_page, "projects", "picker", {"kind": "agent"},
                                keep=True).locator
    choices = picker.locator("button.choice")
    expect(choices).to_have_count(1)
    expect(choices).to_have_attribute("data-key", "scout-home")
    choices.click()
    assert ui_page.evaluate("() => window.__picked.map((event) => event.detail)") == [
        {"key": "scout-home"}]


def test_a_picker_for_a_kind_no_project_has_says_so(seeded, ui_page, ui_component_check):
    picker = ui_component_check(ui_page, "projects", "picker", {"kind": "topic"},
                                keep=True).locator
    expect(picker.locator(".picker")).to_have_attribute("data-state", "empty")
    expect(picker.locator('[data-line="empty"]')).to_have_text("No project has the kind topic.")


# --- the card ------------------------------------------------------------------------------

def test_the_card_shows_a_project(seeded, ui_page, ui_component_check):
    card = ui_component_check(ui_page, "projects", "card", {"key": "ALPHA"}, keep=True).locator
    expect(card.locator(".card")).to_have_attribute("data-state", "up")
    expect(card.locator("h3")).to_have_text("alpha")
    expect(card.locator('[data-field="kind"]')).to_have_text("project")
    expect(card.locator('[data-field="root"]')).to_have_text(seeded["alpha"])
    expect(card.locator('[data-field="lead"]')).to_have_text("lead-a")
    expect(card.locator('[data-field="agents"]')).to_have_text("helper")


def test_the_card_for_a_missing_key_shows_the_refusal(seeded, ui_page, ui_component_check):
    card = ui_component_check(ui_page, "projects", "card", {"key": "nosuch"}, keep=True).locator
    expect(card.locator(".card")).to_have_attribute("data-state", "refused")
    expect(card.locator("h3")).to_have_text("nosuch")
    expect(card.locator('[data-line="refused"]')).to_contain_text("nosuch")
    expect(card.locator("dl")).to_have_count(0)


# --- the add form --------------------------------------------------------------------------

def test_the_add_form_hides_create_for_a_refuse_kind(seeded, ui_page, ui_component_check):
    add = ui_component_check(ui_page, "projects", "add", {"kind": "shelf"}, keep=True).locator
    expect(add.locator("form")).to_have_attribute("data-state", "up")
    # Contributed kind (`shelf`) shows the empty-folder hint; built-in `project` does not.
    expect(add.locator('[data-line="folder-hint"]')).to_have_text(
        "Leave it empty when the kind's module gives one.")
    add.get_by_role("button", name=re.compile(r"More settings")).click()
    kind = add.get_by_role("combobox", name=re.compile(r"^Kind"))
    expect(kind).to_have_value("shelf")
    expect(add.locator('[data-part="create"]')).to_have_count(0)
    kind.select_option("project")
    expect(add.locator('[data-line="folder-hint"]')).to_have_count(0)
    expect(add.locator('[data-part="create"]')).to_be_visible()
    expect(add.get_by_role("radio", name=re.compile(r"A new folder"))).to_be_visible()
    kind.select_option("shelf")
    expect(add.locator('[data-part="create"]')).to_have_count(0)
    expect(add.locator('[data-line="folder-hint"]')).to_have_text(
        "Leave it empty when the kind's module gives one.")


def _existing(add):
    add.get_by_role("radio", name=re.compile(r"One I already have")).check()
    return add.get_by_label("Its folder", exact=True)


def _press_past_questions(add) -> None:
    """Waits for the questions to show, then submits their answers."""
    expect(add.locator("[data-question]").first).to_be_visible()
    add.get_by_role("button", name="Add project").click()


def _fill_new(add, parent: str, name: str) -> None:
    """Fills a new folder's parent and name, and clears the lead they fill, so no lead's
    questions stand before the add."""
    add.get_by_label("Where it goes", exact=True).fill(parent)
    add.get_by_label("Name", exact=True).fill(name)
    lead = add.get_by_label("Lead agent", exact=True)
    expect(lead).to_have_value(f"{name}-lead")
    lead.fill("")


def test_the_add_form_takes_the_name_of_a_root_that_exists(seeded, ui_shell, ui_page,
                                                             ui_component_check):
    add = ui_component_check(ui_page, "projects", "add", keep=True).locator
    expect(add.locator("form")).to_have_attribute("data-state", "up")
    expect(add.get_by_role("radio", name=re.compile(r"A new folder"))).to_be_checked()
    dir_field = _existing(add)
    expect(add.get_by_label("Name", exact=True)).to_have_count(0)
    dir_field.fill(root(ui_shell, "recipe-box") + "/")
    expect(add.locator('[data-line="name"]')).to_have_text("Moxi will call it recipe-box.")
    # A folder whose name Moxi can't use opens More settings, which asks for one.
    dir_field.fill(root(ui_shell, "My Project"))
    expect(add.locator('[data-part="more"]')).to_be_visible()
    expect(add.locator('[data-line="other-name"]')).to_have_text(
        "Moxi can't use My Project as a name. Type one here.")
    expect(add.locator('[data-line="name"]')).to_have_count(0)
    add.get_by_label("A different name in Moxi (optional)").fill("my-project")
    expect(add.locator('[data-line="other-name"]')).to_have_count(0)
    add.get_by_label("A different name in Moxi (optional)").fill("")
    # A folder whose name is already taken says so, under the folder that gave it.
    dir_field.fill(seeded["alpha"])
    expect(add.locator('[data-line="name"]')).to_have_text("That name is taken.")
    add.get_by_label("A different name in Moxi (optional)").fill("ALPHA")
    expect(add.locator('[data-line="other-name"]')).to_have_text("That name is taken.")
    add.get_by_label("A different name in Moxi (optional)").fill("alpha-2")
    expect(add.locator('[data-line="other-name"]')).to_have_count(0)
    expect(add.locator('[data-line="name"]')).to_have_count(0)


def test_the_add_form_makes_a_row_that_a_placed_picker_then_lists(seeded, ui_shell, ui_page,
                                                                   ui_component_check):
    picker = ui_component_check(ui_page, "projects", "picker", keep=True).locator
    expect(picker.locator(".picker")).to_have_attribute("data-state", "up")
    expect(picker.locator('button.choice[data-key="fresh"]')).to_have_count(0)
    add = ui_component_check(ui_page, "projects", "add", keep=True).locator
    where = root(ui_shell, "fresh")
    _fill_new(add, str(Path(where).parent), "fresh")
    expect(add.locator('[data-line="makes"]')).to_have_text(f"Makes {where}, with a Git repo in it.")
    _press_past_questions(add)
    said = add.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-tone", "ok")
    expect(said).to_contain_text(f"Added fresh at {where}.")
    expect(add.get_by_label("Name", exact=True)).to_have_value("")
    row = shown(ui_shell, "fresh")
    assert row is not None and row["root"] == where and row["kind"] == "project", row
    assert (Path(where) / ".git").exists()
    # The add sent CHANGED, so the picker read its list again.
    expect(picker.locator('button.choice[data-key="fresh"]')).to_have_count(1)


def test_a_refused_add_shows_the_reason_and_fix_and_makes_nothing(seeded, ui_shell, ui_page,
                                                                    ui_component_check):
    add = ui_component_check(ui_page, "projects", "add", keep=True).locator
    _existing(add).fill("work/relative")
    expect(add.locator('[data-line="name"]')).to_have_text("Moxi will call it relative.")
    add.get_by_role("button", name="Add project").click()
    said = add.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-tone", "error")
    expect(said).to_contain_text("fix:")
    assert shown(ui_shell, "relative") is None


def test_the_add_form_past_a_contribution_that_wont_load_adds_with_its_warning(
        ui_shells, ui_contexts, ui_component_check, tmp_path_factory):
    site = fake_site(tmp_path_factory.mktemp("broken"), "fake_broken", "broken", BROKEN)
    shell = ui_shells(site=[str(site)])
    record_terminal(shell)
    page = ui_contexts(shell).pages[0]
    add = ui_component_check(page, "projects", "add", keep=True).locator
    expect(add.locator('[data-line="broken"]')).to_contain_text("broken:")
    where = root(shell, "skipping")
    _fill_new(add, str(Path(where).parent), "skipping")
    _press_past_questions(add)
    said = add.locator('[data-line="said"]')
    expect(said).to_have_attribute("data-tone", "ok")
    expect(said).to_contain_text(f"Added skipping at {where}.")
    warning = add.locator('[data-line="warning"]')
    expect(warning).to_be_visible()
    expect(warning).to_contain_text("Warning: skipped broken, which won't load")
    expect(warning).to_contain_text("defaults and checks were not applied")
    expect(warning).to_contain_text("moxi uninstall broken")
    assert shown(shell, "skipping")["root"] == where
