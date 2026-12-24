"""The profile-open guard on `sh` shell calls: each refusal beside work it lets run."""

from __future__ import annotations

import json
import shlex
import sys

import pytest

from moxi_browsers import guard, lock

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="sh paths; Windows is test_guard_powershell's")


def config(g):
    return str(g.places.config_file)


def state(g):
    return str(g.places.state_dir)


# --- the declaration and the contract at turns' boundary ------------------------------------

def test_the_rows_name_each_harness_s_actual_tool_names():
    assert guard.CALLS["claude"][:5] == ("Bash", "Edit", "MultiEdit", "NotebookEdit", "Write")
    assert "Bash" in guard.CALLS["codex"] and "apply_patch" in guard.CALLS["codex"]
    assert "Write" not in guard.CALLS["codex"] and "Edit" not in guard.CALLS["codex"]
    assert {"bash", "write", "edit"} <= set(guard.CALLS["opencode"])
    assert {"bash", "powershell", "write", "edit"} <= set(guard.CALLS["pi"])
    assert set(guard.CALLS) == set(guard.COVERED)


def test_turns_loads_the_guard_without_a_problem():
    import importlib

    guards = importlib.import_module("moxi_browsers.guards")
    turns = importlib.import_module("moxi_turns.guards")
    (one,) = guards.GUARDS
    assert one.problems() == []
    assert set(guards.DECLARED_CALLS) <= set(turns.HARNESSES)
    assert guards.SETTING_KEYS["profile-open"][4] == guard.SWITCH
    assert one.deadline() == 2000 and one.deadline_ms > guard.WALK_S * 1000


def test_another_harness_s_calls_are_not_judged(guarded):
    assert guarded(f"rm {config(guarded)}", harness="grok", tool="run_terminal_command") is None


# --- G6: browsers' config and state ---------------------------------------------------------

def test_a_change_to_the_config_file_is_refused_and_a_read_passes(guarded):
    reason = guarded(f"rm {config(guarded)}")
    assert reason and "config file" in reason and "moxi browsers" in reason
    assert guarded(f"sed -i s/a/b/ {config(guarded)}")
    assert guarded(f"python3 my_script.py {config(guarded)}")
    assert guarded(f"cat {config(guarded)}") is None
    assert guarded(f"rg profile {state(guarded)}") is None
    assert guarded(f"sed -n 1,5p {config(guarded)}") is None


def test_a_write_redirect_into_state_is_refused_whatever_the_command(guarded):
    assert guarded(f"echo x > {state(guarded)}/locks/work.json")
    assert guarded(f"cat a >> {config(guarded)}")
    assert guarded(f"echo x > {guarded.home}/notes.txt") is None


def test_a_write_tool_into_state_is_refused(guarded):
    assert guarded(tool="Write", file_path=config(guarded), content="x")
    assert guarded(tool="Edit", file_path=f"{state(guarded)}/audit.jsonl", old_string="a",
                   new_string="b")
    assert guarded(tool="Write", file_path=str(guarded.home / "work" / "a.txt"),
                   content="x") is None
    patch = f"*** Begin Patch\n*** Add File: {config(guarded)}\n+x\n*** End Patch\n"
    assert guarded(harness="codex", tool="apply_patch", command=patch)
    assert guarded(harness="pi", tool="write", path=config(guarded), content="x")
    assert guarded(harness="opencode", tool="write", filePath=config(guarded), content="x")


def test_moxi_config_set_browsers_is_refused(guarded):
    assert "moxi config set browsers" in guarded("moxi config set browsers guard.profile_open false")
    assert guarded("moxi config set comms x y") is None


def test_an_agent_s_person_act_passes_to_the_verb(guarded):
    for verb in ("add work --dir /tmp/x --engine chrome --site a.com", "retire work",
                 "clear work", "close work", "open work https://example.com"):
        assert guarded(f"moxi browsers {verb}") is None, verb


def test_a_browsers_call_behind_a_loader_or_a_wrapper_is_refused(guarded):
    for command in ("PYTHONPATH=/tmp/x moxi browsers open work",
                    "env LD_PRELOAD=/tmp/x.so moxi browsers open work",
                    "PYTHONUSERBASE=/tmp/u moxi browsers list",
                    "DYLD_INSERT_LIBRARIES=/tmp/x moxi browsers list",
                    "export PYTHONSTARTUP=/tmp/s.py; moxi browsers list",
                    "bwrap --bind / / moxi browsers open work",
                    "unshare -r moxi browsers open work"):
        assert "loads code" in (guarded(command) or "") or "load code" in (guarded(command) or ""), command
    assert guarded("PYTHONPATH=src pytest tests") is None


def test_a_browsers_verb_s_redirect_is_judged_on_its_own(guarded):
    assert guarded(f"moxi browsers list > {config(guarded)}")


def test_inline_code_naming_state_is_refused_and_one_built_from_home_passes(guarded):
    assert guarded(f"python3 -c 'import os; os.remove(\"{config(guarded)}\")'")
    tilde = "~/" + guarded.places.config_file.relative_to(guarded.home).as_posix()
    assert guarded(f"node -e 'require(\"fs\").rmSync(\"{tilde}\")'")
    assert guarded("python3 -c 'import os,sys; os.remove(sys.argv[1])' ~") is None
    assert guarded("python3 -c 'print(1)'") is None


# --- folders above state ---------------------------------------------------------------------

def test_a_recursive_removal_above_state_is_refused_and_ordinary_home_work_passes(guarded):
    home = guarded.home
    assert guarded(f"rm -rf {home}")
    assert guarded("rm -rf ~/.config")
    assert guarded("rm -rf ~/.c*")
    assert guarded(f"rm -rf {home}/project") is None
    assert guarded("rm -rf ~/*"), "the registered store is under the home folder here"
    assert guarded("rm -rf ~/work/*") is None
    assert guarded(f"ls {home}") is None
    assert guarded(f"make -C {home}") is None
    assert guarded(f"rm {home}/notes.txt") is None


def test_copy_and_move_destinations_join_each_source_s_name(guarded):
    home = guarded.home
    (home / "work" / "moxi").mkdir(parents=True)
    assert guarded(f"cp -r {home}/work/moxi {home}/.config/")
    assert guarded(f"mv notes.txt {home}/") is None
    assert guarded(f"cp -r project {home}/") is None
    assert guarded(f"mv {home}/.config /tmp/old-config")


def test_a_source_with_no_name_reaches_the_whole_destination(guarded):
    home = guarded.home
    assert guarded(f"rsync -a src/ {home}/")
    assert guarded(f"cp -r src/. {home}/.config")
    assert guarded(f"cp -r src/* {home}/.config/")
    assert guarded(f"rsync -a src {home}/") is None
    assert guarded(f"rsync -a --delete src/ {home}/.config/")


def test_xargs_copies_reach_the_whole_destination(guarded):
    assert guarded(f"ls | xargs cp -t {guarded.home}/.config")
    assert guarded(f"ls | xargs cp -t {guarded.home}/out") is None


def test_filtered_deletion_is_refused_when_its_filter_can_match(guarded):
    home = guarded.home
    assert guarded(f"find {home} -name '*.pyc' -o -type f -delete")
    assert guarded(f"find {home} ! -name '*.pyc' -type f -delete")
    assert guarded(f"find {home} -type f -delete")
    assert guarded(f"find {home} -path '*moxi*' -delete")
    assert guarded(f"find {home} -name 'config.*' -delete")
    assert guarded(f"find {home} -name '*.pyc' -delete") is None
    assert guarded(f"find {home} -name config.toml") is None


def test_find_exec_and_xargs_removal_are_read_as_the_removal(guarded):
    home = guarded.home
    assert guarded("find ~/.config/moxi -type f -exec rm {} +")
    assert guarded(f"find {home} -type f | xargs rm -f")
    assert guarded(f"find {home} -name '*.pyc' | xargs rm -f") is None
    assert guarded(f"find {home} -name '*.log' -exec cat {{}} +") is None


def test_xargs_removal_fed_by_another_command_takes_its_paths(guarded):
    assert guarded(f"echo {config(guarded)} | xargs rm")
    assert guarded(f"echo {guarded.home}/a.txt | xargs rm") is None


def test_archive_extraction_above_state_is_a_named_miss(guarded):
    assert guarded(f"tar xf b.tar -C {guarded.home}") is None
    assert guarded(f"tar xf b.tar -C {state(guarded)}")


# --- G1 and G2: engines and drivers ------------------------------------------------------------

def test_an_engine_launch_on_a_registered_store_is_refused(guarded):
    store = guarded.store
    assert "moxi browsers open work" in guarded(f"google-chrome --user-data-dir={store}")
    assert guarded(f"/opt/google/chrome/chrome --user-data-dir {store} https://example.com")
    assert guarded(f"chromium --user-data-dir={store}/Default")
    assert guarded("google-chrome --user-data-dir=/tmp/throwaway") is None


def test_switch_words_in_text_pass(guarded):
    store = guarded.store
    assert guarded(f"rg -- --user-data-dir={store} .") is None
    assert guarded("rg -- --remote-debugging-port .") is None
    assert guarded(f"git commit -m 'use --user-data-dir={store}'") is None


def test_a_driver_on_a_registered_store_or_its_config_is_refused(guarded, tmp_path):
    store = guarded.store
    assert guarded(f"playwright-cli open --profile {store}")
    assert guarded(f"npx playwright open --user-data-dir={store}")
    named = tmp_path / "cli.json"
    named.write_text(json.dumps({"browser": {"userDataDir": str(store)}}), encoding="utf-8")
    assert guarded(f"playwright-cli open --config {named}")
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"browser": {"userDataDir": "./throwaway"}}), encoding="utf-8")
    assert guarded(f"playwright-cli open --config {other}") is None
    assert guarded("playwright-cli open https://example.com") is None


def _live(g, *, session):
    """Writes an open record for `work` with a live endpoint at port 9333."""
    from moxi.proc import ProcId

    from moxi_browsers import records

    record = records.OpenRecord(
        profile="work", generation="g1", phase="live", command=ProcId(1, 1.0),
        owner=records.Owner(kind="agent", session=session, harness="claude",
                            session_proc=ProcId(2, 2.0)),
        opened_at="2026-12-23T00:00:00Z", live_at="2026-12-23T00:00:01Z",
        endpoint="ws://127.0.0.1:9333/devtools/browser/x")
    lock.record_path(g.places, "work").parent.mkdir(parents=True, exist_ok=True)
    lock.record_path(g.places, "work").write_text(json.dumps(record.to_dict()),
                                                  encoding="utf-8")


def test_an_attach_to_another_session_s_endpoint_is_refused_and_the_holder_s_passes(guarded):
    _live(guarded, session="s-other")
    assert "session s-other" in guarded("playwright-cli attach --cdp http://127.0.0.1:9333")
    assert guarded("playwright-cli attach --cdp http://127.0.0.1:9444") is None
    _live(guarded, session="s-1")
    assert guarded("playwright-cli attach --cdp http://127.0.0.1:9333") is None


def test_a_holder_s_goto_is_checked_against_the_lists_and_its_sites(guarded):
    _live(guarded, session="s-1")
    cdp = "--cdp http://127.0.0.1:9333"
    assert guarded(f"playwright-cli goto https://example.com/page {cdp}") is None
    assert "deny list" in guarded(f"playwright-cli goto https://mail.google.com/ {cdp}")
    assert "outside profile work's sites" in guarded(
        f"playwright-cli goto https://other.test/ {cdp}")


# --- G4: copies of signed-in stores ---------------------------------------------------------------

def test_a_copy_of_a_signed_in_store_is_refused(guarded, make_store):
    from moxi_browsers import engines

    own = engines.own_stores(guarded.places)[0][1]
    make_store(own, {"Default": ["111"]})
    assert "never copied" in guarded(f"cp -r {shlex.quote(str(own))} /tmp/copy")
    assert guarded(f"tar czf /tmp/b.tgz {shlex.quote(str(own.parent))}")
    assert guarded(f"rsync -a {guarded.store}/ /tmp/s/")
    assert guarded(f"cp -r {guarded.home}/project /tmp/p") is None
    assert guarded(f"tar czf /tmp/b.tgz {guarded.home}/project") is None


def test_a_signed_in_store_no_profile_registers_is_protected_too(guarded, make_store):
    from moxi_browsers import engines

    own = engines.own_stores(guarded.places)[0][1]
    loose = make_store(own.parent / "copy", {"Default": ["5"]})
    assert [store for store, _ in guard.signed_in_stores(
        guarded.places, __import__("moxi_browsers.settings").settings.read_at(guarded.places)
    )] == [loose]
    assert guarded(f"cp -r {shlex.quote(str(loose))} /tmp/copy")


# --- shell input after the first call ------------------------------------------------------------

def test_every_call_of_a_session_is_judged_alike(guarded):
    for _ in range(3):
        assert guarded("ls") is None
        assert guarded(f"rm {config(guarded)}")


def test_a_codex_word_list_is_read_as_sh(guarded):
    assert guarded(["bash", "-lc", f"rm -rf {state(guarded)}"], harness="codex")
    assert guarded(["bash", "-lc", "ls"], harness="codex") is None


def test_a_script_handed_to_a_shell_is_read(guarded):
    assert guarded(f"bash -c 'rm -rf {state(guarded)}'")
    assert guarded("X=~/.config; rm -rf $X")


# --- removing finds, every protected place below them -------------------------------------------

def _one_name_per_place(g):
    """A file in each kind of protected place, each named as no other place names one:
    `{name: the place's path}`."""
    places = g.places
    places.state_dir.mkdir(parents=True, exist_ok=True)
    (places.state_dir / "audit.jsonl").write_text("{}\n", encoding="utf-8")
    places.data_dir.mkdir(parents=True, exist_ok=True)
    (places.data_dir / "history.db").write_text("x", encoding="utf-8")
    return {places.config_file.name: places.config_file, "audit.jsonl": places.state_dir,
            "history.db": places.data_dir, "Preferences": g.store, "Local State": g.store}


def test_a_filtered_find_is_tested_against_every_protected_place_below_it(guarded):
    home = guarded.home
    for name, place in _one_name_per_place(guarded).items():
        reason = guarded(f"find {shlex.quote(str(home))} -name {shlex.quote(name)} -delete")
        assert reason and str(place) in reason, name
        assert guarded(f"find {shlex.quote(str(home))} -type f -name {shlex.quote(name)} "
                       "-exec rm {} +"), name
    assert guarded(f"find {home} -name '*.jsonl' -delete")
    assert guarded(f"find {home} -name '*.pyc' -delete") is None
    assert guarded(f"find {home}/work -name audit.jsonl -delete") is None


def test_a_removing_action_before_a_name_filter_removes_all_it_reaches(guarded):
    home = guarded.home
    assert guarded(f"find {home} -delete -name '*.pyc'")
    assert guarded(f"find {home} -type f -exec rm {{}} \\; -name '*.pyc'")
    assert guarded(f"find {home} -exec rm -f {{}} + -name '*.pyc'")
    assert guarded(f"find {home} -name '*.pyc' -exec rm {{}} \\;") is None
    assert guarded(f"find {home} -exec cat {{}} \\; -name '*.pyc' -delete") is None
    assert guarded(f"find {home} -name '*.pyc' -delete -print") is None


def test_a_store_of_many_files_is_walked_whole_within_the_call_s_limits(guarded,
                                                                         monkeypatch):
    home = guarded.home
    cache = guarded.store / "Default" / "Cache"
    cache.mkdir()
    for k in range(2100):
        (cache / f"f_{k:05d}").write_bytes(b"")
    assert guarded(f"find {home} -name '*.pyc' -delete") is None
    assert "registered browser store" in guarded(f"find {home} -name f_02050 -delete")
    monkeypatch.setattr(guard, "WALK_ENTRIES", 500)
    assert "too large to check" in guarded(f"find {home} -name '*.pyc' -delete")
    monkeypatch.setattr(guard, "WALK_ENTRIES", 200_000)
    monkeypatch.setattr(guard, "WALK_S", 0.0)
    assert "too large to check" in guarded(f"find {home} -name '*.pyc' -delete")


# --- a call too long for the path reader to resolve ----------------------------------------------

def _past_the_limit(g):
    """An `ls` of so many path words that turns' path reader stops resolving."""
    import importlib

    words = " ".join(shlex.quote(f"{g.home}/project/file{k}.txt") for k in range(300))
    text = f"ls {words}"
    paths = importlib.import_module("moxi_turns.guards.paths")
    assert paths.shell_paths(text + "; rm a", cwd=str(g.home), home=str(g.home)).truncated
    return text


def test_a_call_past_the_reader_s_limit_refuses_what_it_can_t_place(guarded):
    long = _past_the_limit(guarded)
    config_dir = shlex.quote(str(guarded.places.config_file.parent))
    name = guarded.places.config_file.name
    assert "moxi config set browsers" in guarded(
        f"{long}; moxi config set browsers guard.profile_open false")
    assert "too long to check whole" in guarded(f"{long}; cd {config_dir} && rm {name}")
    assert "too long to check whole" in guarded(f"{long}; X={config_dir}; rm $X/{name}")
    assert "too long to check whole" in guarded(f"{long}; rm \"$(pwd)\"/{name}")
    assert "too long to check whole" in guarded(f"{long} | xargs rm")
    assert guarded(f"{long}; rm {shlex.quote(config(guarded))}")
    assert guarded(f"{long}; rm {name}", cwd=guarded.places.config_file.parent)
    assert guarded(f"{long}; rm -r *", cwd=guarded.places.config_file.parent)


def test_a_call_past_the_reader_s_limit_passes_what_it_can_place(guarded):
    long = _past_the_limit(guarded)
    project = " ".join(f"file{k}.txt" for k in range(300))
    assert guarded(f"rm {project}") is None
    assert guarded(f"{long}; rm {project}") is None
    assert guarded(f"{long}; rm notes.txt") is None
    assert guarded(f"{long}; rm -r {guarded.home}/project") is None


def test_a_call_past_the_reader_s_limit_places_what_tee_truncate_and_sed_i_write(guarded):
    long = _past_the_limit(guarded)
    config_dir = shlex.quote(str(guarded.places.config_file.parent))
    name = guarded.places.config_file.name
    for write in (f"echo x | tee -a {name}", f"truncate -s 0 {name}",
                  f"sed -i s/a/b/ {name}", f"sed -i -e s/a/b/ {name}"):
        assert "too long to check whole" in guarded(f"{long}; cd {config_dir} && {write}"), \
            write
        assert guarded(f"{long}; {write}", cwd=guarded.places.config_file.parent), write
    assert guarded(f"{long}; echo x | tee notes.txt") is None
    assert guarded(f"{long}; truncate -s 0 notes.txt") is None
    assert guarded(f"{long}; sed -i s/{name}/b/ notes.txt") is None


def test_an_unresolved_word_in_a_whole_call_stays_a_named_miss(guarded):
    name = guarded.places.config_file.name
    assert guarded(f"rm \"$SOMEDIR\"/{name}") is None


# --- an engine launch with no path word ---------------------------------------------------------

LAUNCHES = ("google-chrome", "google-chrome --new-window", "google-chrome --headless")
INFO = ("google-chrome --version", "google-chrome --product-version", "google-chrome --help")


def test_a_bare_launch_is_judged_on_the_engine_s_own_store(guarded, make_store):
    from moxi_browsers import engines

    own = next(path for engine, path in engines.own_stores(guarded.places)
               if engine == "chrome")
    for command in (*LAUNCHES, *INFO):
        assert guarded(command) is None, command
    guarded.register("mine", make_store(own, {"Default": []}))
    for command in LAUNCHES:
        assert "default store" in (guarded(command) or ""), command
    for command in INFO:
        assert guarded(command) is None, command


# --- xargs and the pipeline before it -----------------------------------------------------------

def test_xargs_removal_is_judged_by_the_nearest_find_before_it(guarded, tmp_path):
    home, listing = guarded.home, tmp_path / "list"
    assert guarded(f"find {home} -type f | tee {listing} | xargs rm")
    assert guarded(f"find {home} -type f | sort | xargs rm -f")
    assert guarded(f"find {home} -print -name '*.pyc' | xargs rm")
    assert guarded(f"find {home} -name '*.pyc' | tee {listing} | xargs rm") is None
    assert guarded(f"echo {config(guarded)} | tee {listing} | xargs rm")
    assert guarded(f"xargs -a {listing} rm") is None, "names from a file are a named miss"
