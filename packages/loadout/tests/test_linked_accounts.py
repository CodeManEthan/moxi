"""Account folders of one harness that reach one real file through links: a change of
account leaves what loadout wrote there, and still cleans up a folder nothing shares."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import console_script, need_symlinks
from test_entries import FAKE_CLAUDE, FAKE_CODEX, opencode_row

from moxi import config, paths, place
from moxi_loadout import cli, entries, harness, install, ledger, teardown

HOOK = '''
[hook.guard]
event = "PreToolUse"
matcher = "Bash"
command = "guard"
harnesses = ["claude", "codex"]
'''
PERMS = '''
[permissions.reads]
allow = [{ shell = ["git", "status"] }]
'''
MCP = '''
[mcp.docs]
command = "uvx"
args = ["docs-mcp"]
'''
USER = '[user]\nskills = ["review"]\nagents = ["helper"]\n'
ALL = USER + 'hooks = ["guard"]\npermissions = ["reads"]\n' + HOOK + PERMS
MANAGED = '[global]\nmode = "managed"\n'
MINE = {"model": "opus"}


@pytest.fixture
def lo(loadout_dir, tmp_path, monkeypatch):
    """The loadout folder with a skill, an agent and a global text, and harness CLIs that
    write the files they own."""
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.agent(loadout_dir / "agents" / "helper.md", "helper")
    (loadout_dir / "global.md").write_text("Be brief.\n", encoding="utf-8")
    bin_dir = tmp_path / "fake-mcp-bin"
    bin_dir.mkdir()
    for name, body in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
        console_script(bin_dir, name, body)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    kit.manifest(loadout_dir, MANAGED + ALL)
    return loadout_dir


@pytest.fixture
def use(tmp_path, monkeypatch):
    """`use(name)` makes the Claude account folder `name` the one in use; returns it."""
    def turn(name: str) -> Path:
        account_dir = tmp_path / name
        account_dir.mkdir(exist_ok=True)
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(account_dir))
        return account_dir
    return turn


def link_dir(link: Path, target: Path) -> None:
    """A folder link, which needs no right on any system: on Windows, a junction."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def share(tmp_path: Path, how: str, *names: str) -> Path:
    """Account folders `names` that reach one `CLAUDE.md`, `settings.json`, `skills` and
    `agents`: by a link to each (`file`), or as links to one folder (`folder`). Returns
    the folder that holds the real files."""
    real_dir = tmp_path / "shared"
    for kind in ("skills", "agents"):
        (real_dir / kind).mkdir(parents=True)
    (real_dir / "settings.json").write_text(json.dumps(MINE), encoding="utf-8")
    if how == "file":
        need_symlinks()
    for name in names:
        if how == "folder":
            link_dir(tmp_path / name, real_dir)
            continue
        (tmp_path / name).mkdir()
        for file in ("CLAUDE.md", "settings.json"):
            (tmp_path / name / file).symlink_to(real_dir / file)
        for kind in ("skills", "agents"):
            link_dir(tmp_path / name / kind, real_dir / kind)
    return real_dir


def list_accounts(tmp_path: Path, *names: str, of: str = "claude") -> None:
    config.set_value("moxi", "accounts", [
        {"id": n, "harness": of, "name": n, "home": str(tmp_path / n),
         "default": n == names[0]} for n in names], by="test")


def run() -> install.Outcome:
    out = install.install()
    assert out.code == 0, out.text()
    return out


def held(account_dir: Path) -> tuple[bool, bool, bool]:
    """Whether loadout's global text, hook and permission rule are in `account_dir`."""
    try:
        text = (account_dir / "CLAUDE.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    try:
        data = json.loads((account_dir / "settings.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    return ("global.md" in text,
            [g["hooks"][0]["command"] for g in data.get("hooks", {}).get("PreToolUse", [])]
            == ["guard"],
            data.get("permissions", {}).get("allow") == ["Bash(git status:*)"])


def records(harness_name: str = "claude") -> dict:
    """The ledger's entries of one harness: `{(item, file): [prior, ...]}`."""
    out: dict = {}
    for r in ledger.read()["entries"]:
        if r["harness"] == harness_name:
            out.setdefault((r["item"], r["file"]), []).append(r["prior"])
    return out


def in_use(account_dir: Path) -> dict:
    """The records loadout holds when all it wrote for Claude is its own, in
    `account_dir`."""
    settings = str(account_dir / "settings.json")
    return {("global:global", str(account_dir / "CLAUDE.md")): [False],
            ("hook:guard", settings): [False], ("permissions:reads", settings): [False]}


ALL_THERE, NONE_THERE = (True, True, True), (False, False, False)


@pytest.mark.parametrize("how", ["file", "folder"])
def test_a_change_of_account_leaves_a_shared_file_as_it_is(lo, use, tmp_path, how):
    real_dir = share(tmp_path, how, "a", "b")
    use("a")
    run()
    assert held(real_dir) == ALL_THERE and records() == in_use(tmp_path / "a")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
              for p in (real_dir / "CLAUDE.md", real_dir / "settings.json")}
    skill = kit.placement_of(real_dir / "skills" / "review")
    for name in ("b", "b", "a", "b"):   # to the other, again, back, and there once more
        use(name)
        run()
        assert held(real_dir) == ALL_THERE and records() == in_use(tmp_path / name)
        assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before
        assert kit.placement_of(real_dir / "skills" / "review") == skill
        assert (real_dir / "agents" / "helper.md").exists()
        assert install.status().code == 0


@pytest.mark.parametrize("how", ["file", "folder"])
def test_an_item_dropped_after_the_change_goes_from_the_shared_file(
        lo, use, tmp_path, monkeypatch, how):
    real_dir = share(tmp_path, how, "a", "b")
    use("a")
    run()
    use("b")
    run()
    kit.manifest(lo, MANAGED + USER + 'permissions = ["reads"]\n' + PERMS)
    run()
    assert held(real_dir) == (True, False, True)
    # Dropped in the same run as the change of account: one write a file.
    use("a")
    kit.manifest(lo, '[global]\nmode = "off"\n' + USER)
    writes = []
    real = harness.write
    monkeypatch.setattr(harness, "write", lambda doc, *a, **k: (
        writes.append(doc.path.name), real(doc, *a, **k))[1])
    run()
    assert held(real_dir) == NONE_THERE and records() == {}
    assert json.loads((real_dir / "settings.json").read_text()) == MINE
    assert writes.count("settings.json") == writes.count("CLAUDE.md") == 1


def test_an_item_changed_with_the_account_is_rewritten_once(lo, use, tmp_path):
    real_dir = share(tmp_path, "folder", "a", "b")
    use("a")
    run()
    use("b")
    kit.manifest(lo, MANAGED + ALL.replace('"guard"\nh', '"guard"\ntimeout = 5\nh'))
    run()
    data = json.loads((real_dir / "settings.json").read_text())
    assert [g["hooks"][0]["timeout"] for g in data["hooks"]["PreToolUse"]] == [5]
    assert records() == in_use(tmp_path / "b")


def test_an_account_out_of_use_is_cleaned_up_when_no_other_reaches_its_file(
        lo, use, tmp_path):
    list_accounts(tmp_path, "a", "b")
    a, b = use("a"), use("b")
    use("a")
    run()
    use("b")
    run()
    assert held(a) == NONE_THERE and held(b) == ALL_THERE and records() == in_use(b)
    use("a")
    run()
    assert held(a) == ALL_THERE and held(b) == NONE_THERE and records() == in_use(a)


def test_a_third_account_leaves_the_file_two_others_share(lo, use, tmp_path):
    real_dir = share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    use("a")
    run()
    c = use("c")
    for _ in range(2):
        run()
        assert held(real_dir) == ALL_THERE and held(c) == ALL_THERE
        assert records() == in_use(tmp_path / "a") | in_use(c)
    use("b")   # its file is the one the old records name; the third's is its own
    run()
    assert held(real_dir) == ALL_THERE and held(c) == NONE_THERE
    assert records() == in_use(tmp_path / "b")


def test_an_item_dropped_under_a_third_account_goes_from_the_shared_file_too(
        lo, use, tmp_path):
    real_dir = share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    use("a")
    run()
    c = use("c")
    run()
    kit.manifest(lo, MANAGED + USER + 'permissions = ["reads"]\n' + PERMS)
    run()
    assert held(real_dir) == held(c) == (True, False, True)


def rules_of(*items: str, disabled: str = "") -> str:
    """A manifest of permission items for Claude that each deny `rm`, `strict` `dd` too."""
    more = {"strict": ', { shell = ["dd"] }'}
    return MANAGED + f"[user]\npermissions = {json.dumps(items)}\n{disabled}" + "".join(
        f'[permissions.{name}]\nharnesses = ["claude"]\n'
        f'deny = [{{ shell = ["rm"] }}{more.get(name, "")}]\n' for name in items)


def denied(account_dir: Path) -> list[str]:
    """The commands `account_dir` denies."""
    data = json.loads((account_dir / "settings.json").read_text(encoding="utf-8"))
    return [rule.removeprefix("Bash(").removesuffix(":*)")
            for rule in data.get("permissions", {}).get("deny", [])]


@pytest.mark.parametrize("then", [
    rules_of("strict"),
    rules_of("safe", "strict", disabled='disabled = ["permissions:safe@claude"]\n')],
    ids=["dropped", "disabled"])
def test_a_rule_another_item_wants_stays_in_a_file_out_of_use(lo, use, tmp_path, then):
    real_dir = share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    kit.manifest(lo, rules_of("safe", "strict"))
    use("a")
    run()
    c = use("c")
    run()
    kit.manifest(lo, then)
    for _ in range(2):
        run()
        assert denied(real_dir) == denied(c) == ["rm", "dd"]
    kit.manifest(lo, rules_of())
    run()
    assert denied(real_dir) == denied(c) == []
    assert json.loads((real_dir / "settings.json").read_text()) == MINE


def test_a_rule_a_new_item_takes_over_stays_in_a_file_out_of_use(lo, use, tmp_path):
    real_dir = share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    kit.manifest(lo, rules_of("safe"))
    use("a")
    run()
    use("c")
    kit.manifest(lo, rules_of("strict"))   # it has no record of the shared file yet
    for _ in range(2):
        run()
        assert denied(real_dir) == ["rm"]
    use("b")
    run()
    assert denied(real_dir) == ["rm", "dd"]
    assert {item for item, _ in records()} == {"global:global", "permissions:strict"}
    use("c")
    kit.manifest(lo, rules_of())
    run()
    assert denied(real_dir) == []


def test_a_rule_of_an_item_that_cannot_be_planned_stays(lo, use, monkeypatch):
    a = use("a")
    kit.manifest(lo, rules_of("safe", "strict"))
    run()
    table, *rest = place.harnesses()
    monkeypatch.setattr(place, "harnesses", lambda *a, **k: (
        {name: row for name, row in table.items() if name != "claude"}, *rest))
    kit.manifest(lo, rules_of("strict"))
    install.install()
    assert denied(a) == ["rm", "dd"]


def test_a_hook_deleted_by_hand_is_not_taken_for_an_edit_in_a_file_out_of_use(
        lo, use, tmp_path):
    real_dir = share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    other = HOOK.replace("hook.guard", "hook.other").replace('"guard"', '"other"')
    kit.manifest(lo, '[user]\nhooks = ["guard", "other"]\n' + HOOK + other)
    use("a")
    run()
    use("c")
    run()
    path = real_dir / "settings.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    kept = [g for g in data["hooks"]["PreToolUse"] if g["hooks"][0]["command"] == "other"]
    path.write_text(json.dumps({**data, "hooks": {"PreToolUse": kept}}), encoding="utf-8")
    kit.manifest(lo, '[user]\nhooks = ["other"]\n' + other)
    run()   # exit 0: no `modified`
    assert json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"] == kept
    assert ("hook:guard", str(tmp_path / "a" / "settings.json")) not in records()


def test_a_file_the_default_account_reaches_is_left_with_no_account_listed(
        lo, use, tmp_path):
    real_dir = share(tmp_path, "file", "a")
    home_dir = Path(os.environ["HOME"]) / ".claude"
    home_dir.mkdir(parents=True, exist_ok=True)
    (home_dir / "CLAUDE.md").symlink_to(real_dir / "CLAUDE.md")
    use("a")
    run()
    use("c")
    run()
    # `settings.json` is no other folder's, so what loadout wrote there is taken out.
    assert held(real_dir) == (True, False, False)


def test_accounts_that_do_not_read_leave_the_old_file_alone(lo, use, tmp_path):
    a = use("a")
    run()
    list_accounts(tmp_path, "a", "b")
    path = Path(paths.core().config_file())
    path.write_text(path.read_text(encoding="utf-8").replace('"claude"', '"nobody"'),
                    encoding="utf-8")
    c = use("c")
    install.install()
    assert held(a) == ALL_THERE and held(c) == ALL_THERE
    assert records() == in_use(a) | in_use(c)


def test_records_an_older_install_left_as_the_persons_own_stay_so(lo, use, tmp_path):
    real_dir = share(tmp_path, "folder", "a", "b")
    use("a")
    run()
    data = ledger.read()
    theirs = [{**r, "prior": True} for r in data["entries"]]
    ledger.write({**data, "entries": theirs})
    use("b")
    run()
    assert held(real_dir) == ALL_THERE
    assert set(map(tuple, records().values())) == {(True,)}
    # Beside a record that says loadout wrote it, each through a link: theirs holds.
    ledger.write({**data, "entries": theirs + [
        {**r, "file": r["file"].replace(str(tmp_path / "a"), str(tmp_path / "b"))}
        for r in data["entries"]]})
    use("a")
    run()
    assert set(map(tuple, records().values())) == {(True,)}


def relink(tmp_path: Path, to: str, *names: str) -> None:
    """Make the `settings.json` of each account in `names` a link to that of `to`."""
    for name in names:
        path = tmp_path / name / "settings.json"
        path.unlink()
        path.symlink_to(tmp_path / to / "settings.json")


@pytest.mark.parametrize("name", ["a", "c"])
def test_what_the_person_wrote_in_their_own_file_stays_when_others_link_to_it(
        lo, use, tmp_path, name):
    share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    use("a")
    run()
    c = use("c")
    settings = (tmp_path / "a" / "settings.json").read_text(encoding="utf-8")
    (c / "settings.json").write_text(settings, encoding="utf-8")   # by hand, the same
    run()
    relink(tmp_path, "c", "a", "b")
    use(name)
    run()
    path = str(tmp_path / name / "settings.json")
    assert {item: prior for (item, file), prior in records().items() if file == path} == {
        "hook:guard": [True], "permissions:reads": [True]}
    kit.manifest(lo, MANAGED + USER)
    run()
    assert held(c)[1:] == (True, True)


def test_what_the_person_wrote_stays_beside_another_items_record_of_it(lo, use, tmp_path):
    share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    kit.manifest(lo, rules_of("safe"))
    use("a")
    run()
    c = use("c")
    (c / "settings.json").write_text(
        json.dumps({"permissions": {"deny": ["Bash(rm:*)"]}}), encoding="utf-8")
    kit.manifest(lo, rules_of("strict"))
    run()
    relink(tmp_path, "c", "a", "b")   # `safe` wrote the rule in one file, not in this one
    kit.manifest(lo, rules_of())
    run()
    assert denied(c) == ["rm"]


def test_what_the_person_wrote_stays_beside_a_record_of_the_older_form(lo, tmp_path):
    need_symlinks()
    theirs, link = harness.settings_file("opencode"), tmp_path / "old" / "opencode.json"
    text = json.dumps({"permission": {"bash": {"rm *": "deny"}}})
    for path in (theirs, link):
        path.parent.mkdir(parents=True, exist_ok=True)
    theirs.write_text(text, encoding="utf-8")
    link.symlink_to(theirs)
    record = {"item": "permissions:safe", "harness": "opencode",
              "kind": "opencode-permission"}
    bash = ["permission", "bash"]   # an older loadout kept a whole table as one record
    ledger.write({**ledger.read(), "entries": [
        {**record, "file": str(theirs), "key": bash, "written": {"rm *": "deny"},
         "prior": True},
        {**record, "file": str(link), "key": [*bash, "rm *"], "written": "deny",
         "prior": False}]})
    kit.manifest(lo, "[user]\n")
    run()
    assert theirs.read_text(encoding="utf-8") == text


def test_what_loadout_wrote_in_a_file_stays_its_own_when_others_link_to_it(
        lo, use, tmp_path):
    need_symlinks()
    a, b, c = use("a"), use("b"), use("c")
    (b / "settings.json").symlink_to(a / "settings.json")
    list_accounts(tmp_path, "a", "b", "c")
    use("a")
    run()
    use("c")
    (c / "settings.json").write_bytes((a / "settings.json").read_bytes())   # by hand
    run()
    relink(tmp_path, "a", "c")
    run()
    assert records()["hook:guard", str(c / "settings.json")] == [False]
    kit.manifest(lo, MANAGED + USER)
    run()
    assert held(a)[1:] == (False, False)


#: One entry of each kind whose value can change under its key: the harness, its folder's
#: variable, the file, the manifest that lists it, the file's text and two values.
CHANGING = {
    "server": ("claude", "CLAUDE_CONFIG_DIR", ".claude.json",
               lambda v: '[user]\nmcp = ["docs"]\n[mcp.docs]\ncommand = "uvx"\n'
                         f'args = ["{v}"]\nharnesses = ["claude"]\n',
               lambda v: {"mcpServers": {"docs": {
                   "type": "stdio", "command": "uvx", "args": [v], "env": {}}}},
               "docs-1", "docs-2"),
    "hook": ("claude", "CLAUDE_CONFIG_DIR", "settings.json",
             lambda v: '[user]\nhooks = ["guard"]\n' + HOOK + f"timeout = {v}\n",
             lambda v: {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                 {"type": "command", "command": "guard", "timeout": v}]}]}},
             5, 9),
    "rule": ("opencode", "OPENCODE_CONFIG_DIR", "opencode.json",
             lambda v: '[user]\npermissions = ["net"]\n[permissions.net]\n'
                       f'harnesses = ["opencode"]\n{v} = [{{ shell = ["curl"] }}]\n',
             lambda v: {"permission": {"bash": {"curl *": v}}},
             "ask", "deny"),
}


class Changing:
    """One of `CHANGING` in three accounts: `a` and `b` with links to one file, where
    loadout wrote the old value, and `c` with a file of its own, where the person wrote the
    new one before the manifest took it up."""

    def __init__(self, kind: str, lo: Path, tmp_path: Path, monkeypatch):
        need_symlinks()
        (self.harness, self.var, self.name, self.listing, self.text,
         self.old, self.new) = CHANGING[kind]
        self.lo, self.monkeypatch = lo, monkeypatch
        self.dirs = {name: tmp_path / name for name in "abc"}
        if self.harness == "opencode":   # it takes no listed accounts, only its own folder
            opencode_row()
            self.dirs["b"] = harness.opencode_xdg_home()
        else:
            list_accounts(tmp_path, *self.dirs, of=self.harness)
        self.shared = tmp_path / "shared.json"
        self.shared.write_text("{}", encoding="utf-8")
        for account_dir in self.dirs.values():
            account_dir.mkdir(parents=True, exist_ok=True)
        self.link(self.shared, "a", "b")

    def file(self, name: str) -> Path:
        return self.dirs[name] / self.name

    def link(self, to: Path, *names: str) -> None:
        for name in names:
            self.file(name).unlink(missing_ok=True)
            self.file(name).symlink_to(to)

    def use(self, name: str) -> None:
        self.monkeypatch.setenv(self.var, str(self.dirs[name]))

    def write_both(self, by_hand: dict) -> None:
        self.use("a")
        kit.manifest(self.lo, self.listing(self.old))
        run()
        assert self.held("a") == self.text(self.old)
        self.use("c")
        self.file("c").write_text(json.dumps(by_hand), encoding="utf-8")
        kit.manifest(self.lo, self.listing(self.new))
        run()

    def drop(self) -> install.Outcome:
        kit.manifest(self.lo, "[user]\n")
        return install.install()

    def held(self, name: str) -> dict:
        data = json.loads(self.file(name).read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if v}

    def priors(self) -> list[bool]:
        return [r["prior"] for r in ledger.read()["entries"]
                if r["harness"] == self.harness and Path(r["file"]).name == self.name]


@pytest.mark.parametrize("name", ["a", "c"])
@pytest.mark.parametrize("kind", CHANGING)
def test_another_value_of_the_persons_leaves_loadouts_entry_its_own(
        lo, tmp_path, monkeypatch, kind, name):
    entry = Changing(kind, lo, tmp_path, monkeypatch)
    entry.write_both(entry.text(entry.new))
    entry.link(entry.shared, "c")   # the person's file is gone, and their value with it
    entry.use(name)
    run()
    assert entry.held(name) == entry.text(entry.new) and entry.priors() == [False]
    assert entry.drop().code == 0
    assert entry.held(name) == {} and entry.priors() == []


@pytest.mark.parametrize("name", ["a", "c"])
@pytest.mark.parametrize("kind", CHANGING)
def test_another_value_of_the_persons_stays_when_others_link_to_their_file(
        lo, tmp_path, monkeypatch, kind, name):
    entry = Changing(kind, lo, tmp_path, monkeypatch)
    entry.write_both(entry.text(entry.new))
    entry.link(entry.file("c"), "a", "b")
    entry.use(name)
    install.install()   # may call it `modified`, but leaves it
    assert entry.held("c") == entry.text(entry.new)
    entry.drop()
    assert entry.held("c") == entry.text(entry.new)


@pytest.mark.parametrize("name", ["a", "c"])
@pytest.mark.parametrize("theirs", [True, False], ids=["their-file", "loadouts-file"])
def test_one_server_the_person_spelled_otherwise_is_whose_file_it_is_in(
        lo, tmp_path, monkeypatch, theirs, name):
    entry = Changing("server", lo, tmp_path, monkeypatch)
    entry.old = entry.new
    by_hand = {"mcpServers": {"docs": {"command": "uvx", "args": [entry.new]}}}
    entry.write_both(by_hand)   # no `type` and no `env`, which the CLI adds
    if theirs:
        entry.link(entry.file("c"), "a", "b")
    else:
        entry.link(entry.shared, "c")
    entry.use(name)
    run()
    assert entry.priors() == [theirs]
    assert entry.drop().code == 0
    assert entry.held(name) == (by_hand if theirs else {})


@pytest.mark.parametrize("linked", ["", "home", "account", "rules", "file"])
def test_a_link_above_the_account_does_not_make_its_file_a_linked_one(
        tmp_path, linked):
    real_dir, home_dir = tmp_path / "real", tmp_path / "home-dir"
    (real_dir / "account" / "rules").mkdir(parents=True)
    file = home_dir / "account" / "rules" / "loadout.rules"
    link = {"home": home_dir, "account": file.parents[1], "rules": file.parent,
            "file": file}.get(linked)
    if link is not None:
        link.parent.mkdir(parents=True, exist_ok=True)
        target = real_dir / link.relative_to(home_dir)
        if linked == "file":
            need_symlinks()
            link.symlink_to(target)
        else:
            link_dir(link, target)
    assert entries._in_place(str(file)) == (linked in ("", "home"))


def test_codex_homes_that_share_their_files_keep_them(lo, tmp_path, monkeypatch):
    (tmp_path / "one").mkdir()
    link_dir(tmp_path / "other", tmp_path / "one")
    kept = ("AGENTS.md", "hooks.json", "rules/loadout.rules")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "one"))
    run()
    before = [(tmp_path / "one" / f).read_bytes() for f in kept]
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "other"))
    for _ in range(2):
        run()
        assert [(tmp_path / "one" / f).read_bytes() for f in kept] == before
        assert records("codex") == {
            ("global:global", str(tmp_path / "other" / "AGENTS.md")): [False],
            ("hook:guard", str(tmp_path / "other" / "hooks.json")): [False],
            ("permissions:*", str(tmp_path / "other" / "rules" / "loadout.rules")): [False]}


def test_a_third_codex_home_leaves_the_rules_two_others_share(
        lo, tmp_path, monkeypatch):
    rules_dir = tmp_path / "shared-rules"
    rules_dir.mkdir()
    for name in ("one", "two", "three"):
        (tmp_path / name).mkdir()
    for name in ("one", "two"):
        link_dir(tmp_path / name / "rules", rules_dir)
    list_accounts(tmp_path, "one", "two", "three", of="codex")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "one"))
    run()
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "three"))
    run()
    assert (rules_dir / "loadout.rules").exists()
    assert (tmp_path / "three" / "rules" / "loadout.rules").exists()
    assert not (tmp_path / "one" / "AGENTS.md").exists()   # no other home reaches it


def test_global_remove_and_uninstall_take_loadouts_part_out_of_a_shared_file(
        lo, use, tmp_path):
    real_dir = share(tmp_path, "file", "a", "b")
    list_accounts(tmp_path, "a", "b", "c")
    use("a")
    run()
    use("b")
    assert cli.main(["global", "remove"]) == 0
    assert held(real_dir) == (False, True, True)
    kit.manifest(lo, MANAGED + ALL)
    run()
    use("c")
    run()
    said: list[str] = []
    assert teardown.teardown(say=said.append) == 0
    assert held(real_dir) == NONE_THERE and ledger.read()["entries"] == []
    assert json.loads((real_dir / "settings.json").read_text()) == MINE
    assert sum("hook guard for claude" in line for line in said) == 2   # each file once


def servers(account_dir: Path) -> list[str]:
    path = account_dir / ".claude.json"
    return sorted(json.loads(path.read_text()).get("mcpServers", {})) if path.exists() else []


def test_an_mcp_server_goes_from_the_old_account_and_stays_in_the_new(
        lo, use, tmp_path, monkeypatch):
    kit.manifest(lo, '[user]\nmcp = ["docs"]\n' + MCP + 'harnesses = ["claude"]\n')
    a, b, default_dir = use("a"), use("b"), Path(os.environ["HOME"])
    use("a")
    run()
    use("b")
    for _ in range(2):
        run()
        assert (servers(a), servers(b)) == ([], ["docs"])
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    run()
    assert (servers(b), servers(default_dir)) == ([], ["docs"])
    use("a")
    run()
    assert (servers(default_dir), servers(a)) == ([], ["docs"])
    assert records() == {("mcp:docs", str(a / ".claude.json")): [False]}


def test_an_mcp_server_in_a_shared_file_stays(lo, use, tmp_path):
    real_dir = share(tmp_path, "folder", "a", "b")
    kit.manifest(lo, '[user]\nmcp = ["docs"]\n' + MCP + 'harnesses = ["claude"]\n')
    use("a")
    run()
    use("b")
    for _ in range(2):
        run()
        assert servers(real_dir) == ["docs"]
        assert records() == {("mcp:docs", str(tmp_path / "b" / ".claude.json")): [False]}
