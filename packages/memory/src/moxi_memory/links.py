"""memory's optional links, comms, the launcher, notes, projects and repo, each reached through
`moxi.modules.load` at the moment it is needed. `session_names` is the one that comes
another way: comms offers it in an extension group that memory owns.

A link is in one of three states:

- `READY`: the module is installed and offers the interface memory speaks; `api` is its
  API module.
- `NONE`: the module is not installed, or is installed without that interface. memory
  runs as it does without it: no identities without comms, no launch kinds without the
  launcher, no fork's own turns in an export without a launcher that says where each
  fork began, a recall that reads past sessions only without notes, and, without repo,
  an export that writes its files and leaves the commit and push to the user (an
  address of the project's own repo is still refused), and a
  snapshot that freezes no repo.
- `FAILING`: the module is installed and offers the interface, but loading it failed.
  A caller treats it as a link it can't ask this time, not as a missing one.

Each call asks `moxi.modules` again, which keeps what it loaded for the process, so a
long-running caller sees a module installed after it started. Standard library at
import.
"""

from __future__ import annotations

from typing import Any, NamedTuple

READY = "ready"
NONE = "none"
FAILING = "failing"
#: How a `NONE` link's reason says the module is installed without the interface.
NO_INTERFACE = "doesn't offer interface"

#: The comms interface memory speaks: `caller_identity` and `session_of`.
COMMS = "comms"
COMMS_INTERFACE = 2
#: The extension group comms offers its session names in: the entry named `comms` loads an
#: object with `caller_identity` and `session_of`, as comms' API has them, and little else
#: of comms with it.
SESSION_NAMES_GROUP = "moxi.memory.session_names"
#: The launcher interface memory speaks: `launch_kind` and `launch_kinds`.
LAUNCHER = "launcher"
LAUNCHER_INTERFACE = 1
#: The launcher interface a chat recall speaks: `launch_child`, which launches the
#: chat-recall child preset for the recall tool, and `wait_report`, its checked report.
LAUNCHER_CHILD_INTERFACE = 5
#: The launcher interface an export speaks: `fork_points`, where each fork began, so a
#: fork's own turns are exported without the turns it copied.
LAUNCHER_FORK_INTERFACE = 6
#: The notes interface memory speaks: `notes_dir`, `root` and `NOTES_DIR_ENV`.
NOTES = "notes"
NOTES_INTERFACE = 1
#: The projects interface the connector's `Recent sessions` section speaks: `get` and
#: `list_projects`, the project an identifier names.
PROJECTS = "projects"
PROJECTS_INTERFACE = 1
#: The repo interface memory's export speaks: the committer (`Spec`, `commit`).
REPO = "repo"
REPO_INTERFACE = 1


class Link(NamedTuple):
    """One optional link: its state, its API module when `READY`, and why when not."""

    state: str
    api: Any = None
    reason: str = ""

    @property
    def ready(self) -> bool:
        return self.state == READY


def load(name: str, interface: int) -> Link:
    """The link to module `name` speaking `interface`. Never raises."""
    try:
        from moxi import modules

        if not modules.available(name):
            return Link(NONE, reason=f"{name} is not installed")
        found = modules.load(name)
        if found.state == modules.ABSENT:
            return Link(NONE, reason=found.reason or f"{name} is not installed")
        if found.state != modules.PRESENT:
            return Link(FAILING, reason=found.reason)
        if interface not in found.interfaces:
            return Link(NONE, reason=f"{name} {found.version} {NO_INTERFACE} "
                                     f"{interface}")
        found = modules.load(name, interface=interface)
        if not found.ok or found.api is None:
            return Link(FAILING, reason=found.reason or f"{name} has no API module")
        return Link(READY, found.api)
    except Exception as exc:  # noqa: BLE001 - a link that can't load is one we can't ask
        return Link(FAILING, reason=f"loading {name} failed: {exc}")


def comms() -> Link:
    """The link to comms, for a session's identity."""
    return load(COMMS, COMMS_INTERFACE)


def session_names() -> Link:
    """The link to comms for the caller's name and the session behind a name alone, for a
    command that a person waits for: comms' entry in `SESSION_NAMES_GROUP`, or `comms()`
    where the installed comms offers none or not the interface memory speaks."""
    from moxi import modules

    found = modules.announced(COMMS)
    if found.state == modules.PRESENT and COMMS_INTERFACE in found.interfaces:
        for entry in modules.extensions(SESSION_NAMES_GROUP, module=COMMS):
            if entry.name == COMMS:
                try:
                    return Link(READY, entry.load())
                except modules.ExtensionError as exc:
                    return Link(FAILING, reason=exc.reason)
    return comms()


def launcher() -> Link:
    """The link to the launcher, for a session's launch kind."""
    return load(LAUNCHER, LAUNCHER_INTERFACE)


def launcher_child() -> Link:
    """The link to the launcher that launches a child preset for a caller and reads its
    report back, for a chat recall."""
    return load(LAUNCHER, LAUNCHER_CHILD_INTERFACE)


def launcher_forks() -> Link:
    """The link to the launcher that says where each fork began, for an export."""
    return load(LAUNCHER, LAUNCHER_FORK_INTERFACE)


def projects() -> Link:
    """The link to projects, for the project a chat's identifier names."""
    return load(PROJECTS, PROJECTS_INTERFACE)


def repo() -> Link:
    """The link to repo, for the commit and push of an export and a snapshot's repo clones."""
    return load(REPO, REPO_INTERFACE)


def notes() -> Link:
    """The link to notes, for the notes a recall reads."""
    return load(NOTES, NOTES_INTERFACE)


__all__ = [
    # keep-sorted start
    "COMMS",
    "COMMS_INTERFACE",
    "FAILING",
    "LAUNCHER",
    "LAUNCHER_CHILD_INTERFACE",
    "LAUNCHER_FORK_INTERFACE",
    "LAUNCHER_INTERFACE",
    "Link",
    "NONE",
    "NOTES",
    "NOTES_INTERFACE",
    "NO_INTERFACE",
    "PROJECTS",
    "PROJECTS_INTERFACE",
    "READY",
    "REPO",
    "REPO_INTERFACE",
    "SESSION_NAMES_GROUP",
    "comms",
    "launcher",
    "launcher_child",
    "launcher_forks",
    "load",
    "notes",
    "projects",
    "repo",
    "session_names",
    # keep-sorted end
]
