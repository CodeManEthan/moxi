"""remote's library, interface 1: instructions for running a check on a test machine.

Other modules ask through `moxi.modules.load("remote", interface=1).api`.
"""


def check_instructions() -> str:
    """Give the words that follow the clause naming where a check runs."""
    return (
        "run it there yourself with moxi remote run NAME -- <command> (or --line TEXT "
        "for one far-shell line). It ships this worktree's tracked and unignored files, "
        "runs the command in a work folder of its own on that machine, returns its "
        "output and exit code, and removes the folder however the run ends. Use plain "
        "ssh only when moxi remote run can't do the check; moxi machines list gives "
        "each machine's ssh command."
    )


__all__ = [
    "check_instructions",
]
