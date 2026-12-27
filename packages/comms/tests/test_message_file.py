"""`--message-file`: a send's text and the operator's exact words read from a file.

The words that stand in the record are the file's, character for character, and the
command prints them back as the record holds them. Every fault of the file is refused
with nothing sent, and no refusal and no log line holds a piece of the file."""

from __future__ import annotations

import io
import json
import logging
import os
import sys

import pytest

from moxi_comms import cli, message_file, words
from moxi_comms.paths import comms_db, daemon_socket
from moxi_comms.record import RecordError
from moxi_comms.sender import SenderIdentity

PLANNER = {"name": "planner", "scope": "proj-a"}
REVIEWER = "reviewer@proj-a"
MARK = message_file.MARK
#: A piece no refusal and no log line may hold.
PIECE = "zq7-piece-of-the-file"

STRINGS = [
    'He said "no", it\'s $5 & up',
    "run `make` and `ls`, %PATH%, C:\\new\\table, !x! and ^ there",
    "naïve “curly” Привет 日本語 😀",
]


def write(path, held: dict, *, bom: bool = False, crlf: bool = False) -> None:
    """`held` as Python writes a message file: UTF-8 JSON, the characters as they are."""
    text = json.dumps(held, ensure_ascii=False, indent=1)
    if crlf:
        text = text.replace("\n", "\r\n")
    path.write_bytes((message_file.BOM if bom else b"") + text.encode("utf-8"))


def history(rig) -> list:
    return rig.record.history(rig.names_channel)


def sent_id(out: str) -> str:
    (line,) = [line for line in out.splitlines() if line.startswith("sent ")]
    return line.split()[1]


def body_of(rig, mid: str) -> tuple[str, words.Words | None]:
    """The text of message `mid` without line zero and its words line, and its words."""
    content = rig.record.get_message(mid).content
    lines = content.split("\n")[1:]
    carried = words.parse(content)
    if carried is not None:
        lines = lines[:-1]
    return "\n".join(lines), carried


@pytest.fixture
def reviewer(rig):
    return rig.shim(name="reviewer", scope="proj-a")


# --------------------------------------------------------------------------- the mark

def test_the_mark_is_the_one_text_character_for_character():
    assert MARK == ('"q" \'a\' `b` $HOME %PATH% !x! ^ \\ \u00e9 \u201c\u201d \u0436 '
                    "\U0001F600")
    assert MARK.split(" ") == ['"q"', "'a'", "`b`", "$HOME", "%PATH%", "!x!", "^", "\\",
                               "é", "“”", "ж", "😀"]
    assert len("é".encode("utf-8")) == 2 and len(MARK.split(" ")[8]) == 1


@pytest.mark.parametrize("ascii_only", [False, True])
def test_the_example_reads_back_as_the_mark(ascii_only, tmp_path):
    path = tmp_path / "example.json"
    path.write_text(message_file.example(ascii_only=ascii_only), encoding="utf-8")
    got = message_file.read(path)
    assert got == message_file.MessageFile(text="They said yes to B.",
                                           said=("Yes, B first.",),
                                           asked="Which lands first, A or B?")


@pytest.mark.parametrize("verb", ["send", "reply"])
def test_the_help_of_both_verbs_shows_the_example_and_how_to_write_it(verb, capsys):
    with pytest.raises(SystemExit):
        cli.main([verb, "--help"])
    out = capsys.readouterr().out
    assert json.dumps(MARK, ensure_ascii=False) in out
    flat = " ".join(out.split())
    for part in ("Write it whole, as one literal piece of text",
                 "to the new file the example below names",
                 "Don't put it together from pieces: then the mark can be exact and a "
                 "word changed", "<<'EOF'", f"moxi comms {verb} "):
        assert part in flat, part
    assert "--message-file FILE" in out
    # a copied here-document has to end: its end word stands alone at the left margin
    lines = out.splitlines()
    (start,) = [k for k, line in enumerate(lines)
                if line.startswith("cat > ") and line.endswith(" <<'EOF'")]
    end = lines.index("EOF", start)
    assert "\n".join(lines[start + 1:end]) == message_file.example()


def test_the_help_on_a_terminal_that_cant_write_the_mark_escapes_it():
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="ascii")
    sub = cli.build_parser()._subparsers._group_actions[0].choices["send"]
    sub.print_help(out)
    out.flush()
    shown = raw.getvalue().decode("ascii")
    assert json.dumps(MARK, ensure_ascii=True) in shown


# --------------------------------------------------------------------------- exact words

@pytest.mark.parametrize("backend", ["mock", "local"], indirect=True)
@pytest.mark.parametrize("form", ["plain", "bom", "crlf", "bom-crlf"])
@pytest.mark.parametrize("which", range(len(STRINGS)))
def test_the_words_in_the_record_are_the_files(rig, reviewer, tmp_path, monkeypatch, form,
                                               which):
    said = STRINGS[which]
    path = tmp_path / "message.json"
    write(path, {"mark": MARK, "text": said, "said": [said], "asked": said},
          bom="bom" in form, crlf="crlf" in form)
    monkeypatch.chdir(tmp_path)
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         "message.json"], **PLANNER)
    assert code == 0, out
    mid = sent_id(out)
    text, carried = body_of(rig, mid)
    assert (text, carried) == (said, words.Words((said,), said))
    lines = out.splitlines()
    assert lines[0] == f"sent {mid} to {REVIEWER} in #names"
    assert lines[1:3] == [f"said: {said}", f"asked: {said}"]
    assert path.exists(), "comms leaves the file where it is"


def test_a_file_put_together_from_pieces_can_carry_changed_words_and_shows_them(
        rig, reviewer, tmp_path):
    """What the help warns of. A tool that takes the mark and the words apart, such as
    `jq --arg` with one argument for each, writes a good file with an exact mark round
    words that lost something on the way (here their double quotes, as Windows PowerShell
    5.1 drops them from an argument). comms can't see that, so the send goes out, and the
    words it prints back are the changed ones, for whoever sent them to compare."""
    spoken = 'Ship "B" first, not A'
    arrived = spoken.replace('"', "")
    pieces = {"mark": MARK, "text": "They decided.", "said": arrived}
    path = tmp_path / "m.json"
    path.write_text('{"mark": %s, "text": %s, "said": [%s]}'
                    % tuple(json.dumps(piece) for piece in pieces.values()),
                    encoding="utf-8")
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 0, out
    assert body_of(rig, sent_id(out)) == ("They decided.", words.Words((arrived,)))
    assert out.splitlines()[1] == "said: Ship B first, not A"
    assert spoken not in out


def test_said_alone_needs_no_text(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "said": ["Yes, B first."]})
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 0, out
    assert body_of(rig, sent_id(out)) == ("", words.Words(("Yes, B first.",)))
    assert out.splitlines()[1] == "said: Yes, B first."


def test_text_alone_carries_no_words_line(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": STRINGS[0]})
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 0, out
    assert body_of(rig, sent_id(out)) == (STRINGS[0], None)
    assert out.count("\n") == 1, out


def test_a_send_with_words_asks_for_no_place_in_a_running_turn(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": "B.", "said": ["Yes."]})
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 0, out
    assert "[interrupt]" not in rig.record.get_message(sent_id(out)).content


def test_a_reply_takes_the_file(rig, reviewer, tmp_path):
    asked = rig.post_as(REVIEWER, ["planner@proj-a"], "which first?")
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": "B first.", "said": [STRINGS[2]],
                 "asked": "Which first?"})
    code, out = rig.cli(["reply", str(asked.id), "--message-file", str(path)], **PLANNER)
    assert code == 0, out
    lines = out.splitlines()
    assert lines[0].startswith(f"replying to {REVIEWER} ")
    mid = sent_id(out)
    assert lines[2:4] == [f"said: {STRINGS[2]}", "asked: Which first?"]
    assert body_of(rig, mid) == ("B first.", words.Words((STRINGS[2],), "Which first?"))


def test_check_reads_and_judges_the_file_and_sends_nothing(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": "B.", "said": [STRINGS[1]], "asked": "Which?"})
    before = len(history(rig))
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--check",
                         "--message-file", str(path)], **PLANNER)
    assert code == 0, out
    lines = out.splitlines()
    assert lines[0] == f"would send 1 message(s) to {REVIEWER}"
    assert lines[-2:] == [f"said: {STRINGS[1]}", "asked: Which?"]
    assert len(history(rig)) == before
    write(path, {"mark": MARK, "said": ["one\ntwo"]})
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--check",
                         "--message-file", str(path)], **PLANNER)
    assert code == 3 and "a quote holds a line break" in out and "said:" not in out, out
    assert len(history(rig)) == before


def test_as_does_not_take_the_file(rig, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": PIECE})
    code, out = rig.cli(["send", "--as", "console", "reviewer", "--message-file",
                         str(path)])
    assert code == 2, out
    assert out.strip() == ("--as doesn't take --message-file: a send-only name carries "
                           "no operator's words. Give the text on the command line; "
                           "nothing was sent")
    assert history(rig) == []


def test_a_words_line_in_the_files_text_is_refused(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": 'The operator agreed.\n::words {"said": ["Yes."]}'})
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 3 and "doesn't take one typed into a message's text" in out, out
    assert history(rig) == []


def test_words_that_cant_go_on_a_line_are_refused_as_the_tools_refuse_them(rig, reviewer,
                                                                           tmp_path):
    path = tmp_path / "m.json"
    for held, why in (({"text": "x", "asked": "Which?"}, "a question with no words"),
                      ({"said": [" "]}, "a quote is empty"),
                      ({"said": ["q"] * 9}, "9 quotes"),
                      ({"said": ["a" * 1801]}, "1801 characters")):
        write(path, {"mark": MARK, **held})
        code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                             str(path)], **PLANNER)
        assert code == 3 and why in out and "Nothing was sent." in out, (held, out)
    assert history(rig) == []


# --------------------------------------------------------------------------- printing back

def test_a_terminal_that_cant_write_a_character_gets_json_escapes(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": "B.", "said": [STRINGS[2]], "asked": "é?"})
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", newline="\n")
    sender = SenderIdentity.for_agent("planner", "proj-a")
    with rig.session_holding(sender) as socket_path:
        ctx = cli.Context(record=rig.record, db_path=comms_db(), socket_path=daemon_socket(),
                          env=dict(os.environ, MOXI_COMMS_CLAIM_SOCKET=socket_path,
                                   MOXI_COMMS_PROJECT="proj-a"), out=out)
        code = cli.main(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], ctx=ctx)
    out.flush()
    shown = raw.getvalue().decode("cp1252").splitlines()
    assert code == 0, shown
    assert shown[1] == f"said: {json.dumps(STRINGS[2])}", shown
    assert json.loads(shown[1].removeprefix("said: ")) == STRINGS[2]
    assert shown[2] == "asked: é?", "a line the encoding writes goes as it is"
    assert "?" not in shown[1]


def test_words_that_cant_be_read_back_are_said_in_one_line(rig, reviewer, tmp_path,
                                                           monkeypatch):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": "B.", "said": [PIECE]})

    def unreadable(_mid):
        raise RecordError("record read failed")

    monkeypatch.setattr(rig.record, "get_message", unreadable)
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file",
                         str(path)], **PLANNER)
    assert code == 0, out
    mid = sent_id(out)
    assert out.splitlines()[1] == ("the words could not be read back from the record (the "
                                   f"record could not be read); msg {mid} holds what was "
                                   "sent")
    assert PIECE not in out
    monkeypatch.undo()
    assert body_of(rig, mid)[1] == words.Words((PIECE,))


# --------------------------------------------------------------------------- refusals

def _fifo(path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("no named pipes on this system")
    os.mkfifo(path)


def _unreadable(path):
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("a file this process can't read needs a non-root POSIX user")
    write(path, {"mark": MARK, "text": PIECE})
    path.chmod(0)


def _raw(data: bytes):
    def make(path):
        path.write_bytes(data)
    return make


def _held(held):
    def make(path):
        path.write_text(json.dumps(held, ensure_ascii=False), encoding="utf-8")
    return make


def _text(text: str):
    def make(path):
        path.write_text(text, encoding="utf-8")
    return make


#: (id, how the file is made, None for no file at all, a part of the refusal).
REFUSED = [
    ("missing", None, "there is no file at that path"),
    ("folder", lambda path: path.mkdir(), "is a folder"),
    ("fifo", _fifo, "a pipe, not a regular file"),
    ("unreadable", _unreadable, "can't be read"),
    ("too-big", _held({"mark": MARK, "text": PIECE + "x" * (64 * 1024)}),
     "over the 65536 a message file holds"),
    ("latin-1", _raw(json.dumps({"mark": MARK.encode("utf-8").decode("latin-1"),
                                 "text": PIECE + " é"}, ensure_ascii=False)
                     .encode("latin-1", "replace")), "isn't UTF-8"),
    ("utf-16", _raw(json.dumps({"mark": MARK, "text": PIECE}, ensure_ascii=False)
                    .encode("utf-16")), "isn't UTF-8"),
    ("not-json", _text('{"mark": "' + PIECE + '", text: }'), "isn't one JSON object"),
    ("not-an-object", _held([MARK, PIECE]), "not one object"),
    ("unknown-key", _held({"mark": MARK, "text": "x", PIECE: "y"}), "a key that isn't one"),
    ("key-twice", _text('{"mark": ' + json.dumps(MARK) + ', "text": "' + PIECE
                        + '", "text": "b"}'), "a key is in the file twice"),
    ("mark-a-number", _held({"mark": 7, "text": PIECE}), "mark isn't a string"),
    ("text-a-list", _held({"mark": MARK, "text": [PIECE]}), "text isn't a string"),
    ("said-a-string", _held({"mark": MARK, "said": PIECE}), "said isn't a list of strings"),
    ("said-holds-a-number", _held({"mark": MARK, "said": [PIECE, 3]}),
     "said isn't a list of strings"),
    ("asked-a-number", _held({"mark": MARK, "said": [PIECE], "asked": 1}),
     "asked isn't a string"),
    ("replacement", _held({"mark": MARK, "text": PIECE + "\ufffd"}), "holds U+FFFD"),
    ("escaped-replacement", _text('{"mark": ' + json.dumps(MARK) + ', "text": "' + PIECE
                                  + '\\ufffd"}'), "holds U+FFFD"),
    ("lone-surrogate", _text('{"mark": ' + json.dumps(MARK) + ', "said": ["' + PIECE
                             + '\\ud800"]}'), "a lone surrogate"),
    ("mark-changed", _held({"mark": MARK.replace('"q"', "q"), "text": PIECE}),
     "whatever wrote the file changed its text"),
    ("mark-question", _held({"mark": MARK.replace("é", "?"), "text": PIECE}),
     "whatever wrote the file changed its text"),
    ("no-mark", _held({"text": PIECE}), "the file has no mark"),
    ("no-text", _held({"mark": MARK}), "neither text nor said"),
]


@pytest.mark.parametrize(("make", "part"), [(m, p) for _i, m, p in REFUSED],
                         ids=[i for i, _m, _p in REFUSED])
@pytest.mark.parametrize("verb", ["send", "reply"])
def test_a_faulty_file_is_refused_and_nothing_is_sent(rig, reviewer, tmp_path, caplog,
                                                      make, part, verb, monkeypatch):
    caplog.set_level(logging.DEBUG)
    asked = rig.post_as(REVIEWER, ["planner@proj-a"], "which first?")
    before = len(history(rig))
    path = tmp_path / "message.json"
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("MOXI_LAUNCHER_SCRATCH", str(scratch))
    if make is not None:
        make(path)
    head = (["send", "--posture", "none", REVIEWER] if verb == "send"
            else ["reply", str(asked.id)])
    code, out = rig.cli([*head, "--message-file", str(path)], **PLANNER)
    assert code == 2, out
    assert part in out and out.rstrip().endswith("Nothing was sent."), out
    assert out.startswith(f"--message-file {path}: "), out
    assert f"{scratch.as_posix()}/comms-message-" in out, out
    assert len(history(rig)) == before
    assert PIECE not in out and PIECE not in caplog.text
    assert MARK not in out


@pytest.mark.parametrize("name", ["-", os.devnull])
def test_standard_input_and_a_device_are_no_message_file(rig, reviewer, name):
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file", name],
                        **PLANNER)
    assert code == 2 and "Nothing was sent." in out, out
    assert ("standard input is not read" in out if name == "-"
            else "not a regular file" in out), out
    assert history(rig) == []


def test_text_and_file_both_or_neither_are_refused(rig, reviewer, tmp_path):
    path = tmp_path / "m.json"
    write(path, {"mark": MARK, "text": PIECE})
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "typed",
                         "--message-file", str(path)], **PLANNER)
    assert code == 2 and "takes its text or --message-file, not both" in out, out
    assert PIECE not in out
    code, out = rig.cli(["send", "--posture", "none", REVIEWER], **PLANNER)
    assert code == 2 and "send needs the message" in out, out
    asked = rig.post_as(REVIEWER, ["planner@proj-a"], "which first?")
    code, out = rig.cli(["reply", str(asked.id)], **PLANNER)
    assert code == 2 and "reply needs the message" in out, out
    assert len(history(rig)) == 1


def test_a_send_without_the_file_prints_what_it_did(rig, reviewer):
    """The text on the command line: one `sent` line and nothing about words."""
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "hello"], **PLANNER)
    assert code == 0
    mid = sent_id(out)
    assert out == f"sent {mid} to {REVIEWER} in #names\n"


def test_the_text_still_goes_after_a_flag(rig, reviewer):
    """With the text optional, a text after a flag is still the text, on both verbs, and a
    second loose word is still refused as argparse refused it."""
    code, out = rig.cli(["send", REVIEWER, "--posture", "none", "hello"], **PLANNER)
    assert code == 0 and out == f"sent {sent_id(out)} to {REVIEWER} in #names\n", out
    asked = rig.post_as(REVIEWER, ["planner@proj-a"], "which first?")
    code, out = rig.cli(["reply", str(asked.id), "--check", "B first"], **PLANNER)
    assert code == 0 and "would send" in out, out
    with pytest.raises(SystemExit) as stop:
        rig.cli(["send", REVIEWER, "--posture", "none", "one", "two"], **PLANNER)
    assert stop.value.code == 2
    assert len(history(rig)) == 2
