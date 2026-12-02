"""A project preset's names and the seats comms says are held, in Home's palettes and under
its box, in a browser: the Project palette's `Next name` column with `next <name>` on each
row; the Names line under the box while a project preset is picked, gone once none is; a
seat whose name only comms says a session holds, `running` with no `Launch`, the line
saying a session this launcher did not start holds it, counted as running, and its seat
line under the box, with `Open` to that session in sessions where comms' roster names it
and none where it doesn't; a seat a launch of the launcher holds keeping `Open` — on a
full install, at 1280 and 390 px. comms' answers are given to the page through
`/api/agent-names` and comms' `/api/roster`, but for one read the real route answers.

A small install (ui and the launcher only: no comms or projects) draws no column, no
Names line and no comms-held seat, and the button names no name.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from moxi import modules
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

AGENT_NAMES = "/m/launcher/api/agent-names"
ROSTER = "/m/comms/api/roster"
DESK = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}

PRESETS = """\
[project.kestrel]
project = "kestrel"
harness = "claude"
model = "sonnet"

[project.atlas]
project = "atlas"
harness = "claude"

[seat.planner]
identity = "plan-lead"
home = "kestrel"

[seat.builder-1]
identity = "builder-1"
home = "kestrel"

[seat.critic]
identity = "critic-one"
home = "kestrel"
"""

NAMES = {
    "state": "up", "detail": None, "comms": True, "checked": True,
    "projects": [
        {"preset": "atlas", "next": "atlas-lead", "then": "atlas-helper", "names": [
            {"name": "atlas-lead", "state": "next", "source": "lead"},
            {"name": "atlas-helper", "state": "then", "source": "pattern"}]},
        {"preset": "kestrel", "next": "kestrel-helper", "then": "kestrel-worker-1", "names": [
            {"name": "kestrel-lead", "state": "running", "source": "lead"},
            {"name": "kestrel-helper", "state": "next", "source": "pattern"},
            {"name": "kestrel-worker-1", "state": "then", "source": "pattern"}]},
    ],
    "seats": [
        {"preset": "builder-1", "identity": "builder-1", "state": "running"},
        {"preset": "critic", "identity": "critic-one", "state": "free"},
        {"preset": "planner", "identity": "plan-lead", "state": "running"},
    ],
}

#: The session holding `plan-lead` that the launcher did not start, as comms' roster names it.
HELD_SESSION = "5f0c2a9e-held-outside"


def roster(*rows: dict) -> dict:
    """comms' `/api/roster` answer holding `rows`, each a live name with its harness and
    session over the fields Home doesn't read."""
    return {"state": "up", "detail": None, "now": 1.0, "today": "2098-01-01", "waiting": [], "rows": [
        {"name": row["qualified"], "scope": None, "live": True, "kind": None, "module": None, "tier": None,
         "adapter": "claude-shim", "directors": [], "policy_directors": [], "bound_at": 1.0, "awaiting": [],
         "cache": None, "holder": None, "via": None, **row} for row in rows]}


def give_roster(page, value: dict) -> None:
    page.route(f"**{ROSTER}", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(value)))


SMALL_PRESETS = """\
[project.kestrel]
cwd = "/tmp"
harness = "claude"

[seat.planner]
identity = "plan-lead"
"""

HELD = "held by a session this launcher did not start"


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    with kit.first_on_path(harness.bin):
        yield


@pytest.fixture(scope="module")
def module_fake(tmp_path_factory):
    return kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))


def write_presets(shell, text: str) -> None:
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.fixture(scope="module")
def shell(ui_shells, module_fake, on_path):
    """Full install with the projects `kestrel` and `atlas`, their project presets and three
    seats, opening on `kestrel`."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    shell = ui_shells(**module_fake.options())
    roots = {}
    for key in ("kestrel", "atlas"):
        roots[key] = Path(shell.env["HOME"]) / "work" / key
        roots[key].mkdir(parents=True, exist_ok=True)
        done = shell.moxi("projects", "add", key, "--root", str(roots[key]))
        assert done.returncode == 0, done.stdout + done.stderr
    write_presets(shell, PRESETS)
    kit.place(shell, "place-kestrel", cwd=str(roots["kestrel"]), project_key="kestrel",
              at="2098-01-01T09:00:00.000000Z")
    return shell


@pytest.fixture(scope="module")
def small(ui_shells, tmp_path_factory, on_path):
    """ui and the launcher alone, every other module neither listed nor importable."""
    gone = [found.name for found in modules.scan() if found.name not in ("ui", "launcher")]
    site = kit.left_out(tmp_path_factory.mktemp("small-site"), *gone)
    shell = ui_shells(site=[str(site)], leave_out=gone)
    write_presets(shell, SMALL_PRESETS)
    return shell


@pytest.fixture(params=[DESK, PHONE], ids=["1280", "390"])
def size(request):
    return request.param


@pytest.fixture
def page(shell, module_fake, ui_contexts, size):
    """Home on the full install at `size`, comms' answer given through `/api/agent-names`."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    page = ui_contexts(shell, viewport=size).pages[0]
    page.route(f"**{AGENT_NAMES}", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(NAMES)))
    give_roster(page, roster({"qualified": "plan-lead", "harness": "claude", "session_id": HELD_SESSION}))
    return page


def palette(piece, kind: str):
    return piece.locator(f'[data-menu="{"projects" if kind == "project" else "seats"}"]')


def open_palette(piece, kind: str):
    piece.locator(f'.where [data-item="{kind}-preset"] button.pre').click()
    menu = palette(piece, kind)
    expect(menu).to_be_visible()
    return menu


def pick(piece, kind: str, key: str) -> None:
    open_palette(piece, kind).locator(f'.pr[data-preset="{key}"]').click()
    expect(palette(piece, kind)).to_have_count(0)


def test_the_project_palette_names_each_presets_next_name(page, ui_width_check, size):
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    expect(menu.locator(".psub")).to_have_text("a launch takes the project's next free name")
    expect(menu.locator('.pr[data-preset="project:kestrel"] .nx')).to_have_text("next kestrel-helper")
    expect(menu.locator('.pr[data-preset="project:atlas"] .nx')).to_have_text("next atlas-lead")
    heads = menu.locator(".colh span")
    if size["width"] >= 720:
        expect(heads).to_have_text(["", "Preset", "Project", "Sets", "Next name", ""])
    else:
        # On a phone the names sit at each row's top right, under no heads.
        expect(menu.locator(".colh")).to_be_hidden()
        name = menu.locator('.pr[data-preset="project:kestrel"] .nx').bounding_box()
        row = menu.locator('.pr[data-preset="project:kestrel"]').bounding_box()
        assert name["x"] + name["width"] <= row["x"] + row["width"], (name, row)
    ui_width_check(page, width=size["width"], height=size["height"])


def test_the_next_name_head_lines_up_with_the_names_under_it(page, size):
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    names = [menu.locator(f'.pr[data-preset="project:{key}"] .nx').bounding_box() for key in ("atlas", "kestrel")]
    if size["width"] >= 720:
        head = menu.locator(".colh span", has_text="Next name").bounding_box()
        for name in names:
            assert abs(name["x"] - head["x"]) <= 1, (head, names)
    else:
        # On a phone there are no heads, and the names end together at each row's right.
        expect(menu.locator(".colh")).to_be_hidden()
        ends = [name["x"] + name["width"] for name in names]
        assert abs(ends[0] - ends[1]) <= 1, names


def test_a_picked_project_preset_names_its_names_under_the_box(page, ui_width_check, size):
    piece = kit.open_home(page)
    expect(piece.locator('[data-line="names"]')).to_have_count(0)
    pick(piece, "project", "project:kestrel")
    expect(piece.locator(".split .go")).to_have_text("Launch kestrel-helper")
    line = piece.locator('[data-line="names"]')
    expect(line).to_have_text("Names kestrel-lead running · kestrel-helper next · then kestrel-worker-1")
    expect(line.locator("b")).to_have_text("kestrel-helper")
    expect(line.locator('[data-state="next"]')).to_have_attribute("data-name", "kestrel-helper")
    ui_width_check(page, width=size["width"], height=size["height"])
    # Another preset's names, then none: the line follows, then goes.
    pick(piece, "project", "project:atlas")
    expect(line).to_have_text("Names atlas-lead next · then atlas-helper")
    pick(piece, "project", "")
    expect(piece.locator('[data-line="names"]')).to_have_count(0)


def test_a_later_read_that_fails_drops_the_names_it_drew(page, size):
    piece = kit.open_home(page)
    pick(piece, "project", "project:kestrel")
    expect(piece.locator('[data-line="names"]')).to_be_visible()
    menu = open_palette(piece, "project")
    expect(menu.locator(".nx")).to_have_count(2)
    menu.locator(".find").press("Escape")
    expect(menu).to_have_count(0)
    # comms' names can no longer be read: the next read drops what the last one drew.
    page.route(f"**{AGENT_NAMES}", lambda route: route.fulfill(status=500, body=""))
    menu = open_palette(piece, "project")
    expect(menu.locator(".nx")).to_have_count(0)
    expect(menu.locator(".psub")).to_have_text("where to work, by project")
    menu.locator(".find").press("Escape")
    expect(menu).to_have_count(0)
    expect(piece.locator('[data-line="names"]')).to_have_count(0)
    expect(piece.locator(".split .go")).not_to_contain_text("kestrel-helper")


def test_a_seat_a_session_the_launcher_did_not_start_holds_runs_and_opens_that_session(
        shell, page, ui_width_check, size):
    kit.seed(shell, "builder-running", live=True, slot="3", identity="builder-1")
    previews: list[str] = []
    page.on("request", lambda request: previews.append(request.url) if "/api/preview" in request.url else None)
    there = f"/m/sessions/claude/{HELD_SESSION}"
    try:
        piece = kit.open_home(page)
        menu = open_palette(piece, "seat")
        planner = menu.locator('.pr[data-preset="seat:planner"]')
        expect(planner).to_have_attribute("data-running", "true")
        expect(planner.locator(".run")).to_have_text("running")
        expect(planner.locator("[data-held]")).to_have_text(HELD)
        # comms' roster names the session: Open goes to it in sessions, and nothing launches.
        expect(planner.locator("[data-act]")).to_have_count(1)
        expect(planner.get_by_role("link", name="Open planner")).to_have_attribute("href", there)
        # A launch of the launcher holds builder-1: running with Open, and no held line.
        builder = menu.locator('.pr[data-preset="seat:builder-1"]')
        expect(builder.locator('[data-act="open"]')).to_have_text("Open")
        expect(builder.locator("[data-held]")).to_have_count(0)
        critic = menu.locator('.pr[data-preset="seat:critic"]')
        expect(critic).to_have_attribute("data-running", "false")
        expect(critic.locator('[data-act="launch"]')).to_have_text("Launch")
        if size["width"] >= 720:
            expect(menu.locator("[data-count]")).to_have_text("3 seats · 2 running")
        ui_width_check(page, width=size["width"], height=size["height"])
        # Picked, its seat line says who holds it, with Open to that session.
        planner.click()
        expect(palette(piece, "seat")).to_have_count(0)
        line = piece.locator('[data-line="seat"]')
        expect(line).to_have_text(f"Seat planner · running · {HELD} · Open")
        expect(line.get_by_role("link", name="Open")).to_have_attribute("href", there)
        ui_width_check(page, width=size["width"], height=size["height"])
        # Shift+Enter on the held seat opens that session.
        find = open_palette(piece, "seat").locator(".find")
        find.fill("planner")
        find.press("Shift+Enter")
        expect(page).to_have_url(re.compile(f"{re.escape(there)}$"))
        assert previews == [], previews
    finally:
        kit.end(shell, "builder-running")


def test_a_seat_held_outside_with_no_session_named_runs_with_no_open(page, size):
    give_roster(page, roster())
    previews: list[str] = []
    page.on("request", lambda request: previews.append(request.url) if "/api/preview" in request.url else None)
    piece = kit.open_home(page)
    menu = open_palette(piece, "seat")
    planner = menu.locator('.pr[data-preset="seat:planner"]')
    expect(planner).to_have_attribute("data-running", "true")
    expect(planner.locator("[data-held]")).to_have_text(HELD)
    expect(planner.locator("[data-act]")).to_have_count(0)
    # Shift+Enter on it neither opens nor launches anything.
    find = menu.locator(".find")
    find.fill("planner")
    find.press("Shift+Enter")
    expect(menu).to_be_visible()
    # Picked, its seat line says who holds it, with no Open.
    find.press("Enter")
    line = piece.locator('[data-line="seat"]')
    expect(line).to_have_text(f"Seat planner · running · {HELD}")
    expect(line.locator("a")).to_have_count(0)
    assert previews == [], previews


def test_the_real_read_names_the_next_free_name(shell, module_fake, ui_contexts):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    page = ui_contexts(shell, viewport=DESK).pages[0]
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    expect(menu.locator('.pr[data-preset="project:atlas"] .nx')).to_have_text("next atlas-lead")


def test_without_comms_no_names_are_drawn(small, ui_contexts, size):
    kit.fresh_place(small)
    page = ui_contexts(small, viewport=size).pages[0]
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    expect(menu.locator(".pr").first).to_be_visible()
    expect(menu.locator(".nx")).to_have_count(0)
    expect(menu.locator(".psub")).to_have_text("where to work, by project")
    if size["width"] >= 720:
        expect(menu.locator(".colh span")).to_have_text(["", "Preset", "Project", "Sets", "", ""])
    menu.locator('.pr[data-preset="project:kestrel"]').click()
    expect(piece.locator(".split .go")).not_to_contain_text("kestrel")
    expect(piece.locator('[data-line="names"]')).to_have_count(0)
    seats = open_palette(piece, "seat")
    expect(seats.locator('.pr[data-preset="seat:planner"]')).to_have_attribute("data-running", "false")
    expect(seats.locator("[data-held]")).to_have_count(0)
