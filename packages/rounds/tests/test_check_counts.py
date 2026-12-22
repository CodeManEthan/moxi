"""What a green of the project's whole check counts for: what a run's record says of its
place and of the words it was declared with, and the one rule every reader of the check
goes by."""

from __future__ import annotations

import pytest

from moxi_rounds import checking
from moxi_rounds import settings as own


# -- what a record says ------------------------------------------------------------------

@pytest.mark.parametrize("run, place", [
    ({}, "here"),
    ({"by": "cloud"}, "cloud"),
    ({"by": "ci"}, "ci"),
    ({"lane": "far"}, "far"),
    ({"place": "far", "lane": "far"}, "far"),
    ({"place": "here"}, "here"),
])
def test_a_record_without_a_place_is_read_by_its_lane_and_who_ran_it(run, place):
    assert checking.place_of(run) == place


def test_the_words_as_written_keep_every_placeholder_and_figure(write_config):
    def words(land: str, *, full: bool = False) -> list[str] | None:
        write_config(f'[projects.proj-a]\nland = "{land}"\ncheck = {{ '
                     'command = "make {root} -j{workers}", scoped = "make {base}", '
                     'workers = 3 }\n')
        return checking.as_written(own.load(), "proj-a", full=full)

    assert words("queue") == ["make", "{base}"]
    assert words("queue", full=True) == ["make", "{root}", "-j{workers}"]
    assert words("finish") == ["make", "{root}", "-j{workers}"]
    write_config("[projects.proj-a]\n")
    assert checking.as_written(own.load(), "proj-a") is None
