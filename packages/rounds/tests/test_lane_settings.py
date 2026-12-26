"""A lane's settings: a machine of the machines record by its name, `[lanes.<name>]` with
only its `shared_lock`, a project's `[projects.<key>.lanes.<name>]`; their refusals, the
refusal of a machine's details left in `[lanes.<name>]` with the commands that move them,
the reasons a lane can't be used, and the notes `config check` prints, which the doctor
does not print."""

from __future__ import annotations

import json
import sys

import pytest
from moxi import cli as core_cli
from moxi import config

from moxi_rounds import settings

#: A project with a check and the render judge off, so the config check's notes are the
#: lanes' alone.
PROJECT = ('[projects.proj-a]\ncheck = { command = "make check", '
           'scoped = "make part {base}", timeout_s = 60 }\n'
           'render = { enabled = false }\n')


def refusal(text: str) -> config.ConfigError:
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    return caught.value


def test_a_lane_is_read_from_the_recorded_machine(write_config, machines_record):
    machine = machines_record.add("far", host="far-host")
    write_config("")
    found = settings.lane(settings.load(), "far")
    assert found == {"machine": machine, "host": "far-host", "moxi": "moxi",
                     "connect_timeout_s": 10, "shared_lock": None}
    assert settings.lane_absent(settings.load(), "far") is None


def test_a_lane_takes_its_shared_lock_from_its_lanes_table(write_config, machines_record):
    machines_record.add("far", host="far-host", moxi="/opt/moxi/bin/moxi",
                        connect_timeout_s=20)
    write_config('[lanes.far]\nshared_lock = "/var/lock/far.lock"\n')
    found = settings.lane(settings.load(), "far")
    assert (found["moxi"], found["connect_timeout_s"], found["shared_lock"]) == (
        "/opt/moxi/bin/moxi", 20, "/var/lock/far.lock")


def test_ssh_words_are_the_records_a_backslash_kept_whole(write_config, machines_record):
    machines_record.add("far", host="far-host",
                        ssh=["C:\\Windows\\System32\\OpenSSH\\ssh.exe", "-F",
                             "my config"])
    write_config("")
    found = settings.lane(settings.load(), "far")
    assert found["machine"].ssh == ("C:\\Windows\\System32\\OpenSSH\\ssh.exe", "-F",
                                    "my config")


def test_a_lane_the_record_lacks_reads_none_with_its_reason(write_config, machines_record):
    machines_record.add("near", host="near-host")
    write_config("")
    assert settings.lane(settings.load(), "far") is None
    assert settings.lane_absent(settings.load(), "far") == (
        "the machines record has no machine far", "moxi machines add far")


def test_a_lane_on_a_machine_not_reached_reads_none(write_config, machines_record):
    machines_record.add("far", reach="none", os="windows")
    write_config("")
    assert settings.lane(settings.load(), "far") is None
    reason, fix = settings.lane_absent(settings.load(), "far")
    assert "reach none" in reason
    assert fix == "moxi machines set far --reach ssh --host <host>"


def test_a_lane_with_the_record_unreadable_reads_none(write_config, machines_record):
    machines_record.write_text('[machines.far]\nos = "plan9"\n')
    write_config("")
    assert settings.lane(settings.load(), "far") is None
    reason, fix = settings.lane_absent(settings.load(), "far")
    assert reason.startswith("the machines record can't be read: ")
    assert fix == "moxi config machines check"


def test_a_lane_with_machines_absent_reads_none(write_config, machines_absent):
    write_config("")
    assert settings.lane(settings.load(), "far") is None
    assert settings.lane_absent(settings.load(), "far") == (
        "machines isn't installed, so no lane is used", "moxi install machines")


def test_a_projects_lanes_read_in_the_order_it_names_them(write_config):
    write_config(PROJECT
                 + '[projects.proj-a.lanes.two]\ntimeout_s = 90\nmemory_mib = 4096\n'
                 '[projects.proj-a.lanes.one]\npreflight = ["git --version"]\n')
    found = settings.project_lanes(settings.load(), "proj-a")
    assert list(found) == ["two", "one"]
    assert found["two"] == {"timeout_s": 90, "memory_mib": 4096}
    assert found["one"] == {"preflight": ["git --version"]}
    assert settings.project_lanes(settings.load(), "proj-b") == {}


def test_a_machines_details_left_in_lanes_are_refused_with_the_move():
    error = refusal('[lanes.box-a]\nhost = "box-a"\nmoxi = "~/moxi/.venv/bin/moxi"\n'
                    'connect_timeout_s = 20\nshared_lock = "/srv/box-a.lock"\n')
    assert error.key == "lanes.box-a.host"
    assert error.problem == ("holds host, moxi and connect_timeout_s, a machine's details, "
                             "which the machines record keeps")
    # machines is installed here, so the move starts at its add.
    line = ("moxi machines add box-a --host box-a --moxi ~/moxi/.venv/bin/moxi "
            "--connect-timeout-s 20" if sys.platform == "win32" else
            "moxi machines add box-a --host box-a --moxi '~/moxi/.venv/bin/moxi' "
            "--connect-timeout-s 20")
    assert error.fix.splitlines() == [
        line, "then remove host, moxi and connect_timeout_s from [lanes.box-a]"]


TABLE = {"host": "tester@box b", "ssh": ["ssh", "-F", "my config"],
         "moxi": "C:\\Users\\tester\\moxi.exe", "connect_timeout_s": 2.5}


def test_the_move_is_written_in_posix_quoting_off_windows():
    assert settings.move_fix("box-b", TABLE, windows=False, installed=True).splitlines() == [
        "moxi machines add box-b --host 'tester@box b' --moxi "
        "'C:\\Users\\tester\\moxi.exe' --ssh ssh --ssh=-F --ssh 'my config' "
        "--connect-timeout-s 2.5",
        "then remove host, moxi, ssh and connect_timeout_s from [lanes.box-b]"]


def test_the_move_is_written_in_windows_quoting_on_windows():
    assert settings.move_fix("box-b", TABLE, windows=True, installed=True).splitlines() == [
        'moxi machines add box-b --host "tester@box b" --moxi '
        "C:\\Users\\tester\\moxi.exe --ssh ssh --ssh=-F --ssh \"my config\" "
        "--connect-timeout-s 2.5",
        "then remove host, moxi, ssh and connect_timeout_s from [lanes.box-b]"]


def test_the_move_installs_machines_first_when_it_is_absent(machines_absent):
    found = settings.move_fix("box-a", {"host": "box-a"}, windows=False)
    assert found.splitlines() == ["moxi install machines",
                                  "moxi machines add box-a --host box-a",
                                  "then remove host from [lanes.box-a]"]
    error = refusal('[lanes.box-a]\nssh = ["ssh"]\n')
    assert error.key == "lanes.box-a.ssh"
    assert error.fix.splitlines()[0] == "moxi install machines"


def test_a_key_a_lane_does_not_take_is_refused():
    error = refusal('[lanes.far]\nport = 22\n')
    assert error.key == "lanes.far.port"


def test_a_shared_lock_that_is_no_path_is_refused():
    error = refusal('[lanes.far]\nshared_lock = ""\n')
    assert error.key == "lanes.far.shared_lock"


def test_a_project_lane_with_no_lanes_table_is_accepted(machines_record, capsys):
    machines_record.add("near", host="near-host")
    settings.check_text(PROJECT + "[projects.proj-a.lanes.near]\ntimeout_s = 60\n")
    assert capsys.readouterr().err == ""


def test_config_check_notes_a_project_lane_whose_machine_is_absent(machines_record,
                                                                     capsys):
    machines_record.add("near", host="near-host")
    settings.check_text(PROJECT + "[projects.proj-a.lanes.far]\ntimeout_s = 60\n"
                        "[projects.proj-a.lanes.near]\ntimeout_s = 60\n")
    assert capsys.readouterr().err.splitlines() == [
        "note: lane far ([projects.proj-a.lanes.far]): the machines record has no machine "
        "far; fix: moxi machines add far"]


def test_config_check_notes_once_that_machines_is_not_installed(machines_absent, capsys):
    settings.check_text(PROJECT + "[projects.proj-a.lanes.far]\ntimeout_s = 60\n"
                        "[projects.proj-a.lanes.near]\ntimeout_s = 60\n")
    assert capsys.readouterr().err.splitlines() == [
        "note: projects name lanes (far, near), and machines isn't installed, so no lane "
        "is used; fix: moxi install machines"]


@pytest.mark.parametrize("value", ["0", "-5"])
def test_a_project_lane_timeout_not_above_zero_is_refused(value):
    error = refusal(PROJECT
                    + f"[projects.proj-a.lanes.far]\ntimeout_s = {value}\n")
    assert error.key == "projects.proj-a.lanes.far.timeout_s"


@pytest.mark.parametrize("value", ["63", "100.5", "true"])
def test_a_project_lane_memory_mib_below_64_or_not_whole_is_refused(value):
    error = refusal(PROJECT
                    + f"[projects.proj-a.lanes.far]\nmemory_mib = {value}\n")
    assert error.key == "projects.proj-a.lanes.far.memory_mib"


@pytest.mark.parametrize("value", ['"node --version"', '["node --version", ""]', "[3]"])
def test_a_preflight_that_is_not_a_list_of_lines_is_refused(value):
    error = refusal(PROJECT
                    + f"[projects.proj-a.lanes.far]\npreflight = {value}\n")
    assert error.key == "projects.proj-a.lanes.far.preflight"


def test_a_project_lane_command_that_splits_into_nothing_is_refused():
    error = refusal(PROJECT
                    + '[projects.proj-a.lanes.far]\ncommand = "  "\n')
    assert error.key == "projects.proj-a.lanes.far.command"


def test_a_key_a_project_lane_does_not_take_is_refused():
    error = refusal(PROJECT
                    + '[projects.proj-a.lanes.far]\nhost = "x"\n')
    assert error.key == "projects.proj-a.lanes.far.host"


def test_config_check_shows_a_lanes_own_words_under_the_projects(machines_record, capsys):
    machines_record.add("far", host="far-host")
    settings.check_text(PROJECT
                        + '[projects.proj-a.lanes.far]\ncommand = "env W=4 make check"\n')
    err = capsys.readouterr().err.splitlines()
    assert "on lane far these replace the project's" in err[0]
    assert err[1].split() == ["project", "command", "make", "check"]
    assert err[2].split() == ["lane", "command", "env", "W=4", "make", "check"]
    assert len(err) == 3


def test_config_check_says_nothing_of_a_lane_that_gives_no_words(machines_record, capsys):
    machines_record.add("far", host="far-host")
    settings.check_text(PROJECT + "[projects.proj-a.lanes.far]\ntimeout_s = 60\n")
    assert capsys.readouterr().err == ""


#: ssh words that stand in for a client failing at once, as with a host not reached, so
#: the doctor's lane row reaches no machine.
UNREACHED = [sys.executable, "-c", "raise SystemExit(255)"]


def test_the_note_prints_for_config_check_and_not_for_the_doctor(write_config,
                                                                 machines_record, capsys):
    machines_record.add("far", host="h", ssh=UNREACHED)
    write_config(PROJECT + '[projects.proj-a.lanes.far]\ncommand = "env W=4 make check"\n')

    assert core_cli.main(["config", "rounds", "check"]) == 0
    assert "on lane far these replace the project's" in capsys.readouterr().err

    core_cli.main(["doctor", "rounds"])
    found = capsys.readouterr()
    assert "settings" in found.out
    assert "replace the project's" not in found.err + found.out


def test_no_lane_line_in_use_names_a_key_the_record_now_keeps():
    """Every line `checking`, `sending` and `doctor` print for a lane in use: none names
    `[lanes.`, but for its `shared_lock`; each fix about reaching a machine names the
    `moxi machines` command that changes it."""
    import inspect

    from moxi_rounds import checking, doctor, sending

    for module in (checking, sending, doctor):
        for number, line in enumerate(inspect.getsource(module).splitlines(), 1):
            if "[lanes." in line:
                assert "shared_lock" in line, f"{module.__name__}:{number}: {line}"


def placed(places: str, *, more: str = "", lanes: tuple[str, ...] = ("far",)) -> str:
    """The config of a project with `places` as its `check_places`, its own lines `more`
    beside it, and a table for each of `lanes`."""
    return (PROJECT + f"check_places = {places}\n" + more
            + "".join(f"[projects.proj-a.lanes.{one}]\ntimeout_s = 5\n" for one in lanes))


#: What a project checked by CI and one checked in the cloud set beside their check.
BY_CI = ('land = "queue"\ncheck_by = "ci"\nci = { workflows = ["a.yml"], '
         'build_workflows = ["b.yml"], '
         'local = { command = "make local" }, remote = "origin", '
         'ref = "ci/{branch}" }\n')
BY_CLOUD = 'land = "queue"\ncheck_by = "cloud"\n'
#: The same, its sessions started by rounds.
STARTED = BY_CLOUD + 'cloud_check = { start = "the-task" }\n'


def test_check_places_reads_in_its_order_and_is_none_when_unset(write_config):
    write_config(placed('["far", "here", "near"]', lanes=("near", "far")))
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "check_places") == ["far", "here", "near"]
    assert settings.build_setting(read, "proj-b", "check_places") is None


@pytest.mark.parametrize("places", ['["here"]', '["far"]', '["here", "far"]'])
def test_a_list_of_this_machine_and_lanes_with_tables_is_accepted(places, machines_record):
    assert settings.check_text(placed(places)) is None


@pytest.mark.parametrize("places, problem, fix", [
    ("[]", "is empty", "remove it"),
    ('"here"', "is not a list", 'check_places = ["<lane>", "here"]'),
    ("[1]", "is not a list", 'check_places = ["<lane>", "here"]'),
    ('["here", " "]', "is not a list", 'check_places = ["<lane>", "here"]'),
    ('["far", "here", "far"]', "names far twice", "name far once"),
    ('["near", "here"]', 'names "near"', "[projects.proj-a.lanes.near]"),
    ('["Far"]', 'names "Far"', "[projects.proj-a.lanes.Far]"),
    ('["cloud", "here"]', 'names "cloud" in a project whose check_by is not "cloud"',
     'take "cloud" out')])
def test_a_list_that_names_no_place_to_run_is_refused(places, problem, fix):
    error = refusal(placed(places))
    assert error.key == "projects.proj-a.check_places"
    assert problem in error.problem
    assert fix in error.fix


@pytest.mark.parametrize("more, by", [(BY_CI, "ci"), (STARTED, "cloud")])
def test_a_list_without_the_place_check_by_names_is_refused(more, by):
    error = refusal(placed('["far", "here"]', more=more))
    assert error.key == "projects.proj-a.check_places"
    assert f'check_by is "{by}"' in error.problem
    assert 'check_by = "local"' in error.fix


@pytest.mark.parametrize("places", [
    ["cloud"], ["cloud", "far", "here"], ["here", "far", "cloud"]])
def test_the_cloud_is_a_place_where_rounds_starts_its_sessions(
        places, write_config, machines_record):
    text = placed(json.dumps(places), more=STARTED)
    assert settings.check_text(text) is None
    write_config(text)
    assert settings.build_setting(settings.load(), "proj-a", "check_places") == places


@pytest.mark.parametrize("more", [
    BY_CLOUD, BY_CLOUD + "cloud_check = { at_once = 3 }\n",
    BY_CLOUD + 'cloud_check = { start = "" }\n'])
def test_the_cloud_with_no_task_to_start_is_refused_by_both_keys(more):
    error = refusal(placed('["cloud", "here"]', more=more))
    assert error.key == "projects.proj-a.check_places"
    assert "projects.proj-a.cloud_check.start" in error.problem
    assert "cloud_check.start" in error.fix and "check_places" in error.fix


def test_the_cloud_beside_a_check_by_ci_is_refused():
    error = refusal(placed('["cloud", "here"]', more=BY_CI))
    assert 'check_by is "ci"' in error.problem


@pytest.mark.parametrize("name", ["here", "cloud", "Here"])
def test_a_lane_with_a_places_own_name_is_refused_only_beside_the_list(
        name, machines_record):
    error = refusal(placed('["here"]', lanes=(name,)))
    assert error.key == f"projects.proj-a.lanes.{name}"
    assert "check_places" in error.fix
    assert settings.check_text(
        PROJECT + f"[projects.proj-a.lanes.{name}]\ntimeout_s = 5\n") is None


def test_a_lanes_limits_are_read_and_default_to_none(write_config, machines_record):
    text = placed('["far", "here"]') + 'packages_max = 3\nnot_packages = ["core", "ui"]\n'
    assert settings.check_text(text) is None
    write_config(text)
    assert settings.project_lanes(settings.load(), "proj-a")["far"] == {
        "timeout_s": 5, "packages_max": 3, "not_packages": ["core", "ui"]}


@pytest.mark.parametrize("key, value", [
    ("packages_max", "-1"), ("packages_max", "true"), ("packages_max", "1.5"),
    ("not_packages", '"core"'), ("not_packages", "[1]"), ("not_packages", '[""]')])
def test_a_lanes_limit_that_limits_nothing_is_refused(key, value):
    error = refusal(PROJECT + f"[projects.proj-a.lanes.far]\n{key} = {value}\n")
    assert error.key == f"projects.proj-a.lanes.far.{key}"
    assert error.fix
