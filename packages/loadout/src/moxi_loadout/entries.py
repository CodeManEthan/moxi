"""The harness writers: hooks, permission rules, MCP servers and the managed global file.

Rule: an entry is loadout's when its ledger record locates it, and loadout removes only
what it added. Each entry is found, whatever its content, by its identity: the harness's
own key where one exists (an MCP server's name, an OpenCode permission's key path, the
Codex rules file, the Codex and OpenCode global blocks' markers), the entry itself where it
is a string (a Claude or Grok permission string, an OpenCode `instructions` path, which only an
older install wrote, each of Claude's `@` lines: one for the shared global file, one for
Claude's part while it is in use), else a
sidecar, the record of exactly what was written (a hook group, found by its event, matcher
and command). A record in the ledger's `entries` is
`{item, harness, file, kind, key, written, prior}` (an MCP server sent through a CLI also
keeps what was `sent`, since `written` is what the CLI wrote, read back).

Every run plans every entry the manifest lists, whatever the scope; a scope applies fewer.
A refused harness file, a missing CLI or a global text that can't be read leaves its
entries as they stand, and only a dropped or disabled item plans a remove. Per entry:

- **Recorded**: found equal to what was written (a global block or Codex's rules file
  in CRLF line endings too): `ok`, or updated in place when the manifest now wants
  something else; removed when the item is dropped or disabled. A block written into a
  file whose every line ends in CRLF is written in CRLF.
  Found different: `modified`, left and reported; `--replace` rewrites it (or removes it
  when the item is gone). Not found: handled as unrecorded.
- **Unrecorded**: absent: added. Equal to what loadout would write: `ok`, recorded as
  `prior`, the user's first, so loadout drops its record later and never removes it.
  Different: `blocked`; `--replace <kind>:<name>@<harness>` takes it over.
- **One real file is one file**, whatever path leads to it. A record whose path leads to a
  file its harness has in use now is that file's, and goes on under the path in use: two
  account folders with links to one `CLAUDE.md` or `settings.json` share its records. An
  entry the person had first in a file of theirs stays theirs when the folder of an account
  loadout wrote the same entry for comes to link to that file. Theirs with another value is
  another entry, and what loadout wrote stays loadout's. What loadout wrote for an
  account no longer in use is taken out of that account's file, unless another account's
  folder reaches the file too: while the item is wanted, its entry and record there stand.
- **Shared**: two items that write one entry each keep a record, and the entry goes with
  its last record, in a file of an account no longer in use too. Two items wanting
  different values under one key: the second is `blocked`, naming the first.

An OpenCode shell rule for the command `curl` is written as `curl *`. An older loadout
wrote `curl*`, which matches `curlish` too: a record of that form is the same entry, reads
`stale`, and the write that adds the new key takes the old one out. One edited since is
`modified`, and the new key isn't written beside it until `--replace`.

OpenCode goes by the last rule that matches, so its rules have an order, in which the
stricter of two rules for one command holds, whoever wrote it. Every write puts it right
(`opencode_rules.put_in_order`), a scoped run's too. `"*"` is the base the other rules are
exceptions to; loadout's goes first. loadout's allows go right after it, its denies last,
and its asks after the user's allows and before each deny of theirs that covers the same
command. A `bash` loadout adds goes before the user's ask or deny whose wildcard matches
`bash` and that a rule in it would lift. The user's entries stay as they are and in their
order, one an item lists too. A rule of loadout's in another place reads `stale`. In a
`bash` of the user's that stands after such a wildcard of theirs, a laxer rule isn't written
and its item reads `blocked`, unless one entry of theirs, there or later, covers all it
matches and so decides over the wildcard already. An allow that would put a `bash` of
loadout's where a wildcard overrules a deny or ask in it, or that would lift a wildcard of
loadout's own, reads `blocked` too (`opencode_rules.held_back`). A rule that a later, laxer
one overrules reads `partly`, its reason naming both; where no row of the run says so, a
note does.
An item's own `bash` table is one entry per pattern, so it goes in the same order beside
other items' rules. Its table for another tool is one entry, kept in the order the item
gives: in another order in the file it reads `stale`. Of two items' rules for one key the stricter leads. Writing a rule
ends every other record of its key that says otherwise, so loadout takes a rule for its own
only while it holds what loadout last wrote there. One the user had first is changed only
by `--replace`, also when its item changes: until then it reads `blocked`.

Grok's rules and servers go in its `config.toml`, the person's own file
(`moxi_loadout.tomldoc`). A record of an entry there also says which sections and lists
loadout made in the file (`made`); only those go when their last entry does. Grok skips a rule
it doesn't know without a word, and one of those in `deny` or `ask` switches off every allow
(`moxi_loadout.grok_config`). An item with such a rule reads `blocked` and none of it is
written; beside one of the person's, loadout's allows read `partly`.

A hook near-match (its event, matcher and command there, the rest edited) is shown with
the group found; `--replace` rewrites it only while the group still holds the recorded
command, else drops the record and adds loadout's group beside it.

Writes: the CLI-backed MCP servers first (`claude mcp add-json --scope user`, `codex mcp
add`), each run for the account whose file it is and read back from the file the CLI
wrote; then each harness file is read once, every kind's entries planned together, and
written once (`moxi_loadout.harness.write`).

Codex skips a hook the person hasn't trusted there, and keeps that trust by the hook's
place in `hooks.json`. The hook's row says so (`_mark_hooks`), from what turns reads in
Codex's files. Taking a hook out moves those below it up, so the run that does it says how
many that aren't loadout's lose their trust (`_moved_line`). loadout writes no trust.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import paths, place
from moxi.exit import ERROR, REFUSED

from moxi_loadout import antigravity_hooks, antigravity_settings, borrowed, globalfile, grok_config
from moxi_loadout import harness as hz
from moxi_loadout import hook_files, hook_reach, muse_calls, muse_servers, opencode_rules, pi_calls, pi_files, takes
from moxi_loadout.manifest import USER, expand, expand_command
from moxi_loadout.opencode_rules import BASH, OPENCODE_RULE
from moxi_loadout.planner import Row, Scope
from moxi_loadout.tomldoc import TomlDoc

#: How long a harness CLI may take, in seconds.
CLI_SECONDS = 30.0
_MISSING = object()
#: The kinds whose entry is one member of a list (or a line of a text file).
MEMBERS = ("permission", "instructions", "global-line")
#: The kinds whose entry is an MCP server that loadout writes into the harness's file itself.
SERVERS = (antigravity_settings.SERVER_KIND, "grok-mcp", muse_servers.KIND, "opencode-mcp",
           "pi-mcp")
#: Each permission list and its decision in the Codex and OpenCode forms.
DECISIONS = {"allow": ("allow", "allow"), "ask": ("prompt", "ask"),
             "deny": ("forbidden", "deny")}
BLOCK_START = globalfile.MARKER
BLOCK_END = globalfile.END
RULES_HEADER = ("# generated by moxi loadout; sha256 {}; edit loadout.toml, then run moxi "
                "loadout install\n")
GLOBAL = ("global", "global")
#: The kinds of `entries` record these writers neither plan nor rewrite: the ignore files
#: of the would-commit check (`moxi_loadout.ignores`) and the opencode row in the core's
#: harness table (`moxi_loadout.harness_row`).
KEPT_ELSEWHERE = ("ignore-file", "harness-row")
#: Why a rule for OpenCode that stands as written still reads `stale`.
OUT_OF_ORDER = ("out of order: OpenCode obeys the last rule that matches, so a laxer one can "
                "undo a stricter one; install puts them in order")


@dataclass
class Entry:
    """One entry loadout wants written. `key` locates it in its file; for a member kind
    its last part is the member itself."""

    item: str
    harness: str
    file: str
    kind: str
    key: list
    value: object
    sent: object = None
    by: tuple = ()   # the items' names behind a whole-file entry (the Codex rules file)
    was: list | None = None   # the key loadout last wrote this entry under
    partly: str = ""   # what of it doesn't hold in its harness however well it stands
    mendable: bool = False   # and whether the person can mend some of that in their source
    note: str = ""
    runner_hook: dict | None = None
    runner_rules: dict | None = None

    def ident(self) -> tuple[str, str]:
        kind, _, name = self.item.partition(":")
        return kind, name

    def location(self) -> tuple:
        return (self.file, self.kind, json.dumps(self.key))


@dataclass
class Action:
    """What a run does with one entry: `op` is `ok`, `add`, `update`, `remove`, `end`
    (drop the record only), `modified`, `blocked` or `stand` (left as it stands).
    `over` marks an `update` or `remove` that goes over an entry that isn't loadout's: one
    edited since loadout wrote it, one loadout didn't write that `--replace` takes over,
    or one the user had first (`prior`); the file is kept under `displaced/` before it is
    written. `cause` is the refusal's (`moxi.harnessfile.Refused`) on a `stand` whose
    `reason` is a refused file's line. `drops` is the key an older loadout wrote the entry
    under, taken out by the same write. `keeps_prior` marks an `update` that leaves the
    entry's own value as it is, so its record's `prior` stays what it was. `partly` says
    which part of an entry that stands doesn't hold in its harness, and `mendable` whether
    the person can mend that."""

    entry: Entry | None
    record: dict | None
    op: str
    reason: str = ""
    prior: bool = False
    replace: object = _MISSING   # the member a --replace rewrites, for a hook
    done: bool = False
    written: object = _MISSING   # an MCP server as its CLI wrote it, read back
    follows: Action | None = None   # another item's action on the same entry
    shared: bool = False   # an `end` whose entry another wanted item keeps
    over: bool = False
    cause: str | None = None
    drops: list | None = None
    keeps_prior: bool = False
    partly: str = ""
    mendable: bool = False

    @property
    def where(self) -> Entry | dict:
        return self.entry if self.entry is not None else self.record


@dataclass
class Run:
    actions: list[Action] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    docs: dict = field(default_factory=dict)
    refused: dict = field(default_factory=dict)   # file -> (line, cause)
    shown: dict = field(default_factory=dict)   # file -> (before, after) bytes
    #: The global file's notes and warns, `(level, line)` with level `note` or `warn`, for
    #: the doctor's global row; each line is also among `notes` or `lines`.
    global_lines: list = field(default_factory=list)
    #: Whether Claude's part line is wanted (`managed`), which the warn about OpenCode
    #: reading Claude's file reads (`moxi_loadout.install`).
    claude_part: bool = False
    #: A line for each file in which loadout's rules for OpenCode stand in the wrong order,
    #: which an install puts right.
    unordered: list[str] = field(default_factory=list)
    #: Each rule for OpenCode that won't hold in full once the run is carried out, as
    #: `(file, line)`, for the runs whose rows don't say it (`shortfall_notes`).
    shortfalls: list[tuple[str, str]] = field(default_factory=list)
    #: The notes on one item for one harness, for the page: `{kind, name, harness,
    #: code}`, `code` `writes-nothing` (loadout writes nothing for that harness, one of the
    #: user's own). Each stands beside a sentence in `notes`.
    item_notes: list = field(default_factory=list)
    #: Pi server names registered through turns, read at most once per plan. None means
    #: turns has not been asked yet; an empty dict means turns is not installed.
    pi_mcp_names: dict[str, str] | None = None
    #: Shared hooks that can run alongside an installed plain copy of the same command.
    overlapping_hooks: set[str] = field(default_factory=set)
    hook_table_failed: bool = False
    #: Whether a `--replace` claim covers a Pi item whose extension file was edited.
    pi_replace: bool = False

    def note_item(self, item: str, harness: str, code: str) -> None:
        kind, _, name = item.partition(":")
        found = {"kind": kind, "name": name, "harness": harness, "code": code}
        if found not in self.item_notes:
            self.item_notes.append(found)


# -- what the manifest wants ---------------------------------------------------------------

def wanted(manifest, loadout_dir, rows: dict, run: Run, records=(),
           absent=frozenset()) -> tuple[list[Entry], set]:
    """Every entry the manifest wants, and the (item, harness) pairs it wants but can't
    build this run, whose records are carried as they stand. `records` are the ledger's
    entries, which the global file's real-path rule reads. A harness in `absent` gets only
    the items that name it."""
    out: list[Entry] = []
    carried: set = set()
    every = [h for h in rows if h not in absent]
    user = manifest.user
    for kind in ("hook", "permissions", "mcp"):
        for name in user.names(kind):
            table = manifest.item(kind, name)
            listed = manifest.harnesses(kind, name)
            for h in (every if listed is None else listed):
                item = f"{kind}:{name}"
                if user.is_disabled(kind, name, h):
                    run.rows.append(Row(USER, kind, name, h, "off", "disabled"))
                    continue
                if h not in rows:
                    carried.add((item, h))
                    run.lines.append(f"{kind} {name}: harness {h} has no row in the "
                                     "harness table; its entries are left as they stand")
                    continue
                if h not in hz.HARNESSES:
                    run.notes.append(f"{kind} {name}: loadout writes nothing for {h}")
                    run.note_item(item, h, "writes-nothing")
                    continue
                how = takes.ROWS[h].kind(kind)
                if how.form is None:
                    run.rows.append(Row(USER, kind, name, h, "off", how.off,
                                        unsupported=True))
                    continue
                if kind == "hook" and (found := hook_reach.reach(h, table, runner=True)).off:
                    run.rows.append(Row(USER, kind, name, h, "off", found.off,
                                        mendable=found.mendable, unsupported=True))
                    continue
                try:
                    built = _build(kind, name, table, h, loadout_dir, run)
                    if not built and ((kind == "hook" and h in (*_ONE_COMMAND, "pi"))
                                      or (kind == "permissions" and h == "pi")):
                        carried.add((item, h))
                    if (not built and kind == "permissions" and h == "muse"
                            and (run.rows[-1].state == "missing" or run.rows[-1].unsupported)):
                        carried.add((item, h))
                    out += built
                except (_Carry, _Reject) as exc:
                    if isinstance(exc, _Carry):
                        carried.add((item, h))
                    run.rows.append(Row(USER, kind, name, h, "blocked", str(exc), None,
                                        REFUSED))
    rules = [e for e in out if e.kind == "rule-line"]
    out = [e for e in out if e.kind != "rule-line"]
    if rules:
        body = "".join(e.value + "\n" for e in rules)
        text = RULES_HEADER.format(hashlib.sha256(body.encode()).hexdigest()) + body
        out.append(Entry("permissions:*", "codex", str(hz.rules_file()), "rules", [], text,
                         by=tuple(sorted({e.ident()[1] for e in rules}))))
    out += _global(manifest, rows, every, run, carried, records)
    return out, carried


class _Carry(Exception):
    pass


class _Reject(Exception):
    """A refused wanted entry whose loadout-written record is no longer wanted."""


def _build(kind, name, table, h, loadout_dir, run) -> list[Entry]:
    """The entries of one item for harness `h`, by the writer its row names."""
    write = WRITERS[takes.ROWS[h].kind(kind).form]
    if kind == "mcp" and write is not _muse_mcp:
        for key, value in table.get("env", {}).items():
            if not isinstance(value, str):
                raise _Carry(f"mcp {name}: quote the value of {key} in env for {h}")
    return write(f"{kind}:{name}", name, table, h, loadout_dir, run)


def _hook(item, name, table, h, loadout_dir, run) -> list[Entry]:
    matcher = table.get("matcher")
    handler = {"type": "command", "command": expand_command(table["command"], loadout_dir)}
    if table.get("timeout") is not None:
        handler["timeout"] = table["timeout"]
    group = ({"matcher": matcher} if matcher else {}) | {"hooks": [handler]}
    found = hook_reach.reach(h, table)
    return [Entry(item, h, str(hz.settings_file(h)), "hook",
                  [table["event"], matcher or "", handler["command"]], group,
                  partly=found.partly, mendable=found.mendable)]


def _grok_hook(item, name, table, h, loadout_dir, run) -> list[Entry]:
    home = hz.home(h)
    if not home.is_dir():
        run.rows.append(Row(USER, "hook", name, h, "missing", "Grok's home is missing",
                            str(home)))
        return []
    data = hook_files.hook_data(table["event"], table.get("matcher") or "",
                                expand_command(table["command"], loadout_dir),
                                table.get("timeout"))
    return [Entry(item, h, str(home / hook_files.GROK_FILE), "hook", [data["event"]], {},
                  runner_hook=data)]


#: The harnesses whose hook entries are one command that starts the runner by itself.
_ONE_COMMAND = ("antigravity", "muse")


def _runner_command(run, h: str, name: str, file: str) -> str | None:
    """The runner's command for hook `name` in `h`, or None with the row that says why not."""
    try:
        return hook_files.runner_command(paths.script(hook_files.SCRIPT), h, name,
                                         windows=sys.platform == "win32")
    except FileNotFoundError:
        run.rows.append(Row(USER, "hook", name, h, "missing", hook_files.RUNNER_MISSING, file, ERROR))
    except ValueError as exc:
        run.rows.append(Row(USER, "hook", name, h, "off", str(exc), file, unsupported=True))
    return None


def _antigravity_hook(item, name, table, h, loadout_dir, run) -> list[Entry]:
    file = str(hz.kind_file(h, "hook"))
    if (command := _runner_command(run, h, name, file)) is None:
        return []
    data = hook_files.hook_data(table["event"], table.get("matcher") or "",
                                expand_command(table["command"], loadout_dir), table.get("timeout"))
    value = antigravity_hooks.entry(data, command, windows=sys.platform == "win32")
    found = hook_reach.reach(h, table)
    return [Entry(item, h, file, "hook", [data["event"], value.get("matcher") or "", command],
                  value, partly=found.partly, runner_hook=data)]


def _muse_hook(item, name, table, h, loadout_dir, run) -> list[Entry]:
    file = str(hz.settings_file(h))
    windows = sys.platform == "win32"
    try:
        command = hook_files.runner_command(paths.script(hook_files.SCRIPT), h, name,
                                            windows=windows)
    except FileNotFoundError:
        run.rows.append(Row(USER, "hook", name, h, "missing", hook_files.RUNNER_MISSING, file, ERROR))
        return []
    except ValueError as exc:
        run.rows.append(Row(USER, "hook", name, h, "off", str(exc), file, unsupported=True))
        return []
    data = hook_files.hook_data(table["event"], table.get("matcher") or "",
                                expand_command(table["command"], loadout_dir), table.get("timeout"))
    group = hook_files.muse_group(data, command, windows=windows)
    found = hook_reach.reach(h, table)
    return [Entry(item, h, file, "hook", [data["event"], group.get("matcher") or "", command],
                  group, partly=found.partly, runner_hook=data)]


def _claude_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    path, native = str(hz.settings_file(h)), table.get(h) or {}
    out = []
    for lst in DECISIONS:
        strings = [f"Bash({' '.join(r['shell'])}:*)" for r in table.get(lst, ())]
        strings += list(native.get(lst, ()))
        out += [Entry(item, h, path, "permission", ["permissions", lst, s], s)
                for s in strings]
    return out


def _codex_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    native = table.get(h) or {}
    unknown = sorted(set(native) - {"rules"})
    if unknown:
        raise _Carry(f"permissions.{name}.codex: unknown key {unknown[0]}; it takes "
                     "rules, a list of lines for the rules file")
    out = []
    for lst, (decision, _) in DECISIONS.items():
        for r in table.get(lst, ()):
            pattern = json.dumps(list(r["shell"]))
            out.append(Entry(item, h, "", "rule-line", [],
                             f'prefix_rule(pattern={pattern}, decision="{decision}")'))
    return out + [Entry(item, h, "", "rule-line", [], str(line))
                  for line in native.get("rules", ())]


def _opencode_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    path = str(hz.settings_file(h))
    out = []
    for lst, (_, decision) in DECISIONS.items():
        for r in table.get(lst, ()):
            # OpenCode reads `curl *` as the command alone or with arguments. `curl*`,
            # which an older loadout wrote, matches `curlish` too.
            words = " ".join(r["shell"])
            out.append(Entry(item, h, path, OPENCODE_RULE, [*BASH, f"{words} *"],
                             decision, was=[*BASH, f"{words}*"]))
    for key, value in (table.get(h) or {}).items():
        if key == BASH[-1]:
            out += [Entry(item, h, path, OPENCODE_RULE, [*BASH, pattern], action)
                    for pattern, action in opencode_rules.patterns(value).items()]
        else:
            out.append(Entry(item, h, path, OPENCODE_RULE, ["permission", key], value))
    return out


def _grok_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    path, native = str(hz.settings_file(h)), table.get(h) or {}
    out = []
    for lst in DECISIONS:
        strings = [f"Bash({' '.join(r['shell'])}:*)" for r in table.get(lst, ())]
        for rule in native.get(lst, ()):
            if not grok_config.knows(rule):
                raise _Carry(f"permissions.{name}.{h}.{lst}: Grok knows no rule {rule!r}, and "
                             "one like it in deny or ask can switch off every allow; take it "
                             "out or write it in Grok's form, such as Bash(git status:*)")
            strings.append(rule)
        out += [Entry(item, h, path, "permission", ["permission", lst, s], s)
                for s in strings]
    return out


def _muse_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    from moxi_loadout import shell_rules

    if shell_rules.reader() is None:
        raise _Carry("Muse's permission rules need Moxi's turns module. Install turns, "
                     "then run moxi loadout install")
    file = str(hz.settings_file(h))
    partly = "Muse's allow rules leave approvals in place" if table.get("allow") else ""
    limits = {action: [rule["shell"] for rule in table[action]]
              for action in ("ask", "deny") if table.get(action)}
    if not limits:
        run.rows.append(Row(USER, "permissions", name, h, "partly" if partly else "off",
                            partly or "This item has no portable shell rules", file))
        return []
    try:
        command = hook_files.runner_command(paths.script(hook_files.SCRIPT), h, muse_calls.RULES_HOOK,
                                          windows=sys.platform == "win32")
    except FileNotFoundError:
        run.rows.append(Row(USER, "permissions", name, h, "missing",
                            hook_files.RUNNER_MISSING, file, ERROR))
        return []
    except ValueError as exc:
        run.rows.append(Row(USER, "permissions", name, h, "off", str(exc), file, unsupported=True))
        return []
    return [Entry(item, h, file, "hook", ["PreToolUse", "", command],
                  hook_files.muse_rule_group(command), partly=partly, runner_rules=limits)]


def _pi_index_hash() -> str:
    return hashlib.sha256(pi_files.source_text().encode("utf-8")).hexdigest()


def _pi_runner(run, kind: str, name: str, h: str, file: str) -> str | None:
    try:
        return str(paths.script(hook_files.SCRIPT))
    except FileNotFoundError:
        run.rows.append(Row(USER, kind, name, h, "missing", hook_files.RUNNER_MISSING,
                            file, ERROR))
        return None


def _pi_hook(item, name, table, h, loadout_dir, run) -> list[Entry]:
    from moxi_loadout import stores

    file = str(pi_files.data_file())
    if (runner := _pi_runner(run, "hook", name, h, file)) is None:
        return []
    data = hook_files.hook_data(table["event"], table.get("matcher") or "",
                                expand_command(table["command"], loadout_dir),
                                table.get("timeout"))
    found = hook_reach.reach(h, table)
    value = {"descriptors": pi_files.descriptors(name, data, runner,
                                                 str(stores.hooks_path())),
             "index": _pi_index_hash()}
    return [Entry(item, h, file, "pi-data", ["hooks", name], value,
                  partly=found.partly, mendable=found.mendable, runner_hook=data)]


def _pi_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    from moxi_loadout import shell_rules, stores

    if shell_rules.reader() is None:
        raise _Carry("Pi's permission rules need Moxi's turns module. Install turns, "
                     "then run moxi loadout install")
    file = str(pi_files.data_file())
    limits = {action: [rule["shell"] for rule in table[action]]
              for action in ("ask", "deny") if table.get(action)}
    allow_why = ("Pi asks nobody by itself, so an allow rule does nothing there: it "
                 "lifts no ask and no deny, and an ask wins over an allow")
    if not limits:
        partly = allow_why if table.get("allow") else ""
        run.rows.append(Row(USER, "permissions", name, h, "partly" if partly else "off",
                            partly or "This item has no portable shell rules", file))
        return []
    if (runner := _pi_runner(run, "permissions", name, h, file)) is None:
        return []
    value = {"index": _pi_index_hash(), "runner": runner, "table": str(stores.hooks_path())}
    partly = "No live run has shown Pi's permission rules through loadout's extension yet"
    if table.get("allow"):
        partly += f". {allow_why}"
    return [Entry(item, h, file, "pi-data", ["rules", name], value, runner_rules=limits,
                  partly=partly)]


def _antigravity_permissions(item, name, table, h, loadout_dir, run) -> list[Entry]:
    path, native = str(hz.kind_file(h, "permissions")), table.get(h) or {}
    windows = sys.platform == "win32"
    out = []
    for lst in DECISIONS:
        strings = [antigravity_settings.rule(r["shell"], windows=windows)
                   for r in table.get(lst, ())]
        for rule in native.get(lst, ()):
            if problem := antigravity_settings.rule_problem(rule):
                raise _Carry(f"permissions.{name}.{h}.{lst}: Antigravity ignores the rule "
                             f"{rule!r} without a word: {problem}")
            strings.append(rule)
        partly = ("on Windows the prefix form, command(regex:...), is known from "
                  "Antigravity's docs alone") if windows and table.get(lst) else ""
        out += [Entry(item, h, path, "permission", [antigravity_settings.RULES_KEY, lst, s], s,
                      partly=partly) for s in strings]
    return out


def _antigravity_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    if pending := antigravity_settings.migration_pending():
        raise _Carry(f"mcp {name}: {pending}")
    command, args, env, url, headers = _server(table, loadout_dir)
    if problem := antigravity_settings.server_problem(command, args, env, url, headers):
        raise _Carry(f"mcp {name}: {problem}")
    value = antigravity_settings.server(command, args, env, url, headers)
    return [Entry(item, h, str(hz.kind_file(h, "mcp")), antigravity_settings.SERVER_KIND,
                  [antigravity_settings.SERVERS_KEY, name], value)]


def _server(table, loadout_dir) -> tuple:
    """An MCP item's command, arguments, environment, URL and headers, as written."""
    args = [expand(a, loadout_dir) for a in table.get("args", ())]
    env = {k: expand(v, loadout_dir) if isinstance(v, str) else json.dumps(v)
           for k, v in (table.get("env") or {}).items()}
    return (table.get("command"), args, env, table.get("url"),
            dict(table.get("headers") or {}))


def _claude_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    command, args, env, url, headers = _server(table, loadout_dir)
    sent = ({"type": "http", "url": url} | ({"headers": headers} if headers else {})
            if url else {"type": "stdio", "command": command, "args": args, "env": env})
    return [Entry(item, h, str(hz.claude_json()), "mcp", ["mcpServers", name], None, sent)]


def _codex_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    command, args, env, url, headers = _server(table, loadout_dir)
    if headers:
        raise _Carry(f"mcp {name}: codex mcp add takes no headers; list it for "
                     "claude and opencode only, or set harnesses")
    sent = {"url": url} if url else {"command": command, "args": args, "env": env}
    return [Entry(item, h, str(hz.codex_home() / "config.toml"), "mcp",
                  ["mcp_servers", name], None, sent)]


def _pi_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    command, args, env, url, headers = _server(table, loadout_dir)
    if run.pi_mcp_names is None:
        run.pi_mcp_names = _pi_mcp_names()
    if (module := run.pi_mcp_names.get(name)) is not None:
        raise _Reject(f"mcp {name}: Pi server {name!r} belongs to module {module!r} "
                      "through turns; choose another name")
    value = ({"url": url} | ({"headers": headers} if headers else {})
             if url else {"command": command, "args": args, "env": env})
    return [Entry(item, h, str(hz.settings_file(h)), "pi-mcp", ["mcpServers", name], value)]


def _grok_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    if problem := grok_config.server_name_problem(name):
        raise _Carry(f"mcp {name}: {problem}")
    command, args, env, url, headers = _server(table, loadout_dir)
    value = ({"url": url} | ({"headers": headers} if headers else {}) if url else
             {"command": command} | ({"args": args} if args else {})
             | ({"env": env} if env else {}))
    return [Entry(item, h, str(hz.settings_file(h)), "grok-mcp", ["mcp_servers", name], value)]


def _muse_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    try:
        value, note = muse_servers.entry(table.get(h, {}), *_server(table, loadout_dir))
    except ValueError as exc:
        raise _Carry(f"mcp {name}: {exc}") from None
    return [Entry(item, h, str(hz.settings_file(h)), muse_servers.KIND,
                  [muse_servers.SERVERS_KEY, name], value, note=note)]


def _opencode_mcp(item, name, table, h, loadout_dir, run) -> list[Entry]:
    command, args, env, url, headers = _server(table, loadout_dir)
    value = ({"type": "remote", "url": url} | ({"headers": headers} if headers else {})
             if url else {"type": "local", "command": [command, *args]}
             | ({"environment": env} if env else {}))
    return [Entry(item, h, str(hz.settings_file(h)), "opencode-mcp", ["mcp", name], value)]


#: The writer of each form of hook, permissions item and MCP server, by the form's name in
#: the table (`moxi_loadout.takes`): the entries of one item for one harness.
WRITERS = {
    "antigravity-hooks": _antigravity_hook,
    "antigravity-rules": _antigravity_permissions,
    "antigravity-servers": _antigravity_mcp,
    "command-groups": _hook,
    "claude-lists": _claude_permissions,
    "codex-rules": _codex_permissions,
    "opencode-patterns": _opencode_permissions,
    "claude-cli": _claude_mcp,
    "codex-cli": _codex_mcp,
    "grok-lists": _grok_permissions,
    "muse-rules": _muse_permissions,
    "grok-servers": _grok_mcp,
    "grok-hooks": _grok_hook,
    "muse-hooks": _muse_hook,
    "muse-servers": _muse_mcp,
    "opencode-servers": _opencode_mcp,
    "pi-hooks": _pi_hook,
    "pi-rules": _pi_permissions,
    "pi-servers": _pi_mcp,
}


def _pi_mcp_names() -> dict[str, str]:
    """Names a Pi launch registers through turns, or none without turns.

    turns is an optional dependency and is loaded only at this use. A broken turns
    installation registers no launch servers, as an absent one does.
    """
    from moxi import modules

    found = modules.load("turns")
    if not found.ok or found.api is None:
        return {}
    reader = getattr(found.api, "mcp_server_names", None)
    if reader is None:
        return {}
    try:
        return dict(reader("pi", cwd=os.getcwd(), env=os.environ))
    except (LookupError, OSError, TypeError, ValueError) as exc:
        raise _Carry(f"Pi's registered MCP server names can't be read from turns ({exc})") \
            from None


def _global(manifest, rows, given, run, carried, records=()) -> list[Entry]:
    """The managed global file's entries; nothing for `off` and `if-absent` (the placer
    places that one). In every mode, a harness global file the real-path rule
    (`moxi_loadout.globalfile.crossed`) says not to edit is carried as it stands: in
    `managed` always, otherwise when loadout has a record in it to remove."""
    mode = manifest.global_mode
    path = manifest.global_file
    every = [h for h in given if h in takes.ROWS and takes.ROWS[h].global_form]
    if mode != "off" and path is not None:
        for p in globalfile.mistyped(path, rows):
            _say(run, "note", f"{p} is named like a part of the global file but isn't "
                 "one, so nothing reads it")
        for line in _instructions_notes(path, records):
            _say(run, "warn", line)
        override = hz.codex_home() / "AGENTS.override.md"
        if "codex" in every and _holds_text(override):
            _say(run, "warn", f"Codex reads {override} instead of AGENTS.md, so loadout's "
                 "global text doesn't reach it")
    recorded = {r.get("harness") for r in records if r.get("item") == "global:global"}
    standing = {}
    for h, c in (globalfile.crossed(path, every).items() if path is not None else ()):
        if mode != "managed" and h not in recorded:
            continue
        standing[h] = c
        carried.add(("global:global", h))
        if c.verdict == "blocked":
            run.global_lines.append(("warn", c.line))
            run.rows.append(Row(USER, "global", "global", h, "blocked", c.line,
                                str(hz.global_file(h)), REFUSED))
        else:
            run.lines.append(c.line)
    if mode != "managed":
        return []
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        for h in rows:
            carried.add(("global:global", h))
        run.rows.append(Row(USER, "global", "global", "*", "bad-source",
                            f"{path} can't be read ({exc}); the global file is left as "
                            "it stands", None, ERROR))
        return []
    out = []
    for h in every:
        if h in standing:
            continue
        if h == "grok":
            from moxi_loadout import grok_global

            if grok_global.reading(path).borrows:
                continue
        files, texts = [os.path.abspath(path)], [text]
        part = globalfile.part_path(path, h)
        if os.path.lexists(part):
            try:
                texts.append(globalfile.read(part))
            except (OSError, UnicodeDecodeError) as exc:
                carried.add(("global:global", h))
                run.rows.append(Row(USER, "global", "global", h, "bad-source",
                                    f"{part} can't be read ({exc}); {h}'s global file is "
                                    "left as it stands", str(part), ERROR))
                continue
            files.append(str(part))
        target = str(hz.global_file(h))
        if takes.ROWS[h].global_form == "imports":
            # One `@` line per file, the shared one first: each is its own entry.
            out += [Entry("global:global", h, target, "global-line", [f"@{f}"], f"@{f}")
                    for f in files]
            run.claude_part = len(files) > 1
        else:
            # The others read no imports: one block of the assembled text in their own
            # `AGENTS.md`. OpenCode's ends its reading of Claude's `CLAUDE.md`.
            assembled = globalfile.assemble(texts)
            if h == "muse" and not assembled:
                continue
            block = globalfile.block(files, assembled)
            out.append(Entry("global:global", h, target, "global-block", ["block"], block))
    return out


def _say(run: Run, level: str, line: str) -> None:
    """One of the global file's notes (`note`) or warns (`warn`)."""
    run.global_lines.append((level, line))
    (run.notes if level == "note" else run.lines).append(line)


def _holds_text(path: Path) -> bool:
    try:
        return bool(path.read_bytes().strip())
    except OSError:
        return False


def _instructions_notes(path, records) -> list[str]:
    """A line for each OpenCode `instructions` entry naming the shared file or a part
    (`moxi_loadout.globalfile.instructions`), recorded or not, but for one loadout holds
    a record of its own for (not the user's first): the run keeps or removes that one."""
    try:
        user_home = hz._home(None)
    except LookupError:
        return []
    ours = {(r.get("file"), r.get("key", [None])[-1]) for r in records
            if r.get("kind") == "instructions" and not r.get("prior")
            and isinstance(r.get("key"), list)}
    return [f"{config}: the instructions entry {entry!r} names the global text, so "
            "OpenCode reads it twice, or another harness's part; delete that entry by hand"
            for config, entry in globalfile.instructions(path, hz.opencode_home(), user_home)
            if (str(config), entry) not in ours]


# -- reading an entry in its file ----------------------------------------------------------

def _doc(run: Run, file: str, kind: str, harness: str = ""):
    if file in run.refused:
        return None
    if file not in run.docs:
        try:
            if kind == "mcp" and file.endswith(".toml"):
                run.docs[file] = _TomlView(Path(file))
            else:
                run.docs[file] = read_file(Path(file), kind, harness)
        except hz.Refused as exc:
            run.refused[file] = str(exc), exc.cause
            run.lines.append(str(exc))
            return None
    return run.docs[file]


def read_file(path: Path, kind: str, harness: str = ""):
    """The harness file at `path` as read, for entries of `kind` that loadout writes itself."""
    if kind in ("global-line", "global-block", "rules"):
        return hz.Doc(path, "text")
    if kind == muse_servers.KIND or (harness == "muse" and kind == "hook"):
        return muse_servers.Settings(path)
    if harness == antigravity_settings.NAME:
        return antigravity_hooks.HooksFile(path) if kind == "hook" else hz.StrictJson(path)
    return TomlDoc(path) if path.suffix == ".toml" else hz.Doc(path, "json")


class _TomlView:
    """Codex's `config.toml`, read only: the `codex` CLI writes its MCP servers."""

    kind = "toml"

    def __init__(self, path: Path):
        import tomllib

        self.path = path
        try:
            self.data = tomllib.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.data = {}
        except (OSError, ValueError) as exc:
            raise hz.Refused(f"{path} can't be read as TOML ({exc})") from None


def _mcp_view(file: Path):
    """The file a harness's own CLI writes its MCP servers in, as read."""
    return _TomlView(file) if file.suffix == ".toml" else hz.Doc(file, "json")


def _get(doc, kind: str, key: list):
    if kind == "global-block":
        found = _block(doc.data)
        return _MISSING if found is None else doc.data[found[0]:found[1]]
    if kind == "rules":
        return _MISSING if doc.raw is None else doc.data
    node = doc.data
    for part in key:
        if not isinstance(node, dict) or part not in node:
            return _MISSING
        node = node[part]
    return node


#: The kinds whose text differs from what loadout wrote by line endings alone and is still
#: loadout's: Windows editors and git's autocrlf turn LF into CRLF without the user
#: changing the text.
_LINE_TEXT_KINDS = ("global-block", "rules")


def _holds(kind: str, found, written) -> bool:
    """Whether what a file holds is what loadout wrote. A global block or Codex's rules
    file that differs only in line endings is the same (`_LINE_TEXT_KINDS`)."""
    if kind in _LINE_TEXT_KINDS and isinstance(found, str) and isinstance(written, str):
        return found.replace("\r\n", "\n") == written.replace("\r\n", "\n")
    return found == written


def _newline(text: str) -> str:
    """CRLF when every line of `text` ends so (a file a Windows editor or git's autocrlf
    saved), else LF."""
    breaks = text.count("\n")
    return "\r\n" if breaks and text.count("\r\n") == breaks else "\n"


def _set(doc, kind: str, key: list, value) -> None:
    if kind == "global-block":
        # The block takes the file's line endings, so a file saved in CRLF stays so.
        nl = _newline(doc.data)
        value = value.replace("\r\n", "\n").replace("\n", nl)
        found = _block(doc.data)
        if found is None:
            doc.data = doc.data + _block_separator(doc.data) + value + nl
        else:
            doc.data = doc.data[:found[0]] + value + doc.data[found[1]:]
        return
    if kind == "rules":
        doc.data = value
        return
    _container(doc, key[:-1], dict)[key[-1]] = value


def _container(doc, path: list, last: type):
    """The table or list (`last`) at `path` in `doc`, made with those above it where it isn't
    there. A TOML file's document keeps which ones that was."""
    node = doc.data
    for n, part in enumerate(path, 1):
        if part not in node:
            node[part] = last() if n == len(path) else {}
            if isinstance(doc, TomlDoc):
                doc.made.add(tuple(path[:n]))
        node = node[part]
    return node


def _block_separator(text: str) -> str:
    nl = _newline(text)
    if not text or text.endswith(nl * 2):
        return ""
    return nl if text.endswith(nl) else nl * 2


def _delete(doc, kind: str, key: list, *, separator: str | None = None) -> None:
    if kind == "global-block":
        found = _block(doc.data)
        if found is not None:
            start, end = found
            nl = _newline(doc.data)
            if doc.data.startswith(nl, end):
                end += len(nl)
            head = doc.data[:start]
            if separator is None:
                while head.endswith(nl):
                    head = head[:-len(nl)]
                head += nl if head.strip() else ""
            elif separator:
                head = head.removesuffix(nl * separator.count("\n"))
            doc.data = head + doc.data[end:]
        return
    if kind == "rules":
        doc.data = ""
        return
    _prune(doc, key)


def take_out(doc, record: dict) -> None:
    """Take the entry `record` names out of `doc` as read; the file isn't written."""
    _edit(doc, Action(None, record, "remove"))


def _prune(doc, key: list) -> None:
    """Delete `key` and every container the delete leaves empty: in a TOML file only one that
    loadout made, since a person's own section stays when it is empty."""
    nodes = [doc.data]
    for part in key[:-1]:
        child = nodes[-1].get(part)
        if not isinstance(child, dict):
            return
        nodes.append(child)
    nodes[-1].pop(key[-1], None)
    for n in range(len(key) - 1, 0, -1):
        if nodes[n] or not _may_go(doc, key[:n]):
            return
        nodes[n - 1].pop(key[n - 1], None)


def _may_go(doc, path: list) -> bool:
    """Whether the container at `path` goes when it is empty."""
    return not isinstance(doc, TomlDoc) or tuple(path) in doc.made


def _block(text: str):
    start = text.find("<!-- moxi loadout: from ")
    if start < 0:
        return None
    end = text.find(BLOCK_END, start)
    return None if end < 0 else (start, end + len(BLOCK_END))


def _members(doc, kind: str, key: list):
    if kind == "global-line":
        return doc.data.splitlines()
    node = doc.data
    for part in key[:-1]:
        node = node.get(part, {}) if isinstance(node, dict) else {}
    return node if isinstance(node, list) else []


def _member_add(doc, kind: str, key: list) -> None:
    if kind == "global-line":
        sep = "" if not doc.data or doc.data.endswith("\n") else "\n"
        doc.data = doc.data + sep + key[-1] + "\n"
        return
    _container(doc, key[:-1], list).append(key[-1])


def _member_remove(doc, kind: str, key: list) -> None:
    if kind == "global-line":
        lines = doc.data.splitlines(keepends=True)
        doc.data = "".join(x for x in lines if x.rstrip("\r\n") != key[-1])
        return
    node = doc.data
    for part in key[:-2]:
        node = node.get(part, {})
    lst = node.get(key[-2], [])
    while key[-1] in lst:
        lst.remove(key[-1])
    if not lst and _may_go(doc, key[:-1]):
        _prune(doc, key[:-1])


def _hooks_root(doc) -> tuple[str, ...]:
    """Where a harness file's hooks are: `hooks`, or Antigravity's name of loadout's."""
    return getattr(doc, "hooks_root", ("hooks",))


def _groups(doc, key: list) -> list:
    hooks = hook_files.hook_events(doc.data, _hooks_root(doc))
    groups = hooks.get(key[0], [])
    return groups if isinstance(groups, list) else []


def _near(groups: list, matcher: str, command: str | None, skip=()):
    """A group with the matcher; with `command`, only one that holds it. A group in
    `skip` (another of loadout's records locates it) is never one."""
    for g in groups:
        if g in skip:
            continue
        if isinstance(g, dict) and (g.get("matcher") or "") == matcher:
            hooks = hook_files.group_handlers(g, flat=True)
            if command is None or any(x.get("command") == command for x in hooks):
                return g
    return None


def _other_groups(records: list, rec: dict) -> list:
    """The hook groups loadout's other records wrote in `rec`'s file, which an edit of
    `rec`'s group can't be."""
    return [x.get("written") for x in records if x is not rec and x.get("kind") == "hook"
            and x.get("file") == rec.get("file")]


def _command(group) -> str | None:
    hooks = group.get("hooks", [group]) if isinstance(group, dict) else None
    return hooks[0].get("command") if hooks and isinstance(hooks[0], dict) else None


def _hook_text(group) -> str:
    """A found group as shown to the person who wrote the hook."""
    handlers = group.get("hooks")
    if not isinstance(handlers, list):
        return json.dumps(group)
    return json.dumps({**group, "hooks": [
        {**handler, "command": hook_files.plain_command(handler["command"])}
        if isinstance(handler, dict) and isinstance(handler.get("command"), str) else handler
        for handler in handlers
    ]})


def _plain(value):
    """An MCP value as compared: no `type`, no empty lists or tables."""
    if not isinstance(value, dict):
        return value
    return {k: v for k, v in value.items() if k != "type" and v not in ([], {}, None)}


def _equal(kind: str, found, value) -> bool:
    """Whether what a file holds is what loadout would write there: an MCP server as
    `_plain` compares it, any other entry as `_holds` does."""
    return _plain(found) == _plain(value) if kind == "mcp" else _holds(kind, found, value)


# -- planning ------------------------------------------------------------------------------

def plan(manifest, loadout_dir, data: dict, *, claims=None, scope=None,
         absent=frozenset()) -> Run:
    """Every entry the manifest wants planned against the harness files and the ledger's
    `entries`. Reads, writes nothing. `scope` is the one the run is to be applied in, a
    whole run's when not given: which rules for OpenCode will hold depends on it. A
    harness in `absent` gets only the items that name it, and its other records stand
    (`moxi_loadout.presence`)."""
    from moxi import place

    run = Run()
    if manifest.exists and manifest.mode is None:
        run.notes.append("the global file is off: the manifest sets no [global] mode; "
                         "moxi loadout global mode MODE sets one")
    table, _ = place.harnesses()
    table = dict.fromkeys(takes.names(table))
    records = [r for r in data.get("entries", []) if isinstance(r, dict)
               and r.get("kind") not in KEPT_ELSEWHERE]
    away = [r for r in records if _away(r, manifest, scope, absent)]
    records = [r for r in records if not any(r is x for x in away)]
    records = _in_use(opencode_rules.by_pattern(records))
    want, carried = wanted(manifest, loadout_dir, table, run, records, absent)
    claims = {} if claims is None else claims
    want = _grok_hooks(run, want, records, away, carried, claims, scope)
    _hook_keys(want, records)
    records, left = _apart(records, want)
    left += away
    want = opencode_rules.strictest_first(want, records)
    _open_bash(run, want, records)
    for where in want + [r for r in records
                         if (r.get("item"), r.get("harness")) not in carried]:
        _check_shape(run, where)
    older = {e.location(): e.was for e in want if e.was is not None}
    for e in want:   # whichever item's entry leads takes the older key out
        e.was = older.get(e.location())
    used: set[int] = set()
    by_location: dict[tuple, Action] = {}
    for e in want:
        rec = next((i for i, r in enumerate(records) if i not in used and _same(r, e)),
                   None)
        if rec is None and e.was is not None:
            rec = next((i for i, r in enumerate(records) if i not in used
                        and _same(r, replace(e, key=e.was))
                        and not any(_same(r, x) for x in want)), None)
        if rec is not None:
            used.add(rec)
        first = by_location.get(e.location())
        if first is not None:
            if (e.value, e.sent) != (first.entry.value, first.entry.sent):
                run.actions.append(Action(e, None if rec is None else records[rec],
                                          "blocked", f"{first.entry.item} writes this key "
                                          "already"))
            else:
                run.actions.append(Action(e, None if rec is None else records[rec],
                                          first.op, first.reason, first.prior,
                                          replace=first.replace, follows=first,
                                          drops=first.drops,
                                          keeps_prior=first.keeps_prior))
            continue
        doc = _doc(run, e.file, e.kind, e.harness)
        if doc is None:
            line, cause = run.refused[e.file]
            run.actions.append(Action(e, None if rec is None else records[rec], "stand",
                                      line, cause=cause))
            continue
        if e.kind == "mcp" and shutil.which(e.harness) is None:
            from moxi_loadout.homes import path_fix

            run.actions.append(Action(e, None if rec is None else records[rec], "stand",
                                      f"no {e.harness} on PATH, so its MCP servers are "
                                      f"not written; {path_fix(e.harness)}"))
            continue
        action = _one_or_swap(e, None if rec is None else records[rec], doc, records, want,
                              claimed=_claimed(claims, e.ident(), e.harness))
        by_location[e.location()] = action
        run.actions.append(action)
    # The records that go on holding their entry: a planned one's, and each that stands.
    held = left + [r for i, r in enumerate(records)
                   if i in used or (r.get("item"), r.get("harness")) in carried
                   or (r.get("runner_rules") and scope is not None
                       and not covers(scope, Action(None, r, "stand")))]
    in_scope = [e for e in want if not e.runner_rules or scope is None
                or covers(scope, Action(e, None, "stand"))]
    for i, r in enumerate(records):
        if i in used:
            continue
        if (r.get("item"), r.get("harness")) in carried:
            run.actions.append(Action(None, r, "stand"))
            continue
        doc = _doc(run, r.get("file", ""), r.get("kind", ""), r.get("harness", ""))
        if doc is None:
            line, cause = run.refused.get(r.get("file"), ("", None))
            run.actions.append(Action(None, r, "stand", line, cause=cause))
            continue
        if r.get("kind") == "mcp" and shutil.which(r.get("harness", "")) is None:
            run.actions.append(Action(None, r, "stand", f"no {r.get('harness')} on PATH"))
            continue
        kind, _, name = str(r.get("item")).partition(":")
        run.actions.append(
            _gone(
                r, doc, records + left, held,
                claimed=_claimed(claims, (kind, name), r.get("harness")),
                want=in_scope if r.get("runner_rules") else want,
            )
        )
    run.actions += [Action(None, r, "stand") for r in left]
    _mark_hooks(run)
    _mark_grok_permissions(run)
    _mark_muse_hooks(run)
    _mark_pi(run, claims)
    _mark_muse_servers(run)
    _check_order(run, Scope() if scope is None else scope)
    return run


def _grok_hooks(run: Run, want: list[Entry], records: list, away: list, carried: set,
                claims: dict, scope: Scope | None) -> list[Entry]:
    """Pair Grok's entries with the Claude groups it can read before planning edits."""
    from moxi.accounts import path_key

    grok = [e for e in want if e.harness == "grok" and e.runner_hook is not None]
    kept = {r["item"] for r in away if r["harness"] == "grok" and r.get("runner_hook")}
    if not (grok or kept or any(r.get("runner_hook") and r.get("harness") in ("claude", "grok")
                               for r in records)):
        return want
    source = borrowed.source_file("grok", "hook")
    standing = _standing_claude_hooks(run, source, records + away)
    run.overlapping_hooks = {shared for shared, _ in _shared_hook_overlaps(standing)}
    outside = [r for r in standing if scope is not None
               and not scope.covers(USER, "hook", r["item"].removeprefix("hook:"))]
    claude = {e.item: e for e in want if e.kind == "hook" and e.harness == "claude"
              and source is not None and path_key(e.file) == path_key(source)}
    windows = sys.platform == "win32"
    out = [e for e in want if e.runner_hook is None or e.harness != "grok"]
    claude_hooks = [(e, e.key[0], e.key[1], e.key[2]) for e in claude.values()]
    for item in kept - {e.item for e in grok}:
        if owner := claude.get(item):
            _keep_shared_hook(owner, _recorded_hook(owner, records))
    for e in grok:
        _, name = e.ident()
        data = e.runner_hook
        event, plain = data["event"], data["command"]
        owner = claude.get(e.item)
        prior = False
        duplicate = False
        argv = None
        if owner is not None:
            _check_shape(run, owner)
            doc = run.docs.get(owner.file)
            if doc is None:
                run.rows.append(Row(USER, "hook", name, "grok", "blocked",
                                    "Grok reads Claude's settings, which Loadout can't write",
                                    e.file, REFUSED))
                continue
            rec = _recorded_hook(owner, records)
            claimed = _claimed(claims, owner.ident(), owner.harness)
            before = _one(owner, rec, doc, records, claimed=claimed)
            if before.op == "modified" and not windows and rec and not rec.get("prior"):
                try:
                    argv = hook_files.invocation(name)
                except FileNotFoundError:
                    pass
                if argv is not None:
                    # An interrupted write can leave the new group and the old ledger.
                    command = hook_files.shared_command(plain, argv)
                    value = _with_command(owner, command)
                    if (value in _groups(doc, owner.key)
                            and rec["written"] not in _groups(doc, rec["key"])):
                        before = Action(owner, rec, "ok")
            if before.op in ("modified", "blocked"):
                run.rows.append(Row(USER, "hook", name, "grok", "partly",
                                    "Grok reads the edited hook in Claude's settings",
                                    owner.file))
                continue
            prior = before.prior and not before.over
            duplicate = _shares_hook_call(owner, plain, claude_hooks, doc, records) or any(
                r["item"] != owner.item and _same_hook_call(owner.key, r["key"]) for r in outside
            )
        translate = owner is None or not (prior or duplicate or windows)
        reach = hook_reach.reach("grok", data, runner=translate)
        if reach.off:
            run.rows.append(Row(USER, "hook", name, "grok", "off", reach.off,
                                mendable=reach.mendable, unsupported=True))
            continue
        command, args = plain, []
        if translate:
            try:
                argv = argv or hook_files.invocation(name)
            except FileNotFoundError:
                carried.add((e.item, e.harness))
                run.rows.append(Row(USER, "hook", name, "grok", "missing",
                                    hook_files.RUNNER_MISSING, e.file, ERROR))
                if owner is not None:
                    _keep_shared_hook(owner, rec)
                continue
            if owner is None:
                command, *args = argv
            else:
                command = hook_files.shared_command(plain, argv)
        e.value = hook_files.grok_group(data, command, args, translate=translate, windows=windows)
        e.key = [event, e.value.get("matcher") or "", command, *args]
        e.partly, e.mendable = reach.partly, reach.mendable
        if duplicate and not windows:
            detail = reach.partly.partition(". ")[0]
            e.partly = ". ".join(filter(None, (
                "Grok gets the plain command because another Claude hook uses it for the same call",
                detail)))
        elif prior:
            detail = reach.partly.partition(". ")[0]
            e.partly = ". ".join(filter(None, (
                "Grok reads the plain command in Claude's settings", detail)))
        if not translate:
            e.runner_hook = None
        _check_shape(run, e)
        if owner is not None and translate and e.file not in run.refused:
            owner.value["hooks"][0]["command"] = command
            owner.key[-1] = command
            owner.runner_hook = data
        out.append(e)
    return out


def _standing_claude_hooks(run: Run, source: Path | None, records: list) -> list:
    """The recorded Claude hook groups that Grok can still read."""
    from moxi.accounts import path_key

    if source is None:
        return []
    target = path_key(source)
    hooks = [r for r in records if r.get("kind") == "hook" and r.get("harness") == "claude"
             and r.get("file") and path_key(r["file"]) == target]
    if not any(r.get("runner_hook") for r in hooks):
        return []
    doc = _doc(run, str(source), "hook")
    return [r for r in hooks if r["written"] in _groups(doc, r["key"])] if doc else []


def _same_hook_call(first: list, second: list) -> bool:
    event, matcher, command = first
    other_event, other_matcher, other_command = second
    return (event == other_event
            and hook_files.plain_command(command) == hook_files.plain_command(other_command)
            and hook_files.matchers_overlap(event, matcher, other_matcher))


def _shared_hook_overlaps(hooks: list) -> set[tuple[str, str]]:
    plain = [r for r in hooks if not r.get("runner_hook")]
    return {(shared["item"], other["item"]) for shared in hooks if shared.get("runner_hook")
            for other in plain if _same_hook_call(shared["key"], other["key"])}


def _hook_overlap_reason(names: list[str]) -> str:
    hooks = ", ".join(names)
    subject = f"Hook {hooks}'s command" if len(names) == 1 else f"Hooks {hooks}"
    return f"{subject} may run twice for one call. Run moxi loadout install."


def _shares_hook_call(owner: Entry, plain: str, claude_hooks: list, doc, records: list) -> bool:
    event, matcher, _ = owner.key
    if any(e is not owner and other_event == event and command == plain
           and hook_files.matchers_overlap(event, matcher, other)
           for e, other_event, other, command in claude_hooks):
        return True
    managed = []
    for r in records:
        if (r.get("file") == owner.file and r.get("kind") == "hook" and r["key"][0] == event
                and not r.get("prior") and r["written"] not in managed):
            managed.append(r["written"])
    for group in _groups(doc, owner.key):
        if group in managed:
            managed.remove(group)
            continue
        if not isinstance(group, dict):
            continue
        handlers = group.get("hooks")
        if isinstance(handlers, list) and any(
            isinstance(handler, dict) and handler.get("command") == plain for handler in handlers
        ) and hook_files.matchers_overlap(event, matcher, group.get("matcher") or ""):
            return True
    return False


def _with_command(entry: Entry, command: str) -> dict:
    return {**entry.value, "hooks": [{**entry.value["hooks"][0], "command": command}]}


def _keep_shared_hook(owner: Entry, record: dict | None) -> None:
    """Keep the shared command while the managed Grok hook is carried."""
    if not record or not record.get("runner_hook"):
        return
    command = _command(record["written"])
    if (command and hook_files.plain_command(command) == _command(owner.value)
            and owner.key[:2] == record["key"][:2]
            and _with_command(owner, command) == record["written"]):
        owner.value, owner.key = record["written"], record["key"]
        owner.runner_hook = record["runner_hook"]


def _recorded_hook(e: Entry, records: list) -> dict | None:
    return next((r for r in records if _same(r, e)), None) or next(
        (r for r in records if (r.get("item"), r.get("harness"), r.get("file"), r.get("kind"))
         == (e.item, e.harness, e.file, "hook")
         and (e.harness in _ONE_COMMAND or r["key"][0] == e.key[0])), None)


def _hook_keys(want: list[Entry], records: list) -> None:
    """A change of runner or command replaces the recorded group where it stands."""
    for e in want:
        if e.kind != "hook" or e.harness not in ("antigravity", "claude", "grok", "muse"):
            continue
        rec = _recorded_hook(e, records)
        if rec is None or rec.get("prior") or rec["key"] == e.key:
            continue
        if e.harness == "claude":
            old = _command(rec.get("written")) or ""
            new = _command(e.value) or ""
            if rec["key"][1] != e.key[1] or (
                    hook_files.plain_command(old) == old and hook_files.plain_command(new) == new):
                continue
        e.was = rec["key"]


def _away(record: dict, manifest, scope, absent) -> bool:
    """Whether `record` is of a harness that isn't present, and stands as it is."""
    from moxi_loadout import presence

    if record.get("harness") not in absent:
        return False
    kind, _, name = str(record.get("item")).partition(":")
    return presence.stands(manifest, Scope() if scope is None else scope, USER, kind, name,
                           record["harness"])


def _in_use(records: list) -> list:
    """`records` with one path for each real file: the one the harness has in use now, else
    the first record's. Where one path's record says loadout wrote an entry and another's
    says the person had the same one first (`prior`), with the same value (`_same_value`),
    one of them holds (`_persons`); with another value loadout's record stays loadout's. Of
    two records that become one, loadout's stays when it holds, else the one that needed no
    change."""
    from moxi.accounts import path_key

    paths: dict[tuple, str] = {}
    for harness in {r.get("harness") for r in records} & set(hz.HARNESSES):
        for file in hz.entry_files(harness):
            paths[harness, path_key(file)] = str(file)
    spelled = []   # each record under its file's one path, and the path it had
    for r in records:
        file = r.get("file") or ""
        path = paths.setdefault((r.get("harness"), path_key(file)), file) if file else file
        spelled.append((r if path == file else {**r, "file": path}, file))
    where = ("harness", "file", "kind", "key")
    firsts = [(r, file) for r, file in spelled if r.get("prior")]
    out, moved, lost = [], [], []
    for r, file in spelled:
        if not r.get("prior") and any(
                at != file and all(x.get(k) == r.get(k) for k in where)
                and _same_value(x, r, at) and _persons(at, file) for x, at in firsts):
            lost.append({**r, "prior": True})
        else:
            (out if r.get("file") == file else moved).append(r)
    for r in moved + lost:
        twin = next((i for i, x in enumerate(out) if all(
            x.get(k) == r.get(k) for k in ("item", *where))), None)
        if twin is None:
            out.append(r)
        elif out[twin].get("prior") and not r.get("prior"):
            out[twin] = r
    return out


def _same_value(first: dict, wrote: dict, at: str) -> bool:
    """Whether `first`, the record of what the person had in the file `at`, and loadout's
    record `wrote` of the same place hold the same value, by what each file held
    (`written`). An MCP server the person spelled otherwise than its CLI does is still the
    same (`_equal`) where `at` is the file itself. Where `at` is a link, the file may hold
    either spelling, so there only the very same one counts."""
    kind, theirs, ours = wrote.get("kind"), first.get("written"), wrote.get("written")
    return _holds(kind, theirs, ours) or (
        kind == "mcp" and _equal(kind, theirs, ours) and _in_place(at))


def _persons(first: str, wrote: str) -> bool:
    """Whether an entry of one real file is the person's, when the record of the path
    `first` says they had it first and that of the path `wrote` says loadout wrote it. It is
    loadout's only when `wrote` is the file itself and `first` a link to it."""
    return _in_place(first) or not _in_place(wrote)


def _in_place(file: str) -> bool:
    """Whether `file` is the file itself: neither it nor a folder on the way to it, its
    account's folder the topmost, is a link or a junction. One further up, such as a home
    that lies behind a link, is no part of the account."""
    path = Path(file)
    way = [path, *path.parents]
    return not any(os.path.islink(p) or os.path.isjunction(p)
                   for p in way[:way.index(_account_dir(file)) + 1])


def _apart(records: list, want: list[Entry]) -> tuple[list, list]:
    """`records`, and apart from them those of an account no longer in use whose item is
    still wanted and whose file another account's folder reaches: cleaning up after the one
    would take the entry from the other."""
    wants = {(e.item, e.harness) for e in want}
    out, left = [], []
    for r in records:
        apart = (r.get("item"), r.get("harness")) in wants and _reached(r)
        (left if apart else out).append(r)
    return out, left


def _reached(record: dict) -> bool:
    """Whether the file `record` names, not one in use now, is also a file of an account
    other than the one it was written for: one the core lists (`moxi.accounts`), or the
    harness's own folder. True when the accounts can't be read, so the file is left."""
    from moxi import accounts, harnesses
    from moxi.config import ConfigError

    harness, file = record["harness"], record.get("file") or ""
    if not file or file in map(str, hz.entry_files(harness)):
        return False
    own_dir_env = harnesses.built_in()[harness].own_dir_env
    try:
        moves = [{own_dir_env: None}, *map(accounts.env_for, accounts.listed(harness))]
        files = [f for move in moves for f in hz.entry_files(harness, {
            k: v for k, v in {**os.environ, **move}.items() if v is not None})]
    except (ConfigError, LookupError, OSError):
        return True
    return any(accounts.path_key(f) == accounts.path_key(file)
               and accounts.path_key(_account_dir(f)) != accounts.path_key(_account_dir(file))
               for f in files)


def _account_dir(file: str | os.PathLike) -> Path:
    """The folder of the account `file` is in, above a rules or hooks subfolder."""
    path = Path(file)
    nested = path.name in (hz.rules_file().name, hook_files.GROK_FILE.name)
    return path.parents[1] if nested else path.parent


def _check_shape(run: Run, where: Entry | dict) -> None:
    """Refuse `where`'s file for its harness, with one line, when a node on the entry's
    path isn't the object or list loadout writes into: nothing in that file is written,
    and its entries stand."""
    get = (lambda k: getattr(where, k)) if isinstance(where, Entry) else where.get
    file, kind, key = get("file") or "", get("kind") or "", get("key") or []
    doc = _doc(run, file, kind, get("harness") or "")
    if doc is None or doc.kind == "text":
        return
    if isinstance(doc, muse_servers.Settings) and (problem := muse_servers.settings_problem(doc)):
        _refuse_shape(run, file, f"{doc.path}: {problem}")
        return
    if kind == "hook":
        path, last = [*_hooks_root(doc), key[0]] if key else [], list
    elif kind in MEMBERS:
        path, last = key[:-1], list
    elif kind in (OPENCODE_RULE, *SERVERS):
        path, last = key[:-1], dict
    else:
        return
    node = doc.data
    for i, part in enumerate(path):
        node = node.get(part, _MISSING)
        if node is _MISSING:
            return
        want = last if i == len(path) - 1 else dict
        if not isinstance(node, want):
            shape = "a list" if want is list else \
                "a table" if doc.kind == "toml" else "an object"
            line = (f"{doc.path}: {'.'.join(map(str, path[:i + 1]))} is not {shape}; "
                    "loadout leaves it, so its entries for this harness are not written")
            _refuse_shape(run, file, line)
            return


def _refuse_shape(run: Run, file: str, line: str) -> None:
    run.refused[file] = line, None
    run.lines.append(line)
    run.docs.pop(file, None)


def _same(record: dict, e: Entry) -> bool:
    return (record.get("item"), record.get("harness"), record.get("file"),
            record.get("kind"), record.get("key")) == (e.item, e.harness, e.file, e.kind,
                                                        e.key)


def _claimed(claims: dict, ident: tuple[str, str], harness) -> bool:
    from moxi_loadout.manifest import parse_id

    hit = False
    for text in claims:
        try:
            i = parse_id(text) if not text.startswith("global:") else None
        except ValueError:
            continue
        if i is None:
            ok = ident == GLOBAL and text.rsplit("@", 1)[-1] in ("*", harness)
        elif ident[1] == "*":
            # The Codex rules file is every permissions item's: any of their ids names it.
            ok = i.kind == ident[0] and i.harness in ("*", harness)
        else:
            ok = (i.kind, i.name) == ident and i.harness in ("*", harness)
        if ok:
            claims[text] = hit = True
    return hit


def _locates(record: dict, e: Entry) -> bool:
    """Whether `record`, of any item, is of the entry `e` names."""
    return (record.get("file"), record.get("kind"), record.get("key")) == (e.file, e.kind,
                                                                           e.key)


def _shared_prior(records: list, e: Entry) -> bool:
    """A record finding an entry another item recorded takes that record's `prior`. A rule
    for OpenCode that holds something else than was recorded is the user's."""
    for r in records:
        if _locates(r, e) and (e.kind != OPENCODE_RULE or r.get("written") == e.value):
            return bool(r.get("prior"))
    return True


def _one_or_swap(e: Entry, rec, doc, records, want, *, claimed: bool) -> Action:
    """`_one`, for an entry an older loadout may have written under another key (`was`).
    What it wrote there goes in the write that adds the entry. One edited there since is
    `modified`, and the entry isn't written beside it. One the user had first stays."""
    if e.was is None or (rec is not None and rec.get("key") == e.key):
        return _one(e, rec, doc, records, claimed=claimed)
    if e.kind == "hook":
        if rec is None:
            return _one(e, None, doc, records, claimed=claimed)
        groups = _groups(doc, e.was)
        if rec.get("written") not in groups and e.value in _groups(doc, e.key):
            return Action(e, rec, "ok", prior=False)
        previous = replace(e, key=e.was)
        action = _one(previous, rec, doc, records, claimed=claimed)
        if any(x.file == e.file and x.kind == "hook" and x.key == e.was for x in want):
            return replace(_one(e, None, doc, records, claimed=claimed), record=rec)
        if action.op == "ok" and e.was[0] != e.key[0]:
            action.op = "update"
        return replace(action, entry=e, drops=e.was)
    found = _get(doc, e.kind, e.was)
    olds = [r for r in records if (r.get("file"), r.get("kind"), r.get("key"))
            == (e.file, e.kind, e.was) and not r.get("prior")]
    if found is _MISSING or not olds or any(
            (x.file, x.kind, x.key) == (e.file, e.kind, e.was) for x in want):
        return replace(_one(e, None, doc, records, claimed=claimed), record=rec)
    edited = all(found != r.get("written") for r in olds)
    if edited and not claimed:
        return Action(e, rec, "modified", "edited since loadout wrote it; --replace "
                      "rewrites it")
    action = replace(_one(e, None, doc, records, claimed=claimed), record=rec)
    if action.op == "blocked" or not (edited or rec is not None or found == e.value):
        return action   # another item's older entry of another value stays with that item
    return replace(action, op="update", drops=e.was, keeps_prior=action.op == "ok",
                   over=edited or action.over,
                   reason=f"written as {e.was[-1]}, which matches longer words too; "
                          f"install writes {e.key[-1]}")


def _reordered(e: Entry, found) -> bool:
    """Whether `found`, equal to `e`'s table of actions for OpenCode, holds them in another
    order: the last one that matches decides there."""
    return e.kind == OPENCODE_RULE and isinstance(found, dict) and found == e.value \
        and list(found) != list(e.value)


def _one(e: Entry, rec, doc, records, *, claimed: bool) -> Action:
    value = e.sent if e.kind == "mcp" else e.value
    if e.kind in MEMBERS:
        if e.key[-1] in _members(doc, e.kind, e.key):
            return Action(e, rec, "ok", prior=rec.get("prior", False) if rec else
                          _shared_prior(records, e))
        return Action(e, rec, "add")
    if e.kind == "hook":
        groups = _groups(doc, e.key)
        if e.harness == "muse" and rec is None:
            copies = groups.count(e.value)
            if e.runner_rules and copies and any(
                _locates(r, e) and r.get("written") == e.value for r in records
            ):
                return Action(e, rec, "ok", prior=_shared_prior(records, e))
            name = muse_calls.RULES_HOOK if e.runner_rules else e.ident()[1]
            pending = hook_files.muse_pending(name, e.file) if copies else {}
            if copies and copies > pending.get("copies", copies):
                return Action(e, rec, "ok")
            if copies and e.runner_rules:
                return Action(e, rec, "ok", prior=True)
            return Action(e, rec, "add")
        if (e.runner_hook is not None or e.runner_rules) and e.value in groups and (
            rec is None or rec.get("written") not in groups
        ):
            # The prepared runner table and group can reach disk before the ledger.
            return Action(e, rec, "ok")
        if rec is not None:
            if rec.get("written") in groups:
                same = rec["written"] == e.value
                return Action(e, rec, "ok" if same else "update",
                              prior=rec.get("prior", False),
                              over=not same and bool(rec.get("prior")))
            near = _near(groups, e.key[1], None, _other_groups(records, rec))
            if near is not None:
                if not claimed:
                    return Action(e, rec, "modified", f"edited; found {_hook_text(near)}")
                held = _near(groups, e.key[1], _command(rec.get("written")))
                return Action(e, rec, "update", replace=held if held is not None
                              else _MISSING, over=True)
        if e.value in groups:
            # Grok's moxi-loadout.json is ours, including a group that reached disk
            # before an interrupted install could record it.
            return Action(e, rec, "ok", prior=e.harness != "grok" and _shared_prior(records, e))
        near = _near(groups, e.key[1], _command(e.value))
        if near is not None:
            if not claimed:
                return Action(e, rec, "blocked", f"a group like it is there: "
                              f"{_hook_text(near)}; --replace takes it over")
            return Action(e, rec, "update", replace=near, over=True)
        return Action(e, rec, "add")
    found = _get(doc, e.kind, e.key)
    # A rule for OpenCode the user had first is theirs, whatever an item wants there now.
    theirs = e.kind == OPENCODE_RULE and rec is not None and rec.get("prior")
    if rec is not None and found is not _MISSING and not theirs:
        if _holds(e.kind, found, rec.get("written")):
            old = rec.get("sent") if e.kind == "mcp" else rec.get("written")
            if old == value and _reordered(e, found):
                return Action(e, rec, "update", OUT_OF_ORDER)
            return Action(e, rec, "ok" if old == value else "update",
                          prior=rec.get("prior", False),
                          over=old != value and bool(rec.get("prior")))
        if claimed:
            return Action(e, rec, "update", over=True)
        how = f" permissions:{e.by[0]}@codex" if e.kind == "rules" and e.by else ""
        return Action(e, rec, "modified", f"edited since loadout wrote it; --replace{how} "
                      "rewrites it")
    if found is _MISSING:
        return Action(e, rec, "add")
    if _equal(e.kind, found, value):
        prior = _shared_prior(records, e)
        if not prior and _reordered(e, found):
            return Action(e, rec, "update", OUT_OF_ORDER)
        return Action(e, rec, "ok", prior=prior)
    if claimed:
        return Action(e, rec, "update", over=True)
    if e.kind == OPENCODE_RULE and any(
            _locates(x, e) and x.get("written") == found and not x.get("prior")
            for x in records):   # another item's, which this one's takes the place of
        return Action(e, rec, "update")
    return Action(e, rec, "blocked", "something else is there; --replace takes it over")


def _gone(r: dict, doc, records: list, held: list, *, claimed: bool, want=()) -> Action:
    """A record no wanted entry names: its item was dropped or disabled. While another
    item still wants the same entry, the entry stays and only this record goes; when
    that item holds no record of it yet, this one is kept until it does. An item wants its
    entry in the file in use, and in one that another account reaches. `records` are all
    the ledger's, `held` the ones among them whose entry stays."""
    kind, key, written = r.get("kind"), r.get("key") or [], r.get("written")
    if r.get("prior"):
        return Action(None, r, "end")
    if any((x.get("file"), x.get("kind"), x.get("key"), x.get("written"))
           == (r.get("file"), kind, key, written) for x in held):
        return Action(None, r, "end")
    if any(e.kind == kind and key in (e.key, e.was)
           and (e.sent == r.get("sent") if kind == "mcp" else e.value == written)
           and (e.file == r.get("file") or e.harness == r.get("harness") and _reached(r))
           for e in want):
        return Action(None, r, "end", shared=True)
    if kind in MEMBERS:
        present = key and key[-1] in _members(doc, kind, key)
        return Action(None, r, "remove" if present else "end")
    if kind == "hook":
        groups = _groups(doc, key)
        if written in groups:
            return Action(None, r, "remove")
        near = _near(groups, key[1] if len(key) > 1 else "", None, _other_groups(records, r))
        if near is None:
            return Action(None, r, "end")
        if not claimed:
            return Action(None, r, "modified", f"edited; found {_hook_text(near)}")
        held = _near(groups, key[1], _command(written))
        return Action(None, r, "remove", replace=held, over=True) if held is not None \
            else Action(None, r, "end")
    found = _get(doc, kind, key)
    if found is _MISSING:
        return Action(None, r, "end")
    same = _holds(kind, found, written)
    if same or claimed:
        return Action(None, r, "remove", over=not same)
    how = " permissions:NAME@codex, NAME any permissions item," if kind == "rules" else ""
    return Action(None, r, "modified", f"edited since loadout wrote it; --replace{how} "
                  "removes it")


# -- OpenCode's permission rules and their order ---------------------------------------------

def _open_bash(run: Run, want: list[Entry], records: list) -> None:
    """Read a `bash` that is one action as an object with that action under `"*"`, when it
    is an item's own: one loadout wrote, or the same as an item wants. The file keeps its
    form until something in it is written."""
    star = [*BASH, "*"]
    known = [(e.file, e.value) for e in want if e.kind == OPENCODE_RULE and e.key == star]
    known += [(r.get("file"), None) for r in records
              if r.get("kind") == OPENCODE_RULE and r.get("key") == star]
    for file, value in known:
        doc = _doc(run, file, OPENCODE_RULE)
        found = _MISSING if doc is None else _get(doc, OPENCODE_RULE, BASH)
        if isinstance(found, str) and value in (None, found):
            _set(doc, OPENCODE_RULE, BASH, {"*": found})


def _rule_files(run: Run) -> list[str]:
    """The files read this run that hold, or are to hold, a rule of loadout's."""
    files = {(a.entry.file if a.entry else a.record.get("file")) for a in run.actions
             if (a.entry.kind if a.entry else a.record.get("kind")) == OPENCODE_RULE}
    return sorted(f for f in files if f in run.docs)


def _own_rules(run: Run, doc, file: str, done: set[int]) -> set[tuple]:
    """The keys in `doc` that are loadout's once the actions in `done` (by `id`) are carried
    out: each it wrote and still finds as written."""
    out = set()
    for a in run.actions:
        e, r = a.entry, a.record
        if (e.kind if e else r.get("kind")) != OPENCODE_RULE \
                or (e.file if e else r.get("file")) != file:
            continue
        if id(a) in done and not a.shared:
            if e is None:
                continue
            key, value = e.key, e.value
            prior = a.prior and (a.op == "ok" or a.keeps_prior)
        elif r is not None:
            key, value, prior = r.get("key") or [], r.get("written"), r.get("prior")
        else:
            continue
        if not prior and _get(doc, OPENCODE_RULE, key) == value:
            out.add(tuple(key))
    return out


def _put_in_order(run: Run, doc, file: str, done: set[int]) -> set[tuple]:
    """Put the rules in `doc` in the order that holds once the actions in `done` are
    carried out. Returns loadout's keys that stood wrong; none when nothing moved."""
    added = {a.entry.key[-1] for a in run.actions if id(a) in done and a.op == "add"
             and a.entry.kind == OPENCODE_RULE and a.entry.file == file
             and len(a.entry.key) == 2}
    permission = _get(doc, OPENCODE_RULE, BASH[:1])
    if not isinstance(permission, dict):
        return set()
    return opencode_rules.put_in_order(permission, _own_rules(run, doc, file, done), added)


def _free_rules(run: Run, file: str, scope) -> set[tuple]:
    """The keys of the rules in `file` that an install in `scope` may leave out: each an
    item in it wants, unless an item outside it has written the same there."""
    here = [a for a in run.actions if (a.entry.kind if a.entry else a.record.get("kind"))
            == OPENCODE_RULE and (a.entry.file if a.entry else a.record.get("file")) == file]
    others = [(a.record.get("key"), a.record.get("written")) for a in here
              if a.record is not None and not covers(scope, a)]
    return {tuple(a.entry.key) for a in here if a.entry is not None and covers(scope, a)
            and (a.entry.key, a.entry.value) not in others}


def _check_order(run: Run, scope) -> None:
    """Look at each file of rules as an install in `scope` leaves it. A rule that would lift
    a limit isn't written, and one that a later, laxer rule overrules is kept for a note.
    Then mark the rules overruled in the file as it stands (`_mark_partly`), and make each rule of loadout's that stands in the wrong place now an `update`, so it
    reads `stale`."""
    import copy

    for file in _rule_files(run):
        doc, then = run.docs[file], copy.deepcopy(run.docs[file])
        todo, followers = _todo(run, scope)
        done = {id(a) for a in todo} | {id(a) for a, _ in followers}
        _edit_all(then, [a for a in todo if a.op in ("add", "update", "remove")
                         and (a.entry.file if a.entry else a.record.get("file")) == file])
        own = _own_rules(run, then, file, done)
        permission = _get(then, OPENCODE_RULE, BASH[:1])
        permission = permission if isinstance(permission, dict) else {}
        held = opencode_rules.held_back(permission, own, _free_rules(run, file, scope))
        placed = opencode_rules.loadouts_bash(permission, own)
        for key, limit in held.items():
            there = _get(doc, OPENCODE_RULE, list(key))
            if limit.key in own:
                above, way = limit.text, "one of the two has to go from its item"
            elif placed or there not in (_MISSING, "allow"):
                above, way = f"your {limit.text}", "take yours out to have this one"
            else:
                above = f"your {limit.text}"
                way = "write it into your bash yourself to have it, or take yours out"
            _hold_back(run, doc, file, list(key), (
                f"{above} stands above bash, and OpenCode goes by the last rule that matches, "
                f"so this rule would lift it; {way}"))
            if there in (_MISSING, "allow"):
                _delete(then, OPENCODE_RULE, list(key))
            else:   # an ask or deny there stays
                _set(then, OPENCODE_RULE, list(key), there)
        _put_in_order(run, then, file, done)
        listed = {tuple(a.entry.key) for a in run.actions if a.entry is not None
                  and a.entry.kind == OPENCODE_RULE and a.entry.file == file
                  and _get(then, OPENCODE_RULE, a.entry.key) == a.entry.value}
        for rule, later in opencode_rules.overruled(permission, listed):
            run.shortfalls.append((file, opencode_rules.shortfall(rule, later, own)))
        done = {id(a) for a in run.actions if a.op in ("ok", "end")}
        _mark_partly(run, doc, file, done)
        now = copy.deepcopy(doc)
        for key in held:   # an allow there already goes, and what stays is put in order
            if _get(now, OPENCODE_RULE, list(key)) == "allow":
                _delete(now, OPENCODE_RULE, list(key))
        wrong = _put_in_order(run, now, file, done)
        if not wrong:
            continue
        run.unordered.append(f"{file}: loadout's permission rules are out of order, and "
                             "OpenCode obeys the last one that matches, so a laxer one can "
                             "undo a stricter one; install puts them in order")
        for a in run.actions:
            e = a.entry
            if a.op == "ok" and e is not None and e.kind == OPENCODE_RULE \
                    and e.file == file and {tuple(e.key), tuple(e.key[:2])} & wrong:
                a.op, a.keeps_prior = "update", True
                a.reason = OUT_OF_ORDER


def _mark_partly(run: Run, doc, file: str, done: set[int]) -> None:
    """Say on each action whose rule stands in `doc` whether a later, laxer one overrules it
    there. The person can mend each: the laxer one is theirs or an item's. `done` are the
    actions carried out, by `id`."""
    here = [a for a in run.actions if a.entry is not None and a.entry.kind == OPENCODE_RULE
            and a.entry.file == file]
    permission = _get(doc, OPENCODE_RULE, BASH[:1])
    permission = permission if isinstance(permission, dict) else {}
    own = _own_rules(run, doc, file, done)
    listed = {tuple(a.entry.key) for a in here
              if _get(doc, OPENCODE_RULE, a.entry.key) == a.entry.value}
    lines: dict[tuple, list[str]] = {}
    for rule, later in opencode_rules.overruled(permission, listed):
        lines.setdefault(rule.key, []).append(opencode_rules.shortfall(rule, later, own))
    for a in here:
        a.partly = ". ".join(lines.get(tuple(a.entry.key), ()))
        a.mendable = bool(a.partly)


def _mark_hooks(run: Run, file: str | None = None) -> None:
    """Say on each hook that stands, in `file` or in any, what doesn't hold: its harness
    skips it until the person trusts it, which they can mend where loadout can tell, and
    what of its calls doesn't reach it, which they can where its matcher is why."""
    for a in run.actions:
        e = a.entry
        if e is None or (e.kind != "hook" and e.runner_hook is None
                         and not e.runner_rules) \
                or file not in (None, e.file):
            continue
        groups = _groups(run.docs[e.file], e.key) if e.file in run.docs else []
        untrusted, mendable = _untrusted(e, groups.index(e.value)) \
            if takes.ROWS[e.harness].hook_trust and e.value in groups else ("", False)
        if e.harness == antigravity_hooks.HARNESS and e.file in run.docs:
            # agy drops the whole file for one entry it can't read, the person's too.
            untrusted = antigravity_hooks.file_problem(run.docs[e.file].data, e.file)
            mendable = bool(untrusted)
        a.partly = "; ".join(filter(None, (untrusted, e.partly)))
        a.mendable = mendable or e.mendable


def _mark_grok_permissions(run: Run, *, platform: str = sys.platform) -> None:
    """Report disabled allows and limits of Grok's deny and ask rules."""
    for a in run.actions:
        e = a.entry
        if e is None or e.harness != "grok" or e.kind != "permission" or e.file not in run.docs:
            continue
        _, action, rule = e.key
        if action == "allow":
            found = grok_config.spoiler(run.docs[e.file].data.get("permission"))
            a.partly = found and (f"Grok leaves out what it doesn't know, here {found} under "
                                  "[permission], and then no allow there works; mend or take out "
                                  "that one")
            a.mendable = bool(found)
        elif action in grok_config.STRICT_LISTS:
            tool, opened, _ = rule.partition("(")
            if tool == "Glob":
                a.partly = "Grok applies Glob to grep. This rule leaves directory listings open."
            elif platform == "win32" and (
                tool in ("Edit", "Read", "Write") or (tool == "Grep" and opened)
            ):
                a.partly = ("Grok's file tools obey the rule, but PowerShell commands can "
                            "bypass it on Windows")


def _mark_muse_hooks(run: Run, file: str | None = None) -> None:
    """An equal hand-written command can run alongside the entry Loadout owns."""
    for a in run.actions:
        e = a.entry
        if (e is None or e.harness not in _ONE_COMMAND or e.runner_hook is None
                or e.file not in run.docs or (file is not None and e.file != file)):
            continue
        if e.harness == antigravity_hooks.HARNESS:
            data = run.docs[e.file].data
            theirs = list(antigravity_hooks.commands(data, e.key[0], own=False))
            ours = list(antigravity_hooks.commands(data, e.key[0]))
            e.note = ""
            if (ours.count(e.key[2]) > 1 or e.runner_hook["command"] in ours
                    or {e.key[2], e.runner_hook["command"]} & set(theirs)):
                e.note = ("Antigravity runs this hook twice because the same command is in "
                          "another of your hooks")
            continue
        commands = []
        for group in _groups(run.docs[e.file], e.key):
            handlers = group.get("hooks") if isinstance(group, dict) else None
            matcher = group.get("matcher") or "" if isinstance(group, dict) else ""
            if (isinstance(handlers, list) and isinstance(matcher, str)
                    and hook_files.matchers_overlap(e.key[0], e.key[1], matcher)):
                commands.extend(handler.get("command") for handler in handlers
                                if isinstance(handler, dict))
        e.note = ""
        if commands.count(e.key[2]) > 1 or e.runner_hook["command"] in commands:
            e.note = "Muse can run this hook twice because the same command is in your settings"


def _mark_pi(run: Run, claims: dict) -> None:
    """Pi's extension file beside its data file: missing, or a person's edit of it."""
    actions = [a for a in run.actions if a.entry is not None
               and a.entry.harness == "pi" and a.entry.kind == "pi-data"]
    if not actions:
        return
    idx = pi_files.index_file()
    source = pi_files.source_text()
    try:
        current = idx.read_text(encoding="utf-8") if idx.is_file() else None
    except UnicodeDecodeError:
        current = "\0unreadable"
    except OSError:
        current = None
    known = {pi_files.index_hash(source)}
    for a in run.actions:
        written = (a.record or {}).get("written")
        if isinstance(written, dict) and isinstance(written.get("index"), str):
            known.add(written["index"])
    if current is None:
        for a in actions:
            if a.op == "ok":
                a.op = "add"
        return
    if pi_files.index_hash(current) in known:
        return
    if any(_claimed(claims, a.entry.ident(), a.entry.harness) for a in actions):
        run.pi_replace = True
        return
    for a in actions:
        if a.op in ("ok", "add", "update"):
            a.op, a.reason = "modified", (
                "Pi's extension file was edited; run moxi loadout install --replace "
                "to overwrite it")


def _mark_muse_servers(run: Run, file: str | None = None) -> None:
    """Mark Muse entries while a server in the same file prevents them from loading."""
    problems = {}
    for a in run.actions:
        e = a.entry
        if (e is None or e.kind != muse_servers.KIND or e.file not in run.docs
                or file not in (None, e.file)):
            continue
        if e.file not in problems:
            servers = run.docs[e.file].data.get(muse_servers.SERVERS_KEY, {})
            problems[e.file] = " ".join(
                f"Muse cannot load its servers. In {name!r}, {problem}."
                for name, value in servers.items()
                if (problem := muse_servers.server_problem(value))
            )
        a.partly = problems[e.file]
        a.mendable = bool(a.partly)


#: Why a hook of each state of `moxi_turns.codex_hook_trust` doesn't run, and what mends it.
_UNTRUSTED = {
    "untrusted": "{0} skips it until you trust it: start {0} in a terminal, type /hooks and "
                 "trust it there",
    "modified": "{0} skips it, since what you trusted at its place was another hook or this "
                "one before a change: start {0} in a terminal, type /hooks and trust it there",
    "disabled": "it is switched off in {0}: start {0} in a terminal, type /hooks and switch "
                "it on there",
    "hooks-off": "every hook is off in {0}: hooks = false stands under [features] in its "
                 "config.toml",
}


#: The same where nothing says whether the person trusts the hook.
_TRUST_UNKNOWN = ("{0} skips it until you trust it (start {0} in a terminal, type /hooks and "
                  "trust it there), and loadout can't tell whether you have{1}")


def _untrusted(e: Entry, index: int) -> tuple[str, bool]:
    """Why `e.harness` skips the hook `e`, group number `index` of its event, and whether
    the person can mend that; `("", False)` when it is trusted. Where loadout can't tell,
    nothing they do there would clear the row, so it isn't theirs to mend."""
    state, unknown = _trust_state(e.file, e.key[0], index)
    if state == "trusted":
        return "", False
    if said := _UNTRUSTED.get(state):
        return said.format(e.harness), True
    return _TRUST_UNKNOWN.format(e.harness, unknown), False


def _trust_state(file: str, event: str, index: int, handler: int = 0) -> tuple[str, str]:
    """What turns says of one hook of `file` (`moxi_turns.codex_hook_trust`), and `""`; or
    `""` and why nothing can be said, as `_TRUST_UNKNOWN` ends. The rule is turns', an
    optional dependency loaded only here. Nothing is started for it, and what can't be read
    is said and never raised."""
    from moxi import modules

    found = modules.load("turns")
    ask = getattr(found.api, "codex_hook_trust", None) if found.ok else None
    if ask is None:
        return "", " without " + ("a newer version of Moxi's turns module" if found.ok
                                  else "Moxi's turns module")
    try:
        return ask(file, event, index, handler), ""
    except (LookupError, OSError, RuntimeError, TypeError, ValueError) as exc:
        return "", f" ({exc})"


def _others(run: Run, doc, file: str) -> list[tuple[str, int, dict, list[str]]]:
    """The hook groups in `doc` that aren't loadout's: each one's event, place and value,
    and what `_trust_state` says of each of its hooks as `file` stands."""
    ours = [a.entry.value for a in run.actions
            if a.entry is not None and (a.entry.kind, a.entry.file) == ("hook", file)]
    ours += [a.record.get("written") for a in run.actions if a.record is not None
             and (a.record.get("kind"), a.record.get("file")) == ("hook", file)]
    if not ours:
        return []
    hooks = doc.data.get("hooks") if isinstance(doc.data, dict) else None
    return [(event, at, group, [_trust_state(file, event, at, n)[0]
                                for n in range(len(group["hooks"]))])
            for event in (hooks if isinstance(hooks, dict) else ())
            for at, group in enumerate(_groups(doc, [event]))
            if group not in ours and isinstance(group, dict)
            and isinstance(group.get("hooks"), list)]


def _moved_line(harness: str, doc, file: str, others: list) -> str:
    """How many hooks of `others` (`_others`, before `file` was written) stand in another
    place now and lost their trust by it; empty for none. Where trust can't be told, how
    many moved."""
    lost = maybe = 0
    for event, was, group, states in others:
        at = next((i for i, g in enumerate(_groups(doc, [event])) if g is group), was)
        for n, state in enumerate(states if at != was else ()):
            if not state:
                maybe += 1
            elif state == "trusted" and _trust_state(file, event, at, n)[0] != state:
                lost += 1
    count = lost or maybe
    if not count:
        return ""
    one = count == 1
    them = ("it" if one else "them") if lost else \
        "it, if you had trusted it," if one else "any of them you had trusted"
    return (f"{count} hook{'' if one else 's'} in {file} that {'is' if one else 'are'}n't "
            f"loadout's moved up as loadout's went, and {harness} keeps trust by a hook's "
            f"place: it skips {them} until you trust {'it' if one or not lost else 'them'} there again "
            f"(start {harness} in a terminal, type /hooks)")


def shortfall_notes(run: Run, scope) -> list[str]:
    """A note for each rule that doesn't hold in full and that no `partly` row of a run in
    `scope` names: its item is out of the scope, or its row reads another state."""
    said = [(r.target, r.reason) for a in run.actions if covers(scope, a)
            for r in [row(a)] if r.state == "partly"]
    return [f"{file}: {line}" for file, line in run.shortfalls
            if not any(file == at and line in reason for at, reason in said)]


def _hold_back(run: Run, doc, file: str, key: list, reason: str) -> None:
    """Leave the rule at `key` unwritten, since it would lift a limit above `bash`, the
    person's or loadout's. An allow loadout has there already is taken out; an ask stays,
    since without it the command could fall to a laxer rule of the person's."""
    for a in list(run.actions):
        e, r = a.entry, a.record
        if (e.kind if e else r.get("kind"), e.file if e else r.get("file"),
                e.key if e else r.get("key")) != (OPENCODE_RULE, file, key):
            continue
        if r is not None and not r.get("prior") and r.get("written") == "allow" \
                and _get(doc, OPENCODE_RULE, r.get("key")) == "allow":
            run.actions.append(Action(None, r, "remove", reason))
            a.record = None
        if e is not None and a.op != "blocked":
            a.op, a.reason, a.over, a.drops = "stand", reason, False, None
    run.actions = [a for a in run.actions if a.entry is not None or a.record is not None]


# -- states and rows -----------------------------------------------------------------------

_PENDING = {"add": ("missing", ERROR), "update": ("stale", ERROR), "remove": ("stale", ERROR),
            "modified": ("modified", REFUSED), "blocked": ("blocked", REFUSED)}


def row(a: Action) -> Row:
    where = a.where
    get = (lambda k: getattr(where, k)) if isinstance(where, Entry) else where.get
    kind, _, name = str(get("item")).partition(":")
    replaceable = False
    if a.op in ("ok", "end", "stand") or a.done:
        state, code = ("ok", 0)
        if a.op == "stand" and a.reason:
            state, code = "blocked", REFUSED
    else:
        state, code = _PENDING[a.op]
        replaceable = a.op in ("modified", "blocked")
    reason = "" if a.done else a.reason
    if (a.op == "ok" and not a.done and a.entry and a.entry.harness in hook_files.RUNNERS
            and a.entry.runner_hook is not None and a.record
            and a.record.get("runner_hook") != a.entry.runner_hook):
        state, code = "stale", ERROR
        reason = "The hook changed in the manifest. Run moxi loadout install"
    if (a.op == "ok" and not a.done and a.entry and a.entry.runner_rules and a.record
            and a.record.get("runner_rules") != a.entry.runner_rules):
        state, code = "stale", ERROR
        reason = "The permission rule changed in the manifest. Run moxi loadout install"
    partly = state == "ok" and a.entry is not None and bool(a.partly)
    if partly:
        state, reason = "partly", a.partly
    if (a.entry is not None and a.entry.note and state in ("ok", "partly", "missing", "stale")
            and not (partly and a.entry.kind == muse_servers.KIND)):
        reason = " ".join(filter(None, (reason, a.entry.note)))
    if a.entry is None and a.op == "remove" and not a.done:
        reason = reason or "no longer wanted; install removes it"
    return Row(USER, kind, name, get("harness"), state, reason, get("file"), code,
               replaceable, mendable=partly and a.mendable)


def rows(run: Run) -> list[Row]:
    return [r for r, _ in sourced_rows(run)]


def sourced_rows(run: Run) -> list[tuple[Row, Action | None]]:
    """`rows`, each with the action it was read from (None for a row the run states
    without one: an item switched off, or one that can't be built)."""
    actions = [a for a in run.actions if _shown(a)]
    rows = _hook_table_rows(actions)
    for i, (r, a) in enumerate(rows):
        if (r.kind == "hook" and r.harness in ("claude", "grok")
                and f"hook:{r.name}" in run.overlapping_hooks
                and r.state in ("ok", "partly", "stale")):
            rows[i] = (replace(r, state="stale", reason=_hook_overlap_reason([r.name]),
                               code=ERROR, mendable=False), a)
    return [(_with_borrowed(run, r), None) for r in run.rows] + rows


def _hook_table_rows(actions: list[Action]) -> list[tuple[Row, Action]]:
    """A runner hook needs its command in the installed table."""
    rows = [(row(a), a) for a in actions]
    checked = [
        (i, r, a) for i, (r, a) in enumerate(rows)
        if r.harness in hook_files.RUNNERS and (
            r.state in ("ok", "partly")
            or r.harness in (*_ONE_COMMAND, "pi") and r.state == "stale")
        and a.entry is not None and a.entry.runner_hook is not None
    ]
    for harness in hook_files.RUNNERS:
        problems = hook_files.table_problems(
            {r.name: (a.record or {}).get("runner_hook", a.entry.runner_hook)
             if r.state == "stale" else a.entry.runner_hook
             for _, r, a in checked if r.harness == harness},
            hook_files.RUNNER_SECTIONS[harness],
        )
        for i, r, a in checked:
            if r.harness == harness and (reason := problems.get(r.name)):
                rows[i] = (replace(r, state="missing", reason=reason, code=ERROR, mendable=False), a)
    rules = [(i, r, a) for i, (r, a) in enumerate(rows)
             if r.state in ("ok", "partly", "stale") and a.entry and a.entry.runner_rules]
    problems: dict[str, str] = {}
    for harness in ("muse", "pi"):
        problems.update(hook_files.rule_problems({
            r.name: a.record["runner_rules"] if r.state == "stale" else a.entry.runner_rules
            for _, r, a in rules if r.harness == harness
        }, harness))
    for i, r, a in rules:
        if reason := problems.get(r.name):
            rows[i] = (replace(r, state="missing", reason=reason, code=ERROR, mendable=False), a)
    return rows


def _with_borrowed(run: Run, r: Row) -> Row:
    """`r`, a row the run states without an action. Where its harness takes no item of the
    kind and yet runs the copy loadout placed for another one, the reason says so."""
    hook_disabled = r.kind == "hook" and r.reason == "disabled"
    if r.kind == "hook" and not hook_disabled:
        return r
    if not (r.unsupported or hook_disabled) or not (borrows := borrowed.read_by(r.harness, r.kind)):
        return r
    file = hz.settings_file(borrows.owner)
    for a in run.actions:
        e = a.entry
        if e is not None and e.item == f"{r.kind}:{r.name}" and e.harness == borrows.owner \
                and place.target_key(e.file) == place.target_key(file) \
                and row(a).state in ("ok", "partly"):
            if hook_disabled:
                return replace(r, reason=(
                    "Disabled in Loadout. Grok still reads the command from Claude's settings, "
                    f"unless you {borrowed.switch(borrows)}"))
            return replace(r, reason=f"{r.reason}, but {r.harness} runs the copy in "
                                     f"{borrows.owner}'s {file.name} by itself")
    return r


def borrowed_reasons(r: Row, records: list) -> list[str]:
    """Which of an off item's Claude entries are on disk and read directly by Grok."""
    config = borrowed.read_config(r.harness)
    if config is None:
        return []
    home = paths.home()
    item = f"{r.kind}:{r.name}"
    entry_kind = "permission" if r.kind == "permissions" else "mcp"
    reasons = []
    for rule in borrowed.sources(r.harness, r.kind):
        if rule.owner != "claude":
            continue
        file = home / rule.path.removeprefix("~/")
        held = [rec for rec in records if rec.get("item") == item
                and rec.get("kind") == entry_kind and rec.get("harness") == rule.owner
                and not rec.get("prior")
                and rec.get("file") and place.target_key(rec["file"]) == place.target_key(file)]
        if not held:
            continue
        try:
            doc = read_file(file, entry_kind)
        except hz.Refused:
            continue
        if r.kind == "permissions":
            reason = _borrowed_permissions(doc, held, config, rule)
        else:
            reason = _borrowed_server(doc, held, config, r.name, rule)
        if reason:
            reasons.append(reason)
    return reasons


def _borrowed_permissions(doc, held: list, config: dict, rule: takes.Borrows) -> str:
    permission = doc.data.get("permissions")
    if not isinstance(permission, dict):
        return ""
    reads = set()
    reads_allow = not borrowed.is_imported(config) and not grok_config.spoiler(permission)
    for rec in held:
        key = rec.get("key", [])
        if rec.get("kind") != "permission" or len(key) != 3 or key[0] != "permissions":
            continue
        decision, value = key[1:]
        current = permission.get(decision)
        if (decision in grok_config.STRICT_LISTS or decision == "allow" and reads_allow) \
                and isinstance(current, list) and value in current \
                and isinstance(value, str) and grok_config.knows(value):
            reads.add(decision)
    if not reads:
        return ""
    decisions = " and ".join(sorted(reads))
    reason = f"Grok still reads Claude's {decisions} rules for this item in {doc.path}."
    if reads.intersection(grok_config.STRICT_LISTS):
        reason += " Grok has no switch for Claude's deny or ask rules."
    if "allow" in reads:
        reason += f" To stop borrowing allow rules, {borrowed.switch(rule)}."
    return reason


def _borrowed_server(doc, held: list, config: dict, name: str, rule: takes.Borrows) -> str:
    native = config.get("mcp_servers", {})
    if grok_config.server_name_problem(name) or isinstance(native, dict) and name in native:
        return ""
    key = ["mcpServers", name]
    found = _get(doc, "mcp", key)
    if not isinstance(found, dict) or found.get("enabled") is False or not any(
        rec.get("kind") == "mcp" and rec.get("key") == key and rec.get("written") == found
        for rec in held
    ):
        return ""
    return (f"Grok still reads Claude's MCP server in {doc.path}. "
            f"To stop borrowing, {borrowed.switch(rule)}.")


def covers(scope, a: Action) -> bool:
    """Whether a run's scope applies `a`: the global file only in a whole run or the
    global verbs; the rules file with any permission item."""
    where = a.where
    item = where.item if isinstance(where, Entry) else str(where.get("item"))
    kind, _, name = item.partition(":")
    if kind == "global":
        return scope.whole or scope.item == GLOBAL
    if scope.item == GLOBAL:
        return False
    if name == "*":
        return scope.covers(USER, kind, None) if scope.item is None else \
            scope.item[0] == kind and scope.covers(USER, kind, scope.item[1])
    return scope.covers(USER, kind, name)


# -- applying ------------------------------------------------------------------------------

def apply(run: Run, scope, data: dict, *, keep: int, say=print, keeper=None) -> list[Row]:
    """Carry the run's actions in `scope` out: CLI-backed MCP servers first, then one
    write per file. A file written for an action marked `over` is first kept under
    `displaced/` by `keeper` (a `moxi_loadout.displaced.Keeper`, the run's), and a copy
    that can't be made stops that write. Updates the ledger's `entries` in `data`.
    Returns the rows in scope."""
    if keeper is None:
        from moxi_loadout.displaced import Keeper

        keeper = Keeper()
    todo, followers = _todo(run, scope)
    wanted_hooks: dict[str, dict] = {}
    wanted_rules: dict[str, dict] = {}
    for a in [*todo, *(a for a, _ in followers)]:
        if a.entry and a.entry.runner_rules:
            wanted_rules.setdefault(a.entry.harness, {})[a.entry.ident()[1]] = (
                a.entry.runner_rules)
    wrote_rules = bool(wanted_rules) or any(
        a.record and a.record.get("runner_rules") for a in todo)
    rule_pending = None
    sections = {"hooks"} if scope.whole else set()
    for a in todo:
        e, r = a.entry, a.record or {}
        if r.get("runner_hook"):
            sections.add(hook_files.RUNNER_SECTIONS[r["harness"]])
        if isinstance(run.docs.get(e.file if e else r.get("file")), muse_servers.Settings):
            sections.add("muse")
        if e and e.runner_rules and a.op == "add":
            doc = run.docs[e.file]
            rule_pending = {"file": e.file, "copies": _groups(doc, e.key).count(e.value),
                            "created_file": doc.raw is None}
        if e is None or e.runner_hook is None:
            continue
        section = hook_files.RUNNER_SECTIONS[e.harness]
        name = e.ident()[1]
        line = e.runner_hook
        if e.harness == "muse" and not r:
            doc = run.docs[e.file]
            pending = ({"file": e.file, "copies": _groups(doc, e.key).count(e.value),
                        "created_file": doc.raw is None} if a.op == "add" else
                       hook_files.muse_pending(name, e.file))
            line = dict(line, pending=pending)
        if e.harness == antigravity_hooks.HARNESS and not r and (
                (a.op == "add" and run.docs[e.file].raw is None)
                or hook_files.installed_line(section, name).get("created_file")):
            # The file can reach disk before the ledger: the table says loadout made it.
            line = dict(line, created_file=True)
        wanted_hooks.setdefault(section, {})[name] = line
        sections.add(section)
    try:
        hook_files.prepare_table(data, wanted_hooks, wanted_rules, rule_pending)
    except OSError as exc:
        _hook_table_error(run, exc)
        return _applied_rows(run, scope)
    for a in todo:
        if (a.where.kind if a.entry else a.record.get("kind")) == "mcp" \
                and a.op in ("add", "update", "remove"):
            _cli(a, run, keep, say, keeper)
    by_file: dict[str, list[Action]] = {}
    for a in todo:
        kind = a.entry.kind if a.entry else a.record.get("kind")
        if kind == "mcp" or a.op in ("ok", "end"):
            a.done = a.done or a.op in ("ok", "end")
            continue
        by_file.setdefault(a.entry.file if a.entry else a.record.get("file"), []).append(a)
    rule_files = _rule_files(run)
    for file in rule_files:   # the rules' order is put right whatever the scope
        by_file.setdefault(file, [])
    done = {id(a) for a in todo} | {id(a) for a, _ in followers}
    muse_created = _created_muse_settings(run)
    for file, actions in by_file.items():
        doc = run.docs[file]
        first = actions[0].where if actions else None
        harness = "opencode" if first is None else first.harness \
            if isinstance(first, Entry) else first.get("harness")
        others = _others(run, doc, file) if takes.ROWS[harness].hook_trust else []
        removed_muse_settings = _edit_all(doc, actions, created_file=file in muse_created)
        moved = _put_in_order(run, doc, file, done) if file in rule_files else set()
        if not actions and not moved:
            continue
        empty = doc.kind == "text" and any(
            (a.entry.kind if a.entry else a.record.get("kind")) in ("global-block", "rules",
                                                                    "global-line")
            for a in actions)
        if removed_muse_settings:
            empty = True
        elif harness == "muse":
            empty = empty and not doc.data and any(
                a.record and a.record.get("created_file") for a in actions)
        elif harness == "grok" and Path(file).name == hook_files.GROK_FILE.name:
            empty = True
        elif isinstance(doc, antigravity_hooks.HooksFile):
            empty = _made_hooks_file(actions)
        copy = None
        if any(a.over for a in actions):
            def copy(path, now, harness=harness):
                keeper.copy(path, harness, now, say=say)
        try:
            problem = hz.write(doc, harness, keep, remove_empty=empty,
                               keep_copy=copy) if doc.changed else None
        except (hz.Refused, OSError) as exc:
            problem = str(exc)
            if isinstance(doc, TomlDoc):
                for a in actions:
                    a.op, a.reason = "stand", problem
        if problem:
            run.lines.append(problem)
            continue
        if isinstance(doc, TomlDoc):
            doc.written()
        if file in rule_files:
            _mark_partly(run, doc, file, done)
        _mark_hooks(run, file)
        _mark_muse_hooks(run, file)
        _mark_muse_servers(run, file)
        for a in actions:
            a.done = True
            say(_said(a))
        if line := _moved_line(harness, doc, file, others):
            say(line)
        if moved - {tuple(a.entry.key) for a in actions if a.entry is not None}:
            say(f"put loadout's permission rules for opencode in order ({file})")
    for a, lead in followers:
        a.done, a.written = lead.done, lead.written
    pi_expected = {(r.get("written") or {}).get("index") for r in data.get("entries", ())
                   if isinstance(r, dict) and r.get("harness") == "pi"
                   and isinstance(r.get("written"), dict)}
    pi_todo = [a for a in todo
               if (a.entry.harness if a.entry else (a.record or {}).get("harness")) == "pi"
               and (a.entry.kind if a.entry else (a.record or {}).get("kind")) == "pi-data"]
    _record(run, data, scope)
    try:
        pi_files.sync(data, {h for h in pi_expected if isinstance(h, str)},
                      force=run.pi_replace, keep=keep,
                      standing=(any(isinstance(r, dict) and r.get("harness") == "pi"
                                    and r.get("kind") == "pi-data"
                                    for r in data.get("entries", ()))
                                if pi_todo else None))
    except OSError as exc:
        run.lines.append(f"Loadout can't write Pi's extension ({exc}). Run moxi loadout "
                         "install again")
    try:
        if sections or wrote_rules:
            removed_muse = {a.record["item"].removeprefix("hook:") for a in todo
                            if a.op in ("end", "remove") and a.done and a.record
                            and a.record.get("harness") == "muse" and a.record.get("runner_hook")}
            hook_files.write_table(data, sections, removed_muse, wrote_rules=wrote_rules)
    except OSError as exc:
        _hook_table_error(run, exc)
    if scope.item is not None and scope.item[0] == "hook" and scope.covers(USER, *scope.item):
        _note_scoped_hook_overlap(run, scope.item[1], data["entries"])
    return _applied_rows(run, scope)


def _note_scoped_hook_overlap(run: Run, name: str, records: list) -> None:
    source = borrowed.source_file("grok", "hook")
    # Read the written file. A write that failed can leave the plan's document ahead of it.
    standing = _standing_claude_hooks(Run(), source, records)
    item = f"hook:{name}"
    carried = {shared.removeprefix("hook:") for shared, plain in _shared_hook_overlaps(standing)
               if plain == item and shared != item}
    if carried:
        run.notes.append(_hook_overlap_reason(sorted(carried)))


def _hook_table_error(run: Run, exc: OSError) -> None:
    run.hook_table_failed = True
    run.lines.append(f"Loadout can't update its hook table ({exc}). Run moxi loadout install again")


def _applied_rows(run: Run, scope) -> list[Row]:
    return [r for r, _ in _hook_table_rows(
        [a for a in run.actions if covers(scope, a) and _shown(a)]
    )] + [
        _with_borrowed(run, r) for r in run.rows if _row_covered(scope, r)]


def _todo(run: Run, scope) -> tuple[list[Action], list[tuple[Action, Action]]]:
    """The actions `apply` carries out in `scope`, and each follower with the action it
    takes its result from."""
    todo = [a for a in run.actions if covers(scope, a)
            and a.op in ("add", "update", "remove", "end", "ok")]
    # An action on an entry another item writes too follows that item's action; when
    # that item is out of scope, the first such action in scope is applied in its place.
    leading = {id(a) for a in todo if a.follows is None}
    stand_in: dict[int, Action] = {}
    followers: list[tuple[Action, Action]] = []
    for a in todo:
        if a.follows is None:
            continue
        if id(a.follows) in leading:
            followers.append((a, a.follows))
        elif id(a.follows) in stand_in:
            followers.append((a, stand_in[id(a.follows)]))
        else:
            stand_in[id(a.follows)] = a
    return [a for a in todo if a.follows is None or a in stand_in.values()], followers


def _row_covered(scope, r: Row) -> bool:
    if r.kind == "global":
        return scope.whole or scope.item == GLOBAL
    return scope.item != GLOBAL and scope.covers(USER, r.kind, r.name)


def _shown(a: Action) -> bool:
    return not ((a.op == "end" and a.entry is None) or (a.op == "stand" and not a.reason))


def _said(a: Action) -> str:
    where = a.where
    item = where.item if isinstance(where, Entry) else where.get("item")
    harness = where.harness if isinstance(where, Entry) else where.get("harness")
    file = where.file if isinstance(where, Entry) else where.get("file")
    verb = {"add": "wrote", "update": "updated", "remove": "removed"}[a.op]
    return f"{verb} {item.replace(':', ' ', 1)} for {harness} ({file})"


def _edit_all(doc, actions: list[Action], *, created_file: bool = False) -> bool:
    """Every action's edit. A dropped item's OpenCode rule isn't taken out where another
    item's is written in its place."""
    written = [a.entry.key for a in actions if a.entry is not None and a.op != "remove"
               and a.entry.kind == OPENCODE_RULE]
    if isinstance(doc, muse_servers.Settings) and doc.raw is None and actions:
        doc.data.update(muse_servers.SCHEMA)
    removed_rules = set()
    for a in actions:
        if a.op == "remove" and a.record.get("kind") == OPENCODE_RULE \
                and a.record.get("key") in written:
            continue
        if a.op == "remove" and a.record.get("runner_rules"):
            key = tuple(a.record["key"])
            if key in removed_rules:
                continue
            removed_rules.add(key)
        _edit(doc, a)
    if created_file and actions and muse_servers.only_schema(doc.data):
        doc.data.clear()
        return True
    return False


def _edit(doc, a: Action) -> None:
    e, r = a.entry, a.record
    kind = e.kind if e else r.get("kind")
    key = e.key if e else r.get("key")
    if r is not None and isinstance(doc, TomlDoc):
        doc.made_by(r)
    if kind in MEMBERS:
        if a.op == "add":
            _member_add(doc, kind, key)
        elif a.op == "remove":
            _member_remove(doc, kind, key)
        return
    if kind == "hook":
        hooks = doc.data
        for part in _hooks_root(doc):
            hooks = hooks.setdefault(part, {})
        old_key = a.drops if a.drops is not None else key
        groups = hooks.setdefault(old_key[0], [])
        old = a.replace if a.replace is not _MISSING else (r.get("written") if r else None)
        if old is not None and old in groups and a.op in ("update", "remove"):
            i = (len(groups) - 1 - groups[::-1].index(old)
                 if isinstance(doc, muse_servers.Settings) else groups.index(old))
            if a.op == "remove" or old_key[0] != key[0]:
                groups.pop(i)
            else:
                groups[i] = e.value
            if a.op == "update" and old_key[0] != key[0]:
                hooks.setdefault(key[0], []).append(e.value)
        elif a.op in ("add", "update"):
            hooks.setdefault(key[0], []).append(e.value)
        if not groups:
            _prune(doc, [*_hooks_root(doc), old_key[0]])
        return
    if a.op == "remove":
        separator = r.get("separator", "") if (
            kind == "global-block" and r.get("harness") == "muse") else None
        _delete(doc, kind, key, separator=separator)
        if kind == muse_servers.KIND and r.get("keeps_empty_mcp"):
            doc.data.setdefault(muse_servers.SERVERS_KEY, {})
    else:
        _set(doc, kind, key, e.value)
    if a.drops is not None:
        _delete(doc, kind, a.drops)


def _cli(a: Action, run: Run, keep: int, say, keeper) -> None:
    """An MCP server through its harness's CLI: remove, then add; read back. An action
    marked `over` keeps the file under `displaced/` before the CLI runs; a copy that
    can't be made stops it."""
    from moxi import proc

    e, r = a.entry, a.record
    harness = e.harness if e else r.get("harness")
    file = Path(e.file if e else r.get("file"))
    name = (e.key if e else r.get("key"))[-1]
    exe = shutil.which(harness)
    try:
        if file.exists():
            now = file.read_bytes()
            if a.over:
                try:
                    keeper.copy(file, harness, now, say=say)
                except OSError as exc:
                    run.lines.append(f"{harness} mcp {name}: a copy of {file} couldn't be "
                                     f"kept ({exc.strerror or exc}), so it was not written")
                    return
            hz.backup(file, harness, now, keep)
        steps = []
        if a.op in ("update", "remove"):
            steps.append([exe, "mcp", "remove"] + (["--scope", "user"] if harness ==
                                                   "claude" else []) + [name])
        if a.op in ("add", "update"):
            steps.append(_add_argv(exe, harness, name, e.sent))
        for argv in steps:
            done = proc.run(argv, timeout_s=CLI_SECONDS, stdin_data=None,
                            env=_cli_env(harness, file))
            if done.returncode != 0 and argv[2] in ("add", "add-json"):
                text = (done.stderr or b"").decode("utf-8", "replace").strip()
                raise RuntimeError(text.splitlines()[-1] if text else
                                   f"exit {done.returncode}")
    except Exception as exc:  # noqa: BLE001 - one server's failure is its own row
        run.lines.append(f"{harness} mcp {name}: {exc}")
        return
    try:
        view = _mcp_view(file)
        found = _get(view, "mcp", e.key if e else r.get("key"))
    except hz.Refused as exc:
        run.lines.append(f"{harness} mcp {name}: {exc}")
        return
    if a.op == "remove":
        if found is not _MISSING:
            run.lines.append(f"{harness} mcp {name}: still in {file} after mcp remove")
            return
    else:
        a.written = found
        if a.written is _MISSING:
            run.lines.append(f"{harness} mcp {name}: not found in {file} after the write")
            return
    a.done = True
    say(_said(a))


def _cli_env(harness: str, file: Path) -> dict | None:
    """The environment in which `harness`'s CLI works on `file`, which may be of an account
    no longer in use; None, this process's, for the one in use now."""
    from moxi import harnesses

    if file in hz.entry_files(harness):
        return None
    own_dir_env = harnesses.built_in()[harness].own_dir_env
    bare = {k: v for k, v in os.environ.items() if k != own_dir_env}
    return bare if file in hz.entry_files(harness, bare) \
        else {**bare, own_dir_env: str(file.parent)}


def mcp_there(record: dict) -> bool | None:
    """Whether the MCP server `record` names is in its file now; None when the file
    can't be read."""
    file = Path(record.get("file", ""))
    try:
        view = _mcp_view(file)
    except hz.Refused:
        return None
    return _get(view, "mcp", record.get("key") or []) is not _MISSING


def _add_argv(exe, harness, name, sent) -> list[str]:
    if harness == "claude":
        return [exe, "mcp", "add-json", "--scope", "user", name, json.dumps(sent)]
    argv = [exe, "mcp", "add", name]
    if "url" in sent:
        return argv + ["--url", sent["url"]]
    for k, v in sent.get("env", {}).items():
        argv += ["--env", f"{k}={v}"]
    return argv + ["--", sent["command"], *sent.get("args", ())]


def _made_hooks_file(actions: list[Action]) -> bool:
    """Whether loadout made the Antigravity hooks file these actions edit."""
    return any(a.record and a.record.get("created_file") for a in actions)


def _created_muse_settings(run: Run) -> set[str]:
    return {a.record["file"] for a in run.actions if a.record
            and a.record.get("harness") == "muse"
            and a.record.get("kind") in ("hook", muse_servers.KIND)
            and a.record.get("created_file")}


def _record(run: Run, data: dict, scope) -> None:
    """The ledger's `entries` after the run: a record per entry written, kept or taken,
    none for one removed or ended. Actions not applied keep their records as they were,
    and so do the records another part of loadout keeps (its ignore files)."""
    out = [r for r in data.get("entries", []) if isinstance(r, dict)
           and r.get("kind") in KEPT_ELSEWHERE]
    shared = []
    for a in run.actions:
        e, r = a.entry, a.record
        if not (a.done and covers(scope, a)):
            if r is not None:
                out.append(r)
            continue
        if a.shared:
            shared.append(r)
            continue
        if a.op in ("remove", "end") or e is None:
            continue
        written = a.written if e.kind == "mcp" else e.value
        if e.kind == "mcp" and a.op == "ok":
            written = r.get("written") if r else _get(run.docs[e.file], "mcp", e.key)
        rec = {"item": e.item, "harness": e.harness, "file": e.file, "kind": e.kind,
               "key": e.key, "written": written,
               "prior": bool(a.prior) if a.op == "ok" or a.keeps_prior else False}
        if e.kind == "mcp":
            rec["sent"] = e.sent
        if e.runner_hook is not None:
            rec["runner_hook"] = e.runner_hook
        if e.runner_rules:
            rec["runner_rules"] = e.runner_rules
        if isinstance(run.docs.get(e.file), antigravity_hooks.HooksFile) and (
                run.docs[e.file].raw is None or (r and r.get("created_file")) or (
                    r is None and e.runner_hook is not None and hook_files.installed_line(
                        antigravity_hooks.HARNESS, e.ident()[1]).get("created_file"))):
            rec["created_file"] = True
        if e.harness == "muse" and e.kind == "global-block":
            doc = run.docs[e.file]
            if doc.raw is None or (r and r.get("created_file")):
                rec["created_file"] = True
            before = (doc.raw or b"").decode("utf-8", "surrogateescape")
            rec["separator"] = (_block_separator(before) if _block(before) is None
                                else (r or {}).get("separator", ""))
        out.append(rec)
    # A dropped item's record of an entry another item still wants goes once that item
    # holds a record of it, so the entry is never left with none (the next run would
    # take it for the user's).
    # An entry the run rewrote under its present key needs no record of the older one.
    where = ("file", "kind", "key", "written")
    dropped = [a.drops for a in run.actions
               if a.drops is not None and a.done and covers(scope, a)]
    for r in shared:
        if r.get("key") not in dropped and not any(x is not r and all(x.get(k) == r.get(k) for k in where) for x in out):
            out.append(r)
    # A rule written for OpenCode ends every record of its key that says otherwise, so what
    # the user later makes of it is never taken for loadout's.
    wrote = [a.entry for a in run.actions if a.done and a.op in ("add", "update")
             and covers(scope, a) and a.entry.kind == OPENCODE_RULE]
    data["entries"] = [r for r in out if not any(
        _locates(r, e) and r.get("written") != e.value for e in wrote)]
    created = _created_muse_settings(run) | {
        a.entry.file for a in run.actions
        if a.entry is not None and isinstance(run.docs.get(a.entry.file), muse_servers.Settings)
        and a.done
        and a.op in ("add", "update") and run.docs[a.entry.file].raw is None}
    created.update(a.entry.file for a in run.actions
                   if a.entry is not None and a.entry.harness == "muse"
                   and (a.entry.runner_hook is not None or a.entry.runner_rules)
                   and a.done and not a.record
                   and hook_files.muse_pending(
                       muse_calls.RULES_HOOK if a.entry.runner_rules else a.entry.ident()[1],
                       a.entry.file).get("created_file"))
    muse_records = [a.record for a in run.actions if a.record
                    and a.record.get("kind") == muse_servers.KIND]
    known = {r["file"] for r in muse_records}
    keeps_empty = {r["file"] for r in muse_records if r.get("keeps_empty_mcp")} | {
        file for file, doc in run.docs.items()
        if file not in known and isinstance(doc, muse_servers.Settings) and doc.had_servers}
    for rec in data["entries"]:
        if isinstance(run.docs.get(rec.get("file")), muse_servers.Settings):
            if rec.get("file") in created:
                rec["created_file"] = True
            if rec.get("kind") == muse_servers.KIND and rec.get("file") in keeps_empty:
                rec["keeps_empty_mcp"] = True
    made = {rec.get("file") for rec in data["entries"] if rec.get("created_file")
            and isinstance(run.docs.get(rec.get("file")), antigravity_hooks.HooksFile)}
    for rec in data["entries"]:
        if rec.get("file") in made and rec.get("kind") == "hook":
            rec["created_file"] = True
    for file, doc in run.docs.items():
        if isinstance(doc, TomlDoc):
            for a in run.actions:
                if a.record is not None and a.record.get("file") == file:
                    doc.made_by(a.record)
            doc.mark([r for r in data["entries"] if r.get("file") == file])


# -- what a run would write, shown --------------------------------------------------------

#: The kinds of a global file's entries.
GLOBAL_KINDS = ("global-line", "global-block", "instructions")


def preview(run: Run, scope=None, *, files=None) -> dict[str, tuple[bytes, bytes]]:
    """What applying `run` in `scope` would make of each harness file, `{file: (now,
    then)}`, worked out as `apply` works it: each action it would carry out there, through
    `_edit`, on a copy of the planned file. Reads, writes nothing. `then` is `now` for a
    file nothing changes (`apply` leaves it unwritten) and empty for a text file left
    empty (`apply` removes it). A file is shown when an action of the run is there: with
    `files`, each file it names; else each global file. An MCP server its harness's CLI
    writes is never shown here (`server_entry`). `scope` is the one `run` was planned for,
    a whole run's when not given."""
    import copy

    todo, followers = _todo(run, Scope() if scope is None else scope)
    edits = {id(a) for a in todo if a.op in ("add", "update", "remove")}
    done = {id(a) for a in todo} | {id(a) for a, _ in followers}
    out: dict = {}
    by_file: dict[str, list[Action]] = {}
    for a in run.actions:
        kind = a.entry.kind if a.entry else a.record.get("kind")
        file = a.entry.file if a.entry else a.record.get("file")
        if kind == "mcp" or (kind not in GLOBAL_KINDS if files is None else file not in files):
            continue
        doc = run.docs.get(file)
        if doc is None:
            continue
        if file not in out:
            out[file] = (doc.raw or b"", copy.deepcopy(doc))
        if id(a) in edits:
            by_file.setdefault(file, []).append(a)
    touched, rule_files = set(by_file), _rule_files(run)
    removed_muse_settings = set()
    muse_created = _created_muse_settings(run)
    for file, (_, doc) in out.items():
        if _edit_all(doc, by_file.get(file, []), created_file=file in muse_created):
            removed_muse_settings.add(file)
        if file in rule_files and _put_in_order(run, doc, file, done):
            touched.add(file)
    shown = {}
    for f, (now, d) in out.items():
        if f not in touched or not d.changed:
            shown[f] = (now, now)
        else:
            try:
                removes_empty = d.kind == "text" and d.empty and any(
                    (a.entry.harness if a.entry else a.record.get("harness")) != "muse"
                    for a in by_file.get(f, ()))
                removes_grok = d.empty and (Path(f).name == hook_files.GROK_FILE.name or (
                    isinstance(d, antigravity_hooks.HooksFile)
                    and _made_hooks_file(by_file.get(f, []))))
                shown[f] = (now, b"" if removes_empty or removes_grok or f in removed_muse_settings
                            else d.dumps())
            except hz.Refused:   # `apply` leaves the file as it stands
                shown[f] = (now, now)
    return shown


def server_entry(run: Run, a: Action) -> tuple[object, object]:
    """An MCP server its harness's CLI writes, as `(found, sent)`: its entry as found in
    the file the plan read (None when absent), and as `a` would send it (None for a
    removal). Its file's bytes can't be known before the CLI writes."""
    where = a.where
    get = (lambda k: getattr(where, k)) if isinstance(where, Entry) else where.get
    doc = _doc(run, get("file") or "", "mcp")
    found = _MISSING if doc is None else _get(doc, "mcp", get("key") or [])
    sent = a.entry.sent if a.entry is not None and a.op != "remove" else None
    return (None if found is _MISSING else found), sent


def named_by(text: str, a: Action) -> bool:
    """Whether `--replace text` names `a`'s entry. Reads only."""
    where = a.where
    item = where.item if isinstance(where, Entry) else str(where.get("item"))
    harness = where.harness if isinstance(where, Entry) else where.get("harness")
    kind, _, name = item.partition(":")
    return _claimed({text: False}, (kind, name), harness)


__all__ = ["Entry", "Action", "Run", "wanted", "plan", "rows", "sourced_rows", "row",
           "covers", "apply",
           "shortfall_notes",
           "preview", "server_entry", "named_by", "GLOBAL_KINDS", "CLI_SECONDS"]
