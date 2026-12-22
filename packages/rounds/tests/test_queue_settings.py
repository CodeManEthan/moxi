"""A queue project's settings: `land`, the check's `scoped` command,
`batches_at_once`, and the project's `director`."""

from __future__ import annotations

import pytest
from moxi import config

from moxi_rounds import ci, settings

SCOPED = ('check = { command = "make check", scoped = "make check BASE={base}", '
          'timeout_s = 60 }')


def refusal(text: str) -> config.ConfigError:
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    return caught.value


def project(body: str, name: str = "proj-a") -> str:
    return f"[projects.{name}]\n{body}\n"


def test_a_project_lands_by_finish_unless_its_table_says_queue(write_config):
    write_config(project(f'land = "queue"\n{SCOPED}') + project("", "proj-b"))
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "land") == settings.LAND_QUEUE
    assert settings.build_setting(read, "proj-b", "land") == settings.LAND_FINISH


def test_land_takes_finish_or_queue_and_nothing_else():
    error = refusal(project(f'land = "batch"\n{SCOPED}'))
    assert error.key == "projects.proj-a.land" and "which it cannot be" in error.problem
    assert '"finish"' in error.fix and '"queue"' in error.fix


def test_land_is_not_a_defaults_key():
    error = refusal('[defaults]\nland = "queue"\n')
    assert "defaults.land" in str(error)


def test_batches_at_once_defaults_to_one_and_a_project_overrides_it(write_config):
    write_config('[defaults]\nbatches_at_once = 2\n' +
                 project('batches_at_once = 3') + project("", "proj-b"))
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "batches_at_once") == 3
    assert settings.build_setting(read, "proj-b", "batches_at_once") == 2


@pytest.mark.parametrize("text, key, words", [
    ('[defaults]\nbatches_at_once = true\n', "defaults.batches_at_once", "not an int"),
    ('[defaults]\nbatches_at_once = 0\n', "defaults.batches_at_once",
     "whole number of at least 1"),
    (project('batches_at_once = false'), "projects.proj-a.batches_at_once", "not an int"),
    (project('batches_at_once = -1'), "projects.proj-a.batches_at_once",
     "whole number of at least 1"),
])
def test_batches_at_once_is_a_whole_number_of_at_least_one(text, key, words):
    error = refusal(text)
    assert error.key == key
    assert words in error.problem


def test_ci_server_error_minutes_is_15_unless_a_project_or_the_defaults_say_otherwise(
        write_config):
    write_config('[defaults]\nci_server_error_minutes = 5\n\n'
                 + project('ci_server_error_minutes = 0') + project("", "proj-b"))
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "ci_server_error_minutes") == 0
    assert settings.build_setting(read, "proj-b", "ci_server_error_minutes") == 5
    write_config("")
    assert settings.build_setting(settings.load(), "proj-a",
                                  "ci_server_error_minutes") == 15


@pytest.mark.parametrize("text, key", [
    ('[defaults]\nci_server_error_minutes = -1\n', "defaults.ci_server_error_minutes"),
    (project('ci_server_error_minutes = -5'), "projects.proj-a.ci_server_error_minutes"),
])
def test_ci_server_error_minutes_is_a_whole_number_of_at_least_0(text, key):
    error = refusal(text)
    assert error.key == key
    assert "whole number of at least 0" in error.problem


def test_let_finish_minutes_is_10_unless_a_project_or_the_defaults_say_otherwise(
        write_config):
    write_config('[defaults]\nlet_finish_minutes = 240\n\n'
                 + project('let_finish_minutes = 0') + project("", "proj-b"))
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "let_finish_minutes") == 0
    assert settings.build_setting(read, "proj-b", "let_finish_minutes") == 240
    write_config("")
    assert settings.build_setting(settings.load(), "proj-a", "let_finish_minutes") == 10


@pytest.mark.parametrize(("value", "words"), [
    ("-1", "whole number from 0 to 240"), ("241", "whole number from 0 to 240"),
    ("true", "not an int"), ('"ten"', "not an int")])
@pytest.mark.parametrize("place", ["defaults", "project"])
def test_let_finish_minutes_is_a_whole_number_from_0_to_240(value, words, place):
    if place == "defaults":
        text, key = f"[defaults]\nlet_finish_minutes = {value}\n", "defaults.let_finish_minutes"
    else:
        text = project(f"let_finish_minutes = {value}")
        key = "projects.proj-a.let_finish_minutes"
    error = refusal(text)
    assert error.key == key
    assert words in error.problem


def test_a_queue_project_whose_check_names_no_scoped_command_is_refused():
    error = refusal(project('land = "queue"\ncheck = { command = "make check" }'))
    assert error.key == "projects.proj-a.land"
    assert "no scoped command" in error.problem and "{base}" in error.fix


def test_the_scoped_command_is_read_with_the_check(write_config):
    write_config(project(f'land = "queue"\n{SCOPED}'))
    check = settings.build_setting(settings.load(), "proj-a", "check")
    assert check["scoped"] == "make check BASE={base}"


@pytest.mark.parametrize("scoped, words", [
    ("\"make 'x\"", "does not split"),
    ('""', "splits into no command"),
    ("3", "is not a command line"),
])
def test_a_scoped_command_that_is_no_command_line_is_refused(scoped, words):
    error = refusal(project(f'check = {{ command = "make", scoped = {scoped} }}'))
    assert error.key == "projects.proj-a.check.scoped" and words in error.problem


def ci_with_reach(reach: str) -> str:
    return ('check = { command = "make" }\n'
            'ci = { workflows = ["ci.yml"], local = "none", '
            f"reach = {reach} }}")


@pytest.mark.parametrize("reach, key, words", [
    ('"echo"', "projects.proj-a.ci.reach", "not a table"),
    ("{ timeout_s = 30 }", "projects.proj-a.ci.reach.command", "is missing"),
    ("{ command = 3 }", "projects.proj-a.ci.reach.command", "is not a string"),
    ('{ command = "" }', "projects.proj-a.ci.reach.command", "no words"),
    ('{ command = "   " }', "projects.proj-a.ci.reach.command", "no words"),
    ("{ command = \"echo 'x\" }", "projects.proj-a.ci.reach.command", "does not split"),
    ('{ command = "echo", timeout_s = true }', "projects.proj-a.ci.reach.timeout_s",
     "above 0"),
    ('{ command = "echo", timeout_s = 0 }', "projects.proj-a.ci.reach.timeout_s",
     "above 0"),
    ('{ command = "echo", timeout_s = -1 }', "projects.proj-a.ci.reach.timeout_s",
     "above 0"),
    ('{ command = "echo", timeout_s = "30" }', "projects.proj-a.ci.reach.timeout_s",
     "above 0"),
    ('{ command = "echo", extra = 1 }', "projects.proj-a.ci.reach.extra",
     "is not a key of reach"),
])
def test_a_reach_that_is_not_a_command_is_refused(reach, key, words):
    error = refusal(project(ci_with_reach(reach)))
    assert error.key == key and words in error.problem


@pytest.mark.parametrize("command", ["pick --base {base} --x={ignore}",
                                     "pick '--base {base}' {ignore}x"])
def test_a_reach_that_holds_the_ignore_word_inside_a_word_is_refused(command):
    error = refusal(project(ci_with_reach(f'{{ command = "{command}" }}')))
    assert error.key == "projects.proj-a.ci.reach.command"
    assert error.problem == "holds {ignore} inside a word"


def test_reach_takes_the_ignore_word_as_a_word_of_its_own(write_config):
    write_config(project(ci_with_reach('{ command = "pick --base {base} {ignore}" }')))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.reach == ("pick", "--base", "{base}", "{ignore}")


def test_a_reach_s_unknown_key_is_refused_in_reach_s_own_words():
    error = refusal(project(ci_with_reach('{ command = "echo", extra = 1 }')))
    assert error.problem == "is not a key of reach"
    assert error.fix == "remove it; reach takes `command` and `timeout_s`"


def test_reach_left_out_declares_none(write_config):
    write_config(project('check = { command = "make" }\n'
                         'ci = { workflows = ["ci.yml"], local = "none" }'))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.reach is None and found.reach_timeout_s is None


def test_reach_defaults_its_timeout_and_keeps_the_base_placeholder(write_config):
    write_config(project(ci_with_reach('{ command = "pick {base}" }')))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None
    assert found.reach == ("pick", "{base}")
    assert found.reach_timeout_s == 300


def test_reach_takes_a_fractional_timeout(write_config):
    write_config(project(ci_with_reach('{ command = "pick {base}", timeout_s = 1.5 }')))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.reach_timeout_s == 1.5


def test_ci_local_takes_no_scoped_command():
    error = refusal(project(
        'check = { command = "make" }\nci = { workflows = ["ci.yml"], '
        'local = { command = "make local", scoped = "make" } }'))
    assert error.key == "projects.proj-a.ci.local.scoped"


def ci_with_retest(retest: str) -> str:
    return ('check = { command = "make" }\n'
            'ci = { workflows = ["ci.yml"], local = "none", '
            f'retest = {retest} }}')


@pytest.mark.parametrize("retest, key, words", [
    ('"pytest"', "projects.proj-a.ci.retest", "not a table"),
    ("{ timeout_s = 30 }", "projects.proj-a.ci.retest.command", "is missing"),
    ("{ command = 3, timeout_s = 30 }", "projects.proj-a.ci.retest.command",
     "is not a string"),
    ('{ command = "", timeout_s = 30 }', "projects.proj-a.ci.retest.command",
     "no words"),
    ("{ command = \"pytest 'x\", timeout_s = 30 }",
     "projects.proj-a.ci.retest.command", "does not split"),
    ('{ command = "pytest --xml {report}", timeout_s = 30 }',
     "projects.proj-a.ci.retest.command", "no standalone {tests}"),
    ('{ command = "pytest prefix-{tests} --xml {report}", timeout_s = 30 }',
     "projects.proj-a.ci.retest.command", "inside a longer word"),
    ('{ command = "pytest {tests}", timeout_s = 30 }',
     "projects.proj-a.ci.retest.command", "no {report}"),
    ('{ command = "pytest {tests} --xml {report}" }',
     "projects.proj-a.ci.retest.timeout_s", "is missing"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = true }',
     "projects.proj-a.ci.retest.timeout_s", "above 0"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 0 }',
     "projects.proj-a.ci.retest.timeout_s", "above 0"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, memory_mib = 1 }',
     "projects.proj-a.ci.retest.memory_mib", "whole number"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, jobs = "scoped" }',
     "projects.proj-a.ci.retest.jobs", "not a list"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, workers = 0 }',
     "projects.proj-a.ci.retest.workers", "whole number of at least 1"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, workers = true }',
     "projects.proj-a.ci.retest.workers", "whole number of at least 1"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, workers = 1.5 }',
     "projects.proj-a.ci.retest.workers", "whole number of at least 1"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, workers = "2" }',
     "projects.proj-a.ci.retest.workers", "whole number of at least 1"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, jobs = [""] }',
     "projects.proj-a.ci.retest.jobs", "non-empty"),
    ('{ command = "pytest {tests} --xml {report}", timeout_s = 30, extra = 1 }',
     "projects.proj-a.ci.retest.extra", "is not a key"),
])
def test_a_retest_refusal_names_its_key_and_fix(retest, key, words):
    error = refusal(project(ci_with_retest(retest)))
    assert error.key == key and words in error.problem


def test_retest_left_out_declares_none(write_config):
    write_config(project('check = { command = "make" }\n'
                         'ci = { workflows = ["ci.yml"], local = "none" }'))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.retest is None


def test_retest_keeps_every_key_and_fills_its_memory_placeholder(write_config):
    table = ('{ command = "runner --memory {memory_mib} {tests} --xml={report} '
             '--job={job} --dir={dir} --root={root}", timeout_s = 12.5, '
             'memory_mib = 512, jobs = ["scoped", "browser *"] }')
    write_config(project(ci_with_retest(table)))

    found = ci.declared(settings.load(), "proj-a")

    assert found is not None and found.retest is not None
    assert found.retest.command == (
        "runner", "--memory", "512", "{tests}", "--xml={report}", "--job={job}",
        "--dir={dir}", "--root={root}")
    assert (found.retest.timeout_s, found.retest.memory_mib, found.retest.jobs) == (
        12.5, 512, ("scoped", "browser *"))


def test_retest_workers_fill_the_command_and_are_none_when_left_out(write_config):
    table = '{ command = "runner -n {workers} {tests} --xml={report}", timeout_s = 12 }'
    write_config(project(ci_with_retest(table)))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.retest is not None
    assert found.retest.workers is None and "{workers}" in found.retest.command

    write_config(project(ci_with_retest(table.replace(" }", ", workers = 3 }"))))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.retest is not None
    assert found.retest.workers == 3
    assert found.retest.command == ("runner", "-n", "3", "{tests}", "--xml={report}")


def ci_with_move(move: str) -> str:
    return ('check = { command = "make" }\n'
            'ci = { workflows = ["ci.yml"], local = "none", '
            f'move = {move} }}')


@pytest.mark.parametrize("move, key, words", [
    ('"jobs"', "projects.proj-a.ci.move", "not a table"),
    ('{ label = "hosted", slots = 5, after_s = 1200, to = "other", '
     'route = ["route"], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.jobs", "not a list"),
    ('{ jobs = [], label = "hosted", slots = 5, after_s = 1200, to = "other", '
     'route = ["route"], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.jobs", "not a list"),
    ('{ jobs = ["mac"], slots = 5, after_s = 1200, to = "other", '
     'route = ["route"], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.label", "missing"),
    ('{ jobs = ["mac"], label = "hosted", slots = 5, after_s = 1200, '
     'route = ["route"], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.to", "missing"),
    ('{ jobs = ["mac"], label = "hosted", slots = 0, after_s = 1200, to = "other", '
     'route = ["route"], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.slots", "at least 1"),
    ('{ jobs = ["mac"], label = "hosted", slots = 5, after_s = 0, to = "other", '
     'route = ["route"], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.after_s", "above 0"),
    ('{ jobs = ["mac"], label = "hosted", slots = 5, after_s = 1200, to = "other", '
     'route = ["route"] }', "projects.proj-a.ci.move.unroute", "missing"),
    ('{ jobs = ["mac"], label = "hosted", slots = 5, after_s = 1200, to = "other", '
     'unroute = ["unroute"] }', "projects.proj-a.ci.move.route", "missing"),
    ('{ jobs = ["mac"], label = "hosted", slots = 5, after_s = 1200, to = "other", '
     'route = [], unroute = ["unroute"] }',
     "projects.proj-a.ci.move.route", "not an argument list"),
    ('{ jobs = ["mac"], label = "hosted", slots = 5, after_s = 1200, to = "other", '
     'route = ["route"], unroute = ["unroute"], extra = 1 }',
     "projects.proj-a.ci.move.extra", "not a key"),
])
def test_a_move_refusal_names_its_key_and_fix(move, key, words):
    error = refusal(project(ci_with_move(move)))
    assert error.key == key and words in error.problem


def test_move_left_out_declares_none(write_config):
    write_config(project('check = { command = "make" }\n'
                         'ci = { workflows = ["ci.yml"], local = "none" }'))
    found = ci.declared(settings.load(), "proj-a")
    assert found is not None and found.move is None


def test_move_keeps_its_jobs_labels_count_wait_and_commands(write_config):
    table = ('{ jobs = ["browser *", "unit"], label = "hosted", slots = 5, '
             'after_s = 1200.5, to = "other", route = ["tool", "route"], '
             'unroute = ["tool", "unroute"] }')
    write_config(project(ci_with_move(table)))

    found = ci.declared(settings.load(), "proj-a")

    assert found is not None
    assert found.move == ci.Move(("browser *", "unit"), "hosted", 5, 1200.5,
                                 "other", ("tool", "route"), ("tool", "unroute"))


def test_the_module_names_no_director(write_config):
    assert settings.build_setting(settings.load(), "proj-a", "director") == ""


def test_the_director_is_the_projects_own_else_the_defaults(write_config):
    write_config('[defaults]\ndirector = "fleet-lead"\n'
                 + project('director = "proj-lead"') + project("", "proj-b"))
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "director") == "proj-lead"
    assert settings.build_setting(read, "proj-b", "director") == "fleet-lead"


@pytest.mark.parametrize("text, key", [
    ('[defaults]\ndirector = "fleet lead"\n', "defaults.director"),
    ('[defaults]\ndirector = "a@b@c"\n', "defaults.director"),
    (project('director = "who?"'), "projects.proj-a.director"),
])
def test_a_director_without_a_names_shape_is_refused(text, key):
    error = refusal(text)
    assert error.key == key and "is not a comms name" in error.problem


@pytest.mark.parametrize("name", ["fleet-lead", "core.lead_2", "lead@moxi", ""])
def test_a_director_with_a_names_shape_or_none_passes(name):
    assert settings.check_text(f'[defaults]\ndirector = "{name}"\n') is None


def test_moxi_config_rounds_check_refuses_a_director_by_its_key(write_config, capsys):
    from moxi import cli

    path = write_config('[defaults]\ndirector = "not a name"\n')
    assert cli.main(["config", "rounds", "check"]) == 1
    err = capsys.readouterr().err
    assert str(path) in err and "key 'defaults.director'" in err
