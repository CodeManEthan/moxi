"""The announcement Moxi reads for Voice.

It offers interface 1, the API in `moxi_voice.api`: `file_instructions`.
"""

API = "moxi_voice.api"
CLI = "moxi_voice.cli:main"
INTERFACES = frozenset({1})
SETTINGS = "settings.toml"
SHORT_SUMMARY = "talk with your agent session by voice"
SUMMARY = "Talk with your agent session by voice: your words become text on your own computer"
#: The downloaded models, under voice's data folder: downloaded again on a yes, so an
#: uninstall with --purge removes them without asking.
STORES = {
    "models": {"root": "data", "path": "models", "kind": "dir", "private": False,
               "retention": "keep", "rebuildable": True, "lazy": True},
}
