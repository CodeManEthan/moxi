"""The Agents row and All agents on Home's desk in a browser, through a real shell that
starts the launcher's real page server.

No installed module declares Home's tools section yet, so the shell holds `peer`, a module
of the tests' own, with a stand-in tools component added, which turns Home's desk on. The
shell's launch log, presets and projects are seeded: a running name only the log knows, a
seat that a project preset and a second seat also start, a seat whose folder is gone, a
project preset whose folder is gone and names the log knows from ended launches. The row shows the running agent first, then the last started, as many
as fit beside `All N agents` and New agent; a name in a seat and a project preset is one row
in All agents, which says where its settings come from. A row with its folder gone offers
Edit on a seat and no act otherwise, and Start on a name that is no seat's says it fills
only the box's comms name. New agent saves a seat preset under the name.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

AGENTS = "/m/launcher/api/agents"

TOOLS = '''
COMPONENTS["tools"] = {"script": "tools.js", "title": "Peer tools", "doc": "A stand-in tool box",
                       "contract": 1, "place": "block", "home": True, "home_as": "tools",
                       "order": 10}
'''

TOOLS_JS = """\
const TAG = "moxi-peer-tools";

if (!customElements.get(TAG)) {
  customElements.define(TAG, class extends HTMLElement {
    connectedCallback() {
      if (this.shadowRoot === null) this.attachShadow({ mode: "open" }).textContent = "Tools stand-in";
    }
  });
}
"""

#: The names the log knows from ended launches, oldest first.
ENDED = ("old-hand", "scribe", "tinker", "drifter", "planner")


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory):
    site = kit.install_peer(tmp_path_factory.mktemp("desk-site"))
    with (site / "moxi_peer" / "module.py").open("a") as fh:
        fh.write(TOOLS)
    (site / "moxi_peer" / "web" / "tools.js").write_text(TOOLS_JS)
    return {"site": [str(site)]}


@pytest.fixture(scope="module")
def desk(ui_shell):
    """The shell seeded: the project `proj-a`; the seat `planner` in it, which its project
    preset `crew` and the seat `planner-codex` also start; the seat `walker` and the project
    preset `kestrel`, whose folders are gone; ended launches of `ENDED`, then a running
    launch of `runner`, the newest."""
    root = Path(ui_shell.env["HOME"]) / "work" / "proj-a"
    root.mkdir(parents=True, exist_ok=True)
    done = ui_shell.moxi("projects", "add", "proj-a", "--root", str(root))
    assert done.returncode == 0, done.stdout + done.stderr
    file = presets.path(env=ui_shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    gone = Path(ui_shell.env["HOME"]) / "gone"
    file.write_text('[seat.planner]\nidentity = "planner"\nproject = "proj-a"\n'
                    '[seat.planner-codex]\nidentity = "planner"\nharness = "codex"\n'
                    f'[seat.walker]\nidentity = "walker"\ncwd = "{gone.as_posix()}"\n'
                    '[project.crew]\nproject = "proj-a"\nidentity = "planner"\n'
                    f'[project.kestrel]\ncwd = "{gone.as_posix()}"\n')
    for name in ENDED:
        kit.seed(ui_shell, f"ended-{name}", identity=name, cwd=str(root))
    kit.seed(ui_shell, "live-runner", identity="runner", live=True, cwd=str(root))
    return ui_shell


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _agents(page):
    return _home(page).locator("[data-section=agents] moxi-launcher-agents")


def _open(desk, ui_contexts, width: int = 1440):
    """Home's desk at `width`, once the Agents row has read the agents."""
    page = ui_contexts(desk).pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    with page.expect_response(lambda answer: AGENTS in answer.url) as read:
        page.goto("/m/ui/")
    expect(_home(page).locator("moxi-peer-tools")).to_be_attached()
    expect(_agents(page).locator(".tile").first).to_be_visible()
    return page, read.value.json()


def test_the_row_shows_the_running_agent_first_then_the_last_started_as_many_as_fit(desk, ui_contexts):
    page, read = _open(desk, ui_contexts)
    agents = _agents(page)
    expect(agents.locator("h2")).to_have_text("Agents")
    total = read["total"]
    assert total == len(ENDED) + 3, read
    tiles = agents.locator(".tile")
    shown = tiles.evaluate_all("all => all.map((one) => one.dataset.agent)")
    order = ["runner", *reversed(ENDED), "kestrel-lead", "walker"]
    assert 0 < len(shown) < total and shown == order[:len(shown)], shown
    # The tiles fit the row beside its tail, and one more would not.
    row = agents.locator(".row").bounding_box()
    tail = agents.locator(".tail").bounding_box()
    last = tiles.nth(len(shown) - 1).bounding_box()
    assert last["x"] + last["width"] <= tail["x"]
    assert last["x"] + last["width"] + 8 + 176 > tail["x"] or len(shown) == total
    assert abs(last["y"] - row["y"]) < 2 * last["height"]
    runner = agents.locator(".tile[data-agent=runner]")
    expect(runner.locator("[data-state]")).to_have_text(re.compile(r"^\s*running\s*$"))
    expect(runner.get_by_role("link", name="Open runner")).to_have_attribute(
        "href", re.compile(r"^/m/ui/#launch-live-runner$"))
    planner = agents.locator(".tile[data-agent=planner]")
    expect(planner.locator("[data-state]")).to_have_text(re.compile(r"^\s*not running\s*$"))
    expect(planner).to_contain_text("proj-a")
    expect(planner.get_by_role("link", name="Start planner")).to_have_attribute("href", re.compile("planner$"))
    expect(planner.get_by_role("link", name="Edit planner")).to_be_visible()
    expect(agents.get_by_role("button", name=f"All {total} agents")).to_have_attribute("aria-expanded", "false")
    expect(agents.get_by_role("button", name="New agent")).to_be_visible()


def test_all_agents_lists_a_name_in_a_seat_and_a_project_preset_once(desk, ui_contexts):
    page, read = _open(desk, ui_contexts)
    agents = _agents(page)
    agents.get_by_role("button", name=re.compile(r"^All \d+ agents$")).click()
    view = agents.get_by_role("region", name="All agents")
    expect(view.locator("tbody tr[data-agent]")).to_have_count(read["total"])
    planner = view.locator("tr[data-agent=planner]")
    expect(planner).to_have_count(1)
    expect(planner.locator("[data-twin]")).to_have_text(
        ["settings from seat preset planner", "also the seat preset planner-codex",
         "also a project preset in proj-a"])
    expect(planner.get_by_role("link", name="Start planner")).not_to_have_attribute("title", re.compile("."))
    walker = view.locator("tr[data-agent=walker]")
    expect(walker).to_contain_text("folder missing")
    expect(walker.get_by_role("link", name="Edit walker")).to_be_visible()
    expect(walker.get_by_role("link", name="Start walker")).to_have_count(0)
    # A project preset whose folder is gone can't be started or edited from the box, so it
    # offers neither, and says which preset to mend.
    kestrel = view.locator("tr[data-agent=kestrel-lead]")
    expect(kestrel).to_contain_text("folder missing")
    expect(kestrel.get_by_role("link")).to_have_count(0)
    expect(kestrel.locator("[data-twin]")).to_have_text(["settings from project preset kestrel"])
    # Start on a name that is no seat's says the box takes only the name.
    expect(view.get_by_role("link", name="Start drifter")).to_have_attribute(
        "title", re.compile("name only"))
    # The filters and the search narrow the list.
    view.get_by_role("button", name="Running").click()
    expect(view.locator("tbody tr[data-agent]")).to_have_count(1)
    expect(view.locator("tbody tr[data-agent=runner]")).to_be_visible()
    view.get_by_role("button", name="All", exact=True).click()
    view.get_by_role("searchbox").fill("drift")
    expect(view.locator("tbody tr[data-agent]")).to_have_count(1)
    expect(view.locator("tbody tr[data-agent=drifter]")).to_be_visible()
    # The second seat's name finds the row it is in.
    view.get_by_role("searchbox").fill("planner-codex")
    expect(view.locator("tbody tr[data-agent]")).to_have_count(1)
    expect(view.locator("tbody tr[data-agent=planner]")).to_be_visible()


def test_all_agents_keeps_a_row_level_when_wide_and_its_words_whole_on_a_phone(desk, ui_contexts):
    page, _ = _open(desk, ui_contexts)
    agents = _agents(page)
    agents.get_by_role("button", name=re.compile(r"^All \d+ agents$")).click()
    planner = agents.get_by_role("region", name="All agents").locator("tr[data-agent=planner]")
    tops = planner.locator("td").evaluate_all("all => all.map((one) => one.getBoundingClientRect().top)")
    assert len(tops) == 5 and max(tops) - min(tops) < 1, tops
    page.set_viewport_size({"width": 390, "height": 844})
    expect(planner.locator("td[data-label=Now]")).to_be_visible()
    # One line each: a cell squeezed under its longest word breaks the word over two.
    for piece in ("td[data-label=Now]", "a[aria-label='Start planner']", "a[aria-label='Edit planner']"):
        assert planner.locator(piece).bounding_box()["height"] < 28, piece


@pytest.mark.render
def test_all_agents_with_data_cuts_off_no_text_at_any_width(desk, ui_contexts, ui_render):
    page, _ = _open(desk, ui_contexts)
    page.evaluate("location.hash = '#agents'")
    expect(_agents(page).get_by_role("region", name="All agents")).to_be_visible()
    ui_render(page, module="ui", route="#agents")


def test_the_component_keeps_the_contract(desk, ui_contexts, ui_component_check):
    page = ui_contexts(desk).pages[0]
    check = ui_component_check(page, "launcher", "agents", keep=True)
    assert check.element == "moxi-launcher-agents"
    expect(check.locator.locator(".tile[data-agent=runner]")).to_be_visible()


def test_new_agent_saves_a_seat_preset_in_a_project(desk, ui_contexts):
    page, _ = _open(desk, ui_contexts)
    agents = _agents(page)
    agents.get_by_role("button", name="New agent").click()
    form = agents.get_by_role("form", name="New agent")
    expect(form.locator("[data-where]")).to_have_text(re.compile("no folder of its own"))
    form.get_by_label("Name").fill("planner")
    form.get_by_role("button", name="Save agent").click()
    expect(form.get_by_role("alert")).to_have_text("planner already has a seat preset.")
    form.get_by_label("Name").fill("scout")
    form.get_by_label("In one of my projects").check()
    form.get_by_role("combobox").select_option("proj-a")
    expect(form.locator("[data-where]")).to_have_text(
        "It works in proj-a: each launch starts in that project's folder.")
    with page.expect_response(lambda answer: answer.url.endswith("/m/launcher/api/preset")):
        form.get_by_role("button", name="Save agent").click()
    expect(agents.get_by_role("status")).to_have_text("Saved scout. Start it from its tile.")
    expect(form).to_have_count(0)
    saved = tomllib.loads(presets.path(env=desk.env).read_text())["seat"]["scout"]
    assert saved == {"identity": "scout", "project": "proj-a"}, saved
