"""The shipped moxi-handoff skill: where the announcement says, named as its folder, and
saying what the handoff code does."""

from __future__ import annotations

import re
from importlib import resources

from moxi_launcher import handoffs, module


def skill_text() -> str:
    skill_dir = resources.files("moxi_launcher").joinpath(module.SKILLS)
    return skill_dir.joinpath("moxi-handoff", "SKILL.md").read_text(encoding="utf-8")


def test_the_skill_ships_in_the_skills_dir_with_its_name_and_description():
    text = skill_text()
    front = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert front, "the skill opens with its front matter"
    fields = dict(line.split(": ", 1) for line in front.group(1).splitlines())
    assert fields["name"] == "moxi-handoff"
    assert fields["description"]


def test_the_skill_states_the_dir_and_the_file_name_rule():
    text = skill_text()
    assert "handoff dir:" in text
    assert "moxi launcher handoff dir" in text
    assert "<YYYY-MM-DD>-<key>.md" in text
    assert handoffs.file_name("lead", "2026-10-30", 2) == "2026-10-30-lead-2.md"
    assert "`-2`, then `-3`" in text


def test_the_skill_asks_first_for_the_line_the_launcher_reads(tmp_path):
    section = skill_text().split("## What goes in it", 1)[1].split("\n## ", 1)[0]
    first, second = section.strip().split("\n- ")[:2]
    assert "Right under the title" in first and "120 characters" in first
    assert "private things out" in first and "description of your session" in first
    assert second.startswith("Where the work is")
    example = next(line for line in first.splitlines() if "About this session:" in line)
    path = tmp_path / "handoff.md"
    path.write_text(f"# lead handoff\n{example.strip()}\n", encoding="utf-8")
    assert handoffs.about_session(path).strip().startswith("Moved the checkout form")
    assert len(handoffs.about_session(path).strip()) <= 120


def test_the_skill_states_the_recycle_steps():
    text = skill_text()
    section = text.split("## Recycling yourself", 1)[1]
    assert "lets you recycle yourself" in section
    assert "let your subagents finish" in section
    assert "moxi launcher relaunch --self --handoff <file>" in section
    assert "End your turn" in section
    assert "start nothing new" in section and "`no-self-recycle`" in section
    assert "`relaunched`" in section and "read the handoff" in section
    stop_shells = ("Stop your background shells. "
                   "One that should keep running is registered with moxi services first.")
    assert section.index(stop_shells) < section.index("moxi launcher relaunch --self")


def test_the_skill_gives_both_reasons_to_recycle_with_the_same_steps():
    text = skill_text()
    front = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
    assert "context warning" in front and "updated while your session ran" in front
    section = text.split("## Recycling yourself", 1)[1]
    reasons = section.split("1. Reach a pause point", 1)[0]
    assert "the context warning has said this launch lets you recycle yourself" in reasons
    assert "Moxi was updated while your session ran" in reasons
    assert "still runs the old" in reasons and "if the person is talking with you" in reasons
    assert "not by the person" in reasons
    # One list of steps serves both reasons.
    assert section.count("moxi launcher relaunch --self --handoff <file>") == 1


def test_the_skill_says_what_to_do_when_the_person_typed_relaunch():
    text = skill_text()
    front = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
    assert "the person typed /relaunch" in front
    section = text.split("## Recycling yourself", 1)[1]
    reasons = section.split("1. Reach a pause point", 1)[0]
    assert "Moxi says the person typed /relaunch. Recycle now, at the end of a task too" in (
        " ".join(reasons.split()))
    # The prompt the person's /relaunch hands the agent: write nothing twice.
    assert "write nothing twice" in " ".join(reasons.split())
    assert "takes the request back" in " ".join(reasons.split())
    assert "For the first two, recycle only when you are mid-work" in " ".join(
        reasons.split())


def test_the_skill_gives_each_reason_a_session_has_no_handoff_dir():
    text = skill_text()
    section = text.split("## Where it goes", 1)[1].split("## The file name", 1)[0]
    assert "has no key" in section
    assert "no notes directory" in section and "`notes_dir`" in section
    assert "Say so and stop" in section
