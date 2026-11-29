"""The prompt's kept read. The rule every test here checks: what a catalog gives as a
session's prompt is what reading the whole file at that moment gives, where the file is
its bytes up to its last newline."""

from __future__ import annotations

import hashlib
import json
import os
import random
from dataclasses import replace

import pytest

from moxi_sessions import catalog as catalog_module
from moxi_sessions import claude
from moxi_sessions.catalog import WINDOW, Catalog, Kept, Said, read_prompt
from moxi_sessions.errors import Unreadable
from moxi_sessions.read import BACK_LIMIT, records
from moxi_sessions.shape import CLAUDE, Message
from moxi_sessions.testing import ClaudeTranscript
from moxi_sessions.testing.claude import START

from test_injected import CLAUDE_ORIGINS


def sid(n: int) -> str:
    return f"0190b000-0000-7000-8000-{n:012x}"


@pytest.fixture
def roots(tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    return {CLAUDE: projects}


@pytest.fixture
def cat(roots) -> Catalog:
    """A catalog that lists its root again on every call."""
    return Catalog(roots, reuse_s=0)


def transcript(roots, n: int = 1, **kw) -> ClaudeTranscript:
    return ClaudeTranscript(roots[CLAUDE], session_id=sid(n), **kw)


def filler(t: ClaudeTranscript, lines: int = 12) -> None:
    """Lines with no typed message, more than `WINDOW` bytes of them for 12."""
    for n in range(lines):
        t.user(f"notice {n} " + "x" * 400, origin="task-notification")
        t.assistant(f"Reply {n}.")


def entry_of(cat: Catalog, n: int = 1):
    return next(e for e in cat.gather().entries if e.session == sid(n))


def whole(cat: Catalog, n: int = 1) -> Said | None:
    """What reading the whole file now gives, with nothing kept."""
    return read_prompt(entry_of(cat, n).listed).kept.prompt


def prompt(cat: Catalog, n: int = 1) -> Said | None:
    """The catalog's prompt for the session, checked against a whole read."""
    found = cat.details(entry_of(cat, n)).prompt
    assert found == whole(cat, n)
    return found


def kept_of(cat: Catalog, t: ClaudeTranscript) -> Kept:
    return cat._prompts[str(t.path)]


def later(path, seconds: int = 1) -> None:
    """Move the file's mtime on, so that no two states of it share one."""
    stamp = os.stat(path).st_mtime_ns + seconds * 1_000_000_000
    os.utime(path, ns=(stamp, stamp))


def rewrite(path, data: bytes) -> None:
    """Write the file again in place: the same inode, other bytes."""
    with open(path, "r+b") as fh:
        fh.write(data)
        fh.truncate()
    later(path)


def reads(cat: Catalog) -> tuple[int, int, int]:
    return (cat.prompt_reads, cat.prompt_whole, cat.prompt_bytes)


# --- the whole read ---------------------------------------------------------------------------

def test_a_whole_read_agrees_with_the_session_readers_records(roots, cat):
    t = transcript(roots)
    t.user("an older prompt", origin="human")
    t.assistant("A reply.")
    t.user("the newest prompt", origin="human")
    t.user("a channel delivery", origin="channel")
    t.user("a hook's text", origin="human", isMeta=True)
    t.user("a summary", origin="human", isCompactSummary=True)
    t.user("who sent this")
    t.user("a kind nobody listed", origin="something-new")
    t.add_raw("{not json")
    t.add_raw("")
    t.assistant("The last reply.")
    t.write()
    typed = [r for r in records(entry_of(cat).listed, kinds="message")
             if isinstance(r, Message) and r.role == "user" and r.injected is False]

    assert [r.text for r in typed] == ["an older prompt", "the newest prompt"]
    assert whole(cat) == Said(typed[-1].time, "you", "the newest prompt")
    assert prompt(cat) == whole(cat)


def test_newest_is_last_in_the_files_order_whatever_the_times_say(roots, cat):
    t = transcript(roots)
    t.user("written first, dated later", origin="human")
    t.user("written last, dated earlier", origin="human")
    first, last = (json.loads(line) for line in t.lines)
    first["timestamp"], last["timestamp"] = last["timestamp"], first["timestamp"]
    t.lines = [json.dumps(first), json.dumps(last)]
    t.write()

    assert prompt(cat) == Said(START, "you", "written last, dated earlier")


def test_a_typed_message_more_than_the_backward_reads_limit_from_the_end_is_found(
        roots, cat):
    t = transcript(roots)
    t.user("typed long ago", origin="human")
    path = t.write()
    blank = b" " * (1024 * 1024 - 1) + b"\n"
    with open(path, "ab") as fh:
        for _ in range(BACK_LIMIT // len(blank) + 1):
            fh.write(blank)
    size = path.stat().st_size
    assert size > BACK_LIMIT

    assert prompt(cat) == Said(START, "you", "typed long ago")
    assert reads(cat) == (1, 1, size)


# --- a file that only grew -------------------------------------------------------------------

def test_a_grown_file_is_read_from_the_kept_offset_and_a_new_typed_message_wins(
        roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    size = t.write().stat().st_size
    assert prompt(cat).text == "the first prompt"
    assert reads(cat) == (1, 1, size)

    t.assistant("More.")
    t.user("the second prompt", origin="human")
    t.assistant("A reply.")
    grown = t.flush().stat().st_size

    assert prompt(cat).text == "the second prompt"
    assert reads(cat) == (2, 1, grown)               # only the new bytes were read
    assert kept_of(cat, t).offset == grown


def test_the_kept_prompt_stands_when_the_new_lines_hold_no_typed_message(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    first = prompt(cat)

    for n in range(3):
        t.user(f"a later notice {n}", origin="task-notification")
        t.assistant("A reply.")
        t.flush()
        assert prompt(cat) == first
    assert cat.prompt_whole == 1


def test_a_session_with_no_typed_message_stays_without_one_until_one_is_written(
        roots, cat):
    t = transcript(roots)
    filler(t)
    t.write()
    assert prompt(cat) is None

    t.assistant("More.")
    t.flush()
    assert prompt(cat) is None

    t.user("typed at last", origin="human")
    t.flush()
    assert prompt(cat).text == "typed at last"
    assert cat.prompt_whole == 1


def test_the_digest_covers_the_window_before_the_offset_after_a_short_growth(roots, cat):
    t = transcript(roots)
    filler(t)
    t.write()
    prompt(cat)

    t.assistant("ok")                                # far fewer bytes than the window
    path = t.flush()
    prompt(cat)
    kept = kept_of(cat, t)
    data = path.read_bytes()

    assert kept.offset == len(data)
    assert kept.digest == hashlib.sha256(data[-WINDOW:]).digest()

    t.user("typed after it", origin="human")
    t.flush()
    assert prompt(cat).text == "typed after it"
    assert cat.prompt_whole == 1                     # the digest still held


# --- a last line still being written ---------------------------------------------------------

def test_a_last_line_with_no_newline_is_not_read_until_it_is_complete(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    complete = t.write().stat().st_size
    assert prompt(cat).text == "the first prompt"

    t.user("typed, and still being written", origin="human")
    line = t.lines[-1].encode()
    with open(t.path, "ab") as fh:
        fh.write(line[:40])                      # the line's first bytes
    later(t.path)
    assert prompt(cat).text == "the first prompt"
    assert kept_of(cat, t).offset == complete

    with open(t.path, "ab") as fh:
        fh.write(line[40:])                      # whole JSON, no newline yet
    later(t.path)
    assert prompt(cat).text == "the first prompt"
    assert kept_of(cat, t).offset == complete
    assert cat.prompt_bytes == complete              # nothing past the last newline

    with open(t.path, "ab") as fh:
        fh.write(b"\n")
    later(t.path)
    assert prompt(cat).text == "typed, and still being written"
    assert kept_of(cat, t).offset == complete + len(line) + 1
    assert reads(cat)[1:] == (1, complete + len(line) + 1)


def test_a_whole_read_stops_at_the_last_newline_too(roots, cat):
    t = transcript(roots)
    t.user("complete", origin="human")
    t.user("no newline yet", origin="human")
    t.write(terminated=False)

    assert whole(cat).text == "complete"
    assert prompt(cat).text == "complete"

    with open(t.path, "ab") as fh:
        fh.write(b"\n")
    later(t.path)
    assert prompt(cat).text == "no newline yet"


def test_a_file_with_no_complete_line_has_no_prompt(roots, cat):
    t = transcript(roots)
    t.user("no newline yet", origin="human")
    t.write(terminated=False)

    assert prompt(cat) is None
    assert kept_of(cat, t).offset == 0 and cat.prompt_bytes == 0


# --- a file that is not the one that was read ----------------------------------------------

def test_a_file_that_shrank_is_read_whole(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.user("the second prompt", origin="human")
    data = t.write().read_bytes()
    assert prompt(cat).text == "the second prompt"

    cut = data.rindex(b"\n", 0, len(data) - 1) + 1   # without its last line
    with open(t.path, "r+b") as fh:
        fh.truncate(cut)
    later(t.path)

    assert prompt(cat).text == "the first prompt"
    assert reads(cat) == (2, 2, len(data) + cut)


def test_a_file_written_again_in_place_and_ending_shorter_is_read_whole(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t, 20)
    t.write()
    assert prompt(cat).text == "the first prompt"

    other = transcript(roots)
    other.user("another prompt", origin="human")
    filler(other, 14)
    rewrite(t.path, other.text().encode())

    assert prompt(cat).text == "another prompt"
    assert cat.prompt_whole == 2


def test_a_file_written_again_in_place_and_ending_longer_is_read_whole(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    before = t.write().stat()
    assert prompt(cat).text == "the first prompt"

    other = transcript(roots)                        # longer, and no typed message
    filler(other, 30)
    rewrite(t.path, other.text().encode())
    after = t.path.stat()
    assert (after.st_ino, after.st_size > before.st_size) == (before.st_ino, True)

    assert prompt(cat) is None                       # the kept one did not stand
    assert cat.prompt_whole == 2


def test_a_same_length_change_inside_the_window_is_read_whole(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    data = t.write().read_bytes()
    assert prompt(cat).text == "the first prompt"

    at = data.rindex(b"Reply 11.")
    rewrite(t.path, data[:at] + b"Other 11." + data[at + 9:])
    with open(t.path, "ab") as fh:
        fh.write(b"\n")
    later(t.path)

    assert prompt(cat).text == "the first prompt"
    assert cat.prompt_whole == 2


def test_a_file_replaced_by_another_of_the_same_name_is_read_whole(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    before = t.write().stat()
    assert prompt(cat).text == "the first prompt"

    other = transcript(roots)
    filler(other, 30)
    other.write()                                    # a new file put in its place
    after = t.path.stat()
    assert after.st_ino != before.st_ino and after.st_size > before.st_size

    assert prompt(cat) is None
    assert cat.prompt_whole == 2


def test_a_replacement_of_the_same_size_and_mtime_is_seen_by_its_inode(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    before = t.write().stat()
    assert prompt(cat).text == "the first prompt"

    other = transcript(roots)
    other.user("another's prompt.", origin="human")  # one byte longer, made up below
    filler(other)
    data = other.text().encode().replace(b"x" * 400, b"x" * 399, 1)
    assert len(data) == before.st_size
    spare = t.path.with_suffix(".new")               # made while the old file is there
    spare.write_bytes(data)
    os.utime(spare, ns=(before.st_atime_ns, before.st_mtime_ns))
    os.replace(spare, t.path)
    after = t.path.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    assert after.st_ino != before.st_ino

    assert prompt(cat).text == "another's prompt."
    assert cat.prompt_whole == 2


def test_a_kept_offset_under_the_window_is_read_whole_each_time(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    t.assistant("A reply.")
    small = t.write().stat().st_size
    assert small < WINDOW
    assert prompt(cat).text == "the first prompt"
    assert kept_of(cat, t).digest is None

    t.assistant("More.")
    grown = t.flush().stat().st_size
    assert grown < WINDOW
    assert prompt(cat).text == "the first prompt"
    assert reads(cat) == (2, 2, small + grown)

    filler(t)                                        # now past the window
    full = t.flush().stat().st_size
    assert prompt(cat).text == "the first prompt"
    assert reads(cat) == (3, 3, small + grown + full)

    t.user("the second prompt", origin="human")
    last = t.flush().stat().st_size
    assert prompt(cat).text == "the second prompt"
    assert reads(cat) == (4, 3, small + grown + full + last - full)


# --- a file that did not change ---------------------------------------------------------------

def test_an_unchanged_file_is_not_opened_again(roots, cat, monkeypatch):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    calls = []
    real = catalog_module.read_prompt

    def counted(listed, kept=None):
        calls.append(listed.size)
        return real(listed, kept)

    monkeypatch.setattr(catalog_module, "read_prompt", counted)

    for _ in range(4):
        assert cat.details(entry_of(cat)).prompt.text == "the first prompt"
    assert len(calls) == 1 and reads(cat)[:2] == (1, 1)


def test_a_listing_older_than_the_kept_read_reads_nothing(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    old = entry_of(cat)
    cat.details(old)

    t.user("the second prompt", origin="human")
    t.flush()
    assert prompt(cat).text == "the second prompt"
    counted = reads(cat)

    # The older listing names a size the file no longer has; the opened file is the
    # one that was kept, so nothing is read and the answer is the file's prompt now.
    assert cat.details(old).prompt.text == "the second prompt"
    assert reads(cat) == counted


def test_the_two_changes_the_kept_read_does_not_see(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    path = t.write()
    data, st = path.read_bytes(), path.stat()
    assert cat.details(entry_of(cat)).prompt.text == "the first prompt"
    changed = data.replace(b"the first prompt", b"THE FIRST PROMPT")
    assert data.index(b"the first prompt") < len(data) - WINDOW

    # Written again with the same device, inode, size and mtime: not read.
    with open(path, "r+b") as fh:
        fh.write(changed)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert cat.details(entry_of(cat)).prompt.text == "the first prompt"
    assert whole(cat).text == "THE FIRST PROMPT"

    # The same length, and only bytes before the window: read from the offset.
    later(path)
    assert cat.details(entry_of(cat)).prompt.text == "the first prompt"
    assert reads(cat) == (2, 1, len(data))


# --- reads that fail, and reads that end late ----------------------------------------------

def test_a_failed_read_keeps_what_was_kept_and_the_next_read_checks_it(roots, cat,
                                                                       monkeypatch):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    prompt(cat)
    kept = kept_of(cat, t)
    t.user("the second prompt", origin="human")
    t.flush()
    real = catalog_module.read_prompt

    def broken(listed, kept=None):
        raise Unreadable("the file cannot be read")

    monkeypatch.setattr(catalog_module, "read_prompt", broken)
    assert cat.details(entry_of(cat)).prompt is None
    assert kept_of(cat, t) is kept

    monkeypatch.setattr(catalog_module, "read_prompt", real)
    assert prompt(cat).text == "the second prompt"
    assert reads(cat)[:2] == (3, 1)                  # the failed one counted, none whole


def test_a_read_that_ends_before_the_files_size_fails_and_moves_nothing(roots, cat,
                                                                        monkeypatch):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    prompt(cat)
    kept = kept_of(cat, t)
    t.user("the second prompt", origin="human")
    t.flush()
    entry = entry_of(cat)
    real = os.fstat

    class Longer:
        """The opened file's stat, with a size 100 bytes past its end."""

        def __init__(self, st):
            self.st = st

        def __getattr__(self, name):
            value = getattr(self.st, name)
            return value + 100 if name == "st_size" else value

    monkeypatch.setattr(catalog_module.os, "fstat", lambda fd: Longer(real(fd)))
    with pytest.raises(Unreadable):
        read_prompt(entry.listed, kept)
    with pytest.raises(Unreadable):
        read_prompt(entry.listed)
    assert cat._prompt(entry, program=None) is None
    assert kept_of(cat, t) is kept

    monkeypatch.setattr(catalog_module.os, "fstat", real)
    assert prompt(cat).text == "the second prompt"
    assert cat.prompt_whole == 1


def test_a_file_that_cannot_be_opened_fails_the_read(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    t.write()
    entry = entry_of(cat)
    t.path.unlink()

    with pytest.raises(Unreadable):
        read_prompt(entry.listed)
    assert cat.details(entry).prompt is None


def test_a_read_that_ends_late_does_not_replace_a_newer_one(roots, cat, monkeypatch):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    prompt(cat)
    t.user("the second prompt", origin="human")
    t.flush()
    slow = entry_of(cat)
    real = catalog_module.read_prompt
    nested = []

    def late(listed, kept=None):
        """The read of the file as it is now, handed back only after the file has grown
        and another read of it has been kept."""
        mine = real(listed, kept)
        if not nested:
            nested.append(True)
            t.user("the third prompt", origin="human")
            t.flush()
            assert cat.details(entry_of(cat)).prompt.text == "the third prompt"
        return mine

    monkeypatch.setattr(catalog_module, "read_prompt", late)

    assert cat.details(slow).prompt.text == "the second prompt"   # one moment, its own
    newest = kept_of(cat, t)
    assert newest.prompt.text == "the third prompt"
    assert newest.offset == newest.size == t.path.stat().st_size
    assert prompt(cat).text == "the third prompt"


def test_what_is_kept_of_a_file_is_one_reads(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    for n in range(5):
        t.user(f"prompt {n}", origin="human")
        path = t.flush()
        prompt(cat)
        kept, st, data = kept_of(cat, t), path.stat(), path.read_bytes()
        assert kept == Kept(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, len(data),
                            hashlib.sha256(data[-WINDOW:]).digest(),
                            Said(kept.prompt.at, "you", f"prompt {n}"), n + 2)


def test_only_the_most_recently_used_prompts_are_kept_and_a_dropped_one_is_read_whole(
        roots):
    cat = Catalog(roots, reuse_s=0, tail_max=2)
    for n in (1, 2, 3):
        t = transcript(roots, n)
        t.user(f"prompt {n}", origin="human")
        filler(t)
        t.write()

    for n in (1, 2, 1, 3):                           # 2 is the least recently used
        assert prompt(cat, n).text == f"prompt {n}"
    assert len(cat._prompts) == 2 and cat.prompt_whole == 3
    prompt(cat, 1)
    prompt(cat, 3)
    assert cat.prompt_whole == 3
    assert prompt(cat, 2).text == "prompt 2"
    assert cat.prompt_whole == 4


# --- every file -------------------------------------------------------------------------------

def test_the_kept_prompt_is_the_whole_reads_through_a_long_run_of_changes(roots, cat):
    rng = random.Random(20261110)
    serial = [0]
    path = transcript(roots).path
    path.parent.mkdir(parents=True)

    def lines(count: int) -> bytes:
        """`count` lines, no two ever the same, about one in six a typed message."""
        t = transcript(roots)
        for _ in range(count):
            serial[0] += 1
            text = f"line {serial[0]} " + "x" * rng.randrange(0, 900)
            kind = rng.randrange(6)
            if kind == 0:
                t.user(text, origin="human")
            elif kind == 1:
                t.user(text, origin=rng.choice(["task-notification", "channel", None]))
            else:
                t.assistant(text)
        return t.text().encode()

    path.write_bytes(lines(3))
    partial = b""
    seen = set()
    for step in range(400):
        op = rng.choice(["grow", "grow", "grow", "grow", "partial", "shrink", "rewrite",
                         "replace", "nothing", "empty"])
        size = path.stat().st_size
        if op == "grow" or (op == "partial" and partial):
            with open(path, "ab") as fh:         # a line being written is ended first
                fh.write(partial + lines(rng.randrange(1, 12)))
            partial = b""
        elif op == "partial":
            line = lines(1)
            cut = rng.randrange(1, len(line))        # whole JSON when only "\n" is cut
            with open(path, "ab") as fh:
                fh.write(line[:cut])
            partial = line[cut:]
        elif op == "shrink" and size:
            with open(path, "r+b") as fh:
                fh.truncate(rng.randrange(0, size))
            partial = b""
        elif op == "rewrite":
            # The whole file, in place, ending shorter or longer. (Writing over its
            # first bytes alone is the change the read does not see, tested above.)
            with open(path, "r+b") as fh:
                fh.write(lines(rng.randrange(1, 40)))
                fh.truncate()
            partial = b""
        elif op == "replace":
            spare = path.with_suffix(".new")
            spare.write_bytes(lines(rng.randrange(1, 40)))
            os.replace(spare, path)
            partial = b""
        elif op == "empty":
            path.write_bytes(b"")
            partial = b""
        stamp = (1_800_000_000 + step) * 1_000_000_000
        os.utime(path, ns=(stamp, stamp))
        seen.add(op)

        assert cat.details(entry_of(cat)).prompt == whole(cat), (step, op)

    assert len(seen) == 7
    assert cat.prompt_whole < cat.prompt_reads       # some reads were from the offset


# --- the bytes looked at before a line is decoded -----------------------------------------
#
# The read decodes a line only when its bytes say it can hold a typed message. The rule:
# that look never changes what the read finds. Whatever the decode reads as typed, in
# any writing JSON allows for the same record, the look lets through.

def marked_lines(roots) -> list[dict]:
    """A line for each case the typed mark is decided by: every origin kind, an unknown
    kind, an origin with no kind, no origin, the composed flags, the fixed wrappers and
    interrupt lines, the model's reply, a tool's result."""
    t = transcript(roots, 9)
    for kind, _choice in CLAUDE_ORIGINS:
        t.user(f"sent by {kind}", origin=kind)
    t.user("an unknown sender", origin="satellite")
    t.add({"type": "user", "sessionId": t.session_id, "timestamp": "2026-11-01T10:00:00.000Z",
           "origin": {}, "message": {"role": "user", "content": "an origin with no kind"}})
    t.user("no origin at all")
    t.user("typed, then marked as added", origin="human", isMeta=True)
    t.user("typed, the flag false", origin="human", isMeta=False)
    t.user("a summary", isCompactSummary=True)
    t.user("relayed", origin="channel", isMeta=True)
    for tag in claude.WRAPPER_TAGS:
        t.user(f"{tag}out", origin="human")
        t.user(f"{tag}out")
    for fixed in claude.INTERRUPT_LINES:
        t.user(fixed)
    t.user('it says {"origin": {"kind": "human"}} in its text', origin="peer")
    t.user("typed: café ☃ \x1b[0m \U0001f600 \"origin\" \\u0061", origin="human")
    request = t.request()
    request.text("A reply.")
    t.tool_result(request.tool_use("Bash", {"command": "ls"}), "ok")
    return [json.loads(line) for line in t.text().splitlines()]


def reorder(value, how):
    """`value` with the keys of every object in it put in the order `how` gives."""
    if isinstance(value, dict):
        return {key: reorder(value[key], how) for key in how(list(value))}
    if isinstance(value, list):
        return [reorder(item, how) for item in value]
    return value


def escaped(line: bytes, word: str, which) -> bytes:
    """`line` with the characters of the quoted `word` at the places `which` gives
    written as `\\uXXXX` escapes, as JSON allows for any character of a string."""
    spelt = "".join(f"\\u{ord(char):04x}" if which(n) else char for n, char in enumerate(word))
    return line.replace(json.dumps(word).encode(), f'"{spelt}"'.encode())


def scrambled(value, rng: random.Random) -> str:
    """One of the texts JSON allows for `value`: keys in any order, blanks around every
    token, any character of a string as an escape in either case of hex."""
    blank = lambda: rng.choice(["", "", " ", "  ", "\t"])
    if isinstance(value, dict):
        keys = list(value)
        rng.shuffle(keys)
        inner = ",".join(f"{blank()}{scrambled(key, rng)}{blank()}:{blank()}"
                         f"{scrambled(value[key], rng)}{blank()}" for key in keys)
        return "{" + inner + "}"
    if isinstance(value, list):
        return "[" + ",".join(f"{blank()}{scrambled(item, rng)}{blank()}" for item in value) + "]"
    if isinstance(value, str):
        rate = rng.choice([0.0, 0.0, 0.15, 1.0])
        out = []
        for char in value:
            plain = json.dumps(char, ensure_ascii=rng.random() < 0.5)[1:-1]
            if rng.random() < rate and ord(char) < 0x10000:
                code = f"{ord(char):04x}"
                plain = "\\u" + (code.upper() if rng.random() < 0.5 else code)
            out.append(plain)
        return '"' + "".join(out) + '"'
    return json.dumps(value)


def writings(entry: dict) -> dict[str, bytes]:
    """The same record written in each way named, one line each."""
    plain = json.dumps(entry).encode()
    back = reorder(entry, lambda keys: keys[::-1])
    out = {
        "as the builder writes it": plain,
        "with no blanks": json.dumps(entry, separators=(",", ":")).encode(),
        "blanks after the colons": json.dumps(entry, separators=(",", ":   ")).encode(),
        "blanks around colons and commas": json.dumps(entry, separators=(" , ", " : ")).encode(),
        "tabs after the colons": json.dumps(entry, separators=(",", ":\t")).encode(),
        "keys in the opposite order": json.dumps(back).encode(),
        "keys sorted": json.dumps(entry, sort_keys=True).encode(),
        "keys opposite, blanks after colons":
            json.dumps(back, separators=(", ", ":  ")).encode(),
        "text not escaped": json.dumps(entry, ensure_ascii=False).encode(),
        "blanks around the line": b" \t" + plain + b" \r",
        "a byte order mark first": b"\xef\xbb\xbf" + plain,
        "the key's first letter escaped": escaped(plain, "origin", lambda n: n == 0),
        "the key's last letter escaped": escaped(plain, "origin", lambda n: n == 5),
        "the key escaped whole": escaped(plain, "origin", lambda n: True),
        "one letter of the key escaped in capitals":
            escaped(plain, "origin", lambda n: n == 0).replace(b"\\u006f", b"\\u006F"),
        "one letter of the kind escaped in capitals":
            escaped(plain, "human", lambda n: n == 2).replace(b"\\u006d", b"\\u006D"),
        "the kind's first letter escaped": escaped(plain, "human", lambda n: n == 0),
        "the kind's middle letter escaped": escaped(plain, "human", lambda n: n == 2),
        "the kind escaped whole": escaped(plain, "human", lambda n: True),
        "key and kind escaped": escaped(escaped(plain, "origin", lambda n: n % 2 == 0),
                                        "human", lambda n: n % 2 == 1),
        "in UTF-16, low byte first": json.dumps(entry).encode("utf-16-le"),
        "in UTF-16, high byte first": json.dumps(entry).encode("utf-16-be"),
        "in UTF-16 with its mark": json.dumps(entry).encode("utf-16"),
        "in UTF-32": json.dumps(entry).encode("utf-32-le"),
    }
    rng = random.Random(json.dumps(entry, sort_keys=True))
    for n in range(40):
        out[f"scrambled {n}"] = scrambled(entry, rng).encode()
    return out


def listed_of(roots, n: int = 1):
    transcript(roots, n).write()
    cat = Catalog(roots, reuse_s=0)
    return entry_of(cat, n).listed


def decoded(raw: bytes, listed, monkeypatch) -> tuple[Said | None, int]:
    """What the decode alone finds in a line, with the look at its bytes taken away: the
    typed message and how many of its messages a person wrote."""
    with monkeypatch.context() as patch:
        patch.setattr(claude, "may_be_typed", lambda raw: True)
        return catalog_module._typed(raw, listed)


def test_the_look_at_a_lines_bytes_hides_no_message_the_decode_reads_as_typed(
        roots, monkeypatch):
    listed = listed_of(roots)
    entries = marked_lines(roots)
    typed = passed_by = 0
    for entry in entries:
        want = decoded(json.dumps(entry).encode(), listed, monkeypatch)
        for name, raw in writings(entry).items():
            assert json.loads(raw) == entry, name            # the same record, each time
            found = decoded(raw, listed, monkeypatch)
            assert found == want, name
            assert catalog_module._typed(raw, listed) == found, (name, entry)
            if found != (None, 0):
                assert found[0] is not None and found[1] == 1, name
                assert claude.may_be_typed(raw), name
                typed += 1
            elif not claude.may_be_typed(raw):
                passed_by += 1
    # The typed lines are the human ones no flag marks as added, in every writing.
    human = [e for e in entries if e.get("origin") == {"kind": "human"} and not e.get("isMeta")]
    assert len(human) == 3 + len(claude.WRAPPER_TAGS)
    assert typed == len(human) * len(writings(human[0]))
    # And the look still spares the decode of lines with no typed message.
    assert passed_by > 100


def test_the_look_passes_by_a_plain_line_with_no_typed_origin(roots):
    others = [entry for entry in marked_lines(roots) if entry.get("origin") != {"kind": "human"}]
    assert len(others) > 15
    for entry in others:
        for form in (json.dumps(entry), json.dumps(entry, separators=(",", ":")),
                     json.dumps(entry, ensure_ascii=False)):
            assert not claude.may_be_typed(form.encode()), entry
    # A control character's escape is not one of the letters', so it costs no decode.
    assert not claude.may_be_typed(json.dumps({"origin": {"kind": "peer"}, "text": "\x1b[0m"}).encode())


TYPED_ENTRY = {"type": "user", "timestamp": "2026-11-01T12:00:00.000Z", "promptId": "prompt-typed",
               "message": {"role": "user", "content": "typed last"},
               "origin": {"kind": "human"}}


@pytest.mark.parametrize("name", list(writings(TYPED_ENTRY)))
def test_a_typed_record_becomes_the_prompt_however_it_is_written(roots, monkeypatch, name):
    raw = writings(TYPED_ENTRY)[name]
    assert b"\n" not in raw

    # Read whole: the line is the file's last typed message.
    t = transcript(roots)
    t.user("typed first", origin="human")
    filler(t)
    path = t.write()
    cat = Catalog(roots, reuse_s=0)
    assert prompt(cat).text == "typed first"
    with open(path, "ab") as fh:
        fh.write(raw + b"\n")
    later(path)
    fresh = Catalog(roots, reuse_s=0)
    found = prompt(fresh)
    assert found.text == "typed last"
    assert found.at is not None
    assert (fresh.prompt_reads, fresh.prompt_whole) == (1, 1)

    # Read from the kept offset: the first catalog saw the file before the line.
    before = cat.prompt_whole
    assert prompt(cat).text == "typed last"
    assert cat.prompt_whole == before

    # With the look taken away the read finds the same.
    with monkeypatch.context() as patch:
        patch.setattr(claude, "may_be_typed", lambda raw: True)
        assert read_prompt(entry_of(fresh).listed).kept.prompt == found


# --- the count of what a person wrote, and the start hooks ------------------------------------

def count(cat: Catalog, n: int = 1) -> int | None:
    """The catalog's count for the session, checked against a whole read."""
    found = cat.details(entry_of(cat, n)).prompts
    assert found == read_prompt(entry_of(cat, n).listed).kept.prompts
    return found


def test_the_count_is_a_whole_reads_through_growth_and_a_shrink(roots, cat):
    t = transcript(roots)
    t.user("the first prompt", origin="human")
    filler(t)
    t.write()
    assert count(cat) == 1

    t.user("the second prompt", origin="human")
    t.user("a peer's mail", origin="peer")
    data = t.flush().read_bytes()
    assert count(cat) == 2
    assert cat.prompt_whole == 1                     # the growth was read on

    cut = data.rindex(b"\n", 0, data.rindex(b"\n", 0, len(data) - 1)) + 1
    with open(t.path, "r+b") as fh:
        fh.truncate(cut)                             # without its last two lines
    later(t.path)
    assert count(cat) == 1
    assert cat.prompt_whole == 2


def test_a_program_session_and_one_that_cannot_be_read_have_no_count(roots, cat):
    t = transcript(roots, entrypoint="sdk-cli")
    t.user("a program's prompt", origin="human")
    t.write()
    assert cat.details(entry_of(cat)).prompts is None

    u = transcript(roots, 2)
    u.user("a prompt", origin="human")
    u.write()
    entry = entry_of(cat, 2)
    u.path.unlink()
    assert cat.details(entry).prompts is None


def test_start_hooks_are_read_again_from_the_start_when_the_file_was_written_again(
        roots, cat):
    t = transcript(roots)
    t.hook_added("the first rules", event="SessionStart")
    t.write()
    assert [h["text"] for h in cat.start_hooks(entry_of(cat))] == ["the first rules"]

    t.lines = []
    t.hook_added("other rules", event="SessionStart")
    t.user("a prompt", origin="human")
    t.hook_added("a turn's text")
    t.add_raw("x" * 200)
    t.path.unlink()                                  # a new file at the same path
    t.write()

    assert [h["text"] for h in cat.start_hooks(entry_of(cat))] == ["other rules"]


def test_start_hooks_keep_no_more_than_the_opened_sessions_bound(roots, cat,
                                                                 monkeypatch):
    monkeypatch.setattr(catalog_module, "OPENED_MAX", 2)
    for n in (1, 2, 3):
        t = transcript(roots, n)
        t.hook_added(f"rules {n}", event="SessionStart")
        t.write()
        cat.start_hooks(entry_of(cat, n))
    assert len(cat._starts) == 2


def start_texts(cat: Catalog, n: int = 1) -> list[str]:
    return [h["text"] for h in cat.start_hooks(entry_of(cat, n))]


def started(roots, rules: str, *, settled: bool, padding: int = 0) -> ClaudeTranscript:
    """A transcript with one start hook, `rules`, then `padding` lines that hold no
    hook; with `settled`, a first turn after them."""
    t = transcript(roots)
    t.hook_added(rules, event="SessionStart")
    for _ in range(padding):
        t.add_raw("x" * 200)
    if settled:
        t.user("a prompt", origin="human")
        t.hook_added("a turn's text")
    return t


def at_the_same_inode(kept: dict, path) -> None:
    """Take the file now at `path` for the one kept of it, as when the file system gives
    a new file the inode of the one it replaced."""
    st = os.stat(path)
    kept[str(path)] = replace(kept[str(path)], dev=st.st_dev, ino=st.st_ino)


@pytest.mark.parametrize("settled", [True, False], ids=["settled", "open"])
def test_start_hooks_of_a_file_written_again_in_place_and_ending_longer_are_read_whole(
        roots, cat, settled):
    t = started(roots, "the first rules", settled=settled)
    before = t.write().stat()
    assert start_texts(cat) == ["the first rules"]

    other = started(roots, "other rules", settled=settled, padding=3)
    rewrite(t.path, other.text().encode())
    after = t.path.stat()
    assert (after.st_ino, after.st_size > before.st_size) == (before.st_ino, True)

    assert start_texts(cat) == ["other rules"]


@pytest.mark.parametrize("settled", [True, False], ids=["settled", "open"])
def test_start_hooks_of_a_file_replaced_by_one_with_its_inode_are_read_whole(
        roots, cat, settled):
    t = started(roots, "the first rules", settled=settled)
    t.write()
    assert start_texts(cat) == ["the first rules"]

    started(roots, "other rules", settled=settled, padding=3).write()
    at_the_same_inode(cat._starts, t.path)

    assert start_texts(cat) == ["other rules"]


def test_settled_start_hooks_of_a_file_that_only_grew_are_not_read_again(roots, cat):
    t = started(roots, "the rules", settled=True)
    data = t.write().read_bytes()
    assert start_texts(cat) == ["the rules"]
    kept = cat._starts[str(t.path)]
    assert kept.settled and kept.offset < WINDOW
    assert kept.digest == hashlib.sha256(data[:kept.offset]).digest()

    done = cat.start_reads
    t.hook_added("a later turn's text")
    t.flush()
    later(t.path)
    assert start_texts(cat) == ["the rules"]
    assert cat.start_reads == done
    assert cat._starts[str(t.path)].offset == kept.offset


def test_open_start_hooks_are_read_on_from_the_kept_offset_past_the_window(roots, cat):
    t = started(roots, "the rules " + "x" * WINDOW, settled=False)
    data = t.write().read_bytes()
    start_texts(cat)
    kept = cat._starts[str(t.path)]
    assert kept.offset == len(data) > WINDOW
    assert kept.digest == hashlib.sha256(data[-WINDOW:]).digest()
    # A row only the kept read holds: it stands when the read goes on from the offset.
    cat._starts[str(t.path)] = replace(kept, hooks=({"text": "kept"},))

    t.hook_added("more rules", event="SessionStart")
    t.user("a prompt", origin="human")
    t.flush()

    assert start_texts(cat) == ["kept", "more rules"]


def notice(task: str) -> str:
    return (f"<task-notification>\n<task-id>{task}</task-id>\n"
            "<status>completed</status>\n</task-notification>")


def ended(cat: Catalog) -> set[str]:
    return set(cat._kept_ends(entry_of(cat).listed.source).found)


@pytest.mark.parametrize("how", ["in place", "inode reused"])
def test_subagent_ends_of_a_file_written_again_are_read_whole(roots, cat, how):
    t = transcript(roots)
    t.user(notice("a0190b00000000a1"), origin="task-notification")
    before = t.write().stat()
    assert ended(cat) == {"a0190b00000000a1"}

    other = transcript(roots)
    other.user(notice("a0190b00000000a2"), origin="task-notification")
    for _ in range(3):
        other.add_raw("x" * 200)
    if how == "in place":
        rewrite(t.path, other.text().encode())
        assert t.path.stat().st_ino == before.st_ino
    else:
        other.write()
        at_the_same_inode(cat._ends, t.path)
    assert t.path.stat().st_size > before.st_size

    assert ended(cat) == {"a0190b00000000a2"}


def test_subagent_ends_of_a_file_that_only_grew_are_read_on(roots, cat):
    t = transcript(roots)
    t.user(notice("a0190b00000000a1"), origin="task-notification")
    data = t.write().read_bytes()
    assert ended(cat) == {"a0190b00000000a1"}
    kept = cat._ends[str(t.path)]
    assert kept.digest == hashlib.sha256(data[-min(len(data), WINDOW):]).digest()
    # An id only the kept read holds: it stands when the read goes on from the offset.
    cat._ends[str(t.path)] = replace(kept, found={"kept": ("note", None, None, False, 0)})

    t.user(notice("a0190b00000000a2"), origin="task-notification")
    t.flush()

    assert ended(cat) == {"kept", "a0190b00000000a2"}
