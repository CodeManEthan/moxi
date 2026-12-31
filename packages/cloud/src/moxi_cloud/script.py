"""`moxi cloud script`: the setup script for a cloud environment, the same for every
project, and with `--env` the environment variable lines.

`make(env)` reads cloud's settings, the repos table and loadout's `source`, and with
`session_guards.enabled` on the guards that are on for Claude Code (turns' `cloud_guards`,
interface 11), and returns a `Script`: its text, or the refusal. It writes nothing. The
script, in Bash:

1. starts with `# moxi cloud script, made <UTC time>`; with the switch on, then the lines
   that tell you what it carries (`told`: each guard, setting and guard file, who can
   read them, and that the script is for Claude's hosted environments alone), each a
   comment; then one comment line per `env` entry under a line saying to paste them into
   the environment's Environment variables box;
2. installs the core with uv on Python 3.12 (`moxi` from the package index, or `moxi @
   <install_from>#subdirectory=packages/moxi`);
3. runs `moxi install <module> --none --no-skills` for cloud and each module the session
   installs (`--with` the configured extras), and with `install_from` set, one `--from`
   per Moxi distribution that install needs, as this machine's installed metadata names
   them (a module not installed here names only itself). With `sessions_repo` set in
   any readable row of the repos table, sessions is installed too, with its `secrets`
   extra, so `moxi sessions read` opens the past sessions `moxi cloud past-sessions`
   pulls. Every install comes from
   `_installs`, which names each module once: the notes watcher's repo, secrets and turns
   and the guards' modules sit in their own parts below, and a module an earlier part
   installs is not installed again;
4. appends the block (`moxi_cloud.block`) to Claude Code's `CLAUDE.md` unless it is
   there already;
5. writes `loadout_repo` and every row of the repos table into the VM's cloud config
   with `moxi config set`, and the session record (`moxi_cloud.session`: `made` and
   `loadout_path`, from `git -C <loadout source> rev-parse --show-prefix`);
6. with notes' catalogue, writes it and starts the notes watcher;
7. with `session_guards.enabled` on, carries your guards: installs turns and each guard's
   module, sets each setting the guards name with `moxi config set --by ... -- MODULE KEY
   VALUE` (the `--` keeps a value with a leading dash a value), writes each guard file of
   yours under turns' config folder in the session (`moxi config turns path`) with
   `printf %s`, sets turns' `guards.run` to the guards' ids and those files, and last
   pipes the expectations, byte for byte, to `moxi turns cloud-hook enable --expect -`,
   which seals only what matches;
8. ends `exit 0`: a step that fails prints its line and the script goes on. Whether a
   call is ever allowed without asking is decided by the last step alone, from what is
   there.

It is refused, naming the fix, when `install_from` is empty and a module it would install
is marked `unreleased` in the core's catalogue (the session's modules and, with the
switch on, the guards' modules); when `loadout_repo` is empty; and when loadout's `source`
is unset or not in a git work tree, since the session finds the loadout folder by its path
inside the repo. With the switch on it is refused, and no script is made, when turns isn't
installed, doesn't load or has no interface 11; when `cloud_guards` refuses, each of its
reasons on a line of its own; and when the text passes `BOX_MAX_BYTES`, naming its size and
what takes the most room.

The text is plain ASCII apart from what the settings hold, with `\\n` line ends;
`moxi cloud script` writes it to stdout as UTF-8 bytes on every system.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import block, git, repos, session
from .settings import MODULE, SESSION_GUARDS_SWITCH, Cloud

#: What the script's first line says before its made time.
HEAD = "# moxi cloud script, made"
#: The line the env comments sit under.
ENV_HEAD = ("# Environment variables (paste these into the environment's Environment "
            "variables box):")
#: The Python the core is installed on.
PYTHON = "3.12"
#: Who `moxi config set` records as the setter in the VM.
BY = "moxi cloud script"
#: How the script sets one of cloud's keys or rows in the VM.
CONFIG_SET = f"moxi config set {MODULE}"
#: Where each Moxi distribution sits in the repository.
PACKAGES_DIR = "packages"
#: How the script sets a setting your guards name: the `--` keeps a value a value.
GUARD_SET = f"moxi config set --by {shlex.quote(BY)} --"
#: turns, and the interface that carries the guards into a cloud session.
TURNS = "turns"
TURNS_INTERFACE = 11
#: turns' setting of the guards that run whatever their switch says.
TURNS_RUN_KEY = "guards.run"
#: sessions, which the script installs with its `secrets` extra when a row sets
#: `sessions_repo`.
SESSIONS = "sessions"
SESSIONS_EXTRA = "secrets"
#: The most the Setup script box takes from a file, in UTF-8 bytes.
BOX_MAX_BYTES = 64_000
#: The settings the script sets already, with the same value as a guard's.
SET_ALREADY = frozenset({(MODULE, "loadout_repo")})
#: What the script and `moxi cloud script` say of who can read what it carries.
READABLE = ("Anyone who uses the environment can read the script, so these and their "
            "values, paths of your machine included.")
#: What they say of a computer of your own that serves cloud sessions.
SELF_HOSTED = ("This script is for Claude's hosted environments. Run on a computer of your "
               "own that serves cloud sessions (a self-hosted runner), it opens that "
               "computer: sessions there run what your guards don't refuse, without "
               "asking.")

_REQ = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?")
_EXTRA_MARK = re.compile(r"""extra\s*==\s*["']([^"']+)["']""")


@dataclass(frozen=True)
class Script:
    """A `make`: the script's `text`, or None with the `refused` line. With
    `session_guards.enabled` on, `carried` is turns' `CloudGuards` once they could be
    carried; `told` the lines that say what the script carries, and for each repos row
    that holds a key another took the place of, the line that says so
    (`repos.replaced_line`); `refused_for_guards` is true when the refusal is one of the
    switch's own."""

    text: str | None = None
    refused: str | None = None
    carried: Any = None
    told: tuple[str, ...] = ()
    refused_for_guards: bool = False


@dataclass(frozen=True)
class Install:
    """One `moxi install` of the script: the module, its extras from the `extras` table,
    the script's `part` it sits in, and what its failure line says after `installing
    <module> failed; `."""

    module: str
    extras: tuple[str, ...]
    part: str
    fails: str


def env_lines(cloud: Cloud) -> list[str]:
    """`--env`'s lines, `NAME=value`, in the table's order."""
    return [f"{name}={value}" for name, value in cloud.env.items()]


def made_now() -> str:
    """The time now in UTC, as the script's first line and the session record hold it."""
    now = datetime.datetime.now(datetime.UTC)
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: MX7 -- a stored UTC stamp, read back by setup


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requires(dist: str) -> list[str]:
    from importlib import metadata

    try:
        return list(metadata.distribution(dist).requires or ())
    except metadata.PackageNotFoundError:
        return []


def distributions(module: str, extras: tuple[str, ...] = ()) -> list[str]:
    """The Moxi distributions `moxi install <module>` with `extras` installs, the
    module's own first, as this machine's installed metadata names them; the core,
    `moxi`, is left out. A distribution not installed here names only itself."""
    from moxi import names

    seen: dict[str, set[str]] = {}
    todo = [(_norm(names.distribution(module)), {_norm(e) for e in extras})]
    while todo:
        dist, wanted = todo.pop(0)
        have = seen.get(dist)
        if have is not None and wanted <= have:
            continue
        seen[dist] = (have or set()) | wanted
        for line in _requires(dist):
            req, _, marker = line.partition(";")
            found = _REQ.match(req)
            if found is None:
                continue
            name = _norm(found.group(1))
            if not name.startswith(f"{names.HARNESS}-"):
                continue
            extra = _EXTRA_MARK.search(marker)
            if extra is not None and _norm(extra.group(1)) not in seen[dist]:
                continue
            subs = {_norm(e) for e in (found.group(2) or "").split(",") if e.strip()}
            todo.append((name, subs))
    return list(seen)


def _from(dist: str, install_from: str) -> str:
    from moxi import names

    package_dir = dist[len(names.HARNESS) + 1:] if dist != names.HARNESS else names.HARNESS
    return f"{dist} @ {install_from}#subdirectory={PACKAGES_DIR}/{package_dir}"


#: The script's parts that install modules, in its order.
SESSION_PART, NOTES_PART, GUARDS_PART = "session", "notes", "guards"
#: The notes watcher's modules, and what each one's failure turns off.
NOTES_INSTALLS = (("repo", "the notes watcher is off"),
                  ("secrets", "the notes watcher is off"),
                  ("turns", "the notes watcher's hook is off"))


def _installs(cloud: Cloud, *, notes: bool = False, guards: tuple[str, ...] = (),
              sessions: bool = False) -> list[Install]:
    """Each `moxi install` the script runs, each module once, in the script's order:
    cloud, then the session's modules, with `sessions` sessions among them with its
    `secrets` extra; with `notes`, the notes watcher's; then turns and the `guards`
    modules. A module an earlier part installs says in its failure line that the guards
    need it too."""
    wanted = [(MODULE, SESSION_PART, "the session goes on without it")]
    wanted += [(name, SESSION_PART, "the session goes on without it")
               for name in cloud.session_modules()]
    if sessions:
        wanted.append((SESSIONS, SESSION_PART, "moxi sessions read can't open the past "
                                               "sessions moxi cloud past-sessions pulls"))
    if notes:
        wanted += [(name, NOTES_PART, fails) for name, fails in NOTES_INSTALLS]
    needed = (TURNS, *sorted(set(guards) - {TURNS})) if guards else ()
    out: dict[str, Install] = {}
    for name, part, fails in wanted:
        if name in needed:
            fails += ", and your guards allow nothing"
        extras = tuple(cloud.extras.get(name, ()))
        if sessions and name == SESSIONS and SESSIONS_EXTRA not in extras:
            extras += (SESSIONS_EXTRA,)
        out.setdefault(name, Install(name, extras, part, fails))
    for name in needed:
        out.setdefault(name, Install(name, tuple(cloud.extras.get(name, ())), GUARDS_PART,
                                     "your guards allow nothing in this session"))
    return list(out.values())


def unreleased(cloud: Cloud, *, guards: tuple[str, ...] = (),
               sessions: bool = False) -> list[str]:
    """The modules the script would install that the core's catalogue marks unreleased,
    sorted: the session's (with `sessions`, sessions too) and the `guards` modules, not
    the notes watcher's."""
    from moxi import catalogue, names

    listed = catalogue.load()
    out = set()
    for install in _installs(cloud, guards=guards, sessions=sessions):
        for dist in distributions(install.module, install.extras):
            name = dist[len(names.HARNESS) + 1:]
            entry = listed.get(name)
            if entry is not None and entry.unreleased:
                out.add(name)
    return sorted(out)


def loadout_source() -> str:
    """loadout's `source` setting, read through the core's config, or empty."""
    from moxi import config, modules

    found = modules.load("loadout")
    if not found.ok:
        raise LookupError(f"loadout is {found.state}: {found.reason}")
    value = config.load("loadout", config.schema_for(found))["source"]
    return os.fspath(value) if value else ""


def wants_sessions(rows: list[repos.Row]) -> bool:
    """Whether a readable row of the repos table sets `sessions_repo`."""
    return any(row.sessions_repo and not row.problem for row in rows)


def _row_value(row: repos.Row) -> str:
    parts = [f"{key} = {json.dumps(getattr(row, key))}" for key in repos.KEYS
             if getattr(row, key)]
    return "{ " + ", ".join(parts) + " }"


def _say(text: str) -> str:
    return f"say {shlex.quote(text)}"


def _one_line(text: str) -> str:
    """`text` with its line ends as blanks, so a comment or a `say` stays one line."""
    return text.replace("\r", " ").replace("\n", " ")


def word(text: str) -> str:
    """`text` as one shell word on one line: `shlex.quote`'s, or where it holds a control
    character (a newline, a carriage return), Bash's `$'...'` with each such character,
    each backslash and each quote escaped. A NUL can't be in a shell word, so a value
    holding one doesn't arrive whole, and the seal sees that."""
    if not any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text):
        return shlex.quote(text)
    out = []
    for ch in text:
        if ch in "\\'":
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "$'" + "".join(out) + "'"


def _install_line(cloud: Cloud, install: Install) -> str:
    q = shlex.quote
    argv = ["moxi", "install", install.module, "--none", "--no-skills"]
    if install.extras:
        argv += ["--with", ",".join(install.extras)]
    if cloud.install_from:
        for dist in distributions(install.module, install.extras):
            argv += ["--from", _from(dist, cloud.install_from)]
    return " ".join(q(a) for a in argv) + " || " + _say(
        f"installing {install.module} failed; {install.fails}")


# -- your guards in the session ----------------------------------------------------------

def _file_guards(carried) -> dict[str, tuple[str, ...]]:
    """Each carried file's guard ids by its path, as the expectations name them."""
    try:
        files = json.loads(carried.expectations)["files"]
        return {f["path"]: tuple(f["guards"]) for f in files}
    except (ValueError, KeyError, TypeError):
        return {}


def guard_count(carried) -> int:
    """How many guards `carried` (turns' `CloudGuards`) holds: the modules' and the
    files'."""
    return len(carried.guards) + sum(map(len, _file_guards(carried).values()))


def told(carried) -> tuple[str, ...]:
    """The lines that say what the script carries into the session, and who can read it."""
    in_files = _file_guards(carried)
    out = [f"With {SESSION_GUARDS_SWITCH} on, this script carries your guards into cloud "
           "sessions, where what they don't refuse runs without asking you:"]
    out += [f"  guard: {i}" for i in carried.guards]
    for file in carried.files:
        ids = in_files.get(file.path, ())
        out.append(f"  guard file: {file.source}, written as {file.path} in turns' config "
                   f"folder" + (f" (guards {', '.join(ids)})" if ids else ""))
    out += [f"  setting: {s.module} {s.key}" for s in _settings(carried)]
    out += [READABLE, SELF_HOSTED]
    return tuple(_one_line(line) for line in out)


def _settings(carried) -> list:
    """The carried settings the guards part sets: not turns' `guards.run`, which the part
    sets itself."""
    return [s for s in carried.settings if (s.module, s.key) != (TURNS, TURNS_RUN_KEY)]


def _file_line(file) -> str:
    q = word
    file_dir = file.path.rpartition("/")[0]
    return (f'[ -n "$turns_dir" ] && mkdir -p "$turns_dir"/{q(file_dir)} && printf %s '
            f'{q(file.text)} > "$turns_dir"/{q(file.path)} || '
            + _say(_one_line(f"writing your guard file {file.path} failed")))


def _enable_line(carried) -> str:
    return (f"printf %s {word(carried.expectations)} | moxi {TURNS} cloud-hook "
            "enable --expect - || " + _say(
                "your guards don't decide in this session, and Claude Code asks as usual; "
                "moxi cloud setup says why"))


def _guards_part(cloud: Cloud, carried, *, notes: bool, sessions: bool = False
                 ) -> list[str]:
    """The script's lines that carry your guards, after everything else, each step on
    one line."""
    q = word
    out = ["", "# Your guards: turns and the guards' modules, the settings they name, your",
           "# guard files, guards.run, and last the hook, which seals only what matches."]
    out += [_install_line(cloud, i) for i in _installs(cloud, notes=notes,
                                                       guards=carried.modules,
                                                       sessions=sessions)
            if i.part == GUARDS_PART]
    for setting in _settings(carried):
        if (setting.module, setting.key) in SET_ALREADY:
            continue
        out.append(" ".join([GUARD_SET, *(q(a) for a in (setting.module, setting.key,
                                                          setting.text))])
                   + " || " + _say(f"setting {setting.module} {setting.key} failed"))
    out += [
        'turns_dir=""',
        f'turns_config="$(moxi config {TURNS} path)" && turns_dir="$(dirname '
        '"$turns_config")" || ' + _say("finding turns' config folder failed; your guard "
                                       "files and guards.run aren't set"),
    ]
    out += [_file_line(f) for f in carried.files]
    run = [f'[ -n "$turns_dir" ]', " ".join([GUARD_SET, TURNS, TURNS_RUN_KEY,
                                              q(json.dumps(list(carried.guards)))])]
    run += [f'moxi config set --by {q(BY)} --add="$turns_dir"/{q(f.path)} -- {TURNS} '
            f"{TURNS_RUN_KEY}" for f in carried.files]
    out.append(" && ".join(run) + " || " + _say(f"setting {TURNS} {TURNS_RUN_KEY} failed"))
    out.append(_enable_line(carried))
    return out


def _notes_catalogue():
    """notes' judged catalogue at interface 2, or None without it."""
    from moxi import modules
    found = modules.load("notes", interface=2)
    if not found.ok or found.api is None:
        return None
    try:
        return list(found.api.catalogue())
    except Exception:  # noqa: BLE001
        return None


SHELL_STARTER = (
    "moxi cloud watch >/dev/null 2>&1 &"
)


def build(cloud: Cloud, *, rows: list[repos.Row], loadout_dir: str, made: str,
          catalogue=None, carried=None) -> str:
    """The script's text for these settings, rows, loadout path and made time; with
    `carried` (turns' `CloudGuards`), the part that carries your guards too."""
    q = shlex.quote
    out = [f"{HEAD} {made}"]  # noqa: MX7 -- the stamp the environment rebuilds on, in UTC
    if carried is not None:
        out += [f"# {line}" for line in told(carried)]
    if cloud.env:
        out.append(ENV_HEAD)
        out += [f"#   {line}".replace("\n", " ") for line in env_lines(cloud)]
    out += [
        "",
        "# A step that fails prints its line and the script goes on: a setup script that",
        "# exits non-zero fails the session.",
        "say() { printf 'moxi cloud script: %s\\n' \"$*\" >&2; }",
        "",
        "# The core, with uv on Python " + PYTHON + ".",
    ]
    core = _from("moxi", cloud.install_from) if cloud.install_from else "moxi"
    out.append(f"uv tool install --python {PYTHON} {q(core)} || "
               + _say("installing the core failed; moxi cloud setup won't run"))
    out.append('bin_dir="$(uv tool dir --bin 2>/dev/null)" && export PATH="$bin_dir:$PATH"')
    out += ["", "# cloud and the session's modules; loadout places the skills in the "
                "session."]
    sessions = wants_sessions(rows)
    installs = _installs(cloud, notes=catalogue is not None,
                         guards=carried.modules if carried is not None else (),
                         sessions=sessions)
    out += [_install_line(cloud, i) for i in installs if i.part == SESSION_PART]
    out += [
        "",
        "# The block that tells the session's agent to run moxi cloud setup.",
        'claude_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"',
        f'if ! grep -qxF {q(block.START)} "$claude_dir/{block.FILE}" 2>/dev/null; then',
        '  mkdir -p "$claude_dir" && cat >> "$claude_dir/' + block.FILE
        + "\" <<'END_OF_CLOUD_BLOCK' || " + _say("writing the block failed"),
        *block.text().splitlines(),
        "END_OF_CLOUD_BLOCK",
        "fi",
        "",
        "# cloud's settings in the session: the loadout repo, the repos table and the",
        "# session record.",
    ]
    setter = ["--by", BY]
    out.append(" ".join([CONFIG_SET, *(q(a) for a in ["loadout_repo", cloud.loadout_repo,
                                                       *setter])])
               + " || " + _say("setting loadout_repo failed"))
    for row in rows:
        if row.problem:
            out.append(f"# repos row {row.name} left out: it {row.problem}".replace("\n", " "))
            continue
        out.append(" ".join([CONFIG_SET, *(q(a) for a in [f"{repos.NAME}.{row.name}",
                                                           _row_value(row), *setter])])
                   + " || " + _say(f"setting the repos row {row.name} failed"))
    out += [
        'cloud_config="$(moxi config cloud path)" && cloud_dir="$(dirname "$cloud_config")" '
        '&& mkdir -p "$cloud_dir" && cat > "$cloud_dir/' + session.FILE + '" '
        "<<'END_OF_SESSION_RECORD' || " + _say("writing the session record failed"),
        f"made = {json.dumps(made)}",
        f"loadout_path = {json.dumps(loadout_dir)}",
        "END_OF_SESSION_RECORD",
    ]
    if catalogue is not None:
        payload = json.dumps({"made": made, "catalogue": catalogue})
        out += [
            "",
            "# notes' catalogue, judged on the machine, for names in the session.",
            'cloud_state="${MOXI_HOME:+$MOXI_HOME/state/cloud}"; '
            '[ -n "$cloud_state" ] || cloud_state="${XDG_STATE_HOME:-$HOME/.local/state}/moxi/cloud"; '
            'export cloud_state; '
            'mkdir -p "$cloud_state" && cat > "$cloud_state/notes-catalogue.json" '
            "<<'END_OF_NOTES_CATALOGUE' || " + _say("writing the notes catalogue failed"),
            payload,
            "END_OF_NOTES_CATALOGUE",
            "",
            "# The notes watcher: repo and secrets beside cloud, turns for its hook.",
            *(_install_line(cloud, i) for i in installs if i.part == NOTES_PART),
            "moxi cloud watch || " + _say("starting the notes watcher failed"),
            "# A shell starter for shells that read the system-wide start files.",
            "printf '%s\\n' " + q(SHELL_STARTER) + " > /etc/profile.d/moxi-notes-watch.sh 2>/dev/null || true",
            "grep -qxF " + q(SHELL_STARTER) + " /etc/bash.bashrc 2>/dev/null || printf '%s\\n' " + q(SHELL_STARTER) + " >> /etc/bash.bashrc 2>/dev/null || true",
            "# No watcher pid, state, hook file or work tree in the cached snapshot.",
            'rm -f "$cloud_state/watch.pid" "$cloud_state/watch.json" "$cloud_state/watch-hook.json"',
            'rm -rf "$cloud_state/notes-trees"',
        ]
    if carried is not None:
        out += _guards_part(cloud, carried, notes=catalogue is not None, sessions=sessions)
    out += ["", "exit 0"]
    return "\n".join(out) + "\n"


def make(env: Mapping[str, str] | None = None, *, made: str | None = None) -> Script:
    """The script for the settings now, or the refusal. Never raises for a refusal."""
    from moxi.config import ConfigError

    from . import settings

    try:
        cloud = settings.read(env)
        rows = repos.rows(env)
    except ConfigError as exc:
        return Script(refused=str(exc))
    made = made if made is not None else made_now()
    carried = None
    if cloud.session_guards:
        carried, why = carry(env, made=made)
        if carried is None:
            return Script(refused=why, refused_for_guards=True)
    inside, why = _rest(cloud, carried, sessions=wants_sessions(rows))
    if inside is None:
        return Script(refused=why, carried=carried)
    text = build(cloud, rows=rows, loadout_dir=inside, made=made,
                 catalogue=_notes_catalogue(), carried=carried)
    replaced = tuple(line for line in map(repos.replaced_line, rows) if line)
    if carried is None:
        return Script(text=text, told=replaced)
    size = len(text.encode("utf-8"))
    if size > BOX_MAX_BYTES:
        return Script(refused=_too_large(size, text, carried), carried=carried,
                      refused_for_guards=True)
    return Script(text=text, carried=carried, told=told(carried) + replaced)


def carry(env: Mapping[str, str] | None = None, *, made: str):
    """turns' `CloudGuards` for the guards that are on here, with the expectations made
    at `made`, or None and the refusal: turns isn't installed, doesn't load or has no
    interface 11, or `cloud_guards` refuses. Never raises."""
    from moxi import modules

    off = f"or turn it off: moxi config set {MODULE} {SESSION_GUARDS_SWITCH} false"
    head = f"{SESSION_GUARDS_SWITCH} is on"
    found = modules.load(TURNS, interface=TURNS_INTERFACE)
    if not found.ok or found.api is None:
        plain = modules.load(TURNS)
        if plain.state == modules.ABSENT:
            return None, (f"{head} and turns is not installed, so no guard of yours can "
                          f"decide in a cloud session: install it with moxi install "
                          f"{MODULE} --with {TURNS}, {off}")
        if plain.state != modules.PRESENT or TURNS_INTERFACE in plain.interfaces:
            return None, (f"{head} and turns doesn't load ({found.reason or plain.reason}), "
                          f"so no guard of yours can go into a cloud session: install it "
                          f"again with moxi install {TURNS}, {off}")
        return None, (f"{head} and turns {plain.version} has no interface "
                      f"{TURNS_INTERFACE}, which carries your guards into a cloud session "
                      f"({found.reason}): install a newer one with moxi install {TURNS}, "
                      f"{off}")
    api = found.api
    try:
        return api.cloud_guards(env=env, made=made), ""
    except api.CloudGuardsError as exc:
        reasons = [_one_line(r) for r in exc.reasons] or [str(exc)]
    except Exception as exc:  # noqa: BLE001 - whatever breaks, no guard is carried
        reasons = [f"reading your guards failed: {type(exc).__name__}: {exc}"]
    return None, "\n".join([f"{head}, and your guards can't go into a cloud session "
                             "whole:", *(f"  {r}" for r in reasons),
                             f"Fix each, {off}"])


def _too_large(size: int, text: str, carried) -> str:
    """The refusal of a text of `size` bytes, naming what takes the most room."""
    def width(line: str) -> int:
        return len(line.encode("utf-8")) + 1

    lines = text.splitlines()
    room = {f"your guard file {f.source}": width(_file_line(f)) for f in carried.files}
    room["your guards' expectations"] = width(_enable_line(carried))
    room["the block for CLAUDE.md"] = len(block.text().encode("utf-8"))
    for i, line in enumerate(lines[:-1]):
        if line.endswith("<<'END_OF_NOTES_CATALOGUE' || "
                         + _say("writing the notes catalogue failed")):
            room["notes' catalogue"] = width(lines[i + 1])
    for what, starts in (("the settings your guards name", GUARD_SET),
                         ("the repos rows", f"{CONFIG_SET} {repos.NAME}."),
                         ("the installs", "moxi install ")):
        room[what] = sum(width(line) for line in lines if line.startswith(starts))
    most = max(room, key=lambda what: room[what])
    return _one_line(
        f"the script would be {size:,} bytes, more than the {BOX_MAX_BYTES:,} the cloud "
        f"environment's Setup script box takes from a file; {most} takes the most room "
        f"({room[most]:,} bytes). Make it smaller, or turn your guards in cloud sessions "
        f"off: moxi config set {MODULE} {SESSION_GUARDS_SWITCH} false")


def _rest(cloud: Cloud, carried, *, sessions: bool = False) -> tuple[str | None, str]:
    """The loadout folder's path inside its repo, or None and the refusal's line."""
    from moxi.config import ConfigError

    if not cloud.install_from:
        held = unreleased(cloud, guards=carried.modules if carried is not None else (),
                          sessions=sessions)
        if held:
            return None, (
                f"{', '.join(held)} {'is' if len(held) == 1 else 'are'} not on the package "
                f"index yet, so the session can't install "
                f"{'it' if len(held) == 1 else 'them'} from there; install from the Moxi "
                f"repo: moxi config set cloud install_from "
                f"git+https://github.com/<owner>/<repo>@<ref>")
    if not cloud.loadout_repo:
        return None, ("loadout_repo is not set, and a session gets your skills and global "
                      "instructions only from your loadout repo: moxi config set cloud "
                      "loadout_repo <owner>/<name>")
    try:
        source = loadout_source()
    except (ConfigError, LookupError) as exc:
        return None, f"loadout's settings can't be read: {exc}"
    if not source:
        return None, ("loadout's source is not set, so the session can't find the loadout "
                      "folder in its repo: moxi config set loadout source <folder>")
    prefix = git.ask_prefix(source) if os.path.isdir(source) else git.Told(None)
    if prefix.unread:
        return None, (f"git gives no work tree for loadout's source {source}: "
                      f"{prefix.unread}")
    inside = prefix.value
    if inside is None:
        return None, (f"loadout's source {source} is in no git work tree, so the session "
                      f"can't find it in {cloud.loadout_repo}; make it a clone of that repo")
    return inside, ""


__all__ = ["BOX_MAX_BYTES", "BY", "CONFIG_SET", "ENV_HEAD", "GUARD_SET", "HEAD",
           "PACKAGES_DIR", "PYTHON", "READABLE", "SELF_HOSTED", "SESSIONS", "SESSIONS_EXTRA",
           "SET_ALREADY", "SHELL_STARTER", "TURNS_INTERFACE", "Install", "Script", "build",
           "carry", "distributions", "env_lines", "guard_count", "loadout_source", "made_now",
           "make", "told", "unreleased", "wants_sessions", "word"]
