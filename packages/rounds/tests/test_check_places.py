"""A project's `check_places`: which machines fit a build's whole check, in the project's
order, and why each other one is passed over."""

from __future__ import annotations

import pytest

from moxi_rounds import check_places, settings

#: A project of three lanes: one takes small builds, one takes any but two packages', and
#: one sets no limit.
PROJECT = '''\
[projects.proj-a]
check = { command = "make check", scoped = "make part {base}", timeout_s = 60 }
check_places = %s

[projects.proj-a.lanes.small]
packages_max = 2

[projects.proj-a.lanes.most]
not_packages = ["core", "web"]

[projects.proj-a.lanes.any]
'''
EVERY = '["small", "most", "here", "any"]'


def fitting(write_config, packages, *, places: str = EVERY, **more) -> check_places.Fitting:
    write_config(PROJECT % places)
    return check_places.fitting(settings.load(), "proj-a", packages, **more)


@pytest.fixture(autouse=True)
def _machines(machines_record):
    for one in ("small", "most", "any"):
        machines_record.add(one, host=f"{one}.example")


@pytest.mark.parametrize("packages, places", [
    (["docs"], ("small", "most", "here", "any")),
    (["a", "b"], ("small", "most", "here", "any")),
    (["a", "b", "c"], ("most", "here", "any")),
    (["core"], ("small", "here", "any")),
    (["a", "core", "web"], ("here", "any")),
    ([], ("small", "most", "here", "any"))])
def test_the_places_that_fit_a_pick_keep_the_projects_order(write_config, packages, places):
    assert fitting(write_config, packages).places == places


def test_the_order_is_the_lists_and_not_the_tables(write_config):
    found = fitting(write_config, ["a"], places='["any", "here", "small"]')
    assert found.places == ("any", "here", "small")
    assert found.lanes == ("any", "small")


def test_a_place_passed_over_says_the_limit_and_the_packages(write_config):
    found = fitting(write_config, ["a", "core", "web"])
    assert [one.field() for one in found.passed_over] == [
        {"place": "small", "why": "this build's pick holds 3 packages, more than the "
                                  "lane's packages_max, 2"},
        {"place": "most", "why": "this build's pick holds core, web, which the lane's "
                                 "not_packages names"}]
    assert found.lines()[0] == ("the places this check may run on, in order: this machine, "
                                "lane any")
    assert found.lines()[1].startswith("passed over lane small: ")


def test_a_check_with_no_pick_fits_every_place_and_says_so(write_config):
    found = fitting(write_config, None)
    assert found.places == ("small", "most", "here", "any")
    assert found.passed_over == ()
    assert "has no pick" in found.note
    assert "lane small, lane most" in found.note


def test_a_check_with_no_pick_and_no_limits_says_nothing(write_config):
    assert fitting(write_config, None, places='["any", "here"]').note is None


def test_a_pick_that_failed_fits_every_place_and_says_why(write_config):
    found = fitting(write_config, None, pick_failed="exit 2")
    assert found.places == ("small", "most", "here", "any")
    assert "could not be read (exit 2)" in found.note


def test_a_lane_whose_machine_cannot_be_used_is_passed_over(write_config, machines_record):
    machines_record.remove("small")
    machines_record.remove("most")
    found = fitting(write_config, ["a"])
    assert found.places == ("here", "any")
    assert [one.place for one in found.passed_over] == ["small", "most"]
    assert all("the machines record has no machine" in one.why
               and "moxi machines add" in one.why for one in found.passed_over)


def test_a_build_no_place_fits_is_refused_with_each_place_and_its_limit(write_config):
    found = fitting(write_config, ["a", "b", "core"], places='["small", "most"]')
    assert found.places == ()
    unmet = check_places.none_fits(found, repo="proj-a", again="moxi rounds check p/r B1")
    said = unmet.reason
    for words in ("lane small", "packages_max, 2", "lane most", "holds core"):
        assert words in said
    assert "moxi rounds check p/r B1 --local" in unmet.fix


@pytest.mark.parametrize("places, takes, over", [
    (EVERY, ("here", "any"), ["small", "most"]),
    ('["any", "small"]', ("any",), ["small"]),
    ('["small", "most"]', ("here",), ["small", "most"])])
def test_a_full_check_goes_to_lanes_with_no_limit_and_here(write_config, places, takes,
                                                          over):
    found = fitting(write_config, None, places=places, full=True)
    assert found.places == takes
    assert [one.place for one in found.passed_over] == over
    assert found.note is None


def test_a_full_check_runs_here_where_its_one_lane_cannot_be_used(write_config,
                                                                 machines_record):
    machines_record.remove("any")
    assert fitting(write_config, None, places='["any"]', full=True).places == ("here",)


def test_a_project_that_sets_no_list_has_no_order(write_config):
    write_config('[projects.proj-a]\ncheck = { command = "make" }\n')
    assert check_places.order(settings.load(), "proj-a") is None
