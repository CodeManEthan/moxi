"""Grok's saved `[defaults] permission_mode` over ACP: whether a person started the launch
(`seat_names.is_persons_launch`), the mode, the line and the row's record on a yes and on a
no, the replays of a marked row, the check of the files that set a mode, the previews, and
a named launch."""

from __future__ import annotations

import io
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

import moxi.terminal

from moxi_launcher import api, cli, compose, counting, job, pagehandlers, presets
from moxi_launcher import resume, seat_names, state, store, targets
from moxi_launcher.compose import acp
from moxi_launcher.presets import Request

from test_compose_acp import WRAPPER_FLAGS
from test_presets import only, write

HOST = "/bin/moxi-turns-acp-host"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
TAKEN = ("default", "auto", "bypassPermissions")
NO_FORM = ("acceptEdits", "dontAsk", "plan")
AUTO_NOTE = acp.ACP_MODE_NOTES["grok", "permission_mode", "auto"]
BYPASS_LINE = ("permission_mode bypassPermissions, from your saved defaults: Grok runs "
               "tools without asking you")
AUTO_LINE = "permission_mode auto, from your saved defaults"


def unwatched(value):
    return (f"permission_mode {value} from your saved defaults is not applied: Moxi can't "
            "tell that a person started this launch")


def no_form(value):
    return (f"permission_mode {value} from your saved defaults is not applied: Grok over "
            "ACP takes default, auto or bypassPermissions")


# -- the stand-ins -------------------------------------------------------------------------


@pytest.fixture
def grok(tmp_path, monkeypatch):
    """An ACP Grok launch with turns' host and command stood in, a profile whose file check
    reads `.claude/settings.json` in the launch's folder, and the core's person test
    stood in: `person.answer` is what it says, `person.asked` how often it was asked."""
    work = tmp_path / "work"
    work.mkdir()

    def off_posture(cwd, _env):
        path = Path(cwd) / ".claude" / "settings.json"
        if not path.exists():
            return None
        mode = json.loads(path.read_text(encoding="utf-8")).get("defaultMode")
        return f"{path} sets defaultMode {mode!r}" if mode else None

    monkeypatch.setattr(presets, "acp_host", lambda: HOST)
    monkeypatch.setattr(presets, "acp_command", lambda _harness, _env=None: ("grok",))
    monkeypatch.setattr(presets, "_avail", lambda available: available or only("turns"))
    monkeypatch.setattr(presets, "_call_guards", lambda _harness, _env: None)
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: SimpleNamespace(
        off_posture=off_posture, reach=lambda *_a: None))
    person = SimpleNamespace(answer=True, asked=0)

    def stand_in():
        person.asked += 1
        return person.answer

    monkeypatch.setattr(moxi.terminal, "person", stand_in)
    monkeypatch.delenv(counting.QUEUE_RUN_ENV, raising=False)

    def setting(mode):
        path = work / ".claude" / "settings.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"defaultMode": mode}), encoding="utf-8")
        return path

    return SimpleNamespace(cwd=str(work), person=person, setting=setting)


def text(saved=None, preset=None):
    head = f'[defaults]\npermission_mode = "{saved}"\n' if saved else ""
    seat = '[seat.q]\nharness = "grok"\ntarget = "acp"\n'
    return head + seat + (f'permission_mode = "{preset}"\n' if preset else "")


def resolve(grok, saved=None, preset=None, request=None, **asked):
    """A fresh launch of seat q resolved against a presets file of its own."""
    found = presets.read(write(text(saved, preset)))
    if request is None:
        asked.setdefault("seat", "q")
        asked.setdefault("cwd", grok.cwd)
        request = Request(**asked)
    return presets.resolve(request, presets=found, available=only("turns"))


def built(resolved, request_id="r1"):
    return compose.build(SimpleNamespace(request_id=request_id, actor="ann"), resolved,
                         modules=frozenset({"turns"}))


def mode_of(argv):
    argv = list(argv)
    return argv[argv.index("--mode") + 1] if "--mode" in argv else None


def lines(resolved, composed):
    return api._warnings(resolved, composed)  # noqa: SLF001


def stored(values, request_id="r1", *, resume_of=None, relaunch_of=None):
    """A launch row recording `values`: the first, `r1`, known by the session id `SID`,
    and each later one by a session id of its own."""
    session_id = SID if request_id == "r1" else str(uuid.uuid5(uuid.NAMESPACE_URL,
                                                                 request_id))
    conn = store.connect()
    try:
        row = store.insert(conn, request_id=request_id, by="ann", harness="grok",
                           target="acp", cwd=str(values["cwd"]), values=dict(values),
                           argv=[HOST, "--harness", "grok"], env={}, posture="",
                           session_id=session_id, resume_of=resume_of,
                           relaunch_of=relaunch_of).row
        store.learn_session(conn, request_id, session_id, "acp")
        return row
    finally:
        conn.close()


def replayed(row, request_id, **asked):
    request = api.ReplayRequest(row, request_id=request_id, session_id=SID, actor="ann",
                                **asked)
    resolved = api._replayed(request)  # noqa: SLF001
    return resolved, compose.build(request, resolved, modules=frozenset({"turns"}))


def outcome(grok, request):
    """The mode a launch of seat q with a saved `bypassPermissions` gives the host, and
    whether it says the saved mode is not applied for want of a person."""
    resolved = resolve(grok, "bypassPermissions", request=request)
    composed = built(resolved)
    return mode_of(composed.argv), unwatched("bypassPermissions") in lines(resolved, composed)


class Table:
    """A process view over a table of processes, as the core's walk tests make one."""

    windows = False

    def __init__(self, *procs):
        self.procs = {proc.pid: proc for proc in procs}

    def read(self, pid):
        return self.procs[pid]

    def parent(self, pid):
        return self.procs[pid].parent

    def session(self, pid):
        return None

    def slots_loose(self):
        return False


BIN = "/home/you/.local/share/uv/tools/moxi/bin"


def proc(pid, parent, started):
    """One process as a view reads it (the fields of the core's `Proc`): this run's
    `moxi launcher run` when `pid` is 100, a shell otherwise."""
    argv = (f"{BIN}/python", f"{BIN}/moxi", "launcher", "run") if pid == 100 else ("-bash",)
    return SimpleNamespace(pid=pid, parent=parent, started=started, argv=argv, env={},
                           unit=None, image=None, shielded=False, name="")


#: This run's own process with no visible parent, as a pid namespace's first process is:
#: the walk places it and finds nothing above it.
PLACED = Table(proc(100, 0, 1000.0))


def run(started_by=None):
    """This run as the walk starts from it, whatever started the test itself:
    `started_by` is the start mark's value in the environment it started with."""
    return moxi.terminal.Run(100, f"{BIN}/python", f"{BIN}/moxi", started_by)


#: The core's own person test, taken before any test stands in for it.
CORE_PERSON = moxi.terminal.person
needs_pty = pytest.mark.skipif(not hasattr(os, "openpty"),
                               reason="a terminal on both streams needs a pseudo-terminal")


@pytest.fixture
def real_person(grok, monkeypatch):
    """The core's own person test (`moxi.terminal.person`) over a view, a run and streams
    the test makes: `use(view)` asks it with a pseudo-terminal on both streams,
    `use(view, streams=False)` with streams that are no terminal."""
    person = CORE_PERSON
    opened = []

    def use(view, *, at=None, streams=True):
        if streams:
            ends = os.openpty()
            opened.extend(ends)
            stdin = stdout = SimpleNamespace(fileno=lambda: ends[1])
        else:
            stdin, stdout = io.StringIO(), io.StringIO()
        monkeypatch.setattr(moxi.terminal, "person", lambda: person(
            stdin=stdin, stdout=stdout, view=view, run=at or run()))

    yield use
    for fd in opened:
        os.close(fd)


# -- whether a person started it: the launches that are nobody's ----------------------------


def test_an_agents_launch_resume_or_relaunch_is_nobodys(grok):
    grok.person.answer = False
    typed = Request(seat="q", cwd=grok.cwd, from_cli=True)
    assert not seat_names.is_persons_launch(typed)
    assert outcome(grok, typed) == (None, True)
    row = SimpleNamespace(target="acp", harness="grok")
    for asked in ({"resume_of": "r1", "from_cli": True}, {"relaunch_of": "r1"}):
        assert not seat_names.is_persons_launch(api.ReplayRequest(row, **asked))
    # One asked by message comes through the API, which marks nothing.
    grok.person.asked = 0
    by_message = api.LaunchRequest(seat="q", cwd=grok.cwd)
    assert not seat_names.is_persons_launch(by_message) and grok.person.asked == 0


@pytest.mark.parametrize("mark", [{}, {"from_cli": True}, {"from_page": True}],
                         ids=["unmarked", "terminal", "page"])
def test_a_session_relaunching_or_recycling_itself_is_nobodys(grok, mark):
    """A relaunch run's launch is nobody's, a mark that reached it included."""
    resolved = resolve(grok, "bypassPermissions", from_cli=True)
    row = stored(built(resolved).values)
    handoff = Path(grok.cwd) / "handoff.md"
    handoff.write_text("carry on\n", encoding="utf-8")
    grok.person.asked = 0
    got, composed = replayed(row, "r2", relaunch_of="r1", handoff=str(handoff), run="run1",
                             **mark)
    assert mode_of(composed.argv) is None and unwatched("bypassPermissions") in got.warnings
    assert grok.person.asked == 0


@pytest.mark.parametrize("made", ["job", "child", "stamped"])
def test_a_job_a_child_or_a_queued_command_is_nobodys(grok, made, monkeypatch):
    asked = {"seat": "q", "cwd": grok.cwd, "from_cli": True}
    if made == "job":
        asked["queued"] = True
    elif made == "child":
        asked["child"] = api.ChildMark(of=SID, name="sub", lifetime="until-report")
    else:
        monkeypatch.setenv(counting.QUEUE_RUN_ENV, "job-1")
    request = api.LaunchRequest(**asked)
    assert not seat_names.is_persons_launch(request) and grok.person.asked == 0
    if made != "child":
        assert outcome(grok, request) == (None, True)


def test_a_service_a_timer_cron_or_a_script_with_no_terminal_is_nobodys(grok, real_person):
    real_person(PLACED, streams=False)
    assert outcome(grok, Request(seat="q", cwd=grok.cwd, from_cli=True)) == (None, True)


def test_a_launch_asked_from_another_machine_is_nobodys(grok):
    request = api.LaunchRequest(seat="q", cwd=grok.cwd, from_cli=True,
                                remote=api.Remote("far"))
    assert not seat_names.is_persons_launch(request) and grok.person.asked == 0
    request = api.LaunchRequest(seat="q", cwd=grok.cwd, from_page=True,
                                remote=api.Remote("far"))
    assert not seat_names.is_persons_launch(request)


@needs_pty
def test_a_run_on_a_pseudo_terminal_moxi_started_is_nobodys(grok, real_person):
    """A shell in a pseudo-terminal Moxi started (a slot's pane) carries Moxi's start mark
    in the environment it started with."""
    typed = Request(seat="q", cwd=grok.cwd, from_cli=True)
    real_person(PLACED, at=run(started_by="slots"))
    assert outcome(grok, typed) == (None, True)
    # The same run without the start mark is a person's.
    real_person(PLACED)
    assert outcome(grok, typed) == ("bypassPermissions", False)


@needs_pty
@pytest.mark.parametrize("how", ["ended", "loop"])
def test_a_process_walk_that_failed_is_nobodys(grok, real_person, how):
    if how == "ended":
        # The parent's pid now names a process that started after the run: it ended.
        view = Table(proc(100, 101, 1000.0), proc(101, 0, 2000.0))
    else:
        view = Table(proc(100, 100, 1000.0))
    real_person(view)
    assert outcome(grok, Request(seat="q", cwd=grok.cwd, from_cli=True)) == (None, True)


def test_a_person_test_that_raises_is_no(grok, monkeypatch):
    def broken():
        raise OSError("no process table")

    monkeypatch.setattr(moxi.terminal, "person", broken)
    assert not seat_names.is_persons_launch(Request(from_cli=True))


# -- whether a person started it: the launches that are a person's --------------------------


@pytest.mark.parametrize("preset", ["seat", "project", "none"])
def test_a_launch_typed_in_your_own_terminal_is_yours(grok, preset):
    asked = {"seat": "q"} if preset == "seat" else {}
    found = presets.read(write(
        text("bypassPermissions")
        + '[project.p]\nharness = "grok"\ntarget = "acp"\n'))
    if preset == "project":
        asked = {"project_preset": "p"}
    typed = {} if asked else {"harness": "grok", "target": "acp"}
    resolved = presets.resolve(Request(cwd=grok.cwd, typed=typed, from_cli=True, **asked),
                               presets=found, available=only("turns"))
    assert resolved.persons_launch and grok.person.asked == 1
    composed = built(resolved)
    assert mode_of(composed.argv) == "bypassPermissions"
    assert BYPASS_LINE in lines(resolved, composed)


def test_the_page_its_preview_and_a_recent_launch_again_are_yours(grok):
    # The page's launch and a recent one started again there come as the job's request.
    request = job.launch_request("r1", {"seat": "q"})
    assert request.from_page and seat_names.is_persons_launch(request)
    found = presets.read(write(text("bypassPermissions")))
    resolved = presets.resolve(dataclass_cwd(request, grok.cwd), presets=found,
                               available=only("turns"))
    assert mode_of(built(resolved).argv) == "bypassPermissions"
    assert grok.person.asked == 0


def dataclass_cwd(request, cwd):
    import dataclasses

    return dataclasses.replace(request, typed={**request.typed, "cwd": cwd})


@pytest.mark.parametrize("where", ["terminal", "page"])
@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
def test_your_own_resume_or_relaunch_is_yours(grok, where, kind):
    row = stored(built(resolve(grok, "auto", from_cli=True)).values)
    grok.person.asked = 0
    mark = {"from_cli": True} if where == "terminal" else {"from_page": True}
    got, composed = replayed(row, "r2", **{kind: "r1"}, **mark)
    assert mode_of(composed.argv) == "auto" and AUTO_LINE in got.warnings
    assert grok.person.asked == (1 if where == "terminal" else 0)


class Asked(Exception):
    """Raised by a stand-in once it has seen the request."""


def test_the_command_line_marks_its_run_preview_and_resume(grok, monkeypatch):
    seen = []

    def took(request, **_kw):
        seen.append(request)
        raise Asked

    monkeypatch.setattr(api, "preview", took)
    monkeypatch.setattr(api, "launch", took)
    for verb in ("preview", "run"):
        with pytest.raises(Asked):
            cli.main([verb, "--harness", "grok", "--target", "acp"])
    assert [(r.from_cli, r.from_page) for r in seen] == [(True, False), (True, False)]

    def resumed(session_id, **kw):
        seen.append(kw)
        return SimpleNamespace(exit_code=0, lines=(), data={})

    monkeypatch.setattr(resume, "resume", resumed)
    cli.main(["resume", SID])
    assert seen[-1]["from_cli"] is True and not seen[-1].get("from_page")


def test_resume_and_the_pages_resume_job_pass_their_marks_on(grok, monkeypatch):
    row = stored(built(resolve(grok, "auto", from_cli=True)).values)
    monkeypatch.setattr(resume, "liveness", lambda *_a: (False, None))
    seen = []

    def launch(request, **_kw):
        seen.append(request)
        return SimpleNamespace(exit_code=0, line="launched", outcome=None, state="started",
                               reason=None, request_id=request.request_id, session_id=SID,
                               target="acp", slot=None, duplicate=False)

    resume.resume(SID, turns=None, slots_api=None, launch=launch, from_cli=True)
    resume.resume(SID, turns=None, slots_api=None, launch=launch)
    assert [(r.from_cli, r.from_page) for r in seen] == [(True, False), (False, False)]
    assert seen[0].row.request_id == row.request_id
    # The page's resume job passes the page's mark the same way.
    monkeypatch.setattr(resume, "resume", lambda *_a, **kw: seen.append(kw))
    job.resume_request("r9", {"session": SID})
    assert seen[-1]["from_page"] is True


# -- the mode, the line and the row's record -------------------------------------------------


@pytest.mark.parametrize("saved", [*TAKEN, *NO_FORM])
@pytest.mark.parametrize("persons", [True, False])
def test_each_saved_value_on_a_yes_and_on_a_no(grok, saved, persons):
    grok.person.answer = persons
    resolved = resolve(grok, saved, from_cli=True)
    composed = built(resolved)
    said = lines(resolved, composed)
    recorded = composed.values
    applied = persons and saved in ("auto", "bypassPermissions")
    assert mode_of(composed.argv) == (saved if applied else None)
    assert recorded["permission_mode"] == saved
    assert recorded.get(presets.MODE_FROM_DEFAULTS) is (True if applied else None)
    assert recorded["off_posture"] is False
    assert ("permission_mode" in recorded["not_applied"]) is (saved != "default"
                                                              and not applied)
    assert ("--off-posture" in composed.argv) is (applied and saved == "bypassPermissions")
    expected = {"default": [], "auto": [AUTO_LINE, AUTO_NOTE] if persons
                else [unwatched("auto")],
                "bypassPermissions": [BYPASS_LINE] if persons
                else [unwatched("bypassPermissions")]}.get(saved, [no_form(saved)])
    ours = [line for line in said if "permission_mode" in line]
    assert ours == expected
    # Asked only where the answer is used: a saved mode where nothing asks.
    assert grok.person.asked == (1 if saved in ("auto", "bypassPermissions") else 0)


@pytest.mark.parametrize("how", ["typed", "preset"])
@pytest.mark.parametrize("saved", ["auto", "bypassPermissions"])
def test_a_mode_equal_to_the_saved_one_needs_no_off_posture_from_a_person(grok, how, saved):
    given = {"typed": {"permission_mode": saved}} if how == "typed" else {}
    resolved = resolve(grok, saved, preset=saved if how == "preset" else None,
                       from_cli=True, **given)
    composed = built(resolved)
    assert mode_of(composed.argv) == saved
    assert composed.values[presets.MODE_FROM_DEFAULTS] is True
    assert composed.values["off_posture"] is False
    grok.person.answer = False
    with pytest.raises(presets.OffPosture) as caught:
        resolve(grok, saved, preset=saved if how == "preset" else None, from_cli=True,
                **given)
    assert "is off the default over ACP, 'default'" in caught.value.problem


@pytest.mark.parametrize("how", ["typed", "preset"])
@pytest.mark.parametrize("other", ["default", "bypassPermissions"])
def test_a_mode_other_than_the_saved_one_needs_off_posture_naming_the_saved_one(grok, how,
                                                                               other):
    given = {"typed": {"permission_mode": other}} if how == "typed" else {}
    preset = other if how == "preset" else None
    with pytest.raises(presets.OffPosture) as caught:
        resolve(grok, "auto", preset=preset, from_cli=True, **given)
    assert caught.value.row == "permission_mode"
    assert "is off the default over ACP, 'auto'" in caught.value.problem
    assert caught.value.hint == "launch with --off-posture to allow it"
    resolved = resolve(grok, "auto", preset=preset, from_cli=True, off_posture=True, **given)
    composed = built(resolved)
    assert mode_of(composed.argv) == other
    assert presets.MODE_FROM_DEFAULTS not in composed.values
    assert composed.values["off_posture"] is True


def test_a_saved_value_with_no_acp_form_keeps_the_shipped_default(grok):
    """Where `[defaults]` holds one of the values with no ACP form, a person's launch is
    measured against the shipped default, as anyone's is."""
    resolve(grok, "plan", typed={"permission_mode": "default"}, from_cli=True)
    with pytest.raises(presets.OffPosture) as caught:
        resolve(grok, "plan", typed={"permission_mode": "auto"}, from_cli=True)
    assert "is off the default over ACP, 'default'" in caught.value.problem


def test_off_posture_and_a_saved_mode_nobody_chose(grok):
    grok.person.answer = False
    resolved = resolve(grok, "bypassPermissions", from_cli=True, off_posture=True)
    composed = built(resolved)
    assert mode_of(composed.argv) is None and composed.values["permission_mode"] == "default"
    assert lines(resolved, composed).count(unwatched("bypassPermissions")) == 1
    grok.person.answer = True
    resolved = resolve(grok, "bypassPermissions", from_cli=True, off_posture=True)
    composed = built(resolved)
    assert mode_of(composed.argv) == "bypassPermissions"
    assert lines(resolved, composed).count(BYPASS_LINE) == 1


# -- two replays in a row --------------------------------------------------------------------


@pytest.mark.parametrize("saved", ["auto", "bypassPermissions"])
def test_a_relaunch_nobody_made_then_a_persons_resume(grok, saved):
    first = stored(built(resolve(grok, saved, from_cli=True)).values)
    got, composed = replayed(first, "r2", relaunch_of="r1")
    assert mode_of(composed.argv) is None and got.warnings.count(unwatched(saved)) == 1
    assert composed.values["permission_mode"] == saved
    assert composed.values[presets.MODE_FROM_DEFAULTS] is True
    assert "permission_mode" in composed.values["not_applied"]
    second = stored(composed.values, "r2", relaunch_of="r1")
    got, composed = replayed(second, "r3", resume_of="r2", from_cli=True)
    assert mode_of(composed.argv) == saved
    assert ("--off-posture" in composed.argv) is (saved == "bypassPermissions")
    assert composed.values["off_posture"] is False
    assert (BYPASS_LINE if saved == "bypassPermissions" else AUTO_LINE) in got.warnings


def test_the_recorded_mode_is_used_when_the_defaults_changed_since(grok):
    first = stored(built(resolve(grok, "bypassPermissions", from_cli=True)).values)
    _, composed = replayed(first, "r2", relaunch_of="r1")
    second = stored(composed.values, "r2", relaunch_of="r1")
    write(text("auto"))
    assert presets.read().defaults["permission_mode"] == "auto"
    _, composed = replayed(second, "r3", resume_of="r2", from_cli=True)
    assert mode_of(composed.argv) == "bypassPermissions"


@pytest.mark.parametrize("fresh", ["chosen", "saved"])
def test_a_row_that_carried_off_posture_replays_its_mode_whoever_asks(grok, fresh):
    if fresh == "chosen":
        grok.person.answer = False
        resolved = resolve(grok, preset="bypassPermissions", from_cli=True, off_posture=True)
    else:
        resolved = resolve(grok, "bypassPermissions", from_cli=True, off_posture=True)
    first = stored(built(resolved).values)
    grok.person.answer, grok.person.asked = False, 0
    got, composed = replayed(first, "r2", relaunch_of="r1")
    assert mode_of(composed.argv) == "bypassPermissions" and "--off-posture" in composed.argv
    assert not any("saved defaults" in line for line in got.warnings)
    second = stored(composed.values, "r2", relaunch_of="r1")
    grok.person.answer = True
    _, composed = replayed(second, "r3", resume_of="r2", from_cli=True)
    assert mode_of(composed.argv) == "bypassPermissions"
    assert grok.person.asked == 0


# -- the files that set a mode ---------------------------------------------------------------


def test_a_saved_bypass_skips_the_file_check_and_tells_the_host(grok):
    grok.setting("acceptEdits")
    composed = built(resolve(grok, "bypassPermissions", from_cli=True))
    assert "--off-posture" in composed.argv
    assert composed.values["off_posture"] is False
    # Nobody's launch of it is checked as before.
    grok.person.answer = False
    with pytest.raises(presets.OffPostureFile):
        built(resolve(grok, "bypassPermissions", from_cli=True))


@pytest.mark.parametrize("saved", ["auto", "default"])
def test_a_saved_auto_or_default_is_still_refused_by_a_file(grok, saved):
    path = grok.setting("bypassPermissions")
    with pytest.raises(presets.OffPostureFile) as caught:
        built(resolve(grok, saved, from_cli=True))
    assert str(path) in caught.value.problem


# -- the previews ----------------------------------------------------------------------------


def preview_body(grok):
    return {"seat": "q", "values": {"cwd": grok.cwd}}


def test_the_page_preview_says_the_line(grok, monkeypatch):
    write(text("bypassPermissions"))
    monkeypatch.setattr(pagehandlers, "_available", lambda: only("turns"))
    monkeypatch.setattr(pagehandlers, "on_path", lambda _composition: None)
    said = pagehandlers.previewed(preview_body(grok))
    assert said["refused"] == [], said["refused"]
    assert mode_of(said["argv"]) == "bypassPermissions" and BYPASS_LINE in said["warnings"]
    assert grok.person.asked == 0


@pytest.mark.parametrize("persons", [True, False])
def test_a_typed_preview_answers_as_its_launch_will(grok, persons, capsys):
    write(text("bypassPermissions"))
    grok.person.answer = persons
    assert cli.main(["preview", "--seat", "q", "--cwd", grok.cwd]) == 0
    out = capsys.readouterr()
    line = BYPASS_LINE if persons else unwatched("bypassPermissions")
    assert f"warning: {line}" in out.err
    assert ("--mode bypassPermissions" in out.out) is persons


def test_an_agents_preview_through_the_api_is_nobodys(grok):
    write(text("auto"))
    composed = api.preview(api.LaunchRequest(seat="q", cwd=grok.cwd))
    assert mode_of(composed.argv) is None and unwatched("auto") in composed.warnings
    assert grok.person.asked == 0


def test_a_launch_says_the_line_once_with_its_warnings(grok):
    write(text("auto"))
    composed = api.preview(api.LaunchRequest(seat="q", cwd=grok.cwd, from_cli=True))
    assert composed.warnings.count(AUTO_LINE) == 1
    assert composed.warnings.index(AUTO_LINE) < composed.warnings.index(AUTO_NOTE)


@pytest.mark.parametrize("asked", ["terminal", "page"])
def test_a_launch_gives_the_line_with_its_warnings_and_records_the_mark(grok, asked,
                                                                       monkeypatch):
    """A terminal launch prints its warnings just before the start (`warn`), and the page's
    launch job keeps them on its result, the line among them."""
    write(text("bypassPermissions"))
    monkeypatch.setattr(targets.Acp, "prepare", lambda _self, composition, _env:
                        composition.argv[0])
    monkeypatch.setattr(targets.Acp, "start", lambda _self, launch: targets.Started(
        "started", 0, pid=4321, line=f"launch {launch.request_id} started"))
    said = []
    if asked == "terminal":
        request = api.LaunchRequest(seat="q", cwd=grok.cwd, from_cli=True, request_id="r1")
    else:
        request = dataclass_cwd(job.launch_request("r1", {"seat": "q"}), grok.cwd)
    result = api.launch(request, warn=said.append)
    assert result.state == "started"
    assert result.warnings.count(BYPASS_LINE) == 1 and BYPASS_LINE in said
    assert mode_of(result.argv) == "bypassPermissions"
    conn = store.connect()
    try:
        row = store.get(conn, "r1")
    finally:
        conn.close()
    assert row.values[presets.MODE_FROM_DEFAULTS] is True and row.values["off_posture"] is False
    assert state.mode_of(row).said == (
        "permission_mode: bypassPermissions; mode_from_defaults: true")


# -- a named launch, and what `show` prints ---------------------------------------------------


def test_a_named_launch_carries_the_same_flags(grok):
    resolved = resolve(grok, "bypassPermissions", from_cli=True)
    bare = built(resolved)
    values = {**bare.values, "identity": "ada", "cwd": grok.cwd}
    ctx = compose.context(values, request_id="r1", modules=frozenset({"turns"}),
                          persons=True)
    import dataclasses

    named = compose.compose(values, dataclasses.replace(
        ctx, modules=frozenset({"comms", "turns"}), comms_acp=WRAPPER_FLAGS,
        comms_has_policy=True))
    assert list(named.argv[1:3]) == ["comms", "acp"]
    host = list(bare.argv)
    cwd = named.argv.index("--cwd")
    assert list(named.argv[cwd:]) == host[3:]
    assert mode_of(named.argv) == "bypassPermissions" and "--off-posture" in named.argv


def test_show_prints_the_recorded_mode_and_its_mark(grok):
    row = stored(built(resolve(grok, "auto", from_cli=True)).values)
    shown = state.mode_of(row)
    assert shown.said == "permission_mode: auto; mode_from_defaults: true"
    grok.person.answer = False
    row = stored(built(resolve(grok, "auto", from_cli=True)).values, "r2")
    assert state.mode_of(row).said == ("permission_mode: auto; mode_from_defaults: false; "
                                       "not applied")
    said = state.show("r1", turns=None, slots_api=None, cache=None)
    assert said.lines[-1] == "permission_mode: auto; mode_from_defaults: true"
    assert said.data["mode"] == {"row": "permission_mode", "value": "auto",
                                 "mode_from_defaults": True, "applied": True}
