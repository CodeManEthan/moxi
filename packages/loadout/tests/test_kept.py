from __future__ import annotations

from pathlib import Path

from moxi_loadout import kept, stores


def entry(tmp_path: Path, name: str = "copy") -> dict:
    copy = tmp_path / name
    copy.write_text("kept\n")
    return {"target": str(tmp_path / "target"), "copy": str(copy), "how": "copied",
            "id": None, "back": f"cp {copy} {tmp_path / 'target'}"}


def test_add_keeps_one_record_per_copy_and_read_leaves_gone_copies_out(tmp_path):
    first = entry(tmp_path)
    kept.add([first, {**first, "how": "replaced"}])
    assert kept.read() == [{**first, "how": "replaced"}]
    Path(first["copy"]).unlink()
    assert kept.read() == []
    assert stores.kept_path().exists()


def test_dismiss_forgets_only_the_record(tmp_path):
    first = entry(tmp_path)
    kept.add([first])
    assert kept.dismiss(first["copy"]) is True
    assert kept.dismiss(first["copy"]) is False
    assert kept.read() == [] and Path(first["copy"]).exists()


def test_a_broken_record_reads_empty(tmp_path):
    stores.kept_path().parent.mkdir(parents=True)
    stores.kept_path().write_text("not json\n")
    assert kept.read() == []
