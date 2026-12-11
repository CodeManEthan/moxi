"""Antigravity folder trust read from saved settings without changing them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from moxi_launcher import catalog, folder_trust
from moxi_launcher.codex_trust import NO_ENTRY, TRUSTED, USERS


TRUST = catalog.Trust("--settings", "trustedWorkspaces",
                      "~/.gemini/antigravity-cli/settings.json")


def saved_file(home: Path) -> Path:
    path = home / ".gemini" / "antigravity-cli" / "settings.json"
    path.parent.mkdir(parents=True)
    return path


def write_saved(home: Path, value, *, bom: bool = False) -> Path:
    path = saved_file(home)
    prefix = "\ufeff" if bom else ""
    path.write_text(prefix + json.dumps(value), encoding="utf-8")
    return path


def unchanged(path: Path):
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    def check() -> None:
        assert (path.read_bytes(), path.stat().st_mtime_ns) == before

    return check


def test_a_missing_saved_file_records_no_entry_and_passes_the_workspace(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    record, forms = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert (record.case, record.level) == (NO_ENTRY, TRUSTED)
    assert forms == (str(work),)
    assert "does not exist" in record.line and "written nowhere" in record.line


def test_a_saved_entry_for_the_workspace_is_honoured_without_changing_the_file(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(work)]})
    check = unchanged(path)
    record, forms = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert (record.case, record.level, forms) == (USERS, TRUSTED, (str(work),))
    assert "your agy settings trust" in record.line
    check()


@pytest.mark.parametrize("entry", ["parent", "git-root"])
def test_a_parent_or_git_root_does_not_trust_a_subfolder(tmp_path, entry):
    root = tmp_path / "repo"
    work = root / "inside"
    work.mkdir(parents=True)
    (root / ".git").mkdir()
    trusted = tmp_path if entry == "parent" else root
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(trusted)]})
    check = unchanged(path)
    record, _ = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert record.case == NO_ENTRY
    check()


@pytest.mark.usefixtures("needs_symlinks")
def test_a_symlinked_workspace_passes_the_given_and_canonical_forms(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(real, target_is_directory=True)
    record, forms = folder_trust.settle(
        str(linked), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert record.case == NO_ENTRY
    assert forms == (str(linked), str(real))


def test_a_bom_saved_file_is_read(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(work)]}, bom=True)
    check = unchanged(path)
    record, _ = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert record.case == USERS
    check()


@pytest.mark.parametrize("text", ["not json", "[]", '{"trustedWorkspaces": {}}'])
def test_an_invalid_saved_file_refuses_trust_without_changing_it(tmp_path, text):
    work = tmp_path / "work"
    work.mkdir()
    path = saved_file(tmp_path)
    path.write_text(text)
    check = unchanged(path)
    with pytest.raises(folder_trust.TrustUnsettled) as caught:
        folder_trust.settle(
            str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert caught.value.code == "trust-unsettled" and caught.value.row == "trust"
    assert "error screen" in caught.value.problem
    check()


def test_an_unreadable_saved_file_refuses_trust_without_writing_it(
        tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": []})
    check = unchanged(path)
    real = Path.read_text

    def unreadable(self, *args, **kwargs):
        if self == path:
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable)
    with pytest.raises(folder_trust.TrustUnsettled, match="denied"):
        folder_trust.settle(
            str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    check()


def test_an_unplaceable_home_records_no_entry(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()

    def no_home(_env):
        raise LookupError("no home")

    monkeypatch.setattr(folder_trust.paths, "home", no_home)
    record, forms = folder_trust.settle(str(work), {}, TRUST)
    assert (record.case, forms) == (NO_ENTRY, (str(work),))
    assert "couldn't be placed (no home)" in record.line


def test_windows_saved_entries_compare_case_blind(tmp_path):
    work = tmp_path / "Work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(work).upper()]})
    check = unchanged(path)
    record, _ = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST,
        is_windows=True)
    assert record.case == USERS
    check()
