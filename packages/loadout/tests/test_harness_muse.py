"""Muse's own files and the copies it reads from other harnesses."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi import config, paths, place

from moxi_loadout import (
    borrowed,
    doctor,
    entries,
    globalfile,
    harness,
    hook_files,
    install,
    ledger,
    muse_calls,
    shell_rules,
    stores,
    takes,
    teardown,
    writes,
)
from moxi_loadout.planner import Resolution, Scope
from test_muse_runner import guard, muse_call


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    return loadout_dir


def _settings(data):
    path = harness.home("muse") / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, **data}), encoding="utf-8")
    return path


def _rows(outcome):
    return {(r.kind, r.name): r for r in outcome.rows if r.harness == "muse"}


@pytest.fixture
def project_skills(loadout, tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    _settings({})

    def select(*names, disabled=""):
        kit.manifest(loadout, f'[project.{toml_string(root)}]\nskills = ["review"]\n'
                              f'disabled = [{disabled}]\n'
                              f'[skill.review]\nharnesses = {json.dumps(names)}\n')

    return root, select


def _project_rows(outcome, kind="skill", name="review"):
    return {r.harness: r for r in outcome.rows if (r.kind, r.name) == (kind, name)
            and r.state != "stale"}


@pytest.mark.parametrize("harnesses, relative", [
    (("claude", "muse"), ".claude"),
    (("claude", "codex", "muse"), ".codex"),
    (("muse",), ".agents"),
])
def test_muse_uses_one_project_skill_location(project_skills, harnesses, relative):
    root, select = project_skills
    select(*harnesses)
    target = root / relative / "skills" / "review"
    for outcome in (install.install(), install.status()):
        assert outcome.code == 0, outcome.text()
        row = _project_rows(outcome)["muse"]
        assert row.state == "ok" and row.target == str(target)
    assert (target / "SKILL.md").is_file()
    assert (root / ".agents" / "skills" / "review").exists() == (relative == ".agents")
    if relative == ".agents":
        assert (target / place.MARK).is_file()


@pytest.mark.parametrize("others", [(), ("claude",)])
def test_muse_reads_codexs_configured_shared_project_dir(project_skills, others):
    root, select = project_skills
    shared = root / ".agents" / "skills" / "review"
    codex = root / ".codex" / "skills" / "review"
    config.set_value("moxi", "skills.form", "link", by="test")
    config.set_value("loadout", "project_folders", {"codex": {"skills": ".agents/skills"}},
                     by="test")
    for include_muse in (False, True, False):
        select("codex", *others, *(("muse",) if include_muse else ()))
        installed = install.install()
        assert installed.code == 0, installed.text()
        for outcome in (installed, install.status()):
            rows = _project_rows(outcome)
            assert rows["codex"].state == "ok", rows["codex"].reason
            assert rows["codex"].target == str(shared)
            if include_muse:
                assert rows["muse"].state == "ok" and rows["muse"].target == str(shared)
                assert rows["muse"].reason == f"muse reads this project skill at {shared}"
        assert (shared / "SKILL.md").is_file()
        assert not (shared / place.MARK).exists()
        assert not codex.exists()
        assert ledger.read()["placed"][place.target_key(shared)]["harness"] == "codex"
        if others:
            assert (root / ".claude" / "skills" / "review" / "SKILL.md").is_file()

    config.unset("loadout", "project_folders", by="test")
    assert install.install().code == 0
    assert (shared / "SKILL.md").is_file() and (codex / "SKILL.md").is_file()
    assert install.install().code == 0
    assert not shared.exists() and (codex / "SKILL.md").is_file()


def test_muse_and_codex_read_a_shared_project_dir_named_for_another_tool(project_skills):
    root, select = project_skills
    config.set_value("loadout", "project_folders", {"claude": {"skills": ".agents/skills"}},
                     by="test")
    select("claude", "codex", "muse")
    shared = root / ".agents" / "skills" / "review"
    installed = install.install()
    assert installed.code == 0, installed.text()
    for outcome in (installed, install.status()):
        rows = _project_rows(outcome)
        for harness_name in ("claude", "codex", "muse"):
            assert rows[harness_name].state == "ok" and rows[harness_name].target == str(shared)
    assert set(ledger.read()["placed"]) == {place.target_key(shared)}


@pytest.mark.skipif(os.name != "nt", reason="Windows directory junctions")
def test_shared_project_skill_junction_is_kept_when_loadout_loses_its_record(
        project_skills, loadout):
    root, select = project_skills
    select("codex", "muse")
    config.set_value("moxi", "skills.form", "link", by="test")
    config.set_value("loadout", "project_folders", {"codex": {"skills": ".agents/skills"}},
                     by="test")
    shared = root / ".agents" / "skills" / "review"
    key = place.target_key(shared)
    installed = install.install()
    assert installed.code == 0, installed.text()
    assert shared.is_junction()
    before = shared.lstat()
    data = ledger.read()
    del data["placed"][key]
    ledger.write(data)

    for result in (install.status, install.install, install.status):
        outcome = result()
        assert outcome.code == 0, outcome.text()
        rows = _project_rows(outcome)
        assert rows["codex"].target == str(shared)
        assert rows["muse"].target == str(shared)
        assert rows["muse"].reason == f"muse reads this project skill at {shared}"
    assert shared.is_junction() and shared.resolve() == loadout / "skills" / "review"
    assert shared.lstat().st_mtime_ns == before.st_mtime_ns
    assert key in ledger.read()["placed"]
    assert not (root / ".codex" / "skills").exists()


@pytest.mark.parametrize("toward_shared", [True, False])
@pytest.mark.parametrize("obstacle", ["clear", "occupant", "cutoff", "scope", "lost-record",
                                      "update"])
def test_project_skill_moves_wait_for_a_copy_found_standing(
        project_skills, loadout, monkeypatch, toward_shared, obstacle):
    if obstacle == "update":
        config.set_value("moxi", "skills.form", "copy", by="test")
    root, select = project_skills
    shared = root / ".agents" / "skills" / "review"
    codex = root / ".codex" / "skills" / "review"
    old, new = (codex, shared) if toward_shared else (shared, codex)
    before, after = (("codex", "muse"), ("muse",)) if toward_shared else (
        ("muse",), ("codex", "muse"))
    select(*before)
    assert install.install().code == 0
    assert (old / "SKILL.md").is_file() and not new.exists()
    select(*after)
    scoped = Scope(projects=(str(root),), item=("skill", "review"))
    if obstacle == "occupant":
        new.parent.mkdir(parents=True, exist_ok=True)
        new.write_text("My file", encoding="utf-8")
        refused = install.install(scoped)
        assert refused.code != 0 and new.read_text(encoding="utf-8") == "My file"
        assert (old / "SKILL.md").is_file()
        new.unlink()
    if obstacle == "cutoff":
        def cutoff(*args, **kwargs):
            raise KeyboardInterrupt

        with monkeypatch.context() as patch:
            patch.setattr(place, "_place", cutoff)
            with pytest.raises(KeyboardInterrupt):
                install.install(scoped)
        assert (old / "SKILL.md").is_file() and not new.exists()
    if obstacle == "scope":
        assert install.install(Scope(user=True)).code == 0
        assert (old / "SKILL.md").is_file() and not new.exists()
    if obstacle == "lost-record":
        data = ledger.read()
        del data["placed"][place.target_key(old)]
        ledger.write(data)
    first = install.install(scoped)
    assert first.code == 0, first.text()
    assert (old / "SKILL.md").is_file() and (new / "SKILL.md").is_file()
    assert _project_rows(first)["muse"].target == str(shared)
    if obstacle == "update":
        kit.skill(loadout / "skills", "review", "Updated instructions.\n")
        assert install.install(scoped).code == 0
        assert (old / "SKILL.md").is_file()
    second = install.install(scoped)
    assert second.code == 0, second.text()
    assert not old.exists() and (new / "SKILL.md").is_file()
    assert _project_rows(second)["muse"].target == str(new)
    assert not any(line.startswith(("placed ", "updated ", "removed "))
                   for line in install.install(scoped).lines)


def test_antigravity_keeps_one_shared_copy_for_all_three_project_skill_rows(
        project_skills, monkeypatch):
    root, select = project_skills
    monkeypatch.setitem(takes.ROWS, "antigravity", replace(takes.ROWS["muse"],
                        name="antigravity", presence_dirs=(), global_form=None))
    config.set_value("loadout", "project_folders", {
        "antigravity": {"skills": ".agents/skills"},
    }, by="test")
    select("codex", "muse", "antigravity", "pi")
    target = root / ".agents" / "skills" / "review"
    out = install.install()
    assert out.code == 0, out.text()
    rows = _project_rows(out)
    for name in ("antigravity", "codex", "muse"):
        assert rows[name].state == "ok" and rows[name].target == str(target)
    assert (target / place.MARK).is_file()
    assert (root / ".pi" / "skills" / "review" / "SKILL.md").is_file()
    assert not (root / ".codex" / "skills" / "review").exists()
    assert set(ledger.read()["placed"]) == {
        place.target_key(target), place.target_key(root / ".pi" / "skills" / "review")}


def test_codex_reads_the_shared_skill_an_absent_muse_carries(loadout, project_skills):
    root, _ = project_skills
    section = f'[project.{toml_string(root)}]\nskills = ["review"]\n'
    kit.manifest(loadout, section + 'disabled = ["skill:review@claude", "skill:review@codex"]\n')
    assert install.install().code == 0
    shared = root / ".agents" / "skills" / "review"
    assert (shared / place.MARK).is_file()
    _settings({}).unlink()
    kit.manifest(loadout, section)
    result = install.install()
    assert result.code == 0, result.text()
    rows = _project_rows(result)
    assert "muse" not in rows and rows["codex"].target == str(shared)
    assert not (root / ".codex" / "skills" / "review").exists()
    assert ledger.read()["placed"][place.target_key(shared)]["harness"] == "muse"


def test_a_scope_for_one_project_section_keeps_the_other_sections_skill(loadout, tmp_path):
    root = tmp_path / "app"
    root.mkdir()

    def resolve(_key):
        return Resolution(str(root))

    only_muse = ('[project.app-muse]\nskills = ["review"]\n'
                 'disabled = ["skill:review@codex"]\n')
    only_codex = ('[project.app-codex]\nskills = ["review"]\n'
                  'disabled = ["skill:review@muse"]\n')
    both = '[skill.review]\nharnesses = ["codex", "muse"]\n'
    kit.manifest(loadout, only_muse + both)
    assert install.install(resolver=resolve).code == 0
    shared = root / ".agents" / "skills" / "review" / "SKILL.md"
    codex = root / ".codex" / "skills" / "review" / "SKILL.md"
    kit.manifest(loadout, only_muse + only_codex + both)
    assert install.install(Scope(projects=("app-codex",)), resolver=resolve).code == 0
    assert shared.is_file() and codex.is_file()
    assert install.install(Scope(projects=("app-muse",)), resolver=resolve).code == 0
    assert not shared.exists() and codex.is_file()
    record = ledger.read()["placed"][place.target_key(codex.parent)]
    assert (record["section"], record["harness"]) == ("app-codex", "codex")


@pytest.mark.parametrize("reader", ["muse", "antigravity"])
@pytest.mark.parametrize("act", ["disable", "remove", "uninstall"])
def test_the_last_want_releases_a_managed_shared_skill(project_skills, act, reader):
    root, select = project_skills
    select(reader)
    assert install.install().code == 0
    shared = root / ".agents" / "skills" / "review" / "SKILL.md"
    assert shared.is_file() and (shared.parent / place.MARK).is_file()
    if act == "uninstall":
        assert teardown.teardown(say=lambda _: None) == 0
    else:
        if act == "disable":
            writes.disable(f"skill:review@{reader}", project=str(root))
        else:
            writes.remove("skill", "review", project=str(root))
        assert install.install(Scope(projects=(str(root),), item=("skill", "review"))).code == 0
    assert not shared.exists()


def _use_antigravity():
    from moxi.harnesses import own_dir

    path = own_dir("antigravity") / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"modelProvider": "gemini"}', encoding="utf-8")


def test_antigravity_moves_codex_onto_the_shared_skill_in_two_runs_both_ways(project_skills):
    root, select = project_skills
    _use_antigravity()
    shared = root / ".agents" / "skills" / "review" / "SKILL.md"
    codex = root / ".codex" / "skills" / "review" / "SKILL.md"
    select("codex")
    assert install.install().code == 0 and codex.is_file() and not shared.exists()
    select("codex", "antigravity")
    first = install.install()
    assert first.code == 0, first.text()
    assert shared.is_file() and codex.is_file()   # the new copy first, the old one later
    assert install.install().code == 0
    assert shared.is_file() and not codex.exists()
    rows = _project_rows(install.status())
    assert rows["codex"].target == rows["antigravity"].target == str(shared.parent)
    select("codex")
    assert install.install().code == 0
    assert shared.is_file() and codex.is_file()
    assert install.install().code == 0
    assert codex.is_file() and not shared.exists()


def test_a_persons_shared_skill_in_the_way_costs_codex_nothing(project_skills):
    root, select = project_skills
    _use_antigravity()
    codex = root / ".codex" / "skills" / "review" / "SKILL.md"
    select("codex")
    assert install.install().code == 0
    theirs = root / ".agents" / "skills" / "review" / "SKILL.md"
    theirs.parent.mkdir(parents=True)
    theirs.write_text("---\nname: review\ndescription: Theirs.\n---\nx\n", encoding="utf-8")
    select("codex", "antigravity")
    for _ in range(2):
        out = install.install()
        assert codex.is_file()
        assert theirs.read_text(encoding="utf-8").endswith("x\n")
    assert _project_rows(out)["antigravity"].state not in ("ok", "partly")


def test_an_agent_for_muse_and_antigravity_is_antigravitys_and_muse_reads_off(loadout, tmp_path):
    from moxi_loadout import planner

    root = tmp_path / "app"
    root.mkdir()
    _use_antigravity()
    kit.agent(loadout / "agents" / "helper.md", "helper")
    target = root / ".agents" / "agents" / "helper.md"

    def want(*names):
        kit.manifest(loadout, f'[project.{toml_string(root)}]\nagents = ["helper"]\n'
                              f'[agent.helper]\nharnesses = {json.dumps(names)}\n')

    for names, owner in ((("muse",), "muse"), (("antigravity", "muse"), "antigravity"),
                         (("muse",), "muse"), (("muse", "antigravity"), "antigravity")):
        want(*names)
        for out in (install.install(), install.status()):
            assert out.code == 0, out.text()
            rows = _project_rows(out, "agent", "helper")
            assert rows[owner].state in ("ok", "partly")
            if owner == "antigravity":
                assert rows["muse"].state == "off"
                assert rows["muse"].reason == planner.MUSE_AGENT_SHARED
        assert target.is_file() and not target.is_symlink()
        assert ("mainAgent" in target.read_text(encoding="utf-8")) == (owner == "antigravity")


def test_project_muse_agents_are_copies_and_warn_when_antigravity_is_present(loadout, tmp_path):
    from moxi.harnesses import config_dir

    root = tmp_path / "app"
    root.mkdir()
    config.set_value("moxi", "skills.form", "link", by="test")
    agy_dir = config_dir("antigravity")
    agy_dir.mkdir(parents=True, exist_ok=True)
    (agy_dir / "settings.json").write_text("{}", encoding="utf-8")
    kit.agent(loadout / "agents" / "helper.md", "helper")
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nagents = ["helper"]\n'
                          '[agent.helper]\nharnesses = ["muse"]\n')
    target = root / ".agents" / "agents" / "helper.md"
    for out in (install.install(), install.status()):
        assert out.code == 0, out.text()
        row = _project_rows(out, "agent", "helper")["muse"]
        assert row.state == "partly" and "Antigravity" in row.reason
    assert target.is_file() and not target.is_symlink()


@pytest.mark.parametrize(("source_dir", "harnesses", "previous"), [
    (".agents", ("codex",), ()),
    (".agents", ("muse",), ()),
    (".agents", ("codex", "muse"), ()),
    (".agents", ("claude", "codex", "muse"), ()),
    (".agents", ("codex", "muse", "pi"), ()),
    (".claude", ("muse",), ()),
    (".claude", ("muse",), ("claude",)),
    (".claude", ("muse",), ("claude", "muse")),
    (".claude", ("codex", "muse"), ()),
])
def test_project_held_skill_survives_disable_remove_and_uninstall(
        project_skills, loadout, source_dir, harnesses, previous):
    root, select = project_skills
    held = kit.skill(root / source_dir / "skills", "review") / "SKILL.md"
    # The project's held copy is the source, without a same-named file in loadout.
    (loadout / "skills" / "review" / "SKILL.md").unlink()
    (loadout / "skills" / "review").rmdir()
    key = place.target_key(held.parent)
    codex = root / ".codex" / "skills" / "review"
    codex_placement = source_dir == ".claude" and "codex" in harnesses
    target = codex if codex_placement else held.parent

    # On Windows the placer's link probe for a separate placement touches its parent.
    probed_dirs = {root / f".{name}" / "skills" for name in harnesses
                   if name in {"claude", "pi"} or (name == "codex" and codex_placement)}
    if os.name != "nt":
        probed_dirs.clear()

    def snapshot(project_dir):
        return {p.relative_to(project_dir): (
            None if p in probed_dirs else p.lstat().st_mtime_ns,
            os.readlink(p) if p.is_symlink() or p.is_junction()
            else p.read_bytes() if p.is_file() else None,
        ) for p in project_dir.rglob("*")}

    def check(out, *, before=False):
        if not before or (source_dir == ".claude" and not codex_placement):
            assert out.code == 0, out.text()
        assert all(place.target_key(s.path) != key for s in out.strays)
        rows = _project_rows(out)
        for name in set(harnesses) & {"codex", "muse"}:
            row = rows[name]
            direct = codex_placement and name == "codex"
            if before and direct:
                expected = ("missing", str(target), "")
            else:
                # Until Codex's copy is placed, Muse reads the project's own copy.
                read = held.parent if before else target
                reason = "" if direct else f"{name} reads this project skill at {read}"
                expected = ("ok", str(read), reason)
            assert (row.state, row.target, row.reason) == expected

    original = snapshot(held.parent.parent)
    original_record = None
    if previous:
        select(*previous)
        seeded = install.install()
        assert seeded.code == 0, seeded.text()
        claude = _project_rows(seeded)["claude"]
        assert (claude.state, claude.target, claude.reason) == ("ok", str(held.parent), "")
        original_record = ledger.read()["placed"][key]
        assert original_record["harness"] == "claude"
        assert place.status("loadout")[0].form == place.IN_PLACE
        assert snapshot(held.parent.parent) == original
    select(*harnesses)
    check(install.status(), before=True)
    for repeat in range(3):
        check(install.install())
        check(install.status())
        assert ledger.read()["placed"].get(key) == original_record
        assert (key in place.placed_targets()) == bool(previous)
        if source_dir == ".claude":
            assert not (root / ".agents" / "skills").exists()
        if codex_placement:
            assert codex.resolve() == held.parent
            assert ledger.read()["placed"][place.target_key(codex)]["place"]["source"] == str(
                held.parent)
        else:
            assert not codex.parent.exists()
        assert snapshot(held.parent.parent) == original
        if repeat == 0:
            first = snapshot(root)
        else:
            assert snapshot(root) == first

    disabled = "codex" if source_dir == ".agents" and "codex" in harnesses else "muse"
    writes.disable(f"skill:review@{disabled}", project=str(root))
    off = _project_rows(install.install())[disabled]
    assert off.state == "off" and str(target / "SKILL.md") in off.reason
    assert snapshot(held.parent.parent) == original
    writes.remove("skill", "review", project=str(root))
    assert install.install(Scope(item=("skill", "review"))).code == 0
    assert snapshot(held.parent.parent) == original
    assert key not in ledger.read()["placed"]
    assert key not in place.placed_targets()
    select(*harnesses)
    assert install.install().code == 0
    assert teardown.teardown(say=lambda _: None) == 0
    assert snapshot(held.parent.parent) == original
    assert key not in ledger.read()["placed"]
    assert key not in place.placed_targets()
    assert not (root / ".pi" / "skills" / "review").exists()


def _global(loadout, mode, text):
    kit.manifest(loadout, f'[global]\nmode = "{mode}"\n')
    (loadout / "global.md").write_bytes(text.encode("utf-8"))
    return harness.global_file("muse")


@pytest.mark.parametrize("before", [None, b"", b"Mine", b"Mine\r\n", b"Mine\n\n"])
def test_muse_removes_only_its_block_and_the_empty_file_it_created(loadout, before):
    _settings({})
    target = _global(loadout, "managed", "Shared\n")
    if before is not None:
        target.write_bytes(before)
    assert _rows(install.install())["global", "global"].state == "ok"
    (loadout / "global.md").write_bytes(b"Shared again\n")
    assert _rows(install.install())["global", "global"].state == "ok"
    assert b"Shared again" in target.read_bytes()
    _global(loadout, "off", "")
    install.install(Scope(item=("global", "global")))
    if before is None:
        assert not target.exists()
    else:
        assert target.read_bytes() == before


@pytest.mark.parametrize("mode", ["managed", "if-absent"])
def test_muse_global_empty_text_does_not_shadow_the_fallback(loadout, mode):
    _settings({})
    target = _global(loadout, mode, " \n")
    install.install()
    assert not target.exists()


@pytest.mark.parametrize("mode", ["managed", "if-absent"])
@pytest.mark.parametrize(("own", "claude", "foreign", "expected"), [
    (None, "mine", True, "claude"),
    (None, None, True, "codex"),
    ("CLAUDE.md", "mine", True, "muse"),
    ("CLAUDE.md", "mine", False, "muse"),
    ("AGENTS.md", "mine", True, None),
    ("empty", "mine", True, None),
    (None, "", True, None),
    (None, "mine", False, None),
    (None, None, False, None),
])
def test_muse_warns_only_about_the_first_global_fallback(
        loadout, monkeypatch, tmp_path, mode, own, claude, foreign, expected):
    _settings({"context": {"foreign_personal_rules": foreign}})
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "alternate-codex"))
    target = _global(loadout, mode, "Shared\n")
    files = {"muse": target.with_name("CLAUDE.md"),
             "claude": paths.home() / ".claude" / "CLAUDE.md",
             "codex": harness.global_file("codex")}
    files["codex"].parent.mkdir(parents=True, exist_ok=True)
    files["codex"].write_text("My Codex instructions\n", encoding="utf-8")
    if claude is not None:
        files["claude"].parent.mkdir(parents=True, exist_ok=True)
        files["claude"].write_text(claude, encoding="utf-8")
    if own == "CLAUDE.md":
        files["muse"].write_text("My Muse instructions\n", encoding="utf-8")
    elif own == "empty":
        files["muse"].touch()
    elif own == "AGENTS.md":
        target.touch()
    before, applied = install.status(), install.install()
    for result in (before, applied, install.status(), install.install()):
        warnings = [line for level, line in result.global_lines
                    if level == "warn" and "Muse stops reading" in line]
        if expected is not None and (result is before or result is applied):
            assert len(warnings) == 1
            assert str(files[expected]) in warnings[0]
            assert all(str(file) not in warnings[0] for name, file in files.items()
                       if name != expected)
        else:
            assert warnings == []


@pytest.mark.parametrize("source", ["claude", "codex"])
@pytest.mark.parametrize("personal", [False, True])
def test_muse_global_warning_ignores_only_managed_text(loadout, monkeypatch, source, personal):
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    _global(loadout, "managed", "Shared\n")
    assert install.install().code == 0
    files = {name: harness.global_file(name) for name in ("claude", "codex")}
    fallback = files[source]
    if source == "codex":
        files["claude"].unlink()
    if personal:
        with fallback.open("a", encoding="utf-8") as fh:
            fh.write("\nMy instructions\n")
    _settings({})
    for result in (install.status(), install.install()):
        warnings = [line for _, line in result.global_lines if "Muse stops reading" in line]
        assert len(warnings) == int(personal)
        if personal:
            assert str(fallback) in warnings[0]


@pytest.mark.parametrize("size_bytes, limits", [
    (31_727, ()), (31_728, ("31,727",)), (65_264, ("31,727", "65,263")),
])
def test_muse_counts_the_escaped_managed_file_including_its_markers(loadout, size_bytes, limits):
    _settings({})
    target = _global(loadout, "managed", "Shared")
    original = "Own é<&>\"'\n\n"
    target.write_bytes(original.encode("utf-8"))
    block = globalfile.block([loadout / "global.md"], "Shared") + "\n"
    # The original text adds 20 escaped bytes and the marker brackets add 12.
    path_extra = sum(str(loadout).count(char) * extra
                     for char, extra in (("&", 4), ("<", 3), (">", 3), ('"', 5), ("'", 5)))
    overhead = len((original + block).encode("utf-8")) + 32 + path_extra
    (loadout / "global.md").write_bytes(b"Shared" + b"a" * (size_bytes - overhead))
    for result in (install.install(), install.status()):
        row = _rows(result)["global", "global"]
        assert row.state == ("partly" if limits else "ok"), row.reason
        if limits:
            assert f"{size_bytes:,} bytes after escaping" in row.reason
            assert all(limit in row.reason for limit in limits)


def test_muse_is_present_only_with_files_it_uses_or_already_has(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review", "deploy"]\n'
                          '[skill.review]\nharnesses = ["muse"]\n')
    target = harness.home("muse") / "skills" / "review"
    first = install.install()
    assert set(_rows(first)) == {("skill", "review")}
    assert kit.placed(target, loadout / "skills" / "review")
    assert not harness.present(["muse"])
    _settings({})
    assert harness.present(["muse"]) == ["muse"]
    assert _rows(install.install())["skill", "deploy"].state == "ok"


def test_without_muse_loadout_leaves_its_home_absent(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert not _rows(install.install())
    assert not harness.home("muse").exists()


def test_muse_keeps_its_own_skill_even_when_claude_has_a_copy(loadout):
    _settings({})
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert _rows(install.install())["skill", "review"].state == "ok"
    for name in ("claude", "muse"):
        assert kit.placed(harness.home(name) / "skills" / "review", loadout / "skills" / "review")


def test_muse_blocks_a_skill_without_description(loadout):
    source = loadout / "skills" / "review" / "SKILL.md"
    source.write_text("---\nname: review\n---\nBody\n", encoding="utf-8")
    kit.manifest(loadout, '[user]\nskills = ["review"]\n[skill.review]\nharnesses = ["muse"]\n')
    row = _rows(install.install())["skill", "review"]
    assert row.state == "blocked"
    assert "Add one" in row.reason and str(source) in row.reason
    assert not (harness.home("muse") / "skills" / "review").exists()


def test_muse_hides_a_native_skill_by_the_vendor_key_and_keeps_its_placement(loadout):
    key = "$CONFIG_DIR/skills/review/SKILL.md"
    settings = _settings({"skills": {"activation": {"user": {key: "off"}}}})
    before = settings.read_bytes()
    kit.manifest(loadout, '[user]\nskills = ["review"]\n[skill.review]\nharnesses = ["muse"]\n')
    for result in (install.install(), install.status()):
        row = _rows(result)["skill", "review"]
        assert row.state == "off"
        assert key in row.reason
    assert settings.read_bytes() == before
    assert kit.placed(harness.home("muse") / "skills" / "review", loadout / "skills" / "review")


def test_muse_names_only_the_selected_borrowed_skill(loadout, monkeypatch, tmp_path):
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@muse"]\n'
                          '[skill.review]\nharnesses = ["muse"]\n')
    default_claude = paths.home() / ".claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    claude = kit.skill(default_claude / "skills", "review") / "SKILL.md"
    codex = kit.skill(harness.codex_home() / "skills", "review") / "SKILL.md"
    shared = kit.skill(paths.home() / ".agents" / "skills", "review") / "SKILL.md"
    key = "$HOME/.agents/skills/review/SKILL.md"
    _settings({"skills": {"activation": {"user": {
        str(shared): "off", "~/.agents/skills/review/SKILL.md": "off",
        "$HOME/.claude/skills/review/SKILL.md": "off",
    }}}})
    reason = _rows(install.status())["skill", "review"].reason
    assert str(shared) in reason and key in reason and "other copies" in reason
    assert str(claude) not in reason and str(codex) not in reason

    _settings({"skills": {"activation": {"user": {key: "off"}}}})
    assert _rows(install.status())["skill", "review"].reason == "disabled"

    shared.unlink()
    assert str(claude) in _rows(install.status())["skill", "review"].reason
    claude.unlink()
    reason = _rows(install.status())["skill", "review"].reason
    assert str(codex) in reason and "$CODEX_HOME/skills/review/SKILL.md" in reason

    _settings({"context": {"foreign_personal_skills": False}})
    assert _rows(install.status())["skill", "review"].reason == "disabled"
    assert {rule.path for rule in borrowed.sources("muse", "skill", project=True)} == {
        ".agents/skills", ".claude/skills", ".codex/skills",
    }
    assert {rule.path for rule in borrowed.sources("muse", "skill")} == {"~/.agents/skills"}
    assert borrowed.sources("muse", "global")
    _settings({"context": {"foreign_personal_rules": False}})
    assert not borrowed.sources("muse", "global")


def _agent(loadout, name="review", fields="", extra=""):
    kit.manifest(loadout, f'[user]\nagents = ["{name}"]\n'
                          f'[agent.{name}]\nharnesses = ["muse"]\n{extra}')
    kit.agent(loadout / "agents" / f"{name}.md", name, fields)
    return harness.home("muse") / "agents" / f"{name}.md"


def test_muse_agent_copies_only_its_keys_and_names_lost_limits(loadout):
    from moxi import config
    from moxi_loadout import convert

    config.set_value("moxi", "skills.form", "link", by="test")
    target = _agent(loadout, fields="model: opus\neffort: high\ncolor: green\n"
                                   "permissionMode: plan\nisolation: worktree\n"
                                   "mcpServers: [local]\nhooks: {Stop: []}\n"
                                   "tools: [Read, WebFetch, Bash(git:*), mcp__local__ping]\n",
                    extra='[agent.review.muse]\neffort = "low"\n')
    result = install.install()
    row = _rows(result)["agent", "review"]
    assert row.state == "partly"
    for word in ("Agent", "work_status", "permissionMode", "isolation", "mcpServers", "hooks"):
        assert word in row.reason
    assert "left out mcp__local__ping" in "\n".join(result.notes)
    assert "requires web_search" in "\n".join(result.notes)
    assert not target.is_symlink()
    fields, body = convert.read(target)
    assert fields == {"name": "review", "description": "An agent.", "effort": "low",
                      "tools": ["read_file"]}
    assert body == "You help.\n"
    assert _rows(install.status())["agent", "review"].state == "partly"


@pytest.mark.parametrize(("platform", "shell", "other"), [
    ("linux", "bash", "powershell"),
    ("darwin", "bash", "powershell"),
    ("win32", "powershell", "bash"),
])
def test_muse_agent_shell_group_and_mcp_denial(platform, shell, other):
    from moxi_loadout import muse_agents

    group = [shell, f"{shell}_input", "monitor"]
    base = {"description": "An agent."}
    allowed, _, _, _ = muse_agents.keep("review", {**base, "tools": "Bash"}, {},
                                        platform=platform)
    assert allowed["tools"] == group
    denied, notes, _, _ = muse_agents.keep(
        "review", {**base, "disallowedTools": "Bash(git:*)"}, {}, platform=platform)
    assert denied["disallowedTools"] == group
    assert "denied all of Bash for Bash(git:*)" in notes
    no_servers, notes, reason, _ = muse_agents.keep(
        "review", {**base, "disallowedTools": "mcp__local__ping"}, {}, platform=platform)
    assert len(no_servers["tools"]) == 13
    assert not any(n.startswith("mcp__") for n in no_servers["tools"])
    assert "all MCP tools" in notes[0] and not reason
    with pytest.raises(muse_agents.Invalid, match=f"Use {shell}"):
        muse_agents.keep("review", base, {"disallowedTools": [other]}, platform=platform)


@pytest.mark.parametrize(("name", "fields", "extra", "reason"), [
    ("review1", "", "", "lowercase letters"),
    ("review", "description: ''\n", "", "nonempty description"),
    ("review", "", 'color = "blue"', "key color"),
    ("review", "", 'effort = "auto"', "effort 'auto'"),
    ("review", "", 'tools = ["subagent_spawn"]', "'subagent_spawn'"),
    ("review", "", 'disallowedTools = ["work_status"]', "'work_status'"),
    ("review", "", 'disallowedTools = ["mcp__some-server__ping"]', "'mcp__some-server__ping'"),
    ("review", "", 'tools = ["mcp__server__*"]', "'mcp__server__*'"),
])
def test_muse_blocks_invalid_agent_before_writing(loadout, name, fields, extra, reason):
    table = f"[agent.{name}.muse]\n{extra}\n" if extra else ""
    target = _agent(loadout, name, fields, table)
    row = _rows(install.install())["agent", name]
    assert row.state == "blocked" and reason in row.reason
    assert not target.exists()


@pytest.mark.parametrize("tools", ["[]", "[WebFetch]", "[mcp__server__ping]"])
def test_muse_skips_agents_with_no_usable_tool_left(loadout, tools):
    target = _agent(loadout, fields=f"tools: {tools}\n")
    outcome = install.install()
    assert _rows(outcome)["agent", "review"].state == "off"
    assert not target.exists()


@pytest.mark.parametrize(("source", "tool", "exceeds_source"), [
    ("", "ping", False),
    ("tools: [Read]\n", "ping", True),
    ("tools: [Read, mcp__two_b__ping]\n", "ping", False),
    ("tools: [Read, mcp__two_b]\n", "ping", False),
    ("tools: [Read, mcp__two_b]\n", "get__all", False),
    ("tools: [Read, mcp__two_b__*]\n", "ping", False),
    ("tools: [Read, mcp__*]\n", "ping", False),
    ("tools: [Read, mcp__two_b__pong]\n", "ping", True),
    ("disallowedTools: [mcp__two_b__ping]\n", "ping", True),
    ("disallowedTools: [mcp__two_b]\n", "ping", True),
    ("disallowedTools: [mcp__two_b__pong]\n", "ping", False),
    ("tools: [Read, mcp__two-b__ping]\n", "ping", False),
    ("tools: [Read, mcp__two-b]\n", "ping", False),
    ("tools: [Read, mcp__two-b__*]\n", "ping", False),
    ("tools: [Read, mcp__two-b]\n", "get__all", False),
    ("tools: [Read, mcp__two-b__get__all]\n", "get__all", False),
    ("tools: [Read, mcp__two_b__get__all-more]\n", "get__all_more", True),
    ("tools: [Read, mcp__two-b__get-all]\n", "get-all", False),
    ("tools: [Read, mcp__two-b__get-all]\n", "get_all", True),
    ("disallowedTools: [mcp__two-b__ping]\n", "ping", True),
    ("disallowedTools: [mcp__two-b]\n", "ping", True),
    ("disallowedTools: [mcp__two-b__*]\n", "ping", True),
    ("disallowedTools: [mcp__two_b__*]\n", "ping", True),
    ("disallowedTools: [mcp__two_b__get-all]\n", "get_all", True),
    ("disallowedTools: [mcp__two-b__get-all]\n", "get-all", True),
])
def test_muse_mcp_tool_override_is_partly_and_lists_are_unique(loadout, source, tool, exceeds_source):
    from moxi_loadout import convert

    name = f"mcp__two_b__{tool}"
    target = _agent(loadout, fields=source, extra='[agent.review.muse]\n'
                    f'tools = ["read_file", "{name}", "read_file"]\n'
                    'disallowedTools = ["web_search"]\n')
    row = _rows(install.install())["agent", "review"]
    assert row.state == "partly" and "only when" in row.reason
    shortfall = row.reason.partition("The agent starts only when")[0]
    assert "MCP tools" not in shortfall
    assert (name in shortfall) == exceeds_source
    assert "mcp__two_b__pong" not in shortfall
    fields, _ = convert.read(target)
    assert fields["tools"] == ["read_file", name]
    assert fields["disallowedTools"] == ["web_search"]


@pytest.mark.parametrize("case", ["nested", "agents", "muse", "config"])
def test_muse_checks_links_at_the_depths_that_affect_agent_discovery(loadout, tmp_path, case):
    from test_linked_accounts import link_dir

    target = _agent(loadout)
    muse_dir = harness.home("muse")
    agents_dir = target.parent
    link = {"nested": agents_dir / ".hidden" / "notes", "agents": agents_dir,
            "muse": muse_dir, "config": muse_dir.parent}[case]
    link.parent.mkdir(parents=True, exist_ok=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link_dir(link, elsewhere)
    for result in (install.status(), install.install()):
        row = _rows(result)["agent", "review"]
        if case == "config":
            assert row.state in ("missing", "ok")
        else:
            assert row.state == "blocked" and str(link) in row.reason
            assert not target.exists()


def test_take_refuses_muse_agents(loadout):
    from moxi_loadout import strays

    target = kit.agent(harness.home("muse") / "agents" / "review.md", "review")
    kit.manifest(loadout, "[user]\n")
    status = install.status()
    stray = next(s for s in status.strays if s.path == str(target))
    assert stray.harness == "muse"
    assert strays.not_taken(stray)


def test_muse_replaces_an_old_loadout_link(loadout, tmp_path):
    from moxi import place

    target = _agent(loadout)
    old = kit.agent(tmp_path / "old" / "review.md", "review")
    item = place.Item(old, "muse", "review.md", "agent", dest=target)
    steps = place.plan("loadout", [item], form="link")
    assert place.apply(steps)
    if steps[0].form != "link":
        pytest.skip("this account cannot make a file symlink")
    assert target.is_symlink()
    assert _rows(install.status())["agent", "review"].state == "blocked"
    assert _rows(install.install())["agent", "review"].state == "ok"
    assert target.is_file() and not target.is_symlink()
    assert old.read_text(encoding="utf-8").endswith("You help.\n")


def _servers(loadout, *names):
    listed = json.dumps(list(names))
    items = "".join(f'[mcp.{name}]\ncommand = "serve-{name}"\nharnesses = ["muse"]\n'
                    for name in names)
    kit.manifest(loadout, f"[user]\nmcp = {listed}\n{items}")


def _read_settings(path):
    return json.loads(path.read_bytes())


def _guard(loadout, *, command="exit 2", matcher="Read", event="PreToolUse",
           harnesses=("muse",), servers=()):
    kit.manifest(loadout, f"""
[user]
hooks = ["guard"]
mcp = {json.dumps(list(servers))}
[hook.guard]
event = {json.dumps(event)}
matcher = {json.dumps(matcher)}
command = {json.dumps(command)}
harnesses = {json.dumps(list(harnesses))}
""" + "".join(f'[mcp.{name}]\ncommand = "serve"\nharnesses = ["muse"]\n' for name in servers))


def test_muse_places_a_strict_group_and_reports_missing_runner_and_table(loadout, monkeypatch):
    _guard(loadout)
    target = harness.settings_file("muse")
    table = stores.hooks_path()
    assert install.install().code == 0
    assert not harness.present(["muse"])
    before = _read_settings(target)
    [group] = before["hooks"]["PreToolUse"]
    assert group["matcher"] == "read_file"
    [handler] = group["hooks"]
    assert set(handler) == {"command", "timeout", "type"}
    assert handler["type"] == "command"
    assert handler["timeout"] > _read_settings(table)["muse"]["guard"]["timeout"]
    rewritten = json.dumps({**before, "tui": {"show": True}}, sort_keys=True).encode()
    target.write_bytes(rewritten)
    assert _rows(install.status())["hook", "guard"].state == "ok"
    assert install.install().code == 0
    assert target.read_bytes() == rewritten

    table.unlink()
    assert _rows(install.status())["hook", "guard"].state == "missing"
    check = next(r for r in doctor.rows() if r.name == "hooks")
    assert "hook table is missing" in check.detail
    assert install.install().code == 0
    assert _rows(install.status())["hook", "guard"].state == "ok"

    def no_script(name):
        raise FileNotFoundError(name)

    with monkeypatch.context() as patch:
        patch.setattr(paths, "script", no_script)
        assert _rows(install.status())["hook", "guard"].reason == hook_files.RUNNER_MISSING
        assert "runner is missing" in next(r for r in doctor.rows() if r.name == "hooks").detail
        install.install()
        assert target.read_bytes() == rewritten
        assert "guard" in _read_settings(table)["muse"]


@pytest.mark.parametrize("event, matcher, written", [
    ("PreToolUse", "Bash", None),
    ("PreToolUse", "Monitor", None),
    ("PreToolUse", "Read|Edit", "edit_file|read_file"),
    ("PreToolUse", "mcp__two-b__ping", None),
    ("Stop", "Read", None),
    ("UserPromptSubmit", "Read", None),
    ("SubagentStart", "*", "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
])
def test_muses_matcher_only_filters_calls_that_can_be_named(loadout, event, matcher, written):
    _guard(loadout, matcher=matcher, event=event)
    assert install.install().code == 0
    [group] = _read_settings(harness.settings_file("muse"))["hooks"][event]
    assert group.get("matcher") == written


def test_an_unlisted_absent_muse_does_not_get_hooks(loadout):
    kit.manifest(loadout, '[user]\nhooks = ["guard"]\n[hook.guard]\nevent = "PreToolUse"\n'
                           'matcher = "Read"\ncommand = "exit 2"\n')
    assert install.install().code == 0
    assert not harness.home("muse").exists()
    assert not stores.hooks_path().exists()


@pytest.mark.parametrize("target, other", [("muse", "grok"), ("grok", "muse")])
def test_scoped_muse_and_grok_hook_updates_keep_the_other_command(loadout, monkeypatch,
                                                                  target, other):
    kit.use_grok()
    grok = harness.home("grok") / hook_files.GROK_FILE
    muse = harness.settings_file("muse")
    table = stores.hooks_path()
    _guard(loadout, harnesses=("muse", "grok"))
    assert install.install().code == 0
    before = _read_settings(table)
    grok_text = grok.read_bytes()
    muse_text = muse.read_bytes()
    _guard(loadout, command="exit 0", harnesses=("muse", "grok"))
    scope = Scope(item=("hook", "guard"))
    todo = entries._todo

    def selected(run, scope):
        actions, followers = todo(run, scope)
        return [a for a in actions if a.entry and a.entry.harness == target], followers

    with monkeypatch.context() as patch:
        patch.setattr(entries, "_todo", selected)
        rows = install.install(scope).rows
        assert next(r for r in rows if r.name == "guard" and r.harness == target).state == (
            "partly" if os.name == "nt" and target == "grok" else "ok")
    actual = _read_settings(table)
    active = hook_files.RUNNER_SECTIONS[target]
    waiting = hook_files.RUNNER_SECTIONS[other]
    assert actual[active]["guard"]["command"] == "exit 0"
    assert actual[waiting] == before[waiting]
    row = next(r for r in install.status().rows if r.name == "guard" and r.harness == other)
    assert row.state == "stale"
    assert grok.read_bytes() == grok_text
    assert muse.read_bytes() == muse_text


@pytest.mark.parametrize("act", ["disable", "remove", "uninstall"])
def test_muse_takes_out_only_its_hook(loadout, act):
    _guard(loadout)
    target = harness.settings_file("muse")
    assert install.install().code == 0
    data = _read_settings(target)
    personal = {"matcher": "Edit", "hooks": [{"type": "command", "command": "exit 0"}]}
    data["hooks"]["PreToolUse"].insert(0, personal)
    data["tui"] = {}
    _settings(data)
    if act == "uninstall":
        assert teardown.teardown() == 0
    else:
        if act == "disable":
            assert writes.disable("hook:guard@muse")
        else:
            assert writes.remove("hook", "guard")
        assert install.install(Scope(item=("hook", "guard"))).code == 0
    assert _read_settings(target) == {
        "schema_version": 1, "hooks": {"PreToolUse": [personal]}, "tui": {},
    }
    assert not stores.hooks_path().exists()


def _permissions(loadout, push="push", status="status"):
    kit.manifest(loadout, f"""
[user]
permissions = ["ask-git", "deny-push", "allow-log"]
[permissions.ask-git]
harnesses = ["muse"]
ask = [{{shell = ["git", "{status}"]}}]
[permissions.deny-push]
harnesses = ["muse"]
deny = [{{shell = ["git", "{push}"]}}]
[permissions.allow-log]
harnesses = ["muse"]
allow = [{{shell = ["git", "log"]}}]
""")


def test_muse_shares_one_permission_hook_and_keeps_scoped_rules(loadout):
    target = _settings({"tui": {}})
    policy = target.with_name("approval-policy.json")
    policy.write_text("{}", encoding="utf-8")
    _permissions(loadout)
    assert install.install().code == 0
    table = stores.hooks_path()
    [group] = _read_settings(target)["hooks"]["PreToolUse"]
    assert set(group) == {"hooks"}
    assert group["hooks"][0]["command"].endswith(muse_calls.RULES_HOOK)
    original = target.read_bytes()
    before = table.read_bytes()
    assert install.install().code == 0
    assert target.read_bytes() == original and table.read_bytes() == before
    rows = _rows(install.status())
    assert rows["permissions", "allow-log"].state == "partly"
    assert rows["permissions", "ask-git"].state == rows["permissions", "deny-push"].state == "ok"
    _permissions(loadout, push="fetch", status="diff")
    scope = Scope(item=("permissions", "deny-push"))
    assert install.install(scope).code == 0
    assert _read_settings(table)["rules"] == {
        "ask-git": {"ask": [["git", "status"]]},
        "deny-push": {"deny": [["git", "fetch"]]},
    }
    assert _rows(install.status())["permissions", "ask-git"].state == "stale"
    assert target.read_bytes() == original
    assert writes.disable("permissions:deny-push@muse")
    assert install.install(scope).code == 0
    assert _read_settings(table)["rules"] == {"ask-git": {"ask": [["git", "status"]]}}
    assert target.read_bytes() == original
    assert writes.remove("permissions", "ask-git")
    assert install.install(Scope(item=("permissions", "ask-git"))).code == 0
    assert _read_settings(target) == {"schema_version": 1, "tui": {}}
    assert policy.read_text(encoding="utf-8") == "{}"
    assert not table.exists()


def test_muse_rules_report_missing_table_and_block_without_turns(loadout, monkeypatch):
    _permissions(loadout)
    target = harness.settings_file("muse")
    table = stores.hooks_path()
    with monkeypatch.context() as patch:
        patch.setattr(shell_rules, "reader", lambda: None)
        rows = _rows(install.install())
        assert rows["permissions", "deny-push"].state == "blocked"
        assert "Install turns" in rows["permissions", "deny-push"].reason
        assert not target.exists() and not table.exists()
    assert install.install().code == 0
    with monkeypatch.context() as patch:
        patch.setattr(shell_rules, "reader", lambda: None)
        assert _rows(install.status())["permissions", "deny-push"].state == "blocked"
        assert table.exists() and target.exists()
    table.unlink()
    assert _rows(install.status())["permissions", "deny-push"].state == "missing"
    assert any(row.name == "hooks" and row.fix_command == "moxi loadout install"
               for row in doctor.rows())
    assert install.install().code == 0
    assert _rows(install.status())["permissions", "deny-push"].state == "ok"
    assert teardown.teardown() == 0
    assert not target.exists() and not table.exists()


def test_muse_keeps_rules_after_an_interrupted_settings_write(loadout, monkeypatch):
    _permissions(loadout)
    target = harness.settings_file("muse")
    table = stores.hooks_path()
    write = harness.write

    def interrupted(doc, name, *args, **kwargs):
        result = write(doc, name, *args, **kwargs)
        if name == "muse":
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch:
        patch.setattr(harness, "write", interrupted)
        with pytest.raises(KeyboardInterrupt):
            install.install()
    assert len(_read_settings(target)["hooks"]["PreToolUse"]) == 1
    assert _read_settings(table)["rules"]["deny-push"] == {"deny": [["git", "push"]]}
    assert install.install().code == 0
    assert len(_read_settings(target)["hooks"]["PreToolUse"]) == 1
    assert teardown.teardown() == 0
    assert not target.exists() and not table.exists()


def test_muse_keeps_manual_duplicate_and_its_live_table_line(loadout):
    _guard(loadout)
    name = "guard"
    command = hook_files.runner_command(paths.script(hook_files.SCRIPT), "muse", name,
                                         windows=os.name == "nt")
    group = hook_files.muse_group(hook_files.hook_data("PreToolUse", "Read", "exit 2", None),
                                  command, windows=os.name == "nt")
    target = _settings({"hooks": {"PreToolUse": [group]}})
    assert install.install().code == 0
    assert _read_settings(target)["hooks"]["PreToolUse"] == [group, group]
    assert "run this hook twice" in _rows(install.status())["hook", "guard"].reason
    assert install.install().code == 0
    assert _read_settings(target)["hooks"]["PreToolUse"] == [group, group]
    assert writes.remove("hook", "guard")
    assert install.install().code == 0
    assert _read_settings(target)["hooks"]["PreToolUse"] == [group]
    assert name in _read_settings(stores.hooks_path())["muse"]


@pytest.mark.parametrize("first", ["hook", "mcp"])
def test_muse_hook_and_server_share_ownership_of_created_settings(loadout, first):
    _guard(loadout, matcher="mcp__.*", servers=("two-b", "a-b", "a_b"))
    table = stores.hooks_path()
    target = harness.settings_file("muse")
    assert install.install().code == 0
    assert _read_settings(table)["muse_servers"] == {"two_b": "two-b"}
    if first == "hook":
        assert writes.remove("hook", "guard")
    else:
        for name in ("two-b", "a-b", "a_b"):
            assert writes.remove("mcp", name)
    assert install.install().code == 0
    assert target.exists()
    assert teardown.teardown() == 0
    assert not target.exists()
    assert not table.exists()


def test_a_muse_hook_refuses_to_edit_non_json_settings(loadout):
    _guard(loadout)
    target = _settings({})
    before = b'{"schema_version": 1 /* comment */}\n'
    target.write_bytes(before)
    out = install.install()
    assert _rows(out)["hook", "guard"].state == "blocked"
    assert target.read_bytes() == before
    assert not stores.hooks_path().exists()


@pytest.mark.parametrize(("change", "cut"), [
    ("first", "table"), ("first", "settings"),
    ("matcher", "table"), ("matcher", "settings"), ("matcher", "prune"),
    ("event", "table"), ("event", "settings"), ("event", "prune"),
])
def test_muse_keeps_a_guard_at_each_interrupted_write(loadout, monkeypatch, change, cut):
    seen = loadout / "seen.jsonl"
    command = guard(seen, code=2, stderr="no")
    target = harness.settings_file("muse")
    table = stores.hooks_path()
    if change != "first":
        _guard(loadout, command=command)
        assert install.install().code == 0
    event = "PostToolUse" if change == "event" else "PreToolUse"
    matcher = "Edit" if change == "matcher" else "Read"
    _guard(loadout, command=command, matcher=matcher, event=event)
    write_table, write_settings = hook_files.atomic_write, harness.write
    table_steps = iter(("table", "prune"))

    def cut_table(*args, **kwargs):
        write_table(*args, **kwargs)
        if next(table_steps) == cut:
            raise KeyboardInterrupt

    def cut_settings(doc, harness_name, *args, **kwargs):
        result = write_settings(doc, harness_name, *args, **kwargs)
        if harness_name == "muse" and cut == "settings":
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch:
        patch.setattr(hook_files, "atomic_write", cut_table)
        patch.setattr(harness, "write", cut_settings)
        with pytest.raises(KeyboardInterrupt):
            install.install()
    if change != "first" or cut != "table":
        hooks = _read_settings(target)["hooks"]
        [standing] = list(hooks)
        [group] = hooks[standing]
        tool = "edit_file" if group.get("matcher") == "edit_file" else "read_file"
        payload = muse_call(tool, {"path": "one.md"}, loadout, event=standing)
        result = subprocess.run([paths.script(hook_files.SCRIPT), "muse", str(table), "guard"],
                                input=json.dumps(payload).encode(), capture_output=True, timeout=60)
        assert result.returncode == 0, result.stderr
        answer = json.loads(result.stdout)
        reason = (answer["hookSpecificOutput"]["permissionDecisionReason"] if standing == "PreToolUse"
                  else answer["reason"])
        assert kit.guard_text(reason) == "no"
        assert len(seen.read_text(encoding="utf-8").splitlines()) == 1
    assert install.install().code == 0
    hooks = _read_settings(target)["hooks"]
    assert list(hooks) == [event] and len(hooks[event]) == 1
    assert "previous" not in _read_settings(table)["muse"]["guard"]
    assert teardown.teardown() == 0
    assert not target.exists()


def test_muse_server_values_survive_rewriting_settings(loadout):
    kit.manifest(loadout, r"""
[user]
mcp = ["local", "remote"]
[mcp.local]
harnesses = ["muse"]
command = 'tool$'
args = ['a$$b', '${']
env = { TOKEN = 'x${TOKEN}y', DEFAULT = '${READY:-none}', DOLLARS = 'a$$${a b}', N = 2, B = false }
[mcp.remote]
harnesses = ["muse"]
url = 'https://example.test/${PART}/$tail'
headers = { Authorization = 'Bearer ${TOKEN}', Other = '$${' }
[mcp.remote.muse]
mode = "optional"
""")
    target = harness.settings_file("muse")
    out = install.install()
    assert out.code == 0
    rows = _rows(out)
    for name in ("local", "remote"):
        assert rows["mcp", name].state == "ok"
        assert rows["mcp", name].reason.count("unset variable") == 1
    data = _read_settings(target)
    assert data == {"schema_version": 1, "mcpServers": {
        "local": {"mode": "optional", "command": "tool$", "args": ["a$$b", "${"],
                  "env": {"TOKEN": "x${TOKEN:-}y", "DEFAULT": "${READY:-none}",
                          "DOLLARS": "a$$$$$${a b}", "N": "2", "B": "false"}},
        "remote": {"mode": "optional", "url": "https://example.test/${PART:-}/$$tail",
                   "headers": {"Authorization": "Bearer ${TOKEN:-}", "Other": "$$$${"}},
    }}
    assert not harness.present(["muse"])
    data["tui"] = {"foreign_context_notice_shown": True}
    rewritten = json.dumps(data, sort_keys=True).encode()
    target.write_bytes(rewritten)
    assert harness.present(["muse"]) == ["muse"]
    assert all(r.state == "ok" for r in _rows(install.status()).values())
    assert install.install().code == 0
    assert target.read_bytes() == rewritten


@pytest.mark.parametrize("before, afterwards", [
    (None, None),
    ({}, {"schema_version": 1}),
    ({"mcpServers": {}}, {"schema_version": 1, "mcpServers": {}}),
    ({"tui": {"foreign_context_notice_shown": True}},
     {"schema_version": 1, "tui": {"foreign_context_notice_shown": True}}),
])
def test_muse_server_removal_preserves_settings_ownership_across_records(
    loadout, before, afterwards,
):
    target = harness.settings_file("muse") if before is None else _settings(before)
    _servers(loadout, "first")
    assert install.install().code == 0
    _servers(loadout, "first", "second")
    assert install.install(Scope(item=("mcp", "second"))).code == 0
    _servers(loadout, "second")
    assert install.install(Scope(item=("mcp", "first"))).code == 0
    assert set(_read_settings(target)["mcpServers"]) == {"second"}
    _servers(loadout)
    assert install.install(Scope(item=("mcp", "second"))).code == 0
    if afterwards is None:
        assert not target.exists()
    else:
        assert _read_settings(target) == afterwards


def test_muse_keeps_settings_after_muse_adds_a_personal_key(loadout):
    target = harness.settings_file("muse")
    _servers(loadout, "ours")
    assert install.install().code == 0
    data = _read_settings(target)
    data["tui"] = {"foreign_context_notice_shown": True}
    _settings(data)
    _servers(loadout)
    assert install.install().code == 0
    assert _read_settings(target) == {
        "schema_version": 1, "tui": {"foreign_context_notice_shown": True},
    }


@pytest.mark.parametrize("before, reason", [
    (b"", "plain JSON"),
    (b'{"schema_version":1, /*mine*/}', "plain JSON"),
    (b'{"schema_version":1, "other":NaN}', "plain JSON"),
    (b"{}", "schema_version"),
    (b'{"schema_version":2}', "schema_version"),
    (b'{"schema_version":true}', "schema_version"),
    (b'{"schema_version":1,"mcp_servers":{}}', 'rename "mcp_servers"'),
    (b'{"schema_version":1,"mcpServers":[]}', "an object"),
])
def test_muse_refuses_an_unreadable_settings_file(loadout, before, reason):
    target = _settings({})
    target.write_bytes(before)
    _servers(loadout, "ours")
    for out in (install.status(), install.install(replace=["mcp:ours@muse"])):
        row = _rows(out)["mcp", "ours"]
        assert row.state == "blocked"
        assert reason in row.reason
    assert target.read_bytes() == before


@pytest.mark.parametrize("native, command, reason", [
    ('mode = "required"', '"serve"', 'Muse drops "required"'),
    ('mode = "zork"', '"serve"', 'mode to "optional"'),
    ('mode = 2', '"serve"', 'mode to "optional"'),
    ('unexpected = true', '"serve"', "Remove unexpected"),
    ('transport = "sse"', '"serve"', "does not support SSE"),
    ("", "'${PROGRAM:-serve}'", "command and args"),
    ("args = ['${ARG}']", '"serve"', "command and args"),
])
def test_muse_refuses_only_the_server_with_invalid_source(loadout, native, command, reason):
    # An args line belongs to the portable table, while mode belongs to Muse's.
    table = native if native.startswith("args") else f"[mcp.bad.muse]\n{native}"
    kit.manifest(loadout, f'[user]\nmcp = ["bad", "good"]\n'
                          f'[mcp.good]\ncommand = "serve"\nharnesses = ["muse"]\n'
                          f'[mcp.bad]\ncommand = {command}\nharnesses = ["muse"]\n{table}\n')
    out = install.install()
    rows = _rows(out)
    assert rows["mcp", "bad"].state == "blocked"
    assert reason in rows["mcp", "bad"].reason
    assert rows["mcp", "good"].state == "ok"
    assert set(_read_settings(harness.settings_file("muse"))["mcpServers"]) == {"good"}


@pytest.mark.parametrize("server, partly", [
    ({"mode": "zork"}, True),
    ({"mode": "zork", "enabled": False}, True),
    ({"env": {"X": 1}, "enabled": False}, True),
    ({"env": {"X": "${MOXI_MUSE_TEST_MISSING}"}}, True),
    ({"env": {"X": "${MOXI_MUSE_TEST_MISSING}"}, "enabled": False}, False),
    ({"headers": {"X": "${a b}"}}, True),
    ({"headers": {"X": "${a b}"}, "enabled": False}, False),
    ({"env": {"X": "$${MOXI_MUSE_TEST_MISSING}"}}, False),
    ({"url": "https://example.test/${MOXI_MUSE_TEST_MISSING:-}"}, False),
])
def test_muse_names_the_personal_server_that_can_stop_its_servers(
    loadout, server, partly, monkeypatch,
):
    monkeypatch.delenv("MOXI_MUSE_TEST_MISSING", raising=False)
    server = {"command": "serve", **server}
    target = _settings({"mcpServers": {"mine": server}})
    kit.manifest(loadout, """
[user]
mcp = ["ours"]
[mcp.ours]
command = "serve-ours"
harnesses = ["muse"]
env = { X = '${MOXI_MUSE_TEST_MISSING}' }
""")
    for out in (install.install(), install.status()):
        row = _rows(out)["mcp", "ours"]
        assert row.state == ("partly" if partly else "ok")
        assert row.mendable == partly
        assert ("empty substitution" in row.reason) == (not partly)
        if partly:
            assert "Muse cannot load its servers" in row.reason
            assert "'mine'" in row.reason
    assert _read_settings(target)["mcpServers"]["mine"] == server


def test_muse_replace_keeps_a_copy_of_personal_settings(loadout):
    from moxi_loadout import stores

    target = _settings({"mcpServers": {"ours": {"command": "mine"}}, "tui": {"mine": 1}})
    before = target.read_bytes()
    _servers(loadout, "ours")
    assert _rows(install.install())["mcp", "ours"].state == "blocked"
    assert target.read_bytes() == before
    assert _rows(install.install(replace=["mcp:ours@muse"]))["mcp", "ours"].state == "ok"
    assert any(path.read_bytes() == before for path in (stores.backups_dir() / "muse").iterdir())
    assert _read_settings(target)["tui"] == {"mine": 1}
