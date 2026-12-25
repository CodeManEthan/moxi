"""The Cloud choice on Home's box in a browser, through a real shell and the launcher's real
page server. Whether cloud loads depends on the machine, and the launcher's `ui_contexts`
answers every context's `/api/targets` with `cloud_offered` false, so each test here
answers it on its page with the page server's own answer and `cloud_offered` and
`cloud_notes_offered` set, and answers `/api/cloud-start` and `/api/cloud-notes` itself,
keeping each body and each query the page sent."""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _copying.fetch_read

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

TARGETS = "**/m/launcher/api/targets"
CLOUD_START = "**/m/launcher/api/cloud-start"
CLOUD_NOTES = re.compile(r".*/m/launcher/api/cloud-notes\?.*")
PREVIEW = "/m/launcher/api/preview"
LINK = "https://claude.ai/code/new?environment=env_1"
NOTE = ("A cloud session gets the place and the text in the box. Its permission mode is picked "
        "on claude.ai when you open the link.")
LINES = [{"piece": "project", "state": "done", "text": "shop"},
         {"piece": "loadout", "state": "warning", "text": "not pushed since its last change"},
         {"piece": "memory", "state": "skipped", "text": "not installed"}]
STARTED = {"refused": None, "lines": LINES, "link": LINK, "project": "shop"}
REFUSED = {"refused": {"code": "cloud-refused", "row": None, "problem": "origin: not on GitHub",
                       "hint": ""},
           "lines": LINES[:1], "link": None, "project": "shop"}
NOTES_NOTE = ("A cloud session gets the place, the text in the box and the notes picked here. "
              "Its permission mode is picked on claude.ai when you open the link.")


def choice(name: str, **fields) -> dict:
    return {"name": name, "label": name, "own": False, "pickable": True, "reason": "", **fields}


CHOICES = {"state": "up", "detail": None, "offered": True, "available": True, "reason": "",
           "place_refused": None, "refused": None,
           "choices": [choice("shop", own=True), choice("books"),
                       choice("docs", pickable=False, reason="never exported"), choice("maps")]}


@pytest.fixture(scope="module")
def shell(ui_shells):
    """A shell with one seat preset, so the Preset item shows on the line."""
    shell = ui_shells()
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.critic]\nharness = "claude"\n')
    return shell


@pytest.fixture
def work_dir(shell):
    return kit.fresh_place(shell)


@pytest.fixture
def page(shell, work_dir, ui_contexts):
    return ui_contexts(shell).pages[0]


class Cloud:
    """The page's cloud routes answered: the slots' read with `cloud_offered` set to
    `offered` and `cloud_notes_offered` to `notes`, each cloud start with `answer`, its body
    kept in `sent`, and each notes read with `choices`, its query kept decoded in
    `asked`. With `hold` set, a notes read waits in `held` until the test answers it."""

    def __init__(self, page, *, offered: bool = True, answer: dict | None = None,
                 notes: bool = False, choices: dict | None = None):
        self.offered, self.answer, self.sent = offered, answer or STARTED, []
        self.notes, self.choices, self.asked = notes, choices or CHOICES, []
        self.hold, self.held = False, []
        page.route(TARGETS, self._targets)
        page.route(CLOUD_START, self._start)
        page.route(CLOUD_NOTES, self._notes)

    def _targets(self, route) -> None:
        answer = fetch_read(route)
        route.fulfill(response=answer, json={**answer.json(), "cloud_offered": self.offered,
                                             "cloud_notes_offered": self.notes})

    def _notes(self, route) -> None:
        self.asked.append(unquote(route.request.url.split("?", 1)[1]))
        if self.hold:
            self.held.append(route)
            return
        route.fulfill(json=self.choices)

    def _start(self, route) -> None:
        self.sent.append(json.loads(route.request.post_data))
        route.fulfill(json=self.answer)


def run_menu(piece):
    piece.locator(".more").click()
    menu = piece.locator('[data-menu="run"]')
    expect(menu).to_be_visible()
    return menu


def pick_cloud(piece) -> None:
    run_menu(piece).locator('button[data-run="Cloud"]').click()
    expect(piece.locator(".go")).to_have_text("Launch in the cloud")


def test_the_cloud_row_shows_only_when_offered(page):
    Cloud(page, offered=False)
    piece = kit.open_home(page)
    expect(run_menu(piece).locator('[data-run="Cloud"]')).to_have_count(0)


def test_a_press_sends_the_place_and_the_text_and_draws_every_line_then_the_link(page, work_dir):
    cloud = Cloud(page)
    piece = kit.open_home(page)
    row = run_menu(piece).locator('button[data-run="Cloud"]')
    expect(row).to_contain_text("a Claude Code session on claude.ai, started from a link")
    row.click()
    piece.locator("textarea").fill("fix the cart")
    previews = []
    page.on("request", lambda request: request.url.endswith(PREVIEW) and previews.append(request))
    piece.locator(".go").click()
    said = piece.locator(".said")
    expect(said.locator('[data-line="cloud"]')).to_have_text([
        "project: shop", "loadout: not pushed since its last change", "memory: not installed"])
    kit.assert_colour(said.locator('[data-line="cloud"]').nth(1), "warn")
    kit.assert_colour(said.locator('[data-line="cloud"]').nth(2), "text-dim")
    ready = said.locator('[data-line="cloud-ready"]')
    expect(ready).to_contain_text("Ready for shop. Open it to start the session on claude.ai")
    link = ready.get_by_role("link", name="Open the session")
    expect(link).to_have_attribute("href", LINK)
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("rel", "noopener noreferrer")
    expect(said.locator('code[data-line="link"]')).to_have_text(LINK)
    assert cloud.sent == [{"cwd": str(work_dir), "task": "fix the cart"}]
    assert previews == []
    # The page opens no tab by itself, and the box keeps its text.
    assert len(page.context.pages) == 1
    expect(piece.locator("textarea")).to_have_value("fix the cart")
    expect(piece.locator(".go")).to_have_text("Launch in the cloud")


def test_a_refusal_draws_after_the_lines_cloud_gave(page):
    Cloud(page, answer=REFUSED)
    piece = kit.open_home(page)
    pick_cloud(piece)
    piece.locator(".go").click()
    lines = piece.locator(".said p")
    expect(lines).to_have_text(["project: shop", "origin: not on GitHub"])
    expect(piece.locator('.said [data-line="refused"]')).to_have_class("problem")
    expect(piece.get_by_role("link", name="Open the session")).to_have_count(0)


def test_the_parts_a_cloud_session_takes_nothing_from_are_off_while_cloud_is_picked(page):
    Cloud(page)
    piece = kit.open_home(page)
    # A window that holds Home's desk column and the Options panel side by side.
    page.set_viewport_size({"width": 1600, "height": 900})
    options = piece.locator(".opt")
    options.click()
    expect(piece.locator("[data-panel]")).to_be_visible()
    controls = [piece.locator(".chip"), options, piece.locator(".plus"),
                piece.locator('[data-item="seat-preset"] button.pre')]
    for control in controls:
        expect(control).to_be_enabled()
    pick_cloud(piece)
    for control in controls:
        expect(control).to_be_disabled()
    expect(piece.locator('[data-line="cloud-note"]')).to_have_text(NOTE)
    expect(piece.locator("[data-panel]")).to_have_count(0)
    run_menu(piece).locator('button[data-run="Your terminal"]').click()
    expect(piece.locator(".go")).to_have_text("Copy command")
    for control in controls:
        expect(control).to_be_enabled()
    expect(piece.locator('[data-line="cloud-note"]')).to_have_count(0)


def test_the_cloud_row_is_dim_with_scratch_on_the_line(page):
    Cloud(page)
    piece = kit.open_home(page)
    pick_cloud(piece)
    piece.locator(".where .face").click()
    piece.locator('[data-menu="where"] .prow[data-place="scratch"]').click()
    expect(piece.locator(".go")).to_have_text("Copy command")
    row = run_menu(piece).locator('[data-run="Cloud"]')
    expect(row).to_have_class(re.compile(r"\btaken\b"))
    expect(row).to_contain_text("needs a project or a folder in a git checkout")
    expect(piece.locator('button[data-run="Cloud"]')).to_have_count(0)


# --- the notes a cloud session gets -----------------------------------------------------------

def notes_line(piece):
    return piece.locator('[data-line="notes"]')


def notes_menu(piece):
    notes_line(piece).locator("button[data-face]").click()
    menu = piece.locator('[data-menu="notes"]')
    expect(menu).to_be_visible()
    return menu


def test_no_notes_line_where_cloud_takes_no_notes_pick(page):
    cloud = Cloud(page, notes=False)
    piece = kit.open_home(page)
    pick_cloud(piece)
    expect(piece.locator('[data-line="cloud-note"]')).to_have_text(NOTE)
    expect(notes_line(piece)).to_have_count(0)
    assert cloud.asked == []


def test_the_notes_line_draws_clouds_choices_and_a_press_sends_what_changed(page, work_dir):
    cloud = Cloud(page, notes=True)
    piece = kit.open_home(page)
    pick_cloud(piece)
    expect(piece.locator('[data-line="cloud-note"]')).to_have_text(NOTES_NOTE)
    face = notes_line(piece).locator("button[data-face]")
    expect(face).to_have_text("shop▾")
    menu = notes_menu(piece)
    rows = menu.locator("[data-notes]")
    expect(rows).to_have_count(4)
    expect(rows.nth(0)).to_contain_text("this project's notes, given by default")
    expect(rows.nth(0)).to_have_attribute("aria-checked", "true")
    dim = menu.locator('[data-notes="docs"]')
    expect(dim).to_have_attribute("aria-disabled", "true")
    expect(dim).to_contain_text("never exported")
    expect(menu.locator('button[data-notes="docs"]')).to_have_count(0)
    expect(dim).to_be_disabled()
    expect(dim).to_have_attribute("aria-checked", "false")
    menu.locator('button[data-notes="maps"]').click()
    menu.locator('button[data-notes="books"]').click()
    expect(face).to_have_text("shop, books +1▾")
    menu.locator('button[data-notes="shop"]').click()
    expect(face).to_have_text("books, maps▾")
    piece.locator("textarea").fill("fix the cart")
    piece.locator(".go").click()
    expect(piece.locator('.said [data-line="cloud-ready"]')).to_be_visible()
    assert cloud.asked == [f"cwd={work_dir}"]
    assert cloud.sent == [{"cwd": str(work_dir), "task": "fix the cart",
                           "notes": ["books", "maps"], "own_notes": False}]


def test_a_press_at_clouds_default_sends_no_notes_fields(page, work_dir):
    cloud = Cloud(page, notes=True)
    piece = kit.open_home(page)
    pick_cloud(piece)
    expect(notes_line(piece).locator("button[data-face]")).to_have_text("shop▾")
    piece.locator(".go").click()
    expect(piece.locator('.said [data-line="cloud-ready"]')).to_be_visible()
    assert cloud.sent == [{"cwd": str(work_dir)}]


def test_the_button_is_off_until_the_notes_read_answers(page):
    cloud = Cloud(page, notes=True)
    cloud.hold = True
    piece = kit.open_home(page)
    pick_cloud(piece)
    face = notes_line(piece).locator("button[data-face]")
    expect(face).to_have_text("reading…▾")
    expect(face).to_be_disabled()
    expect(piece.locator(".go")).to_be_disabled()
    # The route's handler runs while Playwright waits, so the wait is the page's own.
    deadline = time.monotonic() + 10.0
    while not cloud.held and time.monotonic() < deadline:
        page.wait_for_timeout(20)
    assert cloud.held, "the notes read never reached its route"
    cloud.held.pop().fulfill(json=CHOICES)
    expect(face).to_have_text("shop▾")
    expect(piece.locator(".go")).to_be_enabled()


def test_a_failed_notes_read_gives_the_button_back_and_sends_no_notes(page, work_dir):
    cloud = Cloud(page, notes=True, choices={**CHOICES, "state": "failed"})
    piece = kit.open_home(page)
    pick_cloud(piece)
    expect(notes_line(piece)).to_have_text(
        "Notescouldn't read the choices; this project's notes go by default")
    piece.locator(".go").click()
    expect(piece.locator('.said [data-line="cloud-ready"]')).to_be_visible()
    assert cloud.sent == [{"cwd": str(work_dir)}]


def test_a_place_change_reads_again_and_picks_the_own_row_again(page, shell, work_dir):
    other = kit.fresh_place(shell)
    cloud = Cloud(page, notes=True)
    piece = kit.open_home(page)
    pick_cloud(piece)
    face = notes_line(piece).locator("button[data-face]")
    menu = notes_menu(piece)
    menu.locator('button[data-notes="shop"]').click()
    menu.locator('button[data-notes="books"]').click()
    expect(face).to_have_text("books▾")
    there = {**CHOICES, "choices": [choice("there", own=True), choice("books")]}
    cloud.choices = there
    piece.locator(".where .face").click()
    piece.locator(f'[data-menu="where"] .prow[data-place$="{work_dir.name}"]').click()
    expect(face).to_have_text("there, books▾")
    assert cloud.asked == [f"cwd={other}", f"cwd={work_dir}"]
    # Another choice on the caret hides the line and holds the picks; Cloud again reads anew.
    run_menu(piece).locator('button[data-run="Your terminal"]').click()
    expect(notes_line(piece)).to_have_count(0)
    pick_cloud(piece)
    expect(face).to_have_text("there, books▾")
    assert len(cloud.asked) == 3


def test_notes_cloud_cant_give_shows_its_reason(page):
    Cloud(page, notes=True, choices={**CHOICES, "available": False,
                                     "reason": "notes is not installed", "choices": []})
    piece = kit.open_home(page)
    pick_cloud(piece)
    expect(notes_line(piece)).to_have_text("Notesnotes is not installed")
    expect(notes_line(piece).locator("button")).to_have_count(0)
    expect(piece.locator(".go")).to_be_enabled()


def test_a_place_cloud_refuses_shows_in_the_problem_tone(page):
    Cloud(page, notes=True, choices={**CHOICES, "place_refused": "this is the notes repo",
                                     "choices": []})
    piece = kit.open_home(page)
    pick_cloud(piece)
    said = notes_line(piece).locator('[data-said="refused"]')
    expect(said).to_have_text("this is the notes repo")
    kit.assert_colour(said, "error")
    expect(piece.locator(".go")).to_be_enabled()


def test_clouds_refusal_of_a_pick_draws_after_the_lines(page):
    refused = {"refused": {"code": "cloud-refused", "row": None,
                           "problem": "notes: maps can't be picked", "hint": ""},
               "lines": [LINES[0], {"piece": "notes", "state": "warning",
                                    "text": "maps: no session can reach it"}],
               "link": None, "project": "shop"}
    cloud = Cloud(page, notes=True, answer=refused)
    piece = kit.open_home(page)
    pick_cloud(piece)
    notes_menu(piece).locator('button[data-notes="maps"]').click()
    piece.locator(".go").click()
    expect(piece.locator(".said p")).to_have_text(
        ["project: shop", "notes: maps: no session can reach it", "notes: maps can't be picked"])
    expect(piece.locator('.said [data-line="refused"]')).to_have_class("problem")
    assert cloud.sent[0]["notes"] == ["maps"]


def test_closing_a_context_with_an_in_flight_targets_read_leaves_the_browser_clean(ui_browser):
    """`without_cloud_contexts` pins `cloud_offered` false on every context, lets a page's
    own route take precedence, and unroutes with errors ignored before close so a targets
    fetch still in flight when a context closes never raises into the next context."""
    hold = threading.Event()
    in_flight = threading.Event()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 -- http.server's name
            if self.path == "/m/launcher/api/targets":
                if hold.is_set():
                    in_flight.set()
                    release.wait(timeout=10.0)
                body = json.dumps({"cloud_offered": True, "slots": []}).encode()
                content_type = "application/json"
            else:
                body = b"<!doctype html><html><body></body></html>"
                content_type = "text/html"
            try:
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002 -- http.server's signature
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    try:
        opened = []

        def open_raw():
            context = ui_browser.new_context(base_url=base_url)
            opened.append(context)
            return context

        # Context route pins cloud_offered false; a page route overrides it; an in-flight
        # targets fetch when the context closes raises nothing into close or the next context.
        try:
            with kit.without_cloud_contexts(open_raw) as open_context:
                context = open_context()
                page = context.new_page()
                page.goto("/")
                got = page.evaluate(
                    "async () => (await fetch('/m/launcher/api/targets')).json()")
                assert got["cloud_offered"] is False

                page.route(
                    TARGETS,
                    lambda route: route.fulfill(json={"cloud_offered": True, "slots": []}),
                )
                overridden = page.evaluate(
                    "async () => (await fetch('/m/launcher/api/targets')).json()")
                assert overridden["cloud_offered"] is True
                page.unroute(TARGETS)

                hold.set()
                page.evaluate("() => { fetch('/m/launcher/api/targets').catch(() => {}); }")
                deadline = time.monotonic() + 5.0
                while not in_flight.is_set() and time.monotonic() < deadline:
                    page.wait_for_timeout(20)
                assert in_flight.is_set(), "targets read never entered the handler"
        finally:
            for context in opened:
                context.close()

        # The next context opens, traces, and closes with no leaked route exception.
        second = ui_browser.new_context(base_url=base_url)
        try:
            second.tracing.start(screenshots=True, snapshots=True)
            second_page = second.new_page()
            second_page.goto("/")
            second.tracing.stop()
        finally:
            second.close()
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)
