"""Helpers loadout's install tests share: a loadout folder with items in it, and readers
of what the core placer and loadout recorded."""

from __future__ import annotations

import json
import os
import shutil
import sys
import textwrap
from pathlib import Path

import pytest
from moxi_dev.testing import console_script

from moxi import harnesses
from moxi.paths import link_target

#: The form the core's placer gives a skill's folder by default: a link, and on Windows,
#: where a folder links only as a junction the `skills.form` setting asks for, a copy.
DIR_FORM = "copy" if sys.platform == "win32" else "link"

#: The step ui's line gives for the browser shell to take a change (`moxi_ui.terminal.where`).
UI_STEP = ("log out and back in" if sys.platform in ("darwin", "win32")
           else "moxi ui stop")

#: The fix ui's line gives when git is on the terminal's PATH and not the job's: on macOS
#: Moxi writes the terminal's PATH into the browser shell's unit, so it is ui's install;
#: elsewhere the PATH to set (`moxi_ui.terminal.check`).
GIT_PATH_STEP = ("moxi install ui in your own terminal" if sys.platform == "darwin"
                 else "PATH, with git's folder on it,")

GIT_BASH_TMP_WARNING = "bash.exe: warning: could not find /tmp, please create!"


def guard_text(text: str, *, platform: str | None = None, after: str = "",
               alone: str | None = None) -> str:
    """Drop one Git Bash startup warning before the guard's own text on Windows.

    `after` is what comes before the guard's text in `text`, kept as it is. With `alone`, a
    guard text that is the warning and nothing else is a guard that wrote nothing, and reads
    as `alone`."""
    if (sys.platform if platform is None else platform) != "win32" or not text.startswith(after):
        return text
    said = text[len(after):]
    if alone is not None and said == GIT_BASH_TMP_WARNING:
        return after + alone
    first, _, rest = said.partition("\n")
    if (first.removesuffix("\r") == GIT_BASH_TMP_WARNING and rest
            and GIT_BASH_TMP_WARNING not in rest.splitlines()):
        return after + rest
    return text


#: What a stand-in does when it is started: it records its name and arguments beside
#: itself and fails.
STAND_IN = '''\
import os, sys
name = os.path.splitext(os.path.basename(__file__))[0]
log = os.path.join(os.path.dirname(os.path.abspath(__file__)), "started.log")
with open(log, "a", encoding="utf-8") as out:
    out.write(" ".join([name, *sys.argv[1:]]) + "\\n")
sys.exit(f"stand-in {name}: no test starts a real harness")
'''


class StandIns:
    """A folder with a stand-in for every program the core's harness rows name."""

    def __init__(self, path: Path):
        self.path = path
        self.log = path / "started.log"
        self._seen = 0

    def make(self) -> None:
        self.path.mkdir()
        for facts in harnesses.built_in().values():
            for program in facts.programs:
                console_script(self.path, program, STAND_IN)

    def _lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def started(self) -> list[str]:
        """The stand-ins started since the last `forget` or `check`, each with its arguments."""
        return self._lines()[self._seen:]

    def forget(self) -> None:
        """Leave out what has been started so far, for a test that starts one on purpose."""
        self._seen = len(self._lines())

    def check(self) -> None:
        """Fail the test when it started a stand-in."""
        started = self.started()
        self.forget()
        if started:
            pytest.fail("the test started a harness's program: " + "; ".join(started),
                        pytrace=False)


def stand_ins(tmp_path_factory) -> StandIns:
    """The stand-ins of this test run, made at the first call."""
    found = StandIns(tmp_path_factory.getbasetemp() / "stand-ins")
    if not found.path.exists():
        found.make()
    return found


def configure(loadout_dir: Path) -> Path:
    """Make `loadout_dir` the configured loadout folder; return it."""
    from moxi import config

    loadout_dir.mkdir(parents=True, exist_ok=True)
    config.set_value("loadout", "source", str(loadout_dir), by="test")
    return loadout_dir


def manifest(loadout_dir: Path, text: str) -> Path:
    path = loadout_dir / "loadout.toml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def skill(loadout_dir: Path, name: str, body: str = "Do the thing.\n") -> Path:
    path = loadout_dir / name
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: A skill.\n---\n{body}",
                                   encoding="utf-8")
    return path


def agent(path: Path, name: str, extra: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {name}\ndescription: An agent.\n{extra}---\nYou help.\n",
                    encoding="utf-8")
    return path


def _same_path(a: str | os.PathLike, b: str | os.PathLike) -> bool:
    def norm(p):
        return os.path.normcase(os.path.normpath(os.fspath(p)))
    return norm(a) == norm(b)


def placed(path: Path, source: Path | str | None = None) -> bool:
    """Whether the placer's own form stands at `path`, of `source` when it is named: a link
    to it, or, on Windows, a copy (a folder holding the placer's mark, or a file with the
    source's bytes where the account can't make symlinks)."""
    from moxi import place

    path = Path(path)
    if path.is_symlink():
        return source is None or _same_path(link_target(path), source)
    if sys.platform != "win32":
        return False
    if path.is_dir():
        mark = path / place.MARK
        if not mark.is_file():
            return False
        named = json.loads(mark.read_text(encoding="utf-8")).get("source")
        return source is None or (named is not None and _same_path(named, source))
    return path.is_file() and (source is None
                               or path.read_bytes() == Path(source).read_bytes())


def placement_of(path: Path) -> str | bytes:
    """What the placer left at `path`, to compare across a run: a link's text, or a copied
    folder's mark (which holds the copy's hash)."""
    from moxi import place

    path = Path(path)
    return link_target(path) if path.is_symlink() else (path / place.MARK).read_bytes()


def unplace(path: Path) -> None:
    """Remove what the placer put at `path`: a link, or a folder's copy (`DIR_FORM`)."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def codex_agent(path: Path, name: str) -> Path:
    """A Codex agent's own `.toml` file at `path`, named `name`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'name = "{name}"\ndescription = "A Codex agent."\n'
                    'developer_instructions = "You help."\n', encoding="utf-8")
    return path


def claude(kind: str = "skills") -> Path:
    return Path(os.environ["CLAUDE_CONFIG_DIR"]) / kind


def codex_skills() -> Path:
    return Path(os.environ["CODEX_HOME"]) / "skills"


def codex_agents() -> Path:
    return Path(os.environ["CODEX_HOME"]) / "agents"


def use_pi() -> Path:
    """Pi's folder with a file of Pi's own in it, so Pi gets the items that don't name it."""
    from moxi_loadout import harness

    path = harness.pi_home() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")
    return path


def use_grok() -> Path:
    """Grok's folder with a file of Grok's own in it, so Grok gets the items that don't
    name it."""
    from moxi_loadout import harness

    path = harness.home("grok") / "version.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")
    return path


def core_ledger() -> dict:
    from moxi import paths, place

    path = paths.core().state_dir() / place.LEDGER
    return json.loads(path.read_text()) if path.exists() else {}


def owner_of(target: Path) -> str | None:
    from moxi.place import target_key

    key = target_key(target)
    for owner, record in core_ledger().items():
        if key in record.get("placed", {}):
            return owner
    return None


def handed(owner: str) -> dict:
    return core_ledger().get(owner, {}).get("handed", {})
