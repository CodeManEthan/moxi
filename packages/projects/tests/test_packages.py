"""`packages.left_out_by_project`, the packages a project's agents aren't told about: the setting
read and checked, its two writers, the API's read of it (interface 5), and the hold that
turns an agent's `moxi config set` of it into a request. A stand-in takes the launcher's
place for the request."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import moxi.modules
import moxi.paths
from moxi import config
from moxi_projects import api, settings

KEY = "packages.left_out_by_project"


def config_file():
    return moxi.paths.Layout("projects").config_dir() / "config.toml"


def write_config(text: str) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def config_text() -> str | None:
    path = config_file()
    return path.read_text(encoding="utf-8") if path.exists() else None


def held() -> dict[str, tuple[str, ...]]:
    return settings.read_packages_left_out()


# --- the setting ---------------------------------------------------------------------------

def test_the_list_is_empty_as_shipped_and_says_what_it_is():
    assert held() == {}
    key = settings.schema().keys[KEY]
    assert key.type == "table" and key.default == {} and key.read == "use"
    assert key.label == "Packages a project's agents aren't told about"
    assert key.line == "Project key to package names, such as machines."


def test_a_list_written_by_hand_is_read_back_as_written():
    write_config('[packages.left_out_by_project]\nrobotics = ["machines", "memory"]\n'
                 '"delta.web" = ["notes"]\n')
    assert held() == {"robotics": ("machines", "memory"), "delta.web": ("notes",)}


@pytest.mark.parametrize(("text", "said"), [
    ('[packages.left_out_by_project]\nrobotics = "machines"\n', "isn't a list of strings"),
    ('[packages.left_out_by_project]\nrobotics = [3]\n', "isn't a list of strings"),
    ('[packages.left_out_by_project]\nrobotics = ["Not A Package"]\n', "which no package is named"),
    ('[packages.left_out_by_project]\nrobotics = [""]\n', "which no package is named"),
    ('[packages.left_out_by_project]\nrobotics = ["machines"]\nRobotics = ["memory"]\n',
     "names one project twice"),
], ids=["a string", "a number", "no package's name", "empty", "one project twice"])
def test_the_module_check_refuses_a_list_no_reader_could_use(text, said):
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    assert caught.value.key == KEY and said in caught.value.problem


def test_keys_match_in_any_case_and_a_name_counts_once():
    write_config('[packages.left_out_by_project]\nRobotics = ["machines", "memory", "machines"]\n')
    for asked in ("robotics", "ROBOTICS", "Robotics"):
        assert api.packages_left_out(asked) == ("machines", "memory")
    assert api.packages_left_out("other") == ()


def test_the_api_offers_the_read_at_interface_5_and_an_older_ask_still_loads():
    moxi.modules.reset()
    found = moxi.modules.load("projects", interface=5)
    assert found.ok, found.reason
    assert found.api.packages_left_out is api.packages_left_out
    assert moxi.modules.load("projects", interface=4).ok
    assert not moxi.modules.load("projects", interface=6).ok


def test_the_api_read_names_the_file_and_the_fix_when_the_config_cant_be_read():
    write_config('[packages.left_out_by_project]\nrobotics = "machines"\n')
    with pytest.raises(api.ProjectsError) as caught:
        api.packages_left_out("robotics")
    assert str(config_file()) in caught.value.reason
    assert "can't be read" in caught.value.reason and caught.value.fix


# --- the two writers -----------------------------------------------------------------------

def test_a_write_keeps_one_project_and_leaves_the_others_and_the_rest_of_the_file():
    write_config('# mine\nagents_dir = ""\n\n[chat]\nread = ["alpha"]\n\n'
                 '[packages.left_out_by_project]\nalpha = ["notes"]\n')
    assert settings.write_left_out("robotics", ["machines", "memory", "machines"],
                                   by="test") is True
    assert held() == {"alpha": ("notes",), "robotics": ("machines", "memory")}
    text = config_text()
    assert "# mine" in text and 'read = ["alpha"]' in text
    assert settings.read().read == ("alpha",)


def test_a_write_replaces_the_entry_kept_under_another_case_of_the_key():
    write_config('[packages.left_out_by_project]\nROBOTICS = ["notes"]\n')
    assert settings.write_left_out("robotics", ["machines"], by="test") is True
    assert held() == {"robotics": ("machines",)}


def test_a_write_of_no_names_leaves_no_entry_and_the_same_names_write_nothing():
    assert settings.write_left_out("robotics", [], by="test") is False
    assert config_text() is None
    assert settings.write_left_out("robotics", ["machines"], by="test") is True
    before = config_text()
    assert settings.write_left_out("robotics", ["machines"], by="test") is False
    assert config_text() == before
    assert settings.write_left_out("robotics", [], by="test") is True
    assert held() == {}


def test_a_key_with_a_dot_is_kept_as_one_key():
    assert settings.write_left_out("delta.web", ["machines"], by="test") is True
    assert held() == {"delta.web": ("machines",)}
    assert api.packages_left_out("Delta.Web") == ("machines",)


def test_a_write_refuses_a_name_no_package_could_have_and_writes_nothing():
    with pytest.raises(config.ConfigError) as caught:
        settings.write_left_out("robotics", ["no such package"], by="test")
    assert "which no package is named" in caught.value.problem
    assert config_text() is None


def test_a_clear_takes_one_entry_and_says_whether_there_was_one():
    write_config('[packages.left_out_by_project]\nRobotics = ["machines"]\nalpha = ["notes"]\n')
    assert settings.clear_left_out("robotics", by="test") is True
    assert held() == {"alpha": ("notes",)}
    assert settings.clear_left_out("robotics", by="test") is False


def test_a_write_over_a_file_that_changed_meanwhile_reads_it_again(monkeypatch):
    write_config('[packages.left_out_by_project]\nalpha = ["notes"]\n')
    real, calls = config.set_many, []

    def changed_once(module, changes, *, by, base=None):
        calls.append(base)
        if len(calls) == 1:
            write_config('[packages.left_out_by_project]\nalpha = ["notes"]\nbeta = ["memory"]\n')
        return real(module, changes, by=by, base=base)

    monkeypatch.setattr(config, "set_many", changed_once)
    assert settings.write_left_out("robotics", ["machines"], by="test") is True
    assert len(calls) == 2 and calls[0] != calls[1]
    assert held() == {"alpha": ("notes",), "beta": ("memory",), "robotics": ("machines",)}


def test_a_write_gives_up_when_the_file_keeps_changing(monkeypatch):
    def always_changed(module, changes, *, by, base=None):
        raise config.ConfigChanged(str(config_file()), None, "has changed since it was read",
                                   "read it again")

    monkeypatch.setattr(config, "set_many", always_changed)
    with pytest.raises(config.ConfigChanged):
        settings.write_left_out("robotics", ["machines"], by="test")


def test_the_clear_command_sets_the_table_without_the_project():
    from moxi.terminal import pasted_line

    write_config('[packages.left_out_by_project]\nRobotics = ["machines"]\n"delta.web" = ["notes"]\n')
    assert settings.clear_command("robotics") == pasted_line(
        ["moxi", "config", "set", "projects", KEY, '{"delta.web" = ["notes"]}'])
    write_config('[packages.left_out_by_project]\nrobotics = "machines"\n')
    assert settings.clear_command("robotics").startswith("moxi config projects check")


def test_the_command_the_clear_names_is_one_the_core_takes(capsys, monkeypatch):
    from moxi import cli, terminal

    monkeypatch.setattr(terminal, "person", lambda *a, **k: True)
    write_config('[packages.left_out_by_project]\nRobotics = ["machines"]\n"delta.web" = ["notes"]\n')
    assert cli.main(["config", "set", "projects", KEY, '{"delta.web" = ["notes"]}']) == 0
    assert held() == {"delta.web": ("notes",)}


# --- only the operator changes it ----------------------------------------------------------

class Launcher:
    """The launcher's shared approval as the core calls it; `answer` stands in for the
    operator."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.asked: list[tuple] = []

    def words_limit(self):
        return 14000

    def typed_yes(self):
        return SimpleNamespace(found=False, window=False)

    def ask_approval(self, module, words, digest, command):
        self.asked.append((module, words, digest, list(command)))
        rid = f"R{len(self.rows) + 1}"
        self.rows[rid] = {"module": module, "digest": digest, "state": "asked"}
        return SimpleNamespace(id=rid, outcome="asked", replies=True,
                               lines=(f"request {rid}: sent to the operator's chat",))

    def answer(self, rid):
        self.rows[rid]["state"] = "allowed"

    def use_approval(self, module, rid, digest):
        row = self.rows.get(rid)
        if row is None or row["module"] != module:
            return SimpleNamespace(outcome="refused", stopped="unknown")
        if row["state"] != "allowed":
            return SimpleNamespace(outcome="refused", stopped=row["state"])
        if row["digest"] != digest:
            return SimpleNamespace(outcome="refused", stopped="other-digest")
        row["state"] = "used"
        return SimpleNamespace(outcome="used")

    def free_approval(self, module, rid):
        self.rows[rid]["state"] = "allowed"
        return SimpleNamespace(outcome="freed")


@pytest.fixture
def agent(monkeypatch):
    """An agent's run: the core's agent test names a harness and the person test fails,
    until `harness` is None. The core loads the stand-in in the launcher's place."""
    from moxi import modules, terminal

    found = SimpleNamespace(harness="claude", launcher=Launcher())
    load = modules.load

    def with_launcher(name, **kwargs):
        if name == "launcher":
            return SimpleNamespace(state="present", api=found.launcher, reason=None)
        return load(name, **kwargs)

    monkeypatch.setattr(terminal, "agent", lambda *a, **k: found.harness)
    monkeypatch.setattr(terminal, "person", lambda *a, **k: found.harness is None)
    monkeypatch.setattr(modules, "load", with_launcher)
    return found


def run(capsys, *argv: str) -> tuple[int, str]:
    from moxi import cli

    capsys.readouterr()
    code = cli.main(["config", *argv])
    return code, capsys.readouterr().err


LIST = '{robotics = ["machines"]}'


def test_an_agents_config_set_becomes_a_request_and_writes_nothing(agent, capsys):
    from moxi.terminal import pasted_line

    code, err = run(capsys, "set", "projects", KEY, LIST)
    assert code == 75, err
    assert config_text() is None
    (module, words, _, command), = agent.launcher.asked
    assert module == "moxi"
    assert words.startswith("Changing `packages.left_out_by_project`, which packages a project's "
                            "agents are told about.\nsetting: projects packages.left_out_by_project\n")
    assert "machines" in words and "robotics" in words
    assert command == ["moxi", "config", "set", "projects", KEY, LIST]
    assert "needs the operator's approval. Nothing has changed." in err
    after = err.partition("After a yes, run:")[2].strip().splitlines()
    assert after == [pasted_line([*command, "--request", "R1"])], err


def test_an_agents_unset_of_a_list_that_is_kept_becomes_a_request_too(agent, capsys):
    write_config('[packages.left_out_by_project]\nrobotics = ["machines"]\n')
    before = config_text()
    code, err = run(capsys, "unset", "projects", KEY)
    assert code == 75, err
    assert config_text() == before
    assert len(agent.launcher.asked) == 1


def test_after_the_operators_yes_the_request_makes_that_change_once(agent, capsys):
    assert run(capsys, "set", "projects", KEY, LIST)[0] == 75
    agent.launcher.answer("R1")
    code, err = run(capsys, "set", "projects", KEY, LIST, "--request", "R1")
    assert code == 0, err
    assert held() == {"robotics": ("machines",)}
    code, err = run(capsys, "set", "projects", KEY, '{robotics = ["memory"]}',
                    "--request", "R1")
    assert code == 3 and "its yes was used already" in err
    assert held() == {"robotics": ("machines",)}


def test_the_operator_at_their_own_terminal_changes_it_at_once(agent, capsys):
    agent.harness = None
    code, err = run(capsys, "set", "projects", KEY, LIST)
    assert code == 0, err
    assert held() == {"robotics": ("machines",)}
    assert agent.launcher.asked == []


def test_another_setting_of_projects_passes_for_an_agent(agent, capsys):
    write_config('[packages.left_out_by_project]\nrobotics = ["machines"]\n')
    code, err = run(capsys, "set", "projects", "chat.read", "--add", "alpha")
    assert code == 0, err
    assert settings.read().read == ("alpha",)
    assert held() == {"robotics": ("machines",)}
    assert agent.launcher.asked == []


def test_the_fence_names_a_change_of_the_list_and_nothing_else():
    schema = settings.schema()
    empty = config.check_text("projects", schema, "")
    kept = config.check_text("projects", schema,
                             '[packages.left_out_by_project]\nrobotics = ["machines"]\n')
    other = config.check_text("projects", schema, '[packages.left_out_by_project]\nrobotics = '
                              '["machines"]\n\n[chat]\nread = ["alpha"]\n')
    assert settings.left_out_changed(empty, kept).startswith("Changing `packages.left_out_by_project`")
    assert settings.left_out_changed(kept, empty) is not None
    assert settings.left_out_changed(kept, other) is None
    assert settings.left_out_changed(empty, empty) is None


def test_the_announcement_names_the_fence():
    moxi.modules.reset()
    assert (moxi.modules.load("projects").config_fence
            == "moxi_projects.settings:left_out_changed")


# --- which packages have a text at a start --------------------------------------------------

def test_turns_names_a_module_off_the_start_order_in_the_words_the_list_reads(monkeypatch):
    """The page's list reads turns' own words for a module that has a `start` row and is
    off `start.order`; this holds the two together where turns is installed."""
    if not moxi.modules.available("turns"):
        pytest.skip("turns is not installed here")
    from moxi_projects import pagehandlers

    found = moxi.modules.load("turns")
    assert found.ok, found.reason
    listeners = pytest.importorskip("moxi_turns.listeners")
    row = SimpleNamespace(module="made", events=("start",))
    registry = SimpleNamespace(
        listeners=(row,), broken=(), limit=0, start_order=lambda: (),
        start_rows=lambda entry: ())
    monkeypatch.setattr(listeners, "load", lambda env=None: registry)
    plan = found.api.start_plan(pagehandlers.PLAN_HARNESS)
    assert plan.skipped == (("made", pagehandlers.OFF_ORDER),)
    assert pagehandlers.start_packages() == ["made"]
