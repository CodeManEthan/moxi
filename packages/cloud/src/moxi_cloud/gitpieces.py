"""Cloud's git hook declaration, read by repo without importing the gate."""

NOTES_GATE = "cloud/notes-push-gate"
NOTES_PUSH_GATE = {
    "event": "pre-push",
    "target": "moxi_cloud.notesgate:pre_push",
    "fail": "closed",
    "order": 20,
    "doc": "Refuse a push that would carry a new credential from a watched notes clone.",
    "reasons": {
        "no-answer": "the push address couldn't say which commits it has",
        "scan-unavailable": "the credentials scan can't run",
        "secret": "the push would carry a credential",
        "unreadable": "the commits to push couldn't be read",
    },
}
