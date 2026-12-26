"""browsers' config: the schema's defaults, the profile checks, the read and the read at the
account's places."""

from __future__ import annotations

import json

import pytest
from moxi.config import ConfigError

from moxi_browsers import places, settings


def profile_text(store_dir, name="work", **keys):
    keys = {"sites": '["example.com"]', **keys}
    lines = [f"[profiles.{name}]", 'engine = "chrome"', f"dir = {json.dumps(str(store_dir))}"]
    lines += [f"{key} = {value}" for key, value in keys.items()]
    return "\n".join(lines) + "\n"


def refusal(text):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(text)
    return caught.value


def test_a_missing_file_reads_every_default(config_file, places_env):
    policy = settings.read(path=config_file, env=places_env)
    assert policy.guard_profile_open is False
    assert policy.notify_to == ""
    assert policy.deny_urls == policy.challenge_urls == ()
    assert (policy.pace_min_gap_s, policy.pace_navigations_max) == (20, 60)
    assert policy.scan_dirs == policy.engine_paths == policy.profiles == ()


def test_a_profile_reads_with_every_key(write_config, places_env, store_root):
    text = profile_text(
        store_root / "work", brand='"Acme"', sites='["Example.com", "news.example.org"]',
        agents='["writer"]', machines='[{ name = "desk", id = "abc123" }]',
        networks='[{ label = "home", link = "aa:bb:cc:dd:ee:ff" }]', password_store='"basic"',
        extra_args='["--lang=en"]', note='"post the plan"', min_gap_s="30",
        navigations_max="5")
    policy = settings.read(path=write_config(text), env=places_env)
    work = policy.profile("work")
    assert work.engine == "chrome" and work.store_dir == str(store_root / "work")
    assert work.sites == ("example.com", "news.example.org")
    assert work.agents == ("writer",)
    assert work.machines == (settings.Machine(name="desk", machine_id="abc123"),)
    assert work.networks == (settings.Network(label="home", link="aa:bb:cc:dd:ee:ff"),)
    assert (work.brand, work.password_store, work.note) == ("Acme", "basic", "post the plan")
    assert work.extra_args == ("--lang=en",)
    assert work.retired is False
    assert (policy.min_gap_s(work), policy.navigations_max(work)) == (30, 5)
    assert policy.profile("other") is None


def test_a_profile_of_0_takes_the_pace_settings(store_root):
    settings.check_text(profile_text(store_root / "a"))
    text = "[pace]\nmin_gap_s = 7\nnavigations_max = 9\n" + profile_text(store_root / "a")
    policy = settings._policy(settings.config.check_text("browsers", settings.schema(), text),
                              None)
    work = policy.profiles[0]
    assert (policy.min_gap_s(work), policy.navigations_max(work)) == (7, 9)


def test_a_profile_with_no_site_refuses(store_root):
    exc = refusal(profile_text(store_root / "a").replace('["example.com"]', "[]"))
    assert exc.key == "profiles.work.sites" and "at least one host" in exc.fix


@pytest.mark.parametrize("site", ["https://example.com", "example.com/path", "*.example.com",
                                  "example.com:8080", "exa mple.com", "-bad.com"])
def test_a_site_that_is_not_a_host_refuses(store_root, site):
    exc = refusal(profile_text(store_root / "a", sites=f"[{site!r}]"))
    assert exc.key == "profiles.work.sites"


@pytest.mark.parametrize("engine", ['"firefox"', '""'])
def test_an_unknown_or_missing_engine_refuses(store_root, engine):
    exc = refusal(profile_text(store_root / "a").replace('"chrome"', engine))
    assert exc.key == "profiles.work.engine" and "chrome, chromium" in exc.fix


def test_two_profiles_on_one_store_refuse(store_root):
    text = profile_text(store_root / "a") + profile_text(store_root / "a", name="home")
    exc = refusal(text)
    assert exc.key == "profiles.home.dir" and "'work'" in exc.problem


def test_a_store_inside_another_refuses_whichever_comes_first(store_root):
    for first, second in (("a", "a/inner"), ("a/inner", "a")):
        text = profile_text(store_root / first) + profile_text(store_root / second,
                                                               name="home")
        exc = refusal(text)
        assert "inside the store" in exc.problem


def test_stores_side_by_side_pass(store_root):
    settings.check_text(profile_text(store_root / "a")
                        + profile_text(store_root / "ab", name="home"))


@pytest.mark.parametrize("arg", ["--enable-automation", "--headless", "--headless=new",
                                 "-headless", "/headless", "--HEADLESS",
                                 "--remote-debugging-pipe", "--use-mock-keychain",
                                 "--user-data-dir=/elsewhere", "--profile-directory=Other",
                                 "--proxy-server=proxy.example:80", "--Proxy-Pac-Url=x",
                                 "--proxy-auto-detect", "--host-resolver-rules=MAP * x",
                                 "--remote-debugging-address=0.0.0.0",
                                 "--remote-debugging-port=9222", "--remote-debugging-port=0",
                                 "--app=https://example.org"])
def test_a_refused_switch_in_extra_args_refuses(store_root, arg):
    exc = refusal(profile_text(store_root / "a", extra_args=f"[{arg!r}]"))
    assert exc.key == "profiles.work.extra_args" and "never passes" in exc.problem


@pytest.mark.parametrize("arg", ["https://example.org", "example.org", "/etc/hosts", "", "--",
                                 "-", "--=x", " --lang=en"])
def test_an_extra_arg_that_is_no_switch_refuses(store_root, arg):
    exc = refusal(profile_text(store_root / "a", extra_args=f"[{arg!r}]"))
    assert exc.key == "profiles.work.extra_args"


@pytest.mark.parametrize("arg", ["--lang=en", "--window-size=1280,800",
                                 "--headless-not-a-switch", "-lang=en"])
def test_other_switches_pass(store_root, arg):
    assert settings.extra_arg_problem(arg) is None
    settings.check_text(profile_text(store_root / "a", extra_args=f"[{arg!r}]"))


@pytest.mark.parametrize(("keys", "key"), [
    ({"colour": '"red"'}, "profiles.work.colour"),
    ({"password_store": '"plain"'}, "profiles.work.password_store"),
    ({"min_gap_s": "-1"}, "profiles.work.min_gap_s"),
    ({"navigations_max": "true"}, "profiles.work.navigations_max"),
    ({"retired": '"yes"'}, "profiles.work.retired"),
    ({"agents": '[""]'}, "profiles.work.agents"),
    ({"machines": '[{ name = "desk" }]'}, "profiles.work.machines"),
    ({"networks": '["home"]'}, "profiles.work.networks"),
])
def test_a_bad_profile_key_refuses_naming_it(store_root, keys, key):
    assert refusal(profile_text(store_root / "a", **keys)).key == key


@pytest.mark.parametrize("name", ["Work", "my profile", "x" * 65])
def test_a_bad_profile_name_refuses(store_root, name):
    exc = refusal(profile_text(store_root / "a", name=f'"{name}"'))
    assert "not a profile name" in exc.problem


@pytest.mark.parametrize("store_dir", ["relative/store", "$HOME/store", "%APPDATA%/store"])
def test_a_store_dir_that_is_not_absolute_refuses(store_dir):
    text = profile_text(store_dir)
    assert refusal(text).key == "profiles.work.dir"


def test_engine_paths(store_root):
    settings.check_text(f"[engines.chrome]\npath = {json.dumps(str(store_root / 'chrome'))}\n"
                        "[engines.chromium]\npath = '~/bin/chromium'\n")
    for text, key in (("[engines.firefox]\npath = ''\n", "engines.firefox"),
                      ("[engines.chrome]\nbinary = ''\n", "engines.chrome.binary"),
                      ("[engines.chrome]\npath = 'bin/chrome'\n", "engines.chrome.path"),
                      ("[engines.chrome]\npath = '~other/chrome'\n", "engines.chrome.path"),
                      ("[engines.chrome]\npath = '$HOME/chrome'\n", "engines.chrome.path")):
        assert refusal(text).key == key


@pytest.mark.parametrize(("text", "key"), [
    ("[pace]\nmin_gap_s = -1\n", "pace.min_gap_s"),
    ("[pace]\nnavigations_max = 0\n", "pace.navigations_max"),
    ("[deny]\nurls = ['two words']\n", "deny.urls"),
    ("[challenge]\nurls = ['']\n", "challenge.urls"),
    ("[doctor]\nscan_dirs = ['relative']\n", "doctor.scan_dirs"),
])
def test_a_bad_shared_setting_refuses(text, key):
    assert refusal(text).key == key


def test_read_names_the_file_it_refuses(write_config, places_env, store_root):
    path = write_config(profile_text(store_root / "a").replace('["example.com"]', "[]"))
    with pytest.raises(ConfigError) as caught:
        settings.read(path=path, env=places_env)
    assert caught.value.file == str(path)


def test_an_unknown_top_level_key_refuses():
    with pytest.raises(ConfigError):
        settings.check_text("unknown = 1\n")


@pytest.fixture
def account_places(tmp_path):
    """browsers' places for an account made up for the test."""
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


def write_placed(found, text):
    found.config_file.parent.mkdir(parents=True, exist_ok=True)
    found.config_file.write_text(text, encoding="utf-8")


def test_the_policy_at_the_account_places_is_read_afresh_at_each_use(account_places):
    assert settings.read_at(account_places).pace_min_gap_s == 20
    write_placed(account_places, "[pace]\nmin_gap_s = 5\n")
    assert settings.read_at(account_places).pace_min_gap_s == 5
    write_placed(account_places, "[pace]\nmin_gap_s = 9\n")
    assert settings.read_at(account_places).pace_min_gap_s == 9


@pytest.mark.parametrize("broken", ["[pace\nmin_gap_s = 5\n", "[pace]\nmin_gap_s = -1\n",
                                    "unknown = 1\n"])
def test_a_policy_broken_between_two_reads_refuses(account_places, broken):
    write_placed(account_places, "[pace]\nmin_gap_s = 5\n")
    assert settings.read_at(account_places).pace_min_gap_s == 5
    write_placed(account_places, broken)
    with pytest.raises(ConfigError) as caught:
        settings.read_at(account_places)
    assert caught.value.file == str(account_places.config_file)


def test_the_settings_names_are_listed_in_sorted_order():
    assert settings.__all__ == sorted(settings.__all__)
