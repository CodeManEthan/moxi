"""The doctor's rows, each state: quiet while off but for the address warn, the port row
against REACHED_PORTS, the edge with the last check, the providers and the mint gate."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from kit import Running, echo_tool, provider

from moxi.terminal import pasted_line
from moxi_connector import doctor
from moxi_connector.doctor import Grants, Snapshot
from moxi_connector.origin import REACHED_PORTS, Origin
from moxi_connector.provider import Gate

O = Origin("door.example.net")


def tunnel_entry(state="on", provider="tailscale", port=443, exposure="internet"):
    return SimpleNamespace(state=state, exposure=exposure, host="door.example.net",
                           port=port, provider=provider)


ANSWER = {"pid": 4242, "url": O.url,
          "providers": [{"module": "comms", "state": "started", "why": None,
                         "tools": ["agents", "send", "check_messages", "send_and_wait"]}],
          "clashes": {}, "gates": ["comms"],
          "tools": [{"name": "agents", "provider": "comms"}],
          "rows": [["comms identity", "ok", "claude-app is bound"]]}


def snap(**kw) -> Snapshot:
    base = dict(switch=True, port=8452, public_url="", address=tunnel_entry(), origin=O,
                answer=ANSWER, error=None, last_check=None, last_call=None, grants=None)
    base.update(kw)
    return Snapshot(**base)


def by_name(rows) -> dict:
    return {r.name: r for r in rows}


def said(row) -> tuple:
    """A row's sentence, its words and its command."""
    return row.problem, row.fix_words, row.fix_command


def line(*words: str) -> str:
    return pasted_line(list(words))


# -- while off ----------------------------------------------------------------------------

@pytest.mark.parametrize("address", [None, tunnel_entry(state="off"),
                                     tunnel_entry(state="pending")])
def test_off_shows_only_the_switch(address):
    rows = doctor.build(snap(switch=False, address=address, origin=None, answer=None,
                             error="the connector is off",
                             grants=Grants(3, stale=1)))
    assert [(r.name, r.state) for r in rows] == [("switch", "off")]


def test_off_with_a_tunnel_entry_on_warns_on_the_address_alone():
    rows = doctor.build(snap(switch=False, answer=None, error="the connector is off"))
    assert [(r.name, r.state) for r in rows] == [("switch", "off"), ("address", "warn")]
    assert rows[1].detail == doctor.ADDRESS_FORWARDS
    assert said(rows[1]) == (
        "A public address forwards to the connector's port, which nothing of yours holds "
        "while it is off",
        "Remove the address, so nothing on the internet reaches that port. Chat apps you "
        "connected can't reach the connector until you add an address again, or turn the "
        "connector on to serve this one",
        line("moxi", "tunnel", "remove", "connector/mcp"))


# -- while on -----------------------------------------------------------------------------

def test_on_and_well_every_row_is_ok():
    rows = doctor.build(snap(grants=Grants(2)))
    states = {r.name: r.state for r in rows}
    assert states == {"switch": "ok", "process": "ok", "address": "ok", "port": "ok",
                      "edge": "ok", "providers": "ok", "mint gate": "ok",
                      "comms identity": "ok", "grants": "ok"}
    got = by_name(rows)
    assert "pid 4242" in got["process"].detail
    assert got["address"].detail == "https://door.example.net, from tunnel"
    assert got["providers"].detail == "comms, 4 tools"
    assert got["grants"].detail == "2 grants"


ENABLE = ("run moxi connector enable, which gives a server that runs time to answer and "
          "then starts it again if it still doesn't answer. If the server answers but "
          "has to start again, run moxi connector disable, then moxi connector enable. "
          "Disabling revokes every grant")
RESTART = ("restart the connector's server with moxi services restart connector/server "
           "if services is installed. Restarting cuts the calls chat apps have in hand. "
           "Without services, " + ENABLE)
SILENCES = {
    "cold": ("Nothing listens on the connector's control socket, so its door may have stopped",
             "If the server has stopped, start the connector's server with "
             "moxi services start connector/server if services is installed. "
             "Without services, run moxi connector enable, which starts a server "
             "that is down", None),
    "late": ("The connector's control socket gave no answer in time, so its door may be "
             "stuck or busy",
             f"Check again in a moment. If it still gives no answer, {RESTART}",
             line("moxi", "doctor", "connector")),
    "odd": ("Something answered on the connector's control socket, but not with the door's "
            "status",
            f"A door left running from an older version answers this way: {RESTART}", None),
    "broken": ("Moxi could not use the connector's control socket, so whether its door "
               "serves is not known",
               f"Check again in a moment. If it still fails, {RESTART}",
               line("moxi", "doctor", "connector")),
}


@pytest.mark.parametrize("silence", [*SILENCES, None])
def test_no_answer_while_on_fails_the_process_and_hides_the_providers(silence):
    rows = by_name(doctor.build(snap(answer=None, error="nothing serves the socket",
                                     silence=silence)))
    assert rows["process"].state == "fail"
    assert "nothing serves the socket" in rows["process"].detail
    assert said(rows["process"]) == SILENCES[silence or "broken"]
    if silence == "cold":
        assert rows["process"].fix == "moxi connector enable"
    assert not {"providers", "mint gate", "comms identity"} & set(rows)


@pytest.mark.parametrize(("raised", "kind"), [
    ("NotServing", "cold"), ("Timeout", "late"), ("NotRpc", "odd"), ("IpcError", "broken"),
    (OSError, "broken"), (None, "odd")])
def test_the_snapshot_says_what_kept_the_socket_from_answering(config_file, raised, kind):
    from moxi import ipc

    config_file("enabled = true\n")

    def ask(*_args):
        if raised is None:
            return ["not", "a", "status"]
        if raised == "NotRpc":
            raise ipc.NotRpc(b"HTTP/1.1 400", "not JSON-RPC")
        raise (raised if isinstance(raised, type) else getattr(ipc, raised))("no answer")

    taken = doctor.take(ask=ask, tunnel=lambda: None)
    assert taken.answer is None and taken.silence == kind
    assert said(by_name(doctor.build(taken))["process"]) == SILENCES[kind]


def test_no_address_while_on_fails():
    rows = by_name(doctor.build(snap(origin=None, address=None)))
    assert rows["address"].state == "fail" and "503" in rows["address"].detail
    assert said(rows["address"]) == (
        "The connector is on but has no public address, so chat apps cannot reach it",
        "Add its address with tunnel, or set public_url in the connector's settings to an "
        "address you run yourself",
        line("moxi", "tunnel", "add", "connector/mcp"))
    assert "port" not in rows and "edge" not in rows


def test_no_address_from_a_tunnel_entry_or_a_public_url_says_which():
    rows = by_name(doctor.build(snap(origin=None, address=tunnel_entry(state="applying"))))
    assert said(rows["address"]) == (
        "The tunnel entry for the connector gives no public address yet, so chat apps "
        "cannot reach it",
        "See tunnel's status, which names the entry's state and where it reaches",
        line("moxi", "tunnel", "status"))
    rows = by_name(doctor.build(snap(origin=None, public_url="http://door/path")))
    assert said(rows["address"]) == (
        "The connector's public_url setting is not an address it can serve, so chat apps "
        "cannot reach it",
        "Set public_url to an https address with a host name and no path, or remove it to "
        "use tunnel's address. The connector's settings show it",
        line("moxi", "config", "connector"))


def test_a_typed_url_names_its_source():
    rows = by_name(doctor.build(snap(public_url="https://door.example.net", address=None)))
    assert rows["address"].detail.endswith("from public_url")


@pytest.mark.parametrize("port", sorted(REACHED_PORTS) + [8443, 10000, 8452])
def test_the_port_row_against_the_reached_ports(port):
    row = by_name(doctor.build(snap(origin=Origin("door.example.net", port))))["port"]
    if port in REACHED_PORTS:
        assert row.state == "ok"
    else:
        assert row.state == "warn"
        assert "known to reach only ports 443" in row.detail
        assert "The app may say it couldn't reach the server" in row.detail
        assert said(row) == (
            "The connector's address uses a port chat apps are not known to reach",
            "Give the connector an address on a port the detail names, through tunnel or "
            "public_url in the connector's settings", None)


def test_the_edge_warns_off_tailscale_with_the_last_check():
    cf = snap(address=tunnel_entry(provider="cloudflare"))
    row = by_name(doctor.build(cf))["edge"]
    assert row.state == "warn" and row.detail.startswith("Cloudflare.")
    assert doctor.EDGE_WARN in row.detail and "No check has run." in row.detail
    check = line("moxi", "connector", "check")
    assert said(row) == (
        "The connector's address is behind an edge that may turn chat apps away, and no "
        "check has tried it",
        "Check the address from outside, as a chat app reaches it", check)
    failed = {"kind": "check", "at": "2026-11-04T10:44:00.000Z", "passed": False,
              "failed": "reach"}
    row = by_name(doctor.build(snap(public_url="https://door.example.net", address=None,
                                    last_check=failed)))["edge"]
    assert row.detail.startswith("a typed URL.")
    assert "failed at its reach step" in row.detail
    assert said(row) == (
        "The last check of the connector's address failed, so chat apps may not get through",
        "Let the apps' user agents through your edge, Claude-User and Google's among them "
        "(a Cloudflare quick tunnel can't), then check the address again", check)
    passed = {**failed, "passed": True, "failed": None}
    row = by_name(doctor.build(snap(address=tunnel_entry(provider="cloudflare"),
                                    last_check=passed)))["edge"]
    assert "passed" in row.detail
    assert said(row) == (
        "The connector's edge let the last check through, but is not one known to keep "
        "letting chat apps in",
        "Check the address again when an app says it can't reach the server, since an edge "
        "may change what it lets through", check)


def test_no_provider_warns_and_no_gate_fails():
    answer = {**ANSWER, "providers": [], "gates": [], "rows": []}
    rows = by_name(doctor.build(snap(answer=answer)))
    assert rows["providers"].state == "warn" and rows["providers"].detail == doctor.NO_PROVIDER
    assert rows["mint gate"].state == "fail" and rows["mint gate"].detail == doctor.NO_GATE
    assert said(rows["providers"]) == (
        "No installed module gives the connector tools, so it serves none",
        "Install a module that gives it tools, such as notes, memory or comms, if chat apps "
        "should have them", None)
    assert said(rows["mint gate"]) == (
        "No code or key can be minted, because no running module can tell an agent session "
        "from your terminal",
        "Install comms with the connector, which gives that check. If comms is installed, "
        "the providers row says why its tools did not start",
        line("moxi", "install", "comms", "--with", "connector"))
    loading = {**answer, "providers": [{"module": "comms", "state": "loaded", "tools": []}]}
    row = by_name(doctor.build(snap(answer=loading)))["providers"]
    assert row.state == "warn" and row.detail == doctor.NO_PROVIDER
    assert said(row) == (
        "The modules that give the connector tools have not started them, so it serves none",
        "Check again in a moment, since the door may still be starting them",
        line("moxi", "doctor", "connector"))


def test_a_failed_start_or_a_clash_fails_the_providers_row_once():
    answer = {**ANSWER,
              "providers": [*ANSWER["providers"],
                            {"module": "notes", "state": "failed",
                             "why": "its start failed: RuntimeError", "tools": ["read"]}],
              "clashes": {"send": ["comms", "other"]},
              "rows": [["notes", "fail", "its start failed: RuntimeError"],
                       ["tool send", "fail", "declared by comms and other; served by neither"],
                       ["comms identity", "fail", "claude-app is held by pid 7"]]}
    rows = doctor.build(snap(answer=answer))
    got = by_name(rows)
    assert got["providers"].state == "fail"
    assert "notes: its start failed" in got["providers"].detail
    assert "the tool send is declared by comms and other" in got["providers"].detail
    # The provider's own row passes through; the failed entry and the clash don't repeat.
    assert got["comms identity"].state == "fail"
    assert "notes" not in got and "tool send" not in got
    assert said(got["providers"]) == (
        "The tools of several modules are not served, for the reasons the detail names",
        "Take the detail's parts one by one: each names a module or a tool and why the "
        "connector does not serve it", None)
    assert said(got["comms identity"]) == (
        "The comms module reports a fault about the tools it gives the connector",
        "Read the detail, which the comms module wrote, and see that module's own checks "
        "for more",
        line("moxi", "doctor", "comms"))


FAILED = {"module": "notes", "state": "failed", "why": "its start failed: RuntimeError",
          "tools": ["read"]}
REFUSED = {"module": "odd", "state": "refused", "tools": [],
           "why": "its name 'odd' is not the module of moxi-other"}


@pytest.mark.parametrize(("bad", "clashes", "words"), [
    ([FAILED], {}, (
        "The tools the notes module gives the connector could not start, so they are not "
        "served",
        "See the notes module's own checks, which may say why. To load its tools once "
        f"the module is fixed, {RESTART}",
        line("moxi", "doctor", "notes"))),
    ([REFUSED], {}, (
        "The tools offered to the connector as odd were refused, so they are not served",
        "Update the package the detail names, or install it again: the connector cannot "
        "take its tools as they are", None)),
    ([], {"send": ["comms", "other"]}, (
        "Two modules declare a tool named send, so the connector serves it from none of "
        "them",
        "Keep the tool in one of the modules the detail names: update the others, or "
        "uninstall them, which takes away their own tools too", None)),
    ([], {"send": ["comms", "other", "third"]}, (
        "Several modules declare a tool named send, so the connector serves it from none "
        "of them",
        "Keep the tool in one of the modules the detail names: update the others, or "
        "uninstall them, which takes away their own tools too", None)),
])
def test_one_fault_of_the_providers_row_has_its_own_words(bad, clashes, words):
    answer = {**ANSWER, "providers": [*ANSWER["providers"], *bad], "clashes": clashes}
    row = by_name(doctor.build(snap(answer=answer)))["providers"]
    assert row.state == "fail" and said(row) == words


def test_a_provider_row_names_its_module_and_the_connector_s_own_rows_say_theirs():
    answer = {**ANSWER, "providers": [*ANSWER["providers"],
                                      {"module": "notes", "state": "started", "tools": []}],
              "rows": [["notes root", "warn", "the root is gone"],
                       ["comms mail section", "warn", "off, startup shows no mail"],
                       ["stray", "fail", "something broke"],
                       ["startup", "warn", "startup is withheld"]]}
    got = by_name(doctor.build(snap(answer=answer)))
    assert said(got["notes root"]) == (
        "The notes module reports a warning about the tools it gives the connector",
        "Read the detail, which the notes module wrote, and see that module's own checks "
        "for more",
        line("moxi", "doctor", "notes"))
    # A row a provider names like one of the connector's own is still the provider's.
    assert said(got["comms mail section"])[0] == (
        "The comms module reports a warning about the tools it gives the connector")
    assert said(got["stray"]) == (
        "A module that gives the connector tools reports a fault about them",
        "Read the detail, which is that module's own words", None)
    assert said(got["startup"]) == (
        "The connector's startup tool is withheld, so chat apps get no startup sections",
        "The server reads tools.withheld when it starts. If chat apps should have startup, "
        f"take it off that list in the connector's settings, then {RESTART}", None)


LATE = ("serves the sections work (launcher); the work section's read from launcher has "
        "run 75 s, so it shows late until that read ends or the connector restarts")


def test_the_startup_row_says_why_it_is_not_served_or_late():
    def startup(text):
        answer = {**ANSWER, "rows": [["startup", "warn", text]]}
        return said(by_name(doctor.build(snap(answer=answer)))["startup"])

    assert startup("startup isn't served: no module gives a section") == (
        "No module gives a startup section and layered instructions are off, so startup is "
        "not served",
        "Install a module that gives a startup section, such as notes or comms, or turn on "
        "layered instructions in the connector's settings, if chat apps should have startup",
        None)
    assert startup(LATE) == (
        "A startup section's read has run past a minute, so that section shows late",
        f"Wait for the read to end. To cut it short, {RESTART}",
        None)
    two = LATE + "; the mail section's read from comms has run 61 s, so it shows late"
    assert startup(two) == (
        "Startup sections' reads have run past a minute, so those sections show late",
        f"Wait for the reads to end. To cut them short, {RESTART}",
        None)


def test_a_stale_grant_warns_with_the_readd_text():
    row = by_name(doctor.build(snap(grants=Grants(3, stale=1))))["grants"]
    assert row.state == "warn" and doctor.STALE in row.detail
    assert said(row) == (
        "The connector's address changed, so a sign-in made at the old one is refused",
        "In each app that signed in before the change, remove the connector and add it "
        "again with the new address. That ends the old sign-in, which works only if the old "
        "address comes back", None)


# -- the whole run, against a real process ------------------------------------------------

def test_rows_read_the_running_process(make_host, fake, config_file, monkeypatch):
    from moxi_connector import origin as origins

    config_file("enabled = true\n")
    monkeypatch.setattr(origins, "tunnel_address", lambda: tunnel_entry())
    gate = Gate(peer=lambda p: None, shell=lambda env: None)
    host = asyncio.run(make_host(providers={"demo": provider(fake, echo_tool(fake),
                                                              gate=gate)}))
    with Running(host, O):
        rows = by_name(doctor.rows())
    assert {n: r.state for n, r in rows.items()} == {
        "switch": "ok", "process": "ok", "address": "ok", "port": "ok", "edge": "ok",
        "providers": "ok", "mint gate": "ok", "demo bound": "ok", "startup": "warn"}
    assert rows["providers"].detail == "demo, 1 tool"
    assert rows["startup"].detail == "startup isn't served: no module gives a section"
    rows = by_name(doctor.rows())
    assert rows["process"].state == "fail"


def test_rows_while_off_ask_nothing(config_file, monkeypatch):
    config_file("")
    asked = []
    snap_ = doctor.take(ask=lambda *a: asked.append(a), tunnel=lambda: None)
    assert asked == [] and snap_.answer is None
    assert [(r.name, r.state) for r in doctor.build(snap_)] == [("switch", "off")]


# -- the rows a real registry raises, through the doctor -----------------------------------

def _through_the_doctor(reg) -> dict:
    """The doctor's rows for what `reg`'s status gives, as the process answers it."""
    answer = {**ANSWER, "rows": [list(r) for r in reg.status_rows()],
              "providers": [{"module": e.module, "state": e.state, "why": e.why,
                             "tools": [t.name for t in e.provider.tools] if e.provider
                             else []} for e in reg.entries]}
    return by_name(doctor.build(snap(answer=answer)))


def test_the_rows_a_provider_s_declarations_raise_get_the_connector_s_own_words():
    from kit import Fake

    from moxi_connector.provider import Provider, Reading, Section
    from moxi_connector.providers import Registry

    fake = Fake()

    def broken():
        raise RuntimeError("no status")

    def refuses(_identities):
        raise RuntimeError("no list")

    reg = Registry.of({
        "broken": Provider(status=broken, identity="none"),
        "odd": Provider(identity="everyone"),
        "old": Provider(),
        "caller": Provider(identity="caller", on_identities=refuses,
                           check_identity=lambda _name: None),
        "sec": Provider(identity="none", section=Section("Mail!", "Mail", lambda: Reading(["x"]))),
        "work": Provider(identity="none", section=Section("work", "Work", lambda: Reading(["x"])),
                         note="two\nlines"),
        "sess": Provider(identity="none", on_chat_session="not a function"),
        "tooly": Provider(identity="none", tools=(echo_tool(fake, "startup"),
                                                    echo_tool(fake, "facilitate"))),
        "reply": Provider(identity="none", reply_key="Not A Key",
                          reply_line=lambda _who: None),
    })
    asyncio.run(reg.start({}))
    for thread in reg.push_identities(frozenset({None, "grok-bot"})):
        thread.join(5)
    got = _through_the_doctor(reg)
    update = "Update the {} module to a release "
    assert {name: said(row) for name, row in got.items() if row.state != "ok"} == {
        "broken": (
            "The connector could not read what the broken module reports about its tools",
            "See the broken module's own checks, which may say why", None),
        "odd identity kind": (
            "The odd module's identity declaration is refused, so keys and sign-ins naming "
            "one miss its tools",
            update.format("odd") + "that declares its identity as the connector reads it",
            None),
        "old identity kind": (
            "The old module is older than sign-ins that name an identity, so those do not "
            "reach its tools",
            update.format("old") + "that declares what it does with a grant's identity",
            None),
        "caller identities": (
            "The caller module could not take the identities the connector handed it, so it "
            "may act on an old list",
            "See the caller module's own checks, which may say why", None),
        "sec section": (
            "The startup section the sec module gives is refused, so chat apps do not see it",
            update.format("sec") + "whose section the connector takes", None),
        "work note": (
            "The note the work module gives above the startup sections is refused, so chat "
            "apps do not see it",
            update.format("work") + "whose note the connector takes", None),
        "sess session": (
            "The sess module declares a way to take the chat's session id that cannot be "
            "called",
            update.format("sess") + "whose session hand-off the connector can call", None),
        "tooly tool startup": (
            "The tooly module's tool named startup is left out, since the connector serves "
            "its own",
            update.format("tooly") + "that leaves that tool to the connector. Until then "
            "the connector's own startup is served in its place", None),
        "tooly tool facilitate": (
            "The tooly module's tool named facilitate is left out, since the connector "
            "serves its own",
            update.format("tooly") + "that leaves that tool to the connector. Until then "
            "the connector's own facilitate is served in its place", None),
        "reply reply line": (
            "The reply line the reply module declares is refused, so the connector adds "
            "none from it",
            update.format("reply") + "whose reply line the connector takes", None),
    }


def test_the_startup_rows_a_real_registry_raises_get_their_words():
    from moxi_connector.provider import Provider
    from moxi_connector.providers import Registry

    withheld = Registry.of({"plain": Provider()}, withheld=["startup"])
    asyncio.run(withheld.start({}))
    assert said(_through_the_doctor(withheld)["startup"])[0] == (
        "The connector's startup tool is withheld, so chat apps get no startup sections")
    bare = Registry.of({"plain": Provider()})
    asyncio.run(bare.start({}))
    assert said(_through_the_doctor(bare)["startup"])[0] == (
        "No module gives a startup section and layered instructions are off, so startup is "
        "not served")


# -- the sentences' form, and the announcement ---------------------------------------------

def _every_fault():
    from moxi_connector import checks

    found = [f for f in vars(doctor).values() if isinstance(f, doctor.Fault)]
    found += [doctor.Fault(*words) for words in checks.SILENCES.values()]
    found += [doctor.status_fault(name, state, text, ["notes"]) for name, state, text in (
        ("notes root", "fail", "gone"), ("stray", "warn", "x"), ("notes", "fail",
                                                                 "its status failed: E"))]
    found += [doctor._entry_fault(FAILED), doctor._entry_fault(REFUSED),
              doctor._clash_fault("send", ["a", "b"]), doctor._clash_fault("send", "abc")]
    found += [doctor.Fault(fault.problem.format(m="notes"), fault.words.format(m="notes"))
              for _after, _start, fault in doctor._DECLARED]
    return found


@pytest.mark.parametrize("fault", _every_fault(), ids=lambda f: f.problem[:40])
def test_every_sentence_keeps_the_rows_form(fault):
    problem, words = fault.problem, fault.words
    assert problem[0].isupper() and not problem.endswith(".")
    assert len(problem) <= 100 and not set(";`") & set(problem)
    assert words and words[0].isupper() and not words.endswith(".")
    for word in fault.command or ():
        assert not word.startswith(("<", "~", "$")) and not word.isupper()


def test_the_announcement_gives_the_short_line_and_the_daemon_s_words():
    from moxi import modules, units

    from moxi_connector import module as announcement

    assert announcement.SHORT_SUMMARY == "an MCP server for the Claude apps"
    assert announcement.ANNOUNCES == 6
    assert not hasattr(announcement, "SHOWN_ON")
    daemon = announcement.DAEMONS["server"]
    assert daemon["title"] == "Connector door"
    assert daemon["purpose"] == ("Serves the public MCP door that chat apps reach this "
                                 "computer's tools through.")
    assert daemon["needed_by"] == ("Chat apps get no answer from the connector's tools until "
                                   "it runs again.")
    assert modules.words_schema_problem("DAEMONS['server']", "server", daemon, 6) is None
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in daemon.items() if k not in ("title", "purpose", "needed_by")}
    assert units.digest(daemon) == units.digest(bare)
