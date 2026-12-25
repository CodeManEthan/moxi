"""OpenCode's permission rules: the last rule that matches decides there, so loadout keeps
its rules in an order in which none of its allows or asks undoes a deny."""

from __future__ import annotations

import json
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi_loadout import harness, install, ledger, preview, stores
from moxi_loadout.planner import Scope


@pytest.fixture
def lo(loadout_dir):
    from moxi import config

    kit.configure(loadout_dir)
    config.add_item("moxi", "harnesses", {"name": "opencode",
                                          "skills": "~/.config/opencode/skills",
                                          "agents": "~/.config/opencode/agents"}, by="test")
    return loadout_dir


def items(loadout_dir: Path, *listed: str, **tables: str) -> None:
    """A manifest listing `listed` (every item given when none is named)."""
    names = ", ".join(json.dumps(n) for n in (listed or tables))
    text = f"[user]\npermissions = [{names}]\n"
    for name, table in tables.items():
        text += f'[permissions.{name}]\nharnesses = ["opencode"]\n{table}\n'
    kit.manifest(loadout_dir, text)


def rule(decision: str, *commands: str) -> str:
    shells = ", ".join(f"{{ shell = {json.dumps(c.split())} }}" for c in commands)
    return f"{decision} = [{shells}]\n"


def path() -> Path:
    return harness.settings_file("opencode")


def have(permission: dict) -> None:
    """The person's own `opencode.json`."""
    path().parent.mkdir(parents=True, exist_ok=True)
    path().write_text(json.dumps({"permission": permission}, indent=2) + "\n")


def permission() -> dict:
    return json.loads(path().read_text()).get("permission", {})


def bash() -> list[tuple[str, str]]:
    """The shell rules in the file's order."""
    return list(permission().get("bash", {}).items())


def ok(outcome) -> None:
    assert outcome.code == 0, outcome.text()


def states(outcome) -> set[tuple[str, str]]:
    return {(r.name, r.state) for r in outcome.rows if r.harness == "opencode"}


def backups() -> int:
    found = stores.backups_dir() / "opencode"
    return len(list(found.iterdir())) if found.is_dir() else 0


def records() -> list[tuple[str, list, object, bool]]:
    return [(r["item"], r["key"], r["written"], r["prior"]) for r in ledger.read()["entries"]
            if r["kind"] == "opencode-permission"]


def older(rules: dict, *, prior=()) -> None:
    """The file and the ledger as an older loadout left them: `rules`, `{item: {pattern:
    decision}}`, each pattern a prefix with a bare star, written in that order."""
    shell = {k: v for table in rules.values() for k, v in table.items()}
    have({"bash": shell})
    data = ledger.read()
    data["entries"] = [
        {"item": f"permissions:{name}", "harness": "opencode", "file": str(path()),
         "kind": "opencode-permission", "key": ["permission", "bash", k], "written": v,
         "prior": k in prior} for name, table in rules.items() for k, v in table.items()]
    ledger.write(data)


# -- the prefix: `curl *`, in place of an older loadout's `curl*` ----------------------------

def test_an_older_prefix_is_swapped_for_one_that_matches_only_its_command(lo):
    items(lo, net=rule("deny", "curl"), git=rule("allow", "git status"))
    older({"net": {"curl*": "deny"}, "git": {"git status*": "allow"}})
    out = install.status()
    assert states(out) == {("net", "stale"), ("git", "stale")}
    assert len(out.rows) == 2
    assert any("curl*" in r.reason and "curl *" in r.reason for r in out.rows)
    ok(install.install())
    assert dict(bash()) == {"curl *": "deny", "git status *": "allow"}
    assert {(i, k[-1], p) for i, k, _, p in records()} == {
        ("permissions:net", "curl *", False), ("permissions:git", "git status *", False)}
    ok(install.status())
    kept = backups()
    ok(install.install())
    assert backups() == kept
    items(lo, "none", none="")
    ok(install.install())
    assert permission() == {} and records() == []


def test_an_edited_older_prefix_stays_alone_until_replace(lo):
    items(lo, net=rule("deny", "curl"))
    older({"net": {"curl*": "deny"}})
    have({"bash": {"curl*": "ask"}})
    before = path().read_bytes()
    out = install.install()
    assert out.code == 3 and states(out) == {("net", "modified")}
    assert path().read_bytes() == before
    shown = preview.replace_preview("permissions:net@opencode", "user")
    out = install.install(replace=["permissions:net@opencode"])
    ok(out)
    assert bash() == [("curl *", "deny")]
    assert [Path(k["copy"]).read_bytes() for k in out.kept] == [before]
    assert '+      "curl *": "deny"' in shown["diff"] and '-      "curl*"' in shown["diff"]


def test_a_new_item_waits_beside_another_items_edited_older_prefix(lo):
    items(lo, new=rule("deny", "curl"), net=rule("deny", "curl"))
    older({"net": {"curl*": "deny"}})
    have({"bash": {"curl*": "ask"}})
    out = install.install()
    assert states(out) == {("new", "modified"), ("net", "modified")}
    assert bash() == [("curl*", "ask")]


def test_an_older_prefix_the_person_had_first_stays_theirs(lo):
    items(lo, net=rule("deny", "curl"))
    older({"net": {"curl*": "deny"}}, prior=["curl*"])
    ok(install.install())
    assert dict(bash()) == {"curl*": "deny", "curl *": "deny"}
    items(lo, "none", none="")
    ok(install.install())
    assert bash() == [("curl*", "deny")]


def test_an_older_prefix_beside_the_persons_own_new_one_goes(lo):
    items(lo, net=rule("deny", "curl"))
    older({"net": {"curl*": "deny"}})
    have({"bash": {"curl*": "deny", "curl *": "deny"}})
    ok(install.install())
    assert bash() == [("curl *", "deny")]
    items(lo, "none", none="")
    ok(install.install())
    assert bash() == [("curl *", "deny")]


def test_an_older_deny_stands_while_the_person_decides_its_new_key_otherwise(lo):
    items(lo, net=rule("deny", "curl"))
    older({"net": {"curl*": "deny"}})
    have({"bash": {"curl *": "allow", "curl*": "deny"}})
    out = install.install()
    assert states(out) == {("net", "blocked")}
    assert bash() == [("curl *", "allow"), ("curl*", "deny")]
    ok(install.install(replace=["permissions:net@opencode"]))
    assert bash() == [("curl *", "deny")]


def test_an_older_prefix_two_items_share_is_swapped_by_either_ones_scope(lo):
    both = {"a": rule("deny", "curl"), "b": rule("deny", "curl")}
    items(lo, **both)
    older({"a": {"curl*": "deny"}, "b": {"curl*": "deny"}})
    ok(install.install(Scope(item=("permissions", "b"))))
    assert bash() == [("curl *", "deny")]
    ok(install.install())
    assert {(i, k[-1], p) for i, k, _, p in records()} == {
        ("permissions:a", "curl *", False), ("permissions:b", "curl *", False)}
    items(lo, "b", **both)
    ok(install.install(Scope(item=("permissions", "a"))))
    assert bash() == [("curl *", "deny")]


@pytest.mark.parametrize("scope", [Scope(), Scope(item=("permissions", "a"))])
def test_a_dropped_items_older_prefix_stays_for_another_item_that_wants_it(lo, scope):
    items(lo, "b", a=rule("deny", "curl"), b=rule("deny", "curl"))
    older({"a": {"curl*": "deny"}})
    ok(install.install(scope))
    assert [v for _, v in bash()] == ["deny"]
    ok(install.install())
    assert bash() == [("curl *", "deny")]
    assert [(i, k[-1], p) for i, k, _, p in records()] == [("permissions:b", "curl *", False)]
