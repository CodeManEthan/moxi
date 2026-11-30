"""xAI and Meta AI API keys: accepted shapes, near misses and full redaction.

Every value is built at run time from pieces (see `corpus.py`).
"""

from __future__ import annotations

import re

import corpus

from moxi_secrets import redact, scan

GITLEAKS = ("credentials", "broad")
RULES = {"xai-api-key", "meta-ai-api-key"}
PLACEHOLDERS = re.compile(r"(?:\[REDACTED:[a-z0-9-]+\])+")
XAI = "".join(("x", "ai-"))
META = "".join(("LL", "M|"))


def rule_hits(text: str) -> set[str]:
    return {hit.rule for hit in scan(text, ("credentials",))} & RULES


def assert_redacted_whole(text: str, value: str) -> None:
    """Redaction keeps the text around `value` and replaces every character in it."""
    out = redact(text, GITLEAKS)
    before, after = text.split(value)
    lead = 0
    while lead < min(len(before), len(out)) and out[lead] == before[lead]:
        lead += 1
    tail = 0
    while (tail < min(len(after), len(out) - lead)
           and out[len(out) - 1 - tail] == after[len(after) - 1 - tail]):
        tail += 1
    assert PLACEHOLDERS.fullmatch(out[lead:len(out) - tail]), (text, out)


def forms(value: str, assignment: str) -> list[str]:
    return [value, assignment + value, '{"key":"' + value + '"}', value + ",", value + ")"]


def test_xai_keys_hit_in_each_form_and_redact_whole(engine_name):
    value = corpus.xai_key(corpus.rng(41))
    for text in forms(value, "XAI_API_KEY="):
        assert "xai-api-key" in rule_hits(text), text
    assert_redacted_whole("before " + value + " after", value)


def test_meta_keys_hit_in_each_form_and_with_a_trailing_dash(engine_name):
    r = corpus.rng(42)
    values = [corpus.meta_key(r), corpus.meta_key(r, last="-")]
    for value in values:
        for text in forms(value, "META_API_KEY="):
            assert "meta-ai-api-key" in rule_hits(text), text
        assert_redacted_whole("before " + value + " after", value)


def test_xai_near_misses_stay_quiet_in_default_mode(engine_name):
    r = corpus.rng(43)
    quiet = [
        XAI + "sdk",
        XAI + "org/grok-1",
        XAI + "YOUR_API_KEY_HERE",
        corpus.xai_key(r, 79),
        corpus.xai_key(r, 81),
        XAI + "word-" * 16,
        XAI + "x" * 80,
    ]
    for text in quiet:
        assert "xai-api-key" not in rule_hits(text), text


def test_meta_near_misses_stay_quiet_in_default_mode(engine_name):
    r = corpus.rng(44)
    quiet = [
        META + " in prose",
        "".join(("| ", "LL", "M", " | ",
                 corpus.chars(r, 16, "0123456789"), " | ",
                 corpus.chars(r, 27, corpus.URLSAFE), " |")),
        corpus.meta_key(r).replace(META, "".join(("ll", "m|")), 1),
        corpus.meta_key(r, digits=14),
        corpus.meta_key(r, digits=17),
        corpus.meta_key(r, tail=26),
        corpus.meta_key(r, tail=41),
        META + "123|" + corpus.chars(r, 27, corpus.URLSAFE),
        META + corpus.chars(r, 15, "0123456789") + "|short",
        META + "1" * 15 + "|" + "x" * 27,
    ]
    for text in quiet:
        assert "meta-ai-api-key" not in rule_hits(text), text


def test_meta_keys_hit_at_each_length_corner(engine_name):
    r = corpus.rng(45)
    for digits in (15, 16):
        for tail in (27, 40):
            text = corpus.meta_key(r, digits=digits, tail=tail)
            assert "meta-ai-api-key" in rule_hits(text), (digits, tail)
