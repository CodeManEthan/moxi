"""The exports a snapshot's commit runs: which rows, every way a pass runs, the switch,
and the record a refused pass leaves."""

from __future__ import annotations

import json

import moxi.paths
import pytest
from moxi.terminal import pasted_line

from moxi_notes import export, exports, settings, snapshot

from export_kit import commit_notes, origin_and_clone, row, set_row, world
from gate_kit import sh, write
from notes_kit import configure, git_env, moxi_cmd, no_projects


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)
    no_projects(monkeypatch)


def pushed(origin) -> set[str]:
    """The files at the origin's tip; none before the first push."""
    done = sh(origin, "ls-tree", "-r", "--name-only", "HEAD", check=False)
    return set(done.stdout.splitlines()) if done.returncode == 0 else set()


def records() -> dict:
    path = moxi.paths.Layout("notes").state_dir() / "doctor.json"
    return json.loads(path.read_text()) if path.exists() else {}


def nested_world(tmp_path):
    root, origin, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                           "work/api/sub/inner.md": "inner\n"})
    inner_origin, inner_clone = origin_and_clone(tmp_path, "inner")
    set_row("inner", folder="work/api/sub", clone=str(inner_clone))
    return root, origin, inner_origin


def test_a_path_belongs_to_the_deepest_row_whose_dir_holds_it(tmp_path):
    nested_world(tmp_path)
    places = settings.read()
    rows = exports.rows(places=places)

    def names(*paths):
        return [r.name for r in export.touched_rows(paths, rows, places)]

    assert names("work/api/plan.md") == ["api"]
    assert names("work/api/sub/inner.md") == ["inner"]
    assert names("work/api/plan.md", "work/api/sub/inner.md") == ["api", "inner"]
    assert names("work/web/other.md", "work/apiary/x.md", "README.md") == []


def test_a_nested_row_with_a_problem_still_keeps_its_paths_from_its_parent(tmp_path):
    nested_world(tmp_path)
    inner_clone = tmp_path / "exports" / "inner"
    (inner_clone / ".git").rename(inner_clone / "moved")
    places = settings.read()
    rows = exports.rows(places=places)
    assert {r.name: bool(r.problem) for r in rows} == {"api": False, "inner": True}

    def names(*paths):
        return [r.name for r in export.touched_rows(paths, rows, places)]

    assert names("work/api/sub/inner.md") == []
    assert names("work/api/plan.md") == ["api"]


def test_the_timer_exports_the_row_its_commit_touched_and_prints_its_line(tmp_path, capsys):
    root, origin, _ = world(tmp_path)
    write(root, "work/api/new.md", "new\n")
    assert snapshot.main([]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("repo: notes/snapshot committed ")
    assert out[1] == "exported api: 2 files, 0 left out, pushed"
    assert pushed(origin) == {"notes/plan.md", "notes/new.md", export.MARKER}


def test_a_commit_outside_every_row_exports_nothing(tmp_path, capsys):
    root, origin, _ = world(tmp_path)
    write(root, "work/web/other.md", "web\n")
    assert snapshot.main([]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert pushed(origin) == set()


def test_a_note_in_a_nested_row_exports_that_row_only(tmp_path):
    root, origin, inner_origin = nested_world(tmp_path)
    write(root, "work/api/sub/inner.md", "inner, changed\n")
    result, spec, _ = snapshot.one_pass()
    rans = snapshot.export_after(result, spec)
    assert [r.name for r in rans] == ["inner"]
    assert pushed(inner_origin) == {"notes/inner.md", export.MARKER}
    assert pushed(origin) == set()


def test_the_verb_exports_too_and_keeps_the_snapshots_exit_code(tmp_path):
    root, origin, _ = world(tmp_path)
    write(root, "work/api/new.md", "new\n")
    code, out, err = moxi_cmd("notes", "snapshot")
    assert (code, err) == (0, "")
    assert out.splitlines()[1] == "exported api: 2 files, 0 left out, pushed"


def test_a_settle_pass_exports_and_prints_nothing(tmp_path, capsys):
    root, origin, _ = world(tmp_path)
    write(root, "work/api/new.md", "new\n")
    steps = snapshot.Real().run_pass()
    with pytest.raises(StopIteration) as stop:
        next(steps)
    assert stop.value.value.status == "committed"
    assert capsys.readouterr().out == ""
    assert "notes/new.md" in pushed(origin)


def test_off_exports_nothing(tmp_path):
    root, origin, _ = world(tmp_path)
    configure(export__after_snapshot=False)
    write(root, "work/api/new.md", "new\n")
    result, spec, _ = snapshot.one_pass()
    assert result.status == "committed"
    assert snapshot.export_after(result, spec) == []
    assert pushed(origin) == set()


def test_a_pass_that_did_not_commit_exports_nothing(tmp_path):
    world(tmp_path)
    result, spec, _ = snapshot.one_pass()
    assert result.status == "clean"
    assert snapshot.export_after(result, spec) == []


def test_a_pass_cannot_export_or_land_at_a_new_notes_root(tmp_path, monkeypatch):
    from moxi_notes import land

    from notes_kit import repo

    root, origin, _ = world(tmp_path)
    write(root, "work/api/new.md", "new\n")
    result, built, _ = snapshot.one_pass()
    assert result.status == "committed"
    other = repo(tmp_path / "other", commit=True)
    configure(root=str(other))

    def followed(*args, **kw):
        pytest.fail("the old snapshot followed the new root")

    monkeypatch.setattr(export, "after_snapshot", followed)
    monkeypatch.setattr(land, "after_snapshot", followed)
    assert snapshot.export_after(result, built) == []
    assert snapshot.land_after(built) == []
    assert pushed(origin) == set()


def test_an_export_that_raises_leaves_the_snapshots_result(tmp_path, monkeypatch, capsys):
    root, _, _ = world(tmp_path)

    def broken(paths, *, places):
        raise RuntimeError("broken")

    monkeypatch.setattr(export, "after_snapshot", broken)
    write(root, "work/api/new.md", "new\n")
    assert snapshot.main([]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_a_refused_pass_leaves_a_record_a_later_pass_clears(tmp_path):
    root, origin, clone = world(tmp_path)
    assert export.run(row("api")).state == "done"
    sh(clone, "checkout", "-q", "-b", "side")
    write(root, "work/api/new.md", "new\n")
    result, spec, _ = snapshot.one_pass()
    [ran] = snapshot.export_after(result, spec)
    assert ran.state == "refused" and not ran.committer_ran
    record = records()[export.RECORD_PREFIX + "api"]
    assert "after a snapshot ended refused" in record["text"]
    assert record["problem"] == ("Notes refused to export a notes folder after a "
                                 "snapshot, so its copy is behind")
    assert record["fix_words"] == "Run the export by hand, which says what stops it"
    assert record["fix_command"] == ["moxi", "notes", "export", "api"]
    assert record["fix"] == ("Run the export by hand, which says what stops it. Run: "
                             + pasted_line(["moxi", "notes", "export", "api"]))
    sh(clone, "checkout", "-q", "main")
    assert export.run(row("api")).state == "done"
    assert export.RECORD_PREFIX + "api" not in records()


def test_a_failed_pass_leaves_a_record_that_says_it_failed(tmp_path, monkeypatch):
    world(tmp_path)
    monkeypatch.setattr(export, "touched_rows", lambda paths, rows, places: rows)
    monkeypatch.setattr(export, "run", lambda found, **kw: export.Ran(
        name=found.name, state="failed", reason="origin can't be reached"))
    [ran] = export.after_snapshot(["work/api/a.md"])
    assert ran.state == "failed"
    record = records()[export.RECORD_PREFIX + "api"]
    assert record["text"] == ("the export of api after a snapshot ended failed: origin "
                              "can't be reached")
    assert record["problem"] == ("The export of a notes folder after a snapshot failed, "
                                 "so its copy is behind")
    assert record["fix_words"] == "Run the export by hand, which says what stops it"
    assert record["fix_command"] == ["moxi", "notes", "export", "api"]


def test_a_hand_commit_in_the_dir_is_exported_by_the_next_snapshot_that_touches_it(
        tmp_path):
    root, origin, _ = world(tmp_path)
    write(root, "work/api/a.md", "a\n")
    commit_notes(root)
    write(root, "work/api/b.md", "b\n")
    result, spec, _ = snapshot.one_pass()
    snapshot.export_after(result, spec)
    assert {"notes/a.md", "notes/b.md"} <= pushed(origin)
