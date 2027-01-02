"""The title in Home's launch box in a browser, through a real shell that starts the
launcher's real page server: the name a press gives, shown with Options closed and equal
to the name the launch takes; its popup, where the template's editor opens and a save
changes the title; a name typed there, the launch's for that one launch and kept after a
refused one; a title that follows the place, the model and, through a page clock, the time.

The shell's clock is real, so a name holding the date is matched by the minutes about now.
The shell runs the fake slots in slots' place and a fake `claude` first on its `PATH`, so a
launch from Home starts no real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit

browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
LAUNCH = "/m/launcher/api/launch"
SAVE = "/m/ui/api/settings/set"
UNSET = "/m/ui/api/settings/unset"
NAME = re.compile(r"/m/launcher/api/name\?")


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


@pytest.fixture
def shell(ui_shells, module_fake, on_path):
    """A shell with the project `proj-a` among the places."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    with kit.for_the_test(ui_shells(**module_fake.options())) as shell:
        root = Path(shell.env["HOME"]) / "work" / "proj-a"
        root.mkdir(parents=True, exist_ok=True)
        done = shell.moxi("projects", "add", "proj-a", "--root", str(root))
        assert done.returncode == 0, done.stdout + done.stderr
        kit.place(shell, "place-project", cwd=str(root), project_key="proj-a",
                  at="2001-01-01T09:00:00.000000Z")
        yield shell


@pytest.fixture
def fake(module_fake):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    return module_fake


@pytest.fixture(name="work_dir")
def work_dir_fixture(shell):
    return kit.fresh_place(shell)


@pytest.fixture
def page(request, shell, fake, work_dir, ui_contexts):
    return kit.context_for(request, shell, ui_contexts).pages[0]


@pytest.fixture
def unsaved(shell):
    """Both template settings back at their shipped values after the test."""
    yield
    for key in ("name.template", "name.templates"):
        status, answer = kit.session(shell).post(UNSET, {"module": "launcher", "key": key})
        assert status == 200, (status, answer)


def title(piece):
    return piece.get_by_role("button", name=re.compile(r"^Title: "))


def popup(piece):
    return piece.locator('[data-menu="title"]')


def save_template(shell, template: str) -> None:
    status, answer = kit.session(shell).post(SAVE, {"module": "launcher", "key": "name.template", "value": template})
    assert status == 200, (status, answer)


def launch(page, piece, brief: str) -> dict:
    """A headless launch of `brief`, followed until it starts; returns the previewed body."""
    piece.locator(".more").click()
    piece.locator('[data-menu="run"] button[data-run="Headless"]').click()
    piece.locator("textarea").fill(brief)
    expect(piece.locator(".go")).to_be_enabled()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator(".go").click()
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()
    return json.loads(sent.value.post_data)


def test_the_title_is_the_name_a_press_gives_and_its_popup_holds_the_editor(page, shell, work_dir, unsaved, ui_times):
    stamps = kit.name_stamps(ui_times)
    piece = kit.open_home(page)
    # Shown with Options closed, first in the box.
    face = title(piece)
    expect(face).to_have_accessible_name(re.compile(rf"^Title: {stamps}-{work_dir.name}$"))
    expect(face).to_have_attribute("aria-expanded", "false")
    expect(piece.locator(".box > [data-title] > .k")).to_have_text("Title")
    kit.assert_colour(piece.locator(".box > [data-title] > .k"), "text-dim")
    expect(piece.get_by_role("complementary", name="Options")).to_have_count(0)
    shown = face.inner_text().removesuffix("▾")
    launch(page, piece, "a launch named as its title says")
    named = kit.newest_launch(shell).values["name"]
    # The launch renders its name at the press, so one that crosses a minute's turn names
    # the next minute; any other difference is a fault.
    assert named == shown or re.fullmatch(rf"{stamps}-{work_dir.name}", named), (named, shown)
    ui_times.check(piece)
    # A press opens the editor in a popup under the title.
    face.click()
    expect(face).to_have_attribute("aria-expanded", "true")
    found = popup(piece)
    expect(found.get_by_role("textbox", name="This launch")).to_have_attribute(
        "placeholder", re.compile(rf"^{stamps}-{work_dir.name}$"))
    expect(found.locator("[data-editor] .tok")).to_have_text(["date", "time", "project", "agent"])
    # Escape closes it and gives the focus back to the title.
    page.keyboard.press("Escape")
    expect(found).to_have_count(0)
    expect(face).to_be_focused()
    # A saved template changes the title.
    face.click()
    found.get_by_role("textbox", name="The template as written").fill("<project>-kept")
    with page.expect_request(lambda request: request.url.endswith(SAVE)):
        found.get_by_role("button", name="Save template").click()
    expect(found).to_have_count(0)
    expect(title(piece)).to_have_accessible_name(f"Title: {work_dir.name}-kept")
    # A second press on the title closes the popup.
    title(piece).click()
    expect(popup(piece).locator("[data-editor]")).to_be_visible()
    title(piece).click()
    expect(popup(piece)).to_have_count(0)


def test_save_template_waits_for_the_read_of_the_template_as_typed_and_saves_that(page, shell, work_dir, unsaved):
    piece = kit.open_home(page)
    title(piece).click()
    found = popup(piece)
    save = found.get_by_role("button", name="Save template")
    expect(save).to_be_enabled()
    # The read of the template as typed is held: the answer kept is the one for the
    # template before the edit, which saves that template.
    held = []
    page.route(NAME, lambda route: held.append(route) if "kept" in route.request.url else route.continue_())
    with page.expect_request(lambda request: NAME.search(request.url) is not None and "kept" in request.url):
        found.get_by_role("textbox", name="The template as written").fill("<project>-kept")
    expect(save).to_be_disabled()
    assert len(held) == 1, held
    held[0].continue_()
    expect(save).to_be_enabled()
    with page.expect_request(lambda request: request.url.endswith(SAVE)) as sent:
        save.click()
    assert json.loads(sent.value.post_data)["value"] == "<project>-kept", sent.value.post_data
    expect(found).to_have_count(0)
    expect(title(piece)).to_have_accessible_name(f"Title: {work_dir.name}-kept")
    page.unroute(NAME)


def test_a_name_typed_in_the_title_is_for_one_launch_and_kept_after_a_refused_one(page, shell, work_dir, unsaved):
    save_template(shell, "<project>-tpl")
    piece = kit.open_home(page)
    expect(title(piece)).to_have_accessible_name(f"Title: {work_dir.name}-tpl")
    title(piece).click()
    popup(piece).get_by_role("textbox", name="This launch").fill("orders-skeleton")
    expect(title(piece)).to_have_accessible_name("Title: orders-skeleton")
    expect(piece.locator("[data-title] [data-for]")).to_have_text("for this launch")
    kit.assert_colour(piece.locator("[data-title] [data-for]"), "text-dim")
    page.keyboard.press("Escape")
    # A refused launch keeps it.
    page.route(re.compile(re.escape(LAUNCH) + "$"), lambda route: route.fulfill(
        status=409, content_type="application/json",
        body=json.dumps({"refused": [{"code": "held", "problem": "Held for the test", "hint": ""}]})))
    piece.locator(".more").click()
    piece.locator('[data-menu="run"] button[data-run="Headless"]').click()
    piece.locator("textarea").fill("refused, so the name stays")
    with page.expect_response(lambda answer: answer.url.endswith(LAUNCH)):
        piece.locator(".go").click()
    expect(piece.locator(".go")).to_be_enabled()
    expect(title(piece)).to_have_accessible_name("Title: orders-skeleton")
    page.unroute(re.compile(re.escape(LAUNCH) + "$"))
    # The launch takes it, and the next one has the template's again.
    body = launch(page, piece, "named as typed")
    assert body["values"]["name"] == "orders-skeleton", body
    assert kit.newest_launch(shell).values["name"] == "orders-skeleton"
    expect(title(piece)).to_have_accessible_name(f"Title: {work_dir.name}-tpl")
    expect(piece.locator("[data-title] [data-for]")).to_have_count(0)
    body = launch(page, piece, "named by the template")
    assert "name" not in body["values"], body
    assert kit.newest_launch(shell).values["name"] == f"{work_dir.name}-tpl"


def test_the_title_follows_the_place_the_model_and_the_clock(page, shell, work_dir, unsaved):
    save_template(shell, "<project>-<model>-<time>")
    page.clock.install()
    piece = kit.open_home(page)
    expect(title(piece)).to_have_accessible_name(re.compile(rf"^Title: {work_dir.name}-"))
    piece.locator(".where .face").click()
    piece.locator('[data-menu="where"] .prow[data-place="key:proj-a"]').click()
    expect(title(piece)).to_have_accessible_name(re.compile(r"^Title: proj-a-"))
    piece.locator(".chip").click()
    piece.locator('[data-menu="chip"] [data-list="model"] .row', has_text=re.compile(r"^\W*opus$")).click()
    page.keyboard.press("Escape")
    expect(title(piece)).to_have_accessible_name(re.compile(r"^Title: proj-a-opus-\d{4}$"))
    # The name is read again each minute, with no waiting.
    with page.expect_request(NAME):
        page.clock.fast_forward("01:01")


def test_the_title_reads_its_name_once_when_the_page_is_shown_again(page, shell, work_dir, unsaved):
    save_template(shell, "<project>-tpl")
    piece = kit.open_home(page)
    expect(title(piece)).to_have_accessible_name(f"Title: {work_dir.name}-tpl")

    # Count fetches as they start, after the box has handled each visibility change.
    hidden, shown = piece.evaluate("""async (box) => {
      const fetch = window.fetch;
      let reads = 0;
      window.fetch = (target, init) => {
        if (new URL(target, location.href).pathname === "/m/launcher/api/name") reads += 1;
        return fetch(target, init);
      };
      async function setVisibility(value) {
        Object.defineProperty(document, "visibilityState", {configurable: true, value});
        document.dispatchEvent(new Event("visibilitychange"));
        await box.updateComplete;
        return reads;
      }
      try {
        const hidden = await setVisibility("hidden");
        const shown = await setVisibility("visible");
        return [hidden, shown - hidden];
      } finally {
        delete document.visibilityState;
        window.fetch = fetch;
      }
    }""")
    assert hidden == 0
    assert shown == 1


def perm_chip(piece):
    return piece.get_by_role("button", name=re.compile(r"^Permissions: "))


def tools_chip(piece):
    return piece.get_by_role("button", name=re.compile(r"^Tools: "))


def previewed(page, piece) -> tuple[dict, dict]:
    """The request and the answer of `Preview` in the button's menu."""
    piece.locator(".more").click()
    with page.expect_response(lambda answer: answer.url.endswith(PREVIEW)) as got:
        piece.locator('[data-menu="run"] button[data-act="preview"]').click()
    answer = got.value
    return json.loads(answer.request.post_data), answer.json()


def test_the_chips_say_what_the_launch_may_do_and_a_pick_reaches_the_launch(page, shell, work_dir):
    page.set_viewport_size({"width": 1600, "height": 900})
    piece = kit.open_home(page)
    chips = piece.locator(".boxrow .left > *")
    perm, tools = perm_chip(piece), tools_chip(piece)
    expect(perm).to_have_accessible_name("Permissions: Asks first")
    expect(tools).to_have_accessible_name("Tools: All tools")
    for chip in (perm, tools):
        expect(chip).to_have_attribute("aria-expanded", "false")
    # Beside the model and the place, in the row's order.
    expect(chips).to_have_count(6)
    expect(chips.nth(2)).to_have_class("where")
    expect(chips.nth(3)).to_have_attribute("data-chip", "perm")
    expect(chips.nth(4)).to_have_attribute("data-chip", "tools")
    # A pick in the Permissions menu is a changed row, and the preview takes it.
    perm.click()
    expect(perm).to_have_attribute("aria-expanded", "true")
    menu = piece.locator('[data-menu="perm"]')
    menu.locator('[data-list="permission_mode"] .row[data-value="acceptEdits"]').click()
    expect(perm_chip(piece)).to_have_accessible_name("Permissions: Edits without asking")
    expect(piece.locator(".opt")).to_have_text("Options · 1")
    body, _ = previewed(page, piece)
    assert body["values"]["permission_mode"] == "acceptEdits", body
    page.keyboard.press("Escape")
    # Doesn't ask sets nothing before Turn on, is in the warning colour once on, and is gone
    # after the launch.
    perm_chip(piece).click()
    menu.locator('[data-list="permission_mode"] .row[data-value="bypassPermissions"]').click()
    expect(menu.get_by_role("button", name="Turn on")).to_be_visible()
    expect(perm_chip(piece)).to_have_accessible_name("Permissions: Edits without asking")
    menu.get_by_role("button", name="Turn on").click()
    expect(perm_chip(piece)).to_have_accessible_name("Permissions: Doesn't ask")
    kit.assert_colour(perm_chip(piece), "danger")
    body = launch(page, piece, "one launch that doesn't ask")
    assert body["values"]["permission_mode"] == "bypassPermissions", body
    expect(perm_chip(piece)).to_have_accessible_name("Permissions: Asks first")
    # Read-only takes a set permission mode off, says so, and the preview is not refused.
    perm_chip(piece).click()
    menu.locator('[data-list="permission_mode"] .row[data-value="acceptEdits"]').click()
    tools_chip(piece).click()
    expect(piece.locator('[data-menu="tools"] [data-goes]')).to_have_text(
        "Permission mode and Allowed tools go with it")
    piece.locator('[data-menu="tools"] .row[data-limit="read-only"]').click()
    expect(tools_chip(piece)).to_have_accessible_name("Tools: Read-only")
    expect(perm_chip(piece)).to_have_count(0)
    piece.locator("textarea").fill("read the tree and say what it holds")
    body, answer = previewed(page, piece)
    # The form sends every row; the mode is back at its shipped value, which a limit takes.
    assert body["values"]["tool_limit"] == "read-only" and body["values"]["permission_mode"] == "default", body
    assert not answer.get("refused"), answer


# --- room -----------------------------------------------------------------------------------

#: A title of 120 characters with no space in it, typed for the launch, as a rendered name
#: stops at 64.
LONG = "n" * 120

#: Whether the document, or the shell's panel the page scrolls in, scrolls sideways.
SIDEWAYS = """() => [document.documentElement, document.querySelector('#moxi-panel')]
  .filter(Boolean).some((box) => box.scrollWidth > box.clientWidth + 1)"""


def presses(piece) -> list:
    """Every control of the box that can be pressed now."""
    found = piece.locator(".box button:visible:not([disabled]), .box textarea:visible")
    return [found.nth(index) for index in range(found.count())]


def test_a_long_title_and_the_chips_cut_off_nothing_at_any_width(page, shell, work_dir):
    piece = kit.open_home(page)
    title(piece).click()
    popup(piece).get_by_role("textbox", name="This launch").fill(LONG)
    page.keyboard.press("Escape")
    expect(title(piece)).to_have_accessible_name(f"Title: {LONG}")
    browser.check_clipped(page, widths=[390, 1280, 1440, 1920])
    # At 1280 px with Options open beside the box (`Options · 1`, for the typed name).
    page.set_viewport_size({"width": 1280, "height": 900})
    piece.locator(".opt").click()
    expect(piece.get_by_role("complementary", name="Options")).to_be_visible()
    browser.check_clipped(page, widths=[1280], toggle_band=False)
    piece.locator(".opt").click()
    # At 390 px nothing scrolls sideways and every control of the box can be pressed.
    page.set_viewport_size({"width": 390, "height": 900})
    # The shell releases its desktop side panels when it handles the resize.
    expect(page.locator("#moxi-shell[data-panels]")).to_have_count(0)
    expect(tools_chip(piece)).to_be_visible()
    assert not page.evaluate(SIDEWAYS)
    controls = presses(piece)
    assert len(controls) >= 7, [control.evaluate("c => c.outerHTML.slice(0, 80)") for control in controls]
    for control in controls:
        control.click(trial=True)


def test_the_tools_chip_leaves_a_narrow_box_first_and_nothing_leaves_a_narrow_window(page, shell, work_dir):
    page.set_viewport_size({"width": 1440, "height": 900})
    piece = kit.open_home(page)
    expect(tools_chip(piece)).to_be_visible()
    # A box made narrow in a wide window, as a side panel makes it: the chip goes by measure.
    piece.evaluate("box => { box.style.display = 'block'; box.style.maxWidth = '460px'; }")
    expect(tools_chip(piece)).to_have_count(0)
    expect(perm_chip(piece)).to_be_visible()
    expect(piece.locator(".go")).to_be_visible()
    piece.evaluate("box => { box.style.maxWidth = ''; }")
    expect(tools_chip(piece)).to_be_visible()
    # At 720 px and under nothing leaves: the chips wrap, each at least 32 px high.
    page.set_viewport_size({"width": 600, "height": 900})
    piece.evaluate("box => { box.style.maxWidth = '360px'; }")
    for chip in (piece.locator(".plus"), piece.locator(".chip"), perm_chip(piece), tools_chip(piece),
                 piece.get_by_role("button", name="Options", exact=True)):
        expect(chip).to_be_visible()
        assert chip.bounding_box()["height"] >= 32, chip
    assert not page.evaluate(SIDEWAYS)


# --- the render test ------------------------------------------------------------------------

@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_box_with_its_title_and_chips_renders_whole(shell, fake, work_dir, ui_contexts, ui_render, tmp_path):
    shots: list[str] = []
    done = shell.moxi("projects", "set", "proj-a", "--lead", "planner")
    assert done.returncode == 0, done.stdout + done.stderr

    def shoot(page, state: str, width: int, scheme: str) -> None:
        shot = tmp_path / f"box-{state}-{width}-{scheme}.png"
        page.screenshot(path=str(shot), animations="disabled")
        shots.append(str(shot))

    for scheme in ("light", "dark"):
        for width in (390, 1280, 1440, 1920):
            page = ui_contexts(shell, viewport={"width": width, "height": 900}, color_scheme=scheme).pages[0]
            piece = kit.open_home(page)
            place = piece.get_by_role("button", name=re.compile(r"^Where it works:"))
            place.click()
            piece.get_by_role("option", name=re.compile(r"^proj-a\b")).click()
            expect(place).to_have_accessible_name("Where it works: Project proj-a, agent planner")
            expect(title(piece)).to_have_accessible_name(re.compile(r"^Title: \S"))
            shoot(page, "closed", width, scheme)
            title(piece).click()
            expect(popup(piece).locator("[data-editor]")).to_be_visible()
            shoot(page, "title", width, scheme)
            page.keyboard.press("Escape")
            perm_chip(piece).click()
            expect(piece.locator('[data-menu="perm"]')).to_be_visible()
            shoot(page, "perm", width, scheme)
            page.keyboard.press("Escape")
            # The named project shares the row with Tools, and so does the Options word, which
            # counts the lead's name filled by default. At 1280 and 1440 px the chip moves into
            # Options.
            if width in (1280, 1440):
                expect(tools_chip(piece)).to_have_count(0)
            else:
                expect(tools_chip(piece)).to_be_visible()
                tools_chip(piece).click()
                expect(piece.locator('[data-menu="tools"]')).to_be_visible()
                shoot(page, "tools", width, scheme)
                page.keyboard.press("Escape")
            perm_chip(piece).click()
            menu = piece.locator('[data-menu="perm"]')
            menu.locator('[data-list="permission_mode"] .row[data-value="bypassPermissions"]').click()
            menu.get_by_role("button", name="Turn on").click()
            expect(perm_chip(piece)).to_have_accessible_name("Permissions: Doesn't ask")
            page.keyboard.press("Escape")
            shoot(page, "danger", width, scheme)
            if scheme == "light" and width == 1280:
                ui_render(page, module="ui", route="box/project/proj-a", fixed_text=True)
            page.close()
    assert len(shots) == 36
