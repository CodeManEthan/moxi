"""The announcement Moxi reads for Tracker."""

CLI = "moxi_tracker.cli:main"
DOCTOR = "moxi_tracker.doctor:rows"
STORES = {
    "reports": {"root": "data", "path": "reports.db", "kind": "sqlite", "private": True,
                "retention": "keep", "rebuildable": False, "lazy": True},
}
SUMMARY = "A private store on your computer for phone reports about your place, driving and sleep"
