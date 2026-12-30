"""The start-cost component, through the launcher bundle served on Home."""

from __future__ import annotations

import asyncio
import re

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

TEXTS = "**/m/launcher/api/start-texts"
COUNT = "**/m/launcher/api/start-count"
COMPONENT = "moxi-launcher-start-cost"
LAUNCH = {"launch": {"values": {"identity": "planner"}}, "own_folder": True}
HELD_TIMEOUT_S = 30


def _name(key, label, fixed=None):
    return {"name": key, "label": label, "fixed": fixed}


NAMES = [
    _name("memory", "Memory"),
    _name("notes", "Notes"),
    _name("launcher", "Launcher", "always there"),
]


def _texts(**values):
    return {"state": "up", "why": None, "detail": None, "names": NAMES, "off": [], **values}


def _row(key, label, tokens, **values):
    return {
        **_name(key, label), "key": key, "kind": "text", "tokens": tokens,
        "is_off": False, "is_locked": False, "about": "", **values,
    }


def _count(total_tokens=830, **values):
    return {
        "state": "up", "why": None, "detail": None, "count": "first-count",
        "harness_name": "Claude Code", "is_home": False, "reached": True,
        "total_tokens": total_tokens, "at_least": False, "used_tokens": 640, "room_tokens": 2380,
        "rows": [
            _row("notes", "Notes", 42),
            _row("memory", "Memory", 65, about="grows to about 250"),
            _row("launcher", "Launcher", 100, fixed="always there"),
            _row("comms/tools", "Comms' tools", 25, kind="tools", fixed="no switch here"),
        ],
        "unlisted": ["Directories", "Fleet"],
        "own": {
            "is_known": True, "total_tokens": 4100, "at_least": False,
            "every_project_tokens": 3800, "this_folder_tokens": 300,
            "reasons": ["some/very-long-" + "path" * 40 + ": once you allow it"],
        },
        "estimate": "Estimated from the text itself.",
        "not_counted": "Not counted: Claude Code's own prompt.",
        **values,
    }


def _mount(page):
    page.goto("/m/ui/")
    page.wait_for_function("() => Boolean(customElements.get('moxi-launcher-start-cost'))")
    page.evaluate("""launch => {
        const box = document.createElement("div");
        box.style.cssText = "width: 100%; max-width: 860px; margin: auto";
        const cost = document.createElement("moxi-launcher-start-cost");
        cost.launch = launch;
        cost.addEventListener("moxi-start-text-off", event => {
          (window.switchLists ??= []).push(event.detail.off);
        });
        document.body.prepend(box);
        box.append(cost);
      }""", LAUNCH)
    return page.get_by_role("group", name="At its start")


def _opened(ui_contexts, *, names=None, answer=None):
    page = ui_contexts().pages[0]
    page.route(TEXTS, lambda route: route.fulfill(json=names if names is not None else _texts()))
    if answer is not None:
        page.route(COUNT, lambda route: route.fulfill(json=answer))
    return page


class _Held:
    """The requests a page sent to one URL that wait for their answer.

    Playwright shows a request to `expect_request` before it hands the request's route to
    the handler, so a seen request may not be held yet. Both reads here wait until the
    handler has stored a route: the handler sets the event the wait sleeps on, and the
    wait runs on Playwright's own loop, which is what lets the handler run meanwhile.
    """

    def __init__(self, page, url):
        self._page = page
        self._url = url
        self._routes = []
        self._stored = asyncio.Event()
        page.route(url, self._store)

    def _store(self, route):
        self._routes.append(route)
        self._stored.set()

    def routes(self):
        """Every held route, oldest first, once at least one is held."""
        async def stored():
            try:
                await asyncio.wait_for(self._stored.wait(), HELD_TIMEOUT_S)
            except TimeoutError:
                raise AssertionError(f"no request to {self._url} was held in {HELD_TIMEOUT_S} s") from None

        self._page._sync(stored())  # noqa: SLF001 -- the sync API has no public wait on Python's own event
        return list(self._routes)

    def take(self):
        """The oldest held route, once it is held; it is held no longer."""
        route = self.routes()[0]
        self._routes.remove(route)
        if not self._routes:
            self._stored.clear()
        return route


def test_start_cost_shows_counting_while_the_first_names_read_is_out(ui_contexts):
    page = ui_contexts().pages[0]
    held = _Held(page, TEXTS)
    with page.expect_request(TEXTS):
        part = _mount(page)
    expect(part.get_by_role("status")).to_have_text("counting", timeout=5000)
    expect(part.get_by_role("switch")).to_have_count(0)
    held.take().fulfill(json=_texts())


def test_start_cost_keeps_figures_and_defaults_when_it_connects_again(ui_contexts):
    page = _opened(ui_contexts, names=_texts(off=["notes"]), answer=_count(rows=[
        _row("notes", "Notes", None, is_off=True),
        _row("memory", "Memory", 65),
        _row("launcher", "Launcher", 100, fixed="always there"),
        _row("comms/tools", "Comms' tools", 25, kind="tools", fixed="no switch here"),
    ]))
    part = _mount(page)
    status = part.get_by_role("status")
    expect(status).to_have_text("About 830 tokens from Moxi")
    element = page.locator(COMPONENT)
    element.evaluate("""cost => {
        const status = cost.shadowRoot.querySelector('[role=status]');
        window.totals = [];
        new MutationObserver(() => window.totals.push(status.textContent.trim()))
          .observe(status, { childList: true, subtree: true, characterData: true });
      }""")
    names, counts = _Held(page, TEXTS), _Held(page, COUNT)
    reconnect = """cost => {
        const parent = cost.parentElement;
        cost.remove();
        parent.append(cost);
      }"""
    with page.expect_request(TEXTS):
        element.evaluate(reconnect)
    expect(status).to_have_text("About 830 tokens from Moxi", timeout=5000)
    expect(status).to_have_css("opacity", "0.6")
    notes = part.get_by_role("switch", name="Notes")
    expect(notes).not_to_be_checked()
    figure = part.locator("[data-row=memory] .figure")
    expect(figure).to_have_text("about 65 tokens")
    expect(figure).to_have_css("opacity", "0.6")
    notes.click()
    expect(notes).to_be_checked()
    assert page.evaluate("window.switchLists") == [[]]

    with page.expect_request(COUNT) as asked:
        names.take().fulfill(json=_texts(off=["notes"], names=[_name("fleet", "Fleet"), NAMES[1], NAMES[0]]))
    assert asked.value.post_data_json == {**LAUNCH, "off": []}
    expect(status).to_have_text("About 830 tokens from Moxi")
    expect(figure).to_have_text("about 65 tokens")
    expect(figure).to_have_css("opacity", "0.6")
    expect(notes).to_be_checked()
    expect(part.locator(".row .name")).to_have_text(["Memory", "Notes", "Comms' tools", "Fleet"])
    expect(part.locator("[data-row=fleet] .figure")).to_have_text("counting")
    counts.take().fulfill(json=_count(174, rows=[
        _row("fleet", "Fleet", 40),
        _row("notes", "Notes", 42),
        _row("memory", "Memory", 67),
        _row("comms/tools", "Comms' tools", 25, kind="tools", fixed="no switch here"),
    ]))
    expect(status).to_have_text("About 174 tokens from Moxi")
    expect(figure).to_have_text("about 67 tokens")
    expect(figure).to_have_css("opacity", "1")
    expect(part.locator(".row .name")).to_have_text(["Memory", "Notes", "Comms' tools", "Fleet"])
    assert page.evaluate("window.totals") == ["About 174 tokens from Moxi"]

    with page.expect_request(TEXTS):
        element.evaluate(reconnect)
    names.take().fulfill(json=_texts(state="error", why="failed"))
    expect(part.get_by_text("Moxi couldn't read what is added at its start. The agent takes your defaults.")).to_be_visible()
    expect(part.get_by_role("button", name="Try again")).to_be_visible()
    expect(part.get_by_role("status")).to_be_hidden()
    expect(part.locator(".row")).to_have_count(0)
    expect(part.get_by_text("Your own instruction files:", exact=False)).to_have_count(0)


def test_start_cost_keeps_the_switch_and_announces_only_the_last_of_three_presses(ui_contexts):
    page = _opened(ui_contexts)
    held = _Held(page, COUNT)
    with page.expect_request(COUNT):
        part = _mount(page)
    status = part.get_by_role("status")
    expect(status).to_have_text("counting")
    assert len(held.routes()) == 1
    held.take().fulfill(json=_count())
    expect(status).to_have_text("About 830 tokens from Moxi")
    memory = part.get_by_role("switch", name="Memory")
    expect(memory).to_have_accessible_description("about 65 tokens grows to about 250")
    expect(part.get_by_role("meter")).to_have_count(0)
    page.locator(COMPONENT).evaluate("""cost => {
        const status = cost.shadowRoot.querySelector('[role=status]');
        window.totals = [];
        new MutationObserver(() => window.totals.push(status.textContent.trim()))
          .observe(status, { childList: true, subtree: true, characterData: true });
      }""")

    memory.focus()
    with page.expect_request(COUNT):
        page.keyboard.press("Space")
    expect(memory).not_to_be_checked()
    expect(memory).to_be_focused()
    figure = part.locator("[data-row=memory] .figure")
    expect(figure).to_have_text("about 65 tokens", timeout=5000)
    expect(figure).to_have_css("opacity", "0.6", timeout=5000)
    expect(status).to_have_text("About 830 tokens from Moxi")
    page.keyboard.press("Enter")
    expect(memory).to_be_checked()
    page.keyboard.press("Space")
    expect(memory).not_to_be_checked()
    assert page.evaluate("window.switchLists") == [["memory"], None, ["memory"]]
    [route] = held.routes()
    assert route.request.post_data_json == {**LAUNCH, "off": ["memory"], "count": "first-count"}

    with page.expect_request(COUNT):
        held.take().fulfill(json=_count(800))
    expect(status).to_have_text("About 830 tokens from Moxi")
    assert len(held.routes()) == 1
    held.take().fulfill(json=_count(765, rows=[
        _row("notes", "Notes", 42),
        _row("memory", "Memory", None, is_off=True, about="it won't read your memory"),
    ]))
    expect(status).to_have_text("About 765 tokens from Moxi")
    expect(memory).to_be_focused()
    expect(memory).to_have_accessible_description("off it won't read your memory")
    assert page.evaluate("window.totals") == ["About 765 tokens from Moxi"]


def test_start_cost_moves_focus_to_the_next_switch_when_the_focused_row_goes(ui_contexts):
    page = _opened(ui_contexts)
    held = _Held(page, COUNT)
    with page.expect_request(COUNT):
        part = _mount(page)
    memory = part.get_by_role("switch", name="Memory")
    expect(memory).to_be_visible()
    memory.focus()
    held.take().fulfill(json=_count(rows=[_row("notes", "Notes", 42), _row("fleet", "Fleet", 50)]))
    expect(memory).to_have_count(0)
    expect(part.get_by_role("switch", name="Notes")).to_be_focused()
    assert part.get_by_role("switch").evaluate_all("rows => rows.map(row => row.getAttribute('label'))") == [
        "Notes", "Fleet",
    ]


def test_start_cost_retries_both_reads_and_exposes_refusal_words(ui_contexts):
    page = ui_contexts().pages[0]
    names = iter([_texts(state="error", why="failed"), _texts()])
    counts = iter([_count(state="error", why="refused", detail="That project is gone."), _count()])
    page.route(TEXTS, lambda route: route.fulfill(json=next(names)))
    page.route(COUNT, lambda route: route.fulfill(json=next(counts)))
    part = _mount(page)
    retry = part.get_by_role("button", name="Try again")
    expect(part.get_by_text("Moxi couldn't read what is added at its start. The agent takes your defaults.")).to_be_visible()
    expect(part.get_by_role("switch")).to_have_count(0)
    retry.click()
    expect(part.get_by_text("Moxi couldn't count this. The switches still work.")).to_be_visible()
    expect(part.get_by_text("That project is gone.")).to_be_visible()
    expect(part.get_by_role("switch", name="Memory")).to_be_enabled()
    expect(part.get_by_role("status")).not_to_be_visible()
    retry.click()
    expect(part.get_by_role("status")).to_have_text("About 830 tokens from Moxi")


@pytest.mark.parametrize("was_off", [True, False], ids=["off-to-on", "on-to-off"])
def test_failed_start_count_hides_the_note_for_the_previous_switch_position(ui_contexts, was_off):
    page = _opened(ui_contexts, names=_texts(off=[] if was_off else ["memory"]))
    note = "it won't read your memory" if was_off else "grows to about 250"
    extra_note = "it won't read extra memory" if was_off else "more memory text"
    counts = iter([
        _count(rows=[_row("memory", "Memory", 65 if was_off else None, is_off=not was_off)]),
        _count(765, rows=[
            _row("memory", "Memory", None if was_off else 65, is_off=was_off, about=note),
            _row("memory/text/launch", "Memory", None if was_off else 15,
                 name="memory", is_off=was_off, about=extra_note, fixed="with the switch above"),
            _row("notes", "Notes", 42, about="it reads your notes"),
            _row("launcher", "Launcher", 100, fixed="always there"),
        ]),
        _count(state="error", why="failed"),
    ])
    page.route(COUNT, lambda route: route.fulfill(json=next(counts)))
    part = _mount(page)
    status = part.get_by_role("status")
    memory = part.get_by_role("switch", name="Memory")
    expect(status).to_have_text("About 830 tokens from Moxi")
    memory.click()
    expect(status).to_have_text("About 765 tokens from Moxi")
    expect(memory).to_have_accessible_description(f"{'off' if was_off else 'about 65 tokens'} {note}")
    expect(part.get_by_text(f"{extra_note}; with the switch above", exact=True)).to_be_visible()

    memory.click()
    expect(part.get_by_text("Moxi couldn't count this. The switches still work.")).to_be_visible()
    expect(memory).to_have_attribute("aria-checked", "true" if was_off else "false")
    expect(part.get_by_text(note, exact=True)).to_have_count(0, timeout=5000)
    expect(memory).to_have_accessible_description("")
    expect(part.get_by_role("switch", name="Notes")).to_have_accessible_description("it reads your notes")
    expect(part.get_by_text("with the switch above", exact=True)).to_be_visible()
    expect(part.get_by_text("always there", exact=True)).to_be_visible()


@pytest.mark.parametrize(("why", "message"), [
    ("no-turns", "Nothing is counted here: turns isn't installed, and it does the counting."),
    ("old-turns", "Update moxi-turns"),
])
def test_start_cost_has_no_switches_without_supported_turns(ui_contexts, why, message):
    page = _opened(ui_contexts, names=_texts(state="error", why=why, names=[]))
    part = _mount(page)
    expect(part.get_by_text(message)).to_be_visible()
    expect(part.get_by_role("switch")).to_have_count(0)
    expect(part.get_by_role("button", name="Try again")).to_have_count(0)


def test_start_cost_keeps_other_rows_when_start_text_does_not_reach(ui_contexts):
    page = _opened(ui_contexts, answer=_count(
        reached=False, is_home=True, at_least=True,
        rows=[_row("notes", "Notes", None, is_locked=True),
              _row("memory", "Memory", None, about="the cache was unavailable"),
              _row("comms/tools", "Comms' tools", 25, kind="tools", fixed="no switch here")],
    ))
    part = _mount(page)
    expect(part.get_by_text("Start text doesn't reach this launch")).to_be_visible()
    expect(part.get_by_text("It has no set place, so this is counted in your home folder.")).to_be_visible()
    expect(part.get_by_role("switch", name="Notes")).to_be_disabled()
    expect(part.get_by_role("switch", name="Memory")).to_have_accessible_description(
        "not known yet the cache was unavailable")
    expect(part.get_by_text("about 25", exact=False)).to_be_visible()
    expect(part.get_by_role("link", name="Change it in Settings")).to_have_count(0)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_start_cost_layout_wraps_and_uses_both_narrow_breakpoints(ui_contexts, scheme):
    page = _opened(ui_contexts, names=_texts(off=["notes"]), answer=_count(rows=[
        _row("memory", "Memory" + "long" * 30, 65, about="grows to about 250"),
        _row("notes", "Notes", None, is_off=True, about="it won't read your notes"),
    ]))
    part = _mount(page)
    page.emulate_media(color_scheme=scheme)
    expect(part.get_by_role("status")).to_have_text("About 830 tokens from Moxi")
    expect(part.get_by_text("Your own instruction files: about 4,100, not in Moxi's total")).to_be_visible()
    expect(part.get_by_text("for every project about 3,800, for this folder about 300")).to_be_visible()
    expect(part.get_by_role("link", name="Change it in Settings")).to_have_attribute("href", "/m/ui/settings/turns")
    memory = part.get_by_role("switch", name=re.compile("^Memory"))
    meter = part.locator("moxi-ui-meter")
    for width, container_px, narrow in [(1440, 860, False), (720, 860, True), (390, 860, True), (1440, 510, True)]:
        page.set_viewport_size({"width": width, "height": 900})
        page.locator(COMPONENT).evaluate("(cost, width) => cost.parentElement.style.maxWidth = width + 'px'", container_px)
        if narrow:
            expect(meter).to_be_hidden()
            expect(part.get_by_text("Start text: 640 of", exact=False)).to_be_visible()
            expect(part.get_by_text("there is room for", exact=False)).to_be_hidden()
        else:
            expect(meter).to_be_visible()
            expect(part.get_by_text("there is room for", exact=False)).to_be_visible()
        name = part.get_by_text(re.compile("^Memorylong"))
        name_box = name.bounding_box()
        switch_box = memory.bounding_box()
        assert (switch_box["x"] > name_box["x"]) == narrow
        assert part.evaluate("""group => [group, ...group.querySelectorAll(".row, .name, .note, .own-detail")]
                                .every(el => el.scrollWidth <= el.clientWidth + 1)""")
