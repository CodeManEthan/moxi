"""A project's `check_places`: which places fit a build's whole check, in the project's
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


# -- the cloud among the places ------------------------------------------------------------


#: The same three lanes in a project whose builds are checked in the cloud.
CLOUD_PROJECT = PROJECT.replace(
    "[projects.proj-a]\n",
    '[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
    'cloud_check = { start = "the-task", packages_max = 3, not_packages = ["web"] }\n', 1)


def fitting_cloud(write_config, packages, *, places: str = '["cloud", "any", "here"]',
                  **more) -> check_places.Fitting:
    write_config(CLOUD_PROJECT % places)
    return check_places.fitting(settings.load(), "proj-a", packages, **more)


@pytest.mark.parametrize("packages, places, why", [
    (["a", "b", "c"], ("cloud", "any", "here"), None),
    (["a", "b", "c", "d"], ("any", "here"), "cloud_check.packages_max, 3"),
    (["web"], ("any", "here"), "holds web, which cloud_check.not_packages names"),
    ([], ("any", "here"), "holds no package")])
def test_the_clouds_own_limits_send_a_build_to_the_next_place(write_config, packages, places,
                                                              why):
    found = fitting_cloud(write_config, packages)
    assert found.places == places
    assert found.lanes == ("any",)
    assert [one.place for one in found.passed_over] == ([] if why is None else ["cloud"])
    if why is not None:
        assert why in found.passed_over[0].why


def test_the_cloud_keeps_its_position_in_the_order_and_is_named(write_config):
    found = fitting_cloud(write_config, ["a"], places='["here", "cloud", "any"]')
    assert found.places == ("here", "cloud", "any")
    assert found.lines() == ["the places this check may run on, in order: this machine, "
                             "the cloud, lane any"]


@pytest.mark.parametrize("why", [None, "it exited 2"])
def test_a_check_with_no_pick_to_read_fits_the_cloud_and_says_so(write_config, why):
    found = fitting_cloud(write_config, None, pick_failed=why)
    assert found.places == ("cloud", "any", "here")
    assert (why or "package limits of the cloud") in found.note


def test_a_pick_of_no_package_runs_here_where_the_list_names_no_machine(write_config):
    found = fitting_cloud(write_config, [], places='["cloud"]')
    assert found.places == ("here",)
    assert [one.place for one in found.passed_over] == ["cloud"]


def test_a_build_too_wide_for_a_list_of_the_cloud_alone_is_refused(write_config):
    found = fitting_cloud(write_config, ["a", "b", "c", "d"], places='["cloud"]')
    assert found.places == ()
    unmet = check_places.none_fits(found, repo="proj-a", again="moxi rounds check p/r B1")
    assert "the cloud: this build's pick holds 4 packages" in unmet.reason


@pytest.mark.parametrize("places, takes", [
    ('["cloud", "any", "here"]', ("any", "here")), ('["cloud", "small"]', ("here",)),
    ('["cloud"]', ("here",))])
def test_a_full_check_never_goes_to_the_cloud(write_config, places, takes):
    found = fitting_cloud(write_config, None, places=places, full=True)
    assert found.places == takes
    assert "cloud" in [one.place for one in found.passed_over]


def test_the_cloud_is_no_place_of_a_ticket_in_a_machines_line():
    one = check_places.Choice(check_places.Fitting(("cloud", "a", "here")))
    assert one.takes(0.0) == ("a",)
    one.said("a", "busy")
    assert one.takes(0.0) == ("a", "here")


# -- a check's way through its places ------------------------------------------------------


def choice(*places: str) -> check_places.Choice:
    return check_places.Choice(check_places.Fitting(places))


def test_this_machine_counts_once_every_lane_ahead_of_it_has_had_its_say():
    one = choice("a", "b", "here", "c")
    assert one.takes(0.0) == ("a", "b", "c")
    one.said("a", "busy")
    assert one.takes(0.0) == ("a", "b", "c")
    one.said("b", "it can't be reached")
    assert one.takes(0.0) == ("a", "b", "here", "c")


def test_a_lane_that_was_asked_again_holds_this_machine_back_no_more():
    one = choice("a", "here")
    one.said("a", "busy")
    one.asked("a", 100.0)
    one.lost("a", "the count was full")
    assert one.takes(0.0) == ("a", "here")


def test_a_silent_lane_has_until_its_first_asking_s_time():
    one = choice("a", "here")
    one.asked("a", 70.0)
    one.asked("a", 100.0)
    one.lost("a", "it had a place while the queue's command count was full")
    assert one.takes(69.0) == ("a",)
    assert one.takes(70.0) == ("a", "here")


def test_a_lane_whose_ask_ended_early_has_its_time_anew_and_one_that_was_heard_does_not():
    one = choice("a", "here")
    one.asked("a", 70.0)
    one.asks_ended(50.0)
    assert one.takes(80.0) == ("a",)
    one.asked("a", 150.0)
    assert one.takes(149.0) == ("a",)
    one.asks_ended(150.0)
    assert one.takes(150.0) == ("a", "here")
    heard = choice("a", "here")
    heard.asked("a", 70.0)
    heard.said("a", "busy")
    heard.asks_ended(50.0)
    assert heard.takes(50.0) == ("a", "here")


def test_the_places_ahead_of_the_cloud_are_told_of_an_ask_that_ended():
    one = choice("a", "here", "cloud")
    ahead = one.before_cloud()
    one.asked("a", 70.0)
    one.asks_ended(50.0)
    assert one.takes(80.0) == ahead.takes(80.0) == ("a",)


def test_a_lane_whose_ask_ended_early_has_its_time_to_be_reached_anew():
    one = choice("a", "b", "cloud")
    one.go_by({"cloud": [{"cause": "lost"}]})
    assert one.once_cut == {"cloud"}
    one.tried("a", 70.0)
    one.tried("b", 40.0)
    one.asks_ended(50.0)
    # a's time had not run out as the ask ended; b was out of reach by then.
    assert one.cloud_waits(5000.0)
    one.tried("a", 5030.0)
    one.tried("b", 5030.0)
    assert one.cloud_waits(5029.0) and not one.cloud_waits(5030.0)


def test_a_dropped_lane_is_a_place_no_more():
    one = choice("a", "here")
    one.drop("a", "not ready")
    assert one.takes(0.0) == ("here",)
    only = choice("a")
    only.drop("a", "not ready")
    assert only.takes(0.0) == ()


def test_the_places_passed_over_are_those_that_gave_a_reason_but_the_one_chosen():
    fits = check_places.Fitting(("a", "here", "b"),
                                (check_places.PassedOver("big", "too many packages"),))
    one = check_places.Choice(fits)
    one.said("here", "held")
    one.said("a", "busy")
    assert [found.field() for found in one.passed_over("here")] == [
        {"place": "big", "why": "too many packages"}, {"place": "a", "why": "busy"}]
    assert one.words() == ("lane big: too many packages; lane a: busy; "
                           "this machine: held")


def test_this_machine_is_tried_first_only_ahead_of_the_lanes_named_after_it():
    one = choice("a", "here", "b")
    assert [one.is_here_before(lane) for lane in ("a", "b")] == [False, True]
    assert not choice("a").is_here_before("a")
