"""What `real_codex_check.py` does with its throwaway folder, with no real Codex."""

from __future__ import annotations

import json
import shutil
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import real_codex_check
from fake_codex import install
from moxi import proc as moxi_proc


@pytest.fixture
def checked(tmp_path, monkeypatch):
    """`main` with the given flags and a run that leaves what Codex leaves: a clone whose
    object file is read-only, at a path longer than Windows takes as it is. Returns the
    exit code and the throwaway folder."""
    made = []

    def run(argv, **_given):
        scratch_dir = Path(argv[argv.index("--inner") + 1])
        made.append(scratch_dir)
        objects = real_codex_check.long_form(scratch_dir / "codex-home").joinpath(
            *["plugins" * 8] * 5, ".git", "objects")
        objects.mkdir(parents=True)
        (objects / "pack").write_bytes(b"x")
        (objects / "pack").chmod(stat.S_IREAD)
        (scratch_dir / "result.json").write_text(json.dumps({"ok": True}))
        return SimpleNamespace(ended="exit", code=0, output="")

    monkeypatch.setattr(moxi_proc, "run", run)
    codex = install(tmp_path / "bin")

    def check(*flags):
        code = real_codex_check.main(["window", "--codex", str(codex), *flags])
        return code, made[0]

    return check


def test_the_scratch_dir_goes_with_a_read_only_clone_in_it(checked, capsys):
    code, scratch_dir = checked()
    assert code == 0 and not scratch_dir.exists()
    assert capsys.readouterr().err == ""


def test_keep_leaves_the_scratch_dir(checked):
    code, scratch_dir = checked("--keep")
    assert code == 0 and scratch_dir.is_dir()
    if sys.platform == "win32":
        # What the removal has to get past: neither is removed as it is.
        with pytest.raises(OSError):
            shutil.rmtree(scratch_dir)
        with pytest.raises(PermissionError):
            shutil.rmtree(real_codex_check.long_form(scratch_dir))
    assert real_codex_check.remove_dir(scratch_dir, 0.0) is None
    assert not scratch_dir.exists()


def test_a_scratch_dir_that_stays_is_named(checked, capsys, monkeypatch):
    def refuse(path, *_args, **_given):
        raise PermissionError(13, "in use", str(path))

    monkeypatch.setattr(real_codex_check, "GONE_S", 0.0)
    monkeypatch.setattr(real_codex_check.shutil, "rmtree", refuse)
    _, scratch_dir = checked()
    err = capsys.readouterr().err
    assert str(scratch_dir) in err and "in use" in err
