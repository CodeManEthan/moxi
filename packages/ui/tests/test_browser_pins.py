"""`<moxi-ui-pin>` and the calls `pins`, `pin` and `unpin` in a browser.

A copy of the fixture module announces the kind `round` with a block of its own, and its
page draws rows, each with the control: `rows/<n>` draws n rows (3 for `rows`), `plain`
the rows with no control, `lane` rows of the kind `lane`, which no module announces,
`own` those rows carrying `own`, and `long` rows with long names. A second copy announces
no kind. Each shell leaves out every installed module but ui, so nothing beside ui
changes Home's layout."""

from __future__ import annotations

import collections
import re
import time
from urllib.parse import urlsplit

import fixture_kit
import pytest
from moxi import modules
from moxi_ui.testing import WAIT_MS
from moxi_ui.testing.browser import press, settled, tab
from moxi_ui.testing.phone import ORIGIN, PhoneBridge, gateway_shell, pair_page, watch_loads
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

# A new server's first page reads every module's scripts: 25 to 28 s on a Windows machine.
_FIRST_PAGE_MS = 60_000

#: The fixture's block for the kind `round`, and its page's script in place of its own.
_ROUNDS = """
COMPONENTS["page"]["script"] = "pins-page.js"
COMPONENTS["rounds"] = {"script": "rounds.js", "title": "Fixture rounds", "doc": "A round's pin row",
                        "contract": 1, "place": "block", "pin_kind": "round", "icon": "start",
                        "attributes": {"key": {"type": "string", "doc": "the round's key"},
                                       "find": {"type": "string", "doc": "the text to find rounds by"}}}
"""
_PLAIN = """
COMPONENTS["page"]["script"] = "pins-page.js"
"""

_ROUNDS_JS = """customElements.define("moxi-fixture-rounds", class extends HTMLElement {
  connectedCallback() { this.textContent = this.getAttribute("key") ?? ""; }
});
"""

#: The page: a list of rows, each a name and, but at `plain`, the control. A press on a
#: row, or Enter or Space on it, counts in `window.moxiRowPresses`. The second row asks
#: for `Pin` to show.
_PAGE_JS = """const sheet = new CSSStyleSheet();
sheet.replaceSync(`
  :host { display: block; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: var(--moxi-font-size); }
  ul { list-style: none; margin: 0; padding: 0; }
  .row { display: flex; align-items: center; gap: var(--moxi-space-2); padding: var(--moxi-space-1) var(--moxi-space-3);
         border-bottom: 1px solid var(--moxi-border); }
  .row:hover { background: var(--moxi-bg-hover); }
  .row.lit { --moxi-pin-shown: 1; }
  .name { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
`);
const LONG = "a-name-that-runs-on-and-on-without-a-break-".repeat(6);
class PinsPage extends HTMLElement {
  static get observedAttributes() { return ["route"]; }
  attributeChangedCallback() { if (this.isConnected) this.draw(); }
  connectedCallback() { this.draw(); }
  draw() {
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    root.adoptedStyleSheets = [sheet];
    const route = this.getAttribute("route") ?? "";
    const counted = /^rows\\/(\\d+)$/.exec(route);
    const count = counted ? Number(counted[1]) : 3;
    const kind = route === "lane" || route === "own" ? "lane" : "round";
    const list = document.createElement("ul");
    for (let n = 1; n <= count; n += 1) {
      const name = route === "long" ? `Round ${n} ${LONG}` : `Round ${n}`;
      const row = document.createElement("li");
      row.className = n === 2 ? "row lit" : "row";
      row.dataset.key = `r${n}`;
      row.tabIndex = 0;
      const said = document.createElement("span");
      said.className = "name";
      said.append(document.createTextNode(name));
      row.append(said);
      if (route !== "plain") {
        const pin = document.createElement("moxi-ui-pin");
        pin.setAttribute("kind", kind);
        pin.setAttribute("key", `r${n}`);
        pin.setAttribute("label", name);
        if (route === "own") pin.setAttribute("own", "");
        row.append(pin);
      }
      const pressed = () => { window.moxiRowPresses = (window.moxiRowPresses ?? 0) + 1; };
      row.addEventListener("click", pressed);
      row.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") pressed(); });
      list.append(row);
    }
    root.replaceChildren(list);
  }
}
if (!customElements.get("moxi-fixture-page")) customElements.define("moxi-fixture-page", PinsPage);
"""

_CALL = """async ([name, args]) => {
  const client = await import("/m/ui/client.js");
  return await client[name](...args);
}"""

_THROWS = """async ([name, args]) => {
  const client = await import("/m/ui/client.js");
  try {
    const called = client[name](...args);
    if (called instanceof Promise) await called;
  } catch (err) {
    return err instanceof TypeError ? "TypeError" : String(err);
  }
  return "none";
}"""

#: Listens through `pins`, keeping each list heard in `window.moxiHeard`, and the function
#: that ends it in `window.moxiStopPins`.
_LISTEN = """async () => {
  const client = await import("/m/ui/client.js");
  window.moxiHeard = [];
  window.moxiStopPins = client.pins((list) => window.moxiHeard.push(list));
}"""


def _site(tmp_path_factory, name: str, announce: str):
    site = fixture_kit.install(tmp_path_factory.mktemp(name))
    target = site / "moxi_fixture"
    with (target / "module.py").open("a", encoding="utf-8") as fh:
        fh.write(announce)
    (target / "web" / "pins-page.js").write_text(_PAGE_JS, encoding="utf-8")
    (target / "web" / "rounds.js").write_text(_ROUNDS_JS, encoding="utf-8")
    return site


def _others() -> list[str]:
    return [found.name for found in modules.scan() if found.name != "ui"]


@pytest.fixture(scope="module")
def pins_site(tmp_path_factory):
    return _site(tmp_path_factory, "pins-site", _ROUNDS)


@pytest.fixture(scope="module")
def pins_shell(ui_shells, pins_site):
    """A shell over a fixture that announces the kind `round`."""
    return ui_shells(site=[pins_site], leave_out=_others())


@pytest.fixture(scope="module")
def plain_shell(ui_shells, tmp_path_factory):
    """A shell over a fixture with the same page that announces no kind."""
    return ui_shells(site=[_site(tmp_path_factory, "plain-site", _PLAIN)], leave_out=_others())


@pytest.fixture
def shell(pins_shell):
    """`pins_shell` with no pin kept."""
    session = pins_shell.session()
    status, value = session.get("/m/ui/api/pins")
    assert status == 200
    for item in value["pins"]:
        session.post("/m/ui/api/pin", {"act": "remove", "kind": item["kind"], "key": item["key"]})
    return pins_shell


@pytest.fixture
def desk(shell, ui_contexts):
    """A page signed in to `shell`, with no pin kept."""
    return ui_contexts(shell).pages[0]


def _open(page, route: str, width: int = 1280) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"/m/fixture/{route}")
    expect(page.locator("moxi-fixture-page")).to_be_attached()
    settled(page, wait_ms=_FIRST_PAGE_MS)


def _kept(shell) -> list[str]:
    status, value = shell.session().get("/m/ui/api/pins")
    assert status == 200
    return [f"{item['kind']}:{item['key']}" for item in value["pins"]]


def _button(page, name: str):
    return page.get_by_role("button", name=name, exact=True)


def _toasts(page):
    return page.locator("moxi-ui-toasts .toast")


def _presses(page) -> int:
    return page.evaluate("window.moxiRowPresses ?? 0")


def _opacity(page, key: str) -> str:
    return page.locator(f'li[data-key="{key}"] moxi-ui-pin').evaluate(
        "(el) => getComputedStyle(el.shadowRoot.querySelector('button')).opacity")


def _size(page, key: str) -> tuple[float, float]:
    box = page.locator(f'li[data-key="{key}"] moxi-ui-pin').bounding_box()
    assert box is not None
    return box["width"], box["height"]


def _requests(page) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda request: seen.append(f"{request.method} {_target(request.url)}"))
    return seen


def _target(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


def _heard(page, count: int) -> list:
    """The lists `_LISTEN` heard, once there are `count`."""
    deadline = time.monotonic() + WAIT_MS / 1000
    while True:
        heard = page.evaluate("window.moxiHeard")
        if len(heard) >= count or time.monotonic() > deadline:
            assert len(heard) == count, heard
            return heard
        page.wait_for_timeout(50)


def _theme(page, mode: str) -> None:
    page.evaluate("""(mode) => {
      document.documentElement.dataset.theme = mode;
      document.documentElement.dataset.themeName = "plain";
    }""", mode)


# --- asking for nothing --------------------------------------------------------------------


def test_a_page_without_the_control_asks_for_no_pins(pins_shell, plain_shell, ui_contexts):
    for shell in (pins_shell, plain_shell):
        page = ui_contexts(shell).pages[0]
        seen = _requests(page)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto("/m/ui/")
        expect(page.locator("moxi-ui-home")).to_be_attached()
        settled(page, wait_ms=_FIRST_PAGE_MS)
        _open(page, "plain")
        expect(page.locator('li[data-key="r3"]')).to_be_visible()
        page.wait_for_timeout(1000)
        assert any("/m/ui/api/push?" in line for line in seen), seen
        assert not [line for line in seen if "ui.pins" in line or "api/pin" in line], seen
    # The same page with the control asks for the topic, and only where the kind is announced.
    page = ui_contexts(pins_shell).pages[0]
    seen = _requests(page)
    _open(page, "rows")
    expect(_button(page, "Pin Round 1")).to_be_attached()
    page.wait_for_timeout(500)
    assert any("ui.pins" in line for line in seen if "/m/ui/api/push?" in line), seen


def test_a_page_of_30_rows_makes_the_same_requests_as_a_page_of_one(shell, ui_contexts):
    made, streams = [], []
    for count in (1, 30):
        page = ui_contexts(shell).pages[0]
        seen = _requests(page)
        _open(page, f"rows/{count}")
        expect(page.locator("moxi-ui-pin")).to_have_count(count)
        expect(_button(page, f"Pin Round {count}")).to_be_attached()
        page.wait_for_timeout(1000)
        document = f"GET /m/fixture/rows/{count}"
        assert seen.count(document) == 1
        # The push stream may open anew once, for the topic, as its first open and the
        # page's subscription meet; any other request is the same for 1 row and 30.
        pushed = [line for line in seen if "/m/ui/api/push?" in line]
        assert 1 <= len(pushed) <= 2 and "ui.pins" in pushed[-1], pushed
        assert sum("ui.pins" in line for line in pushed) == 1, pushed
        streams.append(pushed[-1])
        made.append(collections.Counter(line for line in seen if line != document and line not in pushed))
    assert made[0] == made[1]
    assert streams[0] == streams[1]
    assert not [line for line in made[1] if "api/pin" in line], "nothing is read per pin"


# --- pinning and unpinning -----------------------------------------------------------------


def test_pin_and_unpin_with_the_mouse(shell, desk):
    _open(desk, "rows")
    pin = _button(desk, "Pin Round 1")
    expect(pin).to_have_text("PinPinned")
    expect(pin).not_to_have_attribute("aria-pressed", re.compile(".*"))
    size = _size(desk, "r1")
    press(pin)
    unpin = _button(desk, "Unpin Round 1")
    expect(unpin).to_be_visible()
    expect(unpin).to_be_focused()
    assert _size(desk, "r1") == size, "the two states take the same room"
    assert _kept(shell) == ["round:r1"]
    toast = _toasts(desk).filter(has_text="Pinned Round 1.")
    expect(toast).to_have_count(1)
    press(toast.get_by_role("button", name="Undo"))
    expect(_button(desk, "Pin Round 1")).to_be_attached()
    assert _kept(shell) == []
    press(_button(desk, "Pin Round 1"))
    expect(_button(desk, "Unpin Round 1")).to_be_attached()
    shown = _toasts(desk).count()
    press(_button(desk, "Unpin Round 1"))
    expect(_button(desk, "Pin Round 1")).to_be_attached()
    expect(_button(desk, "Pin Round 1")).to_be_focused()
    desk.wait_for_timeout(300)
    assert _toasts(desk).count() <= shown, "unpinning shows no toast"
    assert _kept(shell) == []
    assert _presses(desk) == 0, "no press reached the row"


def test_pin_and_unpin_with_the_keyboard_alone(shell, desk):
    _open(desk, "rows")
    desk.locator('li[data-key="r1"]').focus()
    tab(desk)
    pin = _button(desk, "Pin Round 1")
    expect(pin).to_be_focused()
    assert _opacity(desk, "r1") == "1", "Pin shows while it has keyboard focus"
    desk.keyboard.press("Enter")
    unpin = _button(desk, "Unpin Round 1")
    expect(unpin).to_be_focused()
    expect(_toasts(desk).filter(has_text="Pinned Round 1.")).to_have_count(1)
    assert _kept(shell) == ["round:r1"]
    desk.keyboard.press(" ")
    expect(_button(desk, "Pin Round 1")).to_be_focused()
    assert _kept(shell) == []
    assert _presses(desk) == 0, "neither key reached the row"


def test_toggle_does_what_a_press_does(shell, desk):
    _open(desk, "rows")
    control = desk.locator('li[data-key="r3"] moxi-ui-pin')
    control.evaluate("(el) => el.toggle()")
    expect(_button(desk, "Unpin Round 3")).to_be_attached()
    expect(_toasts(desk).filter(has_text="Pinned Round 3.")).to_have_count(1)
    assert _kept(shell) == ["round:r3"]
    control.evaluate("(el) => el.toggle()")
    expect(_button(desk, "Pin Round 3")).to_be_attached()
    assert _kept(shell) == []


def test_while_its_request_is_out_it_is_aria_disabled_keeps_the_focus_and_takes_no_second_press(
        shell, desk):
    _open(desk, "rows")
    held = []
    desk.route("**/m/ui/api/pin", lambda route: held.append(route))
    pin = _button(desk, "Pin Round 2")
    press(pin)
    expect(pin).to_have_attribute("aria-disabled", "true")
    expect(pin).to_be_focused()
    desk.keyboard.press("Enter")
    desk.wait_for_timeout(300)
    assert len(held) == 1, "a second press sends nothing"
    held[0].continue_()
    expect(_button(desk, "Unpin Round 2")).to_be_focused()
    expect(_button(desk, "Unpin Round 2")).not_to_have_attribute("aria-disabled", "true")
    desk.unroute("**/m/ui/api/pin")
    assert _kept(shell) == ["round:r2"]


def test_a_refusal_shows_its_words_in_a_toast(shell, desk):
    _open(desk, "rows")
    refused = "The pins file can't be read or written. Nothing was changed."
    desk.route("**/m/ui/api/pin", lambda route: route.fulfill(
        status=422, content_type="application/json", body='{"refused": "%s"}' % refused))
    press(_button(desk, "Pin Round 1"))
    expect(_toasts(desk).filter(has_text=refused)).to_have_count(1)
    expect(_button(desk, "Pin Round 1")).to_be_focused()
    assert _kept(shell) == []


@pytest.mark.parametrize(("status", "opening"), [
    (0, "No answer from the shell."),
    (500, "The shell returned status 500."),
])
def test_an_uncertain_pin_answer_asks_you_to_check_before_retrying(desk, status, opening):
    _open(desk, "rows")

    def on_pin(route):
        if status == 0:
            route.abort()
        else:
            route.fulfill(status=status, json={"refused": "Nothing was changed."})

    desk.route("**/m/ui/api/pin", on_pin)
    press(_button(desk, "Pin Round 1"))
    message = f"{opening} Look whether it is pinned before you try again."
    expect(_toasts(desk).filter(has_text=message)).to_have_count(1, timeout=5_000)


def test_a_pin_shows_in_a_second_page_and_a_second_context_with_no_reload(shell, ui_contexts):
    first = ui_contexts(shell)
    one, two = first.pages[0], first.new_page()
    other = ui_contexts(shell).pages[0]
    for page in (one, two, other):
        _open(page, "rows")
        expect(_button(page, "Pin Round 2")).to_be_attached()
    press(_button(one, "Pin Round 2"))
    for page in (two, other):
        expect(_button(page, "Unpin Round 2")).to_be_attached()
        expect(page.locator('li[data-key="r2"] moxi-ui-pin')).to_have_text(re.compile("Pinned"))
    other.reload()
    settled(other, wait_ms=_FIRST_PAGE_MS)
    expect(_button(other, "Unpin Round 2")).to_be_attached()
    press(_button(other, "Unpin Round 2"))
    expect(_button(one, "Pin Round 2")).to_be_attached()


def test_a_delayed_pin_answer_does_not_replace_a_newer_push(shell, desk):
    _open(desk, "rows")
    held = []

    def on_pin(route):
        held.append((route, route.fetch(timeout=5_000)))

    desk.route("**/m/ui/api/pin", on_pin)
    press(_button(desk, "Pin Round 1"))
    first = _button(desk, "Unpin Round 1")
    expect(first).to_have_attribute("aria-disabled", "true")
    route, answer = held[0]
    assert [item["key"] for item in answer.json()["pins"]] == ["r1"]
    status, _ = shell.session().post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r2",
                                                       "label": "Round 2"})
    assert status == 200
    second = _button(desk, "Unpin Round 2")
    expect(second).to_be_attached(timeout=5_000)
    route.fulfill(response=answer)
    expect(first).not_to_have_attribute("aria-disabled", "true")
    expect(second).to_be_attached(timeout=5_000)
    assert _kept(shell) == ["round:r1", "round:r2"]


def test_pin_shows_on_hover_on_focus_and_where_the_row_asks_and_pinned_always(shell, desk):
    _open(desk, "rows")
    desk.mouse.move(1, 1)
    assert _opacity(desk, "r1") == "0"
    assert _opacity(desk, "r2") == "1", "the row sets --moxi-pin-shown"
    desk.locator('li[data-key="r1"] moxi-ui-pin').hover()
    assert _opacity(desk, "r1") == "1", "it shows while hovered"
    desk.mouse.move(1, 1)
    assert _opacity(desk, "r1") == "0"
    desk.locator('li[data-key="r3"]').focus()
    tab(desk)
    expect(_button(desk, "Pin Round 3")).to_be_focused()
    assert _opacity(desk, "r3") == "1", "it shows while it has keyboard focus"
    shell.session().post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r1",
                                           "label": "Round 1"})
    expect(_button(desk, "Unpin Round 1")).to_be_attached()
    desk.mouse.move(1, 1)
    assert _opacity(desk, "r1") == "1", "Pinned always shows"


def test_pressing_a_pin_with_a_long_label_keeps_whole_characters(shell, desk):
    _open(desk, "rows")
    prefix = "a" * 198 + "😀"
    label = prefix + "Round One"
    desk.locator('li[data-key="r1"] moxi-ui-pin').evaluate(
        '(el, label) => el.setAttribute("label", label)', label)
    press(_button(desk, f"Pin {label}"))
    expect(_button(desk, f"Unpin {label}")).to_be_attached(timeout=5_000)
    status, value = shell.session().get("/m/ui/api/pins")
    assert status == 200
    assert [(item["key"], item["label"]) for item in value["pins"]] == [("r1", prefix + "…")]


# --- where it draws nothing --------------------------------------------------------------


def test_a_key_over_300_characters_draws_no_control(desk):
    _open(desk, "rows")
    row = desk.locator('li[data-key="r1"]')
    control = row.locator("moxi-ui-pin")
    key = "😀" * 300
    control.evaluate('(el, key) => el.setAttribute("key", key)', key)
    expect(row.get_by_role("button", name="Pin Round 1")).to_be_attached()
    control.evaluate('(el, key) => el.setAttribute("key", key)', key + "x")
    expect(row.get_by_role("button")).to_have_count(0, timeout=5_000)


def test_a_kind_no_module_announces_draws_nothing_unless_own(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    seen = _requests(page)
    _open(page, "lane")
    expect(page.locator("moxi-ui-pin")).to_have_count(3)
    expect(page.get_by_role("button", name=re.compile(r"^(Un)?[Pp]in "))).to_have_count(0)
    assert _size(page, "r1") == (0, 0)
    page.wait_for_timeout(500)
    assert not [line for line in seen if "ui.pins" in line or "api/pin" in line], seen
    _open(page, "own")
    press(_button(page, "Pin Round 1"))
    expect(_button(page, "Unpin Round 1")).to_be_attached()
    assert _kept(shell) == ["lane:r1"]


def test_with_no_kind_announced_the_control_is_empty(plain_shell, ui_contexts):
    page = ui_contexts(plain_shell).pages[0]
    _open(page, "rows")
    expect(page.locator("moxi-ui-pin")).to_have_count(3)
    expect(page.get_by_role("button", name=re.compile(r"^(Un)?[Pp]in "))).to_have_count(0)


@pytest.fixture(scope="module")
def phone_gw(tmp_path_factory, pins_site):
    """A gateway-mode shell over the fixture that announces `round`, and the bridge to it."""
    shell = gateway_shell(tmp_path_factory.mktemp("pins-gw"), [pins_site])
    bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


def test_on_the_phone_the_control_draws_nothing_and_pins_reads(phone_gw, ui_browser):
    shell, bridge = phone_gw
    shell.session().post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r1",
                                           "label": "Round 1"})
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(WAIT_MS)
        watch_loads(context)
        page = pair_page(context, shell)
        page.goto(f"{ORIGIN}/m/fixture/rows")
        expect(page.locator("moxi-fixture-page")).to_be_attached()
        settled(page, wait_ms=_FIRST_PAGE_MS)
        expect(page.locator("moxi-ui-pin")).to_have_count(3)
        expect(page.get_by_role("button", name=re.compile(r"^(Un)?[Pp]in "))).to_have_count(0)
        page.evaluate(_LISTEN)
        assert [item["key"] for item in _heard(page, 1)[-1]] == ["r1"]
        answer = page.evaluate(_CALL, ["pin", ["round", "r2", "Round 2"]])
        assert answer["ok"] is False and answer["text"], answer
        assert _kept(shell) == ["round:r1"], "the phone changes no pin"
    finally:
        browser.close()


# --- the calls -----------------------------------------------------------------------------


def test_the_calls_pin_unpin_and_pins(shell, desk):
    _open(desk, "plain")
    desk.evaluate(_LISTEN)
    assert _heard(desk, 1)[0] == []
    assert desk.evaluate(_CALL, ["pin", ["work-session", "s1", "A session"]]) == {"ok": True, "text": ""}
    heard = _heard(desk, 2)[1]
    assert [(item["kind"], item["key"], item["label"]) for item in heard] == [("work-session", "s1", "A session")]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", heard[0]["at"])
    shell.session().post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r9", "label": "Nine"})
    _heard(desk, 3)
    assert desk.evaluate(_CALL, ["unpin", ["work-session", "s1"]]) == {"ok": True, "text": ""}
    assert [item["key"] for item in _heard(desk, 4)[3]] == ["r9"]
    assert desk.evaluate(_CALL, ["unpin", ["work-session", "gone"]]) == {"ok": True, "text": ""}
    refused = desk.evaluate(_CALL, ["pin", ["Two words", "k", "l"]])
    assert refused["ok"] is False and refused["text"]
    # The function `pins` gives ends it: nothing more is heard.
    desk.evaluate("window.moxiStopPins()")
    shell.session().post("/m/ui/api/pin", {"act": "remove", "kind": "round", "key": "r9"})
    desk.wait_for_timeout(500)
    assert desk.evaluate("window.moxiHeard.length") == 4
    for name, args in [("pin", ["round", "k"]), ("pin", ["round", " ", "l"]), ("pin", [3, "k", "l"]),
                       ("unpin", ["round"]), ("unpin", ["", "k"]), ("pins", ["not a function"])]:
        assert desk.evaluate(_THROWS, [name, args]) == "TypeError", (name, args)
    desk.route("**/m/ui/api/pin", lambda route: route.abort())
    assert desk.evaluate(_CALL, ["pin", ["round", "k", "l"]]) == {
        "ok": False, "text": "No answer from the shell. Look whether it is pinned before you try again."}
    desk.unroute("**/m/ui/api/pin")


def test_pin_shortens_a_long_label_to_200_characters(shell, desk):
    _open(desk, "plain")
    prefix = "😀" * 199
    assert desk.evaluate(_CALL, ["pin", ["round", "r1", prefix + "tail"]]) == {"ok": True, "text": ""}
    assert desk.evaluate(_CALL, ["pin", ["round", "r2", prefix + "x"]]) == {"ok": True, "text": ""}
    status, value = shell.session().get("/m/ui/api/pins")
    assert status == 200
    assert [item["label"] for item in value["pins"]] == [prefix + "…", prefix + "x"]


# --- the look ----------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_long_names_are_never_cut(shell, desk, ui_clip_check, mode):
    shell.session().post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r2",
                                           "label": "Round 2"})
    _open(desk, "long")
    _theme(desk, mode)
    expect(desk.get_by_role("button", name=re.compile(r"^Pin Round 1 a-name"))).to_be_attached()
    expect(desk.get_by_role("button", name=re.compile(r"^Unpin Round 2 a-name"))).to_be_attached()
    ui_clip_check(desk)
