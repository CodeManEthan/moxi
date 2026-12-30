"""memory's config: the keys and their defaults, the checks the schema can't make, a read
at each use, and the folders memory keeps its files in."""

from pathlib import Path

import pytest
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_memory import module, settings


def write_config(text):
    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


#: Every retired key, with a word its pointer names.
RETIRED = {
    "subconscious.scope": "recall.scope",
    "subconscious.max_points": "recall.max_points",
    "subconscious.prefetch_hits": "recall.prefetch_hits",
    "subconscious.chat.enabled": "recall.chat.enabled",
    "subconscious.chat.running_max": "recall.chat.running_max",
    "subconscious.chat.drop_after_s": "recall.chat.drop_after_s",
    "subconscious.chat.model": "[defaults.child.chat-recall]",
    "subconscious.trigger": 'trigger_prompts = "own-and-deliveries"',
    "subconscious.limit_s": "run_limit_s",
    "subconscious.max_tools": "run_limit_calls",
    "subconscious.max_rounds": "one checked report",
    "subconscious.on_demand_per_prompt": "TOPIC, and no cap counts its asks",
    "subconscious.fork_commands": "tool_limit_list",
}


def test_every_key_has_its_default():
    read = settings.read()
    assert read["harnesses"] == ["claude", "codex", "opencode", "pi", "grok",
                                 "muse", "antigravity", "chat", "copilot"]
    assert read["index.include_subagents"] is False
    assert read["index.tail_chars"] == 1000
    assert read["redact.sets"] == ["credentials", "broad"]
    assert read["export.dirs"] == {}
    assert read["export.sets"] == ["credentials", "broad", "private-names"]
    assert read["import.from"] is None
    assert read["weigh.glue"] is None
    assert read["prompt_note.enabled"] is False
    assert read["prompt_note.identities"] == []
    assert read["prompt_note.wait_ms"] == 800
    assert read["reminder.enabled"] is True
    assert read["ingest.old_sessions"] is True
    assert read["ingest.timer.enabled"] is False
    assert read["guard.snapshot_read"] is True
    assert read["recall.scope"] == "project-first"
    assert read["recall.max_points"] == 5
    assert read["recall.prefetch_hits"] == 8
    assert read["recall.chat.enabled"] is False
    assert read["recall.chat.running_max"] == 2
    assert read["recall.chat.drop_after_s"] == 900
    for gone in RETIRED:
        assert gone not in read


def test_every_key_is_read_at_its_use_and_none_from_the_env():
    schema = settings.schema()
    keys = [key for key in schema.keys.values()]
    live = [key for key in keys if key.retired is None]
    retired = [key for key in keys if key.retired is not None]
    assert {key.name for key in live} == {
        "export.dirs",
        "export.sets",
        "guard.snapshot_read",
        "harnesses",
        "import.from",
        "index.include_subagents",
        "index.tail_chars",
        "ingest.old_sessions",
        "ingest.timer.enabled",
        "prompt_note.enabled",
        "prompt_note.identities",
        "prompt_note.wait_ms",
        "recall.chat.drop_after_s",
        "recall.chat.enabled",
        "recall.chat.running_max",
        "recall.max_points",
        "recall.prefetch_hits",
        "recall.scope",
        "redact.sets",
        "reminder.enabled",
        "snapshot.exclude_notes",
        "snapshot.flag_share",
        "snapshot.marker_files",
        "snapshot.marker_min_words",
        "snapshot.near_hours",
        "snapshot.notes_dirs",
        "snapshot.repo_dirs",
        "snapshot.review_days",
        "snapshot.review_shown",
        "weigh.glue",
    }
    assert {key.name for key in retired} == set(RETIRED)
    assert all(key.read == "use" and key.env is None for key in live)
    assert set(module.INTERNAL_ENV) == set(module.SESSION_ENV) == {
        "MOXI_MEMORY_SNAPSHOT", "MOXI_MEMORY_SNAPSHOT_SANDBOXED"}


def test_an_edit_takes_effect_at_the_next_read():
    assert settings.read()["reminder.enabled"] is True
    write_config("[reminder]\nenabled = false\n[index]\ntail_chars = 200\n")
    read = settings.read()
    assert read["reminder.enabled"] is False and read["index.tail_chars"] == 200


@pytest.mark.parametrize("text, key", [
    ('harnesses = ["claude", "gemini"]\n', "harnesses"),
    ("[index]\ntail_chars = 0\n", "index.tail_chars"),
    ("[redact]\nsets = []\n", "redact.sets"),
    ('[redact]\nsets = [" "]\n', "redact.sets"),
    ("[export]\nsets = []\n", "export.sets"),
    ('[export.dirs]\n"relative/root" = "/home/you/out"\n', "export.dirs"),
    ('[export.dirs]\n"~/api" = "out"\n', "export.dirs"),
    ("[recall]\nmax_points = 0\n", "recall.max_points"),
    ("[recall]\nprefetch_hits = -1\n", "recall.prefetch_hits"),
    ('[recall]\nscope = "near"\n', "recall.scope"),
    ("[recall.chat]\nrunning_max = 0\n", "recall.chat.running_max"),
    ("[recall.chat]\nrunning_max = 6\n", "recall.chat.running_max"),
    ("[recall.chat]\ndrop_after_s = 59\n", "recall.chat.drop_after_s"),
    ("[recall.chat]\ndrop_after_s = 86401\n", "recall.chat.drop_after_s"),
    ("[prompt_note]\nwait_ms = 99\n", "prompt_note.wait_ms"),
    ("[prompt_note]\nwait_ms = 1501\n", "prompt_note.wait_ms"),
    ('[snapshot]\nmarker_files = ["prompts.md"]\n', "snapshot.marker_files"),
    ('[snapshot]\nnotes_dirs = ["notes"]\n', "snapshot.notes_dirs"),
    ('[snapshot]\nrepo_dirs = ["repo"]\n', "snapshot.repo_dirs"),
    ("[snapshot]\nmarker_min_words = 0\n", "snapshot.marker_min_words"),
    ("[snapshot]\nnear_hours = 0\n", "snapshot.near_hours"),
    ("[snapshot]\nflag_share = 0.0\n", "snapshot.flag_share"),
    ("[snapshot]\nflag_share = 1.5\n", "snapshot.flag_share"),
    ("[snapshot]\nreview_days = 0\n", "snapshot.review_days"),
    ("[snapshot]\nreview_shown = 0\n", "snapshot.review_shown"),
])
def test_the_check_refuses_what_memory_cant_use(text, key):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(text)
    assert caught.value.key == key
    write_config(text)
    with pytest.raises(ConfigError):
        settings.read()


def test_the_check_takes_a_good_file():
    settings.check_text('harnesses = ["codex"]\n[reminder]\nenabled = false\n[index]\ninclude_subagents = true\n')


@pytest.mark.parametrize("running_max, drop_after_s", [(1, 60), (5, 86400)])
def test_the_check_takes_the_chat_recalls_counts_at_their_ends(running_max, drop_after_s):
    settings.check_text(f"[recall.chat]\nrunning_max = {running_max}\n"
                        f"drop_after_s = {drop_after_s}\n")


@pytest.mark.parametrize("wait_ms", [100, 1500])
def test_the_check_takes_the_prompt_note_wait_at_its_ends(wait_ms):
    settings.check_text(f"[prompt_note]\nwait_ms = {wait_ms}\n")


def test_the_dirs_are_the_cores_for_memory():
    layout = Layout("memory")
    assert settings.state_dir() == layout.state_dir()
    assert settings.cache_dir() == layout.cache_dir()
    env = {"MOXI_HOME": "/somewhere"}
    assert settings.state_dir(env) == Path("/somewhere/state/memory")
    assert settings.cache_dir(env) == Path("/somewhere/cache/memory")


@pytest.mark.parametrize("key", sorted(RETIRED))
def test_a_retired_key_is_refused_with_what_to_set_instead(key):
    table, name = key.rsplit(".", 1)
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f"[{table}]\n{name} = 1\n")
    assert caught.value.key == key and caught.value.problem == "is retired"
    assert RETIRED[key] in caught.value.fix


def test_the_announcement_names_the_schema_and_its_check():
    assert module.SETTINGS == "settings.toml"
    assert module.CONFIG_CHECK == "moxi_memory.settings:check_text"
    assert set(module.OPTIONAL) == {"comms", "launcher", "connector", "secrets",
                                     "notes", "projects", "repo"}
