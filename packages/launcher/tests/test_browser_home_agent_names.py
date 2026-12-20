"""Project preset agent names on Home in a browser: the button label from
`/api/agent-names`, the taken-then-relabel second press (not launching when preview shifts
to another name, then launching on the second press with the filled identity signed), and
the name dropped from the button when the preview fills none, and the resolved comms
identity drawn by the shared preview renderer — on a full install and on
a small install without comms, at desktop (1280 px) and phone (390 px) widths.
"""

from __future__ import annotations

import json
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
PREVIEW = "/m/launcher/api/preview"
LAUNCH = "/m/launcher/api/launch"
DESK = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}

PRESETS = """\
[project.kestrel]
project = "kestrel"
harness = "claude"
model = "sonnet"
"""

SMALL_PRESETS = """\
[project.kestrel]
cwd = "/tmp"
harness = "claude"
"""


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


@pytest.fixture(scope="module")
def shell(ui_shells, module_fake, on_path):
    """Full install with project `kestrel` and project preset `kestrel`."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    shell = ui_shells(**module_fake.options())
    root = Path(shell.env["HOME"]) / "work" / "kestrel"
    root.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "kestrel", "--root", str(root))
    assert done.returncode == 0, done.stdout + done.stderr
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS)
    kit.place(shell, "place-kestrel", cwd=str(root), project_key="kestrel",
              at="2098-01-01T09:00:00.000000Z")
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory, on_path):
    """Small install (ui and launcher only: no comms, projects, sessions or slots)."""
    gone = [found.name for found in modules.scan() if found.name not in ("ui", "launcher")]
    site = kit.left_out(tmp_path_factory.mktemp("small-site"), *gone)
    shell = ui_shells(site=[str(site)], leave_out=gone)
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(SMALL_PRESETS)
    return shell


@pytest.fixture(params=[DESK, PHONE], ids=["1280", "390"])
def size(request):
    return request.param


def pick_kestrel(piece) -> None:
    piece.locator('.where [data-item="project-preset"] button.pre').click()
    piece.locator('[data-menu="projects"] .pr[data-preset="project:kestrel"]').click()
    expect(piece.locator('[data-menu="projects"]')).to_have_count(0)


def click_preview(piece) -> None:
    """`Preview` in the open run menu, once it can be pressed. Until the picked preset's form
    and last launch are read it is a dim row that ignores a click, so wait for the button."""
    piece.locator('[data-menu="run"] button[data-act="preview"]').click()


def _agent_names_payload(next_name: str, then_name: str) -> dict:
    return {
        "state": "up", "detail": None, "comms": True, "checked": True,
        "projects": [{
            "preset": "kestrel", "next": next_name, "then": then_name,
            "names": [
                {"name": "kestrel-lead", "state": "running", "source": "lead"},
                {"name": next_name, "state": "next", "source": "pattern"},
                {"name": then_name, "state": "then", "source": "pattern"},
            ],
        }],
        "seats": [],
    }


def _preview_payload(identity: str, ticket: str) -> dict:
    return {
        "refused": [], "harness": "claude", "mode": "interactive", "target": "slot",
        "identity": identity, "identity_filled": True,
        "argv": ["moxi", "comms", "claude", "--name", identity],
        "stamps": [], "first_turn": None, "not_applied": [], "warnings": [],
        "left_out": [], "command": None, "request_id": f"req-{ticket}",
        "ticket": ticket, "expires_at": "2099-01-01T00:00:00Z",
    }


def test_button_labels_and_relabels_on_taken_name_for_second_press(
        shell, module_fake, ui_contexts, size):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    page = ui_contexts(shell, viewport=size).pages[0]

    names_state = {"next": "kestrel-helper", "then": "kestrel-worker-1"}
    launches: list[dict] = []
    previews = [
        _preview_payload("kestrel-worker-1", "t1"),
        _preview_payload("kestrel-worker-1", "t2"),
    ]

    def handle_names(route):
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(_agent_names_payload(names_state["next"],
                                                           names_state["then"])))

    def handle_preview(route):
        payload = previews.pop(0) if previews else _preview_payload("kestrel-worker-1", "t3")
        names_state["next"] = "kestrel-worker-1"
        names_state["then"] = "kestrel-worker-2"
        route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

    def handle_launch(route):
        launches.append(json.loads(route.request.post_data))
        route.fulfill(status=202, content_type="application/json",
                      body=json.dumps({"status": "/api/launches?request=req-t2"}))

    page.route(f"**{AGENT_NAMES}", handle_names)
    page.route(f"**{PREVIEW}", handle_preview)
    page.route(f"**{LAUNCH}", handle_launch)

    piece = kit.open_home(page)
    pick_kestrel(piece)
    go = piece.locator(".split .go")
    expect(go).to_have_text("Launch kestrel-helper")

    # First press: preview shifted from kestrel-helper to kestrel-worker-1.
    # Box does NOT launch; button relabels for a second press.
    go.click()
    expect(go).to_have_text("kestrel-helper was taken · Launch kestrel-worker-1")
    assert launches == []

    # Second press: preview matches kestrel-worker-1; launches with filled identity signed.
    with page.expect_request(lambda req: req.url.endswith(LAUNCH)) as sent:
        go.click()
    posted = json.loads(sent.value.post_data)
    assert posted["ticket"] == "t2"
    assert posted["values"]["identity"] == "kestrel-worker-1"
    assert "identity" in posted["filled"]
    assert "identity" not in posted["leave_out"]


def test_a_preview_that_fills_no_name_drops_it_from_the_button_for_a_second_press(
        shell, module_fake, ui_contexts, size):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    page = ui_contexts(shell, viewport=size).pages[0]
    launches: list[str] = []
    nameless = {**_preview_payload("kestrel-helper", "t1"), "identity": None,
                "identity_filled": False, "argv": ["claude"],
                "warnings": ["agent name kestrel-helper is not filled: no comms wrapper here"]}
    page.route(f"**{AGENT_NAMES}", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps(_agent_names_payload("kestrel-helper", "kestrel-worker-1"))))
    page.route(f"**{PREVIEW}", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(nameless)))

    def handle_launch(route):
        launches.append(route.request.post_data)
        route.fulfill(status=202, content_type="application/json",
                      body=json.dumps({"status": "/api/launches?request=req-t1"}))

    page.route(f"**{LAUNCH}", handle_launch)

    piece = kit.open_home(page)
    pick_kestrel(piece)
    go = piece.locator(".split .go")
    expect(go).to_have_text("Launch kestrel-helper")

    # The preview fills no name: the box doesn't launch, the button names none, and the
    # preview's warning says why.
    go.click()
    expect(go).not_to_contain_text("kestrel")
    expect(go).to_contain_text("Launch")
    expect(piece.get_by_text("agent name kestrel-helper is not filled")).to_be_visible()
    assert launches == []

    with page.expect_request(lambda req: req.url.endswith(LAUNCH)) as sent:
        go.click()
    assert json.loads(sent.value.post_data)["ticket"] == "t1"


def test_shared_preview_draws_resolved_comms_identity(shell, module_fake, ui_contexts, size):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    page = ui_contexts(shell, viewport=size).pages[0]
    page.route(f"**{AGENT_NAMES}", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps(_agent_names_payload("kestrel-helper", "kestrel-worker-1")),
    ))
    page.route(f"**{PREVIEW}", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps(_preview_payload("kestrel-helper", "t1")),
    ))

    piece = kit.open_home(page)
    pick_kestrel(piece)
    piece.locator(".more").click()
    click_preview(piece)
    shown = piece.locator('.shown [data-part="preview"]')
    expect(shown).to_be_visible()
    expect(shown.locator('[data-field="identity"]')).to_have_text("Comms identity: kestrel-helper")


def test_small_install_without_comms_shows_no_agent_name(small_shell, ui_contexts, size):
    kit.fresh_place(small_shell)
    page = ui_contexts(small_shell, viewport=size).pages[0]
    piece = kit.open_home(page)
    pick_kestrel(piece)
    expect(piece.locator(".split .go")).to_have_text("Copy command")
    piece.locator(".more").click()
    click_preview(piece)
    shown = piece.locator('.shown [data-part="preview"]')
    expect(shown).to_be_visible()
    expect(shown.locator('[data-field="identity"]')).to_have_count(0)
