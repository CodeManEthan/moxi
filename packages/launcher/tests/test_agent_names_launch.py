"""Project preset agent name resolution, preview, bind refusal, replay and CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_page import post, write_presets

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi import exit as codes
from moxi_dev.testing import toml_string
from moxi_launcher import (api, catalog, cli, first, identity, job, pagehandlers, presets,
                           slots, store)


def _fake_comms(states: dict[str, str]):
    def identity_state(name: str, scope: str | None = None, *, timeout_s: float = 2.0):
        # A name outside the global scope is keyed `name@scope`.
        key = f"{name}@{scope}" if scope not in (None, "", "global") else name
        state = states.get(key, "free")
        holder = SimpleNamespace(adapter="claude", session_id="sess-9") if state == "held" else None
        return SimpleNamespace(
            qualified=name, state=state, holder=holder,
            module="notes" if state == "reserved" else None,
            reason="retired" if state == "retired" else None,
            registered=False,
        )

    return SimpleNamespace(
        identity_state=identity_state,
        HEADLESS=frozenset({"codex"}),
        CODEX_RESUME=True,
        BIND_WAIT=5.0,
        ENDS_ON_BIND_TIMEOUT=frozenset({"claude", "codex"}),
    )


def _fake_projects(projects_by_key: dict[str, SimpleNamespace]):
    return SimpleNamespace(
        list_projects=lambda: list(projects_by_key.values()),
        get=lambda key: projects_by_key[key],
        for_path=lambda p: None,
    )


@pytest.fixture
def work(tmp_path: Path) -> Path:
    path = tmp_path / "kestrel"
    path.mkdir()
    return path


@pytest.fixture
def with_comms(monkeypatch, work: Path):
    """Enable comms and projects with project `kestrel` (lead `kestrel-lead`)."""
    proj = SimpleNamespace(key="kestrel", kind="project", lead="kestrel-lead",
                           associated=(), agents=("kestrel-lead",), root=str(work))
    states: dict[str, str] = {}
    comms = _fake_comms(states)
    projects = _fake_projects({"kestrel": proj})
    monkeypatch.setattr(slots, "links", lambda name: name in ("comms", "projects"))
    monkeypatch.setattr(presets, "comms_api", lambda: comms)
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: projects)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    fake_turns.hide(monkeypatch)
    return states


# -- presets.resolve ------------------------------------------------------------------------

def test_resolve_fills_next_free_name_into_identity_as_filled(with_comms, work):
    with_comms["kestrel-lead"] = "held"
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')
    resolved = presets.resolve(presets.Request(project_preset="kestrel"))
    assert resolved.identity == "kestrel-helper"
    assert resolved.values["identity"] == "kestrel-helper"
    assert resolved.sources["identity"] == presets.FILLED
    assert "comms" in resolved.links


def test_a_sequence_filled_identity_lets_a_reporting_child_pass(
        with_comms, work, monkeypatch):
    monkeypatch.setattr(catalog, "CONDITIONS",
                        {**catalog.CONDITIONS, "slots-here": lambda harness: None})
    write_presets(
        '[child.reporter]\ntarget = ["slot"]\ntrigger = "prompt-submit"\n'
        'hold = "until-report"\ndelivery = "with-prompt"\n'
        'lifetime = "until-report"\n[child.reporter.report]\nto = "parent"\n\n'
        '[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
        '[project.kestrel.child.reporter]\n')
    resolved = presets.resolve(presets.Request(project_preset="kestrel"),
                               available=lambda name: True)
    assert resolved.identity == "kestrel-lead"
    assert [child.preset for child in resolved.children] == ["reporter"]


def test_resolve_fills_no_name_for_a_plain_harness(with_comms, work):
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  '[project.kgrok]\nproject = "kestrel"\nharness = "grok"\n')
    on_preset = presets.resolve(presets.Request(project_preset="kgrok"))
    typed = presets.resolve(presets.Request(project_preset="kestrel",
                                            typed={"harness": "grok"}))
    for resolved in (on_preset, typed):
        assert resolved.harness == "grok"
        assert resolved.identity is None
        assert resolved.sources.get("identity") != presets.FILLED
        assert not any("not filled" in w for w in resolved.warnings)


#: Every harness whose catalog has an `acp` mode.
ACP_HARNESSES = sorted(h for h in catalog.HARNESSES if "acp" in catalog.load(h).modes)
#: The host options comms' ACP wrapper hands on.
ACP_WRAPPER_FLAGS = frozenset({"--add-dir", "--agent-arg", "--effort", "--keep-stricter",
                               "--mode", "--model", "--needs-guards", "--off-posture",
                               "--resume"})


@pytest.fixture
def on_acp(with_comms, monkeypatch):
    """turns' ACP host and a comms with its ACP wrapper, beside `with_comms`."""
    comms = presets.comms_api()
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace(
        **vars(comms), ACP_WRAPPER_FLAGS=ACP_WRAPPER_FLAGS))
    monkeypatch.setattr(slots, "links", lambda name: name in ("comms", "projects", "turns"))
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    monkeypatch.setattr(presets, "acp_host", lambda: "/env/bin/moxi-turns-acp-host")
    monkeypatch.setattr(presets, "acp_command", lambda harness, env=None: (harness,))
    return with_comms


@pytest.mark.parametrize("harness", ACP_HARNESSES)
def test_a_project_preset_launch_on_acp_gets_the_next_free_name_for_every_acp_harness(
        on_acp, work, harness):
    on_acp["kestrel-lead"] = "held"
    write_presets(f'[project.kx]\nproject = "kestrel"\nharness = "{harness}"\n')
    resolved = presets.resolve(presets.Request(project_preset="kx", typed={"target": "acp"}))
    assert (resolved.target, resolved.identity) == ("acp", "kestrel-helper")
    assert resolved.sources["identity"] == presets.FILLED


@pytest.mark.parametrize("target", ["slot", "terminal"])
def test_a_grok_project_preset_launch_off_acp_gets_no_name(on_acp, work, target):
    write_presets('[project.kx]\nproject = "kestrel"\nharness = "grok"\n'
                  '[project.kslot]\nproject = "kestrel"\nharness = "grok"\n'
                  f'target = "{target}"\n')
    for resolved in (presets.resolve(presets.Request(project_preset="kx",
                                                     typed={"target": target})),
                     presets.resolve(presets.Request(project_preset="kslot"))):
        assert (resolved.target, resolved.identity) == (target, None)
        assert resolved.sources.get("identity") != presets.FILLED
        assert not any("not filled" in w for w in resolved.warnings)


def test_resolve_respects_typed_identity_preset_identity_and_leave_out(with_comms, work):
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  '[project.fixed]\nproject = "kestrel"\nharness = "claude"\n'
                  'identity = "kestrel-custom"\n')
    typed = presets.resolve(presets.Request(project_preset="kestrel",
                                            typed={"identity": "my-name"}))
    assert typed.identity == "my-name"
    assert typed.sources["identity"] == presets.TYPED

    fixed = presets.resolve(presets.Request(project_preset="fixed"))
    assert fixed.identity == "kestrel-custom"
    assert fixed.sources["identity"] == presets.PRESET

    left = presets.resolve(presets.Request(project_preset="kestrel",
                                           left_out=("identity",)))
    assert left.identity is None
    assert left.sources["identity"] == presets.LEFT_OUT


def test_resolve_gives_a_preset_naming_no_project_its_own_names_under_a_projects_root(
        with_comms, work, monkeypatch):
    kestrel = presets.projects_api().get("kestrel")
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: SimpleNamespace(
        list_projects=lambda: [kestrel], get=lambda key: kestrel,
        for_path=lambda path: kestrel))
    write_presets(f'[project.folderish]\ncwd = {toml_string(work)}\nharness = "claude"\n')
    resolved = presets.resolve(presets.Request(project_preset="folderish"))
    assert resolved.project_key == "kestrel"
    assert resolved.identity == "folderish-lead"
    assert resolved.sources["identity"] == presets.FILLED


def test_resolve_takes_the_presets_own_names_in_a_place_picked_elsewhere(
        with_comms, work, monkeypatch, tmp_path):
    kestrel = presets.projects_api().get("kestrel")
    elsewhere = tmp_path / "atlas"
    elsewhere.mkdir()
    atlas = SimpleNamespace(key="atlas", kind="project", lead="atlas-lead", associated=(),
                            agents=("atlas-lead",), root=str(elsewhere))
    by_key = {"kestrel": kestrel, "atlas": atlas}
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: SimpleNamespace(
        list_projects=lambda: list(by_key.values()), get=by_key.__getitem__,
        for_path=lambda path: atlas if str(path).startswith(str(elsewhere)) else None))
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  '[project.folderish]\nharness = "claude"\n')
    for preset, name in (("kestrel", "kestrel-lead"), ("folderish", "folderish-lead")):
        resolved = presets.resolve(presets.Request(
            project_preset=preset, typed={"cwd": str(elsewhere), "project": ""}))
        assert resolved.project_key == "atlas"
        assert resolved.identity == name


def test_resolve_without_comms_fills_no_name(monkeypatch, work):
    monkeypatch.setattr(slots, "links", lambda name: False)
    write_presets(f'[project.kestrel]\ncwd = {toml_string(work)}\nharness = "claude"\n')
    resolved = presets.resolve(presets.Request(project_preset="kestrel"))
    assert resolved.identity is None
    assert resolved.values["identity"] == ""


def test_resolve_warns_and_leaves_identity_empty_when_mode_of_refuses_name(with_comms, work):
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  'target = "headless"\nbrief = "run checks"\n')
    resolved = presets.resolve(presets.Request(project_preset="kestrel"))
    assert resolved.identity is None
    assert resolved.values["identity"] == ""
    assert any("kestrel-lead" in w and "headless" in w for w in resolved.warnings)


def test_resolve_warns_on_codex_without_host_instead_of_refusing(with_comms, work, monkeypatch):
    monkeypatch.setattr(presets, "codex_host", lambda: None)
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "codex"\n')
    resolved = presets.resolve(presets.Request(project_preset="kestrel"))
    assert resolved.identity is None
    assert any("kestrel-lead" in w and "Codex" in w for w in resolved.warnings)


# -- presets check warning ------------------------------------------------------------------

def test_presets_check_warns_when_project_preset_sets_identity(with_comms, work):
    write_presets('[project.fixed]\nproject = "kestrel"\nidentity = "kestrel-lead"\n'
                  '[project.auto]\nproject = "kestrel"\n'
                  '[seat.planner]\nidentity = "planner"\n')
    problems = presets.check(available=lambda name: name in ("comms", "projects"))
    found = [p for p in problems if p.code == "turns-off-sequence"]
    assert len(found) == 1
    assert found[0].where == "project.fixed"
    assert found[0].key == "identity"
    assert found[0].level == presets.WARNING
    assert "sequence" in found[0].problem


# -- preview, ticket signing, copied command ------------------------------------------------

def test_preview_returns_resolved_identity_signs_it_and_copies_with_flag(
        with_comms, work, monkeypatch, tmp_path):
    with_comms["kestrel-lead"] = "held"
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "api", lambda: None)
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')

    # Terminal launch: copied command carries --identity kestrel-helper.
    status, term = post("/api/preview", {
        "project_preset": "kestrel",
        "values": {"target": "terminal"},
        "leave_out": ["identity"],
    })
    assert status == 200
    assert term["refused"] == []
    assert term["identity"] == "kestrel-helper"
    assert term["identity_filled"] is True
    assert term["ticket"] is None
    assert "--identity kestrel-helper" in term["command"]

    # Non-terminal launch: ticket signs the filled identity; tampering is refused bad-ticket.
    monkeypatch.setattr(slots, "links",
                        lambda name: name in ("comms", "projects", "slots"))
    monkeypatch.setattr(pagehandlers.targets, "get", lambda name: SimpleNamespace(
        check=lambda resolved: [],
        prepare=lambda comp, env: "claude",
    ))
    body = {"project_preset": "kestrel", "values": {"target": "slot"},
            "leave_out": ["identity"]}
    status, said = post("/api/preview", body)
    assert status == 200
    assert said["refused"] == []
    assert said["identity"] == "kestrel-helper"
    assert said["identity_filled"] is True
    assert said["ticket"] is not None

    # Launching with the unsigned body (no identity) or another identity is refused bad-ticket.
    _, bad_missing = post("/api/launch", {**body, "ticket": said["ticket"]})
    assert bad_missing["refused"]["code"] == "bad-ticket"
    _, bad_other = post("/api/launch", {
        "project_preset": "kestrel",
        "values": {"target": "slot", "identity": "kestrel-worker-1"},
        "leave_out": [],
        "filled": ["identity"],
        "ticket": said["ticket"],
    })
    assert bad_other["refused"]["code"] == "bad-ticket"

    # Launching with the preview's filled identity passes ticket verification.
    spawned: list[str] = []
    monkeypatch.setattr(pagehandlers, "_spawn", lambda argv, **kw: spawned.append(argv[-1]))
    signed_body = {
        "project_preset": "kestrel",
        "values": {"target": "slot", "identity": "kestrel-helper"},
        "leave_out": [],
        "filled": ["identity"],
        "ticket": said["ticket"],
    }
    status, launched = post("/api/launch", signed_body)
    assert status == 202, launched
    assert spawned == [said["request_id"]]


# -- the page server's launch body against the real ticket, in a scope ------------------------

WEB = Path(__file__).resolve().parents[1] / "web"
REPO = Path(__file__).resolve().parents[3]

#: Reads `{"body": ..., "preview": ...}` on stdin and prints the body the page sends to
#: `/api/launch` for that preview, through the page's own `parsePreview` and
#: `launchBodyForPreview`.
PAGE_LAUNCH_BODY = """
import { pathToFileURL } from "node:url";
const { parsePreview, launchBodyForPreview } = await import(pathToFileURL(process.argv[1]).href);
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const { body, preview } = JSON.parse(raw);
process.stdout.write(JSON.stringify(launchBodyForPreview(body, parsePreview(preview))));
"""


def page_launch_body(body: dict, preview: dict) -> dict:
    node = shutil.which("node")
    assert node is not None
    done = subprocess.run(
        [node, "--input-type=module", "-e", PAGE_LAUNCH_BODY, "--",
         str(WEB / "src" / "panel.ts")],
        input=json.dumps({"body": body, "preview": preview}), capture_output=True,
        text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None or not (REPO / "node_modules").is_dir(),
                    reason="needs node and the root npm ci")
def test_page_launch_body_for_a_name_filled_in_a_scope_passes_the_ticket(
        with_comms, work, monkeypatch, tmp_path):
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "api", lambda: None)
    monkeypatch.setattr(slots, "links",
                        lambda name: name in ("comms", "projects", "slots"))
    monkeypatch.setattr(pagehandlers.targets, "get", lambda name: SimpleNamespace(
        check=lambda resolved: [],
        prepare=lambda comp, env: "claude",
    ))
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  'scope = "kestrel"\n')
    body = {"project_preset": "kestrel", "values": {"target": "slot"},
            "leave_out": ["identity"]}
    status, said = post("/api/preview", body)
    assert status == 200 and said["refused"] == [], said
    assert said["identity_filled"] is True and said["ticket"] is not None

    spawned: list[str] = []
    monkeypatch.setattr(pagehandlers, "_spawn", lambda argv, **kw: spawned.append(argv[-1]))
    sent = page_launch_body(body, said)
    status, launched = post("/api/launch", {**sent, "ticket": said["ticket"]})
    assert status == 202, launched
    assert spawned == [said["request_id"]]
    assert sent["values"]["identity"] == "kestrel-lead"
    assert (said["identity"], said["scope"]) == ("kestrel-lead", "kestrel")


# -- bind refusal when name taken since preview ---------------------------------------------

@pytest.mark.parametrize("state", ["held", "reserved", "retired"])
def test_bind_refuses_taken_filled_identity_with_preview_again_hint_and_takes_no_other(
        with_comms, work, state):
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')
    # Name became taken between preview and job bind.
    with_comms["kestrel-helper"] = state
    request = api.LaunchRequest(
        project_preset="kestrel",
        typed={"identity": "kestrel-helper"},
        filled=("identity",),
    )
    with pytest.raises(identity.IdentityTaken) as exc_info:
        api.launch(request)
    assert exc_info.value.name == "kestrel-helper"
    assert exc_info.value.hint == api.PREVIEW_AGAIN_HINT


def test_explicit_typed_identity_keeps_normal_hint(with_comms, work):
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')
    with_comms["kestrel-helper"] = "held"
    request = api.LaunchRequest(
        project_preset="kestrel",
        typed={"identity": "kestrel-helper"},
    )
    with pytest.raises(identity.IdentityTaken) as exc_info:
        api.launch(request)
    assert exc_info.value.hint != api.PREVIEW_AGAIN_HINT


# -- replay keeps its row's bound name ------------------------------------------------------

def test_replay_keeps_bound_name_and_never_runs_sequence(with_comms, work):
    with_comms["kestrel-lead"] = "held"
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')
    conn = store.connect()
    try:
        store.insert(
            conn, request_id="orig-1", by="you", harness="claude", target="terminal",
            cwd=str(work),
            values={"cwd": str(work), "harness": "claude", "target": "terminal",
                    "identity": "kestrel-lead", "project": "kestrel"},
            argv=("claude",), env={}, posture="", session_id="sess-1",
            preset_kind="project", preset_name="kestrel", project_key="kestrel",
            identity="kestrel-lead", scope=None,
        )
        row = store.get(conn, "orig-1")
    finally:
        conn.close()
    assert row is not None
    relaunch_req = api.ReplayRequest(row=row, relaunch_of="orig-1")
    resume_req = api.ReplayRequest(row=row, resume_of="orig-1")
    for req in (relaunch_req, resume_req):
        comp = api.preview(req)
        assert comp.values["identity"] == "kestrel-lead"


# -- CLI preview and presets show -----------------------------------------------------------

def test_cli_preview_shows_resolved_identity(with_comms, work, capsys):
    with_comms["kestrel-lead"] = "held"
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')
    code = cli.main(["preview", "--project-preset", "kestrel"])
    out = capsys.readouterr().out
    assert code == codes.OK
    assert "identity: kestrel-helper" in out

    code = cli.main(["preview", "--project-preset", "kestrel", "--json"])
    out = capsys.readouterr().out
    assert code == codes.OK
    data = json.loads(out)
    assert data["identity"] == "kestrel-helper"
    assert data["scope"] is None


def test_cli_preview_checks_and_shows_the_name_in_the_presets_scope(with_comms, work, capsys):
    with_comms["kestrel-lead"] = "held"
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  'scope = "kestrel"\n')
    code = cli.main(["preview", "--project-preset", "kestrel"])
    assert code == codes.OK
    assert "identity: kestrel-lead@kestrel" in capsys.readouterr().out

    code = cli.main(["preview", "--project-preset", "kestrel", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == codes.OK
    assert (data["identity"], data["scope"]) == ("kestrel-lead", "kestrel")


def test_cli_presets_show_prints_project_preset_names(with_comms, work, capsys):
    with_comms["kestrel-lead"] = "held"
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n'
                  '[project.fixed]\nproject = "kestrel"\nidentity = "kestrel-fixed"\n')
    code = cli.main(["presets", "show", "kestrel"])
    out = capsys.readouterr().out
    assert code == codes.OK
    assert "names: kestrel-lead (running), kestrel-helper (next), kestrel-worker-1 (then)" in out

    code = cli.main(["presets", "show", "kestrel", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == codes.OK
    assert data[0]["names_checked"] is True
    assert [(n["name"], n["state"]) for n in data[0]["names"]] == [
        ("kestrel-lead", "running"),
        ("kestrel-helper", "next"),
        ("kestrel-worker-1", "then"),
    ]

    code = cli.main(["presets", "show", "fixed"])
    out = capsys.readouterr().out
    assert code == codes.OK
    assert "names:" not in out


def test_cli_previews_of_one_grok_preset_name_it_on_acp_and_not_in_a_slot(on_acp, work,
                                                                            capsys):
    on_acp["kestrel-lead"] = "held"
    write_presets('[project.kgrok]\nproject = "kestrel"\nharness = "grok"\n')
    code = cli.main(["preview", "--project-preset", "kgrok", "--target", "acp", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == codes.OK
    assert (data["target"], data["identity"]) == ("acp", "kestrel-helper")
    code = cli.main(["preview", "--project-preset", "kgrok", "--target", "slot", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == codes.OK
    assert (data["target"], data["identity"]) == ("slot", None)


def test_cli_presets_show_says_a_grok_preset_s_names_hold_on_acp_only(on_acp, work, capsys):
    on_acp["kestrel-lead"] = "held"
    write_presets('[project.kgrok]\nproject = "kestrel"\nharness = "grok"\n'
                  '[project.kacp]\nproject = "kestrel"\nharness = "grok"\ntarget = "acp"\n'
                  '[project.kslot]\nproject = "kestrel"\nharness = "grok"\n'
                  'target = "slot"\n'
                  '[project.kcodex]\nproject = "kestrel"\nharness = "codex"\n')
    shown = {}
    for name in ("kgrok", "kacp", "kslot", "kcodex"):
        assert cli.main(["presets", "show", name]) == codes.OK
        shown[name] = [line for line in capsys.readouterr().out.splitlines()
                       if line.startswith("names:")]
    assert shown["kgrok"] == ["names: kestrel-lead (running), kestrel-helper (next), "
                              "kestrel-worker-1 (then) (on acp only)"]
    assert shown["kacp"] == [shown["kgrok"][0].removesuffix(" (on acp only)")]
    assert shown["kcodex"] == shown["kacp"]
    assert shown["kslot"] == []


@pytest.mark.skipif(sys.platform == "win32", reason="uses posix fake harness")
def test_job_run_request_records_bind_refusal_with_preview_again_hint(
        with_comms, work, monkeypatch, tmp_path):
    Harness.on_path(tmp_path, monkeypatch)
    write_presets('[project.kestrel]\nproject = "kestrel"\nharness = "claude"\n')
    with_comms["kestrel-helper"] = "held"
    rid = "req-taken-1"
    job.write_request(rid, {
        "act": "launch",
        "request_id": rid,
        "seat": None,
        "project_preset": "kestrel",
        "typed": {"target": "slot", "identity": "kestrel-helper"},
        "extra": [],
        "left_out": [],
        "filled": ["identity"],
        "off_posture": False,
    })
    outcome = job.run_request(rid)
    assert outcome == "refused"
    conn = store.connect(create=False)
    try:
        ev = store.last_event(conn, rid, store.LAUNCH_REFUSED)
    finally:
        conn.close()
    assert ev is not None
    assert ev.detail["code"] == "identity-taken"
    assert "kestrel-helper" in ev.detail["problem"]
    assert ev.detail["hint"] == api.PREVIEW_AGAIN_HINT
