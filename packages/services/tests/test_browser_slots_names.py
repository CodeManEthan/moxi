"""The warning before a Stop of slots' server, naming who is in its slots, in a browser
through a real shell that starts services' real page server over a fake supervisor and a
fake slots API (`browser_kit`). With launcher and turns installed, stand-in answers for
launcher's `/api/running` and turns' `/api/sessions` name each session and say whether it
is working; a turns read that doesn't answer leaves the names alone, and the warning
comes all the same. With neither installed, the page asks neither and the warning reads
as `/api/ends` gives it. What the press sends is `/api/ends`' count either way.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, get, slots_said

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press = _copying.press

pytestmark = MARKS

#: slots' server, running, over the fake slots API.
SLOTS = "slots/server"
UNITS = {"written": {}, "modules": {SLOTS: {"kind": "daemon", "enabled": True, "active": True}},
         "health": {SLOTS: ["ok", "tmux answers"]}, "slots": True}
#: Three sessions in slots 1, 3 and 4, as slots labels them.
THREE = tuple({"number": n, "state": "occupied", "idle": False, "label": label}
              for n, label in ((1, "kestrel-web"), (3, "planner"), (4, "builder-1")))
#: What slots' own labels read, with no other module's word.
TODAY = "kestrel-web in slot 1, planner in slot 3, builder-1 in slot 4"


def launch(slot: int, name: str, **fields) -> dict:
    """One running launch as launcher's `/api/running` gives it."""
    return {"request_id": f"r-{slot}", "harness": "claude", "harness_name": "Claude Code",
            "session_id": f"s-{slot}", "name": name, "identity": None, "seat": None,
            "where": {"target": "slot", "slot": str(slot), "project_key": None, "folder": "moxi"},
            "started_at": "2026-11-03T09:00:00Z", "model": None, "effort": None, "cache": None,
            "waits": None, "covered": False, "activity": None, "next_keep_alive_at": None,
            "round_step": None, "warn_at": None, **fields}


#: Launcher's stand-in: slot 1 working with two subagents busy, slot 3 idle with no
#: time known; nothing in slot 4.
RUNNING = {"state": "up", "count": 2, "installed_harnesses": [],
           "sessions": [launch(1, "fix the tests", waits={"kind": "subagents", "count": 2}),
                        launch(3, "plan the week")]}


def turns_session(slot: int, *, turn_open: bool) -> dict:
    """One session as turns' `/api/sessions` gives it, its facts one moment."""
    return {"key": f"claude-{slot}", "harness": "claude", "session_id": f"s-{slot}",
            "unread_since": None,
            "facts": {"session_id": f"s-{slot}", "turn_open": turn_open, "stale": False}}


SESSIONS = {"listed": True, "detail": None, "home": "~", "reach": None, "harness_names": {},
            "sessions": [turns_session(1, turn_open=True), turns_session(3, turn_open=False)]}


@pytest.fixture(scope="module")
def with_both(ui_shells, tmp_path_factory):
    """A shell with launcher and turns installed, as this environment has them; their
    answers are the tests' stand-ins."""
    base = tmp_path_factory.mktemp("slots-names")
    shell = ui_shells(site=[str(fake_site(base, UNITS))])
    return shell, base


@pytest.fixture(scope="module")
def with_neither(ui_shells, tmp_path_factory):
    """A shell whose snapshot leaves launcher and turns out."""
    base = tmp_path_factory.mktemp("slots-bare")
    shell = ui_shells(site=[str(fake_site(base, UNITS))], leave_out=["launcher", "turns"])
    return shell, base


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def opened_server(page, shell):
    name = {r["id"]: r for r in get(shell, "api/rows")["rows"]}[SLOTS]["name"]
    panel = panel_of(page)
    item = panel.locator(f'.item[data-id="{SLOTS}"]')
    press(item.get_by_role("button", name=f"Open {name}", exact=True))
    part = item.locator('[data-part="opened"]')
    expect(part).to_be_visible()
    return part, name


def ends_now(part):
    return part.locator('[data-part="confirm"] [data-line="Ends now"] .f')


def asked(part, name: str):
    part.get_by_role("button", name=f"Stop {name}", exact=True).click()
    found = part.locator('[data-part="confirm"]')
    expect(found.locator('[data-line="ask"]')).to_have_text("Stop the slots server and end 3 sessions?")
    return found


def keep(found) -> None:
    found.get_by_role("button", name="Keep it running", exact=True).click()
    expect(found).to_have_count(0)


def sent_stop(page, found) -> dict:
    """Presses the warning's go and gives the body the page sent."""
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/m/services/api/act")) as sent:
        found.get_by_role("button", name="Stop it and end 3 sessions", exact=True).click()
    body = sent.value.post_data_json
    body.pop("job")
    return body


def test_the_warning_names_each_session_from_launcher_and_says_from_turns_whether_it_works(
        with_both, ui_contexts):
    shell, base = with_both
    slots_said(base, slots=THREE)
    page = ui_contexts(shell).pages[0]
    reads: list[str] = []
    page.on("request", lambda r: reads.append(r.url) if re.search(r"/m/(launcher/api/running|turns/api/sessions)", r.url) else None)
    page.route("**/m/launcher/api/running", lambda route: route.fulfill(json=RUNNING))
    # turns' read never answers: the warning comes once its short wait is over, with
    # launcher's names alone.
    page.route("**/m/turns/api/sessions", lambda route: None)
    part, name = opened_server(page, shell)
    assert reads == [], reads
    found = asked(part, name)
    expect(ends_now(part)).to_have_text("fix the tests in slot 1, plan the week in slot 3, builder-1 in slot 4")
    keep(found)
    page.unroute("**/m/turns/api/sessions")
    page.route("**/m/turns/api/sessions", lambda route: route.fulfill(json=SESSIONS))
    found = asked(part, name)
    expect(ends_now(part)).to_have_text(
        "fix the tests in slot 1, working, 2 subagents busy, plan the week in slot 3, builder-1 in slot 4")
    keep(found)
    # A launcher read that fails: slots' own words.
    page.unroute("**/m/launcher/api/running")
    page.route("**/m/launcher/api/running", lambda route: route.fulfill(status=500, json={"error": "down"}))
    found = asked(part, name)
    expect(ends_now(part)).to_have_text(TODAY)
    assert any(u.endswith("/m/launcher/api/running") for u in reads), reads
    assert any(u.endswith("/m/turns/api/sessions") for u in reads), reads
    assert sent_stop(page, found) == {"act": "stop", "id": SLOTS, "ends": 3}


def test_with_neither_installed_the_warning_reads_as_the_slots_give_it(with_neither, ui_contexts):
    shell, base = with_neither
    slots_said(base, slots=THREE)
    page = ui_contexts(shell).pages[0]
    reads: list[str] = []
    page.on("request", lambda r: reads.append(r.url) if re.search(r"/m/(launcher/api/running|turns/api/sessions)", r.url) else None)
    part, name = opened_server(page, shell)
    found = asked(part, name)
    expect(ends_now(part)).to_have_text(TODAY)
    expect(part).not_to_contain_text(re.compile(r"launcher|turns"))
    assert sent_stop(page, found) == {"act": "stop", "id": SLOTS, "ends": 3}
    assert reads == [], reads
