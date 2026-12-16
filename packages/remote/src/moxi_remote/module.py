"""The announcement of Moxi's remote module, which moxi.modules reads.

remote runs commands on machines from machines' record. Its far scripts make, mark and
remove one work directory per run, and `moxi remote sweep` removes stale marked ones. The
far machine needs only its native shell and tar. With turns installed and `remote` on its
start list, every session's start reads one line naming `moxi remote run` for a live check
on a test machine; turns is its optional link.
"""

INTERFACES = frozenset()
API = None
CLI = "moxi_remote.cli:main"
SUMMARY = ("Run commands on recorded machines, with work directories that clean up even "
           "when the sender stops")
OPTIONAL = {
    "turns": "A line at every session's start naming moxi remote run for a live check on "
             "a test machine, read while remote is on turns' start list.",
}
GATED = {}
INTERNAL_ENV = {}
SETTINGS = "settings.toml"
CONFIG_CHECK = "moxi_remote.settings:check_text"
SETUP = None
SEGMENT = None
