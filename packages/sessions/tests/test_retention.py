"""`retention()`: each harness's transcript retention as set, the doctor's `retention` row and
the setup that prints it. Nothing here writes a harness's settings."""

from __future__ import annotations

import json
import os

import pytest
from conftest import write_config

from moxi import paths as core_paths
from moxi_sessions import doctor, retention as kept, setup
from moxi_sessions.api import retention


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "own-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if core_paths._WINDOWS:
        monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME", "GROK_HOME"):
        monkeypatch.delenv(name, raising=False)
    return home


def by_harness(env=None) -> dict[str, kept.Retention]:
    return {item.harness: item for item in retention(env)}


def claude_settings(home, data) -> str:
    path = home / ".claude" / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return str(path)


def codex_config(home, text: str) -> str:
    path = home / ".codex" / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_one_answer_per_harness_in_order(home):
    assert [item.harness for item in retention()] == [
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi"]
    assert "except an ended Claude Code shell's kept output tail" in kept.HEAD


# --- Claude Code ---------------------------------------------------------------------------

def test_claude_with_no_settings_file_is_thirty_days(home):
    item = by_harness()["claude"]
    assert item.file == str(home / ".claude" / "settings.json")
    assert item.key == "cleanupPeriodDays" and item.value is None and not item.warn
    assert item.lines[0] == (f"Claude Code: {item.file} doesn't exist, so cleanupPeriodDays "
                             "is not set: 30 days. Claude Code deletes transcripts older "
                             "than that.")
    assert "raise cleanupPeriodDays" in item.lines[1]


def test_claude_with_the_key_unset_is_thirty_days(home):
    claude_settings(home, {"model": "x"})
    item = by_harness()["claude"]
    assert item.value is None and not item.warn
    assert "cleanupPeriodDays is not set in" in item.lines[0]
    assert item.brief == "Claude Code: cleanupPeriodDays not set, 30 days"


def test_claude_prints_the_setting_as_set(home):
    path = claude_settings(home, {"cleanupPeriodDays": 36500})
    item = by_harness()["claude"]
    assert item.value == 36500 and not item.warn
    assert item.lines[0] == (f"Claude Code: cleanupPeriodDays is 36500 in {path}. Claude "
                             "Code deletes transcripts older than 36500 days.")


def test_claude_reads_under_claude_config_dir(home, monkeypatch, tmp_path):
    config = tmp_path / "elsewhere"
    config.mkdir()
    (config / "settings.json").write_text('{"cleanupPeriodDays": 90}', encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    item = by_harness()["claude"]
    assert item.file == str(config / "settings.json") and item.value == 90


def test_claude_reads_the_env_handed_in(home, tmp_path):
    other = tmp_path / "other-home"
    claude_settings(other, {"cleanupPeriodDays": 7})
    env = {"HOME": str(other)}
    if core_paths._WINDOWS:
        env["USERPROFILE"] = str(other)
    assert by_harness(env)["claude"].value == 7
    assert by_harness()["claude"].value is None


def test_claude_reads_a_settings_file_that_starts_with_a_byte_order_mark(home):
    path = home / ".claude" / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"cleanupPeriodDays": 45}).encode("utf-8"))
    item = by_harness()["claude"]
    assert item.value == 45 and item.reason is None and not item.warn
    assert item.brief == "Claude Code: cleanupPeriodDays 45 days"


def test_muse_reads_a_settings_file_that_starts_with_a_byte_order_mark(home, tmp_path):
    config = tmp_path / "config"
    path = config / "muse" / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xef\xbb\xbf"
                     + json.dumps({"session_retention_days": 14}).encode("utf-8"))
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(config)}
    item = kept._muse(env, system="linux")
    assert item.value == 14 and item.reason is None and not item.warn
    assert item.brief == "Muse Code: retention 14 days"


@pytest.mark.parametrize("text", ["{not json", "[1, 2]"])
def test_a_claude_file_that_does_not_parse_warns(home, text):
    claude_settings(home, text)
    item = by_harness()["claude"]
    assert item.warn and item.value is None and item.reason
    assert "is not known" in item.lines[0] and "30 days" in item.lines[0]


@pytest.mark.parametrize("value", ["30", 1.5, True])
def test_a_claude_value_that_is_not_whole_days_warns(home, value):
    claude_settings(home, {"cleanupPeriodDays": value})
    item = by_harness()["claude"]
    assert item.warn and item.value == value
    assert "not a whole number of days" in item.lines[0]


@pytest.mark.parametrize("value", [0, -5])
def test_a_claude_value_below_one_day_warns(home, capsys, value):
    path = claude_settings(home, {"cleanupPeriodDays": value})
    item = by_harness()["claude"]
    assert item.warn and item.value == value
    assert item.lines[0] == (f"Claude Code: cleanupPeriodDays is {value} in {path}, which is "
                             "below one day, so how long Claude Code keeps transcripts is "
                             "not known.")
    assert item.brief == f"Claude Code: cleanupPeriodDays is {value}, below one day"
    assert "older than" not in " ".join(item.lines)
    row = doctor.retention_row()
    assert row.state == "warn" and f"cleanupPeriodDays is {value}, below one day" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "A harness setting that decides which transcripts are kept holds a value that "
        "is not one",
        "Correct the setting the detail names in that harness's own settings file. Moxi "
        "changes no harness setting", None)
    setup.setup()
    assert f"sessions: {item.lines[0]}" in capsys.readouterr().out.splitlines()


# --- Codex ---------------------------------------------------------------------------------

def test_codex_has_no_age_limit_and_compression_unset_is_off(home):
    item = by_harness()["codex"]
    assert item.file == str(home / ".codex" / "config.toml")
    assert item.key == "features.local_thread_store_compression"
    assert item.value is None and not item.warn
    assert item.lines[0] == "Codex: no setting deletes rollouts by age."
    assert "is not set (off)" in item.lines[1]
    assert item.archive == str(home / ".codex" / "archived_sessions")
    assert item.archived == 0
    assert "holds no rollout" in item.lines[2]


def test_codex_compression_on_warns(home):
    path = codex_config(home, "[features]\nlocal_thread_store_compression = true\n")
    item = by_harness()["codex"]
    assert item.value is True and item.warn
    assert item.lines[1] == (f"Codex: features.local_thread_store_compression is on in "
                             f"{path}: Codex compresses rollouts to .jsonl.zst, which "
                             "sessions finds but can't read.")


def test_codex_compression_off(home):
    codex_config(home, 'model = "x"\n[features]\nlocal_thread_store_compression = false\n')
    item = by_harness()["codex"]
    assert item.value is False and not item.warn and "is off in" in item.lines[1]


def test_a_codex_value_that_is_not_a_switch_warns(home):
    codex_config(home, '[features]\nlocal_thread_store_compression = "yes"\n')
    item = by_harness()["codex"]
    assert item.warn and "not true or false" in item.lines[1]


def test_a_codex_config_that_does_not_parse_warns(home):
    codex_config(home, "[features\n")
    item = by_harness()["codex"]
    assert item.warn and item.reason and "cannot be parsed" in item.lines[1]


def test_codex_counts_the_archived_rollouts_under_codex_home(home, monkeypatch, tmp_path):
    codex = tmp_path / "codex"
    day = codex / "archived_sessions" / "2026" / "11" / "01"
    day.mkdir(parents=True)
    for n in range(3):
        (day / f"rollout-2026-11-01T10-00-0{n}-thread{n}.jsonl").write_text("{}\n")
    monkeypatch.setenv("CODEX_HOME", str(codex))
    item = by_harness()["codex"]
    assert item.archive == str(codex / "archived_sessions") and item.archived == 3
    assert "it holds 3 rollouts" in item.lines[2]


def test_opencode_says_no_setting_is_read(home):
    item = by_harness()["opencode"]
    assert item.file is None and not item.warn
    assert item.lines == ("OpenCode: sessions reads no retention setting for it.",)


def test_retention_writes_nothing(home):
    claude = claude_settings(home, {"cleanupPeriodDays": 5, "other": [1, 2]})
    codex = codex_config(home, "[features]\nlocal_thread_store_compression = true\n")
    before = {path: (open(path, "rb").read(), os.stat(path).st_mtime_ns)
              for path in (claude, codex)}
    listing = sorted(str(p) for p in home.rglob("*"))
    retention()
    list(doctor.rows())
    setup.setup()
    assert {path: (open(path, "rb").read(), os.stat(path).st_mtime_ns)
            for path in (claude, codex)} == before
    assert sorted(str(p) for p in home.rglob("*")) == listing


# --- the doctor row and the setup ---------------------------------------------------------

#: The retention row's sentence, words and command while Codex compresses.
COMPRESSED = (
    "Codex compresses the sessions it writes now, and Moxi cannot read a compressed "
    "session",
    "Turn features.local_thread_store_compression off in Codex's config.toml if Moxi "
    "should read new Codex sessions. Moxi changes no harness setting", None)

def test_the_doctor_row_is_ok_with_each_harness_said(home):
    claude_settings(home, {"cleanupPeriodDays": 36500})
    row = doctor.retention_row()
    assert (row.module, row.name, row.state) == ("sessions", "retention", "ok")
    assert row.detail.startswith("Claude Code: cleanupPeriodDays 36500 days; Codex: no age "
                                 "limit, compression not set (off)")
    assert row.detail.endswith("Grok Build: cleanup not set, sessions kept; "
                               "Antigravity: no setting read; Pi: no age limit")
    assert [r for r in doctor.rows() if r.name == "retention"] == [row]


def test_the_doctor_row_warns_when_codex_compresses(home):
    codex_config(home, "[features]\nlocal_thread_store_compression = true\n")
    row = doctor.retention_row()
    assert row.state == "warn" and "compression on" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == COMPRESSED


def test_the_doctor_row_warns_when_archive_settings_cannot_be_read(home, own_config):
    write_config(own_config, "[claude\n")

    row = doctor.retention_row()

    assert row.state == "warn"
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Sessions' settings cannot be read, so the archive folders of a harness "
        "are not known",
        "Show sessions' settings to see what is wrong with their file, then correct it",
        "moxi config sessions")


def test_setup_prints_every_line_and_asks_nothing(home, capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("setup asked"))
    claude_settings(home, {"cleanupPeriodDays": 36500})
    assert setup.setup() == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"sessions: {kept.HEAD}"
    expected = [f"sessions: {line}" for item in retention() for line in item.lines]
    assert out[1:1 + len(expected)] == expected
    # Cowork is off, and setup says nothing of it: the install's list has the switch.
    assert len(out) == 1 + len(expected)
    assert not any("Cowork" in line for line in out)


def test_setups_cowork_line_follows_the_switch_the_list_names(home, capsys):
    import shlex

    from moxi import choices, cli as umbrella

    def cowork():
        return [line for line in choices.listed(["sessions"]) if line.key == "cowork.enabled"]

    def said():
        capsys.readouterr()
        assert setup.setup() == 0
        return capsys.readouterr().out

    assert "Cowork" not in said()
    # The list's heading over a switch that is off: "moxi config set MODULE KEY true".
    assert umbrella.main(["config", "set", "sessions", "cowork.enabled", "true"]) == 0
    assert "sessions: Cowork pickup is on (" in said()
    [row] = cowork()
    assert row.state == "on"
    assert umbrella.main(shlex.split(row.change)[1:]) == 0
    assert "Cowork" not in said()
    assert [row.state for row in cowork()] == ["off"]


def test_the_command_of_the_cowork_line_turns_memorys_timer_on(home, capsys, monkeypatch):
    import re
    import shlex

    from moxi import cli as umbrella, config

    memory_settings = pytest.importorskip("moxi_memory.settings",
                                          reason="memory is not installed")
    # A person at their own terminal, the only one the core lets turn a timer on.
    monkeypatch.setattr("moxi.terminal.person", lambda: True)
    config.set_value("sessions", "cowork.enabled", value=True, by="test")
    capsys.readouterr()
    assert setup.setup() == 0
    line = re.search(r"enable memory's catch-up timer with: (moxi .+)$",
                     capsys.readouterr().out, re.M).group(1)
    assert memory_settings.read()["ingest.timer.enabled"] is False
    assert umbrella.main(shlex.split(line)[1:]) == 0
    assert memory_settings.read()["ingest.timer.enabled"] is True


# --- every account sessions reads -------------------------------------------------------------

@pytest.fixture
def listing(home, own_config):
    """Core accounts written with `configure`, under the test's own config."""
    from moxi_sessions import archives

    archives.forget()
    yield home
    archives.forget()


def account(account_id: str, home, *, harness: str = "claude", default: bool = False) -> dict:
    return {"id": account_id, "harness": harness, "name": account_id.title(),
            "home": str(home), "default": default}


def configure(*rows: dict) -> None:
    from moxi import config as core_config

    core_config.set_value("moxi", "accounts", list(rows), by="test")


def settings_in(config_dir, data) -> str:
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "settings.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def answers(harness: str) -> list[kept.Retention]:
    return [item for item in retention() if item.harness == harness]


def test_two_claude_config_dirs_with_different_days_are_each_said(listing):
    own, work = listing / ".claude", listing / "claude-work"
    settings_in(own, {"cleanupPeriodDays": 365})
    work_file = settings_in(work, {"model": "x"})
    configure(account("own", "default", default=True), account("work", work))
    first, second = answers("claude")
    assert first.file == str(own / "settings.json") and first.value == 365
    assert second.file == work_file and second.value is None and not second.warn
    assert first.brief == f"Claude Code ({own}): cleanupPeriodDays 365 days"
    assert second.brief == f"Claude Code ({work}): cleanupPeriodDays not set, 30 days"
    assert second.lines[0] == (f"Claude Code ({work}): cleanupPeriodDays is not set in "
                               f"{work_file}: 30 days. Claude Code deletes transcripts "
                               "older than that.")
    assert f"raise cleanupPeriodDays in {work_file}" in second.lines[1]
    row = doctor.retention_row()
    assert row.state == "ok"
    assert row.detail.startswith(f"{first.brief}; {second.brief}; Codex: no age limit")
    said = kept.lines()
    assert first.lines[0] in said and second.lines[0] in said


def test_a_config_dir_listed_twice_is_said_once(listing):
    settings_in(listing / ".claude", {"cleanupPeriodDays": 60})
    configure(account("own", listing / ".claude"))
    (item,) = answers("claude")
    assert item.brief == "Claude Code: cleanupPeriodDays 60 days"


def test_one_account_alone_reads_as_without_the_list(listing):
    settings_in(listing / ".claude", {"cleanupPeriodDays": 60})
    before = retention()
    configure(account("own", "default"))
    assert retention() == before
    assert [item.brief for item in before[:2]] == [
        "Claude Code: cleanupPeriodDays 60 days",
        "Codex: no age limit, compression not set (off), archive holds no rollout"]


def test_a_second_codex_home_is_its_own_answer(listing):
    (listing / ".codex").mkdir()
    other = listing / "codex-other"
    day = other / "archived_sessions" / "2026" / "11" / "01"
    day.mkdir(parents=True)
    (day / "rollout-2026-11-01T10-00-00-thread.jsonl").write_text("{}\n")
    (other / "config.toml").write_text("[features]\nlocal_thread_store_compression = true\n",
                                       encoding="utf-8")
    configure(account("codex-own", "default", harness="codex", default=True),
              account("codex-other", other, harness="codex"))
    first, second = answers("codex")
    assert first.archive == str(listing / ".codex" / "archived_sessions") and not first.warn
    assert second.archive == str(other / "archived_sessions") and second.archived == 1
    assert second.warn and second.brief == (f"Codex ({other}): compression on, new rollouts "
                                            "can't be read")
    assert second.lines[0] == f"Codex ({other}): no setting deletes rollouts by age."
    row = doctor.retention_row()
    assert row.state == "warn"
    assert (row.problem, row.fix_words, row.fix_command) == COMPRESSED


def test_a_missing_account_dir_says_so_and_warns(listing):
    gone = listing / "claude-gone"
    configure(account("own", "default", default=True), account("gone", gone))
    first, second = answers("claude")
    assert not first.warn and first.value is None
    assert second.warn and second.value is None
    assert second.reason == f"{gone} doesn't exist"
    assert second.lines == (f"Claude Code ({gone}): the account's folder {gone} doesn't "
                            "exist, so its setting is not known.",)
    assert second.brief == f"Claude Code ({gone}): folder doesn't exist"
    row = doctor.retention_row()
    assert row.state == "warn" and second.brief in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Moxi cannot read a harness's settings, so how long that harness keeps its "
        "transcripts is not known",
        "Check that the file or folder the detail names is there and that your account "
        "may read it", None)


def test_an_empty_account_dir_is_the_default_days_not_a_gone_one(listing):
    empty = listing / "claude-empty"
    empty.mkdir()
    configure(account("own", "default", default=True), account("empty", empty))
    second = answers("claude")[1]
    assert not second.warn and second.reason is None
    assert second.brief == f"Claude Code ({empty}): cleanupPeriodDays not set, 30 days"


def test_the_environments_own_dir_gone_says_so_without_a_warning(listing):
    work = listing / "claude-work"
    settings_in(work, {"cleanupPeriodDays": 90})
    configure(account("own", "default", default=True), account("work", work))
    first, second = answers("claude")
    assert first.brief == f"Claude Code ({listing / '.claude'}): folder doesn't exist"
    assert not first.warn and second.value == 90


def test_an_accounts_list_that_cannot_be_read_reads_as_the_environments_alone(listing):
    other = listing / "claude-other"
    settings_in(other, {"cleanupPeriodDays": 5})
    # Two rows of one harness and no default: the core refuses the setting.
    configure(account("a", listing / ".claude"), account("b", other))
    (item,) = answers("claude")
    assert item.file == str(listing / ".claude" / "settings.json")
    assert item.brief == "Claude Code: cleanupPeriodDays not set, 30 days"


def test_the_archive_dirs_are_named_once_per_harness(listing, own_config):
    from conftest import write_config

    arch = str(listing / "arch" / "claude-1")
    write_config(own_config, f'[claude]\narchives = [{json.dumps(arch)}]\n')
    work = listing / "claude-work"
    work.mkdir()
    configure(account("own", "default", default=True), account("work", work))
    first, second = answers("claude")
    assert first.archive_dirs == (arch,) and second.archive_dirs == ()
    said = kept.lines()
    assert sum(1 for line in said if "archive folder" in line and arch in line) == 1


def test_pi_says_it_deletes_no_session_by_age(home):
    item = by_harness()["pi"]
    assert item.file is None and item.key is None and not item.warn
    assert item.lines == ("Pi: no setting deletes sessions by age; Pi deletes a session "
                          "only when you delete it in its session picker.",)
    assert item.brief == "Pi: no age limit"
