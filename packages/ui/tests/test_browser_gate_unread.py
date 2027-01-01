"""The gateway's gate pages while the device file can't be read, as a phone meets them
through the phone bridge: a pairing's begin and a sign-in's finish answer 503 with
`{"reason": "unread"}`, the page says the computer can't read its list of phones over
`Try again in a moment.`, its button stays, and once the file reads again the same tap
goes on. Read at 390 and 1280 px, on a small install (the core and ui)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from playwright.sync_api import expect

from moxi import modules
from moxi_ui.gateway.devices import devices_path
from moxi_ui.testing import WAIT_MS
from moxi_ui.testing.browser import check_clipped
from moxi_ui.testing.phone import ORIGIN, PhoneBridge, gateway_shell, watch_loads

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The widths the pages are read at, in CSS px: a phone's and a desk's.
WIDTHS = (390, 1280)
#: The page's lines while the device file can't be read, at the bridge's host.
UNREAD = ["Moxi on gw.moxi.test can't read its list of phones right now.",
          "Try again in a moment."]


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    """A gateway-mode shell of the core and ui, and the bridge to it."""
    home = tmp_path_factory.mktemp("gate-unread")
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
    """`phone(width)`: a new page of a fresh phone context through the gate's bridge,
    `width` CSS px wide, and the errors its console reports."""
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("passkeys run in Chromium only, against its CDP virtual authenticator")
    _shell, bridge = gate
    opened: list = []

    def open_page(width: int):
        if not opened:
            opened.append(bridge.launch(ui_browser.browser_type))
        args = PhoneBridge.context_args("chromium", service_workers="block")
        args["viewport"] = {"width": width, "height": 800}
        context = opened[0].new_context(**args)
        context.set_default_timeout(WAIT_MS)
        watch_loads(context)
        page = context.new_page()
        errors: list[str] = []
        # The 503 itself is logged as a failed load; anything else is an error.
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error"
                and "503" not in msg.text else None)
        page.on("pageerror", lambda err: errors.append(str(err)))
        cdp = page.context.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "transport": "internal", "hasResidentKey": True,
            "hasUserVerification": True, "isUserVerified": True}})
        return page, errors

    try:
        yield open_page
    finally:
        for browser in opened:
            browser.close()


@contextmanager
def _unread(shell) -> Iterator[None]:
    """The shell's device file broken for the block, and as it was after it."""
    path = devices_path(shell.state_dir("ui"))
    good = path.read_bytes() if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"format": 1, "devices": [')
    try:
        yield
    finally:
        if good is None:
            path.unlink()
        else:
            path.write_bytes(good)


def _link(shell) -> str:
    """A pairing link the desk made just now."""
    status, data = shell.session().post("/m/ui/api/gateway/pair")
    assert status == 200, data
    return data["url"]


def _said(page) -> None:
    lines = page.locator("[role=status] p")
    expect(lines).to_have_text(UNREAD)
    expect(lines.first.locator("strong")).to_have_text(UNREAD[0])


@pytest.mark.parametrize("width", WIDTHS)
def test_a_pairing_begun_on_an_unread_device_file_says_so_and_continue_goes_on_once_it_reads(
        gate, phone, width):
    shell, _bridge = gate
    page, errors = phone(width)
    with _unread(shell):
        page.goto(_link(shell))
        page.get_by_label("A name for this phone").fill(f"unread {width}")
        page.get_by_role("button", name="Continue").click()
        _said(page)
        expect(page.get_by_role("button", name="Continue")).to_be_enabled()
        check_clipped(page, widths=(width,), toggle_band=False)
    # The code wasn't spent: the same tap now pairs.
    page.get_by_role("button", name="Continue").click()
    page.get_by_role("button", name=re.compile("passkey")).click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
def test_a_sign_in_finished_on_an_unread_device_file_says_so_and_keeps_the_button(
        gate, phone, width):
    shell, _bridge = gate
    page, errors = phone(width)
    page.goto(_link(shell))
    page.get_by_label("A name for this phone").fill(f"signs in {width}")
    page.get_by_role("button", name="Continue").click()
    page.get_by_role("button", name=re.compile("passkey")).click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    page.context.clear_cookies()
    page.goto("/signin")
    button = page.get_by_role("button", name="Sign in with a passkey")
    expect(button).to_be_enabled()
    with _unread(shell):
        button.click()
        _said(page)
        expect(button).to_be_enabled()
        check_clipped(page, widths=(width,), toggle_band=False)
    button.click()
    page.wait_for_url(ORIGIN + "/m/ui/")
    assert errors == []
