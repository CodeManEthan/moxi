"""turns' removal guard: refuse, before it runs, a shell command that Claude Code's own
dangerous-removal check would stop for the user's approval even in bypass mode, where the
agent would sit blocked until someone clicks. Claude Code 2.1.316 refuses such a stop by
itself after about two minutes (1:45 on its countdown) when nobody answers, so an
unattended agent loses that long and then the command.

It covers the shell call on each harness: `Bash` on Claude Code and Codex, `bash` on
OpenCode 1 and `shell` on OpenCode 2, and `bash` and `powershell` on Pi, each with its
`command` as a string. Codex, OpenCode and Pi have no such approval stop, so there the
reason says why the guard still refuses: with nobody watching, a `*` after a change of
folder can delete files in a folder nobody checked. The fixes it names
are the same on every harness.

One coarse text rule, rule T, no shell parsing. It reads the command with the body of each
file-writing here-document cut out (below), and refuses when the text holds a `cd`,
`pushd`, `popd` or `chdir` word, an `rm` or `rmdir` word and a `*`, all in the text as
written, or all in the text with every `'`, `"` and `\\` deleted. A word here is one not
preceded or followed by a letter, a digit or `_`.

The guard covers only that one stop. Claude Code also stops other removals for approval
(a removal of the working directory or a directory above it, a path it can't read, a
removal inside a shell's `-c` script); a guard at the permission ask step can refuse those
when they are asked.

The heredoc cut: before the rule reads the command, the body of a here-document is cut out
when its delimiter is quoted (`<<'X'`, `<<"X"` or `<<\\X`, with or without `-` and a space
before the delimiter), the command before its `<<` is a file writer, no `|` or `|&` follows
later on the operator's line, and a closing line ends the body (the delimiter alone on a
line, or after leading tabs with `<<-`). A file writer is `cat` or `tee`, or `python3` or
`node` with a `-` argument, by base name, after any leading `{`, `!`, `do`, `then`, `else`
and `time` words and `NAME=value` assignments. The scan follows single and double quotes,
backslashes, `$'...'` and comments, so an operator inside a string or a comment does not
count; `<<<` is a here-string. Every here-document body is stepped over, cut or not, so its
text can't open a quote. Everything else is kept: an unquoted delimiter, a body fed to
anything else (`bash`, `sh -s`, `sudo cat`, `python3` with no `-`), a body with no closing
line, and a closing line indented without `<<-`.

A command over `READ_LIMIT` characters is not cut. Rule T is put to the whole text as
it stands, with quotes kept and with every `'`, `"` and `\\` deleted, and a match is
refused with `REASON_LONG`: at that length the guard can't tell file content from
commands. The guard judges commands of up to a few million characters in time. Every
other long command runs. `rules()` and `cut_heredocs()` take any length; only
`refusal()` applies the limit.

A command that is not text is let through, and so is every call the guard can't read: a
break lets the call through too (`on_error = "allow"`).

The guard's `match` passes every command the rule could refuse, a removal word with any
run of `\\`, `'` and `"` between its letters, so a Bash call the filter passes over never
leaves the runner.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Mapping

from . import Deny, ToolCall

#: The Claude Code version the rule was checked against. The doctor warns when the
#: installed Claude Code is newer: its removal check may have moved.
CHECKED_CLAUDE = "2.1.325"

REASON_T = (
    "Refused before it ran (turns removal guard). This command's text mentions a directory "
    "change (cd, pushd, popd or chdir), a removal (rm or rmdir) and a `*`. After a cd, "
    "Claude Code can't tell which directory a relative `*` means, so it stops for the user's "
    "approval even in bypass mode: you would sit blocked until they click, or, with nobody "
    "there, about two minutes before Claude Code refuses it anyway. This guard checks text "
    "only, so it also refuses when those words are just in a string or in file content. "
    "Two fixes:\n"
    "(1) Drop the cd and use full paths, such as `rm -rf ~/tmp/x/*` for a scratch directory "
    "under your home, and `git -C DIR`, `tar -C DIR` or `make -C DIR` for the other steps. "
    "Don't point rm at your working directory or a directory above it: Claude Code stops on "
    "that too.\n"
    "(2) If the text is file content, write the file with the Write tool instead of Bash, or "
    "feed it to cat through a heredoc whose delimiter is quoted: the guard skips only the "
    "body of a quoted heredoc (<<'EOF') fed to cat, tee, python3 - or node -."
)
#: Rule T's reason on a harness with no approval stop of this kind (Antigravity, Codex,
#: OpenCode, Pi).
REASON_T_UNWATCHED = (
    "Refused before it ran (turns removal guard). This command's text mentions a directory "
    "change (cd, pushd, popd or chdir), a removal (rm or rmdir) and a `*`. After a change "
    "of folder, a relative `*` means whatever folder the shell ended up in, and with nobody "
    "watching, the removal can delete files in a folder nobody checked. This guard checks "
    "text only, so it also refuses when those words are just in a string or in file "
    "content. Two fixes:\n"
    "(1) Drop the cd and use full paths, such as `rm -rf ~/tmp/x/*` for a scratch directory "
    "under your home, and `git -C DIR`, `tar -C DIR` or `make -C DIR` for the other steps.\n"
    "(2) If the text is file content, write the file with your file-writing tool instead "
    "of the shell, or feed it to cat through a heredoc whose delimiter is quoted: the guard "
    "skips only the body of a quoted heredoc (<<'EOF') fed to cat, tee, python3 - or node -."
)
#: The longest command `refusal()` cuts and reads in full. A longer command is judged
#: by rule T on its whole text, with no here-document cut.
READ_LIMIT = 64 * 1024
#: The reason for a command over `READ_LIMIT` whose whole text matches rule T.
REASON_LONG = (
    "Refused before it ran (turns removal guard). This command's text mentions a directory "
    "change (cd, pushd, popd or chdir), a removal (rm or rmdir) and a `*`, and is over "
    "65,536 characters, too long for the guard to tell file content from commands. "
    "Two fixes:\n"
    "(1) If the text is file content, write the file with your file-writing tool instead "
    "of the shell.\n"
    "(2) Split the command into shorter ones."
)
#: Each rule's letter and its reason, on Claude Code.
REASONS = {"T": REASON_T}
#: Each rule's letter and its reason, per harness; a harness not named here gets
#: `REASONS`.
HARNESS_REASONS = {"antigravity": {"T": REASON_T_UNWATCHED},
                   "claude": REASONS, "codex": {"T": REASON_T_UNWATCHED},
                   "copilot": {"T": REASON_T_UNWATCHED},
                   "grok": {"T": REASON_T_UNWATCHED},
                   "muse": {"T": REASON_T_UNWATCHED},
                   "opencode": {"T": REASON_T_UNWATCHED}, "pi": {"T": REASON_T_UNWATCHED}}

# Rule T's searches.
CD = re.compile(r"(?<![A-Za-z0-9_])(cd|pushd|popd|chdir)(?![A-Za-z0-9_])")
RM = re.compile(r"(?<![A-Za-z0-9_])(rm|rmdir)(?![A-Za-z0-9_])")

# A here-document operator after its <<: an optional -, then the delimiter, quoted ('X',
# "X", \X) or bare.
HEREDOC = re.compile(r"(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\([A-Za-z0-9_]+)|([A-Za-z0-9_]+))")
# The words that may lead a command before its name.
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
LEADERS = ("{", "!", "do", "then", "else", "time")

_WORD = re.compile(r"\s*(\S+)")
_REST_OF_WORD = re.compile(r"\S*")
_A_SPACE = re.compile(r"\s")
_A_DASH_WORD = re.compile(r"(?<!\S)-(?!\S)")
_WRITER_NAMES = ("cat", "tee", "python3", "node")


class _LineStarts:
    """Where lines with a given text start in one command text, read once on first use.

    One table holds the lines as written and one the lines with leading tabs dropped,
    for `<<-`. This table is this guard's own: a body that starts at the very end of
    the text counts as closed there when its delimiter is empty, and not otherwise.
    """

    def __init__(self, raw: str):
        self._raw = raw
        self._tables: dict[bool, dict[str, list[int]]] = {}

    def closing(self, start: int, delim: str, *, tabs: bool) -> tuple[int, int] | None:
        """(where the body that starts at `start` ends, where the text after its closing
        line starts), or None when no line closes it."""
        raw = self._raw
        if start == len(raw):
            return (start, start) if delim == "" else None
        table = self._tables.get(tabs)
        if table is None:
            table = {}
            at = 0
            for line in raw.split("\n"):
                table.setdefault(line.lstrip("\t") if tabs else line, []).append(at)
                at += len(line) + 1
            self._tables[tabs] = table
        starts = table.get(delim, ())
        pick = bisect.bisect_left(starts, start)
        if pick == len(starts):
            return None
        body_end = starts[pick]
        newline = raw.find("\n", body_end)
        return body_end, (len(raw) if newline < 0 else newline + 1)


class _WriterSoFar:
    """Whether the command being read feeds a file, carried from one operator to the next.

    It answers, for the text from the command's start up to the operator at hand,
    exactly what `feeds_a_file` answers for that text, and reads each part of that
    text once: how far the leading words and assignments are read, where the name
    starts and ends, and whether a `-` word has come. Only the name's last few
    characters are compared, so a long name is never copied. A word cut by the
    operator counts as a word at that operator and goes on growing after it.
    """

    def __init__(self, raw: str, start: int):
        self._raw = raw
        self._pos = start
        self._in_value = False
        self._name_start: int | None = None
        self._name_end: int | None = None
        self._scan = start
        self._dash = False

    def feeds(self, end: int) -> bool:
        raw = self._raw
        while self._name_start is None:
            if self._in_value:
                self._pos = _REST_OF_WORD.match(raw, self._pos, end).end()
                if self._pos == end:
                    return False
                self._in_value = False
            match = _WORD.match(raw, self._pos, end)
            if not match:
                return False
            word = match.group(1)
            if word in LEADERS:
                if match.end() == end:
                    return False
                self._pos = match.end()
            elif ASSIGNMENT.match(word):
                self._pos = match.end()
                self._in_value = True
            else:
                self._name_start = self._scan = match.start(1)
        if self._name_end is None:
            space = _A_SPACE.search(raw, self._scan, end)
            if space:
                self._name_end = self._scan = space.start()
            else:
                self._scan = end
        name_end = end if self._name_end is None else self._name_end
        found = None
        for name in _WRITER_NAMES:
            at = name_end - len(name)
            if at >= self._name_start and raw.startswith(name, at) and (
                    at == self._name_start or raw[at - 1] == "/"):
                found = name
                break
        if found in ("cat", "tee"):
            return True
        if found is None or self._name_end is None:
            return False
        if self._dash:
            return True
        dash = _A_DASH_WORD.search(raw, self._scan, end)
        if dash and dash.end() < end:
            self._dash = True
        self._scan = max(self._name_end, end - 1)
        return bool(dash)


def feeds_a_file(cmd: str) -> bool:
    """The command text before a here-document operator is a file writer: `cat` or `tee`,
    or `python3` or `node` with a `-` argument, after its leading words and assignments."""
    words = cmd.split()
    while words and (words[0] in LEADERS or ASSIGNMENT.match(words[0])):
        words.pop(0)
    if not words:
        return False
    name = words[0].rsplit("/", 1)[-1]
    return name in ("cat", "tee") or (name in ("python3", "node") and "-" in words[1:])


def cut_heredocs(raw: str) -> str:
    """`raw` with the body of each quoted here-document fed to a file writer cut out.

    A body that starts at the very end of the text counts as closed there when its
    delimiter is empty, and not otherwise. Each part of the text is read once: a
    here-document's closing line comes from `_LineStarts`, whether the command feeds
    a file is carried by `_WriterSoFar`, and a single `|` is remembered as how many
    here-documents were open at it, which the newline then leaves uncut.
    """
    keep, last = [], 0
    i, n = 0, len(raw)
    quote = None
    lines = _LineStarts(raw)
    writer = _WriterSoFar(raw, 0)
    pending: list[list] = []  # here-documents opened on this line: [delimiter, tabs, cut]
    piped = 0  # how many of `pending` a single | on this line has already kept
    while i < n:
        c = raw[i]
        if quote:
            if c == "\\" and quote != "'":
                i += 2
                continue
            if (c == "'" and quote in ("'", "$'")) or (c == '"' and quote == '"'):
                quote = None
            i += 1
        elif c == "\\":
            i += 2
        elif c in "'\"":
            quote = c
            i += 1
        elif raw.startswith("$'", i):
            quote = "$'"
            i += 2
        elif c == "#" and (i == 0 or raw[i - 1] in " \t\n;&|()"):
            j = raw.find("\n", i)
            i = n if j < 0 else j
        elif raw.startswith("<<<", i):
            i += 3
        elif raw.startswith("<<", i):
            m = HEREDOC.match(raw, i + 2)
            if m:
                quoted = m.group(5) is None
                delim = next(g for g in m.group(2, 3, 4, 5) if g is not None)
                pending.append([delim, m.group(1) == "-",
                                quoted and writer.feeds(i)])
                i = m.end()
            else:
                i += 2
        elif raw.startswith("||", i):
            i += 2
            writer = _WriterSoFar(raw, i)
        elif c == "|":
            piped = len(pending)
            i += 1
            writer = _WriterSoFar(raw, i)
        elif c in ";&()":
            i += 1
            writer = _WriterSoFar(raw, i)
        elif c == "\n":
            i += 1
            for at, (delim, tabs, cut) in enumerate(pending):
                found = lines.closing(i, delim, tabs=tabs)
                if found is None:
                    break
                body_end, after = found
                if cut and at >= piped:
                    keep.append(raw[last:i])
                    last = body_end
                i = after
            writer = _WriterSoFar(raw, i)
            pending = []
            piped = 0
        else:
            i += 1
    keep.append(raw[last:])
    return "".join(keep)


def _matches(text: str) -> bool:
    """The text, as written and with every `'`, `"` and `\\` deleted, matches rule T."""
    return any(CD.search(t) and RM.search(t) and "*" in t
               for t in (text, re.sub(r"['\"\\]", "", text)))


def rules(raw: str) -> str:
    """The rules `raw` breaks, as their letters: "T" or empty. The rule reads `raw` with
    its file-writing here-document bodies cut out."""
    return "T" if _matches(cut_heredocs(raw)) else ""


def refusal(command: str, harness: str = "claude") -> str | None:
    """The refusal for `command` on `harness`, or None to let it run.

    A command over `READ_LIMIT` characters is not cut: rule T is put to the whole
    text as it stands, and only a match is refused, with `REASON_LONG`.
    """
    if len(command) > READ_LIMIT:
        return REASON_LONG if _matches(command) else None
    found = rules(command)
    reasons = HARNESS_REASONS.get(harness, REASONS)
    return "\n\n".join(reasons[r] for r in found) if found else None


def judge(call: ToolCall) -> Deny | None:
    """The guard's judge: a shell call's `command`, refused when a rule matches, with the
    reason for the call's harness."""
    command = call.input.get("command") if isinstance(call.input, Mapping) else None
    if not isinstance(command, str):
        return None
    reason = refusal(command, call.harness)
    return Deny(reason) if reason else None


__all__ = ["CHECKED_CLAUDE", "READ_LIMIT", "REASON_LONG", "REASON_T", "REASON_T_UNWATCHED",
           "REASONS", "HARNESS_REASONS", "feeds_a_file", "cut_heredocs", "rules", "refusal",
           "judge"]
