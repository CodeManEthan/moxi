"""OpenCode's permission rules: the last rule that matches decides there, so loadout keeps
its rules in an order in which the stricter of two rules for one command holds."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi_loadout import (entries, harness, install, ledger, manifest, opencode_rules, preview,
                          settings, stores, teardown)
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


def test_a_pattern_written_out_in_the_opencode_key_is_left_as_it_is(lo):
    items(lo, net=rule("deny", "wget") + '[permissions.net.opencode.bash]\n"curl*" = "deny"\n')
    ok(install.install())
    assert dict(bash()) == {"wget *": "deny", "curl*": "deny"}
    ok(install.status())


def test_an_older_prefix_goes_when_another_items_own_pattern_leads(lo):
    items(lo, a='[permissions.a.opencode]\nbash = { "curl *" = "deny" }\n',
          b=rule("deny", "curl"))
    older({"b": {"curl*": "deny"}})
    ok(install.install(Scope(item=("permissions", "b"))))
    ok(install.install())
    assert bash() == [("curl *", "deny")]


# -- the order ---------------------------------------------------------------------------------

def decides(command: str, tool: str = "bash") -> str | None:
    """What OpenCode makes of `command` by the file: the last rule that matches."""
    found = None
    for name, value in permission().items():
        if not matches(name, tool):
            continue
        for pattern, action in (value if isinstance(value, dict) else {"*": value}).items():
            if matches(pattern, command):
                found = action
    return found


def matches(pattern: str, text: str) -> bool:
    parts = "".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern)
    if pattern.endswith(" *"):
        parts = parts[:-len(re.escape(" ") + ".*")] + "( .*)?"
    return re.fullmatch(parts, text, re.S) is not None


def test_a_later_items_wider_allow_never_undoes_a_deny(lo):
    items(lo, a=rule("deny", "git push --force") + rule("ask", "git push"),
          b=rule("allow", "git"))
    ok(install.install())
    assert bash() == [("git *", "allow"), ("git push *", "ask"), ("git push --force *", "deny")]
    assert decides("git push --force x") == "deny"
    assert decides("git push") == "ask" and decides("git") == "allow"
    ok(install.status())


def test_an_allow_added_after_the_first_install_goes_before_the_deny(lo):
    items(lo, a=rule("deny", "git push"))
    ok(install.install())
    items(lo, a=rule("deny", "git push") + rule("allow", "git"))
    ok(install.install(Scope(item=("permissions", "a"))))
    assert bash() == [("git *", "allow"), ("git push *", "deny")]


def out_of_order(lo) -> None:
    """Two items, their rules present in an order in which the allow undoes the deny."""
    items(lo, a=rule("deny", "git push"), b=rule("allow", "git"))
    ok(install.install())
    data = json.loads(path().read_text())
    data["permission"]["bash"] = {"git push *": "deny", "git *": "allow"}
    path().write_text(json.dumps(data, indent=2) + "\n")


@pytest.mark.parametrize("scope", [
    Scope(), Scope(item=("permissions", "a")), Scope(item=("permissions", "b")),
    Scope(item=("skill", "none"))], ids=["whole", "deny", "allow", "another"])
def test_a_wrong_order_reads_stale_and_any_install_mends_it(lo, scope):
    out_of_order(lo)
    out = install.status()
    assert out.code == 1 and states(out) == {("a", "stale"), ("b", "stale")}
    assert all("out of order" in r.reason for r in out.rows if r.harness == "opencode")
    before, was, kept = path().read_bytes(), records(), backups()
    dry = install.install(scope, dry_run=True)
    assert "out of order" in "\n".join(dry.text())
    assert path().read_bytes() == before
    out = install.install(scope)
    ok(out)
    assert bash() == [("git *", "allow"), ("git push *", "deny")]
    assert sorted(records(), key=str) == sorted(was, key=str)
    assert backups() == kept + 1
    ok(install.status())
    ok(install.install())
    assert backups() == kept + 1   # a file already right isn't written again


def test_an_older_loadouts_file_is_mended_in_one_install(lo):
    items(lo, a=rule("deny", "git push"), b=rule("allow", "git"))
    older({"a": {"git push*": "deny"}, "b": {"git*": "allow"}})
    assert states(install.status()) == {("a", "stale"), ("b", "stale")}
    ok(install.install())
    assert bash() == [("git *", "allow"), ("git push *", "deny")]
    ok(install.status())


def test_a_scoped_install_orders_an_older_file_with_another_items_older_keys(lo):
    items(lo, a=rule("deny", "git push"), b=rule("allow", "git"))
    older({"a": {"git push*": "deny"}, "b": {"git*": "allow"}})
    ok(install.install(Scope(item=("permissions", "a"))))
    assert bash() == [("git*", "allow"), ("git push *", "deny")]


@pytest.mark.parametrize("mine, then", [
    ({"*": "ask", "x": "allow", "y": "deny"}, ["*", "A", "x", "y", "K", "D"]),
    ({"x": "allow", "*": "ask", "y": "deny"}, ["x", "*", "A", "y", "K", "D"]),
    ({"x": "allow", "y": "deny"}, ["A", "x", "y", "K", "D"]),
    ({"x": "allow", "*": "deny"}, ["x", "*", "A", "K", "D"]),
], ids=["star first", "star in the middle", "no star", "star last"])
def test_the_persons_entries_keep_their_order_around_loadouts(lo, mine, then):
    have({"bash": mine})
    items(lo, a=rule("deny", "D") + rule("ask", "K") + rule("allow", "A"))
    ok(install.install())
    assert [k.removesuffix(" *") for k, _ in bash()] == then
    assert {k: v for k, v in bash() if k in mine} == mine
    items(lo, "none", none="")
    ok(install.install())
    assert bash() == list(mine.items())


@pytest.mark.parametrize("before", [True, False])
def test_the_persons_own_ask_holds_against_loadouts_allow(lo, before):
    items(lo, git=rule("allow", "git"))
    if before:
        have({"bash": {"git push *": "ask"}})
    ok(install.install())
    if not before:
        have({"bash": {"git push *": "ask", "git *": "allow"}})
        assert states(install.status()) == {("git", "stale")}
        ok(install.install())
    assert bash() == [("git *", "allow"), ("git push *", "ask")]
    assert decides("git push") == "ask" and decides("git status") == "allow"


@pytest.mark.parametrize("decision", ["ask", "deny"])
def test_a_rule_the_person_had_stays_in_its_place_and_is_named(lo, decision):
    mine = [("git push *", decision), ("git *", "allow")]
    have({"bash": dict(mine)})
    items(lo, a=rule(decision, "git push"))
    for out in (install.install(), install.status()):
        ok(out)
        [note] = named(out)
        assert f'"git push *": "{decision}" in bash' in note
        assert 'your "git *": "allow" in bash' in note and str(path()) in note
    assert bash() == mine
    assert [p for *_, p in records()] == [True]
    items(lo, "none", none="")
    ok(install.install())
    assert bash() == mine


@pytest.mark.parametrize("decision", ["allow", "ask"])
def test_an_allow_or_ask_the_person_had_stays_where_it_is(lo, decision):
    have({"bash": {"x": "deny", "git *": decision}})
    items(lo, a=rule(decision, "git") + rule("deny", "git push"))
    ok(install.install())
    assert bash() == [("x", "deny"), ("git *", decision), ("git push *", "deny")]
    ok(install.status())


def test_dropping_an_item_leaves_the_others_and_the_order(lo):
    tables = {"a": rule("deny", "git push") + rule("allow", "ls"), "b": rule("allow", "git"),
              "c": rule("ask", "git tag")}
    have({"bash": {"*": "ask", "mine": "deny"}})
    items(lo, **tables)
    ok(install.install())
    items(lo, "a", "c", **tables)
    ok(install.install(Scope(item=("permissions", "b"))))
    assert bash() == [("*", "ask"), ("ls *", "allow"), ("mine", "deny"),
                      ("git tag *", "ask"), ("git push *", "deny")]
    ok(install.status())


def test_uninstall_leaves_the_persons_entries_in_their_order(lo):
    mine = {"x": "allow", "*": "ask", "git push *": "deny"}
    have({"bash": mine, "webfetch": "ask"})
    items(lo, a=rule("deny", "git push", "curl") + rule("allow", "git"))
    ok(install.install())
    assert teardown.teardown(say=lambda _: None) == 0
    assert bash() == list(mine.items())
    assert permission()["webfetch"] == "ask"


# -- two items and one key ------------------------------------------------------------------------

@pytest.mark.parametrize("first", ["a", "b"])
def test_of_two_rules_for_one_command_the_stricter_is_written(lo, first):
    tables = {"a": rule("allow", "curl"), "b": rule("deny", "curl")}
    items(lo, *sorted(tables, reverse=first == "b"), **tables)
    out = install.install()
    assert out.code == 3 and states(out) == {("a", "blocked"), ("b", "ok")}
    assert bash() == [("curl *", "deny")]


@pytest.mark.parametrize("scope", [Scope(), Scope(item=("permissions", "b"))])
def test_a_deny_takes_the_place_of_another_items_allow_and_gives_it_back(lo, scope):
    tables = {"a": rule("allow", "curl"), "b": rule("deny", "curl")}
    items(lo, "a", **tables)
    ok(install.install())
    items(lo, "a", "b", **tables)
    install.install(scope)
    assert bash() == [("curl *", "deny")]
    assert states(install.status()) == {("a", "blocked"), ("b", "ok")}
    items(lo, "a", **tables)
    ok(install.install())
    assert bash() == [("curl *", "allow")]
    ok(install.status())
    assert len(records()) == 1


# -- an item's own `opencode` key -------------------------------------------------------------------

def native(text: str) -> str:
    return f"opencode = {{ {text} }}\n"


def test_an_items_own_bash_table_stands_beside_other_items_rules(lo):
    have({"bash": {"mine": "ask"}})
    items(lo, a=rule("deny", "git push"),
          b=native('bash = { "*" = "ask", "git *" = "allow", "rm *" = "deny" }'))
    ok(install.install())
    assert bash() == [("*", "ask"), ("git *", "allow"), ("mine", "ask"), ("git push *", "deny"),
                      ("rm *", "deny")]
    ok(install.status())
    items(lo, "none", none="")
    ok(install.install())
    assert bash() == [("mine", "ask")]


@pytest.mark.parametrize("listed", [("a", "b"), ("b", "a")])
def test_an_items_one_action_for_bash_is_its_star(lo, listed):
    items(lo, *listed, a=rule("deny", "git push"), b=native('bash = "allow"'))
    ok(install.install())
    assert bash() == [("*", "allow"), ("git push *", "deny")]


@pytest.mark.parametrize("table", ['"ask"', '{ "git *" = "allow", "rm *" = "deny" }'])
def test_a_whole_table_an_older_loadout_recorded_is_kept_by_pattern(lo, table):
    items(lo, b=native(f"bash = {table}"))
    ok(install.install())
    rules = dict(bash())
    value = "ask" if table == '"ask"' else rules
    have({"bash": value})
    data = ledger.read()
    [first] = [r for r in data["entries"] if r["key"][-1] in ("*", "git *")]
    data["entries"] = [{**first, "key": ["permission", "bash"], "written": value}]
    ledger.write(data)
    before = path().read_bytes()
    ok(install.status())
    ok(install.install())
    assert path().read_bytes() == before
    assert {k[-1] for _, k, _, _ in records()} == set(rules)
    items(lo, a=rule("deny", "git push"), b=native(f"bash = {table}"))
    ok(install.install())
    assert dict(bash()) == {**rules, "git push *": "deny"}
    assert decides("git push") == "deny"
    items(lo, "none", none="")
    ok(install.install())
    assert permission() == {}


def test_an_exception_holds_when_the_person_writes_both_and_the_item_drops_the_deny(lo):
    items(lo, a=rule("deny", "git push", "rm") + rule("allow", "git"))
    ok(install.install())
    items(lo, a=rule("deny", "rm") + rule("allow", "git"))
    ok(install.install())
    mine = {"git push *": "deny", "git push origin *": "allow"}
    have({"bash": {**permission()["bash"], **mine}})
    ok(install.install())
    ok(install.status())
    assert [(k, v) for k, v in bash() if k in mine] == list(mine.items())
    assert decides("git push origin x") == "allow" and decides("git push --force") == "deny"
    assert decides("rm x") == "deny"


def test_the_persons_one_action_for_bash_equal_to_an_items_stays_as_written(lo):
    have({"bash": "ask"})
    before = path().read_bytes()
    items(lo, b=native('bash = "ask"'))
    ok(install.install())
    items(lo, "none", none="")
    ok(install.install())
    assert path().read_bytes() == before and records() == []


def test_an_items_own_star_goes_before_bash_and_undoes_no_deny(lo):
    have({"webfetch": "deny", "bash": {"mine": "deny"}})
    items(lo, a=rule("deny", "git push"), b=native('"*" = "allow", edit = "ask"'))
    ok(install.install())
    assert list(permission()) == ["*", "webfetch", "bash", "edit"]
    assert decides("git push") == decides("mine") == decides("x", "webfetch") == "deny"
    data = json.loads(path().read_text())
    data["permission"]["*"] = data["permission"].pop("*")
    path().write_text(json.dumps(data))
    assert ("b", "stale") in states(install.status())
    ok(install.install())
    assert next(iter(permission())) == "*"


@pytest.mark.parametrize("listed", [("a", "b"), ("b", "a")])
def test_of_two_tables_where_neither_is_the_stricter_the_standing_one_stays(lo, listed):
    tables = {"a": native('webfetch = { "*" = "allow", "https://evil*" = "deny" }'),
              "b": native('webfetch = { "*" = "ask", "https://a*" = "deny" }')}
    items(lo, "a", **tables)
    ok(install.install())
    before = path().read_bytes()
    items(lo, *listed, **tables)
    for _ in range(2):
        out = install.install()
        assert out.code == 3 and states(out) == {("a", "ok"), ("b", "blocked")}
        assert path().read_bytes() == before
    assert decides("https://evil.example", "webfetch") == "deny"


# -- a rule that a later, laxer one overrules -----------------------------------------------------------

def named(outcome) -> list[str]:
    """What names a rule which doesn't hold in full: its `partly` row, else a note."""
    rows = [r for r in outcome.rows if r.state == "partly"]
    assert all(r.mendable and r.code == 0 for r in rows)
    notes = [n for n in outcome.notes if "doesn't hold in full" in n]
    assert not any(r.reason in n for r in rows for n in notes)
    return [f"{r.target}: {r.reason}" for r in rows] + notes


@pytest.mark.parametrize("wide", ["*", "b*", "?ash"])
def test_the_persons_wildcard_after_bash_is_left_and_named(lo, wide):
    have({"bash": {"mine": "deny"}, wide: "allow"})
    items(lo, a=rule("deny", "git push"))
    for out in (install.install(), install.status()):
        ok(out)
        [note] = named(out)
        assert str(path()) in note and '"git push *": "deny" in bash' in note
        assert f'your "{wide}": "allow"' in note
    assert list(permission()) == ["bash", wide]
    have({wide: "allow", "bash": {"mine": "deny"}})
    assert not named(install.install())


def test_a_rule_under_a_stricter_one_is_not_named(lo):
    have({"bash": {"curl *": "deny"}, "b*": "ask"})
    items(lo, a=rule("allow", "git") + rule("ask", "curl"), b=rule("deny", "git push"),
          c=native('"*" = "ask"'))
    out = install.install()
    [note] = named(out)   # the deny, under the person's later ask
    assert '"git push *": "deny"' in note


@pytest.mark.parametrize("listed", [("a", "b"), ("b", "a")])
def test_a_table_of_several_actions_under_another_items_wildcard_is_named(lo, listed):
    items(lo, *listed, b=native('"web*" = "ask"'),
          a=native('webfetch = { "*" = "allow", "https://evil*" = "deny" }'))
    out = install.install()
    ok(out)
    assert decides("https://evil.example", "webfetch") == "deny"
    [note] = named(out)
    assert '"web*": "ask"' in note and '"*": "allow" in webfetch' in note
    assert "your" not in note
    assert named(install.status()) == [note]


def test_a_rule_overruled_reads_partly_until_the_person_mends_it(lo):
    have({"bash": {"mine": "deny"}, "b*": "allow"})
    items(lo, a=rule("deny", "git push") + rule("allow", "ls"))
    [missing] = [n for n in install.status().notes if "doesn't hold in full" in n]
    assert '"git push *": "deny"' in missing   # said before it is written, too
    first = install.install()
    assert states(first) == states(install.install()) == {("a", "partly"), ("a", "ok")}
    out = install.status()
    ok(out)
    [row] = [r for r in out.rows if r.state == "partly"]
    assert row.mendable and "git push" in row.reason and "move yours above it" in row.reason
    assert row.as_json()["mendable"] and "partly" in "\n".join(out.text())
    now = permission()
    have({"b*": now["b*"], "bash": now["bash"]})
    assert states(install.status()) == {("a", "ok")}


def test_what_wins_over_partly_is_still_named(lo):
    have({"bash": {"mine": "deny"}, "b*": "allow"})
    items(lo, a=rule("deny", "git push"), b=rule("deny", "curl"))
    ok(install.install())
    now = permission()
    now["bash"]["git push *"] = "ask"
    have(now)
    out = install.status()
    assert states(out) == {("a", "modified"), ("b", "partly")}
    assert not any(r.mendable for r in out.rows if r.state != "partly")
    # A run in another item's scope shows no row for `b`, so a note says it.
    out = install.status(Scope(item=("permissions", "a")))
    assert [n for n in out.notes if '"curl *": "deny" in bash doesn\'t hold in full' in n]


def test_a_table_in_another_order_than_its_items_reads_stale(lo):
    items(lo, a=native('edit = { "*" = "allow", "*.env" = "deny" }'))
    ok(install.install())
    assert states(install.status()) == {("a", "ok")}
    have({"edit": {"*.env": "deny", "*": "allow"}})
    out = install.status()
    assert states(out) == {("a", "stale")} and out.code == 1
    assert "out of order" in out.rows[0].reason
    ok(install.install())
    assert list(permission()["edit"]) == ["*", "*.env"]
    assert states(install.status()) == {("a", "ok")}
    before = path().read_bytes()
    ok(install.install())
    assert path().read_bytes() == before
    # The item's own order changed: what stands is no longer what it asks for.
    items(lo, a=native('edit = { "*.env" = "deny", "*" = "allow" }'))
    assert states(install.status()) == {("a", "stale")}


def test_an_items_own_later_laxer_entry_reads_partly_and_is_not_sorted(lo):
    items(lo, a=native('edit = { "src/*" = "deny", "src/gen/*" = "allow" }'),
          b=native('read = { "*" = "ask", "docs/*" = "allow" }'))
    for out in (install.install(), install.status()):
        ok(out)
        assert states(out) == {("a", "partly"), ("b", "ok")}   # `"*"` is the base
        [line] = named(out)
        assert '"src/*": "deny" in edit' in line and '"src/gen/*": "allow" in edit' in line
        assert "your" not in line and "last in its item" in line
    assert list(permission()["edit"]) == ["src/*", "src/gen/*"]


def test_a_table_the_person_had_first_keeps_its_order(lo):
    have({"edit": {"*.env": "deny", "*": "allow"}})
    items(lo, a=native('edit = { "*" = "allow", "*.env" = "deny" }'))
    before = path().read_bytes()
    out = install.install()
    assert states(out) == states(install.status()) == {("a", "partly")}
    [line] = named(out)
    assert 'your "*": "allow" in edit' in line
    assert path().read_bytes() == before


# -- the person's limits and allows -------------------------------------------------------------------

def test_an_ask_holds_against_the_persons_wider_allow(lo):
    have({"bash": {"git *": "allow", "git push *": "ask"}})
    data = ledger.read()
    data["entries"] = [
        {"item": "permissions:a", "harness": "opencode", "file": str(path()),
         "kind": "opencode-permission", "key": ["permission", "bash", "git push *"],
         "written": "ask", "prior": False}]
    ledger.write(data)
    items(lo, a=rule("ask", "git push"))
    before = path().read_bytes()
    ok(install.status())
    ok(install.install())
    assert path().read_bytes() == before
    assert decides("git push") == "ask" and decides("git status") == "allow"


def test_an_ask_goes_between_the_persons_allow_and_deny(lo):
    have({"bash": {"git *": "allow", "git push --force *": "deny", "x": "ask"}})
    items(lo, a=rule("ask", "git push"))
    out = install.install()
    ok(out)
    assert [k for k, _ in bash()] == ["git *", "git push *", "git push --force *", "x"]
    assert not named(out)


def test_an_ask_with_no_place_that_fits_lifts_nothing_and_is_named(lo):
    have({"bash": {"git push --force *": "deny", "git *": "allow"}})
    items(lo, a=rule("ask", "git push"))
    out = install.install()
    ok(out)
    assert bash()[0] == ("git push *", "ask")
    [note] = named(out)
    assert '"git push *": "ask"' in note and 'your "git *": "allow"' in note


@pytest.mark.parametrize("wide, decision", [("ba*", "deny"), ("*h", "ask")])
def test_a_bash_loadout_adds_goes_before_the_persons_limit_on_it(lo, wide, decision):
    have({"edit": "ask", wide: decision, "web*": "deny"})
    items(lo, a=rule("allow", "git") + rule(decision, "curl"))
    ok(install.install())
    assert list(permission()) == ["edit", "bash", wide, "web*"]
    assert decides("git status") == decision
    ok(install.status())
    data = json.loads(path().read_text())
    data["permission"]["bash"] = data["permission"].pop("bash")
    path().write_text(json.dumps(data))
    assert states(install.status()) == {("a", "stale")}
    ok(install.install())
    assert list(permission()) == ["edit", "bash", wide, "web*"]
    items(lo, "none", none="")
    ok(install.install())
    assert permission() == {"edit": "ask", wide: decision, "web*": "deny"}


@pytest.mark.parametrize("there", [False, True], ids=["new", "written by an older loadout"])
def test_no_allow_goes_into_the_persons_bash_under_their_wildcard_deny(lo, there):
    mine = {"ba*": "deny", "bash": {"ls *": "allow"}}
    have(mine)
    if there:
        older({"a": {"git status *": "allow"}})
        have({"ba*": "deny", "bash": {"ls *": "allow", "git status *": "allow"}})
    items(lo, a=rule("allow", "git status"), b=rule("deny", "ls -R"))
    out = install.install()
    assert out.code == 3
    [row] = [r for r in out.rows if r.state == "blocked"]
    assert row.name == "a" and '"ba*": "deny"' in row.reason and not row.replaceable
    assert permission() == {"ba*": "deny", "bash": {"ls *": "allow", "ls -R *": "deny"}}
    assert decides("git status") == "deny"
    assert {i for i, *_ in records()} == {"permissions:b"}
    assert states(install.status()) == {("a", "blocked"), ("b", "ok")}
    before = path().read_bytes()
    install.install(replace=["permissions:a@opencode"])
    assert path().read_bytes() == before


def test_an_ask_already_under_the_persons_wildcard_deny_stays(lo):
    older({"a": {"git push *": "ask"}})
    have({"ba*": "deny", "bash": {ORIGIN: "allow", "git push *": "ask"}})
    items(lo, a=rule("ask", "git push"))
    assert states(install.install()) == {("a", "blocked")}
    assert decides("git push") == "ask"
    have({**permission(), "*h": "allow"})
    [note] = named(install.install())
    assert '"git push *": "ask"' in note and 'your "*h": "allow"' in note


PUSH, ORIGIN = ("ask", "git push"), "git push origin *"


@pytest.mark.parametrize("wide", ["ba*", "*h"])
@pytest.mark.parametrize("limit, mine, listed, gives", [
    ("deny", {"*": "allow"}, PUSH, {"git push x": "ask", "ls": "allow"}),
    ("deny", {"git *": "allow"}, PUSH, {"git push": "ask", "git x": "allow", "ls": "deny"}),
    ("deny", {"*push*": "allow"}, PUSH, {"git push": "ask", "git": "deny"}),
    ("deny", {"git *": "allow"}, ("allow", "git status"), {"git status": "allow", "ls": "deny"}),
    ("deny", {"git *": "ask"}, ("allow", "git status"), {"git status": "ask", "ls": "deny"}),
    ("ask", {"*": "ask"}, ("allow", "ls"), {"ls": "allow", "rm": "ask"}),
    ("ask", {"?s *": "allow"}, ("allow", "ls"), {"ls x": "allow", "rm": "ask"})])
def test_a_rule_the_persons_own_entry_covers_is_written_after_their_wildcard(
        lo, wide, limit, mine, listed, gives):
    have({wide: limit, "bash": mine})
    items(lo, a=rule(*listed))
    out = install.install()
    ok(out)
    assert {c: decides(c) for c in gives} == gives and not named(out)
    assert dict(bash()) == {**mine, f"{listed[1]} *": listed[0]}
    assert list(permission()) == [wide, "bash"]
    ok(install.status())
    items(lo, "none", none="")
    ok(install.install())
    assert permission() == {wide: limit, "bash": mine}


@pytest.mark.parametrize("wide", ["ba*", "*h"])
@pytest.mark.parametrize("limit, mine, listed, command", [
    ("deny", {ORIGIN: "allow"}, PUSH, "git push"), ("deny", {"ls *": "allow"}, PUSH, "git push"),
    ("deny", {ORIGIN: "allow", "git push": "allow"}, PUSH, "git push x"),
    ("ask", {"ls -l *": "allow"}, ("allow", "ls"), "ls")])
def test_a_rule_the_persons_entries_cover_in_part_waits_until_they_write_it(
        lo, wide, limit, mine, listed, command):
    have({wide: limit, "bash": mine})
    items(lo, a=rule(*listed))
    out = install.install()
    waits_for(out, "a", f'your "{wide}": "{limit}"')
    assert permission() == {wide: limit, "bash": mine} and decides(command) == limit
    assert "write it into your bash yourself" in out.rows[0].reason
    have({wide: limit, "bash": {f"{listed[1]} *": listed[0], **mine}})
    ok(install.install())
    ok(install.status())
    assert decides(command) == listed[0]


@pytest.mark.parametrize("last, state", [
    ({"*h": "allow"}, "partly"), ({"*": "ask"}, "ok"), ({"*h": {"git *": "ask"}}, "ok"),
    ({"web*": "allow"}, "blocked"), ({"*h": {"git push x": "ask"}}, "blocked")])
def test_a_wildcard_that_a_later_one_of_the_persons_decides_over_holds_nothing_back(
        lo, last, state):
    mine = {"ba*": "deny", "bash": {"ls *": "allow"}, **last}
    have(mine)
    was = decides("git push")
    items(lo, a=rule(*PUSH))
    out = install.install()
    assert states(out) == {("a", state)} and decides("git push") == was
    assert len(named(out)) == (last == {"*h": "allow"})
    assert (permission() == mine) == (state == "blocked")


@pytest.mark.parametrize("star", ["a", "b"])
def test_an_items_own_star_covers_nothing_for_the_person(lo, star):
    mine = {"ba*": "deny", "bash": {"ls *": "allow"}}
    have(mine)
    text = {"a": rule(*PUSH), "b": ""}
    text[star] += native('bash = { "*" = "allow" }')
    items(lo, **text)
    assert install.install().code == 3
    assert permission() == mine and decides("git push") == "deny"


# -- an allow and a limit that need `bash` on different sides of a wildcard --------------------------------

RM, LS = ("rm *", "deny"), ("ls *", "allow")


def waits_for(outcome, name: str, wildcard: str) -> None:
    """Item `name` reads `blocked`, naming `wildcard`, and offers no Replace."""
    [row] = [r for r in outcome.rows if r.state == "blocked"]
    assert row.name == name and wildcard in row.reason and not row.replaceable


@pytest.mark.parametrize("mine", [
    {"ba*": "ask"}, {"ba*": "ask", "*h": "deny"}, {"*h": "deny", "ba*": "ask"},
    {"ba*": "allow", "*h": "ask"}], ids=lambda m: " ".join(m.values()))
@pytest.mark.parametrize("first", [("a",), ("b",), ()], ids=["deny", "allow", "both"])
def test_an_allow_that_would_cost_a_deny_its_place_is_not_written(lo, mine, first):
    have(mine)
    tables = {"a": rule("deny", "rm"), "b": rule("allow", "ls")}
    if first:
        items(lo, *first, **tables)
        ok(install.install())
    items(lo, **tables)
    out = install.install()
    assert out.code == 3
    [wildcard] = [k for k, v in mine.items() if v == "ask"]
    if list(mine.values()) == ["ask", "deny"]:
        wildcard = "*h"   # the nearest above bash
    waits_for(out, "b", f'your "{wildcard}": "{mine[wildcard]}"')
    assert permission() == {**mine, "bash": dict([RM])} and list(permission())[-1] == "bash"
    assert decides("rm x") == "deny" and not named(out)
    assert {i for i, *_ in records()} == {"permissions:a"}
    assert states(install.status()) == {("a", "ok"), ("b", "blocked")}
    before = path().read_bytes()
    install.install(replace=["permissions:b@opencode"])
    assert path().read_bytes() == before
    items(lo, "b", **tables)   # without the deny the allow has its place
    ok(install.install())
    assert bash() == [LS] and decides("ls") != "allow"


def test_an_allow_and_a_deny_both_stand_after_a_wildcard_the_person_lifts_again(lo):
    have({"*h": "ask", "ba*": "allow"})
    tables = {"a": rule("deny", "rm"), "b": rule("allow", "ls")}
    items(lo, "a", **tables)
    ok(install.install())
    items(lo, **tables)
    ok(install.install())
    assert list(permission()) == ["*h", "ba*", "bash"] and bash() == [LS, RM]
    assert decides("rm x") == "deny"


@pytest.mark.parametrize("decision", ["ask", "deny"])
def test_an_ask_stands_after_the_persons_wildcard_deny_they_lift_again(lo, decision):
    have({"ba*": "deny", "*h": "allow"})
    items(lo, a=rule(decision, "rm"), b=rule("ask", "ls"))
    out = install.install()
    ok(out)
    assert decides("rm x") == decision and decides("ls") == "ask" and not named(out)


def test_a_deny_under_the_persons_own_star_is_no_limit_for_a_wildcard(lo):
    mine = {"*push*": "deny", "*": "ask", "curl *": "allow"}
    have({"bash": mine})
    items(lo, a=native('"?ash" = "ask"'))
    ok(install.install())
    assert list(permission()) == ["bash", "?ash"] and bash() == list(mine.items())
    assert decides("curl") == decides("git push") == "ask"


def before_the_wildcard(lo) -> dict[str, str]:
    """The file as an earlier loadout left it: `bash` moved up by its allow."""
    tables = {"a": rule("deny", "rm"), "b": rule("allow", "ls")}
    items(lo, **tables)
    older({"b": dict([LS]), "a": dict([RM])})
    have({"bash": dict([LS, RM]), "ba*": "ask"})
    return tables


def test_a_bash_put_before_the_wildcard_earlier_reads_stale_and_is_mended(lo):
    before_the_wildcard(lo)
    out = install.status()
    assert ("a", "stale") in states(out) and ("b", "blocked") in states(out)
    install.install()
    assert permission() == {"ba*": "ask", "bash": dict([RM])}
    assert list(permission()) == ["ba*", "bash"] and decides("rm x") == "deny"
    assert states(install.status()) == {("a", "ok"), ("b", "blocked")}


def test_a_scoped_install_holds_back_only_its_own_items_allow(lo):
    tables = before_the_wildcard(lo)
    before = path().read_bytes()
    out = install.install(Scope(item=("permissions", "a")))
    ok(out)
    assert path().read_bytes() == before and '"rm *": "deny"' in named(out)[0]
    install.install(Scope(item=("permissions", "b")))
    assert list(permission()) == ["ba*", "bash"] and bash() == [RM]
    items(lo, "a", "c", **tables, c=rule("allow", "ls"))
    out = install.install(Scope(item=("permissions", "c")))
    waits_for(out, "c", 'your "ba*": "ask"')
    assert bash() == [RM]


@pytest.mark.parametrize("mine", [{}, {"bash": {"cat *": "ask"}}], ids=["own", "the person's"])
def test_an_allow_lifts_no_wildcard_another_item_brings(lo, mine):
    have(mine)
    tables = {"b": rule("allow", "ls"), "c": native('"ba*" = "ask"'), "a": rule("deny", "rm")}
    items(lo, "b", "c", **tables)
    ok(install.install())
    assert decides("ls") == "ask"
    items(lo, **tables)
    for scope in (Scope(item=("permissions", "a")), Scope()):
        out = install.install(scope)
        assert decides("ls") == "ask"
    waits_for(out, "b", '"ba*": "ask"')
    assert "your" not in out.rows[0].reason
    assert decides("rm x") == "deny" and list(permission()) == ["ba*", "bash"]


def test_a_wildcard_a_scoped_install_adds_overrules_no_deny_that_stands(lo):
    tables = {"a": rule("deny", "rm"), "b": rule("allow", "ls"), "c": native('"ba*" = "ask"')}
    items(lo, "a", "b", **tables)
    ok(install.install())
    items(lo, **tables)
    for _ in range(2):
        out = install.install(Scope(item=("permissions", "c")))
        assert decides("rm x") == "deny" and '"ba*": "ask"' in named(out)[0]
    install.install()
    assert decides("rm x") == "deny" and decides("ls") == "ask"


def test_a_scoped_install_keeps_an_allow_that_an_item_outside_it_also_wrote(lo):
    mine = {"cat *": "ask"}
    have({"bash": mine})
    items(lo, a=rule("allow", "ls"), b=rule("allow", "ls"))
    ok(install.install())
    have({"ba*": "ask", **permission()})
    before = path().read_bytes()
    out = install.install(Scope(item=("permissions", "a")))
    ok(out)
    assert states(out) == {("a", "ok")} and path().read_bytes() == before
    install.install()
    assert states(install.status()) == {("a", "blocked"), ("b", "blocked")}
    assert permission() == {"ba*": "ask", "bash": mine}


def test_an_ask_that_lifts_a_limit_of_another_items_is_written_and_the_limit_named(lo):
    have({"bash": {"rm *": "deny"}})
    items(lo, a=native('"ba*" = { "*" = "ask", "git *" = "deny" }'), b=rule(*PUSH))
    out = install.install()
    ok(out)
    assert list(permission()) == ["ba*", "bash"] and decides("rm x") == "deny"
    assert decides("git push") == "ask" and decides("git x") == "deny"
    [note] = named(out)
    assert '"git *": "deny" in ba*' in note and '"git push *": "ask" in bash' in note


@pytest.mark.parametrize("one, other, meets", [
    ("git *", "git push *", True), ("git *", "git", True), ("git *", "gitk", False),
    ("*push*", "git *", True), ("g?t *", "git push", True), ("a*b", "b*a", False),
    ("a*b", "ab*", True), ("*a", "b*", True), ("", "*", True), ("a", "?", True),
    ("ab", "?", False), ("curl *", "wget *", False), ("a\\b *", "a/b c", True)])
def test_two_patterns_overlap_when_some_text_matches_both(one, other, meets):
    assert opencode_rules.overlap(one, other) is opencode_rules.overlap(other, one) is meets


@pytest.mark.parametrize("one, other, surely", [
    ("*", "git *", True), ("git *", "git push *", True), ("git *", "git", True),
    ("git *", "git *", True), ("git", "git *", False), ("git push *", "git *", False),
    ("*push*", "git push *", True), ("*push *", "git push *", True), ("g?t *", "git *", True),
    ("git *", "g?t *", False), ("g?t", "g*t", False), ("git*", "git *", True),
    ("git *", "git*", False), ("a/*", "a\\b *", True), ("", "*", False), ("*", "", True)])
def test_a_pattern_covers_another_when_it_matches_all_the_other_does(one, other, surely):
    assert opencode_rules.covers(one, other) is surely


# -- the home folder in a pattern ------------------------------------------------------------

@pytest.fixture
def me(lo, tmp_path, monkeypatch) -> str:
    """The home folder of the test, as OpenCode finds it on each system."""
    home = tmp_path / "me"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return str(home)


def filled(pattern: str, me: str) -> str:
    """`pattern` with the home folder where OpenCode 1.19.5 puts it, in a table of a tool."""
    if pattern == "~" or pattern.startswith("~/"):
        return me + pattern[1:]
    return me + pattern[5:] if pattern.startswith("$HOME") else pattern


def reads(me: str, path_there: str, tool: str) -> str | None:
    """What OpenCode makes of `path_there`, in the home folder: the last rule that matches."""
    found, text = None, f"{me}/{path_there}".replace("\\", "/")
    for name, value in permission().items():
        if matches(name, tool):
            for pattern, action in (value if isinstance(value, dict) else {"*": value}).items():
                if matches(filled(pattern, me).replace("\\", "/"), text):
                    found = action
    return found


def table(tool: str, *entries: tuple[str, str]) -> str:
    return native(f"{tool} = {{ " + ", ".join(
        f"{json.dumps(p)} = {json.dumps(a)}" for p, a in entries) + " }")


@pytest.mark.parametrize("given, compared", [
    ("~", "HERE"), ("~/s/*", "HERE/s/*"), ("$HOME", "HERE"), ("$HOME/s/*", "HERE/s/*"),
    ("$HOME\\s", "HERE\\s"), ("$HOMEs", "HEREs"), ("~you/s", "~you/s"), ("~\\s", "~\\s"),
    ("a ~/s", "a ~/s"), ("a $HOME/s", "a $HOME/s"), ("${HOME}/s", "${HOME}/s"), ("*", "*")])
def test_a_pattern_is_compared_with_the_home_filled_in(me, given, compared):
    [found] = opencode_rules.rules({"read": {given: "deny"}})
    assert found.pattern == compared.replace("HERE", me)
    assert found.text == f'"{given}": "deny" in read'
    [shell] = opencode_rules.rules({"bash": {given: "deny"}})
    assert shell.key == ("permission", "bash", given) and shell.pattern == found.pattern
    [whole] = opencode_rules.rules({given: "deny"})   # a tool's name is read as it stands
    assert (whole.tool, whole.pattern) == (given, "*")


@pytest.mark.parametrize("tool, limit, laxer, there", [
    ("read", "$HOME/s/*", "~/s/*", "s/x"), ("read", "~/s/*", "$HOME/s/*", "s/x"),
    ("read", "~/s/*", "HERE/s/*", "s/x"), ("read", "HERE/s/*", "$HOME/s/*", "s/x"),
    ("external_directory", "~/.ssh/*", "HERE/*", ".ssh/x"),
    ("external_directory", "HERE/.ssh/*", "~/*", ".ssh/x")])
def test_a_limit_a_later_spelling_of_the_home_undoes_reads_partly(
        lo, me, tool, limit, laxer, there):
    limit, laxer = limit.replace("HERE", me), laxer.replace("HERE", me)
    items(lo, a=table(tool, (limit, "deny"), (laxer, "allow")))
    for out in (install.install(), install.status()):
        ok(out)
        assert states(out) == {("a", "partly")}
        [line] = named(out)
        assert f'"{limit}": "deny" in {tool}' in line and f'"{laxer}": "allow" in {tool}' in line
    assert list(permission()[tool]) == [limit, laxer]   # written as the item spells them
    assert reads(me, there, tool) == "allow"
    items(lo, a=table(tool, (laxer, "allow"), (limit, "deny")))
    ok(install.install())
    assert states(install.status()) == {("a", "ok")} and reads(me, there, tool) == "deny"


@pytest.mark.parametrize("laxer", ["~you/s/*", "~\\s/*", "/elsewhere/s/*", "$HOMEs/*", "~"])
def test_a_later_pattern_outside_what_the_limit_covers_leaves_it_ok(lo, me, laxer):
    items(lo, a=table("read", ("~/s/*", "deny"), (laxer, "allow")))
    ok(install.install())
    out = install.status()
    assert states(out) == {("a", "ok")} and not named(out)
    assert reads(me, "s/x", "read") == "deny"


def test_an_ask_finds_its_place_between_the_persons_other_spellings(lo, me):
    mine = {f"{me}/bin/x *": "allow", "$HOME/bin/rm *": "deny"}
    have({"bash": mine})
    items(lo, a=table("bash", ("~/bin/*", "ask")))
    ok(install.install())
    assert [k for k, _ in bash()] == [f"{me}/bin/x *", "~/bin/*", "$HOME/bin/rm *"]
    assert states(install.status()) == {("a", "ok")}
    assert reads(me, "bin/x", "bash") == "ask" and reads(me, "bin/rm y", "bash") == "deny"
    items(lo, "none", none="")
    ok(install.install())
    assert permission() == {"bash": mine}


def test_the_persons_own_entry_that_undoes_another_spelling_is_named(lo, me):
    have({"bash": {f"{me}/bin/*": "deny", "$HOME/bin/x *": "allow"}})
    items(lo, a=table("bash", ("~/bin/x *", "ask")))
    out = install.install()
    ok(out)
    [line] = named(out)
    assert '"~/bin/x *": "ask"' in line and 'your "$HOME/bin/x *": "allow"' in line
    assert states(install.status()) == {("a", "partly")}
    assert reads(me, "bin/rm", "bash") == "deny"


def test_the_persons_entry_in_another_spelling_covers_a_rule_after_their_wildcard(lo, me):
    have({"ba*": "deny", "bash": {f"{me}/bin/*": "allow"}})
    items(lo, a=table("bash", ("~/bin/x *", "ask")))
    ok(install.install())
    assert states(install.status()) == {("a", "ok")}
    assert reads(me, "bin/x", "bash") == "ask" and reads(me, "bin/y", "bash") == "allow"


@pytest.mark.parametrize("listed", [("a", "b"), ("b", "a")])
def test_of_two_items_one_pattern_in_two_spellings_the_stricter_holds(lo, me, listed):
    items(lo, *listed, a=table("bash", ("~/bin/x *", "deny")),
          b=table("bash", ("$HOME/bin/x *", "allow")))
    ok(install.install())
    assert bash() == [("$HOME/bin/x *", "allow"), ("~/bin/x *", "deny")]
    assert states(install.status()) == {("a", "ok"), ("b", "ok")}
    assert reads(me, "bin/x", "bash") == "deny"


@pytest.mark.parametrize("theirs, mine, decides_it", [
    ("deny", "ask", "deny"), ("deny", "allow", "deny"), ("ask", "allow", "ask"),
    ("allow", "ask", "ask"), ("allow", "deny", "deny"), ("ask", "deny", "deny")])
def test_beside_the_persons_same_pattern_in_another_spelling_the_stricter_holds(
        lo, me, theirs, mine, decides_it):
    have({"bash": {f"{me}/bin/x *": theirs}})
    items(lo, a=table("bash", ("~/bin/x *", mine)))
    ok(install.install())
    assert dict(bash()) == {f"{me}/bin/x *": theirs, "~/bin/x *": mine}
    assert states(install.status()) == {("a", "ok")}
    assert reads(me, "bin/x", "bash") == decides_it


# -- what a preview shows ------------------------------------------------------------------------------

def test_a_preview_shows_the_order_the_write_makes(lo):
    items(lo, a=rule("deny", "git push"), b=rule("allow", "git"))
    older({"a": {"git push*": "deny"}, "b": {"git*": "allow"}})
    data, machine = ledger.read(), settings.read()
    run = entries.plan(manifest.load(machine.source), machine.source, data)
    for scope in (Scope(item=("permissions", "a")), Scope(item=("skill", "none")), Scope()):
        now, then = entries.preview(run, scope, files=[str(path())])[str(path())]
        assert now == path().read_bytes()
        ok(install.install(scope))
        assert then == path().read_bytes()
        run = entries.plan(manifest.load(machine.source), machine.source, ledger.read())


# -- what the person wrote stays theirs -------------------------------------------------------------------

def edit_curl(action: str) -> bytes:
    """The person's edit of the rule for curl; the file's bytes after it."""
    found = permission()
    found["bash"]["curl *"] = action
    have(found)
    return path().read_bytes()


def test_an_edit_back_to_another_items_older_rule_is_the_persons(lo):
    tables = {"a": rule("deny", "curl"), "b": rule("allow", "curl")}
    items(lo, "b", **tables)
    ok(install.install())
    items(lo, "b", "a", **tables)
    install.install()
    assert records() == [("permissions:a", ["permission", "bash", "curl *"], "deny", False)]
    before = edit_curl("allow")
    assert ("a", "modified") in states(install.status())
    install.install()
    assert path().read_bytes() == before
    out = install.install(replace=["permissions:a@opencode"])
    assert bash() == [("curl *", "deny")] and len(out.kept) == 1


def test_an_edit_back_to_a_dropped_items_rule_is_the_persons(lo):
    tables = {"a": rule("deny", "curl"), "b": rule("allow", "curl")}
    items(lo, "a", **tables)
    ok(install.install())
    items(lo, "b", **tables)
    ok(install.install(Scope(item=("permissions", "b"))))
    assert bash() == [("curl *", "allow")]
    assert records() == [("permissions:b", ["permission", "bash", "curl *"], "allow", False)]
    before = edit_curl("deny")
    out = install.install()
    assert out.code == 3 and states(out) == {("b", "modified")}
    assert path().read_bytes() == before


def test_an_edited_rule_another_item_wants_as_edited_stays_the_persons(lo):
    tables = {"a": rule("deny", "curl"), "b": rule("ask", "curl")}
    items(lo, "a", **tables)
    ok(install.install())
    before = edit_curl("ask")
    items(lo, "b", **tables)
    install.install()
    items(lo, "none", none="")
    install.install()
    assert path().read_bytes() == before


@pytest.mark.parametrize("changed", ["allow", "ask"])
def test_a_rule_the_person_had_first_waits_for_replace_when_the_item_changes(lo, changed):
    have({"bash": {"curl *": "deny"}})
    items(lo, a=rule("deny", "curl"))
    ok(install.install())
    items(lo, a=rule(changed, "curl"))
    before = path().read_bytes()
    out = install.install()
    assert out.code == 3 and states(out) == {("a", "blocked")}
    assert path().read_bytes() == before and out.kept == []
    out = install.install(replace=["permissions:a@opencode"])
    ok(out)
    assert bash() == [("curl *", changed)]
    assert [Path(k["copy"]).read_bytes() for k in out.kept] == [before]


# -- made-up files and items ----------------------------------------------------------------------------

ACTIONS = ("allow", "ask", "deny")
SHELL = ("*", "git *", "git push *", "git push --force *", "*push*", "g?t *", "curl *", "ls *")
WILD = ("*", "ba*", "*h", "web*", "webfetch")
#: Wildcards for `bash` alone, for files where most of them meet a `bash` of loadout's.
FOR_BASH = ("ba*", "*h", "b*", "?ash")
CALLS = [("bash", c) for c in ("git", "git status", "git push", "git push --force x", "got x",
                               "curl", "curl x", "ls", "ls push", "curlish")] \
    + [("webfetch", "https://a.example"), ("webfetch", "https://evil.example")]


def ruling(permission: dict, tool: str, command: str) -> tuple | None:
    """The rule that decides over a call, `(tool pattern, pattern, action)`: the last one
    that matches both."""
    found = None
    for name, value in permission.items():
        for pattern, action in (value if isinstance(value, dict) else {"*": value}).items():
            if matches(name, tool) and matches(pattern, command):
                found = (name, pattern, action)
    return found


def flat(permission: dict) -> list[tuple[tuple, object]]:
    """Each entry's key and value, in the file's order; a `bash` table by its patterns."""
    return [entry for k, v in permission.items() for entry in (
        [(("permission", k, p), a) for p, a in v.items()] if k == "bash"
        else [(("permission", k), v)])]


def some_table(rng) -> dict:
    return {p: rng.choice(ACTIONS) for p in ("*", "https://evil*")}


def some_file(rng, wild) -> dict:
    top = [(k, some_table(rng) if k == "webfetch" and rng.random() < .3 else rng.choice(ACTIONS))
           for k in rng.sample(wild, rng.randint(0, 2))]
    if rng.random() < (.8 if wild is WILD else .2):
        top.append(("bash", {p: rng.choice(ACTIONS)
                             for p in rng.sample(SHELL, rng.randint(1, 4))}))
    rng.shuffle(top)
    return dict(top)


def some_item(rng, wild) -> str:
    commands = rng.sample(("git", "git push", "git push --force", "curl", "ls"), 3)
    by: dict[str, list] = {}
    for command in commands[:rng.randint(1, 3)]:
        by.setdefault(rng.choice(ACTIONS), []).append(command)
    text = "".join(rule(decision, *found) for decision, found in by.items())
    own = []
    if rng.random() < .3:
        own.append(f'"{rng.choice(wild)}" = "{rng.choice(ACTIONS)}"')
    if rng.random() < .3:
        own.append(f'bash = {{ "{rng.choice(SHELL)}" = "{rng.choice(ACTIONS)}" }}')
    if rng.random() < .3 and not any("webfetch" in x for x in own):
        table = ", ".join(f'"{p}" = "{a}"' for p, a in some_table(rng).items())
        own.append(f"webfetch = {{ {table} }}")
    return text + (native(", ".join(own)) if own else "")


def some_edit(rng, found: dict) -> dict:
    """`found` with one rule set anew by the person, there already or not, and moved."""
    bash = dict(found.get("bash", {}))
    pattern = rng.choice([*bash, *SHELL])
    if rng.random() < .5:
        bash.pop(pattern, None)
    top = [(k, v) for k, v in found.items() if k != "bash"]
    top.append(("bash", {**bash, pattern: rng.choice(ACTIONS)}))
    if rng.random() < .5:
        rng.shuffle(top)
    return dict(top)


def shown_after(scope) -> bytes:
    machine = settings.read()
    run = entries.plan(manifest.load(machine.source), machine.source, ledger.read(),
                       scope=scope)
    file = str(path())
    return entries.preview(run, scope, files=[file]).get(file, (None, None))[1]


def written() -> dict[tuple, object]:
    """What loadout's records say it wrote, by key."""
    return {tuple(k): v for _, k, v, prior in records() if not prior}


def limit_at(permission: dict, tool: str, command: str) -> int:
    """How strict a call is judged, `"*"` aside: it is the base, and no limit."""
    found = ruling(permission, tool, command)
    base = found is None or found[0] == "*" or found[:2] == ("bash", "*")
    return 0 if base else ACTIONS.index(found[2])


def rank_at(permission: dict, tool: str, command: str) -> int:
    found = ruling(permission, tool, command)
    return 0 if found is None else ACTIONS.index(found[2])


def every_limit_can_hold(found: dict, own: set) -> bool:
    """Whether loadout's entries in `found`, its shell allows left out, can stand in some
    order in which each limit there is holds: the person's, and each entry of loadout's."""
    shell = {p: a for p, a in found.get("bash", {}).items()
             if ("permission", "bash", p) not in own or a != "allow"}
    found = {**found, "bash": shell}
    mine = [k for k in found if ("permission", k) in own or (
        k == "bash" and all(("permission", "bash", p) in own for p in shell))]
    base = {k: v for k, v in found.items() if k not in mine}
    theirs = {**base, "bash": {p: a for p, a in shell.items()
                               if ("permission", "bash", p) not in own}}
    alone = [theirs, *({k: found[k]} for k in mine if k != "bash"),
             *({"bash": {p: a}} for p, a in shell.items() if ("permission", "bash", p) in own)]
    least = {c: max(limit_at(x, *c) for x in alone) for c in CALLS}
    orders = [list(base)]
    for k in mine:
        orders = [[*o[:i], k, *o[i:]] for o in orders for i in range(len(o) + 1)]
    return any(all(rank_at({k: found[k] for k in o}, *c) >= n for c, n in least.items())
               for o in orders)


def lifts_a_limit(found: dict, own: set, pattern: str, action: str) -> bool:
    """Whether the rule `pattern` for `bash`, put back into `found` wherever in `bash`, lifts
    a limit above `bash` that decides over a call. Of loadout's own rules only the wildcards
    above `bash` count. What stands after `bash` counts where `bash` is the person's: one of
    loadout's own could stand elsewhere."""
    keys = [k for k in found if k != "bash"]
    position = list(found).index("bash") if "bash" in found else len(keys)
    shell = [(p, a) for p, a in found.get("bash", {}).items()
             if ("permission", "bash", p) not in own]
    above = {k: found[k] for k in keys[:position]}
    later = {k: found[k] for k in keys[position:] if shell and ("permission", k) not in own}

    def lifts(rules: list) -> bool:
        old, new = ({**above, "bash": dict(x), **later} for x in (shell, rules))
        return any(ruling(old, *c)[0] in above and limit_at(old, *c) > rank_at(new, *c)
                   for c in CALLS if ruling(old, *c) is not None)

    return all(lifts([*shell[:i], (pattern, action), *shell[i:]]) for i in range(len(shell) + 1))


def install_and_judge(scope) -> None:
    """Install, and hold the outcome against OpenCode's own reading of the file."""
    before, was = permission() if path().exists() else {}, records()
    ours = {(tuple(k), v if isinstance(v, str) else json.dumps(v)) for _, k, v, p in was if not p}
    machine = settings.read()
    plan = entries.plan(manifest.load(machine.source), machine.source, ledger.read())
    wanted = [(tuple(a.entry.key), a.entry.value) for a in plan.actions if a.entry is not None]
    wants = {(a.entry.item, *a.entry.key, json.dumps(a.entry.value)) for a in plan.actions
             if a.entry is not None}
    # Whether every item still wants all that was written for it: none changed, none dropped.
    same_items = all((item, *k, json.dumps(v)) in wants for item, k, v, _ in was)
    would = shown_after(scope)
    out = install.install(scope)
    text = "\n".join(out.text())
    after = permission() if path().exists() else {}
    if would is not None:
        assert path().read_bytes() == would
    theirs = [(k, v) for k, v in flat(before)
              if (k, v if isinstance(v, str) else json.dumps(v)) not in ours]
    assert [(k, v) for k, v in flat(after) if k in dict(theirs)] == theirs
    for tool, command in CALLS:
        old, new = ruling(before, tool, command), ruling(after, tool, command)
        rank = 0 if new is None else ACTIONS.index(new[2])
        if old is not None and old[0] != "*" and old[:2] != ("bash", "*"):
            key = ("permission", *(old[:2] if old[0] == "bash" else old[:1]))
            mine = key not in dict(theirs)
            if not mine or (key, dict(flat(before))[key]) in wanted:
                assert rank >= ACTIONS.index(old[2]) or (mine and is_named(old, text)), (
                    tool, command, old, new)
            if mine and same_items and rank < ACTIONS.index(old[2]):
                assert not every_limit_can_hold(after, set(written())), (
                    tool, command, old, new, before, after)
        for key, value in wanted:
            if dict(flat(after)).get(key) != value or key == ("permission", "*"):
                continue
            table = {key[-1]: value} if key[1] == "bash" else value
            limit = ruling({key[1]: table}, tool, command)
            base = limit is not None and limit[:2] == ("bash", "*") and new[0] == "bash"
            if limit is not None and not base and rank < ACTIONS.index(limit[2]):
                assert is_named(limit, text), (tool, command, limit, new)
    for a in entries.plan(manifest.load(machine.source), machine.source, ledger.read(),
                          scope=scope).actions:
        if a.entry is not None and "stands above bash" in (a.reason or ""):
            assert lifts_a_limit(after, set(written()), a.entry.key[-1], a.entry.value), (
                a.entry.key, a.entry.value, before, after)
    now, copies = path().read_bytes() if path().exists() else b"", backups()
    install.install(scope)
    assert (path().read_bytes() if path().exists() else b"", backups()) == (now, copies)


def is_named(found: tuple, text: str) -> bool:
    tool, pattern, action = found
    return any(f"{shown} doesn't hold in full" in text for shown in (
        f'"{pattern}": "{action}" in {tool}', f'"{tool}": "{action}"')) or (
        f'your "{tool}": "{action}"' in text)


@pytest.mark.parametrize("wild", [WILD, FOR_BASH], ids=["any", "for bash"])
@pytest.mark.parametrize("seed", range(30))
def test_no_install_loosens_a_limit_and_each_rule_that_does_not_hold_is_named(lo, seed, wild):
    rng = random.Random(seed)
    have(some_file(rng, wild))
    tables: dict[str, str] = {}
    for step in range(3):
        for name in "abc":
            if name not in tables or (wild is WILD and rng.random() < .3):
                tables[name] = some_item(rng, wild)
        # Around bash one item joins at a time, so that nothing excuses a laxer command.
        listed = rng.sample("abc", rng.randint(1, 3)) if wild is WILD else "abc"[:step + 1]
        items(lo, *listed, **tables)
        scope = Scope() if rng.random() < .7 else Scope(item=("permissions", rng.choice("abc")))
        install_and_judge(scope)
        if rng.random() < .4:
            have(some_edit(rng, permission()))
    ours = written()
    theirs = [(k, v) for k, v in flat(permission()) if ours.get(k) != v]
    if all(k in dict(flat(permission())) and (k, ours[k]) in flat(permission()) for k in ours):
        assert teardown.teardown(say=lambda _: None) == 0
        assert flat(permission()) == theirs
