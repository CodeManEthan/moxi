"""Audio's package contract and discovery through the core."""

from pathlib import Path

from moxi import modules
from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_the_repository_readme_lists_this_package():
    readme = ROOT.parents[1] / "README.md"
    assert "| `packages/audio` | `moxi-audio` |" in readme.read_text(encoding="utf-8")


def test_audio_needs_only_the_core():
    found = modules.load("audio")
    assert found.cli == "moxi_audio.cli:main"
    assert found.state == "present"
    assert not found.optional
