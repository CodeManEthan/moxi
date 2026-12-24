"""No text Moxi writes for a chat tells it to file a handoff unasked.

The rule: Moxi files a handoff only when a chat calls notes' `handoff` tool, and nothing
Moxi ships tells a chat to call it unasked. The texts a chat meets are `startup`'s own
(its source and state lines, its description, the one memory line), the fixed words of
every section it gathers (notes' last handoff, rounds' questions, comms' mail, the
launcher's sessions, memory's recent sessions), and `handoff`'s own description and
refusal texts. Each module's string literals are read from its source, docstrings left out, so a line built in code
counts as much as a constant. Only `handoff`'s description and title may name filing a
handoff, and the description says to call it only when the user asks. A module that isn't
installed beside the host is skipped.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path

import pytest

from moxi_connector import startup

#: The modules whose words reach a chat: the connector's own tool, then each section's
#: module and `handoff`'s.
STARTUP = "moxi_connector.startup"
HANDOFF = "moxi_notes.connector.handoff"
SECTIONS = ("moxi_notes.connector.lasthandoff", "moxi_rounds.connector",
            "moxi_comms.connector.mail", "moxi_launcher.connector",
            "moxi_memory.connector.recent")

#: A cue to file without an ask: on its own, at a time or an event, or to fill a gap an
#: earlier session left.
UNASKED = re.compile(r"on (?:your|its) own|without (?:being )?ask|unasked|catch[- ]?up|"
                     r"milestone|interval|every \d+ minutes|after (?:each|every) "
                     r"|at (?:each|every) |whenever|each time|when you (?:finish|end|stop|"
                     r"leave|wrap)|before you (?:finish|end|stop|leave)|automatic",
                     re.IGNORECASE)
#: Words that would have a chat call or file a handoff, by any verb of making one.
CALLS_HANDOFF = re.compile(r"\b(?:call|file|use|run|save|write|make|submit|create|send|"
                           r"record|leave|keep|add|store|post|do)\b[^.]*\bhandoffs?\b",
                           re.IGNORECASE)


def _source(name: str) -> Path:
    try:
        spec = importlib.util.find_spec(name)
    except ImportError:
        spec = None
    if spec is None or spec.origin is None:
        pytest.skip(f"{name} isn't installed beside the host")
    return Path(spec.origin)


def strings(name: str) -> list[str]:
    """Every string literal in module `name`'s source but its docstrings."""
    tree = ast.parse(_source(name).read_text(encoding="utf-8"))
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docs.add(id(first.value))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and id(node) not in docs]


@pytest.mark.parametrize("name", (STARTUP, *SECTIONS))
def test_no_startup_or_section_text_tells_a_chat_to_file_a_handoff(name):
    for text in strings(name):
        assert not UNASKED.search(text), (name, text)
        checked = text.replace("Handoff", "returned context") \
            if text == startup.MEMORY_LINE else text
        assert not CALLS_HANDOFF.search(checked), (name, text)


def test_the_memory_line_and_startups_description_never_ask_to_file_a_handoff():
    for text in (startup.MEMORY_LINE, startup.DESCRIPTION, startup.SOURCE):
        assert not UNASKED.search(text), text
        checked = text.replace("Handoff", "returned context") \
            if text == startup.MEMORY_LINE else text
        assert not CALLS_HANDOFF.search(checked), text


@pytest.mark.parametrize("text", (
    "File a handoff at each decision.", "Save a handoff whenever you finish a topic.",
    "Write a handoff when you end the chat.", "Make a handoff every 15 minutes.",
    "Submit a handoff before you stop."))
def test_the_guard_catches_an_unasked_cue_by_any_verb(text):
    assert UNASKED.search(text) and CALLS_HANDOFF.search(text), text


def test_handoffs_texts_ask_for_a_call_only_when_the_user_asks():
    _source(HANDOFF)
    handoff = importlib.import_module(HANDOFF)

    allowed = {handoff.DESCRIPTION, handoff.TITLE}
    for text in strings(HANDOFF):
        assert not UNASKED.search(text.replace("never on your own", "")), text
        if text not in allowed:
            assert not CALLS_HANDOFF.search(text), text
    assert "Call it only when the user asks for one" in handoff.DESCRIPTION
    assert "never on your own" in handoff.DESCRIPTION
    for text in (*handoff.TEXTS.values(), handoff.TIMEOUT):
        assert not UNASKED.search(text), text
