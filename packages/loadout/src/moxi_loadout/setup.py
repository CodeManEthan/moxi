"""loadout's `SETUP`, which `moxi install loadout` runs on every install and upgrade.

`setup()` does four things, in order, and places nothing:

1. **The example.** When the loadout folder is missing or empty, it writes the example
   manifest the package ships (every item commented out) as `loadout.toml`, with empty
   `skills/` and `agents/` folders beside it. A folder with anything in it is the user's
   and is left alone.
2. **The opencode row.** It adds an opencode row to the core's harness table when there
   is none, and records it (`moxi_loadout.harness_row`).
3. **Adoption.** It lists every installed module's own skill placements in the manifest
   with the harnesses they were placed for, then hands them to loadout, unseeded
   (`moxi_loadout.adoption.take`), so the yes the user gave at each module's question is
   kept. The next `moxi loadout install` records them in loadout's ledger. A manifest
   that doesn't read, or a write of it that fails, comes before any hand-over, so its
   line says no module skill was taken over, and none was.
4. **The git hook pieces.** With repo installed and the folder in a git work tree, it
   registers the two pieces there while `reinstall_on_commit` is on, or removes them
   while it is off (`moxi_loadout.repo_link`). A failure is a line, and setup still
   returns 0 for it: the doctor's row names what is missing.

It runs under the install's claim on the core lock and never takes `install.lock`. Every
manifest write holds loadout's manifest lock, so no lock file lands in the folder.

While the manifest isn't there and loadout holds what it placed
(`moxi_loadout.ledger.missing_manifest`), steps 1 and 3 are skipped and its lines say
why, so no example manifest stands in for the missing one.

It returns 0, or one line per step that failed (the install then says setup failed);
the steps after a failed one still run when they can.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

#: The example manifest the package ships, a resource of `moxi_loadout`.
EXAMPLE = "example/loadout.toml"
#: The folders the example's comments name, made empty beside it.
EXAMPLE_DIRS = ("skills", "agents")


def setup(*, say: Callable[[str], object] = print) -> int | str:
    """The announcement's `SETUP`. The global mode comes from the manifest."""
    from moxi.config import ConfigError
    from moxi.files import LockTimeout

    from moxi_loadout import adoption, harness_row, ledger, settings, stores
    from moxi_loadout.manifest import ManifestError

    failed: list[str] = []
    try:
        machine = settings.read()
    except ConfigError as exc:
        return f"loadout: its settings don't read: {exc}"
    loadout_dir = machine.source
    try:
        gone = ledger.missing_manifest(stores.manifest_path(loadout_dir))
    except ledger.LedgerError as exc:
        return f"loadout: {exc}"
    if gone:
        say(f"loadout: {gone[0]}, so setup wrote no example and took no module skill over")
        for line in gone[1:]:
            say(line)
    try:
        if not gone and write_example(loadout_dir):
            say(f"loadout: wrote {stores.manifest_path(loadout_dir)} with commented examples "
                "for Claude Code, Codex, Grok, Muse, OpenCode and Pi")
    except (OSError, LockTimeout) as exc:
        failed.append(f"loadout: the example manifest wasn't written: {exc}")
    try:
        harness_row.add(say=say)
    except (ConfigError, ledger.LedgerError, LockTimeout) as exc:
        failed.append(f"loadout: the opencode row wasn't added: {exc}")
    try:
        for t in ([] if gone else adoption.take(loadout_dir=loadout_dir, say=say)):
            say(f"loadout: took over {t.module}/{t.placed.name} for {t.placed.harness}")
    except (ManifestError, LockTimeout) as exc:
        failed.append(f"loadout: no module skill was taken over: {_one_line(exc)}")
    from moxi_loadout import repo_link

    repo_link.sync(loadout_dir, enabled=machine.reinstall_on_commit, say=lambda line: say(
        f"loadout: {line}"))
    return "\n".join(failed) if failed else 0


def write_example(loadout_dir: str | os.PathLike) -> bool:
    """Write the example manifest into `loadout_dir` when the folder is missing or empty.
    Returns whether it wrote. Holds the manifest's lock, so it never writes over a
    manifest another writer has just made."""
    import importlib.resources

    from moxi.files import atomic_write, lock

    from moxi_loadout import stores

    loadout_dir = Path(loadout_dir)
    if not _empty(loadout_dir):
        return False
    text = importlib.resources.files("moxi_loadout").joinpath(EXAMPLE).read_text(
        encoding="utf-8")
    with lock(stores.manifest_lock(), timeout_s=10.0):
        if not _empty(loadout_dir):
            return False
        os.makedirs(loadout_dir, exist_ok=True)
        atomic_write(stores.manifest_path(loadout_dir), text, mode=0o644)
        for name in EXAMPLE_DIRS:
            os.makedirs(loadout_dir / name, exist_ok=True)
    return True


def _empty(loadout_dir: Path) -> bool:
    if not os.path.lexists(loadout_dir):
        return True
    with os.scandir(loadout_dir) as found:
        return next(found, None) is None


def _one_line(exc: BaseException) -> str:
    return " ".join(str(exc).split())


__all__ = ["EXAMPLE", "setup", "write_example"]
