"""The edges of the Usage page's own surfaces in a browser, in all four colour sets and at
1280 px and 390 px, through a real shell with its sessions indexed.

Each surface with an edge is read from its computed style inside the page's shadow root:
the width, a solid style, and a colour equal to a probe in the same root painted with the
listed theme token. Non-surfaces (lines inside one row, menu and popover choices, popover
layout, charts and small marks) read no edge. Every table draws a line under its header row
and under each body row but the last, and Overview's, Windows', Sessions' and Projects'
tables, and Prices', a session's and Compare's, are drawn in the kit's table look, with no
old table or button left; Token kinds' rows are divided the same way; the Prices tab's
unpriced line is a notice in its own box; a session's and Compare's parts are boxed
sections; and every section divider, notice band, range menu, box, input, select, button, chip and status line
keeps its edge. The sessions table's sticky header and the bill's sticky Model column are
read again after the rows scroll down and the bill sideways, from a 1 px screenshot clip of
the line."""

from __future__ import annotations

import math
import re
import struct
import sys
import zlib
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tab_shells import (DEAREST, HAIKU, READINGS, SECOND, SESSIONS, SONNET, build_index, has_cache, open_tab,
                        put_clock, run, seed_readings, seed_shell, session_id, view_of)

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The four colour sets, as the theme and mode that show each.
SETS = [
    ("plain", "light", "plain-day"),
    ("plain", "dark", "plain-night"),
    ("midnight-neon", "light", "calm-workbench"),
    ("midnight-neon", "dark", "midnight-neon"),
]
WIDTHS = [1280, 390]
SIDES = ("top", "right", "bottom", "left")
#: Thirty cheap sessions over the last few weeks, so the sessions table scrolls in its box.
BULK = [{"session": session_id(200 + n), "folder": "proj-b", "model": SONNET, "requests": 1, "output": 10,
         "hours_ago": 72 + 12 * n, "today": False, "title": None, "agents": []} for n in range(30)]
#: A Codex thread of today in a third project, so the sessions table draws its Codex badge,
#: and the projects and rates tables each hold at least three rows.
CODEX = "0190d000-0000-7000-8000-00000000c0de"
PROJECTS = ("proj-a", "proj-b", "proj-c")

#: Writes the Codex thread under the Codex root of the environment it runs in, in argv[1],
#: dear enough to sit in the top rows of the sessions table at rest.
CODEX_SEED = """
import sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
r = T.CodexRollout(Path(sessions.root("codex")), thread_id=sys.argv[2], cwd=sys.argv[1],
                   start=T.today_at(600, oldest_s=600, now=now))
r.turn("gpt-5.1-codex")
r.user("Tidy the build.")
r.request(T.token_usage(input_tokens=50000, cached=10000, output=5000), limits=False)
r.assistant("Done.")
r.turn_end()
r.write()
"""

#: Every side's computed edge of `el`, its fill, and the named tokens probed in its own root.
READ_EDGES = """(el, tokens) => {
  const cs = getComputedStyle(el);
  const root = el.getRootNode();
  const host = root instanceof ShadowRoot ? root : document.body;
  const probe = (name) => {
    const node = document.createElement("span");
    node.style.color = `var(--moxi-${name})`;
    host.append(node);
    const colour = getComputedStyle(node).color;
    node.remove();
    return colour;
  };
  const sides = {};
  for (const side of ["top", "right", "bottom", "left"]) {
    sides[side] = { width: cs.getPropertyValue(`border-${side}-width`),
                    style: cs.getPropertyValue(`border-${side}-style`),
                    color: cs.getPropertyValue(`border-${side}-color`) };
  }
  const resolved = {};
  for (const name of tokens) resolved[name] = probe(name);
  return { sides, tokens: resolved, background: cs.backgroundColor };
}"""

#: A table's cells, row by row: each cell's bottom edge and whether any other side has one,
#: whether the row is its section's last, and the border token probed in the table's root.
READ_TABLE = """(table) => {
  const root = table.getRootNode();
  const paint = (token) => {
    const node = document.createElement("span");
    node.style.color = `var(${token})`;
    root.append(node);
    const colour = getComputedStyle(node).color;
    node.remove();
    return colour;
  };
  const tokens = Object.fromEntries(["--moxi-border", "--moxi-border-strong", "--moxi-text", "--moxi-text-dim"]
    .map((token) => [token.slice(7), paint(token)]));
  const rowsOf = (section) => section === null ? [] : [...section.rows].filter((row) => row.cells.length > 0)
    .map((row) => ({
      last: row === row.parentElement.lastElementChild,
      cells: [...row.cells].map((cell) => {
        const cs = getComputedStyle(cell);
        return { bottom: [cs.borderBottomWidth, cs.borderBottomStyle, cs.borderBottomColor], color: cs.color,
                 classes: [...cell.classList], align: cs.textAlign, col: cell.dataset.col ?? null,
                 others: ["top", "left", "right"].filter((side) =>
                   cs.getPropertyValue(`border-${side}-style`) !== "none"
                   && cs.getPropertyValue(`border-${side}-width`) !== "0px") };
      }),
    }));
  return { border: tokens["border"], tokens, classes: [...table.classList], head: rowsOf(table.tHead),
           body: rowsOf(table.tBodies[0] ?? null) };
}"""

SET_THEME = """([theme, mode]) => {
  document.documentElement.dataset.theme = mode;
  document.documentElement.dataset.themeName = theme;
}"""

FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    sessions = [{**SESSIONS[0], "agents": [HAIKU] * 10 + [SONNET]}, *SESSIONS[1:], *BULK]
    started = seed_shell(ui_shells, sessions, projects=PROJECTS, **ui_shell_options)
    run(started, sys.executable, "-c", CODEX_SEED, str(Path(started.env["HOME"]) / "work" / "proj-c"), CODEX)
    build_index(started)
    if has_cache():
        put_clock(started, DEAREST, cold=False)
        put_clock(started, SECOND, cold=True)
    return started


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]


def views():
    """Each colour set at each width, as `(theme, mode, name, width)`."""
    return [(theme, mode, name, width) for width in WIDTHS for theme, mode, name in SETS]


def show(page, theme: str, mode: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate(SET_THEME, [theme, mode])
    page.evaluate(FRAMES)


def rgb(colour: str) -> tuple[int, int, int]:
    inner = colour[colour.index("(") + 1:colour.rindex(")")]
    red, green, blue = (round(float(part)) for part in inner.split(",")[:3])
    return (red, green, blue)


def assert_edges(locator, expected: dict[str, tuple[str, str]], *, label: str) -> dict:
    """Each side of `locator` against `expected`, a side to `(width, token)` drawn solid; a
    side left out has no edge."""
    info = locator.evaluate(READ_EDGES, sorted({token for _width, token in expected.values()}))
    for side in SIDES:
        got = info["sides"][side]
        if side not in expected:
            assert got["width"] == "0px" or got["style"] == "none", f"{label} {side}: want no edge, got {got}"
            continue
        width, token = expected[side]
        assert (got["width"], got["style"]) == (width, "solid"), f"{label} {side}: want {width} solid, got {got}"
        assert got["color"] == info["tokens"][token], f"{label} {side}: got {got['color']}, want {token}"
    return info


def all_round(token: str, width: str = "1px") -> dict[str, tuple[str, str]]:
    return {side: (width, token) for side in SIDES}


def assert_table(table, *, label: str, rows: int = 1, ends: bool = True) -> dict:
    """A line under every header cell, in `border-strong` for a table in the kit's look
    (`table.moxi-table`) and in `border` for one of the page's own, a line in `border` under
    each body row's cells but the last row's, and no other edge on any cell. `rows` is the
    fewest body rows the table must show; with `ends`, its last body row drawn must be its
    last, so the read covers it. Returns the read."""
    read = table.evaluate(READ_TABLE)
    line = ["1px", "solid", read["border"]]
    head_token = "border-strong" if "moxi-table" in read["classes"] else "border"
    head_line = ["1px", "solid", read["tokens"][head_token]]
    assert read["head"], f"{label}: no header row"
    for cell in read["head"][-1]["cells"]:
        assert cell["bottom"] == head_line, f"{label} header: {cell['bottom']}, want {head_line}"
    body = read["body"]
    assert len(body) >= rows, f"{label}: {len(body)} body rows, want at least {rows}"
    assert not ends or body[-1]["last"], f"{label}: the last body row is not drawn"
    for at, row in enumerate(body):
        for cell in row["cells"]:
            assert not cell["others"], f"{label} row {at}: edges on {cell['others']}"
            if row["last"]:
                assert cell["bottom"][1] == "none" or cell["bottom"][0] == "0px", \
                    f"{label} last row {at}: want no line, got {cell['bottom']}"
            else:
                assert cell["bottom"] == line, f"{label} row {at}: {cell['bottom']}, want {line}"
    return read


def assert_kit_table(table, *, label: str, rows: int = 1, ends: bool = True, sorted_by: str | None = None) -> None:
    """`assert_table` on a table drawn in the kit's look: `moxi-table` in place of the
    page's own `tbl`, numbers right-aligned by `moxi-num` in place of `n`, the header dim
    but the one in the text colour whose `data-col` is `sorted_by`, and the first column's
    words in the text colour and the others' dim."""
    read = assert_table(table, label=label, rows=rows, ends=ends)
    assert "moxi-table" in read["classes"] and "tbl" not in read["classes"], f"{label}: classes {read['classes']}"
    tokens = read["tokens"]
    for cell in read["head"][-1]["cells"]:
        want = tokens["text"] if sorted_by is not None and cell["col"] == sorted_by else tokens["text-dim"]
        assert cell["color"] == want, f"{label} header {cell['col']}: {cell['color']}, want {want}"
    for at, row in enumerate(read["body"]):
        for k, cell in enumerate(row["cells"]):
            assert "n" not in cell["classes"], f"{label} row {at} cell {k}: classes {cell['classes']}"
            if "moxi-num" in cell["classes"]:
                assert cell["align"] == "right", f"{label} row {at} cell {k}: aligned {cell['align']}"
            want = tokens["text"] if k == 0 else tokens["text-dim"]
            assert cell["color"] == want, f"{label} row {at} cell {k}: {cell['color']}, want {want}"
    assert any("moxi-num" in cell["classes"] for cell in read["body"][0]["cells"]), f"{label}: no number cell"


def assert_tables(view, *, label: str) -> int:
    """`assert_table` on every table of the page's own in `view` and every one in the kit's
    look; how many there were."""
    expect(view.locator("table.tbl, .btn")).to_have_count(0)
    tables = view.locator("table.moxi-table")
    count = tables.count()
    for at in range(count):
        assert_table(tables.nth(at), label=f"{label} table {at}")
    return count


def first_row(png: bytes) -> list[tuple[int, int, int]]:
    """The first row of pixels of an 8-bit RGB or RGBA PNG."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    at, data = 8, bytearray()
    width = depth = kind = 0
    while at < len(png):
        length, name = struct.unpack(">I4s", png[at:at + 8])
        chunk = png[at + 8:at + 8 + length]
        at += 12 + length
        if name == b"IHDR":
            width, _height, depth, kind = struct.unpack(">IIBB", chunk[:10])
        elif name == b"IDAT":
            data.extend(chunk)
    assert depth == 8 and kind in (2, 6), (depth, kind)
    step = 3 if kind == 2 else 4
    raw = zlib.decompress(bytes(data))
    filt, row = raw[0], bytearray(raw[1:1 + width * step])
    # The row above the first is zeros: Up adds nothing, Average adds half the left byte
    # and Paeth the left byte, as Sub does.
    for i in range(step, len(row)):
        if filt in (1, 4):
            row[i] = (row[i] + row[i - step]) & 0xFF
        elif filt == 3:
            row[i] = (row[i] + (row[i - step] >> 1)) & 0xFF
    assert filt in (0, 1, 2, 3, 4), filt
    return [(row[i], row[i + 1], row[i + 2]) for i in range(0, len(row), step)]


def line_under(page, cell, token: str, *, label: str) -> None:
    """The 1 px line at the bottom of `cell` on screen, across its middle, reads `token`.
    A cell laid out on a half pixel draws its line on the pixel row below its last whole
    one, so the two rows that can hold it are read and one must be the line throughout."""
    # In the middle of the screen, so that both rows read stand inside it.
    cell.evaluate("(el) => el.scrollIntoView({block: 'center', inline: 'nearest'})")
    page.evaluate("() => window.scrollTo(0, Math.round(window.scrollY))")
    page.evaluate(FRAMES)
    box = cell.bounding_box()
    assert box is not None, label
    want = rgb(cell.evaluate(READ_EDGES, [token])["tokens"][token])
    top = math.floor(box["y"] + box["height"] - 1)
    x = round(box["x"] + box["width"] / 4)
    width = max(4, round(box["width"] / 2))
    rows = {y: first_row(page.screenshot(clip={"x": x, "y": y, "width": width, "height": 1})) for y in (top, top + 1)}
    assert any(all(pixel == want for pixel in pixels) for pixels in rows.values()), \
        f"{label}: want a row of {want}, got {({y: sorted(set(pixels)) for y, pixels in rows.items()})} under {box}"


def scroll_to(page, box, *, top: int = 0, left: int = 0) -> None:
    box.evaluate("(el, [top, left]) => { el.scrollTop = top; el.scrollLeft = left; }", [top, left])
    page.evaluate(FRAMES)


def test_overview_tables_kinds_rows_and_groups(page):
    panel = open_tab(page, "kinds")
    view = view_of(panel)
    kinds = view.locator("section[data-group=kinds] [data-part=rows] > .tr2")
    expect(kinds.first).to_be_visible()
    expect(panel.locator("[data-part=band]")).to_be_visible()
    expect(panel.locator("[data-part=status]")).to_be_visible()
    expect(view.locator("[data-part=cost-figure]")).to_be_visible()
    expect(view.locator("[data-group=looks] [data-act=price-it]").first).to_be_visible()
    expect(view.locator("[data-group=chart] svg.ch").first).to_be_visible()
    expect(view.locator("[data-group=calendar] svg.cal").first).to_be_visible()
    view.locator("[data-part=head] [data-part=how]").click()
    opened = view.locator("[data-part=head] [data-part=opened]")
    expect(opened.locator(".r").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"{name}@{width}"
        assert_edges(panel.locator("[data-part=band]"), all_round("border-strong"), label=f"band {label}")
        assert_edges(panel.locator("[data-part=status]"), {"top": ("1px", "border")}, label=f"status {label}")
        assert_edges(view.locator(".ov-head").first, {}, label=f"head {label}")
        assert_edges(view.locator("[data-part=lead]").first, all_round("border-strong"), label=f"lead tile {label}")
        assert_edges(view.locator("[data-part=run]").first, all_round("border-strong"), label=f"run box {label}")
        assert_edges(view.locator(".ov-cost").first, all_round("border-strong"), label=f"cost {label}")
        assert_edges(opened, {"top": ("1px", "border")}, label=f"opened working {label}")
        assert_edges(opened.locator(".r").first, {}, label=f"opened line {label}")
        assert_edges(view.locator("[data-group=looks] [data-act=price-it]").first, all_round("border-strong"),
                     label=f"price-it {label}")
        assert_edges(view.locator(".grps").first, {}, label=f"groups {label}")
        assert_edges(view.locator(".grps > .grp").first, {}, label=f"group {label}")
        assert_edges(view.locator(".grps > .grp > .gl").first, all_round("border-strong"), label=f"group box {label}")
        assert_edges(view.locator(".one").first, {}, label=f"a group's line {label}")
        assert_edges(view.locator("svg.ov-curve").first, {}, label=f"curve {label}")
        assert_edges(view.locator("[data-group=chart] svg.ch").first, {}, label=f"daily chart {label}")
        assert_edges(view.locator("[data-group=calendar] svg.cal").first, {}, label=f"calendar chart {label}")
    # Opening the limit working closed Token kinds; reopen it before toggling the charts to
    # tables, since an address change resets charts back from their tables.
    view.locator("section[data-group=kinds] [data-part=count]").click()
    expect(kinds.first).to_be_visible()
    calendar = view.locator("[data-group=calendar]")
    calendar.get_by_role("button", name="Table").click()
    expect(calendar.locator("table[data-part=calendar-table] tbody tr").first).to_be_visible()
    toggles = view.locator("[data-part=table-toggle]", has_text="Table")
    for _ in range(toggles.count()):
        toggles.first.click()
    expect(toggles).to_have_count(0)
    page.evaluate(FRAMES)
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"{name}@{width}"
        assert assert_tables(view, label=f"overview {label}") >= 2
        assert_kit_table(calendar.locator("table[data-part=calendar-table]"), label=f"calendar {label}", rows=3)
        assert_kit_table(view.locator("[data-group=chart] table[data-part=table]").first,
                         label=f"daily table {label}", rows=3)
        count = kinds.count()
        assert count >= 3, f"kinds {label}: {count} rows"
        assert_edges(kinds.nth(0), {}, label=f"kinds[0] {label}")
        for at in range(1, count):
            assert_edges(kinds.nth(at), {"top": ("1px", "border")}, label=f"kinds[{at}] {label}")


def test_windows_table(page):
    panel = open_tab(page, "windows")
    view = view_of(panel)
    main = view.locator(".wmain")
    expect(main.locator("svg.wbars")).to_be_visible()
    expect(main.locator("svg.cal")).to_be_visible()
    expect(view.locator("[data-group=heat] svg.ch.hm")).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"windows {name}@{width}"
        assert_edges(main.locator("svg.wbars"), {}, label=f"{label} bars")
        assert_edges(main.locator("svg.cal"), {}, label=f"{label} calendar")
        assert_edges(view.locator("[data-group=heat] svg.ch.hm"), {}, label=f"{label} heat")
    toggles = view.locator("[data-part=table-toggle]", has_text="Table")
    for _ in range(toggles.count()):
        toggles.first.click()
    expect(toggles).to_have_count(0)
    table = main.locator("table[data-part=table]").first
    expect(table.locator("tbody tr").first).to_be_visible()
    cal_table = main.locator("table[data-part=calendar-table]").first
    expect(cal_table.locator("tbody tr").first).to_be_visible()
    heat_table = view.locator("[data-group=heat] table[data-part=table]").first
    expect(heat_table.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"windows {name}@{width}"
        assert_kit_table(table, label=f"{label} periods", rows=3)
        assert_kit_table(cal_table, label=f"{label} calendar", rows=3)
        assert_kit_table(heat_table, label=f"{label} heat", rows=3)


def test_sessions_table_keeps_its_header_line_while_the_rows_scroll(page):
    panel = open_tab(page, "sessions")
    tab = view_of(panel).locator("[data-part=sessions-tab]")
    table = tab.locator("table[data-table=sessions-tab]")
    box = tab.locator("[data-part=rows]")
    # Each chip widens when its count arrives, which moves the ones after it: a press that
    # began before that can end on another chip, and then picks none.
    chips = tab.get_by_role("radiogroup", name="Which sessions").get_by_role("radio")
    expect(chips).to_have_text([re.compile(rf"^{name} \d+$") for name in ("This window", "Running now", "Last 30 days")])
    chips.last.click()
    expect(table.locator("tbody tr[data-row]").nth(14)).to_be_attached(timeout=15_000)
    badge = table.locator("[data-part=badge]").first
    expect(badge).to_be_visible()
    # Read the range menu and its custom-day inputs before the sticky-header screenshots,
    # so the open menu never covers the header cell.
    tab.locator("[data-filter=range] button.pick").click()
    menu = tab.locator("[data-menu=range]")
    expect(menu).to_be_visible()
    menu.locator("[data-item=custom]").click()
    expect(menu.locator(".custom input").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"sessions menu {name}@{width}"
        assert_edges(menu, all_round("border-strong"), label=label)
        assert_edges(menu.locator("hr").first, {"top": ("1px", "border")}, label=f"{label} rule")
        assert_edges(menu.locator("button.it").first, {}, label=f"{label} item")
        assert_edges(menu.locator(".custom input").first, all_round("border-strong"), label=f"{label} custom input")
    tab.locator("[data-filter=range] button.pick").click()
    expect(menu).to_have_count(0)
    head = table.locator("thead th").first
    page.mouse.move(0, 0)  # Scrolling the header can bring the chosen row under the resting pointer.
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"sessions {name}@{width}"
        scroll_to(page, box)
        assert_kit_table(table, label=label, rows=3, ends=False, sorted_by="cost")
        assert_edges(box.locator("xpath=.."), all_round("border-strong"), label=f"rows box {label}")
        assert_edges(tab.locator("[data-filter=range] button.pick"), all_round("border-strong"),
                     label=f"range button {label}")
        chosen = table.locator("tbody tr.on td").first
        info = assert_edges(chosen, {"bottom": ("1px", "border")}, label=f"chosen row {label}")
        assert info["background"] == chosen.evaluate(READ_EDGES, ["bg-sunken"])["tokens"]["bg-sunken"], label
        assert_edges(tab.locator("select[data-filter=place]"), all_round("border-strong"),
                     label=f"place select {label}")
        assert_edges(tab.locator("select[data-filter=model]"), all_round("border-strong"),
                     label=f"model select {label}")
        assert_edges(tab.locator(".find input, input[type=search]").first, all_round("border-strong"),
                     label=f"find {label}")
        assert_edges(badge, all_round("border"), label=f"badge {label}")
        line_under(page, head, "border-strong", label=f"{label} header at rest")
        scroll_to(page, box, top=200)
        assert box.evaluate("(el) => el.scrollTop") >= 150, f"{label}: the rows did not scroll"
        line_under(page, head, "border-strong", label=f"{label} header scrolled")
    scroll_to(page, box, top=1_000_000)
    expect(table.locator("tbody tr:last-child[data-row]")).to_have_count(1)
    assert_kit_table(table, label="sessions at the end", rows=3, sorted_by="cost")


def test_projects_table(page):
    panel = open_tab(page, "projects")
    view = view_of(panel)
    table = view.locator("[data-part=place-rows]")
    expect(table.locator("tbody tr").first).to_be_visible()
    # A range wider than This window draws the current-window shade behind each chart's spark;
    # picking custom next keeps that range in force while showing the date inputs.
    select = view.locator("[data-part=range]")
    select.select_option("30d")
    expect(view.locator(".plot .shade").first).to_be_visible()
    select.select_option("custom")
    custom = view.locator("[data-part=custom]")
    expect(custom.locator("input").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"projects {name}@{width}"
        assert_kit_table(table, label=label, rows=3)
        assert_edges(table.locator("xpath=../.."), all_round("border-strong"), label=f"places box {label}")
        assert_edges(view.locator("[data-part=charts] [data-chart]").first.locator("xpath=../.."),
                     all_round("border-strong"), label=f"charts box {label}")
        assert_edges(view.locator(".plot").first, {"bottom": ("1px", "border")}, label=f"plot {label}")
        assert_edges(view.locator(".plot .shade").first, {}, label=f"plot shade {label}")
        assert_edges(select, all_round("border-strong"), label=f"range {label}")
        assert_edges(custom.locator("input").first, all_round("border-strong"), label=f"custom input {label}")
        assert_edges(custom.get_by_role("button", name="Set"), all_round("border-strong"), label=f"set {label}")


def test_prices_tables_unpriced_line_and_the_bills_model_column(page):
    panel = open_tab(page, "prices")
    tab = view_of(panel)
    rates = tab.locator("[data-part=rate-rows]")
    expect(rates.locator("tbody tr").first).to_be_visible()
    unpriced = tab.locator("[data-part=unpriced-line]")
    expect(unpriced).to_be_visible()
    tab.get_by_role("button", name="Check against a bill").click()
    bill = tab.locator("[data-part=bill] [data-part=bill-lines]")
    expect(bill.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"prices {name}@{width}"
        assert_kit_table(rates, label=f"rates {label}", rows=3)
        assert_kit_table(tab.locator("[data-part=models] table[data-part=table]"), label=f"models {label}", rows=3)
        assert_kit_table(bill, label=f"bill {label}", rows=3)
        assert_tables(tab, label=label)
        for part in ("rates", "models"):
            assert_edges(tab.locator(f"[data-part={part}] > .moxi-box").first, all_round("border-strong"),
                         label=f"{part} box {label}")
        assert_edges(bill.locator("xpath=../.."), all_round("border-strong"), label=f"bill box {label}")
        assert_edges(unpriced, {}, label=f"unpriced {label}")
        assert_edges(unpriced.locator("moxi-ui-notice .box"), all_round("border-strong"), label=f"unpriced notice {label}")
        assert_edges(unpriced.locator("[data-act=add-price]").first, all_round("border-strong"),
                     label=f"add-price {label}")
        assert_edges(tab.locator("[data-part=range]"), all_round("border-strong"), label=f"range {label}")
        scroll = bill.locator("xpath=..")
        scroll_to(page, scroll)
        model = bill.locator("tbody tr").first.locator("td").first
        line_under(page, model, "border", label=f"bill model {label} at rest")
        if scroll.evaluate("(el) => el.scrollWidth - el.clientWidth") > 40:
            scroll_to(page, scroll, left=40)
            assert scroll.evaluate("(el) => el.scrollLeft") >= 30, label
            line_under(page, model, "border", label=f"bill model {label} scrolled")
            line_under(page, bill.locator("thead th").first, "border-strong", label=f"bill head {label} scrolled")
        else:
            assert width == 1280, f"{label}: the bill does not scroll sideways at a phone's width"
    tab.get_by_role("button", name="Details").click()
    details = tab.locator("[data-part=details] [data-part=rate-lines]")
    expect(details.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        assert_kit_table(details, label=f"details {name}@{width}", rows=3)
    tab.get_by_role("button", name="Find a model").click()
    find_input = tab.locator("[data-part=find] .find input")
    expect(find_input).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        assert_edges(find_input, all_round("border-strong"), label=f"find model {name}@{width}")


def test_a_sessions_table_and_compare(page):
    panel = open_tab(page, f"sessions/claude/{DEAREST}")
    tab = view_of(panel).locator("[data-part=session-tab]")
    expect(tab.locator("[data-part=agent-map]")).to_be_visible()
    tab.locator("[data-part=session-acts] [data-act=table]").click()
    table = tab.locator("[data-part=session-table] table")
    expect(table.locator("tbody tr").first).to_be_visible()
    tab.locator("[data-act=agents]").click()
    more = tab.locator("[data-part=more][data-more=agents]")
    expect(more).to_be_visible()
    tab.locator("[data-part=agent-map] g[role=button]").first.click()
    agent = tab.locator("[data-part=opened-agent] [data-part=agent]")
    expect(agent.locator(".r").first).to_be_visible()
    agent.locator("[data-part=agent-acts] [data-act=table]").click()
    agent_table = agent.locator("[data-part=agent-table] table")
    expect(agent_table.locator("tbody tr").first).to_be_visible()
    cache = has_cache()
    if cache:
        expect(tab.locator("[data-part=cache]")).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"session {name}@{width}"
        assert_kit_table(table, label=label, rows=3)
        assert_kit_table(agent_table, label=f"{label} agent", rows=2)
        assert_tables(tab, label=label)
        assert_edges(tab.locator("[data-act=compare-with]"), all_round("border-strong"), label=f"{label} btn")
        expect(tab.locator("hr")).to_have_count(0)
        for part in ("requests", "went", "agents", "opened-agent"):
            assert_edges(tab.locator(f"[data-part={part}] > .moxi-box"), all_round("border-strong"),
                         label=f"{label} {part} box")
        assert_edges(tab.locator("[data-part=session-acts]"), {}, label=f"{label} sfoot")
        assert_edges(tab.locator("[data-part=session-acts] [data-act=table]"), all_round("border-strong"),
                     label=f"{label} table act")
        assert_edges(more, {"top": ("1px", "border")}, label=f"{label} more")
        assert_edges(agent, {}, label=f"{label} agent det")
        assert_edges(agent.locator(".r").first, {}, label=f"{label} agent line")
        assert_edges(tab.locator("[data-part=went] svg").first, {}, label=f"{label} went svg")
        assert_edges(tab.locator("svg.ch.ses-ch").first, {}, label=f"{label} chart")
        assert_edges(tab.locator("svg.ch.map"), {}, label=f"{label} map")
        if cache:
            assert_edges(tab.locator("[data-part=cache]"), all_round("border"), label=f"{label} warm line")
    # Open `+ Open…` to read the finder popover, then pick the second session from it so
    # both session tabs stay open in this document and `Compare with…` opens the picker
    # popover, with the cold cache line visible on the second session.
    panel.locator("[data-part=open-session]").click()
    finder = panel.locator("[data-part=finder]")
    expect(finder.locator("li button").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"finder {name}@{width}"
        assert_edges(finder, all_round("border-strong"), label=f"{label} popover")
        assert_edges(finder.locator("h3"), {}, label=f"{label} heading")
        assert_edges(finder.locator("ul"), {}, label=f"{label} list")
        assert_edges(finder.locator(".foot"), {}, label=f"{label} foot")
        assert_edges(finder.locator("input"), all_round("border-strong"), label=f"{label} input")
        assert_edges(finder.locator("li button").first, {}, label=f"{label} choice")
    finder.locator(f'li button[data-session="claude/{SECOND}"]').click()
    tab = view_of(panel).locator("[data-part=session-tab]")
    expect(tab).to_have_attribute("data-session", f"claude/{SECOND}")
    expect(tab.locator("[data-part=ended]")).to_be_visible()
    if cache:
        expect(tab.locator("[data-part=cache]")).to_be_visible()
    tab.locator("[data-act=compare-with]").click()
    pick = tab.locator("[data-part=compare-pick]")
    expect(pick.locator("li button").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"pick {name}@{width}"
        assert_edges(tab.locator("[data-part=ended]"), all_round("border"), label=f"{label} ended line")
        if cache:
            assert_edges(tab.locator("[data-part=cache]"), all_round("border"), label=f"{label} cold line")
        assert_edges(pick, all_round("border-strong"), label=f"{label} popover")
        assert_edges(pick.locator("h3"), {}, label=f"{label} heading")
        assert_edges(pick.locator("ul"), {}, label=f"{label} list")
        assert_edges(pick.locator("li button").first, {}, label=f"{label} choice")
    panel = open_tab(page, f"compare/claude/{DEAREST}/claude/{SECOND}")
    cmp = view_of(panel).locator("[data-part=compare]")
    rows = cmp.locator("[data-part=one-scale] table.moxi-table")
    expect(rows.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"compare {name}@{width}"
        assert_table(rows, label=label, rows=5)
        assert_tables(cmp, label=label)
        for box in ('[data-side=a] > .moxi-box', '[data-side=b] > .moxi-box', '[data-part=one-scale] > .moxi-box'):
            assert_edges(cmp.locator(box), all_round("border-strong"), label=f"{label} {box}")


def test_limits_cost_and_first_run_surfaces(ui_shells, ui_shell_options, ui_contexts):
    no_index = ui_shells(**ui_shell_options)
    seed_readings(no_index, READINGS)
    page = ui_contexts(no_index, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_tab(page)
    view = view_of(panel)
    expect(view.locator("[data-group=limits] .lim").first).to_be_visible()
    expect(view.locator("[data-part=nothing] .first .x").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"no-index {name}@{width}"
        assert_edges(view.locator("[data-group=limits] .lim").first, {}, label=f"{label} limit")
        assert_edges(view.locator("[data-group=limits] svg.m").first, {}, label=f"{label} meter")
        assert_edges(view.locator("[data-part=nothing] .first .x").first, {"bottom": ("1px", "border")},
                     label=f"{label} first act")
    no_readings = seed_shell(ui_shells, SESSIONS[:2], readings=False, **ui_shell_options)
    page = ui_contexts(no_readings, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_tab(page)
    view = view_of(panel)
    expect(view.locator("[data-group=cost] .one2").first).to_be_visible()
    expect(view.locator("[data-group=cost] .capl").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"cost-top {name}@{width}"
        assert_edges(view.locator("[data-group=cost] .one").first, {}, label=f"{label} one")
        assert_edges(view.locator("[data-group=cost] .one2").first, {}, label=f"{label} one2")
        assert_edges(view.locator("[data-group=cost] .capl").first, {}, label=f"{label} capl")
