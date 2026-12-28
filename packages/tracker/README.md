# Moxi Tracker

Tracker is a private store on your computer for phone reports about your place,
driving and sleep. It runs with the Moxi core.

`moxi tracker status` shows the store's path, privacy and counts, along with
the report listener, address lookup and notification settings. Add
`--json` to read the same information as JSON. `moxi doctor tracker`
checks the store's permissions. Both commands leave an unused store absent.

This version sets up the store and declares the settings. The report and place
counts are zero. The listener, address lookup and notifications are unavailable.
Run `moxi config tracker` to see the settings. With Launcher installed, Moxi
asks for your approval when an agent tries to change a setting you control.
