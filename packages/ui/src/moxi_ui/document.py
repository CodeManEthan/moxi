"""The shell document: the one HTML document a navigation with a valid cookie gets.

It is the web build's `shell.html`, from the shell page's assets, with `data-theme` and
`data-theme-name` on its root set from the `ui` settings `theme.mode` and `theme.palette`,
and `data-time-zone` and `data-clock` from the core's time settings as `moxi.times.read()`
resolves them (an IANA name and `12-hour` or `24-hour`, never `machine`: the page may be
on a phone in another zone), and `data-panel-keys` (`on` or `off`) from the `ui` setting
`panels.keys`, each time it is served. `client.js`'s `times` shows every time by them, and
the shell's side panels take their keys only while the root says `on`. A caller that
adds a root attribute of its own (the gateway's document) passes it to `body`, never
matches `body`'s text. The document loads
`theme.css`, `shell.css` and `client.js` from `/m/ui/`; `client.js` draws the top line and
its band of pages and places the panel for the URL. It is static: no module's server starts for it, and it
holds nothing a request named.
"""

from __future__ import annotations

import functools
import html
import importlib.resources
import re
from collections.abc import Mapping

from moxi_ui.loopback.api import response_headers

from . import config
from .session import Static

__all__ = ["TEMPLATE", "answer", "body", "panel_attributes", "root", "template", "theme_bg", "theme_metas",
           "time_attributes"]

#: The document's asset name in the shell page's assets.
TEMPLATE = "shell.html"
#: The root element as the template writes it; it is replaced as the document is served.
_ROOT = b'<html lang="en" data-theme="system">'
#: A root attribute's name a caller may add.
_ATTRIBUTE = re.compile(r"\Adata-[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_THEME_ATTRIBUTES = ("data-theme", "data-theme-name")

#: The theme's stylesheet in the shell page's assets, which the web build writes from tokens.json.
THEME_CSS = "theme.css"
_BLOCK = re.compile(r'^:root(?:\[data-theme-name="([a-z0-9-]+)"\])? \{\n(.*?)^\}', re.S | re.M)
_BG = re.compile(r"^  --moxi-bg: light-dark\((#[0-9a-f]{6}), (#[0-9a-f]{6})\);$", re.M)

_MISSING = (
    b'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>Moxi</title>'
    b"</head><body><p>The shell's page is not built into this install.</p></body></html>\n"
)


@functools.cache
def template() -> bytes | None:
    """`shell.html` as the build wrote it, or None when this install has no built page
    or the file is not the template (its root element is not there exactly once)."""
    try:
        data = importlib.resources.files("moxi_ui").joinpath("web", TEMPLATE).read_bytes()
    except (OSError, ImportError):
        return None
    return data if data.count(_ROOT) == 1 else None


@functools.cache
def _theme_bgs() -> dict[str, tuple[str, str]]:
    """Each theme's `bg`, light and dark, as the built `theme.css` writes them: the default
    theme's on `:root`, each other's where the root names it."""
    try:
        text = importlib.resources.files("moxi_ui").joinpath("web", THEME_CSS).read_text("utf-8")
    except (OSError, ImportError, UnicodeDecodeError):
        return {}
    found: dict[str, tuple[str, str]] = {}
    for match in _BLOCK.finditer(text):
        bg = _BG.search(match.group(2))
        if bg is not None:
            found[match.group(1) or config.THEME_PALETTES[0]] = (bg.group(1), bg.group(2))
    return found


def theme_bg(name: str) -> tuple[str, str] | None:
    """The theme `name`'s background colour, light and dark (`#rrggbb` each), or None when
    this install's built theme holds none for it."""
    return _theme_bgs().get(name)


def theme_metas(mode: str, name: str) -> bytes:
    """The `theme-color` metas of a document in the theme mode `mode` and the theme `name`:
    one per scheme for `system`, one with no `media` when the mode is forced, and none when
    the built theme holds no background for `name`."""
    bg = theme_bg(name)
    if bg is None:
        return b""
    light, dark = bg
    if mode == "light":
        return b'<meta name="theme-color" content="%s">\n' % light.encode()
    if mode == "dark":
        return b'<meta name="theme-color" content="%s">\n' % dark.encode()
    return (b'<meta name="theme-color" media="(prefers-color-scheme: light)" content="%s">\n'
            b'<meta name="theme-color" media="(prefers-color-scheme: dark)" content="%s">\n'
            % (light.encode(), dark.encode()))


def root(mode: str, name: str, attributes: Mapping[str, str] | None = None) -> bytes:
    """The root element's opening tag for the theme mode `mode` (`system`, `light` or
    `dark`) and the theme `name`, then `attributes` in their order, each value escaped.
    Raises `ValueError` for a mode or a theme there is not, and for an attribute that is
    not `data-<words>` or is one of the theme's own."""
    if mode not in config.THEME_MODES:
        raise ValueError(f"{mode!r} is not a theme mode")
    if name not in config.THEME_PALETTES:
        raise ValueError(f"{name!r} is not a theme")
    tag = '<html lang="en" data-theme="%s" data-theme-name="%s"' % (mode, name)
    for key, value in (attributes or {}).items():
        if not _ATTRIBUTE.match(key) or key in _THEME_ATTRIBUTES:
            raise ValueError(f"{key!r} is not a root attribute a caller may add")
        tag += f' {key}="{html.escape(str(value), quote=True)}"'
    return (tag + ">").encode("utf-8")


def body(mode: str, name: str, attributes: Mapping[str, str] | None = None) -> bytes:
    """The document with `data-theme` set to `mode`, `data-theme-name` to `name`, and the
    root `attributes` after them (`root`)."""
    tag = root(mode, name, attributes)
    data = template()
    if data is None:
        return _MISSING
    return data.replace(_ROOT, tag)


def time_attributes() -> dict[str, str]:
    """`data-time-zone` and `data-clock`: the zone and clock the core's time settings
    resolve to now."""
    from moxi import times

    shown = times.read()
    return {"data-time-zone": shown.zone_name, "data-clock": shown.clock}


def panel_attributes() -> dict[str, str]:
    """`data-panel-keys`: `on` while the `ui` setting `panels.keys` is on now, else `off`."""
    return {"data-panel-keys": "on" if config.panel_keys() else "off"}


def answer(mode: str | None = None, name: str | None = None) -> Static:
    """The document's answer, its mode and theme read from the settings unless given,
    its zone and clock from the core's time settings and its panel keys from the settings
    as they stand now."""
    data = body(config.theme_mode() if mode is None else mode,
                config.theme_palette() if name is None else name,
                {**time_attributes(), **panel_attributes()})
    return 200, response_headers(extra=[("Content-Type", "text/html; charset=utf-8"),
                                        ("Content-Length", str(len(data)))]), data
