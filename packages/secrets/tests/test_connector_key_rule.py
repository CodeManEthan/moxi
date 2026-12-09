"""Moxi connector keys: the shape `moxi connector key` prints hits, near misses stay quiet.

Every value is built at run time from pieces, so this file holds no key.
"""

from __future__ import annotations

import secrets as stdlib_secrets

from moxi_secrets import redact, scan

RULE = "moxi-connector-key"
PREFIX = "".join(("moxi", "_ck_"))


def hits(text: str) -> bool:
    return any(hit.rule == RULE for hit in scan(text, ("credentials",)))


def test_a_minted_key_hits_in_each_form_and_is_redacted(engine_name):
    key = PREFIX + stdlib_secrets.token_urlsafe(32)
    assert len(key) == len(PREFIX) + 43
    for text in (key, "Authorization: Bearer " + key, '{"key": "' + key + '"}',
                 "key=" + key + ","):
        assert hits(text), text
    out = redact("before " + key + " after", ("credentials",))
    assert key not in out and out.startswith("before ") and out.endswith(" after")


def test_near_misses_stay_quiet(engine_name):
    body = "A" * 42
    for text in (PREFIX + body, "x" + PREFIX + body + "B", "moxi_cx_" + body + "B"):
        assert not hits(text), text
