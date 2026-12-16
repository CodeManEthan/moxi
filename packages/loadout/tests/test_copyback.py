"""copy-back: a hand edit in a harness's copy of an item copied into the loadout folder,
the folder's files it writes over kept first, and nothing written when it refuses."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi_loadout import cli, copyback, displaced, install, stores, view
from moxi_loadout.manifest import ManifestError
from moxi_loadout.planner import Scope

POSIX_ONLY = pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")

#: A hand edit of the skill's SKILL.md, still a skill named review once copied back.
EDITED = "---\nname: review\ndescription: A skill.\n---\nEdited by hand.\n"
#: How a way back starts: `cp` on POSIX, or on Windows PowerShell's `Copy-Item`.
COPY, MAKE = (("Copy-Item ", "New-Item ") if os.name == "nt" else ("cp ", "mkdir "))


def run_back(line: str) -> None:
    """Run a way back as printed, in the shell it is printed for: `sh` on POSIX, and
    PowerShell on Windows (pwsh where it is there, else Windows PowerShell)."""
    if os.name != "nt":
        subprocess.run(line, shell=True, check=True)
        return
    shell = shutil.which("pwsh") or shutil.which("powershell")
    subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", line], check=True)


@pytest.fixture
def lo(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    (loadout_dir / "skills" / "review" / "notes.md").write_text("old notes\n")
    kit.agent(loadout_dir / "agents" / "helper.md", "helper")
    return loadout_dir


@pytest.fixture
def copied(lo):
    """`review` placed as a copy for every harness."""
    from moxi import config

    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    return kit.claude() / "review"


def facts(kind="skill", name="review", harness="claude", scope="user") -> dict:
    done = install.status_plan()
    for row, fact in zip(done.outcome.rows, view.row_facts(done)):
        if (row.kind, row.name, row.harness, row.scope) == (kind, name, harness, scope):
            return {**row.as_json(), **fact}
    raise AssertionError("no such row")


def tree(path: Path) -> dict:
    """Every file under `path` with its text, and each link's text, by relative path."""
    out = {}
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        if p.is_symlink():
            out[rel] = ("link", os.readlink(p))
        elif p.is_file():
            out[rel] = p.read_bytes()
    return out


def kept_files() -> list[Path]:
    root = displaced.root()
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


# -- what it copies -------------------------------------------------------------------------

def test_an_edited_copy_is_copied_into_its_source_and_what_it_writes_over_is_kept(lo, copied):
    source = lo / "skills" / "review"
    before = tree(source)
    (copied / "SKILL.md").write_text("---\nname: review\ndescription: A skill.\n---\nMine.\n")
    (copied / "notes.md").unlink()
    (copied / "refs").mkdir()
    (copied / "refs" / "more.md").write_text("new\n", newline="\n")
    assert (facts()["state"], facts()["edited"]) == ("blocked", True)

    out = copyback.copy_back("skill:review@claude")
    assert out.code == 0, out.text()
    assert tree(source) == {"SKILL.md": (copied / "SKILL.md").read_bytes(),
                            "refs/more.md": b"new\n"}
    # Each of the folder's files written over or taken out is kept first, and named.
    assert {k["target"] for k in out.kept} == {str(source / "SKILL.md"),
                                               str(source / "notes.md")}
    for k in out.kept:
        assert k["how"] == "copied" and k["id"] is None
        assert Path(k["copy"]).read_bytes() == before[Path(k["target"]).name]
        assert Path(k["copy"]).parent.name == copyback.KEPT_UNDER
        assert k["back"].startswith(COPY)
    assert any(f"kept a copy of {source / 'SKILL.md'}" in line for line in out.lines)
    # The row reads stale now: the next install places it as usual.
    assert [(r.harness, r.state) for r in out.rows] == [("claude", "stale")]
    assert facts()["edited"] is False


def test_a_file_taken_out_with_its_parent_comes_back_by_its_way_back_as_run(lo):
    from moxi import config

    source = lo / "skills" / "review"
    (source / "refs" / "deep").mkdir(parents=True)
    (source / "refs" / "a.md").write_text("a\n")
    (source / "refs" / "deep" / "b.md").write_text("b\n")
    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    copied = kit.claude() / "review"
    before = tree(source)
    shutil.rmtree(copied / "refs")
    (copied / "notes.md").write_text("new notes\n")

    out = copyback.copy_back("skill:review@claude")
    assert out.code == 0, out.text()
    assert not (source / "refs").exists()
    backs = {Path(k["target"]).relative_to(source).as_posix(): k["back"] for k in out.kept}
    assert sorted(backs) == ["notes.md", "refs/a.md", "refs/deep/b.md"]
    # Only a file whose folder went with it makes that folder first.
    assert backs["notes.md"].startswith(COPY)
    assert backs["refs/a.md"].startswith(MAKE)
    assert backs["refs/deep/b.md"].startswith(MAKE)
    # Run as printed, in the shell it is printed for, each puts its file back: the deeper
    # one first makes the folders between, and the next finds its folder there already.
    for rel in ("refs/deep/b.md", "refs/a.md", "notes.md"):
        run_back(backs[rel])
    assert tree(source) == before


def test_the_next_install_moves_the_copy_aside_and_places_it_again(lo, copied):
    (copied / "SKILL.md").write_text("---\nname: review\ndescription: A skill.\n---\nMine.\n")
    assert copyback.copy_back("skill:review@claude").code == 0
    edited = (copied / "SKILL.md").read_bytes()
    out = install.install()
    assert out.code == 0, out.text()
    assert facts()["state"] == "ok"
    assert (copied / "SKILL.md").read_bytes() == edited
    moved = [k for k in out.kept if k["how"] == "replaced"]
    assert [k["target"] for k in moved] == [str(copied)]
    assert (Path(moved[0]["copy"]) / "SKILL.md").read_bytes() == edited


def test_an_edited_copy_that_equals_its_source_reads_stale_and_install_places_it(lo, copied):
    # Edited by hand, then the folder edited to match: no copy-back ran, and the copy
    # holds what the folder holds byte for byte, so nothing of the edit can be lost.
    text = "---\nname: review\ndescription: A skill.\n---\nBoth.\n"
    (copied / "SKILL.md").write_text(text)
    (lo / "skills" / "review" / "SKILL.md").write_text(text)
    row = facts()
    assert (row["state"], row["edited"]) == ("stale", False)
    # Its reason says what was read, true whether or not a copy-back ran.
    assert row["reason"] == (f"{copied} was edited, and holds what its source holds; "
                             "install places it again")
    out = install.install()
    assert out.code == 0, out.text()
    assert facts()["state"] == "ok"
    moved = [k for k in out.kept if k["how"] == "replaced"]
    assert [k["target"] for k in moved] == [str(copied)]
    assert any(str(Path(moved[0]["copy"])) in line for line in out.lines), out.lines


def test_an_edited_copy_that_differs_from_its_source_still_reads_blocked(lo, copied):
    source = lo / "skills" / "review"
    # One file differs; and a copy whose files all match but which holds one more (the
    # whole tree is compared, not the files the source has).
    for edit in (lambda: (copied / "SKILL.md").write_text(EDITED),
                 lambda: (copied / "extra.md").write_text("only in the copy\n")):
        edit()
        row = facts()
        assert (row["state"], row["edited"]) == ("blocked", True), row
        before = tree(copied)
        out = install.install()
        assert out.code == 3, out.text()
        assert tree(copied) == before and out.kept == [] and kept_files() == []
        assert facts()["state"] == "blocked"
        (copied / "SKILL.md").write_bytes((source / "SKILL.md").read_bytes())
    assert (copied / "extra.md").exists() and facts()["state"] == "blocked"


def test_a_file_saved_over_loadouts_link_is_copied_into_its_source(lo):
    kit.manifest(lo, '[user]\nagents = ["helper"]\n')
    assert install.install().code == 0
    target = kit.claude("agents") / "helper.md"
    target.unlink()
    target.write_text("---\nname: helper\ndescription: An agent.\n---\nYou help more.\n")
    row = facts("agent", "helper")
    assert (row["state"], row["form"], row["edited"]) == ("blocked", "link", True)
    old = (lo / "agents" / "helper.md").read_bytes()

    out = copyback.copy_back("agent:helper@claude", Scope(user=True))
    assert out.code == 0, out.text()
    assert (lo / "agents" / "helper.md").read_bytes() == target.read_bytes()
    assert [Path(k["copy"]).read_bytes() for k in out.kept] == [old]
    assert facts("agent", "helper")["state"] == "stale"
    assert install.install().code == 0
    assert target.is_symlink() and facts("agent", "helper")["state"] == "ok"


def test_a_link_the_copy_and_the_source_hold_alike_is_left(lo):
    from moxi import config

    (lo / "skills" / "review" / "shared").symlink_to("../../elsewhere")
    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    copy = kit.claude() / "review"
    assert os.readlink(copy / "shared") == "../../elsewhere"
    (copy / "SKILL.md").write_text("---\nname: review\ndescription: A skill.\n---\nMine.\n")
    out = copyback.copy_back("skill:review@claude")
    assert out.code == 0, out.text()
    assert os.readlink(lo / "skills" / "review" / "shared") == "../../elsewhere"
    assert [k["target"] for k in out.kept] == [str(lo / "skills" / "review" / "SKILL.md")]


@POSIX_ONLY
def test_a_new_file_takes_the_copys_permission_bits(lo, copied):
    script = copied / "run.sh"
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    assert copyback.copy_back("skill:review@claude").code == 0
    assert (lo / "skills" / "review" / "run.sh").stat().st_mode & 0o777 == 0o755


# -- refusals: nothing written ----------------------------------------------------------------

def refused(out, *, source_dir: Path, before: dict, says: str) -> None:
    assert out.code == 3, out.text()
    assert tree(source_dir) == before
    assert out.kept == [] and kept_files() == []
    assert any(says in line and "nothing was written" in line for line in out.lines), out.lines


def test_a_row_that_isnt_an_edited_copy_is_refused(lo, copied):
    source = lo / "skills" / "review"
    before = tree(source)
    refused(copyback.copy_back("skill:review@claude"), source_dir=source, before=before,
            says="it reads ok")
    # Something that was never loadout's is in the way, not edited.
    kit.skill(lo / "skills", "fresh")
    kit.skill(kit.claude(), "fresh", "theirs\n")
    kit.manifest(lo, '[user]\nskills = ["review", "fresh"]\n')
    assert facts("skill", "fresh")["state"] == "blocked"
    refused(copyback.copy_back("skill:fresh@claude"), source_dir=lo / "skills",
            before=tree(lo / "skills"), says="it reads blocked")
    refused(copyback.copy_back("skill:absent@claude"), source_dir=lo / "skills",
            before=tree(lo / "skills"), says="loadout.toml lists no skill absent")


def test_a_link_inside_the_copy_that_the_source_lacks_is_refused(lo, copied, tmp_path):
    source = lo / "skills" / "review"
    before = tree(source)
    secret = tmp_path / "secret.txt"
    secret.write_text("not the item's\n")
    (copied / "SKILL.md").write_text(EDITED)
    (copied / "secret.txt").symlink_to(secret)
    refused(copyback.copy_back("skill:review@claude"), source_dir=source, before=before,
            says="secret.txt is a link")


@POSIX_ONLY
def test_a_copy_that_cant_be_read_is_refused(lo, copied):
    if os.geteuid() == 0:
        pytest.skip("root reads every file")
    source = lo / "skills" / "review"
    before = tree(source)
    (copied / "SKILL.md").write_text(EDITED)
    (copied / "notes.md").chmod(0)
    try:
        out = copyback.copy_back("skill:review@claude")
    finally:
        (copied / "notes.md").chmod(0o644)
    # The placer can't read it either, so the row reads bad-source, naming the file.
    refused(out, source_dir=source, before=before, says="it reads bad-source")
    assert "notes.md" in out.lines[0]


def test_a_copy_its_own_read_cant_read_is_refused(lo, copied, monkeypatch):
    # The placer read it, and it went unreadable before copy-back read it whole.
    source = lo / "skills" / "review"
    before = tree(source)
    (copied / "SKILL.md").write_text(EDITED)
    read = copyback.read_tree

    def unreadable(path, **kw):
        if Path(path) == copied:
            raise PermissionError(13, "Permission denied")
        return read(path, **kw)

    monkeypatch.setattr(copyback, "read_tree", unreadable)
    refused(copyback.copy_back("skill:review@claude"), source_dir=source, before=before,
            says=f"the copy at {copied} can't be read (Permission denied)")


@POSIX_ONLY
def test_a_keep_that_cant_be_made_stops_it_before_any_write(lo, copied):
    if os.geteuid() == 0:
        pytest.skip("root writes every folder")
    source = lo / "skills" / "review"
    before = tree(source)
    (copied / "SKILL.md").write_text(EDITED)
    root = displaced.root()
    root.mkdir(parents=True, exist_ok=True)
    root.chmod(0o500)
    try:
        out = copyback.copy_back("skill:review@claude")
    finally:
        root.chmod(0o700)
    refused(out, source_dir=source, before=before, says="couldn't be kept")


def test_a_source_outside_the_loadout_dir_is_refused(lo, tmp_path):
    from moxi import config

    elsewhere = kit.skill(tmp_path / "elsewhere", "review")
    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.manifest(lo, f'[user]\nskills = ["review"]\n[skill.review]\nsource = {toml_string(elsewhere)}\n')
    assert install.install().code == 0
    (kit.claude() / "review" / "SKILL.md").write_text(EDITED)
    before = tree(elsewhere)
    refused(copyback.copy_back("skill:review@claude"), source_dir=elsewhere, before=before,
            says="outside the loadout folder")


def test_an_id_for_every_harness_or_not_an_id_is_a_usage_error(lo):
    for text in ("skill:review@*", "review"):
        with pytest.raises(ManifestError):
            copyback.copy_back(text)


def test_it_waits_on_installs_lock(lo, copied, monkeypatch):
    (copied / "SKILL.md").write_text(EDITED)
    source = lo / "skills" / "review"
    before = tree(source)
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys, time\nfrom moxi import files\n"
         "with files.lock(sys.argv[1]):\n    print('held', flush=True)\n    time.sleep(30)",
         str(stores.install_lock())], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        monkeypatch.setattr(install, "INSTALL_WAIT", 0)
        start = time.monotonic()
        out = copyback.copy_back("skill:review@claude")
        assert time.monotonic() - start < 10
    finally:
        holder.kill()
        holder.wait()
    assert out.code == 75 and tree(source) == before


# -- same -------------------------------------------------------------------------------------

def test_same_leaves_out_the_copys_mark_and_reads_links_by_their_text(lo, copied):
    source = lo / "skills" / "review"
    assert copyback.same(copied, source)
    (copied / "extra").symlink_to("SKILL.md")
    assert not copyback.same(copied, source)
    (source / "extra").symlink_to("SKILL.md")
    assert copyback.same(copied, source)


# -- the verb ---------------------------------------------------------------------------------

def test_the_verb_prints_the_copy_and_the_way_back(lo, copied, capsys):
    (copied / "SKILL.md").write_text(EDITED)
    assert cli.main(["copy-back", "skill:review@claude", "--user"]) == 0
    printed = capsys.readouterr().out
    assert f"copied the edit in {copied} into {lo / 'skills' / 'review'}" in printed
    assert "kept a copy of " in printed
    assert "stale" in printed and "the next install places it again" in printed


def test_the_verb_says_json_with_the_kept_copies(lo, copied, capsys):
    import json

    (copied / "SKILL.md").write_text(EDITED)
    assert cli.main(["copy-back", "skill:review@claude", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["exit"] == 0 and [r["state"] for r in said["rows"]] == ["stale"]
    assert [k["how"] for k in said["kept"]] == ["copied"]


def test_the_verb_refuses_with_3_and_a_bad_id_with_2(lo, copied, capsys):
    assert cli.main(["copy-back", "skill:review@claude"]) == 3
    assert "nothing was written" in capsys.readouterr().out
    assert cli.main(["copy-back", "skill:review@*"]) == 2
    assert cli.main(["copy-back", "skill:review@claude", "--project", "nowhere"]) == 2


def test_the_help_names_where_the_sources_files_go(capsys):
    assert cli.main(["copy-back", "--help"]) == 0
    shown = capsys.readouterr().out
    assert "displaced/" in shown and "cp COPY FILE" in shown and "status reads the row stale" in shown
