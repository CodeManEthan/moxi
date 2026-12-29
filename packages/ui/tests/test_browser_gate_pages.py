"""The gateway's gate pages in a browser, as a phone meets them through the phone bridge:
their frame (the top line with `Moxi` as text and the page's plain name, the title, one
column at most 400 px wide, the accent on the one button), their theme colour, and the words
for an answer a page's own table doesn't name. Each is read at 360 and 400 px, on a full
install (the fixture module beside this environment's) and a small one (the core and ui),
under the gateway's policy with no violation."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from moxi import modules
from moxi_ui.testing import WAIT_MS
from moxi_ui.testing.browser import check_clipped
from moxi_ui.testing.phone import PhoneBridge, gateway_shell, watch_loads

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The widths a gate page is read at, in CSS px.
WIDTHS = (360, 400)
#: The gate pages, path to plain name.
NAMES = {"/pair": "Pair this phone", "/signin": "Sign in"}


@pytest.fixture(scope="module", params=["full", "small"])
def gate(request, tmp_path_factory, fixture_site):
    """A gateway-mode shell, the full install or the small one, and the bridge to it."""
    home = tmp_path_factory.mktemp(f"gate-{request.param}")
    if request.param == "full":
        shell = gateway_shell(home, [fixture_site])
    else:
        others = [found.name for found in modules.scan() if found.name != "ui"]
        shell = gateway_shell(home, leave_out=others)
    bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture
def phone(ui_browser, gate):
    """`phone(width, **context_args)`: a new page of a fresh phone context through the
    gate's bridge, `width` CSS px wide, and the errors its console reports."""
    _shell, bridge = gate
    engine = ui_browser.browser_type.name
    opened: list = []

    def open_page(width: int = WIDTHS[0], **context_args):
        if not opened:
            opened.append(bridge.launch(ui_browser.browser_type))
        args = PhoneBridge.context_args(engine, **context_args)
        args["viewport"] = {"width": width, "height": 800}
        context = opened[0].new_context(**args)
        context.set_default_timeout(WAIT_MS)
        watch_loads(context)
        page = context.new_page()
        errors: list[str] = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: errors.append(str(err)))
        return page, errors

    try:
        yield open_page
    finally:
        for browser in opened:
            browser.close()


def _box(locator) -> dict:
    box = locator.bounding_box()
    assert box is not None
    return box


def _colour(locator, prop: str) -> str:
    return locator.evaluate(f"(node) => getComputedStyle(node).{prop}")


def _accent(page) -> str:
    """The accent as the page draws it, read off a probe in the page's own sheet."""
    return page.evaluate("""() => {
      const probe = document.createElement("button");
      probe.className = "go";
      document.body.append(probe);
      const value = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return value;
    }""")


def _framed(page, name: str, width: int) -> None:
    """The frame of a gate page named `name`, as `width` px shows it."""
    expect(page).to_have_title(f"{name} - Moxi")
    top = page.locator("header.top")
    expect(top.locator(".moxi")).to_have_text("Moxi")
    expect(top.locator(".name")).to_have_text(name)
    expect(top.locator("a")).to_have_count(0)
    expect(page.locator("h1")).to_have_count(0)
    main = page.locator("main")
    column = _box(main)
    assert column["width"] <= 400 and column["x"] >= 0 and column["x"] + column["width"] <= width
    assert _box(top)["x"] == pytest.approx(column["x"], abs=1)
    heavy = page.locator("main strong").first
    if heavy.count():
        assert int(_colour(heavy, "fontWeight")) >= 600
    for dim in page.locator("main p.dim").all():
        assert _colour(dim, "color") != _colour(page.locator("body"), "color")
    check_clipped(page, widths=(width,), toggle_band=False)


def _theme_colours(page) -> list[tuple[str | None, str]]:
    return page.evaluate("""() => [...document.querySelectorAll('meta[name="theme-color"]')]
      .map((meta) => [meta.getAttribute("media"), meta.content])""")


@pytest.mark.parametrize("width", WIDTHS)
def test_each_gate_page_has_the_top_line_its_plain_name_one_column_and_a_theme_colour_per_scheme(
        gate, phone, width):
    for path, name in NAMES.items():
        page, errors = phone(width)
        page.goto(path)
        page.locator("main > *").first.wait_for()
        _framed(page, name, width)
        metas = _theme_colours(page)
        assert [media for media, _ in metas] == ["(prefers-color-scheme: light)",
                                                 "(prefers-color-scheme: dark)"], path
        assert all(re.fullmatch(r"#[0-9a-f]{6}", value) for _, value in metas), metas
        # The light theme colour is the page's own background in the light scheme.
        assert _colour(page.locator("body"), "backgroundColor") == page.evaluate(
            """(hex) => { const probe = document.createElement("i"); probe.style.color = hex;
              document.body.append(probe); const value = getComputedStyle(probe).color;
              probe.remove(); return value; }""", metas[0][1])
        assert errors == [], (path, errors)


def test_the_one_button_is_in_the_accent_and_the_dark_scheme_takes_the_dark_colours(gate, phone):
    page, errors = phone(WIDTHS[1])
    page.goto("/signin")
    button = page.get_by_role("button", name="Sign in with a passkey")
    expect(button).to_be_visible()
    expect(page.get_by_role("button")).to_have_count(1)
    assert _colour(button, "backgroundColor") == _accent(page)
    light_bg = _colour(page.locator("body"), "backgroundColor")
    dark, dark_errors = phone(WIDTHS[1], color_scheme="dark")
    dark.goto("/signin")
    expect(dark.get_by_role("button", name="Sign in with a passkey")).to_be_visible()
    assert _colour(dark.locator("body"), "backgroundColor") != light_bg
    assert errors == dark_errors == []


#: An answer of each kind no page's table names, and the lines the page shows for it.
STATUS_LINES = {
    503: ["Moxi on gw.moxi.test has no address for phones right now.",
          "Settings › ui at the desk says why."],
    0: ["No answer from the computer.", "Check that it's awake, then try again."],
    500: ["The computer answered 500."],
}


def _answering(page, path: str, status: int) -> None:
    def answer(route):
        if status == 0:
            route.abort()
        else:
            route.fulfill(status=status, content_type="application/json",
                          body='{"error": "a server text no page shows"}')
    page.route(path, answer)


@pytest.mark.parametrize("status", sorted(STATUS_LINES))
def test_no_answer_a_503_and_another_status_say_their_lines_and_the_button_stays(gate, phone, status):
    page, _errors = phone(WIDTHS[0])
    _answering(page, "**/api/signin/begin", status)
    page.goto("/signin")
    lines = page.locator("[role=status] p")
    expect(lines).to_have_text(STATUS_LINES[status])
    expect(lines.first.locator("strong")).to_have_text(STATUS_LINES[status][0])
    expect(page.get_by_text("a server text no page shows")).to_have_count(0)
    expect(page.get_by_role("button", name="Sign in with a passkey")).to_be_enabled()
    check_clipped(page, widths=WIDTHS, toggle_band=False)
