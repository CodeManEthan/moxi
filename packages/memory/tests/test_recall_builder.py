"""The recall brief builder: the text it returns, when it declines, and its entry point."""

import tomllib
import types
from pathlib import Path

import pytest
from moxi.config import ConfigError

from moxi_memory import recall_brief


class Facts:
    """The firing's facts as the launcher passes them, with nothing of the launcher
    imported: a prompt, a parent session, a directory and a caller's text."""

    def __init__(self, prompt="", *, session=None, cwd=None, caller_text=None):
        self.prompt = prompt
        self.session = session
        self.harness = "claude"
        self.cwd = cwd
        self.child = "subconscious"
        self.recent_turns = ()
        self.caller_text = caller_text


def hit(session_id, project="shop"):
    return types.SimpleNamespace(session_id=session_id, harness="claude", time=1.7e9,
                                 project=project, snippet="the lock stalled",
                                 agent_id=None)


class FakeSearch:
    def __init__(self, by_project):
        self.by_project = by_project
        self.asked = []

    def __call__(self, query, *, project=None, limit=10):
        self.asked.append((query, project))
        return types.SimpleNamespace(hits=tuple(self.by_project.get(project, ()))[:limit])


def no_notes(cwd, override):
    return None, None


def test_a_parent_session_gets_the_fork_brief_and_skips_itself(monkeypatch):
    monkeypatch.setattr("moxi_memory.labels.project_label", lambda cwd: "shop")
    search = FakeSearch({"shop": [hit("sess-parent"), hit("other-1")],
                         None: [hit("wide-1", project="farm")]})
    text = recall_brief.recall(
        Facts("why did the ingest stall", session="sess-parent", cwd="/work"),
        search=search, places=no_notes)
    assert "You are a recall fork of this session. You have its whole conversation" in text
    assert "The user has just sent the prompt below" in text
    assert "The prompt:\n<<<\nwhy did the ingest stall\n>>>" in text
    assert "In this project, shop:" in text
    assert "Beyond this project:" in text
    assert "- session other-1" in text
    assert "- session wide-1" in text
    assert "- session sess-parent" not in text
    assert "Skip any hit from session sess-parent" in text
    assert "at most 5 points" in text
    assert "single word NOTHING" in text
    assert "[session <id>]" in text
    assert "Only read and search. Change no file, send no message and start no agent." in text
    assert "This project is shop" in text
    search_line = next(line for line in text.splitlines() if "moxi memory search" in line)
    assert "--project" not in search_line
    assert "End of recall." not in text
    assert "your last message" not in text
    report_text = " ".join(text.split())
    assert "one double-quoted argument to moxi turns report" in report_text
    assert "An apostrophe needs no escape" in report_text
    assert ("Backslash-escape each backslash, dollar sign, backtick or double quote" in
            report_text)
    assert "at most 8 tool calls" not in text


@pytest.mark.parametrize("facts", [
    Facts("why did the ingest stall", session="sess-parent", cwd="/work"),
    Facts(caller_text="why did the ingest stall"),
])
def test_the_brief_says_how_a_claim_or_an_assumption_is_written(monkeypatch, facts):
    monkeypatch.setattr("moxi_memory.labels.project_label", lambda cwd: "shop")
    text = " ".join(recall_brief.recall(facts, search=FakeSearch({}),
                                        places=no_notes).split())
    assert ("Whenever you write about a claim or an assumption, quote the statement as it "
            "was made, in its speaker's own words, then give the verdict and what is true, "
            "with its source:") in text
    assert ('Claim "the release hasn\'t shipped yet": false: version 2.3 shipped on March '
            "4 [session <id>].") in text
    assert ("Never restate the statement in other words with the verdict in front of it: "
            "that can turn its sense around.") in text


def test_the_project_scope_searches_with_project(monkeypatch):
    monkeypatch.setattr("moxi_memory.settings.read", lambda env=None: {
        "recall.scope": "project", "recall.prefetch_hits": 8, "recall.max_points": 3})
    monkeypatch.setattr("moxi_memory.labels.project_label", lambda cwd: "shop")
    text = recall_brief.recall(
        Facts("ingest lock stall", session="sess-1", cwd="/work"),
        search=FakeSearch({"shop": [hit("other-1")]}), places=no_notes)
    assert 'moxi memory search "<a few keywords>" --project shop' in text
    assert "at most 3 points" in text
    assert "In this project" not in text
    assert "These search past" not in text


def test_a_sessions_notes_dir_override_is_where_its_recall_reads_notes(
        monkeypatch, tmp_path):
    from moxi_memory import links

    notes_api = types.SimpleNamespace(NOTES_DIR_ENV="MOXI_NOTES_DIR")
    monkeypatch.setattr(links, "notes", lambda: links.Link(links.READY, notes_api))
    monkeypatch.setenv("MOXI_NOTES_DIR", str(tmp_path))
    asked = []

    def places(cwd, override):
        asked.append((cwd, override))
        return None, None

    recall_brief.recall(Facts("why did the ingest stall", session="s1", cwd="/work"),
                        search=FakeSearch({}), places=places)
    assert asked == [("/work", str(tmp_path))]
    monkeypatch.delenv("MOXI_NOTES_DIR")
    recall_brief.recall(Facts("why did the ingest stall", session="s1", cwd="/work"),
                        search=FakeSearch({}), places=places)
    assert asked[-1] == ("/work", None)


def test_an_empty_prompt_and_caller_declines():
    assert recall_brief.recall(Facts("  \n")) is None
    assert recall_brief.recall(Facts("", caller_text=" \t")) is None
    assert recall_brief.recall(types.SimpleNamespace(prompt=None, caller_text=None)) is None


def test_the_prompt_wins_over_the_caller_text():
    text = recall_brief.recall(
        Facts("ingest lock stall", caller_text="other topic entirely"),
        search=FakeSearch({None: []}), places=no_notes)
    assert "The prompt:\n<<<\ningest lock stall\n>>>" in text
    assert "other topic entirely" not in text


def test_a_caller_with_no_parent_uses_the_caller_text():
    text = recall_brief.recall(
        Facts("  ", caller_text="ingest lock stall"),
        search=FakeSearch({None: [hit("other-1")]}), places=no_notes)
    assert "You are recalling with no parent session." in text
    assert recall_brief.START_CALLER in text
    assert "The text:\n<<<\ningest lock stall\n>>>" in text
    assert "whole conversation" not in text
    assert "Skip any hit" not in text
    assert "- session other-1" in text
    assert recall_brief.JOB_CALLER in text


def test_facts_need_only_a_prompt():
    text = recall_brief.recall(types.SimpleNamespace(prompt="ingest lock stall"),
                               search=FakeSearch({None: [hit("other-1")]}),
                               places=no_notes)
    assert "other-1" in text
    assert "no parent session" in text


def test_a_prompt_with_no_keyword_still_returns_a_brief():
    search = FakeSearch({})
    text = recall_brief.recall(Facts("ok go", session="sess-1"), search=search,
                               places=no_notes)
    assert recall_brief.NO_KEYWORD in text
    assert search.asked == []


def test_no_first_search_when_prefetch_hits_is_zero(monkeypatch):
    monkeypatch.setattr("moxi_memory.settings.read", lambda env=None: {
        "recall.scope": "everywhere", "recall.prefetch_hits": 0, "recall.max_points": 5})
    search = FakeSearch({None: [hit("other-1")]})
    text = recall_brief.recall(Facts("ingest lock stall", session="sess-1"),
                               search=search, places=no_notes)
    assert search.asked == []
    assert recall_brief.NO_SEARCH in text


def test_braces_in_the_prompt_and_the_session_stay_as_written(monkeypatch):
    monkeypatch.setattr("moxi_memory.labels.project_label", lambda cwd: None)
    text = recall_brief.recall(
        Facts("use {x} and } now ingest", session="s{1}", cwd="/work"),
        search=FakeSearch({}), places=no_notes)
    assert "use {x} and } now ingest" in text
    assert "Skip any hit from session s{1}" in text
    assert "{{" not in text and "}}" not in text


def test_a_config_error_is_raised(monkeypatch):
    def boom(env=None):
        raise ConfigError("config.toml", "recall.scope", "cannot be read", "fix the file")

    monkeypatch.setattr("moxi_memory.settings.read", boom)
    with pytest.raises(ConfigError) as caught:
        recall_brief.recall(Facts("ingest lock stall"))
    assert caught.value.key == "recall.scope"


def test_the_builder_does_not_import_the_launcher():
    source = Path(recall_brief.__file__).read_text(encoding="utf-8")
    assert "moxi_launcher" not in source


def test_memory_declares_the_recall_brief_builder():
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    declared = pyproject["project"]["entry-points"]["moxi.launcher.briefs"]
    assert declared["memory.recall"] == "moxi_memory.recall_brief:recall"


def test_a_firing_that_can_take_a_later_part_gets_the_brief_before_the_search(
        monkeypatch):
    monkeypatch.setattr("moxi_memory.labels.project_label", lambda cwd: "shop")
    search = FakeSearch({"shop": [hit("other-1")], None: [hit("wide-1", project="farm")]})
    facts = Facts("why did the ingest stall", session="sess-parent", cwd="/work")
    whole = recall_brief.recall(facts, search=search, places=no_notes)
    search.asked.clear()
    facts.later_ok = True
    first, later = recall_brief.recall(facts, search=search, places=no_notes)
    assert search.asked == []
    assert recall_brief.FIRST_SEARCH_LATER in first
    assert "already run for you" not in first
    assert "- session other-1" not in first
    block = later()
    assert search.asked
    assert block.startswith("A first search of past sessions and notes, already run for "
                            "you:\n<<<\nIn this project, shop:\n")
    assert block.endswith("\n>>>")
    assert "- session other-1" in block and "- session wide-1" in block
    assert first.replace(recall_brief.FIRST_SEARCH_LATER, block) == whole


def test_a_firing_with_nothing_to_search_gets_the_whole_brief_alone():
    facts = Facts("ok go", session="sess-1")
    facts.later_ok = True
    text = recall_brief.recall(facts, search=FakeSearch({}), places=no_notes)
    assert isinstance(text, str)
    assert recall_brief.NO_KEYWORD in text


def test_later_ok_must_be_true_itself():
    facts = Facts("ingest lock stall", session="sess-1")
    facts.later_ok = "yes"
    text = recall_brief.recall(facts, search=FakeSearch({None: [hit("other-1")]}),
                               places=no_notes)
    assert isinstance(text, str) and "- session other-1" in text
