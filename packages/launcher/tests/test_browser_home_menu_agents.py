"""The place menu's agents in a browser, through a real shell that starts the launcher's real
page server: a name several presets start has a row per preset, each picked by itself, and
the preview names the one picked; a project preset picked under a name previews with that
name; a pick of a place keeps a seat on, and a pick of an agent takes another agent's off.

Every shell here runs the fake slots in slots' place and a fake `claude` first on its
`PATH`, so no launch starts a real session.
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

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the place menu is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"

#: Two seats under `planner`, two project presets under `crew`, and a seat beside a project
#: preset under `scout`.
PRESETS = """\
[seat.planner]
harness = "claude"
identity = "planner"
project = "proj-a"

[seat.planner-codex]
harness = "claude"
identity = "planner"
project = "proj-b"

[project.crew-a]
project = "proj-a"
harness = "claude"
identity = "crew"

[project.crew-b]
project = "proj-b"
harness = "claude"
identity = "crew"

[seat.scout]
harness = "claude"
identity = "scout"

[project.scout-p]
project = "proj-b"
harness = "claude"
identity = "scout"
"""


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    with kit.first_on_path(harness.bin):
        yield


def add_project(shell, key: str) -> Path:
    where = Path(shell.env["HOME"]) / "work" / key
    where.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", key, "--root", str(where))
    assert done.returncode == 0, done.stdout + done.stderr
    return where


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory, on_path):
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(placed=2, slots=kit.free(2))
    shell = ui_shells(**fake.options())
    inside = add_project(shell, "proj-a")
    add_project(shell, "proj-b")
    # One launch before, so Home opens on a place and its button is on.
    kit.place(shell, "menu-place", cwd=str(inside), project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS)
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def open_where(piece):
    piece.locator(".where .face").click()
    menu = piece.locator('[data-menu="where"]')
    expect(menu).to_be_visible()
    return menu


def previewed(page, piece) -> dict:
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator(".go").click()
    return json.loads(sent.value.post_data)


def test_each_preset_under_one_name_has_a_row_that_says_which(page):
    piece = kit.open_home(page)
    menu = open_where(piece)
    agents = menu.locator('.group[data-group="agent"]')
    expect(agents.locator(".prow .which")).to_have_text([
        "project preset crew-a in proj-a", "project preset crew-b in proj-b", "seat preset planner",
        "seat preset planner-codex", "seat preset scout", "project preset scout-p in proj-b"])
    expect(agents.locator('.prow[data-place^="agent:planner:"] .nm')).to_contain_text(["planner", "planner"])


@pytest.mark.parametrize(("row", "kind", "preset", "project"), [
    ("agent:planner:seat:planner", "seat", "planner", "proj-a"),
    ("agent:planner:seat:planner-codex", "seat", "planner-codex", "proj-b"),
    ("agent:crew:project:crew-a", "project_preset", "crew-a", "proj-a"),
    ("agent:crew:project:crew-b", "project_preset", "crew-b", "proj-b"),
    ("agent:scout:seat:scout", "seat", "scout", None),
    ("agent:scout:project:scout-p", "project_preset", "scout-p", "proj-b"),
])
def test_each_preset_under_one_name_is_picked_by_itself_and_the_preview_names_it(page, row, kind, preset, project):
    piece = kit.open_home(page)
    menu = open_where(piece)
    menu.locator(f'.prow[data-place="{row}"]').click()
    expect(menu).to_have_count(0)
    other = "project_preset" if kind == "seat" else "seat"
    face = piece.locator(".where .face")
    name = row.split(":")[1]
    expect(face).to_have_attribute("aria-label", re.compile(f", agent {name}$"))
    expect(face).to_have_attribute("aria-expanded", "false")
    body = previewed(page, piece)
    assert body[kind] == preset and other not in body, body
    if project is not None:
        assert body["values"]["project"] == project, body
    if kind == "project_preset":
        assert body["values"]["identity"] == name, body
    # Agents ticks the row picked, and that one alone.
    menu = open_where(piece)
    expect(menu.locator('.group[data-group="agent"] .prow[data-current="true"]')).to_have_attribute("data-place", row)


def test_an_agent_picked_takes_another_agents_preset_off_and_a_place_keeps_a_seat(page):
    piece = kit.open_home(page)
    open_where(piece).locator('.prow[data-place="agent:planner:seat:planner-codex"]').click()
    seat = piece.locator('[data-item="seat-preset"] button.pre')
    expect(seat).to_contain_text("planner-codex")
    open_where(piece).locator('.prow[data-place="key:proj-a"]').click()
    expect(seat).to_contain_text("planner-codex")
    face = piece.locator(".where .face")
    expect(face).to_contain_text("planner in proj-a")
    expect(face).to_have_attribute("aria-label", "Where it works: Project proj-a, agent planner")
    open_where(piece).locator('.prow[data-place="agent:crew:project:crew-b"]').click()
    expect(seat).to_contain_text("none")
    expect(piece.locator('[data-item="project-preset"] button.pre')).to_contain_text("crew-b")
    expect(face).to_contain_text("crew in proj-b")
    body = previewed(page, piece)
    assert body["project_preset"] == "crew-b" and "seat" not in body, body
    assert body["values"]["identity"] == "crew", body
