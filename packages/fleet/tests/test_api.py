"""The fleet text offered to a launcher and the older interface it can fall back to."""

from moxi import modules

from moxi_fleet import api, belt


def test_fleet_keeps_its_old_interface_and_offers_launch_instructions():
    assert modules.load("fleet", interface=1).api is api
    assert modules.load("fleet", interface=2).api is api
    assert api.LEAD_IN_INSTRUCTIONS == "instructions"
    assert api.is_lead({api.LEAD_ENV: api.LEAD_IN_INSTRUCTIONS})


def test_launch_instructions_keep_the_role_paths_and_whole_list():
    start_text = api.text()
    launch_text = api.instructions()

    assert belt.HEADER in start_text
    [heading] = [line for line in launch_text.splitlines() if line.startswith("Moxi here")]
    assert "as of this launch" in heading and "`moxi fleet show`" in heading
    assert launch_text.replace(heading, belt.HEADER, 1) == start_text
