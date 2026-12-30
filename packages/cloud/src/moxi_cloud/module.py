"""The announcement of Moxi's cloud module, which moxi.modules reads.

cloud sets up a Claude Code cloud session with the Moxi modules you pick and the
project's data: `moxi cloud script` prints the cloud environment's setup script, `moxi
cloud start` gets the project's data ready and starts a session (a link, or `claude
--cloud` with `--cli`), and `moxi cloud setup` runs inside the session. It requires
loadout, read through loadout's interface 1, and takes memory, projects and sessions
(sessions' interface 18, for the session `start --cli` started) as optional links. With
turns it offers the trigger gate, the guard `cloud.triggers`, which judges a cloud task
before it starts against rounds' commissioned builds (rounds optional) under two switches
of its own, both off by default, and keeps a ledger of the triggers each
RemoteTrigger result shows, which `moxi cloud triggers check` joins with the gate's
admissions and tells, once each, through comms (optional).
"""

INTERFACES = frozenset({1, 2, 3})
API = "moxi_cloud.api"
#: The verb `moxi cloud`: script, start, setup and triggers check.
CLI = "moxi_cloud.cli:main"
SUMMARY = ("Set up a Claude Code cloud session with your chosen Moxi modules and the "
           "project's data")
SHORT_SUMMARY = "Claude Code cloud sessions with your modules"
OPTIONAL = {
    "comms": "moxi cloud triggers check tells what it finds through comms' teller: each "
             "admitted build to its round's lead, the rest to triggers_check.tell; without "
             "comms it prints them.",
    "memory": "start has memory export the project's past sessions, and setup hands the "
              "attached export to memory in the session.",
    "notes": "a project's notes in its cloud sessions: start gives its export, picks "
             "at launch, the VM catalogue and the doctor's export lines.",
    "projects": "moxi cloud start KEY takes a projects key, from any folder.",
    "repo": "the notes watcher's commits and pushes go through repo's one committer "
            "in the session.",
    "rounds": "the trigger gate's round half reads the stage a brief's commission line "
              "names (stage_build); without rounds it refuses every build.",
    "secrets": "the notes watcher scans what it commits with secrets' credentials "
               "set in the session.",
    "sessions": "start --cli hands the session it started to sessions' list of cloud "
                "sessions, whose transcripts sessions copies to this machine while its "
                "cloud.enabled is on.",
    "turns": "the trigger gate, the guard cloud.triggers, runs before RemoteTrigger and "
             "shell calls while triggers_guard.round or triggers_guard.setup is on; the "
             "notes watcher's ready listener runs where a session reads turns' plugins, "
             "and the trigger ledger's after-tool row reads each RemoteTrigger result.",
}
GATED = {}
#: The send-only name moxi cloud triggers check tells under, through comms' teller.
RESERVED_NAMES = ["cloud"]
#: CLAUDE_CODE_REMOTE is Claude Code's own, set to true in a cloud session's VM.
INTERNAL_ENV = {
    "MOXI_CLOUD_LAST_PASS": "set by the notes watcher on the pushes of its last pass at a "
                            "stop, so the push gate knows that time is short",
}
#: The module keys: the session's modules and extras, where it installs Moxi from, the
#: environment, the loadout repo, the env lines, the longest start --cli run, the
#: scheduled tasks api.fire may start, the trigger gate's two switches, the trigger
#: check's keys and the switch that carries your guards into cloud sessions.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then cloud's own checks.
CONFIG_CHECK = "moxi_cloud.settings:check"
#: One row per project repo: its memory export repo, environment and loadout repo.
CONFIG_TABLES = {"repos": "moxi_cloud.repos:TABLE"}
SEGMENT = None
#: `moxi doctor cloud`: settings and repos, the loadout folder and push, notes, memory
#: export, terminal start, install_from, the session guards and the trigger gate.
DOCTOR = "moxi_cloud.doctor:rows"
