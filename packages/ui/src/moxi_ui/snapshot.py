"""The module snapshot: which modules this environment holds, read without importing them.

A refresh runs three commands in fresh processes, `[python(), "-P", "-m", ...]` with the
shell's runtime dir as their working directory, so the shell imports no module's code and
an upgraded module is read as it now is:

1. `moxi modules --json`, every module's announcement;
2. `moxi_ui.loopback.export <module>...` for every present module that declares `PAGE`
   (the shell's own page is served in process and exported in process);
3. `moxi modules --available --json`, the local catalogue with each row's state, never
   with `--refresh`, so it touches no network.

From the first two the shell builds a new route table, gives the starters each module's
version (a running server of another version is drained), gives the push each module's
topics, and publishes the Modules page's value as `ui.modules`. The table is used from the
next request on. The catalogue's rows are kept for `/m/ui/api/catalogue`; a failed run
keeps the last good rows with its reason.

A refresh runs at the shell's start, and again when a directory modules are installed in
changes its mtime: the environment's site-packages and each `PYTHONPATH` entry the
children see. That is looked at on a request that needs the snapshot, at most every 2 s,
and the request goes on with the table it found; it never waits for the refresh, except
for the first one after the shell starts. A refresh whose listing, any export or the
catalogue failed (a command that timed out at a busy logon, a module caught half-written
by an upgrade) is run again after 2 s and then twice as long each time, up to 60 s, until
one succeeds. While the wait is under 60 s the refresh runs again when it falls due, with
no request needed, so a page that drew a failed first view and sends nothing more still
gets the modules; a wait of 60 s is run on the first look after it.

Until a listing has come back without an error, each `moxi modules --json` has
`FIRST_MODULES_TIMEOUT_S` rather than `MODULES_TIMEOUT`: the first one after a cold start
pays for the interpreter and every module's first import, which on a loaded Windows
machine was measured at up to 20.5 s. Once one has, every later one has
`MODULES_TIMEOUT`. `ModuleSnapshot.listed` says whether one has.

A module's components (`COMPONENTS`) are checked here, every rule of the contract. A bad
one is not placed; the Modules page lists it with the reason. A module whose export
fails is listed with the reason and gets no mount.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
import sysconfig
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from moxi import catalogue as core_catalogue
from moxi import proc
from moxi.modules import ABSENT
from moxi.names import is_module_name
from moxi.paths import python

from .gateway.shapes import acts_of, gateway_problem
from .settings import section_modules
from .starter import Exports, export_tables

__all__ = [
    "CONTRACTS",
    "EVERY",
    "FIRST_MODULES_TIMEOUT_S",
    "FIRST_WAIT",
    "MODULES_TIMEOUT",
    "OWN_MODULE",
    "RETRY_MAX",
    "ModuleSnapshot",
    "View",
    "budget_of",
    "catalogue_argv",
    "catalogue_value",
    "check_components",
    "confirmed_paths",
    "modules_argv",
    "modules_value",
    "read_catalogue",
    "read_modules",
    "watched_dirs",
]

#: The component contract versions this shell places.
CONTRACTS = frozenset({1})
#: The fewest seconds between two looks at the watched directories.
EVERY = 2.0
#: The longest wait, in seconds, before a failed refresh is run again.
RETRY_MAX = 60.0
#: Seconds `moxi modules --json`, and `moxi modules --available --json`, may run.
MODULES_TIMEOUT = 10.0
#: Seconds `moxi modules --json` may run while no listing has come back without an error.
FIRST_MODULES_TIMEOUT_S = 30.0
#: Seconds a request that needs the snapshot waits for the first one after the start.
FIRST_WAIT = 15.0
#: The shell's own module, whose page is served in process.
OWN_MODULE = "ui"

_NAME = re.compile(r"\A[a-z0-9]+(-[a-z0-9]+)*\Z")
_ATTRIBUTE = re.compile(r"\A[a-z][a-z0-9]*(-[a-z0-9]+)*\Z")
_PLACES = ("page", "block", "inline")
_ATTRIBUTE_TYPES = ("string", "int", "bool", "enum")
#: The band's groups of pages; a page that names neither is in the last.
_GROUPS = ("daily", "setup")
#: What a home component may be on Home: a component that reports facts about things
#: another one draws, its one main piece, a row, or one of the desk's sections.
_HOME_AS = (
    # keep-sorted start
    "agents",
    "facts",
    "log",
    "main",
    "projects",
    "row",
    "tools",
    # keep-sorted end
)
#: The words of `_HOME_AS` that are sections of the desk's Home, each drawn at the column's
#: full width by its own component.
_SECTIONS = ("agents", "log", "projects", "tools")
#: The sides of Home a block may take a place in with `panel`.
_PANELS = ("left", "right")
#: The kinds of key a facts component reports about and a row component takes facts
#: about: a harness name, or a session's claim (`<harness>/<session id>`).
_ABOUT = ("harness", "session")
#: The `order` a page or a home piece has when it gives none from 0 to `_ORDER_MAX`.
_ORDER = 500
_ORDER_MAX = 999
_REASON_CAP = 500
_log = logging.getLogger("moxi.ui.snapshot")


# --- the components ---------------------------------------------------------------------


def _one_line(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value and "\r" not in value


def _attribute(name: object, spec: object) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(name, str) or not _ATTRIBUTE.match(name):
        return None, f"its attribute {name!r} is not a lower-case attribute name"
    if not isinstance(spec, Mapping):
        return None, f"its attribute {name} is not a table"
    kind = spec.get("type")
    if kind not in _ATTRIBUTE_TYPES:
        return None, f"its attribute {name} has type {kind!r}, not one of {', '.join(_ATTRIBUTE_TYPES)}"
    values = spec.get("values", [])
    if kind == "enum":
        if (not isinstance(values, (list, tuple)) or not values
                or not all(isinstance(v, str) and v for v in values)
                or len(set(values)) != len(values)):
            return None, f"its enum attribute {name} needs values, each a different word"
    elif values not in ([], (), None):
        return None, f"its attribute {name} has values, which only an enum takes"
    required = spec.get("required", False)
    if not isinstance(required, bool):
        return None, f"its attribute {name} has required = {required!r}, not true or false"
    doc = spec.get("doc", "")
    if doc != "" and not _one_line(doc):
        return None, f"its attribute {name} has a doc that is not one line"
    return {"name": name, "type": kind, "values": list(values or ()), "required": required,
            "doc": doc}, None


def _order(value: object) -> int:
    """`value` when it is a whole number from 0 to `_ORDER_MAX`, else `_ORDER`."""
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _ORDER_MAX:
        return value
    return _ORDER


def _band_unless(value: object) -> list[str]:
    """`value` when it is a list of module names, else none: the modules whose presence
    takes a page's entry out of the band."""
    if isinstance(value, (list, tuple)) and all(isinstance(v, str) and _NAME.match(v) for v in value):
        return list(dict.fromkeys(value))
    return []


def _phone_needs(value: object) -> list[str] | None:
    """`value` when it is a list of module names, else None: the modules beside its own
    that a page's phone screen is made of. A list, even an empty one, says the page is a
    paired phone's; None says it isn't, so a wrong value keeps the page off the phone."""
    if isinstance(value, (list, tuple)) and all(isinstance(v, str) and is_module_name(v)
                                                for v in value):
        return list(dict.fromkeys(value))
    return None


def _component(module: str, name: object, decl: object,
               assets: Sequence[str] | None) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(name, str) or not _NAME.match(name):
        return None, "its name is not lower-case words joined by hyphens"
    if not isinstance(decl, Mapping):
        return None, "it is not a table"
    contract = decl.get("contract")
    if not isinstance(contract, int) or isinstance(contract, bool):
        return None, f"its contract is {contract!r}, not a version number"
    if contract not in CONTRACTS:
        newest = max(CONTRACTS)
        if contract > newest:
            return None, (f"it is written for contract {contract}, and this shell places "
                          f"contract {newest}; upgrade moxi-ui")
        return None, (f"it is written for contract {contract}, which this shell no longer "
                      f"places; upgrade moxi-{module}")
    script = decl.get("script")
    if not isinstance(script, str) or not script:
        return None, "it names no script"
    if assets is None:
        return None, "its module's page has no export, so its script can't be served"
    if script not in assets:
        return None, f"its script {script} is not an asset of its module's page"
    for key in ("title", "doc"):
        if not _one_line(decl.get(key)):
            return None, f"its {key} is not one line"
    place = decl.get("place")
    if place not in _PLACES:
        return None, f"its place is {place!r}, not one of {', '.join(_PLACES)}"
    if (place == "page") != (name == "page"):
        return None, "only the component named page takes the place page, and it takes only that"
    attributes = decl.get("attributes", {})
    if not isinstance(attributes, Mapping):
        return None, "its attributes is not a table"
    checked = []
    for attr, spec in attributes.items():
        item, reason = _attribute(attr, spec)
        if reason is not None:
            return None, reason
        checked.append(item)
    home = decl.get("home", False)
    if not isinstance(home, bool):
        return None, f"its home is {home!r}, not true or false"
    if home and any(item["required"] for item in checked):
        return None, "it asks to be placed at home but has a required attribute"
    home_as = decl.get("home_as")
    if home_as is not None:
        if home_as not in _HOME_AS:
            return None, f"its home_as is {home_as!r}, not one of {', '.join(_HOME_AS)}"
        if not home or place != "block":
            return None, "it has home_as but is not a block placed at home"
    about, reason = _about(decl.get("about"))
    if reason is not None:
        return None, reason
    if about is not None:
        if home_as not in ("facts", "row", *_SECTIONS):
            return None, "it has about but is not a facts, row or section component on Home"
    elif home_as == "facts":
        return None, "it reports facts on Home but has no about to say what they are about"
    panel = decl.get("panel")
    if panel is not None:
        if panel not in _PANELS:
            return None, f"its panel is {panel!r}, not one of {', '.join(_PANELS)}"
        if place != "block" or home_as is not None:
            return None, "it has panel but is not a block, or it also has home_as"
        if any(item["required"] for item in checked):
            return None, "it takes a place in a panel but has a required attribute"
    pin_kind, reason = _pin_kind(decl, place, home_as, panel, checked, home=home)
    if reason is not None:
        return None, reason
    icon = decl.get("icon")
    group = decl.get("group")
    return {
        "name": name,
        "element": f"moxi-{module}-{name}",
        "script": script,
        "url": f"/m/{module}/{script}",
        "title": decl["title"],
        "doc": decl["doc"],
        "contract": contract,
        "place": place,
        "home": home,
        "home_as": home_as,
        "about": about,
        "group": (group if group in _GROUPS else _GROUPS[-1]) if place == "page" else None,
        "order": _order(decl.get("order")) if place == "page" or home_as or panel else None,
        "panel": panel,
        "icon": (icon if (panel or pin_kind) and isinstance(icon, str) and _NAME.match(icon)
                 else None),
        "pin_kind": pin_kind,
        "band_unless": _band_unless(decl.get("band_unless")) if place == "page" else None,
        "phone_needs": _phone_needs(decl.get("phone_needs")) if place == "page" else None,
        "attributes": checked,
    }, None


def _pin_kind(decl: Mapping[str, Any], place: object, home_as: object, panel: object,
              checked: Sequence[Mapping[str, Any]], *, home: bool
              ) -> tuple[str | None, str | None]:
    """A declared `pin_kind` as `(kind, reason)`: None for none, else the kind, once the
    component fits it (a block, not at home, with no `home_as` or `panel`, its string
    attributes `key` and `find`, and no required attribute); else the reason the component
    is refused."""
    from .pins import KIND_MAX, is_kind

    kind = decl.get("pin_kind")
    if kind is None:
        return None, None
    if not isinstance(kind, str) or not _NAME.match(kind):
        return None, f"its pin_kind is {kind!r}, not lower-case words joined by hyphens"
    if not is_kind(kind):
        return None, f"its pin_kind is {kind!r}, longer than {KIND_MAX} characters"
    if place != "block" or home or home_as is not None or panel is not None:
        return None, "it has pin_kind but is not a block, or it also has home, home_as or panel"
    types = {item["name"]: item["type"] for item in checked}
    for name in ("key", "find"):
        if types.get(name) != "string":
            return None, f"it has pin_kind but no string attribute {name}"
    if any(item["required"] for item in checked):
        return None, "it has pin_kind but has a required attribute"
    return kind, None


def _about(value: object) -> tuple[list[str] | None, str | None]:
    """A declared `about` as `(words, reason)`: None for none, else the list of its kinds,
    a single word read as a list of one. A word not in `_ABOUT`, an empty list and a list
    that names a kind twice give the reason the component is refused."""
    if value is None:
        return None, None
    words = [value] if isinstance(value, str) else value
    if not isinstance(words, list) or not words:
        return None, f"its about is {value!r}, not one of {', '.join(_ABOUT)} or a list of them"
    for word in words:
        if word not in _ABOUT:
            return None, f"its about is {value!r}, not one of {', '.join(_ABOUT)} or a list of them"
    if len(set(words)) != len(words):
        return None, f"its about is {value!r}, which names a kind twice"
    return list(words), None


def _refused(name: object, decl: object, reason: str) -> dict[str, str | None]:
    """A refused component's entry: its name and the reason, with its `title` while that is
    one line and the `home_as` it declared while that is one of `_HOME_AS`, else None, so
    Home can name a row or a section it could not place."""
    fields = decl if isinstance(decl, Mapping) else {}
    title, home_as = fields.get("title"), fields.get("home_as")
    return {"name": str(name)[:64], "reason": reason,
            "title": title if _one_line(title) else None,
            "home_as": home_as if isinstance(home_as, str) and home_as in _HOME_AS else None}


def check_components(module: str, components: object, *, has_page: bool,
                     assets: Sequence[str] | None
                     ) -> tuple[list[dict[str, Any]], list[dict[str, str | None]]]:
    """Module `module`'s `COMPONENTS` checked: `(placed, refused)`.

    `has_page` says whether the module declares `PAGE`; `assets` are its page's asset names
    from its export, or None when it has no export. Each placed component carries its
    element name and its script's URL; each refused one, `{"name", "reason", "title",
    "home_as"}`. A field this shell doesn't know is ignored, since a newer
    contract 1 may add optional ones.

    A page carries its `group` in the band and its `order` there; a wrong or absent one
    reads as `setup` and 500, so the page keeps its place in the band. A page may carry
    `band_unless`, the modules whose presence takes its entry out of the band (its address
    still opens it); a value that is not a list of module names reads as none, so the page
    keeps its entry. A page may carry `phone_needs`, the modules beside its own that its
    phone screen is made of, their reads and their acts; a list, even an empty one, says
    the page is a paired phone's, and a value that is not a list of module names reads as
    None, so the page stays off the phone and keeps its place at the desk. A home block may carry `home_as`, one of `_HOME_AS`, and then an
    `order` read the same way; any other `home_as`, or one on a component that is not a
    home block, refuses the component. A `facts`, `row` or section component may carry
    `about`, `session` or `harness` or a list of both, which it carries as a list, and a
    `facts` one must; any other `about`, one on another component, or a `facts` component
    without one refuses the component. A component the fields do not apply to carries them
    as None. A block may carry `panel`, `left` or `right`, to take a place in that side
    panel on Home, with an `order` read the same way and an `icon`, a glyph's name, which
    reads as None when it is not lower-case words joined by hyphens; any other `panel`, or
    one on a component that is not a block, has `home_as` or has a required attribute,
    refuses the component. A block may carry `pin_kind`, the kind of thing it draws a
    pin's row of and finds things to pin of (lower-case words joined by hyphens, at most 32
    characters), and then an `icon` read as a panel block's is; any other `pin_kind`, or
    one on a component that is not a block, is placed at home, has `home_as` or `panel`,
    lacks a string attribute `key` or `find`, or has a required attribute, refuses the
    component. Lower `order` comes first. Home shows the one `main` piece with the lowest
    `order`: under 100 is for a piece that is the reason most people open Moxi.
    """
    placed: list[dict[str, Any]] = []
    refused: list[dict[str, str | None]] = []
    if not isinstance(components, Mapping):
        return placed, refused
    for name, decl in sorted(components.items(), key=lambda item: str(item[0])):
        if not has_page:
            item, reason = None, "its module declares no PAGE, which would serve its script"
        else:
            item, reason = _component(module, name, decl, assets)
        if reason is not None:
            refused.append(_refused(name, decl, reason))
        else:
            placed.append(item)
    return placed, refused


# --- the Modules page's value ----------------------------------------------------------


def _text(value: object) -> str:
    return value[:_REASON_CAP] if isinstance(value, str) else ""


def budget_of(export: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """A page export's budget, `{"rss": <size>, "fds": <int>}`, or None when it has none
    of that shape."""
    budget = export.get("budget") if isinstance(export, Mapping) else None
    if not isinstance(budget, Mapping):
        return None
    rss, fds = budget.get("rss"), budget.get("fds")
    if not isinstance(rss, str) or not isinstance(fds, int) or isinstance(fds, bool):
        return None
    return {"rss": rss, "fds": fds}


def confirmed_paths(export: Mapping[str, Any] | None) -> list[str]:
    """The paths of a page export's confirmed acts, sorted. `client.js` reads them so that
    `api()` refuses such a path and `confirm()` takes only such a path."""
    routes = export.get("routes") if isinstance(export, Mapping) else None
    if not isinstance(routes, Sequence):
        return []
    return sorted({route["path"] for route in routes
                   if isinstance(route, Mapping) and route.get("kind") == "act"
                   and route.get("confirmed") is True and isinstance(route.get("path"), str)})


def _requires(item: Mapping[str, Any]) -> list[str]:
    """The module names a listed module requires outright, as the listing gives them."""
    found = item.get("requires")
    if not isinstance(found, (list, tuple)):
        return []
    return [name for name in found if isinstance(name, str) and is_module_name(name)]


def _optional(item: Mapping[str, Any]) -> list[dict[str, Any]]:
    """A listed module's extras, `{extra, sentence, installed}` each, as the listing gives
    them; one that isn't of that shape is left out."""
    found = item.get("optional")
    if not isinstance(found, (list, tuple)):
        return []
    extras = []
    for entry in found:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("extra"), str):
            continue
        extras.append({"extra": entry["extra"][:_REASON_CAP],
                       "sentence": _text(entry.get("sentence")),
                       "installed": entry.get("installed") is True})
    return extras


def _core(core: Mapping[str, Any] | None) -> dict[str, str] | None:
    """The core's part of the value: `{"version", "short_summary"}`, or None when the
    listing gave no version. A listing from a core without a short line gives ""."""
    version = core.get("version") if isinstance(core, Mapping) else None
    if not isinstance(version, str) or not version:
        return None
    return {"version": version[:_REASON_CAP], "short_summary": _text(core.get("short_summary"))}


def _shown_on(item: Mapping[str, Any]) -> dict[str, str]:
    """Where a listed module's work shows, `{module: words}`, as its `SHOWN_ON` gives it;
    an entry that isn't a module name with words is left out."""
    found = item.get("shown_on")
    if not isinstance(found, Mapping):
        return {}
    return {name: words[:_REASON_CAP] for name, words in sorted(found.items())
            if isinstance(name, str) and is_module_name(name) and isinstance(words, str)
            and words}


def _phone_reads(export: Mapping[str, Any] | None) -> bool:
    """Whether the gateway reaches a read of a module whose page export is `export`: it is
    mounted, passes the export checks and has a gateway read that is no stream."""
    if export is None or gateway_problem(export) is not None:
        return False
    routes = export.get("routes")
    if not isinstance(routes, Sequence):
        return False
    return any(isinstance(route, Mapping) and route.get("kind") == "read"
               and route.get("gateway") is True and not route.get("stream")
               for route in routes)


def _phone_facts(name: str, placed: Sequence[Mapping[str, Any]],
                mounts: Mapping[str, Mapping[str, Any]]) -> tuple[bool, bool]:
    """Module `name`'s `(has_phone_page, has_phone_acts)`, from its placed components and
    every page export (`mounts`). It has a phone page when its page is placed, carries
    `phone_needs` as a list, and the gateway reaches a read of it and of every module that
    list names; it has phone acts when it has a phone page and its own export or a named
    module's has an act the gateway reaches."""
    page = next((item for item in placed if item.get("place") == "page"), None)
    needs = page.get("phone_needs") if page is not None else None
    if not isinstance(needs, list):
        return False, False
    made_of = [name, *(module for module in needs if module != name)]
    if not all(_phone_reads(mounts.get(module)) for module in made_of):
        return False, False
    return True, any(acts_of(mounts.get(module)) for module in made_of)


def modules_value(listing: Sequence[Mapping[str, Any]], mounts: Mapping[str, Mapping[str, Any]],
                  errors: Mapping[str, str], *, at: str | None = None,
                  error: str | None = None,
                  core: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The Modules page's value, `ui.modules` and `/m/ui/api/modules`: every module of
    `listing` (`moxi modules --json`'s), what its page export gave (`mounts`, `errors`)
    and its components as checked. Built key by key to the route's declared shape.

    `core` is the core's part of the listing, `{"version", "short_summary"}` from its
    top-level `moxi` and `short_summary`; the value carries it as given, or None when it
    has no version. Each module carries `short_summary`, its few words for Installed (""
    when it declares none); `shown_on`, where its work shows on another module's page;
    `requires`, the installed modules its distribution requires outright; `optional`, its
    extras with whether each is installed; `has_settings`, whether the Settings page has a
    section for it; and `has_phone_page` and `has_phone_acts`, as `_phone_facts` works them
    out."""
    with_settings = set(section_modules(listing))
    modules = []
    for item in listing:
        name = item["name"]
        page = bool(item.get("page"))
        export = mounts.get(name)
        assets = list(export.get("assets") or ()) if export is not None else None
        placed, refused = check_components(name, item.get("components") or {}, has_page=page,
                                           assets=assets)
        has_phone_page, has_phone_acts = _phone_facts(name, placed, mounts)
        modules.append({
            "name": name,
            "state": _text(item.get("state")),
            "reason": _text(item.get("reason")),
            "version": _text(item.get("version")),
            "summary": _text(item.get("summary")),
            "short_summary": _text(item.get("short_summary")),
            "shown_on": _shown_on(item),
            "page": page,
            "mounted": export is not None,
            "export_error": _text(errors[name]) if name in errors else None,
            "gateway_error": gateway_problem(export) if export is not None else None,
            "budget": budget_of(export),
            "confirmed": confirmed_paths(export),
            "components": placed,
            "refused": refused,
            "requires": _requires(item),
            "optional": _optional(item),
            "has_settings": name in with_settings,
            "has_phone_page": has_phone_page,
            "has_phone_acts": has_phone_acts,
        })
    return {"at": at, "error": error, "contracts": sorted(CONTRACTS), "core": _core(core),
            "modules": modules}


# --- reading the modules ----------------------------------------------------------------


def modules_argv() -> list[str]:
    """`moxi modules --json`, in the spawn rule's form."""
    return [str(python()), "-P", "-m", "moxi", "modules", "--json"]


def read_modules(*, cwd: str | os.PathLike, env: Mapping[str, str] | None = None,
                 timeout: float = MODULES_TIMEOUT,
                 run: Callable[..., subprocess.CompletedProcess] = proc.run
                 ) -> tuple[list[dict[str, Any]] | None, dict[str, Any] | None, str | None]:
    """Every module `moxi modules --json` lists, run in a fresh process from `cwd`:
    `(modules, core, None)`, each module with a valid module name and `core` the core's
    `{"version", "short_summary"}` (None when the listing gives no version), or
    `(None, None, reason)`. Blocking."""
    try:
        done = run(modules_argv(), timeout_s=timeout, cwd=str(cwd), env=env)
    except subprocess.TimeoutExpired:
        return None, None, f"moxi modules ran past {timeout:g} s"
    except OSError as exc:
        return None, None, f"moxi modules could not run: {exc}"
    try:
        data = json.loads(done.stdout)
        listed = data["modules"]
        if not isinstance(listed, list):
            raise TypeError("not a list")
    except (ValueError, KeyError, TypeError):
        return None, None, f"moxi modules exited {done.returncode} with no answer"
    found = [item for item in listed if isinstance(item, dict)
             and isinstance(item.get("name"), str) and is_module_name(item["name"])]
    version = data.get("moxi")
    core = ({"version": version, "short_summary": data.get("short_summary")}
            if isinstance(version, str) and version else None)
    return sorted(found, key=lambda item: item["name"]), core, None


def catalogue_argv() -> list[str]:
    """`moxi modules --available --json`, in the spawn rule's form: the local catalogue
    only, since it never passes `--refresh`."""
    return [str(python()), "-P", "-m", "moxi", "modules", "--available", "--json"]


def _first_line(data: bytes | str | None) -> str:
    """The first line of a command's stderr with text on it, less the `moxi: ` prefix."""
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="replace")
    for line in (data or "").splitlines():
        if line.strip():
            line = line.strip()
            return line.removeprefix("moxi: ")[:_REASON_CAP]
    return ""


def read_catalogue(*, cwd: str | os.PathLike, env: Mapping[str, str] | None = None,
                   timeout: float = MODULES_TIMEOUT,
                   run: Callable[..., subprocess.CompletedProcess] = proc.run
                   ) -> tuple[list[dict[str, str]] | None, str | None]:
    """The catalogue `moxi modules --available --json` gives, run in a fresh process from
    `cwd`: `(rows, None)`, each `{name, summary, install, state, brings}` with a valid
    module name, by name, or `(None, reason)`. `brings` is the modules its install would
    add here, None when that is unknown or the core gave none. The reason on a non-zero exit is the first line of
    the command's stderr less its `moxi: ` prefix. Blocking."""
    command = "moxi modules --available"
    try:
        done = run(catalogue_argv(), timeout_s=timeout, cwd=str(cwd), env=env)
    except subprocess.TimeoutExpired:
        return None, f"{command} ran past {timeout:g} s"
    except OSError as exc:
        return None, f"{command} could not run: {exc}"
    said = _first_line(done.stderr) if done.returncode != 0 else ""
    if said:
        return None, said
    try:
        listed = json.loads(done.stdout)["modules"]
        if done.returncode != 0 or not isinstance(listed, list):
            raise TypeError("not a list")
    except (ValueError, KeyError, TypeError):
        return None, f"{command} exited {done.returncode} with no answer"
    rows = [{"name": item["name"], "summary": _text(item.get("summary")),
             "install": _text(item.get("install")), "state": _text(item.get("state")),
             "brings": _brings(item)}
            for item in listed if isinstance(item, dict)
            and isinstance(item.get("name"), str) and is_module_name(item["name"])]
    return sorted(rows, key=lambda row: row["name"]), None


def _brings(item: Mapping[str, Any]) -> list[str] | None:
    """A catalogue row's `brings` as the core gives it: a list of module names, or None
    when it is unknown, is not a list of names, or the core gave none."""
    found = item.get("brings")
    if not isinstance(found, list) or not all(isinstance(name, str) and is_module_name(name)
                                              for name in found):
        return None
    return sorted(found)


def watched_dirs(env: Mapping[str, str] | None = None) -> list[str]:
    """The directories whose mtime starts a refresh: this environment's site-packages
    (pure and platform) and each `PYTHONPATH` entry of `env` (the children's
    environment), each once."""
    paths = sysconfig.get_paths()
    found: list[str] = []
    entries = [paths.get("purelib"), paths.get("platlib")]
    pythonpath = (env if env is not None else os.environ).get("PYTHONPATH", "")
    entries += pythonpath.split(os.pathsep) if pythonpath else []
    for entry in entries:
        if entry and entry not in found:
            found.append(entry)
    return found


def _mtimes(dirs: Iterable[str]) -> tuple[float | None, ...]:
    out = []
    for watched_dir in dirs:
        try:
            out.append(os.stat(watched_dir).st_mtime)
        except OSError:
            out.append(None)
    return tuple(out)


# --- the snapshot -----------------------------------------------------------------------


@dataclass(frozen=True)
class View:
    """One refresh's result.

    `listing` is every module `moxi modules --json` gave, less those left out; `pages`
    the present modules with `PAGE` other than the shell's own, each with a door in the
    table; `exports` their exports and export errors; `versions` module to version, for
    the starters; `value` the Modules page's value; `error` why `moxi modules` failed, in
    which case the rest is the previous view's.

    `catalogue` is the catalogue's rows and `catalogue_at` when they were read, None
    before any run read them; `catalogue_error` why this refresh's catalogue run failed,
    in which case the rows are the last good ones.
    """

    listing: tuple[dict[str, Any], ...] = ()
    pages: tuple[str, ...] = ()
    exports: Exports = field(default_factory=Exports)
    versions: dict[str, str] = field(default_factory=dict)
    value: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    catalogue: tuple[dict[str, str], ...] = ()
    catalogue_at: str | None = None
    catalogue_error: str | None = None


def catalogue_value(view: View | None, *, error: str | None = None) -> dict[str, Any]:
    """`/m/ui/api/catalogue`'s answer from `view`: `{at, error, modules}`, each row
    `{name, summary, install, state, brings}` as the run that read it found it. `error` is said
    when there is no view to read."""
    if view is None:
        return {"at": None, "error": error, "modules": []}
    return {"at": view.catalogue_at, "error": view.catalogue_error,
            "modules": [dict(row) for row in view.catalogue]}


def _now_text() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class ModuleSnapshot:
    """The shell's module snapshot. See the module docstring.

    `cwd` is the shell's runtime dir, the commands' working directory; `env` gives the
    environment they run in (the children's, a callable read at each refresh, or None for
    this process's). `own` is the shell's own page export, used to check its own
    components. `leave_out` names installed modules, and as `<module>[<extra>]` extras,
    the snapshot leaves out (test shells only), from every read the Modules page and the
    catalogue join: a left-out module is out of the listing and of each module's
    `requires`, and reads `absent` in the catalogue. The core catalogue computes what each
    absent module brings for the remaining installed set. An extra named in the set, or
    named for a left-out module, reads not installed in its module's `optional`.
    `on_view(view)` runs on the loop after each refresh. `listed` is whether a refresh
    has read a listing without an error. `dirs`, `every`, `clock` and `run` are seams
    for tests.

    Everything but the commands runs on the shell's loop; the commands run on a worker
    thread.
    """

    def __init__(self, *, cwd: str | os.PathLike,
                 env: Mapping[str, str] | Callable[[], Mapping[str, str]] | None = None,
                 own: Mapping[str, Any] | None = None, leave_out: Iterable[str] = (),
                 on_view: Callable[[View], Any] | None = None,
                 dirs: Sequence[str] | None = None, every: float = EVERY,
                 clock: Callable[[], float] = time.monotonic,
                 run: Callable[..., subprocess.CompletedProcess] = proc.run):
        self.cwd = cwd
        self._env = env
        self.own = dict(own) if own is not None else None
        self.leave_out = frozenset(leave_out)
        self._left_modules = frozenset(name for name in self.leave_out if "[" not in name)
        self.on_view = on_view
        self.every = every
        self.clock = clock
        self.run = run
        self._dirs = list(dirs) if dirs is not None else None
        self.current: View | None = None
        self.refreshes = 0
        self.listed = False
        self._marks: tuple[float | None, ...] | None = None
        self._looked: float | None = None
        self._retry_at: float | None = None
        self._retry_wait = 0.0
        self._retry_timer: asyncio.TimerHandle | None = None
        self._task: asyncio.Task[None] | None = None
        self._again = False
        self._ready: asyncio.Event | None = None
        self._closed = False

    # -- seams the shell calls -----------------------------------------------------------

    def env(self) -> Mapping[str, str] | None:
        """The environment the commands run in."""
        return self._env() if callable(self._env) else self._env

    def dirs(self) -> list[str]:
        """The watched directories."""
        return self._dirs if self._dirs is not None else watched_dirs(self.env())

    def start(self) -> None:
        """Start the first refresh. Call on the shell's loop."""
        self._event()
        self.request()

    def request(self) -> None:
        """Refresh now, or once more after the refresh that is running."""
        if self._closed:
            return
        if self._task is not None and not self._task.done():
            self._again = True
            return
        self._task = asyncio.ensure_future(self._refreshing())

    def touch(self) -> None:
        """A request needs the snapshot: at most every `every` seconds, look at the
        watched directories, and refresh in the background when one changed or when the
        last refresh failed and its retry is due."""
        now = self.clock()
        if self._looked is not None and now - self._looked < self.every:
            return
        self._looked = now
        if self._marks is None:
            return
        if self._retry_at is not None and now >= self._retry_at:
            self._retry_due()
        elif _mtimes(self.dirs()) != self._marks:
            self.request()

    async def ready(self, timeout: float = FIRST_WAIT) -> bool:
        """Wait for the first refresh, up to `timeout` seconds; whether it is done."""
        if self.current is not None:
            return True
        try:
            async with asyncio.timeout(timeout):
                await self._event().wait()
        except TimeoutError:
            return False
        return True

    async def aclose(self) -> None:
        """Stop refreshing; a command already running is left to its own time limit."""
        self._closed = True
        self._cancel_retry()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    # -- the refresh ---------------------------------------------------------------------

    def _event(self) -> asyncio.Event:
        if self._ready is None:
            self._ready = asyncio.Event()
        return self._ready

    async def _refreshing(self) -> None:
        from moxi import aio

        while True:
            self._again = False
            try:
                view = await aio.offload(self.read)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - one failed refresh keeps the last view
                _log.exception("the module snapshot failed")
                view = None
            self._retry(failed=view is None or view.error is not None
                        or bool(view.exports.errors) or view.catalogue_error is not None)
            if view is not None and not self._closed:
                self.current = view
                self.refreshes += 1
                if view.error is None:
                    self.listed = True
                if self.on_view is not None:
                    try:
                        self.on_view(view)
                    except Exception:  # noqa: BLE001 - a bad view keeps the table it had
                        _log.exception("taking the module snapshot failed")
            self._event().set()
            if not self._again or self._closed:
                return

    def _retry(self, *, failed: bool) -> None:
        """After a refresh: when it failed, the time it runs again, each wait twice the
        last from `every` up to `RETRY_MAX`; when it succeeded, none. A wait under
        `RETRY_MAX` runs it when it falls due as well as on a look; the longest only on a
        look. Call on the shell's loop."""
        self._cancel_retry()
        if not failed:
            self._retry_at, self._retry_wait = None, 0.0
            return
        self._retry_wait = min(max(self._retry_wait * 2, self.every), RETRY_MAX)
        self._retry_at = self.clock() + self._retry_wait
        if self._retry_wait < RETRY_MAX and not self._closed:
            self._retry_timer = asyncio.get_running_loop().call_later(
                self._retry_wait, self._retry_due)

    def _retry_due(self) -> None:
        """A failed refresh's retry has fallen due: run it, once."""
        self._cancel_retry()
        self._retry_at = None
        self.request()

    def _cancel_retry(self) -> None:
        if self._retry_timer is not None:
            self._retry_timer.cancel()
            self._retry_timer = None

    def _without_left_out(self, item: dict[str, Any]) -> dict[str, Any]:
        """A listed module as it reads with the left-out modules and extras absent."""
        if not self.leave_out:
            return item
        name = item["name"]
        requires = item.get("requires")
        if isinstance(requires, list):
            item = {**item, "requires": [m for m in requires if m not in self._left_modules]}
        optional = item.get("optional")
        if isinstance(optional, list):
            item = {**item, "optional": [
                {**extra, "installed": False}
                if isinstance(extra, Mapping) and (extra.get("extra") in self._left_modules
                                                   or f"{name}[{extra.get('extra')}]"
                                                   in self.leave_out)
                else extra for extra in optional]}
        return item

    def _catalogue_without_left_out(
            self, rows: list[dict[str, Any]], listing: list[dict[str, Any]] | None,
            env: Mapping[str, str] | None) -> tuple[dict[str, Any], ...]:
        """Use the core's catalogue to answer for the test shell's installed set."""
        if not self._left_modules:
            return tuple(rows)
        installed = {item["name"] for item in listing or () if item.get("state") != ABSENT}
        installed -= self._left_modules
        brings = None
        if listing is not None:
            try:
                # Older cores don't provide dependency facts.
                brings = getattr(core_catalogue.load(env), "brings", None)
            except (OSError, core_catalogue.CatalogueError) as exc:
                _log.warning("the small-install catalogue could not read dependencies: %s", exc)
        found = []
        for row in rows:
            name = row["name"]
            if row["state"] == ABSENT or name in self._left_modules:
                row = {**row, "state": ABSENT,
                       "brings": brings(name, installed) if brings is not None else None}
            found.append(row)
        return tuple(found)

    def read(self) -> View:
        """One refresh's commands and checks: blocking, so the shell runs it on a worker
        thread. The watched directories' mtimes are taken first, so a change made while
        the commands run starts another refresh."""
        env = self.env()
        self._marks = _mtimes(self.dirs())
        at = _now_text()
        timeout = MODULES_TIMEOUT if self.listed else FIRST_MODULES_TIMEOUT_S
        listing, core, error = read_modules(cwd=self.cwd, env=env, timeout=timeout,
                                            run=self.run)
        previous = self.current
        rows, catalogue_error = read_catalogue(cwd=self.cwd, env=env, run=self.run)
        if rows is None:
            _log.warning("the module snapshot kept its last catalogue: %s", catalogue_error)
            catalogue = previous.catalogue if previous is not None else ()
            catalogue_at = previous.catalogue_at if previous is not None else None
        else:
            catalogue = self._catalogue_without_left_out(rows, listing, env)
            catalogue_at = at
        read = {"catalogue": catalogue, "catalogue_at": catalogue_at,
                "catalogue_error": catalogue_error}
        if listing is None:
            _log.warning("the module snapshot kept its last view: %s", error)
            if previous is None:
                return View(value=modules_value((), {}, {}, at=at, error=error), error=error,
                            **read)
            value = dict(previous.value, error=error)
            return View(previous.listing, previous.pages, previous.exports, previous.versions,
                        value, error, **read)
        listing = [self._without_left_out(item) for item in listing
                   if item["name"] not in self._left_modules]
        pages = tuple(item["name"] for item in listing
                      if item.get("state") == "present" and item.get("page")
                      and item["name"] != OWN_MODULE)

        def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
            return self.run(argv, env=env, **kwargs)

        exports = export_tables(pages, cwd=self.cwd, run=run)
        versions = {item["name"]: item["version"] for item in listing
                    if item["name"] in pages and isinstance(item.get("version"), str)
                    and item["version"]}
        mounts = dict(exports.mounts)
        if self.own is not None:
            mounts[OWN_MODULE] = self.own
        value = modules_value(listing, mounts, exports.errors, at=at, core=core)
        return View(tuple(listing), pages, exports, versions, value, **read)
