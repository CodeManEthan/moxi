"""A harness that isn't there gets nothing that doesn't name it, and loses nothing."""

from __future__ import annotations

import json
import os
import shutil

import loadout_kit as kit
import pytest
from moxi import config

from moxi_loadout import (
    harness,
    ignores,
    install,
    ledger,
    manifest,
    presence,
    stores,
    teardown,
    writes,
)
from moxi_loadout.planner import Scope

BODY = '''[global]
mode = "managed"
[user]
skills = ["review"]
hooks = ["guard"]
mcp = ["docs"]
[hook.guard]
event = "PreToolUse"
command = "true"
[mcp.docs]
command = "docs-mcp"
harnesses = ["pi"]
'''


@pytest.fixture
def lo(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    (loadout_dir / "global.md").write_text("Keep it short.\n", encoding="utf-8")
    return loadout_dir


def given(outcome) -> set:
    return {(r.kind, r.name, r.state) for r in outcome.rows if r.harness == "pi"}


def held() -> dict:
    """What loadout's ledger and the core placer's hold for Pi."""
    data = ledger.read()
    return {"placed": {t: r for t, r in data["placed"].items() if r["harness"] == "pi"},
            "entries": [r for r in data["entries"] if r["harness"] == "pi"],
            "placer": {t: p for t, p in kit.core_ledger().get("loadout", {}).get("placed", {}).items()
                       if p["harness"] == "pi"}}


def files(home) -> dict:
    return {os.path.relpath(os.path.join(top, name), home):
            os.path.realpath(os.path.join(top, name)) if name in dirs
            else open(os.path.join(top, name), "rb").read()
            for top, dirs, names in os.walk(home) for name in dirs + names}


def test_without_pi_nothing_is_said_or_made_for_it(lo):
    kit.manifest(lo, BODY.replace('mcp = ["docs"]\n', ""))
    out = install.install()
    assert out.code == 0, out.text()
    assert given(out) == given(install.status()) == set()
    assert not harness.pi_home().exists()
    assert "pi" not in harness.present(["claude", "pi"])


def test_an_item_that_names_pi_goes_there_and_brings_no_other(lo):
    kit.manifest(lo, BODY)
    for _ in range(2):   # the second run finds a folder with only loadout's own file
        out = install.install()
        assert out.code == 0, out.text()
        assert given(out) == {("mcp", "docs", "ok")}
    assert os.listdir(harness.pi_home()) == ["mcp.json"]
    assert not presence.is_present("pi")
    kit.use_pi()
    assert presence.is_present("pi")
    out = install.install()
    assert given(out) == {("mcp", "docs", "ok"), ("skill", "review", "ok"),
                          ("hook", "guard", "partly"), ("global", "global", "ok")}


@pytest.mark.parametrize("mode", ["managed", "if-absent"])
def test_a_home_that_is_gone_for_a_while_loses_nothing(lo, tmp_path, mode):
    kit.manifest(lo, BODY.replace("managed", mode))
    (lo / "global.pi.md").write_text("For Pi.\n", encoding="utf-8")
    kit.use_pi()
    assert install.install().code == 0
    before, home = held(), harness.pi_home()
    assert before["placed"] and before["entries"]
    there = files(home)
    backups = stores.backups_dir() / "pi"
    kept = files(backups)
    shutil.move(home, tmp_path / "aside")
    # Without the item that names Pi, nothing is written there while it is gone.
    gone = BODY.replace("managed", mode).replace('mcp = ["docs"]\n', "").replace(
        'harnesses = ["pi"]\n', "").replace('skills = ["review"]', 'skills = ["deploy"]')
    kit.manifest(lo, gone)
    out = install.install()
    assert out.code == 0, out.text()
    assert given(out) == given(install.status()) == set()
    assert not home.exists() and held() == before
    shutil.move(tmp_path / "aside", home)
    kit.manifest(lo, BODY.replace("managed", mode))
    out = install.install()
    assert out.code == 0, out.text()
    assert held() == before and files(home) == there and files(backups) == kept
    # They are still loadout's: what the manifest drops now goes.
    kit.manifest(lo, "[user]\n")
    assert install.install().code == 0
    assert not os.path.lexists(home / "skills" / "review")
    assert not (home / "AGENTS.md").exists()
    assert json.loads((home / "mcp.json").read_text(encoding="utf-8")) == {}


def test_removing_an_item_takes_it_from_a_harness_that_is_not_present(lo):
    kit.manifest(lo, BODY)
    theirs = kit.use_pi()
    assert install.install().code == 0
    theirs.unlink()
    assert not presence.is_present("pi")
    link = harness.pi_home() / "skills" / "review"
    assert install.install().code == 0 and os.path.lexists(link)
    writes.remove("skill", "review")
    out = install.install(Scope(item=("skill", "review")))
    assert out.code == 0, out.text()
    assert not os.path.lexists(link)
    assert not any(r["kind"] == "skill" for r in held()["placed"].values())
    assert "Keep it short." in (harness.pi_home() / "AGENTS.md").read_text(encoding="utf-8")


def test_turning_the_global_file_off_takes_it_from_a_harness_that_is_not_present(lo):
    kit.manifest(lo, BODY)
    theirs = kit.use_pi()
    assert install.install().code == 0
    theirs.unlink()
    writes.set_mode("off")
    assert install.install().code == 0
    assert (harness.pi_home() / "AGENTS.md").exists()   # a whole run leaves it
    assert install.install(Scope(item=("global", "global"))).code == 0
    assert not (harness.pi_home() / "AGENTS.md").exists()


def test_the_record_of_an_ignore_file_gone_with_its_home_is_kept(lo, tmp_path):
    def data(path) -> dict:
        return {"placed": {}, "entries": [{"item": "ignore", "harness": "*", "file": str(path),
                                           "kind": "ignore-file", "key": [], "section": "user",
                                           "written": "", "prior": False}]}

    path = tmp_path / "pi-home" / "skills" / ".gitignore"
    gone, kept = data(path), data(path)
    ignores.settle(gone, [], say=print, away=[tmp_path / "elsewhere"])
    ignores.settle(kept, [], say=print, away=[tmp_path / "pi-home"])
    assert not gone["entries"] and len(kept["entries"]) == 1


def test_a_run_for_an_item_still_wanted_leaves_its_placement(lo):
    kit.manifest(lo, BODY)
    theirs = kit.use_pi()
    assert install.install().code == 0
    theirs.unlink()
    link = harness.pi_home() / "skills" / "review"
    assert install.install(Scope(item=("skill", "review"))).code == 0
    assert os.path.lexists(link)
    found = manifest.load()
    assert presence.stands(found, Scope(item=("skill", "review")), "user", "skill", "review",
                           "pi")
    kit.manifest(lo, BODY.replace("[user]\n", '[user]\ndisabled = ["skill:review@pi"]\n'))
    assert install.install(Scope(item=("skill", "review"))).code == 0
    assert not os.path.lexists(link)


@pytest.mark.parametrize("gone", [False, True])
def test_uninstall_takes_out_what_a_harness_not_present_holds(lo, gone):
    kit.manifest(lo, BODY)
    theirs = kit.use_pi()
    assert install.install().code == 0
    theirs.unlink()
    if gone:
        shutil.rmtree(harness.pi_home())
    assert teardown.teardown(say=lambda line: None) == 0
    assert not gone or not harness.pi_home().exists()
    data = ledger.read()
    assert not data["placed"] and not data["entries"]
    if not gone:
        assert not (harness.pi_home() / "AGENTS.md").exists()
        assert not os.path.lexists(harness.pi_home() / "skills" / "review")


def test_presence_is_asked_of_the_home_in_use(lo, tmp_path, monkeypatch):
    kit.manifest(lo, BODY)
    kit.use_pi()
    assert install.install().code == 0
    before, first = held(), harness.pi_home()
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "other-pi"))
    assert not presence.is_present("pi")
    assert presence.is_present("pi", env={**os.environ, "PI_CODING_AGENT_DIR": str(first)})
    kit.manifest(lo, BODY.replace('mcp = ["docs"]\n', "").replace(
        'harnesses = ["pi"]\n', ""))
    assert install.install().code == 0
    assert not (tmp_path / "other-pi").exists()
    assert held() == before


def test_a_harness_of_the_users_own_gets_every_item_as_before(lo):
    config.add_item("moxi", "harnesses", {"name": "other", "skills": "~/.other/skills",
                                          "agents": "~/.other/agents"}, by="test")
    kit.manifest(lo, BODY)
    out = install.install()
    assert ("skill", "review", "other", "ok") in {
        (r.kind, r.name, r.harness, r.state) for r in out.rows}


def test_what_counts_as_something_of_the_harness_s_own(lo):
    home = harness.pi_home()
    kit.manifest(lo, BODY)
    assert install.install().code == 0
    assert not presence.is_present("pi")
    (home / "skills" / "deep").mkdir(parents=True)
    (home / "AGENTS.md").write_text("\n", encoding="utf-8")
    assert not presence.is_present("pi")   # empty folders and an empty file hold nothing
    (home / "skills" / "deep" / "SKILL.md").write_text("mine\n", encoding="utf-8")
    assert presence.is_present("pi")
    (home / "skills" / "deep" / "SKILL.md").unlink()
    (home / "AGENTS.md").write_text("My own text.\n", encoding="utf-8")
    assert presence.is_present("pi")
    (home / "AGENTS.md").unlink()
    data = json.loads((home / "mcp.json").read_text(encoding="utf-8"))
    data["mcpServers"]["docs"]["args"] = ["--mine"]   # loadout's entry, edited
    (home / "mcp.json").write_text(json.dumps(data), encoding="utf-8")
    assert not presence.is_present("pi")
    data["mcpServers"]["mine"] = {"command": "mine"}
    (home / "mcp.json").write_text(json.dumps(data), encoding="utf-8")
    assert presence.is_present("pi")
    (home / "mcp.json").write_text("[1]", encoding="utf-8")
    assert presence.is_present("pi")


def test_an_entry_the_user_had_first_shows_pi(lo):
    home = harness.pi_home()
    home.mkdir(parents=True)
    kit.manifest(lo, BODY)
    (home / "mcp.json").write_text(json.dumps(
        {"mcpServers": {"docs": {"args": [], "command": "docs-mcp", "env": {}}}}),
        encoding="utf-8")
    assert install.install().code == 0
    assert next(r for r in held()["entries"] if r["kind"] == "pi-mcp")["prior"] is True
    assert presence.is_present("pi")
