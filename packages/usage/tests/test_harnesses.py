"""The harnesses usage reads are named once (`moxi_usage.harnesses`), and every list of
them in usage, the web page's copy included, is one of those two."""

import json
import re
from pathlib import Path

import pytest

from moxi.config import check_text
from moxi_usage import (accounts, cli, context, harnesses, index, limits, mark, page, reports,
                        settings, stop, windows)
from moxi_usage.connector import answer

WEB = Path(__file__).parents[1] / "web" / "src" / "harnesses.ts"


def test_the_lists_name_the_harnesses_usage_has_readers_for():
    assert harnesses.SESSIONS == ("claude", "codex", "opencode", "muse", "grok",
                                  "antigravity", "pi", "copilot")
    assert harnesses.LIMITS == ("claude", "codex", "muse", "grok", "antigravity")


def test_every_list_in_usage_is_one_of_the_two():
    for sessions in (reports.HARNESSES, context.HARNESSES, page.HARNESSES,
                     answer.SESSION_HARNESSES):
        assert sessions is harnesses.SESSIONS
    for limit_harnesses in (page.LIMIT_HARNESSES, answer.HARNESSES, limits.HARNESSES):
        assert limit_harnesses is harnesses.LIMITS


def test_the_index_and_the_limit_windows_read_the_same_harnesses():
    """The index has a live lane for each harness whose sessions usage reads, and each
    harness whose limits it reads has a main limit."""
    assert tuple(index.RANKS) == harnesses.SESSIONS
    assert tuple(windows.MAIN_LIMIT) == harnesses.LIMITS


def test_the_lanes_rank_in_the_list_order_and_every_archive_after_them():
    """The live lanes rank in the list order, the cloud lane after them and every
    archive after the cloud lane."""
    assert list(index.RANKS.values()) == list(range(len(harnesses.SESSIONS)))
    assert index.CLOUD_RANK == len(harnesses.SESSIONS) == 8
    assert index.ARCHIVE_RANK == index.CLOUD_RANK + 1 == 9


def test_every_session_harness_has_an_account_home_and_a_display_name(tmp_path):
    """A configured account's home gives each session harness's root, and the page's
    status answer names each one."""
    env = {"HOME": str(tmp_path)}
    for name in harnesses.SESSIONS:
        text = (f'[[usage_account]]\nid = "a"\nname = "A"\nharness = "{name}"\n'
                f'home = {json.dumps(str(tmp_path / name))}\n')
        (account,) = accounts.configured(check_text("usage", settings.schema(), text),
                                         env=env)
        assert account.harness == name
    assert set(page.STATUS["harness_names"].items) == set(harnesses.SESSIONS)


@pytest.mark.parametrize(("argv", "names"), [
    (["limits"], harnesses.LIMITS),
    (["context"], harnesses.SESSIONS),
    (["marks"], harnesses.SESSIONS),
    (["restart-point"], harnesses.SESSIONS),
    (["daily"], harnesses.SESSIONS),
    (["terms"], harnesses.SESSIONS),
    (["requests"], harnesses.SESSIONS),
])
def test_the_clis_harness_choices(argv, names, capsys):
    with pytest.raises(SystemExit) as exited:
        cli.main([*argv, "--harness", "not-a-harness"])
    assert exited.value.code == 2
    # Python versions differ on whether argparse quotes each choice here.
    err = capsys.readouterr().err
    quoted = ", ".join(f"'{name}'" for name in names)
    plain = ", ".join(names)
    assert (f"invalid choice: 'not-a-harness' (choose from {quoted})" in err
            or f"invalid choice: 'not-a-harness' (choose from {plain})" in err), err


def test_the_latches_take_each_session_harness_and_no_other(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    for name in harnesses.SESSIONS:
        assert stop.latch_file(name, "s-1", env).name == f"{name}-s-1.json"
        assert mark.state_file(name, "s-1", env).name == f"{name}-s-1.json"
    assert stop.latch_file("not-a-harness", "s-1", env) is None
    assert mark.state_file("not-a-harness", "s-1", env) is None


def test_the_web_pages_copy_matches():
    """The page's web code keeps its own copy of the two lists, in `harnesses.ts`."""
    text = WEB.read_text(encoding="utf-8")

    def listed(name: str) -> tuple[str, ...]:
        found = re.search(rf"export const {name}: readonly string\[\] = (\[[^\]]*\]);", text)
        assert found, name
        return tuple(json.loads(found.group(1)))

    assert listed("SESSION_HARNESSES") == harnesses.SESSIONS
    assert listed("LIMIT_HARNESSES") == harnesses.LIMITS
