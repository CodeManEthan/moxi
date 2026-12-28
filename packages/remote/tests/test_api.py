"""How a session gets remote's instructions through machines."""

from moxi import modules


def test_interface_one_gives_the_instructions_for_a_check():
    remote = modules.load("remote", interface=1)
    assert remote.ok
    how = remote.api.check_instructions()
    assert how == (
        "run it there yourself with moxi remote run NAME -- <command> (or --line TEXT "
        "for one far-shell line). It ships this worktree's tracked and unignored files, "
        "runs the command in a work folder of its own on that machine, returns its "
        "output and exit code, and removes the folder however the run ends. Use plain "
        "ssh only when moxi remote run can't do the check; moxi machines list gives "
        "each machine's ssh command."
    )


def test_remote_registers_neither_a_start_row_nor_a_start_preview():
    assert all(ep.name != "remote" for ep in modules.extensions("moxi.turns.listeners"))
    assert all(ep.name != "remote" for ep in modules.extensions("moxi.turns.start_previews"))
