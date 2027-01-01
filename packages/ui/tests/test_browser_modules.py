"""The Modules page in a browser.

The header names the page and counts what is installed, failing and warning; Installed is
one table found by its role, a row opened by its chevron alone, a plain mark before each
state, and a stacked card at a phone's width with every fact of its row; no text is cut
at any width.

Health says what is broken, worst first, with each fix to copy and the module's name opening
its row; Installed lists each module with its version and verdict. A small install shows the
core and ui and no row about a part that isn't installed.

What a late fact or a late block may move: ui's opened row draws its lines in one step once
`ui.servers`' first value is in, so nothing drawn above it moves when the servers come. A
`Show`'s blocks (the fixture's two: its banner, drawn taller than a screen once the read
the test holds answers, and its count) are placed out of sight in an area held at least a
screen tall and shown together once they are in, or at the 3 s cap, so nothing a person
could press moves under a late block.

An opened row says what serves it, what it requires and what uses it, and links its page
and its Settings section; Could add offers what isn't installed, each with the command to
copy, and nothing that installs.

The test shell serves `ui` and the `fixture` module (tests/conftest.py)."""

from __future__ import annotations

import re
from datetime import UTC

import pytest
from moxi import modules
from moxi_dev.testing import wait_for
from moxi_ui.testing import WAIT_S
from moxi_ui.testing.browser import copied, ready_copying, settled
from moxi_ui.testing.days import Days
from playwright.sync_api import expect

import fixture_kit

pytestmark = [pytest.mark.browser, pytest.mark.timeout(60, method="thread")]

#: The page's element, under the shell's panel.
PAGE = "#moxi-panel moxi-ui-modules"
#: The read the fixture's banner block draws from, which a test holds to make it late.
BANNER_DATA = re.compile(r"/m/fixture/api/summary(\?.*)?$")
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
# `releaseServers()` passes it on; counts the reads still out (`reads`, every fetch but the
# push stream's, till its answer comes); and, once `holdOthers()` is called, holds back
# every other event too, so no block redraws on news of its own while the test watches
# what the servers list moves.
_HOLD_SERVERS = """(() => {
  const held = window.heldServers = { on: true, frame: null, streams: [], reads: 0,
                                      others: false, kept: [] };
  const encoder = new TextEncoder();
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const push = url.includes("/m/ui/api/push");
    if (!push) held.reads += 1;
    let answer;
    try {
      answer = await fetched(input, init);
    } finally {
      if (!push) held.reads -= 1;
    }
    if (!push || answer.body === null) return answer;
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
            else if (held.others) held.kept.push(frame);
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
  window.holdOthers = () => { held.others = true; };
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


def _chevron(row):
    """The chevron a Installed row draws: the row's one control for opening it."""
    return row.locator(".chev button")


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
    row.scroll_into_view_if_needed()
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


def _hold_banner(page) -> list:
    """Hold every read of the summary the fixture's banner block draws from; the held
    routes are in the list returned, oldest first."""
    held: list = []
    page.route(BANNER_DATA, lambda route: held.append(route))
    return held


def _let_go(page, held: list) -> None:
    """Pass the held reads on, then stop holding."""
    for route in held:
        route.continue_()
    page.unroute(BANNER_DATA)


def _release(page, held: list) -> float:
    """Let the held reads go `RELEASE_MS` after `pressedAt`; the time they went."""
    wait_for(lambda: page.wait_for_timeout(20) or held, WAIT_S, what="the banner's read to be asked for")
    page.wait_for_function(f"() => performance.now() - window.pressedAt >= {RELEASE_MS}")
    released = page.evaluate("() => performance.now()")
    _let_go(page, held)
    return released


def _both_shown(area) -> None:
    banner = area.locator("section[data-block='fixture.banner']")
    block = area.locator("section[data-block='fixture.block']")
    expect(banner.locator("moxi-fixture-banner").get_by_test_id("banner")).to_have_text(re.compile(r"^Banner: \d+$"))
    expect(block.locator("moxi-fixture-block").get_by_test_id("count")).to_have_text(re.compile(r"^Count: \d+$"))
    expect(banner).to_be_visible()
    expect(block).to_be_visible()


def _next_row_sits_under_the_blocks(row) -> None:
    """The held space is gone: the row after `row` sits under its last block at the
    row spacing."""
    expect(row.locator(".blocks")).not_to_have_attribute("data-held", "")
    last = _box(row.locator(".blocks section[data-block]").last)
    under = _box(row.locator("xpath=following-sibling::*[1]"))
    assert 0 <= under[1] - (last[1] + last[3]) < 40, (last, under)


def _hold_and_let_go(page, row, before: dict, line_box: list, after_press: dict, held: list) -> None:
    """Release the held read, then check the let-go and that nothing pressable moved."""
    released = _release(page, held)
    # The let-go comes once both blocks are in, well before the cap.
    page.wait_for_function("() => window.letGoAt !== null")
    pressed, let_go = page.evaluate("() => [window.pressedAt, window.letGoAt]")
    assert released <= let_go < pressed + CAP_MS, (pressed, released, let_go)
    area = row.locator(".blocks")
    _both_shown(area)
    settled(page)
    _still(page)
    now = page.evaluate("() => window.pressables()")
    assert _moved(after_press, now) == []
    assert _moved(before, now) == []
    assert _box(row.locator("[data-line=Components]")) == line_box
    _next_row_sits_under_the_blocks(row)


@WIDTHS
def test_late_blocks_move_nothing_pressable_and_the_hold_lets_go_when_both_are_in(ui_page, width):
    _open(ui_page, width, "/m/ui/modules/fixture")
    row = ui_page.locator(f"{PAGE} .item[data-module=fixture]")
    line = row.locator("[data-line=Components]")
    expect(line).to_be_visible()
    settled(ui_page)
    # The fixture's row may sit below the screen: bring it up, as a person would scroll to it.
    line.scroll_into_view_if_needed()
    _still(ui_page)
    ui_page.evaluate("() => window.watchHold()")
    top = _box(line)[1]
    before = {key: box for key, box in ui_page.evaluate("() => window.pressables()").items()
              if box[1] + box[3] <= top}
    line_box = _box(line)
    held = _hold_banner(ui_page)
    row.locator("[data-action=show-components]").click()
    ui_page.evaluate(_FRAMES)
    expect(row.locator(".blocks")).to_have_attribute("data-held", "")
    after_press = ui_page.evaluate("() => window.pressables()")
    _hold_and_let_go(ui_page, row, before, line_box, after_press, held)


@WIDTHS
def test_on_first_load_at_components_late_blocks_move_nothing_pressable(ui_page, width):
    held = _hold_banner(ui_page)
    _open(ui_page, width, "/m/ui/modules/fixture/components")
    row = ui_page.locator(f"{PAGE} .item[data-module=fixture]")
    line = row.locator("[data-line=Components]")
    expect(line).to_be_visible()
    expect(row.locator(".blocks")).to_have_attribute("data-held", "")
    line.scroll_into_view_if_needed()
    # The opened row is drawn with its blocks held: the first note is taken now, and the
    # hold's time counts from it.
    ui_page.evaluate("() => { window.watchHold(); window.pressedAt = performance.now(); }")
    first = ui_page.evaluate("() => window.pressables()")
    line_box = _box(line)
    _hold_and_let_go(ui_page, row, first, line_box, first, held)
    expect(ui_page).to_have_url(re.compile(r"/m/ui/modules/fixture/components$"))


def test_at_the_cap_the_hold_lets_go_with_a_block_still_reading_shown_as_it_stands(ui_page):
    _open(ui_page, 1280, "/m/ui/modules/fixture")
    row = ui_page.locator(f"{PAGE} .item[data-module=fixture]")
    expect(row.locator("[data-line=Components]")).to_be_visible()
    settled(ui_page)
    ui_page.evaluate("() => window.watchHold()")
    held = _hold_banner(ui_page)
    row.locator("[data-action=show-components]").click()
    ui_page.wait_for_function("() => window.letGoAt !== null", timeout=CAP_MS + 5000)
    pressed, let_go = ui_page.evaluate("() => [window.pressedAt, window.letGoAt]")
    assert pressed + CAP_MS <= let_go < pressed + CAP_MS + 1000, (pressed, let_go)
    area = row.locator(".blocks")
    banner = area.locator("section[data-block='fixture.banner']")
    expect(banner.locator("moxi-fixture-banner").get_by_test_id("banner")).to_have_text("Banner: …")
    expect(banner).to_be_visible()
    expect(area.locator("section[data-block='fixture.block'] moxi-fixture-block").get_by_test_id("count")).to_be_visible()
    expect(area.locator("[data-line=reading]")).to_have_count(0)
    # The read let go after the cap draws the block as its data says; past the cap the
    # page holds nothing still.
    _let_go(ui_page, held)
    expect(banner.locator("moxi-fixture-banner").get_by_test_id("banner")).to_have_text(re.compile(r"^Banner: \d+$"))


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
    _chevron(core).click()
    expect(core.locator("[data-part=foot] [data-line=foot]")).to_have_text(["Settings › moxi"])
    expect(core.locator("[data-line=Requires], [data-line='Used by']")).to_have_count(0)
    # One row is open at a time.
    expect(row.locator("[data-part=opened]")).to_have_count(0)
    _chevron(row).click()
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


# --- what is broken, what is installed, and the small install -------------------------------

#: A kept run with something wrong in each module: the fixture fails, ui and the core warn.
BROKEN = {"rows": [
    {"module": "fixture", "name": "count", "state": "fail", "detail": "The count can't be read",
     "fix": "moxi fixture count --reset"},
    {"module": "ui", "name": "shell", "state": "warn", "detail": "The shell answered late"},
    {"module": "ui", "name": "push", "state": "ok", "detail": "The push stream answers"},
    {"module": "moxi", "name": "terminal record", "state": "warn", "detail": "No terminal record is kept"},
]}


@pytest.fixture(scope="module")
def broken(ui_shells, fixture_site):
    """A shell over ui and the fixture alone with `BROKEN` kept."""
    return ui_shells(site=[fixture_site], leave_out=_others(), kept=BROKEN)


def test_health_says_what_is_broken_worst_first_with_each_fix_and_its_module(broken, ui_contexts):
    context = ui_contexts(broken)
    ready_copying(context)
    page = context.pages[0]
    page.goto("/m/ui/modules")
    health = page.locator(f"{PAGE} [data-group=health]")
    expect(health.locator("[data-line=health] > span").first).to_have_text("1 check failing, 2 warnings")
    expect(page.locator(f"{PAGE} .moxi-header [data-line=checked]")).to_have_text(re.compile(r"^checked "))
    checks = health.locator("[data-check]")
    expect(checks).to_have_count(3)
    assert checks.first.get_attribute("data-check") == "fixture.count"
    assert {one.get_attribute("data-check") for one in checks.all()[1:]} == {"ui.shell", "moxi.terminal record"}
    failing = checks.first
    expect(failing).to_contain_text("The count can't be read")
    expect(failing.locator("code")).to_have_text("moxi fixture count --reset")
    failing.locator("[data-action=copy]").click()
    assert copied(page) == "moxi fixture count --reset"
    # A warning with no fix has nothing to copy; the core's is the core's.
    expect(health.locator("[data-check='ui.shell'] [data-action=copy]")).to_have_count(0)
    expect(health.locator("[data-check='moxi.terminal record']")).to_contain_text("the core")
    # Every other check passes, and the module's name opens its row in place.
    failing.locator("a[data-line=module]").click()
    expect(page).to_have_url(re.compile(r"/m/ui/modules/fixture$"))
    row = page.locator(f"{PAGE} .item[data-module=fixture]")
    expect(row.locator("[data-part=opened]")).to_be_visible()
    expect(row.locator("[data-line=Checks]")).to_contain_text("The count can't be read")


def test_installed_lists_each_module_with_its_version_and_verdict(broken, ui_contexts):
    listing = _read(broken, "/m/ui/api/modules")
    versions = {mod["name"]: mod["version"] for mod in listing["modules"]}
    versions["moxi"] = listing["core"]["version"]
    page = ui_contexts(broken).pages[0]
    page.goto("/m/ui/modules")
    installed = page.locator(f"{PAGE} [data-group=installed]")
    items = installed.locator(".item[data-module]")
    expect(items).to_have_count(3)
    # The failing one first, then by verdict and name.
    assert [item.get_attribute("data-module") for item in items.all()] == ["fixture", "moxi", "ui"]
    for name, version in versions.items():
        expect(installed.locator(f".item[data-module={name}] [data-line=version]")).to_have_text(version)
    fixture, core, ui = (installed.locator(f".item[data-module={name}] [data-line=verdict]")
                         for name in ("fixture", "moxi", "ui"))
    expect(fixture).to_have_text("1 check failing")
    expect(fixture).to_have_class(re.compile(r"\bfailing\b"))
    expect(ui).to_have_text("1 warning")
    expect(ui).to_have_class(re.compile(r"\bmoxi-need\b"))
    expect(core).to_have_text("1 warning")


#: The small install's kept run: ui's rows of parts that aren't installed carry `needs`
#: (its links to tunnel and its three gateway rows); one `off` row carries none.
SMALL = {"rows": [
    {"module": "ui", "name": "shell", "state": "ok", "detail": "The shell answers"},
    {"module": "ui", "name": "daemon shell", "state": "off", "detail": "no supervisor runs the shell"},
    {"module": "ui", "name": "extension moxi.tunnel.providers gateway", "state": "off",
     "detail": "an optional link to tunnel, which is not installed", "fix": "moxi install ui --with tunnel",
     "needs": "tunnel"},
    {"module": "ui", "name": "gateway", "state": "off",
     "detail": "gateway.enabled is off and there is no ui/gateway tunnel entry", "needs": "ui[gateway]"},
    {"module": "ui", "name": "gateway login", "state": "off", "detail": "the gateway is off", "needs": "ui[gateway]"},
    {"module": "ui", "name": "gateway audit", "state": "off", "detail": "the gateway is off and has no audit log",
     "needs": "ui[gateway]"},
    {"module": "moxi", "name": "config", "state": "ok", "detail": "The config reads"},
]}


def test_the_small_install_is_the_core_and_ui_with_no_row_of_a_part_not_installed(ui_shells, ui_contexts):
    shell = ui_shells(leave_out=[*_others(), "ui[gateway]"], kept=SMALL)
    page = ui_contexts(shell).pages[0]
    page.goto("/m/ui/modules/ui/checks")
    view = page.locator(PAGE)
    expect(view.locator(".item[data-module]")).to_have_count(2)
    assert [item.get_attribute("data-module") for item in view.locator(".item[data-module]").all()] == ["moxi", "ui"]
    expect(view.locator("[data-group=health] [data-line=health] > span").first).to_have_text("All checks pass")
    ui = view.locator(".item[data-module=ui]")
    # The unmarked `off` row is in Not in use; no marked row is anywhere on the page.
    expect(ui.locator("[data-line='Not in use']")).to_contain_text("daemon shell")
    expect(ui.locator("[data-line=verdict]")).to_have_text("1 check passes")
    expect(ui.locator("[data-line=Servers]")).to_have_count(0)
    expect(ui.locator("[data-line='Used by']")).to_have_text(
        re.compile(r"^\s*Used by\s*no installed module shows a page in it yet\s*$"))
    expect(view.locator("[data-group=add]")).to_be_visible()
    text = view.inner_text()
    for row in SMALL["rows"]:
        if row.get("needs"):
            assert row["name"] not in text.replace("gateway, an extra for ui", ""), row["name"]
            assert row["detail"] not in text, row["detail"]


# --- the doctor at a press, servers, a module with no page, addresses -------------------------

#: How long a test waits for a real doctor run.
DOCTOR_MS = 60_000


def test_check_again_runs_the_doctor_and_health_shows_what_it_found(ui_shells, ui_contexts, fixture_site):
    shell = ui_shells(site=[fixture_site], leave_out=_others(), checks=True,
                      kept={"rows": [{"module": "fixture", "name": "check", "state": "ok", "detail": "passes"}]})
    fixture_kit.fail_check(shell)
    page = ui_contexts(shell).pages[0]
    page.goto("/m/ui/modules")
    health = page.locator(f"{PAGE} [data-group=health]")
    expect(health.locator("[data-line=health] > span").first).to_have_text("All checks pass")
    page.locator(f"{PAGE} .moxi-header [data-action=check-again]").click()
    expect(health.locator("[data-check='fixture.check']")).to_contain_text(fixture_kit.CHECK_DETAIL,
                                                                           timeout=DOCTOR_MS)
    expect(health.locator("[data-line=health] .heavy")).to_have_text(re.compile(r"^\d+ checks? failing$"))
    expect(page.locator(f"{PAGE} .item[data-module=fixture] [data-line=verdict]")).to_have_text(
        re.compile(r"failing"))


def test_check_fixture_shows_its_own_run_in_its_row_alone_and_keeps_the_verdict(ui_shells, ui_contexts, fixture_site):
    shell = ui_shells(site=[fixture_site], leave_out=_others(),
                      kept={"rows": [{"module": "fixture", "name": "check", "state": "ok", "detail": "passes"}]})
    fixture_kit.fail_check(shell)
    page = ui_contexts(shell).pages[0]
    page.goto("/m/ui/modules/fixture")
    row = page.locator(f"{PAGE} .item[data-module=fixture]")
    checks = row.locator("[data-line=Checks]")
    expect(checks).to_contain_text("passes")
    expect(page.locator(f"{PAGE} .item[data-module=moxi] [data-action=check-one]")).to_have_count(0)
    checks.locator("[data-action=check-one]").click()
    expect(checks.locator("[data-line=own]")).to_have_text("Checked on its own", timeout=DOCTOR_MS)
    expect(checks).to_contain_text(fixture_kit.CHECK_DETAIL)
    # The verdict and Health read the kept run still.
    expect(row.locator("[data-line=verdict]")).to_have_text("1 check passes")
    expect(page.locator(f"{PAGE} [data-group=health] [data-line=health] > span").first).to_have_text(
        "All checks pass")
    # Closed and opened again, the row reads the kept run.
    _chevron(row).click()
    _chevron(row).click()
    expect(checks.locator("[data-line=own]")).to_have_count(0)
    expect(checks).not_to_contain_text(fixture_kit.CHECK_DETAIL)


def test_a_page_server_that_wont_start_is_a_problem_and_ui_lists_the_servers(ui_shells, ui_contexts, fixture_site):
    why = "the last 3 starts failed: the page server exited 1 at start"
    shell = ui_shells(site=[fixture_site], leave_out=_others(), kept={"rows": [
        {"module": "ui", "name": "page:fixture", "state": "fail", "detail": why},
        {"module": "ui", "name": "shell", "state": "ok", "detail": "The shell answers"}]})
    assert shell.session().get("/m/fixture/api/summary")[0] == 200
    page = ui_contexts(shell).pages[0]
    page.goto("/m/ui/modules")
    problem = page.locator(f"{PAGE} [data-group=health] [data-check='ui.page:fixture']")
    expect(problem).to_contain_text(why)
    problem.locator("a[data-line=module]").click()
    ui = page.locator(f"{PAGE} .item[data-module=ui]")
    expect(ui.locator("[data-line=verdict]")).to_have_text("1 check failing")
    expect(ui.locator("[data-line=Servers]")).to_contain_text("1 page server running")
    # With a failing check, Requires is left to the check that says what is missing.
    expect(ui.locator("[data-line=Requires]")).to_have_count(0)


def test_a_module_with_no_page_says_so_and_links_its_settings(ui_shell, ui_page):
    listing = _read(ui_shell, "/m/ui/api/modules")
    without = [mod for mod in listing["modules"] if not mod["page"] and mod["state"] == "present"]
    if not without:
        pytest.skip("every module installed here has a page")
    # One whose work shows on no other module's page, so its foot says no more than that.
    plain = [mod for mod in without if not mod.get("shown_on")]
    if not plain:
        pytest.skip("each module here with no page names one its work shows on")
    mod = plain[0]
    ui_page.goto(f"/m/ui/modules/{mod['name']}")
    row = ui_page.locator(f"{PAGE} .item[data-module='{mod['name']}']")
    expect(row.locator("[data-line=summary]")).to_have_text(mod.get("short_summary") or mod["summary"])
    foot = ["No page of its own."] + ([f"Settings › {mod['name']}"] if mod["has_settings"] else [])
    expect(row.locator("[data-part=foot] [data-line=foot]")).to_have_text(foot)


def test_each_address_opens_what_it_names(few, ui_contexts):
    page = ui_contexts(few).pages[0]
    view = page.locator(PAGE)
    page.goto("/m/ui/modules/nothing-here")
    expect(view.locator("[data-line=tail]")).to_have_text(["nothing-here isn't installed here."])
    expect(view.locator("[data-part=opened]")).to_have_count(0)
    page.goto("/m/ui/modules/add")
    expect(view.locator("[data-group=add] [data-add]").first).to_be_visible()
    page.goto("/m/ui/modules/fixture/checks")
    expect(view.locator(".item[data-module=fixture] [data-line=Checks]")).to_be_visible()
    page.goto("/m/ui/modules/fixture/components")
    expect(view.locator(".item[data-module=fixture] .blocks section[data-block]")).to_have_count(2)
    # Closing the row writes the page's own address back.
    _chevron(view.locator(".item[data-module=fixture]")).click()
    expect(page).to_have_url(re.compile(r"/m/ui/modules$"))


# --- widths, themes, and times --------------------------------------------------------------

# Every colour the page's own elements are drawn in (not the blocks it places, which are
# their modules'), the plain colours (text, background, border) and the marks' state
# colours, as the browser computes them; and the page's headings, by level.
_COLOURS = """() => {
  const root = document.querySelector("#moxi-panel > moxi-ui-page").shadowRoot.querySelector("moxi-ui-modules");
  const probe = document.createElement("span");
  root.shadowRoot.append(probe);
  const token = (name) => { probe.style.color = `var(--moxi-${name})`; return getComputedStyle(probe).color; };
  const plain = ["text", "text-dim", "text-faint", "bg", "bg-sunken", "bg-raised", "border", "border-strong"]
    .map(token).concat(["rgba(0, 0, 0, 0)"]);
  const states = ["state-done", "state-yours", "state-failed"].map(token);
  const accent = token("accent");
  probe.remove();
  const used = new Set();
  const headings = [];
  const walk = (at) => {
    for (const el of at.querySelectorAll("*")) {
      if (el.closest(".placed")) continue;
      if (/^H[1-6]$/.test(el.tagName)) headings.push(el.tagName);
      else if (el.getAttribute("role") === "heading") headings.push("role");
      const style = getComputedStyle(el);
      for (const key of ["color", "backgroundColor", "borderTopColor", "borderBottomColor"]) used.add(style[key]);
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(root.shadowRoot);
  return { plain, states, accent, used: [...used], headings };
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
@WIDTHS
def test_the_page_fits_each_width_with_its_title_and_sections_and_no_accent(
        broken, ui_contexts, ui_width_check, width, scheme):
    page = ui_contexts(broken, color_scheme=scheme).pages[0]
    page.set_viewport_size({"width": width, "height": 800})
    page.goto("/m/ui/modules/fixture")
    expect(page.locator(f"{PAGE} .item[data-module=fixture] [data-line=Checks]")).to_be_visible()
    settled(page)
    ui_width_check(page, width=width)
    found = page.evaluate(_COLOURS)
    # The title is the page's one level-1 heading, first; each section has its own.
    assert found["headings"][0] == "H1" and found["headings"].count("H1") == 1, found
    assert found["headings"][1:3] == ["H2", "H2"] and set(found["headings"][1:]) == {"H2"}, found
    # Near-monochrome: the marks carry the state colours (the failed one alone the failed
    # colour), and nothing takes the accent.
    assert set(found["used"]) <= set(found["plain"]) | set(found["states"]), found
    assert found["accent"] not in found["used"], found


# Each shown label of the opened row's lines, with the lines each of its words is drawn on and
# whether the label ends before its line's value begins.
_LABELS = """() => {
  const root = document.querySelector("#moxi-panel > moxi-ui-page").shadowRoot.querySelector("moxi-ui-modules");
  return [...root.shadowRoot.querySelectorAll(".det .r > .k")].filter((label) => label.getClientRects().length > 0)
    .map((label) => {
    const text = label.firstChild;
    const words = [];
    for (const word of text.data.matchAll(/\\S+/g)) {
      const range = document.createRange();
      range.setStart(text, word.index);
      range.setEnd(text, word.index + word[0].length);
      words.push([word[0], range.getClientRects().length]);
    }
    const value = label.nextElementSibling.getBoundingClientRect();
    return { label: text.data, words, fits: label.getBoundingClientRect().right <= value.left };
  });
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
@WIDTHS
def test_each_label_of_an_opened_row_keeps_its_words_whole_beside_its_line(
        broken, ui_contexts, width, scheme):
    page = ui_contexts(broken, color_scheme=scheme).pages[0]
    page.set_viewport_size({"width": width, "height": 800})
    page.goto("/m/ui/modules/fixture")
    expect(page.locator(f"{PAGE} .item[data-module=fixture] [data-line=Components]")).to_be_visible()
    settled(page)
    labels = page.evaluate(_LABELS)
    assert "Components" in [found["label"] for found in labels], labels
    for found in labels:
        assert all(lines == 1 for _, lines in found["words"]), found
        assert found["fits"], found


def test_checked_today_reads_its_exact_time_in_the_settings_zone_and_clock(
        ui_browser, ui_shells, ui_times, fixture_site):
    days = Days(zone=ui_times.zone)
    at = days.now.replace(second=0, microsecond=0)
    shell = ui_shells(site=[fixture_site], leave_out=_others(), kept={
        "at": at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows": [{"module": "fixture", "name": "check", "state": "ok", "detail": "passes"}]})
    page = ui_times.context(shell).pages[0]
    page.goto("/m/ui/modules")
    view = page.locator(PAGE)
    clock = (f"{at.hour % 12 or 12}:{at.minute:02d} {'AM' if at.hour < 12 else 'PM'}"
             if ui_times.clock == "12-hour" else f"{at.hour:02d}:{at.minute:02d}")
    expect(view.locator("[data-line=checked]")).to_have_text(f"checked {clock}")
    ui_times.check(view)


def test_a_run_kept_on_another_day_reads_as_the_formatter_gives_it(
        ui_browser, ui_shells, ui_times, ui_days, fixture_site):
    at = ui_days.noon(3).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    shell = ui_shells(site=[fixture_site], leave_out=_others(), kept={
        "at": at, "rows": [{"module": "fixture", "name": "check", "state": "ok", "detail": "passes"}]})
    page = ui_times.context(shell).pages[0]
    page.goto("/m/ui/modules")
    view = page.locator(PAGE)
    near = page.evaluate("(at) => import('/m/ui/client.js').then((client) => client.times.near(at))", at)
    expect(view.locator("[data-line=checked]")).to_have_text(f"checked {near}")
    ui_times.check(view)


# --- the kit's frame: header, table, marks, notices, the card ---------------------------------

def test_the_header_names_the_page_and_counts_what_is_installed_failing_and_warning(broken, ui_contexts):
    page = ui_contexts(broken).pages[0]
    page.goto("/m/ui/modules")
    view = page.locator(PAGE)
    expect(view.get_by_role("heading", level=1)).to_have_text("Modules")
    summary = view.locator(".moxi-header [data-line=summary]")
    expect(summary).to_have_text("3 installed · 1 failing · 2 warnings")
    expect(summary.locator("b")).to_have_text(["3", "1", "2"])
    acts = view.locator(".moxi-header-acts")
    expect(acts.locator("[data-line=checked]")).to_have_text(re.compile(r"^checked "))
    expect(acts.locator("button[data-action=check-again]")).to_have_class(re.compile(r"\bmoxi-small\b"))


def test_installed_found_by_role_is_one_table_with_its_column_headers(broken, ui_contexts):
    page = ui_contexts(broken).pages[0]
    page.goto("/m/ui/modules")
    view = page.locator(PAGE)
    tables = view.get_by_role("table")
    expect(tables).to_have_count(1)
    table = view.get_by_role("table", name="Installed")
    expect(table.get_by_role("columnheader")).to_have_text(["Module", "What it is", "State", "Version", "Open"])
    rows = table.locator("moxi-ui-row")
    expect(rows).to_have_count(3)
    # One cell per column, an empty one still there, and one control per row: the chevron.
    for row in rows.all():
        expect(row.locator("[slot=cell][role=cell]")).to_have_count(4)
        expect(row.get_by_role("button")).to_have_count(1)
    expect(view.locator("[data-action=open]")).to_have_count(0)
    # Installed is one box: Health's line and Could add have a box each beside it.
    expect(view.locator("[data-group=installed] .moxi-box")).to_have_count(1)


def test_a_press_on_the_chevron_opens_the_row_in_place_and_the_address_follows(broken, ui_contexts):
    page = ui_contexts(broken).pages[0]
    page.goto("/m/ui/modules")
    row = page.locator(f"{PAGE} .item[data-module=fixture]")
    chevron = _chevron(row)
    expect(chevron).to_have_accessible_name("Open fixture")
    expect(chevron).to_have_attribute("aria-expanded", "false")
    top = _box(row)[1]
    chevron.click()
    expect(row.locator("[data-part=opened]")).to_be_visible()
    expect(chevron).to_have_attribute("aria-expanded", "true")
    expect(chevron).to_have_accessible_name("Close fixture")
    expect(page).to_have_url(re.compile(r"/m/ui/modules/fixture$"))
    assert _box(row)[1] == top
    # The core's chevron names it as the page writes it; a click on a row's line opens it.
    core = page.locator(f"{PAGE} .item[data-module=moxi]")
    expect(_chevron(core)).to_have_accessible_name("Open the core")
    core.locator("[data-line=name]").click()
    expect(page).to_have_url(re.compile(r"/m/ui/modules/moxi$"))
    expect(row.locator("[data-part=opened]")).to_have_count(0)
    _chevron(core).click()
    expect(page).to_have_url(re.compile(r"/m/ui/modules$"))


# Each Installed row's mark, and whether it stands before the row's state words.
_MARKS = """(view) => [...view.shadowRoot.querySelectorAll("moxi-ui-row.item")].map((row) => {
  const state = row.querySelector(".c-state .moxi-state");
  const mark = state?.querySelector("moxi-ui-mark");
  const words = state?.querySelector("[data-line=verdict]");
  return { module: row.dataset.module, state: mark?.getAttribute("state") ?? null,
           plain: mark?.hasAttribute("plain") ?? false,
           before: mark && words ? mark.getBoundingClientRect().right <= words.getBoundingClientRect().left : false,
           weight: words ? getComputedStyle(words).fontWeight : null };
})"""


def test_a_plain_mark_stands_before_each_state_word(broken, ui_contexts):
    page = ui_contexts(broken).pages[0]
    page.goto("/m/ui/modules")
    view = page.locator(PAGE)
    expect(view.locator("[data-line=verdict]")).to_have_count(3)
    marks = {found["module"]: found for found in view.evaluate(_MARKS)}
    assert {name: found["state"] for name, found in marks.items()} == {
        "fixture": "failed", "moxi": "yours", "ui": "yours"}, marks
    assert all(found["plain"] and found["before"] for found in marks.values()), marks
    # A warning's words, which need the person, are at 600; so are a failure's.
    assert {found["weight"] for found in marks.values()} == {"600"}, marks
    # Health's line carries the failed mark before its words.
    health = view.locator("[data-group=health] [data-line=health]")
    expect(health.locator("moxi-ui-mark[plain]")).to_have_attribute("state", "failed")


def test_a_failing_check_is_a_failure_notice_and_a_warning_a_waiting_one(broken, ui_contexts):
    page = ui_contexts(broken).pages[0]
    page.goto("/m/ui/modules")
    health = page.locator(f"{PAGE} [data-group=health]")
    failing = health.locator(".notice[data-check='fixture.count']")
    expect(failing).to_have_attribute("data-kind", "failure")
    expect(failing.locator("moxi-ui-icon[name=problem]")).to_have_count(1)
    expect(failing.locator(".sum")).to_have_text("The count can't be read")
    expect(failing.locator(".more").first).to_have_text(re.compile(r"fixture\s*·\s*count\s*·\s*failing"))
    expect(failing.locator(".cmd code")).to_have_text("moxi fixture count --reset")
    expect(failing.locator(".cmd [data-action=copy]")).to_have_text("Copy")
    warning = health.locator(".notice[data-check='ui.shell']")
    expect(warning).to_have_attribute("data-kind", "waiting")
    expect(warning.locator("moxi-ui-mark[plain]")).to_have_attribute("state", "yours")
    expect(warning).to_contain_text("warning")
    # Eight pixels apart, worst first.
    boxes = [_box(one) for one in health.locator(".notice").all()]
    assert all(b[1] - (a[1] + a[3]) == pytest.approx(8, abs=0.5) for a, b in zip(boxes, boxes[1:])), boxes


def test_at_390_px_a_row_is_a_stacked_card_with_every_fact_of_its_row(broken, ui_contexts, ui_width_check):
    listing = _read(broken, "/m/ui/api/modules")
    fixture = next(mod for mod in listing["modules"] if mod["name"] == "fixture")
    page = ui_contexts(broken).pages[0]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/m/ui/modules")
    row = page.locator(f"{PAGE} .item[data-module=fixture]")
    cells = {name: _box(row.locator(f"[data-line={name}]"))
             for name in ("name", "summary", "verdict", "version")}
    # One fact under another, each at the card's left, and the chevron beside the name.
    tops = [cells[name][1] for name in ("name", "summary", "verdict", "version")]
    assert tops == sorted(tops) and len(set(tops)) == 4, cells
    assert len({round(cells[name][0]) for name in ("name", "summary")}) == 1, cells
    expect(row.locator("[data-line=summary]")).to_have_text(fixture["summary"])
    expect(row.locator("[data-line=version]")).to_have_text(fixture["version"])
    expect(row.locator("[data-line=verdict]")).to_have_text("1 check failing")
    label = row.locator(".c-ver").evaluate("(cell) => getComputedStyle(cell, '::before').content")
    assert label == '"Version"', label
    chevron = _box(_chevron(row))
    assert abs(chevron[1] - cells["name"][1]) < 20, (chevron, cells["name"])
    ui_width_check(page, width=390)


# The Modules page's render test: a failing check, two warnings, a long fix, and a row open.
LONG = {"rows": [
    *BROKEN["rows"],
    {"module": "fixture", "name": "a check with a long name that runs on and on past its column",
     "state": "warn", "detail": "The fixture's very long detail line, which " + "goes on and on " * 8 + "to its end",
     "fix": "moxi fixture repair --with-a-very-long-option-name=/a/path/that/does/not/break/anywhere/at/all/x"},
]}


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_modules_page_cuts_off_no_text_at_any_width(ui_shells, ui_contexts, ui_render, fixture_site):
    shell = ui_shells(site=[fixture_site], leave_out=_others(), kept=LONG)
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.goto("/m/ui/modules/fixture")
    expect(page.locator(f"{PAGE} .item[data-module=fixture] [data-line=Checks]")).to_be_visible()
    settled(page)
    ui_render(page, module="ui", route="modules/fixture", fixed_text=True)


# --- a problem in words, a module with no page, and what an install brings ------------------

#: A kept run whose problems say what is wrong in a sentence: the fixture's failing one
#: with its fix in words and a command, its warning with words alone, ui's with a sentence
#: and a fix given whole, and the core's from a module that gives neither.
WORDS = {"rows": [
    {"module": "fixture", "name": "count", "state": "fail", "detail": "count.db: no such table: counts",
     "problem": "The fixture's counts can't be read.", "fix_words": "Rebuild the count table:",
     "fix_command": "moxi fixture count --reset",
     "fix": "Rebuild the count table: moxi fixture count --reset"},
    {"module": "fixture", "name": "banner", "state": "warn", "detail": "banner.txt is empty",
     "problem": "The fixture's banner has nothing to show.",
     "fix_words": "Write a line into the banner's file.", "fix": "Write a line into the banner's file."},
    {"module": "ui", "name": "shell", "state": "warn", "detail": "The shell answered late",
     "problem": "The shell is slow to answer.", "fix": "moxi ui restart"},
    {"module": "moxi", "name": "terminal record", "state": "warn", "detail": "No terminal record is kept",
     "fix": "moxi config set terminal.record on"},
]}
COUNT, BANNER, SHELL, RECORD = WORDS["rows"]


@pytest.fixture(scope="module")
def plain_site(tmp_path_factory):
    """A site directory holding `plain`, a module with no page whose work shows on the
    fixture's."""
    return fixture_kit.install_plain(tmp_path_factory.mktemp("plain-site"))


@pytest.fixture(scope="module")
def worded(ui_shells, fixture_site, plain_site):
    """A shell over ui, the fixture and `plain` alone with `WORDS` kept."""
    return ui_shells(site=[fixture_site, plain_site], leave_out=_others(), kept=WORDS)


def _joined(names: list[str]) -> str:
    """`names` as the page joins them: "a", "a and b", "a, b and c"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def test_a_problem_leads_with_its_sentence_and_copy_takes_its_command_alone(worded, ui_contexts):
    context = ui_contexts(worded)
    ready_copying(context)
    page = context.pages[0]
    page.goto("/m/ui/modules")
    health = page.locator(f"{PAGE} [data-group=health]")
    expect(health.locator("[data-check]")).to_have_count(4)
    # The sentence leads, and the detail moves to the dim line after the module and name.
    count = health.locator("[data-check='fixture.count']")
    expect(count.locator(".sum")).to_have_text(COUNT["problem"])
    expect(count.locator("[data-line=detail]")).to_have_text(COUNT["detail"])
    expect(count.locator(".more").first).to_contain_text("fixture")
    expect(count.locator("[data-line=fix-words]")).to_have_text(COUNT["fix_words"])
    expect(count.locator("code")).to_have_text(COUNT["fix_command"])
    count.locator("[data-action=copy]").click()
    expect(count.locator("[data-action=copy]")).to_have_text("Copied")
    assert copied(page) == COUNT["fix_command"]
    # The words before a command are dim; words alone are in the text colour, with no Copy.
    banner = health.locator("[data-check='fixture.banner']")
    expect(banner.locator(".sum")).to_have_text(BANNER["problem"])
    expect(banner.locator("[data-line=fix-words]")).to_have_text(BANNER["fix_words"])
    expect(banner.locator("code, [data-action=copy]")).to_have_count(0)
    color = "(el) => getComputedStyle(el).color"
    dim = count.locator(".more").first.evaluate(color)
    assert count.locator("[data-line=fix-words]").evaluate(color) == dim
    assert banner.locator("[data-line=fix-words]").evaluate(color) != dim
    # A fix given whole is drawn as it is, to copy.
    shell = health.locator("[data-check='ui.shell']")
    expect(shell.locator(".sum")).to_have_text(SHELL["problem"])
    expect(shell.locator("[data-line=fix-words]")).to_have_count(0)
    expect(shell.locator("code")).to_have_text(SHELL["fix"])
    shell.locator("[data-action=copy]").click()
    assert copied(page) == SHELL["fix"]
    # A row that gives no sentence reads as before: its detail leads, its fix to copy.
    record = health.locator("[data-check='moxi.terminal record']")
    expect(record.locator(".sum")).to_have_text(RECORD["detail"])
    expect(record.locator("[data-line=detail], [data-line=fix-words]")).to_have_count(0)
    expect(record.locator("code")).to_have_text(RECORD["fix"])
    # The opened row draws its checks the same way.
    count.locator("a[data-line=module]").click()
    checks = page.locator(f"{PAGE} .item[data-module=fixture] [data-line=Checks]")
    mine = checks.locator("[data-check='fixture.count']")
    expect(mine.locator(".l").first).to_contain_text(COUNT["problem"])
    expect(mine.locator("[data-line=detail]")).to_have_text(COUNT["detail"])
    expect(mine.locator("code")).to_have_text(COUNT["fix_command"])
    expect(checks.locator("[data-check='fixture.banner'] [data-line=fix-words]")).to_have_text(BANNER["fix_words"])
    expect(checks.locator("[data-check='fixture.banner'] [data-action=copy]")).to_have_count(0)


def test_a_module_with_no_page_says_where_its_work_shows_and_shows_its_short_line(worded, ui_contexts):
    page = ui_contexts(worded).pages[0]
    page.goto("/m/ui/modules/plain")
    row = page.locator(f"{PAGE} .item[data-module=plain]")
    expect(row.locator("[data-line=summary]")).to_have_text("a module with no page")
    # The table shows the short line, so the opened row says the whole summary.
    expect(row.locator("[data-line='What it is']")).to_be_visible()
    expect(row.locator("[data-line='What it is']")).to_contain_text("A module the UI's tests install, with no page of its own")
    expect(row.locator("[data-part=foot] [data-line=foot]")).to_have_text(["No page of its own: its counts show on Fixture"])
    # The fixture gives no short line: its summary stands in the table and not again.
    fixture = page.locator(f"{PAGE} .item[data-module=fixture]")
    expect(fixture.locator("[data-line=summary]")).to_have_text("A page module the UI's tests install")
    _chevron(fixture).click()
    expect(fixture.locator("[data-line='What it is']")).to_be_hidden()


def test_a_small_install_says_what_each_install_brings_and_keeps_its_old_rows(ui_shells, ui_contexts):
    shell = ui_shells(leave_out=[*_others(), "ui[gateway]"], kept=SMALL)
    brings = {row["name"]: row["brings"] for row in _read(shell, "/m/ui/api/catalogue")["modules"]
              if row["state"] == "absent"}
    if not any(brings.values()):
        pytest.skip("no module left out here requires another left out")
    page = ui_contexts(shell).pages[0]
    page.goto("/m/ui/modules/add")
    add = page.locator(f"{PAGE} [data-group=add]")
    for name, more in brings.items():
        line = add.locator(f"[data-add='{name}'] [data-line=brings]")
        if more:
            expect(line).to_have_text(f"also installs {_joined(sorted(more))}")
        else:
            expect(line).to_have_count(0)
    # ui's short line stands in the table; the run kept from before reads as it did.
    view = page.locator(PAGE)
    expect(view.locator(".item[data-module=ui] [data-line=summary]")).to_have_text("these pages, in your browser")
    expect(view.locator("[data-group=health] [data-line=health] > span").first).to_have_text("All checks pass")


# The page's words in a render test: each kind of problem, a module with no page opened,
# and Could add with what each install brings.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_problems_words_a_module_with_no_page_and_could_add_cut_off_no_text(
        ui_shells, ui_contexts, ui_render, fixture_site, plain_site):
    shell = ui_shells(site=[fixture_site, plain_site], leave_out=_others(), kept=WORDS)
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.goto("/m/ui/modules/plain")
    expect(page.locator(f"{PAGE} .item[data-module=plain] [data-part=foot]")).to_be_visible()
    settled(page)
    ui_render(page, module="ui", route="modules/plain", fixed_text=True)
    page.goto("/m/ui/modules/add")
    expect(page.locator(f"{PAGE} [data-group=add] [data-add]").first).to_be_visible()
    settled(page)
    ui_render(page, module="ui", route="modules/add", fixed_text=True)
