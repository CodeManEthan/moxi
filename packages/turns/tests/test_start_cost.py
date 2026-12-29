"""The start count: what each package would give a launch at its start, and one count of
it, taken without starting anything."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import types
from importlib import metadata
from pathlib import Path

import pytest

import moxi_turns as turns
import start_targets
from moxi_dev.testing import console_script
from moxi_turns import listeners, startcost, startline
from moxi_turns.results import KeptText

#: A word only the stand-ins' texts hold, which no answer, record or repr may show.
MARK = "QUINCEWORD"


class Listed:
    """A listener registration of the group, as `listeners.load` reads one."""

    def __init__(self, name, rows):
        self.name = name
        self._rows = rows

    def load(self):
        return types.SimpleNamespace(LISTENERS=self._rows)


class Preview:
    """An entry of the preview group: its function, or the error its load raises."""

    def __init__(self, name, function=None, *, error=None):
        self.name = name
        self._function = function
        self._error = error

    def load(self):
        if self._error is not None:
            raise self._error
        return self._function


@pytest.fixture(autouse=True)
def clear_targets():
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()


@pytest.fixture
def launch(monkeypatch, turns_env):
    """The listener and preview groups the start and the count read, set by the test, and
    turns' config home. `asked` names each preview called, in order."""
    from moxi import modules

    held = {"listeners": [], "previews": [], "asked": []}

    def extensions(group, **_):
        if group == listeners.GROUP:
            return list(held["listeners"])
        if group == startcost.GROUP:
            return list(held["previews"])
        return []

    monkeypatch.setattr(modules, "extensions", extensions)
    monkeypatch.setattr(modules, "present",
                        lambda name: name in {e.name for e in held["listeners"]})
    return held


def _mirror(name, asked):
    """A preview that gives what the module's `start` row answers, as `StartPart`s."""
    def preview(request):
        asked.append(name)
        answer = start_targets.ANSWERS.get(name)
        if answer is None:
            return None
        items = answer if isinstance(answer, list) else [answer]
        return [startcost.StartPart(kind="text", text=item.text, kept=True,
                                    if_off=f"{name}'s notes")
                if isinstance(item, KeptText)
                else startcost.StartPart(kind="text", text=item, if_off=f"{name}'s notes")
                for item in items]
    return preview


def _set_up(launch, turns_env, modules, *, order=None, limit=0, previews=None):
    """Each of `modules` with a `start` row and a preview that mirrors it, and the start
    list `order` (the modules by default) with `start.limit_chars` `limit`."""
    from conftest import write_config

    launch["listeners"] = [Listed(m, [("start", f"start_targets:answer_{m}")])
                           for m in modules]
    launch["previews"] = [Preview(m, _mirror(m, launch["asked"])) for m in modules
                          if previews is None or m in previews]
    write_config(turns_env, f"[start]\norder = {json.dumps(list(order or modules))}\n"
                            f"limit_chars = {limit}\n")


def _request(harness="claude", cwd=None, **kw):
    return startcost.PreviewRequest(harness, cwd or os.getcwd(), env=dict(os.environ), **kw)


def _start_text(harness, order, *, limit=0, off=(), cwd=None):
    """What a real start of `harness` gives for the groups the test set."""
    registry = listeners.load(order=order, limit=limit)
    env = dict(os.environ)
    if off:
        env[listeners.START_TEXT_OFF_ENV] = json.dumps(list(off))
    event = turns.SessionEvent(event="start", harness=harness, session_id="s-1", env=env,
                               source="startup", cwd=cwd)
    return listeners.ask(registry, event, 5.0)


def _joined(parts, off=()):
    return listeners.JOIN.join(startcost._shared(parts, off).texts())


def _lines(tag, count, width=34):
    return "\n".join(f"{tag} {i:04d} " + "x" * width for i in range(count))


def _rows(cost):
    return {(row.name, row.kind, row.route): row for row in cost.rows}


# -- the count shares the room as the start does ------------------------------------------

LONG = _lines("p", 400)
CASES = {
    "plain texts": ({"alpha": "a" * 100, "beta": "b" * 200, "gamma": "c" * 50}, (), 0),
    "kept texts": ({"alpha": KeptText("k" * 300), "beta": KeptText("m" * 100)}, (), 0),
    "kept and plain from one entry": ({"alpha": ["plain a", KeptText("kept a")],
                                       "beta": "b"}, (), 0),
    "one too long": ({"alpha": LONG, "beta": "short"}, (), 0),
    "several too long": ({"alpha": LONG, "beta": LONG, "gamma": _lines("g", 300)}, (), 0),
    "kept texts that pass the total": ({"alpha": KeptText(_lines("k", 200)),
                                        "beta": KeptText(_lines("m", 200)),
                                        "gamma": "plain"}, (), 0),
    "an entry with nothing": ({"alpha": None, "beta": LONG, "gamma": ""}, (), 0),
    "an entry off": ({"alpha": LONG, "beta": LONG, "gamma": _lines("g", 80)}, ("beta",), 0),
    "a limit below the ceiling": ({"alpha": LONG, "beta": "b" * 300}, (), 1500),
}


@pytest.mark.parametrize("harness", sorted(listeners.START_CEILINGS))
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_counts_pieces_joined_are_the_starts_text_and_counting_logs_nothing(
        launch, turns_env, caplog, harness, case):
    answers, off, limit = CASES[case]
    modules = ("alpha", "beta", "gamma")
    start_targets.ANSWERS.update(answers)
    _set_up(launch, turns_env, modules, limit=limit)
    started = _start_text(harness, modules, limit=limit, off=off)
    caplog.clear()
    caplog.set_level("DEBUG")
    parts = startcost.start_parts(_request(harness))
    cost = startcost.start_cost(parts, off=off)
    assert caplog.records == []
    assert _joined(parts, off) == (started or "")
    assert cost.used_chars == len(started or "") == cost.total_chars
    assert cost.room_chars == (limit or listeners.START_CEILINGS[harness])
    assert not cost.at_least and cost.reached


def test_a_package_with_no_preview_is_unknown_and_the_total_says_at_least(
        launch, turns_env):
    start_targets.ANSWERS.update({"alpha": "a" * 100, "beta": "b" * 50})
    _set_up(launch, turns_env, ("alpha", "beta"), previews=("alpha",))
    cost = startcost.start_cost(startcost.start_parts(_request()))
    rows = _rows(cost)
    assert rows["alpha", "text", "start-list"].chars == 100
    beta = rows["beta", "text", "start-list"]
    assert (beta.is_known, beta.chars, beta.tokens) == (False, None, None)
    assert beta.reason == startcost.NO_SIZE
    assert cost.at_least and cost.total_chars == 100


# -- one package's fault -------------------------------------------------------------------


def test_a_slow_raising_rubbish_broken_or_doubled_preview_spoils_no_other_row(
        launch, turns_env):
    release = threading.Event()

    def slow(request):
        release.wait(10)
        return []

    def raises(request):
        raise RuntimeError(MARK)

    good = startcost.StartPart(kind="text", text="g" * 40, route=startcost.LAUNCH,
                               note="good's launch text")
    start_targets.ANSWERS["alpha"] = "a" * 120
    _set_up(launch, turns_env, ("alpha",))
    launch["previews"] += [
        Preview("good", lambda request: [good]),
        Preview("slow", slow),
        Preview("raises", raises),
        Preview("rubbish", lambda request: "not a list"),
        Preview("shapeless", lambda request: [{"kind": "text", "text": MARK}]),
        Preview("badkind", lambda request: [startcost.StartPart(kind="prompt")]),
        Preview("broken", error=ImportError(MARK)),
        Preview("twice", lambda request: [good]),
        Preview("twice", lambda request: [good]),
    ]
    try:
        began = time.monotonic()
        parts = startcost.start_parts(_request(), wait_s=0.3)
        took = time.monotonic() - began
    finally:
        release.set()
    assert took < 0.3 + 1.5
    cost = startcost.start_cost(parts)
    rows = _rows(cost)
    assert rows["alpha", "text", "start-list"].chars == 120
    assert rows["good", "text", "launch"].chars == 40
    reasons = {row.name: row.reason for row in cost.rows if not row.is_known}
    assert reasons == {
        "badkind": "its preview answered a part of a kind turns does not know",
        "broken": "its entry does not load: ImportError",
        "raises": "its preview raised RuntimeError",
        "rubbish": "its preview answered a str, not a list of StartPart",
        "shapeless": "its preview answered a dict in its list, not a StartPart",
        "slow": "it did not answer within 300 ms",
        "twice": "2 distributions register previews named twice",
    }
    assert cost.at_least and cost.total_chars == 160
    assert MARK not in json.dumps(cost.as_dict())


# -- counting changes nothing ----------------------------------------------------------


def _snapshot(*roots):
    seen = {}
    for root in roots:
        root = Path(root)
        if not root.exists():
            seen[str(root)] = None
            continue
        for path in sorted(root.rglob("*")):
            st = path.lstat()
            seen[str(path)] = (path.is_dir(), st.st_size, st.st_mtime_ns)
    return seen


def test_counting_writes_no_file_runs_no_program_and_calls_no_listener(
        launch, turns_env, tmp_path, caplog):
    from conftest import write_config
    from moxi.paths import Layout

    marker = tmp_path / "ran"
    program = console_script(tmp_path, "prog", f"open({str(marker)!r}, 'w').write('ran')\n"
                                               "print('the program ran')")
    brief = tmp_path / "brief.md"
    brief.write_text("the brief")
    start_targets.ANSWERS.update({"alpha": "a" * 30, "beta": "b" * 30})
    _set_up(launch, turns_env, ("alpha", "beta"), previews=("alpha",))
    order = ["alpha", str(brief), f"run:{program}", "beta"]
    write_config(turns_env, f"[start]\norder = {json.dumps(order)}\n")
    layout = Layout("turns")
    roots = (layout.state_root(), layout.config_root(), layout.cache_root(),
             layout.state_dir(), layout.config_dir(), layout.cache_dir())
    before = _snapshot(*roots)
    caplog.set_level("DEBUG")
    parts = startcost.start_parts(_request(cwd=str(tmp_path)))
    cost = startcost.start_cost(parts, off=("beta",))
    startcost.start_cost(parts, reached=False)
    assert _snapshot(*roots) == before
    assert caplog.records == []
    assert not marker.exists()
    assert start_targets.CALLS == []
    rows = _rows(cost)
    assert rows[str(brief), "text", "start-list"].chars == len("the brief")
    assert rows[f"run:{program}", "text", "start-list"].reason == startcost.NO_SIZE


# -- off, reached, unlisted -------------------------------------------------------------


def test_an_entry_off_keeps_its_row_and_the_others_share_its_room_without_a_new_ask(
        launch, turns_env):
    start_targets.ANSWERS.update({"alpha": LONG, "beta": LONG, "gamma": _lines("g", 90)})
    _set_up(launch, turns_env, ("alpha", "beta", "gamma"))
    parts = startcost.start_parts(_request())
    every = startcost.start_cost(parts)
    without = startcost.start_cost(parts, off=("beta",))
    assert sorted(launch["asked"]) == ["alpha", "beta", "gamma"]   # asked once, together
    was, now = _rows(every), _rows(without)
    gamma = ("gamma", "text", "start-list")
    assert was[gamma].is_cut and not was[gamma].whole_by_off
    assert not now[gamma].is_cut and now[gamma].whole_by_off
    assert now[gamma].chars == now[gamma].uncut_chars
    beta = now["beta", "text", "start-list"]
    assert (beta.is_off, beta.chars, beta.tokens, beta.if_off) == (True, 0, 0, "beta's notes")
    assert beta.uncut_chars == len(LONG)
    alpha = ("alpha", "text", "start-list")
    assert now[alpha].chars > was[alpha].chars
    assert without.used_chars <= without.room_chars


def test_a_launch_no_start_text_reaches_counts_no_start_list_text(launch, turns_env):
    start_targets.ANSWERS.update({"alpha": "a" * 200, "beta": "b" * 200})
    _set_up(launch, turns_env, ("alpha", "beta"), previews=("alpha",))
    launch["previews"].append(Preview("tools", lambda request: [
        startcost.StartPart(kind="tools", text="Read", later_text="Read: reads a file"),
        startcost.StartPart(kind="text", text="put in", route="launch")]))
    cost = startcost.start_cost(startcost.start_parts(_request("codex")), reached=False)
    rows = _rows(cost)
    assert cost.reached is False and cost.used_chars == 0
    assert rows["alpha", "text", "start-list"].chars == 0
    assert rows["beta", "text", "start-list"].chars == 0    # its size isn't known
    assert rows["tools", "text", "launch"].chars == len("put in")
    assert not cost.at_least
    assert rows["tools", "tools", "start-list"].chars == len("Read")
    assert cost.total_chars == len("Read") + len("put in")
    assert cost.as_dict()["reached"] is False


def test_a_preview_off_the_start_list_has_no_start_list_row_and_its_launch_text_counts(
        launch, turns_env):
    _set_up(launch, turns_env, ("alpha",))
    start_targets.ANSWERS["alpha"] = "a" * 10
    launch["previews"].append(Preview("omega", lambda request: [
        startcost.StartPart(kind="text", text="o" * 500),
        startcost.StartPart(kind="text", text="l" * 70, route=startcost.LAUNCH,
                            note="its own prompt", if_off="omega's prompt")]))
    cost = startcost.start_cost(startcost.start_parts(_request()))
    rows = _rows(cost)
    assert "omega" in cost.unlisted
    assert ("omega", "text", "start-list") not in rows
    assert rows["omega", "text", "launch"].chars == 70
    assert cost.total_chars == 10 + 70 and cost.used_chars == 10
    # Off takes the launch text too.
    off = _rows(startcost.start_cost(startcost.start_parts(_request()), off=("omega",)))
    assert off["omega", "text", "launch"].chars == 0 and off["omega", "text", "launch"].is_off


def test_rows_go_in_the_lists_order_then_by_name_and_join_one_kind_and_route(
        launch, turns_env):
    start_targets.ANSWERS.update({"beta": "b", "alpha": "a"})
    _set_up(launch, turns_env, ("beta", "alpha"), order=("beta", "alpha"))
    launch["previews"] += [
        Preview("zulu", lambda request: [startcost.StartPart(kind="skill", text="s1"),
                                         startcost.StartPart(kind="skill", text="s22")]),
        Preview("kilo", lambda request: [startcost.StartPart(kind="skill", text="k")]),
        Preview("empty", lambda request: [])]
    cost = startcost.start_cost(startcost.start_parts(_request("codex")))
    assert [(row.name, row.kind) for row in cost.rows] == [
        ("beta", "text"), ("alpha", "text"), ("kilo", "skill"), ("zulu", "skill")]
    assert cost.rows[-1].chars == 5


# -- tools ------------------------------------------------------------------------------

NAMES = "Read, Edit, Bash"
DEFINITIONS = "Read: reads a file. Edit: edits a file. Bash: runs a command." * 10


def _tool_cost(launch, turns_env, harness, env=None):
    _set_up(launch, turns_env, ())
    launch["previews"].append(Preview("mcp", lambda request: [
        startcost.StartPart(kind="tools", text=NAMES, later_text=DEFINITIONS,
                            note="its MCP tools")]))
    request = startcost.PreviewRequest(harness, os.getcwd(),
                                       env={**os.environ, **(env or {})})
    return startcost.start_cost(startcost.start_parts(request))


@pytest.mark.parametrize(("harness", "env", "chars", "later"), [
    ("codex", {}, len(NAMES), len(DEFINITIONS)),
    ("opencode", {}, len(DEFINITIONS), 0),
    ("pi", {}, len(DEFINITIONS), 0),
    ("claude", {"ENABLE_TOOL_SEARCH": "true"}, len(NAMES), len(DEFINITIONS)),
    ("claude", {"ENABLE_TOOL_SEARCH": "false"}, len(DEFINITIONS), 0),
])
def test_what_of_a_tool_counts_depends_on_the_agents_tool(
        launch, turns_env, harness, env, chars, later):
    cost = _tool_cost(launch, turns_env, harness, env)
    (row,) = cost.rows
    assert (row.kind, row.is_known, row.chars, row.later_chars) == ("tools", True, chars,
                                                                     later)
    assert cost.total_chars == chars and cost.later_chars == later
    assert cost.later_tokens == startcost.rounded_tokens(later, harness)


@pytest.mark.parametrize(("harness", "env"), [
    ("claude", {"ENABLE_TOOL_SEARCH": "auto"}), ("muse", {})])
def test_tools_are_unknown_where_turns_cannot_tell_how_they_load(
        launch, turns_env, harness, env):
    cost = _tool_cost(launch, turns_env, harness, env)
    (row,) = cost.rows
    assert (row.is_known, row.chars) == (False, None)
    assert cost.at_least and cost.total_chars == 0


@pytest.fixture
def claude_files(monkeypatch, tmp_path):
    """A managed settings file, the person's and a project's, all in the test's tmp."""
    from moxi.paths import claude_home
    from moxi_turns.acp import grok

    managed_dir = tmp_path / "managed"
    managed_dir.mkdir()
    if sys.platform == "win32":
        monkeypatch.setenv("ProgramFiles", str(managed_dir))
        managed = managed_dir.joinpath(*startcost.WINDOWS_MANAGED)
    else:
        managed = managed_dir / "managed-settings.json"
        monkeypatch.setitem(grok.MANAGED, sys.platform, str(managed))
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    home = claude_home(dict(os.environ))
    files = {"managed": managed, "user": home / "settings.json",
             "project": project / ".claude" / "settings.json",
             "local": project / ".claude" / "settings.local.json"}

    def write(which, env_part=None, *, raw=None):
        path = files[which]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(raw if raw is not None else json.dumps({"env": env_part}))

    def ask(env=None, model=None):
        return startcost.claude_tool_search({**os.environ, **(env or {})}, str(project),
                                            {"model": model} if model else {})
    return types.SimpleNamespace(write=write, ask=ask, files=files)


@pytest.mark.parametrize(("env", "model", "want"), [
    ({}, None, "on"),
    ({"ENABLE_TOOL_SEARCH": "true"}, None, "on"),
    ({"ENABLE_TOOL_SEARCH": "false"}, None, "off"),
    ({"ENABLE_TOOL_SEARCH": "auto"}, None, "unknown"),
    ({"CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1"}, None, "off"),
    ({"CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "0"}, None, "on"),
    ({"ANTHROPIC_BASE_URL": "https://example.invalid"}, None, "unknown"),
    ({"CLAUDE_CODE_USE_BEDROCK": "1"}, None, "unknown"),
    ({"CLAUDE_CODE_USE_VERTEX": "1"}, None, "unknown"),
    ({"CLAUDE_CODE_USE_FOUNDRY": "1"}, None, "unknown"),
    ({}, "claude-3-5-sonnet-20241022", "off"),
    ({}, "claude-3-opus", "off"),
    ({}, "claude-2.1", "off"),
    ({}, "claude-instant-1.2", "off"),
    ({}, "claude-haiku-4-5", "unknown"),
    ({}, "haiku", "unknown"),
    ({}, "gpt-5", "unknown"),
    ({}, "claude-sonnet-4-5", "on"),
    ({}, "opus", "on"),
    ({}, "sonnet[1m]", "on"),
])
def test_claude_codes_tool_search_from_the_launchs_env_and_model(
        claude_files, env, model, want):
    assert claude_files.ask(env, model) == want


@pytest.mark.parametrize("which", ["managed", "user", "project", "local"])
def test_claude_codes_tool_search_from_each_settings_file(claude_files, which):
    claude_files.write(which, {"ENABLE_TOOL_SEARCH": "false"})
    assert claude_files.ask() == "off"
    # The environment saying another value is a conflict.
    assert claude_files.ask({"ENABLE_TOOL_SEARCH": "true"}) == "unknown"
    # The same value twice is none.
    assert claude_files.ask({"ENABLE_TOOL_SEARCH": "false"}) == "off"
    claude_files.write(which, {"CLAUDE_CODE_USE_BEDROCK": "1"})
    assert claude_files.ask() == "unknown"
    claude_files.write(which, raw="{not json")
    assert claude_files.ask() == "unknown"


def test_two_settings_files_that_disagree_or_one_that_cannot_be_read_are_unknown(
        claude_files):
    claude_files.write("user", {"ENABLE_TOOL_SEARCH": "true"})
    claude_files.write("local", {"ENABLE_TOOL_SEARCH": "false"})
    assert claude_files.ask() == "unknown"
    claude_files.write("local", {"ENABLE_TOOL_SEARCH": "true"})
    assert claude_files.ask() == "on"
    claude_files.files["project"].mkdir()
    assert claude_files.ask() == "unknown"


# -- rounding, turns' own preview, no text ----------------------------------------------


@pytest.mark.parametrize("harness", ["codex", "opencode", "pi", "unknown"])
@pytest.mark.parametrize(("chars", "tokens"), [
    (0, 0), (1, 5), (19, 5), (30, 10), (39, 10), (41, 10), (398, 100), (400, 100),
    (419, 100), (420, 110), (421, 110), (4000, 1000), (4019, 1000), (4021, 1010)])
def test_tokens_are_a_quarter_of_the_characters_rounded_to_5_then_10(harness, chars, tokens):
    assert startcost.rounded_tokens(chars, harness) == tokens
    assert turns.rounded_tokens is startcost.rounded_tokens


@pytest.mark.parametrize(("chars", "tokens"), [
    (0, 0), (1, 5), (22, 5), (23, 10), (292, 95), (293, 100), (299, 100),
    (300, 100), (314, 100), (315, 110), (3000, 1000), (3014, 1000), (3015, 1010)])
def test_claude_tokens_are_a_third_of_the_characters_rounded_to_5_then_10(chars, tokens):
    assert turns.rounded_tokens(chars, "claude") == tokens


def test_the_same_parts_use_the_launch_tools_rate_for_every_count():
    answers = {
        "alpha": startcost._Answer((turns.StartPart(
            kind="text", text="a" * 600, most_chars=900),)),
        "mcp": startcost._Answer((turns.StartPart(
            kind="tools", text="b" * 120, later_text="c" * 1200, route=startcost.LAUNCH),)),
    }
    figures = []
    for harness in ("claude", "codex"):
        parts = turns.StartParts(
            harness=harness, cwd=os.getcwd(), room_chars=300,
            listed=(startcost._Listed("alpha", "listener"),), unlisted=(),
            answers=answers, files={}, sizes={}, tool_search=startcost.TOOL_SEARCH_ON,
            own_files=turns.OwnFiles(is_known=True))
        cost = turns.start_cost(parts)
        text, tools = cost.rows
        assert text.is_cut
        assert (cost.total_chars, cost.used_chars, cost.room_chars, cost.later_chars) == (
            420, 300, 300, 1200)
        assert (text.chars, text.uncut_chars, text.most_chars, tools.chars, tools.later_chars) == (
            300, 600, 900, 120, 1200)
        figures.append((cost.total_tokens, cost.later_tokens, text.tokens, text.most_tokens,
                        tools.tokens, tools.later_tokens))
    assert figures == [(140, 400, 100, 300, 40, 400), (110, 300, 75, 230, 30, 300)]


def test_the_total_is_rounded_from_the_exact_total_not_summed_from_rows(
        launch, turns_env):
    _set_up(launch, turns_env, ())
    launch["previews"] += [Preview(name, lambda request: [startcost.StartPart(
        kind="text", text="t" * 6, route=startcost.LAUNCH)]) for name in ("a", "b", "c")]
    cost = startcost.start_cost(startcost.start_parts(_request()))
    assert [row.tokens for row in cost.rows] == [5, 5, 5]
    assert (cost.total_chars, cost.total_tokens) == (18, 5)


def test_turns_preview_is_its_start_line_and_counts_only_on_the_list(launch, turns_env):
    (found,) = [ep for ep in metadata.entry_points(group=startcost.GROUP)
                if ep.name == "turns"]
    assert found.value == "moxi_turns.startline:preview"
    launch["listeners"] = [Listed("turns", [("start", "moxi_turns.startline:answer",
                                             {"listed_only": True})])]
    launch["previews"] = [Preview("turns", startline.preview)]
    from conftest import write_config

    write_config(turns_env, '[start]\norder = ["turns"]\n')
    registry = listeners.load(order=("turns",), limit=0)
    event = turns.SessionEvent(event="start", harness="claude",
                               session_id="5f0c64f3-2a41-4b83-9a8a-0d6f3c9e2b17",
                               env=dict(os.environ), source="startup")
    started = listeners.ask(registry, event, 5.0)
    cost = startcost.start_cost(startcost.start_parts(_request()))
    (row,) = cost.rows
    assert (row.name, row.chars) == ("turns", len(started))
    write_config(turns_env, '[start]\norder = ["alpha"]\n')
    cost = startcost.start_cost(startcost.start_parts(_request()))
    assert cost.rows == () and cost.unlisted == ("turns",)


def test_preview_request_repr_omits_launch_settings():
    settings = {"instructions": MARK}
    request = startcost.PreviewRequest("claude", "/work", settings=settings)
    assert request.settings == settings
    assert repr(request) == repr(startcost.PreviewRequest("claude", "/work"))


def test_no_text_is_in_the_answer_or_any_repr(launch, turns_env):
    start_targets.ANSWERS.update({"alpha": [f"plain {MARK}", KeptText(f"kept {MARK}")],
                                  "beta": f"{MARK} " * 3000})
    _set_up(launch, turns_env, ("alpha", "beta"))
    launch["previews"].append(Preview("gamma", lambda request: [
        startcost.StartPart(kind="text", text=MARK, route=startcost.LAUNCH),
        startcost.StartPart(kind="skill", text=MARK),
        startcost.StartPart(kind="tools", text=MARK, later_text=MARK * 3)]))
    request = startcost.PreviewRequest("codex", os.getcwd(), name="worker",
                                       env={**os.environ, "SECRET": MARK})
    parts = startcost.start_parts(request)
    cost = startcost.start_cost(parts, off=("alpha",))
    assert cost.rows and all(row.is_known for row in cost.rows)
    shown = [json.dumps(cost.as_dict()), repr(cost), repr(parts), repr(request),
             *map(repr, cost.rows), repr(startcost._shared(parts, ())),
             *(repr(p) for answer in parts.answers.values() for p in answer.parts)]
    assert all(MARK not in text for text in shown)
    assert json.loads(json.dumps(cost.as_dict())) == cost.as_dict()


def test_the_public_names_are_the_start_counts():
    assert turns.start_parts is startcost.start_parts
    assert turns.start_cost is startcost.start_cost
    for name in ("PreviewRequest", "StartPart", "StartParts", "StartCost", "StartCostRow"):
        assert getattr(turns, name) is getattr(startcost, name)
    with pytest.raises(TypeError):
        startcost.start_parts({"harness": "claude"})


# -- the person's own instruction files -----------------------------------------------------


def _own_project(tmp_path, text="the person's own " * 20):
    project = tmp_path / "proj"
    (project / ".git").mkdir(parents=True)
    (project / "CLAUDE.md").write_text(text)
    (project / "AGENTS.md").write_text(text)
    return project


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_own_files_stand_outside_the_rows_total_and_room(launch, turns_env, tmp_path,
                                                         harness):
    start_targets.ANSWERS.update({"alpha": "a" * 100})
    _set_up(launch, turns_env, ("alpha",), previews=())
    empty = tmp_path / "empty"
    empty.mkdir()
    project = _own_project(tmp_path)
    without = startcost.start_cost(startcost.start_parts(_request(harness, cwd=str(empty))))
    parts = startcost.start_parts(_request(harness, cwd=str(project)))
    with_files = startcost.start_cost(parts)
    own = with_files.own_files
    assert own.is_known and own.total_chars > 0
    assert str(project / ("CLAUDE.md" if harness == "claude" else "AGENTS.md")) in [
        one.path for one in own.files]
    for name in ("rows", "total_chars", "total_tokens", "at_least", "room_chars",
                 "used_chars", "later_chars", "unlisted", "reached"):
        assert getattr(with_files, name) == getattr(without, name), name
    for again in (startcost.start_cost(parts, off=("alpha",)),
                  startcost.start_cost(parts, reached=False)):
        assert again.own_files == own
    shown = with_files.as_dict()["own_files"]
    assert shown == own.as_dict() and json.loads(json.dumps(shown)) == shown
    assert shown["files"][-1].keys() == {"path", "scope", "chars", "tokens", "reason",
                                         "needs_approval"}


def test_a_second_count_reads_no_file_again(launch, turns_env, tmp_path, monkeypatch):
    import builtins

    _set_up(launch, turns_env, ())
    parts = startcost.start_parts(_request("claude", cwd=str(_own_project(tmp_path))))
    first = startcost.start_cost(parts)

    def refuse(*args, **kwargs):
        raise AssertionError("a file was read")

    for module, name in ((builtins, "open"), (os, "open"), (os, "stat"), (os, "scandir"),
                         (os, "readlink")):
        monkeypatch.setattr(module, name, refuse)
    second = startcost.start_cost(parts)
    monkeypatch.undo()
    assert second.own_files == first.own_files and second.own_files.files


@pytest.mark.parametrize("harness", ["pi", "copilot", "grok"])
def test_any_other_tools_own_files_are_not_known(launch, turns_env, tmp_path, harness):
    _set_up(launch, turns_env, ())
    cost = startcost.start_cost(startcost.start_parts(_request(
        harness, cwd=str(_own_project(tmp_path)))))
    assert cost.own_files.as_dict() == {
        "is_known": False, "reason": f"not known for {harness}", "files": [],
        "total_chars": 0, "total_tokens": 0, "at_least": False, "gaps": []}


def test_a_search_still_late_at_the_wait_is_not_known(launch, turns_env, tmp_path,
                                                       monkeypatch):
    from moxi_turns import own_files

    release = threading.Event()

    def hangs(request, deadline, reads):
        release.wait(10)
        return own_files.OwnFiles(is_known=True)

    _set_up(launch, turns_env, ())
    monkeypatch.setattr(own_files, "_find", hangs)
    try:
        began = time.monotonic()
        parts = startcost.start_parts(_request("claude", cwd=str(tmp_path)), wait_s=0.3)
        took = time.monotonic() - began
    finally:
        release.set()
    assert took < 0.3 + 1.5
    own = startcost.start_cost(parts).own_files
    assert (own.is_known, own.reason, own.files) == (
        False, "the search did not end within 300 ms", ())


def test_the_settings_files_are_read_once_for_both_uses(launch, turns_env, tmp_path,
                                                        monkeypatch):
    _set_up(launch, turns_env, ())
    project = _own_project(tmp_path)
    (project / ".claude").mkdir()
    (project / ".claude" / "settings.json").write_text(json.dumps({"env": {}}))
    read = []
    real = startcost._settings_data

    def counted(path):
        read.append(str(path))
        return real(path)

    monkeypatch.setattr(startcost, "_settings_data", counted)
    parts = startcost.start_parts(_request("claude", cwd=str(project)))
    assert parts.tool_search == startcost.TOOL_SEARCH_ON
    assert parts.own_files.is_known
    assert read and len(read) == len(set(read))
