"""The launcher's provider for the connector: the seam, the `work` section's lines and
counts, its redaction, and the fallback for a connector without interface 2."""

from __future__ import annotations

import os
from importlib import metadata
from types import SimpleNamespace

import pytest
from moxi import modules, proc

import launcher_page_kit as kit
from moxi_launcher import connector, store

#: A made-up token of a credentials rule's shape.
TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
HERE = SimpleNamespace(env=None)


def host(interface: int = connector.INTERFACE):
    found = modules.load("connector", interface=interface)
    assert found.ok, found.reason
    return found.api


class Secrets:
    """secrets' API with a `chat_redact` the test sets."""

    def __init__(self, chat_redact=lambda text: text):
        self.chat_redact = chat_redact


def run(name: str, project: str | None = None, *, identity: str | None = None):
    return SimpleNamespace(request_id=f"r-{name}", name=name, identity=identity,
                           project_key=project)


def built(runs=(), *, secrets=None, **kw):
    secrets = secrets or Secrets()
    return connector.build(host(), running=lambda: tuple(runs),
                           load_secrets=lambda: secrets, **kw)


def read(runs=(), **kw):
    launcher, _ = built(runs, **kw)
    return launcher.read()


# --- the seam --------------------------------------------------------------------------

def test_the_entry_is_named_for_the_module_and_loads_the_provider():
    entries = [e for e in metadata.entry_points(group="moxi.connector.providers")
               if e.name == "launcher"]
    assert [e.value for e in entries] == ["moxi_launcher.connector:PROVIDER"]
    assert entries[0].load() is connector.PROVIDER


def test_the_connector_extra_alone_brings_secrets_and_its_chat_sets():
    import re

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
        for text in metadata.requires("moxi-launcher") or []:
            name, extras, of = parsed(text)
            if of != extra:
                continue
            if name == "moxi-launcher":
                for inner in extras - seen:
                    out.update(brought(inner, seen | {extra}))
            else:
                out[name] = extras
        return out

    got = brought("connector")
    assert "moxi-connector" in got
    assert "personal-data" in got.get("moxi-secrets", frozenset())


def test_the_provider_gives_the_work_section_and_no_tools():
    api = host()
    _, provider = built()
    assert provider.tools == ()
    assert (provider.section.kind, provider.section.title) == ("work",
                                                                "Agent sessions running")
    assert api.section_problem(provider.section) is None
    assert "work" in api.SECTION_KINDS


def test_with_only_interface_one_it_gives_no_section_and_says_so():
    launcher, provider = connector.build(host(1), interface=1)
    assert provider.section is None
    rows = provider.status()
    assert [(r.name, r.level) for r in rows] == [("section", "warn")]
    assert "interface 2" in rows[0].text


# --- the lines -------------------------------------------------------------------------

def test_sessions_are_grouped_by_project_most_first_named_by_identity_else_name():
    runs = [run("tidy-1", "web"), run("launch-a", "shop", identity="planner"),
            run("launch-b", "shop", identity="reviewer"), run("launch-c", "shop")]
    reading = read(runs)
    assert reading.state == "ok"
    assert reading.lines == ("4 sessions run now in 2 projects.",
                             "shop: planner, reviewer and launch-c.",
                             "web: tidy-1.")
    assert reading.counts == {"sessions": 4, "projects": 2}
    assert reading.unscanned == 0


def test_a_project_line_names_four_sessions_and_how_many_more():
    runs = [run(f"s{i}", "shop") for i in range(6)]
    assert read(runs).lines == ("6 sessions run now in 1 project.",
                                "shop: s0, s1, s2, s3 and 2 more.")


def test_one_session_reads_in_the_singular():
    assert read([run("solo", "web")]).lines == ("1 session runs now in 1 project.",
                                                "web: solo.")


def test_launches_with_no_project_key_are_listed_under_no_project():
    reading = read([run("a", "web"), run("b", "web"), run("c")])
    assert reading.lines == ("3 sessions run now: 2 in 1 project and 1 in no project.",
                             "web: a and b.", "no project: c.")
    assert reading.counts == {"sessions": 3, "projects": 1}
    only = read([run("c"), run("d")])
    assert only.lines == ("2 sessions run now, in no project.", "no project: c and d.")
    assert only.counts == {"sessions": 2, "projects": 0}


def test_past_four_projects_one_line_says_how_many_more():
    runs = [run(f"{key}-{i}", key) for key, n in
            (("a", 5), ("b", 4), ("c", 3), ("d", 2), ("e", 1), ("f", 1)) for i in range(n)]
    reading = read(runs)
    assert reading.lines[1].startswith("a: ")
    assert [line.split(":")[0] for line in reading.lines[1:5]] == ["a", "b", "c", "d"]
    assert reading.lines[-1] == "And 2 more projects."
    assert len(reading.lines) == 6
    assert reading.counts == {"sessions": 16, "projects": 6}


def test_more_projects_line_names_sessions_in_no_project_when_they_are_left_out():
    runs = [run(f"{key}-{i}", key) for key, n in
            (("a", 3), ("b", 3), ("c", 3), ("d", 3), ("e", 2)) for i in range(n)]
    runs += [run("loose")]
    assert read(runs).lines[-1] == "And 1 more project, and sessions in no project."
    runs = [run(f"{key}-{i}", key) for key, n in
            (("a", 3), ("b", 3), ("c", 3), ("d", 3)) for i in range(n)] + [run("loose")]
    assert read(runs).lines[-1] == "And sessions in no project."


def test_ties_put_projects_before_no_project_then_by_key():
    reading = read([run("x"), run("y", "zeta"), run("z", "alpha")])
    assert [line.split(":")[0] for line in reading.lines[1:]] == ["alpha", "zeta",
                                                                 "no project"]


def test_nothing_running_says_so():
    reading = read([])
    assert reading.lines == ("No agent sessions run now.",)
    assert reading.counts == {"sessions": 0, "projects": 0}


def test_a_long_line_names_fewer_sessions_until_it_fits():
    runs = [run("n" * 60 + str(i), "shop") for i in range(4)]
    line = read(runs).lines[1]
    assert len(line) <= connector.LINE_MAX_CHARS
    assert line.endswith(" and 2 more.")


def test_a_line_break_in_a_name_becomes_a_space():
    assert read([run("two\nlines", "web")]).lines[1] == "web: two lines."


# --- redaction -------------------------------------------------------------------------

def test_every_line_goes_through_the_chat_redaction_whole():
    seen = []

    def chat_redact(text):
        seen.append(text)
        return text.replace("secret-name", "[REDACTED:x]")

    reading = read([run("secret-name", "web")], secrets=Secrets(chat_redact))
    assert reading.lines[1] == "web: [REDACTED:x]."
    assert seen[0] == ""                                  # the gate's check
    assert seen[1:] == ["1 session runs now in 1 project.", "web: secret-name."]


def test_a_planted_token_is_redacted_by_the_real_chat_sets():
    found = modules.load("secrets", interface=1)
    assert found.ok, found.reason
    launcher, _ = connector.build(host(), running=lambda: (run(TOKEN, "web"),))
    reading = launcher.read()
    assert reading.state == "ok"
    for line in reading.lines:
        assert TOKEN[:12] not in line and TOKEN[-12:] not in line
    assert "[REDACTED:" in reading.lines[1]


def test_an_unscanned_line_is_dropped_and_counted():
    def chat_redact(text):
        return connector.UNSCANNED if "web" in text else text

    reading = read([run("a", "web"), run("b", "shop")], secrets=Secrets(chat_redact))
    assert reading.lines == ("2 sessions run now in 2 projects.", "shop: b.")
    assert reading.unscanned == 1


@pytest.mark.parametrize("load", [
    pytest.param(lambda: (_ for _ in ()).throw(connector.Off("missing")), id="missing"),
    pytest.param(lambda: SimpleNamespace(), id="no-chat-redact"),
    pytest.param(lambda: Secrets(lambda text: 1 / 0), id="raises"),
    pytest.param(lambda: Secrets(lambda text: connector.UNSCANNED), id="unscanned"),
])
def test_without_redaction_the_section_is_off_and_the_row_fails(load):
    launcher, provider = connector.build(host(), running=lambda: (run("a", "web"),),
                                         load_secrets=load)
    reading = launcher.read()
    assert (reading.state, reading.why, reading.lines) == ("off", connector.OFF_WHY, ())
    rows = provider.status()
    assert [(r.name, r.level) for r in rows] == [("redaction", "fail")]
    assert rows[0].text.endswith("the work section is off")


def test_a_chat_set_that_fails_mid_read_turns_the_section_off():
    calls = []

    def chat_redact(text):
        calls.append(text)
        if len(calls) > 2:
            raise RuntimeError("set gone")
        return text

    reading = read([run("a", "web")], secrets=Secrets(chat_redact))
    assert (reading.state, reading.lines) == ("off", ())


def test_the_redaction_row_is_ok_when_the_chat_sets_load():
    _, provider = built()
    assert [(r.name, r.level) for r in provider.status()] == [("redaction", "ok")]


# --- the launch log --------------------------------------------------------------------

def test_a_launch_log_that_cant_be_read_raises_so_the_section_shows_failed():
    def broken():
        raise store.Busy("held")

    launcher, _ = connector.build(host(), running=broken,
                                  load_secrets=lambda: Secrets())
    with pytest.raises(store.Busy):
        launcher.read()


def test_the_section_reads_the_live_launches_from_the_launch_log():
    me = proc.identity(os.getpid())
    with kit.launch_log(HERE) as conn:
        for request_id, identity, live in (("r-1", "planner", True),
                                           ("r-2", None, False)):
            store.insert(conn, request_id=request_id, by="alice", harness="claude",
                         target="headless", cwd="/work/proj-a",
                         values={"harness": "claude", "target": "headless",
                                 "cwd": "/work/proj-a", "name": f"name-{request_id}"},
                         argv=["claude"], env={}, posture="operator",
                         session_id=f"session-{request_id}", identity=identity,
                         project_key="proj-a", scope="proj-a")
            store.set_state(conn, request_id, "started", pid=me.pid,
                            pid_started=me.started if live else 1.0)
    launcher, _ = connector.build(host(), load_secrets=lambda: Secrets())
    reading = launcher.read()
    assert reading.lines == ("1 session runs now in 1 project.", "proj-a: planner.")
    assert reading.counts == {"sessions": 1, "projects": 1}


def test_the_provider_acts_as_no_identity_only_where_the_host_reads_it(monkeypatch):
    """Its tools and section are the same whatever the grant, so it says `identity="none"`
    to a host offering interface 8, and says nothing to an older one."""
    import importlib
    from types import SimpleNamespace

    from moxi import modules as moxi_modules

    provider_module = importlib.import_module("moxi_launcher.connector")

    def provider():
        got = provider_module.build()
        return got[1] if isinstance(got, tuple) else got

    assert provider().identity == "none"
    real = moxi_modules.load
    monkeypatch.setattr(moxi_modules, "load", lambda name, interface=None: (
        SimpleNamespace(ok=False) if interface == 8 else real(name, interface=interface)))
    assert provider().identity is None
