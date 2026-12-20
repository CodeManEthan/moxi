"""Keyed handoff reads and explicit, non-destructive legacy migration."""

from __future__ import annotations

from datetime import UTC, datetime

from connector_kit import API, make_root
from notes_kit import moxi_cmd

from moxi_notes import frontmatter
from moxi_notes.connector import build, chathandoffs, lasthandoff


def _legacy(root, name="2026-11-30-1200Z-plans.md"):
    body = "\n# Plans\n\n## Open\n- finish it\n"
    text = ("---\ndescription: Plans\nfiled_at: 2026-11-30T12:00:00Z\n"
            f"digest: {chathandoffs.digest(body)}\n---\n{body}")
    path = root / "chat-handoffs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path, body, text


def test_migration_previews_then_copies_without_changing_the_legacy_source(tmp_path):
    root = make_root(tmp_path)
    source, body, original = _legacy(root)
    rel = f"chat-handoffs/{source.name}"
    code, out, err = moxi_cmd("notes", "handoffs", "migrate", "--identifier", "alpha",
                              rel)
    assert code == 0 and err == "" and "plan  " in out and "pass --apply" in out
    destination = root / "chat-handoffs" / "by-identifier" / "id-alpha" / source.name
    assert not destination.exists()

    code, out, err = moxi_cmd("notes", "handoffs", "migrate", "--identifier", "alpha",
                              rel, "--apply")
    assert code == 0 and err == "" and "migrated  " in out
    assert source.read_text(encoding="utf-8") == original
    migrated = destination.read_text(encoding="utf-8")
    header = frontmatter.parse(migrated)
    assert header.fields["identifier"] == "alpha"
    assert "".join(migrated.splitlines(keepends=True)[header.end:]) == body

    code, out, _ = moxi_cmd("notes", "handoffs", "migrate", "--identifier", "alpha",
                            rel, "--apply")
    assert code == 0 and "already-migrated" in out
    assert len(list(destination.parent.glob("*.md"))) == 1


def test_reads_are_strictly_keyed_and_ignore_legacy_and_mismatched_headers(tmp_path):
    root = make_root(tmp_path)
    _legacy(root)
    handoffs_dir = root / "chat-handoffs" / "by-identifier" / "id-beta"
    source, _, text = _legacy(root, "2026-11-30-1201Z-beta.md")
    handoffs_dir.mkdir(parents=True)
    keyed = handoffs_dir / source.name
    keyed.write_text(text.replace("description: Plans\n",
                                  "identifier: alpha\ndescription: Plans\n"), encoding="utf-8")
    source.unlink()
    notes, _ = build(API)
    now = datetime(2026, 11, 30, 12, 2, tzinfo=UTC)
    assert lasthandoff.read(API.Reading, notes.check_redaction, "alpha", api=API,
                            now=now) is None
    assert lasthandoff.read(API.Reading, notes.check_redaction, "beta", api=API,
                            now=now) is None


def test_migration_rejects_an_invalid_identifier_and_nonlegacy_path(tmp_path):
    root = make_root(tmp_path)
    source, _, _ = _legacy(root)
    code, _, err = moxi_cmd("notes", "handoffs", "migrate", "--identifier", "Bad",
                            f"chat-handoffs/{source.name}")
    assert code == 2 and "identifier is invalid" in err
    outside = root / "other.md"
    outside.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    code, _, err = moxi_cmd("notes", "handoffs", "migrate", "--identifier", "alpha",
                            "other.md")
    assert code == 2 and "directly under chat-handoffs" in err


def test_migration_uses_a_collision_safe_name_and_all_is_explicit(tmp_path):
    root = make_root(tmp_path)
    source, _, _ = _legacy(root)
    destination = root / "chat-handoffs" / "by-identifier" / "id-alpha" / source.name
    destination.parent.mkdir(parents=True)
    other_body = "\n# Other\n"
    destination.write_text(
        "---\nidentifier: alpha\nfiled_at: 2026-11-30T12:00:00Z\n"
        f"digest: {chathandoffs.digest(other_body)}\n---\n{other_body}", encoding="utf-8")
    code, out, err = moxi_cmd("notes", "handoffs", "migrate", "--identifier", "alpha",
                              "--all", "--apply")
    assert code == 0 and err == "" and "migrated" in out
    names = sorted(path.name for path in destination.parent.glob("*.md"))
    assert names == sorted([source.name, source.stem + "-2.md"])
    assert source.exists()
