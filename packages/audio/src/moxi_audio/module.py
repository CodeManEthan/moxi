"""The announcement Moxi reads for Audio."""

CLI = "moxi_audio.cli:main"
CONFIG_CHECK = "moxi_audio.settings:check_text"
CONFIG_FENCE = "moxi_audio.settings:person_only"
SETTINGS = "settings.toml"
START_LINE = "Play a sound file: moxi audio play FILE."
#: The two mutes, kept until somebody unmutes or they end; who plays what now, beside
#: the lock the playing program holds (`moxi_audio.state`).
STORES = {
    "playing": {"root": "state", "path": "playing.json", "kind": "file", "private": False,
                "retention": "keep", "rebuildable": True, "lazy": True},
    "state": {"root": "state", "path": "state.json", "kind": "file", "private": False,
              "retention": "keep", "rebuildable": False, "lazy": True},
}
SUMMARY = "Sound for agents: play a sound file, muted when you say and quiet in the hours you set"
