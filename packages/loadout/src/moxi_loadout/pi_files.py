"""Loadout's Pi extension files: the folder Pi loads it from, its data file, and the
descriptors that file holds for each hook.

The extension stands in `<agent>/extensions/moxi-loadout/`, with `index.ts` and one
data file beside it. The data file names, for each hook, the runner and the table and
the Pi events and tools the hook is started for, and which permission items the
runner's rules judge. Pi reads extensions at start and at `/reload`.
"""

from __future__ import annotations

from pathlib import Path

from moxi_loadout import harness as hz
from moxi_loadout import pi_calls

#: The extension's folder under Pi's agent folder, and its two files.
EXTENSION_PARTS = ("extensions", "moxi-loadout")
INDEX_NAME = "index.ts"
DATA_NAME = "moxi-loadout.json"
#: The Pi event each Claude event's hooks are started from. SessionStart's hooks also
#: start when a session compacts, under the value `compact`.
PI_EVENTS = {
    "PostCompact": ("session_compact",),
    "PostToolUse": ("tool_result",),
    "PostToolUseFailure": ("tool_result",),
    "PreCompact": ("session_before_compact",),
    "PreToolUse": ("tool_call",),
    "SessionEnd": ("session_shutdown",),
    "SessionStart": ("session_start", "session_compact"),
    "Stop": ("agent_before_settle",),
    "UserPromptSubmit": ("input",),
}


def extension_dir(env=None) -> Path:
    """Loadout's folder in Pi's extensions folder."""
    return hz.pi_home(env).joinpath(*EXTENSION_PARTS)


def index_file(env=None) -> Path:
    return extension_dir(env) / INDEX_NAME


def data_file(env=None) -> Path:
    return extension_dir(env) / DATA_NAME


def source_text() -> str:
    """The extension as shipped in this package."""
    return (Path(__file__).parent / "pi-extension" / INDEX_NAME).read_text(encoding="utf-8")


def descriptors(name: str, hook: dict, runner: str, table: str) -> list[dict]:
    """The data file's lines for one hook: one per Pi event it starts from."""
    from moxi_loadout import hook_calls, matchers, patterns

    event = hook["event"]
    timeout_s = hook["timeout"]
    tools: list[str] = []
    if event in ("PostToolUse", "PostToolUseFailure", "PreToolUse"):
        matcher = hook.get("matcher") or ""
        if matcher not in ("", "*") and not matchers.means_mcp(matcher):
            try:
                means = matchers.meaning(matcher)
            except (patterns.Unreadable, patterns.Unsure):
                means = None
            names = hook_calls.matcher_names(matcher)
            known = {word for call in pi_calls.CALLS.values() for word in call.names}
            known |= set(pi_calls.CALLS)
            # Prefilter only where the named tools are proven complete: a pattern
            # or a name the table doesn't know is left for the runner to judge.
            if means is not None and names is not None and all(
                    word in known for word in names):
                tools = [own for own, call in pi_calls.CALLS.items()
                         if call.matching(own, means, windows=True)]
    return [{"event": event, "name": name, "pi_event": pi_event, "runner": runner,
             "table": table, "timeout_s": timeout_s, "tools": tools}
            for pi_event in PI_EVENTS[event]]


def index_hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _index_bytes_hash(raw: bytes) -> str:
    import hashlib

    return hashlib.sha256(raw).hexdigest()


def sync(data: dict, expected_old: set[str], *, force: bool = False,
         standing: bool | None = None, keep: int = 3) -> bool:
    """Write the extension beside its data file while a Pi hook or rule stands, and
    take both files (and the folder, when it is then empty) out with the last one. An
    index a person edited is left, unless `force`, and False is returned then. A
    forced write keeps the displaced bytes in the backups store, as every other
    file loadout places."""
    import json

    from moxi.files import atomic_write

    idx, data_path = index_file(), data_file()
    if standing is None:
        return True
    source = source_text()
    if not standing:
        if idx.is_file() and (force or _index_bytes_hash(idx.read_bytes())
                              in expected_old | {index_hash(source)}):
            idx.unlink()
        try:
            held = json.loads(data_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            held = None
        if isinstance(held, dict) and not any(held.get(key) for key in ("hooks", "rules")):
            data_path.unlink(missing_ok=True)
        try:
            extension_dir().rmdir()
        except OSError:
            pass
        return True
    try:
        raw = idx.read_bytes() if idx.is_file() else None
    except OSError:
        raw = None
    current = None
    if raw is not None:
        try:
            current = raw.decode("utf-8")
        except UnicodeDecodeError:
            current = None
    if raw is not None and (current is None or _index_bytes_hash(raw)
                            not in expected_old | {index_hash(source)}):
        if not force:
            return False
        if _index_bytes_hash(raw) not in expected_old | {index_hash(source)}:
            from moxi_loadout import harness as hz

            hz.backup(idx, "pi", raw, keep)
    if current != source:
        extension_dir().mkdir(parents=True, exist_ok=True)
        atomic_write(idx, source, mode=0o644)
    return True


__all__ = ["DATA_NAME", "EXTENSION_PARTS", "INDEX_NAME", "PI_EVENTS", "data_file",
           "descriptors", "extension_dir", "index_file", "index_hash", "source_text",
           "sync"]
