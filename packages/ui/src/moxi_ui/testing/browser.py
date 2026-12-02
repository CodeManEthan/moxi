"""The browser checks every module runs on its own components: the contract check and the
360 px width check; the two helpers a test uses to read back what its page copied,
`ready_copying` and `copied`, in any engine; and `press`, the click that waits until no
read that decides the page's layout is out (`settled`).

Both checks take a Playwright page (the sync API) already on the shell's document, signed
in (`TestShell.sign_in`). They call only the page's own methods, so this module imports
nothing of Playwright. A failed check raises `AssertionError` saying what was wrong.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import WAIT_MS

#: The width every page and component lays out down to, in CSS px.
PHONE_WIDTH = 360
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

_JS_WIDTH = _JS_WALK + """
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
    element still in the page.
    """
    _on_shell(page)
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
                                 "installed, not declared, refused (see the modules view), "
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
                width: int = PHONE_WIDTH, height: int = 800) -> dict[str, Any]:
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
    it first places that component (with `attrs`) in the panel, where it is left. Raises
    `AssertionError` naming the elements that reach past the right edge; returns the
    widths it measured.
    """
    page.set_viewport_size({"width": width, "height": height})
    if module is not None:
        _on_shell(page)
        if name == "page":
            page.evaluate("async ([m, r]) => (await import('/m/ui/client.js')).navigate(m, r)",
                          [module, route])
            page.locator(f"#moxi-panel > moxi-{module}-page").wait_for(state="attached")
            page.wait_for_function(
                f"() => document.querySelector('#moxi-panel > moxi-{module}-page')"
                "?.shadowRoot?.querySelector('*') != null", timeout=RENDER_MS)
        else:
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
