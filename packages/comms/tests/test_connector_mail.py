"""comms' `mail` section of the connector's `startup` tool: the line, its counts, its
redaction, that it leaves the mail unread, and the provider's interface fallback."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_comms import connector
from moxi_comms import chat_redaction
from moxi_comms.connector import mail, tools as tools_mod
from moxi_comms.connector.link import Link
from moxi_comms.daemon import WINDOW
from moxi_comms.paths import comms_db

from conftest import wait_until
from connector_kit import interface_3

_host = modules.load("connector", interface=2)
if not _host.ok:
    pytest.skip(f"the connector module with interface 2 is not installed: {_host.reason}",
                allow_module_level=True)
provider_api = _host.api
Reading = provider_api.Reading
ME = "claude-app"
NOW = 1_800_000_000.0


def stamp(seconds_ago: float) -> str:
    import time

    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - seconds_ago))


def fake_link(pending=(), *, bound=True, identity=ME):
    return SimpleNamespace(bound=bound, identity=identity, pending=lambda: list(pending))


def msg(mid, author, seconds_ago=None):
    p = {"message_id": str(mid), "author": {"name": author}, "text": "the body"}
    if seconds_ago is not None:
        p["timestamp"] = stamp(seconds_ago)
    return p


def plain():
    return (lambda text: text), None


def read(link, **kw):
    kw.setdefault("redact", plain)
    return mail.read(link, Reading, clock=lambda: NOW, **kw)


# --------------------------------------------------------------------------- the line

def test_no_mail_names_the_identity_and_counts_zero():
    got = read(fake_link())
    assert got.state == "ok"
    assert got.lines == (f"You are {ME} in comms. No mail waits.",)
    assert got.counts == {"waiting": 0}


def test_waiting_mail_is_counted_with_the_oldest_age_and_the_senders():
    got = read(fake_link([msg(7, "planner", 14 * 60), msg(9, "reviewer", 30),
                          msg(11, "planner", 5)]))
    assert got.lines == (f"You are {ME} in comms. 3 messages wait, the oldest 14 minutes "
                         "old, from planner and reviewer.",)
    assert got.counts == {"waiting": 3}


def test_one_message_reads_in_the_singular():
    got = read(fake_link([msg(1, "planner", 2 * 3600 + 5)]))
    assert got.lines == (f"You are {ME} in comms. 1 message waits, 2 hours old, from "
                         "planner.",)


def test_a_fresh_message_is_under_a_minute_old_and_an_unknown_time_says_no_age():
    got = read(fake_link([msg(1, "planner", 10)]))
    assert "1 message waits, under a minute old, from planner." in got.lines[0]
    got = read(fake_link([msg(1, "planner"), msg(2, "lead")]))
    assert got.lines[0].endswith("2 messages wait, from planner and lead.")


def test_past_four_senders_the_rest_are_counted():
    names = ["a", "b", "c", "d", "e", "f"]
    got = read(fake_link([msg(i, n, 60) for i, n in enumerate(names)]))
    assert got.lines[0].endswith("from a, b, c, d and 2 more.")


def test_a_full_push_window_says_more_may_wait():
    got = read(fake_link([msg(i, "planner", 60) for i in range(WINDOW)]))
    assert f"{WINDOW} or more messages wait" in got.lines[0]
    assert got.counts == {"waiting": WINDOW}


def test_no_message_text_or_id_reaches_the_line():
    got = read(fake_link([msg(4242, "planner", 60)]))
    assert "the body" not in got.lines[0] and "4242" not in got.lines[0]


def test_an_unbound_link_says_comms_is_unreachable_with_no_count():
    for link in (fake_link(bound=False), None):
        got = read(link)
        assert got.state == "ok"
        assert got.lines == (mail.UNREACHABLE,)
        assert got.counts == {}


# --------------------------------------------------------------------------- redaction

def test_every_line_goes_through_the_redaction():
    def redact():
        return (lambda text: text.replace("reviewer", "[REDACTED:name]")), None

    got = read(fake_link([msg(1, "reviewer", 60)]), redact=redact)
    assert "reviewer" not in got.lines[0] and "[REDACTED:name]" in got.lines[0]


def test_redaction_that_cant_run_turns_the_section_off():
    got = read(fake_link([msg(1, "planner", 60)]),
               redact=lambda: (None, "the secrets module is absent"))
    assert (got.state, got.why, got.lines) == ("off", "secrets can't be checked", ())


def test_redaction_that_raises_turns_the_section_off():
    def boom(_text):
        raise RuntimeError("a chat set failed")

    got = read(fake_link([msg(1, "planner", 60)]), redact=lambda: (boom, None))
    assert (got.state, got.why, got.lines) == ("off", "secrets can't be checked", ())


def test_an_unscanned_line_is_dropped_and_counted():
    got = read(fake_link([msg(1, "planner", 60)]),
               redact=lambda: ((lambda _t: mail.UNSCANNED), None))
    assert got.state == "ok" and got.lines == () and got.unscanned == 1
    assert got.counts == {"waiting": 1}


def test_the_redaction_is_secrets_chat_redact_through_moxi_modules(monkeypatch):
    chat_redact, why = mail.redaction()
    assert why is None and chat_redact("") == ""
    absent = SimpleNamespace(ok=False, api=None, state="absent", reason="not installed")
    monkeypatch.setattr(chat_redaction.modules, "load", lambda name, interface=None: absent)
    chat_redact, why = mail.redaction()
    assert chat_redact is None and "absent" in why


def test_the_connector_extra_alone_brings_secrets_and_its_chat_sets():
    import re
    from importlib import metadata

    def parsed(text):
        # One Requires-Dist line: a name, maybe [extras], specifiers, and then
        # "; extra == '<name>'" when an extra brings it. Any other marker fails the test,
        # so a line this reading can't judge is never skipped by mistake.
        spec, _, marker = text.partition(";")
        name, extras = re.match(r"\s*([A-Za-z0-9._-]+)\s*(?:\[([^\]]*)\])?", spec).groups()
        extras = {e.strip() for e in (extras or "").split(",") if e.strip()}
        if not marker.strip():
            return name, extras, None
        found = re.fullmatch(r"""\s*extra\s*==\s*(['"])([^'"]+)\1\s*""", marker)
        assert found, f"a marker this test does not read: {marker!r}"
        return name, extras, found.group(2)

    def brought(extra, seen=frozenset()):
        out = {}
        for text in metadata.requires("moxi-comms") or []:
            name, extras, of = parsed(text)
            if of != extra:
                continue
            if name == "moxi-comms":
                for inner in extras - seen:
                    out.update(brought(inner, seen | {extra}))
            else:
                out[name] = extras
        return out

    got = brought("connector")
    assert "moxi-connector" in got and "python-stdnum" in got
    assert "personal-data" in got.get("moxi-secrets", set())


# --------------------------------------------------------------------------- with comms

@pytest.fixture
def link(rig):
    got = Link(ME, backoff=lambda: iter(lambda: 0.05, None), held_retry=0.2)
    got.start()
    yield got
    got.stop()


def test_the_section_counts_pending_mail_and_leaves_it_unread(rig, link):
    assert wait_until(lambda: link.bound)
    ids = [str(rig.post_as("planner@proj-a", [ME], f"m{i}").id) for i in range(2)]
    assert wait_until(lambda: len(link.pending()) == 2)
    got = mail.read(link, Reading)
    assert got.counts == {"waiting": 2}
    assert got.lines[0].startswith(f"You are {ME} in comms. 2 messages wait")
    assert got.lines[0].endswith("from planner@proj-a.")
    # Nothing was opened or acked: the same mail is still pending and check_messages
    # returns it.
    assert [p["message_id"] for p in link.pending()] == ids
    b = rig.daemon.bindings[ME]
    assert {str(i) for i in b.delivered - b.handled} >= set(ids)
    t = tools_mod.Tools(link, result=provider_api.Result,
                        on_refused=provider_api.Result.refused, wait_default_s=2,
                        wait_max=5, record=rig.record)

    class Ctx:
        def after_answer(self, fn):
            self.after = fn

        def log(self, **_fields):
            pass

    async def go():
        ctx = Ctx()
        got = await t.check_messages({}, ctx)
        written = True
        await ctx.after(written)
        return got

    got = asyncio.run(go())
    assert [m["id"] for m in got.structured["messages"]] == list(reversed(ids))


# --------------------------------------------------------------------------- the provider

def test_the_provider_declares_the_mail_section_keyed_on_the_identifier(rig, link):
    comms, provider = connector.build(provider_api,
                                      make_link=lambda identity, operator: link,
                                      record=rig.record)
    section = provider.section
    assert isinstance(section, provider_api.Section) and section.keyed is True
    assert (section.kind, section.title) == ("mail", "Mail for you")
    assert provider_api.section_problem(section) is None
    assert "mail" in provider_api.SECTION_KINDS
    # Before start there is no link: the section reads unreachable, and never raises.
    assert section.read(ME).lines == (mail.UNREACHABLE,)
    asyncio.run(provider.start({"MOXI_COMMS_HOME": str(Path(comms_db()).parents[1])}))
    assert wait_until(lambda: link.bound)
    got = section.read("any-chat")
    assert isinstance(got, Reading) and got.counts == {"waiting": 0}


def test_on_a_host_older_than_interface_6_the_section_is_unkeyed(rig, link):
    comms, provider = connector.build(interface_3(provider_api),
                                      make_link=lambda identity, operator: link,
                                      record=rig.record)
    assert provider.section.keyed is False
    assert provider.section.read().lines == (mail.UNREACHABLE,)


def _older_api():
    """The host's interface 1 as an older host offers it: no Section, no Reading, and a
    Provider that takes no section."""
    def provider(**kw):
        assert "section" not in kw
        return provider_api.Provider(**kw)

    names = ("Result", "StatusRow", "Tool", "Gate", "Ctx")
    return SimpleNamespace(Provider=provider, **{n: getattr(provider_api, n) for n in names})


def test_with_only_interface_1_the_provider_serves_its_tools_without_a_section(rig, link):
    older = _older_api()
    assert not connector.has_sections(older)
    comms, provider = connector.build(older, make_link=lambda identity, operator: link,
                                      record=rig.record)
    assert provider.section is None
    assert [t.name for t in provider.tools] == list(tools_mod.NAMES)
    assert all(r.name != "mail section" for r in provider.status())


def test_interface_falls_back_to_1_when_the_host_offers_no_2(monkeypatch):
    sentinel = object()

    def load(name, interface=None):
        if interface == 2:
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason="offers interfaces {1}; the caller speaks 2")
        return SimpleNamespace(ok=True, api=sentinel, state="present", reason=None)

    monkeypatch.setattr(connector.modules, "load", load)
    assert connector._interface() is sentinel


def test_the_status_says_why_the_mail_section_is_off(monkeypatch, rig, link):
    comms, provider = connector.build(provider_api,
                                      make_link=lambda identity, operator: link,
                                      record=rig.record)
    assert all(r.name != "mail section" for r in provider.status())
    monkeypatch.setattr(mail, "redaction",
                        lambda: (None, "the secrets module is absent"))
    [row] = [r for r in provider.status() if r.name == "mail section"]
    assert row.level == "warn" and "secrets module is absent" in row.text
