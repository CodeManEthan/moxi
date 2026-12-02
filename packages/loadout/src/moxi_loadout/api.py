"""loadout's API, interface 1: its push and the global text a harness reads, in process.

A module that takes loadout reaches this through the core:

    found = moxi.modules.load("loadout", interface=1)
    state = found.api.push_state()

Interface 1 is three calls:

- `push()`: runs `moxi loadout push` and returns its `Result`: `status` (`pushed`,
  `clean`, `refused` or `failed`), `hits` (each with its commit or None for a staged
  line, `path`, `line`, `rule` and `fingerprint`, never the matched text), `pushed` (the
  commit count), `line()` (a line with several matches named once, with their count),
  `summary()` (the hits counted by commit and kind, not named), `next_step()` (what
  clears a refusal's hits) and `advice()`, `exit_code` and `as_dict()`. See
  `moxi_loadout.push`.
- `push_state(timeout_s=3.0)`: how the push stands, without reaching the remote, as a
  `PushState`: `enabled`, or off with `why`, `fix` and the `missing` modules; `remote`
  and `branch`; `pushed_before`, false when this clone has never pushed or fetched the
  branch; `ahead`, the commits the remote-tracking ref lacks, and `behind`, the commits
  it has that this clone lacks (with `fix` the pull that takes them); `last`, the last
  push's `Result`; `problem`, what git couldn't read; `line()` (with the last result's
  `summary()`) and `as_dict()`. Its git
  calls take `timeout_s` seconds in all.
- `reads(harness)`: the global text files `harness` reads through loadout, as absolute
  paths: the shared file (`global.md` by default) while it exists, then the harness's
  part (`global.claude.md` for `claude`) while one is there. Empty when the manifest's
  global mode is `off` or loadout writes no global file for that harness. Raises
  `moxi.config.ConfigError` when loadout's config doesn't read, and
  `moxi_loadout.manifest.ManifestError` when the manifest doesn't.

Importing this module loads neither repo nor secrets; `push()` and `push_state()` reach
them at the point of use.
"""

from __future__ import annotations

import os
from pathlib import Path

from moxi_loadout.push import PushState, Result


def push() -> Result:
    """Run the push and return its result. See the module's docs."""
    from moxi_loadout import push as _push

    return _push.push()


def push_state(*, timeout_s: float = 3.0) -> PushState:
    """How the push stands; its git calls may take `timeout_s` seconds in all."""
    from moxi_loadout import push as _push

    return _push.push_state(timeout_s=timeout_s)


def reads(harness: str) -> list[Path]:
    """The global text files `harness` reads through loadout. See the module's docs."""
    from moxi_loadout import globalfile, manifest
    from moxi_loadout import harness as hz

    found = manifest.load()
    shared = found.global_file
    if found.global_mode == "off" or shared is None or harness not in hz.HARNESSES:
        return []
    return [p for i, p in enumerate(globalfile.reads(shared, harness))
            if i or os.path.isfile(p)]


__all__ = ["PushState", "Result", "push", "push_state", "reads"]
