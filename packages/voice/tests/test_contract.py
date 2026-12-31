"""Voice's package contract and discovery through the core."""

from pathlib import Path

from moxi import catalogue, modules
from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_the_repository_readme_lists_this_package():
    readme = ROOT.parents[1] / "README.md"
    assert "| `packages/voice` | `moxi-voice` |" in readme.read_text(encoding="utf-8")


def test_voice_is_found_and_needs_turns():
    found = modules.load("voice")
    assert found.cli == "moxi_voice.cli:main"
    assert found.state == "present"
    entry = next(entry for entry in catalogue.shipped().entries if entry.name == "voice")
    assert entry.unreleased
    assert entry.requires == ("turns",)
