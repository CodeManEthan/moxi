"""The keep-sorted check over this package: marked lists stay sorted, one entry per line,
and the README's headings carry no number."""

from pathlib import Path

from moxi_dev import keep_sorted

ROOT = Path(__file__).resolve().parents[1]


def test_marked_lists_stay_sorted():
    assert [str(hit) for hit in keep_sorted.check(ROOT)] == []


def test_the_new_shared_lists_are_guarded():
    targets = (
        ("cli.py", "_VERBS: dict[str, Callable] = {"),
        ("design_block.py", "__all__ = ["),
        ("freezing.py", "__all__ = ["),
        ("marking.py", "__all__ = ["),
        ("searching.py", "__all__ = ["),
        ("since.py", "__all__ = ["),
        ("tagging.py", "__all__ = ["),
        ("tracing.py", "__all__ = ["),
    )
    for name, start in targets:
        source = (ROOT / "src" / "moxi_rounds" / name).read_text(encoding="utf-8")
        block_source = source.split(start, 1)[1]
        assert block_source.startswith("\n    # keep-sorted start\n")


def test_ordered_cli_declarations_keep_one_entry_per_line():
    source = (ROOT / "src" / "moxi_rounds" / "cli.py").read_text(encoding="utf-8")
    declarations = source.split("_DECLARE: tuple[Callable, ...] = (", 1)[1].split(
        "#: Each verb's name", 1)[0]
    assert all(line.count("_declare_") <= 1 for line in declarations.splitlines())
