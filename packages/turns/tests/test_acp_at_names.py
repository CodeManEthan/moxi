"""Files named with `@` in a text nobody typed on the page: the ACP host writes each one
Grok would attach plain, through the core's `moxi.mentions`, with the lookup on the
session's own folder; the page's text, and every text of another harness, go as given."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from moxi import mentions

from moxi_turns import doctor
from moxi_turns.acp import grok, host as host_module, profiles
from moxi_turns.acp.grok import PROFILE
from moxi_turns.acp.host import launch
from moxi_turns.endpoint import Endpoint

FAKE = Path(__file__).with_name("fake_acp_agent.py")
NAMED = "read @notes.txt and @notes.txt:3 now"
UNCHANGED = ("read @missing.txt", "mail me@notes.txt", "look in @src", "no name here",
             "/review @missing.txt")


@pytest.fixture
def work_dir(tmp_path):
    """The session's folder: a file `notes.txt` and a folder `src`."""
    made = tmp_path / "work"
    (made / "src").mkdir(parents=True)
    (made / "notes.txt").write_text("notes", encoding="utf-8")
    return made


@pytest.fixture
def hosted(turns_env, tmp_path, work_dir, monkeypatch):
    """A host on the fake agent in `work_dir`, under Grok's profile or the one given."""
    started = []
    monkeypatch.setattr(grok, "MANAGED", {})

    def start(profile=None, *, env=None, **given):
        marks = {} if profile else {"FAKE_ACP_AUTH_METHODS": "xai.api_key,grok.com"}
        profile = profile or replace(
            PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE)))
        full = {**os.environ, **marks, "FAKE_ACP_LOG": str(tmp_path / "agent.jsonl"),
                "GROK_HOME": str(tmp_path / "grok"), **(env or {})}
        for name in PROFILE.key_env:
            full.pop(name, None)
        host, endpoint = launch(profile, cwd=work_dir, env=full, **given)
        started.append(endpoint)
        return host, endpoint

    yield start
    for endpoint in started:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


@pytest.fixture
def start_context(monkeypatch):
    """The listeners' start context, naming a file, for every session a host opens."""
    real = Endpoint.ready

    def ready(self, source, session_id, **kw):
        real(self, source, session_id, **kw)
        return "the start names @notes.txt"

    monkeypatch.setattr(Endpoint, "ready", ready)


def frames(tmp_path):
    log = tmp_path / "agent.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def prompts(tmp_path):
    return [[block["text"] for block in frame["params"]["prompt"]]
            for frame in frames(tmp_path) if frame.get("method") == "session/prompt"]


def steers(tmp_path):
    return [frame["params"]["text"] for frame in frames(tmp_path)
            if frame.get("method") == "_x.ai/interject"]


def wait_for(read, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not (got := read()):
        assert time.monotonic() < deadline, "it never came"
        time.sleep(0.01)
    return got


def as_grok_reads(text, work_dir):
    return mentions.plain(text, "grok", mentions.on_disk(str(work_dir)))


def deliver(endpoint, text, by):
    delivery = endpoint.deliver(text, by=by)
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"


def steer(host, endpoint, tmp_path, text, by):
    """Steer `text` into a held turn; the text the agent was sent."""
    held = endpoint.deliver("hold-me", by="page")
    wait_for(lambda: endpoint.ledger.open)
    steered = endpoint.steer(text, by=by)
    endpoint.wait(steered.id, "started", 5)
    host.cancel()
    assert endpoint.wait(held.id, "ended", 5).outcome == "aborted"
    return steers(tmp_path)[-1]


# -- Grok: a delivery, a steer and a first turn -----------------------------------------


@pytest.mark.parametrize("by", ["comms", None])
def test_a_delivery_naming_a_file_in_its_cwd_reaches_grok_plain(hosted, tmp_path,
                                                                    work_dir, by):
    _, endpoint = hosted()
    deliver(endpoint, NAMED, by)
    [[sent]] = prompts(tmp_path)
    assert sent == as_grok_reads(NAMED, work_dir) == "read `@notes.txt` and `@notes.txt:3` now"
    assert mentions.attached(sent, "grok", mentions.on_disk(str(work_dir))) == []


@pytest.mark.parametrize("text", UNCHANGED)
def test_a_delivery_naming_no_file_in_its_cwd_reaches_grok_unchanged(hosted, tmp_path,
                                                                        text):
    _, endpoint = hosted()
    deliver(endpoint, text, "comms")
    [[sent]] = prompts(tmp_path)
    assert sent == (f"Message from comms:\n\n{text}" if text.startswith("/") else text)


def test_a_steer_naming_a_file_in_its_cwd_reaches_grok_plain(hosted, tmp_path, work_dir):
    host, endpoint = hosted()
    assert steer(host, endpoint, tmp_path, NAMED, "agent") == as_grok_reads(NAMED, work_dir)


def test_a_steer_that_starts_with_a_slash_keeps_its_line_and_is_plain(hosted, tmp_path):
    host, endpoint = hosted()
    assert steer(host, endpoint, tmp_path, "/look @notes.txt", "agent") == (
        "Message from agent:\n\n/look `@notes.txt`")


@pytest.mark.parametrize("text", UNCHANGED[:3])
def test_a_steer_naming_no_file_in_its_cwd_reaches_grok_unchanged(hosted, tmp_path, text):
    host, endpoint = hosted()
    assert steer(host, endpoint, tmp_path, text, "agent") == text


def test_a_first_turns_start_context_and_instructions_reach_grok_plain(
        hosted, tmp_path, work_dir, start_context):
    _, endpoint = hosted(resume="kept-1", instructions="then @notes.txt again")
    deliver(endpoint, "hello", "comms")
    [[text, context]] = prompts(tmp_path)
    assert text == "hello"
    assert context == "\n\nthe start names `@notes.txt`\n\nthen `@notes.txt` again"
    assert context == "\n\n" + as_grok_reads(
        "the start names @notes.txt\n\nthen @notes.txt again", work_dir)


# -- the page's own words -----------------------------------------------------------------


@pytest.mark.parametrize("text", [NAMED, "/look @notes.txt", *UNCHANGED])
def test_words_typed_on_the_page_reach_grok_as_typed(hosted, tmp_path, text):
    _, endpoint = hosted()
    deliver(endpoint, text, "page")
    assert prompts(tmp_path)[0][0] == text


def test_a_steer_typed_on_the_page_reaches_grok_as_typed(hosted, tmp_path):
    host, endpoint = hosted()
    assert steer(host, endpoint, tmp_path, NAMED, "page") == NAMED


def test_the_page_keeps_its_words_while_the_first_turns_context_goes_plain(
        hosted, tmp_path, start_context):
    _, endpoint = hosted(resume="kept-1")
    deliver(endpoint, NAMED, "page")
    [[text, context]] = prompts(tmp_path)
    assert text == NAMED and context == "\n\nthe start names `@notes.txt`"


# -- another harness, an unreadable folder, a core without the reading ----------------


def test_grok_is_the_only_shipped_profile_with_a_reading_and_it_is_the_cores():
    assert [name for name in profiles.names()
            if profiles.get(name).mentions is not None] == ["grok"]
    assert PROFILE.mentions in mentions.FINDERS


def test_another_harness_gets_every_text_unchanged(hosted, tmp_path, start_context):
    profile = replace(profiles.test_profile((sys.executable, str(FAKE))),
                      steer=grok.steer, instructions="first-prompt",
                      start_context="first-prompt")
    host, endpoint = hosted(profile, resume="kept-1", instructions="then @notes.txt again")
    deliver(endpoint, NAMED, "comms")
    assert prompts(tmp_path) == [
        [NAMED, "\n\nthe start names @notes.txt\n\nthen @notes.txt again"]]
    assert steer(host, endpoint, tmp_path, NAMED, "agent") == NAMED


def every_name_a_file(text):
    return mentions.plain(text, "grok", lambda _path: "file")


def test_a_lookup_that_fails_counts_each_name_as_a_file_and_the_text_goes(
        hosted, tmp_path, monkeypatch):
    def failing(_cwd, **_kw):
        def lookup(_path):
            raise OSError("the folder can't be read")
        return lookup

    monkeypatch.setattr(mentions, "on_disk", failing)
    _, endpoint = hosted()
    text = "read @missing.txt and mail me@x.org"
    deliver(endpoint, text, "comms")
    assert prompts(tmp_path) == [[every_name_a_file(text)]]
    assert prompts(tmp_path) == [["read missing.txt and mail me@x.org"]]


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="a folder's mode refuses nothing to root or on Windows")
def test_a_cwd_that_cannot_be_read_stops_no_delivery(hosted, tmp_path, work_dir):
    _, endpoint = hosted()
    work_dir.chmod(0)
    try:
        deliver(endpoint, "read @missing.txt", "comms")
    finally:
        work_dir.chmod(0o755)
    assert prompts(tmp_path) == [[every_name_a_file("read @missing.txt")]]
    assert prompts(tmp_path) == [["read missing.txt"]]


def test_a_core_without_the_reading_sends_each_text_as_given(hosted, tmp_path, monkeypatch):
    monkeypatch.setattr(host_module, "mentions", None)
    _, endpoint = hosted()
    deliver(endpoint, NAMED, "comms")
    assert prompts(tmp_path) == [[NAMED]]


# -- what the launch, the doctor and the README say --------------------------------------


def test_the_launch_says_nothing_of_attached_files(hosted, capfd):
    hosted()
    assert "attached" not in capfd.readouterr().err
    assert PROFILE.launch_notes == ()


def test_the_doctor_says_nothing_of_attached_files(monkeypatch):
    from types import SimpleNamespace

    from moxi import proc

    from moxi_turns import guards
    from moxi_turns.guards import Loaded

    monkeypatch.setattr(profiles, "_load", lambda: None)
    monkeypatch.setattr(profiles, "_PROFILES", {"grok": PROFILE})
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/x/grok")
    monkeypatch.setattr(proc, "run", lambda *_a, **_kw: SimpleNamespace(
        returncode=0, stdout=b"grok 1.0.116\n", stderr=b""))
    monkeypatch.setattr(guards, "load", lambda **_kw: Loaded(on=()))
    rows = doctor._acp_rows({}, [])  # noqa: SLF001 -- the doctor's ACP rows alone
    assert "ACP grok terms" in {row.name for row in rows}
    assert not any("attach" in f"{row.name} {row.detail}" for row in rows)


def test_the_readme_says_the_page_alone_sends_a_named_file_to_grok():
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    assert "is still attached" not in readme
    assert "reaches Grok as plain text" in readme
