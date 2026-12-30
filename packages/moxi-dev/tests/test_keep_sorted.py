"""The keep-sorted check: what it refuses in a block and a README, what it lets through,
and that two additions merge apart unless they sort into the same gap.

The blocks here are built from lines, so this file holds no block of its own."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

import pytest

from moxi_dev import keep_sorted, prose

MARK = "keep-sorted"
ROOT = Path(__file__).resolve().parents[1]


def block(*entries: str, indent: str = "    ", comment: str = "#") -> str:
    """A list with a marked block of `entries` (lines, each indented by `indent`)."""
    lines = ["__all__ = [", f"{indent}{comment} {MARK} start"]
    lines += [f"{indent}{line}" for line in entries]
    lines += [f"{indent}{comment} {MARK} end", "]", ""]
    return "\n".join(lines)


def hits(text: str, suffix: str = ".py") -> list[str]:
    return [hit.what for hit in keep_sorted.blocks("x" + suffix, text, suffix)]


def git_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def test_the_core_module_tables_are_guarded():
    targets = (
        ("src/moxi_dev/contract.py", "CORE_MODULES = frozenset({"),
        ("tests/test_contract_rules.py", "    shared = ("),
    )
    for path, start in targets:
        source = (ROOT / path).read_text(encoding="utf-8")
        block_source = source.split(start, 1)[1]
        assert block_source.lstrip("\n").splitlines()[0].strip() == "# keep-sorted start"


# --- refused ------------------------------------------------------------------------------


def test_a_blank_line_inside_a_block_is_refused():
    assert hits(block('"a",', "", '"b",')) == ["a blank line inside a block"]


def test_a_line_less_indented_than_the_block_is_refused():
    text = block('"a",', '"b",').replace('    "b",', '  "b",')
    assert hits(text) == ["a line less indented than the block's first"]


def test_a_block_that_never_ends_is_refused():
    text = f"x = [\n    # {MARK} start\n    1,\n]\n"
    assert hits(text) == ["a block that never ends"]


def test_an_end_with_no_start_is_refused():
    assert hits(f"x = [\n    1,\n    # {MARK} end\n]\n") == ["a block ends that never started"]


def test_a_start_inside_a_block_is_refused():
    text = block('"a",', f"# {MARK} start", '"b",')
    assert hits(text) == ["a block starts inside another"]


def test_entries_out_of_order_are_refused_and_named():
    found = keep_sorted.blocks("pkg/x.py", block('"b",', '"a",'), ".py")
    assert [str(hit) for hit in found] == [
        "pkg/x.py:4: keep-sorted: '\"a\",' sorts before '\"b\",'; move it up to its "
        f"sorted place; {keep_sorted.FIX}"]


def test_a_duplicate_entry_is_refused():
    assert hits(block('"a",', '"a",')) == ["'\"a\",' is there twice"]


def test_two_items_in_one_entry_are_refused():
    assert hits(block('"a", "b",', '"c",')) == ["'\"a\", \"b\",' holds more than one item"]


def test_a_missing_trailing_comma_is_refused_where_the_others_have_one():
    assert hits(block('"a",', '"b"')) == [
        "'\"b\"' has no trailing comma where the other entries have one"]


def test_a_numbered_readme_heading_is_refused(tmp_path):
    package = git_repo(tmp_path / "repo") / "packages" / "p"
    package.mkdir(parents=True)
    (package / "README.md").write_text("# p\n\n## 1. Install\n\n### 2.1 More\n\n## Use\n",
                                       encoding="utf-8")
    assert [str(hit) for hit in keep_sorted.scan(package)] == [
        "packages/p/README.md:3: keep-sorted: the heading '## 1. Install' is numbered; take "
        f"the number out, so a new section changes no other heading; {keep_sorted.FIX}",
        "packages/p/README.md:5: keep-sorted: the heading '### 2.1 More' is numbered; take "
        f"the number out, so a new section changes no other heading; {keep_sorted.FIX}"]


def test_a_package_with_a_block_and_no_test_is_unguarded(tmp_path):
    root = git_repo(tmp_path / "repo")
    for name in ("marked", "guarded", "plain"):
        (root / "packages" / name / "src").mkdir(parents=True)
    (root / "packages" / "marked" / "src" / "m.py").write_text(block('"a",'), encoding="utf-8")
    (root / "packages" / "guarded" / "src" / "m.ts").write_text(
        block("a,", comment="//"), encoding="utf-8")
    (root / "packages" / "guarded" / "tests").mkdir()
    (root / "packages" / "guarded" / keep_sorted.TEST).write_text("", encoding="utf-8")
    (root / "packages" / "plain" / "src" / "m.py").write_text("x = 1\n", encoding="utf-8")
    found = keep_sorted.unguarded(root)
    assert [(hit.path, hit.line) for hit in found] == [("packages/marked/src/m.py", 2)]
    assert "packages/marked keeps sorted blocks and has no tests/test_keep_sorted.py" in str(
        found[0])
    assert [str(hit) for hit in keep_sorted.check(root / "packages" / "guarded")] == [
        str(found[0])]


# --- no repository, or one git can't read ------------------------------------------------


def test_check_skips_where_the_files_are_in_no_repository(tmp_path):
    held = [str(at) for at in tmp_path.resolve().parents if (at / ".git").exists()]
    assert held == [], "this test needs a temp directory outside any git repository"
    package = tmp_path / "copy" / "packages" / "p"
    package.mkdir(parents=True)
    (package / "m.py").write_text(block('"b",', '"a",'), encoding="utf-8")
    with pytest.raises(unittest.SkipTest, match="not in a git repository"):
        keep_sorted.check(package)


@pytest.mark.parametrize("holder", ["the package", "a directory above it"])
def test_check_fails_where_there_is_a_repository_and_git_fails(tmp_path, holder):
    package = tmp_path / "copy" / "packages" / "p"
    package.mkdir(parents=True)
    root = package if holder == "the package" else tmp_path / "copy"
    # What a worktree's copy holds: a `.git` file naming a repository that isn't there.
    (root / ".git").write_text(f"gitdir: {tmp_path / 'gone'}\n", encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError):
        keep_sorted.check(package)


# --- accepted -----------------------------------------------------------------------------


def test_a_hanging_indent_entry_is_one_entry():
    assert hits(block("a=1,", "b=call(x,", "       y),", "c=2,")) == []


def test_an_entry_closing_on_its_own_line_is_one_entry():
    assert hits(block("a=1,", "b=call(", "    x,", "    y,", "),", "c=2,")) == []


def test_both_multi_line_forms_mixed_give_the_same_key():
    hanging = block("a=1,", "b=call(x,", "       y),", "c=2,")
    closing = block("a=1,", "b=call(", "    x,", "    y),", "c=2,")
    assert hits(hanging) == hits(closing) == []
    assert hits(block("b=call(x,", "       y),", "b=call(", "    x,", "    y),")) == [
        "'b=call(x,y),' is there twice"]


def test_a_comment_goes_with_the_entry_after_it():
    assert hits(block('"a",', "# why b is here", '"b",  # and a trailing one, with commas',
                      '"c",')) == []


def test_a_typescript_brace_list_is_a_block():
    text = (f"import {{\n  // {MARK} start\n  alpha,\n  beta,\n  // {MARK} end\n}} from "
            '"./x";\n')
    assert hits(text, ".ts") == []
    assert hits(text.replace("alpha", "gamma"), ".ts") == ["'beta,' sorts before 'gamma,'"]


def test_from_dot_import_sorts_before_from_dot_module_import():
    text = "\n".join([f"# {MARK} start", "from . import catalog", "from . import slots",
                      "from .catalog import BadValue", "from .catalog import Refused",
                      f"# {MARK} end", ""])
    assert hits(text) == []


def test_a_numbered_heading_inside_a_fence_is_let_through(tmp_path):
    package = git_repo(tmp_path / "repo")
    (package / "README.md").write_text(
        "# p\n\n```sh\n## 1. not a heading\n```\n\n~~~~\n## 2. nor this\n```\n~~~~\n",
        encoding="utf-8")
    assert keep_sorted.scan(package) == []


def test_crlf_line_ends_read_as_lf(tmp_path):
    package = git_repo(tmp_path / "repo")
    (package / "m.py").write_bytes(block('"a",', 'b=call(', '    x,', '),').replace(
        "\n", "\r\n").encode("utf-8"))
    assert keep_sorted.scan(package) == []
    (package / "m.py").write_bytes(block('"b",', '"a",').replace("\n", "\r\n").encode())
    assert [hit.what for hit in keep_sorted.scan(package)] == ["'\"a\",' sorts before '\"b\",'"]


# --- two additions merge apart unless they sort into one gap -----------------------------


def merged(tmp_path: Path, ours: str, theirs: str) -> int:
    base = block('"b",', '"d",', '"f",')
    files = []
    for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
        (tmp_path / name).write_text(text, encoding="utf-8")
        files.append(str(tmp_path / name))
    return subprocess.run(["git", "merge-file", "-q", *files], check=False).returncode


def test_additions_in_different_gaps_merge_clean(tmp_path):
    # Neighbouring gaps, one entry apart, are the closest two additions come.
    assert merged(tmp_path, block('"b",', '"c",', '"d",', '"f",'),
                  block('"b",', '"d",', '"e",', '"f",')) == 0
    assert hits((tmp_path / "ours").read_text(encoding="utf-8")) == []


def test_additions_in_one_gap_conflict(tmp_path):
    assert merged(tmp_path, block('"b",', '"c",', '"d",', '"f",'),
                  block('"b",', '"cc",', '"d",', '"f",')) > 0


# --- prose.prose_lines --------------------------------------------------------------------


def test_prose_lines_leave_out_fences_of_backticks_and_tildes():
    text = "a\n```\nb\n````\nc\n~~~\nd\n```\ne\n~~~\nf\n   ```py\ng\n```\nh\n"
    assert list(prose.prose_lines(text)) == [(1, "a"), (5, "c"), (11, "f"), (15, "h")]


def test_prose_lines_close_a_fence_only_with_its_own_character_at_least_as_long():
    text = "````\n```\n~~~~\n````\nout\n"
    assert list(prose.prose_lines(text)) == [(5, "out")]
