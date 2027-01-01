"""`install` and `status`: the manifest planned whole, the steps in scope applied.

`install` runs, under `install.lock` (60 s, else exit 75) and then the core lock, and
first refuses, changing nothing, while the manifest isn't there and loadout holds what it
placed (`moxi_loadout.ledger.missing_manifest`):

1. take every module's own skill placements over (`moxi_loadout.adoption.take`), writing
   them into the manifest, and record them in loadout's ledger;
2. read the manifest, the settings and the ledger, and build the whole plan
   (`moxi_loadout.planner`);
3. write the generated agent and global files of the wants in scope (a generated global
   file edited by hand that `--replace` names is backed up first; a `--replace` of the
   global file in a run scoped with `--user` or `--project` is refused, since that run
   never writes the global file);
4. plan through the core placer and apply the steps in scope: each `add`, `update` and
   `keep`; each `remove` whose record names a section in scope (a `remove` with no record
   only in an unscoped run in which every section resolved); a refusal `--replace` names,
   a link of loadout's own under the folder the last install read, or a placement of
   loadout's edited where it stands that holds what its source holds now (`stale`, see
   `moxi_loadout.planner`), each moved aside under `displaced/` first, but never an
   occupant git tracks, which `--replace` refuses, since untracking it is a commit in
   that repo; a module skill
   nobody has placed, as its module, then taken over seeded, and so is one whose
   occupant `--replace` names (moved aside as the module), so loadout never holds a
   module's skill the module didn't hand over;
   before anything is placed, the would-commit check (`moxi_loadout.ignores`): loadout's
   ignore file written first where it covers a target, and a target git would still
   commit left out with its line; after, loadout's ignore files brought into line with
   what it holds;
5. write the harness entries (`moxi_loadout.entries`): hooks, permission rules, MCP
   servers and the managed global file, CLI-backed MCP servers first, then each harness
   file once, and the ledger with their records straight after, `SIGINT` and `SIGTERM`
   deferred across both;
6. write loadout's ledger: a record per placement made or kept and per entry written or
   kept, none for one removed; then delete each generated agent or global file nothing
   uses any more, unless it was edited by hand (a note names it);
7. with repo installed and the folder in a git work tree, register the two git hook
   pieces there while `reinstall_on_commit` is on, or remove them while it is off
   (`moxi_loadout.repo_link`); a failure is a line, not an exit code.

A clean install of the whole manifest (exit 0) clears the git hook's doctor record of a
failed reinstall.

Locks are always taken in one order: `install.lock`, the core lock, the manifest's.

`status` builds the same plan and applies nothing; it takes no lock. `install --dry-run`
is `status` over the run's scope. While the manifest isn't there and loadout holds what
it placed, `status` leads with the refusal's lines, each row install would take out
says so, and `install --dry-run` exits 3.

Both warn when OpenCode would read Claude's text (`opencode_reads_claude`): OpenCode
reads `~/.claude/CLAUDE.md` while its own `AGENTS.md` is absent, so while loadout's
block isn't there and Claude's file brings in Claude's part, OpenCode reads that part.
`status` reads the file as an install would leave it, `install` as it left it.

Exit codes: `status` 0 when every item is `ok` or `off`, else 1. `install` 0 when every
item in scope is `ok` or `off` afterwards; 1 an error (a bad source, a failed write, a
state still missing after the write); 3 refused (`blocked`, `modified` or `would-commit`
left, a `--replace` that names nothing refused, a `--replace` of the global file in a
scoped run, a project section refused, the manifest not there while loadout holds what
it placed); 75 a lock held past its wait, or projects busy.
1 wins over 3, 3 over 75. A refusal outside the scope is a line, not a code.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import times
from moxi.exit import ERROR, REFUSED, TEMPFAIL

from moxi_loadout import (adoption, borrowed, codex_skills, displaced, entries, globalfile,
                          grok_global, homes, ignores, ledger, planner, presence, repo_link,
                          stores, takes)
from moxi_loadout import harness as hz
from moxi_loadout import strays as strays_mod
from moxi_loadout.manifest import USER, ManifestError, parse_id
from moxi_loadout.planner import FINE, Row, Scope

#: How long install waits for another loadout install, in seconds.
INSTALL_WAIT = 60.0
#: How long install waits for a `moxi install` or `moxi uninstall` that holds the core
#: lock (it may be installing packages), in seconds.
CORE_WAIT = 600.0
#: The line status lists the strays under.
STRAYS_HEADING = "not loadout's:"
#: What status's line about a failed automatic reinstall says to run.
REINSTALL_FIX = "moxi doctor loadout"
#: How the note naming targets the would-commit check had no time for starts.
SKIPPED = "the would-commit check skipped"


@dataclass
class Outcome:
    """What a run came to: its `rows` (every want for `status`, those in scope for
    `install`), the `lines` said on the way, `notes`, the exit `code`, and what it `kept`
    under the core's `displaced/` folder (`moxi_loadout.displaced`; none for `status`).
    `status` also gives the generated agent and global files nothing uses (`orphans`, see
    `orphans`), and the git hook's record of a failed reinstall while it stands
    (`reinstall_failed`, `{at, text}`), whose line its text puts first, and the entries of
    the harness folders it places into that no placement holds (`strays`,
    `moxi_loadout.strays`), which its text lists after the rows under `not loadout's`, as
    information: they change no exit code. `status` of the whole manifest or of the user
    section also gives the skills Codex brings itself (`codex_skills`,
    `moxi_loadout.codex_skills`), in `--json` only: they are Codex's, not a want or a
    stray, and change no exit code. `install --dry-run` is `status` over its scope and
    gives all of these as `status` does; an install that writes gives none of them
    (`reinstall_failed` None)."""

    rows: list[Row] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    code: int = 0
    orphans: list[tuple[str, str]] = field(default_factory=list)
    #: The global file's notes and warns, `(level, line)`, for the doctor's global row.
    global_lines: list[tuple[str, str]] = field(default_factory=list)
    #: Each copy the run kept, `{target, copy, how, id, back}` (`displaced.Keeper`).
    kept: list[dict] = field(default_factory=list)
    reinstall_failed: dict | None = None
    strays: list = field(default_factory=list)
    codex_skills: list = field(default_factory=list)

    def as_json(self) -> dict:
        counts: dict[str, int] = {}
        for r in self.rows:
            counts[r.state] = counts.get(r.state, 0) + 1
        return {"rows": [r.as_json() for r in self.rows], "lines": self.lines,
                "notes": self.notes, "counts": counts, "exit": self.code, "kept": self.kept,
                "reinstall_failed": self.reinstall_failed,
                "strays": [s.as_json() for s in self.strays],
                "codex_skills": [s.as_json() for s in self.codex_skills]}

    def text(self, *, ok_reasons: bool = False) -> list[str]:
        """The run's lines as printed: a row for each item that is not `ok`, and with
        `ok_reasons` (plain `status`) for each `ok` one that carries a reason too."""
        out = [] if self.reinstall_failed is None else [
            f"The last automatic reinstall failed "
            f"({times.moment(self.reinstall_failed['at'])}): "
            f"run {REINSTALL_FIX}"]
        out += self.lines
        out += [r.line() for r in self.rows if r.state != "ok" or (ok_reasons and r.reason)]
        if self.strays:
            out.append(STRAYS_HEADING)
            out += [f"  {s.path}" for s in self.strays]
        out += [f"note: {n}" for n in self.notes]
        if self.code and self.lines and not self.rows:
            return out  # it stopped before it had rows; a count would read as an empty manifest
        counts: dict[str, int] = {}
        for r in self.rows:
            counts[r.state] = counts.get(r.state, 0) + 1
        out.append("loadout: " + (", ".join(f"{counts[s]} {s}" for s in planner.STATES
                                            if counts.get(s)) or "nothing listed"))
        return out


# -- status ---------------------------------------------------------------------------------

@dataclass
class Status:
    """A `status` run whole: the `plan` it built, the entries `run` it planned, and the
    `outcome` it gives. The page's view reads all three, so its rows are `status`'s."""

    plan: planner.Plan
    run: entries.Run
    outcome: Outcome
    #: What each of the outcome's rows was read from, in its order: `("want", want)`,
    #: `("removal", step)`, `("entry", action)` (the action None for an entry row the run
    #: states without one) or `("ignore", None)`.
    sources: list[tuple[str, object]] = field(default_factory=list)


def status(scope: Scope = Scope(), *, loadout_dir=None, resolver=planner.resolve_key,
           git: ignores.Git | None = None, git_seconds: float | None = None) -> Outcome:
    """Every item's state; the scope filters the rows. Takes no lock, writes nothing.
    When this process would read or write elsewhere than the user's last run in a
    terminal did (`moxi_loadout.homes`), a note says so; it changes neither the rows nor
    the code.
    `git` runs the would-commit check's git calls (a fresh `ignores.Git` when None).
    `git_seconds` is how long the core placer's tracked check may give git in all (the
    placer's own 10 seconds a call when None)."""
    return status_plan(scope, loadout_dir=loadout_dir, resolver=resolver, git=git,
                       git_seconds=git_seconds).outcome


def status_plan(scope: Scope = Scope(), *, loadout_dir=None, resolver=planner.resolve_key,
                git: ignores.Git | None = None,
                git_seconds: float | None = None) -> Status:
    """`status` with the plan and the entries run its outcome came from; the arguments
    are `status`'s."""
    plan, run = _plan(loadout_dir, resolver, git_seconds, scope)
    git = ignores.Git() if git is None else git
    notes = _check_placed(plan, git)
    for level, line in opencode_reads_claude(plan, run, after=False):
        run.global_lines.append((level, line))
        run.lines.append(line)
    sourced = ([(r, ("want" if isinstance(src, planner.Want) else "removal", src))
                for r, src in planner.sourced_rows(plan)]
               + [(r, ("entry", a)) for r, a in entries.sourced_rows(run)]
               + [(r, ("ignore", None)) for r in _ignore_rows(plan.ledger)])
    sourced = [(r, src) for r, src in sourced if _shown(scope, r)]
    gone = ledger.missing_manifest(plan.manifest.path, plan.ledger)
    if gone:
        sourced = [(_left(r, plan.manifest.path) if _removal(src) else r, src)
                   for r, src in sourced]
    if scope.covers(USER, "global", "global"):
        sourced = _grok_global_row(plan, sourced)
        sourced = [(_muse_global_row(r, plan.manifest.global_file), src) for r, src in sourced]
        sourced = [(_antigravity_global_row(r), src) for r, src in sourced]
        if any(r.harness == "muse" and r.kind == "global"
               and r.state == "missing" for r, _ in sourced):
            if fallback := _muse_personal_fallback(plan.ledger):
                line = _muse_global_warning(fallback)
                run.global_lines.append(("warn", line))
                run.lines.append(line)
    blocks = planner.muse_agent_blocks(plan)
    sourced = [(_muse_agent_row(r, blocks), src) for r, src in sourced]
    rows = _hidden_ok(plan, _borrowed_off(plan, [planner.read_project_skill(plan, r) for r, _ in sourced]))
    code = 0 if all(r.state in FINE for r in rows) else ERROR
    if not any((r.state, r.kind, r.harness) == ("stale", "permissions", "opencode")
               for r in rows):
        notes += run.unordered   # a scoped run, whose rows don't say it
    notes += entries.shortfall_notes(run, scope)
    differ = homes.note()
    if differ is not None:
        notes.append(differ)
    outcome = Outcome(rows, gone + list(plan.lines) + run.lines,
                      list(dict.fromkeys(plan.notes + run.notes + notes)),
                      code, orphans(plan, plan.ledger), run.global_lines,
                      reinstall_failed=reinstall_failed(),
                      strays=[s for s in strays_mod.find(plan, git)
                              if _stray_shown(scope, s)],
                      codex_skills=codex_skills.find() if _user_shown(scope) else [])
    return Status(plan, run, outcome, [src for _, src in sourced])


def _muse_agent_row(r: Row, blocks: dict[tuple[str, str], str]) -> Row:
    if r.harness == "muse" and r.kind == "agent" and r.state not in ("blocked", "off"):
        if reason := blocks.get((r.scope, r.name)):
            return replace(r, state="blocked", reason=reason, code=REFUSED,
                           replaceable=False, mendable=False)
    return r


def _borrowed_off(plan: planner.Plan, rows: list[Row]) -> list[Row]:
    """Explain which skills, agents, rules and servers are still read on off rows."""
    records = [r for r in plan.ledger.get("entries", []) if isinstance(r, dict)]
    fields_by_file: dict[Path, dict] = {}
    out = []
    for r in rows:
        takes_row = takes.ROWS.get(r.harness)
        if r.state != "off" or takes_row is None or r.kind not in takes_row.borrows \
                or r.kind in ("global", "hook"):
            out.append(r)
            continue
        reasons = []
        if r.kind in ("agent", "skill"):
            root = plan.roots.get(r.scope)
            if root is not None or r.scope == USER:
                reasons = borrowed.file_reasons(r.harness, r.kind, r.name,
                                                root=Path(root) if root is not None else None,
                                                fields_by_file=fields_by_file)
        elif r.scope == USER:
            reasons = entries.borrowed_reasons(r, records)
        if reasons:
            r = replace(r, reason=f"{r.reason}. {' '.join(reasons)}", borrowed=True)
        out.append(r)
    return out


def _hidden_ok(plan: planner.Plan, rows: list[Row]) -> list[Row]:
    """Say on an ok skill or agent row for Grok which line of Grok's config.toml hides it,
    and on the user's row in which project a file Grok borrows there takes its name first.
    Nothing is said while Grok's config.toml can't be read."""
    config: list[Mapping | None] = []
    fields_by_file: dict[Path, dict] = {}
    out = []
    for r in rows:
        if r.harness == "grok" and r.state == "ok" and r.kind in ("agent", "skill"):
            if not config:
                config.append(borrowed.read_config("grok"))
            said = _grok_ok_reasons(plan, r, config[0], fields_by_file)
            if said:
                r = replace(r, reason=" ".join([f"{r.reason}." if r.reason else "", *said]).strip())
        out.append(r)
    return out


def _grok_ok_reasons(plan: planner.Plan, r: Row, config: Mapping | None,
                     fields_by_file: dict[Path, dict]) -> list[str]:
    if config is None:
        return []
    hidden = _grok_switch(r.kind, r.name, config)
    if hidden or r.scope != USER:
        return [hidden] if hidden else []
    own = Path(r.target) if r.target else None
    said = [borrowed.grok_project_reason(r.kind, r.name, config, project=project,
                                         root=Path(root), own=own, fields_by_file=fields_by_file)
            for project, root in plan.roots.items()]
    return [text for text in said if text]


def _grok_switch(kind: str, name: str, config: Mapping) -> str:
    """The sentence on the line of Grok's own that hides the item named, or no text."""
    if kind == "skill":
        skills = config.get("skills")
        disabled = skills.get("disabled") if isinstance(skills, Mapping) else None
        if isinstance(disabled, list) and name in disabled:
            return (f"Grok's own switch hides this skill: {json.dumps(name)} is in disabled "
                    "under [skills] in Grok's config.toml. Remove the name there to let Grok "
                    "read the skill.")
        return ""
    subagents = config.get("subagents")
    toggle = subagents.get("toggle") if isinstance(subagents, Mapping) else None
    if isinstance(toggle, Mapping) and toggle.get(name) is False:
        return (f"Grok's own switch hides this agent: {json.dumps(name)} = false under "
                "[subagents.toggle] in Grok's config.toml. Remove that line to let Grok run "
                "the agent.")
    return ""


def _removal(src: tuple[str, object]) -> bool:
    """Whether a row read from `src` is a placement or an entry an install would take
    out."""
    kind, what = src
    if kind == "removal":
        return True
    return kind == "entry" and what is not None and what.entry is None \
        and what.op == "remove" and not what.done


def _grok_global_row(plan, sourced):
    """One global row for Grok's current files, including any pending removal there."""
    from moxi.place import target_key

    source = plan.manifest.global_file
    if (source is None or plan.manifest.global_mode == "off"
            or "grok" not in plan.harnesses or "grok" in plan.absent):
        return sourced
    reading = grok_global.reading(source)
    targets = {target_key(path) for path in (reading.claude, reading.grok) if path is not None}
    here = [(r, src) for r, src in sourced if r.kind == "global" and r.harness == "grok"
            and (r.state == "bad-source" or r.target is None or target_key(r.target) in targets)]
    if not here and not reading.borrows:
        return sourced
    default = Row(USER, "global", "global", "grok", "ok")
    base, origin = min(here, key=lambda pair: (pair[0].state in FINE, _removal(pair[1])),
                       default=(default, ("entry", None)))
    if_absent = plan.manifest.global_mode == "if-absent"
    import_dir = hz.global_file("claude").parent if if_absent else Path(source).parent
    row = reading.row(base, import_dir=import_dir, if_absent=if_absent)
    return [(r, src) for r, src in sourced if (r, src) not in here] + [(row, origin)]


def _left(r: Row, path) -> Row:
    """Row `r` of a removal while the manifest at `path` isn't there: install leaves it."""
    return replace(r, reason=ledger.missing_reason(path))


def _stray_shown(scope: Scope, stray) -> bool:
    """Whether status in `scope` lists `stray`: every one for a whole status, those of
    the named sections for a scoped one, none for one item's."""
    if scope.item is not None:
        return False
    named = scope.sections()
    return named is None or stray.section in named


def _user_shown(scope: Scope) -> bool:
    """Whether status in `scope` covers the user section, whose home Codex's own skills
    are in: a whole status and one naming the user section do, one item's doesn't."""
    if scope.item is not None:
        return False
    named = scope.sections()
    return named is None or USER in named


def reinstall_failed() -> dict | None:
    """The git hook's doctor record of a failed or timed-out reinstall, `{at, text}`, or
    None while there is none (or the records can't be read)."""
    import json

    from moxi import doctor, paths

    from moxi_loadout.gitpiece import RECORD_KEY, RECORD_MODULE

    path = paths.Layout(RECORD_MODULE).state_dir() / doctor.RECORDS_FILE
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    found = held.get(RECORD_KEY) if isinstance(held, dict) else None
    if not isinstance(found, dict):
        return None
    return {"at": str(found.get("at") or "an unknown time"), "text": str(found.get("text", ""))}


def opencode_reads_claude(plan: planner.Plan, run: entries.Run, *,
                          after: bool) -> list[tuple[str, str]]:
    """The warn, as `(level, line)`, when OpenCode reads Claude's part through its
    fallback, else none. It holds when Claude's file is `~/.claude/CLAUDE.md` (under the
    home folder, not `CLAUDE_CONFIG_DIR`) and brings in Claude's part (`managed`: its part
    line is wanted; `if-absent`: it is loadout's placement of the generated file), and
    OpenCode's home folder exists while its `AGENTS.md` doesn't, a dangling link counted
    absent as OpenCode reads it. With `after` false, a file the run would write counts as
    there. The line names why the block isn't there and the fixes."""
    from moxi_loadout import globalfile

    found = plan.manifest
    mode, source = found.global_mode, found.global_file
    if mode not in ("managed", "if-absent") or source is None:
        return []
    if mode == "managed":
        brings = run.claude_part
    else:
        brings = any(w.kind == planner.GLOBAL_KIND and w.harness == "claude"
                     and w.generated is not None and w.state is None for w in plan.wants)
    try:
        user_home = hz._home(None)
    except LookupError:
        return []
    claude, target = hz.global_file("claude"), hz.global_file("opencode")
    if not brings or os.path.abspath(claude) != os.path.abspath(
            user_home / ".claude" / "CLAUDE.md"):
        return []
    if not hz.opencode_home().is_dir() or os.path.exists(target):
        return []
    theirs = [r for r in planner.rows(plan) + entries.rows(run)
              if r.kind == "global" and r.harness == "opencode"]
    if not after and any(r.state == "missing" for r in theirs):
        return []
    why = next((r.reason for r in theirs if r.state not in FINE + ("missing",)
                and r.reason), None)
    if why is None:
        why = ("OpenCode has no row in the core's harness table" if not theirs
               else "loadout hasn't written it")
    part = globalfile.part_path(source, "claude")
    return [("warn", f"OpenCode reads {claude}, which brings in Claude's part {part}, "
             f"because loadout's block isn't in {target}: {why}; correct that, or set "
             "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT=1 for OpenCode")]


def _muse_global_row(row: Row, source: Path | None) -> Row:
    """Describe limits of the installed Muse global file."""
    if row.harness != "muse" or row.kind != "global" or row.state != "ok" or source is None:
        return row
    try:
        text = Path(row.target).read_bytes().decode("utf-8")
    except FileNotFoundError:
        return row
    except (OSError, UnicodeDecodeError):
        return replace(row, state="partly", reason=f"Loadout can't read {row.target} as UTF-8")
    reasons = [globalfile.muse_trim(text)]
    for path in globalfile.reads(source, "muse") if not row.reason else ():
        try:
            if grok_global.has_import(globalfile.read(path), path.parent):
                reasons.append(f"Muse leaves @ imports in {path.name} as text")
        except (OSError, UnicodeDecodeError):
            continue
    reason = ". ".join(filter(None, reasons))
    return replace(row, state="partly", reason=". ".join(filter(None, (row.reason, reason)))) \
        if reason else row


def _antigravity_global_row(row: Row) -> Row:
    """An Antigravity global row is `partly` when its file is past what Antigravity reads
    of it (`globalfile.antigravity_cut`)."""
    if row.harness != "antigravity" or row.kind != "global" or row.state != "ok":
        return row
    try:
        size_bytes = len(Path(row.target).read_bytes())
    except OSError:
        return row
    reason = globalfile.antigravity_cut(size_bytes)
    return replace(row, state="partly", reason=". ".join(filter(None, (row.reason, reason)))) \
        if reason else row


def _muse_personal_fallback(data: dict) -> Path | None:
    """The first file Muse reads without AGENTS.md, if it holds personal text."""
    from moxi import place

    target = hz.global_file("muse")
    if target.exists():
        return None
    candidates = [target.with_name("CLAUDE.md")]
    candidates.extend(hz.global_file("codex") if rule.owner == "codex"
                      else hz._home(None) / rule.path.removeprefix("~/")
                      for rule in borrowed.sources("muse", "global"))
    fallback = next((path for path in candidates if path.is_file()), None)
    if fallback is None:
        return None
    key = place.target_key(fallback)
    if any(str(p.path) == key and p.state != "modified" for p in place.status(planner.OWNER)):
        return None
    try:
        text = globalfile.read(fallback)
    except (OSError, UnicodeDecodeError):
        return None
    lines = set()
    for record in data.get("entries", ()):
        if record.get("file") != str(fallback) or record.get("prior"):
            continue
        written = record.get("written")
        if record.get("kind") == "global-line":
            lines.add(written)
        elif record.get("kind") == "global-block" and isinstance(written, str):
            text = text.replace(written.replace("\r\n", "\n"), "", 1)
    return fallback if any(line.strip() and line not in lines for line in text.splitlines()) else None


def _muse_global_warning(fallback: Path) -> str:
    return f"Muse stops reading your text in {fallback} once {hz.global_file('muse')} is in place"


def _check_placed(plan: planner.Plan, git: ignores.Git) -> list[str]:
    """The would-commit check over every target the plan places or keeps, for `status`:
    a target git would commit reads `would-commit`; so does a placement already made
    that nothing ignores, which the next install covers with loadout's ignore file."""
    wants = [w for w in plan.wants if planner.places(w)]
    verdicts = ignores.check([str(w.step.target) for w in wants], git)
    skipped = []
    for w in wants:
        v = verdicts.get(str(w.step.target))
        if v is None:
            continue
        if v.state == "would-commit":
            w.commit = v.line
        elif v.state == "needs" and w.step.action == "keep":
            w.commit = (f"git would commit it; install writes "
                        f"{os.path.join(v.target_dir, ignores.IGNORE)}")
            w.ignores = True
        elif v.state == "unchecked":
            skipped.append(v.line)
    if not skipped:
        return []
    return [f"{SKIPPED} {len(skipped)} target"
            f"{'s' * (len(skipped) != 1)}: {skipped[0]}"]


def _ignore_rows(data: dict) -> list[Row]:
    """A row for each of loadout's ignore files edited since loadout wrote it."""
    return [Row(section, "ignore", path, "*", "modified", why, path, REFUSED)
            for path, section, why in ignores.problems(data)]


def _shown(scope: Scope, r: Row) -> bool:
    return scope.covers(r.scope, r.kind, r.name) if r.scope is not None else scope.whole


def _plan(loadout_dir, resolver, git_seconds=None,
          scope: Scope = Scope()) -> tuple[planner.Plan, entries.Run]:
    from moxi_loadout import manifest as manifest_mod
    from moxi_loadout import settings

    machine = settings.read()
    if loadout_dir is not None:
        machine.source = os.path.abspath(loadout_dir)
    found = manifest_mod.load(machine.source)
    data = ledger.read()
    absent = _absent(data)
    run = entries.plan(found, machine.source, data, scope=scope, absent=absent)
    plan = planner.build(found, machine, data, resolver=resolver, absent=absent, scope=scope,
                         planned=_planned(run, scope))
    grok_global.hold_placement(plan)
    return planner.run(plan, git_seconds=git_seconds), run


def _planned(run: entries.Run, scope: Scope) -> dict[str, bytes]:
    """What `run` will leave in the harness file OpenCode's agent files depend on, by path:
    the MCP servers and rules in it decide what they deny."""
    file = str(hz.settings_file("opencode"))
    return {path: then for path, (_, then) in
            entries.preview(run, scope, files={file}).items()}


def _absent(data: dict) -> frozenset[str]:
    """The harnesses this run gives only the items that name them."""
    from moxi import place

    return presence.absent(takes.names(place.harnesses()[0]), data)


# -- the global file's preview -----------------------------------------------------------

def global_preview(loadout_dir=None, *, resolver=planner.resolve_key,
                   git_seconds: float | None = None) -> dict:
    """What the next install makes of each global file, for `global show`:
    `{"mode": <the manifest's mode>, "files": [...]}`. Each file the managed part edits is
    `{"file", "harness", "parts", "changes", "diff", "form"}`, `diff` a unified diff from
    the file as it is to the file after install (empty when unchanged), `form` what
    loadout adds there (`line`, `block` or `instructions`). Each global file `if-absent`
    places is `{"file", "harness", "parts", "changes", "placed": True, "state", "diff",
    "form"}`, `diff` then the reason its state isn't `ok`, `form` `placed`, or `left`
    where the harness has its own file there. `parts` are the absolute paths
    the harness reads through loadout: the shared file, then its part while in use (none
    in `off`). Takes no lock, writes nothing; `git_seconds` as for `status`."""
    return global_preview_of(*_plan(loadout_dir, resolver, git_seconds))


def global_preview_of(plan: planner.Plan, run: entries.Run) -> dict:
    """`global_preview`'s answer, from a plan and entries run already made."""
    import difflib

    from moxi_loadout import globalfile

    mode, shared = plan.manifest.global_mode, plan.manifest.global_file

    def parts(harness: str) -> list[str]:
        if mode == "off" or shared is None or harness not in hz.HARNESSES:
            return []
        return [str(p) for p in globalfile.reads(shared, harness)]

    shown = entries.preview(run)
    owner, forms = {}, {}
    for a in run.actions:
        where = a.where
        file = where.file if a.entry else where.get("file")
        owner[file] = where.harness if a.entry else where.get("harness", "")
        kind = where.kind if a.entry else where.get("kind")
        if kind in _GLOBAL_FORMS:
            forms.setdefault(file, _GLOBAL_FORMS[kind])
    out = []
    for path, (now, then) in sorted(shown.items()):
        a, b = now.decode("utf-8", "replace"), then.decode("utf-8", "replace")
        diff = "".join(difflib.unified_diff(a.splitlines(keepends=True),
                                            b.splitlines(keepends=True),
                                            path, f"{path} after install"))
        h = owner.get(path, "")
        out.append({"file": path, "harness": h, "parts": parts(h), "changes": a != b,
                    "diff": diff, "form": forms.get(path)})
    for w in plan.wants:
        if w.kind == planner.GLOBAL_KIND:
            row = planner.row(w)
            if w.harness == "grok":
                row = _grok_global_row(plan, [(row, ("want", w))])[0][0]
            row = _muse_global_row(row, shared)
            state, reason = row.state, row.reason
            step = w.step
            left = step is not None and step.action == "refuse" \
                and step.cause in ("occupant", "tracked")
            borrowed = w.borrowed_global is not None
            out.append({"file": (str(w.item.dest) if w.item else
                                 row.target or w.harness),
                        "harness": w.harness, "parts": parts("claude" if borrowed else w.harness),
                        "changes": state not in ("ok", "partly"), "placed": True, "state": state,
                        "diff": reason, "form": "left" if left else "placed"})
    return {"mode": mode, "files": out}


#: What loadout adds to a harness's global file, by the kind of its entry there: one
#: line naming the global text, a marked block, or one `instructions` entry. A file
#: `if-absent` mode places reads `placed`, or `left` where the harness has its own.
_GLOBAL_FORMS = {"global-line": "line", "global-block": "block",
                 "instructions": "instructions"}


# -- install --------------------------------------------------------------------------------

def install(scope: Scope = Scope(), *, replace: Iterable[str] = (), dry_run: bool = False,
            accept_diff: bool = False, ask: Callable[[str], bool] | None = None,
            loadout_dir=None, resolver=planner.resolve_key,
            say: Callable[[str], object] | None = None) -> Outcome:
    """Adopt, plan the whole manifest, apply the steps in scope. See the module's docs.
    Every line the run says lands in the outcome's `lines`; `say`, when given, is also
    told the line that it waits for the core lock, as it waits. A skill or agent occupant
    `--replace` names that differs from what would be placed is moved aside only with
    `accept_diff`, or when `ask` (a terminal's yes-or-no question) answers yes; else it
    is refused, naming `--accept-diff` (`moxi.place`, "Replacing")."""
    if dry_run:
        done = status_plan(scope, loadout_dir=loadout_dir, resolver=resolver)
        out = done.outcome
        out.code = planner.exit_code(r.code for r in out.rows
                                     if r.state not in ("missing", "stale"))
        if ledger.missing_manifest(done.plan.manifest.path, done.plan.ledger):
            out.code = REFUSED
        return out
    from moxi import files

    lines: list[str] = []

    def tell(line: str) -> None:
        lines.append(line)
        if say is not None:
            say(line)

    try:
        with locks(tell):
            out = _install(scope, list(replace), loadout_dir, resolver, lines,
                           accept_diff=accept_diff, ask=ask)
    except files.LockTimeout as exc:
        lines.append(f"{exc}; another install is running, so try again later")
        return Outcome(lines=lines, code=TEMPFAIL)
    if scope.whole and out.code == 0:
        _clear_reinstall_record(out)
    return out


def _clear_reinstall_record(out: Outcome) -> None:
    """A clean install of the whole manifest ends the git hook's record of a failed
    reinstall."""
    from moxi import doctor

    from moxi_loadout.gitpiece import RECORD_KEY, RECORD_MODULE

    try:
        doctor.clear(RECORD_MODULE, RECORD_KEY)
    except Exception as exc:  # noqa: BLE001 - the install itself went through
        out.notes.append(f"the git hook's record of a failed reinstall couldn't be "
                         f"cleared: {exc}; moxi doctor --clear clears it")


def locks(say: Callable[[str], object]):
    """Install's locks, held for the span: `install.lock` (`INSTALL_WAIT`), then the core
    lock (`CORE_WAIT`), whose waiting line goes through `say`. Raises
    `moxi.files.LockTimeout` when either wait runs out. Every verb that writes what
    install writes takes these."""
    from contextlib import ExitStack

    from moxi import files, paths

    from moxi_loadout import stores

    stack = ExitStack()
    with stack:
        stack.enter_context(files.lock(stores.install_lock(), timeout_s=INSTALL_WAIT))
        stack.enter_context(_core_lock(files, paths, say))
        return stack.pop_all()


def _core_lock(files, paths, say: Callable[[str], object]):
    """The core lock, held for the span. When another process holds it, the waiting line
    goes through `say`, so it lands in the run's outcome, not on stderr."""
    from contextlib import ExitStack, contextmanager

    @contextmanager
    def held():
        with ExitStack() as stack:
            try:
                stack.enter_context(files.lock(paths.core_lock(), nested=True, timeout_s=0))
            except files.LockTimeout as exc:
                who = f"pid {exc.holder}" if exc.holder else "another process"
                say(f"loadout: waiting for the core lock, which {who} holds (an install or "
                    "uninstall, or a module reading or changing its units)")
                stack.enter_context(files.lock(paths.core_lock(), nested=True,
                                               timeout_s=CORE_WAIT))
            yield
    return held()


def _install(scope: Scope, replace: list[str], loadout_dir, resolver, lines: list[str], *,
             accept_diff: bool = False, ask=None) -> Outcome:
    from moxi import place

    from moxi_loadout import manifest as manifest_mod
    from moxi_loadout import settings, stores

    say = lines.append
    machine = settings.read()
    if loadout_dir is not None:
        machine.source = os.path.abspath(loadout_dir)
    data = ledger.read()
    gone = ledger.missing_manifest(stores.manifest_path(machine.source), data)
    if gone:
        lines.extend(gone)
        return Outcome(lines=lines, code=REFUSED)
    old_source = data.get("source")
    for t in adoption.take(loadout_dir=machine.source, say=say):
        say(f"adopted skill {t.module}/{t.placed.name} for {t.placed.harness}")
        data["placed"][str(t.placed.path)] = {
            "section": USER, "kind": "skill", "item": f"{t.module}/{t.placed.name}",
            "harness": t.placed.harness, "module": t.module, "seeded": False}
    found = manifest_mod.load(machine.source)
    lines.extend(r.line for r in found.refused)
    claims = _claims(replace)
    refused = _global_claims_out_of_scope(claims, scope)
    lines.extend(refused)
    keeper = displaced.Keeper()
    _replace_generated_global(claims, keeper, say)
    written: list[Row] = []
    notes: list[str] = []
    said: list[tuple[str, str]] = []
    ran: list[entries.Run] = []
    # Asked once, before anything is written: what the run writes shows no harness.
    absent = _absent(data)
    muse_fallback = (_muse_personal_fallback(data) if "muse" not in absent
                     and found.global_mode != "off" and scope.covers(USER, "global", "global")
                     else None)

    def harness_entries() -> None:
        run = entries.plan(found, machine.source, data, claims=claims, scope=scope,
                           absent=absent)
        ran.append(run)
        said.extend(run.global_lines)
        # The entries and their records land together: an interrupt waits for the ledger
        # write, so an entry loadout wrote is never left unrecorded (the next run would
        # take it for the user's).
        with adoption.deferred_signals():
            written.extend(entries.apply(run, scope, data, keep=machine.backups_keep,
                                         say=say, keeper=keeper))
            ledger.write(data)
        lines.extend(run.lines)
        notes.extend(run.notes + entries.shortfall_notes(run, scope))

    # A mode change removes the old mode's part first: the managed parts go before the
    # placer places a global file, and a placed one goes before the managed parts are
    # written, so neither is ever written through the other. An agent file for OpenCode
    # denies the servers its settings file will hold, so those are worked out first.
    planned = {}
    if found.global_mode != "managed":
        harness_entries()
    else:
        planned = _planned(entries.plan(found, machine.source, data, claims=dict(claims),
                                        scope=scope, absent=absent), scope)
    plan = planner.build(found, machine, data, resolver=resolver, absent=absent, scope=scope,
                         planned=planned)
    in_scope = [w for w in plan.wants if scope.covers(w.scope, w.kind, w.name)]
    rows: list[Row] = []
    grok = next((w for w in in_scope if w.kind == "global" and w.harness == "grok"), None)
    for want in in_scope:
        if want is not grok:
            _write_generated(want, claims, say, keeper)
    early, done, touched = _place_claude_for_grok(
        plan, in_scope, grok, data, rows, say, claims, keeper, accept_diff=accept_diff, ask=ask,
    )
    grok_global.hold_placement(
        plan, replace_edited=lambda want: _claimed(claims, want, target=want.item.dest),
    )
    if grok is not None:
        _write_generated(grok, claims, say, keeper)
    planner.run(plan)

    mine = {str(p.path) for p in place.status(planner.OWNER)}
    plain, forced, seeded = [], [], []
    left = []
    replaced: set[int] = set()   # the seeded wants `--replace` places over an occupant
    for want in in_scope:
        step = want.step
        if want is early or want.borrowed_global is not None:
            continue
        state, _, _ = planner.state_of(want)
        if want.state is not None or step is None:
            rows.append(planner.row(want))
            continue
        if planner.holds_project_skill(step):
            # The plan knows the skill stands here. Applying this keep would claim it.
            rows.append(planner.row(want))
            continue
        in_the_way = step.action == "refuse" and step.cause == "occupant"
        if step.action == "refuse" and step.cause == "tracked" and _claimed(claims, want):
            rows.append(planner.row(want, reason=_tracked_refusal(step.target)))
        elif want.module and step.action == "add":
            seeded.append(want)
        elif want.module and in_the_way and _claimed(claims, want):
            # A module skill is placed as its module and handed over, never as loadout.
            seeded.append(want)
            replaced.add(id(want))
        elif step.action in ("add", "update", "keep") and state != "modified":
            plain.append(step)
        elif not want.module and in_the_way and (
                _claimed(claims, want) or _moved(step, mine, old_source)
                or want.same_as_source):
            forced.append(step)
        else:
            left.append(want)
    plain = list(dict.fromkeys(plain))
    forced = list(dict.fromkeys(forced))
    rows.extend(planner.row(w) for w in left if w.step not in forced)
    touched |= _cover(in_scope, plain, forced, seeded, place.status(planner.OWNER), data,
                      rows, say)
    removes = [s for s in plan.removals if _remove_in_scope(plan, s, scope)]
    on_moved = _placer_moves(plan, forced, seeded, removes, keeper)
    done.update({str(p.path): p for p in place.apply(plain + removes, say=say, on_moved=on_moved)})
    done.update({str(p.path): p for p in place.apply(forced, replace=True,
                                                     accept_diff=accept_diff, ask=ask,
                                                     say=say, on_moved=on_moved)})
    now = {str(p.path) for p in place.status(planner.OWNER)}

    seeded_done: dict[str, object] = {}
    for want in seeded:
        result = adoption.place_seeded(want.module, want.item,
                                       replace=id(want) in replaced,
                                       accept_diff=accept_diff, ask=ask, say=say,
                                       on_moved=on_moved)
        if result.placed is not None:
            seeded_done[str(result.placed.path)] = result.placed
            say(f"placed skill {want.name} for {want.harness} ({result.placed.path})")
        elif result.step is not None:
            want.step = result.step
            rows.append(planner.row(want))
            continue
        else:
            rows.append(planner.row(want, "missing", result.line, ERROR))
            continue
        rows.append(planner.row(want, "ok", ""))

    reported = set()
    for want in in_scope:
        step = want.step
        if want is early:
            continue
        if want.borrowed_global is not None:
            rows.append(planner.row(want))
            continue
        if step is None or want.state is not None or (want.module and want in seeded):
            continue
        if step in plain or step in forced:
            target = str(step.target)
            if target in done:
                if step.action != "keep" and target not in reported:
                    verb = "updated" if step.action == "update" else "placed"
                    say(f"{verb} {want.label()} ({target})")
                    reported.add(target)
                rows.append(planner.placed_row(want) if want.commit is None
                            else planner.row(want))
            else:
                rows.append(planner.row(want, "missing", f"not placed at {target}", ERROR))
    for step in removes:
        target = str(step.target)
        r = planner.removal_row(plan, step)
        if target in now:
            rows.append(Row(r.scope, r.kind, r.name, r.harness, "stale",
                            f"could not remove {target}", target, ERROR))
        else:
            say(f"removed {r.kind} {r.name} for {r.harness} ({target})")

    touched_dirs = None if scope.whole else touched | {os.path.dirname(str(s.target))
                                                  for s in removes}
    lines.extend(ignores.settle(data, place.status(planner.OWNER), touched_dirs, say=say,
                               away=[hz.home(h) for h in absent]))
    if found.global_mode == "managed":
        harness_entries()
    rows += written
    if scope.covers(USER, "global", "global"):
        rows = [r for r, _ in _grok_global_row(plan, [(r, ("applied", None)) for r in rows])]
        if found.global_mode != "off":
            rows = [_muse_global_row(r, found.global_file) for r in rows]
        if muse_fallback and any(r.harness == "muse" and r.kind == "global"
                                 and r.state in ("ok", "partly") for r in rows):
            line = _muse_global_warning(muse_fallback)
            said.append(("warn", line))
            lines.append(line)
    rows += [r for r in _ignore_rows(data) if _shown(scope, r)]
    unclaimed = [c for c in claims if not claims[c]]
    for text in unclaimed:
        lines.append(f"--replace {text}: nothing of loadout's is refused there")
    if scope.item is not None and scope.item[0] == "mcp":
        lines.extend(_behind_servers(plan))
    _write_ledger(plan, data, machine.source, done, seeded_done, removes, now)
    notes += _drop_generated(plan, data, say)
    blocks = planner.muse_agent_blocks(plan)
    rows = [_muse_agent_row(r, blocks) for r in rows]
    rows = _hidden_ok(plan, _borrowed_off(plan, [planner.read_project_skill(plan, r) for r in rows]))
    for name, res in plan.refused.items():
        if scope.sections() is not None and name not in scope.sections():
            continue
        if scope.item is not None and not any(
                w.scope == name and (w.kind, w.name) == scope.item for w in plan.wants):
            continue
        rows.append(Row(name, "section", name, "*", "blocked", res.line, None, res.code))
    codes = [r.code for r in rows if r.state not in FINE] + [REFUSED] * bool(
        unclaimed or refused)
    if ran[0].hook_table_failed:
        codes.append(ERROR)
    for level, line in opencode_reads_claude(plan, ran[0], after=True):
        said.append((level, line))
        lines.append(line)
    repo_link.sync(machine.source, enabled=machine.reinstall_on_commit, say=say)
    return Outcome(rows, lines, list(dict.fromkeys(plan.notes + notes)),
                   planner.exit_code(codes), global_lines=said, kept=keeper.kept)


def _place_claude_for_grok(plan, wants, grok, data, rows, say, claims, keeper, *,
                          accept_diff: bool, ask) -> tuple:
    """Try Claude's placement before deciding whether Grok needs its own fallback."""
    from moxi import place

    claude = next((w for w in wants if w.kind == "global" and w.harness == "claude"), None)
    if grok is None or claude is None or claude.item is None or claude.state is not None:
        return None, {}, set()
    reading = grok_global.reading(plan.manifest.global_file)
    if reading.claude is None or reading.borrows or place.target_key(
            reading.claude) != place.target_key(claude.item.dest):
        return None, {}, set()
    step = place.plan(planner.OWNER, [claude.item])[0]
    if claude.generated and claude.generated[2] == "modified":
        return None, {}, set()
    claude.step = step
    plain, forced = [], []
    if step.action in ("add", "update"):
        plain.append(step)
    elif step.action == "refuse" and step.cause == "occupant" and _claimed(claims, claude):
        forced.append(step)
    else:
        return None, {}, set()
    touched = _cover([claude], plain, forced, [], place.status(planner.OWNER), data, rows, say)
    result = place.apply(plain, say=say) if plain else []
    if forced:
        on_moved = _placer_moves(plan, forced, [], [], keeper)
        result = place.apply(forced, replace=True, accept_diff=accept_diff, ask=ask,
                             say=say, on_moved=on_moved)
    done = {str(p.path): p for p in result}
    target = str(step.target)
    if target in done:
        verb = "updated" if step.action == "update" else "placed"
        say(f"{verb} {claude.label()} ({target})")
        rows.append(planner.placed_row(claude))
    elif plain or forced:
        rows.append(planner.row(claude, "missing", f"not placed at {target}", ERROR))
    return claude, done, touched


def _behind_servers(plan) -> list[str]:
    """The line a run over one MCP server says of the agents whose file for OpenCode names
    the servers there, and which the run leaves out of date."""
    names = list(dict.fromkeys(
        want.name for want in plan.wants if (want.kind, want.harness) == ("agent", "opencode")
        and want.generated is not None and planner.state_of(want)[0] == "stale"))
    if not names:
        return []
    one = len(names) == 1
    return [f"agent{'' if one else 's'} {', '.join(names)}: opencode's file{'' if one else 's'} "
            f"for {'it' if one else 'them'} name{'s' if one else ''} the MCP servers there and "
            f"{'is' if one else 'are'} out of date now; run moxi loadout install to write "
            f"{'it' if one else 'them'} again"]


def _cover(in_scope, plain, forced, seeded, placed, data, rows, say) -> set[str]:
    """The would-commit check, before anything is placed: each target the run will place
    or keep is checked against git's ignore rules; loadout's ignore file is written first
    where it covers a target, and a target git would still commit is taken out of the run
    with its row. Returns the folders checked."""
    from moxi.place import IN_PLACE

    chosen = {id(s) for s in plain} | {id(s) for s in forced}
    by_target: dict[str, list] = {}
    for want in in_scope:
        if want.step is None:
            continue
        if any(want is w for w in seeded) or (
                id(want.step) in chosen and planner.places(want, forced=True)):
            by_target.setdefault(str(want.step.target), []).append(want)
    verdicts = ignores.check(list(by_target), ignores.Git())
    have: dict[str, set[str]] = {}
    for p in placed:
        if p.form != IN_PLACE:
            have.setdefault(os.path.dirname(str(p.path)), set()).add(p.path.name)
    needs: dict[str, list[str]] = {}
    stopped: set[str] = set()
    for target, v in verdicts.items():
        if v.state == "needs":
            needs.setdefault(v.target_dir, []).append(target)
        elif v.state in ("would-commit", "unchecked"):
            line = v.line if v.state == "would-commit" else (
                f"loadout can't tell whether git would commit it ({v.line})")
            for want in by_target[target]:
                want.commit = line
            stopped.add(target)
    for target_dir, targets in needs.items():
        names = have.get(target_dir, set()) | {os.path.basename(t) for t in targets}
        problem = ignores.write(target_dir, names, data, by_target[targets[0]][0].scope, say)
        if problem:
            for t in targets:
                for want in by_target[t]:
                    want.commit = f"git would commit it; {problem}"
                stopped.add(t)
    for target in stopped:
        for want in by_target[target]:
            if want.step.action != "keep":
                rows.append(planner.row(want))
    plain[:] = [s for s in plain if s.action == "keep" or str(s.target) not in stopped]
    forced[:] = [s for s in forced if str(s.target) not in stopped]
    seeded[:] = [w for w in seeded if str(w.step.target) not in stopped]
    return {v.target_dir for v in verdicts.values()}


def _claims(replace: list[str]) -> dict[str, bool]:
    """Each `--replace` value, not yet matched: a target path or an id."""
    out = {}
    for text in replace:
        if not _is_path(text) and not text.startswith("global:"):
            try:
                parse_id(text)
            except ValueError as exc:
                raise ManifestError(None, [f"--replace {exc}"]) from None
        out[text] = False
    return out


def _is_path(text: str) -> bool:
    """Whether a `--replace` value is a target path: an id (`skill:demo/moxi-demo@claude`
    holds a `/` too) never is."""
    from moxi_loadout.manifest import _ID

    if _ID.fullmatch(text):
        return False
    return "/" in text or "\\" in text or text[:1] in ("~", ".")


def _claimed(claims: dict[str, bool], want, *, target=None) -> bool:
    """Whether a `--replace` value names `want`'s target or its id; marks it matched."""
    from moxi.place import target_key

    hit = False
    target = planner.target_of(want) if target is None else target_key(target)
    for text in claims:
        if text.startswith("global:"):
            ok = want.kind == "global" and text.rsplit("@", 1)[-1] in ("*", want.harness)
        elif _is_path(text):
            ok = target is not None and target_key(text) == target
        else:
            ident = parse_id(text)
            ok = ident.covers(want.kind, want.name, want.harness)
        if ok:
            claims[text] = hit = True
    return hit


def named_by(text: str, want) -> bool:
    """Whether `--replace text` names `want`, by its target or its id. Reads only."""
    return _claimed({text: False}, want)


def _tracked_refusal(target, *, git: ignores.Git | None = None) -> str:
    """The line refusing a `--replace` of a path git tracks: placing over it would leave a
    deletion in that repo, so the untracking is the repo's own commit to make."""
    path = os.fspath(target)
    try:
        repo = (git or ignores.Git()).toplevel(os.path.dirname(path))
    except ignores.GitError:
        repo = None
    return (f"{path} is tracked by git in {repo or 'its repo'}; untracking it is a commit "
            "in that repo")


def _moved(step, mine: set[str], old_source) -> bool:
    """Whether a refused occupant is a link loadout made from the folder an earlier
    install read, before the folder moved."""
    from moxi.paths import link_target
    from moxi.place import target_key

    if not old_source or str(step.target) not in mine or step.occupant is None:
        return False
    path = os.fspath(step.occupant)
    if not os.path.islink(path):
        return False
    pointed = os.path.normpath(os.path.join(os.path.dirname(path), link_target(path)))
    old = os.path.normpath(os.path.abspath(old_source))
    return target_key(pointed).startswith(old.rstrip(os.sep) + os.sep)


def _write_generated(want, claims: dict[str, bool], say, keeper: displaced.Keeper) -> None:
    """Write `want`'s generated agent or global file when it needs writing: missing, out
    of date with its header intact, or not loadout's (edited by hand, without loadout's
    header, or unreadable) and named by `--replace`.

    The file is read once more just before the write. Missing, or loadout's own, it is
    written with no copy; equal to the new bytes, nothing is done; otherwise it is written
    only when `--replace` names it, after its bytes are kept under `displaced/`. One the
    plan read as loadout's and that was edited since is left, and reads `modified`. A
    copy that can't be made, a file that can't be read, and a link in loadout's store
    (loadout never makes one there) are left as they are, the row refused with a line."""
    from moxi.files import atomic_write

    from moxi_loadout import convert, globalfile

    if want.generated is None or want.state is not None:
        return
    path, data, current = want.generated
    if current == "same" or data is None:
        return
    claimed = current == "modified" and _claimed(claims, want)
    if current == "modified" and not claimed:
        return
    if os.path.islink(path):
        _leave(want, f"{path} is a link, which loadout never makes there; it is left as "
                     "it is: delete it, and install writes the file", say)
        return
    try:
        now = Path(path).read_bytes()
    except FileNotFoundError:
        now = None
    except OSError as exc:
        _leave(want, f"{path} can't be read ({exc.strerror or exc}), so loadout can't keep "
                     "a copy of it; it is left as it is", say)
        return
    if now == data:
        want.generated = (path, data, "same")
        return
    state_of = globalfile.state_of if globalfile.is_generated(path) else convert.state_of
    if now is not None and state_of(now) != "ok":
        if not claimed:
            want.generated = (path, data, "modified")
            return
        try:
            keeper.copy(path, want.harness, now, ident=_ident(want), say=say)
        except OSError as exc:
            _leave(want, f"a copy of {path} couldn't be kept ({exc.strerror or exc}), so it "
                         "was not written; it is left as it is", say)
            return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, data, mode=0o644)
    want.generated = (path, data, "same")
    if current == "modified":
        say(f"rewrote {path}, which was edited by hand")


def _leave(want, line: str, say) -> None:
    """Refuse `want`'s row, its generated file left as it is, with `line`."""
    want.state, want.reason, want.code = "modified", line, REFUSED
    say(line)


def _ident(want) -> str:
    return f"{want.kind}:{want.name}@{want.harness}"


def _placer_moves(plan, forced, seeded, removes, keeper: displaced.Keeper):
    """`on_moved` for the core placer's runs, which names in `keeper` each path the placer
    moves aside: `moved` for an edited copy a `remove` step takes away, `replaced` for any
    other, a module skill's included. The row is found by the step's target, since a
    module skill's step is planned again as its module's, and only among the wants this
    run places and its removes: another want for the same target, refused as a duplicate,
    would name the wrong item and way back."""
    steps = {id(step) for step in forced}
    wants = [w for w in plan.wants if w.step is not None and id(w.step) in steps
             and w.item is w.step.item]
    over = {str(want.step.target): want for want in wants + seeded}
    gone = {}
    for step in removes:
        record = plan.record(step) or {}
        if record.get("kind") and record.get("item") and record.get("harness"):
            gone[str(step.target)] = f"{record['kind']}:{record['item']}@{record['harness']}"

    def on_moved(step, copy: Path) -> None:
        target = str(step.target)
        if step.action == "remove":
            keeper.moved(target, copy, how="moved", ident=gone.get(target))
        elif target in over:
            want = over[target]
            keeper.moved(target, copy, how="replaced", ident=_ident(want),
                         section=want.scope)
    return on_moved


def _global_claims_out_of_scope(claims: dict[str, bool], scope: Scope) -> list[str]:
    """Each `--replace global:...` in a run that leaves the global file out, taken out of
    the claims with its refusal line. The global file is written only by a whole install
    and the global verbs, so a run scoped with `--user` or `--project` that took the
    replace would back up and delete an edited generated file it never writes again,
    leaving the harness's global file a link to nothing."""
    if scope.covers(None, planner.GLOBAL_KIND, planner.GLOBAL_KIND):
        return []
    out = []
    for text in [c for c in claims if c.startswith("global:")]:
        del claims[text]
        out.append(f"--replace {text}: refused, since a run scoped with --user or --project "
                   f"leaves the global file out; run moxi loadout install --replace {text} "
                   "with neither")
    return out


def _replace_generated_global(claims: dict[str, bool], keeper: displaced.Keeper,
                              say) -> None:
    """Each generated global file edited by hand that a `--replace global:global@<harness>`
    names: its bytes kept under `displaced/`, then the file deleted, so the run writes it
    afresh (or places the shared file, when the harness has no part). A copy that can't be
    made leaves the file, and the run reads it `modified`."""
    from moxi_loadout import globalfile

    for text in claims:
        if not text.startswith("global:"):
            continue
        which = text.rsplit("@", 1)[-1]
        for h in hz.HARNESSES if which == "*" else (which,):
            path = globalfile.generated_path(h)
            if globalfile.generated_state(path) != "modified":
                continue
            claims[text] = True
            try:
                keeper.copy(path, h, path.read_bytes(), ident=f"global:global@{h}", say=say)
            except OSError as exc:
                say(f"a copy of {path} couldn't be kept ({exc.strerror or exc}), so it was "
                    "not replaced; it is left as it is")
                continue
            path.unlink()
            say(f"install writes {path} again")


def generated_in_use(data: dict, wanted: Iterable = ()) -> set[str]:
    """The generated agent and global files still in use, by real path: those `wanted`
    names, those a record in loadout's ledger was placed from, those a placement of
    loadout's links to (so a lost ledger keeps them too), and those a harness global file
    links to."""
    from moxi import place


    out = {os.path.realpath(p) for p in wanted}
    for h in hz.HARNESSES:
        if os.path.islink(hz.global_file(h)):
            out.add(os.path.realpath(hz.global_file(h)))
    for record in data["placed"].values():
        item = record.get("place")
        if isinstance(item, dict) and isinstance(item.get("source"), str):
            out.add(os.path.realpath(item["source"]))
    for p in place.status(planner.OWNER):
        if os.path.islink(p.path):
            out.add(os.path.realpath(p.path))
    return out


def orphans(plan: planner.Plan, data: dict) -> list[tuple[str, str]]:
    """Each generated agent or global file no want names and no placement uses any more,
    with its state: `ok` as it was generated, `modified` when edited by hand."""
    from moxi_loadout import convert, globalfile, stores

    wanted = [w.generated[0] for w in plan.wants if w.generated]
    used = generated_in_use(data, wanted)
    # A generated global file is in use while a want names it or a harness reads it.
    reached = {os.path.realpath(p) for p in wanted} | {
        os.path.realpath(hz.global_file(h)) for h in hz.HARNESSES}
    # So is one placed for a harness that isn't present, whose placement stands.
    reached |= {os.path.realpath(r["place"]["source"]) for r in data["placed"].values()
                if r.get("harness") in plan.absent and isinstance(r.get("place"), dict)
                and isinstance(r["place"].get("source"), str)}
    out = []
    for top, _, names in os.walk(stores.generated_dir()):
        for name in sorted(names):
            path = os.path.join(top, name)
            mine = globalfile.is_generated(path)
            if os.path.realpath(path) in (reached if mine else used):
                continue
            state = globalfile.generated_state(path) if mine else convert.state(path)
            if state in ("ok", "modified"):
                out.append((path, state))
    return out


def _drop_generated(plan: planner.Plan, data: dict, say) -> list[str]:
    """Delete each generated agent or global file no want names and no placement uses any more,
    as it was generated; one edited by hand is left, and named in the note returned."""
    from moxi_loadout import globalfile

    notes = []
    for path, state in orphans(plan, data):
        what = "harness" if globalfile.is_generated(path) else "agent"
        if state == "ok":
            os.unlink(path)
            say(f"deleted {path}, which no {what} uses any more")
        else:
            into = ("the global file or the harness's part" if what == "harness"
                    else "its source")
            notes.append(f"{path} was edited by hand and no {what} uses it any more; "
                         f"copy the edit into {into} if you want it, then delete it")
    return notes


def _remove_in_scope(plan: planner.Plan, step, scope: Scope) -> bool:
    record = plan.record(step)
    if record is None:
        if project := plan.skill_project(step):
            root, name = project
            return any(Path(path).resolve() == root and scope.covers(section, "skill", name)
                       for section, path in plan.roots.items())
        return scope.whole and plan.resolved_all
    return scope.covers(record.get("section"), record.get("kind"), record.get("item"))


def _write_ledger(plan, data, source, done, seeded_done, removes, now) -> None:
    placed = data["placed"]
    for want in plan.wants:
        step = want.step
        if step is None or want.item is not step.item:
            continue
        target = str(step.target)
        if target not in done and target not in seeded_done:
            continue
        record = {"section": want.scope, "kind": want.kind, "item": want.name,
                  "harness": want.harness, "place": ledger.item_record(want.item)}
        if want.module:
            old = placed.get(target, {})
            record["module"] = want.module
            record["seeded"] = target in seeded_done or bool(old.get("seeded"))
        placed[target] = record
    for step in removes:
        if str(step.target) not in now:
            placed.pop(str(step.target), None)
    for target in [t for t in placed if t not in now and t not in seeded_done]:
        del placed[target]
    data["source"] = os.fspath(source)
    ledger.write(data)


__all__ = ["INSTALL_WAIT", "CORE_WAIT", "SKIPPED", "Outcome", "Status", "status",
           "status_plan", "global_preview", "global_preview_of", "install", "named_by",
           "generated_in_use", "orphans"]
