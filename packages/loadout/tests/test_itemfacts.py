from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import loadout_kit as kit
import pytest
from moxi.git import FAILED, OK, Answer

from moxi_loadout import install, itemfacts, pagejob
from moxi_loadout import view as view_mod
from moxi_loadout.ignores import GitError


class Git:
    def __init__(self, status: bytes, log: bytes):
        self.status = status
        self.log = log
        self.calls: list[list[str]] = []

    def run(self, root, *args):
        self.calls.append([str(root), *args])
        return Answer((), OK, 0, self.status if "status" in args else self.log, b"", 1.0)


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
    assert [call[2] for call in git.calls] == ["status", "log"]
    first_key, second_key = itemfacts._source_key(first), itemfacts._source_key(second)
    assert set(facts) == {first_key, second_key}
    assert facts[first_key].uncommitted is True
    assert [commit["subject"] for commit in facts[first_key].commits] == ["Both", "First"]
    assert facts[second_key].changed_at == "2026-11-30T12:00:00+00:00"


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


def _tree(root: Path, *names: str) -> list[Path]:
    (root / ".git").mkdir(parents=True)
    out = []
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        out.append(path)
    return out


class FailingGit(Git):
    """Fails each call in the work tree `bad` with `exc`, or with exit code 128 when `exc`
    is None; answers the rest as `Git` does."""

    def __init__(self, bad: Path, exc: Exception | None, status: bytes, log: bytes):
        super().__init__(status, log)
        self.bad = str(bad)
        self.exc = exc

    def run(self, root, *args):
        if self.bad == str(root):
            self.calls.append([str(root), *args])
            if self.exc is not None:
                raise self.exc
            return Answer((), FAILED, 128, b"", b"", 1.0)
        return super().run(root, *args)


@pytest.mark.parametrize("exc", [GitError("git took longer than 2 s", timed_out=True),
                                 GitError("git can't run"), None])
def test_a_work_tree_whose_git_read_fails_gives_none_of_its_items_facts(tmp_path, exc):
    [good] = _tree(tmp_path / "good", "a.md")
    bad = _tree(tmp_path / "bad", "b.md", "c.md")
    git = FailingGit(tmp_path / "bad", exc, b" M a.md\0",
                     b"\x1e2026-11-30T12:00:00+00:00\x1fGood\0a.md\0")
    facts = itemfacts.git_facts([good, *bad], git)
    assert set(facts) == {itemfacts._source_key(good)}
    assert facts[itemfacts._source_key(good)].uncommitted is True


def _want(scope, kind, name, harness, *, source=None, generated=None, notes=()):
    return SimpleNamespace(scope=scope, kind=kind, name=name, harness=harness, source=source,
                           description=None, generated=generated, notes=notes)


def test_a_hook_has_no_source_so_no_git_facts_from_the_manifest(tmp_path):
    manifest, skill = _tree(tmp_path, "loadout.toml", "skills/s/SKILL.md")
    done = SimpleNamespace(
        plan=SimpleNamespace(wants=[_want("user", "skill", "s", "claude", source=skill.parent)],
                             manifest=SimpleNamespace(path=manifest)),
        outcome=SimpleNamespace(strays=[]))
    git = Git(b" M loadout.toml\0",
              b"\x1e2026-11-30T12:00:00+00:00\x1fManifest\0loadout.toml\0")
    listed = [{"scope": "user", "kind": kind, "name": name}
              for kind, name in (("skill", "s"), ("hook", "guard"), ("permissions", "reads"),
                                 ("mcp", "server"))]
    entries = {entry["kind"]: entry for entry in itemfacts.summaries(done, listed, git)["items"]}
    for kind in ("hook", "permissions", "mcp"):
        assert itemfacts._source_of(done, "user", kind, "x") is None
        assert (entries[kind]["uncommitted"], entries[kind]["changed_at"]) == (False, None)
    assert itemfacts._files(itemfacts._source_of(done, "user", "hook", "guard"), "hook") == ([], 0)
    assert all("loadout.toml" not in call for call in git.calls)


@pytest.mark.parametrize("turn", [1, -1])
def test_a_form_speaks_for_every_row_of_its_item(monkeypatch, turn):
    def form(*rows):
        rows = [{"scope": "user", "kind": "permissions", "name": "git", "harness": "opencode",
                 "form": "entry", "state": state, "reason": reason, "target": "/t/opencode.json"}
                for state, reason in rows][::turn]
        rows.append({**rows[0], "name": "*", "harness": "codex", "state": "ok", "reason": ""})
        done = SimpleNamespace(plan=SimpleNamespace(harnesses=["codex", "opencode"], wants=[]),
                               outcome=SimpleNamespace(as_json=lambda: {"rows": rows}))
        monkeypatch.setattr(view_mod, "row_facts", lambda done: [
            {"covers": ["git", "net"] if row["name"] == "*" else None} for row in rows])
        codex, opencode = itemfacts._forms(done, "user", "permissions", "git", None)
        assert (codex["form"], codex["state"]) == ("entry", "ok")   # the rules file holds it
        return opencode["state"], opencode["reason"]

    assert form(("ok", ""), ("partly", "a deny doesn't hold")) == ("partly", "a deny doesn't hold")
    assert form(("partly", "a deny doesn't hold"), ("blocked", "in the way")) == (
        "blocked", "in the way. a deny doesn't hold")
    assert form(("ok", ""), ("off", "none there")) == ("ok", "none there")


def test_conversion_losses_are_served_per_harness(monkeypatch, tmp_path):
    source = tmp_path / "rev.md"
    # Bytes, so the file holds LF endings on every system: the form serves the file's
    # text as it is on disk, and write_text would write CRLF on Windows.
    source.write_bytes(b"---\nname: rev\n---\nReview.\n")
    rows = [{"scope": "user", "kind": "agent", "name": "rev", "harness": harness,
             "form": form, "state": "ok", "reason": "", "target": f"/t/{harness}"}
            for harness, form in (("claude", "link"), ("codex", "generated"))]
    done = SimpleNamespace(
        plan=SimpleNamespace(harnesses=["claude", "codex", "opencode"], wants=[
            _want("user", "agent", "rev", "claude", source=source,
                  notes=("codex agent rev: dropped model",)),
            _want("user", "agent", "rev", "codex", source=source, generated=(
                "/g/rev.toml", b"name = 'rev'\n", None), notes=(
                "codex agent rev: dropped model", "codex agent rev: dropped color",
                "codex agent other: dropped model")),
        ]),
        outcome=SimpleNamespace(as_json=lambda: {"rows": rows}))
    monkeypatch.setattr(view_mod, "row_facts", lambda done: [{} for _ in rows])
    monkeypatch.setattr(itemfacts, "codex_agents_off", lambda: False)
    forms = {form["harness"]: form for form in itemfacts._forms(done, "user", "agent", "rev", source)}
    assert forms["claude"]["losses"] == []
    assert forms["codex"]["losses"] == ["dropped model", "dropped color"]
    assert forms["codex"]["text"] == "name = 'rev'\n"
    assert forms["claude"]["text"].endswith("Review.\n")
    assert (forms["opencode"]["state"], forms["opencode"]["text"]) == ("not-given", None)


@pytest.mark.parametrize(("present", "recipient", "state"), [
    (False, "grok", "missing"),
    (True, "claude", "not-given"),
])
def test_a_grok_lane_shows_a_named_placement_or_a_present_home(loadout_dir, present,
                                                              recipient, state):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.manifest(loadout_dir, '[user]\nskills = ["review"]\n'
                              f'[skill.review]\nharnesses = ["{recipient}"]\n')
    if present:
        kit.use_grok()

    done = install.status_plan()
    assert ("grok" not in done.plan.absent) == present
    detail = itemfacts.detail(done, "user", "skill", "review", Git(b"", b""))
    assert detail is not None
    [lane] = [form for form in detail["forms"] if form["harness"] == "grok"]
    assert lane["state"] == state


def test_the_global_pane_gives_each_harness_its_parts_composed(monkeypatch, tmp_path):
    shared, codex_only = _tree(tmp_path, "global.md", "codex.md")
    preview = {"files": [{"harness": "claude", "parts": [str(shared)]},
                         {"harness": "codex", "parts": [str(shared), str(codex_only)]}]}
    monkeypatch.setattr(install, "global_preview_of", lambda plan, run: preview)
    git = Git(b"", b"\x1e2026-11-30T12:00:00+00:00\x1fBoth\0global.md\0codex.md\0"
                   b"\x1e2026-11-29T12:00:00+00:00\x1fShared\0global.md\0")
    found = itemfacts._global_detail(SimpleNamespace(plan=None, run=None), git)
    assert [(part["harness"], part["text"]) for part in found["parts"]] == [
        ("claude", "global.md"), ("codex", "global.md\n\ncodex.md")]
    assert [Path(file["path"]).name for file in found["files"]] == ["global.md", "codex.md"]
    assert [commit["subject"] for commit in found["commits"]] == ["Both", "Shared"]
    assert [call[2] for call in git.calls] == ["status", "log"]


def test_the_global_pane_orders_commits_by_instant_across_zones(monkeypatch, tmp_path):
    shared, codex_only = _tree(tmp_path, "global.md", "codex.md")
    preview = {"files": [{"harness": "codex", "parts": [str(shared), str(codex_only)]}]}
    monkeypatch.setattr(install, "global_preview_of", lambda plan, run: preview)
    git = Git(b"", b"\x1e2026-12-08T21:40:56Z\x1fUTC\0global.md\0"
                   b"\x1e2026-12-08T15:41:00-06:00\x1fChicago\0codex.md\0")
    found = itemfacts._global_detail(SimpleNamespace(plan=None, run=None), git)
    assert [commit["subject"] for commit in found["commits"]] == ["Chicago", "UTC"]


def test_a_page_job_records_each_copy_its_run_kept(monkeypatch, tmp_path):
    from moxi_loadout import kept

    copy = tmp_path / "copy"
    copy.write_text("kept\n")
    entry = {"target": str(tmp_path / "target"), "copy": str(copy), "how": "replaced",
             "id": "skill:s@codex", "back": "mv a b"}
    monkeypatch.setattr(pagejob, "prune", lambda: None)
    monkeypatch.setattr(pagejob, "_run", lambda argv: (0, {"kept": [entry]}, []))
    assert pagejob._steps(["install"]) == (0, {"kept": [entry]}, [])
    assert kept.read() == [entry]

    def refused(entries):
        raise OSError("read-only")

    monkeypatch.setattr(kept, "add", refused)
    code, _, lines = pagejob._steps(["install"])
    assert code == 0
    assert lines == ["loadout: the page couldn't remember what the job kept (OSError)"]
