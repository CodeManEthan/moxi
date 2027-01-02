"""The browser checks every module runs on its own components: the contract check, the
360 px width check and the clipped-text check (`check_clipped`, which raises on what
`read_clipped` finds); the shots a render test takes of its page (`shoot_page`, with
`shot_height` and `shot_stem`, and `FixedText`, the text it writes in one form); the two helpers a test uses to read back what its page
copied, `ready_copying` and `copied`, in any engine; `press`, the click that waits until
no read that decides the page's layout is out (`settled`); and `tab`, the key a keyboard
user of the page's engine and system presses to move the focus on or back.

The checks take a Playwright page (the sync API) already on the shell's document, signed
in (`TestShell.sign_in`). They call only the page's own methods, so this module imports
nothing of Playwright. A failed check raises `AssertionError` saying what was wrong.
"""

from __future__ import annotations

import hashlib
import math
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import WAIT_MS

#: The width every page and component lays out down to, in CSS px.
PHONE_WIDTH = 360
#: The widths, in CSS px, the clipped-text check reads a page at: three desk widths and a
#: phone's.
CLIP_WIDTHS = (1280, 1440, 1920, 390)
#: The largest share of an element's text an ellipsis or a line clamp may hide before the
#: clipped-text check counts the element as cut off.
ELLIPSIS_SHARE = 0.25
#: The most tiles, each a viewport high, one shot of a page is taken in; a longer page is
#: shot to that depth and marked cut.
SHOT_TILES = 3
_SHOT_TAKES = 4
#: The most characters of a page's name a shot's file name keeps (`shot_stem`).
STEM_CHARS = 60
#: A run of characters a shot's file name may not hold: any outside `[A-Za-z0-9._-]`.
_STEM_OUTSIDE = re.compile(r"[^A-Za-z0-9._-]+")
#: The shell's button that shows and hides its band of pages, and the band.
_BAND_BUTTON = "#moxi-pages-button"
_BAND = "#moxi-pages"
#: Milliseconds a placed component has to render into its shadow root.
RENDER_MS = WAIT_MS
#: Milliseconds a rendered component has to show each token it takes in a colour, unless
#: the check is given its own: a part drawn from data (a pushed topic's first value) comes
#: after the first render.
TOKEN_MS = WAIT_MS
#: Seconds with no new request after which a component is taken to have settled.
QUIET_S = 0.3
#: The longest a component is given to settle, in seconds.
SETTLE_S = 3.0
#: The shell's push channel, which `subscribe` reaches through.
PUSH_PATH = "/m/ui/api/push"
#: The attribute `client.js` keeps on the page root (the shell's `#moxi-panel`) while reads
#: that decide the page's layout are out: their count. It is gone when none is.
READING_MARK = "data-reading"
#: Milliseconds between two looks at the mark while a read is out.
_LOOK_MS = 20
_READING = ("() => (document.getElementById('moxi-panel') ?? document.documentElement)"
            f".getAttribute('{READING_MARK}')")
#: Resolves once the page has drawn the frame after the next one, so every media query
#: listener due for a viewport set before it has run.
_NEXT_FRAME = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"

# The colour properties a token can reach: a component that takes a token shows it in one
# of these somewhere in its shadow tree.
_COLOURS = ["color", "background-color", "background-image", "border-top-color",
            "border-right-color", "border-bottom-color", "border-left-color",
            "outline-color", "text-decoration-color", "box-shadow", "fill", "stroke"]
_PROBES = ("rgb(1, 2, 3)", "rgb(250, 251, 252)")

_JS_WALK = """
function* tree(root) {
  for (const node of root.querySelectorAll("*")) {
    yield node;
    if (node.shadowRoot) yield* tree(node.shadowRoot);
  }
}
function* walk(element) {
  yield element;
  if (element.shadowRoot) yield* tree(element.shadowRoot);
  yield* tree(element);
}
const frames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
"""

_JS_PLACE = """async ([module, name, attrs, mark]) => {
  const client = await import("/m/ui/client.js");
  const host = document.createElement("div");
  host.dataset.moxiCheck = mark;
  (document.getElementById("moxi-panel") ?? document.body).append(host);
  const before = {sheets: document.styleSheets.length,
                  adopted: document.adoptedStyleSheets.length};
  let element;
  try {
    element = await client.place(host, module, name, attrs);
  } catch (err) {
    host.remove();
    return {error: String(err)};
  }
  if (element === null) {
    host.remove();
    return {placed: false};
  }
  window.__moxiChecks = window.__moxiChecks ?? {};
  window.__moxiChecks[mark] = {host, element, before};
  return {placed: true, tag: element.localName};
}"""

_JS_RENDERED = """(mark) => {
  const element = window.__moxiChecks[mark].element;
  return element.shadowRoot !== null && element.shadowRoot.querySelector("*") !== null;
}"""

_JS_SHAPE = """(mark) => {
  const {element, before} = window.__moxiChecks[mark];
  return {
    open: element.shadowRoot !== null,
    defined: customElements.get(element.localName) !== undefined,
    sheets: document.styleSheets.length - before.sheets,
    adopted: document.adoptedStyleSheets.length - before.adopted,
  };
}"""

_JS_TOKEN = _JS_WALK + """
const colours = (element, names) => [...walk(element)].map((node) => {
  const style = getComputedStyle(node);
  return names.map((name) => style.getPropertyValue(name)).join("|");
}).join("\\n");
return async ([mark, token, probes, names]) => {
  const {host, element} = window.__moxiChecks[mark];
  const seen = [];
  for (const probe of probes) {
    host.style.setProperty(`--moxi-${token}`, probe);
    await frames();
    seen.push(colours(element, names));
  }
  host.style.removeProperty(`--moxi-${token}`);
  return seen[0] !== seen[1];
};
"""

# Records, for every fetch the page starts from now on, its address, the call stack that
# started it, and the name of every custom element then inside a placed component (through
# shadow roots), so a request can be told to come from another module's script already in
# the page (Home's rows, say) rather than from the component placed or an element it placed
# in turn. `api()` in client.js reaches `fetch` without a wait, so the stack names the
# script that asked.
_JS_WATCH_FETCHES = """() => {
  if (window.__moxiCheckFetches) return;
  const seen = window.__moxiCheckFetches = [];
  const fetched = window.fetch;
  const inside = () => {
    const tags = new Set();
    const go = (root) => {
      for (const el of root.querySelectorAll("*")) {
        if (el.localName.includes("-")) tags.add(el.localName);
        if (el.shadowRoot) go(el.shadowRoot);
      }
    };
    for (const host of document.querySelectorAll("[data-moxi-check]")) go(host);
    return [...tags];
  };
  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    seen.push([new URL(url, location.href).href, String(new Error().stack ?? ""), inside()]);
    if (seen.length > 500) seen.splice(0, seen.length - 500);
    return fetched.call(this, input, init);
  };
}"""

_JS_FETCHES = "() => window.__moxiCheckFetches ?? []"

_JS_REMOVE = """(mark) => {
  const check = window.__moxiChecks?.[mark];
  if (check) { check.host.remove(); delete window.__moxiChecks[mark]; }
}"""

_JS_NODES = """
const name = (node) => {
  let text = node.localName;
  if (node.id) text += "#" + node.id;
  if (typeof node.className === "string" && node.className.trim())
    text += "." + node.className.trim().split(/\\s+/).join(".");
  const root = node.getRootNode();
  return root instanceof ShadowRoot ? `${name(root.host)} > ${text}` : text;
};
// The box a node lays out in: its slot when it is slotted, else its parent, else, at the
// top of a shadow tree, the tree's host.
const up = (node) => {
  if (node.assignedSlot) return node.assignedSlot;
  if (node.parentElement) return node.parentElement;
  const root = node.getRootNode();
  return root instanceof ShadowRoot ? root.host : null;
};
"""

_JS_WIDTH = _JS_WALK + _JS_NODES + """
// Whether a scroll container that ends inside the edge holds `node`, so scrolling it
// reaches the part past the edge. A box placed `absolute` is clipped only from its
// containing block up (taken as its nearest positioned ancestor); one placed `fixed` by
// none of them. A box on the way with `overflow` hidden or clip that `node` passes cuts it
// off, and no scrolling above reaches the cut part.
const held = (node, width) => {
  let position = getComputedStyle(node).position;
  for (let box = up(node); box; box = up(box)) {
    const style = getComputedStyle(box);
    const clips = position === "fixed" ? false
      : position === "absolute" ? style.position !== "static" : true;
    if (!clips) continue;
    if ((style.overflowX === "hidden" || style.overflowX === "clip")
        && node.getBoundingClientRect().right > box.getBoundingClientRect().right + 0.5) return false;
    if ((style.overflowX === "auto" || style.overflowX === "scroll")
        && box.getBoundingClientRect().right <= width + 0.5) return true;
    position = style.position;
  }
  return false;
};
return async () => {
  await frames();
  const width = window.innerWidth;
  const wide = [...walk(document.documentElement)]
    .filter((node) => node.getBoundingClientRect().right > width + 0.5 && !held(node, width))
    .slice(0, 8).map((node) => `${name(node)} (right edge ${Math.round(node.getBoundingClientRect().right)})`);
  return {width, scroll: document.documentElement.scrollWidth, body: document.body.scrollWidth, wide};
};
"""

_JS_CLIPPED = _JS_WALK + _JS_NODES + """
const CONTROLS = "button, a[href], input:not([type=hidden]), select, textarea, "
  + "[role=button], [role=link], [role=tab], [role=checkbox], [role=switch]";
const OVERLAY_ROLES = new Set(["dialog", "alertdialog", "menu", "listbox", "tooltip", "status", "alert"]);
const SKIPPED = new Set(["script", "style", "template", "noscript", "title", "textarea", "option"]);
const short = (text) => {
  const one = text.replace(/\\s+/g, " ").trim();
  return one.length > 60 ? one.slice(0, 59) + "…" : one;
};
const seen = (element) => element.checkVisibility
  ? element.checkVisibility({ opacityProperty: true, visibilityProperty: true })
  : getComputedStyle(element).visibility !== "hidden";
// The boxes that can cut `element` off: its own (for its own text), then each one up that
// clips it. A box placed `absolute` is clipped only from its containing block up (taken as
// its nearest positioned ancestor); one placed `fixed` by none.
function* clippers(element, own) {
  if (own) yield element;
  let position = getComputedStyle(element).position;
  for (let box = up(element); box; box = up(box)) {
    const style = getComputedStyle(box);
    const clips = position === "fixed" ? false : position === "absolute" ? style.position !== "static" : true;
    if (!clips) continue;
    yield box;
    position = style.position;
  }
}
// The part of a box that shows what it holds: its padding box, less any scroll bar.
const room = (box) => {
  const r = box.getBoundingClientRect();
  const left = r.left + box.clientLeft, top = r.top + box.clientTop;
  return { left, top, right: left + box.clientWidth, bottom: top + box.clientHeight,
           width: r.width, height: r.height };
};
const union = (rects) => {
  const all = [...rects].filter((r) => r.width > 0 && r.height > 0);
  if (!all.length) return null;
  return { left: Math.min(...all.map((r) => r.left)), right: Math.max(...all.map((r) => r.right)),
           top: Math.min(...all.map((r) => r.top)), bottom: Math.max(...all.map((r) => r.bottom)) };
};
const scrolls = (overflow) => overflow === "auto" || overflow === "scroll";
// The vertical extent a scroll box can show, in the coordinates of its current scroll.
const scrollRange = (box, style, shown) => {
  const horizontal = style.writingMode === "horizontal-tb";
  const inlineUp = (style.direction === "rtl") !== (style.writingMode === "sideways-lr");
  const flexReversed = style.display.endsWith("flex")
    && style.flexDirection === (horizontal ? "column-reverse" : "row-reverse");
  const upwards = (!horizontal && inlineUp) !== flexReversed;
  const extent = box.scrollHeight - box.clientHeight;
  const offset = box.scrollTop;
  return {
    top: shown.top - offset - (upwards ? extent : 0),
    bottom: shown.bottom - offset + (upwards ? 0 : extent),
  };
};
// How far `box` cuts `rect` off and what the next box up needs to contain.
const cutBy = (box, rect) => {
  const style = getComputedStyle(box);
  if (style.display === "inline" || style.display === "contents") return null;
  const across = style.overflowX !== "visible", scrollY = scrolls(style.overflowY);
  const down = scrollY || style.overflowY === "hidden" || style.overflowY === "clip";
  if (!across && !down) return null;
  const shown = room(box);
  const x = across ? Math.max(0, shown.left - rect.left) + Math.max(0, rect.right - shown.right) : 0;
  const outsideY = (range) => Math.max(0, range.top - rect.top) + Math.max(0, rect.bottom - range.bottom);
  let y = down ? outsideY(shown) : 0;
  let bounds = rect;
  if (scrollY && y > 0) {
    const remaining = outsideY(scrollRange(box, style, shown));
    // Use this box's scrollport for outer clips when scrolling can reach the part
    // outside, even at a fractional edge. Here the sideways check uses the element.
    if (remaining < y && remaining <= 1) bounds = shown;
    y = remaining;
  }
  return { style, shown, bounds, x: x > 1 ? x : 0, y: y > 1 ? y : 0 };
};
// The element `element` is drawn under at a point, through shadow roots.
const hitAt = (x, y) => {
  let root = document, hit = null;
  for (;;) {
    const next = root.elementFromPoint(x, y);
    if (!next || next === hit) return hit;
    hit = next;
    if (!next.shadowRoot) return hit;
    root = next.shadowRoot;
  }
};
const holds = (outer, inner) => {
  for (let node = inner; node; node = up(node)) if (node === outer) return true;
  return false;
};
const overlay = (layer) => {
  for (let node = layer; node; node = up(node)) {
    if (node.localName === "dialog" || node.hasAttribute("popover") || node.getAttribute("aria-modal") === "true"
        || OVERLAY_ROLES.has(node.getAttribute("role") ?? "")) return true;
    if (getComputedStyle(node).position === "fixed") return true;
  }
  return false;
};
// Whether a box paints a background, which hides what is under it.
const paints = (style) => style.backgroundImage !== "none"
  || !/^(transparent|rgba\\(.*,\\s*0\\))$/.test(style.backgroundColor);
// The layer drawn over `element` at a point, when one placed `absolute` that is no overlay
// covers it there with a background, its own or that of a box in it at the point; null when
// nothing does, or only an overlay, a layer with nothing painted there, or the flow does.
const coverAt = (element, x, y) => {
  const hit = hitAt(x, y);
  if (!hit || holds(element, hit) || holds(hit, element)) return null;
  let painted = false;
  for (let node = hit; node && !holds(node, element); node = up(node)) {
    const style = getComputedStyle(node);
    painted ||= paints(style);
    if (style.position === "fixed") return null;
    if (style.position === "absolute") return painted && !overlay(node) ? node : null;
  }
  return null;
};
return async (share) => {
  await frames();
  const width = window.innerWidth, height = window.innerHeight;
  const page = { left: 0, right: width };
  const found = new Map();
  const say = (element, what) => { if (!found.has(element)) found.set(element, `${name(element)} ${what}`); };
  const look = (element, rect, text, own) => {
    if (!rect) return;
    let bounds = rect;
    for (const box of clippers(element, own)) {
      const atBox = bounds;
      const cut = cutBy(box, atBox);
      if (!cut) continue;
      bounds = cut.bounds;
      if (!cut.x && !cut.y) continue;
      // A box a pixel or less across hides what it holds on purpose (a visually hidden label).
      if (cut.shown.width <= 1 || cut.shown.height <= 1) return;
      const ellipsis = cut.style.textOverflow === "ellipsis" && cut.x > 0 && cut.y === 0;
      const clamped = (cut.style.webkitLineClamp ?? "none") !== "none" && cut.y > 0 && cut.x === 0;
      if (ellipsis || clamped) {
        const hidden = ellipsis ? cut.x / (atBox.right - atBox.left) : cut.y / (atBox.bottom - atBox.top);
        if (hidden <= share) {
          // Outer boxes see the element's box once its own ellipsis or clamp hides text.
          if (box === element) {
            rect = element.getBoundingClientRect();
            bounds = rect;
          }
          continue;
        }
        say(element, `hides ${Math.round(hidden * 100)}% of "${short(text)}" under ${ellipsis ? "an ellipsis" : "a line clamp"} of ${name(box)}`);
        return;
      }
      const how = scrolls(cut.style.overflowX) || (cut.y > 0 && scrolls(cut.style.overflowY))
        ? "past the shown edge of the scroll box" : "cut off by the overflow of";
      say(element, `"${short(text)}" is ${how} ${name(box)} (${Math.round(cut.x)} px across, ${Math.round(cut.y)} px down)`);
      return;
    }
    if (rect.right > page.right + 1 || rect.left < page.left - 1) {
      say(element, `"${short(text)}" runs past the page's edge (${Math.round(rect.left)} to ${Math.round(rect.right)} px)`);
      return;
    }
    // What is drawn over it, at a few points of the part inside the window.
    const xs = [0.1, 0.5, 0.9].map((f) => rect.left + f * (rect.right - rect.left));
    const ys = [0.25, 0.75].map((f) => rect.top + f * (rect.bottom - rect.top));
    for (const y of ys) for (const x of xs) {
      if (x < 0 || x >= width || y < 0 || y >= height) continue;
      const layer = coverAt(element, x, y);
      if (layer) {
        say(element, `"${short(text)}" is covered by ${name(layer)}, placed absolute and no overlay`);
        return;
      }
    }
  };
  for (const element of walk(document.documentElement)) {
    if (SKIPPED.has(element.localName) || !seen(element)) continue;
    const texts = [...element.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE && node.data.trim());
    if (texts.length) {
      const range = document.createRange();
      const rects = texts.flatMap((node) => { range.selectNodeContents(node); return [...range.getClientRects()]; });
      look(element, union(rects), texts.map((node) => node.data).join(" "), true);
    }
    if (element.matches(CONTROLS) && !found.has(element)) {
      const label = element.innerText || element.value || element.getAttribute("aria-label") || element.localName;
      look(element, union([element.getBoundingClientRect()]), String(label), false);
    }
  }
  return { width, found: [...found.values()] };
};
"""


def _function(body: str) -> str:
    """A page function from a script that ends in `return <function>`."""
    return f"(args) => {{ const run = (() => {{ {body} }})(); return run(args); }}"


@dataclass
class ComponentCheck:
    """What the contract check saw: the element name, the requests the component made
    while it was placed and settled, and the tokens that reached its colours. With
    `keep`, `locator` is the placed element, still in the page."""

    module: str
    name: str
    element: str
    requests: list[str] = field(default_factory=list)
    tokens: list[str] = field(default_factory=list)
    locator: Any = None


def _on_shell(page: Any) -> None:
    if not page.evaluate("() => document.getElementById('moxi-shell') !== null"):
        raise AssertionError(f"the page is not on the shell's document ({page.url}); "
                             "sign in first")


def _settle(page: Any) -> None:
    """Wait until `page`'s context has made no request for `QUIET_S` seconds, at most
    `SETTLE_S`: there is no event for "the page is done", so quiet stands for it."""
    stamp = [time.monotonic()]

    def seen(request: Any) -> None:
        stamp[0] = time.monotonic()

    page.context.on("request", seen)
    try:
        deadline = time.monotonic() + SETTLE_S
        while time.monotonic() - stamp[0] < QUIET_S and time.monotonic() < deadline:
            page.wait_for_timeout(50)
    finally:
        page.context.remove_listener("request", seen)


def _topics(url: str) -> set[str]:
    """The topics a push request asks for."""
    joined = ",".join(parse_qs(urlsplit(url).query).get("topics", []))
    return {topic for topic in joined.split(",") if topic}


def _held(page: Any) -> tuple[set[str], bool]:
    """The topics `page`'s context already holds, those of the last push request each of
    its pages made, and whether every page had one to read. Playwright keeps a page's
    recent requests from 1.56 on; with an older one no topic counts as held, and a page
    whose push request has aged out of them, or that made none, adds none."""
    held: set[str] = set()
    read = True
    for each in page.context.pages:
        recent = getattr(each, "requests", None)
        if recent is None:
            return set(), False
        pushes = [request.url for request in recent()
                  if urlsplit(request.url).path == PUSH_PATH]
        if pushes:
            held |= _topics(pushes[-1])
        else:
            read = False
    return held, read


def _allowed(url: str, origin: str, modules: Sequence[str], held: set[str]) -> bool:
    parts = urlsplit(url)
    if f"{parts.scheme}://{parts.netloc}" != origin:
        return False
    if any(parts.path.startswith(f"/m/{module}/") for module in modules):
        return True
    if parts.path == PUSH_PATH:
        return all(topic in held or topic.split(".", 1)[0] in (*modules, "ui")
                   for topic in _topics(url))
    return False


#: A frame's script address in a call stack, as each browser writes it.
_FRAME_URL = re.compile(r"(https?://[^\s()@]+?):\d+:\d+")


def _others(origin: str, fetches: Sequence[Sequence[Any]], modules: Sequence[str]) -> set[str]:
    """The addresses of the fetches in `fetches` (each an address, the stack that started
    it, and the custom elements then inside the placed component) whose every start came
    from another module's script: the stack names a script under `/m/<m>/` of the shell's
    `origin` for some `m` that is neither the shell's own `ui` nor one of `modules`, and
    none of `modules`, and no element of such an `m` (`moxi-<m>-…`) was inside the
    component, which would have placed it without `allow`. A fetch from the shell's kit
    alone (its stack naming only `/m/ui/`) is not another module's."""
    starts: dict[str, list[bool]] = {}
    for url, stack, *rest in fetches:
        inside = rest[0] if rest else []
        named = set()
        for frame in _FRAME_URL.findall(stack):
            parts = urlsplit(frame)
            if f"{parts.scheme}://{parts.netloc}" != origin:
                continue
            bits = parts.path.split("/")
            if len(bits) > 2 and bits[1] == "m" and bits[2]:
                named.add(bits[2])
        foreign = named - {"ui", *modules}
        placed = any(tag.startswith(f"moxi-{m}-") for m in foreign for tag in inside)
        other = bool(foreign) and not named & set(modules) and not placed
        starts.setdefault(url, []).append(other)
    return {url for url, others in starts.items() if all(others)}


def _reaches(page: Any, mark: str, token: str, token_ms: int) -> bool:
    """Whether changing `token` on the placed component's host changes a colour it shows,
    probed again until it does or `token_ms` has passed."""
    deadline = time.monotonic() + token_ms / 1000
    while not page.evaluate(_function(_JS_TOKEN), [mark, token, list(_PROBES), _COLOURS]):
        if time.monotonic() >= deadline:
            return False
        page.wait_for_timeout(50)
    return True


def check_component(page: Any, module: str, name: str,
                    attrs: Mapping[str, str] | None = None, *,
                    tokens: Sequence[str] = ("accent",), allow: Sequence[str] = (),
                    keep: bool = False, token_ms: int = TOKEN_MS) -> ComponentCheck:
    """The contract check on `module`'s component `name`, placed with `attrs` through
    `client.js`'s `place()` on the shell's document in `page`.

    It passes when the shell places the component; it renders into an open shadow root
    within `RENDER_MS` (20 s); it adds no style sheet to the document; each of `tokens`
    (theme token names without `--moxi-`, `accent` by default) reaches at least one colour
    in its shadow tree within `token_ms` of that (`TOKEN_MS`, 20 s, unless given), so
    changing the token on its host changes what it shows (a part the component draws once
    its data arrives counts); and every request its browser context made from the
    placement until it settled went to the shell's own origin, under `/m/<module>/` (or
    `/m/<m>/` for each `m` of `allow`, the modules whose components it places in turn), or
    to the push channel for `<module>`'s, `allow`'s and the shell's own topics, leaving
    out a fetch another module's script already in the page started while none of that
    module's elements was inside the component (`_others`: Home's rows go on reading while
    the component is placed). The push
    channel is one stream for the whole page, which reopens with every topic the page
    holds when a component subscribes, so a topic the page held before the placement is
    not counted against the component.

    The component is removed after the check, unless `keep`, when `locator` is the
    element still in the page. It is placed once the page has settled (`settled`), so the
    shell has drawn its panel: a panel drawn after the placement would take the
    component's host out of it.
    """
    _on_shell(page)
    settled(page)
    # Requests the page was already making (the shell placing its own blocks) are not
    # the component's.
    _settle(page)
    held, held_read = _held(page)
    page.evaluate(_JS_WATCH_FETCHES)
    origin = page.evaluate("() => location.origin")
    mark = f"{module}.{name}.{time.monotonic_ns()}"
    requests: list[str] = []
    stamp = [time.monotonic()]

    def seen(request: Any) -> None:
        requests.append(request.url)
        stamp[0] = time.monotonic()

    context = page.context
    context.on("request", seen)
    try:
        placed = page.evaluate(_JS_PLACE, [module, name, dict(attrs or {}), mark])
        if "error" in placed:
            raise AssertionError(f"place() refused {module}'s {name}: {placed['error']}")
        if not placed["placed"]:
            raise AssertionError(f"the shell did not place {module}'s {name}: it is not "
                                 "installed, not declared, refused (see the Modules page), "
                                 "or its script did not load or define its element")
        try:
            page.wait_for_function(_JS_RENDERED, arg=mark, timeout=RENDER_MS)
        except Exception as exc:  # noqa: BLE001 - Playwright's TimeoutError, named below
            raise AssertionError(f"{placed['tag']} rendered nothing into an open shadow "
                                 f"root in {RENDER_MS / 1000:g}s") from exc
        shape = page.evaluate(_JS_SHAPE, mark)
        if not shape["defined"]:
            raise AssertionError(f"{placed['tag']} is not a defined custom element")
        if shape["sheets"] or shape["adopted"]:
            raise AssertionError(f"{placed['tag']} added a style sheet to the document; a "
                                 "component's styles belong in its shadow root")
        reached = []
        for token in tokens:
            if not _reaches(page, mark, token, token_ms):
                raise AssertionError(f"--moxi-{token} reaches no colour of {placed['tag']}: "
                                     "changing it on the host changed nothing it shows "
                                     f"in {token_ms / 1000:g}s")
            reached.append(token)
        deadline = time.monotonic() + SETTLE_S
        while time.monotonic() - stamp[0] < QUIET_S and time.monotonic() < deadline:
            page.wait_for_timeout(50)
    finally:
        context.remove_listener("request", seen)
    modules = (module, *allow)
    others = _others(origin, page.evaluate(_JS_FETCHES), modules)
    strays = [url for url in requests
              if not _allowed(url, origin, modules, held) and url not in others]
    if strays:
        if not keep:
            page.evaluate(_JS_REMOVE, mark)
        unread = ""
        if not held_read and any(urlsplit(url).path == PUSH_PATH for url in strays):
            unread = ("; no earlier push request of the page could be read (it made none, "
                      "it aged out of Playwright's recent requests, or Playwright is older "
                      "than 1.56), so no topic the page held before counted as held")
        raise AssertionError(f"{placed['tag']} made requests outside /m/{module}/: "
                             + ", ".join(strays) + unread)
    result = ComponentCheck(module, name, placed["tag"], requests, reached)
    if keep:
        result.locator = page.locator(f'[data-moxi-check="{mark}"] > {placed["tag"]}')
    else:
        page.evaluate(_JS_REMOVE, mark)
    return result


def check_width(page: Any, *, module: str | None = None, name: str = "page",
                attrs: Mapping[str, str] | None = None, route: str = "",
                width: int = PHONE_WIDTH, height: int = 800,
                allow_desk_line: bool = False) -> dict[str, Any]:
    """The width check: at a viewport `width` CSS px wide (360 by default) the document
    has no horizontal scroll, and no element reaches past its right edge (where a parent
    that doesn't scroll would cut it off).

    An element inside a scroll container (`overflow-x` of `auto` or `scroll`) that itself
    ends inside the edge is not counted: scrolling that container reaches it. The walk up
    to the container crosses shadow roots. An element cut off by `overflow: hidden` or
    `clip` (inside such a container too), or held only by a container that passes the edge
    itself, is counted. So is one placed `fixed`, or `absolute` against a containing block
    outside the container, since the container doesn't clip it.

    With no `module` it checks the page as it is. With `module` and `name` `page` it
    first opens that module's panel at `route` through `navigate()`; with another `name`
    it first places that component (with `attrs`) in the panel, once the page has settled
    as `check_component` places, where it is left. The shell's desk line raises
    `AssertionError` unless `allow_desk_line=True`. The check also raises for elements
    that reach past the right edge and otherwise returns the widths it measured.
    """
    page.set_viewport_size({"width": width, "height": height})
    if module is not None:
        _on_shell(page)
        if name == "page":
            _open_requested_page(page, module, route, allow_desk_line=allow_desk_line)
        else:
            settled(page)
            mark = f"{module}.{name}.{time.monotonic_ns()}"
            placed = page.evaluate(_JS_PLACE, [module, name, dict(attrs or {}), mark])
            if not placed.get("placed"):
                raise AssertionError(f"the shell did not place {module}'s {name}: {placed}")
            page.wait_for_function(_JS_RENDERED, arg=mark, timeout=RENDER_MS)
    seen = page.evaluate(_function(_JS_WIDTH))
    what = f"{module}'s {name}" if module else page.url
    if seen["scroll"] > seen["width"] or seen["body"] > seen["width"]:
        raise AssertionError(f"{what} scrolls sideways at {width} px: the document is "
                             f"{max(seen['scroll'], seen['body'])} px wide; past the edge: "
                             + ("; ".join(seen["wide"]) or "nothing found"))
    if seen["wide"]:
        raise AssertionError(f"{what} reaches past the right edge at {width} px, cut off "
                             "where it doesn't scroll: " + "; ".join(seen["wide"]))
    return seen


def _open_requested_page(page: Any, module: str, route: str, *, allow_desk_line: bool) -> None:
    # Tests that supply their own opener can take just the page, module and route.
    if allow_desk_line:
        _open_page(page, module, route, allow_desk_line=True)
    else:
        _open_page(page, module, route)


def _open_page(page: Any, module: str, route: str, *, allow_desk_line: bool = False) -> None:
    """Open `module`'s panel at `route` through `navigate()`, and wait until it has drawn:
    its page or the shell's desk line. Raise if the desk line stands without opt-in."""
    page.evaluate("async ([m, r]) => (await import('/m/ui/client.js')).navigate(m, r)",
                  [module, route])
    page.locator(f"#moxi-panel > moxi-{module}-page, #moxi-panel > .moxi-desk").first.wait_for(
        state="attached")
    if page.locator("#moxi-panel > .moxi-desk").count():
        if not allow_desk_line:
            raise AssertionError(f"{module}'s page opens at the desk. Pass allow_desk_line=True "
                                 "to check the desk line.")
        return
    page.wait_for_function(
        f"() => document.querySelector('#moxi-panel > moxi-{module}-page')"
        "?.shadowRoot?.querySelector('*') != null", timeout=RENDER_MS)


def _band_open(page: Any) -> bool:
    return page.evaluate(f"() => document.querySelector('{_BAND}')?.hidden === false")


def _flip_band(page: Any, *, show: bool) -> None:
    """Show or hide the shell's band of pages through its button, as a person would.

    It reads the band only once the page has drawn a frame since the call: the shell
    shows or hides the band for a new width (`NARROW_BAND`) in a media query listener,
    which runs at the page's next frame, so a band read sooner still holds the old width's
    state and, under load, gives way to the new one after the flip.

    If the press leaves the band in the wrong state, let any reads that can move the
    button finish. Press once more if the band still needs to move."""
    page.evaluate(_NEXT_FRAME)
    if _band_open(page) != show:
        button = page.locator(_BAND_BUTTON)
        button.click()
        if _band_open(page) != show:
            settled(page)
            if _band_open(page) != show:
                button.click()
    page.locator(_BAND).wait_for(state="visible" if show else "hidden")


def read_clipped(page: Any, *, module: str | None = None, route: str = "",
                 widths: Sequence[int] = CLIP_WIDTHS, height: int = 900,
                 toggle_band: bool = True,
                 ellipsis_share: float = ELLIPSIS_SHARE,
                 allow_desk_line: bool = False) -> list[dict[str, Any]]:
    """What the clipped-text check finds, without raising on clipping: one entry for each
    width and band state it read, with the `width`, the `band` (`band hidden`, `band shown`,
    `band hidden again` or `band shown again`) and `found`, a line for each element cut off
    (see `check_clipped`, which raises on any).

    With `toggle_band`, at each width it reads the page with the shell's band of pages
    hidden, shown, hidden again and shown again, toggled through its button, and leaves it
    hidden. Without it, it reads the page once at each width, in the band state the page
    is in. At each width it reads the band only once the page has drawn a frame at that
    width. With `module` it first opens that module's panel at `route` through
    `navigate()`; with none it reads the page as it is. The shell's desk line raises
    `AssertionError` unless `allow_desk_line=True`.
    """
    if module is not None:
        _on_shell(page)
    has_band = page.evaluate(f"() => document.querySelector('{_BAND_BUTTON}') !== null")
    toggled = toggle_band and has_band
    script = _function(_JS_CLIPPED)
    read: list[dict[str, Any]] = []
    for width in widths:
        page.set_viewport_size({"width": width, "height": height})
        # The shell shows or hides the band for the new width at its next frame (see
        # `_flip_band`): a band read before then holds the old width's state.
        page.evaluate(_NEXT_FRAME)
        if module is not None and not read:
            _open_requested_page(page, module, route, allow_desk_line=allow_desk_line)
        states = [False, True, False, True] if toggled else [has_band and _band_open(page)]
        for at, show in enumerate(states):
            if toggled and (at > 0 or _band_open(page)):
                _flip_band(page, show=show)
            settled(page)
            seen = page.evaluate(script, ellipsis_share)
            state = ("band shown" if show else "band hidden") + (" again" if at > 1 else "")
            read.append({"width": width, "band": state, "found": seen["found"]})
        if toggled:
            _flip_band(page, show=False)
    return read


def check_clipped(page: Any, *, module: str | None = None, route: str = "",
                  widths: Sequence[int] = CLIP_WIDTHS, height: int = 900,
                  toggle_band: bool = True,
                  ellipsis_share: float = ELLIPSIS_SHARE,
                  allow_desk_line: bool = False) -> list[dict[str, Any]]:
    """The clipped-text check: at each of `widths` (CSS px; 1280, 1440, 1920 and 390 by
    default), no text and no control on the page is cut off by the layout.

    Each element that shows text of its own, and each control (a button, a link, a field,
    a select, or an element with a control's role), is read through every shadow root, by
    its text's boxes (a control by its own box). It counts as cut off when:

    - a box that holds it and clips it (`overflow` other than `visible` across, or
      `hidden` or `clip` down; its own box too, for its own text) shows only part of it,
      or none: so text past the shown edge of a box that scrolls sideways counts, as
      the part out of sight shows nothing until scrolled to. For text or controls off
      the vertical edge of a scroll box, the check reports anything beyond its scroll
      range. When scrolling can reach them, boxes farther out are checked against the
      scroll box's shown area;
    - its box runs past the page's left or right edge; or
    - a layer placed `absolute` that is no overlay paints a background over part of it.

    An ellipsis (`text-overflow: ellipsis`) or a line clamp (`-webkit-line-clamp`) that
    hides `ellipsis_share` of its text or less (a quarter by default) is allowed; one that
    hides more counts. When the element itself hides an allowed share, outer boxes are
    checked against its box. A box a pixel or less across hides what it holds on purpose,
    as a visually hidden label does, and counts nothing. So does an element not shown.

    Cutting is read from the layout, never from what is drawn on top, so a deliberate
    overlay covering content is no cut: an open dropdown, menu, popover, dialog, sheet or
    toast. What is drawn over an element is looked at for one case only, a layer placed
    `absolute` in the page's layout, such as a band or a bar that opens over the page,
    read at a few points of the element through `elementFromPoint`; it counts where it,
    or a box in it at that point, paints a background, unless it, or a box it is in, is
    an overlay: placed `fixed`, a `dialog`, a
    `popover` element, `aria-modal`, or of the role `dialog`, `alertdialog`, `menu`,
    `listbox`, `tooltip`, `status` or `alert`. A layer placed `sticky` and the page's
    own flow never count.

    It reads the page through `read_clipped`, with the same arguments: with `toggle_band`,
    at each width with the shell's band of pages hidden, shown, hidden again and shown
    again, toggled through its button, leaving it hidden. With `module` it first opens
    that module's panel at `route` through `navigate()`; with none it reads the page as it
    is. The shell's desk line raises `AssertionError` unless `allow_desk_line=True`.
    The check also raises for each element cut off, naming its width, band state and
    the text it hides. Otherwise it returns what it read at each width and state.
    """
    read = read_clipped(page, module=module, route=route, widths=widths, height=height,
                        toggle_band=toggle_band, ellipsis_share=ellipsis_share,
                        allow_desk_line=allow_desk_line)
    what = f"{module}'s page" if module else page.url
    cut = [f"at {one['width']} px, {one['band']}: {found}" for one in read for found in one["found"]]
    if cut:
        raise AssertionError(f"{what} cuts off text or controls ({len(cut)}):\n  "
                             + "\n  ".join(cut[:40]) + ("\n  ..." if len(cut) > 40 else ""))
    return read


def shot_height(width: int) -> int:
    """The viewport height, in CSS px, a page is shot at when it is `width` CSS px wide: 844
    below 768 (a phone's, as 390x844), 900 from 768 to below 1920 (1280x900, 1440x900),
    and 1080 from 1920 up (1920x1080)."""
    if width < 768:
        return 844
    if width < 1920:
        return 900
    return 1080


def shot_stem(page_name: str) -> str:
    """The stem a page's shot files are named by, made of characters every OS takes in a
    file name: `page_name` (`<module>[:<route>]`) with each run of characters outside
    `[A-Za-z0-9._-]` made one `_`, cut to `STEM_CHARS` (60) characters, and, when anything
    was replaced or cut, `-` and the first 6 hex of the SHA-1 of `page_name` added, so two
    pages never share a stem."""
    stem = _STEM_OUTSIDE.sub("_", page_name)
    changed = stem != page_name or len(stem) > STEM_CHARS
    stem = stem[:STEM_CHARS]
    if changed:
        stem += "-" + hashlib.sha1(page_name.encode("utf-8")).hexdigest()[:6]
    return stem


#: The one path the run's temp folder reads as in fixed text (`FixedText`): exactly
#: `FIXED_TEMP_CHARS` long, longer than the usual temp roots on Linux, macOS and Windows,
#: so a path that clips at a width still clips once it reads this.
FIXED_TEMP_CHARS = 100
FIXED_TEMP = "/tmp/test-run-" + "0" * (FIXED_TEMP_CHARS - len("/tmp/test-run-"))
#: The fewest digits a length's whole part has in fixed text, by its unit: each the
#: widest the packages' formatters print. `ms` from the statusline's render time
#: (`1234.5 ms`), `s` from sessions' request lengths under a minute (`59.9 s`), `m` and
#: `h` from `times.duration` (`59m`, `23h`), and `d` for the days it counts on with no
#: bound (`365d`). A longer value keeps all its digits.
FIXED_DIGITS = {"ms": 4, "s": 2, "m": 2, "h": 2, "d": 3}
#: The fewest digits of a spelled-out length before `ago` (`12 minutes ago`).
FIXED_AGO_DIGITS = 2


@dataclass(frozen=True)
class FixedText:
    """What `shoot_page` writes in one fixed form just before each take, so two runs of
    one commit draw the same text (see `shoot_page`). `temp_dirs` are the run's temp
    folders, each matched as given and resolved, with either slash, and read as
    `FIXED_TEMP`."""

    temp_dirs: tuple[str, ...] = ()

    def paths(self) -> list[str]:
        """Each form of `temp_dirs` matched on the page, the longest first: as given and
        resolved, each with forward slashes and with backslashes, without a trailing
        slash."""
        found: set[str] = set()
        for given in self.temp_dirs:
            forms = {str(given)}
            try:
                forms.add(str(Path(given).resolve()))
            except OSError:
                pass
            for form in forms:
                for one in (form.replace("\\", "/"), form.replace("/", "\\")):
                    one = one.rstrip("/\\")
                    if one:
                        found.add(one)
        return sorted(found, key=lambda one: (-len(one), one))


# Writes the fixed text into every text node and text field of the document and of each
# open shadow root under it, once: a page that puts its own text back is left as it then
# draws. Only well-formed text is matched: a time of day with its hour and minute in
# range and nothing after it that makes it a stamp (`Z`, ` UTC`, an offset, a fraction),
# not inside an ISO stamp; a length of `ms`, `s`, `m`, `h` or `d` after a number that
# is no part of a word; a number of seconds to years before `ago`. Returns how many
# nodes it changed.
_JS_FIX_TEXT = r"""([paths, fixedPath, digits, agoDigits]) => {
  const TIME = /(?<![\w:./\\+-])(\d{1,2}):(\d{2})(:\d{2})?(?:(\s?)([AP]M))?(?![\w:]|\.\d|\s?UTC\b|[+-]\d)/g;
  const LENGTH = /(?<![\w.:,</\\-])(\d+)(?:\.(\d+))?(\s?)(ms|s|m|h|d)(?![\w%])/g;
  const AGO = /(?<![\w.:,-])(\d+)( (?:second|minute|hour|day|week|month|year)s? ago)\b/g;
  const zeros = (count) => "0".repeat(count);
  const fixTime = (whole, hour, minute, seconds, gap, half) => {
    const h = Number(hour);
    if (Number(minute) > 59 || (seconds && Number(seconds.slice(1)) > 59)) return whole;
    if (half ? h < 1 || h > 12 : h > 23) return whole;
    return "00:00" + (seconds ? ":00" : "") + (half ? `${gap}AM` : "");
  };
  const fixLength = (whole, number, fraction, gap, unit) => {
    if (gap && unit !== "ms" && unit !== "s") return whole;
    const fixed = zeros(Math.max(number.length, digits[unit]));
    return fixed + (fraction === undefined ? "" : "." + zeros(fraction.length)) + gap + unit;
  };
  const fix = (text) => {
    let out = text;
    for (const path of paths) out = out.split(path).join(fixedPath);
    return out.replace(TIME, fixTime).replace(LENGTH, fixLength)
      .replace(AGO, (whole, number, rest) => zeros(Math.max(number.length, agoDigits)) + rest);
  };
  const FIELDS = new Set(["", "text", "search", "url"]);
  let changed = 0;
  const roots = [document];
  while (roots.length) {
    const root = roots.pop();
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
      const parent = node.parentElement?.localName;
      if (parent === "script" || parent === "style") continue;
      const fixed = fix(node.data);
      if (fixed !== node.data) { node.data = fixed; changed += 1; }
    }
    for (const element of root.querySelectorAll("*")) {
      if (element.shadowRoot) roots.push(element.shadowRoot);
      const field = element.localName === "textarea"
        || (element.localName === "input" && FIELDS.has(element.getAttribute("type") ?? ""));
      if (field) {
        const fixed = fix(element.value);
        if (fixed !== element.value) { element.value = fixed; changed += 1; }
      }
    }
  }
  return changed;
}"""


def fix_text(page: Any, fixed: FixedText) -> int:
    """Write `fixed`'s forms into `page`'s text once, through open shadow roots (see
    `shoot_page`); returns how many text nodes and text fields it changed."""
    return page.evaluate(_JS_FIX_TEXT, [fixed.paths(), FIXED_TEMP, FIXED_DIGITS,
                                        FIXED_AGO_DIGITS])


def _tiles(page: Any, width: int, height: int) -> tuple[list[bytes], bool]:
    """The page, top down, in PNG tiles `width` by `height` CSS px (the last one shorter
    when the page ends inside it), at most `SHOT_TILES`; and whether the page runs past
    them."""
    full = max(height, page.evaluate(
        "() => Math.max(document.documentElement.scrollHeight, document.body?.scrollHeight ?? 0)"))
    count = math.ceil(full / height)
    tiles = []
    for tile in range(min(count, SHOT_TILES)):
        top = tile * height
        tiles.append(page.screenshot(
            full_page=True, animations="disabled", scale="css",
            clip={"x": 0, "y": top, "width": width, "height": min(height, full - top)}))
    return tiles, count > SHOT_TILES


def shoot_page(page: Any, *, stem: str, theme: str, shots_dir: Path, kept: dict[str, str],
               again: bool = True, require_stable: bool = False,
               ellipsis_share: float = ELLIPSIS_SHARE,
               fixed_text: FixedText | None = None) -> tuple[list[dict[str, Any]],
                                                                list[dict[str, Any]]]:
    """Shoot `page`, already open on the page to shoot, at its viewport's size, into
    `shots_dir`, and read the clipped-text check at each shot.

    It shoots with the shell's band of pages shown, then hidden, then, with `again`, shown
    again after the hide; a page with no band is shot once, as `hidden`. It reads and
    flips the band only once the page has drawn a frame, so a viewport set just before the
    call has first taken the band to that width's state. Each shot is the
    page top down in viewport-high tiles, at most `SHOT_TILES` (3), and is `cut` when the
    page runs past them. Its files are `<stem>-<width>-<band>[-dark]-t<n>.png`, the `-t<n>`
    only when it has more than one tile, and `-dark` when `theme` is `dark`.

    With `require_stable`, each shot needs two consecutive takes with the same tile
    bytes. It waits for the page to settle before each take and raises after four
    takes without a match, naming the shot.

    With `fixed_text`, just before each take it writes the page's text that depends on
    when or where it was shot in one fixed form (`fix_text`), in the document and its
    open shadow roots: a time of day reads `00:00 AM` under the 12-hour clock and `00:00`
    under the 24-hour one (`00:00:00` with seconds); a length keeps its unit and gets
    zeros for its digits, at least `FIXED_DIGITS` of them (`14m` reads `00m`, `3h 05m`
    `00h 00m`, `64.8 ms` `0000.0 ms`, `12 minutes ago` `00 minutes ago`); and each of its
    `temp_dirs` reads `FIXED_TEMP`. Only well-formed text is matched, so `NaN:NaN`, a raw
    ISO stamp or a time with `Z` still shows. It writes once per take, so a page that
    draws its own text again is shot as it then is. The clipped-text read runs on the
    fixed text. Without it the page is shot as it is.

    `kept` maps a digest of a shot's bytes to the first file of the shot first kept with
    them, across every call for one page: a shot equal to one already kept writes no file
    and names that file as `same_as`.

    Each returned shot has `width`, `band` (`shown`, `hidden` or `again`), `theme`,
    `cut` and either `files` or `same_as`. A shot that needed more than two takes also
    has `takes`. The second result lists the elements `read_clipped` found cut off
    at each shot, each with `width`, `band`, `theme` and its `text`.
    """
    from moxi.files import atomic_write

    size = page.viewport_size
    width, height = size["width"], size["height"]
    has_band = page.evaluate(f"() => document.querySelector('{_BAND_BUTTON}') !== null")
    states: list[tuple[str, bool | None]] = [("hidden", None)]
    if has_band:
        states = [("shown", True), ("hidden", False)] + ([("again", True)] if again else [])
    dark = "-dark" if theme == "dark" else ""
    shots: list[dict[str, Any]] = []
    clipped: list[dict[str, Any]] = []
    for band, show in states:
        if show is not None:
            _flip_band(page, show=show)
        settled(page)
        if fixed_text is not None:
            fix_text(page, fixed_text)
        tiles, cut = _tiles(page, width, height)
        takes = 1
        if require_stable:
            for takes in range(2, _SHOT_TAKES + 1):
                settled(page)
                if fixed_text is not None:
                    fix_text(page, fixed_text)
                next_tiles, cut = _tiles(page, width, height)
                if tiles == next_tiles:
                    break
                tiles = next_tiles
            else:
                raise AssertionError(
                    f"{stem} ({page.url}) at {width} px, band {band}, {theme}: "
                    f"no two consecutive takes matched in {_SHOT_TAKES} takes")
        shot: dict[str, Any] = {"width": width, "band": band, "theme": theme}
        if takes > 2:
            shot["takes"] = takes
        digest = hashlib.sha256()
        for tile in tiles:
            digest.update(hashlib.sha256(tile).digest())
        key = digest.hexdigest()
        if key in kept:
            shot["same_as"] = kept[key]
        else:
            names = [f"{stem}-{width}-{band}{dark}" + (f"-t{n}" if len(tiles) > 1 else "")
                     + ".png" for n in range(1, len(tiles) + 1)]
            for name, tile in zip(names, tiles, strict=True):
                atomic_write(shots_dir / name, tile)
            kept[key] = names[0]
            shot["files"] = names
        shot["cut"] = cut
        shots.append(shot)
        found = read_clipped(page, widths=(width,), height=height, toggle_band=False,
                             ellipsis_share=ellipsis_share)[0]["found"]
        clipped += [{"width": width, "band": band, "theme": theme, "text": text}
                    for text in found]
    return shots, clipped


# The page's copies, kept where a test can read them back. The kit grants the clipboard
# only on Chromium (Firefox refuses a `clipboard-read` grant and WebKit a `clipboard-write`
# one), so elsewhere each document wraps `navigator.clipboard.writeText` to keep the last
# text in `window.__copied`, then calls the real one. Guarded, so a second run in the same
# document wraps nothing.
_KEEP_COPIED = """(() => {
  const clipboard = navigator.clipboard;
  if (!clipboard || clipboard.__keepsCopied) return;
  const write = clipboard.writeText.bind(clipboard);
  clipboard.writeText = (text) => { window.__copied = text; return write(text); };
  clipboard.__keepsCopied = true;
})()"""


def _on_chromium(context: Any) -> bool:
    return context.browser.browser_type.name == "chromium"


def ready_copying(context: Any) -> None:
    """Ready the Playwright browser `context` for a test that reads back what its page
    copies, in any engine: on Chromium, grant `clipboard-read` and `clipboard-write`;
    elsewhere, keep the text each copy passes to `navigator.clipboard.writeText`, in every
    document the context opens from now on and in each page already open. Read it back
    with `copied`."""
    if _on_chromium(context):
        context.grant_permissions(["clipboard-read", "clipboard-write"])
        return
    context.add_init_script(_KEEP_COPIED)
    for page in context.pages:
        page.evaluate(_KEEP_COPIED)


def copied(page: Any) -> str | None:
    """The text `page` last copied, in a context `ready_copying` readied: the clipboard's
    on Chromium, the text the document last passed to `navigator.clipboard.writeText`
    elsewhere (None when it copied nothing)."""
    if _on_chromium(page.context):
        return page.evaluate("navigator.clipboard.readText()")
    return page.evaluate("window.__copied ?? null")


def settled(page: Any, *, wait_ms: int = WAIT_MS) -> None:
    """Wait until the page root of `page` has no `READING_MARK`: no read that decides the
    page's layout is out. Raises `AssertionError` naming the mark and its count when one
    is still out after `wait_ms`."""
    _settle_by(page, time.monotonic() + wait_ms / 1000, wait_ms)


def _settle_by(page: Any, deadline: float, wait_ms: int) -> None:
    """`settled` until `deadline` (on `time.monotonic`), saying `wait_ms` when it fails."""
    while True:
        count = page.evaluate(_READING)
        if count is None:
            return
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"the page never settled: its root still has {READING_MARK}=\"{count}\" after "
                f"{wait_ms} ms, so {count} read(s) that decide its layout are out and the "
                "press did not click")
        page.wait_for_timeout(_LOOK_MS)


def press(locator: Any, *, wait_ms: int = WAIT_MS, **click_args: Any) -> None:
    """Click `locator` (Playwright's sync API) once it is visible and its page has settled
    (`settled`), so no late answer moves another control under the click. `click_args` go
    to `locator.click`. Raises `AssertionError` naming `READING_MARK` when the page has
    not settled within `wait_ms`, the visible wait included."""
    deadline = time.monotonic() + wait_ms / 1000
    locator.wait_for(state="visible", timeout=wait_ms)
    _settle_by(locator.page, deadline, wait_ms)
    locator.click(**click_args)


def webkit_on_macos(page: Any) -> bool:
    """Whether `page` runs in WebKit on macOS, which follows the system's ways with the
    focus where every other engine and system agree: `tab` and `expect_focused` say how."""
    browser = page.context.browser
    return sys.platform == "darwin" and browser is not None and browser.browser_type.name == "webkit"


def _focus_keys(page: Any) -> tuple[str, str]:
    """The keys that move the focus on and back on `page`. WebKit on macOS follows the
    system's keyboard navigation: a plain Tab there skips links, and buttons too unless
    Full Keyboard Access is on, and Option-Tab walks every control. Every other engine and
    system walks every control with Tab."""
    if webkit_on_macos(page):
        return "Alt+Tab", "Alt+Shift+Tab"
    return "Tab", "Shift+Tab"


def tab(page: Any, *, back: bool = False) -> None:
    """Move the focus on `page` to the next control (`back`: the one before) by the key a
    keyboard user of its engine and system presses: Option-Tab (Option-Shift-Tab) in WebKit
    on macOS, Tab (Shift+Tab) elsewhere."""
    page.keyboard.press(_focus_keys(page)[1 if back else 0])


#: The element that holds the page's focus, followed through each shadow root.
_JS_FOCUSED = """() => {
  let at = document.activeElement;
  while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
  return at;
}"""
#: How long the last look at the focus may take: a look that has to wait for its element
#: fails on its own timeout, which says nothing of where the focus is.
_LAST_LOOK_MS = 1_000


def _holds_focus(locator: Any, timeout_ms: int) -> bool:
    """Whether the focus is on `locator`'s element; False when no element answers it in
    `timeout_ms` (Playwright's `TimeoutError`)."""
    try:
        return locator.evaluate(f"(el) => ({_JS_FOCUSED})() === el", timeout=timeout_ms)
    except Exception as exc:
        if type(exc).__name__ == "TimeoutError":
            return False
        raise


def expect_focused(locator: Any, *, pressed_in: Any = None, wait_ms: int = WAIT_MS) -> None:
    """Wait until the page holds its focus on `locator`'s element (Playwright's sync API),
    followed through each shadow root, and raise `AssertionError` saying where the focus is
    after `wait_ms`. Unlike Playwright's `to_be_focused` it does not ask that the page's
    window be the system's active one: where the page puts the focus is what it holds.

    `pressed_in` is for the focus a mouse press on `locator`, a button, leaves, and is the
    focusable element around it (a row). Every engine focuses a pressed button except WebKit
    on macOS, which follows the system there: a press gives a button no focus, and the focus
    goes to the nearest focusable element around it. There the check is that `locator` is
    attached and that the focus is on `pressed_in`, so it stayed where the press was and was
    not lost; everywhere else, that it is on `locator`."""
    target = locator
    if pressed_in is not None and webkit_on_macos(locator.page):
        try:
            locator.wait_for(state="attached", timeout=wait_ms)
        except Exception as exc:
            if type(exc).__name__ != "TimeoutError":
                raise
            raise AssertionError(f"{locator} is not attached after {wait_ms} ms") from None
        target = pressed_in
    page = target.page
    deadline = time.monotonic() + wait_ms / 1000
    while time.monotonic() < deadline:
        if _holds_focus(target, max(1, int((deadline - time.monotonic()) * 1000))):
            return
        page.wait_for_timeout(_LOOK_MS)
    if _holds_focus(target, _LAST_LOOK_MS):
        return
    held = page.evaluate(f"""() => {{
      const at = ({_JS_FOCUSED})();
      return at === null ? "nothing" : at.outerHTML.slice(0, 200);
    }}""")
    raise AssertionError(f"{target} never held the focus in {wait_ms} ms; it is on {held}")


#: How many more times `fetch_read` sends a read whose connection was reset.
READ_RETRIES = 2
#: The methods `fetch_read` sends: reads, which may go out more than once.
_READS = ("GET", "HEAD")


def fetch_read(route: Any, **fetch_args: Any) -> Any:
    """`route.fetch(**fetch_args)` (Playwright's sync API) for a read, sent again, up to
    `READ_RETRIES` more times, when its connection is reset before any answer
    (`ECONNRESET`), and for no other error. Playwright keeps its connections to the shell
    open, and the shell's listener closes one left idle for 5 s, so a read sent on it just
    then meets the close. Raises `ValueError` for any method but GET and HEAD: an act goes
    out once, through `route.fetch` itself."""
    method = str(fetch_args.get("method") or route.request.method).upper()
    if method not in _READS:
        raise ValueError(f"fetch_read sends a read (GET or HEAD), not {method}")
    return route.fetch(max_retries=READ_RETRIES, **fetch_args)
