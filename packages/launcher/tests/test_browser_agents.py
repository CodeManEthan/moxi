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
only the box's comms name. New agent saves a seat preset under the name, and, with an
agents folder set in projects' settings, makes the agent its own folder in one press.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_dev.testing import toml_string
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


@pytest.mark.render
def test_new_agent_with_a_long_agents_dir_cuts_off_no_text_at_any_width(
        desk, ui_contexts, set_agents_dir, ui_clip_check):
    long_dir = set_agents_dir(Path("a-folder-whose-name-runs-on-for-a-while",
                                   "and-then-some-more", "agents-of-the-household-kept-together"))
    page, _ = _open(desk, ui_contexts)
    agents = _agents(page)
    agents.get_by_role("button", name="New agent").click()
    form = agents.get_by_role("form", name="New agent")
    expect(form.locator("[data-where]")).to_have_text(
        f"Moxi makes a folder with its name in {long_dir}, and each launch starts there.")
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        ui_clip_check(page, widths=(390, 1280, 1440, 1920))
        expect(form.locator("[data-where]")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    box = form.locator("[data-where]").bounding_box()
    assert box["width"] <= 390, box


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


# --- New agent's own folder -------------------------------------------------------------------

NEW_AGENT = "/m/launcher/api/new-agent"


@pytest.fixture
def set_agents_dir(desk):
    """A setter of projects' `agents_dir` in the shell's config, to a folder under the
    shell's home that it makes, beside a record of a terminal whose environment is the
    shell's, so a page write may go ahead. The setting goes again after the test."""
    from moxi import paths, terminal

    terminal.write(dict(desk.env), path=paths.terminal_record(desk.env))
    config = paths.Layout("projects").config_dir(desk.env) / "config.toml"

    def set_to(relative: Path) -> Path:
        where = Path(desk.env["HOME"]) / relative
        where.mkdir(parents=True, exist_ok=True)
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(f"agents_dir = {toml_string(str(where))}\n")
        return where

    file = presets.path(env=desk.env)
    kept = file.read_bytes()
    yield set_to
    config.unlink(missing_ok=True)
    file.write_bytes(kept)
    # The agents' projects go; their folders, under the shell's home, stay.
    listed = desk.moxi("projects", "list", "--kind", "agent", "--json")
    assert listed.returncode == 0, listed.stdout + listed.stderr
    for row in json.loads(listed.stdout):
        gone = desk.moxi("projects", "remove", row["key"])
        assert gone.returncode == 0, gone.stdout + gone.stderr


def _new_form(page):
    agents = _agents(page)
    agents.get_by_role("button", name="New agent").click()
    form = agents.get_by_role("form", name="New agent")
    expect(form.locator("[data-where]")).to_be_visible()
    return agents, form


def test_its_own_place_makes_the_dir_and_the_tile_and_all_agents_say_so(desk, ui_contexts, set_agents_dir):
    where = set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    expect(form.get_by_role("radiogroup", name="Where it works")).to_be_visible()
    expect(form.get_by_label("Its own folder")).to_be_checked()
    expect(form.get_by_label("In one of my projects")).to_be_visible()
    expect(form.get_by_label("No set place")).to_have_count(0)
    expect(form.locator("[data-where]")).to_have_text(
        f"Moxi makes a folder with its name in {where}, and each launch starts there.")
    form.get_by_label("Name").fill("Tax-Helper")
    with page.expect_response(lambda answer: answer.url.endswith(NEW_AGENT)):
        form.get_by_role("button", name="Save agent").click()
    agent_dir = where / "Tax-Helper"
    expect(agents.get_by_role("status")).to_have_text(
        f"Saved Tax-Helper. Its folder is {agent_dir}. Start it from its tile.")
    assert agent_dir.is_dir()
    seat = tomllib.loads(presets.path(env=desk.env).read_text())["seat"]["Tax-Helper"]
    assert seat == {"identity": "Tax-Helper", "project": "Tax-Helper"}, seat
    agents.get_by_role("button", name=re.compile(r"^All \d+ agents$")).click()
    row = agents.get_by_role("region", name="All agents").locator("tr[data-agent=Tax-Helper]")
    expect(row.locator("td[data-label='Works in']")).to_have_text("own folder")
    # Once started it is the newest after the running one, so its tile fits the row.
    kit.seed(desk, "ended-tax-helper", identity="Tax-Helper", cwd=str(agent_dir),
             project_key="Tax-Helper", preset_kind="seat", preset_name="Tax-Helper")
    page, _ = _open(desk, ui_contexts)
    tile = _agents(page).locator(".tile[data-agent=Tax-Helper]")
    expect(tile.locator(".dim").first).to_have_text("own folder")


def test_a_dir_already_there_is_refused_and_the_form_stays_filled(desk, ui_contexts, set_agents_dir):
    where = set_agents_dir(Path("agents"))
    (where / "kept").mkdir(exist_ok=True)
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    form.get_by_label("Name").fill("Kept")
    form.get_by_role("button", name="Save agent").click()
    expect(form.get_by_role("alert")).to_have_text(
        "The agents folder already holds kept, and Moxi leaves what it didn't make alone. Pick "
        "another name, or add that folder yourself on the Projects page.")
    expect(form.get_by_label("Name")).to_have_value("Kept")
    expect(form.get_by_label("Its own folder")).to_be_checked()
    assert sorted(p.name for p in (where / "kept").iterdir()) == []


def test_a_double_press_sends_one_request(desk, ui_contexts, set_agents_dir):
    set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    form.get_by_label("Name").fill("twice")
    sent = []
    page.on("request", lambda request: sent.append(request.url) if request.url.endswith(NEW_AGENT) else None)
    with page.expect_response(lambda answer: answer.url.endswith(NEW_AGENT)):
        form.get_by_role("button", name="Save agent").evaluate("(button) => { button.click(); button.click(); }")
    expect(agents.get_by_role("status")).to_contain_text("Saved twice.")
    page.wait_for_timeout(300)
    assert len(sent) == 1, sent


def test_two_pages_with_one_name_at_once_make_it_once(desk, ui_contexts, set_agents_dir):
    where = set_agents_dir(Path("agents"))
    first, _ = _open(desk, ui_contexts)
    second = first.context.new_page()
    second.set_viewport_size({"width": 1440, "height": 900})
    second.goto("/m/ui/")
    pages = [first, second]
    forms = []
    for page, name in zip(pages, ("pair", "PAIR")):
        agents, form = _new_form(page)
        form.get_by_label("Name").fill(name)
        forms.append((agents, form))
    for _, form in forms:
        form.get_by_role("button", name="Save agent").evaluate("(button) => button.click()")
    for agents, form in forms:
        expect(agents.get_by_role("status").or_(form.get_by_role("alert"))).to_be_visible()
    saved = [agents.get_by_role("status").count() for agents, _ in forms]
    alerts = [form.get_by_role("alert").count() for _, form in forms]
    assert sorted(saved) == [0, 1] and sorted(alerts) == [0, 1], (saved, alerts)
    assert [p.name.casefold() for p in where.iterdir() if p.name.casefold() == "pair"] == ["pair"]
    second.close()


def test_with_no_agents_dir_set_the_form_is_todays_and_open_settings_leads_there(desk, ui_contexts):
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    expect(form.get_by_label("No set place")).to_be_checked()
    expect(form.get_by_label("In one of my projects")).to_be_visible()
    expect(form.get_by_label("Its own folder")).to_have_count(0)
    expect(form.locator("[data-where]")).to_have_text(
        "It has no folder of its own: each launch starts where the box's place says.")
    expect(form.locator("[data-folder]")).to_contain_text(
        "No agents folder is set, so Moxi has no place for this agent's folder. Name one in "
        "Settings, under Projects.")
    link = form.get_by_role("link", name="Open Settings")
    expect(link).to_have_attribute("href", "/m/ui/settings/projects")
    link.click()
    expect(page).to_have_url(re.compile(r"/m/ui/settings/projects$"))


def test_a_dropped_answer_says_it_isnt_known_whether_it_was_saved(desk, ui_contexts, set_agents_dir):
    set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    page.route(f"**{NEW_AGENT}", lambda route: route.abort())
    form.get_by_label("Name").fill("dropped")
    form.get_by_role("button", name="Save agent").click()
    expect(form.get_by_role("alert")).to_have_text(
        "Moxi didn't answer, so it isn't known whether dropped was saved. Look in All agents "
        "before you try again.")
    expect(form.get_by_label("Name")).to_have_value("dropped")
    page.unroute(f"**{NEW_AGENT}")


def test_the_keyboard_alone_gets_through_the_form(desk, ui_contexts, set_agents_dir):
    where = set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    agents = _agents(page)
    agents.get_by_role("button", name="New agent").focus()
    page.keyboard.press("Enter")
    form = agents.get_by_role("form", name="New agent")
    expect(form.get_by_label("Name")).to_be_focused()
    expect(form.get_by_role("button", name="Save agent")).to_be_enabled()
    page.keyboard.type("keyed")
    page.keyboard.press("Tab")
    expect(form.get_by_label("Its own folder")).to_be_focused()
    page.keyboard.press("Tab")
    expect(form.get_by_role("button", name="Save agent")).to_be_focused()
    with page.expect_response(lambda answer: answer.url.endswith(NEW_AGENT)):
        page.keyboard.press("Enter")
    expect(agents.get_by_role("status")).to_contain_text("Saved keyed.")
    assert (where / "keyed").is_dir()


def _held(page, route_path: str) -> list:
    """The requests to `route_path` from now on, held unanswered until the test answers
    them."""
    held = []
    page.route(f"**{route_path}", lambda route: held.append(route))
    return held


def _answered(held: list, data: dict) -> None:
    """The one held request answered `data`."""
    assert len(held) == 1, held
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(data))


def _save_held(desk, ui_contexts, set_agents_dir, name: str):
    """A save of `name` with its own folder whose answer is held, then Cancel and a fresh
    New agent form: the page, the row, the newer form and the held request."""
    set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    held = _held(page, NEW_AGENT)
    form.get_by_label("Name").fill(name)
    form.get_by_role("button", name="Save agent").click()
    expect(form.locator("[data-saving]")).to_have_text(
        f"Still saving {name}. Cancel closes this form, and the save goes on.")
    expect(form.get_by_label("Name")).not_to_be_editable()
    expect(form.get_by_role("button", name="Save agent")).to_be_disabled()
    form.get_by_role("button", name="Cancel").click()
    expect(form).to_have_count(0)
    agents, newer = _new_form(page)
    expect(newer.get_by_label("Name")).to_have_value("")
    newer.get_by_label("Name").fill("newer")
    return page, agents, newer, held


def test_cancel_closes_a_form_whose_save_never_answers_and_a_late_save_is_told(
        desk, ui_contexts, set_agents_dir):
    page, agents, newer, held = _save_held(desk, ui_contexts, set_agents_dir, "held")
    _answered(held, {"refused": None, "name": "held", "path": "/home/you/agents/held",
                     "left": [], "warnings": []})
    expect(agents.get_by_role("status")).to_have_text(
        "Saved held. Its folder is /home/you/agents/held. Start it from its tile.")
    # The newer form is as the user left it.
    expect(newer.get_by_label("Name")).to_have_value("newer")
    expect(newer.get_by_role("alert")).to_have_count(0)
    expect(newer.get_by_role("button", name="Save agent")).to_be_enabled()
    page.unroute(f"**{NEW_AGENT}")


def test_a_late_refusal_is_told_with_the_name_and_leaves_a_newer_form_alone(
        desk, ui_contexts, set_agents_dir):
    page, agents, newer, held = _save_held(desk, ui_contexts, set_agents_dir, "late")
    _answered(held, {"refused": {"code": "agent-not-made", "row": None,
                                 "problem": "The name late is taken by the project Late.",
                                 "hint": "Pick another name."},
                     "name": "late", "path": None, "left": [], "warnings": []})
    expect(agents.get_by_role("status")).to_have_text(
        "late was not saved. The name late is taken by the project Late. Pick another name.")
    expect(newer.get_by_label("Name")).to_have_value("newer")
    expect(newer.get_by_role("alert")).to_have_count(0)
    page.unroute(f"**{NEW_AGENT}")


@pytest.mark.parametrize("read", ["/m/launcher/api/places", "/m/launcher/api/agents-dir"])
def test_a_read_that_never_answers_counts_as_failed_past_its_limit_and_its_late_answer_is_dropped(
        desk, ui_contexts, set_agents_dir, read):
    where = set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    agents = _agents(page)
    held = _held(page, read)
    agents.evaluate("(row) => { row.readLimitMs = 300; }")
    agents.get_by_role("button", name="New agent").click()
    form = agents.get_by_role("form", name="New agent")
    expect(form.get_by_role("button", name="Save agent")).to_be_enabled()
    if read.endswith("places"):
        # As when the read fails: its own folder, and no project to pick.
        expect(form.get_by_label("Its own folder")).to_be_checked()
        expect(form.get_by_label("In one of my projects")).to_have_count(0)
        late = {"state": "up", "detail": None, "listed": [{"key": "proj-a", "root": "/x"}]}
    else:
        # As when the read fails: no folder of its own is offered.
        expect(form.get_by_label("No set place")).to_be_checked()
        expect(form.get_by_label("Its own folder")).to_have_count(0)
        late = {"state": "up", "detail": None, "own_folder": True, "path": str(where),
                "exists": True, "problem": None, "hint": None}
    _answered(held, late)
    page.wait_for_timeout(300)
    if read.endswith("places"):
        expect(form.get_by_label("In one of my projects")).to_have_count(0)
    else:
        expect(form.get_by_label("Its own folder")).to_have_count(0)
        expect(form.get_by_label("No set place")).to_be_checked()
    page.unroute(f"**{read}")
