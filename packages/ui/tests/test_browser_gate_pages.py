"""The gateway's gate pages in a browser, as a phone meets them through the phone bridge:
their frame (the top line with `Moxi` as text and the page's plain name, the title, one
column at most 400 px wide, the accent on the one button), their theme colour, the words
for an answer a page's own table doesn't name, and pairing: the check before a name is
typed, the expired screen, both second steps, and each answer's words; and signing in:
signed out, removed at the desk (from begin's `ended` before any tap, and from finish's
`reason`), refused with `Try again`, and a browser with no passkeys; and the offline
page: the case the worker saw and when Moxi last answered. An answer no
gateway gives on cue (a status, no answer) is played by the page's route. Each is read at 360 and 400 px, on a full
install (the fixture module beside this environment's) and a small one (the core and ui),
under the gateway's policy with no violation."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from moxi import modules
from moxi_ui.testing import WAIT_MS
from moxi_ui.testing.browser import check_clipped
from moxi_ui.testing.phone import ORIGIN, PhoneBridge, gateway_shell, watch_loads

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The widths a gate page is read at, in CSS px.
WIDTHS = (360, 400)
#: The gate pages, path to plain name.
NAMES = {"/offline": "Offline", "/pair": "Pair this phone", "/signin": "Sign in"}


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
        # The worker stays out, so a page's route sees each of its requests.
        context_args.setdefault("service_workers", "block")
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
        if path == "/offline":
            # The gateway sends a navigation there to sign-in: the worker shows it.
            _as_the_worker_makes_it(page, "away", None)
        else:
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
    dark, dark_errors = phone(WIDTHS[1])
    dark.goto("/signin")
    # Firefox loses the emulated colour scheme when it first opens the gateway origin.
    dark.emulate_media(color_scheme="dark")
    expect(dark.get_by_role("button", name="Sign in with a passkey")).to_be_visible()
    assert dark.evaluate("matchMedia('(prefers-color-scheme: dark)').matches")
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


# --- pairing --------------------------------------------------------------------------------


def _link(shell) -> str:
    """A pairing link the desk made just now."""
    status, data = shell.session().post("/m/ui/api/gateway/pair")
    assert status == 200, data
    return data["url"]


def _lines(page) -> list[str]:
    return page.locator("main p").all_inner_texts()


#: The expired screen's lines.
EXPIRED = ["This pairing link no longer works.",
           "A link works once, for two minutes, and not after the page is reloaded.",
           "Make a new one at the desk: Settings › ui › Pair a phone. Then scan it with this phone."]
#: The pairing page's first screen, at the bridge's host.
FIRST = ["Pair this phone with Moxi on gw.moxi.test.",
         "Next, this phone makes a passkey, so signing in later is one tap and an unlock.",
         "It will read Moxi's pages. It cannot launch, send or change a setting."]


def _expired(page, width: int) -> None:
    expect(page.locator("main p")).to_have_text(EXPIRED)
    expect(page.locator("main p").first.locator("strong")).to_have_text(EXPIRED[0])
    expect(page.locator("main p.dim")).to_have_text(EXPIRED[2:])
    expect(page.locator("input")).to_have_count(0)
    expect(page.get_by_role("button")).to_have_count(0)
    # The desk's place stays on one line.
    expect(page.locator("main .place")).to_have_text("Settings › ui › Pair a phone")
    _framed(page, "Pair this phone", width)


def _first(page) -> None:
    expect(page.locator("main p")).to_have_text(FIRST)
    expect(page.get_by_label("A name for this phone")).to_be_editable()
    expect(page.get_by_role("button")).to_have_count(1)


@pytest.mark.parametrize("width", WIDTHS)
def test_a_spent_link_shows_the_expired_screen_before_a_name_is_typed(gate, phone, width):
    shell, _bridge = gate
    link = _link(shell)
    # Opening the link spends nothing: a second open of it still asks for the name.
    looked, _ = phone(width)
    looked.goto(link)
    _first(looked)
    page, errors = phone(width)
    page.goto(link)
    _first(page)
    _framed(page, "Pair this phone", width)
    assert "#" not in page.url and "c=" not in page.url
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("button", name=re.compile("passkey"))).to_be_visible()
    # Spent now: the link and a page with no code each say so at once.
    for opened in (link, "/pair"):
        later, later_errors = phone(width)
        later.goto(opened)
        _expired(later, width)
        assert later_errors == [], opened
    # The page drops the code from its address, so a reload of a live link's page says so too.
    fresh, _ = phone(width)
    fresh.goto(_link(shell))
    _first(fresh)
    fresh.reload()
    _expired(fresh, width)
    assert errors == []


def test_a_link_spent_after_its_check_shows_the_expired_screen_at_continue(gate, phone):
    shell, _bridge = gate
    link = _link(shell)
    page, _ = phone()
    page.goto(link)
    _first(page)
    other, _ = phone()
    other.goto(link)
    other.get_by_role("button", name="Continue").click()
    expect(other.get_by_role("button", name=re.compile("passkey"))).to_be_visible()
    page.get_by_role("button", name="Continue").click()
    _expired(page, WIDTHS[0])


@pytest.mark.parametrize("status", [0, 500])
def test_a_check_with_no_answer_or_another_status_leaves_it_to_begin(gate, phone, status):
    shell, _bridge = gate
    page, _ = phone()
    _answering(page, "**/api/pair/check", status)
    page.goto(_link(shell))
    _first(page)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("button", name=re.compile("passkey"))).to_be_visible()


def test_an_empty_name_and_a_refused_name_keep_the_field_and_continue(gate, phone):
    shell, _bridge = gate
    page, _ = phone()
    page.goto(_link(shell))
    field = page.get_by_label("A name for this phone")
    field.fill("   ")
    page.get_by_role("button", name="Continue").click()
    status = page.locator("[role=status] p")
    expect(status).to_have_text(["Give the phone a name."])
    expect(status.locator("strong")).to_have_text("Give the phone a name.")
    expect(field).to_be_editable()
    _answering(page, "**/api/pair/begin", 400)
    field.fill("pocket")
    page.get_by_role("button", name="Continue").click()
    expect(status).to_have_text(["A name is 1 to 64 characters on one line."])
    expect(field).to_be_editable()
    expect(page.get_by_role("button", name="Continue")).to_be_enabled()
    expect(page.get_by_text("a server text no page shows")).to_have_count(0)
    check_clipped(page, widths=WIDTHS, toggle_band=False)


@pytest.mark.parametrize("status", sorted(STATUS_LINES))
def test_a_begin_with_no_answer_a_503_or_another_status_keeps_continue(gate, phone, status):
    shell, _bridge = gate
    page, _ = phone()
    page.goto(_link(shell))
    _first(page)
    _answering(page, "**/api/pair/begin", status)
    page.get_by_role("button", name="Continue").click()
    expect(page.locator("[role=status] p")).to_have_text(STATUS_LINES[status])
    expect(page.get_by_role("button", name="Continue")).to_be_enabled()
    expect(page.get_by_label("A name for this phone")).to_be_editable()


def _second(page, name: str, *, passkey: bool, width: int) -> None:
    good = f"The link is good. Name: {name}."
    if passkey:
        expect(page.locator("main p")).to_have_text(
            [good, "Unlock the phone when it asks. Finish within two minutes."])
        button = page.get_by_role("button", name="Create a passkey")
    else:
        expect(page.locator("main p")).to_have_text(
            [good, "This browser can't make a passkey on this phone.",
             "Without a passkey, this phone signs in again only by pairing again at the desk. "
             "Finish within two minutes."])
        button = page.get_by_role("button", name="Pair without a passkey")
    expect(page.get_by_role("button")).to_have_count(1)
    expect(page.locator("input")).to_have_count(0)
    assert _colour(button, "backgroundColor") == _accent(page)
    _framed(page, "Pair this phone", width)


def _to_second(page, link: str, name: str = "pocket") -> None:
    page.goto(link)
    page.get_by_label("A name for this phone").fill(name)
    page.get_by_role("button", name="Continue").click()


@pytest.mark.parametrize("width", WIDTHS)
def test_without_a_platform_passkey_the_second_step_pairs_without_one_and_opens_home(gate, phone, width):
    shell, _bridge = gate
    page, errors = phone(width)
    _to_second(page, _link(shell))
    _second(page, "pocket", passkey=False, width=width)
    page.get_by_role("button", name="Pair without a passkey").click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    assert errors == []


_AUTHENTICATORS: dict[int, str] = {}


def _authenticator(page, *, verified: bool = True):
    """A CDP session on `page` with a platform passkey authenticator added."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("WebAuthn.enable")
    made = cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
        "protocol": "ctap2", "transport": "internal", "hasResidentKey": True,
        "hasUserVerification": True, "isUserVerified": verified}})
    _AUTHENTICATORS[id(cdp)] = made["authenticatorId"]
    return cdp


def _first_authenticator(cdp) -> str:
    return _AUTHENTICATORS[id(cdp)]


@pytest.mark.parametrize("width", WIDTHS)
def test_with_a_platform_passkey_the_second_step_makes_one_and_opens_home(ui_browser, gate, phone, width):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    shell, _bridge = gate
    page, errors = phone(width)
    _authenticator(page)
    _to_second(page, _link(shell), "a phone with a longer name than most")
    _second(page, "a phone with a longer name than most", passkey=True, width=width)
    page.get_by_role("button", name="Create a passkey").click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    assert errors == []


def test_a_passkey_prompt_that_threw_says_todays_words_and_keeps_the_button(ui_browser, gate, phone):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    shell, _bridge = gate
    page, _ = phone()
    _authenticator(page, verified=False)
    _to_second(page, _link(shell))
    page.get_by_role("button", name="Create a passkey").click()
    expect(page.locator("[role=status] p")).to_have_text([re.compile(r"^(No passkey was used|The passkey prompt failed)")])
    expect(page.get_by_role("button", name="Create a passkey")).to_be_enabled()


#: The finish answers that end a pairing, and the page's whole screen for each.
FINISH_ENDS = {
    403: ["This pairing wasn't accepted.",
          "It took longer than two minutes, or the passkey didn't check out.",
          "Make a new link at the desk: Settings › ui › Pair a phone."],
    409: ["Moxi keeps at most 20 phones.",
          "Remove one at the desk, in Settings › ui, then pair again."],
}


@pytest.mark.parametrize("status", sorted(FINISH_ENDS))
def test_a_finish_refused_or_over_twenty_phones_ends_on_its_words_with_no_button(gate, phone, status):
    shell, _bridge = gate
    page, _ = phone()
    _to_second(page, _link(shell))
    _answering(page, "**/api/pair/finish", status)
    page.get_by_role("button", name="Pair without a passkey").click()
    expect(page.locator("main p")).to_have_text(FINISH_ENDS[status])
    expect(page.locator("main p").first.locator("strong")).to_have_text(FINISH_ENDS[status][0])
    expect(page.get_by_role("button")).to_have_count(0)
    expect(page.get_by_text("a server text no page shows")).to_have_count(0)
    check_clipped(page, widths=WIDTHS, toggle_band=False)


def test_a_finish_with_no_answer_keeps_its_button_and_one_with_no_key_says_todays_words(gate, phone):
    shell, _bridge = gate
    page, _ = phone()
    _to_second(page, _link(shell))
    _answering(page, "**/api/pair/finish", 0)
    page.get_by_role("button", name="Pair without a passkey").click()
    expect(page.locator("[role=status] p")).to_have_text(STATUS_LINES[0])
    expect(page.get_by_role("button", name="Pair without a passkey")).to_be_enabled()
    page.unroute("**/api/pair/finish")
    page.route("**/api/pair/finish", lambda route: route.fulfill(
        status=200, content_type="application/json", body="{}"))
    page.get_by_role("button", name="Pair without a passkey").click()
    expect(page.locator("main p")).to_have_text(
        ["This browser keeps no data for this page, so it can't stay signed in."])
    expect(page.get_by_role("button")).to_have_count(0)


# --- signing in -----------------------------------------------------------------------------


#: The signed-out screen's lines, at the bridge's host.
SIGNED_OUT = ["This phone is signed out of Moxi on gw.moxi.test.",
              "A sign-in lasts 7 days, or 12 hours without a visit.",
              "Paired without a passkey? Pair again at the desk: Settings › ui › Pair a phone."]
#: The removed screen's lines.
REMOVED = ["This phone was removed at the desk.",
           "Moxi on gw.moxi.test no longer takes its passkey. Nothing from Moxi is kept on this phone.",
           "To read Moxi here again, pair it again at the desk: Settings › ui › Pair a phone."]
#: The refused screen's lines.
REFUSED = ["Moxi didn't take this phone's passkey.",
           "The phone may have been removed at the desk, or Moxi's address changed since it paired.",
           "If it still fails, pair again at the desk: Settings › ui › Pair a phone."]


def _signed_out(page, width: int) -> None:
    expect(page.locator("main p")).to_have_text(SIGNED_OUT)
    expect(page.locator("main p.dim")).to_have_text(SIGNED_OUT[1:])
    button = page.get_by_role("button", name="Sign in with a passkey")
    expect(button).to_be_enabled()
    expect(page.get_by_role("button")).to_have_count(1)
    assert _colour(button, "backgroundColor") == _accent(page)
    _framed(page, "Sign in", width)


def _removed(page, width: int) -> None:
    expect(page.locator("main p")).to_have_text(REMOVED)
    expect(page.locator("main p").first.locator("strong")).to_have_text(REMOVED[0])
    expect(page.locator("main p.dim")).to_have_text(REMOVED[2:])
    expect(page.get_by_role("button")).to_have_count(0)
    _framed(page, "Sign in", width)


def _paired(page, shell, name: str) -> str:
    """Pairs `page`'s phone as `name`, with a passkey when its browser makes one, and
    returns the device's id."""
    _to_second(page, _link(shell), name)
    page.get_by_role("button", name=re.compile("passkey")).click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    status, data = shell.session().get("/m/ui/api/gateway/devices")
    assert status == 200, data
    (device,) = [row["id"] for row in data["devices"] if row["name"] == name]
    return device


#: The sign-in page a page whose session ended goes to by itself, and the same page once it
#: has taken its `n` off.
_ENDED = re.compile(r"/signin(\?n=[0-9a-f]+)?$")


def _revoke(page, shell, device: str) -> None:
    """Revokes `device` and waits until `page`, signed in as it, has gone to the sign-in
    page by itself: the revoke ends the page's session, its stream with it, and the stream
    opened again is refused, so the page moves. A test that left the page sooner would meet
    that move in its own next navigation."""
    status, data = shell.session().post("/m/ui/api/gateway/revoke", {"id": device})
    assert status == 200, data
    page.wait_for_url(_ENDED)


@pytest.mark.parametrize("width", WIDTHS)
def test_a_signed_out_phone_sees_the_sign_in_with_one_button(gate, phone, width):
    page, errors = phone(width)
    page.goto("/signin")
    _signed_out(page, width)
    assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
def test_a_revoked_phones_sign_in_page_shows_the_removed_screen_with_no_tap(gate, phone, width):
    shell, _bridge = gate
    page, errors = phone(width)
    name = f"removed before a tap at {width}"
    _revoke(page, shell, _paired(page, shell, name))
    # The signed-in page the revoke ended is left first: what it reports isn't the sign-in's.
    page.goto("about:blank")
    errors.clear()
    begins: list[str] = []
    page.on("request", lambda request: begins.append(request.url)
            if request.url.endswith("/api/signin/begin") else None)
    page.goto("/signin")
    _removed(page, width)
    assert len(begins) == 1
    # A reload offers the sign-in again, for a phone paired anew that offered its old passkey.
    page.reload()
    _signed_out(page, width)
    assert errors == []


def test_a_removed_passkey_shows_the_removed_screen_from_finishs_reason(ui_browser, gate, phone):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    shell, _bridge = gate
    page, _ = phone()
    _authenticator(page)
    _revoke(page, shell, _paired(page, shell, "removed at its tap"))
    # With no cookie, begin can't say it: the passkey's finish does.
    page.context.clear_cookies()
    page.goto("/signin")
    _signed_out(page, WIDTHS[0])
    page.get_by_role("button", name="Sign in with a passkey").click()
    _removed(page, WIDTHS[0])


def test_a_refused_passkey_shows_try_again_which_prompts_with_a_new_challenge(ui_browser, gate, phone):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    shell, _bridge = gate
    page, _ = phone()
    _authenticator(page)
    _paired(page, shell, "refused once")
    page.context.clear_cookies()
    challenges: list[str] = []

    def on_response(response) -> None:
        if response.url.endswith("/api/signin/begin") and response.status == 200:
            challenges.append(response.json()["options"]["challenge"])

    page.on("response", on_response)
    page.route("**/api/signin/finish", lambda route: route.fulfill(status=403, body=""))
    page.goto("/signin")
    page.get_by_role("button", name="Sign in with a passkey").click()
    expect(page.locator("main p")).to_have_text(REFUSED)
    expect(page.locator("main p").first.locator("strong")).to_have_text(REFUSED[0])
    again = page.get_by_role("button", name="Try again")
    expect(page.get_by_role("button")).to_have_count(1)
    # Try again is plain: the accent stays off it.
    assert _colour(again, "backgroundColor") != _accent(page)
    _framed(page, "Sign in", WIDTHS[0])
    check_clipped(page, widths=WIDTHS, toggle_band=False)
    page.unroute("**/api/signin/finish")
    before = len(challenges)
    again.click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    assert len(challenges) == before + 1 and len(set(challenges)) == len(challenges)


def test_a_browser_with_no_passkeys_says_so_and_the_pair_again_line_with_no_button(gate, phone):
    page, _ = phone()
    page.add_init_script("delete window.PublicKeyCredential;")
    page.goto("/signin")
    lines = ["This browser has no passkeys here.", SIGNED_OUT[2]]
    expect(page.locator("main p")).to_have_text(lines)
    expect(page.locator("main p").first.locator("strong")).to_have_text(lines[0])
    expect(page.get_by_role("button")).to_have_count(0)
    _framed(page, "Sign in", WIDTHS[0])
    check_clipped(page, widths=WIDTHS, toggle_band=False)


def test_a_prompt_that_threw_and_a_browser_that_keeps_nothing_say_todays_words(ui_browser, gate, phone):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    shell, _bridge = gate
    page, _ = phone()
    cdp = _authenticator(page)
    _paired(page, shell, "says today's words")
    page.context.clear_cookies()
    page.goto("/signin")
    authenticator = cdp.send("WebAuthn.getCredentials", {"authenticatorId": _first_authenticator(cdp)})
    assert authenticator["credentials"]
    cdp.send("WebAuthn.setUserVerified", {"authenticatorId": _first_authenticator(cdp),
                                          "isUserVerified": False})
    button = page.get_by_role("button", name="Sign in with a passkey")
    button.click()
    expect(page.locator("[role=status] p")).to_have_text(
        [re.compile(r"^(No passkey was used|The passkey prompt failed)")])
    expect(button).to_be_enabled()
    cdp.send("WebAuthn.setUserVerified", {"authenticatorId": _first_authenticator(cdp),
                                          "isUserVerified": True})
    page.route("**/api/signin/finish", lambda route: route.fulfill(
        status=200, content_type="application/json", body="{}"))
    button.click()
    expect(page.locator("[role=status] p")).to_have_text(
        ["This browser keeps no data for this page, so it can't stay signed in."])
    expect(button).to_be_enabled()


@pytest.mark.parametrize("status", sorted(STATUS_LINES))
def test_a_finish_with_no_answer_a_503_or_another_status_keeps_the_button(ui_browser, gate, phone, status):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    shell, _bridge = gate
    page, _ = phone()
    _authenticator(page)
    _paired(page, shell, f"finish answered {status}")
    page.context.clear_cookies()
    _answering(page, "**/api/signin/finish", status)
    page.goto("/signin")
    page.get_by_role("button", name="Sign in with a passkey").click()
    expect(page.locator("[role=status] p")).to_have_text(STATUS_LINES[status])
    expect(page.get_by_role("button", name="Sign in with a passkey")).to_be_enabled()
    expect(page.get_by_text("a server text no page shows")).to_have_count(0)


# --- offline --------------------------------------------------------------------------------

#: The offline page's lines for each case the worker saw, at the bridge's host.
OFFLINE = {
    "away": ["Can't reach the computer.",
             "gw.moxi.test may be asleep or off, or the connection to it may be off on this phone or on "
             "the computer."],
    "down": ["The computer answered, but Moxi didn't.",
             "Moxi isn't running on gw.moxi.test, or its phone access is off."],
}
#: The line under Try again.
RETRY = "Tries again every 30 seconds while this page is open."
#: The page's last line.
KEPT = "Nothing from Moxi is kept on this phone, so its pages show again when it answers."
#: A day, in milliseconds.
DAY_MS = 24 * 60 * 60 * 1000


#: The gateway's `/offline`, read in the page: its text and headers.
OWN_OFFLINE = """async () => {
  const answer = await fetch("/offline", {cache: "no-store"});
  return [await answer.text(), Object.fromEntries(answer.headers)];
}"""


def _as_the_worker_makes_it(page, reach: str, last_ms: int | None) -> None:
    """Opens `/offline` as the worker shows it: the gateway's own page and headers, its
    root marked with the case the worker saw, when the gateway last answered, and the zone
    and clock to say it in. The worker stays out, so the page's route marks it."""
    page.goto("/offline")
    body, headers = page.evaluate(OWN_OFFLINE)
    assert "content-security-policy" in headers, headers
    marks = f'data-reach="{reach}" data-time-zone="UTC" data-clock="24-hour"'
    if last_ms is not None:
        marks += f' data-last-answered="{last_ms}"'
    marked = body.replace("<html", f"<html {marks}", 1)
    page.route("**/offline", lambda route: route.fulfill(status=200, headers=headers, body=marked))
    page.goto("/offline")


def _facts_row(page, value: str) -> None:
    """When Moxi last answered as the page's facts row, `value` its value: the dim key at
    the row's left, the value at its right, a rule above and below, between the reason
    and Try again."""
    row = page.locator("main .facts > div")
    expect(row).to_have_count(1)
    key, fact = row.locator(".k"), row.locator(".f")
    expect(key).to_have_text("Moxi last answered")
    expect(fact).to_have_text(value)
    box, key_box, fact_box = _box(row), _box(key), _box(fact)
    assert key_box["x"] < fact_box["x"]
    assert key_box["x"] == pytest.approx(box["x"] + 2, abs=1)
    assert fact_box["x"] + fact_box["width"] == pytest.approx(box["x"] + box["width"] - 2, abs=1)
    assert key_box["y"] == pytest.approx(fact_box["y"], abs=4)
    assert _colour(key, "color") == _colour(page.locator("main p.dim").first, "color")
    assert _colour(key, "color") != _colour(fact, "color")
    facts = page.locator("main .facts")
    for side, node in (("Top", facts), ("Bottom", row)):
        assert _colour(node, f"border{side}Style") == "solid", side
        assert _colour(node, f"border{side}Width") == "1px", side
    reason, button = _box(page.locator("main .say-box")), _box(page.get_by_role("button"))
    assert reason["y"] + reason["height"] < box["y"]
    assert box["y"] + box["height"] < button["y"]


def _under_and_after(page) -> None:
    """The retry line 10 px under Try again, and the page's last line 22 px under it."""
    button = _box(page.get_by_role("button", name="Try again"))
    retry = _box(page.locator("main p.dim", has_text=RETRY))
    kept = _box(page.locator("main p.dim", has_text=KEPT))
    assert retry["y"] - (button["y"] + button["height"]) == pytest.approx(10, abs=0.5)
    assert kept["y"] - (retry["y"] + retry["height"]) == pytest.approx(22, abs=0.5)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("reach", sorted(OFFLINE))
def test_the_offline_page_says_its_case_and_yesterday_for_a_last_answer_a_day_back(
        gate, phone, reach, width):
    page, errors = phone(width)
    now_ms = page.evaluate("Date.now()")
    last_ms = now_ms - DAY_MS
    _as_the_worker_makes_it(page, reach, last_ms)
    when = page.evaluate("""(ms) => {
      const d = new Date(ms);
      return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
    }""", last_ms)
    lines = page.locator("main p")
    expect(lines).to_have_text([*OFFLINE[reach], RETRY, KEPT])
    expect(lines.first.locator("strong")).to_have_text(OFFLINE[reach][0])
    expect(page.locator("main p.dim")).to_have_text([RETRY, KEPT])
    _facts_row(page, f"yesterday {when}")
    _under_and_after(page)
    button = page.get_by_role("button")
    expect(button).to_have_count(1)
    expect(button).to_have_text("Try again")
    assert _colour(button, "backgroundColor") == _accent(page)
    expect(page.get_by_text(re.compile("Tailscale"))).to_have_count(0)
    _framed(page, "Offline", width)
    assert errors == [], errors


@pytest.mark.parametrize("width", WIDTHS)
def test_the_offline_page_with_no_last_answer_leaves_its_row_out_and_try_again_loads_it_again(
        gate, phone, width):
    page, errors = phone(width)
    _as_the_worker_makes_it(page, "down", None)
    expect(page.locator("main p")).to_have_text([*OFFLINE["down"], RETRY, KEPT])
    # With no last answer the facts row is left out whole, its rules too.
    expect(page.locator("main .facts")).to_have_count(0)
    assert page.evaluate("""() => [...document.querySelectorAll("main *")].filter(
      (node) => getComputedStyle(node).borderTopStyle !== "none" && node.tagName !== "BUTTON").length""") == 0
    _under_and_after(page)
    with page.expect_navigation():
        page.get_by_role("button", name="Try again").click()
    expect(page.locator("main p")).to_have_text([*OFFLINE["down"], RETRY, KEPT])
    # The policy allows no eval, so the navigation's type is read, not waited for.
    assert page.evaluate("() => performance.getEntriesByType('navigation')[0].type") == "reload"
    assert errors == [], errors
