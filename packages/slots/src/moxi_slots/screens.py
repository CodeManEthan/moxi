"""The screens drawn outside a session, as data, and the one rule that matches them.

slots types only on screens no session has control of: Claude Code's startup warnings
(folder trust, an added directory, development channels, the bypass-permissions warning)
and its exit dialog. Each is a `Screen` here, and `answer_screen` presses a key only after a full
match against one of them (see `answer`). Six more screens are declared to be read and
never answered (`answerable` False): Claude Code's first-run theme picker and welcome
screen, its Claude-in-Chrome dialog, Antigravity CLI's folder-trust screen and its
permission cards, including its file-access card. A caller
can name them, so it knows what holds a session, and `answer_screen` refuses them.

The matcher reads plain text: `capture-pane -p`, or an `-e` capture with its escape
sequences removed (`plain`), since a capture with colour can put a colour change between
the words of one phrase. Claude Code draws a no-break space after its marker; it reads
as a space.

The region of a screen is the rows below the last full-width rule: a row of `─`, or a
row of `▔`, at least as wide as the pane at the read. Claude Code 2.1.340 draws its exit
dialog below a row of `▔` and no `─` row at all. A pane with no such row has no region for it, so
it matches nothing. A screen drawn with no rule (`ruled` False: the first-run theme
picker and welcome screen, and Antigravity CLI's folder-trust screen) has the whole pane
as its region. A foot screen (`foot` True: Antigravity CLI's quota card) has as its
region the last run of non-blank rows above the pane's second-to-last full-width rule,
with blank rows directly above that rule skipped; a pane with fewer than two full-width
rules has no such region.

The rule: a screen fully matches when every phrase of one of its wordings (`phrases`,
or a set of `other_phrases`) is in its region in order, its option row is there, exactly
one row in the region is marked, its item rows are only of the kinds allowed, and the
pane is not in copy mode. A card screen instead needs a question, at least two numbered
options, at most one option marked, and its phrases as the last rows. Where the marker
sits is not part of the match; it decides the key. A screen slots never answers needs no
marked row, since no key is decided on it.

An option row is a region row whose text, without the marker, spaces and any
`<digits>. ` index, equals the option. A marked row is a region row whose text starts
with the marker.

**A screen that names a directory** (`named_dir`: Claude Code's question about a directory
passed with `--add-dir`) is answered for one directory only. The caller binds the screen to
it with `Screen.for_dir`, giving each spelling of that one directory it accepts, and the
bound screen fully matches only while the rows that name a directory name exactly one, and
it equals one of those spellings, character for character. Every read an answer decides a
key on holds that check, so no key goes to a screen that has come to name another. The
unbound screen is recognized and never fully matches. Rows are put together into one name
only where a row fills the pane's width, as a hard wrap leaves it, and the next row doesn't
itself start as a path does; anything else reads as more names than one.

Recognition is by content only: no Claude Code version is read.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

#: Claude Code's marker for the chosen row of a dialog.
MARKER = "❯"
#: The rule a dialog sits below.
RULE = "─"
#: The other rule a dialog may sit below: Claude Code 2.1.340 draws its exit dialog under
#: a row of `▔`.
TOP_RULE = "▔"
#: What `then` may be: the pane must die, or the screen must leave.
ENDED = "ended"
GONE = "gone"

# Escape sequences a `capture-pane -e` holds: CSI (colours, styles), OSC (links, titles,
# ended by BEL or ST), and the two-byte ones.
_CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ESC = re.compile(r"\x1b[@-Z\\-_]")
_INDEX = re.compile(r"\d+\.\s+")
_CARD_INDEX = re.compile(r"(\d+)\.\s+")
# How an absolute path starts, on any system; `~` is a home folder's short form.
_PATH_START = re.compile(r"[/\\~]|[A-Za-z]:[/\\]")
_FOOT_RESET = re.compile(r"\bResets in\s+((?:\d+[dhms])+)\b")
_FOOT_CLOCK = re.compile(r"\bResets\s+(?!in\s)\S.*\.\s*$")


@dataclass(frozen=True)
class Items:
    """The rows a screen lists between a phrase and its choices, each `<kind> · <what>`.

    `after` is the phrase on the row they follow; `kinds` the kinds allowed. The item
    rows end at the first marked or numbered row. The list may be a padded table that
    wraps in a narrow pane: an item starts at a row holding `sep`, and each row after it
    without `sep` adds its text left of the separator's column to the item's kind, until
    the next item, a blank row or the choices. A wrapped row whose text cell itself
    holds `sep` is still a wrapped row when its kind cell is padded to that column and
    that `sep` sits past it: a new item's `sep` in such a table sits at the column, and
    in an unpadded list a new kind's cell holds no padding there."""

    after: str
    kinds: tuple[str, ...]
    sep: str = " · "


@dataclass(frozen=True)
class NamedDir:
    """Where a screen names a directory: on the rows after the one row that reads `after`,
    up to the one row that starts with `before`."""

    after: str
    before: str


@dataclass(frozen=True)
class Screen:
    """A screen slots may answer.

    `phrases` must all be in the region, in order; `other_phrases` holds other wordings
    of the same screen, each a set that may stand for `phrases` whole (sets never mix);
    `option` is the row to choose, or
    None for a read-only screen recognized by its phrases alone;
    `marker` marks the chosen row; `items`, when set, limits the item rows to its kinds;
    `move` says whether Up and Down may move the marker toward the option (when it is
    False the key is Enter alone); `then` is what must follow Enter: `ended` (the pane
    dies) or `gone` (the screen leaves). `ruled` False means the screen draws no
    full-width rule and is read over the whole pane. `answerable` False means slots
    reads the screen and never presses a key on it. `card` replaces the named option
    check with Antigravity CLI's question-and-numbered-options card shape; a card is
    always read only. `foot` True means the screen is read only in the foot block
    above the pane's second-to-last full-width rule; a foot screen is always read
    only. `named_dir` says where the screen names a directory, and `own_dirs` holds the
    spellings of the one directory it may be answered for, which `for_dir` sets; with
    none, the screen never fully matches."""

    name: str
    phrases: tuple[str, ...]
    option: str | None
    move: bool
    then: str
    marker: str = MARKER
    items: Items | None = None
    ruled: bool = True
    answerable: bool = True
    card: bool = False
    foot: bool = False
    other_phrases: tuple[tuple[str, ...], ...] = ()
    named_dir: NamedDir | None = None
    own_dirs: tuple[str, ...] = ()

    def __post_init__(self):
        if self.then not in (ENDED, GONE):
            raise ValueError(f"then is {ENDED!r} or {GONE!r}, not {self.then!r}")
        if not self.phrases or not self.marker or (self.answerable and not self.option):
            raise ValueError("a screen needs phrases and a marker, and an answerable "
                             "screen needs an option")
        if not all(self.other_phrases):
            raise ValueError("each set of other_phrases needs phrases")
        if self.card and self.answerable:
            raise ValueError("a card screen is read, never answered")
        if self.foot and self.answerable:
            raise ValueError("a foot screen is read, never answered")
        if self.own_dirs and self.named_dir is None:
            raise ValueError("only a screen that names a directory is bound to one")
        if not all(_PATH_START.match(own_dir) for own_dir in self.own_dirs):
            raise ValueError("own_dirs holds absolute paths")

    def for_dir(self, *own_dirs: str) -> Screen:
        """This screen bound to one directory: it fully matches only while it names
        exactly that one. `own_dirs` are the spellings of its absolute path to accept."""
        if not own_dirs:
            raise ValueError("for_dir takes the directory's path")
        return replace(self, own_dirs=tuple(own_dirs))

    def to_json(self) -> dict:
        return {"name": self.name, "phrases": list(self.phrases), "option": self.option,
                "move": self.move, "then": self.then, "marker": self.marker,
                "items": None if self.items is None else
                {"after": self.items.after, "kinds": list(self.items.kinds)},
                "ruled": self.ruled, "answerable": self.answerable, "card": self.card,
                "foot": self.foot,
                "other_phrases": [list(wording) for wording in self.other_phrases],
                "named_dir": None if self.named_dir is None else
                {"after": self.named_dir.after, "before": self.named_dir.before},
                "own_dirs": list(self.own_dirs)}

    @property
    def wordings(self) -> tuple[tuple[str, ...], ...]:
        """`phrases`, then each set of `other_phrases`."""
        return (self.phrases, *self.other_phrases)


#: Claude Code's exit dialog with background work running. Its one key is Enter, on
#: "Exit and stop tasks", and only shells, monitors and scheduled tasks may be listed.
CLAUDE_EXIT_DIALOG = Screen(
    name="CLAUDE_EXIT_DIALOG",
    phrases=("Background work is running", "will stop when you exit"),
    option="Exit and stop tasks", move=False, then=ENDED,
    items=Items(after="will stop when you exit",
                kinds=("shell", "monitor", "scheduled task")))

#: The folder trust warning, in either wording: headed "Accessing workspace:" with an
#: "Enter to confirm" foot, or, from Claude Code 2.1.353, headed "Trust this folder?"
#: with an "enter to confirm" foot. Both draw the marker on "No, exit" above the option,
#: so answering takes one Down, then Enter.
CLAUDE_TRUST_DIR = Screen(
    name="CLAUDE_TRUST_DIR",
    phrases=("Accessing workspace:", "Enter to confirm"),
    option="Yes, I trust this folder", move=True, then=GONE,
    other_phrases=(("Trust this folder?", "enter to confirm"),))

#: Claude Code's question about a directory passed with `--add-dir` that it doesn't trust,
#: drawn after the folder trust screen and before the bypass-permissions warning, once for
#: each such directory. "Yes, add it" lets Claude Code load the directory's skills, commands
#: and agents, so the screen is answered only once bound to one directory (`for_dir`). The
#: marker is drawn on the choice above the option, which reads "No, start without it" or
#: "No, exit".
CLAUDE_ADD_DIR = Screen(
    name="CLAUDE_ADD_DIR",
    phrases=("Adding a new directory:", "This session hasn't worked", "enter to confirm"),
    option="Yes, add it", move=True, then=GONE,
    named_dir=NamedDir(after="Adding a new directory:", before="This session hasn't worked"))

#: The development channels warning, drawn with the marker on the option.
CLAUDE_DEV_CHANNELS = Screen(
    name="CLAUDE_DEV_CHANNELS",
    phrases=("Loading development channels", "Enter to confirm"),
    option="I am using this for local development", move=True, then=GONE)

#: The warning a `bypassPermissions` session draws before it starts, with the marker on
#: "No, exit" above the option. Answering it makes Claude Code write
#: `skipDangerousModePermissionPrompt: true` into its user settings.
CLAUDE_BYPASS_WARNING = Screen(
    name="CLAUDE_BYPASS_WARNING",
    phrases=("WARNING: Claude Code running in Bypass Permissions mode",
             "By proceeding, you accept"),
    option="Yes, I accept", move=True, then=GONE)

#: Claude Code's first-run theme picker, the first screen in a config folder it has never
#: run in. It draws no full-width rule. slots never answers it: the choice is the
#: person's.
CLAUDE_THEME_PICKER = Screen(
    name="CLAUDE_THEME_PICKER",
    phrases=("Let's get started.",
             "Choose the text style that looks best with your terminal"),
    option="Dark mode", move=True, then=GONE, ruled=False, answerable=False)

#: Claude Code's first-run welcome screen with its security notes, drawn after the theme
#: picker. It has no rule and no option row but its prompt line. slots never answers it.
CLAUDE_WELCOME = Screen(
    name="CLAUDE_WELCOME",
    phrases=("Welcome to Claude Code", "Security notes:", "Press Enter to continue"),
    option="Press Enter to continue…", move=False, then=GONE, ruled=False,
    answerable=False)

#: The dialog Claude Code draws once onboarding is done, when it finds the Claude in Chrome
#: extension, until it is answered once. slots never answers it, so it never presses
#: "Yes, use my browser".
CLAUDE_CHROME_DIALOG = Screen(
    name="CLAUDE_CHROME_DIALOG",
    phrases=("Claude in Chrome extension detected", "Enter to confirm"),
    option="No, keep browser tools off", move=True, then=GONE, answerable=False)

#: Antigravity CLI's folder-trust screen. It draws no full-width rule, and slots reads it
#: only in panes 80 columns and wider, the captured widths. slots never answers it: the
#: choice is the person's.
AGY_TRUST_DIR = Screen(
    name="AGY_TRUST_DIR",
    phrases=("Accessing workspace:", "Do you trust the contents of this project?",
             "Antigravity CLI requires permission to read, edit, and execute files here."),
    option="Yes, I trust this folder", move=True, then=GONE, marker=">", ruled=False,
    answerable=False)

#: Antigravity CLI's file-access card, drawn mid-run below a full-width rule when its
#: file tool reads a guarded file. slots never answers it: the choice is the person's.
AGY_FILE_ACCESS = Screen(
    name="AGY_FILE_ACCESS",
    phrases=("Allow access to this file?", "No, deny access"),
    option="Yes, allow access", move=True, then=GONE, marker=">", ruled=True,
    answerable=False)

#: Antigravity CLI's quota card, drawn at the transcript's foot above the input box
#: when the account has no quota left. slots reads only that foot block for it and
#: never answers it.
AGY_QUOTA = Screen(
    name="AGY_QUOTA",
    phrases=("⚠", "Resets", "Error ID:"),
    option=None, move=False, then=GONE, marker=">", ruled=False,
    answerable=False, foot=True)

#: Any Antigravity CLI permission card, recognized by the question, numbered options
#: and footer it draws below the pane's last full-width rule. slots never answers it.
AGY_CARD = Screen(
    name="AGY_CARD",
    phrases=("↑/↓ Navigate", "esc to cancel"),
    other_phrases=(("↑/↓ navigate", "esc to cancel"),),
    option="(any)", move=True, then=GONE, marker=">", ruled=True,
    answerable=False, card=True)

#: Every screen slots ships.
SCREENS = (CLAUDE_EXIT_DIALOG, CLAUDE_TRUST_DIR, CLAUDE_ADD_DIR, CLAUDE_DEV_CHANNELS,
           CLAUDE_BYPASS_WARNING, CLAUDE_THEME_PICKER, CLAUDE_WELCOME,
           CLAUDE_CHROME_DIALOG, AGY_QUOTA, AGY_FILE_ACCESS, AGY_CARD, AGY_TRUST_DIR)


def plain(text: str) -> str:
    """`text` without escape sequences, a no-break space read as a space."""
    text = _OSC.sub("", text)
    text = _CSI.sub("", text)
    text = _ESC.sub("", text)
    return text.replace(" ", " ")


def rows(text: str) -> list[str]:
    """The rows of a capture, as plain text with trailing blanks cut."""
    return [row.rstrip() for row in plain(text).split("\n")]


def is_rule(row: str, width: int) -> bool:
    """Whether `row` is a full-width rule: only `─`, or only `▔`, at least `width` of
    them."""
    row = row.rstrip()
    return len(row) >= max(width, 1) and set(row) in ({RULE}, {TOP_RULE})


def region(text: str, width: int, *, ruled: bool = True) -> tuple[str, ...] | None:
    """The rows below the last full-width rule (trailing blank rows dropped), or None
    when there is no such rule. With `ruled` False, every row of the capture."""
    found = rows(text)
    last = None if ruled else -1
    for i, row in enumerate(found):
        if ruled and is_rule(row, width):
            last = i
    if last is None:
        return None
    below = found[last + 1:]
    while below and not below[-1].strip():
        below.pop()
    return tuple(below)


def foot_block(text: str, width: int) -> tuple[str, ...] | None:
    """The last run of non-blank rows above the second-to-last full-width rule, with
    blank rows directly above that rule skipped, or None when the pane holds fewer
    than two full-width rules or no non-blank row above the second-to-last rule."""
    found = rows(text)
    rules = [i for i, row in enumerate(found) if is_rule(row, width)]
    if len(rules) < 2:
        return None
    end = rules[-2] - 1
    while end >= 0 and not found[end].strip():
        end -= 1
    if end < 0:
        return None
    start = end
    while start > 0 and found[start - 1].strip():
        start -= 1
    return tuple(found[start:end + 1])


def _is_foot_card(block: tuple[str, ...]) -> bool:
    if not block[-1].strip().startswith("Error ID:"):
        return False
    first = block[0].strip()
    if first.startswith("⚠ Individual quota reached"):
        return any(_FOOT_RESET.search(row) for row in block)
    if first.startswith("⚠ You've reached your") and "quota limit" in first:
        return any(_FOOT_CLOCK.search(row.strip()) for row in block)
    return False


def bare(row: str, marker: str = MARKER) -> str:
    """A row's text without the marker, spaces and a `<digits>. ` index."""
    text = row.strip()
    if text.startswith(marker):
        text = text[len(marker):].strip()
    found = _INDEX.match(text)
    if found:
        text = text[found.end():]
    return text.strip()


def marked(row: str, marker: str = MARKER) -> bool:
    return row.lstrip().startswith(marker)


@dataclass(frozen=True)
class Match:
    """One screen held against one read.

    `present`: every phrase is in the region, in order. `full`: the whole rule holds.
    `why` says what failed (empty on a full match). `rows` is the region. `marked` and
    `option` are the region indexes of the marked row (when exactly one) and of the
    option row, else None. `names_own` says, for a present screen bound to a directory
    (`Screen.for_dir`), whether it names exactly that one; None for every other."""

    screen: Screen
    present: bool
    full: bool
    why: str
    rows: tuple[str, ...]
    marked: int | None = None
    option: int | None = None
    names_own: bool | None = None


def _in_order(phrases: Sequence[str], body: str) -> str | None:
    """The first phrase not found after the one before it, or None when all are."""
    at = 0
    for phrase in phrases:
        found = body.find(phrase, at)
        if found < 0:
            return phrase
        at = found + len(phrase)
    return None


@dataclass
class _Item:
    """One item of an `Items` list as read so far: its first row, stripped, the column
    its separator starts at, its kind cells and how many rows it spans."""

    first: str
    column: int
    cells: list[str]
    count: int = 1


def _item_why(item: _Item | None, items: Items) -> str:
    """Why `item` is not of `items`' kinds, or "" when it is (or there is no item)."""
    if item is None:
        return ""
    kind = " ".join(item.cells)
    if kind in items.kinds:
        return ""
    read = "" if item.count == 1 else f" (read as {kind!r} over {item.count} rows)"
    return f"the item row {item.first!r}{read} is not of the kinds {', '.join(items.kinds)}"


def _items_why(screen: Screen, region_rows: tuple[str, ...]) -> str:
    items = screen.items
    start = next((i for i, row in enumerate(region_rows) if items.after in row), None)
    if start is None:
        return f"no row holds {items.after!r}"
    item: _Item | None = None
    for row in region_rows[start + 1:]:
        text = row.strip()
        if not text or marked(row, screen.marker) or _INDEX.match(text):
            why = _item_why(item, items)
            if why or text:
                return why
            item = None
            continue
        if items.sep in row:
            column = row.index(items.sep)
            if item is not None and column > item.column:
                cell = row[:item.column]
                if not cell.strip() or cell.endswith("  "):
                    if cell.strip():
                        item.cells.append(cell.strip())
                    item.count += 1
                    continue
            why = _item_why(item, items)
            if why:
                return why
            item = _Item(text, column, [row[:column].strip()])
        elif item is None:
            return (f"the item row {text!r} is not of the kinds "
                    f"{', '.join(items.kinds)}")
        else:
            cell = row[:item.column].strip()
            if cell:
                item.cells.append(cell)
            item.count += 1
    return _item_why(item, items)


def _card_index(row: str, marker: str) -> int | None:
    """The numbered option index at the start of `row`, after an optional marker."""
    text = row.strip()
    if text.startswith(marker):
        text = text[len(marker):].strip()
    found = _CARD_INDEX.match(text)
    return int(found.group(1)) if found else None


def _card_shape(screen: Screen, region_rows: tuple[str, ...], phrases: tuple[str, ...]) \
        -> tuple[str, list[int], int | None, int | None]:
    """Why `region_rows` is not an agy card, its option rows, mark and first option.

    The option block is anchored backwards from the navigation row. Blank rows and
    wrapped continuation rows may sit inside it. Numbered rows must count back to one,
    and the non-blank row immediately before option one is the question.
    """
    first_phrase = next((i for i, row in enumerate(region_rows)
                         if phrases[0] in row), None)
    if first_phrase is None:
        return f"no row holds {phrases[0]!r}", [], None, None
    if not region_rows or phrases[-1] not in region_rows[-1]:
        return f"the last row does not hold {phrases[-1]!r}", [], None, None

    option_rows: list[int] = []
    expected: int | None = None
    for i in range(first_phrase - 1, -1, -1):
        index = _card_index(region_rows[i], screen.marker)
        if index is None:
            continue
        if expected is not None and index != expected - 1:
            return "the numbered option rows are not consecutive from 1", [], None, None
        option_rows.append(i)
        expected = index
        if index == 1:
            break
    option_rows.reverse()
    if len(option_rows) < 2 or expected != 1:
        return "fewer than two numbered option rows start at 1", [], None, None

    question = option_rows[0] - 1
    while question >= 0 and not region_rows[question].strip():
        question -= 1
    if question < 0 or not region_rows[question].strip().endswith("?"):
        return "the row before option 1 is not a question", [], None, None

    marks = [i for i in option_rows if marked(region_rows[i], screen.marker)]
    if len(marks) > 1:
        return f"{len(marks)} option rows are marked with {screen.marker!r}, not at most one", \
            option_rows, None, option_rows[0]
    return "", option_rows, marks[0] if marks else None, option_rows[0]


def dir_names(where: NamedDir, region_rows: Sequence[str], width: int) -> list[str]:
    """The directories a screen names at `where`, each put together from its rows. Empty
    when the rows around them are not each there exactly once, in order.

    Claude Code breaks a path too long for the pane at the last column but one, and a pane
    made narrower at its last. So a row that reaches there goes on in the next row, unless
    that one is blank or starts as a path does; every other row ends its name."""
    texts = [row.strip() for row in region_rows]
    heads = [i for i, text in enumerate(texts) if text == where.after]
    ends = [i for i, text in enumerate(texts) if text.startswith(where.before)]
    if len(heads) != 1 or len(ends) != 1 or ends[0] < heads[0]:
        return []
    names: list[str] = []
    goes_on = False
    for row, text in zip(region_rows[heads[0] + 1:ends[0]], texts[heads[0] + 1:ends[0]],
                         strict=True):
        if not text:
            goes_on = False
            continue
        if goes_on and not _PATH_START.match(text):
            names[-1] += text
        else:
            names.append(text)
        goes_on = len(row.rstrip()) >= width - 1
    return names


def _dir_why(screen: Screen, names: Sequence[str]) -> str:
    """Why a screen that names `names` is not one to answer, or "" when it names exactly
    the directory it is bound to."""
    if screen.own_dirs and len(names) == 1 and names[0] in screen.own_dirs:
        return ""
    said = "it names " + (" and ".join(repr(name) for name in names) or
                          "no directory that could be read")
    if not screen.own_dirs:
        return f"{said}, and was given no directory to be answered for"
    return f"{said}, not exactly the directory it may be answered for"


def match(screen: Screen, text: str, width: int, *, in_mode: bool = False) -> Match:
    """Hold `screen` against a capture `text` of a pane `width` columns wide."""
    if screen.foot:
        block = foot_block(text, width)
        if block is None or not _is_foot_card(block):
            return Match(screen, present=False, full=False,
                         why="no quota card at the transcript's foot",
                         rows=block or ())
        if in_mode:
            return Match(screen, present=True, full=False,
                         why="the pane is in copy mode", rows=block,
                         marked=None, option=0)
        return Match(screen, present=True, full=True, why="", rows=block,
                     marked=None, option=0)
    found = region(text, width, ruled=screen.ruled)
    if found is None:
        return Match(screen, present=False, full=False,
                     why="no full-width rule on screen", rows=())
    body = "\n".join(found)
    wordings = screen.wordings
    missing = [_in_order(wording, body) for wording in wordings]
    if None not in missing:
        others = "".join(f"; nor is {phrase!r}, of another wording" for phrase in missing[1:])
        return Match(screen, present=False, full=False,
                     why=f"{missing[0]!r} is not below the last full-width rule, after the "
                         f"phrases before it{others}", rows=found)
    if screen.card:
        card_why, _, mark, option = _card_shape(screen, found, wordings[missing.index(None)])
        marks = [] if mark is None else [mark]
    else:
        card_why = ""
        marks = [i for i, row in enumerate(found) if marked(row, screen.marker)]
        options = ([i for i, row in enumerate(found)
                    if bare(row, screen.marker) == screen.option]
                   if screen.option is not None else [])
        mark = marks[0] if len(marks) == 1 else None
        option = options[-1] if options else (0 if screen.option is None else None)
    dir_why = "" if screen.named_dir is None else \
        _dir_why(screen, dir_names(screen.named_dir, found, width))
    why = ""
    if dir_why:
        why = dir_why
    elif in_mode:
        why = "the pane is in copy mode"
    elif card_why:
        why = card_why
    elif option is None and screen.option is not None:
        why = f"no row is the option {screen.option!r}"
    elif len(marks) != 1 and screen.answerable:
        why = f"{len(marks)} rows are marked with {screen.marker!r}, not one"
    elif screen.items is not None:
        why = _items_why(screen, found)
    return Match(screen, present=True, full=not why, why=why, rows=found,
                 marked=mark, option=option,
                 names_own=not dir_why if screen.own_dirs else None)


def find(screens: Sequence[Screen], text: str, width: int, *,
         in_mode: bool = False) -> Match | None:
    """The match of the first of `screens` present in the capture, or None."""
    for screen in screens:
        held = match(screen, text, width, in_mode=in_mode)
        if held.present:
            return held
    return None


__all__ = ["AGY_CARD", "AGY_FILE_ACCESS", "AGY_QUOTA", "AGY_TRUST_DIR", "MARKER", "RULE", "TOP_RULE", "ENDED", "GONE", "Items", "NamedDir", "Screen", "CLAUDE_EXIT_DIALOG",
           "CLAUDE_ADD_DIR", "CLAUDE_TRUST_DIR", "CLAUDE_DEV_CHANNELS", "CLAUDE_BYPASS_WARNING",
           "CLAUDE_THEME_PICKER", "CLAUDE_WELCOME", "CLAUDE_CHROME_DIALOG", "SCREENS",
           "plain", "rows",
           "is_rule", "region", "foot_block", "bare", "marked", "Match", "dir_names", "match", "find"]
