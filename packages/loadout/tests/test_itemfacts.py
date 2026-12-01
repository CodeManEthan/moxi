from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from moxi_loadout import itemfacts


class Git:
    def __init__(self, status: bytes, log: bytes):
        self.status = status
        self.log = log
        self.calls: list[list[str]] = []

    def run(self, argv, stdin):
        self.calls.append(argv)
        return SimpleNamespace(returncode=0, stdout=self.status if "status" in argv else self.log)


def test_git_reads_status_and_history_once_per_work_tree(tmp_path):
    (tmp_path / ".git").mkdir()
    first = tmp_path / "a.md"
    second = tmp_path / "skills" / "b" / "SKILL.md"
    second.parent.mkdir(parents=True)
    first.write_text("a\n")
    second.write_text("b\n")
    log = (b"\x1e2026-11-30T12:00:00+00:00\x1fBoth\0a.md\0skills/b/SKILL.md\0"
           b"\x1e2026-11-29T12:00:00+00:00\x1fFirst\0a.md\0")
    git = Git(b" M a.md\0?? skills/b/SKILL.md\0", log)
    facts = itemfacts.git_facts([first, second], git)
    assert [call[4] for call in git.calls] == ["status", "log"]
    assert facts[str(first)].uncommitted is True
    assert [commit["subject"] for commit in facts[str(first)].commits] == ["Both", "First"]
    assert facts[str(second)].changed_at == "2026-11-30T12:00:00+00:00"


def test_documents_and_file_lists_are_bounded(tmp_path, monkeypatch):
    document = tmp_path / "large.md"
    document.write_bytes("ééé".encode())
    assert itemfacts._text(document, 3) == ("é�", True)

    skill = tmp_path / "skill"
    skill.mkdir()
    for name in ("c", "a", "b"):
        (skill / name).write_text(name)
    monkeypatch.setattr(itemfacts, "FILES_MAX", 2)
    files, more = itemfacts._files(skill, "skill")
    assert [Path(file["path"]).name for file in files] == ["a", "b"]
    assert more == 1
