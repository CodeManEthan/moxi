"""The Modules page in a browser: what a late fact or a late block may move.

ui's opened row draws its lines in one step once `ui.servers`' first value is in, so nothing
drawn above it moves when the servers come. A `Show`'s blocks are placed out of sight in an
area held at least a screen tall and shown together once they are in, so nothing a person
could press moves under a late block.

An opened row says what serves it, what it requires and what uses it, and links its page
and its Settings section; Could add offers what isn't installed, each with the command to
copy, and nothing that installs.

The test shell serves `ui` and the `fixture` module (tests/conftest.py)."""

from __future__ import annotations

import re

import pytest
from moxi import modules
from moxi_dev.testing import wait_for
from moxi_ui.testing import WAIT_S
from moxi_ui.testing.browser import copied, ready_copying, settled
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(60, method="thread")]

#: The page's element, under the shell's panel.
PAGE = "#moxi-panel moxi-ui-modules"
#: The fixture's block script, which a test holds to make its block late.
BLOCK_JS = re.compile(r"/m/fixture/[^?]*block\.js(\?.*)?$")
#: How long after the press a test lets the held block's script go.
RELEASE_MS = 500
#: The hold's cap: the area lets go by then whatever is still out.
CAP_MS = 3000
#: The widths each test runs at: the desk's, and a phone's.
WIDTHS = pytest.mark.parametrize("width", [1280, 400], ids=["desk", "phone"])
#: A kept run in which every check of ui and the fixture passes.
KEPT = {"rows": [{"module": "ui", "name": "shell", "state": "ok", "detail": "The shell answers"},
                 {"module": "fixture", "name": "count", "state": "ok", "detail": "The count reads"}]}

# Holds back every `ui.servers` event the push stream brings, keeping the last one, until
# `releaseServers()` passes it on.
_HOLD_SERVERS = """(() => {
  const held = window.heldServers = { on: true, frame: null, streams: [] };
  const encoder = new TextEncoder();
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (!url.includes("/m/ui/api/push") || answer.body === null) return answer;
    const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    const body = new ReadableStream({
      start(controller) { held.streams.push(controller); },
      async pull(controller) {
        for (;;) {
          const { done, value } = await reader.read();
          if (done) { controller.close(); return; }
          rest += value;
          const frames = rest.split("\\n\\n");
          rest = frames.pop();
          let pass = "";
          for (const frame of frames) {
            if (held.on && /^event: ui\\.servers$/m.test(frame)) held.frame = frame;
            else pass += `${frame}\\n\\n`;
          }
          if (pass) { controller.enqueue(encoder.encode(pass)); return; }
        }
      },
      cancel(reason) { return reader.cancel(reason); },
    });
    return new Response(body, { status: answer.status, statusText: answer.statusText,
                                headers: answer.headers });
  };
  window.releaseServers = () => {
    held.on = false;
    for (const controller of [...held.streams].reverse()) {
      try {
        controller.enqueue(encoder.encode(`${held.frame}\\n\\n`));
        return true;
      } catch {
        // A stream the shell's page closed takes nothing more; try the one before it.
      }
    }
    return false;
  };
})()"""

# `pressables()`: the page box of every link and button on the screen, through shadow
# roots, keyed by the module row it is in, its tag and its name (a count after a name met
# twice). `still()`: whether those boxes have held still for half a second. `watchHold()`:
# notes `pressedAt` at a press of `Show` and `letGoAt` when the held area lets go.
_BOXES = """(() => {
  const page = () => document.querySelector("#moxi-panel > moxi-ui-page")?.shadowRoot
    ?.querySelector("moxi-ui-modules") ?? null;
  const rowOf = (el) => {
    for (let at = el; at; at = at.parentElement ?? at.getRootNode().host) {
      if (at.dataset?.module) return at.dataset.module;
    }
    return "";
  };
  const boxes = window.pressables = () => {
    const out = {};
    const walk = (root) => {
      for (const el of root.querySelectorAll("*")) {
        if (el.matches("a, button")) {
          const box = el.getBoundingClientRect();
          const shown = box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < innerHeight
            && getComputedStyle(el).visibility !== "hidden";
          if (shown) {
            const name = el.getAttribute("aria-label") ?? el.textContent.trim().slice(0, 40);
            let key = `${rowOf(el)}|${el.tagName.toLowerCase()}|${name}`;
            for (let n = 2; key in out; n += 1) key = `${key.replace(/#\\d+$/, "")}#${n}`;
            out[key] = [box.x + scrollX, box.y + scrollY, box.width, box.height];
          }
        }
        if (el.shadowRoot) walk(el.shadowRoot);
      }
    };
    if (page()?.shadowRoot) walk(page().shadowRoot);
    return out;
  };
  let last = "", since = 0;
  window.still = () => {
    const now = JSON.stringify(boxes());
    if (now !== last) [last, since] = [now, performance.now()];
    return performance.now() - since > 500;
  };
  window.watchHold = () => {
    const root = page().shadowRoot;
    window.pressedAt = null;
    window.letGoAt = null;
    root.addEventListener("click", (event) => {
      if (event.composedPath()[0]?.dataset?.action === "show-components") window.pressedAt = performance.now();
    }, true);
    new MutationObserver(() => {
      const area = root.querySelector(".blocks");
      if (window.pressedAt !== null && window.letGoAt === null && area !== null && !area.hasAttribute("data-held")) {
        window.letGoAt = performance.now();
      }
    }).observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-held"] });
  };
})()"""

_FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"


def _box(locator) -> list[float]:
    """`locator`'s box on the page, as `pressables()` gives boxes: scrolling moves none."""
    box = locator.bounding_box()
    assert box is not None, locator
    x, y = locator.page.evaluate("() => [scrollX, scrollY]")
    return [box["x"] + x, box["y"] + y, box["width"], box["height"]]


def _moved(before: dict, after: dict) -> list:
    """Each key of `before` that `after` lacks or holds more than half a pixel away."""
    return [(key, box, after.get(key)) for key, box in before.items()
            if key not in after or max(abs(a - b) for a, b in zip(box, after[key])) > 0.5]


def _still(page) -> None:
    page.wait_for_function("() => window.still()", polling="raf")


def _open(page, width: int, path: str) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.add_init_script(_BOXES)
    page.goto(path)


@WIDTHS
def test_uis_opened_row_draws_in_one_step_when_the_servers_come_and_moves_nothing_above(
        ui_shell, ui_page, width):
    # A read starts the fixture's page server, so the servers have a row to list.
    assert ui_shell.session().get("/m/fixture/api/summary")[0] == 200
    ui_page.add_init_script(_HOLD_SERVERS)
    _open(ui_page, width, "/m/ui/modules/ui")
    row = ui_page.locator(f"{PAGE} .item[data-module=ui]")
    opened = row.locator("[data-part=opened]")
    expect(opened).to_have_attribute("data-waiting", "")
    ui_page.wait_for_function("""() => (window.heldServers.frame ?? "").includes('"fixture"')""")
    # ui's row may sit below the screen: bring it up, as a person would scroll to it.
    row.locator("moxi-ui-row").scroll_into_view_if_needed()
    _still(ui_page)
    # While the servers are held, none of the opened row's lines is drawn.
    for line in ("Servers", "Requires", "Used by"):
        expect(row.locator(f"[data-line='{line}']")).to_have_count(0)
    expect(row.locator("[data-part=foot]")).to_have_count(0)
    top = _box(opened)[1]
    before = {key: box for key, box in ui_page.evaluate("() => window.pressables()").items()
              if box[1] + box[3] <= top}
    assert any(key.startswith("ui|") for key in before), before
    assert ui_page.evaluate("() => window.releaseServers()")
    # Then all of them at once.
    expect(row.locator("[data-line=Servers]")).to_be_visible()
    expect(opened).not_to_have_attribute("data-waiting", "")
    expect(row.locator("[data-line='Used by']")).to_be_visible()
    expect(row.locator("[data-part=foot]")).to_be_visible()
    _still(ui_page)
    assert _moved(before, ui_page.evaluate("() => window.pressables()")) == []


@WIDTHS
def test_a_late_block_moves_nothing_pressable_and_the_hold_lets_go_when_it_is_in(ui_page, width):
    _open(ui_page, width, "/m/ui/modules/fixture")
    row = ui_page.locator(f"{PAGE} .item[data-module=fixture]")
    line = row.locator("[data-line=Components]")
    expect(line).to_be_visible()
    settled(ui_page)
    _still(ui_page)
    ui_page.evaluate("() => window.watchHold()")
    top = _box(line)[1]
    first = {key: box for key, box in ui_page.evaluate("() => window.pressables()").items()
             if box[1] + box[3] <= top}
    first_line = _box(line)
    held = []
    ui_page.route(BLOCK_JS, lambda route: held.append(route))
    row.locator("[data-action=show-components]").click()
    ui_page.evaluate(_FRAMES)
    area = row.locator(".blocks")
    expect(area).to_have_attribute("data-held", "")
    after_press = ui_page.evaluate("() => window.pressables()")
    wait_for(lambda: ui_page.wait_for_timeout(20) or held, WAIT_S,
             what="the fixture block's script to be asked for")
    ui_page.wait_for_function(f"() => performance.now() - window.pressedAt >= {RELEASE_MS}")
    released = ui_page.evaluate("() => performance.now()")
    held.pop(0).continue_()
    ui_page.unroute(BLOCK_JS)
    # The let-go comes once the block is in, well before the cap.
    ui_page.wait_for_function("() => window.letGoAt !== null")
    pressed, let_go = ui_page.evaluate("() => [window.pressedAt, window.letGoAt]")
    assert released <= let_go < pressed + CAP_MS, (pressed, released, let_go)
    block = area.locator("section[data-block='fixture.block']")
    expect(block.locator("moxi-fixture-block").get_by_test_id("count")).to_have_text(
        re.compile(r"^Count: \d+$"))
    expect(block).to_be_visible()
    settled(ui_page)
    _still(ui_page)
    now = ui_page.evaluate("() => window.pressables()")
    assert _moved(after_press, now) == []
    assert _moved(first, now) == []
    assert _box(line) == first_line
    # The held space is gone: the area is the block's own height.
    expect(area).not_to_have_attribute("data-held", "")
    assert _box(area)[3] < _box(block)[3] + 40


# --- an opened row's lines, and Could add ---------------------------------------------------

def _others() -> list[str]:
    """Every installed module but ui, so a shell that leaves them out holds ui and the
    fixture whatever else this environment holds."""
    return [found.name for found in modules.scan() if found.name != "ui"]


@pytest.fixture(scope="module")
def few(ui_shells, fixture_site):
    """A shell over ui and the fixture alone, ui's gateway and tunnel extras out, with
    `KEPT` kept and no doctor run of its own."""
    return ui_shells(site=[fixture_site], leave_out=[*_others(), "ui[gateway]", "ui[tunnel]"], kept=KEPT)


def _read(shell, path: str) -> dict:
    """`path`'s answer once it lists modules."""
    answer = {}

    def listed() -> bool:
        nonlocal answer
        status, answer = shell.session().get(path)
        return status == 200 and bool(answer.get("modules"))

    wait_for(listed, WAIT_S, what=f"{path} to list modules")
    return answer


def test_uis_opened_row_lists_its_servers_and_who_uses_it_and_links_its_settings(few, ui_contexts):
    # A read starts the fixture's page server, so the servers have a row to list.
    assert few.session().get("/m/fixture/api/summary")[0] == 200
    page = ui_contexts(few).pages[0]
    page.goto("/m/ui/modules/ui")
    row = page.locator(f"{PAGE} .item[data-module=ui]")
    servers = row.locator("[data-line=Servers]")
    expect(servers).to_contain_text("1 page server running")
    expect(row.locator("[data-line=Requires]")).to_have_text(re.compile(r"^\s*Requires\s*the core only\s*$"))
    expect(row.locator("[data-line='Used by']")).to_have_text(
        re.compile(r"^\s*Used by\s*fixture shows its page in it\s*$"))
    # ui has no foot line of its own page: the page is this one.
    foot = row.locator("[data-part=foot] [data-line=foot]")
    expect(foot).to_have_text(["Settings › ui"])
    expect(row.locator("[data-server]")).to_have_count(0)
    servers.locator("[data-action=show-servers]").click()
    expect(row.locator("[data-server=running]")).to_have_text(re.compile(r"^\s*running\s*fixture\s*$"))
    expect(page).to_have_url(re.compile(r"/m/ui/modules/ui/servers$"))
    foot.click()
    expect(page).to_have_url(re.compile(r"/m/ui/settings/ui$"))


def test_the_fixtures_row_and_the_cores_link_their_pages_and_settings(few, ui_contexts):
    page = ui_contexts(few).pages[0]
    page.goto("/m/ui/modules/fixture")
    row = page.locator(f"{PAGE} .item[data-module=fixture]")
    expect(row.locator("[data-line=Requires]")).to_have_text(re.compile(r"^\s*Requires\s*the core only\s*$"))
    foot = row.locator("[data-part=foot] [data-line=foot]")
    expect(foot).to_have_text(["Fixture page", "Settings › fixture"])
    # No installed module needs the fixture or uses it.
    expect(row.locator("[data-line='Used by']")).to_have_count(0)
    # The core's row: neither Requires nor Used by, and its Settings section.
    core = page.locator(f"{PAGE} .item[data-module=moxi]")
    core.locator("[data-action=open]").click()
    expect(core.locator("[data-part=foot] [data-line=foot]")).to_have_text(["Settings › moxi"])
    expect(core.locator("[data-line=Requires], [data-line='Used by']")).to_have_count(0)
    # One row is open at a time.
    expect(row.locator("[data-part=opened]")).to_have_count(0)
    row.locator("[data-action=open]").click()
    expect(core.locator("[data-part=opened]")).to_have_count(0)
    row.locator("[data-part=foot] a", has_text="Fixture page").click()
    expect(page).to_have_url(re.compile(r"/m/fixture/?$"))
    expect(page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()


def test_could_add_offers_each_absent_module_and_extra_with_its_command_to_copy(few, ui_contexts):
    absent = sorted(row["name"] for row in _read(few, "/m/ui/api/catalogue")["modules"]
                    if row["state"] == "absent")
    assert "tunnel" in absent, absent
    ui = next(mod for mod in _read(few, "/m/ui/api/modules")["modules"] if mod["name"] == "ui")
    tunnel_sentence = next(extra["sentence"] for extra in ui["optional"] if extra["extra"] == "tunnel")
    context = ui_contexts(few)
    ready_copying(context)
    page = context.pages[0]
    page.goto("/m/ui/modules")
    add = page.locator(f"{PAGE} [data-group=add]")
    many = "module" if len(absent) == 1 else "modules"
    expect(add.locator("[data-line=add]")).to_contain_text(f"{len(absent)} more {many}, and 1 extra for ui")
    expect(add.locator("[data-add]")).to_have_count(0)
    add.locator("[data-action=show-add]").click()
    expect(page).to_have_url(re.compile(r"/m/ui/modules/add$"))
    # Modules by name, then the extras; ui's tunnel extra is on tunnel's own row, once.
    expect(add.locator("[data-add]")).to_have_count(len(absent) + 1)
    assert [row.get_attribute("data-add") for row in add.locator("[data-add]").all()] == [*absent, "ui[gateway]"]
    tunnel = add.locator("[data-add=tunnel]")
    expect(tunnel).to_contain_text(f"With ui: {tunnel_sentence}")
    expect(tunnel.locator("code")).to_have_text("moxi install tunnel")
    gateway = add.locator("[data-add='ui[gateway]']")
    expect(gateway).to_contain_text("gateway, an extra for ui")
    expect(gateway.locator("code")).to_have_text("moxi install ui --with gateway")
    gateway.locator("[data-action=copy]").click()
    expect(gateway.locator("[data-action=copy]")).to_have_text("Copied")
    assert copied(page) == "moxi install ui --with gateway"
    # Nothing here installs: its buttons fold it and copy.
    assert set(add.locator("button").all_text_contents()) <= {"Hide", "Copy", "Copied"}
