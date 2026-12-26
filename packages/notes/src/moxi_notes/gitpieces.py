"""notes' two git hook pieces, as repo reads them from the `moxi.repo.git_hooks` group.

Both are closed: a gate that breaks refuses the commit or the push. Setup registers them
in the notes repo; the snapshot's own commits and pushes run them too.

Each declares the reasons it refuses for, which the git hooks' history keeps by key.

Imports nothing: the git hook runner loads this table to learn what to call.
"""

SECRET_GATE = {
    "event": "pre-commit",
    "target": "moxi_notes.gates:pre_commit",
    "fail": "closed",
    "order": 20,
    "doc": "Leave out or refuse a staged file that holds a secret.",
    "reasons": {
        "config": "notes' config can't be read",
        "leave-out": "a staged file holds a secret and could not be left out",
        "secret": "a staged file holds a secret",
        "set-unavailable": "a set notes judges with can't run",
        "unreadable": "the staged files could not be read or judged",
    },
}

PUSH_GATE = {
    "event": "pre-push",
    "target": "moxi_notes.gates:pre_push",
    "fail": "closed",
    "order": 20,
    "doc": "Refuse a push that would carry a secret.",
    "reasons": {
        "config": "notes' config can't be read",
        "no-answer": "the push address did not answer when asked what it has",
        "repo-too-old": "the moxi-repo here is too old for the push gate",
        "secret": "the push would carry a secret",
        "set-unavailable": "a set notes judges with can't run",
        "unreadable": "the commits to push could not be read or judged",
    },
}
