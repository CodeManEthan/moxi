"""`moxi cloud setup`: run inside a Claude Code cloud session, first thing, because the
block the setup script wrote into `CLAUDE.md` says so.

It refuses unless `CLAUDE_CODE_REMOTE` is `true` (Claude Code sets it in a cloud
session's VM). Then, one line per piece, each `done` or `skipped` with the reason:

1. `block`: takes the script's block out of Claude Code's `CLAUDE.md`, and removes the
   file when nothing else is in it (`moxi_cloud.block`);
2. `clones`: finds each clone by its `origin` (`moxi_cloud.clones`), with a line for
   each work tree skipped and why;
3. `project`: the session's project, the one the session record holds, else the one
   clone whose repo is no data repo the VM config names, which it records
   (`work_out_project`); then `attach: <owner/name> (not attached)` for each data repo
   the session needs and has no clone of; and when the project's row names a
   `sessions_repo`, the one line `past sessions: moxi cloud past-sessions lists this
   project's from the last <days> days`, with no `attach:` line for that repo
   (`sessions_line`): the command prints one when a session wants it;
4. `loadout`: sets loadout's `source` to the loadout folder in its clone, runs `moxi
   loadout install --user`, prints loadout's own line for each item it placed or didn't,
   then installs the global file in loadout's global mode (`moxi loadout global mode
   <mode>`, which writes nothing in the folder when the mode is already that) and says,
   for Claude Code's global file, what loadout placed or why it placed nothing; then
   `read: <path>` for each file of global text loadout's interface lists for Claude,
   only when that file was placed;
5. `notes`: a session gets no notes;
6. `memory`: hands the clone of the project's `memory_repo` to `moxi memory import`;
7. `guards`: whether your guards decide in this session, from turns' `cloud_hook`
   (interface 11): `deciding here` with how many guards, `refusing only` with why, or `not
   placed` where no hook is or no turns can say (`guards_line`); it never fails the run;
8. `cloud`: the installed modules with their versions, the script's made time, the
   project and how many repos are still to attach.

It exits 0 whatever is skipped, and is safe to run again: the block is gone, the project
is the recorded one, and each step checks before it acts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from . import block, clones, repos, session
from .settings import Cloud

#: Who `moxi config set` records as the setter of loadout's source.
BY = "moxi cloud setup"
#: How long `moxi loadout install` and `moxi loadout global` may each take, in seconds.
LOADOUT_TIMEOUT_S = 300.0
#: How long `moxi memory import` may take, in seconds.
IMPORT_TIMEOUT_S = 900.0
#: The notes line, the same in `start`.
NOTES_LINE = ("notes: none (a cloud session gets notes only through notes' per-project "
              "export, which notes doesn't have yet)")
#: What a step that needs a repo not attached says.
ATTACH_THEN = "attach it, then run setup again"


@dataclass(frozen=True)
class Project:
    """The session's project as `work_out_project` found it: `repo` (`owner/name`) or
    None with `why`; `recorded` is true when this run recorded it."""

    repo: str | None
    why: str = ""
    recorded: bool = False


def data_repos(cloud: Cloud, rows: Iterable[repos.Row]) -> set[str]:
    """Every data repo the VM config names, lower-cased: `loadout_repo`, and each row's
    `memory_repo`, `loadout_repo` and `sessions_repo`."""
    out = {cloud.loadout_repo.lower()} if cloud.loadout_repo else set()
    for row in rows:
        out |= {r.lower() for r in (row.memory_repo, row.loadout_repo, row.sessions_repo)
                if r}
    return out


def sessions_line(project: str | None, rows: list[repos.Row]) -> str | None:
    """The line that tells the session of `moxi cloud past-sessions`, when the project's
    readable row names a `sessions_repo`; else None."""
    row = next((r for r in rows if project and r.name.lower() == project.lower()
                and not r.problem), None)
    if row is None or not row.sessions_repo:
        return None
    return (f"past sessions: moxi cloud past-sessions lists this project's from the last "
            f"{repos.days(row)} days")


def work_out_project(found: Iterable[clones.Clone], cloud: Cloud, rows: list[repos.Row],
                     env: Mapping[str, str] | None = None) -> Project:
    """The session's project: the session record's, else the one clone whose repo is no
    data repo, which is then recorded. With none or several, nothing is recorded and
    `why` names them."""
    known = session.read(env).project
    if known:
        return Project(known)
    data = data_repos(cloud, rows)
    from . import marker as _marker
    candidates = [c for c in found if c.repo.lower() not in data
                  and _marker.read_marker(c.path) is None]
    if not candidates:
        return Project(None, "no attached clone is a project repo; every clone found is a "
                             "data repo, or there is none")
    if len(candidates) > 1:
        return Project(None, "more than one attached clone could be the project: "
                             + ", ".join(c.repo for c in candidates))
    session.record_project(candidates[0].repo, env)
    return Project(candidates[0].repo, recorded=True)


def needed(project: str | None, cloud: Cloud, rows: list[repos.Row]
           ) -> tuple[str, str]:
    """The project's loadout repo and memory repo, each empty when none: the row's
    override or the module key, and the row's `memory_repo`. Without a project, the
    module key's loadout repo and no memory repo."""
    row = None
    if project:
        row = next((r for r in rows if r.name.lower() == project.lower()
                    and not r.problem), None)
    loadout_repo = (row.loadout_repo if row and row.loadout_repo else cloud.loadout_repo)
    return loadout_repo, row.memory_repo if row else ""


def _moxi(args: list[str], *, timeout_s: float) -> tuple[int | None, str, str]:
    """Run `moxi <args>` with this Python; `(code, stdout, stderr)`, code None when it
    couldn't run or timed out."""
    from moxi import proc

    try:
        done = proc.run([sys.executable, "-P", "-m", "moxi", *args], timeout_s=timeout_s)
    except subprocess.TimeoutExpired:
        return None, "", f"moxi {' '.join(args[:2])} took longer than {timeout_s:g} s"
    except OSError as exc:
        return None, "", f"moxi can't be run ({exc.strerror or exc})"
    return (done.returncode, (done.stdout or b"").decode("utf-8", "replace"),
            (done.stderr or b"").decode("utf-8", "replace"))


def _last_line(*texts: str) -> str:
    for text in texts:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if lines:
            return lines[-1]
    return "it printed nothing"


def _json(out: str) -> dict | None:
    try:
        found = json.loads(out)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


# -- the steps -----------------------------------------------------------------------------

def _block(say, env) -> None:
    from moxi.paths import claude_home

    path = claude_home(env) / block.FILE
    try:
        done = block.take_out(path)
    except OSError as exc:
        say(f"block: skipped ({path} can't be changed: {exc.strerror or exc})")
        return
    if done == block.TAKEN:
        say(f"block: done (took moxi cloud's block out of {path})")
    elif done == block.REMOVED:
        say(f"block: done (removed {path}, which held only moxi cloud's block)")
    else:
        say(f"block: skipped ({path} holds no moxi cloud block)")


def _clones(say, cwd, home) -> list[clones.Clone]:
    found, skipped = clones.find(clones.roots(cwd, home))
    for s in skipped:
        say(f"clone: skipped {s.path} ({s.why})")
    if found:
        say("clones: done (" + ", ".join(f"{c.repo} at {c.path}" for c in found) + ")")
    else:
        say("clones: skipped (no git clone with a GitHub origin under the working folder, "
            "its parent or the home folder)")
    return found


def _loadout(say, clone: clones.Clone | None, repo: str, inside: str) -> bool:
    """Loadout's lines; True when Claude Code's global file was placed."""
    from moxi import config

    if not repo:
        say("loadout: skipped (loadout_repo is not set in this session's config; set it on "
            "your machine and print the script again)")
        return False
    if clone is None:
        say(f"loadout: skipped ({repo} is not attached; {ATTACH_THEN})")
        return False
    loadout_dir = os.path.join(clone.path, *inside.split("/")) if inside else clone.path
    if not os.path.isdir(loadout_dir):
        say(f"loadout: skipped ({loadout_dir} is not in the clone of {repo}; check the loadout "
            f"folder's path in its repo)")
        return False
    try:
        config.set_value("loadout", "source", loadout_dir, by=BY)
    except Exception as exc:  # noqa: BLE001 -- any failure is this step's skipped line
        say(f"loadout: skipped (loadout's source can't be set: {exc})")
        return False
    say(f"loadout: done (source {loadout_dir})")
    code, out, err = _moxi(["loadout", "install", "--user", "--json"],
                           timeout_s=LOADOUT_TIMEOUT_S)
    found = _json(out)
    if found is None:
        say(f"loadout: skipped (moxi loadout install: {_last_line(err, out)})")
    else:
        for line in found.get("lines", ()):
            say(f"loadout: {line}")
        for row in found.get("rows", ()):
            if row.get("state") not in ("ok", "off"):
                say(f"loadout: {row.get('state')} {row.get('kind')} {row.get('name')} for "
                    f"{row.get('harness')}" + (f": {row['reason']}" if row.get("reason")
                                               else ""))
    return _global(say)


def _global(say) -> bool:
    code, out, err = _moxi(["loadout", "global", "show", "--json"],
                           timeout_s=LOADOUT_TIMEOUT_S)
    shown = _json(out)
    if shown is None:
        say(f"loadout global: skipped (moxi loadout global show: {_last_line(err, out)})")
        return False
    mode = shown.get("mode")
    if mode == "off":
        say("loadout global: skipped (loadout's global mode is off)")
        return False
    code, out, err = _moxi(["loadout", "global", "mode", str(mode), "--json"],
                           timeout_s=LOADOUT_TIMEOUT_S)
    found = _json(out)
    if found is None:
        say(f"loadout global: skipped (moxi loadout global mode: {_last_line(err, out)})")
        return False
    rows = [r for r in found.get("rows", ()) if r.get("kind") == "global"
            and r.get("harness") == "claude"]
    if not rows:
        say(f"loadout global: skipped (loadout's {mode} mode placed nothing for Claude "
            f"Code)")
        return False
    target = rows[0].get("target") or "Claude Code's global file"
    bad = [r for r in rows if r.get("state") != "ok" or r.get("reason")]
    if bad:
        why = "; ".join(dict.fromkeys(
            (f"{r.get('state')}: " if r.get("state") != "ok" else "") + str(r.get("reason"))
            for r in bad))
        say(f"loadout global: skipped (loadout's {mode} mode placed nothing in {target}: "
            f"{why})")
        return False
    say(f"loadout global: done (loadout's {mode} mode placed {target})")
    return True


def _reads(say) -> None:
    from moxi import modules

    found = modules.load("loadout", interface=1)
    if not found.ok or found.api is None:
        say(f"read: none (loadout's interface can't be loaded: {found.reason})")
        return
    try:
        paths = found.api.reads("claude")
    except Exception as exc:  # noqa: BLE001 -- loadout's own errors become this line
        say(f"read: none (loadout can't list the global text: {exc})")
        return
    for path in paths:
        say(f"read: {path}")


def _memory(say, project: Project, memory_repo: str, clone: clones.Clone | None) -> None:
    from moxi import modules

    if not modules.available("memory"):
        say("memory: skipped (memory is not installed in this session; add it to moxi "
            "config cloud modules on your machine and print the script again)")
        return
    if project.repo is None:
        say(f"memory: skipped (the session's project isn't known: {project.why})")
        return
    if not memory_repo:
        say(f"memory: skipped (the repos row for {project.repo} sets no memory_repo)")
        return
    if clone is None:
        say(f"memory: skipped ({memory_repo} is not attached; {ATTACH_THEN})")
        return
    code, out, err = _moxi(["memory", "import", clone.path], timeout_s=IMPORT_TIMEOUT_S)
    line = _last_line(out, err)
    if code == 0:
        say(f"memory: done ({line})")
    else:
        say(f"memory: skipped ({line})")


#: turns' interface that says whether the guards decide in this session.
TURNS_INTERFACE = 11
#: The guards line where no hook is placed, or no turns can say.
GUARDS_NOT_PLACED = "guards: not placed; Claude Code asks as usual"


def guards_line(state) -> str:
    """The guards line for turns' `CloudHook` `state`, or for None where turns can't say."""
    if state is None or not state.is_placed:
        return GUARDS_NOT_PLACED
    if state.is_deciding:
        return (f"guards: deciding here ({state.guards} "
                f"{'guard' if state.guards == 1 else 'guards'})")
    why = " ".join(str(state.why).split()) or "the seal doesn't hold"
    return (f"guards: refusing only ({why}). Claude Code asks as usual. Put the setting "
            "back, or print and paste the script again.")


def _hook_state(env: Mapping[str, str] | None):
    """turns' `cloud_hook` for this session, or None where turns can't say."""
    from moxi import modules

    try:
        found = modules.load("turns", interface=TURNS_INTERFACE)
        if not found.ok or found.api is None:
            return None
        return found.api.cloud_hook(env=env)
    except Exception:  # noqa: BLE001 - the line never fails setup
        return None


def _versions() -> str:
    from importlib import metadata

    from moxi import modules, names

    try:
        core = metadata.version(names.HARNESS)
    except metadata.PackageNotFoundError:
        core = "?"
    parts = [f"{names.HARNESS} {core}"]
    parts += [f"{e.name} {e.version}" for e in modules.installed()]
    return ", ".join(parts)


def _script_made(record: session.Record) -> str:
    from moxi import times

    return times.moment(record.made) if record.made else "unknown (no session record)"


def _made(value) -> str:
    from moxi import times
    return times.moment(value) if value else "unknown"


def _notes(say, project, record, env, cwd, *, no_own_notes: bool) -> None:
    from . import notesverb, notessession, watch
    # watcher first
    try:
        started = watch.start_background(env, starter="setup", cwd=cwd)
        if started:
            watch.wait_for_watcher(env)
    except Exception:  # noqa: BLE001
        pass
    for line in watch.doctor_lines(env):
        say(line)
    if no_own_notes:
        try:
            session.record_no_own_notes(env)
        except (OSError, ValueError):
            pass
        record = session.read(env)
    left_out = no_own_notes or record.no_own_notes
    present = notessession.find_present(cwd, env)
    running = watch.watcher_running(env)
    for p in present:
        if running:
            say(f"notes: {p.name} at {p.path}/notes (exported {_made(p.marker.made)}); what you write there comes home on its own while the notes watcher runs")
        else:
            state = watch.read_state(env)
            why = state.get("off_reason") or "not running"
            say(f"notes: {p.name} at {p.path}/notes (exported {_made(p.marker.made)}); the notes watcher is off ({why}), so what you write there stays in this session")
    if left_out:
        say("notes: this project's own notes left out at launch")
        _token_warning(say, env)
        return
    if project.repo is None:
        say("notes: skipped (no project for this session; see the project line)")
        _token_warning(say, env)
        return
    markers = [p.marker for p in present]
    rows, made = notessession.catalogue(markers, env)
    if not rows and not present:
        say("notes: skipped (no notes catalogue in this session; moxi cloud notes OWNER/NAME or URL brings an export in by its repo)")
        _token_warning(say, env)
        return
    claims = [r for r in rows if r.get("project") and r["project"].lower() == project.repo.lower()]
    if not claims:
        say(f"notes: none in this session's catalogue (made {_made(made)})")
        _token_warning(say, env)
        return
    if len(claims) > 1:
        say("notes: " + ", ".join(r["name"] for r in claims) + " each claim this project; moxi cloud notes NAME brings one in")
        _token_warning(say, env)
        return
    name = claims[0]["name"]
    if any(p.name == name for p in present):
        # its line already printed above, mark own
        _token_warning(say, env)
        return
    state_name, line, path = notesverb.place_one(name, env, cwd)
    if state_name == "attach":
        repo = claims[0].get("repo") or name
        say(f"attach: {repo} (this project's notes, {name})")
    elif state_name in ("placed", "cloned"):
        say(line + " (this project's own)" if "(this project's own)" not in line else line)
    else:
        say(line)
    _token_warning(say, env)


def _token_warning(say, env) -> None:
    env = os.environ if env is None else env
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if env.get(var):
            say(f"warning: notes: {var} is set in this environment; whatever repos it reads, other projects' notes exports included, this session can reach")
            return


def run(*, env: Mapping[str, str] | None = None, cwd: str | None = None,
        say: Callable[[str], object] = print,
        say_err: Callable[[str], object] | None = None,
        no_own_notes: bool = False) -> int:
    """Run setup's steps, saying each line; the exit code, 0 inside a cloud session
    whatever is skipped, 1 outside one, whose refusal goes to `say_err` (`say` when
    None)."""
    from moxi.config import ConfigError
    from moxi.paths import home

    env = os.environ if env is None else env
    if env.get(session.REMOTE_ENV) != "true":
        (say_err or say)(f"moxi cloud setup: runs only inside a Claude Code cloud session "
            f"({session.REMOTE_ENV} is not true here); on your machine, use moxi cloud "
            f"script and moxi cloud start")
        return 1
    _block(say, env)
    found = _clones(say, cwd or os.getcwd(), home(env))
    try:
        from . import settings

        cloud = settings.read(env)
        rows = repos.rows(env)
        record = session.read(env)
    except (ConfigError, OSError, ValueError) as exc:
        say(f"project: skipped (cloud's config in this session can't be read: {exc})")
        say(NOTES_LINE)
        say(guards_line(_hook_state(env)))
        say(f"cloud: {_versions()}; setup stopped at cloud's config")
        return 0
    try:
        project = work_out_project(found, cloud, rows, env)
    except (OSError, ValueError) as exc:
        project = Project(None, f"the session record can't be written: {exc}")
    if project.repo is None:
        say(f"project: skipped ({project.why}); the project's own steps are skipped")
    else:
        say(f"project: done ({project.repo}, "
            + ("recorded" if project.recorded else "as recorded") + ")")
    loadout_repo, memory_repo = needed(project.repo, cloud, rows)
    missing = [r for r in (loadout_repo, memory_repo)
               if r and clones.by_repo(found, r) is None]
    for repo in missing:
        say(f"attach: {repo} (not attached)")
    past = sessions_line(project.repo, rows)
    if past:
        say(past)
    placed = _loadout(say, clones.by_repo(found, loadout_repo) if loadout_repo else None,
                      loadout_repo, record.loadout_path)
    if placed:
        _reads(say)
    _notes(say, project, record, env, cwd or os.getcwd(), no_own_notes=no_own_notes)
    _memory(say, project, memory_repo,
            clones.by_repo(found, memory_repo) if memory_repo else None)
    say(guards_line(_hook_state(env)))
    say(f"cloud: {_versions()}; script made {_script_made(record)}; project "
        f"{project.repo or 'unknown'}; {len(missing)} "
        f"{'repo' if len(missing) == 1 else 'repos'} to attach")
    return 0


__all__ = ["ATTACH_THEN", "BY", "GUARDS_NOT_PLACED", "IMPORT_TIMEOUT_S", "LOADOUT_TIMEOUT_S",
           "NOTES_LINE", "Project", "TURNS_INTERFACE", "data_repos", "guards_line", "needed",
           "run", "sessions_line", "work_out_project"]
