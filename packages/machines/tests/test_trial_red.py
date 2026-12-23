"""A trial of the check itself: the second test here must fail, so this file never lands."""


def test_the_trial_file_is_collected():
    assert 1 + 1 == 2


def test_this_one_must_fail():
    assert 1 + 1 == 3, "planted: a whole check of this branch must read red"
