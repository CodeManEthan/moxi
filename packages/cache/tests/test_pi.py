"""The Pi clock: a session file's last request, its lifetime from the tier the requests
wrote, Anthropic's own API only, warming entries and a fork's carried requests, the next
pair, and `fresh` on evidence.

Every session file is written by sessions' builder (`PiSession`, through
`moxi_sessions.api.testing`) in the entry shapes Pi 1.9.0 writes; every read is against
tmp paths. The builder stamps an assistant message's own time one second before its
entry's, as Pi takes it before it sends the request.
"""

from __future__ import annotations

import pytest

from moxi_cache import api, pi
from moxi_cache import clock as _clock
from moxi_sessions.api import testing

PiSession = testing.PiSession
pi_usage = testing.pi_usage
SID = "0190d000-0000-7000-8000-0000000000a1"


def session(tmp_path, *, session_id=SID, **how) -> PiSession:
    return PiSession(tmp_path / "pi-sessions", session_id=session_id, **how)


def root(tmp_path):
    return tmp_path / "pi-sessions"


def asked(tmp_path, s, *, now, session_id=None, **how):
    """`api.read` of the session `s`, with its root as the launcher's report."""
    return api.read("pi", session_id or s.session_id, now=now,
                    cache_source=str(root(tmp_path)), **how)


def one_turn(tmp_path, *, usage=None, **assistant) -> tuple[PiSession, float]:
    """A session with one prompt and one reply, written; and the reply's start."""
    s = session(tmp_path)
    s.user("Read small.txt.")
    start = s.clock
    s.assistant(usage=usage if usage is not None else pi_usage(cache_write=900),
                **assistant)
    s.write()
    return s, start


# ---------------------------------------------------------------- warm, cold, the stamp

def test_a_request_under_five_minutes_reads_warm_from_its_start(tmp_path):
    s, start = one_turn(tmp_path)
    got = asked(tmp_path, s, now=start + 299)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", 300, "tier")
    assert got.age_s == pytest.approx(299)       # from the start, not the entry's time
    assert (got.provider, got.model) == ("anthropic", "claude-haiku-5-5")
    assert got.key == "pi anthropic/claude-haiku-5-5" and got.basis == "documented"
    assert got.response_s is None


def test_a_request_at_its_lifetime_reads_cold(tmp_path):
    s, start = one_turn(tmp_path)
    got = asked(tmp_path, s, now=start + 300)
    assert (got.kind, got.ttl_s) == ("cold", 300)


def test_a_request_that_wrote_the_hour_tier_reads_an_hour(tmp_path):
    s, start = one_turn(tmp_path, usage=pi_usage(cache_write=900, cache_write_1h=900))
    got = asked(tmp_path, s, now=start + 1800)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", 3600, "tier")
    assert asked(tmp_path, s, now=start + 3600).kind == "cold"


def test_a_request_that_wrote_both_tiers_reads_the_shorter(tmp_path):
    s, start = one_turn(tmp_path, usage=pi_usage(cache_write=900, cache_write_1h=400))
    got = asked(tmp_path, s, now=start + 600)
    assert (got.kind, got.ttl_s) == ("cold", 300)


def test_a_request_that_only_read_takes_the_tier_of_the_one_before(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant(usage=pi_usage(cache_write=900, cache_write_1h=900))
    s.user("And again.")
    start = s.clock
    s.assistant(usage=pi_usage(cache_read=900))
    s.write()
    got = asked(tmp_path, s, now=start + 1200)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", 3600, "tier")


def test_no_tier_in_any_request_reads_five_minutes_never_an_hour(tmp_path):
    s, start = one_turn(tmp_path, usage=pi_usage(cache_read=900))
    got = asked(tmp_path, s, now=start + 299)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", 300, "default")
    assert asked(tmp_path, s, now=start + 301).kind == "cold"


# ------------------------------------------------------------------- which requests

@pytest.mark.parametrize(("api_name", "provider", "model"), [
    ("anthropic-messages", "openrouter", "anthropic/claude-haiku-4.5"),
    ("anthropic-messages", "github-copilot", "claude-haiku-4.5"),
    ("openai-responses", "openai", "gpt-5"),
    ("openai-codex-responses", "openai-codex", "gpt-5"),
])
def test_a_request_off_anthropics_own_api_reads_no_cache(tmp_path, api_name, provider,
                                                         model):
    s, start = one_turn(tmp_path, api=api_name, provider=provider, model=model)
    got = asked(tmp_path, s, now=start + 10)
    assert (got.kind, got.code) == ("no-cache", "no-row")
    assert got.reason == _clock.no_row(provider, model)
    assert got.ttl_s is None and got.age_s == pytest.approx(10)


# ----------------------------------------------------------------- warming, forks

def test_a_warming_entry_moves_the_clock(tmp_path):
    s = session(tmp_path)
    s.user()
    start = s.clock
    s.assistant(usage=pi_usage(cache_write=900))
    s.tick(268)
    s.usage_entry(pi_usage(cache_read=900, output=1))
    warmed = s.clock                     # a usage entry has only its own time
    s.write()
    got = asked(tmp_path, s, now=start + 400)
    assert (got.kind, got.ttl_s) == ("warm", 300)
    assert got.age_s == pytest.approx(start + 400 - warmed)
    assert (got.provider, got.model) == ("anthropic", "claude-haiku-5-5")


def test_a_warming_entry_takes_the_api_of_the_request_it_repeats(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant(api="openai-responses", provider="openai", model="gpt-5")
    s.usage_entry(pi_usage(cache_read=900, output=1), provider="openai", model="gpt-5")
    s.write()
    got = asked(tmp_path, s, now=s.clock + 5)
    assert (got.kind, got.code) == ("no-cache", "no-row")


def test_a_warming_entry_with_no_request_before_it_reads_no_cache(tmp_path):
    s = session(tmp_path)
    s.user()
    s.usage_entry(pi_usage(cache_read=900, output=1))
    s.write()
    got = asked(tmp_path, s, now=s.clock + 5)
    assert (got.kind, got.code) == ("no-cache", "no-row")


def test_a_fork_with_no_request_of_its_own_reads_by_its_carried_one(tmp_path):
    parent, child = testing.research_pair(root(tmp_path))
    bare = testing.fork(parent, session_id="fork2", at=child.start)
    bare.write()
    last = parent.entries[-1]["message"]["timestamp"] / 1000
    got = asked(tmp_path, bare, now=last + 60)
    assert (got.kind, got.ttl_s) == ("warm", 300)
    assert got.age_s == pytest.approx(60)


def test_a_fork_reads_by_its_own_request_once_it_sends_one(tmp_path):
    _, child = testing.research_pair(root(tmp_path))
    own = child.entries[-1]["message"]["timestamp"] / 1000
    got = asked(tmp_path, child, now=own + 30)
    assert got.kind == "warm" and got.age_s == pytest.approx(30)


# ---------------------------------------------------- requests that renew nothing

def _ten_minutes_then(tmp_path, add) -> tuple[PiSession, float]:
    """A request on opus, then `add(s)` ten minutes later; and the request's start."""
    s = session(tmp_path)
    s.user()
    start = s.clock
    s.assistant(model="claude-opus-5-5", usage=pi_usage(cache_write=900))
    s.tick(600)
    add(s)
    s.write()
    return s, start


def _summary(kind):
    def add(s):
        fields = {"summary": "What happened so far.",
                  "usage": pi_usage(fresh=900, output=200)}
        if kind == "compaction":
            fields.update(firstKeptEntryId=s.leaf, tokensBefore=900)
        else:
            fields.update(fromId=s.leaf)
        s.add(kind, fields)
    return add


@pytest.mark.parametrize("add", [
    _summary("branch_summary"),
    lambda s: s.usage_entry(pi_usage(cache_write=900), kind="subagent"),
    lambda s: s.assistant(text="", stop_reason="error", usage=pi_usage(fresh=0, output=0)),
], ids=["branch-summary", "other-usage-kind", "errored-message"])
def test_a_request_that_renewed_nothing_leaves_the_clock_on_the_one_before(tmp_path, add):
    s, start = _ten_minutes_then(tmp_path, add)
    got = asked(tmp_path, s, now=s.clock + 30)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("cold", 300, "tier")
    assert got.age_s == pytest.approx(s.clock + 30 - start)
    assert got.key == "pi anthropic/claude-opus-5-5"


def test_a_compaction_after_the_last_request_reads_cold_changed(tmp_path):
    s, start = _ten_minutes_then(tmp_path, _summary("compaction"))
    got = asked(tmp_path, s, now=s.clock + 30)
    assert (got.kind, got.code, got.reason) == ("cold", "changed", pi.COMPACTED)
    assert got.age_s == pytest.approx(s.clock + 30 - start)


def test_a_compaction_with_no_usage_still_reads_cold_changed(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant()
    s.add("compaction", {"summary": "So far.", "firstKeptEntryId": s.leaf,
                         "tokensBefore": 900})
    s.write()
    assert asked(tmp_path, s, now=s.clock + 5).code == "changed"


def test_a_compaction_before_the_last_request_changes_nothing(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant()
    _summary("compaction")(s)
    s.user("Go on.")
    start = s.clock
    s.assistant()
    s.write()
    got = asked(tmp_path, s, now=start + 20)
    assert (got.kind, got.age_s) == ("warm", pytest.approx(20))


def test_a_passed_over_request_lends_no_api_or_tier(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant(usage=pi_usage(cache_write=900))
    s.user("Again.")
    s.assistant(text="", api="openai-responses", provider="openai", model="gpt-5",
                stop_reason="error", usage=pi_usage(cache_write=900, cache_write_1h=900))
    s.usage_entry(pi_usage(cache_read=900, output=1))
    warmed = s.clock
    s.write()
    got = asked(tmp_path, s, now=warmed + 400)
    assert (got.kind, got.ttl_s) == ("cold", 300)
    assert (got.provider, got.model) == ("anthropic", "claude-haiku-5-5")


def test_a_file_whose_only_request_renewed_nothing_is_never_fresh(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant(text="", stop_reason="error")
    s.write()
    got = asked(tmp_path, s, now=s.clock + 5, turned=False)
    assert (got.kind, got.code) == ("unknown", "no-request")


def test_a_thinking_level_change_after_the_last_request_reads_cold_changed(tmp_path):
    s, start = _ten_minutes_then(
        tmp_path, lambda s: s.add("thinking_level_change", {"thinkingLevel": "high"}))
    got = asked(tmp_path, s, now=start + 60)
    assert (got.kind, got.code, got.reason) == ("cold", "changed", pi.RETHOUGHT)
    assert got.age_s == pytest.approx(60)


def test_a_thinking_level_change_before_the_last_request_changes_nothing(tmp_path):
    s = session(tmp_path)
    s.add("thinking_level_change", {"thinkingLevel": "high"})
    s.user()
    start = s.clock
    s.assistant()
    s.write()
    assert asked(tmp_path, s, now=start + 20).kind == "warm"


# ------------------------------------------------------------------- the next pair

def test_a_model_change_after_the_last_request_reads_cold_changed(tmp_path):
    s = session(tmp_path)
    s.user()
    start = s.clock
    s.assistant()
    s.model_change("claude-sonnet-5-5")
    s.write()
    got = asked(tmp_path, s, now=start + 20)
    assert (got.kind, got.code) == ("cold", "changed")
    assert got.age_s == pytest.approx(20)


def test_a_model_change_to_another_provider_reads_cold_changed(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant()
    s.model_change("claude-haiku-5-5", provider="openrouter")
    s.write()
    assert asked(tmp_path, s, now=s.clock + 5).code == "changed"


def test_a_model_change_to_the_same_pair_or_before_the_request_changes_nothing(tmp_path):
    s = session(tmp_path)
    s.model_change("claude-sonnet-5-5")
    s.user()
    start = s.clock
    s.assistant()
    s.model_change("claude-haiku-5-5")
    s.write()
    assert asked(tmp_path, s, now=start + 20).kind == "warm"


def test_a_model_change_that_names_no_model_reads_unknown(tmp_path):
    s = session(tmp_path)
    s.user()
    s.assistant()
    s.add("model_change", {"provider": "anthropic"})
    s.write()
    got = asked(tmp_path, s, now=s.clock + 5)
    assert (got.kind, got.code) == ("unknown", "no-pair")


# ------------------------------------------------------------------------- fresh

def test_no_session_id_is_fresh_only_on_the_callers_word(tmp_path):
    assert api.read("pi", "", new_session=True).kind == "fresh"
    got = api.read("pi", None)
    assert (got.kind, got.code) == ("unknown", "no-session-yet")


def test_a_file_with_a_prompt_and_no_request_is_fresh_before_a_turn(tmp_path):
    s = session(tmp_path)
    s.model_change()
    s.user()
    s.write()
    assert asked(tmp_path, s, now=s.clock + 5, turned=False).kind == "fresh"
    got = asked(tmp_path, s, now=s.clock + 5)
    assert (got.kind, got.code) == ("unknown", "no-request")


def test_a_file_with_an_entry_the_reader_does_not_know_is_never_fresh(tmp_path):
    s = session(tmp_path)
    s.user()
    s.add("something_new", {})
    s.write()
    got = asked(tmp_path, s, now=s.clock + 5, turned=False)
    assert (got.kind, got.code) == ("unknown", "no-request")


def test_a_missing_file_is_unknown_even_before_a_turn(tmp_path):
    root(tmp_path).mkdir()
    got = api.read("pi", SID, cache_source=str(root(tmp_path)), turned=False)
    assert (got.kind, got.code) == ("unknown", "no-record")
    got = api.read("pi", SID, cache_source=str(tmp_path / "nowhere"), turned=False)
    assert (got.kind, got.code) == ("unknown", "source-unreadable")


# ------------------------------------------------------------------ the shared rules

def test_a_future_stamp_is_unknown(tmp_path):
    s, start = one_turn(tmp_path)
    got = asked(tmp_path, s, now=start - 60)
    assert (got.kind, got.code) == ("unknown", "future-stamp")


@pytest.mark.parametrize("bad", ["../x", "a/b", ".hidden", "a*b", 7])
def test_a_bad_id_is_unknown(tmp_path, bad):
    got = api.read("pi", bad, cache_source=str(tmp_path))
    assert (got.kind, got.code) == ("unknown", "bad-id")


def test_a_long_tail_with_no_request_reaches_the_limit_never_fresh(tmp_path, monkeypatch):
    s = session(tmp_path)
    s.user()
    s.assistant()
    s.user("x" * 20000)
    s.write()
    monkeypatch.setattr(_clock, "CLOCK_BLOCK", 1024)
    monkeypatch.setattr(_clock, "CLOCK_SCAN_LIMIT", 4096)
    got = asked(tmp_path, s, now=s.clock + 5, turned=False)
    assert (got.kind, got.code) == ("unknown", "scan-limit")


def test_lines_that_will_not_parse_and_no_request_are_unknown(tmp_path):
    s = session(tmp_path)
    s.user()
    s.raw("{not json")
    s.write()
    got = asked(tmp_path, s, now=s.clock + 5, turned=False)
    assert (got.kind, got.code) == ("unknown", "malformed")


def test_one_session_in_two_files_is_unknown(tmp_path):
    s, start = one_turn(tmp_path)
    (root(tmp_path) / s.path.name).write_bytes(s.path.read_bytes())
    got = asked(tmp_path, s, now=start + 5)
    assert (got.kind, got.code) == ("unknown", "split")


def test_with_no_source_every_pi_root_sessions_knows_is_asked(tmp_path, monkeypatch):
    s, start = one_turn(tmp_path)
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(root(tmp_path)))
    got = api.read("pi", SID, now=start + 30)
    assert got.kind == "warm" and got.age_s == pytest.approx(30)


def test_pi_is_the_last_harness_read_has_a_clock_for():
    assert api.HARNESSES[-1] == "pi" == pi.HARNESS
