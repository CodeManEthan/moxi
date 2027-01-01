"""The shipped moxi-rounds skill: the one skill, where the announcement says, named as its
folder, and judgment rather than a command manual."""

from __future__ import annotations

import re
from importlib import resources

from moxi import modules, names

from moxi_rounds import module


def skills_dir():
    return resources.files("moxi_rounds").joinpath(module.SKILLS)


def skill_text() -> str:
    return skills_dir().joinpath("moxi-rounds", "SKILL.md").read_text(encoding="utf-8")


def front_and_body(text: str) -> tuple[dict[str, str], str]:
    found = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert found, "the skill opens with its front matter"
    fields = dict(line.split(": ", 1) for line in found.group(1).splitlines())
    return fields, found.group(2)


def test_the_announcement_names_the_skills_dir_as_the_core_reads_it():
    assert modules.load("rounds").skills == "skills"


def test_the_package_ships_one_skill_named_as_its_dir():
    dir_names = sorted(entry.name for entry in skills_dir().iterdir()
                     if entry.is_dir() and names.is_skill_dir(entry.name))
    assert dir_names == ["moxi-rounds"]
    assert names.is_skill_name("moxi-rounds")
    fields, _ = front_and_body(skill_text())
    assert fields["name"] == "moxi-rounds"


def test_the_description_is_one_plain_line_a_harness_reads_without_quoting():
    fields, _ = front_and_body(skill_text())
    description = fields["description"]
    assert description and "\n" not in description
    # A harness reads the front matter as YAML, where a colon and a space would start a
    # mapping inside the plain value.
    assert ": " not in description and not description.startswith(("'", '"'))


def test_the_skill_stays_short():
    _, body = front_and_body(skill_text())
    assert 800 <= len(body.split()) <= 1900


def section(body: str, heading: str) -> str:
    found = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    assert found, heading
    return found.group(1)


def test_the_skill_holds_judgment_and_leaves_the_commands_to_next():
    _, body = front_and_body(skill_text())
    assert "moxi rounds next" in body and "--help" in body
    assert "```" not in body
    rest = body
    for heading in ("Asking the user", "Past rulings and the search", "Putting work off",
                    "Finished rounds"):
        rest = rest.replace(section(body, heading), "")
    flags = {*re.findall(r"--[a-z][a-z-]*", rest)}
    assert flags == {"--help", "--work"}


def test_asking_the_user_names_the_options_that_record_and_close_a_question():
    _, body = front_and_body(skill_text())
    asking = section(body, "Asking the user")
    assert {*re.findall(r"--[a-z][a-z-]*", asking)} == {
        "--ask", "--asks", "--see", "--reopen", "--answered-by", "--summary"}
    assert "moxi rounds ask" in asking and "`rule`" in asking


def test_the_search_part_tells_the_drafter_and_the_verifier_their_share():
    _, body = front_and_body(skill_text())
    searching = " ".join(section(body, "Past rulings and the search").split())
    assert {*re.findall(r"--[a-z][a-z-]*", searching)} == {"--tags", "--untagged",
                                                            "--json"}
    assert "moxi rounds search PROJECT" in searching and "`[[search]]`" in searching
    assert "`<project>/<slug>:C<n>`" in searching and "`passed`" in searching
    assert ("proves only that searches were declared, one by words, and that every hit "
            "was accounted for") in searching
    assert "is the verifier's call" in searching and "is a finding" in searching


def test_the_skill_covers_each_call_a_tool_cannot_check():
    _, body = front_and_body(skill_text())
    headings = re.findall(r"^## (.+)$", body, re.M)
    assert headings == ["The brake on design passes", "Where routing comes from",
                        "Is a decision major?", "Cutting a round into builds",
                        "Cutting slices", "Writing a ruling",
                        "Writing a question", "Asking the user",
                        "Past rulings and the search", "What a re-check reads",
                        "Putting work off", "Finished rounds"]


def test_routing_points_to_the_round_and_launcher_settings():
    _, body = front_and_body(skill_text())
    routing = " ".join(section(body, "Where routing comes from").split())
    assert routing.count("maps each tier to a model") == 1
    assert "models` setting maps each tier to a model per harness" in routing
    assert "moxi rounds next" in routing and "moxi config rounds path" in routing
    assert "A queued job says its `--work` kind" in routing
    assert "presets.toml" in routing and "[rotation.*]" in routing


def test_the_skill_names_no_tier_or_model_of_its_own():
    _, body = front_and_body(skill_text())
    for word in ("first", "second", "third"):
        assert f"`{word}`" not in body
    assert not re.search(r"\b(opus|sonnet|haiku|gpt)\b", body, re.I)


def test_a_checker_is_told_how_to_choose_where_each_open_finding_goes():
    _, body = front_and_body(skill_text())
    recheck = section(body, "What a re-check reads")
    assert "`goes`" in recheck
    for word in ("`fix`", "`design`", "`question`", "`later`"):
        assert word in recheck, word
    assert "never a blocker or" in recheck


def test_the_finished_rounds_are_read_on_request_and_marked_once_heard():
    fields, body = front_and_body(skill_text())
    assert "moxi rounds finished" in fields["description"]
    assert "moxi rounds finished --ack ID" in fields["description"]
    finished = " ".join(section(body, "Finished rounds").split())
    assert finished.startswith("Only when someone asks what is finished or for an update")
    assert {*re.findall(r"--[a-z][a-z-]*", finished)} == {"--ack", "--told"}
    assert ("only after it was read out and the person has gone on, never in the same "
            "turn that printed it") in finished
