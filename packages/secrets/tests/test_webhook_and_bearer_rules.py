"""Discord webhook URLs and Bearer tokens without an Authorization key: the forms each rule
finds, the near misses it leaves, and the overlap with authorization-bearer.

Every value is built at run time from pieces (see `corpus.py`).
"""

from __future__ import annotations

import importlib

import corpus

from moxi_secrets import redact, scan

scan_mod = importlib.import_module("moxi_secrets.scan")

AUTH = "".join(("Author", "ization: "))


def rule_spans(text: str, rule: str) -> list[str]:
    return [text[h.start:h.end] for h in scan(text, ("credentials",)) if h.rule == rule]


def test_a_discord_webhook_url_hits_on_each_host(engine_name):
    r = corpus.rng(51)
    for host, version in (("discord.com", ""), ("discordapp.com", ""),
                          ("discord.com", "v10/"), ("ptb.discord.com", "")):
        url = corpus.discord_webhook(r, host, version)
        token = url.rsplit("/", 1)[1]
        for text in (url, f"WEBHOOK_URL={url}\n", f'{{"hook": "{url}"}}'):
            assert rule_spans(text, "discord-webhook") == [token], text
        assert token not in redact(f"post to {url} now", ("credentials",))


def test_other_discord_urls_stay_quiet(engine_name):
    r = corpus.rng(52)
    ids = [corpus.chars(r, 18, "0123456789") for _ in range(3)]
    quiet = [
        "https://discord.com/channels/" + ids[0] + "/" + ids[1],
        "https://discord.com/api/webhooks/" + ids[0],
        "https://discord.com/api/webhooks/" + ids[0] + "/" + corpus.chars(r, 19),
        "https://discord.com/api/webhooks/<id>/<token>",
        "https://discord.com/invite/" + corpus.chars(r, 24),
    ]
    for text in quiet:
        assert rule_spans(text, "discord-webhook") == [], text


def test_a_bare_bearer_token_hits_in_each_form(engine_name):
    r = corpus.rng(53)
    for form in ("{v}", "curl -H '{v}' https://api.example.test", "token: {v}",
                 "export TOKEN='{v}'", "{v}\n"):
        value = corpus.bare_bearer(r)
        token = value.split(" ", 1)[1]
        text = form.format(v=value)
        assert rule_spans(text, "bearer-token") == [token], text
        lower = form.format(v="bearer " + token)
        assert rule_spans(lower, "bearer-token") == [token], lower


def test_an_authorization_line_gives_both_rules_hits(engine_name):
    r = corpus.rng(54)
    value = corpus.bare_bearer(r)
    token = value.split(" ", 1)[1]
    text = AUTH + value
    assert rule_spans(text, "authorization-bearer") == [token]
    assert rule_spans(text, "bearer-token") == [token]
    assert token not in redact(text, ("credentials",))


def test_short_or_low_entropy_tokens_stay_quiet(engine_name):
    r = corpus.rng(55)
    quiet = [
        corpus.bare_bearer(r, 19),
        "Bearer " + "aA1" * 10,
        "Bearer " + "Ab1" + "x" * 20,
    ]
    for text in quiet:
        assert rule_spans(text, "bearer-token") == [], text


def test_words_after_the_scheme_word_stay_quiet(engine_name):
    """Hyphen- or slash-joined words pass the entropy floor; having no capital and no
    digit is what keeps them out."""
    words = ["authentication-mechanism-header", "/usr/local/share/keyrings/archive",
             "tokens-are-short-lived-and-rotated"]
    for word in words:
        assert scan_mod._entropy(word) > 3.5, word
        for text in ("Bearer " + word, "the bearer " + word, "BEARER " + word):
            assert rule_spans(text, "bearer-token") == [], text
    assert rule_spans("bearer tokens are short-lived", "bearer-token") == []
