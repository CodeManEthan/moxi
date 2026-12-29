"""The announcement Moxi reads for Tracker."""

CLI = "moxi_tracker.cli:main"
CONFIG_FENCE = "moxi_tracker.settings:person_only"
DOCTOR = "moxi_tracker.doctor:rows"
INTERNAL_ENV = {
    "MOXI_TRACKER_ACCESS": "launcher stamp: whether this launch may use the tracker",
}
SESSION_ENV = {
    "MOXI_TRACKER_ACCESS": "launcher stamp: whether this launch may use the tracker",
}
SETTINGS = "settings.toml"
STORES = {
    "reports": {"root": "data", "path": "reports.db", "kind": "sqlite", "private": True,
                "retention": "keep", "rebuildable": False, "lazy": True},
}
SUMMARY = "A private store on your computer for phone reports about your place, driving and sleep"
