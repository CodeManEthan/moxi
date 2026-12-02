"""The edges of the Usage page's own surfaces in a browser, in all four colour sets and at
1280 px and 390 px, through a real shell with its sessions indexed.

Each surface with an edge is read from its computed style inside the page's shadow root:
the width, a solid style, and a colour equal to a probe in the same root painted with the
listed theme token. A surface that is not one reads no edge. Every table draws a line under
its header row and under each body row but the last; Token kinds' rows are divided the same
way; the Prices tab's unpriced line is edged on three sides beside its warning bar. The
sessions table's sticky header and the bill's sticky Model column are read again after the
rows scroll down and the bill sideways, from a 1 px screenshot clip of the line."""

from __future__ import annotations

import math
import re
import struct
import sys
import zlib

import pytest
from playwright.sync_api import expect

from tab_shells import DEAREST, SECOND, SESSIONS, SONNET, open_tab, seed_shell, session_id, view_of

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
  const node = document.createElement("span");
  node.style.color = "var(--moxi-border)";
  root.append(node);
  const border = getComputedStyle(node).color;
  node.remove();
  const rowsOf = (section) => section === null ? [] : [...section.rows].filter((row) => row.cells.length > 0)
    .map((row) => ({
      last: row === row.parentElement.lastElementChild,
      cells: [...row.cells].map((cell) => {
        const cs = getComputedStyle(cell);
        return { bottom: [cs.borderBottomWidth, cs.borderBottomStyle, cs.borderBottomColor],
                 others: ["top", "left", "right"].filter((side) =>
                   cs.getPropertyValue(`border-${side}-style`) !== "none"
                   && cs.getPropertyValue(`border-${side}-width`) !== "0px") };
      }),
    }));
  return { border, head: rowsOf(table.tHead), body: rowsOf(table.tBodies[0] ?? null) };
}"""

SET_THEME = """([theme, mode]) => {
  document.documentElement.dataset.theme = mode;
  document.documentElement.dataset.themeName = theme;
}"""

FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    return seed_shell(ui_shells, SESSIONS + BULK, **ui_shell_options)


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


def assert_table(table, *, label: str, rows: int = 1, ends: bool = True) -> None:
    """A line in `border` under every header cell and under each body row's cells but the
    last row's, and no other edge on any cell. `rows` is the fewest body rows the table must
    show; with `ends`, its last body row drawn must be its last, so the read covers it."""
    read = table.evaluate(READ_TABLE)
    line = ["1px", "solid", read["border"]]
    assert read["head"], f"{label}: no header row"
    for cell in read["head"][-1]["cells"]:
        assert cell["bottom"] == line, f"{label} header: {cell['bottom']}, want {line}"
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


def assert_tables(view, *, label: str) -> int:
    """`assert_table` on every table of the page's own in `view`; how many there were."""
    tables = view.locator("table.tbl")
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
    cell.scroll_into_view_if_needed()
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
        assert_table(calendar.locator("table[data-part=calendar-table]"), label=f"calendar {label}", rows=3)
        count = kinds.count()
        assert count >= 3, f"kinds {label}: {count} rows"
        assert_edges(kinds.nth(0), {}, label=f"kinds[0] {label}")
        for at in range(1, count):
            assert_edges(kinds.nth(at), {"top": ("1px", "border")}, label=f"kinds[{at}] {label}")
        assert_edges(view.locator(".grps").first, {"top": ("1px", "border")}, label=f"groups {label}")
        assert_edges(view.locator(".grps > .grp").first, {"bottom": ("1px", "border")}, label=f"group {label}")
        assert_edges(view.locator(".ov-head").first, {"bottom": ("1px", "border")}, label=f"head {label}")
        assert_edges(view.locator(".one").first, {}, label=f"a group's line {label}")
        assert_edges(view.locator("svg.ov-curve").first, {}, label=f"curve {label}")


def test_windows_table(page):
    panel = open_tab(page, "windows")
    main = view_of(panel).locator(".wmain")
    main.get_by_role("button", name="Table").first.click()
    table = main.locator("table[data-part=table]").first
    expect(table.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        assert_table(table, label=f"windows {name}@{width}", rows=3)


def test_sessions_table_keeps_its_header_line_while_the_rows_scroll(page):
    panel = open_tab(page, "sessions")
    tab = view_of(panel).locator("[data-part=sessions-tab]")
    table = tab.locator("table[data-table=sessions-tab]")
    box = tab.locator("[data-part=rows]")
    tab.get_by_role("radiogroup", name="Which sessions").get_by_role("radio", name=re.compile(r"^Last 30 days")).click()
    expect(table.locator("tbody tr[data-row]").nth(14)).to_be_attached(timeout=15_000)
    head = table.locator("thead th").first
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"sessions {name}@{width}"
        scroll_to(page, box)
        assert_table(table, label=label, rows=3, ends=False)
        chosen = table.locator("tbody tr.on td").first
        info = assert_edges(chosen, {"bottom": ("1px", "border")}, label=f"chosen row {label}")
        assert info["background"] == chosen.evaluate(READ_EDGES, ["bg-raised"])["tokens"]["bg-raised"], label
        assert_edges(tab.locator(".find input, input[type=search]").first, all_round("border-strong"),
                     label=f"find {label}")
        line_under(page, head, "border", label=f"{label} header at rest")
        scroll_to(page, box, top=200)
        assert box.evaluate("(el) => el.scrollTop") >= 150, f"{label}: the rows did not scroll"
        line_under(page, head, "border", label=f"{label} header scrolled")
    scroll_to(page, box, top=1_000_000)
    expect(table.locator("tbody tr:last-child[data-row]")).to_have_count(1)
    assert_table(table, label="sessions at the end", rows=3)


def test_projects_table(page):
    panel = open_tab(page, "projects")
    view = view_of(panel)
    table = view.locator("[data-part=place-rows]")
    expect(table.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"projects {name}@{width}"
        assert_table(table, label=label, rows=2)
        assert_edges(view.locator(".plot").first, {"bottom": ("1px", "border")}, label=f"plot {label}")
        assert_edges(view.locator(".prange").first, all_round("border-strong"), label=f"range {label}")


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
        assert_table(rates, label=f"rates {label}", rows=2)
        assert_table(bill, label=f"bill {label}", rows=3)
        assert_tables(tab, label=label)
        assert_edges(unpriced, {"top": ("1px", "border"), "right": ("1px", "border"), "bottom": ("1px", "border"),
                                "left": ("3px", "warn")}, label=f"unpriced {label}")
        scroll = bill.locator("xpath=..")
        scroll_to(page, scroll)
        model = bill.locator("tbody tr").first.locator("td").first
        line_under(page, model, "border", label=f"bill model {label} at rest")
        if scroll.evaluate("(el) => el.scrollWidth - el.clientWidth") > 40:
            scroll_to(page, scroll, left=40)
            assert scroll.evaluate("(el) => el.scrollLeft") >= 30, label
            line_under(page, model, "border", label=f"bill model {label} scrolled")
            line_under(page, bill.locator("thead th").first, "border", label=f"bill head {label} scrolled")
        else:
            assert width == 1280, f"{label}: the bill does not scroll sideways at a phone's width"
    tab.get_by_role("button", name="Details").click()
    details = tab.locator("[data-part=details] [data-part=rate-lines]")
    expect(details.locator("tbody tr").first).to_be_visible()
    assert_table(details, label="details", rows=2)


def test_a_sessions_table_and_compare(page):
    panel = open_tab(page, f"sessions/claude/{DEAREST}")
    tab = view_of(panel).locator("[data-part=session-tab]")
    expect(tab.locator("[data-part=agent-map]")).to_be_visible()
    tab.locator("[data-part=session-acts] [data-act=table]").click()
    table = tab.locator("[data-part=session-table] table")
    expect(table.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        assert_table(table, label=f"session {name}@{width}", rows=2)
    panel = open_tab(page, f"compare/claude/{DEAREST}/claude/{SECOND}")
    rows = view_of(panel).locator("[data-part=compare] [data-part=one-scale] table.cmpt")
    expect(rows.locator("tbody tr").first).to_be_visible()
    for theme, mode, name, width in views():
        show(page, theme, mode, width)
        label = f"compare {name}@{width}"
        assert_edges(rows.locator("thead th").first, {}, label=f"{label} head")
        body = rows.locator("tbody tr")
        for at in range(body.count()):
            assert_edges(body.nth(at).locator("td, th").first, {"top": ("1px", "border")}, label=f"{label} row {at}")
