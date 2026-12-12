"""`moxi cloud script`: the setup script for a cloud environment, the same for every
project, and with `--env` the environment variable lines.

`make(env)` reads cloud's settings, the repos table and loadout's `source`, and returns a
`Script`: its text, or the refusal. It writes nothing. The script, in Bash:

1. starts with `# moxi cloud script, made <UTC time>`, then one comment line per `env`
   entry under a line saying to paste them into the environment's Environment variables
   box;
2. installs the core with uv on Python 3.12 (`moxi` from the package index, or `moxi @
   <install_from>#subdirectory=packages/moxi`);
3. runs `moxi install <module> --none --no-skills` for cloud and each module the session
   installs (`--with` the configured extras), and with `install_from` set, one `--from`
   per Moxi distribution that install needs, as this machine's installed metadata names
   them (a module not installed here names only itself);
4. appends the block (`moxi_cloud.block`) to Claude Code's `CLAUDE.md` unless it is
   there already;
5. writes `loadout_repo` and every row of the repos table into the VM's cloud config
   with `moxi config set`, and the session record (`moxi_cloud.session`: `made` and
   `loadout_path`, from `git -C <loadout source> rev-parse --show-prefix`);
6. ends `exit 0`: a step that fails prints its line and the script goes on.

It is refused, naming the fix, when `install_from` is empty and a module it would install
is marked `unreleased` in the core's catalogue; when `loadout_repo` is empty; and when
loadout's `source` is unset or not in a git work tree, since the session finds the
loadout folder by its path inside the repo.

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

from . import block, git, repos, session
from .settings import MODULE, Cloud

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

_REQ = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?")
_EXTRA_MARK = re.compile(r"""extra\s*==\s*["']([^"']+)["']""")


@dataclass(frozen=True)
class Script:
    """A `make`: the script's `text`, or None with the `refused` line."""

    text: str | None = None
    refused: str | None = None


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


def _installs(cloud: Cloud) -> list[tuple[str, tuple[str, ...]]]:
    """Each `moxi install` the script runs: cloud, then the session's modules."""
    out = [(MODULE, tuple(cloud.extras.get(MODULE, ())))]
    out += [(name, tuple(cloud.extras.get(name, ()))) for name in cloud.session_modules()]
    return out


def unreleased(cloud: Cloud) -> list[str]:
    """The modules the script would install that the core's catalogue marks unreleased,
    sorted."""
    from moxi import catalogue, names

    listed = catalogue.load()
    out = set()
    for module, extras in _installs(cloud):
        for dist in distributions(module, extras):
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


def loadout_path(source: str) -> str | None:
    """The loadout folder's path inside its repo, `/`-separated and empty at the top;
    None when `source` is in no git work tree."""
    found = git.run(["rev-parse", "--show-prefix"], cwd=source)
    return found.out.strip("/") if found.ok else None


def _row_value(row: repos.Row) -> str:
    parts = [f"{key} = {json.dumps(getattr(row, key))}" for key in repos.KEYS
             if getattr(row, key)]
    return "{ " + ", ".join(parts) + " }"


def _say(text: str) -> str:
    return f"say {shlex.quote(text)}"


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
    "if command -v flock >/dev/null 2>&1; then "
    "flock -n \"$HOME/.local/state/moxi/cloud/watch.lock\" true 2>/dev/null || "
    "moxi cloud watch >/dev/null 2>&1 & "
    "else moxi cloud watch >/dev/null 2>&1 & fi"
)


def build(cloud: Cloud, *, rows: list[repos.Row], loadout_dir: str, made: str,
          catalogue=None) -> str:
    """The script's text for these settings, rows, loadout path and made time."""
    q = shlex.quote
    out = [f"{HEAD} {made}"]  # noqa: MX7 -- the stamp the environment rebuilds on, in UTC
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
    for module, extras in _installs(cloud):
        argv = ["moxi", "install", module, "--none", "--no-skills"]
        if extras:
            argv += ["--with", ",".join(extras)]
        if cloud.install_from:
            for dist in distributions(module, extras):
                argv += ["--from", _from(dist, cloud.install_from)]
        out.append(" ".join(q(a) for a in argv) + " || "
                   + _say(f"installing {module} failed; the session goes on without it"))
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
            'cloud_state="${XDG_STATE_HOME:-$HOME/.local/state}/moxi/cloud" && '
            'mkdir -p "$cloud_state" && cat > "$cloud_state/notes-catalogue.json" '
            "<<'END_OF_NOTES_CATALOGUE' || " + _say("writing the notes catalogue failed"),
            payload,
            "END_OF_NOTES_CATALOGUE",
            "",
            "# The notes watcher: repo and secrets beside cloud, turns for its hook.",
            "moxi install repo --none --no-skills || " + _say("installing repo failed; the notes watcher is off"),
            "moxi install secrets --none --no-skills || " + _say("installing secrets failed; the notes watcher is off"),
            "moxi install turns --none --no-skills || " + _say("installing turns failed; the notes watcher's hook is off"),
            "moxi cloud watch || " + _say("starting the notes watcher failed"),
            "# A shell starter for shells that read the system-wide start files.",
            "printf '%s\\n' " + q(SHELL_STARTER) + " > /etc/profile.d/moxi-notes-watch.sh 2>/dev/null || true",
            "grep -qxF " + q(SHELL_STARTER) + " /etc/bash.bashrc 2>/dev/null || printf '%s\\n' " + q(SHELL_STARTER) + " >> /etc/bash.bashrc 2>/dev/null || true",
            "# No watcher pid, state, hook or lock file in the cached snapshot.",
            'rm -f "$cloud_state/watch.pid" "$cloud_state/watch.json" "$cloud_state/watch-hook.json" "$cloud_state/watch.lock"',
        ]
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
    if not cloud.install_from:
        held = unreleased(cloud)
        if held:
            return Script(refused=(
                f"{', '.join(held)} {'is' if len(held) == 1 else 'are'} not on the package "
                f"index yet, so the session can't install "
                f"{'it' if len(held) == 1 else 'them'} from there; install from the Moxi "
                f"repo: moxi config set cloud install_from "
                f"git+https://github.com/<owner>/<repo>@<ref>"))
    if not cloud.loadout_repo:
        return Script(refused=(
            "loadout_repo is not set, and a session gets your skills and global "
            "instructions only from your loadout repo: moxi config set cloud loadout_repo "
            "<owner>/<name>"))
    try:
        source = loadout_source()
    except (ConfigError, LookupError) as exc:
        return Script(refused=f"loadout's settings can't be read: {exc}")
    if not source:
        return Script(refused=("loadout's source is not set, so the session can't find the "
                               "loadout folder in its repo: moxi config set loadout source "
                               "<folder>"))
    inside = loadout_path(source)
    if inside is None:
        return Script(refused=(f"loadout's source {source} is in no git work tree, so the "
                               f"session can't find it in {cloud.loadout_repo}; make it a "
                               f"clone of that repo"))
    return Script(text=build(cloud, rows=rows, loadout_dir=inside,
                             made=made if made is not None else made_now(),
                             catalogue=_notes_catalogue()))


__all__ = ["BY", "CONFIG_SET", "ENV_HEAD", "HEAD", "PACKAGES_DIR", "PYTHON",
           "SHELL_STARTER", "Script", "build", "distributions", "env_lines",
           "loadout_path", "loadout_source", "made_now", "make", "unreleased"]
