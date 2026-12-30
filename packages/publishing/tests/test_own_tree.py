"""The package holds no fleet name: moxi-dev's tag, reference and naming checks pass on it,
and no private-name entry of the tests' secrets config appears in its source."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1]
WORKSPACE = PACKAGE.parents[1]
PREFIX = PACKAGE.relative_to(WORKSPACE).as_posix() + "/"
#: The private names the tests' secrets config holds (the `names` fixture).
TEST_NAMES = ("bobsecret", "bob@private.example.test")


def _in_git() -> bool:
    if shutil.which("git") is None:
        return False
    done = subprocess.run(["git", "-C", str(WORKSPACE), "rev-parse", "--is-inside-work-tree"],
                          capture_output=True, text=True, check=False)
    return done.returncode == 0 and done.stdout.strip() == "true"


#: The tag check lists the files by git, so it runs only in a git checkout; a plain copy
#: of the tree, such as one shipped without `.git`, skips it.
_LISTED_BY_GIT = pytest.mark.skipif(not _in_git(),
                                    reason="not a git checkout, so git lists no files")
#: The reference and naming checks read every file of the workspace (about 8 s each), as
#: `moxi-dev check` does on every run; here they run in the slow tier, put back when a file
#: of this package changes.
_WHOLE_TREE = (pytest.mark.slow, pytest.mark.touches("packages/publishing/**"))


@pytest.mark.parametrize("check", [pytest.param("tags", marks=_LISTED_BY_GIT),
                                   pytest.param("refs", marks=_WHOLE_TREE),
                                   pytest.param("naming", marks=_WHOLE_TREE)])
def test_moxi_devs_checks_pass_on_the_package(check):
    # The release test's venv holds no workspace member, so moxi-dev may be absent there.
    scanner = pytest.importorskip(f"moxi_dev.{check}")
    found = [str(hit) for hit in scanner.scan(WORKSPACE) if hit.path.startswith(PREFIX)]
    assert found == []


def test_no_private_name_of_the_test_config_is_in_the_source():
    sources = [p for p in (PACKAGE / "src").rglob("*")
               if p.is_file() and "__pycache__" not in p.parts]
    assert len(sources) > 5
    for path in sources:
        text = path.read_text(encoding="utf-8").casefold()
        for name in TEST_NAMES:
            assert name not in text, (path.name, name)
