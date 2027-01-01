"""The place menu in Home's box reached in a browser, through a real shell that starts the
launcher's real page server: every kind of place and an agent picked with the keys alone,
each reaching the preview; a running agent's `Open`, to this launcher's launch or to the
session comms' roster names for a seat a session this launcher did not start holds, and
none where no session is known; the groups an install without projects, notes or comms
can't fill left out; a failed read of the agents or of the places said in its group, with
every other place still picked; a long folder and a long agent's name cut off nothing and
scroll nothing sideways at any width; and the render test of the box and its menu.

Every shell here runs the fake slots in slots' place and a fake `claude` first on its
`PATH`, so no launch starts a real session. A test that only needs the preview's body
fails the preview's request, so nothing launches.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the place menu is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
AGENTS = "/m/launcher/api/agents"
PLACES = "/m/launcher/api/places"
AGENT_NAMES = "/m/launcher/api/agent-names"
ROSTER = "/m/comms/api/roster"

#: Three seats, each its own agent.
PRESETS = """\
[seat.planner]
harness = "claude"
identity = "plan-lead"
project = "proj-a"

[seat.critic]
harness = "claude"
identity = "critic-one"

[seat.builder-1]
harness = "claude"
identity = "builder-1"
"""

#: The session holding `critic-one` that this launcher did not start, as comms' roster names it.
HELD_SESSION = "7a1d3c5e-held-outside"


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    with kit.first_on_path(harness.bin):
        yield


def started(ui_shells, tmp_path_factory, **options):
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(placed=2, slots=kit.free(2))
    return ui_shells(**fake.options(), **options)


def root(shell, name: str) -> Path:
    found = Path(shell.env["HOME"]) / "work" / name
    found.mkdir(parents=True, exist_ok=True)
    return found


def add_project(shell, key: str, kind: str = "project") -> Path:
    where = root(shell, key)
    done = shell.moxi("projects", "add", key, "--root", str(where), "--kind", kind)
    assert done.returncode == 0, done.stdout + done.stderr
    return where


def write_presets(shell, text: str) -> None:
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory, on_path):
    """A shell with two projects, an agent home, a topic, a kept inbox folder and three seats,
    whose user launched in a folder under the home folder last and in `proj-a` before it."""
    shell = started(ui_shells, tmp_path_factory)
    inside = add_project(shell, "proj-a")
    add_project(shell, "proj-b")
    add_project(shell, "desk-agent", "agent")
    done = shell.moxi("projects", "add", "gardening", "--kind", "topic", "--create")
    assert done.returncode == 0, done.stdout + done.stderr
    done = shell.moxi("notes", "inbox", "add", "2026-11-20-tax-forms")
    assert done.returncode == 0, done.stdout + done.stderr
    write_presets(shell, PRESETS)
    kit.place(shell, "reach-project", cwd=str(inside), project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    kit.place(shell, "reach-folder", cwd=str(root(shell, "notes")), at="2098-01-01T10:00:00.000000Z")
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def face(piece):
    return piece.locator(".where .face")


def focused(locator) -> bool:
    return locator.evaluate("element => element.matches(':focus')")


#: The element that has the focus, followed into shadow roots, as a short line.
FOCUSED = """() => {
  const parts = [];
  for (let at = document.activeElement; at; at = at.shadowRoot?.activeElement ?? null) {
    const label = at.getAttribute('aria-label');
    parts.push(at.localName + (at.id ? `#${at.id}` : '') + (at.classList.length ? `.${[...at.classList].join('.')}` : '')
               + (label ? `[${label.slice(0, 40)}]` : ''));
  }
  return parts.join(' > ');
}"""


def tab_to(page, locator, most: int = 16, *, back: bool = False) -> None:
    """Tab on, or back with `back`, from where the focus is until `locator` has it; failing,
    it names the element that had the focus before the first press and after each."""
    seen = [page.evaluate(FOCUSED)]
    for _ in range(most):
        if focused(locator):
            return
        page.keyboard.press("Shift+Tab" if back else "Tab")
        seen.append(page.evaluate(FOCUSED))
    assert focused(locator), f"Tab never reached {locator}; the focus went " + " | ".join(seen)


def open_by_keys(page, piece, *, back: bool = False):
    """The place menu opened with the keys alone: Tab from the box to the button, or back to
    it from after it with `back`, then Enter."""
    tab_to(page, face(piece), back=back)
    page.keyboard.press("Enter")
    menu = piece.locator('[data-menu="where"]')
    expect(menu).to_be_visible()
    expect(menu.locator(".find")).to_be_focused()
    return menu


def arrow_to(page, menu, place: str, most: int = 40) -> None:
    """The up or down arrow pressed until the row `place` is the active one."""
    active = menu.locator(".prow.act")
    for _ in range(most):
        order = menu.locator(".prow").evaluate_all("rows => rows.map((row) => row.dataset.place)")
        now = active.get_attribute("data-place") if active.count() == 1 else None
        if now == place:
            return
        ahead = now is None or order.index(place) > order.index(now)
        page.keyboard.press("ArrowDown" if ahead else "ArrowUp")
    expect(active).to_have_attribute("data-place", place)


def previewed(page, piece) -> dict:
    """The launch button pressed with Enter; the body the piece sends to be previewed. The
    preview's request fails, so nothing launches."""
    page.route(f"**{PREVIEW}", lambda route: route.abort())
    try:
        go = piece.locator(".go")
        expect(go).to_be_enabled()
        with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
            go.focus()
            page.keyboard.press("Enter")
        return json.loads(sent.value.post_data)
    finally:
        page.unroute(f"**{PREVIEW}")


# --- the keys alone -------------------------------------------------------------------------

@pytest.mark.parametrize(("place", "word", "sent"), [
    ("key:proj-b", "Project", {"project": "proj-b"}),
    ("key:gardening", "Topic", {"project": "gardening"}),
    ("inbox:2026-11-20-tax-forms", "One-off", {"cwd": "/inbox/2026-11-20-tax-forms"}),
    ("new-inbox", "One-off", {"inbox": None}),
    ("scratch", "Scratch", {"scratch": "true"}),
    ("folder:~/work/notes", "Folder", {"cwd": "work/notes"}),
    ("agent:desk-agent", "Agent", {"project": "desk-agent"}),
    ("agent:plan-lead", "Project", {"project": "proj-a"}),
])
def test_every_kind_of_place_is_picked_with_the_keys_alone_and_reaches_the_preview(page, place, word, sent):
    piece = kit.open_home(page)
    expect(piece.locator("textarea")).to_be_focused()
    page.keyboard.type("look at the tree")
    menu = open_by_keys(page, piece)
    expect(face(piece)).to_have_attribute("aria-expanded", "true")
    # A row past a group's cut is reached by Tab to its `more` row and Enter.
    if menu.locator(f'.prow[data-place="{place}"]').count() == 0:
        group = menu.locator(".group", has=menu.locator(".more[data-more]"))
        tab_to(page, group.locator(".more[data-more]").first)
        page.keyboard.press("Enter")
        expect(menu.locator(".find")).to_be_focused()
    arrow_to(page, menu, place)
    page.keyboard.press("Enter")
    expect(menu).to_have_count(0)
    expect(piece.locator(".where")).to_have_attribute("data-word", word)
    expect(face(piece)).to_have_attribute("aria-expanded", "false")
    expect(piece.locator("textarea")).to_be_focused()
    body = previewed(page, piece)
    for key, value in sent.items():
        if key == "cwd":
            assert body["values"]["cwd"].endswith(value), body
        elif value is None:
            assert body["values"].get(key), body
        else:
            assert body["values"][key] == value, body
    if place == "agent:plan-lead":
        assert body["seat"] == "planner", body


def test_a_typed_dir_is_picked_with_the_keys_alone_and_escape_gives_the_focus_back(page, shell):
    piece = kit.open_home(page)
    menu = open_by_keys(page, piece)
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    expect(face(piece)).to_be_focused()
    page.keyboard.press("Enter")
    expect(menu).to_be_visible()
    page.keyboard.type("~/work/proj-b")
    expect(menu.locator(".prow.act")).to_have_attribute("data-place", "typed:~/work/proj-b")
    page.keyboard.press("Enter")
    expect(menu).to_have_count(0)
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    body = previewed(page, piece)
    assert body["values"]["cwd"] == "~/work/proj-b" and "project" not in body["values"], body
    # `Another folder` with the keys: Tab to it from the find field, then Enter asks for a path.
    menu = open_by_keys(page, piece, back=True)
    tab_to(page, menu.locator("[data-another]"))
    page.keyboard.press("Enter")
    expect(menu.locator(".find")).to_be_focused()
    expect(menu.locator(".find")).to_have_attribute("placeholder", "Type a folder path")


# --- a running agent ------------------------------------------------------------------------

NAMES = {"state": "up", "detail": None, "comms": True, "checked": True, "projects": [], "seats": [
    {"preset": "builder-1", "identity": "builder-1", "state": "running"},
    {"preset": "critic", "identity": "critic-one", "state": "running"},
    {"preset": "planner", "identity": "plan-lead", "state": "free"},
]}


def roster(*rows: dict) -> dict:
    """comms' `/api/roster` answer holding `rows`, each a live name with its harness and
    session over the fields Home doesn't read."""
    return {"state": "up", "detail": None, "now": 1.0, "today": "2098-01-01", "waiting": [], "rows": [
        {"name": row["qualified"], "scope": None, "live": True, "kind": None, "module": None, "tier": None,
         "adapter": "claude-shim", "directors": [], "policy_directors": [], "bound_at": 1.0, "awaiting": [],
         "cache": None, "holder": None, "via": None, **row} for row in rows]}


def give(page, path: str, value: dict) -> None:
    page.route(f"**{path}", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(value)))


def test_a_running_agent_opens_its_launch_or_the_session_comms_names_and_is_still_picked(page, shell):
    kit.seed(shell, "reach-builder", live=True, slot="3", identity="builder-1")
    give(page, AGENT_NAMES, NAMES)
    give(page, ROSTER, roster({"qualified": "critic-one", "harness": "claude", "session_id": HELD_SESSION}))
    there = f"/m/sessions/claude/{HELD_SESSION}"
    previews: list[str] = []
    page.on("request", lambda request: previews.append(request.url) if PREVIEW in request.url else None)
    try:
        piece = kit.open_home(page)
        menu = open_by_keys(page, piece)
        agents = menu.locator('.group[data-group="agent"]')
        # This launcher's launch holds builder-1: running, with Open.
        builder = agents.locator('.prow[data-place="agent:builder-1"]')
        expect(builder).to_have_attribute("data-running", "true")
        expect(builder.locator(".run")).to_have_text("running")
        expect(builder.get_by_role("link", name="Open builder-1")).to_be_visible()
        # A session this launcher did not start holds critic-one: running, Open to that session.
        critic = agents.locator('.prow[data-place="agent:critic-one"]')
        expect(critic).to_have_attribute("data-running", "true")
        expect(critic.get_by_role("link", name="Open critic-one")).to_have_attribute("href", there)
        planner = agents.locator('.prow[data-place="agent:plan-lead"]')
        expect(planner).to_have_attribute("data-running", "false")
        expect(planner.locator("[data-act]")).to_have_count(0)
        # Picked, it is still a pick: its seat goes on, and nothing is sent.
        arrow_to(page, menu, "agent:critic-one")
        page.keyboard.press("Enter")
        expect(menu).to_have_count(0)
        expect(piece.locator('[data-item="seat-preset"] button.pre')).to_contain_text("critic")
        # Shift+Enter on it opens that session in sessions.
        menu = open_by_keys(page, piece)
        arrow_to(page, menu, "agent:critic-one")
        page.keyboard.press("Shift+Enter")
        expect(page).to_have_url(re.compile(f"{re.escape(there)}$"))
        assert previews == [], previews
    finally:
        kit.end(shell, "reach-builder")


def test_a_running_agent_no_session_is_known_for_has_no_open(page):
    give(page, AGENT_NAMES, NAMES)
    give(page, ROSTER, roster())
    piece = kit.open_home(page)
    menu = open_by_keys(page, piece)
    critic = menu.locator('.prow[data-place="agent:critic-one"]')
    expect(critic).to_have_attribute("data-running", "true")
    expect(critic.locator("[data-act]")).to_have_count(0)
    # Shift+Enter on it neither opens nor picks anything.
    arrow_to(page, menu, "agent:critic-one")
    page.keyboard.press("Shift+Enter")
    expect(menu).to_be_visible()
    page.keyboard.press("Enter")
    expect(menu).to_have_count(0)
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_contain_text("critic")


# --- what an install lacks, and a failed read ------------------------------------------------

@pytest.fixture(scope="module")
def bare(ui_shells, tmp_path_factory, on_path):
    """A shell that lists neither projects, notes nor comms, with one seat and one place."""
    shell = started(ui_shells, tmp_path_factory, leave_out=["projects", "notes", "comms"])
    write_presets(shell, '[seat.solo]\nharness = "claude"\n')
    kit.place(shell, "bare-place", cwd=str(root(shell, "notes")), at="2098-01-01T10:00:00.000000Z")
    return shell


def test_without_projects_notes_or_comms_the_groups_that_cant_be_filled_are_left_out(bare, ui_contexts):
    page = ui_contexts(bare).pages[0]
    piece = kit.open_home(page)
    menu = open_by_keys(page, piece)
    expect(menu.locator(".group .gh")).to_have_text(["Agents", "Neither"])
    expect(menu.locator('.group[data-group="agent"] .prow')).to_have_attribute("data-place", "agent:solo")
    assert menu.locator('.group[data-group="neither"] .prow .nm').all_inner_texts() == ["Scratch", "~/work/notes"]
    arrow_to(page, menu, "agent:solo")
    page.keyboard.press("Enter")
    body = previewed(page, piece)
    assert body["seat"] == "solo" and "project" not in body["values"], body


def test_a_failed_read_of_the_agents_leaves_every_place_pickable_agent_homes_too(page):
    page.route(f"**{AGENTS}", lambda route: route.fulfill(status=500, content_type="application/json", body="{}"))
    piece = kit.open_home(page)
    menu = open_by_keys(page, piece)
    expect(menu.locator(".group .gh")).to_have_text(["Agents", "Projects", "Topics", "Inbox", "Neither"])
    agents = menu.locator('.group[data-group="agent"]')
    expect(agents.locator("[data-unread]")).to_have_text("The agents could not be read.")
    expect(agents.locator(".prow")).to_have_attribute("data-place", "key:desk-agent")
    arrow_to(page, menu, "key:desk-agent")
    page.keyboard.press("Enter")
    expect(piece.locator(".where")).to_have_attribute("data-word", "Agent")
    body = previewed(page, piece)
    assert body["values"]["project"] == "desk-agent", body


def test_a_failed_read_of_the_projects_is_said_in_their_groups_and_the_rest_is_pickable(page):
    def answer(route):
        found = route.fetch().json()
        found.update(listed=[], unread="projects can't be read: the store is locked")
        route.fulfill(status=200, content_type="application/json", body=json.dumps(found))

    page.route(f"**{PLACES}", answer)
    piece = kit.open_home(page)
    menu = open_by_keys(page, piece)
    expect(menu.locator(".group .gh")).to_have_text(["Agents", "Projects", "Topics", "Inbox", "Neither"])
    for group in ("project", "topic"):
        said = menu.locator(f'.group[data-group="{group}"] [data-unread]')
        expect(said).to_have_text("projects can't be read: the store is locked")
    expect(menu.locator('.group[data-group="inbox"] .prow')).to_have_count(2)
    arrow_to(page, menu, "scratch")
    page.keyboard.press("Enter")
    body = previewed(page, piece)
    assert body["values"]["scratch"] == "true", body


# --- room -----------------------------------------------------------------------------------

#: A folder path of 120 characters, and an agent's name of 120 with no space in it.
LONG_DIR = ("/srv/" + "/".join(["a-folder-with-a-long-name"] * 5))[:112] + "/the-end"
LONG_NAME = "n" * 120


@pytest.fixture(scope="module")
def long_shell(ui_shells, tmp_path_factory, on_path):
    shell = started(ui_shells, tmp_path_factory)
    add_project(shell, "proj-a")
    write_presets(shell, f'[seat.{LONG_NAME}]\nharness = "claude"\nproject = "proj-a"\n')
    kit.place(shell, "long-place", cwd=LONG_DIR, at="2098-01-01T10:00:00.000000Z")
    return shell


#: Home's Agents row on the desk, another piece, which writes a long name short.
AGENTS_ROW = "moxi-launcher-agents >"


def nothing_cut(page, width: int, height: int, *, toggle_band: bool = True) -> None:
    """The clipped-text check at `width`, Home's Agents row left out."""
    read = browser.read_clipped(page, widths=[width], height=height, toggle_band=toggle_band)
    cut = [found for one in read for found in one["found"] if AGENTS_ROW not in str(found)]
    assert cut == [], cut


def test_the_names_are_long_enough(long_shell):
    assert len(LONG_DIR) == 120 and len(LONG_NAME) == 120 and " " not in LONG_NAME


@pytest.mark.parametrize("width", [390, 1280, 1440, 1920])
def test_a_long_dir_and_a_long_name_cut_off_nothing_and_scroll_nothing_sideways(
        long_shell, ui_contexts, ui_width_check, width):
    height = 844 if width < 768 else 900
    page = ui_contexts(long_shell, viewport={"width": width, "height": height}).pages[0]
    piece = kit.open_home(page)
    expect(face(piece)).to_have_attribute("title", LONG_DIR)
    expect(face(piece)).to_have_attribute("aria-label", f"Where it works: Folder {LONG_DIR}")
    nothing_cut(page, width, height)
    ui_width_check(page, width=width, height=height)
    # The clipped-text check presses the shell's band button in the top line, which keeps
    # the focus; the keys start from the box, as a person typing in it does.
    piece.locator("textarea").focus()
    menu = open_by_keys(page, piece)
    expect(menu.locator(f'.prow[data-place="agent:{LONG_NAME}"] .nm')).to_have_text(LONG_NAME)
    nothing_cut(page, width, height, toggle_band=False)
    ui_width_check(page, width=width, height=height)
    if width == 390:
        # Every row and control of the menu can be pressed.
        controls = menu.locator(".prow, button:visible, a:visible, input")
        assert controls.count() >= 8
        for index in range(controls.count()):
            controls.nth(index).click(trial=True)
    menu.locator(f'.prow[data-place="agent:{LONG_NAME}"]').click()
    expect(face(piece)).to_have_attribute("aria-label", f"Where it works: Project proj-a, agent {LONG_NAME}")
    nothing_cut(page, width, height)
    ui_width_check(page, width=width, height=height)


# --- the render test ------------------------------------------------------------------------

@pytest.mark.render
@pytest.mark.timeout(900, method="thread")
def test_the_box_and_its_place_menu_render_whole(shell, ui_contexts, ui_render, tmp_path):
    shots: list[str] = []

    def shoot(page, state: str, width: int, scheme: str) -> None:
        shot = tmp_path / f"place-{state}-{width}-{scheme}.png"
        page.screenshot(path=str(shot))
        shots.append(str(shot))

    for scheme in ("light", "dark"):
        for width in (390, 1280, 1440, 1920):
            height = 844 if width < 768 else 900
            page = ui_contexts(shell, viewport={"width": width, "height": height}, color_scheme=scheme).pages[0]
            piece = kit.open_home(page)
            shoot(page, "box", width, scheme)
            face(piece).click()
            menu = piece.locator('[data-menu="where"]')
            expect(menu.locator(".find")).to_be_focused()
            shoot(page, "menu", width, scheme)
            menu.locator(".find").fill("proj")
            expect(menu.locator(".group .gh")).to_have_text(["Agents", "Projects"])
            shoot(page, "search", width, scheme)
            page.keyboard.press("Escape")
            expect(menu).to_have_count(0)
            if width == 1280:
                piece.locator(".opt").click()
                expect(piece.get_by_role("complementary", name="Options")).to_be_visible()
                face(piece).click()
                expect(menu.locator(".find")).to_be_focused()
                shoot(page, "options", width, scheme)
                page.keyboard.press("Escape")
                if scheme == "light":
                    ui_render(page, module="ui", route="box/seat/critic")
            page.close()
    assert len(shots) == 26
