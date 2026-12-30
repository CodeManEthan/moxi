"""The global instruction file: managed per harness, placed where absent, and taken out
again leaving the user's own text as it was."""

from __future__ import annotations

import json
import os
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi.paths import link_target
from moxi_dev.testing import need_symlinks, toml_string

from moxi_loadout import cli, displaced, grok_global, harness, install
from moxi_loadout.planner import Scope

TEXT = "Be brief.\n"


@pytest.fixture
def lo(loadout_dir):
    kit.configure(loadout_dir)
    (loadout_dir / "global.md").write_text(TEXT)
    from moxi import config

    config.add_item("moxi", "harnesses", {"name": "opencode",
                                          "skills": "~/.config/opencode/skills",
                                          "agents": "~/.config/opencode/agents"}, by="test")
    return loadout_dir


def mode(loadout_dir, name):
    kit.manifest(loadout_dir, f'[global]\nmode = "{name}"\n')


def test_managed_adds_each_part_and_off_takes_exactly_it_out(lo):
    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    mine = "# My rules\n\nNo emojis.\n"
    claude.write_text(mine)
    mode(lo, "managed")
    out = install.install()
    assert out.code == 0, out.text()
    assert claude.read_text() == mine + f"@{lo / 'global.md'}\n"
    codex = harness.global_file("codex").read_text()
    assert codex.startswith(f"<!-- moxi loadout: from {lo / 'global.md'}; edit there -->\n")
    assert "Be brief." in codex and codex.rstrip().endswith("<!-- moxi loadout end -->")
    # OpenCode gets the same block in its own AGENTS.md, and nothing in opencode.json.
    assert harness.global_file("opencode").read_text() == codex
    assert not harness.settings_file("opencode").exists()
    # The global text changes: both blocks follow.
    (lo / "global.md").write_text("Be briefer.\n")
    assert install.install().code == 0
    assert "Be briefer." in harness.global_file("codex").read_text()
    assert "Be briefer." in harness.global_file("opencode").read_text()
    assert cli.main(["global", "remove"]) == 0
    assert claude.read_text() == mine
    assert not harness.global_file("codex").exists()    # nothing else was in it
    assert not harness.global_file("opencode").exists()


def test_an_edited_codex_block_is_modified(lo):
    mode(lo, "managed")
    install.install()
    path = harness.global_file("codex")
    path.write_text(path.read_text().replace("Be brief.", "Be long."))
    out = install.install()
    assert out.code == 3
    assert any(r.kind == "global" and r.harness == "codex" and r.state == "modified"
               for r in out.rows)
    assert install.install(replace=["global:global@codex"]).code == 0
    assert "Be brief." in path.read_text()


def test_a_block_saved_with_crlf_line_endings_is_not_edited(lo):
    """Windows editors and git's autocrlf save LF as CRLF; the text is the same."""
    mode(lo, "managed")
    assert install.install().code == 0
    path = harness.global_file("codex")
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    out = install.install()
    assert out.code == 0, out.text()
    assert not any(r.state == "modified" for r in out.rows)
    (lo / "global.md").write_bytes(b"Be briefer.\n")
    out = install.install()
    assert out.code == 0, out.text()
    assert b"Be briefer." in path.read_bytes()
    assert cli.main(["global", "remove"]) == 0
    assert not path.exists()


def test_a_block_updated_in_a_crlf_file_keeps_the_files_line_endings(lo):
    mode(lo, "managed")
    path = harness.global_file("codex")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"mine\r\nand more\r\n")
    assert install.install().code == 0
    (lo / "global.md").write_bytes(b"Be briefer.\nAnd kinder.\n")
    out = install.install()
    assert out.code == 0, out.text()
    held = path.read_bytes()
    assert held.startswith(b"mine\r\nand more\r\n\r\n"), held
    assert b"Be briefer.\r\nAnd kinder." in held
    assert b"\n" not in held.replace(b"\r\n", b""), held
    assert cli.main(["global", "remove"]) == 0
    assert path.read_bytes() == b"mine\r\nand more\r\n"


def test_if_absent_places_where_there_is_none_and_leaves_an_existing_file(lo):
    codex = harness.global_file("codex")
    codex.parent.mkdir(parents=True)
    codex.write_text("theirs\n")
    mode(lo, "if-absent")
    out = install.install()
    assert out.code == 0, out.text()
    claude = harness.global_file("claude")
    assert os.path.realpath(claude) == str(lo / "global.md")
    assert codex.read_text() == "theirs\n"
    # if-absent to managed: the placed file goes first, so nothing is written through it.
    assert cli.main(["global", "mode", "managed"]) == 0
    assert (lo / "global.md").read_text() == TEXT
    assert not claude.is_symlink()
    assert claude.read_text() == f"@{lo / 'global.md'}\n"
    # managed back to if-absent: the managed part goes first, then the file is placed.
    assert cli.main(["global", "mode", "if-absent"]) == 0
    assert os.path.realpath(claude) == str(lo / "global.md")
    assert codex.read_text() == "theirs\n"


def test_scoped_runs_never_touch_the_global_file(lo, tmp_path):
    mode(lo, "managed")
    assert install.install(Scope(user=True)).code == 0
    assert not harness.global_file("claude").exists()


def test_a_global_text_that_cant_be_read_leaves_the_parts_as_they_stand(lo):
    mode(lo, "managed")
    install.install()
    before = harness.global_file("claude").read_text()
    (lo / "global.md").unlink()
    out = install.install()
    assert out.code == 1
    assert harness.global_file("claude").read_text() == before


def test_show_prints_what_install_would_make(lo, capsys):
    mode(lo, "managed")
    assert cli.main(["global", "show", "--diff"]) == 0
    text = capsys.readouterr().out
    assert "global mode managed" in text and f"+@{lo / 'global.md'}" in text
    assert not harness.global_file("claude").exists()


@pytest.mark.parametrize("name", ["managed", "if-absent"])
def test_the_preview_call_is_what_show_prints_as_json(lo, capsys, name):
    mode(lo, name)
    harness.global_file("codex").parent.mkdir(parents=True, exist_ok=True)
    harness.global_file("codex").write_text("# Mine\n")
    preview = install.global_preview()
    assert preview["mode"] == name and preview["files"]
    assert cli.main(["global", "show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == preview
    assert not harness.global_file("claude").exists()


def test_no_mode_in_the_manifest_reads_off_with_a_line(lo):
    kit.manifest(lo, "[user]\n")
    out = install.install()
    assert out.code == 0
    assert any("global mode MODE" in n for n in out.notes)
    assert not harness.global_file("claude").exists()


def test_a_global_file_not_in_utf8_comes_back_byte_equal(lo):
    mine = b"# Mes r\xe8gles\r\n\nPas d'\xe9mojis.\n"   # Latin-1, not UTF-8
    for name in ("claude", "codex"):
        path = harness.global_file(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mine)
    mode(lo, "managed")
    assert install.install().code == 0
    claude = harness.global_file("claude").read_bytes()
    assert claude.startswith(mine) and claude.endswith(f"@{lo / 'global.md'}\n".encode())
    assert install.status().code == 0
    assert cli.main(["global", "remove"]) == 0
    for name in ("claude", "codex"):
        assert harness.global_file(name).read_bytes() == mine


# -- the part files ------------------------------------------------------------------------

def test_a_part_is_named_after_the_shared_file(tmp_path):
    from moxi_loadout.globalfile import part_path

    assert part_path(tmp_path / "global.md", "claude") == tmp_path / "global.claude.md"
    assert part_path(tmp_path / "rules" / "team.md", "codex") == \
        tmp_path / "rules" / "team.codex.md"
    assert part_path(tmp_path / "global", "opencode") == tmp_path / "global.opencode"


def test_a_part_is_in_use_while_a_file_is_at_its_path(tmp_path):
    from moxi_loadout.globalfile import parts

    shared = tmp_path / "global.md"
    shared.write_text(TEXT)
    assert parts(shared) == {}
    (tmp_path / "global.codex.md").write_text("")
    assert parts(shared) == {"codex": tmp_path / "global.codex.md"}


def test_a_file_named_like_a_mistyped_part_is_noted(tmp_path):
    from moxi_loadout.globalfile import mistyped

    shared = tmp_path / "global.md"
    for name in ("global.md", "global.claud.md", "global.old.md", "global.v2.md",
                 "global.cloud.md", "global.gemini.md", "global.claude.md"):
        (tmp_path / name).write_text("x\n")
    found = mistyped(shared, ["claude", "codex", "opencode", "gemini"])
    assert [p.name for p in found] == ["global.claud.md", "global.gemini.md"]


def test_a_mistyped_part_is_a_note_and_changes_no_exit_code(lo):
    mode(lo, "managed")
    (lo / "global.claud.md").write_text("Never read.\n")
    (lo / "global.old.md").write_text("Kept aside.\n")
    out = install.install()
    assert out.code == 0, out.text()
    assert any("global.claud.md" in n for n in out.notes)
    assert not any("global.old.md" in n for n in out.notes)
    assert "Never read." not in harness.global_file("claude").read_text()


# -- the real-path rule --------------------------------------------------------------------

def _rows(out, state):
    return {r.harness for r in out.rows if r.kind == "global" and r.state == state}


@pytest.mark.usefixtures("needs_symlinks")
def test_two_harness_files_that_are_one_file_are_left_blocked(lo):
    claude, codex = harness.global_file("claude"), harness.global_file("codex")
    claude.parent.mkdir(parents=True)
    codex.parent.mkdir(parents=True)
    mine = "# Mine\n"
    claude.write_text(mine)
    codex.symlink_to(claude)
    mode(lo, "managed")
    for _ in range(2):
        out = install.install()
        assert out.code == 3, out.text()
        assert _rows(out, "blocked") == {"claude", "codex"}
        assert claude.read_text() == mine and codex.is_symlink()
    assert any(str(codex) in line and str(claude) in line and "separate files" in line
               for line in out.text())
    assert install.status().code == 1


def test_global_remove_stands_on_harness_files_that_became_one_file(lo):
    mode(lo, "managed")
    assert install.install().code == 0
    claude, codex = harness.global_file("claude"), harness.global_file("codex")
    need_symlinks()
    codex.unlink()
    codex.symlink_to(claude)
    before = claude.read_bytes()
    assert cli.main(["global", "remove"]) == 3
    assert claude.read_bytes() == before and codex.is_symlink()


def test_uninstall_refuses_while_a_recorded_global_file_is_another_harness_file(lo):
    from moxi import modules

    from moxi_loadout import teardown

    mode(lo, "managed")
    assert install.install().code == 0
    claude, codex = harness.global_file("claude"), harness.global_file("codex")
    before = claude.read_bytes()
    need_symlinks()
    codex.unlink()
    codex.symlink_to(claude)
    with pytest.raises(modules.Refused) as exc:
        teardown.teardown(say=lambda line: None)
    assert "separate files" in str(exc.value)
    assert claude.read_bytes() == before


@pytest.mark.usefixtures("needs_symlinks")
def test_a_harness_file_that_is_another_harness_part_is_blocked(lo):
    (lo / "global.claude.md").write_text("Claude only.\n")
    codex = harness.global_file("codex")
    codex.parent.mkdir(parents=True)
    codex.symlink_to(lo / "global.claude.md")
    mode(lo, "managed")
    out = install.install()
    assert out.code == 3, out.text()
    assert _rows(out, "blocked") == {"codex"}
    assert (lo / "global.claude.md").read_text() == "Claude only.\n"
    assert any("claude's part" in line for line in out.text())


def _snap(*paths):
    return [(p.is_symlink() and os.readlink(p), p.read_bytes()) for p in paths]


def _stands_over_installs_remove_and_uninstall(link, to, blocked, named):
    """`link` made a link to `to` after a clean managed install: over two installs both
    files stay as they are and `blocked` read blocked (exit 3) with a line naming the
    files; `global remove` stands the same way, and uninstall refuses with nothing
    removed."""
    from moxi import modules

    from moxi_loadout import teardown

    need_symlinks()
    link.unlink()
    link.symlink_to(to)
    before = _snap(link, to)
    for _ in range(2):
        out = install.install()
        assert out.code == 3, out.text()
        assert _rows(out, "blocked") == blocked
        assert _snap(link, to) == before
    assert any(str(link) in line and named in line for line in out.text()), out.text()
    assert cli.main(["global", "remove"]) == 3
    assert _snap(link, to) == before
    with pytest.raises(modules.Refused):
        teardown.teardown(say=lambda line: None)
    assert _snap(link, to) == before


def test_opencodes_file_a_link_to_codexs_stands_through_installs_remove_and_uninstall(lo):
    (lo / "global.opencode.md").write_text("OpenCode only.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    codex = harness.global_file("codex")
    _stands_over_installs_remove_and_uninstall(
        harness.global_file("opencode"), codex, {"codex", "opencode"}, str(codex))


def test_codexs_file_a_link_to_claudes_part_stands_through_installs_remove_and_uninstall(lo):
    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    _stands_over_installs_remove_and_uninstall(
        harness.global_file("codex"), lo / "global.claude.md", {"codex"}, "claude's part")


@pytest.mark.parametrize("to", ["global.md", "global.codex.md"])
@pytest.mark.usefixtures("needs_symlinks")
def test_a_link_to_the_shared_file_or_the_own_part_is_left_with_a_line(lo, to):
    (lo / "global.codex.md").write_text("Codex only.\n")
    codex = harness.global_file("codex")
    codex.parent.mkdir(parents=True)
    codex.symlink_to(lo / to)
    mode(lo, "managed")
    out = install.install()
    assert out.code == 0, out.text()
    assert (lo / "global.md").read_text() == TEXT
    assert (lo / "global.codex.md").read_text() == "Codex only.\n"
    assert sum(f"{codex} links to" in line for line in out.lines) == 1


# -- managed: Claude's lines and the Codex block -------------------------------------------

def test_claude_gets_the_shared_line_then_its_part_line(lo):
    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    mine = "# Mine\n"
    claude.write_text(mine)
    (lo / "global.claude.md").write_text("Claude only.\n")
    (lo / "global.codex.md").write_text("Codex only.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    shared, part = f"@{lo / 'global.md'}", f"@{lo / 'global.claude.md'}"
    assert claude.read_text() == f"{mine}{shared}\n{part}\n"
    assert "codex" not in claude.read_text()
    # A line the user moved still reads ok; a deleted shared line comes back at the end.
    claude.write_text(f"{part}\n{mine}{shared}\n")
    assert install.status().code == 0
    claude.write_text(f"{mine}{part}\n")
    assert install.install().code == 0
    assert claude.read_text() == f"{mine}{part}\n{shared}\n"
    # The part deleted: its line goes, the shared line stays.
    (lo / "global.claude.md").unlink()
    assert install.install().code == 0
    assert claude.read_text() == f"{mine}{shared}\n"
    assert cli.main(["global", "remove"]) == 0
    assert claude.read_text() == mine


@pytest.mark.parametrize("h", ["codex", "opencode"])
def test_the_block_holds_the_shared_text_then_its_part(lo, h):
    (lo / f"global.{h}.md").write_text("Only mine.\n\n")
    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    path = harness.global_file(h)
    shared, part = lo / "global.md", lo / f"global.{h}.md"
    assert path.read_text() == (f"<!-- moxi loadout: from {shared} and {part}; edit there "
                                "-->\nBe brief.\n\nOnly mine.\n<!-- moxi loadout end -->\n")
    # The part edited: the block follows.
    part.write_text("Mine, changed.\n")
    assert install.install().code == 0
    assert "Mine, changed." in path.read_text()
    # An empty part is named and adds nothing.
    part.write_text("")
    assert install.install().code == 0
    assert path.read_text() == (f"<!-- moxi loadout: from {shared} and {part}; edit there "
                                "-->\nBe brief.\n<!-- moxi loadout end -->\n")
    # Edited by hand: modified, then --replace rewrites it.
    path.write_text(path.read_text().replace("Be brief.", "Be long."))
    out = install.install()
    assert out.code == 3 and _rows(out, "modified") == {h}
    assert install.install(replace=[f"global:global@{h}"]).code == 0
    assert "Be brief." in path.read_text()


def test_no_harness_file_names_or_holds_another_harness_part(lo):
    for h in ("claude", "codex", "opencode"):
        (lo / f"global.{h}.md").write_text(f"SENTINEL-{h}\n")
    mode(lo, "managed")
    assert install.install().code == 0
    for h in ("claude", "codex", "opencode"):
        text = harness.global_file(h).read_text()
        assert f"global.{h}.md" in text
        if h != "claude":
            assert f"SENTINEL-{h}" in text
        for other in ("claude", "codex", "opencode"):
            if other != h:
                assert f"SENTINEL-{other}" not in text
                assert f"global.{other}.md" not in text
    assert not harness.settings_file("opencode").exists()


def test_the_assembled_text_drops_empty_files(lo):
    from moxi_loadout.globalfile import assemble, block

    assert assemble(["", "Part.\n\n"]) == "Part."
    assert assemble(["\n", "  \n"]) == ""
    assert assemble(["Shared.\n", "Part.\n"]) == "Shared.\n\nPart."
    a, b = os.path.abspath("/a"), os.path.abspath("/b")
    assert block(["/a", "/b"], "") == (f"<!-- moxi loadout: from {a} and {b}; edit there -->\n"
                                       "<!-- moxi loadout end -->")
    (lo / "global.md").write_text("")
    (lo / "global.codex.md").write_text("Codex only.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    text = harness.global_file("codex").read_text()
    assert text.endswith("edit there -->\nCodex only.\n<!-- moxi loadout end -->\n")


def test_a_built_block_of_an_empty_shared_text_is_updated_once(lo):
    (lo / "global.md").write_text("")
    mode(lo, "managed")
    codex = harness.global_file("codex")
    codex.parent.mkdir(parents=True)
    built = (f"<!-- moxi loadout: from {lo / 'global.md'}; edit there -->\n\n"
             "<!-- moxi loadout end -->")
    codex.write_bytes((built + "\n").encode())
    from moxi_loadout import ledger

    data = ledger.read()
    data["entries"].append({"item": "global:global", "harness": "codex", "file": str(codex),
                            "kind": "global-block", "key": ["block"], "written": built,
                            "prior": False})
    ledger.write(data)
    out = install.install()
    assert out.code == 0, out.text()
    assert any("updated global global for codex" in line for line in out.lines)
    assert codex.read_bytes() == (built.replace("-->\n\n", "-->\n") + "\n").encode()
    assert not any("codex" in line for line in install.install().lines)


def test_an_unreadable_part_stands_only_its_harness(lo):
    mode(lo, "managed")
    assert install.install().code == 0
    before = harness.global_file("codex").read_bytes()
    (lo / "global.codex.md").mkdir()
    (lo / "global.claude.md").write_text("Claude only.\n")
    out = install.install()
    assert out.code == 1
    assert _rows(out, "bad-source") == {"codex"}
    assert harness.global_file("codex").read_bytes() == before
    assert "global.claude.md" in harness.global_file("claude").read_text()


@pytest.mark.parametrize("start", [None, ""])
def test_an_absent_or_empty_harness_file_is_written_then_removed(lo, start):
    claude = harness.global_file("claude")
    if start is not None:
        claude.parent.mkdir(parents=True)
        claude.write_text(start)
    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    assert claude.read_text().count("@") == 2
    assert cli.main(["global", "remove"]) == 0
    assert not claude.exists()


# -- if-absent: the generated file ---------------------------------------------------------

def _gen(h):
    from moxi_loadout.globalfile import generated_path

    return generated_path(h)


def test_if_absent_places_a_generated_file_for_a_harness_with_a_part(lo):
    from moxi_loadout.globalfile import generated_state

    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "if-absent")
    out = install.install()
    assert out.code == 0, out.text()
    claude, codex = harness.global_file("claude"), harness.global_file("codex")
    assert os.path.realpath(codex) == str(lo / "global.md")
    assert os.path.realpath(claude) == str(_gen("claude"))
    first, rest = _gen("claude").read_text().split("\n", 1)
    assert first.startswith(f"<!-- moxi loadout: from {lo / 'global.md'} and "
                            f"{lo / 'global.claude.md'}; sha256 ")
    assert rest == "Be brief.\n\nClaude only.\n"
    assert generated_state(_gen("claude")) == "ok"
    assert install.status().code == 0
    # The part deleted: re-pointed to the shared file, and the generated file deleted.
    (lo / "global.claude.md").unlink()
    out = install.install()
    assert out.code == 0, out.text()
    assert os.path.realpath(claude) == str(lo / "global.md")
    assert not _gen("claude").exists()


def _grok_global(out):
    row, = [r for r in out.rows if (r.kind, r.harness) == ("global", "grok")]
    return row


@pytest.mark.parametrize("claude_part", [None, "Claude only.\n"])
def test_grok_reads_loadouts_inline_claude_text_once_in_if_absent(lo, claude_part):
    kit.use_grok()
    if claude_part:
        (lo / "global.claude.md").write_text(claude_part)
    mode(lo, "if-absent")
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    assert _grok_global(install.status()).state == "missing"
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        assert out.code == 0 and row.target == str(claude)
        assert row.state == ("partly" if claude_part else "ok")
        assert ("global.claude.md" in row.reason) == bool(claude_part)
    assert TEXT in claude.read_text() and not grok.exists()
    preview = next(f for f in install.global_preview()["files"] if f["harness"] == "grok")
    assert preview["file"] == str(claude) and not preview["changes"]
    assert preview["parts"] == ([str(lo / "global.md"), str(lo / "global.claude.md")]
                                if claude_part else [str(lo / "global.md")])


def test_grok_uses_its_own_global_file_when_claude_compat_is_off(lo, monkeypatch):
    kit.use_grok()
    mode(lo, "if-absent")
    grok = harness.global_file("grok")
    config = harness.settings_file("grok")
    config.write_text("[compat.claude]\nagents = false\n", encoding="utf-8")
    assert _grok_global(install.install()).target == str(grok)
    assert grok.read_text() == TEXT
    monkeypatch.setenv("GROK_CLAUDE_AGENTS_ENABLED", "yes")
    assert _grok_global(install.install()).target == str(harness.global_file("claude"))
    assert not grok.exists()
    config.unlink()
    monkeypatch.setenv("GROK_CLAUDE_AGENTS_ENABLED", "off")
    assert _grok_global(install.install()).target == str(grok)
    assert grok.read_text() == TEXT


def test_grok_does_not_count_a_claude_at_line_as_the_shared_text(lo):
    kit.use_grok()
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    claude.parent.mkdir(parents=True, exist_ok=True)
    claude.write_text(f"@{lo / 'global.md'}\n", encoding="utf-8")
    mode(lo, "if-absent")
    row = _grok_global(install.install())
    assert row.state == "ok" and row.target == str(grok)
    assert grok.read_text() == TEXT
    assert claude.read_text() == f"@{lo / 'global.md'}\n"


@pytest.mark.parametrize("global_mode", ["managed", "if-absent"])
@pytest.mark.parametrize("spelling", ["absolute", "relative", "home"])
def test_grok_names_a_real_import_in_the_shared_instructions(lo, global_mode, spelling):
    kit.use_grok()
    mode(lo, global_mode)
    claude = harness.global_file("claude")
    import_dir = lo if global_mode == "managed" else claude.parent
    import_dir.mkdir(parents=True, exist_ok=True)
    target = import_dir / "extra instructions.md"
    if spelling == "home":
        target = claude.parent.parent / target.name
        entry = f"~/{target.name}"
    else:
        entry = target.as_posix() if spelling == "absolute" else target.name
    entry = entry.replace(" ", "\\ ")
    prefix = {"absolute": "", "relative": "See ", "home": "- "}[spelling]
    (lo / "global.md").write_text(f"{TEXT}{prefix}@{entry}\n", encoding="utf-8")
    target.write_text("Imported text.\n", encoding="utf-8")
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        assert row.state == "partly" and not row.mendable
        assert "only Claude follows" in row.reason
        assert all(row.state == "ok" for row in out.rows
                   if row.kind == "global" and row.harness == "codex")
        written = Path(row.target).read_text(encoding="utf-8")
        assert f"@{entry}" in written and "Imported text." not in written


def test_grok_ignores_missing_imports_addresses_and_code_examples(lo):
    kit.use_grok()
    mode(lo, "managed")
    (lo / "exists.md").write_text("Example text.\n", encoding="utf-8")
    (lo / "global.md").write_text(
        f"{TEXT}@missing.md\na@exists.md\nSee `@exists.md` or ``@exists.md``.\n"
        "```markdown\nSee @exists.md\n```\n", encoding="utf-8"
    )
    assert _grok_global(install.install()).state == "ok"


def _grok_import_rows(lo, global_mode, text):
    kit.use_grok()
    mode(lo, global_mode)
    claude = harness.global_file("claude")
    import_dir = lo if global_mode == "managed" else claude.parent
    import_dir.mkdir(parents=True, exist_ok=True)
    (import_dir / "extra.md").write_text("Imported text.\n", encoding="utf-8")
    (lo / "global.md").write_bytes((TEXT + text).encode("utf-8"))
    return _grok_global(install.install()), _grok_global(install.status())


@pytest.mark.parametrize("global_mode", ["managed", "if-absent"])
@pytest.mark.parametrize("text", [
    pytest.param("Press ` to quote.\r\n\r\n@extra.md\r\n\r\nThen ` again.\r\n", id="blank-crlf"),
    pytest.param("Press ` to quote.\n# A heading\n@extra.md\nThen ` again.\n", id="heading"),
    pytest.param("Press ` to quote.\n- @extra.md\n- Then ` again.\n", id="list"),
    pytest.param("Press ` to quote.\n> @extra.md\nThen ` again.\n", id="quote"),
    pytest.param("Press ` to quote.\n```\ncode\n```\n@extra.md\nThen ` again.\n", id="after-fence"),
    pytest.param("Press `\n---\n@extra.md\nThen `", id="setext-dashes"),
    pytest.param("Press `\n===\n@extra.md\nThen `", id="setext-equals"),
    pytest.param("Press `\n***\n@extra.md\nThen `", id="thematic-asterisks"),
    pytest.param("Press `\n___\n@extra.md\nThen `", id="thematic-underscores"),
    pytest.param("A paragraph.\n\n    code `\n\n@extra.md `", id="after-indented-code"),
    pytest.param("    See @extra.md", id="indented-code"),
    pytest.param("Type \\` to quote.\n@extra.md\nThen `", id="escaped-across-lines"),
    pytest.param("Type \\` and see @extra.md before `.", id="escaped-opening"),
    pytest.param("Use x` and see @extra.md before `.", id="opening-after-word"),
    pytest.param("Use ` and see @extra.md before `x.", id="closing-before-word"),
    pytest.param("The `id`s are in @extra.md (`x`).", id="word-after-first-close"),
    pytest.param("call foo`()` then @extra.md `x`", id="word-after-first-close-in-call"),
    pytest.param("``@extra.md `", id="opening-after-backtick"),
    pytest.param("` @extra.md ``", id="closing-before-backtick"),
    pytest.param("> a `\n>\n> @extra.md b `", id="empty-quote-line"),
    pytest.param("> a `\n>> @extra.md\n>> `", id="nested-quote"),
    pytest.param("> # a `\n> @extra.md `", id="quoted-heading"),
    pytest.param("> - a `\n> - @extra.md b `", id="quoted-list"),
    pytest.param("- one\n    - two `\n    - @extra.md x`", id="nested-list"),
    pytest.param("> Run `git\nlog` and see @extra.md in `x`.", id="wrapped-quote"),
    pytest.param("Since `version\n2019. 1` see @extra.md in `x`.", id="wrapped-numeral"),
    pytest.param("```x``` is code.\n\n@extra.md", id="inline-triple-backticks"),
    pytest.param("```x```\n@extra.md\n```", id="inline-triple-backticks-before-fence"),
    pytest.param("- a\n\n  ```\n  code\n\nSee @extra.md", id="unclosed-list-fence"),
    pytest.param("- a\n\n  ```\n  code\n\nSee @extra.md\n\n```\nc\n```", id="dedented-list-fence"),
    pytest.param("  ```\n  @extra.md\n```", id="dedented-close"),
    pytest.param("``` @extra.md\ncode", id="unclosed-fence-opening"),
    pytest.param("```\n@extra.md\n~~~\n``\n``` trailing text", id="no-valid-close"),
    pytest.param("> ```\n> @extra.md\n> ```", id="quoted-fence"),
    pytest.param("    ```\n    @extra.md\n    ```", id="deep-fence"),
    pytest.param("`See\n@extra.md` done.\n", id="multiline-span"),
    pytest.param("``See\n@extra.md`` done.\n", id="multiline-double-span"),
    pytest.param("Run `a\n@extra.md b` now", id="multiline-span-with-text"),
])
def test_grok_sees_an_import_outside_plain_code(lo, global_mode, text):
    for row in _grok_import_rows(lo, global_mode, text):
        assert row.state == "partly" and not row.mendable
        assert "only Claude follows" in row.reason


@pytest.mark.parametrize("global_mode", ["managed", "if-absent"])
@pytest.mark.parametrize("text", [
    pytest.param("See `@extra.md` done.\n", id="inline"),
    pytest.param("See ``a ` @extra.md`` done.", id="inline-double"),
    pytest.param("the `id`s, then `@extra.md` in code", id="inline-after-rejected-close"),
    pytest.param("(`@extra.md`)", id="inline-parentheses"),
    pytest.param("- `cat @extra.md`: x", id="inline-in-list"),
    pytest.param("**`@extra.md`**", id="inline-bold"),
    pytest.param("a ` q\n`@extra.md`", id="inline-after-stray-backtick"),
    pytest.param("```\r\n@extra.md\r\n```\r\n", id="fenced-crlf"),
    pytest.param("~~~md\n@extra.md\n~~~", id="tilde-fence"),
    pytest.param("```py\n@extra.md\n````  \nx", id="longer-close"),
    pytest.param("  ```\n  @extra.md\n\n   ```", id="indented-fence"),
])
def test_grok_ignores_an_import_in_plain_code(lo, global_mode, text):
    for row in _grok_import_rows(lo, global_mode, text):
        assert row.state == "ok"


def test_grok_places_its_text_when_claudes_home_is_elsewhere(lo, monkeypatch):
    kit.use_grok()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(lo / "claude-elsewhere"))
    mode(lo, "if-absent")
    row = _grok_global(install.install())
    grok = harness.global_file("grok")
    assert row.state == "ok" and row.target == str(grok)
    assert grok.read_text() == TEXT


def test_grok_keeps_its_own_global_file_in_if_absent_and_gets_a_managed_block(lo):
    kit.use_grok()
    grok = harness.global_file("grok")
    grok.write_text("The user's Grok text.\n", encoding="utf-8")
    mode(lo, "if-absent")
    first = _grok_global(install.install())
    assert first.target == str(harness.global_file("claude")) and first.state == "ok"
    assert grok.read_text() == "The user's Grok text.\n"
    mode(lo, "managed")
    assert _grok_global(install.install()).state == "ok"
    assert grok.read_text().startswith("The user's Grok text.\n")
    assert grok.read_text().count(TEXT) == 1
    assert grok.read_text().rstrip().endswith("<!-- moxi loadout end -->")


def test_grok_reports_its_own_part_as_skipped_when_it_reads_the_claude_file(lo):
    kit.use_grok()
    (lo / "global.grok.md").write_text("Grok only.\n", encoding="utf-8")
    mode(lo, "if-absent")
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        assert row.state == "partly" and "it skips" in row.reason and "global.grok.md" in row.reason
        assert row.mendable
        assert "agents = false under [compat.claude]" in row.reason
        assert "GROK_CLAUDE_AGENTS_ENABLED=false" in row.reason
    assert not harness.global_file("grok").exists()
    harness.settings_file("grok").write_text("[compat.claude]\nagents = false\n", encoding="utf-8")
    row = _grok_global(install.install())
    assert row.state == "ok" and not row.mendable
    assert "Grok only." in harness.global_file("grok").read_text(encoding="utf-8")


@pytest.mark.parametrize("mention", ["@dataclass", "@alice owns this."])
def test_an_at_line_does_not_duplicate_groks_shared_text(lo, mention):
    kit.use_grok()
    (lo / "global.md").write_text(f"{TEXT}{mention}\n", encoding="utf-8")
    (lo / "global.claude.md").write_text("Claude only.\n", encoding="utf-8")
    mode(lo, "if-absent")
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        assert row.state == "partly" and "global.claude.md" in row.reason
    assert not harness.global_file("grok").exists()


@pytest.mark.parametrize("form", ["saved-over-link", "copy", "generated"])
def test_grok_reads_an_edited_claude_placement(lo, form):
    from moxi import config

    kit.use_grok()
    if form == "copy":
        config.set_value("moxi", "skills.form", "copy", by="test")
    else:
        need_symlinks()
    if form == "generated":
        (lo / "global.claude.md").write_text("Claude only.\n", encoding="utf-8")
    claude = harness.global_file("claude")
    mode(lo, "if-absent")
    install.install()
    text = claude.read_text(encoding="utf-8") + "Hand edit.\n"
    if form == "saved-over-link":
        assert claude.is_symlink()
        claude.unlink()
    claude.write_text(text, encoding="utf-8")
    for out in (install.status(), install.install(), install.status()):
        row = _grok_global(out)
        assert row.state == "partly" and row.target == str(claude)
        assert "edited by hand" in row.reason
    assert claude.read_text(encoding="utf-8") == text
    assert not harness.global_file("grok").exists()


def test_grok_reports_claudes_placed_part_after_its_source_is_removed(lo):
    kit.use_grok()
    part = lo / "global.claude.md"
    part.write_text("Claude only.\n", encoding="utf-8")
    mode(lo, "if-absent")
    assert _grok_global(install.install()).state == "partly"
    part.unlink()
    row = _grok_global(install.status())
    assert row.state == "partly" and f"an earlier copy of {part}" in row.reason
    assert _grok_global(install.install()).state == "ok"


@pytest.mark.parametrize("global_mode, linked", [
    ("managed", False), ("managed", True), ("if-absent", False),
])
def test_grok_reads_shared_text_in_the_persons_claude_file(lo, global_mode, linked):
    kit.use_grok()
    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    if linked:
        need_symlinks()
        claude.symlink_to(lo / "global.md")
    else:
        claude.write_text(TEXT, encoding="utf-8")
    mode(lo, global_mode)
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        assert row.state == "ok" and row.target == str(claude)
    assert not harness.global_file("grok").exists()


def test_grok_reads_the_persons_claude_link_after_one_mode_change(lo):
    need_symlinks()
    kit.use_grok()
    (lo / "global.grok.md").write_text("Grok only.\n", encoding="utf-8")
    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    claude.symlink_to(lo / "global.md")
    mode(lo, "managed")
    assert _grok_global(install.install()).state == "partly"
    assert cli.main(["global", "mode", "if-absent"]) == 0
    row = _grok_global(install.status())
    assert row.state == "partly" and row.target == str(claude)
    assert "it skips" in row.reason
    assert not harness.global_file("grok").exists()
    assert claude.is_symlink() and claude.read_text(encoding="utf-8") == TEXT


@pytest.mark.parametrize("global_mode", ["managed", "if-absent"])
def test_grok_follows_a_link_at_the_claude_home(lo, monkeypatch, global_mode):
    need_symlinks()
    kit.use_grok()
    default = harness.global_file("claude").parent
    elsewhere = lo / "claude-home"
    elsewhere.mkdir()
    default.symlink_to(elsewhere, target_is_directory=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(elsewhere))
    (elsewhere / "CLAUDE.md").write_text(TEXT, encoding="utf-8")
    mode(lo, global_mode)
    row = _grok_global(install.install())
    assert row.state == "ok" and row.target == str(default / "CLAUDE.md")
    assert not harness.global_file("grok").exists()


def test_grok_reports_borrowed_and_skipped_parts_with_the_persons_agents_file(lo):
    kit.use_grok()
    (lo / "global.claude.md").write_text("Claude only.\n", encoding="utf-8")
    (lo / "global.grok.md").write_text("Grok only.\n", encoding="utf-8")
    grok = harness.global_file("grok")
    grok.write_text("The user's Grok text.\n", encoding="utf-8")
    mode(lo, "if-absent")
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        assert row.state == "partly"
        assert "it also reads" in row.reason and "global.claude.md" in row.reason
        assert "it skips" in row.reason and "global.grok.md" in row.reason
        assert not row.mendable
    assert grok.read_text(encoding="utf-8") == "The user's Grok text.\n"


def test_grok_reports_none_of_the_text_when_both_files_are_the_persons(lo):
    kit.use_grok()
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    claude.parent.mkdir(parents=True)
    claude.write_text("The user's Claude text.\n", encoding="utf-8")
    grok.write_text("The user's Grok text.\n", encoding="utf-8")
    mode(lo, "if-absent")
    for out in (install.status(), install.install()):
        row = _grok_global(out)
        assert row.state == "missing" and "Grok gets none" in row.reason
    assert claude.read_text(encoding="utf-8") == "The user's Claude text.\n"
    assert grok.read_text(encoding="utf-8") == "The user's Grok text.\n"


def test_grok_reports_one_stale_row_when_borrowing_is_switched_back_on(lo, monkeypatch):
    from moxi import config

    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.use_grok()
    mode(lo, "if-absent")
    monkeypatch.setenv("GROK_CLAUDE_AGENTS_ENABLED", "off")
    assert _grok_global(install.install()).state == "ok"
    monkeypatch.delenv("GROK_CLAUDE_AGENTS_ENABLED")
    row = _grok_global(install.status())
    assert row.state == "stale" and "2 copies" in row.reason
    assert _grok_global(install.install()).state == "ok"
    assert not harness.global_file("grok").exists()


def test_grok_keeps_an_edited_copy_when_borrowing_is_switched_back_on(lo, monkeypatch):
    from moxi import config

    kit.use_grok()
    mode(lo, "if-absent")
    config.set_value("moxi", "skills.form", "copy", by="test")
    monkeypatch.setenv("GROK_CLAUDE_AGENTS_ENABLED", "off")
    assert _grok_global(install.install()).state == "ok"
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    assert claude.read_text(encoding="utf-8") == TEXT and not grok.is_symlink()
    edited = (TEXT + "Keep my Grok instructions.\n").encode()
    grok.write_bytes(edited)
    monkeypatch.delenv("GROK_CLAUDE_AGENTS_ENABLED")

    for outcome in (install.status(), install.install(), install.status()):
        row = _grok_global(outcome)
        assert (row.state, row.code, row.target) == ("modified", 3, str(grok))
        assert row.replaceable and "reads 2 copies" in row.reason
    assert grok.read_bytes() == edited


@pytest.mark.parametrize("global_mode, form", [
    ("managed", "block"), ("if-absent", "link"), ("if-absent", "copy"),
])
@pytest.mark.parametrize("borrows", [False, True])
def test_edited_grok_global_keeps_its_refusal_and_replace_command(
        lo, global_mode, form, borrows):
    from moxi import config

    kit.use_grok()
    if form == "link":
        need_symlinks()
    if form == "copy":
        config.set_value("moxi", "skills.form", "copy", by="test")
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    part = lo / "global.grok.md"
    part.write_text("Old Grok part.\n", encoding="utf-8")
    claude.parent.mkdir(parents=True)
    claude.write_text("Personal Claude text.\n", encoding="utf-8")
    mode(lo, global_mode)
    assert _grok_global(install.install()).state == "ok"
    edited = grok.read_text(encoding="utf-8").replace(TEXT, TEXT + "Hand edit.\n")
    grok.write_text(edited, encoding="utf-8")
    if borrows:
        claude.write_text(TEXT, encoding="utf-8")
    part.write_text("New Grok part.\n", encoding="utf-8")

    report = install.status()
    applied = install.install()
    assert applied.code == 3
    for out in (report, applied, install.status()):
        row = _grok_global(out)
        assert (row.state, row.code, row.target) == ("modified", 3, str(grok))
        assert row.replaceable and row.needs_you and not row.mendable
        assert "--replace" in row.reason
        assert ("reads 2 copies" in row.reason) == borrows
    assert grok.read_text(encoding="utf-8") == edited

    out = install.install(replace=["global:global@grok"], accept_diff=True)
    assert out.code == 0, out.text()
    assert _grok_global(out).state == _grok_global(install.status()).state
    if borrows:
        assert _grok_global(out).state == "partly"
        assert not grok.exists()
    else:
        assert _grok_global(out).state == "ok"
        assert "New Grok part." in grok.read_text(encoding="utf-8")


@pytest.mark.parametrize("global_mode", ["managed", "if-absent"])
@pytest.mark.parametrize("encoding", ["utf-8-sig", "invalid"])
def test_grok_reports_the_text_it_can_read_in_claudes_file(lo, global_mode, encoding):
    kit.use_grok()
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    claude.parent.mkdir(parents=True)
    data = TEXT.encode(encoding) if encoding != "invalid" else b"\xff" + TEXT.encode()
    claude.write_bytes(data)
    mode(lo, global_mode)
    for out in (install.install(), install.status()):
        row = _grok_global(out)
        if encoding == "invalid":
            assert row.state == "partly" and "can't read" in row.reason
            assert str(claude) in row.reason
        else:
            assert row.state == "ok" and row.target == str(claude)
            assert not grok.exists()
    if global_mode == "managed":
        # Claude's regular writer may append its own import. Its original bytes stay.
        assert claude.read_bytes().startswith(data)
    else:
        assert claude.read_bytes() == data


def test_replacing_claudes_global_places_it_before_groks_fallback(lo):
    kit.use_grok()
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    claude.parent.mkdir(parents=True)
    claude.write_text("Personal Claude text.\n", encoding="utf-8")
    (lo / "global.claude.md").write_text("Claude only.\n", encoding="utf-8")
    (lo / "global.grok.md").write_text("Grok only.\n", encoding="utf-8")
    mode(lo, "if-absent")
    assert _grok_global(install.install()).state == "ok"
    assert grok.exists()

    applied = install.install(replace=["global:global@claude"], accept_diff=True)
    assert applied.code == 0, applied.text()
    for out in (applied, install.status()):
        row = _grok_global(out)
        assert row.state == "partly" and row.target == str(claude)
        assert "2 copies" not in row.reason
    assert not grok.exists()
    assert claude.read_text(encoding="utf-8").count(TEXT) == 1


def test_grok_checks_the_claude_text_it_already_borrows_before_replacement(lo, monkeypatch):
    kit.use_grok()
    mode(lo, "if-absent")
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    claude.parent.mkdir(parents=True)
    original = (TEXT + "My Claude instructions.\n").encode()
    claude.write_bytes(original)
    hold_placement = grok_global.hold_placement
    seen = []

    def check_then_hold(plan, **kwargs):
        seen.append(claude.read_bytes())
        hold_placement(plan, **kwargs)

    monkeypatch.setattr(grok_global, "hold_placement", check_then_hold)
    out = install.install(replace=["global:global@claude"], accept_diff=True)
    assert out.code == 0, out.text()
    assert seen == [original]
    assert claude.read_text(encoding="utf-8") == TEXT
    assert _grok_global(out).target == str(claude) and not grok.exists()


@pytest.mark.parametrize("global_mode", ["managed", "if-absent"])
@pytest.mark.parametrize("content, expected, detail", [
    ("none", "missing", "gets none of the shared text"),
    ("whole", "ok", ""),
    ("twice", "partly", "reads 2 copies"),
    ("claude-part", "partly", "also reads"),
    ("skipped-part", "partly", "it skips"),
    ("import", "partly", "only Claude follows"),
    ("unreadable", "partly", "can't read"),
])
def test_grok_global_placement_states_take_precedence_over_reading(
        lo, global_mode, content, expected, detail):
    from moxi_loadout import grok_global
    from moxi_loadout.planner import STATE_CODES, Row

    kit.use_grok()
    mode(lo, global_mode)
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    claude.parent.mkdir(parents=True)
    import_dir = claude.parent if global_mode == "if-absent" else lo
    shared = lo / "global.md"
    if content == "import":
        (import_dir / "extra.md").write_text("Imported.\n", encoding="utf-8")
        shared.write_text(TEXT + "See @extra.md\n", encoding="utf-8")
    if content == "unreadable":
        claude.write_bytes(b"\xff")
    if content == "claude-part":
        (lo / "global.claude.md").write_text("Claude only.\n", encoding="utf-8")
        claude.write_text(TEXT + "\nClaude only.\n", encoding="utf-8")
    if content == "skipped-part":
        (lo / "global.grok.md").write_text("Grok only.\n", encoding="utf-8")
        claude.write_text(TEXT, encoding="utf-8")
    if content == "twice":
        claude.write_text(TEXT, encoding="utf-8")
    if content in ("whole", "twice", "import", "unreadable"):
        grok.write_text(shared.read_text(encoding="utf-8"), encoding="utf-8")

    reading = grok_global.reading(shared)
    args = {"import_dir": import_dir, "if_absent": global_mode == "if-absent"}
    for state, code in {"ok": 0, **STATE_CODES}.items():
        base = Row("user", "global", "global", "grok", state, "placement reason", str(grok),
                   code, replaceable=state == "modified")
        row = reading.row(base, **args)
        assert row.state == (expected if state == "ok" else state)
        assert "placement reason" in row.reason and detail in row.reason
        if state != "ok":
            assert row.reason.startswith(base.reason)
            assert (row.target, row.code, row.replaceable) == (base.target, code, base.replaceable)


@pytest.mark.parametrize("failure", ["git", "write"])
def test_grok_keeps_its_fallback_when_claudes_placement_fails(lo, monkeypatch, failure):
    from moxi import place

    kit.use_grok()
    claude, grok = harness.global_file("claude"), harness.global_file("grok")
    mode(lo, "if-absent")
    monkeypatch.setenv("GROK_CLAUDE_AGENTS_ENABLED", "off")
    # Claude has no file, regardless of why its first placement fails.
    claude.parent.mkdir(parents=True)
    if failure == "git":
        from test_would_commit import git

        git(claude.parent, "init", "-q")
        (claude.parent / ".gitignore").write_text("different.md\n", encoding="utf-8")
    else:
        apply_step = place._apply_step

        def fail_claude(step, *args, **kwargs):
            if step.target == claude:
                raise PermissionError("read-only Claude home")
            return apply_step(step, *args, **kwargs)

        monkeypatch.setattr(place, "_apply_step", fail_claude)
    assert _grok_global(install.install()).state == "ok"
    assert grok.read_text(encoding="utf-8") == TEXT
    monkeypatch.delenv("GROK_CLAUDE_AGENTS_ENABLED")
    out = install.install()
    row = _grok_global(out)
    assert row.state == "ok" and row.target == str(grok)
    assert grok.read_text(encoding="utf-8") == TEXT
    assert not claude.exists()


def test_an_empty_assembled_text_is_the_marker_line_alone(lo):
    (lo / "global.md").write_text("")
    (lo / "global.codex.md").write_text("\n")
    mode(lo, "if-absent")
    assert install.install().code == 0
    text = _gen("codex").read_text()
    assert text.count("\n") == 1 and text.startswith("<!-- moxi loadout: from ")


def test_a_hand_edit_to_the_generated_file_is_kept_until_replace(lo):
    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "if-absent")
    assert install.install().code == 0
    claude = harness.global_file("claude")
    with open(claude, "a") as fh:
        fh.write("My own line.\n")
    edited = _gen("claude").read_bytes()
    out = install.install()
    assert out.code == 3 and _rows(out, "modified") == {"claude"}
    reason = next(r.reason for r in out.rows if r.state == "modified")
    assert "global.claude.md" in reason and "--replace global:global@claude" in reason
    assert _gen("claude").read_bytes() == edited
    # The part deleted while edited: the placement is kept, not re-pointed.
    (lo / "global.claude.md").unlink()
    assert install.install().code == 3
    assert os.path.realpath(claude) == str(_gen("claude"))
    assert _gen("claude").read_bytes() == edited
    # --replace keeps the edit under displaced/ and places afresh.
    (lo / "global.claude.md").write_text("Claude only.\n")
    out = install.install(replace=["global:global@claude"])
    assert out.code == 0, out.text()
    assert "My own line." not in _gen("claude").read_text()
    [kept] = out.kept
    assert (kept["target"], kept["how"], kept["id"]) == (
        str(_gen("claude")), "copied", "global:global@claude")
    assert Path(kept["copy"]).read_bytes() == edited
    assert f"kept a copy of {_gen('claude')} at {kept['copy']}" in out.lines


def _edited_generated_claude(lo, more: str = "") -> bytes:
    (lo / "global.claude.md").write_text("Claude only.\n")
    kit.manifest(lo, '[global]\nmode = "if-absent"\n' + more)
    assert install.install().code == 0
    with open(harness.global_file("claude"), "a") as fh:
        fh.write("My own line.\n")
    return _gen("claude").read_bytes()


@pytest.mark.parametrize("scoped", [["--user"], ["--project", "app"]])
def test_a_scoped_replace_of_the_generated_file_is_refused_and_keeps_the_edit(
        lo, tmp_path, capsys, scoped):
    from moxi_loadout import stores

    app = tmp_path / "app"
    app.mkdir()
    edited = _edited_generated_claude(lo, f'\n[project.{toml_string(app)}]\nskills = []\n')
    scoped = [s.replace("app", str(app)) for s in scoped]
    claude = harness.global_file("claude")
    assert cli.main(["install", "--replace=global:global@claude", *scoped]) == 3
    said = capsys.readouterr().out
    assert ("--replace global:global@claude: refused, since a run scoped with --user or "
            "--project leaves the global file out; run moxi loadout install --replace "
            "global:global@claude with neither") in said
    # Nothing deleted, nothing backed up: Claude still reads the edit through its link.
    assert _gen("claude").read_bytes() == edited
    assert os.path.realpath(claude) == str(_gen("claude"))
    assert claude.read_bytes() == edited
    assert not (stores.backups_dir() / "claude").exists()
    assert not displaced.root().exists()
    assert _rows(install.status(), "modified") == {"claude"}


def test_the_pages_replace_of_the_generated_file_writes_it_again(lo, capsys):
    edited = _edited_generated_claude(lo)
    claude = harness.global_file("claude")
    # The verb the page's job runs for this row (test_page holds the act to argv).
    assert cli.main(["install", "--replace=global:global@claude", "--json"]) == 0
    capsys.readouterr()
    assert os.path.realpath(claude) == str(_gen("claude"))
    assert "My own line." not in claude.read_text() and "Claude only." in claude.read_text()
    kept = list(displaced.root().glob("*/claude/claude.md"))
    assert [k.read_bytes() for k in kept] == [edited]
    assert "claude" not in _rows(install.status(), "modified")


def test_a_scoped_replace_of_a_managed_block_is_refused(lo):
    mode(lo, "managed")
    assert install.install().code == 0
    path = harness.global_file("codex")
    path.write_text(path.read_text().replace("Be brief.", "Be long."))
    edited = path.read_bytes()
    out = install.install(Scope(user=True), replace=["global:global@codex"])
    assert out.code == 3
    assert any(line.startswith("--replace global:global@codex: refused") for line in out.lines)
    assert path.read_bytes() == edited
    assert install.install(replace=["global:global@codex"]).code == 0
    assert "Be brief." in path.read_text()


def test_an_edited_generated_file_no_placement_uses_is_left_with_a_note(lo):
    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "if-absent")
    assert install.install().code == 0
    with open(_gen("claude"), "a") as fh:
        fh.write("Mine.\n")
    os.unlink(harness.global_file("claude"))
    harness.global_file("claude").write_text("theirs\n")
    out = install.install()
    assert _gen("claude").exists()
    assert any(str(_gen("claude")) in n and "edited by hand" in n for n in out.notes)


def test_a_lost_ledger_still_reads_the_generated_file_by_its_marker(lo):
    (lo / "global.codex.md").write_text("Codex only.\n")
    mode(lo, "if-absent")
    assert install.install().code == 0
    from moxi_loadout import ledger

    ledger.write({"placed": {}, "entries": []})
    assert install.install().code == 0
    assert install.status().code == 0
    assert os.path.realpath(harness.global_file("codex")) == str(_gen("codex"))


def test_a_run_killed_after_the_generated_file_is_written_ends_ok(lo, monkeypatch):
    from moxi_loadout import ledger

    (lo / "global.codex.md").write_text("Codex only.\n")
    mode(lo, "if-absent")
    with monkeypatch.context() as m:
        m.setattr(ledger, "write", lambda data: None)
        install.install()
    out = install.install()
    assert out.code == 0, out.text()
    assert not any(r.state == "modified" for r in out.rows)


def test_an_occupied_harness_file_gets_nothing_generated(lo):
    (lo / "global.claude.md").write_text("Claude only.\n")
    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    claude.write_text("")
    mode(lo, "if-absent")
    assert install.install().code == 0
    assert claude.read_text() == "" and not _gen("claude").exists()
    claude.unlink()
    out = install.install()
    assert out.code == 0, out.text()
    assert os.path.realpath(claude) == str(_gen("claude"))


@pytest.mark.usefixtures("needs_symlinks")
def test_a_user_link_reaching_a_re_pointed_placement_is_blocked(lo):
    claude, codex = harness.global_file("claude"), harness.global_file("codex")
    codex.parent.mkdir(parents=True)
    codex.symlink_to(claude)
    mode(lo, "if-absent")
    assert install.install().code == 0
    assert os.path.realpath(codex) == str(lo / "global.md")
    (lo / "global.claude.md").write_text("Claude only.\n")
    out = install.install()
    assert out.code == 3, out.text()
    assert _rows(out, "blocked") == {"claude", "codex"}
    assert link_target(codex) == str(claude)
    assert os.path.realpath(claude) == str(lo / "global.md")
    assert not _gen("claude").exists()


def test_mode_changes_with_parts_leave_nothing_of_the_old_mode(lo):
    for h in ("claude", "codex"):
        (lo / f"global.{h}.md").write_text(f"{h} only.\n")
    claude = harness.global_file("claude")
    mode(lo, "if-absent")
    assert install.install().code == 0
    assert os.path.realpath(claude) == str(_gen("claude"))
    assert cli.main(["global", "mode", "managed"]) == 0
    assert not claude.is_symlink() and claude.read_text().count("@") == 2
    assert not _gen("claude").exists()
    assert (lo / "global.claude.md").read_text() == "claude only.\n"
    assert cli.main(["global", "mode", "if-absent"]) == 0
    assert os.path.realpath(claude) == str(_gen("claude"))
    assert cli.main(["global", "remove"]) == 0
    assert not os.path.lexists(claude) and not _gen("claude").exists()
    assert cli.main(["global", "mode", "managed"]) == 0
    assert cli.main(["global", "remove"]) == 0
    assert not os.path.lexists(claude)


def test_if_absent_to_managed_keeps_an_edited_generated_file_placed(lo):
    from moxi import modules

    from moxi_loadout import teardown

    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "if-absent")
    assert install.install().code == 0
    with open(_gen("claude"), "a") as fh:
        fh.write("Mine.\n")
    edited = _gen("claude").read_bytes()
    assert cli.main(["global", "mode", "managed"]) == 3
    claude = harness.global_file("claude")
    assert os.path.realpath(claude) == str(_gen("claude"))
    assert _gen("claude").read_bytes() == edited
    assert cli.main(["global", "remove"]) == 3
    assert _gen("claude").read_bytes() == edited
    with pytest.raises(modules.Refused) as exc:
        teardown.teardown(say=lambda line: None)
    assert "global:global@claude" in str(exc.value)
    assert _gen("claude").read_bytes() == edited


# -- moving an existing install ------------------------------------------------------------

def _instructions_notes(out):
    warns = [line for level, line in out.global_lines if level == "warn"]
    lines = [n for n in out.lines if "instructions entry" in n]
    assert lines == [n for n in warns if "instructions entry" in n]
    return lines


def test_an_instructions_entry_naming_the_global_text_is_noted_and_left(lo):
    (lo / "global.codex.md").write_text("Codex only.\n")
    home = harness.opencode_home()
    home.mkdir(parents=True, exist_ok=True)
    (home / "rules.md").write_text("Theirs.\n")
    jsonc = home / "opencode.jsonc"
    tilde = "~/" + Path(os.path.relpath(lo / "global.codex.md", os.path.expanduser("~"))).as_posix()
    body = ('{\n  // the user\'s own config\n  "instructions": [\n'
            f'    "{tilde}",  /* a part, by ~ */\n    "rules.md",\n  ],\n}}\n')
    jsonc.write_text(body)
    plain = home / "opencode.json"
    plain.write_text(json.dumps({"instructions": [str(lo / "global.*")]}) + "\n")
    before = plain.read_bytes()
    mode(lo, "if-absent")
    out = install.install()
    assert out.code == 0, out.text()
    notes = _instructions_notes(out)
    assert len(notes) == 2, notes
    assert any(str(jsonc) in n and tilde in n for n in notes)
    assert any(str(plain) in n and "global.*" in n for n in notes)
    assert not any("rules.md" in n for n in notes)
    # Read, never written; and noted again on a later status.
    assert jsonc.read_text() == body and plain.read_bytes() == before
    assert len(_instructions_notes(install.status())) == 2


@pytest.mark.usefixtures("needs_symlinks")
def test_a_relative_instructions_entry_resolves_against_the_opencode_home(lo):
    home = harness.opencode_home()
    home.mkdir(parents=True, exist_ok=True)
    os.symlink(lo, home / "folder")
    (home / "opencode.json").write_text('{"instructions": ["folder/global.md"]}\n')
    mode(lo, "managed")
    assert len(_instructions_notes(install.status())) == 1
    mode(lo, "off")
    assert _instructions_notes(install.status()) == []


def _built(lo, *, prior=False):
    """The files and ledger an install before the per-harness parts left in managed
    mode: Claude's line, the Codex block, and OpenCode's `instructions` entry recorded
    (no OpenCode block). Returns OpenCode's `opencode.json`."""
    from moxi_loadout import ledger

    mode(lo, "managed")
    assert install.install().code == 0
    harness.global_file("opencode").unlink()
    config = harness.settings_file("opencode")
    shared = str(lo / "global.md")
    config.write_text(json.dumps({"instructions": [shared]}, indent=2) + "\n")
    data = ledger.read()
    data["entries"] = [r for r in data["entries"] if r.get("harness") != "opencode"
                       or r.get("item") != "global:global"]
    data["entries"].append({"item": "global:global", "harness": "opencode",
                            "file": str(config), "kind": "instructions",
                            "key": ["instructions", shared], "written": shared,
                            "prior": prior})
    ledger.write(data)
    return config


def test_an_install_moves_the_built_form_to_the_parts(lo):
    from moxi_loadout import globalfile

    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    claude.write_text("# Mine\n")
    config = _built(lo)
    # Before the next install, status reads the old entry stale and the block missing.
    out = install.status()
    assert {(r.harness, r.state) for r in out.rows if r.kind == "global"
            and r.harness == "opencode"} == {("opencode", "stale"), ("opencode", "missing")}
    for h in ("claude", "codex", "opencode"):
        (lo / f"global.{h}.md").write_text(f"Only {h}.\n")
    out = install.install()
    assert out.code == 0, out.text()
    assert _instructions_notes(out) == []
    shared = str(lo / "global.md")
    assert claude.read_text() == f"# Mine\n@{shared}\n@{lo / 'global.claude.md'}\n"
    for h in ("codex", "opencode"):
        part = str(lo / f"global.{h}.md")
        want = globalfile.block([shared, part], f"Be brief.\n\nOnly {h}.")
        assert harness.global_file(h).read_text() == want + ("" if want.endswith("\n")
                                                             else "\n")
    assert json.loads(config.read_text()) == {}
    assert install.status().code == 0


def test_a_prior_instructions_entry_is_left_and_noted(lo):
    config = _built(lo, prior=True)
    out = install.install()
    assert out.code == 0, out.text()
    notes = _instructions_notes(out)
    assert len(notes) == 1 and str(config) in notes[0], notes
    assert json.loads(config.read_text()) == {"instructions": [str(lo / "global.md")]}
    assert harness.global_file("opencode").exists()
    assert len(_instructions_notes(install.status())) == 1


def test_global_remove_takes_out_a_recorded_old_instructions_entry(lo):
    config = _built(lo)
    assert cli.main(["global", "remove"]) == 0
    assert json.loads(config.read_text()) == {}
    assert not harness.global_file("opencode").exists()


def test_the_built_claude_and_codex_forms_take_their_parts_in_one_install(lo):
    claude = harness.global_file("claude")
    claude.parent.mkdir(parents=True)
    mine = "# Mine\n"
    claude.write_text(mine)
    codex = harness.global_file("codex")
    codex.parent.mkdir(parents=True)
    codex.write_text("# Codex mine\n")
    mode(lo, "managed")
    assert install.install().code == 0    # the shared-only form, as built
    built = codex.read_text()
    (lo / "global.claude.md").write_text("Claude only.\n")
    (lo / "global.codex.md").write_text("Codex only.\n")
    out = install.install()
    assert out.code == 0, out.text()
    shared, cpart, xpart = (str(lo / n) for n in ("global.md", "global.claude.md",
                                                  "global.codex.md"))
    assert claude.read_text() == mine + f"@{shared}\n@{cpart}\n"
    assert built.startswith("# Codex mine\n\n<!-- moxi loadout: from ")
    assert codex.read_text() == "# Codex mine\n\n" + (
        f"<!-- moxi loadout: from {shared} and {xpart}; edit there -->\n"
        "Be brief.\n\nCodex only.\n<!-- moxi loadout end -->\n")
    assert cli.main(["global", "remove"]) == 0
    assert claude.read_text() == mine and codex.read_text() == "# Codex mine\n"


# -- show, status and the doctor -----------------------------------------------------------

def _doctor_global():
    from moxi_loadout import doctor

    return next(r for r in doctor.rows() if r.name == "global")


def test_show_names_the_files_each_harness_reads(lo, capsys):
    (lo / "global.claude.md").write_text("Claude only.\n")
    mode(lo, "managed")
    assert cli.main(["global", "show", "--json"]) == 0
    files = {f["harness"]: f for f in json.loads(capsys.readouterr().out)["files"]}
    assert files["claude"]["parts"] == [str(lo / "global.md"), str(lo / "global.claude.md")]
    assert files["codex"]["parts"] == [str(lo / "global.md")]
    assert files["claude"]["file"] == str(harness.global_file("claude"))
    assert cli.main(["global", "show"]) == 0
    text = capsys.readouterr().out
    assert f"claude reads {lo / 'global.md'} and {lo / 'global.claude.md'}\n" in text
    assert f"codex reads {lo / 'global.md'}, no part\n" in text
    # If-absent names them too; off names none.
    mode(lo, "if-absent")
    placed = {f["harness"]: f for f in install.global_preview()["files"]}
    assert placed["claude"]["parts"] == [str(lo / "global.md"), str(lo / "global.claude.md")]
    mode(lo, "off")
    assert all(f["parts"] == [] for f in install.global_preview()["files"])


def test_the_doctor_row_names_each_harness_state_and_parts(lo):
    (lo / "global.claude.md").write_text("Claude only.\n")
    (lo / "global.opencode.md").write_text("OpenCode only.\n")
    (lo / "global.claud.md").write_text("Never read.\n")
    (lo / "global.old.md").write_text("Kept aside.\n")
    mode(lo, "managed")
    assert install.install().code == 0
    row = _doctor_global()
    assert row.state == "ok", row.detail
    assert row.detail.startswith("mode managed: claude ok (global.md, global.claude.md), "
                                 "codex ok (global.md), opencode ok (global.md, "
                                 "global.opencode.md)")
    assert "global.claud.md" in row.detail and "global.old.md" not in row.detail


def test_a_codex_override_file_warns_that_the_block_doesnt_reach_codex(lo):
    mode(lo, "managed")
    override = harness.codex_home() / "AGENTS.override.md"
    override.parent.mkdir(parents=True, exist_ok=True)
    override.write_text("\n")    # only whitespace: Codex reads AGENTS.md
    assert install.install().code == 0
    assert _doctor_global().state == "ok"
    override.write_text("Override.\n")
    out = install.status()
    assert out.code == 0 and any("AGENTS.override.md" in line for line in out.lines)
    row = _doctor_global()
    assert row.state == "warn" and "AGENTS.override.md" in row.detail
    assert row.problem == ("A harness is not using the global instructions the way "
                           "loadout set them")
    assert row.fix_words == "Compare each harness file with what loadout would write"
    assert row.fix_command == "moxi loadout global show --diff"
    assert override.read_text() == "Override.\n"
    mode(lo, "off")
    assert install.install().code == 0
    assert _doctor_global().state == "ok"


@pytest.mark.usefixtures("needs_symlinks")
def test_harness_files_that_are_one_file_warn_in_the_doctor_row(lo):
    mode(lo, "managed")
    claude, codex = harness.global_file("claude"), harness.global_file("codex")
    claude.parent.mkdir(parents=True)
    claude.write_text("Mine.\n")
    codex.parent.mkdir(parents=True)
    os.symlink(claude, codex)
    install.install()
    row = _doctor_global()
    assert row.state == "warn" and "are one file" in row.detail
    assert str(claude) in row.detail and str(codex) in row.detail
    assert row.problem == ("A harness is not using the global instructions the way "
                           "loadout set them")
    assert row.fix_command == "moxi loadout global show --diff"


# -- OpenCode's home and its reading of Claude's file -----------------------------------------

def test_opencode_config_dir_moves_the_block_but_not_the_skills_row(lo, tmp_path, monkeypatch):
    from moxi_loadout import harness_row, homes

    elsewhere = tmp_path / "opencode-config"
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(elsewhere))
    mode(lo, "managed")
    assert install.install().code == 0
    assert "Be brief." in (elsewhere / "AGENTS.md").read_text()
    assert harness.settings_file("opencode") == elsewhere / "opencode.json"
    assert not (harness.opencode_xdg_home() / "AGENTS.md").exists()
    # The page's comparison reads OpenCode's home where its AGENTS.md goes.
    assert homes.places()(os.environ)["OpenCode's home"] == elsewhere
    # The row's skills and agents folders keep the XDG form.
    assert harness_row.wanted()["skills"] == "~/.config/opencode/skills"


def _reads_claude(out):
    return [line for level, line in out.global_lines
            if level == "warn" and "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT" in line]


@pytest.mark.parametrize("name", ["managed", "if-absent"])
def test_opencode_reading_claudes_part_is_warned(lo, tmp_path, monkeypatch, name):
    (lo / "global.claude.md").write_text("Claude only.\n")
    (lo / "global.opencode.md").mkdir()    # unreadable as a text
    harness.opencode_home().mkdir(parents=True, exist_ok=True)
    mode(lo, name)
    out = install.install()
    assert not harness.global_file("opencode").exists()
    warns = _reads_claude(out)
    assert len(warns) == 1 and warns[0] in out.lines, out.text()
    assert str(harness.global_file("claude")) in warns[0]
    assert str(lo / "global.claude.md") in warns[0] and "global.opencode.md" in warns[0]
    assert len(_reads_claude(install.status())) == 1
    row = _doctor_global()
    assert row.state == "warn" and "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT" in row.detail
    assert row.problem == ("A harness is not using the global instructions the way "
                           "loadout set them")
    assert row.fix_words == "Compare each harness file with what loadout would write"
    assert row.fix_command == "moxi loadout global show --diff"
    # Fixed: the block is written, and nothing is said.
    (lo / "global.opencode.md").rmdir()
    out = install.install()
    assert out.code == 0 and _reads_claude(out) == [], out.text()
    # With Claude's home elsewhere, OpenCode's ~/.claude/CLAUDE.md isn't loadout's.
    (lo / "global.opencode.md").mkdir()
    harness.global_file("opencode").unlink()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-elsewhere"))
    assert _reads_claude(install.install()) == []
    assert _reads_claude(install.status()) == []


def test_no_warn_while_opencode_has_no_home_or_claude_no_part(lo):
    (lo / "global.opencode.md").mkdir()
    mode(lo, "managed")
    (lo / "global.claude.md").write_text("Claude only.\n")
    assert _reads_claude(install.install()) == []    # no OpenCode home folder
    harness.opencode_home().mkdir(parents=True, exist_ok=True)
    (lo / "global.claude.md").unlink()
    assert _reads_claude(install.install()) == []    # no part for Claude
