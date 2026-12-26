"""One line per session: what a text is cleaned to, the store it is kept in, and what a
caller gets when the store is missing, held, newer or broken."""

from __future__ import annotations

import os
import random
import sqlite3
import string
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

import pytest
from conftest import write_config
from moxi import modules, store
from moxi_dev.testing import PROC_WAIT_S

from moxi_sessions import cli, descriptions, view
from moxi_sessions.testing import ClaudeTranscript

#: Made up, and whole only where a test puts the two parts together.
TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
SENTENCE = "Moved the checkout form to the new layout; tests pass, copy is still open."


@pytest.fixture(autouse=True)
def reads_ended(fence, monkeypatch):
    """No read a test left behind outlives the test's own homes."""
    yield
    for thread in threading.enumerate():
        if thread.name == descriptions.READ_THREAD:
            thread.join(PROC_WAIT_S)
            assert not thread.is_alive()


@pytest.fixture
def no_secrets(monkeypatch):
    """No secrets module here. The function it gives brings it back."""
    real = modules.load

    def load(name, **kw):
        if name == "secrets":
            return modules.Found(name="secrets", state=modules.ABSENT, reason="not installed")
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)
    return lambda: monkeypatch.setattr(modules, "load", real)


#: The ways `broken_secrets` breaks it.
CANNOT_REDACT = ["broken", "sets", "call", "unscanned", "part"]


def broken_secrets(monkeypatch, how: str) -> None:
    """A secrets module that is installed and can't redact: it is `broken`, its `sets` or
    a `call` fail, or it left the text `unscanned`, in whole or in `part`."""
    real = modules.load

    def load(name, **kw):
        if name != "secrets":
            return real(name, **kw)
        if how == "broken":
            return modules.Found(name="secrets", state=modules.BROKEN, reason="no such file")
        return real(name, **kw)._replace(api=Api)

    class Api:
        @staticmethod
        def redact(text, sets):
            if text and how in ("unscanned", "part"):
                return view.UNSCANNED if how == "unscanned" else f"and {view.UNSCANNED} too"
            if text or how == "sets":
                raise RuntimeError(f"can't read {text}")
            return text

    monkeypatch.setattr(modules, "load", load)


@pytest.fixture
def fallback_worker(monkeypatch):
    """The function it gives puts secrets on its fallback engine, with `code` as the
    engine's worker and `scan_s` as the time a scan has."""
    secrets = modules.load("secrets", interface=view.SECRETS_INTERFACE).api

    def use(code: str, *, scan_s: float = 1.0) -> None:
        monkeypatch.setitem(sys.modules, "re2", None)
        secrets.engine.reset()
        secrets.scan("any text", ("credentials",))     # secrets loads this engine at a scan
        secrets.fallback.shutdown()
        monkeypatch.setattr(secrets.fallback, "BASE_DEADLINE", scan_s)
        monkeypatch.setattr(secrets.fallback, "command",
                            lambda: [sys.executable, "-c", code])

    yield use
    if hasattr(secrets, "fallback"):
        secrets.fallback.shutdown()
    secrets.engine.reset()


# --- the line -------------------------------------------------------------------------------

@pytest.mark.parametrize("text, line", [
    (SENTENCE, SENTENCE),
    ("  two\nlines\r\n\tand  a tab\u2028end ", "two lines and a tab end"),
    ("no\x00 bell\x07, no \x1b escape, no\u202e turn, no\u200b gap",
     "no bell, no escape, no turn, no gap"),
    ("half a pair \ud83d stays out", "half a pair stays out"),
    ("Überprüfung für 東京 😀", "Überprüfung für 東京 😀"),
    ("", ""), (" \n\t ", ""), ("\u200b\x00", ""),
])
def test_a_text_becomes_one_line_with_no_control_or_format_character(text, line):
    assert descriptions.cleaned(text) == line


def test_a_line_of_120_characters_is_whole_and_a_longer_one_is_cut_between_words():
    whole = "word " * 23 + "fives"
    assert len(whole) == 120 and descriptions.cleaned(whole) == whole
    cut = descriptions.cleaned(whole + "s")
    assert cut == "word " * 22 + "word…" and len(cut) <= 120
    # The word that ends just where the mark goes stays.
    assert descriptions.cleaned("a" * 119 + " and more") == "a" * 119 + "…"
    assert descriptions.cleaned("a" * 118 + "b, and more") == ""


def test_text_without_spaces_is_cut_only_where_its_script_needs_none():
    cut = descriptions.cleaned("東" * 200)
    assert cut == "東" * 119 + "…"
    assert descriptions.cleaned("東" * 100 + "x" * 40) == "東" * 99 + "…"
    assert descriptions.cleaned("x" * 200) == ""


@pytest.mark.parametrize("text", ["修正了login模块的问题，测试通过。" * 12,
                                  "ログイン画面をv2に移した。" * 12,
                                  "화면을 v2로 옮겼습니다. " * 12])
def test_text_with_latin_words_in_a_script_without_spaces_gets_its_line(text):
    line = descriptions.cleaned(text)
    assert 100 < len(line) <= 120 and line.endswith("…")
    assert text.startswith(line[:-1])
    around = text[len(line) - 2:len(line)]
    assert " " in around or not any(ch.isascii() for ch in around)


def test_a_credential_is_redacted_before_the_cut():
    line = descriptions.cleaned("word " * 21 + TOKEN + " and more")
    assert "ghp_" not in line and len(line) <= 120
    assert descriptions.cleaned(f"used {TOKEN} here") == "used [REDACTED:github-pat] here"


@pytest.mark.parametrize("split", ["\u200b", "\x00", "\u00ad"])
def test_a_credential_split_by_a_character_that_goes_is_redacted(split):
    text = f"used {TOKEN[:12]}{split}{TOKEN[12:]} here"
    assert descriptions.cleaned(text) == "used [REDACTED:github-pat] here"


@pytest.mark.parametrize("split", ["\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x1f",
                                   "\x85"], ids=ascii)
def test_a_credential_split_by_a_space_secrets_reads_past_is_redacted_as_in_the_read(
        split, monkeypatch, tmp_path, capsys):
    text = f"used {TOKEN[:14]}{split}{TOKEN[14:]} here"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    session = ClaudeTranscript(tmp_path / ".claude" / "projects")
    session.user(text)
    session.write()
    assert cli.main(["read", session.session_id], prog="moxi sessions") == 0
    read = capsys.readouterr().out
    redacted = "used [REDACTED:github-pat] here"
    assert redacted in read and descriptions.cleaned(text) == redacted
    assert descriptions.save_description(*KEY, text) and lines() == {KEY: redacted}


def made_up(size: int, seed: int) -> str:
    return "".join(random.Random(seed).choices(string.ascii_letters + string.digits, k=size))


SLACK = "xoxb-" + "123456789012-" + "210987654321-" + made_up(24, 1)
BEARER = made_up(50, 2)
JWT = f"eyJ{made_up(33, 5)}.eyJ{made_up(57, 6)}.{made_up(43, 7)}"
URL_PASSWORD = made_up(18, 8)


@pytest.mark.parametrize("before, credential, after, place, split, rule", [
    ("used ", SLACK, " here", 32, "\ud800", "slack-bot-token"),
    ("sent Authorization: Bearer ", BEARER, " here", 7, "\udcff", "authorization-bearer"),
    # No rule knows the three characters after the space, which stay.
    ("got ", JWT, " here", -3, "\xa0", "jwt"),
    ("got ", JWT, " here", -3, "\u2028", "jwt"),
    ("got ", JWT, " here", -3, "\u3000", "jwt"),
    # Whole only while the space isn't a plain one.
    ("at https://bob:", URL_PASSWORD, "@example.com/x here", 9, "\xa0", "url-credential"),
], ids=["slack", "bearer", "jwt-a0", "jwt-2028", "jwt-3000", "url"])
def test_what_one_redaction_replaces_hides_no_credential_from_the_other(
        before, credential, after, place, split, rule):
    line = descriptions.cleaned(before + credential[:place] + split + credential[place:]
                                + after)
    left = line.replace(f"[REDACTED:{rule}]", "")
    assert left != line and line.startswith(before.split()[0]) and line.endswith(" here")
    assert not any(credential[n:n + 4] in left for n in range(len(credential) - 3))


@pytest.mark.parametrize("one, other, both", [
    ("a b c", "a b c", "a b c"),
    ("a [REDACTED:x]rest b", "a [REDACTED:y] b", "a [REDACTED:y] b"),
    ("a [REDACTED:x] b", "a [REDACTED:x] rest b", "a [REDACTED:x] b"),
    ("a [REDACTED:x] m rest z", "a h m [REDACTED:y] z", "a [REDACTED:y] z"),
    ("a a", "a", "a"), ("", "a", ""),
])
def test_only_what_both_redactions_show_stays(one, other, both):
    assert descriptions._shown_by_both(one, other) == both
    assert descriptions._shown_by_both(other, one) == both


def test_the_same_characters_between_two_words_are_spaces():
    assert descriptions.cleaned("one\rtwo\x0bthree\x85four") == "one two three four"


def test_without_secrets_the_line_is_kept_as_cleaned(no_secrets):
    assert descriptions.cleaned(f"used\n{TOKEN}") == f"used {TOKEN}"


@pytest.mark.parametrize("before", range(60, 120, 7))
def test_a_cut_without_secrets_never_leaves_part_of_a_credential(no_secrets, before):
    line = descriptions.cleaned(("w" * 9 + " ") * (before // 10) + "x" * (before % 10) + " "
                                + TOKEN + " end" * 20)
    assert TOKEN in line or "ghp_" not in line


@pytest.mark.parametrize("wide", ["\u115f", "\u3164", "\u3164\u3164", "東", "\U0001f600"],
                         ids=ascii)
def test_a_cut_without_secrets_never_falls_beside_a_wide_character_in_a_word(no_secrets,
                                                                             wide):
    split = TOKEN[:24] + wide + TOKEN[24:]
    ends = set()
    for before in range(60, 120):
        line = descriptions.cleaned("w" * (before - 1) + " " + split + " end" * 20)
        assert split in line or "ghp_" not in line
        ends.add(split in line)
    assert ends == {True, False}


@pytest.mark.parametrize("wide", ["\u115f", "\u3164"], ids=ascii)
def test_a_credential_split_by_a_wide_blank_is_shown_redacted_once_secrets_comes(
        no_secrets, wide):
    for n, before in enumerate(range(60, 120)):
        text = ("w" * (before - 1) + " " + TOKEN[:24] + wide + TOKEN[24:] + " end" * 20)
        assert descriptions.save_description("claude", f"s{n}", text)
    no_secrets()
    shown = lines(*(("claude", f"s{n}") for n in range(60)))
    assert len(shown) == 60 and not any("ghp_" in line for line in shown.values())
    assert any("[REDACTED:" in line for line in shown.values())


@pytest.mark.parametrize("how", CANNOT_REDACT)
def test_with_secrets_that_cannot_redact_there_is_no_line(monkeypatch, how):
    broken_secrets(monkeypatch, how)
    with pytest.raises(descriptions.Unredacted) as caught:
        descriptions.cleaned(SENTENCE)
    assert "checkout" not in str(caught.value)


def test_a_value_known_by_what_follows_it_is_redacted_before_the_mark():
    value = "".join(random.Random(3).choices(string.ascii_letters + string.digits, k=20))
    line = f"set password = {value}…"
    assert value in view.redactor().redact(line)      # the mark hides it from the rule
    assert descriptions.redacted(line, view.redactor()) == (
        "set password = [REDACTED:generic-api-key]…")


# --- the store ------------------------------------------------------------------------------

def test_the_store_is_made_private_at_this_codes_schema():
    descriptions.connect().close()
    made = descriptions.path()
    assert made.name == "descriptions.db"
    if sys.platform != "win32":
        assert os.stat(made).st_mode & 0o777 == 0o600
        assert os.stat(made.parent).st_mode & 0o777 == 0o700
    conn = store.connect_read_only(made)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(descriptions.STEPS)
        assert conn.execute("SELECT count(*) FROM descriptions").fetchone()[0] == 0
    finally:
        conn.close()


# --- the two calls --------------------------------------------------------------------------

KEY = ("claude", "0190b000-0000-7000-8000-000000000001")
OTHER = ("codex", KEY[1])
#: Long enough that no loaded machine is late, for a read that isn't about the time.
READ_S = 20.0


def lines(*keys, timeout_s: float = READ_S) -> dict:
    return descriptions.descriptions(keys or (KEY,), timeout_s=timeout_s)


def raw(sql: str, *values) -> list:
    """Run one statement on the store's file, past every rule of this package."""
    conn = sqlite3.connect(descriptions.path(), isolation_level=None)
    try:
        return conn.execute(sql, values).fetchall()
    finally:
        conn.close()


def test_a_line_is_kept_per_harness_and_session_and_given_for_the_keys_asked():
    assert descriptions.save_description(*KEY, SENTENCE) is True
    assert descriptions.save_description(*OTHER, "Another session.") is True
    assert lines(KEY, OTHER, ("pi", "none")) == {KEY: SENTENCE, OTHER: "Another session."}
    assert lines(OTHER) == {OTHER: "Another session."}
    assert lines(("grok", KEY[1])) == {} == descriptions.descriptions([], timeout_s=READ_S)


def test_a_new_line_replaces_the_old_one_and_the_same_text_again_writes_nothing():
    assert descriptions.save_description(*KEY, "The first line.")
    assert descriptions.save_description(*KEY, SENTENCE)
    assert lines() == {KEY: SENTENCE}
    raw("CREATE TRIGGER no_write BEFORE UPDATE ON descriptions "
        "BEGIN SELECT RAISE(ABORT, 'written'); END")
    raw("CREATE TRIGGER no_insert BEFORE INSERT ON descriptions "
        "BEGIN SELECT RAISE(ABORT, 'written'); END")
    assert descriptions.save_description(*KEY, f" {SENTENCE}\n") is True
    assert descriptions.save_description(*KEY, "Another line.") is False


@pytest.mark.parametrize("text", ["", " \n", "\u200b", "x" * 200])
def test_a_text_that_gives_no_line_makes_no_store_and_leaves_the_line_there_was(text):
    assert descriptions.save_description(*KEY, text) is False
    assert not descriptions.path().exists()
    descriptions.save_description(*KEY, SENTENCE)
    assert descriptions.save_description(*KEY, text) is False
    assert lines() == {KEY: SENTENCE}


def test_what_is_kept_is_redacted_already():
    assert descriptions.save_description(*KEY, f"used {TOKEN} here")
    assert raw("SELECT line FROM descriptions") == [("used [REDACTED:github-pat] here",)]


def test_a_line_kept_before_secrets_came_is_shown_redacted(no_secrets):
    assert descriptions.save_description(*KEY, f"used {TOKEN} here")
    assert lines() == {KEY: f"used {TOKEN} here"}
    no_secrets()
    assert lines() == {KEY: "used [REDACTED:github-pat] here"}


def test_a_line_cut_before_secrets_came_shows_no_part_of_a_private_key(no_secrets):
    pick = random.Random(5)
    body = ["".join(pick.choices(string.ascii_letters + string.digits + "+/", k=64))
            for _ in range(6)]
    label = "RSA PRIVATE KEY"
    key = "\n".join([f"-----BEGIN {label}-----", *body, f"-----END {label}-----"])
    assert descriptions.save_description(*KEY, f"key: {key}")
    assert body[0] in lines()[KEY]
    no_secrets()
    shown = lines()[KEY]
    assert "[REDACTED:private-key-header]" in shown
    assert not any(part[:8] in shown for part in body)


def test_a_line_made_longer_by_its_redaction_is_cut_again(no_secrets):
    short = "AKIA" + "Z7QXW3E5R2T4Y6UP"
    text = "word " * 19 + short
    assert len(text) < 120 and descriptions.save_description(*KEY, text)
    no_secrets()
    assert len(lines()[KEY]) <= 120 and short not in lines()[KEY]


def test_a_line_its_redaction_leaves_nothing_to_show_of_is_left_out(no_secrets):
    word = "https://bob:" + "hb2hQ7xK9" + "@example.com/" + "a" * 86
    assert len(word) == 120 and descriptions.save_description(*KEY, word)
    descriptions.save_description(*OTHER, SENTENCE)
    no_secrets()
    assert lines(KEY, OTHER) == {OTHER: SENTENCE}


@pytest.mark.parametrize("how", CANNOT_REDACT)
def test_with_secrets_that_cannot_redact_nothing_is_kept_or_shown(monkeypatch, logged, how):
    assert descriptions.save_description(*KEY, SENTENCE)
    broken_secrets(monkeypatch, how)
    assert lines() == {}
    logged.clear()
    assert descriptions.save_description(*KEY, "Quite another checkout.") is False
    assert len(logged) == 1 and "checkout" not in logged[0]
    assert raw("SELECT line FROM descriptions") == [(SENTENCE,)]


def test_a_line_secrets_cannot_scan_is_left_out_and_the_others_are_given(monkeypatch):
    descriptions.save_description(*KEY, SENTENCE)
    descriptions.save_description(*OTHER, "Another session.")
    real = view.redactor()

    def redact(text):
        return view.UNSCANNED if text == SENTENCE else real.redact(text)

    monkeypatch.setattr(view, "redactor", lambda: view.Redactor(redact))
    assert lines(KEY, OTHER) == {OTHER: "Another session."}


def test_the_fallback_engines_worker_that_exits_costs_no_line(fallback_worker, logged):
    """secrets' own answer, not one a test made up."""
    descriptions.save_description(*KEY, SENTENCE)
    fallback_worker("raise SystemExit(1)")
    assert view.redactor().redact(f"used {TOKEN}") == view.UNSCANNED
    assert lines() == {}
    logged.clear()
    assert descriptions.save_description(*KEY, "Quite another checkout.") is False
    assert len(logged) == 1 and "checkout" not in logged[0]
    assert raw("SELECT line FROM descriptions") == [(SENTENCE,)]


def test_while_a_cut_list_is_configured_no_line_is_given(own_config, tmp_path):
    descriptions.save_description(*KEY, SENTENCE)
    named = (tmp_path / "cut.jsonl").as_posix()
    config = write_config(own_config, f'cut_list = "{named}"\n')
    assert lines() == {}
    config.write_text("cut_list = [", encoding="utf-8")   # unreadable: it may name one
    assert lines() == {}
    config.write_text("", encoding="utf-8")
    assert lines() == {KEY: SENTENCE}


# --- a store that can't be used -------------------------------------------------------------

def test_a_read_makes_no_store():
    assert lines() == {}
    assert not descriptions.path().exists() and not descriptions.path().parent.exists()


def test_a_store_a_newer_sessions_wrote_is_left_alone(logged):
    descriptions.save_description(*KEY, SENTENCE)
    raw(f"PRAGMA user_version = {len(descriptions.STEPS) + 1}")
    assert lines() == {}
    logged.clear()
    assert descriptions.save_description(*KEY, "Quite another checkout.") is False
    assert len(logged) == 1 and "newer" in logged[0] and "checkout" not in logged[0]
    assert raw("SELECT line FROM descriptions") == [(SENTENCE,)]


@pytest.mark.parametrize("broken", ["bytes", "folder", "empty", "table"])
def test_a_broken_store_raises_at_no_caller(logged, broken):
    made = descriptions.path()
    made.parent.mkdir(parents=True)
    if broken == "bytes":
        made.write_bytes(b"not a store " * 400)
    elif broken == "folder":
        made.mkdir()
    elif broken == "empty":
        made.write_bytes(b"")
    else:
        descriptions.connect().close()
        raw("DROP TABLE descriptions")
    assert lines() == {}
    logged.clear()
    kept = descriptions.save_description(*KEY, SENTENCE)
    if broken == "empty":            # one another process made a moment ago
        assert kept is True and lines() == {KEY: SENTENCE}
    else:
        assert kept is False
        assert len(logged) == 1 and "checkout" not in logged[0]


def test_an_id_that_is_no_text_is_not_kept_and_raises_nothing():
    descriptions.save_description(*KEY, SENTENCE)
    assert descriptions.save_description("claude", "\udc80", SENTENCE) is False
    assert lines(("claude", "\udc80")) == {}


# --- other processes ------------------------------------------------------------------------

HOLD = """\
import sqlite3, sys
conn = sqlite3.connect(sys.argv[1], isolation_level=None)
if sys.argv[2] == "all":
    conn.execute("PRAGMA locking_mode = EXCLUSIVE")
conn.execute("BEGIN IMMEDIATE")
conn.execute("UPDATE descriptions SET line = line")
print("held", flush=True)
sys.stdin.read()
"""

SAVE = """\
import sys
from moxi_sessions.api import save_description
print("ready", flush=True)
sys.stdin.readline()
print(all([save_description("claude", f"{sys.argv[1]}-{n}", f"Line {n}.") for n in range(20)]))
"""


def child(code: str, *args: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", code, *args], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)


@contextmanager
def held_store(what: str):
    """The store held by another process: its write lock, or `all` of it, reads too."""
    holder = child(HOLD, str(descriptions.path()), what)
    try:
        assert holder.stdout.readline().strip() == "held"
        yield
    finally:
        holder.communicate(timeout=PROC_WAIT_S)


def test_a_read_goes_on_beside_a_writer_and_a_save_gives_up(logged, monkeypatch):
    monkeypatch.setattr(descriptions, "SAVE_WAIT_S", 0.2)
    descriptions.save_description(*KEY, SENTENCE)
    with held_store("writes"):
        assert lines() == {KEY: SENTENCE}
        logged.clear()
        started = time.monotonic()
        assert descriptions.save_description(*KEY, "Quite another checkout.") is False
        assert 0.15 <= time.monotonic() - started < 5
        assert len(logged) == 1 and "checkout" not in logged[0]
    assert descriptions.save_description(*KEY, "Quite another checkout.") is True


def test_a_read_of_a_store_another_process_holds_is_empty_at_its_time():
    descriptions.save_description(*KEY, SENTENCE)
    view.redactor()                                        # loaded, so only the wait counts
    with held_store("all"):
        started = time.monotonic()
        assert lines(timeout_s=0.25) == {}
        assert 0.2 <= time.monotonic() - started < 5
    assert lines() == {KEY: SENTENCE}


def test_an_answer_past_its_time_is_empty(monkeypatch):
    descriptions.save_description(*KEY, SENTENCE)
    real = view.redactor

    def slow():
        time.sleep(0.05)
        return real()

    monkeypatch.setattr(view, "redactor", slow)
    assert lines(timeout_s=0.04) == {} == lines(timeout_s=0) == lines(timeout_s=-1)


def test_a_read_ends_at_its_time_while_the_fallback_engine_is_slow(
        fallback_worker, tmp_path):
    for n in range(3):
        descriptions.save_description("claude", f"s{n}", f"Line {n} of three.")
    go = tmp_path / "go"
    fallback_worker(f"import os, time\nwhile not os.path.exists({str(go)!r}):\n"
                    "    time.sleep(0.02)", scan_s=PROC_WAIT_S)
    started = time.monotonic()
    assert lines(("claude", "s0"), ("claude", "s1"), ("claude", "s2"), timeout_s=0.25) == {}
    took = time.monotonic() - started
    late = [t for t in threading.enumerate() if t.name == descriptions.READ_THREAD]
    go.write_text("", encoding="utf-8")
    assert 0.2 <= took < 5
    assert len(late) == 1 and late[0].daemon
    late[0].join(PROC_WAIT_S)
    assert late[0].lines == {}


SLOW_LOAD = """\
import sys, threading, time
from moxi_sessions.api import descriptions

loading = threading.Event()

class Slow:
    def find_spec(self, name, path=None, target=None):
        if name == "moxi_secrets":
            loading.set()
            time.sleep(8)

sys.meta_path.insert(0, Slow())
started = time.monotonic()
print(descriptions([("claude", sys.argv[1])], timeout_s=0.25))
print(time.monotonic() - started)
print(loading.wait(8))
"""


def test_a_read_ends_at_its_time_in_a_process_that_has_secrets_to_load():
    descriptions.save_description(*KEY, SENTENCE)
    reader = child(SLOW_LOAD, KEY[1])
    answer, took, loading = reader.communicate(timeout=PROC_WAIT_S)[0].split()
    assert reader.returncode == 0 and loading == "True"
    assert answer == "{}" and 0.2 <= float(took) < 5


ENDS = """\
import sys, time
from moxi_sessions import descriptions, view

def redactor():
    time.sleep(float(sys.argv[2]))
    print("read ended", flush=True)
    return view.Redactor(str)

view.redactor = redactor
descriptions.EXIT_WAIT_S = float(sys.argv[3])
print(descriptions.descriptions([("claude", sys.argv[1])], timeout_s=0.25), flush=True)
"""


@pytest.mark.parametrize("read_s, exit_wait_s, ended", [(1, PROC_WAIT_S, True),
                                                        (600, 0.2, False)])
def test_a_process_waits_a_little_at_its_end_for_a_late_read(read_s, exit_wait_s, ended):
    descriptions.save_description(*KEY, SENTENCE)
    reader = child(ENDS, KEY[1], str(read_s), str(exit_wait_s))
    out = reader.communicate(timeout=PROC_WAIT_S)[0].split()
    assert reader.returncode == 0
    assert out == ["{}", "read", "ended"] if ended else out == ["{}"]


def test_a_read_that_can_start_no_thread_is_empty_and_wrong_keys_raise(monkeypatch):
    descriptions.save_description(*KEY, SENTENCE)
    with pytest.raises(ValueError):
        lines(("claude",))

    def start(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", start)
    assert lines() == {}


def test_two_processes_that_save_at_once_both_get_through():
    """Both find no store, so they make it at once too."""
    savers = [child(SAVE, name) for name in ("a", "b")]
    try:
        for saver in savers:
            assert saver.stdout.readline().strip() == "ready"
        for saver in savers:
            saver.stdin.write("go\n")
            saver.stdin.flush()
        said = [saver.communicate(timeout=PROC_WAIT_S)[0].strip() for saver in savers]
    finally:
        for saver in savers:
            saver.kill()
            saver.wait()
    assert said == ["True", "True"]
    asked = [("claude", f"{name}-{n}") for name in ("a", "b") for n in range(20)]
    assert lines(*asked) == {key: f"Line {key[1][2:]}." for key in asked}
