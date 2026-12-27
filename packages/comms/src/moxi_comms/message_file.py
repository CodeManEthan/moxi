"""The message file: a command's text and the operator's words, read from a file.

`moxi comms send NAME --posture none --message-file FILE` and `moxi comms reply ID
--message-file FILE` take their text, and the operator's exact words, from FILE instead
of the command line. A shell can change an argument's text without a mark (Windows
PowerShell 5.1 drops the quotes inside one, an encoding turns a character into ``?``),
and the operator's words are exact or they aren't sent. The file is the one way a shell
carries them: no flag and no standard input takes them.

FILE is UTF-8 JSON, one object, and a leading byte-order mark is allowed::

    {"mark": <MARK>,
     "text": "<the message, in the sender's own words>",
     "said": ["<one thing the operator said, exactly as heard>", ...],
     "asked": "<the question as it was put to the operator>"}

  * ``mark`` is required and equals `MARK`, character for character. The mark holds the
    characters shells and encodings change: quotes, a backtick, ``$``, ``%``, ``!``,
    ``^``, a backslash, letters outside ASCII and one outside the Basic Multilingual
    Plane. Whatever wrote a file whose mark came through unchanged wrote the rest of
    it unchanged too, so long as it wrote it whole, as one literal piece of text.
  * ``text`` takes the place of the command's text. ``said`` and ``asked`` are the
    fields the tools call ``words`` and ``asked``: they go onto the message's words line
    (`words.py`), judged by `words.validate` when the message is composed. Without
    ``said``, ``text`` is required; with it, ``text`` may be left out.
  * nothing else: an unknown key, a key given twice, a value of another type, U+FFFD or
    a lone surrogate anywhere, more than `MAX_BYTES` bytes, bytes that aren't UTF-8, or a
    path that isn't a regular file (a pipe, a device, ``-``) is refused, and nothing is
    sent.

`read` answers a `MessageFile` or raises `FileRefused`. No refusal quotes what the file
holds: each names the fault and the cure, and one that means writing the file again names
a new file for it (`message_dir.new_message_file`). comms reads the file where it is, a
relative path from the working folder, and `read` leaves it there: the command removes it
once it is sent, where it lies in the folder of `message_dir`.
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .message_dir import NewMessageFile, identity_of, new_message_file

#: What `mark` holds: `"q" 'a' `, then b between backticks, then
#: ` $HOME %PATH% !x! ^ \\ é “” ж 😀`, single spaces between, é one character (U+00E9).
MARK = "\"q\" 'a' `b` $HOME %PATH% !x! ^ \\ \u00e9 \u201c\u201d \u0436 \U0001F600"

#: The most bytes a message file holds.
MAX_BYTES = 64 * 1024

#: The keys a message file may hold, `mark` among them always.
KEYS = ("mark", "text", "said", "asked")

#: The UTF-8 byte-order mark, which a file may start with.
BOM = b"\xef\xbb\xbf"

#: How to write the file so the words come through as they are, said in the refusals
#: that mean whatever wrote the file changed it: `where` is `place_text`'s.
HOW_TO_WRITE = ("Write the file whole, as one literal piece of text, to {where}: with your "
                "own file tool, or in bash or zsh with a here-document whose end word is "
                "quoted (<<'EOF'). Don't put it together from pieces; `moxi comms send "
                "--help` shows an example.")

#: An example file, as the help of `--message-file` prints it.
EXAMPLE = {"mark": MARK, "text": "They said yes to B.", "said": ["Yes, B first."],
           "asked": "Which lands first, A or B?"}


class FileRefused(ValueError):
    """A message file comms won't send from: the text names the fault and the cure and
    holds nothing of the file. `code` is the fault's stable name."""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code


@dataclass(frozen=True)
class MessageFile:
    """What one message file holds: the text (None when it gives none), the quotes (None
    when it gives none) and the question (None when it gives none). `identity` is the
    file's own, by which `message_dir.remove_sent` knows it again."""

    text: str | None = None
    said: tuple[str, ...] | None = None
    asked: str | None = None
    identity: tuple[int, int, int, int] | None = field(default=None, compare=False,
                                                       repr=False)


def place_text(new: NewMessageFile) -> str:
    """Where a refusal says to write a message file: `new`'s path as one shell word, and
    in the working folder that the file is the writer's to delete."""
    if new.outside:
        return f"a new file, {new.quoted}"
    return (f"a new file in the working folder, such as {new.quoted}, which you delete "
            "after the send")


def example(*, ascii_only: bool = False) -> str:
    """`EXAMPLE` as a file holds it, one key to a line. `ascii_only` writes every
    character outside ASCII as a JSON escape, which reads back as the same text."""
    lines = [f"{json.dumps(key)}: {json.dumps(value, ensure_ascii=ascii_only)}"
             for key, value in EXAMPLE.items()]
    return "{" + ",\n ".join(lines) + "}"


def read(path, *, cwd=None,
         new_file: Callable[[], NewMessageFile] = new_message_file) -> MessageFile:
    """The message file at `path`, relative to `cwd` (else the working folder). Raises
    `FileRefused`; `new_file` gives the file a refusal names to write instead, and is
    called for a refusal alone."""

    def how() -> str:
        return HOW_TO_WRITE.format(where=place_text(new_file()))

    raw, identity = _read_bytes(path, cwd, new_file)
    if raw.startswith(BOM):
        raw = raw[len(BOM):]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FileRefused(
            "not-utf8",
            f"the file isn't UTF-8 (byte {exc.start} isn't): whatever wrote it used "
            f"another encoding, such as UTF-16 or the system's code page. {how()}"
        ) from None
    try:
        held = json.loads(text, object_pairs_hook=_once, parse_constant=_no_constant)
    except _Twice:
        raise FileRefused("key-twice", "a key is in the file twice: give each key once. "
                          f"{how()}") from None
    except (ValueError, RecursionError) as exc:
        where = (f" (line {exc.lineno}, column {exc.colno})"
                 if isinstance(exc, json.JSONDecodeError) else "")
        raise FileRefused(
            "not-json",
            f"the file isn't one JSON object{where}: whatever wrote it may have changed "
            f"its quotes or backslashes. {how()}") from None
    if not isinstance(held, dict):
        raise FileRefused("not-object", "the file holds JSON but not one object with "
                          f"the keys {', '.join(KEYS)}. {how()}")
    unknown = [key for key in held if key not in KEYS]
    if unknown:
        raise FileRefused("unknown-key", f"the file holds a key that isn't one of "
                          f"{', '.join(KEYS)}: give only those.")
    _refuse_replaced(held, how)
    for key in ("mark", "text", "asked"):
        if key in held and not isinstance(held[key], str):
            raise FileRefused("type", f"the file's {key} isn't a string: give it as text "
                              "between double quotes.")
    said = held.get("said")
    if "said" in held and (not isinstance(said, list)
                           or not all(isinstance(quote, str) for quote in said)):
        raise FileRefused("type", "the file's said isn't a list of strings: give it as "
                          "[\"one quote\", \"another\"].")
    if "mark" not in held:
        raise FileRefused("no-mark", f"the file has no mark: give \"mark\" with the text "
                          f"`moxi comms send --help` shows. {how()}")
    if held["mark"] != MARK:
        raise FileRefused(
            "mark-changed",
            "the file's mark isn't the mark comms gives: whatever wrote the file changed "
            f"its text, so its words may be changed too, and nothing of it is sent. "
            f"{how()}")
    if "said" not in held and "text" not in held:
        raise FileRefused("no-text", "the file gives neither text nor said: give text, "
                          "said, or both.")
    return MessageFile(text=held.get("text"),
                       said=None if said is None else tuple(said),
                       asked=held.get("asked"), identity=identity)


def _read_bytes(path, cwd, new_file) -> tuple[bytes, tuple[int, int, int, int]]:
    """The bytes of the regular file at `path`, at most `MAX_BYTES` of them, and the
    file's identity (`message_dir.identity_of`). A pipe or a
    device is opened without waiting on it, and refused once its kind is known."""
    name = str(path)
    if name == "-" or not name:
        raise FileRefused("not-a-file", "--message-file takes the path of a file; "
                          "standard input is not read. Write the message to "
                          f"{place_text(new_file())}, and give its path.")
    where = Path(name)
    if cwd is not None and not where.is_absolute():
        where = Path(cwd) / where
    try:
        fd = os.open(where, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
                     | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        raise FileRefused("no-file", "there is no file at that path: give the path of "
                          "the message file (a relative one is read from the working "
                          "folder).") from None
    except (IsADirectoryError, PermissionError):
        # Windows answers "permission denied" for a folder.
        if where.is_dir():
            raise FileRefused("not-a-file", "that path is a folder, not a file: give the "
                              "path of the message file.") from None
        raise FileRefused("unreadable", "the file can't be read: this process has no "
                          "permission to. Write the message to "
                          f"{place_text(new_file())}, and give its path.") from None
    except OSError as exc:
        why = exc.strerror or type(exc).__name__
        raise FileRefused("unreadable", f"the file can't be opened ({why}).") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            kind = ("a folder" if stat.S_ISDIR(info.st_mode) else
                    "a pipe" if stat.S_ISFIFO(info.st_mode) else
                    "a device" if stat.S_ISCHR(info.st_mode) or stat.S_ISBLK(info.st_mode)
                    else "not a regular file")
            raise FileRefused("not-a-file", f"that path is {kind}, not a regular file: "
                              "write the message to a file and give its path.")
        if info.st_size > MAX_BYTES:
            raise FileRefused("too-big", _too_big(info.st_size))
        with os.fdopen(fd, "rb", closefd=True) as fh:
            fd = -1
            raw = fh.read(MAX_BYTES + 1)
    except OSError as exc:
        why = exc.strerror or type(exc).__name__
        raise FileRefused("unreadable", f"the file can't be read ({why}).") from None
    finally:
        if fd >= 0:
            os.close(fd)
    if len(raw) > MAX_BYTES:
        raise FileRefused("too-big", _too_big(len(raw)))
    return raw, identity_of(info)


def _too_big(size: int) -> str:
    return (f"the file is {size} bytes, over the {MAX_BYTES} a message file holds: put "
            "the content somewhere it can live and send a pointer to it.")


class _Twice(ValueError):
    """A JSON object with a key given twice."""


def _once(pairs) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise _Twice()
    return out


def _no_constant(name):
    raise ValueError(f"{name} is not JSON")


def _refuse_replaced(value, how) -> None:
    """Refuse U+FFFD or a lone surrogate anywhere in `value`, key or string: each is a
    character an encoding put where it couldn't read one."""
    strings: list[str] = []
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            strings.append(item)
        elif isinstance(item, dict):
            strings.extend(item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    for text in strings:
        if "\ufffd" in text:
            raise FileRefused(
                "replaced", "the file holds U+FFFD, the character an encoding writes for "
                "one it couldn't read: whatever wrote the file changed its text. "
                f"{how()}")
        if any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
            raise FileRefused(
                "surrogate", "the file holds half of a character (a lone surrogate): "
                f"whatever wrote the file split one. {how()}")


__all__ = ["BOM", "EXAMPLE", "FileRefused", "HOW_TO_WRITE", "KEYS", "MARK", "MAX_BYTES",
           "MessageFile", "example", "place_text", "read"]
