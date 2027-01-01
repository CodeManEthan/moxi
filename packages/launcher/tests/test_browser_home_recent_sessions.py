"""Home's left side with the launcher's sessions, in a browser, through a real shell that
starts the launcher's real page server: a live session listed under Recent sessions, pinned
from its row in Home's Launches section, then drawn in Pinned and no longer in Recent, and,
once its process ends, still pinned, greyed, with `Resume`. The render test draws Home with
both sides docked, three sessions pinned and ten under Recent sessions, with a long name
in each list, at each width and theme the render kit takes.

The first test seeds a launch of its own in the shell's one launch log and takes its pin
away as it ends, so it never counts on the log or the pins being empty. The render test has
a shell of its own."""

from __future__ import annotations

import getpass
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import Page, expect

import launcher_page_kit as kit
from moxi_launcher import store

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")
browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press, settled = browser.press, browser.settled

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]


#: Both sides open, as the shell saves them; a window 1024 px or wider docks them.
_BOTH_OPEN = """(() => {
  if (!localStorage.getItem("moxi-ui-panels")) localStorage.setItem("moxi-ui-panels",
    JSON.stringify({left: {open: true, width: 280}, right: {open: true, width: 340}}));
})();"""

#: Let a test publish a Comms roster change on the browser's real push stream while
#: its controlled mail-state answer changes. Launcher topics still come from the shell.
_COMMS_PUSH = r"""(() => {
  const fetchNow = window.fetch.bind(window);
  const encode = new TextEncoder();
  let revision = 0;
  let publish = null;
  window.publishRecentRoster = (next) => {
    revision = next;
    publish?.();
  };
  window.recentRosterOpen = false;
  window.fetch = async (input, init) => {
    const response = await fetchNow(input, init);
    const path = new URL(input instanceof Request ? input.url : input, location.href);
    if (path.pathname !== "/m/ui/api/push" || !response.ok || !response.body ||
        !path.searchParams.get("topics")?.split(",").includes("comms.roster")) return response;
    const reader = response.body.getReader();
    let send;
    const close = () => {
      if (publish === send) {
        publish = null;
        window.recentRosterOpen = false;
      }
    };
    const body = new ReadableStream({
      start(controller) {
        send = () => {
          controller.enqueue(encode.encode(
            `event: comms.roster\ndata: ${JSON.stringify({state: "up", rows: [], revision})}\n\n`));
        };
        publish = send;
        window.recentRosterOpen = true;
        if (revision > 0) send();
      },
      async pull(controller) {
        try {
          const { value, done } = await reader.read();
          if (done) {
            close();
            controller.close();
          } else controller.enqueue(value);
        } catch (error) {
          close();
          controller.error(error);
        }
      },
      cancel() {
        close();
        return reader.cancel();
      },
    });
    return new Response(body, {status: response.status, headers: response.headers});
  };
})();"""

_LONG_PIN = "heron-invoice-export-for-the-quarterly-reconciliation-audit"
_WAITING_PIN = "kestrel-checkout-retry"
_UNREAD_PIN = "plover-search-ranking"

#: The render's sessions, newest first: (name, live, minutes since its newest message,
#: pinned). None for the minutes: no transcript, so no last activity is known.
_RENDER = [
    (_WAITING_PIN, True, 1, True),
    (_LONG_PIN, False, 30, True),
    (_UNREAD_PIN, False, None, True),
    ("wren-onboarding-copy", True, 0.5, False),
    ("a-very-long-session-name-for-the-quarterly-billing-reconciliation-and-refund-audit",
     True, 12, False),
    ("finch-image-resizer", False, 45, False),
    ("tern-cache-warmup", False, 90, False),
    ("swift-locale-strings", False, 180, False),
    ("lark-pdf-preview", False, None, False),
    ("robin-webhook-signing", False, 600, False),
    ("martin-map-tiles", False, 1500, False),
    ("pipit-rate-limits", False, 3000, False),
    ("dunlin-audit-log", False, 4400, False),
]
_WAITING = "wren-onboarding-copy"
_HEADLESS = "lark-pdf-preview"


@pytest.fixture
def ui_contexts(ui_contexts, request):
    """A render test's contexts, its shot contexts too, open with both sides saved open."""
    if request.node.get_closest_marker("render") is None:
        return ui_contexts

    def unread_state(route):
        response = route.fetch()
        data = response.json()
        for session in data["sessions"]:
            if session["name"] == _UNREAD_PIN:
                session.update(live=None, resumable=False)
        route.fulfill(response=response, json=data)

    def open_context(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        context.add_init_script(_BOTH_OPEN)
        context.route("**/m/comms/api/mail-state", lambda route: route.fulfill(
            json={"state": "up", "owed": [{"author": _WAITING}, {"author": _WAITING_PIN}], "asks": [],
                  "operator_names": ["operator"]}))
        context.route("**/m/launcher/api/sessions?limit=200&with_session=true", unread_state)
        return context

    return open_context


@pytest.fixture(scope="module")
def render_shell(ui_shells, tmp_path_factory):
    """A shell of its own, its log holding `_RENDER`'s launches, oldest seeded first, and
    its pins the three marked pinned."""
    shell = ui_shells()
    config_dir = tmp_path_factory.mktemp("render-claude")
    seeded = []
    try:
        for n, (name, live, minutes, pinned) in enumerate(reversed(_RENDER)):
            request_id = f"{name[:40]}-launch"
            sid = kit.seed(shell, request_id, live=live, values={"name": name},
                           cwd=f"/work/{name.split('-')[0]}", by=getpass.getuser(),
                           config_dir=config_dir, slot=str(n % 6 + 1),
                           identity=name if name in (_WAITING, _WAITING_PIN) else None,
                           target="headless" if name == _HEADLESS else "slot")
            seeded.append(request_id)
            if minutes is not None:
                kit.transcript(config_dir, sid, ago_s=minutes * 60.0,
                               cwd=f"/work/{name.split('-')[0]}")
            if pinned:
                status, _ = shell.session().post("/m/ui/api/pin", {
                    "act": "add", "kind": "session", "key": f"claude/{sid}", "label": name})
                assert status == 200
        kit.published(shell, "sessions",
                      lambda data: {row["request_id"] for row in data["sessions"]} >= {
                          s for s, (_, live, _, _) in zip(seeded, reversed(_RENDER)) if live})
        yield shell
    finally:
        kit.end(shell, *seeded)


def _assert_rendered_side(page, *, clock: str | None = None) -> None:
    side = page.locator("#moxi-side-left")
    expect(side).to_have_attribute("data-pose", "docked")
    assert side.bounding_box()["width"] == 280
    rows = side.locator("moxi-launcher-recent-sessions li")
    expect(rows).to_have_count(10)
    expect(side.locator(".moxi-pinned-row")).to_have_count(3)
    # Pinned keeps the order they were pinned in, the oldest launch's first.
    pins = side.locator("moxi-launcher-session-pin .row")
    expect(pins.locator("[data-field='name']")).to_have_text([_UNREAD_PIN, _LONG_PIN, _WAITING_PIN])
    ended_pin = pins.filter(has=page.get_by_text(_LONG_PIN, exact=True))
    ended_fact = ended_pin.locator("[data-field='fact']")
    if clock == "12-hour":
        expect(ended_fact).to_have_text(re.compile(r"^\d{1,2}:\d{2} [AP]M · ended$"))
    elif clock == "24-hour":
        expect(ended_fact).to_have_text(re.compile(r"^\d{2}:\d{2} · ended$"))
    else:
        expect(ended_fact).to_contain_text("ended")
    waiting_pin = pins.filter(has=page.get_by_text(_WAITING_PIN, exact=True))
    unread_pin = pins.filter(has=page.get_by_text(_UNREAD_PIN, exact=True))
    expect(waiting_pin).to_contain_text("waiting on you")
    expect(unread_pin).to_contain_text("state not read")
    for pin in (ended_pin, waiting_pin, unread_pin):
        name = pin.locator("[data-field='name']")
        fact = pin.locator("[data-field='fact']")
        name_box, pin_box, fact_box = name.bounding_box(), pin.bounding_box(), fact.bounding_box()
        assert name_box["width"] >= pin_box["width"] / 2, (name.inner_text(), name_box, pin_box)
        assert name_box["height"] <= 3 * 18, (name.inner_text(), name_box)
        assert fact_box["height"] <= 2 * 17, (fact.inner_text(), fact_box)
        assert pin_box["height"] <= 3 * 18 + 2 * 17 + 2, (name.inner_text(), pin_box)
        assert fact_box["y"] >= name_box["y"] + name_box["height"]
        broken = fact.evaluate(r"""el => {
          const range = document.createRange();
          return [...el.childNodes].filter(node => node.nodeType === Node.TEXT_NODE).flatMap(node =>
            [...node.textContent.matchAll(/\S+/g)].filter(word => {
              range.setStart(node, word.index);
              range.setEnd(node, word.index + word[0].length);
              return range.getClientRects().length !== 1;
            }).map(word => word[0]));
        }""")
        assert not broken, f"Words split across lines in {name.inner_text()}: {broken}"
        expect(pin.get_by_role("img", name="claude", exact=True)).to_be_visible()
    resume = ended_pin.get_by_role("link", name="Resume")
    expect(resume).to_be_visible()
    resume_box = resume.bounding_box()
    pin_box = ended_pin.bounding_box()
    assert resume_box["x"] + resume_box["width"] <= pin_box["x"] + pin_box["width"]
    assert ended_pin.locator("[data-field='name']").bounding_box()["height"] > 18
    waiting = rows.filter(has=page.get_by_text(_WAITING, exact=True))
    expect(waiting.locator("[data-field='facts']")).to_contain_text("waiting on you")
    ended = rows.filter(has=page.get_by_text(_HEADLESS, exact=True))
    expect(ended.locator("[data-field='facts']")).to_contain_text("ended")
    expect(ended.locator("[data-field='why']")).to_contain_text("nothing to resume it into")
    expect(ended.get_by_role("link", name="Resume")).to_have_count(0)
    long_name = side.locator("moxi-launcher-recent-sessions [data-field='name']").filter(
        has_text="quarterly-billing")
    expect(long_name).to_be_visible()
    assert long_name.evaluate("""el => {
      const text = document.createRange();
      text.selectNodeContents(el);
      return text.getClientRects().length > 1;
    }""")


@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_home_with_both_sides_three_pinned_sessions_and_ten_recent_ones_renders_whole(
        render_shell, ui_contexts, ui_render, monkeypatch):
    time_kit = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed")
    status, data = render_shell.session().get("/m/launcher/api/sessions?limit=200&with_session=true")
    assert status == 200
    ended_at = next(session["last_at"] for session in data["sessions"] if session["name"] == _LONG_PIN)
    # Keep the message on the shown day even near midnight or on a slow runner.
    for clock in ("24-hour", "12-hour"):
        arrangement = time_kit.TimeArrangement(clock)
        arrangement.apply(render_shell)
        context = ui_contexts(render_shell, viewport={"width": 1440, "height": 900},
                              **arrangement.context_args)
        context.clock.set_fixed_time(datetime.fromisoformat(ended_at))
        page = context.pages[0]
        page.goto("/m/ui/")
        expect(page.locator("#moxi-side-right")).to_be_visible()
        _assert_rendered_side(page, clock=clock)

    screenshot = Page.screenshot

    def shoot_home(page: Page, **kwargs):
        if page.viewport_size["width"] >= 1024:
            _assert_rendered_side(page)
        return screenshot(page, **kwargs)

    monkeypatch.setattr(Page, "screenshot", shoot_home)
    ui_render(page, module="ui", route="#recent-sessions", fixed_text=True)


def _recent(page, key: str):
    return page.locator(f"#moxi-side-left moxi-launcher-recent-sessions li[data-key='{key}']")


def _pinned(page, key: str):
    return page.locator("#moxi-side-left .moxi-pinned-row").filter(has=page.locator(f'[key="{key}"]'))


def _unpin(shell, key: str) -> None:
    status, _ = shell.session().post("/m/ui/api/pin", {"act": "remove", "kind": "session", "key": key})
    assert status == 200


def _pin(shell, key: str, label: str) -> None:
    status, _ = shell.session().post("/m/ui/api/pin", {
        "act": "add", "kind": "session", "key": key, "label": label})
    assert status == 200


def test_a_session_pinned_from_its_launches_row_shows_in_pinned_and_stays_once_it_ends(
        ui_shell, ui_page):
    name = f"pinned-{uuid.uuid4().hex[:8]}"
    request_id = f"{name}-launch"
    sid = str(uuid.uuid4())
    key = f"claude/{sid}"
    # Made by the OS user the page server runs as, whose launches Recent lists.
    kit.seed(ui_shell, request_id, live=True, session_id=sid, values={"name": name},
             cwd="/work/kestrel", by=getpass.getuser())
    try:
        kit.published(ui_shell, "sessions",
                      lambda data: any(row["request_id"] == request_id for row in data["sessions"]))
        ui_page.set_viewport_size({"width": 1440, "height": 900})
        ui_page.goto(f"/m/ui/#launch-{request_id}")

        # Recent lists the live session by its name, before anything is pinned.
        recent = _recent(ui_page, key)
        expect(recent.locator("[data-field='name']")).to_have_text(name)
        expect(recent.locator("[data-field='facts']")).to_contain_text("slot 3")

        # The Launches row the address opened carries the pin control; a press pins it.
        row = ui_page.locator("moxi-launcher-launches li[data-request='%s']" % request_id)
        control = row.locator("moxi-ui-pin")
        expect(control).to_have_attribute("key", key)
        row.hover()
        press(control.get_by_role("button", name=f"Pin {name}"))
        pinned = _pinned(ui_page, key)
        expect(pinned.locator("moxi-launcher-session-pin [data-field='name']")).to_have_text(name)
        expect(pinned.locator("moxi-launcher-session-pin .row")).to_have_attribute("data-ended", "false")
        # A pinned session isn't repeated in Recent.
        expect(_recent(ui_page, key)).to_have_count(0)

        # Once its process ends it stays pinned, greyed, with Resume.
        kit.end(ui_shell, request_id)
        expect(pinned.locator("moxi-launcher-session-pin .row")).to_have_attribute(
            "data-ended", "true", timeout=15000)
        expect(pinned.locator("moxi-launcher-session-pin [data-field='fact']")).to_contain_text("ended")
        expect(pinned.get_by_role("link", name="Resume")).to_be_visible()
        expect(control.get_by_role("button", name=f"Unpin {name}")).to_be_attached()
    finally:
        kit.end(ui_shell, request_id)
        _unpin(ui_shell, key)


def test_pins_on_both_sides_of_the_shared_page_follow_ends_and_removal(ui_shells, ui_contexts):
    shell = ui_shells()
    actor = getpass.getuser()
    older = kit.seed(shell, "older", live=True, by=actor, values={"name": "Older"})
    with kit.launch_log(shell) as conn:
        start = datetime.now(timezone.utc) + timedelta(seconds=10)
        for n in range(200):
            store.insert(conn, request_id=f"worker-{n}", by="worker", harness="claude", target="terminal",
                         cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                         at=store.stamp(start + timedelta(milliseconds=n)), session_id=str(uuid.uuid4()))
    newer = kit.seed(shell, "newer", live=True, by=actor, values={"name": "Newer"})
    with kit.launch_log(shell) as conn:
        conn.execute("UPDATE launches SET created_at = ? WHERE request_id = 'newer'",
                     (store.stamp(start + timedelta(seconds=1)),))

    keys = [f"claude/{sid}" for sid in (older, newer)]
    for key, label in zip(keys, ("Older", "Newer"), strict=True):
        _pin(shell, key, label)
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    try:
        page.goto("/m/ui/")
        for key in keys:
            expect(_pinned(page, key).locator(".row")).to_have_attribute("data-ended", "false")

        kit.end(shell, "older", "newer")
        for key in keys:
            pin = _pinned(page, key)
            expect(pin.locator(".row")).to_have_attribute("data-ended", "true", timeout=15000)
            expect(pin.get_by_role("link", name="Resume")).to_be_visible()

        with kit.launch_log(shell) as conn:
            for request in ("older", "newer"):
                conn.execute("DELETE FROM session_ids WHERE request_id = ?", (request,))
                conn.execute("DELETE FROM launches WHERE request_id = ?", (request,))
            # Change the shared page too, so it publishes a refresh after the removals.
            store.set_title(conn, "worker-199", "New title")
        for key in keys:
            expect(_pinned(page, key)).to_have_attribute("data-gone", "", timeout=15000)
            expect(_pinned(page, key)).to_contain_text("not found")
    finally:
        kit.end(shell, "older", "newer")
        for key in keys:
            _unpin(shell, key)


def test_an_append_updates_recent_activity_and_typed_name_while_home_stays_open(
        ui_shells, ui_contexts, tmp_path):
    shell = ui_shells()
    sid = kit.seed(shell, "writing", live=True, config_dir=tmp_path, by=getpass.getuser(),
                   values={"name": "Launch name"})
    written = kit.transcript(tmp_path, sid, ago_s=3600)
    key = f"claude/{sid}"
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    try:
        kit.published(shell, "running",
                      lambda data: any(row["activity"] for row in data["sessions"]))
        page.goto("/m/ui/")
        recent = _recent(page, key)
        expect(recent.locator("[data-field='name']")).to_have_text("Launch name")
        clock = recent.locator("[data-field='time']")
        expect(clock).not_to_be_empty()
        before = clock.inner_text()

        written.clock += 3600
        written.user("An update while Home is open.")
        written.assistant("The new activity arrives.")
        written.title("Name typed in Claude")
        written.flush()
        expect(clock).not_to_have_text(before, timeout=30000)
        expect(recent.locator("[data-field='name']")).to_have_text("Name typed in Claude")

        _pin(shell, key, "Launch name")
        expect(_pinned(page, key).locator("[data-field='name']")).to_have_text("Name typed in Claude")
    finally:
        kit.end(shell, "writing")
        _unpin(shell, key)


def test_short_rows_keep_their_lines_and_the_controls_take_focus(ui_shells, ui_contexts):
    shell = ui_shells()
    sid = kit.seed(shell, "short", live=True, by=getpass.getuser(), values={"name": "Short"}, cwd="/work/a")
    key = f"claude/{sid}"
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    try:
        page.goto("/m/ui/")
        row = _recent(page, key)
        link = row.get_by_role("link", name="Short")
        expect(link).to_be_visible()
        settled(page)
        pin = row.get_by_role("button", name="Pin Short")
        expect(pin).to_have_css("opacity", "0")
        # Two text lines and the row's padding, even with the hidden button.
        assert row.bounding_box()["height"] <= 62
        page.bring_to_front()
        page.wait_for_function("() => document.hasFocus()")
        link.press("Tab")
        expect(pin).to_be_focused()
        expect(pin).to_have_css("opacity", "1")
        pin.press("Enter")

        pinned = _pinned(page, key)
        expect(pinned.locator("[data-field='name']")).to_have_text("Short")
        # A name line, a fact line and their gap, even with the New badge.
        assert pinned.locator(".row").bounding_box()["height"] <= 37
        kit.end(shell, "short")
        resume = pinned.get_by_role("link", name="Resume")
        expect(resume).to_be_visible(timeout=15000)
        # Resume inherits the shell's 20 px line height.
        assert pinned.locator(".row").bounding_box()["height"] <= 40
        resume.press("Tab")
        expect(pinned.get_by_role("button", name="Unpin Short")).to_be_focused()
    finally:
        kit.end(shell, "short")
        _unpin(shell, key)


def test_touch_can_pin_and_remove_a_session(ui_shells, ui_contexts):
    shell = ui_shells()
    sid = kit.seed(shell, "touch", live=True, by=getpass.getuser(),
                   values={"name": "Touch"}, cwd="/work/a")
    key = f"claude/{sid}"
    page = ui_contexts(shell, has_touch=True, viewport={"width": 1440, "height": 900}).pages[0]
    try:
        page.goto("/m/ui/")
        pin = _recent(page, key).get_by_role("button", name="Pin Touch")
        pin.tap()
        pinned = _pinned(page, key)
        expect(pinned.locator("[data-field='name']")).to_have_text("Touch")
        pinned.get_by_role("button", name="Unpin Touch").tap()
        expect(pinned).to_have_count(0)
        expect(_recent(page, key)).to_be_visible()
    finally:
        kit.end(shell, "touch")
        _unpin(shell, key)


def test_a_comms_only_change_updates_recent_and_pinned_waiting_marks(ui_shells, ui_contexts):
    pytest.importorskip("moxi_comms")
    shell = ui_shells()
    pin_sid = kit.seed(shell, "writer", live=True, by=getpass.getuser(), identity="writer")
    recent_sid = kit.seed(shell, "editor", live=True, by=getpass.getuser(), identity="editor")
    key = f"claude/{pin_sid}"
    _pin(shell, key, "writer")
    context = ui_contexts(shell, viewport={"width": 1440, "height": 900})
    context.add_init_script(_COMMS_PUSH)
    page = context.pages[0]
    owed = []
    page.route("**/m/comms/api/mail-state", lambda route: route.fulfill(
        json={"state": "up", "owed": owed, "asks": [], "operator_names": ["operator"]}))
    try:
        page.goto("/m/ui/")
        pin_fact = _pinned(page, key).locator("[data-field='fact']")
        recent_fact = _recent(page, f"claude/{recent_sid}").locator("[data-field='facts']")
        expect(pin_fact).to_contain_text("idle")
        expect(recent_fact).to_contain_text("idle")
        page.wait_for_function("() => window.recentRosterOpen")

        owed.extend([{"author": "writer"}, {"author": "editor"}])
        page.evaluate("() => window.publishRecentRoster(1)")
        expect(pin_fact).to_contain_text("waiting on you")
        expect(recent_fact).to_contain_text("waiting on you")

        owed.clear()
        page.evaluate("() => window.publishRecentRoster(2)")
        expect(pin_fact).to_contain_text("idle")
        expect(recent_fact).to_contain_text("idle")
    finally:
        kit.end(shell, "writer", "editor")
        _unpin(shell, key)
