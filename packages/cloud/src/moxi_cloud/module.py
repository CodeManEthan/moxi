"""The announcement of Moxi's cloud module, which moxi.modules reads.

cloud sets up a Claude Code cloud session with the Moxi modules you pick and the
project's data: `moxi cloud script` prints the cloud environment's setup script, `moxi
cloud start` gets the project's data ready and starts a session (a link, or `claude
--cloud` with `--cli`), and `moxi cloud setup` runs inside the session. It requires
loadout, read through loadout's interface 1, and takes memory and projects as optional
links.
"""

INTERFACES = frozenset({1})
API = "moxi_cloud.api"
#: The verb `moxi cloud`: script, start and setup.
CLI = "moxi_cloud.cli:main"
SUMMARY = ("Set up a Claude Code cloud session with your chosen Moxi modules and the "
           "project's data")
OPTIONAL = {
    "memory": "start has memory export the project's past sessions, and setup hands the "
              "attached export to memory in the session.",
    "projects": "moxi cloud start KEY takes a projects key, from any folder.",
}
GATED = {}
#: CLAUDE_CODE_REMOTE is Claude Code's own, set to true in a cloud session's VM.
INTERNAL_ENV = {}
#: The module keys: the session's modules and extras, where it installs Moxi from, the
#: environment, the loadout repo, the env lines and the longest start --cli run.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then cloud's own checks.
CONFIG_CHECK = "moxi_cloud.settings:check"
#: One row per project repo: its memory export repo, environment and loadout repo.
CONFIG_TABLES = {"repos": "moxi_cloud.repos:TABLE"}
SEGMENT = None
#: `moxi doctor cloud`: settings and repos, the loadout folder and push, notes, memory
#: export, terminal start and install_from.
DOCTOR = "moxi_cloud.doctor:rows"
