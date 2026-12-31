"""The OpenCode wrapper's plan and launch step: turns' OpenCode host grammar checked
whole, the two forms, the instructions joined after layer one, the roster's model, and
the refusals. Nothing here starts a host; the real host runs in
`test_opencode_hosted.py`."""

from __future__ import annotations

import json
import sys

import moxi_turns
import pytest

from moxi import exit as moxi_exit
from moxi_comms.adapters import hosted_wrapper, opencode_roster
from moxi_comms.adapters import opencode_wrapper as ow
from moxi_comms.config import ConfigError
from moxi_dev.testing import toml_string

IDENTITY = "coder@proj-a"


def parse(*argv):
    return ow.build_parser().parse_args(list(argv))


def plan(*argv, cwd):
    return ow.plan(parse(*argv), cwd=str(cwd))


def roster_file(tmp_path, extra: str = "") -> str:
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    path = tmp_path / "roster.toml"
    path.write_text(f'[opencode.agents."{IDENTITY}"]\ncwd = {toml_string(work)}\n{extra}')
    return str(path)


# --------------------------------------------------------------------------- the grammar

def host_flags(tmp_path) -> dict:
    """Every flag from turns' OpenCode host parser, with arguments both parsers take."""
    options = tmp_path / "options.json"
    options.write_text('{"share": "disabled"}')
    samples = {
        "agent": ["--agent", "plan"],
        "auto_approve": ["--auto-approve"],
        "fork": ["--fork", "ses_2"],
        "instruction_file": ["--instruction-file", str(options)],
        "instructions_file": ["--instructions-file", str(options)],
        "model": ["--model", "prov/m"],
        "options_file": ["--options-file", str(options)],
        "resume": ["--resume", "ses_1"],
        "window": ["--no-window"],
    }
    host_module = sys.modules[moxi_turns.opencode_host_available.__module__]
    actions = [action for action in host_module._parser()._actions
               if action.option_strings and action.dest not in {"cwd", "help"}]
    assert set(samples) == {action.dest for action in actions}, \
        "a host flag needs a wrapper sample"
    return {action.option_strings[0]: samples[action.dest] for action in actions}


def test_every_flag_of_turns_host_grammar_passes_the_wrapper_and_turns_parser(tmp_path):
    flags = host_flags(tmp_path)
    for flag in flags:
        assert flag in ow.build_parser().format_help(), flag
    for flag, argv in flags.items():
        launch = plan("--name", "probe", *argv, cwd=tmp_path)
        if flag == "--instructions-file":
            assert launch.caller_instructions == '{"share": "disabled"}'
        elif flag == "--instruction-file":
            assert launch.instruction_files == [str(tmp_path / "options.json")]
        else:
            assert argv[0] in launch.flags
        line = launch.host_argv("host")
        assert line[:3] == ["host", "--cwd", str(tmp_path)]
        own = line.index("--instructions-file")
        assert line[own + 1] == str(launch.instructions)
        # turns' own parser reads the line the host gets, but the instructions file the
        # wrapper writes after the bind.
        ow.launch_args(line[1:own] + line[own + 2:])


def test_extra_instruction_files_follow_comms_instructions_in_order(tmp_path):
    seat = tmp_path / "seat.md"
    seat.write_text("the seat's own text")
    extra = [tmp_path / "one.md", tmp_path / "two.md"]
    launch = plan("--name", "probe", "--instructions-file", str(seat),
                  "--instruction-file", str(extra[0]),
                  "--instruction-file", str(extra[1]), cwd=tmp_path)

    line = launch.host_argv("host")
    own = line.index("--instructions-file")
    assert line[own:] == ["--instructions-file", str(launch.instructions),
                          "--instruction-file", str(extra[0]),
                          "--instruction-file", str(extra[1])]
    read = ow.launch_args(line[1:own] + line[own + 2:])
    assert read["instruction_files"] == [str(path) for path in extra]


def test_a_flag_the_host_refuses_refuses_the_launch(tmp_path):
    with pytest.raises(ow.Refused) as caught:
        plan("--name", "probe", "--options-file", str(tmp_path / "missing.json"),
             cwd=tmp_path)
    assert caught.value.code == moxi_exit.USAGE
    assert "the host refuses" in str(caught.value)


def test_the_callers_instructions_are_read_and_joined_after_layer_one(tmp_path):
    seat = tmp_path / "seat.md"
    seat.write_text("the seat's own text")
    launch = plan("--name", "probe", "--instructions-file", str(seat), cwd=tmp_path)
    assert "--instructions-file" not in launch.flags, "the host gets the wrapper's file"
    assert launch.caller_instructions == "the seat's own text"
    joined = ow.instructions_text("LAYER ONE\n", launch.caller_instructions)
    assert joined == "LAYER ONE\n\nthe seat's own text"
    assert ow.instructions_text("LAYER ONE", None) == "LAYER ONE"


def test_the_name_form_opens_the_window_unless_told_not_to(tmp_path):
    assert plan("--name", "probe", cwd=tmp_path).window is True
    launch = plan("--name", "probe", "--no-window", cwd=tmp_path)
    assert launch.window is False and "--no-window" in launch.flags


def test_a_resume_and_a_fork_pass_to_the_host(tmp_path):
    resumed = plan("--name", "probe", "--resume", "ses_1", cwd=tmp_path)
    assert resumed.resume == "ses_1" and resumed.flags[:2] == ["--resume", "ses_1"]
    forked = plan("--name", "probe", "--fork", "ses_2", cwd=tmp_path)
    assert forked.resume is None, "a fork is a new session"
    assert forked.flags[:2] == ["--fork", "ses_2"]


# --------------------------------------------------------------------------- the forms

@pytest.mark.parametrize("argv", [["--model", "p/m"], ["--agent", "a"],
                                  ["--instruction-file", "x"], ["--auto-approve"],
                                  ["--resume", "s"], ["--fork", "s"],
                                  ["--scope", "x"], ["--director", "d"]])
def test_a_roster_launch_takes_its_settings_from_its_row(tmp_path, argv):
    with pytest.raises(ow.Refused, match="a roster launch takes"):
        plan(IDENTITY, "--config", roster_file(tmp_path), *argv, cwd=tmp_path)


@pytest.mark.parametrize("argv", [["--config", "x.toml"], ["--notice-hold-s", "1"],
                                  ["--log-level", "DEBUG"]])
def test_the_roster_flags_go_with_a_roster_identity(tmp_path, argv):
    with pytest.raises(ow.Refused, match="go with a roster IDENTITY"):
        plan("--name", "probe", *argv, cwd=tmp_path)


def test_a_roster_launch_opens_its_window_and_chooses_from_its_row(tmp_path):
    launch = plan(IDENTITY, "--config", roster_file(tmp_path), cwd=tmp_path)
    assert launch.window is True and launch.flags == []
    assert launch.wanted == list(opencode_roster.DEFAULT_MODELS)
    assert launch.cwd == str(tmp_path / "work")
    assert plan(IDENTITY, "--config", roster_file(tmp_path), "--no-window",
                cwd=tmp_path).flags == ["--no-window"]


def test_a_row_that_names_binary_is_refused_naming_path(tmp_path):
    with pytest.raises(ow.Refused) as caught:
        plan(IDENTITY, "--config", roster_file(tmp_path, 'binary = "/x/opencode"\n'),
             cwd=tmp_path)
    assert opencode_roster.BINARY_REFUSED in str(caught.value)


#: What each row key becomes: a host flag, the identity's own, or a refusal.
ROW_KEYS = {"cwd": "flag", "model": "flag", "directors": "identity",
            "takes_policy_directors": "identity", "steered_by": "identity",
            "session_file": "identity",
            "binary": "refusal"}


def test_every_row_key_becomes_a_host_flag_or_the_identitys_or_is_refused(tmp_path):
    assert set(ROW_KEYS) == opencode_roster._ENTRY_KEYS
    assert opencode_roster.row_flags("p/m") == ["--model", "p/m"]
    assert opencode_roster.row_flags(None) == []
    with pytest.raises(ConfigError, match="binary is not a row key"):
        opencode_roster.from_table({"agents": {IDENTITY: {"cwd": str(tmp_path),
                                                          "binary": "opencode"}}})


def test_the_chosen_model_goes_as_a_flag_and_as_small_model(tmp_path, monkeypatch):
    launch = plan(IDENTITY, "--config", roster_file(tmp_path), "--no-window",
                  cwd=tmp_path)
    seen = {}

    def choose(wanted, binary, env, cwd):
        seen.update(wanted=wanted, cwd=cwd, config=json.loads(env["OPENCODE_CONFIG_CONTENT"]))
        return "opencode/glm-5.3-flash-free", ["a notice"]

    monkeypatch.setattr(ow, "_binary", lambda env: "/bin/opencode")
    monkeypatch.setattr(ow.opencode_models, "choose", choose)
    said = []
    ow.choose_model(launch, say=said.append)
    assert seen["cwd"] == launch.cwd and seen["config"] == {}
    assert said == ["a notice"] and launch.notices == ["a notice"]
    line = launch.host_argv("host")
    assert line[line.index("--model") + 1] == "opencode/glm-5.3-flash-free"
    assert line[line.index("--options-file") + 1] == str(launch.options_path)
    assert launch.options == {}, "the final host line, not hand composition, supplies these"

    reads, batch_words = [], []
    real_launch_args, real_batch_refusal = ow.launch_args, ow.batch_refusal

    def read(argv):
        reads.append(list(argv))
        return real_launch_args(argv)

    def batch(program, words):
        words = list(words)
        batch_words.extend(word for _, word in words)
        return real_batch_refusal(program, words)

    def shared(item, binary, argv, env, **kw):
        kw["after_bind"]()
        return 0

    monkeypatch.setattr(ow, "launch_args", read)
    monkeypatch.setattr(ow, "batch_refusal", batch)
    monkeypatch.setattr(hosted_wrapper, "launch", shared)
    assert ow.start(launch, "host", roster={"agents": []}) == 0
    assert json.loads(launch.options_path.read_text()) == {
        "small_model": "opencode/glm-5.3-flash-free"}
    assert launch.options == {"model": "opencode/glm-5.3-flash-free",
                              "small_model": "opencode/glm-5.3-flash-free"}
    line = launch.host_argv("host")
    i = line.index("--instructions-file")
    assert reads == [line[1:i] + line[i + 2:], line[1:]], \
        "turns reads the prepared and exact final line"
    assert batch_words == line[1:], "the batch-file check sees every final argument"
    ow._remove(launch)


def test_a_model_listing_that_fails_ends_the_launch(tmp_path, monkeypatch):
    launch = plan(IDENTITY, "--config", roster_file(tmp_path), cwd=tmp_path)

    def choose(*_):
        raise ow.opencode_models.ModelsUnread("the model listing exited 3")

    monkeypatch.setattr(ow, "_binary", lambda env: "/bin/opencode")
    monkeypatch.setattr(ow.opencode_models, "choose", choose)
    with pytest.raises(ow.Refused, match="exited 3") as caught:
        ow.choose_model(launch)
    assert caught.value.code == moxi_exit.ERROR


def test_on_opencode_2_a_roster_launch_asking_for_a_free_model_is_refused_in_words(
        tmp_path, monkeypatch):
    import moxi_turns

    launch = plan(IDENTITY, "--config", roster_file(tmp_path), cwd=tmp_path)
    asked = []
    monkeypatch.setattr(ow, "_binary", lambda env: "/bin/opencode")
    monkeypatch.setattr(moxi_turns.opencode, "version_text",
                        lambda binary: asked.append(binary) or "opencode v2.7.0")
    monkeypatch.setattr(ow.opencode_models, "choose", lambda *a: pytest.fail(
        "on 2.x no model listing runs: a plain `models` starts the background service"))
    with pytest.raises(ow.Refused) as caught:
        ow.choose_model(launch)
    assert caught.value.code == moxi_exit.ERROR
    said = str(caught.value)
    assert said.startswith(f"{launch.agent.qualified} was not launched: OpenCode 2.7.0 "
                           "gives a model's price only on its running server")
    assert "never takes a model whose price it doesn't know" in said
    assert "moxi comms opencode --name NAME --model provider/model" in said
    assert said.endswith("npm install -g opencode-ai@1")
    assert asked == ["/bin/opencode"] and "--model" not in launch.host_argv("host")


@pytest.mark.parametrize("printed", ["1.19.6", None])
def test_on_opencode_1_or_an_unread_version_the_roster_still_chooses(
        tmp_path, monkeypatch, printed):
    import moxi_turns

    launch = plan(IDENTITY, "--config", roster_file(tmp_path), cwd=tmp_path)
    monkeypatch.setattr(ow, "_binary", lambda env: "/bin/opencode")
    monkeypatch.setattr(moxi_turns.opencode, "version_text", lambda binary: printed)
    monkeypatch.setattr(ow.opencode_models, "choose",
                        lambda *a: ("opencode/glm-5.3-flash-free", []))
    ow.choose_model(launch)
    line = launch.host_argv("host")
    assert line[line.index("--model") + 1] == "opencode/glm-5.3-flash-free"


# --------------------------------------------------------------------------- headless

def test_a_headless_launch_runs_no_window_with_its_brief(tmp_path):
    launch = plan("--name", "probe", "--headless", "--brief", "go", "--exit", "done",
                  cwd=tmp_path)
    assert launch.headless and launch.brief == "go" and launch.window is False
    assert "--no-window" in launch.flags
    for clash in (["--no-window"], ["--resume", "s"]):
        with pytest.raises(ow.Refused, match="--headless"):
            plan("--name", "probe", "--headless", "--brief", "go", *clash, cwd=tmp_path)


# --------------------------------------------------------------------------- the start

def test_where_the_host_cant_start_the_launch_is_refused_before_the_bind(
        tmp_path, monkeypatch, capsys):
    import moxi_turns

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(moxi_turns, "opencode_host_available", lambda: False)
    monkeypatch.setattr(ow, "tools_endpoint", lambda: (None, "off"))
    monkeypatch.setattr(ow, "start", lambda *a, **k: pytest.fail("the host started"))
    assert ow.main(["--name", "probe", "--no-window"]) == moxi_exit.ERROR
    assert "no opencode binary" in capsys.readouterr().err


def test_the_launch_step_is_the_shared_one_with_the_instructions_after_the_bind(
        tmp_path, monkeypatch):
    seat = tmp_path / "seat.md"
    seat.write_text("SEAT")
    launch = plan("--name", "probe", "--no-window", "--instructions-file", str(seat),
                  cwd=tmp_path)
    seen = {}

    def shared(item, binary, argv, env, **kw):
        seen.update(item=item, binary=binary, argv=argv, env=env, kw=kw)
        assert not item.instructions.exists(), "written only after the bind"
        kw["after_bind"]()
        return 0

    monkeypatch.setattr(hosted_wrapper, "launch", shared)
    roster = {"agents": []}
    assert ow.start(launch, "/bin/moxi-turns-opencode-host", roster=roster) == 0
    assert seen["argv"] == launch.host_argv("/bin/moxi-turns-opencode-host")
    assert seen["env"]["MOXI_COMMS_CLAIM_SOCKET"] == str(launch.claim_socket)
    text = launch.instructions.read_text()
    assert text.endswith("\n\nSEAT") and len(text) > len("SEAT") + 2
    assert set(seen["kw"]) >= {"adapter_process", "after_bind", "on_refused",
                               "spawn_and_wait", "ready_wait"}
    ow._remove(launch)
