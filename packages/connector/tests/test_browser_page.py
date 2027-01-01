"""The connector's page in a browser, on ui's test shell, over a full install and over the
core, ui and the connector alone: the card's five questions, Shut off, Revoke and Check
again end to end with each step's outcome (tunnel over a fake Tailscale), each address, an
app's name holding markup drawn as text, the widths and both colour schemes.

The connector's page server sees the fake machine `fake_door` gives it (`browser_kit`);
the grants file, the settings, tunnel's record and the call log are the real ones, under
the shell's home.
"""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, fresh, seed, stored_grants, switch, tunnel_entry
from fake_door import status

pytestmark = MARKS

#: The modules the small install holds; the core is under every install.
ALONE = ("connector", "ui")
#: Two live sign-ins and a key, and one ended: `<b>phone</b>`'s name holds markup, drawn
#: as text. Times are seconds before now.
GRANTS = {
    "a1a1a1a1": {"label": "laptop", "app": "claude", "used": 120},
    "b2b2b2b2": {"label": "<b>phone</b>", "app": "chatgpt", "made": 7000},
    "c3c3c3c3": {"kind": "key", "label": "muse", "identity": "helper"},
    "d4d4d4d4": {"label": "old", "app": "claude", "revoked": 5000, "revoked_by": "cli"},
}
LIVE = ("a1a1a1a1", "b2b2b2b2", "c3c3c3c3")
URL = "https://box.tail1234.ts.net"
CLIENT = "c0ffee00-0000-4000-8000-000000000001"


def refused_row(ago: float) -> dict:
    return {"ago": ago, "kind": "request", "request": f"r{ago}", "method": "POST", "route": "mcp", "status": 401,
            "grant": None, "client": None}


#: Today's call, three calls turned away and the last check, whose own call is one of them.
LOG = [
    {"ago": 120, "kind": "request", "request": "r1", "method": "POST", "route": "mcp", "rpc": "tools/call",
     "tool": "agents", "provider": "comms", "status": 200, "ms": 40.0, "grant": "a1a1a1a1", "client": CLIENT,
     "user_agent": "Claude-User"},
    refused_row(60), refused_row(61), refused_row(62),
    {"ago": 3000, "kind": "check", "url": URL, "passed": True, "failed": None,
     "steps": {"register": True, "reach": True, "unsigned": True}, "unsigned_status": 401},
]
#: What an answering server gives on the small install: no module serves a tool.
ALONE_STATUS = status(providers=[], tools=[], rows=[])


def others() -> list[str]:
    """Every installed module the small install leaves out."""
    from moxi import modules

    return [found.name for found in modules.scan() if found.name not in ALONE]


@pytest.fixture(scope="module", params=["full", "alone"])
def install(request, ui_shells, tmp_path_factory):
    """`(kind, shell, world)`: a shell over every installed module, or over the core, ui
    and the connector alone, each with the fake machine in its connector page server."""
    site, world = fake_site(tmp_path_factory.mktemp("door"))
    if request.param == "full":
        shell = ui_shells(site=[str(site)])
    else:
        shell = ui_shells(leave_out=others(), site=[str(site)])
    return request.param, shell, world


class Door:
    """One test's door: its install, shell and world, and how to set them."""

    def __init__(self, kind, shell, world):
        self.kind, self.shell, self.world = kind, shell, world
        self.full = kind == "full"

    def said(self, **said) -> dict:
        base = {} if self.full else {"installed": list(ALONE), "status": ALONE_STATUS}
        return {**base, **said}

    def set(self, *, grants=None, unreadable=False, **said) -> Door:
        """Seeds the home and writes the world, then starts a fresh page server."""
        self.world.write(**self.said(**said))
        config = "enabled = true\n" + ("" if self.full else f'public_url = "{URL}"\n')
        seed(self.shell, config=config, grants=GRANTS if grants is None else grants, log=LOG, tunnel=self.full,
             unreadable=unreadable)
        fresh(self.shell)
        return self


@pytest.fixture
def door(install):
    return Door(*install).set()


def open_page(door, ui_contexts, route: str = "", **context):
    page = ui_contexts(door.shell, **context).pages[0]
    page.goto(f"/m/connector/{route}")
    root = page.locator("#moxi-panel > moxi-connector-page")
    expect(root.locator('[data-line="state"]')).to_be_visible()
    return page, root


def group(root, key: str):
    return root.locator(f'section[data-group="{key}"]')


def state_line(root):
    return root.locator('header [data-line="state"]')


def absent_words(root) -> None:
    """On the small install nothing on the page says a word about comms, tunnel or
    services."""
    text = root.evaluate("(el) => el.shadowRoot.textContent").lower()
    for word in ("comms", "tunnel", "services", "agent", "mail"):
        assert word not in text, (word, text)


# -- the card's five questions ------------------------------------------------------------------

def test_the_page_answers_its_five_questions(door, ui_contexts):
    page, root = open_page(door, ui_contexts)
    expect(root.locator("h1")).to_have_text("Connector")
    # The shell's band lists the page among the setup pages, after Services.
    modules = page.locator("#moxi-pages a").evaluate_all("(links) => links.map((a) => a.dataset.module)")
    assert "connector" in modules, modules
    if door.full:
        assert modules.index("connector") == modules.index("services") + 1, modules
    # Whether the door is open and working.
    expect(state_line(root)).to_have_text("On. The server is running at the address that is set.")
    row = group(root, "door").locator('moxi-ui-row[data-row="door"]')
    expect(row).to_have_attribute("lead", re.compile(r"^last call .+, from laptop$"))
    expect(row.get_by_role("button", name="Shut off", exact=True)).to_be_visible()
    # Today's calls.
    expect(group(root, "today").locator('moxi-ui-row[data-row="today"]')).to_have_attribute(
        "name", "1 call, from laptop")
    # Who is signed in: each live one, the name holding markup drawn as text.
    signins = group(root, "signed-in")
    expect(signins.locator("moxi-ui-row[data-signin]")).to_have_count(3)
    phone = signins.locator('moxi-ui-row[data-signin="b2b2b2b2"]')
    expect(phone.locator('[data-line="name"]')).to_have_text("<b>phone</b>")
    expect(phone.locator("b")).to_have_count(0)
    for gid in LIVE:
        expect(signins.locator(f'moxi-ui-row[data-signin="{gid}"]').get_by_role(
            "button", name="Revoke", exact=True)).to_be_visible()
    expect(signins.locator('[data-line="fold"]')).to_contain_text("1 revoked")
    # Who was turned away.
    expect(group(root, "refused").locator('moxi-ui-row[data-row="refused"]')).to_have_attribute(
        "name", re.compile(r"all refused$"))
    # The security notes lead somewhere on every install: from the opened Door and from
    # Refused's foot.
    group(root, "door").locator('[data-action="open-door"]').click()
    notes = group(root, "door").get_by_role("link", name="Security notes", exact=True)
    expect(notes).to_have_attribute("href", re.compile(r"^https://.+/security\.md#the-connectors-page$"))
    expect(notes).to_have_attribute("target", "_blank")
    group(root, "refused").locator('[data-action="open-refused"]').click()
    expect(group(root, "refused").get_by_role("link", name="Security notes", exact=True)).to_have_attribute(
        "href", re.compile(r"/security\.md#the-connectors-page$"))
    # What it offers: on the small install no module serves a tool, so Offers is absent.
    if door.full:
        expect(group(root, "offers").locator('moxi-ui-row[data-row="offers"]')).to_have_attribute(
            "name", "2 tools from 1 module")
    else:
        expect(group(root, "offers")).to_have_count(0)
        absent_words(root)


# -- Shut off -----------------------------------------------------------------------------

def test_shut_off_end_to_end_reports_each_step_and_closes_the_door(door, ui_contexts):
    page, root = open_page(door, ui_contexts)
    door_group = group(root, "door")
    door_group.get_by_role("button", name="Shut off", exact=True).click()
    expect(page).to_have_url(re.compile(r"/m/connector/shut$"))
    confirm = door_group.locator('[data-part="shut-confirm"]')
    lines = ["Revokes laptop, muse and <b>phone</b>", "Turns off the switch and stops the connector's server"]
    lines += ["Removes the public address"] if door.full else ["The address you typed is yours to take down"]
    expect(confirm.locator('[data-line="will"]')).to_have_text(lines)
    expect(confirm.locator('[data-step="1"] code')).to_have_text("moxi connector enable")
    expect(confirm.locator('[data-line="after"]').first).to_have_text(
        "Each app signs in again with a new code; an app with a key needs a new key.")
    if not door.full:
        absent_words(root)
    confirm.get_by_role("button", name="Shut it off", exact=True).click()
    report = door_group.locator('[data-part="shut-report"]')
    expect(report).to_have_attribute("data-state", "ended")
    said = ["Every sign-in is revoked", "The connector's server has stopped"]
    said += ["Tunnel took the public address down"] if door.full else []
    expect(report.locator('[data-line="said"]')).to_have_text(said)
    expect(report.locator('li[data-state="done"] [data-line="at"]')).to_have_count(len(said))
    expect(report.locator('li[data-state="failed"]')).to_have_count(0)
    expect(page).to_have_url(re.compile(r"/m/connector/?$"))
    # The page read everything again: the door is off, no one is signed in.
    expect(state_line(root)).to_have_text("Off. The connector answers nobody.")
    expect(group(root, "signed-in").locator("moxi-ui-row[data-signin]")).to_have_count(0)
    expect(door_group.get_by_role("button", name="Shut off", exact=True)).to_have_count(0)
    assert switch(door.shell) is False
    stored = stored_grants(door.shell)
    assert all(row.get("revoked") for row in stored.values())
    assert {stored[gid]["revoked_by"] for gid in LIVE} == {"page"}
    if door.full:
        assert tunnel_entry(door.shell) is False
    else:
        absent_words(root)
    report.get_by_role("button", name="Close", exact=True).click()
    expect(report).to_have_count(0)


def test_shut_off_failures_each_give_the_command_that_works_then(install, ui_contexts):
    door = Door(*install)
    failing = {"tailscale": {"remove_fails": "ApplyError"}} if door.full else {}
    door.set(unreadable=True, stops=False, **failing)
    page, root = open_page(door, ui_contexts, "shut")
    confirm = group(root, "door").locator('[data-part="shut-confirm"]')
    expect(confirm.locator('[data-line="will"]').first).to_have_text("Revokes every sign-in")
    confirm.get_by_role("button", name="Shut it off", exact=True).click()
    report = group(root, "door").locator('[data-part="shut-report"]')
    # The switch step asks for 5 s after a server that still answers.
    expect(report).to_have_attribute("data-state", "ended", timeout=30_000)
    revoke = report.locator('li[data-step="revoke"]')
    expect(revoke).to_have_attribute("data-state", "failed")
    expect(revoke.locator('[data-line="said"]')).to_contain_text(
        "Move grants.json out of the connector's grants folder.")
    expect(revoke.locator('[data-line="fix"] code')).to_have_text("moxi paths connector")
    switch_line = report.locator('li[data-step="switch"]')
    expect(switch_line).to_have_attribute("data-state", "failed")
    expect(switch_line.locator('[data-line="said"]')).to_have_text(
        "The switch and the service are off, but a server still answers as the connector.")
    if door.full:
        address = report.locator('li[data-step="address"]')
        expect(address).to_have_attribute("data-state", "failed")
        expect(address.locator('[data-line="said"]')).to_have_text(
            "The removal failed, so the address may still be up.")
        expect(address.locator('[data-line="fix"] code')).to_have_text("moxi tunnel remove connector/mcp")
        assert tunnel_entry(door.shell) is True
    else:
        expect(report.locator('li[data-step="address"]')).to_have_count(0)
        absent_words(root)
    # The Door read again names the server that still answers.
    expect(state_line(root)).to_have_text("The switch is off, but the connector is still running")


def test_the_shut_address_opens_the_confirm_and_presses_nothing(door, ui_contexts):
    page, root = open_page(door, ui_contexts, "shut")
    confirm = group(root, "door").locator('[data-part="shut-confirm"]')
    expect(confirm).to_be_visible()
    expect(group(root, "door").get_by_role("button", name="Shut off", exact=True)).to_have_attribute(
        "aria-expanded", "true")
    confirm.get_by_role("button", name="Leave it on", exact=True).click()
    expect(confirm).to_have_count(0)
    expect(page).to_have_url(re.compile(r"/m/connector/?$"))
    assert switch(door.shell) is True
    assert not any(stored_grants(door.shell)[gid].get("revoked") for gid in LIVE)


def test_a_double_click_on_shut_it_off_sends_one_job(door, ui_contexts):
    page, root = open_page(door, ui_contexts, "shut")
    posted = []
    page.on("request", lambda req: posted.append(req.url) if req.method == "POST" else None)
    group(root, "door").get_by_role("button", name="Shut it off", exact=True).dblclick()
    expect(group(root, "door").locator('[data-part="shut-report"]')).to_have_attribute("data-state", "ended")
    assert len([url for url in posted if url.endswith("/api/shut-off")]) == 1, posted


# -- Revoke -------------------------------------------------------------------------------

def test_revoke_end_to_end_the_row_leaves(door, ui_contexts):
    page, root = open_page(door, ui_contexts)
    signins = group(root, "signed-in")
    row = signins.locator('moxi-ui-row[data-signin="b2b2b2b2"]')
    row.get_by_role("button", name="Revoke", exact=True).click()
    expect(page).to_have_url(re.compile(r"/m/connector/signed-in/b2b2b2b2$"))
    confirm = row.locator('[data-part="revoke-confirm"]')
    expect(confirm.locator('[data-line="question"]')).to_have_text("Revoke <b>phone</b>?")
    expect(confirm.locator('[data-line="will"]')).to_have_text([
        "It stops at its next call. The other sign-ins and the door stay.",
        "To let it back in, make a new code at your terminal."])
    confirm.get_by_role("button", name="Revoke", exact=True).click()
    expect(row).to_have_count(0)
    expect(signins.locator("moxi-ui-row[data-signin]")).to_have_count(2)
    expect(signins.locator('[data-line="fold"]')).to_contain_text("2 revoked")
    got = stored_grants(door.shell)
    assert got["b2b2b2b2"]["revoked_by"] == "page"
    assert not got["a1a1a1a1"].get("revoked") and not got["c3c3c3c3"].get("revoked")
    assert switch(door.shell) is True
    if not door.full:
        absent_words(root)


def test_the_revoke_address_opens_a_live_ones_confirm_and_a_key_comes_back_with_a_key(door, ui_contexts):
    page, root = open_page(door, ui_contexts, "signed-in/c3c3c3c3")
    row = group(root, "signed-in").locator('moxi-ui-row[data-signin="c3c3c3c3"]')
    confirm = row.locator('[data-part="revoke-confirm"]')
    expect(confirm.locator('[data-line="question"]')).to_have_text("Revoke muse?")
    expect(confirm.locator('[data-line="will"]').last).to_have_text(
        "To let it back in, make a new key at your terminal.")
    confirm.get_by_role("button", name="Keep it", exact=True).click()
    expect(confirm).to_have_count(0)
    assert not stored_grants(door.shell)["c3c3c3c3"].get("revoked")


@pytest.mark.parametrize("route", ["signed-in/d4d4d4d4", "signed-in/ffffffff"])
def test_an_id_that_isnt_a_live_one_opens_the_page_as_it_is(door, ui_contexts, route):
    page, root = open_page(door, ui_contexts, route)
    expect(group(root, "signed-in").locator("moxi-ui-row[data-signin]")).to_have_count(3)
    expect(root.locator('[data-part="revoke-confirm"]')).to_have_count(0)
    expect(page).to_have_url(re.compile(r"/m/connector/?$"))


_REVOKE = textwrap.dedent('''\
    import sys, time
    from moxi_connector import grants
    gid, how = sys.argv[1], sys.argv[2]

    def change(data):
        if how == "forget":
            del data["grants"][gid]
        else:
            data["grants"][gid]["revoked"], data["grants"][gid]["revoked_by"] = time.time(), "cli"

    grants.Store().change(change)
''')


@pytest.mark.parametrize(("how", "outcome", "said"), [
    ("revoke", "already", "It was already revoked."),
    ("forget", "unknown", "That sign-in is no longer kept."),
], ids=["already", "unknown"])
def test_revoke_of_one_gone_at_the_terminal_meanwhile_says_so_after_its_row_left(door, ui_contexts, how, outcome,
                                                                                 said):
    page, root = open_page(door, ui_contexts, "signed-in/a1a1a1a1")
    signins = group(root, "signed-in")
    row = signins.locator('moxi-ui-row[data-signin="a1a1a1a1"]')
    expect(row.locator('[data-part="revoke-confirm"]')).to_be_visible()
    # Revoked, or taken out of the grants file, at the terminal after the page read it.
    subprocess.run([sys.executable, "-c", _REVOKE, "a1a1a1a1", how], env=door.shell.env,
                   cwd=door.shell.env["HOME"], check=True, timeout=60)
    posted = []
    page.on("response", lambda answer: posted.append(answer) if "/api/status" in answer.url else None)
    row.locator('[data-part="revoke-confirm"]').get_by_role("button", name="Revoke", exact=True).click()
    # The row leaves at the read after the act; what the act said stays in Signed in.
    expect(row).to_have_count(0)
    told = signins.locator('[data-part="revoke-outcome"]')
    expect(told.locator('[data-line="outcome"]')).to_have_text(said)
    expect(told.locator('[data-line="about"]')).to_have_text("laptop")
    outcomes = [answer.json().get("outcome") for answer in posted if answer.ok]
    assert outcome in outcomes, outcomes
    # A read later still shows it, until it is closed.
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(signins.locator("moxi-ui-row[data-signin]")).to_have_count(2)
    expect(told.locator('[data-line="outcome"]')).to_have_text(said)
    told.get_by_role("button", name="Close", exact=True).click()
    expect(told).to_have_count(0)
    if how == "revoke":
        assert stored_grants(door.shell)["a1a1a1a1"]["revoked_by"] == "cli"
    else:
        assert "a1a1a1a1" not in stored_grants(door.shell)


def test_a_revoke_outcome_goes_when_check_again_is_pressed_and_not_on_a_no(door, ui_contexts):
    page, root = open_page(door, ui_contexts, "signed-in/a1a1a1a1")
    signins = group(root, "signed-in")
    row = signins.locator('moxi-ui-row[data-signin="a1a1a1a1"]')
    expect(row.locator('[data-part="revoke-confirm"]')).to_be_visible()
    subprocess.run([sys.executable, "-c", _REVOKE, "a1a1a1a1", "revoke"], env=door.shell.env,
                   cwd=door.shell.env["HOME"], check=True, timeout=60)
    row.locator('[data-part="revoke-confirm"]').get_by_role("button", name="Revoke", exact=True).click()
    told = signins.locator('[data-part="revoke-outcome"]')
    expect(told.locator('[data-line="outcome"]')).to_have_text("It was already revoked.")
    # Another row's question answered with no presses nothing: the words stay.
    other = signins.locator('moxi-ui-row[data-signin="b2b2b2b2"]')
    other.get_by_role("button", name="Revoke", exact=True).click()
    other.locator('[data-part="revoke-confirm"]').get_by_role("button", name="Keep it", exact=True).click()
    expect(other.locator('[data-part="revoke-confirm"]')).to_have_count(0)
    expect(told.locator('[data-line="outcome"]')).to_have_text("It was already revoked.")
    # Check again is something else: Revoke's words go, and the check's come.
    checked = open_door(root)
    checked.get_by_role("button", name="Check again", exact=True).click()
    expect(told).to_have_count(0)
    expect(checked.locator('[data-line="outcome"]')).to_have_text("The check passed.")
    expect(root.locator('[data-part="revoke-outcome"]')).to_have_count(0)


# -- Check again --------------------------------------------------------------------------

def open_door(root):
    group(root, "door").locator('[data-action="open-door"]').click()
    checked = group(root, "door").locator('dd[data-line="checked"]')
    expect(checked).to_be_visible()
    return checked


def test_check_again_passes(door, ui_contexts):
    page, root = open_page(door, ui_contexts)
    checked = open_door(root)
    checked.get_by_role("button", name="Check again", exact=True).click()
    expect(checked.locator('[data-line="outcome"]')).to_have_text("The check passed.")
    expect(checked).to_contain_text("passed")


@pytest.mark.parametrize(("steps", "said"), [
    ([["register", True, None], ["reach", True, 200], ["unsigned", False, 200]],
     "The check failed: a call without a sign-in was answered, not refused."),
    ([["register", True, None], ["reach", True, 200], ["unsigned", False, 500]],
     "The check failed: a call without a sign-in got status 500, not the refusal an app needs."),
    ([["register", True, None], ["reach", False, 404]], "The check failed: the address didn't reach this connector."),
], ids=["answered", "status", "reach"])
def test_check_again_words_the_step_that_failed(install, ui_contexts, steps, said):
    door = Door(*install).set(check=steps)
    page, root = open_page(door, ui_contexts)
    checked = open_door(root)
    checked.get_by_role("button", name="Check again", exact=True).click()
    expect(checked.locator('[data-line="outcome"]')).to_have_text(said)
    # The Door read again has the failed check behind its state line.
    expect(state_line(root)).to_have_text(re.compile(r"^On, "))


def test_check_again_refused_while_nobody_answers(install, ui_contexts):
    door = Door(*install).set(server="nobody")
    page, root = open_page(door, ui_contexts)
    checked = open_door(root)
    checked.get_by_role("button", name="Check again", exact=True).click()
    expect(checked.locator('[data-line="outcome"]')).to_have_text("The connector's server isn't running.")


def test_check_again_refused_stays_after_a_read_takes_its_line_away(door, ui_contexts):
    page, root = open_page(door, ui_contexts)
    checked = open_door(root)
    door.world.write(**door.said(elsewhere="This page server reads another Moxi home."))
    checked.get_by_role("button", name="Check again", exact=True).click()
    expect(checked.locator('moxi-ui-notice[data-line="refused"]')).to_have_attribute(
        "summary", "This page server reads another Moxi home.")
    # The next read draws the Door as elsewhere, with no Checked line: the refusal stays
    # under the Door, until it is closed.
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(group(root, "door").locator('[data-line="elsewhere"]')).to_be_visible()
    expect(checked).to_have_count(0)
    told = group(root, "door").locator('[data-part="check-outcome"]')
    expect(told.locator('moxi-ui-notice[data-line="refused"]')).to_have_attribute(
        "summary", "This page server reads another Moxi home.")
    expect(told.locator('[data-line="verb"] code')).to_have_text("moxi connector check")
    told.get_by_role("button", name="Close", exact=True).click()
    expect(told).to_have_count(0)


def test_an_act_from_a_page_server_in_another_home_is_refused_with_the_verb(door, ui_contexts):
    page, root = open_page(door, ui_contexts, "shut")
    door.world.write(**door.said(elsewhere="This page server reads another Moxi home."))
    group(root, "door").get_by_role("button", name="Shut it off", exact=True).click()
    report = group(root, "door").locator('[data-part="shut-report"]')
    expect(report.locator('moxi-ui-notice[data-line="refused"]')).to_have_attribute(
        "summary", "This page server reads another Moxi home.")
    expect(report.locator('[data-line="verb"] code')).to_have_text("moxi connector disable")
    assert switch(door.shell) is True


# -- the widths and colour schemes -------------------------------------------------------

@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [390, 1280, 1440, 1920])
def test_the_page_fits_each_width_with_its_confirms_open(door, ui_contexts, ui_width_check, width, scheme):
    page, root = open_page(door, ui_contexts, "shut", color_scheme=scheme)
    page.set_viewport_size({"width": width, "height": 900})
    expect(group(root, "door").locator('[data-part="shut-confirm"]')).to_be_visible()
    ui_width_check(page, width=width)
    group(root, "signed-in").locator('moxi-ui-row[data-signin="b2b2b2b2"]').get_by_role(
        "button", name="Revoke", exact=True).click()
    expect(root.locator('[data-part="revoke-confirm"]')).to_be_visible()
    ui_width_check(page, width=width)
    checked = open_door(root)
    checked.get_by_role("button", name="Check again", exact=True).click()
    expect(checked.locator('[data-line="outcome"]')).to_have_text("The check passed.")
    ui_width_check(page, width=width)
    # The button that closes takes the warning colour, in both schemes.
    danger = root.evaluate("(el) => getComputedStyle(el).getPropertyValue('--moxi-danger').trim()")
    probe = root.evaluate("""(el, value) => { const d = document.createElement('div'); d.style.color = value;
      document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; }""", danger)
    colour = group(root, "door").get_by_role("button", name="Shut off", exact=True).evaluate(
        "(el) => getComputedStyle(el).color")
    assert danger and colour == probe, (danger, colour, probe)
