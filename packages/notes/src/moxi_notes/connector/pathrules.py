"""The path rules notes' tools in the Claude apps keep before they read a file: the host's
file kit (`filekit`, interface 5) over the notes root, which `list_notes`, `read_note`,
`search_notes` and the handoff files all judge with.

The root is notes' own setting, `moxi_notes.api.root()`, read and resolved once per call
(`notes_root`). A path the chat gives is judged by the kit's rules, in its order, and the
first rule it fails names the refusal:

1. **Relative.** Empty (where a file is asked for), absolute, starting with `~`, holding a
   NUL or a backslash, or with a `..` part: `bad-path`; on Windows also a spelling
   Windows reads as another file or a stream. Empty parts are dropped, so `a//b/` is
   `a/b`.
2. **Blocked parts.** A part that starts with `.` (where tools keep their config and
   credentials), a path `moxi_secrets.is_secret_path` names, or a path the chat redaction
   would change: `blocked`. A path goes back to the chat as it is, so one the redaction
   would change is never offered or read.
3. **Links followed, then judged.** The path is resolved strictly, with every link
   followed (`not-found` when it can't be). It must lie under the root, decided by
   identity (`outside-root`), and rule 2 runs again on its part below the root, so both
   spellings are judged.
4. **Plain files.** A regular file (`not-a-file` for a folder, FIFO, socket or device),
   with one hard link: a second link could be a secret file from elsewhere linked in,
   which no path check sees (`blocked`).
5. **Size and kind.** At most the tool's cap (`too-large`). A NUL in the first 8 KiB, or
   first bytes of `%PDF-` (a PDF), mean `not-text`: only text is read, since
   secrets can't read anything else.
6. **The file read is the file judged.** `fstat` on the open file must show the device
   and inode judged, still a regular file with one link (`changed` otherwise).

A folder (`list_notes`) is judged by rules 1 to 3, and its entries by rules 2 to 4
(`entry`), so a list never offers a path the read would refuse. The search's walk
(`walk`) never follows a link or a junction, never enters a dot name, `node_modules` or
`__pycache__`, and keeps rules 2 (dot parts and secret paths), 4, 5 and 6 for every file
it opens; the redaction rule of 2 is checked on a hit before it is shown.

A judged path that fails raises `Refused` with its code; `text_of` gives its text, written
to be read aloud. A chat redaction that can't run raises `RedactionOff`.
"""

from __future__ import annotations

import os

from .host import API

KIT = API.filekit

Refused = KIT.Refused
RedactionOff = KIT.RedactionOff
Entry = KIT.Entry
Judged = KIT.Judged
Walked = KIT.Walked
SNIFF_BYTES = KIT.SNIFF_BYTES
PDF_MAGIC = KIT.PDF_MAGIC
UNSCANNED = KIT.UNSCANNED
decode = KIT.decode
not_text = KIT.not_text
parts_of = KIT.parts_of

#: Folder names the search's walk never enters, besides every dot name.
WALK_SKIPS = frozenset({"node_modules", "__pycache__"})

#: Each refusal's text. None names the path it refuses, which may be what was kept out.
TEXTS = {
    "bad-path": ("That path can't be read. Give a path inside the notes folder, relative "
                 "to it, with no .. part."),
    "blocked": ("That path is kept out of the chat: a dot folder, a file that holds "
                "secrets, a name that looks like a secret, or a file with a second link."),
    "outside-root": "That path leads outside the notes folder, so it isn't read.",
    "not-found": "There is nothing at that path in the notes folder.",
    "not-a-file": "That path isn't a plain file, so it isn't read.",
    "not-a-folder": "That path isn't a folder.",
    "not-text": "That file isn't text, so it isn't read. Only text files are.",
    "too-large": "That file is over {cap_mib} MiB, so it isn't read.",
    "changed": "The file changed while it was being read. Ask again.",
    "no-root": ("The notes folder isn't there, so nothing was read. moxi doctor "
                "connector says why."),
}


def text_of(exc: Refused) -> str:
    """The text of the refusal `exc`: its own, or its code's."""
    if exc.text is not None:
        return exc.text
    return TEXTS[exc.code].format(cap_mib=(exc.cap_bytes or 0) >> 20)


def chat_redact(text: str) -> str:
    """`moxi_secrets.chat_redact(text)`, the one redaction notes' tools use. Raises
    `RedactionOff` when secrets won't load or a chat set can't run."""
    try:
        import moxi_secrets

        return moxi_secrets.chat_redact(text)
    except Exception as exc:  # noqa: BLE001 - any failure of secrets keeps the read closed
        raise RedactionOff(f"{type(exc).__name__}: {exc}") from exc


def _is_secret_path(rel: str) -> bool:
    import moxi_secrets

    return moxi_secrets.is_secret_path(rel)


#: secrets' two calls, as the kit takes them; each looks secrets up at the call.
SECRETS = KIT.Secrets(chat_redact=chat_redact, is_secret_path=_is_secret_path)


# -- the root ------------------------------------------------------------------------------

def notes_root() -> str:
    """notes' root, every link resolved, read from notes' config now. `Refused`
    (`no-root`) when the config can't be read or the root isn't a folder."""
    from .. import api

    try:
        root_dir = os.path.realpath(api.root())
    except Exception:  # noqa: BLE001 - a config that can't be read: the status row says why
        raise Refused("no-root") from None
    if not os.path.isdir(root_dir):
        raise Refused("no-root")
    return root_dir


def root_problem() -> str | None:
    """Why the notes root can't be read, or None when it can: the status row's text."""
    from .. import api

    try:
        given = api.root()
    except Exception as exc:  # noqa: BLE001 - shown, never raised
        return f"notes' config can't be read: {exc}"
    if not os.path.exists(given):
        return f"{given} is missing"
    if not os.path.isdir(given):
        return f"{given} isn't a folder"
    return None


def rules(root_dir: str):
    """The kit's rules for one call over the notes root `root_dir`: no other root, and no
    blocked names beyond dot parts, secret paths and the redaction."""
    return KIT.Rules(SECRETS, KIT.open_root(root_dir))


# -- the rules, by the root --------------------------------------------------------------

def redaction_changes(rel: str) -> bool:
    """Whether the chat redaction would change the path `rel`. Raises `RedactionOff`."""
    return chat_redact(rel) != rel


def blocked(parts: tuple[str, ...]) -> bool:
    """Rule 2: whether `parts` hold a dot part, name a secret path, or are a path the chat
    redaction would change. Raises `RedactionOff`."""
    if not parts:
        return False
    if any(p.startswith(".") for p in parts):
        return True
    rel = "/".join(parts)
    return SECRETS.is_secret(rel) or SECRETS.redact(rel) != rel


def judge_file(root_dir: str, path: str, *, cap_bytes: int) -> Judged:
    """Rules 1 to 5 (but the bytes) for the file `path` under `root_dir`."""
    return rules(root_dir).judge_file(path, cap_bytes=cap_bytes)


def judge_dir(root_dir: str, path: str) -> tuple[str, str]:
    """Rules 1 to 3 for the folder `path` (empty for the root): `(rel, resolved)`."""
    return rules(root_dir).judge_dir(path)


def read_judged(resolved: str, st: os.stat_result, *, cap_bytes: int) -> bytes:
    """Rules 6 and 5 for a file judged as `st`: its bytes, checked against `st`."""
    return KIT.read_judged(resolved, st, cap_bytes=cap_bytes)


def walk(root_dir: str, *, cap_bytes: int, until: float | None = None, clock=None):
    """The kit's walk of the notes under `root_dir` (`filekit.Walk`): every file the
    search may open, never into a dot name or `WALK_SKIPS`, stopping once `clock()`
    passes `until`."""
    kw = {} if clock is None else {"clock": clock}
    return KIT.Walk(rules(root_dir), cap_bytes=cap_bytes, until=until, skips=WALK_SKIPS,
                    **kw)


__all__ = ["Entry", "Judged", "PDF_MAGIC", "RedactionOff", "Refused", "SECRETS",
           "SNIFF_BYTES", "TEXTS", "UNSCANNED", "WALK_SKIPS", "Walked", "blocked",
           "chat_redact", "decode", "judge_dir", "judge_file", "not_text", "notes_root",
           "parts_of", "read_judged", "redaction_changes", "root_problem", "rules",
           "text_of", "walk"]
