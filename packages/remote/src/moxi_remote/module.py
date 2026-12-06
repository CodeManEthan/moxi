"""The announcement of Moxi's remote module, which moxi.modules reads.

remote runs commands on machines from machines' record. Its far scripts make, mark and
remove one work directory per run. The far machine needs only its native shell and tar.
"""

INTERFACES = frozenset()
API = None
CLI = "moxi_remote.cli:main"
SUMMARY = ("Run commands on recorded machines, with work directories that clean up even "
           "when the sender stops")
OPTIONAL = {}
GATED = {}
INTERNAL_ENV = {}
SETTINGS = "settings.toml"
CONFIG_CHECK = "moxi_remote.settings:check_text"
SETUP = None
SEGMENT = None
