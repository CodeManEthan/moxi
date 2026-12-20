"""The observed first-turn token table and its path lookup."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_launcher import brief_text

FILES = {
    "/f", "/a/b.txt", "~/t.txt", "./r.txt", "../u.txt", "r.txt", "s/r.txt",
    "Makefile", "/a/sp ace.txt", "r l.txt", "/a/ba`ck", "/é.txt",
    "C:\\a\\b.txt", "C:/a/b.txt", ".\\r.txt", "example.com", "/x/host",
    "property", "name", "@scope/name", "scope2/name", "types/node", "/evil",
    "/evil`",
}


def lookup(path: str) -> str | None:
    """The fixed file tree used by the observed table."""
    if path in FILES:
        return "file"
    return "dir" if path.rstrip("/") in ("/a", "@scope") else None


FENCE = "```"
CASES = [
    ("see @/f now", "see `@/f` now", "see `@/f` now"),
    ("@/f", "`@/f`", "`@/f`"),
    ("@~/t.txt x", "`@~/t.txt` x", "`@~/t.txt` x"),
    ("@./r.txt x", "`@./r.txt` x", "`@./r.txt` x"),
    ("@../u.txt x", "`@../u.txt` x", "`@../u.txt` x"),
    ("@r.txt, @s/r.txt", "`@r.txt`, `@s/r.txt`", "@r.txt, `@s/r.txt`"),
    ("run @Makefile x", "run `@Makefile` x", "run `@Makefile` x"),
    ("in @/a x", "in `@/a` x", "="),
    ("in @/a/ x", "in `@/a/` x", "="),
    ('@"/a/sp ace.txt" x', '`@"/a/sp ace.txt"` x', "="),
    ('@"r l.txt".', '`@"r l.txt"`.', "="),
    ("@/a/sp ace.txt", "=", "="),
    ("@/f#line=1-5 x", "`@/f#line=1-5` x", "="),
    ("@/f:3 x", "=", "`@/f:3` x"),
    ("@/f:3-5 x", "=", "="),
    ("@/f. Then", "`@/f`. Then", "="),
    ("@/f, then", "`@/f`, then", "="),
    ("(see @/f) x", "(see `@/f`) x", "="),
    ("  @/f x", "  `@/f` x", "  `@/f` x"),
    ("- @/f x", "- `@/f` x", "- `@/f` x"),
    ("1. @/f\n2. y", "1. `@/f`\n2. y", "1. `@/f`\n2. y"),
    ("a\t@/f\u00a0b", "a\t`@/f`\u00a0b", "a\t`@/f`\u00a0b"),
    ("a\ufeff@/f b", "a\ufeff`@/f` b", "a\ufeff`@/f` b"),
    ("a。@/f b", "a。`@/f` b", "a。`@/f` b"),
    ("a\r\n@/f\r\nb", "a\r\n`@/f`\r\nb", "a\r\n`@/f`\r\nb"),
    ("> @/f x", "> `@/f` x", "> `@/f` x"),
    (f"{FENCE}\ncurl -d @/f x\n{FENCE}",
     f'{FENCE}\ncurl -d "@/f" x\n{FENCE}',
     f'{FENCE}\ncurl -d "@/f" x\n{FENCE}'),
    (f'{FENCE}\nx "see @/f y"\n{FENCE}',
     f"{FENCE}\nx \"see '@/f' y\"\n{FENCE}",
     f"{FENCE}\nx \"see '@/f' y\"\n{FENCE}"),
    (f'{FENCE}sh\ncat @"/a/sp ace.txt"\n{FENCE}',
     f'{FENCE}sh\ncat "@/a/sp ace.txt"\n{FENCE}', "="),
    ("~~~\n@/f\n~~~\n@/f", "~~~\n\"@/f\"\n~~~\n`@/f`",
     "~~~\n\"@/f\"\n~~~\n`@/f`"),
    (f"- x\n  {FENCE}\n  @/f\n  {FENCE}\n@/f",
     f'- x\n  {FENCE}\n  "@/f"\n  {FENCE}\n`@/f`',
     f'- x\n  {FENCE}\n  "@/f"\n  {FENCE}\n`@/f`'),
    ("run `see @/f` x", 'run `see "@/f"` x', "="),
    ("run `see @/f y` x", 'run `see "@/f" y` x', 'run `see "@/f" y` x'),
    ("run ``see @/f `` x", 'run ``see "@/f" `` x', 'run ``see "@/f" `` x'),
    ("run `@/f y` x", "=", 'run `"@/f" y` x'),
    ("a ` b @/f c", "a ` b `@/f` c", "a ` b `@/f` c"),
    ("run `@/f` x", "=", "="),
    ("(@/f) x", "=", "="),
    ("(@/f ) x", "=", "(`@/f` ) x"),
    ("x=@/f y", "=", "x=`@/f` y"),
    ("@@/f y", "=", "@`@/f` y"),
    ("@/a/ba`ck x", '"@/a/ba`ck" x', '"@/a/ba`ck" x'),
    ("@/é.txt x", "`@/é.txt` x", "`@/é.txt` x"),
    ("@C:\\a\\b.txt x", "`@C:\\a\\b.txt` x", "`@C:\\a\\b.txt` x"),
    ("@C:/a/b.txt x", "`@C:/a/b.txt` x", "`@C:/a/b.txt` x"),
    ("@.\\r.txt x", "`@.\\r.txt` x", "`@.\\r.txt` x"),
    ("@/evil x", "`@/evil` x", '"@/evil" x'),
    ("mail me@example.com now", "=", "="),
    ("user@host:/f x", "=", "="),
    ("git@github.com:o/r.git", "=", "="),
    ("https://u@h/f and https://x.y/@name/z", "=", "="),
    ('@app.route("/x")\ndef y(): ...', "=", "="),
    ("    @staticmethod\n    def x(): ...", "=", "="),
    ("ask @someone here", "=", "="),
    ("@/no/such.txt", "=", "="),
    ("/f is the log", "=", "="),
    ("", "=", "="),
    ("an @ alone", "=", "="),
    ("use @types/node x", "use `@types/node` x", "use `@types/node` x"),
    ("use @scope2/name x", "use `@scope2/name` x", "use `@scope2/name` x"),
    ("use @@scope/name x", "use `@@scope/name` x", "use `@@scope/name` x"),
    ("ask @name x", "ask `@name` x", "ask `@name` x"),
    ("@property\ndef x", "`@property`\ndef x", "`@property`\ndef x"),
    (f"{FENCE}py\n@property\n{FENCE}",
     f'{FENCE}py\n"@property"\n{FENCE}',
     f'{FENCE}py\n"@property"\n{FENCE}'),
]


@pytest.mark.parametrize("harness,index", [("claude", 1), ("grok", 2)])
@pytest.mark.parametrize("text,claude,grok", CASES)
def test_the_observed_table_is_preserved(text, claude, grok, harness, index):
    wanted = (text, claude, grok)[index]
    wanted = text if wanted == "=" else wanted
    got = brief_text.plain(text, harness, lookup)
    assert got == wanted
    assert brief_text.plain(got, harness, lookup) == got
    assert brief_text.attached(got, harness, lookup) == []


def test_an_unlisted_reader_keeps_every_character():
    text = "@/f\n`@name`\n"
    assert brief_text.plain(text, "codex", lookup) == text


def test_a_name_inside_a_url_follows_the_same_lookup():
    at = lambda path: "file" if path == "name/z" else None
    text = "see https://x.y/@name/z now"
    assert brief_text.plain(text, "grok", at) == "see https://x.y/`@name/z` now"


def test_the_disk_lookup_reads_present_home_and_future_tree_paths(tmp_path):
    work = tmp_path / "work"
    home = tmp_path / "home"
    work.mkdir()
    home.mkdir(exist_ok=True)
    (work / "present.txt").write_text("x")
    (home / "home.txt").write_text("x")
    tree = brief_text.GitTree(
        root=work,
        files=frozenset({"future.txt", "sub/child.txt"}),
        tracked_dir_names=frozenset({"sub"}),
    )
    at = brief_text.on_disk(str(work), home=str(home), tree=tree)
    assert at("present.txt") == "file"
    assert at("~/home.txt") == "file"
    assert at("future.txt") == "file"
    assert at("sub") == "dir"
    assert at("missing.txt") is None


@pytest.mark.parametrize("words", [
    ["--worktree"], ["--worktree=name"], ["-w"], ["-wname"],
])
def test_each_spelling_requests_the_commit_tree(words):
    assert brief_text.opens_worktree(words)
    assert not brief_text.opens_worktree(["--worktree-ref", "main"])
