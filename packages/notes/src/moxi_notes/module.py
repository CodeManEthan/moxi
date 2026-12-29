"""The announcement of Moxi's notes module, which moxi.modules reads.

It offers interfaces 1 to 3 of the API in `moxi_notes.api`: where a session's notes
live, its handoffs folder, the inbox one-offs, the frontmatter reader and validation, in
2 the per-project exports, and in 3 a notes folder as it stood at a moment. Its verb is
`moxi notes`.
"""

#: The announcement schema notes speaks: 6 adds the snapshot timer's words for a person
#: (`title` and `purpose` in `TIMERS`).
ANNOUNCES = 6
INTERFACES = frozenset({1, 2, 3})
API = "moxi_notes.api"
CHOICES = "moxi_notes.module:choices"
#: What `moxi notes` runs, in process, as `main(argv, prog="moxi notes")`.
CLI = "moxi_notes.cli:main"
SUMMARY = 'Where each session keeps its notes, snapshots of the notes repo, and the secret gates that guard it.'
SHORT_SUMMARY = "session notes and snapshots of the notes repo"
#: notes has no page of its own: its snapshot commits show on repo's page.
SHOWN_ON = {"repo": "its snapshot shows"}
OPTIONAL = {
    "projects": "A project's own notes folder, the topic kind, and projects' remove check: "
                "a project is not removed while that would move its notes.",
    "connector": "notes' read tools in the Claude apps, list_notes, read_note and "
                 "search_notes, served by the connector over the notes folder; with "
                 "secrets beside it, `moxi-notes[connector,secrets]`.",
    "secrets": "secrets' personal-data set, by name. secrets is already one of notes' "
               "dependencies and the connector extra brings the set's validators, so "
               "the read tools redact with every chat set without this extra.",
}
GATED = {}
#: The exports table, kept in `exports.toml` beside the config file (`moxi_notes.exports`).
CONFIG_TABLES = {"exports": "moxi_notes.exports:TABLE"}
#: The one variable notes reads from a session's environment, never from its own API's.
SESSION_ENV = {"MOXI_NOTES_DIR": "the session's notes directory, set by the launcher's "
                                 "notes_dir row"}
INTERNAL_ENV = {"MOXI_NOTES_DIR": "set by the launcher for one launch; read from the "
                                  "session's environment, never by notes' API"}
#: The config schema; every key is read at its use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then prefix and exclude.
CONFIG_CHECK = "moxi_notes.settings:check_text"
QUESTIONS = {"guard.home_paths": "Tell an agent when a note it writes spells your home folder or login?"}
QUESTIONS_YES = ("guard.home_paths",)
#: The timer the core writes (systemd, launchd or the Task Scheduler) once its switch is
#: on: a snapshot outside agent sessions. It runs one pass and takes no settle duty.
TIMERS = {"snapshot": {"command": "moxi-notes-snapshot", "args": [], "every": "15m",
                       "switch": "snapshot.timer",
                       "doc": "commit a snapshot of the notes outside agent sessions",
                       "title": "Notes snapshot timer",
                       "purpose": "Commits a snapshot of your notes outside agent "
                                  "sessions, and with exports set up also exports them "
                                  "and lands cloud sessions' notes."}}
#: Asks before taking over an occupied notes folder. For a folder setup can use, it
#: previews the snapshot and sets up the gates, clean filter and snapshot spec.
SETUP = "moxi_notes.setup:setup"
#: Removes the clean filter; repo's own listener removes the pieces and the spec.
TEARDOWN = "moxi_notes.setup:teardown"
DOCTOR = "moxi_notes.doctor:rows"
SEGMENT = None


def choices(env):
    """Read the notes folder's agreement, turn snapshots and Git gate settings."""
    from moxi.choices import OFF, ON, YOURS, Choice
    from moxi.terminal import pasted_line
    from moxi_repo import api

    from . import settings, spec

    places = settings.read()
    root = places.root
    if not spec.agreed(root):
        return [Choice("notes", YOURS, f"notes leaves {root} alone", "moxi notes setup")]

    key = "snapshot.session_end"
    runs = places.settings[key]
    rows = [Choice("notes", ON if runs else OFF, f"Snapshots of {root} after agent turns",
                   f"moxi config set notes {key} {str(not runs).lower()}", key=key)]

    registered, = api.status(root)
    enabled = {piece["id"] for piece in registered["pieces"] if piece["enabled"]}
    gates = (("notes/secret-gate", "commit"), ("notes/push-gate", "push"))
    for state in (ON, OFF):
        ids = [gate for gate, _ in gates if (gate in enabled) == (state == ON)]
        if not ids:
            continue
        events = " and ".join(event for gate, event in gates if gate in ids)
        change = ("moxi notes setup" if state == OFF else ", then ".join(
            pasted_line(["moxi", "repo", "git-hooks", "disable", str(root), gate])
            for gate in ids))
        rows.append(Choice("notes", state, f"Secret checks on {events} in {root}", change))
    return rows
