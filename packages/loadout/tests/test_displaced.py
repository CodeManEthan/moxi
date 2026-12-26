"""No loadout write destroys bytes loadout can't show it wrote: each write over what isn't
loadout's keeps a copy under the core's `displaced/` folder first, the outcome names it in
`kept` with the way back, a copy that can't be made stops its write, and the writes over
loadout's own bytes keep none."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import stat
import subprocess
import textwrap
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import console_script, need_symlinks, toml_string
from test_entries import FAKE_CLAUDE, FAKE_CODEX, HOOK, PERMS

from moxi_loadout import cli, displaced, harness, install, ledger, stores, teardown
from moxi_loadout.planner import Scope



@pytest.fixture
def lo(loadout_dir, tmp_path, monkeypatch):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.agent(loadout_dir / "agents" / "helper.md", "helper")
    (loadout_dir / "global.md").write_text("Be brief.\n")
    # These tests mean loadout to run these two, so fakes come before the stand-ins.
    bin_dir = tmp_path / "fake-mcp-bin"
    bin_dir.mkdir()
    for name, body in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
        console_script(bin_dir, name, body)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    return loadout_dir


def write(loadout_dir: Path, text: str) -> None:
    kit.manifest(loadout_dir, textwrap.dedent(text))


def opencode_row() -> None:
    from moxi import config

    config.add_item("moxi", "harnesses", {"name": "opencode",
                                          "skills": "~/.config/opencode/skills",
                                          "agents": "~/.config/opencode/agents"}, by="test")


def settings() -> Path:
    return harness.claude_home() / "settings.json"


def copies() -> list[Path]:
    """Every file under `displaced/`, sorted."""
    root = displaced.root()
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


#: How the way back moves a copy, as this system's shell spells it.
MOVE = "Move-Item -Force" if os.name == "nt" else "mv"


def quoted(path) -> str:
    """`path` quoted as the way back quotes it on this system."""
    text = os.fspath(path)
    return "'" + text.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(text)


def move_line(copy, target) -> str:
    """The move command without the shell comment."""
    if os.name == "nt":
        return f"{MOVE} -LiteralPath {quoted(copy)} -Destination {quoted(target)}"
    return f"{MOVE} {quoted(copy)} {quoted(target)}"


def spelled_mv(copy, target) -> str:
    """The move the way back names, as this system's shell spells it."""
    line = move_line(copy, target)
    return f"{line} # PowerShell" if os.name == "nt" else line


def states(outcome) -> dict:
    return {(r.kind, r.name, r.harness): r.state for r in outcome.rows}


def assert_kept(out, target: Path, before: bytes, *, how="copied", ident=None) -> dict:
    """The one copy `out` kept of `target`: byte-equal to `before`, laid out as the placer
    lays its own, private, and named in a line."""
    [kept] = [k for k in out.kept if k["target"] == str(target)]
    assert (kept["how"], kept["id"]) == (how, ident)
    copy = Path(kept["copy"])
    assert copy.read_bytes() == before
    stamp, harness_name, name = copy.relative_to(displaced.root()).parts
    assert len(stamp) == 16 and stamp.endswith("Z")
    assert name == target.name or name.startswith(target.name + "-")
    assert harness_name in ("claude", "codex", "opencode")
    if os.name == "posix":  # Windows keeps no mode bits
        assert stat.S_IMODE(copy.stat().st_mode) == 0o600
        assert stat.S_IMODE(copy.parent.stat().st_mode) == 0o700
    if how == "copied":
        assert f"kept a copy of {target} at {copy}" in out.lines
    return kept


# -- a generated agent file -------------------------------------------------------------

def generated() -> Path:
    return stores.generated_dir() / "codex" / "helper.toml"


def test_a_header_less_generated_file_reads_modified_and_every_other_run_leaves_it(
        lo, tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    write(lo, f'[user]\nagents = ["helper"]\nskills = ["review"]\n[project.{toml_string(proj)}]\n'
              'skills = ["review"]\n')
    assert install.install().code == 0
    generated().write_text("name = 'mine'\n")   # rewritten by hand, no header
    mine = generated().read_bytes()
    assert states(install.status())[("agent", "helper", "codex")] == "modified"
    for run in (lambda: install.install(), lambda: install.install(Scope(user=True)),
                lambda: install.install(Scope(projects=(str(proj),))),
                lambda: install.install(replace=["skill:review@claude"])):
        run()
        assert generated().read_bytes() == mine
    assert copies() == []
    out = install.install(replace=["agent:helper@codex"])
    assert out.code == 0, out.text()
    assert b"generated by moxi loadout" in generated().read_bytes()
    assert_kept(out, generated(), mine, ident="agent:helper@codex")


def test_an_unused_header_less_generated_file_is_named_and_uninstall_refuses(lo):
    from moxi import modules

    write(lo, '[user]\nagents = ["helper"]\n')
    assert install.install().code == 0
    generated().write_text("mine\n")
    write(lo, '[user]\n')
    out = install.install()
    assert generated().read_text() == "mine\n"
    assert any(str(generated()) in n and "delete it" in n for n in out.notes)
    with pytest.raises(modules.Refused) as exc:
        teardown.teardown(say=lambda line: None)
    assert f"{generated()} was edited by hand" in exc.value.reason


def test_a_generated_file_edited_after_the_plan_read_it_is_left(lo, monkeypatch):
    write(lo, '[user]\nagents = ["helper"]\n')
    assert install.install().code == 0
    source = lo / "agents" / "helper.md"
    source.write_text(source.read_text().replace("You help.", "You help more."))
    real = install._write_generated

    def edit_first(want, *a, **kw):
        if want.generated is not None and want.generated[0] == generated():
            with open(generated(), "a") as fh:
                fh.write("# my edit\n")
        return real(want, *a, **kw)

    monkeypatch.setattr(install, "_write_generated", edit_first)
    out = install.install()
    assert "# my edit" in generated().read_text()
    assert states(out)[("agent", "helper", "codex")] == "modified"
    assert out.kept == [] and copies() == []


def test_a_generated_file_loadout_wrote_is_written_with_no_copy(lo):
    write(lo, '[user]\nagents = ["helper"]\n')
    out = install.install()                        # missing: written
    assert out.code == 0 and out.kept == []
    source = lo / "agents" / "helper.md"
    source.write_text(source.read_text().replace("You help.", "You help more."))
    assert states(install.status())[("agent", "helper", "codex")] == "stale"
    out = install.install()                        # ok, out of date: regenerated
    assert out.code == 0 and out.kept == [] and copies() == []
    assert "You help more." in generated().read_text()


def test_a_generated_file_that_is_a_link_is_left_and_refused(lo, tmp_path):
    write(lo, '[user]\nagents = ["helper"]\n')
    assert install.install().code == 0
    mine = tmp_path / "mine.toml"
    mine.write_text("mine\n")
    need_symlinks()
    generated().unlink()
    generated().symlink_to(mine)
    out = install.install(replace=["agent:helper@codex"])
    assert out.code == 3
    assert generated().is_symlink() and mine.read_text() == "mine\n"
    [row] = [r for r in out.rows if (r.kind, r.harness) == ("agent", "codex")]
    assert row.state == "modified" and "is a link" in row.reason


@pytest.mark.skipif(os.name != "posix", reason="Windows takes no write away by a folder's mode")
def test_no_copy_no_write(lo, monkeypatch):
    write(lo, '[user]\nagents = ["helper"]\nhooks = ["guard-rm"]\n' + HOOK)
    assert install.install().code == 0
    with open(generated(), "a") as fh:
        fh.write("# my edit\n")
    data = json.loads(settings().read_text())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 60
    settings().write_text(json.dumps(data))
    agent, hooks = generated().read_bytes(), settings().read_bytes()
    root = displaced.root()
    root.mkdir(parents=True, exist_ok=True)
    root.chmod(0o500)                              # displaced/ can't be written
    try:
        out = install.install(replace=["agent:helper@codex", "hook:guard-rm@claude"])
    finally:
        root.chmod(0o700)
    assert out.code != 0 and out.kept == []
    assert generated().read_bytes() == agent and settings().read_bytes() == hooks
    found = states(out)
    assert found[("agent", "helper", "codex")] == "modified"
    assert found[("hook", "guard-rm", "claude")] != "ok"
    assert any("couldn't be kept" in line for line in out.lines)


# -- harness entries ----------------------------------------------------------------------

def _edit_hook():
    data = json.loads(settings().read_text())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 60
    settings().write_text(json.dumps(data))
    return settings(), "hook:guard-rm@claude"


def _edit_rules():
    path = harness.rules_file()
    path.write_text(path.read_text() + "# mine\n")
    return path, "permissions:git-reads@codex"


def _edit_block():
    path = harness.global_file("codex")
    path.write_text(path.read_text().replace("Be brief.", "Be long."))
    return path, "global:global@codex"


def _edit_opencode_permission():
    path = harness.settings_file("opencode")
    data = json.loads(path.read_text())
    data["permission"]["bash"]["git status *"] = "ask"
    path.write_text(json.dumps(data))
    return path, "permissions:git-reads@opencode"


def _edit_opencode_mcp():
    path = harness.settings_file("opencode")
    data = json.loads(path.read_text())
    data["mcp"]["docs"]["url"] = "https://example.invalid/mine"
    path.write_text(json.dumps(data))
    return path, "mcp:docs@opencode"


EDITS = {
    "hook": ('[user]\nhooks = ["guard-rm"]\n' + HOOK, _edit_hook),
    "rules file": ('[user]\npermissions = ["git-reads"]\n' + PERMS, _edit_rules),
    "managed global part": ('[global]\nmode = "managed"\n', _edit_block),
    "permission": ('[user]\npermissions = ["git-reads"]\n' + PERMS, _edit_opencode_permission),
    "JSON mcp server": ('[user]\nmcp = ["docs"]\n[mcp.docs]\nurl = "https://example.invalid/m"'
                        '\nharnesses = ["opencode"]\n', _edit_opencode_mcp),
}


@pytest.mark.parametrize("kind", list(EDITS))
def test_a_replace_of_an_edited_entry_keeps_its_file_first(lo, kind):
    opencode_row()
    text, edit = EDITS[kind]
    write(lo, text)
    out = install.install()
    assert out.code == 0, out.text()
    path, ident = edit()
    before = path.read_bytes()
    out = install.install()
    assert out.code == 3 and path.read_bytes() == before and copies() == []
    out = install.install(replace=[ident])
    assert out.code == 0, out.text()
    assert path.read_bytes() != before
    assert_kept(out, path, before)


def test_a_replace_of_an_entry_loadout_did_not_write_keeps_its_file_first(lo):
    opencode_row()
    path = harness.settings_file("opencode")
    path.parent.mkdir(parents=True)
    path.write_text('{"mcp": {"docs": {"type": "local", "command": ["mine"]}}}')
    before = path.read_bytes()
    write(lo, EDITS["JSON mcp server"][0])
    assert states(install.install())[("mcp", "docs", "opencode")] == "blocked"
    out = install.install(replace=["mcp:docs@opencode"])
    assert out.code == 0, out.text()
    assert_kept(out, path, before)


def test_a_replace_of_an_edited_cli_written_server_keeps_the_file_before_the_cli_runs(lo):
    write(lo, '[user]\nmcp = ["docs"]\n[mcp.docs]\ncommand = "uvx"\nharnesses = ["claude"]\n')
    assert install.install().code == 0
    path = harness.claude_json()
    data = json.loads(path.read_text())
    data["mcpServers"]["docs"]["command"] = "mine"
    path.write_text(json.dumps(data))
    before = path.read_bytes()
    out = install.install(replace=["mcp:docs@claude"])
    assert out.code == 0, out.text()
    assert json.loads(path.read_text())["mcpServers"]["docs"]["command"] == "uvx"
    assert_kept(out, path, before)


@pytest.mark.parametrize("kind", ["hook", "permission", "mcp"])
def test_an_update_of_an_entry_the_user_had_first_keeps_its_file(lo, kind):
    opencode_row()
    if kind == "hook":
        write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
        assert install.install().code == 0
        path = settings()
        bare = json.loads(path.read_text())
        ledger_data = ledger.read()
        ledger_data["entries"] = []                # the group was his, equal to loadout's
        ledger.write(ledger_data)
        path.write_text(json.dumps(bare))
        changed = HOOK.replace("timeout = 10", "timeout = 20")
        text = '[user]\nhooks = ["guard-rm"]\n' + changed
    elif kind == "permission":
        path = harness.settings_file("opencode")
        path.parent.mkdir(parents=True)
        path.write_text('{"permission": {"bash": {"git status *": "allow"}}}')
        write(lo, '[user]\npermissions = ["git-reads"]\n[permissions.git-reads]\n'
                  'allow = [{ shell = ["git", "status"] }]\n'
                  '[permissions.git-reads.opencode]\n')
        text = ('[user]\npermissions = ["git-reads"]\n[permissions.git-reads]\n'
                'ask = [{ shell = ["git", "status"] }]\n')
    else:
        path = harness.settings_file("opencode")
        path.parent.mkdir(parents=True)
        path.write_text('{"mcp": {"docs": {"type": "remote", '
                        '"url": "https://example.invalid/m"}}}')
        write(lo, EDITS["JSON mcp server"][0])
        text = EDITS["JSON mcp server"][0].replace("/m", "/n")
    assert install.install().code == 0
    records = [r for r in ledger.read()["entries"] if r["file"] == str(path)]
    assert records and all(r["prior"] for r in records)
    before = path.read_bytes()
    write(lo, text)
    out = install.install()
    if kind == "permission":   # a rule of the person's is left until they say otherwise
        assert out.code == 3 and path.read_bytes() == before and out.kept == []
        out = install.install(replace=["permissions:git-reads@opencode"])
    assert out.code == 0, out.text()
    assert path.read_bytes() != before
    assert_kept(out, path, before)


def test_an_unedited_entry_is_updated_with_no_copy(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    assert install.install().code == 0
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK.replace("timeout = 10", "timeout = 20"))
    out = install.install()
    assert out.code == 0 and out.kept == [] and copies() == []


def test_two_copies_of_one_name_in_a_run_take_the_next_free_name(lo):
    keeper = displaced.Keeper()
    one = keeper.copy("/a/settings.json", "claude", b"one")
    two = keeper.copy("/b/settings.json", "claude", b"two")
    assert one.parent == two.parent and two.name == "settings.json-2"
    assert (one.read_bytes(), two.read_bytes()) == (b"one", b"two")


# -- placements ---------------------------------------------------------------------------

def test_an_occupant_moved_aside_is_named_replaced_with_its_way_back(lo):
    write(lo, '[user]\nskills = ["review"]\n')
    kit.claude().mkdir(parents=True)
    kit.skill(kit.claude(), "review", "mine\n")
    out = install.install(replace=["skill:review@claude"], accept_diff=True)
    assert out.code == 0, out.text()
    target = kit.claude() / "review"
    [kept] = out.kept
    assert (kept["target"], kept["how"], kept["id"]) == (str(target), "replaced",
                                                         "skill:review@claude")
    copy = Path(kept["copy"])
    assert (copy / "SKILL.md").read_text().endswith("mine\n")
    assert f"moved {target} to {copy}" in out.lines
    if os.name == "nt":
        assert kept["back"] == (
            f"moxi loadout disable {quoted('skill:review@claude')} --user; if ($?) {{ "
            f"{move_line(copy, target)} }} # PowerShell")
    else:
        assert kept["back"] == (f"moxi loadout disable {quoted('skill:review@claude')} "
                                f"--user && {spelled_mv(copy, target)}")


def test_a_file_saved_over_loadouts_link_is_moved_aside_on_replace(lo):
    write(lo, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    target = kit.claude() / "review"
    kit.unplace(target)
    kit.skill(kit.claude(), "review", "saved over\n")
    out = install.install(replace=["skill:review@claude"], accept_diff=True)
    assert out.code == 0, out.text()
    [kept] = out.kept
    assert kept["how"] == "replaced" and kept["target"] == str(target)
    assert (Path(kept["copy"]) / "SKILL.md").read_text().endswith("saved over\n")
    assert kit.placed(target)


def test_an_edited_copy_is_moved_aside_on_replace_and_on_removal(lo):
    from moxi import config

    config.set_value("moxi", "skills.form", "copy", by="test")
    write(lo, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    target = kit.claude() / "review"
    (target / "SKILL.md").write_text("mine\n")
    out = install.install(replace=["skill:review@claude"], accept_diff=True)
    assert out.code == 0, out.text()
    [kept] = [k for k in out.kept if k["target"] == str(target)]
    assert kept["how"] == "replaced"
    assert (Path(kept["copy"]) / "SKILL.md").read_text() == "mine\n"
    (target / "SKILL.md").write_text("mine again\n")
    write(lo, '[user]\n')
    out = install.install()
    assert out.code == 0, out.text()
    [kept] = [k for k in out.kept if k["target"] == str(target)]
    assert (kept["how"], kept["id"]) == ("moved", "skill:review@claude")
    assert (Path(kept["copy"]) / "SKILL.md").read_text() == "mine again\n"
    assert kept["back"] == spelled_mv(kept["copy"], target)
    assert not target.exists()


@pytest.mark.usefixtures("needs_symlinks")
def test_moves_of_one_name_pair_with_their_own_targets(lo, tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    write(lo, f'[user]\nskills = ["review"]\n[project.{toml_string(proj)}]\nskills = ["review"]\n')
    user_target = kit.claude() / "review"
    proj_target = proj / ".claude" / "skills" / "review"
    codex_target = kit.codex_skills() / "review"
    for target, words in ((user_target, "user's\n"), (codex_target, "codex's\n")):
        target.parent.mkdir(parents=True, exist_ok=True)
        kit.skill(target.parent, "review", words)
    # In the project a skill folder would be the project's own; a link is in the way.
    proj_target.parent.mkdir(parents=True)
    proj_target.symlink_to(kit.skill(tmp_path / "elsewhere", "review", "project's\n"))
    out = install.install(replace=["skill:review@*"], accept_diff=True)
    assert out.code == 0, out.text()
    by_target = {k["target"]: k for k in out.kept}
    for target, words, section in ((user_target, "user's\n", "--user"),
                                   (proj_target, "project's\n", f"--project={quoted(proj)}"),
                                   (codex_target, "codex's\n", "--user")):
        kept = by_target[str(target)]
        copy = Path(kept["copy"])
        assert (copy / "SKILL.md" if copy.is_dir() else copy).read_text().endswith(words)
        join = "; if ($?) { " if os.name == "nt" else " && "
        assert f" {section}{join}{MOVE} " in kept["back"]
    assert sorted(Path(k["copy"]).name for k in out.kept
                  if "claude" in Path(k["copy"]).parts) == ["review", "review-2"]


def test_global_remove_moves_an_edited_placed_copy_aside(lo, capsys):
    from moxi import config

    config.set_value("moxi", "skills.form", "copy", by="test")
    write(lo, '[global]\nmode = "if-absent"\n')
    assert install.install().code == 0
    target = harness.global_file("claude")
    if target.is_symlink():
        pytest.skip("the global file is placed as a link here")
    target.write_text("Be brief, and mine.\n")
    capsys.readouterr()
    assert cli.main(["global", "remove", "--json"]) == 0
    [kept] = json.loads(capsys.readouterr().out)["kept"]
    assert (kept["target"], kept["how"], kept["id"]) == (str(target), "moved",
                                                         "global:global@claude")
    assert not target.exists()
    assert Path(kept["copy"]).read_text() == "Be brief, and mine.\n"
    assert [p.read_text() for p in copies()] == ["Be brief, and mine.\n"]


# -- the way back -------------------------------------------------------------------------

def test_back_run_as_given_puts_the_bytes_back(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    assert install.install().code == 0
    path, ident = _edit_hook()
    before = path.read_bytes()
    out = install.install(replace=[ident])
    [kept] = out.kept
    assert kept["back"].startswith("Copy-Item -Force " if os.name == "nt" else "cp ")
    if os.name == "nt":
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        kept["back"]], check=True)
    else:
        subprocess.run(kept["back"], shell=True, check=True)
    assert path.read_bytes() == before


def test_back_quotes_its_paths_and_speaks_windows_there(monkeypatch):
    monkeypatch.setattr(displaced, "_windows", lambda: False)
    copy, target = "/data/displaced/x/claude/my file", "/home/me/my file"
    assert displaced.back("copied", copy, target) == (
        "cp '/data/displaced/x/claude/my file' '/home/me/my file'")
    assert displaced.back("moved", copy, target) == (
        "mv '/data/displaced/x/claude/my file' '/home/me/my file'")
    assert displaced.back("replaced", copy, target, ident="skill:a@claude",
                          section="/srv/my app") == (
        "moxi loadout disable skill:a@claude --project='/srv/my app' && "
        "mv '/data/displaced/x/claude/my file' '/home/me/my file'")
    monkeypatch.setattr(displaced, "_windows", lambda: True)
    assert displaced.back("copied", r"C:\d\my file", r"C:\h\my file") == (
        r"Copy-Item -Force -LiteralPath 'C:\d\my file' -Destination 'C:\h\my file'"
        " # PowerShell")
    assert displaced.back("moved", r"C:\d\a", r"C:\h\a") == (
        r"Move-Item -Force -LiteralPath 'C:\d\a' -Destination 'C:\h\a' # PowerShell")


def test_back_makes_the_parent_it_names_first_on_either_platform(monkeypatch):
    copy, target = "/data/displaced/x/folder/a.md", "/lo/skills/s/my refs/a.md"
    monkeypatch.setattr(displaced, "_windows", lambda: False)
    assert displaced.back("copied", copy, target, make="/lo/skills/s/my refs") == (
        "mkdir -p '/lo/skills/s/my refs' && "
        "cp /data/displaced/x/folder/a.md '/lo/skills/s/my refs/a.md'")
    monkeypatch.setattr(displaced, "_windows", lambda: True)
    # New-Item -Force makes the folders between; one that is there already is no failure.
    assert displaced.back("copied", r"C:\d\a.md", r"C:\s\my refs\a.md",
                          make=r"C:\s\my refs") == (
        r"New-Item -ItemType Directory -Force -Path 'C:\s\my refs' | Out-Null; "
        r"Copy-Item -Force -LiteralPath 'C:\d\a.md' -Destination 'C:\s\my refs\a.md'"
        " # PowerShell")


def test_back_on_windows_is_one_powershell_line_that_names_its_shell(monkeypatch):
    # A path with a space and a quote: single quotes, the quote doubled; a typographic
    # quote, which PowerShell ends a string at too, doubled the same way.
    monkeypatch.setattr(displaced, "_windows", lambda: True)
    copy = r"C:\Users\kestrel\data\displaced\x\folder\it's.md"
    made = r"C:\work\atlas's notes\my refs"
    assert displaced.back("copied", copy, made + r"\it's.md", make=made) == (
        r"New-Item -ItemType Directory -Force -Path 'C:\work\atlas''s notes\my refs' "
        r"| Out-Null; Copy-Item -Force -LiteralPath "
        r"'C:\Users\kestrel\data\displaced\x\folder\it''s.md' "
        r"-Destination 'C:\work\atlas''s notes\my refs\it''s.md' # PowerShell")
    assert displaced.back("moved", "C:\\d\\a\u2019b $x", "C:\\h\\a\u2019b $x") == (
        "Move-Item -Force -LiteralPath 'C:\\d\\a\u2019\u2019b $x' "
        "-Destination 'C:\\h\\a\u2019\u2019b $x' # PowerShell")
    # The move waits on the disable; 5.1 has no &&, so `if ($?)`.
    move = (r"Move-Item -Force -LiteralPath 'C:\d\it''s' -Destination "
            r"'C:\h\it''s'")
    assert displaced.back("replaced", r"C:\d\it's", r"C:\h\it's",
                          ident="skill:a@claude", section=r"C:\srv\atlas's app") == (
        "moxi loadout disable 'skill:a@claude' --project='C:\\srv\\atlas''s app'; "
        f"if ($?) {{ {move} }} # PowerShell")
    assert displaced.back("replaced", r"C:\d\it's", r"C:\h\it's",
                          ident="skill:a@claude", section="user") == (
        f"moxi loadout disable 'skill:a@claude' --user; if ($?) {{ {move} }} # PowerShell")
    assert displaced.back("replaced", r"C:\d\it's", r"C:\h\it's",
                          ident="global:claude@claude") == (
        f"moxi loadout global remove; if ($?) {{ {move} }} # PowerShell")
    for line in (displaced.back(how, copy, made, ident="skill:a@claude")
                 for how in displaced.HOWS):
        assert "&&" not in line and "/y" not in line and line.endswith(" # PowerShell")


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="no pwsh on this machine")
def test_back_on_windows_holds_as_printed_in_pwsh(monkeypatch, tmp_path):
    # The PowerShell lines, run by pwsh as printed, on paths with spaces and quotes.
    monkeypatch.setattr(displaced, "_windows", lambda: True)
    kept = tmp_path / "kept $HOME's" / "it's a.md"
    kept.parent.mkdir()
    kept.write_bytes(b"as it was\n")
    made = tmp_path / "atlas's notes" / "my refs"
    target = made / "it's a.md"
    pwsh = [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-Command"]
    subprocess.run([*pwsh, displaced.back("copied", kept, target, make=made)], check=True)
    assert target.read_bytes() == b"as it was\n"
    # Again, the folder there now, the target written over.
    target.write_bytes(b"later\n")
    subprocess.run([*pwsh, displaced.back("copied", kept, target, make=made)], check=True)
    assert target.read_bytes() == b"as it was\n"
    moved = tmp_path / "moved back's"
    subprocess.run([*pwsh, displaced.back("moved", kept, moved)], check=True)
    assert moved.read_bytes() == b"as it was\n" and not kept.exists()


def _recorded_instructions(lo) -> tuple[Path, str]:
    """OpenCode's `instructions` entry naming the shared global text, recorded as
    loadout's, as only an older install wrote it. Returns `opencode.json` and the entry."""
    opencode_row()
    write(lo, '[global]\nmode = "managed"\n')
    assert install.install().code == 0
    config = harness.settings_file("opencode")
    config.parent.mkdir(parents=True, exist_ok=True)
    shared = str(lo / "global.md")
    config.write_text(json.dumps({"instructions": [shared], "theme": "mine"}, indent=2) + "\n")
    data = ledger.read()
    data["entries"].append({"item": "global:global", "harness": "opencode", "file": str(config),
                            "kind": "instructions", "key": ["instructions", shared],
                            "written": shared, "prior": False})
    ledger.write(data)
    return config, shared


@pytest.mark.parametrize("replace", [[], ["global:global@opencode"]])
def test_an_instructions_entry_edited_by_hand_is_his_and_left_with_no_copy(lo, replace):
    # The entry is its path: one edited names another path, which is the user's, so no
    # run writes over it and none keeps a copy of it.
    config, shared = _recorded_instructions(lo)
    config.write_text(config.read_text().replace(json.dumps(shared), json.dumps(shared + ".mine")))
    before = config.read_bytes()
    out = install.install(replace=replace)
    assert out.code == 0, out.text()
    assert config.read_bytes() == before
    assert out.kept == [] and copies() == []
    assert not [r for r in ledger.read()["entries"] if r.get("kind") == "instructions"]


def test_an_instructions_entry_loadout_wrote_is_taken_out_with_no_copy_as_shown(lo):
    from moxi_loadout import entries

    config, shared = _recorded_instructions(lo)
    before = config.read_bytes()
    plan = install.status_plan(Scope())
    shown = entries.preview(plan.run, files={str(config)})
    out = install.install()
    assert out.code == 0, out.text()
    assert json.loads(config.read_text()) == {"theme": "mine"}
    assert out.kept == [] and copies() == []
    # What the preview showed for the file is what the write made of it.
    assert shown[str(config)] == (before, config.read_bytes())


def test_writing_loadouts_ignore_file_keeps_no_copy(lo, tmp_path):
    from moxi_loadout import ignores
    from test_would_commit import work_tree

    app = work_tree(tmp_path / "app")
    write(lo, f'[project.{toml_string(app)}]\nskills = ["review"]\n')
    out = install.install()                        # written
    assert out.code == 0, out.text()
    ignore = app / ".claude" / "skills" / ".gitignore"
    assert ignores.state(ignore) == "ours"
    assert out.kept == [] and copies() == []
    kit.skill(lo / "skills", "deploy")
    write(lo, f'[project.{toml_string(app)}]\nskills = ["review", "deploy"]\n')
    out = install.install()                        # written again, for two placements
    assert out.code == 0, out.text()
    assert ignores.listed(ignore) == {"review", "deploy"}
    assert out.kept == [] and copies() == []


def test_nothing_loadout_runs_deletes_under_displaced(lo):
    write(lo, '[user]\nskills = ["review"]\nhooks = ["guard-rm"]\n[global]\nmode = "managed"\n'
              + HOOK)
    assert install.install().code == 0
    _edit_hook()
    assert install.install(replace=["hook:guard-rm@claude"]).code == 0
    kept = copies()
    assert kept
    for argv in (["install"], ["disable", "skill:review@claude"],
                 ["remove", "hook", "guard-rm"], ["global", "remove"]):
        cli.main(argv)
        assert all(p.exists() for p in kept), argv


def test_the_text_and_help_name_the_way_back(lo, capsys):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    assert install.install().code == 0
    _edit_hook()
    assert cli.main(["install", "--replace=hook:guard-rm@claude"]) == 0
    printed = capsys.readouterr()
    assert "kept a copy of " in printed.out + printed.err
    assert cli.main(["install", "--help"]) == 0
    shown = capsys.readouterr().out
    assert "displaced/" in shown and "cp COPY TARGET" in shown and "mv COPY TARGET" in shown
    assert "moxi loadout disable ID" in shown


def test_status_keeps_nothing(lo):
    write(lo, '[user]\nskills = ["review"]\n')
    assert install.status().as_json()["kept"] == []
