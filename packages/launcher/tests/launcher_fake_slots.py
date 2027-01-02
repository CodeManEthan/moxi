"""A stand-in for slots' API, as the launcher calls it: `supported`, `list_slots`, `show`,
`create` (which makes slots), `start` (which claims a slot and starts the command there),
`respawn` (which starts it in the slot's ended run pane), `hold`, `release` and `settle`,
and the screen calls `read_screen` and `answer_screen`, with slots' errors and result
shapes, field for field (`test_slot` holds them against slots' own when slots is
installed).

The launcher reaches it through its test seam, `MOXI_LAUNCHER_SLOTS=launcher_fake_slots`.
What it does is scripted by `script.json` in the directory `LAUNCHER_FAKE_SLOTS` names, read
at each call, and every call it gets is appended to `calls.jsonl` there.

The script's keys, each with its default:

- `supported`: `{"ok": true, "why": ""}`.
- `slots`: what `show` reads, by slot (`{"3": {"state": "occupied", "launchable": false,
  "hold": null, "label": ..., "last": {"at": ..., "label": ..., "meta": {...}, "run": ...,
  "server": ..., "status_trusted": true, "ended": {"at": ..., "status": ..., "signal": ...}
  or null}}}`), any
  other `Slot` field given by name. A listed slot has a registry row (`created` is a time)
  unless it gives `"created": null`, a session of a slot's name with no row, which slots
  reads not launchable. A slot not listed reads None. A `start` or a `respawn` writes
  the slot it placed here and saves the script, so another process reads it taken:
  `{"state": "occupied", "launchable": false, "label": ..., "meta": {...}}`, `meta` the
  caller's, read back as the slot's `last`. The process that placed it also reads the
  pane's id and pid, and `dead_status` as the pane's exit status.
- `list`: `ok` (`list_slots` gives every slot of `slots` in number order, those with
  `"created": null` under `unregistered`) or `error` (it gives `ok` false and why, as
  slots does when it can't read them; it never raises).
- `show`: `ok`, `try-again` (raises `TryAgain`), `error` (raises `TmuxError`), `registry`
  (raises `RegistryError`) or `usage` (raises `UsageError`).
- `start`: `ok`, `refused` (raises `Refused` from `refused`: `reason`, `words`, and
  `holder`, a mapping as slots gives it: `holder` and `until` for `held`, the last launch's
  `label` and `meta` for `occupied`), `try-again`, `error` or `registry`. As slots does,
  `start` raises `UsageError` for a relative `cwd` and for `create=True` with a slot
  named.
- `create`: `ok` (each number made: its slot reads `free` from then on, keeping its hold,
  last launch and crashed reading, and launchable unless held),
  `refused` (raises `Refused` from `refused`: `in-use`, `name-taken`, `no-free-slot`),
  `try-again`, `error` or `registry`. It returns the numbers made.
- `respawn`: as `start`, for `respawn`, which names its slot and reuses its run pane;
  `refused` raises `Refused` from `refused` (`live-pane`, `missing`, `held`).
- `hold`: `ok`, `try-again`, `error` or `registry`. When `ok` it refuses as slots does,
  from the script's slots: `no-slot` for a slot not listed, `held` for another holder's
  live hold (open-ended, or `until` not passed), `changed` when `expect` is not the slot's
  last launch's `request_id`; otherwise it writes `{"holder": ..., "until": ...}` (`until`
  null for a hold with no `seconds`) on the slot and saves the script. `release` ends the
  holder's live hold the same way, leaves a free or ended slot launchable again, and says
  whether it had one; `settle` refuses `no-slot` and `occupied`, and writes the slot's
  `last.ended` with `settled` and `crashed` false (`settle: "try-again"` raises
  `TryAgain`).
- `placed`: the slot a start that names none takes (1).
- `made_new`: what `start`'s `Placed.made_new` says (false): true as when slots made a new
  slot number for the launch.
- `start_wait_s`: the seconds `start` waits before it places anything (0), so a launch's
  row stays `spawning` that long.
- `exec`: `started`, `failed` or `unconfirmed`, with `exec_line` and `dead_status`
  (null while the pane lives).
- `run`: true to really run the command, detached, with the env and cwd it was given; its
  pid is the pane's. Otherwise the pane's pid is `pane_pid` (4343).
- `pane_ends`: true to read a slot placed in this process `ended` and launchable once the
  process behind its pane has ended, as slots reads a dead pane (false).
- `frames`: what each `read_screen` sees in turn, the last repeated: `{"screen": NAME or
  null, "full": true, "dead": false, "rows": [...]}`, NAME a screen constant's name; the
  read gives the caller's own `Screen` of that name, as slots does. `dirs` is what a screen
  that names a directory names, `"own"` standing for the one the caller bound it to: as in
  slots, only that one alone reads `names_own` and `full`. `dead` is the pane's `pane_dead`, `rows`
  the rows the read gives. Default: no screen.
- `capture`: what `capture` reads: `{"text": ... or null, "dead": false, "why": ...}`.
  By default it has no text and says the slot has no run pane.
- `answers`: what each `answer_screen` gives in turn, the last repeated: `{"outcome": ...,
  "why": ..., "capture": ..., "keys": [...], "dead": ...}`, `outcome` one of slots' words
  (`gone`, `ended`, `not-ended`, `mismatch`, `ended-without-screen`, `no-pane`); `why` is
  words for a person, led by the word `not-settled` for a `mismatch` whose settle bound ran
  out; `dead` is the last read's `Seen.dead`. Default: `gone`.

The turns through `frames` and `answers` are counted in this process; `reset()` starts
them again.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import proc

DIR = "LAUNCHER_FAKE_SLOTS"

REASONS = ("occupied", "held", "missing", "in-use", "no-slot", "no-free-slot", "live-pane",
           "name-taken", "job-running", "unsupported", "changed", "batch-argv")


class SlotsError(Exception):
    pass


class Refused(SlotsError):
    def __init__(self, reason, words, holder=None):
        if reason not in REASONS:
            raise ValueError(f"not a refusal's reason: {reason!r}")
        super().__init__(words)
        self.reason, self.words, self.holder = reason, words, holder


class TryAgain(SlotsError):
    pass


class TmuxError(SlotsError):
    pass


class RegistryError(SlotsError):
    pass


class UsageError(SlotsError, ValueError):
    pass


@dataclass(frozen=True)
class Support:
    ok: bool
    why: str = ""


@dataclass(frozen=True)
class Hold:
    holder: str
    until: float | None


@dataclass(frozen=True)
class RunEnd:
    at: float
    status: int | None
    signal: int | None
    settled: str | None = None


@dataclass(frozen=True)
class PaneScope:
    unit: str
    cgroup: str | None
    pid: int
    max_mib: int | None
    swap_mib: int


@dataclass(frozen=True)
class Last:
    at: float
    label: str
    meta: dict | None = None
    run: str | None = None
    server: str | None = None
    status_trusted: bool = True
    ended: RunEnd | None = None
    scope: PaneScope | None = None


def _last(entry: dict) -> Last:
    fields = dict(entry)
    if fields.get("ended"):
        fields["ended"] = RunEnd(**fields["ended"])
    if fields.get("scope"):
        fields["scope"] = PaneScope(**fields["scope"])
    return Last(**fields)


@dataclass(frozen=True)
class Slot:
    number: int
    name: str | None
    state: str
    hold: Hold | None
    launchable: bool
    idle: bool
    attached: int
    label: str | None
    pane_id: str | None
    window_id: str | None
    pane_pid: int | None
    current_command: str | None
    dead_status: int | None
    last: Last | None
    created: float | None
    crashed: bool = False
    home_runs_shell: bool = False


#: When a fake slot's registry row was made.
CREATED = 1880000000.0


def make_slot(number: int, state: str, *, launchable: bool = False, **fields) -> Slot:
    """A registered `Slot` with every other field not given empty."""
    blank = {"name": None, "hold": None, "idle": False, "attached": 0, "label": None,
             "pane_id": None, "window_id": None, "pane_pid": None, "current_command": None,
             "dead_status": None, "last": None, "created": CREATED}
    return Slot(number=number, state=state, launchable=launchable, **{**blank, **fields})


@dataclass(frozen=True)
class Listing:
    ok: bool
    why: str = ""
    slots: tuple[Slot, ...] = ()
    unregistered: tuple[Slot, ...] = ()
    drift: tuple = ()


@dataclass(frozen=True)
class Placed:
    slot: int
    pane_id: str
    window_id: str
    exec: str
    exec_line: str
    dead_status: int | None = None
    made_new: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class Items:
    after: str
    kinds: tuple[str, ...]
    sep: str = " · "


@dataclass(frozen=True)
class NamedDir:
    after: str
    before: str


@dataclass(frozen=True)
class Screen:
    name: str
    phrases: tuple[str, ...]
    option: str | None
    move: bool
    then: str
    marker: str = "❯"
    items: Items | None = None
    ruled: bool = True
    answerable: bool = True
    card: bool = False
    foot: bool = False
    other_phrases: tuple[tuple[str, ...], ...] = ()
    named_dir: NamedDir | None = None
    own_dirs: tuple[str, ...] = ()

    def for_dir(self, *own_dirs: str) -> Screen:
        return replace(self, own_dirs=own_dirs)


@dataclass(frozen=True)
class Seen:
    screen: object | None
    full: bool
    why: str
    rows: tuple[str, ...] = ()
    dead: bool = False
    pane_id: str | None = None
    names_own: bool | None = None


@dataclass(frozen=True)
class Capture:
    slot: int
    pane_id: str | None
    text: str | None = None
    dead: bool = False
    why: str = ""


@dataclass(frozen=True)
class Answer:
    outcome: str
    screen: object
    why: str = ""
    seen: Seen | None = None
    capture: str | None = None
    keys: tuple[str, ...] = ()


CLAUDE_EXIT_DIALOG = Screen(
    name="CLAUDE_EXIT_DIALOG",
    phrases=("Background work is running", "will stop when you exit"),
    option="Exit and stop tasks", move=False, then="ended",
    items=Items(after="will stop when you exit",
                kinds=("shell", "monitor", "scheduled task")))
CLAUDE_TRUST_DIR = Screen(
    name="CLAUDE_TRUST_DIR",
    phrases=("Accessing workspace:", "Enter to confirm"),
    option="Yes, I trust this folder", move=True, then="gone",
    other_phrases=(("Trust this folder?", "enter to confirm"),))
CLAUDE_ADD_DIR = Screen(
    name="CLAUDE_ADD_DIR",
    phrases=("Adding a new directory:", "This session hasn't worked", "enter to confirm"),
    option="Yes, add it", move=True, then="gone",
    named_dir=NamedDir(after="Adding a new directory:", before="This session hasn't worked"))
CLAUDE_DEV_CHANNELS = Screen(
    name="CLAUDE_DEV_CHANNELS",
    phrases=("Loading development channels", "Enter to confirm"),
    option="I am using this for local development", move=True, then="gone")
CLAUDE_BYPASS_WARNING = Screen(
    name="CLAUDE_BYPASS_WARNING",
    phrases=("WARNING: Claude Code running in Bypass Permissions mode",
             "By proceeding, you accept"),
    option="Yes, I accept", move=True, then="gone")
CLAUDE_THEME_PICKER = Screen(
    name="CLAUDE_THEME_PICKER",
    phrases=("Let's get started.",
             "Choose the text style that looks best with your terminal"),
    option="Dark mode", move=True, then="gone", ruled=False, answerable=False)
CLAUDE_WELCOME = Screen(
    name="CLAUDE_WELCOME",
    phrases=("Welcome to Claude Code", "Security notes:", "Press Enter to continue"),
    option="Press Enter to continue…", move=False, then="gone", ruled=False,
    answerable=False)
CLAUDE_CHROME_DIALOG = Screen(
    name="CLAUDE_CHROME_DIALOG",
    phrases=("Claude in Chrome extension detected", "Enter to confirm"),
    option="No, keep browser tools off", move=True, then="gone", answerable=False)
AGY_FILE_ACCESS = Screen(
    name="AGY_FILE_ACCESS",
    phrases=("Allow access to this file?", "No, deny access"),
    option="Yes, allow access", move=True, then="gone", marker=">", ruled=True,
    answerable=False)
AGY_QUOTA = Screen(
    name="AGY_QUOTA",
    phrases=("⚠", "Resets", "Error ID:"),
    option=None, move=False, then="gone", marker=">", ruled=False,
    answerable=False, foot=True)
AGY_CARD = Screen(
    name="AGY_CARD",
    phrases=("↑/↓ Navigate", "esc to cancel"),
    other_phrases=(("↑/↓ navigate", "esc to cancel"),),
    option="(any)", move=True, then="gone", marker=">", ruled=True,
    answerable=False, card=True)
AGY_TRUST_DIR = Screen(
    name="AGY_TRUST_DIR",
    phrases=("Accessing workspace:", "Do you trust the contents of this project?",
             "Antigravity CLI requires permission to read, edit, and execute files here."),
    option="Yes, I trust this folder", move=True, then="gone", marker=">", ruled=False,
    answerable=False)
SCREENS = {"AGY_CARD": AGY_CARD,
           "AGY_FILE_ACCESS": AGY_FILE_ACCESS,
           "AGY_QUOTA": AGY_QUOTA,
           "AGY_TRUST_DIR": AGY_TRUST_DIR,
           "CLAUDE_TRUST_DIR": CLAUDE_TRUST_DIR,
           "CLAUDE_ADD_DIR": CLAUDE_ADD_DIR,
           "CLAUDE_DEV_CHANNELS": CLAUDE_DEV_CHANNELS,
           "CLAUDE_BYPASS_WARNING": CLAUDE_BYPASS_WARNING,
           "CLAUDE_THEME_PICKER": CLAUDE_THEME_PICKER,
           "CLAUDE_WELCOME": CLAUDE_WELCOME,
           "CLAUDE_CHROME_DIALOG": CLAUDE_CHROME_DIALOG,
           "CLAUDE_EXIT_DIALOG": CLAUDE_EXIT_DIALOG}


def screen_name(screen: Screen) -> str:
    """The constant `screen` is declared under, checked to be that constant, bound to a
    directory or not."""
    assert SCREENS[screen.name] == replace(screen, own_dirs=()), screen
    return screen.name


@dataclass
class _Turns:
    reads: int = 0
    answers: int = 0
    placed: dict = field(default_factory=dict)


_turns = _Turns()


def reset() -> None:
    global _turns
    _turns = _Turns()


def _dir() -> Path:
    return Path(os.environ[DIR])


def script() -> dict:
    path = _dir() / "script.json"
    return json.loads(path.read_text()) if path.exists() else {}


def record(call: str, **detail) -> None:
    with open(_dir() / "calls.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"call": call, **detail}, default=str) + "\n")


def calls(slots_dir: Path, name: str | None = None) -> list[dict]:
    path = Path(slots_dir) / "calls.jsonl"
    if not path.exists():
        return []
    found = [json.loads(line) for line in path.read_text().splitlines() if line]
    return [c for c in found if name is None or c["call"] == name]


def supported() -> Support:
    record("supported")
    plan = script().get("supported", {"ok": True, "why": ""})
    return Support(plan["ok"], plan.get("why", ""))


def _listed(key, entry: dict, plan: dict) -> Slot:
    """The slot the script lists under `key`. One a start wrote reads its `meta` back as
    its `last`, and, in the process that placed it, the pane it was given."""
    fields = dict(entry)
    fields["hold"] = Hold(**entry["hold"]) if entry.get("hold") else None
    fields["last"] = _last(entry["last"]) if entry.get("last") else None
    number = int(key) if str(key).isdigit() else fields.pop("number", 1)
    if "meta" in fields:
        fields["last"] = Last(1.0, fields.get("label"), fields.pop("meta"))
        placed = _turns.placed.get(str(key))
        if placed is not None:
            fields.update(pane_id="%7", window_id="@3", pane_pid=placed["pid"],
                          dead_status=plan.get("dead_status"))
            if plan.get("pane_ends") and (placed["ident"] is None
                                          or not proc.alive(placed["ident"])):
                fields.update(state="ended", launchable=True)
    return make_slot(number, fields.pop("state"), launchable=fields.pop("launchable"), **fields)


def list_slots() -> Listing:
    record("list_slots")
    plan = script()
    if plan.get("list", "ok") == "error":
        return Listing(ok=False, why="tmux list-panes failed")
    found = sorted((_listed(key, entry, plan) for key, entry in plan.get("slots", {}).items()
                    if str(key).isdigit()), key=lambda slot: slot.number)
    return Listing(ok=True, slots=tuple(s for s in found if s.created is not None),
                   unregistered=tuple(s for s in found if s.created is None))


def show(slot):
    record("show", slot=slot)
    plan = script()
    how = plan.get("show", "ok")
    _raise(how, "list-panes")
    entry = plan.get("slots", {}).get(str(slot))
    return None if entry is None else _listed(slot, entry, plan)


def _save(plan: dict) -> None:
    """Write the script whole, so a reader in another process never sees half of it."""
    path = _dir() / "script.json"
    part = path.with_name(f".script.{os.getpid()}.tmp")
    part.write_text(json.dumps(plan))
    os.replace(part, path)


def _place(plan: dict, number, label, meta, pid: int) -> None:
    """Record that `number` was placed: in the script, for every process, and here with
    the pane's pid."""
    plan.setdefault("slots", {})[str(number)] = {
        "state": "occupied", "launchable": False, "label": label, "meta": meta}
    _save(plan)
    _turns.placed[str(number)] = {"pid": pid, "ident": proc.identity(pid)}


def _raise(how: str, tmux_call: str) -> None:
    if how == "try-again":
        raise TryAgain("the slots server is not answering yet")
    if how == "error":
        raise TmuxError(f"tmux {tmux_call} failed")
    if how == "registry":
        raise RegistryError("the slots registry can't be read: not JSON")
    if how == "usage":
        raise UsageError("a slot name is 1-32 lower-case letters, digits and '-'")


def create(numbers=None, *, count=1, name=None) -> list[int]:
    record("create", numbers=None if numbers is None else list(numbers), count=count,
           name=name)
    plan = script()
    how = plan.get("create", "ok")
    if how == "refused":
        given = plan.get("refused", {})
        raise Refused(given.get("reason", "in-use"), given.get("words", "slot exists"),
                      given.get("holder"))
    if how == "try-again":
        raise TryAgain("the slots lock was not had in 10 s")
    _raise(how, "new-session")
    made = list(numbers) if numbers else [plan.get("placed", 1) + i for i in range(count)]
    listed = plan.setdefault("slots", {})
    for number in made:
        # As slots' create: a missing slot made again keeps its row's hold and last, so
        # one that read crashed still does.
        kept = {k: v for k, v in listed.get(str(number), {}).items()
                if k in ("hold", "last", "crashed")}
        listed[str(number)] = {"state": "free", "launchable": not _live(kept.get("hold")),
                               **kept}
    _save(plan)
    return made


def start(slot, argv, *, env, cwd, label, meta=None, hold=None, create=False,
          status_trusted=True) -> Placed:
    record("start", slot=slot, argv=list(argv), env=dict(env), cwd=cwd, label=label,
           meta=meta, hold=hold, create=create, status_trusted=status_trusted)
    if slot is not None and create:
        raise UsageError("create=True makes a slot only for a start that names none")
    if not os.path.isabs(os.fspath(cwd)):
        raise UsageError(f"cwd is an absolute path, not {cwd!r}")
    plan = script()
    how = plan.get("start", "ok")
    if how == "refused":
        given = plan.get("refused", {})
        raise Refused(given.get("reason", "occupied"), given.get("words", "slot taken"),
                      given.get("holder"))
    if how == "try-again":
        raise TryAgain("the slots lock was not had in 10 s")
    _raise(how, "new-window")
    time.sleep(plan.get("start_wait_s", 0))
    number = slot if slot is not None else plan.get("placed", 1)
    pid = plan.get("pane_pid", 4343)
    if plan.get("run"):
        child = subprocess.Popen(list(argv), env=dict(env), cwd=cwd,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        pid = child.pid
    _place(plan, number, label, meta, pid)
    verdict = plan.get("exec", "started")
    return Placed(number, "%7", "@3", verdict,
                  plan.get("exec_line", "exec" if verdict == "started" else "taken"),
                  plan.get("dead_status"), made_new=bool(plan.get("made_new", False)))


def respawn(slot, argv, *, env, cwd, label, meta=None, hold=None,
            status_trusted=True) -> Placed:
    record("respawn", slot=slot, argv=list(argv), env=dict(env), cwd=cwd, label=label,
           meta=meta, hold=hold, status_trusted=status_trusted)
    if slot is None:
        raise UsageError("respawn names the slot whose run pane it reuses")
    if not os.path.isabs(os.fspath(cwd)):
        raise UsageError(f"cwd is an absolute path, not {cwd!r}")
    plan = script()
    how = plan.get("respawn", "ok")
    if how == "refused":
        given = plan.get("refused", {})
        raise Refused(given.get("reason", "live-pane"), given.get("words", "pane live"),
                      given.get("holder"))
    if how == "try-again":
        raise TryAgain("the slots lock was not had in 10 s")
    _raise(how, "respawn-pane")
    pid = plan.get("pane_pid", 4343)
    _place(plan, slot, label, meta, pid)
    verdict = plan.get("exec", "started")
    return Placed(slot, plan.get("respawn_pane_id", "%7"), "@3", verdict,
                  plan.get("exec_line", "exec" if verdict == "started" else "taken"),
                  plan.get("dead_status"))


def _slot_entry(plan: dict, slot) -> dict:
    entry = plan.get("slots", {}).get(str(slot))
    if entry is None or entry.get("created", CREATED) is None:
        raise Refused("no-slot", f"there is no slot {slot}")
    return entry


def _entry_meta(entry: dict) -> dict | None:
    if "meta" in entry:
        return entry["meta"]
    return (entry.get("last") or {}).get("meta")


def _live(hold: dict | None) -> bool:
    """Whether a hold in the script is live, as slots reads one: an open-ended hold, or
    one whose `until` has not passed."""
    return bool(hold) and (hold.get("until") is None or hold["until"] > time.time())


def hold(slot, holder, seconds=None, *, expect=None) -> Hold:
    record("hold", slot=slot, holder=holder, seconds=seconds, expect=expect)
    plan = script()
    how = plan.get("hold", "ok")
    if how == "try-again":
        raise TryAgain("the slots lock was not had in 10 s")
    _raise(how, "list-panes")
    entry = _slot_entry(plan, slot)
    current = entry.get("hold") if _live(entry.get("hold")) else None
    if current and current["holder"] != holder:
        raise Refused("held", f"slot {slot} is held by {current['holder']}",
                      {"holder": current["holder"], "until": current.get("until")})
    if expect is not None:
        meta = _entry_meta(entry)
        found = meta.get("request_id") if isinstance(meta, dict) else None
        if found != expect:
            raise Refused("changed", f"slot {slot}'s last launch is "
                                     f"{found or 'none recorded'}, not {expect}",
                          {"label": entry.get("label"), "meta": meta})
    until = None if seconds is None else time.time() + float(seconds)
    entry["hold"] = {"holder": holder, "until": until}
    entry["launchable"] = False
    _save(plan)
    return Hold(holder, until)


def release(slot, holder) -> bool:
    record("release", slot=slot, holder=holder)
    plan = script()
    entry = plan.get("slots", {}).get(str(slot))
    if not entry or not _live(entry.get("hold")) or entry["hold"]["holder"] != holder:
        return False
    entry["hold"] = None
    # As slots reads it: a free or ended slot with no hold is launchable again.
    entry["launchable"] = entry.get("state") in ("free", "ended")
    _save(plan)
    return True


def settle(slot, why) -> bool:
    record("settle", slot=slot, why=why)
    plan = script()
    if plan.get("settle", "ok") == "try-again":
        raise TryAgain("the slots lock was not had in 10 s")
    entry = _slot_entry(plan, slot)
    if entry.get("state") == "occupied":
        raise Refused("occupied", f"slot {slot} runs a launch; a live run is not settled")
    if not entry.get("last"):
        return False
    entry["last"]["ended"] = {"at": time.time(), "status": None, "signal": None,
                              "settled": why}
    entry["crashed"] = False
    _save(plan)
    return True


def _nth(items: list, n: int):
    return items[min(n, len(items) - 1)]


def read_screen(slot, screens) -> Seen:
    record("read_screen", slot=slot, screens=[screen_name(s) for s in screens])
    frames = script().get("frames") or [{"screen": None}]
    frame = _nth(frames, _turns.reads)
    _turns.reads += 1
    name = frame.get("screen")
    screen = next((s for s in screens if s.name == name), SCREENS[name]) if name else None
    full, why, names_own = frame.get("full", True), frame.get("why", ""), None
    if screen is not None and screen.named_dir is not None:
        named = [screen.own_dirs[0] if shown == "own" else shown for shown in frame["dirs"]]
        mine = len(named) == 1 and named[0] in screen.own_dirs
        names_own = mine if screen.own_dirs else None
        if not mine:
            full = False
            why = "it names " + " and ".join(repr(shown) for shown in named)
    return Seen(screen, full, why, tuple(frame.get("rows", ())),
                bool(frame.get("dead", False)), "%7", names_own)


def capture(slot) -> Capture:
    record("capture", slot=slot)
    found = script().get("capture") or {
        "text": None, "why": f"slot {slot} has no run pane"}
    text = found.get("text")
    return Capture(int(slot), "%7" if text is not None else None, text=text,
                   dead=bool(found.get("dead", False)), why=str(found.get("why", "")))


def answer_screen(slot, screen, wait_s=5) -> Answer:
    record("answer_screen", slot=slot, screen=screen_name(screen), wait=wait_s,
           own_dirs=list(screen.own_dirs))
    if screen.named_dir is not None and not screen.own_dirs:
        raise UsageError(f"the {screen.name} screen names a directory")
    answers = script().get("answers") or [{"outcome": "gone"}]
    answer = _nth(answers, _turns.answers)
    _turns.answers += 1
    seen = Seen(screen, full=False, why=answer.get("why", ""),
                dead=bool(answer.get("dead", False)), pane_id="%7")
    return Answer(answer["outcome"], screen, answer.get("why", ""), seen,
                  answer.get("capture"), tuple(answer.get("keys", ())))
