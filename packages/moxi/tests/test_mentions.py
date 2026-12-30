"""The core's mentions: the names a harness would attach, made plain, and the disk lookup."""

from __future__ import annotations

import errno
import os
import random
import time

import pytest

from moxi import mentions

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
    got = mentions.plain(text, harness, lookup)
    assert got == wanted
    assert mentions.plain(got, harness, lookup) == got
    assert mentions.attached(got, harness, lookup) == []


def test_an_unlisted_reader_keeps_every_character():
    text = "@/f\n`@name`\n"
    assert mentions.plain(text, "codex", lookup) == text


def test_a_name_inside_a_url_follows_the_same_lookup():
    url_lookup = lambda path: "file" if path == "name/z" else None
    text = "see https://x.y/@name/z now"
    assert mentions.plain(text, "grok", url_lookup) == "see https://x.y/`@name/z` now"


def test_the_disk_lookup_reads_present_and_home_paths(tmp_path):
    work = tmp_path / "work"
    home = tmp_path / "home"
    work.mkdir()
    home.mkdir(exist_ok=True)
    (work / "present.txt").write_text("x", encoding="utf-8")
    (work / "sub").mkdir()
    (home / "home.txt").write_text("x", encoding="utf-8")
    disk = mentions.on_disk(str(work), home=str(home))
    assert disk("present.txt") == "file"
    assert disk("sub") == "dir"
    assert disk("~/home.txt") == "file"
    assert disk(str(work / "present.txt")) == "file"
    assert disk("missing.txt") is None
    assert disk("~/missing.txt") is None


# -- the second lookup ----------------------------------------------------------------

def _asking(answer: mentions.PathKind) -> tuple[list[str], mentions.PathLookup]:
    """A second lookup that records each path it is asked with and gives ``answer``."""
    asked: list[str] = []

    def second(path: str) -> mentions.PathKind:
        asked.append(path)
        return answer

    return asked, second


def test_the_second_lookup_is_asked_with_the_home_in_place_of_the_tilde(tmp_path):
    work = tmp_path / "work"
    home = tmp_path / "home"
    work.mkdir()
    home.mkdir(exist_ok=True)
    asked, second = _asking(None)
    disk = mentions.on_disk(str(work), home=str(home), second=second)
    assert disk("~/later.txt") is None
    assert disk("sub/later.txt") is None
    absolute = str(tmp_path / "elsewhere" / "later.txt")
    assert disk(absolute) is None
    assert asked == [str(home) + "/later.txt", "sub/later.txt", absolute]


@pytest.mark.parametrize("answer", ["file", "dir", None])
def test_the_second_lookup_answers_for_a_missing_name(tmp_path, answer):
    asked, second = _asking(answer)
    disk = mentions.on_disk(str(tmp_path), second=second)
    assert disk("later.txt") == answer
    assert asked == ["later.txt"]


def test_the_second_lookup_answers_below_a_file_on_disk(tmp_path):
    (tmp_path / "plain.txt").write_text("x", encoding="utf-8")
    asked, second = _asking("file")
    disk = mentions.on_disk(str(tmp_path), second=second)
    below = os.path.join("plain.txt", "later.txt")
    assert disk(below) == "file"
    assert asked == [below]


def test_a_file_from_the_second_lookup_wins_over_a_dir_on_disk(tmp_path):
    (tmp_path / "pkg").mkdir()
    asked, second = _asking("file")
    disk = mentions.on_disk(str(tmp_path), second=second)
    assert disk("pkg") == "file"
    assert asked == ["pkg"]


@pytest.mark.parametrize("answer", ["dir", None, "other"])
def test_a_dir_on_disk_stays_a_dir_unless_the_second_lookup_says_file(
        tmp_path, answer):
    (tmp_path / "pkg").mkdir()
    asked, second = _asking(answer)
    disk = mentions.on_disk(str(tmp_path), second=second)
    assert disk("pkg") == "dir"
    assert asked == ["pkg"]


def test_the_second_lookup_is_not_asked_for_a_present_or_unknowable_name(
        tmp_path, monkeypatch):
    (tmp_path / "present.txt").write_text("x", encoding="utf-8")
    asked, second = _asking("dir")
    disk = mentions.on_disk(str(tmp_path), second=second)
    assert disk("present.txt") == "file"
    assert disk("bad\0name") is None

    def raise_err(err):
        def fake_lstat(_path):
            raise err
        monkeypatch.setattr(os, "lstat", fake_lstat)

    raise_err(OSError(errno.EINVAL, "invalid"))
    assert disk("bad_name") is None
    raise_err(OSError(errno.ENAMETOOLONG, "too long"))
    assert disk("a" * 300) is None
    raise_err(PermissionError(errno.EACCES, "denied"))
    assert disk("locked.txt") == "file"
    assert asked == []


# -- real-disk lookup for invalid, overlong and unreadable names ----------------------

INVALID_AND_OVERLONG_TEXTS = [
    '@app.route("/x")',
    "@Foo<T> x",
    "who @me? yes",
    "@*.py x",
    "@a|b x",
    "@" + "a" * 300 + " x",
]


@pytest.mark.parametrize("harness", ["claude", "grok"])
@pytest.mark.parametrize("text", INVALID_AND_OVERLONG_TEXTS)
def test_invalid_and_overlong_names_stay_unchanged_against_a_real_dir(
        tmp_path, harness, text):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert mentions.plain(text, harness, mentions.on_disk(str(empty_dir))) == text


def test_unreadable_and_dangling_paths_count_while_invalid_errors_do_not(
        tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    disk = mentions.on_disk(str(work_dir))

    # Dangling symlink counts as a file where symlinks are supported.
    broken = work_dir / "broken"
    try:
        broken.symlink_to(work_dir / "missing.txt")
    except OSError:
        pass
    else:
        assert disk("broken") == "file"

    # An existing path inside an unreadable directory counts as a file on POSIX.
    if os.name != "nt" and os.geteuid() != 0:
        locked_dir = work_dir / "locked"
        locked_dir.mkdir()
        (locked_dir / "secret.txt").write_text("x", encoding="utf-8")
        locked_dir.chmod(0o000)
        try:
            assert disk("locked/secret.txt") == "file"
        finally:
            locked_dir.chmod(0o700)

    def raise_err(err):
        def fake_lstat(_path):
            raise err
        monkeypatch.setattr(os, "lstat", fake_lstat)

    raise_err(PermissionError(errno.EACCES, "denied"))
    assert disk("some_file.txt") == "file"

    raise_err(OSError(errno.EINVAL, "invalid"))
    assert disk("bad_name") is None

    raise_err(OSError(errno.ENAMETOOLONG, "too long"))
    assert disk("a" * 300) is None

    win_invalid = OSError(errno.EINVAL, "invalid syntax")
    win_invalid.winerror = 123
    raise_err(win_invalid)
    assert disk('app.route("/x")') is None

    win_sharing = OSError(errno.EACCES, "sharing violation")
    win_sharing.winerror = 32
    raise_err(win_sharing)
    assert disk("locked.txt") == "file"


# -- re-read from the start after dropping @ ------------------------------------------

def test_dropped_prefix_is_rechecked_until_nothing_matches():
    claude_files = {"a @b", "b"}
    claude_lookup = lambda path: "file" if path in claude_files else None
    got_claude = mentions.plain('see @"a @b"', "claude", claude_lookup)
    assert mentions.attached(got_claude, "claude", claude_lookup) == []
    assert mentions.plain(got_claude, "claude", claude_lookup) == got_claude

    grok_files = {"@f", "f", "f`", 'f"', "f'"}
    grok_lookup = lambda path: "file" if path in grok_files else None
    got_grok = mentions.plain("@@f", "grok", grok_lookup)
    assert mentions.attached(got_grok, "grok", grok_lookup) == []
    assert mentions.plain(got_grok, "grok", grok_lookup) == got_grok


def test_random_combinations_leave_nothing_attached_and_are_idempotent():
    files = {"f", "a", "b", "a @b", "f#x", "s/r", "f:3", "@f", "a`b", "f'", 'f"', "f`"}
    random_lookup = lambda path: (
        "file" if path in files else ("dir" if path.rstrip("/") == "s" else None))
    pieces = [
        "@", "@f", "@a", "f", " ", "\n", "`", "``", "```\n", '"', "'", '@"a @b"',
        '@"f"', "#x", ":3", "@s/", "@s/r", ".", "(", ")", "@@f", "~~~\n", "> ",
        "- ", "。", "@a`b", "x", "é", "/", "@f'", '@f"',
    ]
    rng = random.Random(4)
    for harness in ("claude", "grok"):
        for _ in range(500):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 7)))
            got = mentions.plain(text, harness, random_lookup)
            assert mentions.attached(got, harness, random_lookup) == [], (harness, text, got)
            assert mentions.plain(got, harness, random_lookup) == got, (harness, text, got)


# -- memoized lookup and linear time for large texts ----------------------------------

@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_each_distinct_name_is_looked_up_once(harness):
    counts: dict[str, int] = {}

    def counting_lookup(path: str) -> str | None:
        counts[path] = counts.get(path, 0) + 1
        return "file" if path in ("f.txt", "name") else None

    text = "see @f.txt and @name here\n" * 100
    got = mentions.plain(text, harness, counting_lookup)
    assert got == "see `@f.txt` and `@name` here\n" * 100
    assert counts["f.txt"] == 1
    assert counts["name"] == 1


@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_two_thousand_names_finish_within_linear_bound(tmp_path, harness):
    work_dir = tmp_path / "many"
    work_dir.mkdir()
    (work_dir / "f.txt").write_text("x", encoding="utf-8")
    (work_dir / "name").write_text("x", encoding="utf-8")
    text = "see @f.txt and @name here\n" * 1000
    expected = "see `@f.txt` and `@name` here\n" * 1000
    started = time.monotonic()
    got = mentions.plain(text, harness, mentions.on_disk(str(work_dir)))
    elapsed_s = time.monotonic() - started
    assert got == expected
    assert elapsed_s < 2.0, f"{harness} took {elapsed_s:.2f}s for 2,000 names"
