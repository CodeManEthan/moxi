"""The Agents row and All agents on Home's desk in a browser, through a real shell that
starts the launcher's real page server.

The launcher's tool boxes turn Home's desk on. The shell's launch log, presets and projects are seeded: a running name only the log knows, a
seat that a project preset and a second seat also start, a seat whose folder is gone, a
project preset whose folder is gone and names the log knows from ended launches. The row shows the running agent first, then the last started, as many
as fit beside `All N agents` and New agent; a name in a seat and a project preset is one row
in All agents, with a line for each preset that starts it. A row with its folder gone offers
Edit on its preset and no Start, and Start on a name no preset starts, with no launch to
run again, says it fills only the box's comms name. New agent saves a seat preset under the name, and, with an
agents folder set in projects' settings, makes the agent its own folder in one press.

Pins: an agent pinned in All agents, by mouse or keyboard, stands first in the row in the
order pinned, after a reload too and in another tab with no reload, the focus staying on
its tile; New agent's `Pin it to Home` pins what it saves; Home asks for no pin route, and
a change of the pins with Home open asks none of the row's routes; and a second shell whose
log alone knows more names than one read gives shows a pinned name past them, an older read
that answers late never hides it, and a wider read asks for no more than the server gives.

What a row does: a third shell holds two seats with one name, two project presets with one
name, a seat beside a project preset, a name of 120 characters that three presets start, a
running name two seats start, a name only the log knows whose newest launch is a resume,
an agent project, and helpers a module ships, the user's own and one two modules ship. Each
preset's line starts and edits its own: the preview the box sends has that preset, and a
project preset the row's name; Edit opens its sheet in one press; Run again opens the box
on the launch that can run again and posts nothing. At 390 px every act can be pressed.
With no agent, and with `/api/agents` failing, All agents opens and a helper and a project
preset are made from it. Of two launches through the setup a queue lane uses, All agents
lists the one made by hand and leaves out the one the queue made.
"""

from __future__ import annotations

import collections
import json
import re
import time
import tomllib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_dev.testing import toml_string
from moxi_launcher import presets, waiter
from test_browser_home_child_presets import CHILD, CHILD_PRESET
from test_browser_start_cost import COUNT, TEXTS, _count, _row, _texts

# ui is the launcher's optional module: its test kit is taken only where it is installed.
_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press, settled, tab = _browser.press, _browser.settled, _browser.tab

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

AGENTS = "/m/launcher/api/agents"

#: The names the log knows from ended launches, oldest first.
ENDED = ("old-hand", "scribe", "tinker", "drifter", "planner")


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


def _save_status(agents):
    return agents.locator("[data-save-status]")


def _open(desk, ui_contexts, width: int = 1440, *, clock: bool = False):
    """Home's desk at `width`, once the Agents row has read the agents; with `clock`, on
    the test's clock, installed before the page loads."""
    page = ui_contexts(desk).pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    if clock:
        page.clock.install()
    with page.expect_response(lambda answer: AGENTS in answer.url) as read:
        page.goto("/m/ui/")
    expect(_home(page).locator("moxi-launcher-tools")).to_be_attached()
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
         "also the project preset crew in proj-a"])
    expect(planner.get_by_role("link", name="Start planner", exact=True)).not_to_have_attribute(
        "title", re.compile("."))
    # Each preset's line has its own Start and Edit, the project preset's under the row's name.
    expect(planner.locator("[data-line]").nth(1).get_by_role("link")).to_have_text(["Start", "Edit"])
    expect(planner.get_by_role("link", name="Start planner from project preset crew")).to_have_attribute(
        "href", "/m/ui/box/preset/crew:planner")
    walker = view.locator("tr[data-agent=walker]")
    expect(walker).to_contain_text("folder missing")
    expect(walker.get_by_role("link", name="Edit walker")).to_be_visible()
    expect(walker.get_by_role("link", name="Start walker")).to_have_count(0)
    # A project preset whose folder is gone can't be started, so it offers Edit alone, which
    # opens the preset to mend.
    kestrel = view.locator("tr[data-agent=kestrel-lead]")
    expect(kestrel).to_contain_text("folder missing")
    expect(kestrel.get_by_role("link")).to_have_text(["Edit"])
    expect(kestrel.get_by_role("link", name="Edit kestrel-lead")).to_have_attribute(
        "href", "/m/ui/box/edit-preset/kestrel")
    # Start on a name no preset starts, with no launch to run again, says the box takes only
    # the name.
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
@pytest.mark.timeout(600, method="thread")
def test_all_agents_with_data_cuts_off_no_text_at_any_width(no_pins, ui_contexts, ui_render):
    desk = no_pins
    kit.session(desk).post(PIN_ACT, {"act": "add", "kind": "agent", "key": "planner", "label": "planner"})
    page, _ = _open(desk, ui_contexts)
    expect(_agents(page).locator(".tile").first).to_have_attribute("data-agent", "planner")
    page.evaluate("location.hash = '#agents'")
    expect(_agents(page).get_by_role("region", name="All agents")).to_be_visible()
    ui_render(page, module="ui", route="#agents", fixed_text=True)


def test_the_phone_launches_row_fits_the_name_beside_resume(desk, ui_contexts):
    page, _ = _open(desk, ui_contexts, width=390)
    page.evaluate("location.hash = '#agents'")
    row = page.locator('moxi-launcher-launches li[data-request="ended-planner"]')
    expect(row.get_by_role("link", name="Resume")).to_be_visible()
    expect(row.locator("moxi-ui-pin")).to_have_css("display", "none")
    name = row.locator(".name")
    expect(name).to_have_text("planner")
    assert name.evaluate("""el => {
      const text = document.createRange();
      text.selectNodeContents(el);
      return text.getClientRects().length === 1;
    }""")


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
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
    expect(_save_status(agents)).to_have_text("Saved scout. Start it from its tile.")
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


def _start_cost_routes(page, *, defaults=()):
    page.route(TEXTS, lambda route: route.fulfill(json=_texts(off=list(defaults))))

    def answer(route):
        off = route.request.post_data_json.get("off", defaults)
        rows = [
            _row("memory", "Memory", None, is_off=True, about="it won't read your memory"),
            _row("notes", "Notes", None, is_off=True, about="it won't read your notes"),
        ]
        if "memory" not in off:
            rows[0] = _row("memory", "Memory", 65, about="grows to about 250")
        if "notes" not in off:
            rows[1] = _row("notes", "Notes", 42)
        rows.append(_row("launcher", "Launcher", 100, fixed="always there"))
        route.fulfill(json=_count(sum(row["tokens"] or 0 for row in rows), rows=rows,
                                  unlisted=[name.capitalize() for name in defaults]))

    page.route(COUNT, answer)


@pytest.mark.parametrize("use_switch", [True, False], ids=["switch", "name"])
def test_new_agent_keeps_its_focus_when_the_box_arrives(desk, ui_contexts, use_switch):
    page = ui_contexts(desk).pages[0]
    script = "**/m/launcher/prompt.js*"
    held = []
    page.route(script, lambda route: held.append(route), times=1)
    _start_cost_routes(page)

    with page.expect_request(script):
        page.goto("/m/ui/")
    _, form = _new_form(page)
    box = kit.home_prompt(page).locator("textarea")
    expect(box).to_have_count(0)

    name = form.get_by_label("Name")
    memory = form.get_by_role("switch", name="Memory")
    control = memory if use_switch else name
    if use_switch:
        expect(memory).to_be_checked()
    else:
        name.fill("new")
    control.focus()
    expect(control).to_be_focused(timeout=5000)

    held.pop().fallback()
    expect(box).to_be_visible()
    expect(control).to_be_focused(timeout=5000)
    if use_switch:
        page.keyboard.press("Space")
        expect(memory).not_to_be_checked()
    else:
        page.keyboard.type("-agent")
        expect(name).to_have_value("new-agent")


@pytest.mark.parametrize("place", ["own", "project", "none"])
def test_new_agent_saves_the_switches_in_each_place(desk, ui_contexts, set_agents_dir, place):
    if place != "none":
        set_agents_dir(Path("agents"))
    defaults = ["memory"] if place == "project" else []
    if defaults:
        file = presets.path(env=desk.env)
        file.write_text('[defaults]\nstart_text_off = ["memory"]\n\n' + file.read_text())
    page, _ = _open(desk, ui_contexts)
    _start_cost_routes(page, defaults=defaults)
    agents, form = _new_form(page)
    cost = form.get_by_role("group", name="At its start")
    status = cost.get_by_role("status")
    expect(status).to_have_text(re.compile(r"tokens from Moxi, for a new name$"))
    with page.expect_response(lambda answer: answer.url.endswith("/api/start-count")
                              and answer.request.post_data_json["launch"]["values"]["identity"] == "cost-scout") as counted:
        form.get_by_label("Name").fill("  cost-scout  ")
        if place == "project":
            form.get_by_label("In one of my projects").check()
            form.get_by_role("combobox").select_option("proj-a")
    expected_project = {"project": "proj-a"} if place == "project" else {}
    assert counted.value.request.post_data_json == {
        "launch": {"values": {"identity": "cost-scout", **expected_project}},
        "own_folder": place == "own",
        "off": defaults,
    }
    expect(status).to_have_text(re.compile(r"tokens from Moxi$"))
    cost.get_by_role("switch", name="Memory").click()
    form.get_by_role("button", name="Save agent").click()
    expect(_save_status(agents)).to_contain_text("Saved cost-scout.")
    expect(form).to_have_count(0)
    saved = tomllib.loads(presets.path(env=desk.env).read_text())["seat"]["cost-scout"]
    project = {"project": "cost-scout"} if place == "own" else expected_project
    assert saved == {"identity": "cost-scout", **project, "start_text_off": [] if defaults else ["memory"]}


def test_new_agent_saves_while_counting_and_keeps_switches_after_refusal(desk, ui_contexts, set_agents_dir):
    set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts)
    _start_cost_routes(page)
    count = _held(page, "/m/launcher/api/start-count")
    save = _held(page, NEW_AGENT)
    with page.expect_request(COUNT):
        _, form = _new_form(page)
    cost = form.get_by_role("group", name="At its start")
    memory = cost.get_by_role("switch", name="Memory")
    form.get_by_label("Name").fill("held-count")
    memory.click()
    expect(memory).not_to_be_checked()
    expect(cost.get_by_role("status")).to_have_text("counting")
    with page.expect_request(f"**{NEW_AGENT}") as sent:
        form.get_by_role("button", name="Save agent").click()
    assert sent.value.post_data_json == {"name": "held-count", "start_text_off": ["memory"]}
    expect(memory).to_be_disabled()
    _answered(save, {"refused": {"problem": "The name is taken."}, "left": []})
    expect(form.get_by_role("alert")).to_have_text("The name is taken.")
    expect(memory).to_be_enabled()
    expect(memory).not_to_be_checked()

    form.get_by_role("button", name="Cancel").click()
    expect(form).to_have_count(0)
    with page.expect_request(TEXTS), page.expect_request(COUNT):
        _, form = _new_form(page)
    expect(form.get_by_label("Name")).to_have_value("")
    expect(form.get_by_role("switch", name="Memory")).to_be_checked()
    expect(cost.get_by_role("status")).to_have_text("counting")
    assert len(count) == 2


@pytest.mark.render
def test_new_agent_with_start_cost_and_instruction_files_renders_whole(
        desk, ui_contexts, set_agents_dir, ui_render, monkeypatch):
    set_agents_dir(Path("agents for the members of the research team"))

    def fill(page):
        _start_cost_routes(page, defaults=["notes"])
        _, form = _new_form(page)
        form.get_by_label("Name").fill("research-helper")
        cost = form.get_by_role("group", name="At its start")
        expect(cost.get_by_role("status")).to_have_text("About 165 tokens from Moxi")
        expect(cost.get_by_text("Your own instruction files:", exact=False)).to_be_visible()

    page, _ = _open(desk, ui_contexts)
    fill(page)
    open_page = _browser._open_page

    def open_new_agent(page, module, route):
        open_page(page, module, "")
        fill(page)

    monkeypatch.setattr(_browser, "_open_page", open_new_agent)
    ui_render(page, module="ui", route="#agents/new", fixed_text=True)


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
    expect(_save_status(agents)).to_have_text(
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
    expect(_save_status(agents)).to_contain_text("Saved twice.")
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
        expect(_save_status(agents).or_(form.get_by_role("alert"))).to_be_visible()
    saved = [_save_status(agents).count() for agents, _ in forms]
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
    _start_cost_routes(page)
    agents = _agents(page)
    agents.get_by_role("button", name="New agent").focus()
    page.keyboard.press("Enter")
    form = agents.get_by_role("form", name="New agent")
    expect(form.get_by_label("Name")).to_be_focused()
    expect(form.get_by_role("button", name="Save agent")).to_be_enabled()
    page.keyboard.type("keyed")
    cost = form.get_by_role("group", name="At its start")
    status = cost.get_by_role("status")
    expect(status).to_have_text("About 207 tokens from Moxi")
    tab(page)
    expect(form.get_by_label("Its own folder")).to_be_focused()
    tab(page)
    memory = cost.get_by_role("switch", name="Memory")
    expect(memory).to_be_focused()
    page.keyboard.press("Space")
    expect(status).to_have_text("About 142 tokens from Moxi")
    expect(memory).to_be_focused()
    tab(page)
    notes = cost.get_by_role("switch", name="Notes")
    expect(notes).to_be_focused()
    page.keyboard.press("Enter")
    expect(status).to_have_text("About 100 tokens from Moxi")
    expect(notes).to_be_focused()
    tab(page)
    expect(form.get_by_label("Pin it to Home")).to_be_focused()
    tab(page)
    expect(form.get_by_role("button", name="Save agent")).to_be_focused()
    with page.expect_response(lambda answer: answer.url.endswith(NEW_AGENT)):
        page.keyboard.press("Enter")
    expect(_save_status(agents)).to_contain_text("Saved keyed.")
    assert (where / "keyed").is_dir()
    assert tomllib.loads(presets.path(env=desk.env).read_text())["seat"]["keyed"]["start_text_off"] == ["memory", "notes"]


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
    expect(_save_status(agents)).to_have_text(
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
    expect(_save_status(agents)).to_have_text(
        "late was not saved. The name late is taken by the project Late. Pick another name.")
    expect(newer.get_by_label("Name")).to_have_value("newer")
    expect(newer.get_by_role("alert")).to_have_count(0)
    page.unroute(f"**{NEW_AGENT}")


PLACES = "/m/launcher/api/places"
AGENTS_DIR = "/m/launcher/api/agents-dir"


def _routed(page, held: list) -> None:
    """Waits until a request has come to the route that holds into `held`."""
    for _ in range(500):
        if held:
            return
        page.wait_for_timeout(20)
    raise AssertionError("no request came to the held route")


def _taken_in(agents, read: str) -> None:
    """Waits until the row has taken in the answer of New agent's `read`."""
    if read == PLACES:
        expect(agents).to_have_js_property("placesRead", value=True)
    else:
        expect(agents).not_to_have_js_property("folder", None)


@pytest.mark.parametrize("read", [PLACES, AGENTS_DIR])
def test_a_read_that_never_answers_counts_as_failed_past_its_limit_and_its_late_answer_is_dropped(
        desk, ui_contexts, set_agents_dir, read):
    where = set_agents_dir(Path("agents"))
    page, _ = _open(desk, ui_contexts, clock=True)
    agents = _agents(page)
    other = AGENTS_DIR if read == PLACES else PLACES
    held, slow = _held(page, read), _held(page, other)
    agents.get_by_role("button", name="New agent").click()
    form = agents.get_by_role("form", name="New agent")
    # The other read answers a second late on the page's clock, within the page's own
    # limit; only then does the clock reach that limit, which the held read alone runs out of.
    _routed(page, held)
    _routed(page, slow)
    page.clock.fast_forward(1_000)
    slow[0].continue_()
    _taken_in(agents, other)
    expect(form.get_by_role("button", name="Save agent")).to_be_disabled()
    page.clock.fast_forward(agents.evaluate("(row) => row.readLimitMs"))
    expect(form.get_by_role("button", name="Save agent")).to_be_enabled()
    if read == PLACES:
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
    with page.expect_event("requestfinished", lambda request: request.url.endswith(read)):
        _answered(held, late)
    agents.evaluate("(row) => row.updateComplete")
    if read == PLACES:
        expect(form.get_by_label("In one of my projects")).to_have_count(0)
    else:
        expect(form.get_by_label("Its own folder")).to_have_count(0)
        expect(form.get_by_label("No set place")).to_be_checked()
    page.unroute(f"**{read}")
    page.unroute(f"**{other}")


# --- pins -----------------------------------------------------------------------------------

PINS = "/m/ui/api/pins"
PIN_ACT = "/m/ui/api/pin"


def _unpin_all(shell) -> None:
    session = kit.session(shell)
    status, value = session.get(PINS)
    assert status == 200, value
    for item in value["pins"]:
        session.post(PIN_ACT, {"act": "remove", "kind": item["kind"], "key": item["key"]})


def _kept(shell) -> list[tuple[str, str]]:
    status, value = kit.session(shell).get(PINS)
    assert status == 200, value
    return [(item["kind"], item["key"]) for item in value["pins"]]


def _pin(shell, name: str) -> None:
    kit.session(shell).post(PIN_ACT, {"act": "add", "kind": "agent", "key": name, "label": name})


@pytest.fixture(autouse=True)
def no_pin_left(request):
    """Each test leaves no pin kept, as New agent pins the agent it saves unless told not to."""
    yield
    for name in ("desk", "far_desk"):
        if name in request.fixturenames:
            _unpin_all(request.getfixturevalue(name))


@pytest.fixture
def no_pins(desk):
    """`desk` with no pin kept, before the test and after it, and its presets as they were."""
    file = presets.path(env=desk.env)
    kept = file.read_bytes()
    _unpin_all(desk)
    yield desk
    _unpin_all(desk)
    file.write_bytes(kept)


def _tiles(page) -> list[str]:
    return _agents(page).locator(".tile").evaluate_all("all => all.map((one) => one.dataset.agent)")


def _expect_tiles(page, first: list[str]) -> list[str]:
    """Waits until the row's tiles start with `first`, and gives them all."""
    agents = _agents(page)
    for at, name in enumerate(first):
        expect(agents.locator(".tile").nth(at)).to_have_attribute("data-agent", name)
    return _tiles(page)


def _all_view(page):
    agents = _agents(page)
    agents.get_by_role("button", name=re.compile(r"^All \d+ agents$")).click()
    view = agents.get_by_role("region", name="All agents")
    expect(view).to_be_visible()
    return view


def _focused_label(page) -> str | None:
    """The accessible name of what holds the focus in the Agents row, through the pin's own
    shadow root."""
    return _agents(page).evaluate("""(row) => {
      let at = row.shadowRoot.activeElement;
      while (at && at.shadowRoot && at.shadowRoot.activeElement) at = at.shadowRoot.activeElement;
      return at ? at.getAttribute("aria-label") : null;
    }""")


def _tab_to(page, label: str, tries: int = 80) -> None:
    """Presses Tab until the control named `label` holds the focus."""
    for _ in range(tries):
        if _focused_label(page) == label:
            return
        tab(page)
    raise AssertionError(f"Tab never reached {label}")


def test_agents_pinned_in_all_agents_stand_first_in_the_row_in_the_order_pinned(no_pins, ui_contexts):
    desk = no_pins
    page, _ = _open(desk, ui_contexts)
    today = _tiles(page)
    view = _all_view(page)
    names = view.locator("tbody tr[data-agent]").evaluate_all("all => all.map((one) => one.dataset.agent)")
    last, other = names[-1], names[-2]
    assert last not in today and other not in today, (today, names)
    # The last row's control, with the mouse: Pin shows while the row is hovered.
    row = view.locator(f"tr[data-agent='{last}']")
    row.hover()
    control = row.get_by_role("button", name=f"Pin {last}", exact=True)
    assert control.evaluate("(button) => getComputedStyle(button).opacity") == "1"
    press(control)
    expect(row.get_by_role("button", name=f"Unpin {last}", exact=True)).to_be_focused()
    shown = _expect_tiles(page, [last])
    assert shown[1:] == today[:len(shown) - 1], (shown, today)
    # Another with the keyboard alone, from the search field.
    view.get_by_role("searchbox").focus()
    _tab_to(page, f"Pin {other}")
    page.keyboard.press("Enter")
    expect(view.get_by_role("button", name=f"Unpin {other}", exact=True)).to_be_focused()
    expect(view.locator(f"tr[data-agent='{other}']")).to_have_count(1)
    _expect_tiles(page, [last, other])
    assert _kept(desk) == [("agent", last), ("agent", other)]
    # All agents keeps today's order; only the row takes the pins.
    assert view.locator("tbody tr[data-agent]").evaluate_all(
        "all => all.map((one) => one.dataset.agent)") == names
    # And after a reload.
    page.reload()
    _expect_tiles(page, [last, other])
    # Unpinned, the row goes back.
    view = _all_view(page)
    press(view.get_by_role("button", name=f"Unpin {last}", exact=True))
    expect(view.get_by_role("button", name=f"Pin {last}", exact=True)).to_be_focused()
    shown = _expect_tiles(page, [other])
    assert shown[1:] == [name for name in today if name != other][:len(shown) - 1], (shown, today)
    press(view.get_by_role("button", name=f"Unpin {other}", exact=True))
    expect(_agents(page).locator(".tile").first).to_have_attribute("data-agent", today[0])
    assert _tiles(page) == today
    assert _kept(desk) == []


def test_the_helpers_get_no_pin_and_the_tiles_none(no_pins, ui_contexts):
    page, _ = _open(no_pins, ui_contexts)
    view = _all_view(page)
    rows = view.locator("tbody tr[data-agent]")
    expect(view.locator("tr[data-agent] moxi-ui-pin")).to_have_count(rows.count())
    expect(view.locator("tr[data-helper] moxi-ui-pin")).to_have_count(0)
    expect(_agents(page).locator(".tile moxi-ui-pin")).to_have_count(0)
    # Off the row, Pin is quiet; the control stays in the tab order.
    page.mouse.move(1, 1)
    control = view.locator("tr[data-agent=planner]").get_by_role("button", name="Pin planner", exact=True)
    assert control.evaluate("(button) => getComputedStyle(button).opacity") == "0"


def test_a_pin_made_in_one_tab_moves_the_tile_in_another_and_its_focus_stays(no_pins, ui_contexts):
    first, _ = _open(no_pins, ui_contexts)
    second = first.context.new_page()
    second.set_viewport_size({"width": 1440, "height": 900})
    second.goto("/m/ui/")
    expect(_agents(second).locator(".tile").first).to_be_visible()
    today = _tiles(second)
    moved = today[2]
    # The focus on the third tile's Start, in the second tab.
    _agents(second).locator(f".tile[data-agent='{moved}'] .acts a").first.focus()
    held = _focused_label(second)
    assert held is not None and held.endswith(moved), held
    view = _all_view(first)
    press(view.get_by_role("button", name=f"Pin {moved}", exact=True))
    _expect_tiles(second, [moved])
    assert _focused_label(second) == held
    second.close()


def test_pin_it_to_home_ticked_pins_the_new_agent_and_unticked_does_not(no_pins, ui_contexts):
    desk = no_pins
    page, _ = _open(desk, ui_contexts)
    agents, form = _new_form(page)
    box = form.get_by_label("Pin it to Home")
    expect(box).to_be_checked()
    form.get_by_label("Name").fill("pinned-one")
    with page.expect_response(lambda answer: answer.url.endswith(PIN_ACT)):
        form.get_by_role("button", name="Save agent").click()
    expect(_save_status(agents)).to_have_text("Saved pinned-one. Start it from its tile.")
    assert _kept(desk) == [("agent", "pinned-one")]
    _expect_tiles(page, ["pinned-one"])
    # Unticked, the agent is saved and nothing is pinned.
    sent = []
    page.on("request", lambda request: sent.append(request.url) if request.url.endswith(PIN_ACT) else None)
    agents, form = _new_form(page)
    expect(form.get_by_label("Pin it to Home")).to_be_checked()
    form.get_by_label("Pin it to Home").uncheck()
    form.get_by_label("Name").fill("unpinned-one")
    with page.expect_response(lambda answer: answer.url.endswith("/m/launcher/api/preset")):
        form.get_by_role("button", name="Save agent").click()
    expect(_save_status(agents)).to_have_text("Saved unpinned-one. Start it from its tile.")
    page.wait_for_timeout(500)
    assert sent == []
    assert _kept(desk) == [("agent", "pinned-one")]


def test_the_box_cant_change_while_a_save_is_out(no_pins, ui_contexts):
    page, _ = _open(no_pins, ui_contexts)
    agents, form = _new_form(page)
    held = _held(page, "/m/launcher/api/preset")
    form.get_by_label("Name").fill("waiting")
    form.get_by_role("button", name="Save agent").click()
    expect(form.locator("[data-saving]")).to_be_visible()
    expect(form.get_by_label("Pin it to Home")).to_be_disabled()
    _answered(held, {"refused": None})
    expect(_save_status(agents)).to_have_text("Saved waiting. Start it from its tile.")
    page.unroute("**/m/launcher/api/preset")


def test_a_refused_save_pins_nothing(no_pins, ui_contexts):
    page, _ = _open(no_pins, ui_contexts)
    agents, form = _new_form(page)
    sent = []
    page.on("request", lambda request: sent.append(request.url) if request.url.endswith(PIN_ACT) else None)
    page.route("**/m/launcher/api/preset", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"refused": {"problem": "The presets file can't be written", "hint": "Look at it."}})))
    form.get_by_label("Name").fill("refused-one")
    form.get_by_role("button", name="Save agent").click()
    expect(form.get_by_role("alert")).to_have_text("The presets file can't be written: Look at it.")
    page.wait_for_timeout(500)
    assert sent == []
    assert _kept(no_pins) == []
    page.unroute("**/m/launcher/api/preset")


def test_a_refused_pin_leaves_the_agent_saved_and_says_both(no_pins, ui_contexts):
    refusal = "The pins file can't be read or written. Nothing was changed."
    page, _ = _open(no_pins, ui_contexts)
    agents, form = _new_form(page)
    page.route(f"**{PIN_ACT}", lambda route: route.fulfill(
        status=422, content_type="application/json", body=json.dumps({"refused": refusal})))
    form.get_by_label("Name").fill("saved-one")
    form.get_by_role("button", name="Save agent").click()
    expect(_save_status(agents)).to_have_text(f"Saved saved-one. Start it from its tile. {refusal}")
    expect(form).to_have_count(0)
    assert "saved-one" in tomllib.loads(presets.path(env=no_pins.env).read_text())["seat"]
    assert _kept(no_pins) == []
    page.unroute(f"**{PIN_ACT}")


def _requests(page) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda request: seen.append(f"{request.method} {request.url}"))
    return seen


def _topics(line: str) -> list[str]:
    """The topics a request to the push stream asks for, sorted."""
    query = parse_qs(urlsplit(line.split(" ", 1)[1]).query)
    return sorted(",".join(query.get("topics", [])).split(","))


#: The row's own routes: its read of the agents, and All agents' and New agent's reads.
ROW_ROUTES = re.compile(r"^GET \S*/m/launcher/api/(agents(?=\?limit=)|agents-dir$|places$|presets$)")


def _row_calls(lines: list[str]) -> collections.Counter:
    """How often each of the row's routes was asked, by route."""
    return collections.Counter(found.group(1) for found in map(ROW_ROUTES.match, lines) if found)


def test_home_opened_with_five_pins_asks_no_pin_route_and_calls_the_row_as_often(no_pins, ui_contexts):
    """Home opened with no pin and with five: no request to ui's pin routes; the same set of
    request paths; each of the row's routes asked as often; and the last push stream asks
    for the same topics, `ui.pins` once. Home's other rows and the push stream itself open
    again on their own timing, so their counts aren't compared here; a change of the pins
    with Home open is counted whole below."""
    made, rows, streams = [], [], []
    for count in (0, 5):
        if count:
            for name in ENDED:
                _pin(no_pins, name)
        page = ui_contexts(no_pins).pages[0]
        page.set_viewport_size({"width": 1440, "height": 900})
        seen = _requests(page)
        page.goto("/m/ui/")
        expect(_agents(page).locator(".tile").first).to_be_visible()
        if count:
            _expect_tiles(page, list(ENDED[:2]))
        settled(page)
        page.wait_for_timeout(1500)
        assert not [line for line in seen if "/m/ui/api/pin" in line], seen
        pushed = [line for line in seen if "/m/ui/api/push" in line]
        assert pushed and _topics(pushed[-1]).count("ui.pins") == 1, pushed
        streams.append(_topics(pushed[-1]))
        made.append({line.split("?")[0] for line in seen if line not in pushed})
        rows.append(_row_calls(seen))
        page.close()
    assert made[0] == made[1], made
    assert rows[0]["agents"] >= 1 and rows[0] == rows[1], rows
    assert streams[0] == streams[1], streams


def test_a_change_of_the_pins_with_home_open_calls_none_of_the_rows_routes(no_pins, ui_contexts):
    """Five pins made while Home is open and quiet move the tiles, and in that time the page
    asks none of the row's routes, no pin route, and opens no push stream."""
    page = ui_contexts(no_pins).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    seen = _requests(page)
    page.goto("/m/ui/")
    expect(_agents(page).locator(".tile").first).to_be_visible()
    settled(page)
    page.wait_for_timeout(1500)
    before = len(seen)
    assert _row_calls(seen)["agents"] >= 1, seen
    for name in ENDED:
        _pin(no_pins, name)
    _expect_tiles(page, list(ENDED[:2]))
    page.wait_for_timeout(1500)
    after = seen[before:]
    assert not _row_calls(after), after
    assert not [line for line in after if "/m/ui/api/pin" in line or "/m/ui/api/push" in line], after


# --- a pinned name past the first 200 the log alone knows ----------------------------------

#: The names only the log knows, oldest first: more than one read gives.
FAR = tuple(f"far-{n:03d}" for n in range(205))
#: A long name among them, out of the row at every width and within the first read.
LONG = "a-name-that-runs-on-and-on-without-a-break-" * 3


@pytest.fixture(scope="module")
def far_desk(ui_shells, ui_shell_options):
    """A shell whose log alone knows `FAR`, and `LONG` started after all but the last
    twenty of them."""
    shell = ui_shells(**ui_shell_options)
    root = Path(shell.env["HOME"]) / "work"
    root.mkdir(parents=True, exist_ok=True)
    for name in FAR[:-20]:
        kit.seed(shell, f"ended-{name}", identity=name, cwd=str(root))
    kit.seed(shell, "ended-long", identity=LONG, cwd=str(root))
    for name in FAR[-20:]:
        kit.seed(shell, f"ended-{name}", identity=name, cwd=str(root))
    return shell


def test_a_pinned_name_past_the_first_read_is_read_once_more_and_stands_first(far_desk, ui_contexts):
    _unpin_all(far_desk)
    for name in (FAR[0], "nobody-has-this-name"):
        kit.session(far_desk).post(PIN_ACT, {"act": "add", "kind": "agent", "key": name, "label": name})
    page = ui_contexts(far_desk).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    reads = []
    page.on("request", lambda request: reads.append(request.url) if AGENTS in request.url else None)
    page.goto("/m/ui/")
    _expect_tiles(page, [FAR[0], FAR[-1]])
    page.wait_for_timeout(1500)
    # The box's place menu reads the agents too, with no limit: only the row's reads carry one.
    limits = [found.group(1) for found in (re.search(r"limit=(\d+)", url) for url in reads) if found is not None]
    assert limits[0] == "200" and limits.count(str(len(FAR) + 1)) == 1, limits
    assert all(limit in ("200", str(len(FAR) + 1)) for limit in limits), limits
    # The wider limit is kept: All agents lists every name, with no Show more.
    view = _all_view(page)
    expect(view.locator("tbody tr[data-agent]")).to_have_count(len(FAR) + 1)
    expect(view.locator("[data-more]")).to_have_count(0)
    _unpin_all(far_desk)


def _held_reads(page) -> list:
    """The row's reads of `/api/agents` from now on, held until the test lets each through."""
    held = []
    page.route(re.compile(r"/m/launcher/api/agents\?"), lambda route: held.append(route))
    return held


def _limit(route) -> int:
    return int(parse_qs(urlsplit(route.request.url).query)["limit"][0])


def _wait_held(page, held: list, count: int, wait_ms: int = 15_000) -> None:
    """Waits until `count` reads are held; a routine read comes 5 s after the last one."""
    deadline = time.monotonic() + wait_ms / 1000
    while len(held) < count:
        assert time.monotonic() < deadline, [_limit(route) for route in held]
        page.wait_for_timeout(50)


def _let(page, route, change=None, status: int | None = None) -> None:
    """`route` answered as the server answers it, its data changed by `change`, or with
    `status` and no read of the server; returns once the page has the answer and a
    moment more to take it in (other reads are held, so the page never settles)."""
    with page.expect_response(lambda answer: answer.request == route.request):
        if status is not None:
            route.fulfill(status=status, content_type="application/json",
                          body=json.dumps({"state": "error", "detail": "refused"}))
        elif change is None:
            route.fulfill(response=route.fetch())
        else:
            answer = route.fetch()
            route.fulfill(response=answer, body=json.dumps(change(answer.json())))
    page.wait_for_timeout(200)


def _routine_read(page) -> None:
    """The row's next routine read: the document shown again."""
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")


@pytest.mark.parametrize("first", ["wider", "older"])
def test_an_older_read_that_answers_late_neither_hides_a_pinned_name_nor_widens_again(
        far_desk, ui_contexts, first):
    _unpin_all(far_desk)
    page = ui_contexts(far_desk).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    held = _held_reads(page)
    page.goto("/m/ui/")
    _wait_held(page, held, 1)
    _let(page, held[0])
    expect(_agents(page).locator(".tile").first).to_be_visible()
    # A routine read goes out and is held; a pin of a name past the first read then asks
    # for one wider read, out beside it.
    _routine_read(page)
    _wait_held(page, held, 2)
    _pin(far_desk, FAR[0])
    _wait_held(page, held, 3)
    wide = len(FAR) + 1
    assert [_limit(route) for route in held] == [200, 200, wide]
    # The pins change while the wider read is out: the row takes them, and asks for no
    # second wider read.
    _pin(far_desk, FAR[1])
    _pin(far_desk, FAR[-1])
    _expect_tiles(page, [FAR[-1]])
    if first == "wider":
        _let(page, held[2])
        _expect_tiles(page, [FAR[0], FAR[1], FAR[-1]])
        _let(page, held[1])
    else:
        _let(page, held[1])
        page.wait_for_timeout(500)
        assert [_limit(route) for route in held] == [200, 200, wide]
        _let(page, held[2])
    page.wait_for_timeout(500)
    # The wider answer stands, whichever came first, and nothing more was read.
    _expect_tiles(page, [FAR[0], FAR[1], FAR[-1]])
    assert [_limit(route) for route in held] == [200, 200, wide]
    page.unroute(re.compile(r"/m/launcher/api/agents\?"))
    _unpin_all(far_desk)


def test_a_wider_read_asks_for_no_more_than_the_server_gives_and_a_refused_one_isnt_kept(
        far_desk, ui_contexts):
    _unpin_all(far_desk)
    _pin(far_desk, "nobody-has-this-name")
    page = ui_contexts(far_desk).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    held = _held_reads(page)
    page.goto("/m/ui/")
    _wait_held(page, held, 1)
    # The first read says a hundred thousand more names are left out.
    _let(page, held[0], change=lambda data: {**data, "more": 100_000, "total": len(data["agents"]) + 100_000})
    _wait_held(page, held, 2)
    # The wider read asks for the most the server gives, no more.
    assert [_limit(route) for route in held] == [200, 100_000]
    # Refused, it isn't the limit of the next read.
    _let(page, held[1], status=400)
    _routine_read(page)
    _wait_held(page, held, 3)
    assert [_limit(route) for route in held] == [200, 100_000, 200]
    # The same pins aren't read for again, though the name is still missing.
    _let(page, held[2], change=lambda data: {**data, "more": 100_000})
    page.wait_for_timeout(500)
    assert len(held) == 3, [_limit(route) for route in held]
    page.unroute(re.compile(r"/m/launcher/api/agents\?"))
    _unpin_all(far_desk)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_all_agents_with_a_long_name_and_a_pin_cuts_off_no_text(far_desk, ui_contexts, ui_clip_check, scheme):
    _unpin_all(far_desk)
    kit.session(far_desk).post(PIN_ACT, {"act": "add", "kind": "agent", "key": FAR[-3], "label": FAR[-3]})
    page = ui_contexts(far_desk).pages[0]
    page.set_viewport_size({"width": 1280, "height": 900})
    page.emulate_media(color_scheme=scheme)
    page.goto("/m/ui/")
    _expect_tiles(page, [FAR[-3]])
    view = _all_view(page)
    view.get_by_role("searchbox").fill("a-name-that")
    expect(view.get_by_role("button", name=f"Pin {LONG}", exact=True)).to_be_attached()
    view.get_by_role("searchbox").fill("far-2")
    expect(view.get_by_role("button", name=f"Unpin {FAR[-3]}", exact=True)).to_be_attached()
    view.get_by_role("searchbox").fill("")
    expect(view.get_by_role("button", name=f"Pin {LONG}", exact=True)).to_be_attached()
    ui_clip_check(page, widths=(390, 1280, 1920))
    _unpin_all(far_desk)


# --- what each row does -------------------------------------------------------------------

PREVIEW = "/m/launcher/api/preview"
PRESETS = "/m/launcher/api/presets"
#: A name of 120 characters with no space, which three presets start.
WIDE = ("one-name-with-no-space-that-three-presets-start-" * 3)[:120]
#: A single path segment wider than the prompt on a phone.
LONG_PLACE = "longfoldername" * 8
#: The launch of `drifter` that can run again, and the resume of it made after.
AGAIN, RESUMED = "again-drifter", "resumed-drifter"

ROW_PRESETS = """\
[seat.north]
harness = "claude"
identity = "shared-lead"
cwd = "{north}"

[seat.south]
harness = "claude"
model = "sonnet"
identity = "shared-lead"
cwd = "{south}"

[seat.planner]
harness = "claude"
identity = "planner"
cwd = "{north}"

[project.plan]
harness = "claude"
identity = "planner"
cwd = "{south}"

[project.crew]
harness = "claude"
identity = "night-lead"
cwd = "{north}"

[project.late]
harness = "claude"
identity = "night-lead"
cwd = "{south}"

[seat.east]
harness = "claude"
identity = "busy-lead"
cwd = "{north}"

[seat.west]
harness = "claude"
identity = "busy-lead"
cwd = "{south}"

[seat.wide]
harness = "claude"
identity = "{wide}"
cwd = "{north}"

[project.wide-a]
harness = "claude"
identity = "{wide}"
cwd = "{north}"

[project.wide-b]
harness = "claude"
identity = "{wide}"
cwd = "{south}"

[seat.walker]
identity = "walker"
cwd = "{gone}"

[project.kestrel]
cwd = "{gone}"

[child.mine]
from = "{child}"
hold_s = 30
"""


def _ships(root: Path, package: str, entry: str, text: str) -> str:
    """A distribution under `root` that ships the child presets of `text`."""
    site = root / package
    (site / package).mkdir(parents=True)
    (site / package / "__init__.py").write_text("")
    (site / package / "presets.toml").write_text(text)
    info = site / f"{package}-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {package.replace('_', '-')}\nVersion: 0.1.0\n")
    (info / "entry_points.txt").write_text(f"[moxi.launcher.presets]\n{entry} = {package}:presets.toml\n")
    return str(site)


@pytest.fixture(scope="module")
def helper_sites(tmp_path_factory):
    """Two distributions on a shell's site: one ships the helper `CHILD`, and both ship
    `clash`."""
    root = tmp_path_factory.mktemp("helper-sites")
    clash = CHILD_PRESET.replace(f"child.{CHILD}", "child.clash")
    return [_ships(root, "launcher_test_presets", "fixture", CHILD_PRESET + "\n" + clash),
            _ships(root, "launcher_test_presets_two", "second", clash)]


@pytest.fixture(scope="module")
def rows_desk(ui_shells, ui_shell_options, helper_sites):
    """A shell with every kind of row and helper, as the module's docstring lists them."""
    options = {**ui_shell_options, "site": [*ui_shell_options.get("site", []), *helper_sites]}
    shell = ui_shells(**options)
    home = Path(shell.env["HOME"])
    roots = {name: home / "work" / name for name in ("north", "south", "scribe")}
    for root in roots.values():
        root.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "scribe", "--root", str(roots["scribe"]), "--kind", "agent")
    assert done.returncode == 0, done.stdout + done.stderr
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(ROW_PRESETS.format(north=roots["north"].as_posix(), south=roots["south"].as_posix(),
                                       gone=(home / "gone").as_posix(), wide=WIDE, child=CHILD))
    me = kit.actor(shell)
    kit.seed(shell, AGAIN, identity="drifter", cwd=str(roots["north"]), by=me, target="headless",
             values={"sources": {}})
    kit.seed(shell, RESUMED, identity="drifter", cwd=str(roots["north"]), by=me, target="headless",
             values={"sources": {}}, resume_of=AGAIN)
    kit.seed(shell, "ended-nobody", identity="nobody", cwd=str(roots["north"]))
    kit.seed(shell, "live-busy", identity="busy-lead", live=True, cwd=str(roots["north"]))
    place_dir = home / "work" / LONG_PLACE
    place_dir.mkdir()
    kit.place(shell, "long-place", cwd=str(place_dir), at=kit.AHEAD)
    return shell


@pytest.fixture
def rows(rows_desk):
    """`rows_desk`, its presets put back as they were once the test ends."""
    file = presets.path(env=rows_desk.env)
    kept = file.read_bytes()
    yield rows_desk
    file.write_bytes(kept)


def _all_agents(shell, ui_contexts, width: int = 1440):
    """All agents on `shell`, opened by its address, at `width`."""
    page = ui_contexts(shell).pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/m/ui/#agents")
    view = _agents(page).get_by_role("region", name="All agents")
    expect(view).to_be_visible()
    return page, view


def _agent_row(view, name: str):
    return view.locator(f'tr[data-agent="{name}"]')


def _previewed(page) -> dict:
    """The body the box's button sends to the preview, which is answered as failed, so the
    press starts nothing."""
    sent: list[dict] = []

    def answer(route) -> None:
        sent.append(json.loads(route.request.post_data))
        route.fulfill(status=500, content_type="application/json", body="{}")

    page.route(f"**{PREVIEW}", answer)
    go = kit.home_prompt(page).locator(".go:not([disabled])")
    go.wait_for()
    go.click()
    for _ in range(200):
        if sent:
            break
        page.wait_for_timeout(50)
    page.unroute(f"**{PREVIEW}")
    assert sent, "the box sent no preview"
    return sent[0]


@pytest.mark.parametrize(("name", "label", "route", "key", "preset"), [
    ("shared-lead", "Start shared-lead from seat preset north", "box/seat/north", "seat", "north"),
    ("shared-lead", "Start shared-lead from seat preset south", "box/seat/south", "seat", "south"),
    ("shared-lead", "Start shared-lead", "box/seat/north", "seat", "north"),
    ("night-lead", "Start night-lead from project preset crew", "box/preset/crew:night-lead", "project_preset", "crew"),
    ("night-lead", "Start night-lead from project preset late", "box/preset/late:night-lead", "project_preset", "late"),
    ("night-lead", "Start night-lead", "box/preset/crew:night-lead", "project_preset", "crew"),
    ("planner", "Start planner from seat preset planner", "box/seat/planner", "seat", "planner"),
    ("planner", "Start planner from project preset plan", "box/preset/plan:planner", "project_preset", "plan"),
])
def test_each_preset_of_a_name_starts_its_own_and_a_project_preset_under_the_rows_name(
        rows, ui_contexts, name, label, route, key, preset):
    page, view = _all_agents(rows, ui_contexts)
    link = _agent_row(view, name).get_by_role("link", name=label, exact=True)
    expect(link).to_have_text("Start")
    expect(link).to_have_attribute("href", f"/m/ui/{route}")
    link.click()
    expect(page).to_have_url(re.compile(re.escape(f"/m/ui/{route}") + "$"))
    body = _previewed(page)
    other = "project_preset" if key == "seat" else "seat"
    assert body[key] == preset and other not in body, body
    if key == "project_preset":
        assert body["values"]["identity"] == name, body


@pytest.mark.parametrize(("name", "label", "route", "title"), [
    ("shared-lead", "Edit seat preset north", "box/edit-seat/north", "Seat preset north"),
    ("shared-lead", "Edit seat preset south", "box/edit-seat/south", "Seat preset south"),
    ("shared-lead", "Edit shared-lead", "box/edit-seat/north", "Seat preset north"),
    ("night-lead", "Edit project preset crew", "box/edit-preset/crew", "Project preset crew"),
    ("night-lead", "Edit project preset late", "box/edit-preset/late", "Project preset late"),
    ("planner", "Edit seat preset planner", "box/edit-seat/planner", "Seat preset planner"),
    ("planner", "Edit project preset plan", "box/edit-preset/plan", "Project preset plan"),
    ("kestrel-lead", "Edit kestrel-lead", "box/edit-preset/kestrel", "Project preset kestrel"),
    ("busy-lead", "Edit seat preset west", "box/edit-seat/west", "Seat preset west"),
])
def test_each_edit_opens_its_own_sheet_in_one_press(rows, ui_contexts, name, label, route, title):
    page, view = _all_agents(rows, ui_contexts)
    link = _agent_row(view, name).get_by_role("link", name=label, exact=True)
    expect(link).to_have_text("Edit")
    expect(link).to_have_attribute("href", f"/m/ui/{route}")
    link.click()
    sheet = kit.home_prompt(page).locator('[data-sheet=""]')
    expect(sheet.locator(".ph b")).to_have_text(title)
    expect(sheet.locator('[data-row="name"] input')).to_have_value(title.split()[-1])
    expect(page).to_have_url(re.compile(re.escape(f"/m/ui/{route}") + "$"))


def test_the_lines_of_a_running_name_have_edit_alone_and_a_dir_gone_has_no_start(rows, ui_contexts):
    _, view = _all_agents(rows, ui_contexts)
    busy = _agent_row(view, "busy-lead")
    expect(busy.locator("td.do").get_by_role("link")).to_have_text(["Open", "Edit"])
    expect(busy.locator("[data-twin]")).to_have_text(["settings from seat preset east", "also the seat preset west"])
    expect(busy.locator("[data-line]").get_by_role("link")).to_have_text(["Edit", "Edit"])
    walker = _agent_row(view, "walker")
    expect(walker.get_by_role("link")).to_have_text(["Edit"])
    # No two acts of a row have one name, and none is cut to an ellipsis.
    for name in ("shared-lead", "night-lead", "planner", "busy-lead", WIDE):
        names = _agent_row(view, name).get_by_role("link").evaluate_all(
            "all => all.map((one) => one.getAttribute('aria-label'))")
        assert len(names) >= 4 and len(set(names)) == len(names), names
    # An agent project with no preset and no launch starts on its name, which takes its place.
    scribe = _agent_row(view, "scribe").get_by_role("link")
    expect(scribe).to_have_text(["Start"])
    expect(scribe).to_have_attribute("href", "/m/ui/box/name/scribe")
    expect(scribe).to_have_attribute("title", re.compile("its own folder"))


def test_run_again_opens_the_box_on_the_launch_that_can_run_again_and_posts_nothing(rows, ui_contexts):
    page = ui_contexts(rows).pages[0]
    posted: list[str] = []
    page.on("request", lambda request: posted.append(request.url) if request.method == "POST" else None)
    with page.expect_response(lambda answer: AGENTS in answer.url) as read:
        page.goto("/m/ui/#agents")
    drifter = {row["name"]: row for row in read.value.json()["agents"]}["drifter"]
    # Its newest launch is a resume, which can't run again; the one before it can.
    assert (drifter["last_request"], drifter["again"]) == (RESUMED, AGAIN), drifter
    view = _agents(page).get_by_role("region", name="All agents")
    link = _agent_row(view, "drifter").get_by_role("link")
    expect(link).to_have_text(["Run again"])
    expect(link).to_have_accessible_name("Run again drifter")
    expect(link).to_have_attribute("href", f"/m/ui/box/again/{AGAIN}")
    link.click()
    expect(page).to_have_url(re.compile(rf"/m/ui/box/again/{AGAIN}$"))
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=again]")).to_be_visible()
    expect(piece.locator(".go")).to_contain_text("Run again")
    settled(page)
    assert posted == [], posted
    # A name only the log knows with no launch to run again starts on the name alone.
    page.goto("/m/ui/#agents")
    nobody = _agent_row(view, "nobody").get_by_role("link")
    expect(nobody).to_have_text(["Start"])
    expect(nobody).to_have_attribute("href", "/m/ui/box/name/nobody")
    expect(nobody).to_have_attribute("title", re.compile("name only"))


def _sideways(page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def test_at_390_px_every_act_can_be_pressed_and_nothing_scrolls_sideways_or_is_cut(rows, ui_contexts, ui_clip_check):
    page, view = _all_agents(rows, ui_contexts, width=390)
    page.set_viewport_size({"width": 390, "height": 844})
    place = kit.home_prompt(page).get_by_role("button", name=re.compile(LONG_PLACE))
    expect(place).to_contain_text(LONG_PLACE)
    scroll_width, client_width, name_lines = place.evaluate(
        """(button, name) => {
            const nodes = document.createTreeWalker(button, NodeFilter.SHOW_TEXT);
            for (let node = nodes.nextNode(); node; node = nodes.nextNode()) {
                const start = node.textContent.indexOf(name);
                if (start === -1) continue;
                const range = document.createRange();
                range.setStart(node, start);
                range.setEnd(node, start + name.length);
                const lines = new Set(Array.from(range.getClientRects(), rect => rect.top));
                return [button.scrollWidth, button.clientWidth, lines.size];
            }
            throw new Error(`Place name text not found: ${name}`);
        }""", LONG_PLACE)
    assert scroll_width <= client_width, (scroll_width, client_width)
    assert name_lines > 1, name_lines
    wide = _agent_row(view, WIDE)
    expect(wide.locator(".name")).to_have_text(WIDE)
    expect(wide.locator("[data-twin]")).to_have_text(
        ["settings from seat preset wide", "also the project preset wide-a", "also the project preset wide-b"])
    expect(view.locator(f'tr[data-helper="{CHILD}"]').get_by_role("link")).to_have_text(["Copy", "Edit"])
    links = view.get_by_role("link")
    count = links.count()
    assert count >= 30, count
    for at in range(count):
        link = links.nth(at)
        link.scroll_into_view_if_needed()
        box = link.bounding_box()
        assert box is not None and box["x"] >= 0 and box["x"] + box["width"] <= 390, (link.get_attribute("aria-label"), box)
        link.click(trial=True)
    assert _sideways(page) <= 0
    ui_clip_check(page, widths=(390,))
    assert _sideways(page) <= 0


#: All agents' three states for the render test, each with the address it is shot at: all
#: three open All agents whole, and each has a name of its own among the shots.
STATES = {"rows": "#agents?rows", "none": "#agents?none", "unread": "#agents?unread"}


@pytest.fixture(scope="module")
def bare_desks(ui_shells, ui_shell_options, helper_sites):
    """Two shells with no agent, each with the shipped helpers: `none` as it is, and `unread`
    with a launch log whose names can't be read, so `/api/agents` says its read failed, as
    does every other read of that log on the shell's Home."""
    options = {**ui_shell_options, "site": [*ui_shell_options.get("site", []), *helper_sites]}
    desks = {"none": ui_shells(**options), "unread": ui_shells(**options)}
    with kit.launch_log(desks["unread"]) as conn:
        conn.execute("ALTER TABLE launches RENAME COLUMN identity TO identity_gone")
    return desks


@pytest.fixture
def bare(bare_desks, request):
    """One of `bare_desks`, with no presets file once the test ends."""
    shell = bare_desks[request.param]
    yield shell
    presets.path(env=shell.env).unlink(missing_ok=True)


@pytest.mark.parametrize("bare", ["none", "unread"], indirect=True)
def test_with_no_agent_or_the_agents_unread_all_agents_opens_and_makes_a_helper_and_a_project_preset(
        bare, ui_contexts, request):
    state = request.node.callspec.params["bare"]
    page = ui_contexts(bare).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto("/m/ui/")
    agents = _agents(page)
    words = "No agents yet." if state == "none" else "The agents could not be read."
    expect(agents.locator(".row, .quiet").get_by_text(words).first).to_be_visible()
    # The link stands with no number, and opens All agents.
    opener = agents.get_by_role("button", name="All agents", exact=True)
    expect(opener).to_have_attribute("aria-expanded", "false")
    opener.click()
    view = agents.get_by_role("region", name="All agents")
    expect(view.locator("[data-no-agents]" if state == "none" else "[data-agents-unread]")).to_have_text(words)
    expect(view.get_by_role("searchbox")).to_have_count(0)
    expect(view.locator("table.agents")).to_have_count(0)
    expect(view.get_by_role("heading", name="Helpers")).to_be_visible()
    expect(view.locator(f'tr[data-helper="{CHILD}"]').get_by_role("link")).to_have_text(["Copy", "Edit"])
    # A name two modules ship has no act, and says why.
    clash = view.locator('tr[data-helper="clash"]')
    expect(clash).to_contain_text("conflict")
    expect(clash.get_by_role("link")).to_have_count(0)
    # A helper is made from there.
    piece = kit.home_prompt(page)
    new_helper = view.get_by_role("link", name="New helper", exact=True)
    expect(new_helper).to_have_attribute("href", "/m/ui/box/new/helper")
    new_helper.click()
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text("New child preset")
    sheet.get_by_label("Preset name").fill("fresh")
    sheet.get_by_label("Start from", exact=True).select_option(CHILD)
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    file = presets.path(env=bare.env)
    assert tomllib.loads(file.read_text())["child"]["fresh"]["from"] == CHILD
    # And a project preset.
    new_preset = view.get_by_role("link", name="New project preset", exact=True)
    expect(new_preset).to_have_attribute("href", "/m/ui/box/new/project-preset")
    new_preset.click()
    sheet = piece.locator('[data-sheet=""]')
    expect(sheet.locator(".ph b")).to_have_text("New project preset")
    sheet.locator('[data-row="name"] input').fill("made")
    sheet.get_by_role("button", name="Create preset").click()
    expect(sheet).to_have_count(0)
    assert "made" in tomllib.loads(file.read_text())["project"]
    # All agents is still open, on the box's address.
    expect(view).to_be_visible()
    assert "/m/ui/box/new/project-preset" in page.url
    # The helper made shows at the foot once the pointer comes back into All agents.
    page.mouse.move(2, 2)
    view.get_by_role("heading", name="Helpers").hover()
    expect(view.locator('tr[data-helper="fresh"]')).to_contain_text(f"from {CHILD}", timeout=15_000)


def test_when_the_helpers_cant_be_read_the_foot_says_so_and_both_new_links_stand(rows, ui_contexts):
    page = ui_contexts(rows).pages[0]
    page.route(f"**{PRESETS}", lambda route: route.fulfill(status=500, content_type="application/json", body="{}"))
    page.goto("/m/ui/#agents")
    view = _agents(page).get_by_role("region", name="All agents")
    expect(view.locator("[data-helpers-unread]")).to_have_text("The helpers could not be read.")
    expect(view.locator("tr[data-helper]")).to_have_count(0)
    expect(view.get_by_role("link", name="New helper", exact=True)).to_be_visible()
    expect(view.get_by_role("link", name="New project preset", exact=True)).to_be_visible()
    expect(_agent_row(view, "planner")).to_be_visible()
    page.unroute(f"**{PRESETS}")


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("state", list(STATES))
def test_all_agents_with_every_kind_of_row_and_helper_with_none_and_unread_cuts_off_no_text(
        rows_desk, bare_desks, ui_contexts, ui_render, state):
    shell = rows_desk if state == "rows" else bare_desks[state]
    page = ui_contexts(shell).pages[0]
    page.goto(f"/m/ui/{STATES[state]}")
    view = _agents(page).get_by_role("region", name="All agents")
    expect(view.locator(f'tr[data-helper="{CHILD}"]')).to_be_visible()
    if state == "rows":
        expect(kit.home_prompt(page).get_by_role("button", name=re.compile(LONG_PLACE))).to_be_visible()
        for name in ("shared-lead", "night-lead", "planner", "busy-lead", "drifter", "nobody", "scribe", "walker",
                     "kestrel-lead", WIDE):
            expect(_agent_row(view, name)).to_have_count(1)
        # A helper of the user's own, one a module ships and one two modules ship.
        for name, acts in (("mine", ["Edit"]), (CHILD, ["Copy", "Edit"]), ("clash", [])):
            expect(view.locator(f'tr[data-helper="{name}"]').get_by_role("link")).to_have_text(acts)
    else:
        expect(view.locator("[data-no-agents]" if state == "none" else "[data-agents-unread]")).to_be_visible()
    ui_render(page, module="ui", route=STATES[state], fixed_text=True)


#: A project preset a queue lane uses, and the lane.
QUEUE_PRESETS = """\
[project.dusk-queue]
harness = "codex"
cwd = {root}

[rotation.dusk]
harness = "codex"
preset = "project.dusk-queue"
max_running = 1
"""


@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_all_agents_with_a_launch_the_queue_made_beside_one_by_hand_lists_only_the_one_by_hand(
        ui_shells, ui_shell_options, ui_contexts, ui_render):
    shell = ui_shells(**ui_shell_options)
    root = Path(shell.env["HOME"]) / "work" / "dusk"
    root.mkdir(parents=True, exist_ok=True)
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(QUEUE_PRESETS.format(root=toml_string(root.as_posix())))
    me = kit.actor(shell)
    through = {"preset_kind": "project", "preset_name": "dusk-queue", "cwd": str(root), "by": me,
               "harness": "codex", "target": "headless"}
    kit.seed(shell, "by-the-queue", identity="dusk-queue-helper", values={waiter.QUEUED: True}, **through)
    kit.seed(shell, "by-hand", identity="dusk-queue-lead", values={waiter.QUEUED: False}, **through)
    route = "#agents?queued"
    page = ui_contexts(shell).pages[0]
    page.goto(f"/m/ui/{route}")
    view = _agents(page).get_by_role("region", name="All agents")
    expect(view).to_be_visible()
    # The name launched by hand through the lane's setup is listed; the queue's is not.
    expect(_agent_row(view, "dusk-queue-lead")).to_have_count(1)
    expect(_agent_row(view, "dusk-queue-helper")).to_have_count(0)
    expect(view.locator("tr[data-agent]")).to_have_count(1)
    ui_render(page, module="ui", route=route)
