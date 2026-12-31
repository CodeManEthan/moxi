"""`<moxi-ui-pin>`, the calls `pins`, `pin` and `unpin`, and Home's Pinned section in a
browser.

A copy of the fixture module announces the kinds `round` and `note`, each with a block of
its own, and its page draws rows, each with the control: `rows/<n>` draws n rows (3 for
`rows`), `plain` the rows with no control, `lane` rows of the kind `lane`, which no module
announces, `own` those rows carrying `own`, and `long` rows with long names. Both blocks
serve their things from one list in the page (`_ROUNDS_JS`): with `key` a block draws that
pin's row and sends `moxi-pin-state`, with `find` it sends `moxi-pin-options`, and it
counts its reads. A second copy announces no kind, and a third announces none and fills
the left side with a section of its own. Each shell leaves out every installed module but
ui, so nothing beside ui changes Home's layout."""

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

#: The fixture's blocks for the kinds `round` and `note`, and its page's script in place of
#: its own.
_ROUNDS = """
COMPONENTS["page"]["script"] = "pins-page.js"
COMPONENTS["rounds"] = {"script": "rounds.js", "title": "Fixture rounds", "doc": "A round's pin row",
                        "contract": 1, "place": "block", "pin_kind": "round", "icon": "start",
                        "attributes": {"key": {"type": "string", "doc": "the round's key"},
                                       "find": {"type": "string", "doc": "the text to find rounds by"}}}
COMPONENTS["notes"] = {"script": "rounds.js", "title": "Fixture notes", "doc": "A note's pin row",
                       "contract": 1, "place": "block", "pin_kind": "note", "icon": "mail",
                       "attributes": {"key": {"type": "string", "doc": "the note's key"},
                                      "find": {"type": "string", "doc": "the text to find notes by"}}}
"""
_PLAIN = """
COMPONENTS["page"]["script"] = "pins-page.js"
"""
#: No kind, and a section of the fixture's own on the left side.
_LEFT = _PLAIN + """
COMPONENTS["left"] = {"script": "left.js", "title": "Fixture left", "doc": "A left section",
                      "contract": 1, "place": "block", "panel": "left", "icon": "time"}
"""

_LEFT_JS = """customElements.define("moxi-fixture-left", class extends HTMLElement {
  connectedCallback() {
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    const line = document.createElement("p");
    line.append(document.createTextNode("Two left rows"));
    root.replaceChildren(line);
    this.dispatchEvent(new CustomEvent("moxi-panel-section", {bubbles: true, composed: true,
                                                              detail: {count: 2, needs: 0}}));
  }
});
"""

#: Both kinds' blocks. Their things are one list in the page, `window.moxiFixtureThings`
#: (`{round: [...], note: [...]}`, each `{key, label, mark, count, waits, words, harness}`),
#: which a test may set before the page loads, or change and then send `moxi-fixture-things`
#: on the window. All of a kind's rows share one read of it: `window.moxiFixtureReads`
#: counts the reads, `window.moxiFixtureFinds` the answers to `find`, and
#: `window.moxiFixtureClicks` the clicks that reach a row. `window.moxiFixtureErrors[kind]`,
#: when set, is the line a `find` answers with.
_ROUNDS_JS = """const LONG = "a-name-that-runs-on-and-on-without-a-break-".repeat(6);
const MARKS = ["running", "done", "yours", "failed", "idle", "held"];
const made = {
  round: Array.from({length: 60}, (_, n) => ({key: `r${n + 1}`, label: `Round ${n + 1}`, mark: MARKS[n % MARKS.length],
                                               words: "in review"})),
  note: Array.from({length: 4}, (_, n) => ({key: `n${n + 1}`, label: `Note ${n + 1}`, words: "a note"})),
};
made.round.push({key: "long", label: `Round long ${LONG}`, mark: "running", words: "a long one"});
window.moxiFixtureReads = 0;
window.moxiFixtureFinds = 0;
window.moxiFixtureClicks = 0;
let reading = null;
const live = new Set();
function read() {
  reading ??= Promise.resolve().then(() => {
    window.moxiFixtureReads += 1;
    return window.moxiFixtureThings ?? made;
  });
  return reading;
}
addEventListener("moxi-fixture-things", () => {
  reading = null;
  for (const thing of live) void thing.update();
});
const sheet = new CSSStyleSheet();
sheet.replaceSync(`
  :host { display: block; color: var(--moxi-text); font-size: 14px; line-height: 20px; }
  .name { overflow-wrap: anywhere; }
  .fact { display: block; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; overflow-wrap: anywhere; }
  moxi-ui-mark { margin-right: 6px; }
`);
function define(tag, kind) {
  customElements.define(tag, class extends HTMLElement {
    static get observedAttributes() { return ["key", "find"]; }
    connectedCallback() {
      live.add(this);
      this.addEventListener("click", () => { window.moxiFixtureClicks += 1; });
      void this.update();
    }
    disconnectedCallback() { live.delete(this); }
    attributeChangedCallback() { if (this.isConnected) void this.update(); }
    send(type, detail) { this.dispatchEvent(new CustomEvent(type, {bubbles: true, composed: true, detail})); }
    async update() {
      const things = (await read())[kind] ?? [];
      const root = this.shadowRoot ?? this.attachShadow({mode: "open"});
      root.adoptedStyleSheets = [sheet];
      const key = this.getAttribute("key");
      if (key === null) {
        if (this.getAttribute("find") === null) return;
        if (kind === "note" && window.moxiFixtureFindGate) await window.moxiFixtureFindGate;
        window.moxiFixtureFinds += 1;
        const error = (window.moxiFixtureErrors ?? {})[kind];
        if (error) this.send("moxi-pin-options", {items: [], error});
        else this.send("moxi-pin-options", {items: things.map((thing) => ({
          key: thing.key, label: thing.label, words: thing.words ?? "", mark: thing.mark ?? "", harness: thing.harness ?? ""}))});
        return;
      }
      const thing = things.find((item) => item.key === key);
      if (thing === undefined) {
        root.replaceChildren();
        this.send("moxi-pin-state", {gone: true});
        return;
      }
      const parts = [];
      if (thing.mark) {
        const mark = document.createElement("moxi-ui-mark");
        mark.setAttribute("plain", "");
        mark.setAttribute("state", thing.mark);
        parts.push(mark);
      }
      const name = document.createElement("span");
      name.className = "name";
      name.append(document.createTextNode(thing.label));
      parts.push(name);
      if (thing.harness) {
        const chip = document.createElement("moxi-ui-harness");
        chip.setAttribute("name", thing.harness);
        parts.push(document.createTextNode(" "), chip);
      }
      const fact = document.createElement("span");
      fact.className = "fact";
      fact.append(document.createTextNode(thing.words ?? ""));
      parts.push(fact);
      root.replaceChildren(...parts);
      this.send("moxi-pin-state", {label: thing.label, mark: thing.mark ?? "", count: thing.count ?? 0,
                                   waits: thing.waits === true, words: thing.words ?? ""});
    }
  });
}
define("moxi-fixture-rounds", "round");
define("moxi-fixture-notes", "note");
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
    (target / "web" / "left.js").write_text(_LEFT_JS, encoding="utf-8")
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


@pytest.fixture(scope="module")
def left_shell(ui_shells, tmp_path_factory):
    """A shell over a fixture that announces no kind and has a left section."""
    return ui_shells(site=[_site(tmp_path_factory, "left-site", _LEFT)], leave_out=_others())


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


_JS_HOLDS_THE_FOCUS = """(el) => {
  let at = document.activeElement;
  while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
  return at === el;
}"""


def _expect_focused(locator, *, timeout_ms: int = WAIT_MS) -> None:
    """Waits until the page holds its focus on `locator`, followed through each shadow root,
    and fails after `timeout_ms`. Playwright's `to_be_focused` also asks that the page's
    window be the system's active one (`document.hasFocus()`): WebKit on a loaded macOS
    runner can take that from one worker's page for a while, the focus staying where the
    page put it, and where the page puts the focus is what these tests hold."""
    page = locator.page
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        left_ms = max(1, int((deadline - time.monotonic()) * 1000))
        if locator.evaluate(_JS_HOLDS_THE_FOCUS, timeout=left_ms):
            return
        if time.monotonic() >= deadline:
            held = page.evaluate("""() => {
              let at = document.activeElement;
              while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
              return at === null ? "nothing" : at.outerHTML.slice(0, 200);
            }""")
            raise AssertionError(f"{locator} never held the focus in {timeout_ms} ms; it is on {held}")
        page.wait_for_timeout(50)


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
        page.wait_for_timeout(500)
        # Home joins `ui.pins` for its Pinned section where a kind is announced, and asks
        # for nothing else of the pins; with none announced it asks for nothing.
        home = list(seen)
        joined = [line for line in home if "/m/ui/api/push?" in line and "ui.pins" in line]
        assert bool(joined) == (shell is pins_shell), home
        assert not [line for line in home if "api/pin" in line], home
        del seen[:]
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
    _expect_focused(unpin)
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
    _expect_focused(_button(desk, "Pin Round 1"))
    desk.wait_for_timeout(300)
    assert _toasts(desk).count() <= shown, "unpinning shows no toast"
    assert _kept(shell) == []
    assert _presses(desk) == 0, "no press reached the row"


def test_pin_and_unpin_with_the_keyboard_alone(shell, desk):
    _open(desk, "rows")
    desk.locator('li[data-key="r1"]').focus()
    tab(desk)
    pin = _button(desk, "Pin Round 1")
    _expect_focused(pin)
    assert _opacity(desk, "r1") == "1", "Pin shows while it has keyboard focus"
    desk.keyboard.press("Enter")
    unpin = _button(desk, "Unpin Round 1")
    _expect_focused(unpin)
    expect(_toasts(desk).filter(has_text="Pinned Round 1.")).to_have_count(1)
    assert _kept(shell) == ["round:r1"]
    desk.keyboard.press(" ")
    _expect_focused(_button(desk, "Pin Round 1"))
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
    _expect_focused(pin)
    desk.keyboard.press("Enter")
    desk.wait_for_timeout(300)
    assert len(held) == 1, "a second press sends nothing"
    held[0].continue_()
    _expect_focused(_button(desk, "Unpin Round 2"))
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
    _expect_focused(_button(desk, "Pin Round 1"))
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
    _expect_focused(_button(desk, "Pin Round 3"))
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


# --- Home's Pinned section -------------------------------------------------------------------

#: The words the section says with no pin, for the fixture's two kinds.
_NOTHING = "Nothing pinned yet. Pin a note or a round to keep it here."


def _home(page, width: int = 1280, height: int = 900) -> None:
    """Home, `width` px wide, with its rows in the page and the section's rows placed."""
    page.set_viewport_size({"width": width, "height": height})
    page.goto("/m/ui/")
    expect(page.locator("moxi-ui-home")).to_be_attached()
    settled(page, wait_ms=_FIRST_PAGE_MS)


def _add(shell, *pins: tuple[str, str, str]) -> None:
    session = shell.session()
    for kind, key, label in pins:
        status, _ = session.post("/m/ui/api/pin", {"act": "add", "kind": kind, "key": key, "label": label})
        assert status == 200


def _rounds(*numbers: int) -> list[tuple[str, str, str]]:
    return [("round", f"r{n}", f"Round {n}") for n in numbers]


def _section(page):
    return page.locator("#moxi-side-left .moxi-pinned")


def _order(page) -> list[str]:
    """The keys of the rows drawn, in order, hidden ones too."""
    return page.locator("#moxi-side-left .moxi-pinned-row").evaluate_all(
        "(rows) => rows.map((row) => JSON.parse(row.dataset.pin)[1])")


def _expect_order(page, keys: list[str]) -> None:
    deadline = time.monotonic() + WAIT_MS / 1000
    while _order(page) != keys and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert _order(page) == keys


def _row(page, key: str):
    return page.locator("#moxi-side-left .moxi-pinned-row").filter(
        has=page.locator(f'[key="{key}"]'))


def _pin_button(page):
    return page.get_by_role("button", name="Pin something", exact=True)


def _finder(page):
    return page.get_by_role("dialog", name="Pin something")


def _field(page):
    return page.get_by_role("combobox", name="Find something to pin")


def _strip(page):
    return page.locator("#moxi-side-left .moxi-strip")


def _strip_names(page) -> list[str]:
    return _strip(page).locator("button").evaluate_all("(items) => items.map((item) => item.getAttribute('aria-label'))")


def _close_left(page) -> None:
    press(page.locator('.moxi-panel-toggle[data-side="left"]'))
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")


def _yours(page) -> str:
    return page.evaluate("""() => {
      const probe = document.createElement("span");
      probe.style.color = "var(--moxi-state-yours)";
      document.body.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    }""")


def _pins_file(shell):
    return shell.state_dir("ui") / "pins" / "pins.json"


def test_with_no_kind_the_left_side_is_as_before_and_asks_for_no_pins(left_shell, ui_contexts):
    page = ui_contexts(left_shell).pages[0]
    seen = _requests(page)
    _home(page)
    side = page.locator("#moxi-side-left")
    expect(side).to_have_attribute("data-pose", "docked")
    expect(side.locator("moxi-fixture-left")).to_be_attached()
    page.wait_for_timeout(500)
    expect(page.locator(".moxi-pinned")).to_have_count(0)
    expect(page.get_by_role("heading", name=re.compile("^Pinned"))).to_have_count(0)
    # The side's words are its section's heading; the section's rows are in its shadow root.
    assert side.locator(".moxi-open").inner_text().split() == ["Fixture", "left"]
    assert side.evaluate("(el) => el.textContent") == "2Fixture left"
    _close_left(page)
    assert _strip_names(page) == ["Fixture left, 2"]
    assert side.locator(".moxi-strip").inner_text().split() == ["2"]
    assert side.evaluate("(el) => el.textContent") == "2Fixture left"
    _open(page, "rows")
    expect(page.locator("moxi-ui-pin")).to_have_count(3)
    expect(page.get_by_role("button", name=re.compile(r"^(Un)?[Pp]in "))).to_have_count(0)
    page.wait_for_timeout(500)
    assert not [line for line in seen if "ui.pins" in line or "api/pin" in line], seen
    _open(page, "own")
    expect(_button(page, "Pin Round 1")).to_be_attached()


def test_without_a_pin_kind_escape_closes_the_overlay_before_an_ordinary_popover(left_shell, ui_contexts):
    page = ui_contexts(left_shell).pages[0]
    _home(page, width=900)
    toggle = page.locator('.moxi-panel-toggle[data-side="left"]')
    press(toggle)
    side = page.locator("#moxi-side-left")
    expect(side).to_have_attribute("data-pose", "over")
    toggle.evaluate("""(anchor) => {
        const popover = document.createElement('moxi-ui-popover');
        popover.setAttribute('label', 'Fixture popover');
        popover.textContent = 'Fixture details';
        popover.anchor = anchor;
        popover.addEventListener('moxi-popover-close', () => popover.remove());
        anchor.after(popover);
    }""")
    popover = page.get_by_role("dialog", name="Fixture popover")
    expect(popover).to_be_visible()
    page.keyboard.press("Escape")
    expect(side).to_have_attribute("data-pose", "strip")
    expect(popover).to_be_visible()
    page.keyboard.press("Escape")
    expect(popover).to_have_count(0)


def test_with_no_pin_the_section_says_so_and_offers_pin(shell, desk):
    _home(desk)
    section = _section(desk)
    expect(section.get_by_role("heading", name="Pinned", exact=True)).to_be_visible()
    expect(section.get_by_text(_NOTHING, exact=True)).to_be_visible()
    expect(_pin_button(desk)).to_be_visible()
    expect(section.get_by_role("button", name="Show pins")).to_have_attribute("aria-expanded", "true")
    expect(section.get_by_role("list", name="Pinned")).to_be_hidden()


def test_pin_from_the_finder_with_the_keyboard_alone(shell, desk):
    _home(desk)
    _pin_button(desk).focus()
    desk.keyboard.press("Enter")
    expect(_finder(desk)).to_be_visible()
    field = _field(desk)
    _expect_focused(field)
    expect(field).to_have_attribute("aria-expanded", "true")
    listbox = desk.get_by_role("listbox", name="Things to pin")
    expect(field).to_have_attribute("aria-controls", listbox.get_attribute("id") or "")
    expect(_finder(desk).get_by_role("group", name="Fixture rounds")).to_be_visible()
    expect(_finder(desk).get_by_role("group", name="Fixture notes")).to_be_visible()
    expect(_finder(desk).get_by_text("11 more. Type to narrow.", exact=True)).to_be_visible()
    expect(_finder(desk).get_by_text("Enter pins, Esc closes.", exact=True)).to_be_visible()
    # The kinds stand by module, then block: the fixture's notes, then its rounds.
    first = desk.get_by_role("option", name=re.compile("^Note 1 "))
    expect(first).to_have_attribute("aria-selected", "true")
    expect(field).to_have_attribute("aria-activedescendant", first.get_attribute("id") or "")
    desk.keyboard.type("NOTE 3")
    expect(desk.get_by_role("option")).to_have_count(1)
    expect(_finder(desk).get_by_role("group", name="Fixture rounds").get_by_text("Nothing found.")).to_be_visible()
    desk.keyboard.press("Backspace")
    expect(desk.get_by_role("option")).to_have_count(4)
    expect(desk.get_by_role("option", name=re.compile("^Note 1"))).to_have_attribute("aria-selected", "true")
    # Up from the first wraps to the last, and Down from the last to the first.
    desk.keyboard.press("ArrowUp")
    desk.keyboard.press("ArrowDown")
    expect(desk.get_by_role("option", name=re.compile("^Note 1"))).to_have_attribute("aria-selected", "true")
    desk.keyboard.press("ArrowUp")
    picked = desk.get_by_role("option", name=re.compile("^Note 4"))
    expect(picked).to_have_attribute("aria-selected", "true")
    desk.keyboard.press("Enter")
    expect(_finder(desk)).to_have_count(0)
    _expect_focused(_pin_button(desk))
    expect(_toasts(desk).filter(has_text="Pinned Note 4.")).to_have_count(1)
    assert _kept(shell) == ["note:n4"]
    _expect_order(desk, ["n4"])
    expect(_row(desk, "n4").get_by_role("button", name="Unpin Note 4")).to_be_attached()
    # One pinned already says so, and Enter on it pins nothing.
    desk.keyboard.press("Enter")
    desk.keyboard.type("note 4")
    option = desk.get_by_role("option", name=re.compile("^Note 4"))
    expect(option).to_have_attribute("aria-disabled", "true")
    expect(option).to_contain_text("Pinned")
    desk.keyboard.press("Enter")
    expect(_finder(desk)).to_be_visible()
    desk.keyboard.press("Escape")
    expect(_finder(desk)).to_have_count(0)
    _expect_focused(_pin_button(desk))
    assert _kept(shell) == ["note:n4"]


def test_the_finder_reads_only_when_opened_says_reading_and_shows_an_error(shell, desk):
    desk.add_init_script("""window.moxiFixtureErrors = {note: 'The notes are not there.'};
      window.moxiFixtureFindGate = new Promise((resolve) => { window.moxiFixtureAnswerFind = resolve; });""")
    _home(desk)
    assert desk.evaluate("window.moxiFixtureFinds ?? 0") == 0
    press(_pin_button(desk))
    reading = _finder(desk).get_by_text("Reading…", exact=True)
    expect(reading).to_be_visible()
    expect(desk.get_by_role("option").first).to_be_visible()
    assert desk.evaluate("window.moxiFixtureFinds") == 1
    desk.evaluate("window.moxiFixtureAnswerFind()")
    expect(_finder(desk).get_by_text("The notes are not there.", exact=True)).to_be_visible()
    expect(reading).to_have_count(0)
    assert desk.evaluate("window.moxiFixtureFinds") == 2
    desk.keyboard.type("round 60")
    expect(desk.get_by_role("option")).to_have_count(1)
    expect(desk.locator("moxi-fixture-rounds[find]")).to_have_attribute("find", "round 60")
    desk.wait_for_function("() => window.moxiFixtureFinds === 4")
    press(desk.get_by_role("option", name=re.compile("^Round 60 ")))
    expect(_finder(desk)).to_have_count(0)
    expect(desk.locator("moxi-fixture-rounds[find]")).to_have_count(0)
    assert _kept(shell) == ["round:r60"]


def test_order_by_keys_and_by_dragging_unpin_and_the_order_after_a_reload(shell, desk):
    _add(shell, *_rounds(1, 2, 3), ("note", "n1", "Note 1"))
    _home(desk)
    _expect_order(desk, ["r1", "r2", "r3", "n1"])
    row = _row(desk, "r3")
    expect(row).to_have_attribute("aria-keyshortcuts", "Alt+ArrowUp Alt+ArrowDown")
    remove = row.get_by_role("button", name="Unpin Round 3")
    remove.focus()
    desk.keyboard.press("Alt+ArrowUp")
    _expect_order(desk, ["r1", "r3", "r2", "n1"])
    _expect_focused(remove)
    expect(desk.locator(".moxi-pinned-live")).to_have_text("Round 3, 2 of 4")
    assert _kept(shell) == ["round:r1", "round:r3", "round:r2", "note:n1"]
    _row(desk, "r1").focus()
    desk.keyboard.press("Alt+ArrowUp")
    desk.wait_for_timeout(300)
    _expect_order(desk, ["r1", "r3", "r2", "n1"])
    _row(desk, "n1").focus()
    desk.keyboard.press("Alt+ArrowDown")
    desk.wait_for_timeout(300)
    _expect_order(desk, ["r1", "r3", "r2", "n1"])

    # A drag with the mouse: a line shows where it lands, Escape cancels it and leaves the
    # side open, and the click after a drag does nothing.
    def centre(key: str) -> tuple[float, float]:
        box = _row(desk, key).bounding_box()
        assert box is not None
        return box["x"] + box["width"] / 3, box["y"] + box["height"] / 2

    x, y = centre("n1")
    top = _row(desk, "r1").bounding_box()
    assert top is not None
    desk.mouse.move(x, y)
    desk.mouse.down()
    desk.mouse.move(x, y - 3)
    expect(desk.locator(".moxi-pinned-line")).to_be_hidden()
    desk.mouse.move(x, top["y"] + 2, steps=6)
    expect(desk.locator(".moxi-pinned-line")).to_be_visible()
    desk.keyboard.press("Escape")
    expect(desk.locator(".moxi-pinned-line")).to_be_hidden()
    desk.mouse.up()
    expect(desk.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    desk.wait_for_timeout(300)
    _expect_order(desk, ["r1", "r3", "r2", "n1"])
    clicks = desk.evaluate("window.moxiFixtureClicks")
    desk.mouse.move(x, y)
    desk.mouse.down()
    desk.mouse.move(x, top["y"] + 2, steps=8)
    desk.mouse.up()
    _expect_order(desk, ["n1", "r1", "r3", "r2"])
    assert desk.evaluate("window.moxiFixtureClicks") == clicks, "the click after a drag does nothing"
    assert _kept(shell) == ["note:n1", "round:r1", "round:r3", "round:r2"]
    x, y = centre("r1")
    last = _row(desk, "r2").bounding_box()
    assert last is not None
    desk.mouse.move(x, y)
    desk.mouse.down()
    desk.mouse.move(x, last["y"] + last["height"] - 2, steps=8)
    desk.mouse.up()
    _expect_order(desk, ["n1", "r3", "r2", "r1"])
    assert _kept(shell) == ["note:n1", "round:r3", "round:r2", "round:r1"]
    # Unpin: the focus goes to the next row's Remove, and at the end to the one before.
    press(_row(desk, "r3").get_by_role("button", name="Unpin Round 3"))
    _expect_order(desk, ["n1", "r2", "r1"])
    _expect_focused(_row(desk, "r2").get_by_role("button", name="Unpin Round 2"))
    press(_row(desk, "r1").get_by_role("button", name="Unpin Round 1"))
    _expect_order(desk, ["n1", "r2"])
    _expect_focused(_row(desk, "r2").get_by_role("button", name="Unpin Round 2"))
    desk.reload()
    settled(desk, wait_ms=_FIRST_PAGE_MS)
    _expect_order(desk, ["n1", "r2"])
    press(_row(desk, "n1").get_by_role("button", name="Unpin Note 1"))
    # Removing Note 1 moves the last button. Wait before clicking its new position.
    expect(_row(desk, "n1")).to_have_count(0)
    press(_row(desk, "r2").get_by_role("button", name="Unpin Round 2"))
    expect(_section(desk).get_by_text(_NOTHING, exact=True)).to_be_visible()
    _expect_focused(_pin_button(desk))


def test_key_move_past_the_first_twelve_keeps_the_same_control_focused(shell, desk):
    _add(shell, *_rounds(*range(1, 14)))
    _home(desk)
    expect(_section(desk).get_by_role("button", name="Show all 13")).to_be_visible()
    remove = _row(desk, "r12").get_by_role("button", name="Unpin Round 12")
    remove.focus()
    desk.keyboard.press("Alt+ArrowDown")
    expect(_section(desk).get_by_role("status")).to_have_text("Round 12, 13 of 13")
    assert _order(desk)[-2:] == ["r13", "r12"]
    _expect_focused(remove)
    expect(_section(desk).get_by_role("button", name="Show 12")).to_be_visible()


def test_a_pins_update_in_the_same_order_leaves_row_blocks_connected(shell, desk):
    _add(shell, *_rounds(1, 2), ("round", "gone", "Former name"))
    _home(desk)
    gone = _row(desk, "gone").get_by_text("Former name", exact=True)
    expect(gone).to_be_visible()
    expect(_row(desk, "r2").locator("moxi-fixture-rounds")).to_be_visible()
    observer = desk.locator(".moxi-pinned-list").evaluate_handle("""(list) => {
        const removed = [];
        const observer = new MutationObserver((records) => {
            for (const record of records) removed.push(...record.removedNodes);
        });
        observer.observe(list, {childList: true});
        return {observer, removed};
    }""")
    _add(shell, ("round", "gone", "Updated name"))
    expect(_row(desk, "gone").get_by_text("Updated name", exact=True)).to_be_visible()
    assert _order(desk) == ["r1", "r2", "gone"]
    assert observer.evaluate("({observer, removed}) => { observer.disconnect(); return removed.length; }") == 0


def test_canceling_a_drag_outside_the_list_leaves_the_next_remove_click_alone(shell, desk):
    _add(shell, *_rounds(1, 2))
    _home(desk)
    first = _row(desk, "r1")
    first.hover()
    desk.mouse.down()
    desk.mouse.move(400, 400)
    line = desk.locator(".moxi-pinned-line")
    expect(line).to_be_visible()
    desk.keyboard.press("Escape")
    expect(line).to_be_hidden()
    desk.mouse.up()
    assert _order(desk) == ["r1", "r2"]
    press(first.get_by_role("button", name="Unpin Round 1"))
    expect(first).to_have_count(0)
    _expect_focused(_row(desk, "r2").get_by_role("button", name="Unpin Round 2"))


def test_a_fold_is_kept_in_this_browser(shell, desk):
    _add(shell, *_rounds(1))
    _home(desk)
    fold = _section(desk).get_by_role("button", name="Show pins")
    press(fold)
    expect(fold).to_have_attribute("aria-expanded", "false")
    expect(desk.locator("#moxi-pinned-body")).to_be_hidden()
    expect(fold).to_have_attribute("aria-controls", "moxi-pinned-body")
    desk.reload()
    settled(desk, wait_ms=_FIRST_PAGE_MS)
    expect(_section(desk).get_by_role("button", name="Show pins")).to_have_attribute("aria-expanded", "false")
    press(_section(desk).get_by_role("button", name="Show pins"))
    expect(_row(desk, "r1")).to_be_visible()


def test_a_pin_made_on_home_shows_in_a_second_tab_and_a_second_context(shell, ui_contexts):
    first = ui_contexts(shell)
    one, two = first.pages[0], first.new_page()
    other = ui_contexts(shell).pages[0]
    for page in (one, two, other):
        _home(page)
        expect(_section(page).get_by_text(_NOTHING, exact=True)).to_be_visible()
    press(_pin_button(one))
    press(one.get_by_role("option", name=re.compile("^Round 2 ")))
    for page in (two, other):
        expect(_row(page, "r2")).to_be_visible()
        expect(_row(page, "r2").get_by_role("button", name="Unpin Round 2")).to_be_attached()
        expect(_section(page).get_by_text(_NOTHING, exact=True)).to_be_hidden()
    press(_row(other, "r2").get_by_role("button", name="Unpin Round 2"))
    for page in (one, two):
        expect(_row(page, "r2")).to_have_count(0)
    # A row that joins after the first value says New, and the first value's rows don't.
    _add(shell, *_rounds(4))
    expect(_row(one, "r4").get_by_text("New", exact=True)).to_be_visible()
    one.reload()
    settled(one, wait_ms=_FIRST_PAGE_MS)
    expect(_row(one, "r4")).to_be_visible()
    expect(_row(one, "r4").get_by_text("New", exact=True)).to_be_hidden()


def test_the_strip_shows_each_pins_mark_count_and_name_and_a_press_lands_on_it(shell, desk):
    desk.add_init_script("""window.moxiFixtureThings = {
      round: [
        {key: "r1", label: "Round 1", mark: "running", words: "in review"},
        {key: "r2", label: "Round 2", mark: "yours", count: 2, waits: true, words: "2 questions waiting on you"},
        {key: "r3", label: "Round 3", mark: "done", count: 5, words: "5 steps"},
      ],
      note: [{key: "n1", label: "Note 1"}]}""")
    _add(shell, *_rounds(1, 2, 3), ("note", "n1", "Note 1"), ("round", "gone", "Round gone"))
    _home(desk)
    expect(_row(desk, "gone").get_by_text("not found", exact=True)).to_be_visible()
    expect(_row(desk, "gone").get_by_text("Round gone", exact=True)).to_be_visible()
    _close_left(desk)
    assert _strip_names(desk) == [
        "Pinned, 1", "Pinned round Round 1, in review", "Pinned round Round 2, 2 questions waiting on you",
        "Pinned round Round 3, 5 steps", "Pinned note Note 1", "Pinned round Round gone"]
    strip = _strip(desk)
    yours = _yours(desk)
    head = strip.get_by_role("button", name="Pinned, 1")
    assert head.locator(".moxi-strip-count").evaluate("(el) => getComputedStyle(el).backgroundColor") == yours
    two = strip.get_by_role("button", name="Pinned round Round 2, 2 questions waiting on you")
    expect(two.locator(".moxi-strip-count")).to_have_text("2")
    assert two.locator(".moxi-strip-count").evaluate("(el) => getComputedStyle(el).backgroundColor") == yours
    three = strip.get_by_role("button", name="Pinned round Round 3, 5 steps")
    expect(three.locator(".moxi-strip-count")).to_have_text("5")
    assert three.locator(".moxi-strip-count").evaluate("(el) => getComputedStyle(el).backgroundColor") != yours
    assert [mark.get_attribute("state") for mark in strip.locator("moxi-ui-mark[plain]").all()] == [
        "running", "yours", "done"]
    expect(two.locator('moxi-ui-icon[name="start"]')).to_be_attached()
    expect(strip.get_by_role("button", name="Pinned note Note 1").locator('moxi-ui-icon[name="mail"]')).to_be_attached()
    box = two.bounding_box()
    mark = two.locator("moxi-ui-mark").bounding_box()
    assert box is not None and mark is not None
    assert 9 <= mark["width"] <= 11 and 9 <= mark["height"] <= 11, mark
    assert mark["y"] + mark["height"] <= box["y"] + box["height"], "the mark sits at the glyph's foot"
    # One tab stop, the arrows walking it.
    assert strip.locator('button[tabindex="0"]').count() == 1
    press(three)
    expect(desk.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    _expect_focused(_row(desk, "r3"))
    _close_left(desk)
    press(head)
    expect(desk.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    _expect_focused(_section(desk).get_by_role("heading", name=re.compile("^Pinned")))


@pytest.mark.parametrize("updated", ["r1", "r2"])
def test_a_pin_report_keeps_strip_focus_and_a_removed_pin_hands_it_to_its_neighbour(shell, desk, updated):
    _add(shell, *_rounds(1, 2, 3))
    _home(desk)
    _close_left(desk)
    strip = _strip(desk)
    strip.get_by_role("button", name="Pinned", exact=True).press("ArrowDown")
    first = strip.get_by_role("button", name=re.compile("^Pinned round Round 1"))
    _expect_focused(first)
    held = first.element_handle()
    desk.locator(f'moxi-fixture-rounds[key="{updated}"]').evaluate("""(row) => {
        row.dispatchEvent(new CustomEvent('moxi-pin-state', {bubbles: true, composed: true,
            detail: {label: `Round ${row.getAttribute('key').slice(1)} updated`, count: 3, waits: true}}));
    }""")
    changed = strip.get_by_role("button", name=f"Pinned round Round {updated[1:]} updated")
    expect(changed.locator(".moxi-strip-count")).to_have_text("3")
    _expect_focused(first)
    assert held.evaluate("(button) => document.activeElement === button")
    expect(first).to_have_attribute("tabindex", "0")
    status, _ = shell.session().post("/m/ui/api/pin", {"act": "remove", "kind": "round", "key": "r1"})
    assert status == 200
    expect(first).to_have_count(0)
    _expect_focused(strip.get_by_role("button", name=re.compile("^Pinned round Round 2")))


def test_pins_that_do_not_fit_the_strip_end_in_one_item_and_a_waiting_pin_past_12_counts(shell, desk):
    desk.add_init_script("""window.moxiFixtureThings = {round: Array.from({length: 20}, (_, n) => (
      {key: `r${n + 1}`, label: `Round ${n + 1}`, count: n === 13 ? 3 : 0, waits: n === 13}))}""")
    _add(shell, *_rounds(*range(1, 21)))
    _home(desk, height=420)
    rows = desk.locator("#moxi-side-left .moxi-pinned-row")
    expect(rows).to_have_count(20)
    expect(desk.locator("#moxi-side-left .moxi-pinned-row:visible")).to_have_count(12)
    _close_left(desk)
    frame = desk.evaluate("document.querySelector('.moxi-body').clientHeight")
    room = (frame - 20 + 6) // 38
    names = _strip_names(desk)
    shown = room - 2
    assert names[0] == "Pinned, 1"
    assert names[1:-1] == [f"Pinned round Round {n}" for n in range(1, shown + 1)], names
    assert names[-1] == f"{20 - shown} more pins"
    more = _strip(desk).get_by_role("button", name=f"{20 - shown} more pins")
    expect(more).to_have_text(f"+{20 - shown}")
    strip = _strip(desk).bounding_box()
    last = more.bounding_box()
    assert strip is not None and last is not None
    assert last["y"] + last["height"] <= strip["y"] + strip["height"], "every item fits the strip"
    # A taller window has room for more.
    desk.set_viewport_size({"width": 1280, "height": 700})
    deadline = time.monotonic() + WAIT_MS / 1000
    while len(_strip_names(desk)) == len(names) and time.monotonic() < deadline:
        desk.wait_for_timeout(50)
    taller = desk.evaluate("document.querySelector('.moxi-body').clientHeight")
    assert len(_strip_names(desk)) == (taller - 20 + 6) // 38
    press(_strip(desk).locator('button[data-item="ui:pins-more"]'))
    _expect_focused(_section(desk).get_by_role("heading", name=re.compile("^Pinned")))
    # A press on a pin past the twelfth shows every row and lands on it.
    _close_left(desk)
    desk.set_viewport_size({"width": 1280, "height": 1400})
    item = _strip(desk).get_by_role("button", name="Pinned round Round 14", exact=True)
    press(item)
    expect(_row(desk, "r14")).to_be_visible()
    _expect_focused(_row(desk, "r14"))
    expect(desk.get_by_role("button", name="Show 12", exact=True)).to_be_visible()


def test_thirty_pins_show_12_rows_and_ask_for_what_one_does(shell, ui_contexts):
    made, streams, reads = [], [], []
    for count in (1, 30):
        _add(shell, *_rounds(*range(1, count + 1)))
        page = ui_contexts(shell).pages[0]
        seen = _requests(page)
        _home(page)
        rows = page.locator("#moxi-side-left .moxi-pinned-row")
        expect(rows).to_have_count(count)
        expect(page.locator("#moxi-side-left .moxi-pinned-row .moxi-pinned-host:visible")).to_have_count(min(count, 12))
        page.wait_for_timeout(1000)
        # The push stream opens anew as Home's topics join, the section's among them; it
        # ends on the same topics for 1 pin and 30, and any other request is the same.
        pushed = [line for line in seen if "/m/ui/api/push?" in line]
        assert 1 <= len(pushed) <= 3 and "ui.pins" in pushed[-1], pushed
        streams.append(pushed[-1])
        made.append(collections.Counter(line for line in seen if line not in pushed))
        reads.append(page.evaluate("window.moxiFixtureReads"))
        if count == 30:
            expect(_section(page).locator(".moxi-pinned-count")).to_have_text("30")
            more = page.get_by_role("button", name="Show all 30", exact=True)
            press(more)
            expect(page.locator("#moxi-side-left .moxi-pinned-row:visible")).to_have_count(30)
            press(page.get_by_role("button", name="Show 12", exact=True))
            expect(page.locator("#moxi-side-left .moxi-pinned-row:visible")).to_have_count(12)
    assert made[0] == made[1], (made[0], made[1])
    assert streams[0] == streams[1]
    assert reads == [1, 1], "one read for all of a module's rows"
    assert not [line for line in made[1] if "api/pin" in line], "nothing is read per pin"


def test_escape_in_the_finder_over_the_page_closes_the_finder_alone(shell, desk):
    _home(desk, width=900)
    press(desk.locator('.moxi-panel-toggle[data-side="left"]'))
    side = desk.locator("#moxi-side-left")
    expect(side).to_have_attribute("data-pose", "over")
    press(_pin_button(desk))
    expect(_finder(desk)).to_be_visible()
    press(_finder(desk).get_by_text("Enter pins, Esc closes."))
    expect(side).to_have_attribute("data-pose", "over")
    expect(_finder(desk)).to_be_visible()
    _field(desk).focus()
    desk.keyboard.press("Escape")
    expect(_finder(desk)).to_have_count(0)
    expect(side).to_have_attribute("data-pose", "over")
    _expect_focused(_pin_button(desk))
    desk.keyboard.press("Escape")
    expect(side).to_have_attribute("data-pose", "strip")


def test_a_kind_no_module_announces_is_not_drawn_nor_counted_and_stays_in_the_file(shell, desk):
    _add(shell, ("lane", "l1", "Lane 1"))
    _home(desk)
    expect(_section(desk).get_by_text(_NOTHING, exact=True)).to_be_visible()
    expect(_section(desk).locator(".moxi-pinned-count")).to_be_hidden()
    press(_pin_button(desk))
    press(desk.get_by_role("option", name=re.compile("^Round 1 ")))
    _expect_order(desk, ["r1"])
    expect(_section(desk).locator(".moxi-pinned-count")).to_have_text("1")
    assert _kept(shell) == ["lane:l1", "round:r1"]
    _close_left(desk)
    assert _strip_names(desk) == ["Pinned", "Pinned round Round 1, in review"]


def test_an_unreadable_file_says_so_and_a_pin_sets_it_aside(shell, desk):
    path = _pins_file(shell)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not the pins")
    status, value = shell.session().get("/m/ui/api/pins")
    assert status == 200 and value["state"] == "unreadable"
    _home(desk)
    expect(_section(desk).get_by_text(
        "The pins file can't be read. Your next pin starts a new list and keeps the old file beside it.",
        exact=True)).to_be_visible()
    press(_pin_button(desk))
    press(desk.get_by_role("option", name=re.compile("^Round 1 ")))
    expect(_section(desk).get_by_text(
        "The old pins file couldn't be read. It is kept beside the new one as pins.unreadable.json.",
        exact=True)).to_be_visible()
    _expect_order(desk, ["r1"])


def test_the_control_and_the_section_agree_and_a_refused_move_leaves_the_row(shell, ui_contexts):
    context = ui_contexts(shell)
    home, rows = context.pages[0], context.new_page()
    _home(home)
    _open(rows, "rows")
    press(_button(rows, "Pin Round 1"))
    _expect_order(home, ["r1"])
    press(_pin_button(home))
    press(home.get_by_role("option", name=re.compile("^Round 2 ")))
    expect(_button(rows, "Unpin Round 2")).to_be_attached()
    press(_row(home, "r1").get_by_role("button", name="Unpin Round 1"))
    expect(_button(rows, "Pin Round 1")).to_be_attached()
    _add(shell, *_rounds(3))
    _expect_order(home, ["r2", "r3"])
    refused = "The pins file can't be read or written. Nothing was changed."
    home.route("**/m/ui/api/pin", lambda route: route.fulfill(
        status=422, content_type="application/json", body='{"refused": "%s"}' % refused))
    _row(home, "r3").focus()
    home.keyboard.press("Alt+ArrowUp")
    expect(_toasts(home).filter(has_text=refused)).to_have_count(1)
    _expect_order(home, ["r2", "r3"])
    _expect_focused(_row(home, "r3"))
    home.unroute("**/m/ui/api/pin")


def test_a_move_answered_late_does_not_put_back_an_older_list(shell, desk):
    _add(shell, *_rounds(1, 2))
    _home(desk)
    _expect_order(desk, ["r1", "r2"])
    held = []
    desk.route("**/m/ui/api/pin", lambda route: held.append((route, route.fetch(timeout=5_000))))
    _row(desk, "r2").focus()
    desk.keyboard.press("Alt+ArrowUp")
    deadline = time.monotonic() + WAIT_MS / 1000
    while not held and time.monotonic() < deadline:
        desk.wait_for_timeout(50)
    route, answer = held[0]
    assert [item["key"] for item in answer.json()["pins"]] == ["r2", "r1"]
    _add(shell, *_rounds(3))
    _expect_order(desk, ["r2", "r1", "r3"])
    route.fulfill(response=answer)
    desk.wait_for_timeout(500)
    _expect_order(desk, ["r2", "r1", "r3"])
    desk.unroute("**/m/ui/api/pin")


def _hold_pin_requests(page) -> list:
    """Pause each pin request until the test continues it."""
    held: list = []
    page.route("**/m/ui/api/pin", lambda route: held.append(route))
    return held


def _await_held(page, held: list, count: int) -> None:
    deadline = time.monotonic() + WAIT_MS / 1000
    while len(held) < count and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert len(held) == count, len(held)


def _release_pins(page, held: list, count: int) -> None:
    """Continue `count` held pin requests, in order, as each one is sent."""
    for index in range(count):
        _await_held(page, held, index + 1)
        held[index].continue_()
    page.unroute("**/m/ui/api/pin")


def test_a_second_unpin_pressed_while_the_first_is_out_removes_both(shell, desk):
    _add(shell, *_rounds(1, 2))
    _home(desk)
    held = _hold_pin_requests(desk)
    press(_row(desk, "r1").get_by_role("button", name="Unpin Round 1"))
    _await_held(desk, held, 1)
    press(_row(desk, "r2").get_by_role("button", name="Unpin Round 2"))
    desk.wait_for_timeout(300)
    assert len(held) == 1, "the second unpin waits for the first answer"
    _release_pins(desk, held, 2)
    _expect_order(desk, [])
    _expect_focused(_pin_button(desk))
    assert _kept(shell) == []


def test_a_second_unpin_with_p_pressed_while_the_first_is_out_removes_both(shell, desk):
    _add(shell, *_rounds(1, 2))
    _home(desk)
    held = _hold_pin_requests(desk)
    press(_row(desk, "r1").get_by_role("button", name="Unpin Round 1"))
    _await_held(desk, held, 1)
    _row(desk, "r2").focus()
    desk.keyboard.press("p")
    desk.wait_for_timeout(300)
    assert len(held) == 1, "the second unpin waits for the first answer"
    _release_pins(desk, held, 2)
    _expect_order(desk, [])
    _expect_focused(_pin_button(desk))
    assert _kept(shell) == []


def test_remove_pressed_twice_while_the_first_is_out_sends_one_act(shell, desk):
    _add(shell, *_rounds(1, 2))
    _home(desk)
    held = _hold_pin_requests(desk)
    remove = _row(desk, "r1").get_by_role("button", name="Unpin Round 1")
    press(remove)
    _await_held(desk, held, 1)
    press(remove)
    desk.wait_for_timeout(300)
    assert len(held) == 1
    held[0].continue_()
    desk.wait_for_timeout(300)
    assert len(held) == 1, "the second press sends nothing"
    desk.unroute("**/m/ui/api/pin")
    _expect_order(desk, ["r2"])
    expect(_toasts(desk)).to_have_count(0)
    assert _kept(shell) == ["round:r2"]


def test_alt_down_three_times_while_the_first_is_out_moves_three_places(shell, desk):
    _add(shell, *_rounds(1, 2, 3, 4, 5))
    _home(desk)
    held = _hold_pin_requests(desk)
    _row(desk, "r1").focus()
    for _ in range(3):
        desk.keyboard.press("Alt+ArrowDown")
    _await_held(desk, held, 1)
    desk.wait_for_timeout(300)
    assert len(held) == 1, "the later moves wait"
    _expect_order(desk, ["r1", "r2", "r3", "r4", "r5"])
    _release_pins(desk, held, 3)
    _expect_order(desk, ["r2", "r3", "r4", "r1", "r5"])
    expect(desk.locator(".moxi-pinned-live")).to_have_text("Round 1, 4 of 5")
    assert _kept(shell) == ["round:r2", "round:r3", "round:r4", "round:r1", "round:r5"]


def test_a_drop_pressed_while_the_first_move_is_out_lands_in_front_of_that_pin(shell, desk):
    _add(shell, *_rounds(1, 2, 3, 4))
    _home(desk)
    held = _hold_pin_requests(desk)
    _row(desk, "r1").focus()
    desk.keyboard.press("Alt+ArrowDown")
    _await_held(desk, held, 1)
    box = _row(desk, "r1").bounding_box()
    target = _row(desk, "r4").bounding_box()
    assert box is not None and target is not None
    x, y = box["x"] + box["width"] / 3, box["y"] + box["height"] / 2
    desk.mouse.move(x, y)
    desk.mouse.down()
    desk.mouse.move(x, target["y"] + 2, steps=8)
    expect(desk.locator(".moxi-pinned-line")).to_be_visible()
    desk.mouse.up()
    desk.wait_for_timeout(300)
    assert len(held) == 1, "the drop waits for the key move"
    _release_pins(desk, held, 2)
    _expect_order(desk, ["r2", "r3", "r1", "r4"])
    assert _kept(shell) == ["round:r2", "round:r3", "round:r1", "round:r4"]


def test_a_refused_move_while_the_next_is_waiting_shows_its_message_and_the_next_goes(shell, desk):
    _add(shell, *_rounds(1, 2, 3))
    _home(desk)
    held = _hold_pin_requests(desk)
    refused = "The pins file can't be read or written. Nothing was changed."
    _row(desk, "r1").focus()
    desk.keyboard.press("Alt+ArrowDown")
    _await_held(desk, held, 1)
    desk.keyboard.press("Alt+ArrowDown")
    desk.wait_for_timeout(300)
    assert len(held) == 1
    held[0].fulfill(status=422, content_type="application/json", body='{"refused": "%s"}' % refused)
    _await_held(desk, held, 2)
    held[1].continue_()
    desk.unroute("**/m/ui/api/pin")
    expect(_toasts(desk).filter(has_text=refused)).to_have_count(1)
    _expect_order(desk, ["r2", "r1", "r3"])
    expect(desk.locator(".moxi-pinned-live")).to_have_text("Round 1, 2 of 3")
    assert _kept(shell) == ["round:r2", "round:r1", "round:r3"]


def test_an_unpin_answer_does_not_pull_the_focus_back_from_where_it_moved(shell, desk):
    _add(shell, *_rounds(1, 2))
    _home(desk)
    held = _hold_pin_requests(desk)
    press(_row(desk, "r1").get_by_role("button", name="Unpin Round 1"))
    _await_held(desk, held, 1)
    heading = _section(desk).get_by_role("heading", name=re.compile("^Pinned"))
    heading.focus()
    _expect_focused(heading)
    _release_pins(desk, held, 1)
    _expect_order(desk, ["r2"])
    _expect_focused(heading)


def test_on_the_phone_home_has_no_sides_at_any_width_and_the_gateway_changes_no_pin(shell, desk, phone_gw,
                                                                                    ui_browser):
    _add(shell, *_rounds(1))
    _home(desk, width=390)
    expect(desk.locator(".moxi-side")).to_have_count(0)
    expect(desk.locator(".moxi-pinned")).to_have_count(0)
    _open(desk, "rows", width=390)
    press(_button(desk, "Unpin Round 1"))
    expect(_button(desk, "Pin Round 1")).to_be_attached()

    # On the phone no side panel is mounted, at a desk's width too: no Pinned section, no
    # pin control, and nothing the phone does changes a pin.
    gateway, bridge = phone_gw
    _add(gateway, *_rounds(1, 2))
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(WAIT_MS)
        watch_loads(context)
        page = pair_page(context, gateway)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{ORIGIN}/m/ui/")
        expect(page.locator("moxi-ui-home")).to_be_attached()
        settled(page, wait_ms=_FIRST_PAGE_MS)
        expect(page.locator("#moxi-shell")).not_to_have_attribute("data-panels", "")
        expect(page.locator(".moxi-side")).to_have_count(0)
        expect(page.locator(".moxi-pinned")).to_have_count(0)
        expect(page.get_by_role("button", name="Pin something")).to_have_count(0)
        expect(page.get_by_role("button", name=re.compile("^Unpin "))).to_have_count(0)
        assert _kept(gateway) == ["round:r1", "round:r2"], "the phone changes no pin"
    finally:
        browser.close()
        for kind, key in (("round", "r1"), ("round", "r2")):
            gateway.session().post("/m/ui/api/pin", {"act": "remove", "kind": kind, "key": key})


@pytest.mark.timeout(300, method="thread")
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_long_names_on_the_left_side_are_never_cut_open_or_as_a_strip(shell, desk, ui_clip_check, mode):
    _add(shell, ("round", "long", "Round long"), *_rounds(1), ("round", "gone", "Round gone " + "x" * 150))
    _home(desk)
    _theme(desk, mode)
    expect(_row(desk, "long").locator("moxi-fixture-rounds")).to_be_visible()
    name = _row(desk, "long").get_by_role("button", name=re.compile("^Unpin Round long a-name"))
    expect(name).to_be_attached()
    text = _row(desk, "long").locator(".moxi-pinned-main").bounding_box()
    remove = name.bounding_box()
    assert text is not None and remove is not None
    assert text["x"] + text["width"] <= remove["x"], "Remove never lies over the name"
    ui_clip_check(desk)
    desk.set_viewport_size({"width": 1280, "height": 900})
    _close_left(desk)
    ui_clip_check(desk)


def test_a_long_pin_label_stays_in_view_at_the_bottom_of_the_strip(shell, desk):
    desk.add_init_script("""window.moxiFixtureThings = {round: [
      {key: 'long', label: 'Round long ' + 'a-name-'.repeat(24),
       words: 'A long description of the round. '.repeat(20).trim()}
    ]}""")
    _add(shell, *_rounds(*range(1, 11)), ("round", "long", "Round long"))
    _home(desk, height=630)
    expect(_row(desk, "long").get_by_text(re.compile("^Round long a-name"))).to_be_visible()
    _close_left(desk)
    pin = _strip(desk).get_by_role("button", name=re.compile("^Pinned round Round long a-name"))
    pin.focus()
    label = desk.locator(".moxi-strip-label")
    expect(label).to_have_text(pin.get_attribute("aria-label"))
    expect(label).to_be_in_viewport(ratio=1)
