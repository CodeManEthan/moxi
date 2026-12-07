"""The pure parts of a red batch's focused retest: placing pytest ids, reading JUnit,
classing results, and deriving the rolling flake list from queue events."""

from __future__ import annotations

from moxi_rounds import log, retesting


def test_tests_are_placed_by_job_and_run_dir_with_new_files_left_out_at_main():
    failures = [
        {"job": "scoped", "test": "tests/test_one.py::test_a"},
        {"job": "scoped", "test": "tests/test_two.py::test_b"},
        {"job": "browser linux", "test": "tests/test_one.py::test_c"},
        {"job": "scoped", "test": "tests/test_new.py::test_d"},
    ]
    candidate = [
        "packages/one/tests/test_one.py",
        "packages/one/tests/test_two.py",
        "packages/one/tests/test_new.py",
    ]
    main = candidate[:-1]

    tests, groups, why = retesting.place(
        failures, candidate, main, (), ("scoped", "browser *"))

    assert why is None
    assert [(one["path"], one["dir"], one["not_at_main"]) for one in tests] == [
        ("packages/one/tests/test_one.py", "packages/one", False),
        ("packages/one/tests/test_two.py", "packages/one", False),
        ("packages/one/tests/test_one.py", "packages/one", False),
        ("packages/one/tests/test_new.py", "packages/one", True),
    ]
    assert groups == [
        {"job": "scoped", "dir": "packages/one",
         "tests": ["tests/test_one.py::test_a", "tests/test_two.py::test_b"]},
        {"job": "browser linux", "dir": "packages/one",
         "tests": ["tests/test_one.py::test_c"]},
    ]


def test_an_exact_root_path_runs_at_the_root_and_an_ambiguous_id_falls_back():
    exact = [{"job": "scoped", "test": "tests/test_one.py::test_a"}]
    tests, groups, why = retesting.place(
        exact, ["tests/test_one.py"], ["tests/test_one.py"], (), ())
    assert why is None and tests[0]["dir"] == "." and groups[0]["dir"] == "."

    ambiguous = ["packages/a/tests/test_one.py", "packages/b/tests/test_one.py"]
    tests, groups, why = retesting.place(exact, ambiguous, ambiguous, (), ())
    assert (tests, groups, why) == ([], [], "an id resolves to no one path")


def test_the_command_expands_only_the_standalone_tests_word_and_has_a_fixed_bound():
    words = retesting.argv(
        ("runner", "prefix-{job}", "{tests}", "--xml={report}", "{unknown}"),
        {"job": "scoped", "report": "/work/out.xml"}, ("a::x", "b::y"))
    assert words == ("runner", "prefix-scoped", "a::x", "b::y",
                     "--xml=/work/out.xml", "{unknown}")
    assert not retesting.too_long(words)
    assert retesting.too_long(("runner", "x" * retesting.ARGV_CHARS))


def test_junit_is_read_by_pytests_key_with_classes_parameters_and_nested_suites(tmp_path):
    report = tmp_path / "report.xml"
    report.write_text("""<?xml version="1.0"?>
<testsuites><testsuite>
  <testcase classname="tests.test_one" name="test_pass" />
  <testcase classname="tests.test_one.TestClass" name="test_fail[x/y::z]">
    <failure />
  </testcase>
  <testcase classname="tests.test_one" name="test_error"><error /></testcase>
  <testcase classname="tests.test_one" name="test_skip"><skipped /></testcase>
</testsuite></testsuites>
""", encoding="utf-8")
    ids = [
        "tests/test_one.py::test_pass",
        "tests/test_one.py::TestClass::test_fail[x/y::z]",
        "tests/test_one.py::test_error",
        "tests/test_one.py::test_skip",
        "tests/test_one.py::test_missing",
    ]

    found, state = retesting.read_report(report, ids)

    assert state == "read"
    assert list(found.values()) == [
        retesting.PASSED, retesting.FAILED, retesting.FAILED, retesting.SKIPPED, None]


def test_a_duplicate_missing_or_unreadable_junit_case_has_no_result(tmp_path):
    test = "tests/test_one.py::test_a"
    duplicate = tmp_path / "duplicate.xml"
    duplicate.write_text("""<testsuite>
<testcase classname="tests.test_one" name="test_a" />
<testcase classname="tests.test_one" name="test_a"><failure /></testcase>
</testsuite>""", encoding="utf-8")
    assert retesting.read_report(duplicate, [test]) == ({test: None}, "read")
    assert retesting.read_report(tmp_path / "missing.xml", [test]) == (
        {test: None}, "missing")
    bad = tmp_path / "bad.xml"
    bad.write_text("<testsuite>", encoding="utf-8")
    assert retesting.read_report(bad, [test]) == ({test: None}, "unreadable")


def test_each_result_pair_has_the_ruled_class_and_comparison_result():
    assert retesting.classed([retesting.FAILED, retesting.FAILED], None) == (
        retesting.FAILS_MAIN, "target-own")
    assert retesting.classed([retesting.FAILED, retesting.PASSED], None) == (
        retesting.FLAKY_MAIN, "target-own")
    assert retesting.classed([retesting.PASSED, retesting.FAILED], None) == (
        retesting.FLAKY_MAIN, "target-own")
    assert retesting.classed([retesting.PASSED, retesting.PASSED],
                             retesting.FAILED) == (retesting.PASSES_MAIN, "new")
    assert retesting.classed([retesting.PASSED, retesting.PASSED],
                             retesting.PASSED) == (retesting.NOT_REPRODUCED, None)
    assert retesting.classed((), None, not_at_main=True) == (
        retesting.NOT_AT_MAIN, "new")
    assert retesting.classed([retesting.PASSED, None], None) == (None, None)


def flaky(key: str, day: float, batch: str, *, listed: bool = False) -> dict:
    return {"event": "flaky", "at": log.stamp(day * 24 * 60 * 60), "key": key,
            "test": "tests/test_one.py::test_a", "path": "pkg/tests/test_one.py",
            "batch": batch, **({"listed": True} if listed else {})}


def test_flake_counts_roll_for_seven_days_and_the_list_expires_then_relists():
    key = "pkg/tests/test_one.py::test_a"
    events = [flaky(key, 0, "b1"), flaky(key, 6, "b2", listed=True),
              flaky(key, 12, "b3")]
    now = 12 * 24 * 60 * 60
    assert retesting.flake_count(events, key, now) == 2
    assert [(one["key"], one["count"], one["batch"]) for one in
            retesting.flake_list(events, now)] == [(key, 2, "b3")]

    quiet = 19 * 24 * 60 * 60
    assert retesting.flake_list(events, quiet) == []
    later = [*events, flaky(key, 20, "b4"), flaky(key, 21, "b5", listed=True)]
    assert retesting.flake_list(later, 21 * 24 * 60 * 60)[0]["batches"] == ["b4", "b5"]


def test_package_relative_ids_get_distinct_flake_keys():
    test = {"test": "tests/test_one.py::test_a"}
    assert retesting.flake_key({**test, "path": "packages/a/tests/test_one.py"}) != \
        retesting.flake_key({**test, "path": "packages/b/tests/test_one.py"})
