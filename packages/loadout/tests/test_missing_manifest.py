"""A manifest that isn't there while loadout holds what it placed: install, status, the
doctor and every manifest write refuse and change nothing; an empty manifest that is
there, a first install and the uninstall run as they always do."""

from __future__ import annotations

import json
import os
import shutil

import loadout_kit as kit
import pytest
from moxi.exit import REFUSED

from moxi_loadout import adoption, doctor, harness, install, ledger, setup, stores, strays, \
    teardown, writes
from moxi_loadout.manifest import ManifestError

LISTED = '[user]\nskills = ["review"]\npermissions = ["git-reads"]\n' \
    '[permissions.git-reads]\nallow = [{ shell = ["git", "status"] }]\n'


@pytest.fixture
def lo(loadout_dir):
    """The loadout folder, its skill and permission rule installed."""
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.manifest(loadout_dir, LISTED)
    out = install.install()
    assert out.code == 0, out.text()
    assert kit.placed(kit.claude() / "review")
    return loadout_dir


def held() -> tuple:
    """What loadout holds: its ledger, the core placer's records and Claude's settings."""
    return (ledger.read(), kit.core_ledger(),
            harness.settings_file("claude").read_text(encoding="utf-8"))


def moved(loadout_dir) -> None:
    shutil.move(os.fspath(loadout_dir), os.fspath(loadout_dir.parent / "moved-away"))


def test_install_with_the_loadout_dir_gone_changes_nothing_and_says_what_to_do(lo):
    before = held()
    moved(lo)
    out = install.install()
    assert out.code == REFUSED, out.text()
    assert held() == before
    assert kit.placed(kit.claude() / "review")
    assert not lo.exists()
    text = "\n".join(out.text())
    assert f"the loadout folder {lo} isn't there" in out.lines[0]
    assert "the source setting names it; moxi config loadout shows it" in text
    assert "moxi config set loadout source DIR" in text
    assert "mount it" in text
    assert f"create an empty {lo / 'loadout.toml'}" in text
    assert "nothing listed" not in text


def test_a_loadout_dir_without_its_manifest_refuses_too(lo):
    before = held()
    os.unlink(lo / "loadout.toml")
    out = install.install()
    assert out.code == REFUSED
    assert out.lines[0].startswith(f"{lo} has no loadout.toml")
    assert held() == before


def test_the_default_loadout_dir_is_named_as_the_empty_setting(loadout_dir):
    from moxi import config

    config.set_value("loadout", "source", "", by="test")
    default = stores.default_source()
    kit.skill(default / "skills", "review")
    kit.manifest(default, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    os.unlink(default / "loadout.toml")
    out = install.install()
    assert out.code == REFUSED
    assert "the source setting is empty, so it is loadout's default folder" in out.lines[1]


def test_a_lost_ledger_still_refuses_while_the_placer_holds_loadouts(lo):
    os.unlink(stores.ledger_path())
    moved(lo)
    out = install.install()
    assert out.code == REFUSED
    assert kit.placed(kit.claude() / "review")


def test_an_empty_manifest_that_is_there_still_takes_everything_out(lo):
    kit.manifest(lo, "")
    out = install.install()
    assert out.code == 0, out.text()
    assert not os.path.lexists(kit.claude() / "review")
    assert ledger.read()["placed"] == {}


def test_a_first_install_with_no_loadout_dir_runs_as_before(loadout_dir):
    kit.configure(loadout_dir)
    loadout_dir.rmdir()
    out = install.install()
    assert out.code == 0, out.text()
    assert not any("isn't there" in line for line in out.lines)
    assert install.install(dry_run=True).code == 0


def test_status_says_the_loadout_dir_is_not_there_for_each_row_and_dry_run_refuses(lo):
    moved(lo)
    out = install.status()
    assert out.lines[0].startswith(f"the loadout folder {lo} isn't there")
    rows = [r for r in out.rows if r.state != "ok"]
    assert rows, out.text()
    for r in rows:
        assert r.reason == "the loadout folder isn't there; install leaves it", r
    assert not any("no longer wanted" in line for line in out.text())
    assert install.install(dry_run=True).code == REFUSED


def test_the_doctor_fails_the_manifest_row(lo):
    moved(lo)
    [row] = [r for r in doctor.rows() if r.name == "manifest"]
    assert row.state == "fail"
    assert f"{lo} isn't there" in row.detail
    assert row.problem == ("Loadout still holds what it placed, but the manifest is "
                           "gone")
    assert row.fix_command is None
    assert "moxi config set loadout source DIR" in row.fix


def test_the_manifest_rows_words_name_the_source_setting_as_a_step(lo):
    moved(lo)
    [row] = [r for r in doctor.rows() if r.name == "manifest"]
    assert row.name == "manifest" and row.state == "fail"
    assert row.detail.startswith(f"the loadout folder {lo} isn't there")
    assert row.problem == ("Loadout still holds what it placed, but the manifest is "
                           "gone")
    assert row.fix_words.startswith(
        "See where the source setting points with moxi config loadout")
    assert "names it" not in row.fix_words
    assert "moxi config set loadout source DIR" in row.fix_words
    assert "if its disk isn't mounted: mount it, then install again" in row.fix_words
    assert row.fix_command is None
    assert row.fix == row.fix_words


def test_the_manifest_rows_words_name_an_empty_source_setting_as_a_step(loadout_dir):
    from moxi import config

    config.set_value("loadout", "source", "", by="test")
    default = stores.default_source()
    kit.skill(default / "skills", "review")
    kit.manifest(default, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    os.unlink(default / "loadout.toml")
    [row] = [r for r in doctor.rows() if r.name == "manifest"]
    assert row.name == "manifest" and row.state == "fail"
    assert row.detail.startswith(f"{default} has no loadout.toml")
    assert row.problem == ("Loadout still holds what it placed, but the manifest is "
                           "gone")
    assert row.fix_words.startswith(
        "See the source setting with moxi config loadout; the setting is empty, so "
        "the folder is loadout's default")
    assert "so it is" not in row.fix_words
    assert "moxi config set loadout source DIR" in row.fix_words
    assert row.fix_command is None


def test_a_manifest_write_refuses_and_makes_nothing(lo):
    moved(lo)
    with pytest.raises(ManifestError) as caught:
        writes.add("skill", "other")
    assert caught.value.exit_code == REFUSED
    assert "isn't there" in caught.value.lines[0]
    with pytest.raises(ManifestError):
        writes.set_mode("off")
    assert not lo.exists()


def test_adoption_takes_nothing_and_says_so(lo):
    moved(lo)
    said: list[str] = []
    assert adoption.take(say=said.append) == []
    assert said and said[0].startswith("loadout: no module skill was taken over:")
    assert not lo.exists()


def test_setup_writes_no_example(lo):
    moved(lo)
    said: list[str] = []
    assert setup.setup(say=said.append) == 0
    assert not lo.exists()
    assert any("setup wrote no example" in line for line in said), said


def test_taking_a_stray_copies_nothing(lo):
    target = kit.claude() / "mine"
    target.mkdir()
    (target / "SKILL.md").write_text("---\nname: mine\ndescription: Mine.\n---\nmine\n",
                                     encoding="utf-8")
    moved(lo)
    with pytest.raises(ManifestError) as caught:
        strays.take(target)
    assert caught.value.exit_code == REFUSED
    assert not lo.exists()


def test_uninstall_still_takes_everything_out(lo):
    from moxi import place

    moved(lo)
    assert teardown.teardown(say=lambda line: None) == 0
    assert not os.path.lexists(kit.claude() / "review")
    assert place.status("loadout") == []
    rules = json.loads(harness.settings_file("claude").read_text(encoding="utf-8"))
    assert "Bash(git status)" not in json.dumps(rules)
