"""The check lock's settings: `check_lock.at_once`, `check_lock.need_mib`,
`check_lock.reserve_growth`, `check_lock.by_package`, its two headroom figures
(`reserve_mib`, `growth_mib`), its peak figures (`peak_runs`, `peak_min_runs`),
`check_lock.by_memory` and `check_lock.workers_max`, read again by a waiting run
(`checking.LockLimits`), its load gate (`start_spacing_s`, `load_wait_max_s`,
`start_free_mib`, `hold_spacing_max_s`), the check table's `wait_for_verdict`, `precheck_before_verdict` and
`precheck_workers`, and `memory_mib` in a project's `check` and in its `ci.local`, which fills `{memory_mib}` in
that table's own command lines."""

from __future__ import annotations

import pytest
from moxi import config, proc

from moxi_rounds import check_line, checking, ci, settings


def refusal(text: str) -> config.ConfigError:
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    return caught.value


CI = ('ci = {{ workflows = ["ci.yml"], local = {{ command = "run-local {{memory_mib}}", '
      'timeout_s = 60{local} }} }}')


def project(check: str = "", local: str = "", *, queue: bool = False) -> str:
    scoped = ', scoped = "make part {base} {memory_mib}"' if queue else ""
    land = 'land = "queue"\n' if queue else ""
    return (f'[projects.proj-a]\n{land}check = {{ command = "make check {{memory_mib}}"'
            f'{scoped}, timeout_s = 60{check} }}\n' + CI.format(local=local) + "\n")


def test_the_check_lock_reads_one_at_a_time_and_the_sum_by_default(write_config):
    write_config("")
    read = settings.load()
    assert read["check_lock.at_once"] == 1
    assert read["check_lock.need_mib"] == 0


def test_the_check_lock_keys_read_as_set(write_config):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 12000\n")
    read = settings.load()
    assert (read["check_lock.at_once"], read["check_lock.need_mib"]) == (2, 12000)


@pytest.mark.parametrize("value", ["0", "-1"])
def test_at_once_below_one_is_refused(value):
    error = refusal(f"[check_lock]\nat_once = {value}\n")
    assert error.key == "check_lock.at_once"
    assert "at least 1" in error.problem


def test_at_once_that_is_not_whole_is_refused():
    error = refusal("[check_lock]\nat_once = 1.5\n")
    assert "check_lock.at_once" in str(error)


def test_need_mib_below_zero_is_refused():
    error = refusal("[check_lock]\nneed_mib = -1\n")
    assert error.key == "check_lock.need_mib"
    assert "at least 0" in error.problem


def test_need_mib_that_is_not_whole_is_refused():
    error = refusal("[check_lock]\nneed_mib = 1.5\n")
    assert "check_lock.need_mib" in str(error)


@pytest.mark.parametrize("value", ["63", "0", "-5", "100.5", "true", '"8128"'])
def test_a_checks_memory_mib_below_64_or_not_whole_is_refused(value):
    error = refusal(project(check=f", memory_mib = {value}"))
    assert error.key == "projects.proj-a.check.memory_mib"
    assert "at least 64" in error.problem


@pytest.mark.parametrize("value", ["63", "1.5"])
def test_ci_locals_memory_mib_below_64_or_not_whole_is_refused(value):
    error = refusal(project(local=f", memory_mib = {value}"))
    assert error.key == "projects.proj-a.ci.local.memory_mib"


def test_memory_mib_of_64_is_taken():
    settings.check_text(project(check=", memory_mib = 64", local=", memory_mib = 64"))


@pytest.mark.parametrize("which", ["check", "local"])
def test_required_caps_refuse_a_configured_run_with_no_memory_mib(monkeypatch, which):
    monkeypatch.setattr(proc, "cap_policy", lambda: proc.Policy(required=True))
    check = "" if which == "check" else ", memory_mib = 64"
    local = "" if which == "local" else ", memory_mib = 64"

    error = refusal(project(check=check, local=local))

    assert error.key == f"projects.proj-a.{which if which == 'check' else 'ci.local'}.memory_mib"
    assert error.fix == "give memory_mib: 1.2 x the most memory one run holds"


def test_required_caps_leave_every_other_command_reading_a_check_with_no_memory_mib(
        write_config, add_project, capsys):
    from moxi_rounds.cli import main

    add_project("proj-a")
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    write_config(project())

    read = settings.load()

    assert "memory_mib" not in read["projects"]["proj-a"]["check"]
    assert main(["list"]) == 0
    assert "memory_mib" not in capsys.readouterr().err


def test_a_core_cap_figure_below_zero_leaves_rounds_settings_alone(write_config):
    config.set_value("moxi", "memory_cap.static_max_mib", -1, by="test")
    write_config(project())

    settings.load()
    settings.check_text(project())


@pytest.mark.parametrize("key", ["memory_cap.static_max_mib", "memory_cap.tests_max_mib"])
def test_a_core_cap_figure_a_check_does_not_read_leaves_its_caps_off(key):
    config.set_value("moxi", key, -2, by="test")

    assert checking.check_cap(None) is None
    assert checking.check_cap(512) is None


def test_a_bad_core_figure_leaves_the_check_cap_and_requirement_in_force():
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    config.set_value("moxi", "memory_cap.checks", value=True, by="test")
    config.set_value("moxi", "memory_cap.static_max_mib", -2, by="test")

    with pytest.raises(proc.CapError, match="declares no memory_mib"):
        checking.check_cap(None)
    assert checking.check_cap(512).cap.max_mib == 512


def test_memory_mibs_doc_names_the_sizing_rule():
    assert "1.2 times" in settings.schema().keys["projects"].doc
    assert "next 256 MiB" in settings.schema().keys["projects"].doc


def test_memory_mib_fills_each_tables_own_command_lines(write_config):
    write_config(project(check=", memory_mib = 8128", local=", memory_mib = 2048",
                         queue=True))
    read = settings.load()
    assert checking.declared(read, "proj-a") == ["make", "check", "8128"]
    assert checking.scoped(read, "proj-a") == ["make", "part", "{base}", "8128"]
    found = ci.declared(read, "proj-a")
    assert found.local == ("run-local", "2048")
    assert found.local_memory_mib == 2048


def test_with_no_memory_mib_the_placeholder_is_left_as_written(write_config):
    write_config(project(queue=True))
    read = settings.load()
    assert checking.declared(read, "proj-a") == ["make", "check", "{memory_mib}"]
    assert checking.scoped(read, "proj-a") == ["make", "part", "{base}", "{memory_mib}"]
    found = ci.declared(read, "proj-a")
    assert found.local == ("run-local", "{memory_mib}")
    assert found.local_memory_mib is None


def test_the_fill_keeps_the_other_placeholders_for_the_build():
    words = settings.fill_memory(["x", "{memory_mib}", "{tip}"], {"memory_mib": 100})
    assert checking.fill(words, {"tip": "abc"}) == ["x", "100", "abc"]


# -- the figures a waiting run reads again ----------------------------------------------

def rewrite(write_config, text: str):
    """Write `text` as rounds' config file, its modification time moved on so a file
    system whose clock is coarse still shows the change."""
    import os

    path = write_config(text)
    found = path.stat()
    os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns + 1_000_000_000))
    return path


def test_lock_limits_read_a_changed_file(write_config):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 14592\n")
    limits = checking.LockLimits(settings.load())
    assert (limits().at_once, limits().need_mib) == (2, 14592)

    rewrite(write_config, "[check_lock]\nat_once = 2\nneed_mib = 10240\n")

    found = limits()
    assert (found.at_once, found.need_mib, found.problem) == (2, 10240, None)


def test_lock_limits_keep_the_last_figures_while_the_file_is_bad(write_config):
    path = write_config("[check_lock]\nat_once = 2\nneed_mib = 14592\n")
    limits = checking.LockLimits(settings.load())
    assert limits().problem is None

    rewrite(write_config, "[check_lock\nat_once = 2\n")
    found = limits()
    assert (found.at_once, found.need_mib) == (2, 14592)
    assert str(path) in found.problem and "TOML" in found.problem

    rewrite(write_config, "[check_lock]\nat_once = 3\nneed_mib = -1\n")
    found = limits()
    assert (found.at_once, found.need_mib) == (2, 14592)
    assert str(path) in found.problem and "check_lock.need_mib" in found.problem

    rewrite(write_config, "[check_lock]\nat_once = 3\nneed_mib = 8192\n")
    assert limits() == check_line.Limits(at_once=3, need_mib=8192)


def test_lock_limits_take_the_defaults_while_the_file_is_gone(write_config):
    path = write_config("[check_lock]\nat_once = 2\nneed_mib = 4096\n")
    limits = checking.LockLimits(settings.load())
    assert (limits().at_once, limits().need_mib) == (2, 4096)

    path.unlink()
    assert limits() == check_line.Limits(at_once=1, need_mib=0)

    rewrite(write_config, "[check_lock]\nat_once = 3\nneed_mib = 2048\nreserve_growth = true\n")
    assert limits() == check_line.Limits(at_once=3, need_mib=2048, reserve_growth=True)


def test_lock_limits_stat_only_while_the_file_is_unchanged(write_config):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 4096\n")
    loads = []

    def load():
        loads.append(1)
        return settings.load()

    limits = checking.LockLimits(settings.load(), load=load)
    found = [limits() for _ in range(10)]

    assert len(loads) == 1
    assert {(one.at_once, one.need_mib) for one in found} == {(2, 4096)}


def test_lock_limits_of_settings_from_no_file_keep_their_first_figures():
    limits = checking.LockLimits({"check_lock.at_once": 2, "check_lock.need_mib": 512},
                                 load=lambda: pytest.fail("loaded"))
    assert limits() == check_line.Limits(at_once=2, need_mib=512)


def test_reserve_growth_reads_false_by_default_and_refuses_a_non_bool(write_config):
    write_config("")
    read = settings.load()
    assert read["check_lock.reserve_growth"] is False
    assert checking.lock_limits(read).reserve_growth is False
    write_config("[check_lock]\nreserve_growth = true\n")
    assert checking.lock_limits(settings.load()).reserve_growth is True
    error = refusal('[check_lock]\nreserve_growth = "yes"\n')
    assert error.key == "check_lock.reserve_growth"


def test_the_estimate_keys_read_their_defaults_and_as_set(write_config):
    write_config("")
    found = checking.lock_limits(settings.load())
    assert (found.by_package, found.reserve_mib, found.growth_mib, found.peak_runs,
            found.peak_min_runs) == (False, 0, 0, 20, 5)
    assert checking.lock_limits({}) == check_line.Limits(at_once=1, need_mib=0)

    write_config("[check_lock]\nby_package = true\nreserve_mib = 4096\ngrowth_mib = 4608\n"
                 "peak_runs = 3\npeak_min_runs = 2\n")
    found = checking.lock_limits(settings.load())
    assert (found.by_package, found.reserve_mib, found.growth_mib, found.peak_runs,
            found.peak_min_runs) == (True, 4096, 4608, 3, 2)


@pytest.mark.parametrize("text, key, problem", [
    ("reserve_mib = -1", "check_lock.reserve_mib", "at least 0"),
    ("growth_mib = -1", "check_lock.growth_mib", "at least 0"),
    ("growth_mib = true", "check_lock.growth_mib", None),
    ("peak_runs = 0", "check_lock.peak_runs", "at least 1"),
    ("peak_min_runs = 0", "check_lock.peak_min_runs", "at least 1"),
    ("peak_runs = 4\npeak_min_runs = 5", "check_lock.peak_min_runs",
     "above check_lock.peak_runs (4)"),
    ("peak_min_runs = 21", "check_lock.peak_min_runs", "above check_lock.peak_runs (20)"),
    ('by_package = "yes"', "check_lock.by_package", None),
])
def test_the_estimate_keys_refuse_what_cant_be_read(text, key, problem):
    error = refusal(f"[check_lock]\n{text}\n")
    assert error.key == key
    assert problem is None or problem in error.problem


def test_by_memory_and_workers_max_read_their_defaults_and_as_set(write_config):
    write_config("")
    found = checking.lock_limits(settings.load())
    assert (found.by_memory, found.workers_max) == (False, 0)
    assert (found.follows_memory, found.fixed_places) == (False, 1)

    write_config("[check_lock]\nneed_mib = 4096\nby_memory = true\nworkers_max = 16\n")
    found = checking.lock_limits(settings.load())
    assert (found.by_memory, found.workers_max) == (True, 16)
    assert (found.follows_memory, found.fixed_places) == (True, None)

    write_config("[check_lock]\nat_once = 2\nby_memory = true\n")
    found = checking.lock_limits(settings.load())
    assert (found.follows_memory, found.fixed_places) == (False, 2)


@pytest.mark.parametrize("text, key, problem", [
    ("workers_max = -1", "check_lock.workers_max", "at least 0"),
    ("workers_max = true", "check_lock.workers_max", None),
    ("workers_max = 1.5", "check_lock.workers_max", None),
    ('by_memory = "yes"', "check_lock.by_memory", None),
])
def test_by_memory_and_workers_max_refuse_what_cant_be_read(text, key, problem):
    error = refusal(f"[check_lock]\n{text}\n")
    assert error.key == key
    assert problem is None or problem in error.problem


def test_by_memory_and_workers_max_are_read_again_at_each_poll(write_config):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 14336\n")
    limits = checking.LockLimits(settings.load())
    assert limits() == check_line.Limits(at_once=2, need_mib=14336)

    rewrite(write_config, "[check_lock]\nat_once = 2\nneed_mib = 14336\nby_memory = true\n"
            "workers_max = 16\n")
    assert limits() == check_line.Limits(at_once=2, need_mib=14336, by_memory=True,
                                         workers_max=16)

    rewrite(write_config, "[check_lock]\nat_once = 2\nneed_mib = 14336\nworkers_max = -2\n")
    found = limits()
    assert (found.by_memory, found.workers_max) == (True, 16)
    assert "check_lock.workers_max" in found.problem


def test_the_estimate_keys_are_read_again_at_each_poll(write_config):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 14336\n")
    limits = checking.LockLimits(settings.load())
    assert limits() == check_line.Limits(at_once=2, need_mib=14336)

    rewrite(write_config, "[check_lock]\nat_once = 2\nneed_mib = 14336\nby_package = true\n"
            "reserve_mib = 4096\ngrowth_mib = 4608\npeak_runs = 3\npeak_min_runs = 2\n")
    assert limits() == check_line.Limits(at_once=2, need_mib=14336, by_package=True,
                                         reserve_mib=4096, growth_mib=4608, peak_runs=3,
                                         peak_min_runs=2)

    rewrite(write_config, "[check_lock]\nat_once = 2\nneed_mib = 14336\npeak_runs = 3\n"
            "peak_min_runs = 4\n")
    found = limits()
    assert (found.by_package, found.peak_runs, found.peak_min_runs) == (True, 3, 2)
    assert "check_lock.peak_min_runs" in found.problem


# -- the load gate ------------------------------------------------------------------------

def test_the_load_gate_is_off_as_shipped(write_config):
    write_config("")
    read = settings.load()
    assert read["check_lock.start_spacing_s"] == {}
    assert read["check_lock.load_wait_max_s"] == 0
    assert read["check_lock.start_free_mib"] == 0
    assert read["check_lock.hold_spacing_max_s"] == 0
    assert read["check_lock.between_checks_s"] == 0
    assert checking.lock_limits(read).between_checks_s == 0


def test_the_load_gate_reads_as_set_with_the_lowest_load_first(write_config):
    write_config('[check_lock]\nstart_spacing_s = { "15" = 30, "9.5" = 0.5, 18 = 120 }\n'
                 "load_wait_max_s = 5400\nstart_free_mib = 10000\nhold_spacing_max_s = 30\n"
                 "between_checks_s = 600\n")
    read = settings.load()
    assert settings.start_spacing(read["check_lock.start_spacing_s"]) == (
        (9.5, 0.5), (15.0, 30.0), (18.0, 120.0))
    assert read["check_lock.load_wait_max_s"] == 5400
    assert read["check_lock.start_free_mib"] == 10000
    assert read["check_lock.hold_spacing_max_s"] == 30
    assert checking.lock_limits(read).hold_spacing_max_s == 30
    assert read["check_lock.between_checks_s"] == 600
    assert checking.lock_limits(read).between_checks_s == 600


@pytest.mark.parametrize("text, key, problem", [
    ("start_spacing_s = 15", "check_lock.start_spacing_s", None),
    ('start_spacing_s = { "busy" = 15 }', "check_lock.start_spacing_s", "'busy'"),
    ('start_spacing_s = { "0" = 15 }', "check_lock.start_spacing_s", "above 0"),
    ('start_spacing_s = { "nan" = 15 }', "check_lock.start_spacing_s", "above 0"),
    ('start_spacing_s = { "inf" = 15 }', "check_lock.start_spacing_s", "above 0"),
    ('start_spacing_s = { "10" = -1 }', "check_lock.start_spacing_s", "at least 0"),
    ('start_spacing_s = { "10" = true }', "check_lock.start_spacing_s", "at least 0"),
    ('start_spacing_s = { "10" = "15" }', "check_lock.start_spacing_s", "at least 0"),
    ('start_spacing_s = { "10" = 1, "10.0" = 2 }', "check_lock.start_spacing_s",
     "the same load"),
    ("load_wait_max_s = -1", "check_lock.load_wait_max_s", "at least 0"),
    ("load_wait_max_s = 1.5", "check_lock.load_wait_max_s", None),
    ("start_free_mib = -1", "check_lock.start_free_mib", "at least 0"),
    ("start_free_mib = true", "check_lock.start_free_mib", None),
    ("hold_spacing_max_s = -1", "check_lock.hold_spacing_max_s", "at least 0"),
    ("hold_spacing_max_s = 1.5", "check_lock.hold_spacing_max_s", None),
    ("between_checks_s = -1", "check_lock.between_checks_s", "at least 0"),
    ("between_checks_s = true", "check_lock.between_checks_s", None),
    ("between_checks_s = 1.5", "check_lock.between_checks_s", None),
])
def test_the_load_gate_refuses_what_cant_be_read(text, key, problem):
    error = refusal(f"[check_lock]\n{text}\n")
    assert error.key == key
    assert problem is None or problem in error.problem


# -- the pass -----------------------------------------------------------------------------

def test_the_pass_is_on_and_unbounded_as_shipped(write_config):
    write_config("")
    read = settings.load()
    assert (read["check_lock.pass"], read["check_lock.pass_max_s"]) == (True, 0)
    found = checking.lock_limits(read)
    assert (found.passing, found.pass_max_s) == (True, 0)
    assert checking.lock_setting(read, "passing") is True


def test_the_pass_reads_as_set_and_again_at_each_poll(write_config):
    write_config("[check_lock]\nat_once = 2\npass = false\npass_max_s = 3600\n")
    limits = checking.LockLimits(settings.load())
    assert limits() == check_line.Limits(at_once=2, need_mib=0, passing=False,
                                         pass_max_s=3600)
    assert not limits().passes

    rewrite(write_config, "[check_lock]\nat_once = 2\npass_max_s = 86400\n")
    assert limits() == check_line.Limits(at_once=2, need_mib=0, pass_max_s=86400)
    assert limits().passes
    rewrite(write_config, "[check_lock]\nat_once = 1\n")
    assert not limits().passes


@pytest.mark.parametrize("text, key, problem", [
    ("pass = 1", "check_lock.pass", None),
    ('pass = "yes"', "check_lock.pass", None),
    ("pass_max_s = true", "check_lock.pass_max_s", None),
    ("pass_max_s = 1.5", "check_lock.pass_max_s", None),
    ("pass_max_s = -1", "check_lock.pass_max_s", "from 0 to 86400"),
    ("pass_max_s = 86401", "check_lock.pass_max_s", "from 0 to 86400"),
])
def test_the_pass_refuses_what_cant_be_read(text, key, problem):
    error = refusal(f"[check_lock]\n{text}\n")
    assert error.key == key
    assert problem is None or problem in error.problem


# -- the pre-check before the verdict -----------------------------------------------------

THREE = (', precheck = "show", precheck_run = "run {part} {workers} {memory_mib}", '
         'settings = "figures"')


def test_the_pre_checks_new_keys_are_left_out_or_taken_as_written(write_config):
    write_config(project(check=THREE))
    table = settings.load()["projects"]["proj-a"]["check"]
    assert not {"wait_for_verdict", "precheck_before_verdict", "precheck_workers"} & set(table)

    write_config(project(check=THREE + ', wait_for_verdict = true, precheck_workers = 4, '
                         'precheck_before_verdict = ["static:*", "lint"]'))
    table = settings.load()["projects"]["proj-a"]["check"]
    assert table["wait_for_verdict"] is True
    assert table["precheck_before_verdict"] == ["static:*", "lint"]
    assert table["precheck_workers"] == 4


def test_wait_for_verdict_needs_no_pre_check():
    settings.check_text(project(check=", wait_for_verdict = true"))


@pytest.mark.parametrize("key, value", [("precheck_before_verdict", '["lint"]'),
                                        ("precheck_workers", "4")])
def test_the_keys_of_a_pre_check_the_table_doesnt_run_are_refused(key, value):
    error = refusal(project(check=f", {key} = {value}"))
    assert error.key == f"projects.proj-a.check.{key}"
    assert "precheck_run" in error.fix


@pytest.mark.parametrize("key, value, problem", [
    ("wait_for_verdict", '"yes"', "not true or false"),
    ("wait_for_verdict", "1", "not true or false"),
    ("precheck_before_verdict", '"lint"', "not a list of strings"),
    ("precheck_before_verdict", "[1]", "not a list of strings"),
    ("precheck_before_verdict", '["lint", ""]', "an empty string"),
    ("precheck_workers", "0", "at least 1"),
    ("precheck_workers", "1.5", "at least 1"),
    ("precheck_workers", "true", "at least 1"),
])
def test_the_pre_checks_new_keys_refuse_what_cant_be_read(key, value, problem):
    error = refusal(project(check=f"{THREE}, {key} = {value}"))
    assert error.key == f"projects.proj-a.check.{key}"
    assert problem in error.problem


# -- the memory figures of the scope a check's tests run in --------------------------------

def test_the_scopes_memory_figures_are_keys_of_the_projects_check_alone(write_config):
    write_config(project(check=", memory_high_mib = 512, memory_max_mib = 1024"))
    table = settings.load()["projects"]["proj-a"]["check"]
    assert (table["memory_high_mib"], table["memory_max_mib"]) == (512, 1024)
    settings.check_text(project(check=", memory_high_mib = 512"))
    settings.check_text(project(check=", memory_max_mib = 512, memory_high_mib = 512"))

    error = refusal(project(local=", memory_high_mib = 512"))
    assert error.key == "projects.proj-a.ci.local.memory_high_mib"
    assert error.problem == "is not a key of a check"


@pytest.mark.parametrize("text, key, problem", [
    ("memory_high_mib = 0", "memory_high_mib", "at least 1"),
    ("memory_max_mib = 1.5", "memory_max_mib", "at least 1"),
    ("memory_high_mib = true", "memory_high_mib", "at least 1"),
    ('memory_max_mib = "1G"', "memory_max_mib", "at least 1"),
    ("memory_high_mib = 1024, memory_max_mib = 512", "memory_max_mib",
     "under memory_high_mib (1024)"),
])
def test_the_scopes_memory_figures_refuse_what_cant_be_read(text, key, problem):
    error = refusal(project(check=f", {text}"))
    assert error.key == f"projects.proj-a.check.{key}"
    assert problem in error.problem


@pytest.mark.parametrize("table, words", [
    ({"memory_high_mib": 512, "memory_max_mib": 1024, "workers": 2}, ["512", "1024", "2"]),
    ({"memory_max_mib": 1024}, ["{memory_high_mib}", "1024", "{workers}"]),
    ({"memory_high_mib": True}, ["{memory_high_mib}", "{memory_max_mib}", "{workers}"]),
])
def test_the_scopes_memory_figures_fill_their_placeholders(table, words):
    asked = ["{memory_high_mib}", "{memory_max_mib}", "{workers}"]
    assert settings.fill_figures(asked, table) == words
    assert settings.fill_precheck(asked, table) == words


@pytest.mark.parametrize("table, words", [
    ({"precheck_workers": 4, "workers": 8, "memory_mib": 512}, ["4", "512", "{part}"]),
    ({"workers": 8}, ["8", "{memory_mib}", "{part}"]),
    ({}, ["{workers}", "{memory_mib}", "{part}"]),
])
def test_precheck_workers_fills_the_parts_command_and_falls_back_to_workers(table, words):
    assert settings.fill_precheck(["{workers}", "{memory_mib}", "{part}"], table) == words
    assert settings.precheck_workers(table) == table.get("precheck_workers",
                                                         table.get("workers"))
