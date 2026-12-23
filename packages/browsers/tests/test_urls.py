"""The deny and challenge lists: patterns, the built-in lists, and config's additions."""

from __future__ import annotations

import pytest
from moxi.config import ConfigError

from moxi_browsers import settings, urls


@pytest.mark.parametrize("url", [
    "https://mail.google.com/mail/u/0/#inbox",
    "https://accounts.google.com/v3/signin/challenge/pwd",
    "https://myaccount.google.com/security?hl=en",
    "https://MyAccount.Google.com/SECURITY",
    "https://example.com/settings/security/sessions",
    "https://example.com/%32fa/setup",
    "https://example.com/account/password",
    "https://outlook.live.com/mail/0/",
    "https://appleid.apple.com/",
])
def test_the_built_in_deny_list_refuses_account_and_mail_pages(url):
    assert urls.deny_match(url)


@pytest.mark.parametrize("url", [
    "https://example.com/",
    "https://myaccount.google.com/profile",
    "https://outlook.live.com/calendar/",
    "https://mail.google.com.example.net/",
    "https://mail.google.com@example.net/",
    "about:blank",
    "not a url",
])
def test_other_pages_pass_the_deny_list(url):
    assert urls.deny_match(url) is None


@pytest.mark.parametrize("url", [
    "https://www.google.com/recaptcha/api2/anchor?k=x",
    "https://newassets.hcaptcha.com/captcha/v1/x",
    "https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x",
    "https://www.google.com/sorry/index?continue=x",
    "https://www.linkedin.com/checkpoint/challenge/x",
])
def test_the_built_in_challenge_list_names_captchas_and_checks(url):
    assert urls.challenge_match(url)


def test_config_adds_to_the_lists_and_takes_nothing_away():
    assert urls.deny_match("https://shop.example.com/billing?card=1",
                           ["shop.example.com/billing"]) == "shop.example.com/billing"
    assert urls.deny_match("https://example.com/x?card=1", ["?card"]) == "?card"
    assert urls.deny_match("https://example.com/x", ["?card"]) is None
    assert urls.deny_match("https://mail.google.com/", ["example.com"]) == "mail.google.com"
    assert urls.challenge_match("https://example.com/verify-human",
                                ["/verify-human"]) == "/verify-human"


def test_a_pattern_names_a_host_a_path_and_a_key():
    found = urls.parse("Example.com/Settings?Tab")
    assert (found.host, found.path, found.query) == ("example.com", "/settings", "Tab")
    assert found.matches("https://www.example.com/settings/x?Tab=2")
    assert not found.matches("https://www.example.com/settings/x")
    assert not found.matches("https://example.org/settings?Tab")


@pytest.mark.parametrize("text", ["", "two words", "https://example.com",
                                  "example.com:8080", "*.example.com", "?a=b", "?a&b"])
def test_text_that_is_no_pattern_is_refused(text):
    with pytest.raises(urls.PatternError):
        urls.parse(text)


def test_the_config_check_refuses_an_entry_that_is_no_pattern():
    with pytest.raises(ConfigError, match="deny.urls"):
        settings.check_text("[deny]\nurls = ['https://example.com']\n")
    settings.check_text("[deny]\nurls = ['example.com/billing', '/2fa', '?card']\n")


def test_every_built_in_entry_is_a_pattern():
    for text in (*urls.DENY, *urls.CHALLENGE):
        urls.parse(text)
