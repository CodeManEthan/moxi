"""A plain harness for tests, `toy`: one catalog file read by the general composer, put
in place of a shipped one for one test (`install`)."""

from __future__ import annotations

import dataclasses
from types import MappingProxyType

from moxi_launcher import catalog, store

NAME = "toy"

META = """
[catalog]
harness = "toy"
checked = "1.0.0"
composer = "plain"
command = "toy"
links = ["slots", "projects"]
{meta}

[catalog.modes.interactive]
words = "toy"
args = []
targets = ["terminal", "slot"]
prompt = "argv"

[catalog.modes.single]
words = "toy --prompt-file"
args = ["--quiet"]
targets = ["headless"]
prompt = "file"
prompt_flag = "--prompt-file"

[catalog.help.toy]
command = ["toy", "--help"]
modes = ["interactive", "single"]
others = ["--help"]
"""

ROWS = """
[model]
type = "string"
default = ""
doc = "The model."
fork = "copy"
flag = "-m"
modes = ["interactive", "single"]

[permission_mode]
type = "enum"
default = "default"
values = ["default", "acceptEdits", "bypassPermissions", "plan"]
posture = true
doc = "The permission mode."
fork = "copy"
flag = "--permission-mode"
modes = ["interactive", "single"]

[output_format]
type = "enum"
default = ""
values = ["plain", "json"]
doc = "Output format for headless mode."
fork = "copy"
flag = "--output-format"
modes = ["single"]

[cwd]
type = "path"
default = ""
owned = true
doc = "The directory toy works in: the launch's own."
fork = "copy"
flag = "--cwd"
modes = ["interactive", "single"]
"""


def text(*, meta: str = "", rows: str = "") -> str:
    """The toy catalog's text, with `meta` lines added to its `[catalog]` table and
    `rows` added after its rows."""
    return ROWS + rows + META.replace("{meta}", meta)


def parse(*, meta: str = "", rows: str = "") -> catalog.Catalog:
    return catalog.parse_text(text(meta=meta, rows=rows), harness=NAME,
                              source="toy.toml")


def install(monkeypatch, *, meta: str = "", rows: str = "") -> catalog.Catalog:
    """Ship `toy` beside the real harnesses for this test: in `catalog.HARNESSES`,
    `catalog.load`, `MODES`, `COMMANDS`, `store.HARNESSES` and the `harness` row's
    values."""
    cat = parse(meta=meta, rows=rows)
    real_load = catalog.load
    launcher = catalog.launcher()
    harness = launcher["harness"]
    launcher = dataclasses.replace(launcher, rows=MappingProxyType({
        **launcher.rows,
        "harness": dataclasses.replace(harness, values=(*harness.values, NAME))}))
    monkeypatch.setattr(catalog, "launcher", lambda: launcher)
    modes, commands = catalog._shipped_modes()
    monkeypatch.setattr(catalog, "HARNESSES", (*catalog.HARNESSES, NAME))
    monkeypatch.setattr(store, "HARNESSES", (*store.HARNESSES, NAME))
    monkeypatch.setattr(catalog, "load",
                        lambda harness: cat if harness == NAME else real_load(harness))
    monkeypatch.setattr(catalog, "_shipped_modes", lambda: (
        {**modes, NAME: tuple(cat.modes)},
        {**commands, **{(NAME, m): mode.words for m, mode in cat.modes.items()}}))
    return cat
