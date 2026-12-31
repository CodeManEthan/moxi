"""Computed edges of every kit surface in a browser, across all four colour sets and both
widths (1280 px and 390 px).

Every surface with an edge asserts its computed width, solid style and colour against a
probe painted with the listed theme token in the same root. Non-surfaces assert no edge.
List dividers are read on three rows in one list so only the boundaries between rows carry
a line. Screenshot strips show the tab strip's open bottom under the selected tab and
Settings' grid table line across a column gap."""

from __future__ import annotations

import json
import math
import struct
import time
import zlib
from pathlib import Path

import pytest
from moxi import modules
from moxi_ui.checks import CHECKS_FILE
from moxi_ui.gateway.access import web_file
from moxi_ui.settings import descriptor
from moxi_ui.testing.shell import TestShell
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

TOKENS = json.loads((Path(__file__).resolve().parents[1] / "web" / "tokens.json").read_text())

# The four colour sets, as the theme and mode that show each.
SETS = [
    ("plain", "light", "plain-day"),
    ("plain", "dark", "plain-night"),
    ("midnight-neon", "light", "calm-workbench"),
    ("midnight-neon", "dark", "midnight-neon"),
]
WIDTHS = [1280, 390]
SIDES = ("top", "right", "bottom", "left")

# Reads every side's border width, style and colour on `el`, plus any named theme tokens
# probed inside `el`'s own root (shadow root or document), so computed colours are resolved
# in the exact same root as the element.
_JS_READ_EDGES = """(el, tokens) => {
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
    sides[side] = {
      width: cs.getPropertyValue(`border-${side}-width`),
      style: cs.getPropertyValue(`border-${side}-style`),
      color: cs.getPropertyValue(`border-${side}-color`),
    };
  }
  const resolved = {};
  for (const name of tokens) resolved[name] = probe(name);
  return { sides, tokens: resolved, background: cs.backgroundColor };
}"""

_JS_SET_THEME = """([theme, mode]) => {
  document.documentElement.dataset.theme = mode;
  document.documentElement.dataset.themeName = theme;
}"""

_JS_WAIT_FOR_STILL_BOX = """(el, timeoutMs) => new Promise((done) => {
  let previous;
  let stillFrames = 0;
  let frame;
  const timer = setTimeout(() => {
    cancelAnimationFrame(frame);
    done(false);
  }, timeoutMs);
  const sample = () => {
    const { x, y, width, height } = el.getBoundingClientRect();
    const box = `${x},${y},${width},${height}`;
    stillFrames = box === previous ? stillFrames + 1 : 1;
    previous = box;
    if (stillFrames === 6) {
      clearTimeout(timer);
      done(true);
    } else {
      frame = requestAnimationFrame(sample);
    }
  };
  frame = requestAnimationFrame(sample);
})"""

_JS_TAB_BOXES = """(el) => [
  el.shadowRoot.querySelector('.strip'),
  ...Array.from(el.querySelectorAll('moxi-ui-tab'), tab => tab.shadowRoot.querySelector('.tab')),
].map(node => node.getClientRects().length ? node.getBoundingClientRect().toJSON() : null)"""

_JS_TABLE_BOXES = """(el) => {
  const heads = el.querySelectorAll('[role=columnheader]');
  const rows = el.querySelectorAll('[role=row]');
  return [heads[0], heads[1], rows[0], rows[1]].map(node => node.getBoundingClientRect().toJSON());
}"""


def _rgb_tuple(colour: str) -> tuple[int, int, int]:
    """Parses `rgb(r, g, b)` or `rgba(r, g, b, a)` into `(r, g, b)`."""
    inner = colour[colour.index("(") + 1 : colour.rindex(")")]
    parts = [int(float(part.strip())) for part in inner.split(",")[:3]]
    return (parts[0], parts[1], parts[2])


def _hex_rgb(hex_value: str) -> str:
    return "rgb({}, {}, {})".format(*(int(hex_value[i : i + 2], 16) for i in (1, 3, 5)))


def _decode_png_strip(png_bytes: bytes) -> list[tuple[int, int, int]]:
    """Decodes a 1 px-high or 1 px-wide RGB/RGBA PNG in scanline order."""
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    offset = 8
    width = height = bit_depth = colour_type = 0
    idat = bytearray()
    while offset < len(png_bytes):
        length, kind = struct.unpack(">I4s", png_bytes[offset : offset + 8])
        chunk = png_bytes[offset + 8 : offset + 8 + length]
        offset += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, colour_type = struct.unpack(">IIBB", chunk[:10])
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    assert min(width, height) == 1 and bit_depth == 8 and colour_type in (2, 6), (
        width, height, bit_depth, colour_type)
    bpp = 3 if colour_type == 2 else 4
    raw = zlib.decompress(bytes(idat))
    stride = 1 + width * bpp
    assert len(raw) == height * stride
    previous = bytearray(width * bpp)
    pixels = []
    for offset in range(0, len(raw), stride):
        filter_kind = raw[offset]
        assert filter_kind in (0, 1, 2, 3, 4), f"unsupported PNG filter {filter_kind}"
        row = bytearray(raw[offset + 1 : offset + stride])
        for i in range(len(row)):
            left = row[i - bpp] if i >= bpp else 0
            above = previous[i]
            if filter_kind == 1:  # Sub
                row[i] = (row[i] + left) & 0xFF
            elif filter_kind == 2:  # Up
                row[i] = (row[i] + above) & 0xFF
            elif filter_kind == 3:  # Average
                row[i] = (row[i] + ((left + above) // 2)) & 0xFF
            elif filter_kind == 4:  # Paeth has only one neighbour in a strip.
                row[i] = (row[i] + left + above) & 0xFF
        pixels.extend((row[i], row[i + 1], row[i + 2]) for i in range(0, len(row), bpp))
        previous = row
    return pixels


def _set_view(page, theme: str, mode: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate(_JS_SET_THEME, [theme, mode])
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")


def _assert_edges(locator, expected: dict[str, tuple[str, str, str] | None], *, label: str) -> dict:
    """Asserts every side of `locator` against `expected`.

    Each side maps to `(width, style, token_or_rgba)` or `None` (no edge). Sides omitted
    from `expected` must have no edge (`0px`, `none`). A colour starting with `rgba(` is
    compared literally; any other name is probed as `--moxi-<name>` in the same root."""
    tokens = sorted({
        spec[2] for spec in expected.values()
        if spec is not None and not spec[2].startswith("rgba(")
    })
    info = locator.evaluate(_JS_READ_EDGES, tokens)
    for side in SIDES:
        spec = expected.get(side)
        got = info["sides"][side]
        if spec is None:
            assert got["width"] == "0px" and got["style"] == "none", f"{label} {side}: expected none, got {got}"
        else:
            want_width, want_style, want_colour = spec
            resolved = want_colour if want_colour.startswith("rgba(") else info["tokens"][want_colour]
            assert got["width"] == want_width, f"{label} {side} width: {got}"
            assert got["style"] == want_style, f"{label} {side} style: {got}"
            assert got["color"] == resolved, f"{label} {side} color: got {got['color']}, want {resolved} ({want_colour})"
    return info


def _all_sides(token: str, width: str = "1px", style: str = "solid") -> dict[str, tuple[str, str, str]]:
    return {side: (width, style, token) for side in SIDES}


def _assert_top_dividers(rows, *, label: str, extra: dict[str, tuple[str, str, str]] | None = None) -> None:
    """Asserts a 3-row list using top dividers: row 0 has no top/bottom divider, rows 1-2
    have a 1 px solid border top divider and no bottom divider."""
    expect(rows).to_have_count(3)
    base = dict(extra or {})
    _assert_edges(rows.nth(0), base, label=f"{label}[0]")
    for idx in (1, 2):
        _assert_edges(rows.nth(idx), {**base, "top": ("1px", "solid", "border")}, label=f"{label}[{idx}]")


def _assert_bottom_dividers(rows, *, label: str) -> None:
    """Asserts a list using bottom dividers: every row except the last has a 1 px solid
    border bottom divider, and the last has none."""
    count = rows.count()
    assert count >= 3, f"{label}: expected at least 3 rows, got {count}"
    for idx in range(count - 1):
        _assert_edges(rows.nth(idx), {"bottom": ("1px", "solid", "border")}, label=f"{label}[{idx}]")
    _assert_edges(rows.nth(count - 1), {}, label=f"{label}[{count - 1}]")


def _capture_still_strip(page, anchor, read_boxes, clip_for_boxes, *, label: str):
    """Returns the boxes, clip and pixels from a single try with matching box reads."""
    for _ in range(5):
        assert anchor.evaluate(_JS_WAIT_FOR_STILL_BOX, 2_000), (
            f"{label}: page never stood still for six frames within 2 seconds")
        boxes = read_boxes()
        clip = clip_for_boxes(boxes)
        png = page.screenshot(clip=clip, timeout=3_000)
        if read_boxes() == boxes:
            return boxes, clip, _decode_png_strip(png)
    raise AssertionError(f"{label}: page never stood still through a screenshot in five tries")


def _tab_strip_clip(boxes):
    strip_box, *tab_boxes = boxes
    assert strip_box is not None
    assert all(box is not None for box in tab_boxes)
    return {
        "x": int(strip_box["x"]),
        "y": math.floor(strip_box["y"] + strip_box["height"] + 0.5) - 1,
        "width": max(1, int(strip_box["width"])),
        "height": 1,
    }


def _table_gap_clip(boxes):
    h0, h1, r0, _ = boxes
    gap_x = int(round((h0["x"] + h0["width"] + h1["x"]) / 2))
    # The row's bottom edge is drawn in the pixel row above its bottom, snapped.
    line_y = math.floor(r0["y"] + r0["height"] + 0.5) - 1
    return {"x": gap_x, "y": line_y - 2, "width": 1, "height": 5}


def _token_in_doc(page, name: str) -> str:
    return page.evaluate("""(name) => {
      const probe = document.createElement("span");
      probe.style.color = `var(--moxi-${name})`;
      document.body.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    }""", name)


# --- 1. Shell document and client.js kit elements ----------------------------------------

_JS_MOUNT_KIT = """async () => {
  const panel = document.getElementById("moxi-panel");
  const wrap = document.createElement("div");
  wrap.id = "kit-surfaces";

  // Form with every control: text (valid + invalid), select, textarea, buttons, toggle, badge.
  const form = document.createElement("moxi-ui-form");
  form.id = "kit-form";
  form.mode = "submit";
  form.fields = [
    { name: "alpha", label: "Alpha", type: "string", value: "ok", posture: true },
    { name: "bad", label: "Bad", type: "int", value: 1 },
    { name: "choice", label: "Choice", type: "enum", value: "one", values: ["one", "two"] },
    { name: "cfg", label: "Cfg", type: "table", value: "a = 1\\n" },
    { name: "items", label: "Items", type: "list", value: ["one"] },
    { name: "flags", label: "Flags", type: "table", switch_table: true,
      entries: [{ key: "flags.a", name: "a", label: "Flag A", value: true }] },
  ];
  wrap.append(form);

  // Three kit rows in one list.
  const rowList = document.createElement("div");
  rowList.id = "kit-rows";
  for (const name of ["first", "second", "third"]) {
    const row = document.createElement("moxi-ui-row");
    row.setAttribute("name", name);
    row.setAttribute("rest", "line two");
    rowList.append(row);
  }
  wrap.append(rowList);

  // Segmented switch.
  const sw = document.createElement("moxi-ui-switch");
  sw.id = "kit-switch";
  sw.setAttribute("label", "Mode");
  sw.setAttribute("value", "a");
  for (const val of ["a", "b"]) {
    const seg = document.createElement("moxi-ui-segment");
    seg.setAttribute("value", val);
    seg.textContent = val.toUpperCase();
    sw.append(seg);
  }
  wrap.append(sw);

  // On/off switches: off, on, and on in the danger tone.
  for (const [id, attrs] of [["kit-toggle", {}], ["kit-toggle-on", {on: ""}],
                             ["kit-toggle-danger", {on: "", tone: "danger"}]]) {
    const toggle = document.createElement("moxi-ui-toggle");
    toggle.id = id;
    toggle.setAttribute("label", id);
    for (const [name, value] of Object.entries(attrs)) toggle.setAttribute(name, value);
    wrap.append(toggle);
  }

  // Strip of three tabs, the second selected.
  const tabs = document.createElement("moxi-ui-tabs");
  tabs.id = "kit-tabs";
  tabs.setAttribute("label", "Views");
  for (const [idx, label] of ["One", "Two", "Three"].entries()) {
    const tab = document.createElement("moxi-ui-tab");
    tab.id = `kt-${idx}`;
    tab.setAttribute("key", label.toLowerCase());
    if (idx === 1) tab.setAttribute("selected", "");
    tab.textContent = label;
    tabs.append(tab);
  }
  wrap.append(tabs);

  // Strip with a closable tab to check the gap separator and closable tab edges.
  const closableTabs = document.createElement("moxi-ui-tabs");
  closableTabs.id = "kit-tabs-closable";
  closableTabs.setAttribute("label", "Closable views");
  const fixedTab = document.createElement("moxi-ui-tab");
  fixedTab.id = "ktc-0";
  fixedTab.setAttribute("key", "fixed");
  fixedTab.setAttribute("selected", "");
  fixedTab.textContent = "Fixed";
  const closeTab = document.createElement("moxi-ui-tab");
  closeTab.id = "ktc-1";
  closeTab.setAttribute("key", "open");
  closeTab.setAttribute("closable", "");
  closeTab.textContent = "Session";
  closableTabs.append(fixedTab, closeTab);
  wrap.append(closableTabs);

  // Marks: meter, spark, rail.
  const meter = document.createElement("moxi-ui-meter");
  meter.id = "kit-meter";
  meter.setAttribute("value", "40");
  meter.textContent = "40%";
  const spark = document.createElement("moxi-ui-spark");
  spark.id = "kit-spark";
  spark.setAttribute("values", "1 3 2 5");
  const rail = document.createElement("moxi-ui-rail");
  rail.id = "kit-rail";
  for (const [idx, state] of ["done", "todo"].entries()) {
    const mark = document.createElement("moxi-ui-mark");
    mark.setAttribute("key", `m${idx}`);
    mark.setAttribute("state", state);
    mark.setAttribute("word", state);
    if (idx === 0) mark.setAttribute("settled", "");
    rail.append(mark);
  }
  wrap.append(meter, spark, rail);

  // Reading frame (desk + phone) and windowed reading frame.
  const frame = document.createElement("moxi-ui-frame");
  frame.id = "kit-frame";
  frame.setAttribute("back", "Items");
  frame.setAttribute("label", "Item one");
  const listSlot = document.createElement("div");
  listSlot.textContent = "List";
  const paneSlot = document.createElement("div");
  paneSlot.slot = "pane";
  const md = document.createElement("moxi-ui-markdown");
  md.id = "kit-md";
  md.setAttribute("show-contents", "");
  md.text = [
    "# Heading",
    "",
    "Paragraph with `inline` code.",
    "",
    "```py",
    "x = 1",
    "```",
    "",
    "> A quoted line.",
    "",
    "---",
    "",
    "| Col A | Col B |",
    "| --- | --- |",
    "| val 1 | val 2 |",
  ].join("\\n");
  paneSlot.append(md);
  frame.append(listSlot, paneSlot);
  wrap.append(frame);

  const winFrame = document.createElement("moxi-ui-frame");
  winFrame.id = "kit-frame-windowed";
  winFrame.setAttribute("open", "");
  const winPane = document.createElement("div");
  winPane.slot = "pane";
  winPane.textContent = "Windowed";
  winFrame.append(winPane);
  wrap.append(winFrame);

  // Popover anchored to a button.
  const anchor = document.createElement("button");
  anchor.id = "kit-anchor";
  anchor.type = "button";
  anchor.textContent = "Anchor";
  const pop = document.createElement("moxi-ui-popover");
  pop.id = "kit-popover";
  pop.setAttribute("label", "Details");
  pop.textContent = "Popover content";
  wrap.append(anchor, pop);

  panel.replaceChildren(wrap);
  winFrame.setAttribute("windowed", "");
  form.setError("bad", "must be a number");
  frame.show();
  pop.anchor = anchor;
}"""

_JS_SHOW_TOAST = """async () => {
  const client = await import("/m/ui/client.js");
  window.__toastHandle = client.toast("Saved `item`.", { label: "Undo", run: () => {} });
}"""

_JS_OPEN_CONFIRM = """() => {
  const sheet = document.createElement("moxi-ui-confirm");
  sheet.id = "kit-confirm";
  document.body.append(sheet);
  window.__confirmPromise = sheet.ask(
    {
      title: "Apply change",
      lines: [
        "Plain line.",
        { text: "old line", mark: "removed" },
        { text: "new line", mark: "added" },
      ],
      body: { key: "value" },
    },
    () => new Promise(() => {}),
  );
}"""


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_shell_and_kit_elements_borders(ui_page, theme, mode, colour_set):
    ui_page.clock.install()
    ui_page.evaluate(_JS_MOUNT_KIT)
    # Move past one toast lifetime; each width must create the toast it reads.
    ui_page.clock.fast_forward(6_100)
    # Unhide shell's band and message bands to inspect their edges.
    ui_page.evaluate("""() => {
      for (const id of ["moxi-pages", "moxi-notice", "moxi-status", "moxi-band"]) {
        const node = document.getElementById(id);
        node.hidden = false;
        if (!node.textContent.trim()) node.textContent = "Message";
      }
    }""")

    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        tag = f"{colour_set}@{width}"

        # Shell document surfaces (shell.css).
        # One edge between each two neighbours: each shows its bottom edge alone.
        _assert_edges(ui_page.locator(".moxi-top"), {"bottom": ("1px", "solid", "border")}, label=f"moxi-top {tag}")
        _assert_edges(ui_page.locator("#moxi-pages"), {"bottom": ("1px", "solid", "border-strong")},
                      label=f"moxi-pages {tag}")
        for band_id in ("moxi-notice", "moxi-status", "moxi-band"):
            _assert_edges(ui_page.locator(f"#{band_id}"),
                          {"bottom": ("1px", "solid", "border")},
                          label=f"{band_id} {tag}")
        for ground in (".moxi-panel", "body", "#moxi-shell"):
            _assert_edges(ui_page.locator(ground), {}, label=f"{ground} {tag}")

        # Form (<moxi-ui-form>).
        form = ui_page.locator("#kit-form")
        _assert_edges(form.locator(".field").first, {"bottom": ("1px", "solid", "border")},
                      label=f"form .field {tag}")
        _assert_edges(form.locator("input[data-control=alpha]"), _all_sides("border-strong"),
                      label=f"form input {tag}")
        _assert_edges(form.locator("input[data-control=bad]"), _all_sides("error"),
                      label=f"form invalid input {tag}")
        _assert_edges(form.locator("select[data-control=choice]"), _all_sides("border-strong"),
                      label=f"form select {tag}")
        _assert_edges(form.locator("textarea[data-control=cfg]"), _all_sides("border-strong"),
                      label=f"form textarea {tag}")
        _assert_edges(form.locator("button:not(.submit)").first, _all_sides("border-strong"),
                      label=f"form button {tag}")
        _assert_edges(form.locator("button.submit"), _all_sides("accent"),
                      label=f"form submit {tag}")
        _assert_edges(form.locator(".toggle"), {"left": ("2px", "solid", "border")},
                      label=f"form .toggle {tag}")
        _assert_edges(form.locator(".badge"), _all_sides("border"), label=f"form .badge {tag}")

        # Popover (<moxi-ui-popover>).
        _assert_edges(ui_page.locator("#kit-popover"), _all_sides("border-strong"),
                      label=f"popover {tag}")

        # Kit rows (<moxi-ui-row>, three rows in one list).
        _assert_bottom_dividers(ui_page.locator("#kit-rows > moxi-ui-row"), label=f"moxi-ui-row {tag}")

        # Segmented switch (<moxi-ui-switch>).
        _assert_edges(ui_page.locator("#kit-switch"), _all_sides("border"), label=f"switch {tag}")
        _assert_edges(ui_page.locator("#kit-switch moxi-ui-segment[value=a]"), _all_sides("accent"),
                      label=f"switch chosen {tag}")
        _assert_edges(ui_page.locator("#kit-switch moxi-ui-segment[value=b]"),
                      _all_sides("rgba(0, 0, 0, 0)"), label=f"switch unchosen {tag}")

        # On/off switch (<moxi-ui-toggle>): off, on, and on in the danger tone.
        _assert_edges(ui_page.locator("#kit-toggle"), _all_sides("text-dim"), label=f"toggle {tag}")
        _assert_edges(ui_page.locator("#kit-toggle-on"), _all_sides("text"), label=f"toggle on {tag}")
        _assert_edges(ui_page.locator("#kit-toggle-danger"), _all_sides("danger"), label=f"toggle danger {tag}")

        # Tabs (<moxi-ui-tabs>, three tabs with the second selected).
        tabs = ui_page.locator("#kit-tabs")
        strip = tabs.locator(".strip")
        for idx in range(3):
            tab_el = ui_page.locator(f"#kt-{idx}").locator(".tab")
            info = _assert_edges(tab_el, {
                "top": ("1px", "solid", "border"),
                "left": ("1px", "solid", "border"),
                "right": ("1px", "solid", "border"),
            }, label=f"tab[{idx}] {tag}")
            if idx == 1:
                assert info["background"] == _token_in_doc(ui_page, "bg"), (tag, info["background"])
        accent = _token_in_doc(ui_page, "accent")
        bar_bg = ui_page.locator("#kt-1").locator(".cell").evaluate(
            "(node) => getComputedStyle(node, '::after').backgroundColor")
        assert bar_bg == accent, (tag, bar_bg, accent)

        # Hide #moxi-pages while taking the tab strip screenshot clip so the overlay band
        # doesn't cover the strip at the top of the panel.
        ui_page.evaluate("() => { document.getElementById('moxi-pages').hidden = true; }")
        # Centre the strip at a whole-pixel scroll offset before waiting for it to settle.
        strip.evaluate("""(el) => {
          const box = el.getBoundingClientRect();
          window.scrollTo(0, Math.round(window.scrollY + box.top - (window.innerHeight - box.height) / 2));
        }""")
        boxes, clip, row_pixels = _capture_still_strip(
            ui_page, strip, lambda: tabs.evaluate(_JS_TAB_BOXES), _tab_strip_clip,
            label=f"tab strip {tag}")
        strip_box, *tab_boxes = boxes
        clip_x, clip_y = clip["x"], clip["y"]
        want_bg = _rgb_tuple(_token_in_doc(ui_page, "bg"))
        want_border = _rgb_tuple(_token_in_doc(ui_page, "border"))
        # 4 px inside the selected tab's left edge: clear of the accent bar (8 px in).
        sel_x = int(round(tab_boxes[1]["x"])) + 4 - clip_x
        assert row_pixels[sel_x] == want_bg, (
            f"selected tab open bottom {tag}: pixel at +{sel_x} (clip_y={clip_y}, box={strip_box}) "
            f"is {row_pixels[sel_x]}, want bg {want_bg}")
        for idx in (0, 2):
            mid_x = int(round(tab_boxes[idx]["x"] + tab_boxes[idx]["width"] / 2)) - clip_x
            assert row_pixels[mid_x] == want_border, (
                f"unselected tab[{idx}] bottom {tag}: pixel at +{mid_x} (clip_y={clip_y}, box={strip_box}) "
                f"is {row_pixels[mid_x]}, want border {want_border}")
        ui_page.evaluate("() => { document.getElementById('moxi-pages').hidden = false; }")

        # Closable tab gap separator and closable tab edges.
        gap_style = ui_page.locator("#ktc-1").locator(".cell").evaluate("""(node) => {
          const cs = getComputedStyle(node, "::before");
          return { width: cs.width, background: cs.backgroundColor };
        }""")
        assert gap_style["width"] == "1px" and gap_style["background"] == _token_in_doc(ui_page, "border"), (
            tag, gap_style)
        _assert_edges(ui_page.locator("#ktc-1").locator(".tab"), {
            "top": ("1px", "solid", "border"),
            "left": ("1px", "solid", "border"),
            "right": ("1px", "solid", "border"),
        }, label=f"closable tab {tag}")

        # Marks: meter, spark, rail.
        meter_info = _assert_edges(ui_page.locator("#kit-meter").locator(".bar"), {},
                                   label=f"meter .bar {tag}")
        assert meter_info["background"] == _token_in_doc(ui_page, "track"), (tag, meter_info)
        _assert_edges(ui_page.locator("#kit-spark"), {}, label=f"spark {tag}")
        _assert_edges(ui_page.locator("#kit-spark").locator("svg"), {}, label=f"spark svg {tag}")
        _assert_edges(ui_page.locator("#kit-rail"), {}, label=f"rail {tag}")

        # Toast (<moxi-ui-toasts>).
        ui_page.evaluate(_JS_SHOW_TOAST)
        toast_el = ui_page.locator("moxi-ui-toasts .toast")
        _assert_edges(toast_el, _all_sides("border"), label=f"toast {tag}")
        _assert_edges(toast_el.locator("button"), {}, label=f"toast button {tag}")
        ui_page.evaluate("() => window.__toastHandle.close()")

        # Reading frame (<moxi-ui-frame>).
        pane = ui_page.locator("#kit-frame").locator(".pane")
        if width == 1280:
            _assert_edges(pane, {"left": ("1px", "solid", "border-strong")}, label=f"frame .pane {tag}")
        else:
            _assert_edges(pane, {}, label=f"frame .pane {tag}")
        _assert_edges(ui_page.locator("#kit-frame").locator(".back"), {}, label=f"frame .back {tag}")
        _assert_edges(ui_page.locator("#kit-frame-windowed").locator(".pane"), {},
                      label=f"windowed frame .pane {tag}")

        # Markdown reader (<moxi-ui-markdown>).
        md = ui_page.locator("#kit-md")
        _assert_edges(md.locator("pre"), _all_sides("border"), label=f"markdown pre {tag}")
        _assert_edges(md.locator("pre code"), {}, label=f"markdown pre code {tag}")
        _assert_edges(md.locator("p code"), _all_sides("border"), label=f"markdown inline code {tag}")
        _assert_edges(md.locator("th").first, _all_sides("border"), label=f"markdown th {tag}")
        _assert_edges(md.locator("td").first, _all_sides("border"), label=f"markdown td {tag}")
        _assert_edges(md.locator("blockquote"), {"left": ("3px", "solid", "border-strong")},
                      label=f"markdown blockquote {tag}")
        _assert_edges(md.locator("hr"), {"top": ("1px", "solid", "border")}, label=f"markdown hr {tag}")
        _assert_edges(md.locator(".toc button").first, {}, label=f"markdown .toc button {tag}")

        # Confirm sheet (<moxi-ui-confirm>), opened and closed cleanly per width.
        ui_page.evaluate(_JS_OPEN_CONFIRM)
        confirm = ui_page.locator("#kit-confirm")
        expect(confirm.locator("dialog")).to_be_visible()
        _assert_edges(confirm.locator("dialog"), _all_sides("border-strong"), label=f"confirm dialog {tag}")
        _assert_edges(confirm.locator("pre"), _all_sides("border"), label=f"confirm pre {tag}")
        _assert_edges(confirm.locator(".change"), _all_sides("border"), label=f"confirm .change {tag}")
        _assert_edges(confirm.locator(".change > div").first, {}, label=f"confirm .change line {tag}")
        _assert_edges(confirm.locator("button:not(.go)"), _all_sides("border-strong"),
                      label=f"confirm cancel {tag}")
        _assert_edges(confirm.locator("button.go"), _all_sides("accent"), label=f"confirm go {tag}")
        confirm.locator("button:not(.go)").click()
        expect(confirm).to_have_count(0)


# --- 2. Home and Health row --------------------------------------------------------------

_FAKE_CHECKS_ROWS = [
    {"module": "ui", "name": "check-one", "state": "fail", "detail": "First issue", "fix": "moxi fix 1"},
    {"module": "ui", "name": "check-two", "state": "fail", "detail": "Second issue", "fix": "moxi fix 2"},
    {"module": "ui", "name": "check-three", "state": "warn", "detail": "Third issue", "fix": "moxi fix 3"},
]


@pytest.fixture(scope="module")
def ui_only_shell(ui_shells, tmp_path_factory):
    home_dir = tmp_path_factory.mktemp("ui-only-borders")
    state_dir = TestShell(home_dir).state_dir("ui")
    state_dir.mkdir(parents=True, exist_ok=True)
    run = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "rows": _FAKE_CHECKS_ROWS, "error": None}
    (state_dir / CHECKS_FILE).write_text(json.dumps(run))
    leave_out = [found.name for found in modules.scan() if found.name != "ui"]
    return ui_shells(home=home_dir, leave_out=leave_out)


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_home_and_health_borders(ui_only_shell, ui_contexts, theme, mode, colour_set):
    page = ui_contexts(ui_only_shell).pages[0]
    page.goto("/m/ui/")
    home = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    health_entry = home.locator(".entry[data-row='ui.health']")
    health_row_btn = health_entry.locator("button.row")
    expect(health_row_btn).to_be_visible()

    # Closed row first, then open it to inspect .seat, three .check rows, and .foot.
    for width in WIDTHS:
        _set_view(page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        _assert_edges(home.locator(".spot"), {}, label=f"home .spot {tag}")
        _assert_edges(home.locator(".rows"), {"top": ("1px", "solid", "border")}, label=f"home .rows {tag}")
        _assert_edges(health_row_btn, {"bottom": ("1px", "solid", "border")}, label=f"home .row {tag}")

    health_row_btn.click()
    health = health_entry.locator("moxi-ui-health")
    expect(health.locator(".check")).to_have_count(3)
    for width in WIDTHS:
        _set_view(page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        _assert_edges(health_entry.locator(".seat"), {"bottom": ("1px", "solid", "border")},
                      label=f"home .seat {tag}")
        _assert_top_dividers(health.locator(".check"), label=f"health .check {tag}")
        _assert_edges(health.locator(".foot"), {"top": ("1px", "solid", "border")},
                      label=f"health .foot {tag}")


# --- 3. Modules page and Servers block ---------------------------------------------------

_FAKE_SERVERS = {
    "servers": [
        {"module": "alpha", "state": "running", "pid": 1001, "version": "0.1.0", "transport": "unix",
         "starts": 1, "crashes": 0},
        {"module": "beta", "state": "draining", "pid": 1002, "version": "0.1.0", "transport": "unix",
         "starts": 2, "crashes": 0},
        {"module": "gamma", "state": "failed", "starts": 3, "crashes": 0, "failed_in_row": 3,
         "last_exit": 1},
        {"module": "delta", "state": "idle", "starts": 0, "crashes": 0},
    ],
}


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_modules_page_and_servers_borders(ui_only_shell, ui_contexts, theme, mode, colour_set):
    page = ui_contexts(ui_only_shell).pages[0]
    page.goto("/m/ui/modules/ui/components")
    view = page.locator("#moxi-panel > moxi-ui-page moxi-ui-modules")
    ui_row = view.locator(".item[data-module='ui']")
    expect(ui_row).to_have_attribute("data-open", "true")

    # Wait for the servers block's first SSE snapshot, then populate all four state tones (ok, warn, fail, none).
    servers = ui_row.locator(".blocks section[data-block='ui.servers'] moxi-ui-servers")
    expect(servers).to_be_attached()
    expect(servers.locator("p, ul").first).not_to_have_text("Waiting for the shell…")
    servers.evaluate("(node, data) => { node.value = data; }", _FAKE_SERVERS)
    expect(servers.locator("li[data-module='alpha']")).to_be_visible()
    expect(servers.locator("li")).to_have_count(4)

    for width in WIDTHS:
        _set_view(page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        # Health's line and Installed's table each in one box; the table's labels and each
        # row but the last end on a line; an opened row draws no edge of its own.
        _assert_edges(view.locator("[data-group=health] .moxi-box"), _all_sides("border-strong"),
                      label=f"modules health box {tag}")
        installed = view.locator("[data-group=installed] .moxi-box")
        _assert_edges(installed, _all_sides("border-strong"), label=f"modules installed box {tag}")
        _assert_edges(installed.locator(".moxi-labels"), {"bottom": ("1px", "solid", "border-strong")},
                      label=f"modules labels {tag}")
        rows = installed.locator("moxi-ui-row.item")
        count = rows.count()
        assert count >= 1, f"modules rows {tag}"
        for idx in range(count - 1):
            _assert_edges(rows.nth(idx), {"bottom": ("1px", "solid", "border")}, label=f"modules row[{idx}] {tag}")
        _assert_edges(rows.nth(count - 1), {}, label=f"modules last row {tag}")
        _assert_edges(ui_row.locator(".det"), {}, label=f"modules opened row {tag}")

        # Servers block: top/right/bottom 1 px border-strong, left 3 px state colour or border-strong.
        for mod, left_token in (("alpha", "ok"), ("beta", "warn"), ("gamma", "error"), ("delta", "border-strong")):
            _assert_edges(servers.locator(f"li[data-module='{mod}']"), {
                "top": ("1px", "solid", "border-strong"),
                "right": ("1px", "solid", "border-strong"),
                "bottom": ("1px", "solid", "border-strong"),
                "left": ("3px", "solid", left_token),
            }, label=f"servers li[{mod}] {tag}")


_JS_MOUNT_OPEN_LAST_ROW = """async () => {
  const client = await import("/m/ui/client.js");
  const host = document.createElement("div");
  host.id = "kit-open-last";
  const root = host.attachShadow({ mode: "open" });
  const tint = new CSSStyleSheet();
  tint.replaceSync("moxi-ui-row[open] { background: var(--moxi-selected-soft); }");
  root.adoptedStyleSheets = [client.kitStyles, tint];
  const box = document.createElement("div");
  box.className = "moxi-box";
  const table = document.createElement("div");
  table.className = "moxi-table";
  table.setAttribute("role", "table");
  table.style.setProperty("--moxi-row-columns", "minmax(0, 1fr) 120px");
  const labels = document.createElement("div");
  labels.className = "moxi-labels";
  labels.setAttribute("role", "row");
  for (const word of ["Item", "Kind"]) {
    const head = document.createElement("div");
    head.setAttribute("role", "columnheader");
    head.textContent = word;
    labels.append(head);
  }
  table.append(labels);
  for (const name of ["first", "last"]) {
    const row = document.createElement("moxi-ui-row");
    row.setAttribute("layout", "table");
    row.setAttribute("toggles", "");
    for (const text of [name, "skill"]) {
      const cell = document.createElement("div");
      cell.slot = "cell";
      cell.textContent = text;
      row.append(cell);
    }
    const opened = document.createElement("div");
    opened.textContent = `What ${name} does.`;
    row.append(opened);
    table.append(row);
  }
  table.lastElementChild.setAttribute("open", "");
  box.append(table);
  root.append(box);
  document.getElementById("moxi-panel").replaceChildren(host);
}"""

_JS_CORNER_PIXELS = """(el) => {
  const box = el.shadowRoot.querySelector(".moxi-box").getBoundingClientRect();
  const left = Math.ceil(box.left) + 1;
  const right = Math.floor(box.right) - 2;
  return {
    top_left: { x: left, y: Math.ceil(box.top) + 1 },
    top_right: { x: right, y: Math.ceil(box.top) + 1 },
    bottom_left: { x: left, y: Math.floor(box.bottom) - 2 },
    bottom_right: { x: right, y: Math.floor(box.bottom) - 2 },
  };
}"""


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_an_open_last_row_keeps_the_boxs_bottom_corners_round(ui_page, theme, mode, colour_set):
    ui_page.evaluate(_JS_MOUNT_OPEN_LAST_ROW)
    host = ui_page.locator("#kit-open-last")
    last = host.locator("moxi-ui-row").nth(1)
    expect(last).to_have_attribute("open", "")
    expect(last.get_by_text("What last does.")).to_be_visible()
    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        fill = _rgb_tuple(last.evaluate("(el) => getComputedStyle(el).backgroundColor"))
        # A pixel just inside the box's edge at each corner: outside the corner's arc, so
        # the ground shows there, at the bottom as at the top, and never the open row's tint.
        pixels = {}
        for _ in range(5):
            assert host.evaluate(_JS_WAIT_FOR_STILL_BOX, 2_000), f"{tag}: the box never stood still"
            points = host.evaluate(_JS_CORNER_PIXELS)
            pixels = {
                corner: _decode_png_strip(ui_page.screenshot(
                    clip={"x": point["x"], "y": point["y"], "width": 1, "height": 1}, timeout=3_000))[0]
                for corner, point in points.items()
            }
            if host.evaluate(_JS_CORNER_PIXELS) == points:
                break
        else:
            raise AssertionError(f"{tag}: the box never stood still through its screenshots")
        assert pixels["bottom_left"] != fill and pixels["bottom_right"] != fill, (tag, fill, pixels)
        assert pixels["bottom_left"] == pixels["top_left"], (tag, pixels)
        assert pixels["bottom_right"] == pixels["top_right"], (tag, pixels)


# --- 4. Settings page and Phones ---------------------------------------------------------

def _fake_settings_sections() -> dict[str, dict]:
    ui_items = [
        {"name": "plain.one", "label": "Plain one", "type": "string", "common": True,
         "value": "hello", "default": "hello"},
        {"name": "plain.two", "label": "Plain two", "type": "enum", "pick": True, "common": True,
         "values": ["north", "south"], "value": "north", "default": "north"},
        {"name": "plain.three", "label": "Plain three", "type": "bool", "common": True,
         "hurts": {"when": "on", "says": "Restarts things.", "confirm": "Turn on", "stays": False},
         "value": False, "default": False},
        {"name": "tags.list", "label": "Tags", "type": "list", "items": "string", "common": True,
         "value": ["alpha", "beta"], "default": []},
        {"name": "long.text", "label": "Long text", "type": "string", "common": True,
         "value": "first line\nsecond line", "default": ""},
        {"name": "lines.list", "label": "Lines list", "type": "list", "items": "string", "common": True,
         "value": ["line 1", "line 2", "line 3"], "default": []},
        {"name": "map.flags", "label": "Switch map", "type": "table", "switch_table": True, "common": True,
         "entries": [
             {"key": "map.flags.a", "name": "a", "value": False, "source": "default"},
             {"key": "map.flags.b", "name": "b", "value": False, "source": "default"},
             {"key": "map.flags.c", "name": "c", "value": False, "source": "default"},
         ]},
        {"name": "grid.rows", "label": "Grid rows", "type": "list", "common": True,
         "value": [
             {"Name": "one", "Command": "cmd 1"},
             {"Name": "two", "Command": "cmd 2"},
             {"Name": "three", "Command": "cmd 3"},
         ],
         "default": []},
        {"name": "extra.hidden", "label": "Extra setting", "type": "string", "group": "Extra",
         "value": "x", "default": "x"},
        {"name": "defaults.mode", "label": "Default mode", "type": "string",
         "table_title": "Custom table", "table_line": "Stored apart.", "table_file": "~/.config/moxi/custom.toml",
         "value": "fast", "default": "fast"},
        {"name": "gateway.enabled", "label": "Phone access", "type": "bool",
         "terminal": {"on": "moxi ui gateway enable", "off": "moxi ui gateway disable"},
         "value": True, "default": False},
        {"name": "gateway.port", "label": "Phone port", "type": "int",
         "value": 8461, "default": 8461},
    ]
    moxi_items = [
        {"name": "core.one", "label": "Plain core", "type": "string", "common": True,
         "value": "a", "default": "a"},
        {"name": "core.else", "label": "Plain elsewhere", "type": "string", "elsewhere": "Edit this on its page.",
         "value": "b", "default": "b"},
    ]
    ui_keys = [descriptor("ui", item) for item in ui_items]
    moxi_keys = [descriptor("moxi", item) for item in moxi_items]
    return {
        "ui": {"module": "ui", "file": "~/.config/moxi/ui.toml", "readonly": False, "error": None,
               "count": 5, "keys": ui_keys},
        "moxi": {"module": "moxi", "file": "~/.config/moxi/moxi.toml", "readonly": False, "error": None,
                 "count": 0, "keys": moxi_keys},
    }


_FAKE_GATEWAY_STATE = {
    "installed": True,
    "switch": True,
    "on": True,
    "host": "moxi.tail.ts.net",
    "port": 8461,
    "exposure": "tailnet",
    "reads_only": True,
    "problem": None,
}

_FAKE_DEVICES = {
    "devices": [
        {"id": "d1", "name": "Phone One", "created": 1793527200, "used": 1796032800,
         "passkey": True, "host": "moxi.tail.ts.net", "provider": "tailscale"},
        {"id": "d2", "name": "Phone Two", "created": 1793613600, "used": 1796036400,
         "passkey": True, "host": "moxi.tail.ts.net", "provider": "tailscale"},
        {"id": "d3", "name": "Phone Three", "created": 1793700000, "used": 1796040000,
         "passkey": False, "host": "moxi.tail.ts.net", "provider": "tailscale"},
    ],
}

_FAKE_LOG = {
    "rows": [{"at": "2026-11-30T12:00:00Z", "kind": "signin", "device": "d1", "detail": "Phone One"}],
    "signins": [{"device": "d1", "at": ["2026-11-30T12:00:00Z"]}],
}


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_settings_and_phones_borders(ui_page, theme, mode, colour_set):
    sections = _fake_settings_sections()

    def handle_settings(route):
        url = route.request.url
        mod = "ui" if "module=ui" in url else "moxi"
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "listed": ["moxi", "ui"],
            "error": None,
            "sections": [sections[mod]],
        }))

    ui_page.route("**/m/ui/api/settings*", handle_settings)
    ui_page.route("**/m/ui/api/gateway/state", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(_FAKE_GATEWAY_STATE)))
    ui_page.route("**/m/ui/api/gateway/devices", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(_FAKE_DEVICES)))
    ui_page.route("**/m/ui/api/gateway/pair", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"url": "https://moxi.tail.ts.net/pair#code123", "until": 4102444800})))
    ui_page.route("**/m/ui/api/gateway/log", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(_FAKE_LOG)))

    ui_page.goto("/m/ui/settings/ui")
    settings = ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-settings")
    expect(settings.locator(".set[data-key='grid.rows']")).to_be_visible()
    phones = settings.locator("moxi-ui-phones")
    expect(phones.locator(".dev[data-device]")).to_have_count(3)

    # Open the lines editor (three items) and inspect wide first, then open textarea later.
    lines_row = settings.locator(".set[data-key='lines.list']")
    lines_row.locator("[data-act=edit]").click()
    expect(lines_row.locator(".items .item")).to_have_count(3)

    # Open Activity log and Pair a phone in Phones.
    phones.locator(".act button").click()
    expect(phones.locator(".log")).to_be_visible()
    phones.locator("button[data-act=pair]").click()
    expect(phones.locator(".pair")).to_be_visible()
    # Open Revoke on the first phone so `.btn` (danger) and `.devc + .dev` both render.
    phones.locator(".dev[data-device='d1'] button[data-act=revoke]").click()
    expect(phones.locator(".devc .btn")).to_be_visible()

    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        tag = f"{colour_set}@{width}"

        # Layout & column dividers.
        # The header and the toolbar stand on space alone: the columns draw no edge.
        _assert_edges(settings.locator(".cols"), {}, label=f"settings .cols {tag}")
        if width == 1280:
            _assert_edges(settings.locator(".mods"), {}, label=f"settings .mods {tag}")
        else:
            _assert_edges(settings.locator(".mods"), {"bottom": ("1px", "solid", "border")},
                          label=f"settings .mods {tag}")
        # All changed's rule is its ::before, so its hover box keeps its own height.
        _assert_edges(settings.locator(".mods .total"), {}, label=f"settings .mods .total {tag}")

        # The rows in one box; a hairline between each two.
        _assert_edges(settings.locator("[data-part=rows]").first, _all_sides("border-strong"),
                      label=f"settings rows box {tag}")
        set_rows = settings.locator("[data-part=rows] > .set")
        _assert_edges(set_rows.nth(0), {}, label=f"settings .set[0] {tag}")
        _assert_edges(set_rows.nth(1), {"top": ("1px", "solid", "border")}, label=f"settings .set[1] {tag}")
        _assert_edges(set_rows.nth(2), {"top": ("1px", "solid", "border")}, label=f"settings .set[2] {tag}")

        # Switch map entries (three .entry rows).
        _assert_top_dividers(settings.locator(".entries .entry"), label=f"settings .entry {tag}")

        # Lines list items (three .item rows; "Add a line" span after them has no top edge).
        _assert_top_dividers(lines_row.locator(".items .item"), label=f"settings .items .item {tag}")
        _assert_edges(lines_row.locator(".items > span"), {}, label=f"settings lines add {tag}")

        # Grid table (header row + three body rows) and a five-pixel column in a gap.
        table = settings.locator(".set[data-key='grid.rows'] .table")
        trows = table.locator("[role=row]")
        expect(trows).to_have_count(4)
        _assert_bottom_dividers(trows, label=f"settings .table row {tag}")
        # Centre the table at whole-pixel scroll offsets before taking the screenshot.
        table.evaluate("""(el) => {
          el.scrollIntoView({ block: 'center' });
          for (let node = el.parentElement; node; node = node.parentElement) {
            node.scrollTop = Math.round(node.scrollTop);
          }
          window.scrollTo(Math.round(window.scrollX), Math.round(window.scrollY));
        }""")
        boxes, clip, gap_pixels = _capture_still_strip(
            ui_page, table, lambda: table.evaluate(_JS_TABLE_BOXES), _table_gap_clip,
            label=f"settings table column gap {tag}")
        _, _, r0, r1 = boxes
        assert abs(r1["y"] - (r0["y"] + r0["height"])) <= 0.5, (tag, r0, r1)
        gap_x, line_y = clip["x"], clip["y"] + 2
        want_border = _rgb_tuple(_token_in_doc(ui_page, "border"))
        matches = [idx for idx, pixel in enumerate(gap_pixels) if pixel == want_border]
        assert len(matches) == 1 and matches[0] in (1, 2, 3), (
            f"settings table column gap {tag}: (gap_x={gap_x}, line_y={line_y}, r0={r0}) "
            f"got {gap_pixels}, want {want_border} once within one pixel of line_y")

        # Controls: text input, pick select, switch, token, wide, section dividers, save, find.
        # Fields and picks take the kit's field edge, as <moxi-ui-form>'s do.
        _assert_edges(settings.locator("input[data-control='plain.one']"), _all_sides("border-strong"),
                      label=f"settings .fld {tag}")
        _assert_edges(settings.locator(".pick select.fld"), _all_sides("border-strong"),
                      label=f"settings .pick select.fld {tag}")
        _assert_edges(settings.locator("moxi-ui-toggle[data-control='plain.three']"), _all_sides("text-dim"),
                      label=f"settings moxi-ui-toggle {tag}")
        _assert_edges(settings.locator(".tok").first, _all_sides("border-strong"),
                      label=f"settings .tok {tag}")
        _assert_edges(settings.locator(".set[data-key='long.text'] .wide"), _all_sides("border"),
                      label=f"settings .wide {tag}")
        # A section's heading (Phone, a module's table) stands over its box with no edge;
        # More is the box's foot, over a stronger line.
        _assert_edges(settings.locator(".subh[data-group='phone']"), {}, label=f"settings .subh {tag}")
        _assert_edges(settings.locator(".more"), {"top": ("1px", "solid", "border-strong")},
                      label=f"settings .more {tag}")
        _assert_edges(settings.locator(".tblh"), {}, label=f"settings .tblh {tag}")
        # With nothing held the Save line is drawn quietly: its box's edge is clear.
        _assert_edges(settings.locator(".save"), _all_sides("rgba(0, 0, 0, 0)"),
                      label=f"settings .save {tag}")
        _assert_edges(settings.locator(".save .moxi-button"), _all_sides("border-strong"),
                      label=f"settings Save {tag}")
        _assert_edges(settings.locator(".find"), _all_sides("border-strong"), label=f"settings .find {tag}")

        # Focus search box: the outline shows it, the border stays.
        settings.locator(".find input").focus()
        _assert_edges(settings.locator(".find"), _all_sides("border-strong"),
                      label=f"settings .find focused {tag}")
        settings.locator(".find input").blur()

        # Phones rows, danger Revoke button, Activity divider, pair and log non-surfaces.
        devs = phones.locator(".dev[data-device]")
        _assert_top_dividers(devs, label=f"phones .dev {tag}")
        _assert_edges(phones.locator(".devc .btn"), _all_sides("danger"), label=f"phones .btn {tag}")
        _assert_edges(phones.locator(".act"), {"top": ("1px", "solid", "border")},
                      label=f"phones .act {tag}")
        _assert_edges(phones.locator(".pair"), {}, label=f"phones .pair {tag}")
        _assert_edges(phones.locator(".log"), {}, label=f"phones .log {tag}")

    # Open textarea.fld, make an unsaved edit (`.set.un .fld`, Save as the primary button),
    # confirm a hurting change (`.moxi-button.wn`), and search to cover found sections and `.aside`.
    settings.locator(".set[data-key='long.text'] [data-act=edit]").click()
    expect(settings.locator(".set[data-key='long.text'] textarea.fld")).to_be_visible()
    settings.locator("input[data-control='plain.one']").fill("updated")
    settings.locator("moxi-ui-toggle[data-control='plain.three']").click()
    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        _assert_edges(settings.locator(".set[data-key='long.text'] textarea.fld"), _all_sides("border-strong"),
                      label=f"settings textarea.fld {tag}")
        # A held change's field is edged a step darker than a field at rest.
        _assert_edges(settings.locator(".set.un input[data-control='plain.one']"), _all_sides("text-dim"),
                      label=f"settings .set.un .fld {tag}")
        _assert_edges(settings.locator(".save"), _all_sides("border-strong"),
                      label=f"settings .save held {tag}")
        _assert_edges(settings.locator(".save .moxi-primary"), _all_sides("accent"),
                      label=f"settings Save primary {tag}")

    # Press Save to open the hurting-change confirmation with `.moxi-button.wn`.
    settings.locator(".save .moxi-primary").click()
    expect(settings.locator(".save .moxi-button.wn")).to_be_visible()
    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        _assert_edges(settings.locator(".save .moxi-button.wn"), _all_sides("danger"),
                      label=f"settings .moxi-button.wn {tag}")
    # Go back, then discard pending edits so search and navigation proceed cleanly.
    settings.locator(".save .moxi-quiet").click()
    settings.locator(".save .moxi-quiet").click()

    # Search for "Plain" (matches both moxi and ui -> a section each, plus `core.else` -> `.aside`).
    find_input = settings.locator(".find input")
    find_input.fill("Plain")
    expect(settings.locator("[data-part=found] .moxi-section")).to_have_count(2)
    expect(settings.locator(".aside").first).to_be_visible()
    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        tag = f"{colour_set}@{width}"
        _assert_edges(settings.locator("[data-part=found] .moxi-section").nth(1), {},
                      label=f"settings found section {tag}")
        _assert_edges(settings.locator("[data-part=found] .rows").first, _all_sides("border-strong"),
                      label=f"settings found rows box {tag}")
        _assert_edges(settings.locator(".aside").first, {"top": ("1px", "solid", "border")},
                      label=f"settings .aside {tag}")

    # Failed read state (a failure notice with Try again) and the foot of an empty module.
    ui_page.unroute("**/m/ui/api/settings*")
    ui_page.route("**/m/ui/api/settings*", lambda route: route.fulfill(
        status=500, content_type="application/json", body=json.dumps({"error": "boom"})))
    ui_page.goto("/m/ui/settings")
    failed = ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-settings [data-part=failed]")
    expect(failed.get_by_role("button", name="Try again")).to_be_visible()
    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        _assert_edges(failed, _all_sides("border-strong"), label=f"settings failed notice {colour_set}@{width}")
        _assert_edges(failed.locator(".moxi-button"), _all_sides("border-strong"),
                      label=f"settings Try again {colour_set}@{width}")

    ui_page.unroute("**/m/ui/api/settings*")
    ui_page.route("**/m/ui/api/settings*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({
            "listed": ["moxi"],
            "error": None,
            "sections": [{"module": "moxi", "file": "~/.config/moxi/moxi.toml", "readonly": False,
                          "error": None, "count": 0, "keys": []}],
        })))
    ui_page.goto("/m/ui/settings")
    foot = ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-settings .foot")
    expect(foot).to_be_visible()
    for width in WIDTHS:
        _set_view(ui_page, theme, mode, width)
        _assert_edges(foot, {}, label=f"settings .foot {colour_set}@{width}")


# --- 5. Gateway sign-in / pairing page ---------------------------------------------------

@pytest.mark.parametrize(("mode", "colour_set"), [("light", "plain-day"), ("dark", "plain-night")])
def test_gateway_page_borders(ui_contexts, mode, colour_set):
    page = ui_contexts(color_scheme=mode).pages[0]
    page.route("**/pair", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=web_file("pair.html")))
    page.route("**/pair.js", lambda route: route.fulfill(
        status=200, content_type="text/javascript; charset=utf-8", body=web_file("pair.js")))
    page.goto("/pair#fake-code")
    # This routed document comes without the shell's Cross-Origin-Opener-Policy, and Firefox
    # drops the scheme the landing page took when the page moves to it.
    page.emulate_media(color_scheme=mode)
    expect(page.locator("main")).to_be_visible()
    # Add an input, a plain button and the accent's button inside main to inspect the adopted
    # gateway stylesheet's rules.
    page.evaluate("""() => {
      const main = document.querySelector("main");
      const fld = document.createElement("input");
      fld.id = "gw-input";
      const btn = document.createElement("button");
      btn.id = "gw-button";
      btn.textContent = "Try again";
      const go = document.createElement("button");
      go.id = "gw-go";
      go.className = "go";
      go.textContent = "Continue";
      main.append(fld, btn, go);
    }""")
    want_border = _hex_rgb(TOKENS["border-strong"]["$extensions"]["moxi"]["sets"][colour_set])
    want_accent = _hex_rgb(TOKENS["accent"]["$extensions"]["moxi"]["sets"][colour_set])
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        for side in SIDES:
            fld_cs = page.locator("#gw-input").evaluate(
                "(el, s) => ({w: getComputedStyle(el)[`border-${s}-width`],"
                " st: getComputedStyle(el)[`border-${s}-style`],"
                " c: getComputedStyle(el)[`border-${s}-color`]})", side)
            assert fld_cs == {"w": "1px", "st": "solid", "c": want_border}, (colour_set, width, side, fld_cs)
            btn_cs = page.locator("#gw-button").evaluate(
                "(el, s) => ({w: getComputedStyle(el)[`border-${s}-width`],"
                " st: getComputedStyle(el)[`border-${s}-style`],"
                " c: getComputedStyle(el)[`border-${s}-color`]})", side)
            assert btn_cs == {"w": "1px", "st": "solid", "c": want_border}, (colour_set, width, side, btn_cs)
            go_cs = page.locator("#gw-go").evaluate(
                "(el, s) => ({w: getComputedStyle(el)[`border-${s}-width`],"
                " st: getComputedStyle(el)[`border-${s}-style`],"
                " c: getComputedStyle(el)[`border-${s}-color`]})", side)
            assert go_cs == {"w": "1px", "st": "solid", "c": want_accent}, (colour_set, width, side, go_cs)
