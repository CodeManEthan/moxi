"""The gateway's sign-in, in process through loopback's guard on the gateway profile:
pairing by a one-use code, the pairing state, passkeys checked with `webauthn` against a
fake authenticator, the signed challenge and its spent set, the open routes, the sessions,
and the device file."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import re
import stat
import subprocess
import sys
import threading

import pytest

pytest.importorskip("webauthn")
pytest.importorskip("cryptography")

from gateway_kit import HOST, KEPT, Authenticator, Clock, Phone, b64, unb64  # noqa: E402
from moxi_ui.gateway import pairing  # noqa: E402
from moxi_ui.gateway.access import (COOKIE, ENDED_LIMIT, IDLE, LIMIT, MAX_AGE,  # noqa: E402
                                    PER_DEVICE, UNREAD_KEEP_S, signin_redirect)
from moxi_ui.gateway.address import Kept  # noqa: E402
from moxi_ui.gateway.devices import LIMIT as DEVICE_LIMIT  # noqa: E402
from moxi_ui.gateway.devices import (REMOVED_LIMIT, Devices, Removed, Unread,  # noqa: E402
                                     devices_path)


@pytest.fixture
def phone(tmp_path):
    return Phone(tmp_path)


@pytest.fixture
def refuse(monkeypatch):
    """`refuse(path, times)`: the next `times` reads of `path` raise `PermissionError`, as
    Windows refuses a read of a file another thread or process is replacing."""
    left: dict[pathlib.Path, int] = {}
    real = pathlib.Path.read_bytes

    def read_bytes(self):
        if left.get(self, 0) > 0:
            left[self] -= 1
            raise PermissionError(13, "the file is being replaced", str(self))
        return real(self)

    def refused(path, times):
        left[pathlib.Path(path)] = times

    monkeypatch.setattr(pathlib.Path, "read_bytes", read_bytes)
    return refused


# --- pairing ----------------------------------------------------------------------------


def test_a_pairing_with_a_passkey_writes_the_device_and_signs_in(phone):
    begun = phone.request("POST", "/api/pair/begin", {"code": phone.mint(), "name": "Pixel"})
    assert begun.status == 200
    options = begun.json()["options"]
    assert options["rp"]["id"] == HOST
    assert len(unb64(options["user"]["id"])) == 16
    assert options["authenticatorSelection"]["residentKey"] == "required"
    assert options["authenticatorSelection"]["userVerification"] == "required"
    assert options["attestation"] == "none" and options["timeout"] == 120_000
    authenticator = Authenticator()
    done = phone.request("POST", "/api/pair/finish", {
        "pairing": begun.json()["pairing"], "credential": authenticator.create(options)})
    assert done.status == 200
    (cookie,) = done.header("set-cookie")
    assert re.fullmatch(rf"{re.escape(COOKIE)}=[A-Za-z0-9_-]{{43}}; Secure; HttpOnly; "
                        rf"SameSite=Strict; Path=/; Max-Age={MAX_AGE}", cookie)
    assert "manifest-src 'self'" in done.header("content-security-policy")[0]
    (device,) = Devices.of(phone.state_dir).all()
    assert done.json() == {"key": done.json()["key"], "device": device.id}
    assert (device.name, device.host, device.provider, device.change) == (
        "Pixel", HOST, "cloudflare", "r1.1")
    assert device.credential == b64(authenticator.credential_id) and device.public_key
    if os.name == "posix":  # Windows keeps no mode bits
        assert stat.S_IMODE(os.stat(devices_path(phone.state_dir)).st_mode) == 0o600
    assert phone.audit.codes() == ["pair", "signin"]
    phone.keep(done)
    assert phone.request("GET", "/m/fixture/api/read").status == 200


@pytest.mark.parametrize("marked", [False, True])
def test_a_device_and_its_sessions_keep_the_pairing_mark(phone, marked):
    done = phone.pair(None, person=marked)
    (device,) = Devices.of(phone.state_dir).all()
    assert device.person is marked
    id_hash = hashlib.sha256(phone.cookie.encode("ascii")).hexdigest()
    assert phone.access.store.person_of(id_hash) is marked


def test_an_old_device_is_unmarked(tmp_path):
    devices = Devices.of(tmp_path)
    device = devices.add(name="Pixel", credential=None, public_key=None, sign_count=0,
                         host=HOST, provider="cloudflare", change="r1.1", person=True)
    path = devices_path(tmp_path)
    data = json.loads(path.read_text())
    del data["devices"][0]["person"]
    path.write_text(json.dumps(data))
    assert devices.get(device.id).person is False


def test_two_racing_redemptions_of_one_code_make_one_pairing_state(phone):
    code = phone.mint()
    barrier, answers = threading.Barrier(8), []

    def redeem():
        barrier.wait()
        answers.append(phone.access._begin_pairing(code, "Pixel")[0])

    threads = [threading.Thread(target=redeem) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [200] + [403] * 7
    assert phone.access.pairings.live() == 1
    assert phone.audit.codes().count("pairing") == 7


def test_a_pairing_code_expires_after_120_seconds(phone):
    code = phone.mint()
    phone.clock.now += 121
    answer = phone.request("POST", "/api/pair/begin", {"code": code, "name": "Pixel"})
    assert answer.status == 403 and phone.audit.codes() == ["pairing"]
    assert phone.access.pairings.live() == 0


def test_a_pairing_code_never_reaches_a_log_line_or_an_audit_row(phone, caplog):
    caplog.set_level(logging.DEBUG)
    code = phone.mint()
    url = pairing.pair_url(HOST, 443, code)
    assert url.endswith(f"#c={code}") and "?n=" in url
    begun = phone.request("POST", "/api/pair/begin", {"code": code, "name": "Pixel"})
    phone.request("POST", "/api/pair/begin", {"code": code, "name": "Pixel"})  # refused
    phone.request("POST", "/api/pair/finish", {"pairing": begun.json()["pairing"],
                                               "credential": Authenticator().create(
                                                   begun.json()["options"], origin="https://x")})
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert code not in logged and code not in repr(phone.audit.rows)


def test_the_pairing_url_is_new_each_time_and_names_the_port_unless_443():
    first, second = pairing.pair_url(HOST, 443, "c"), pairing.pair_url(HOST, 443, "c")
    assert re.fullmatch(rf"https://{re.escape(HOST)}/pair\?n=[0-9a-f]{{16}}#c=c", first)
    assert first != second
    assert pairing.pair_url(HOST, 8443, "c").startswith(f"https://{HOST}:8443/pair?n=")


def test_minting_with_no_address_refuses_naming_gateway_on(tmp_path):
    with pytest.raises(pairing.NoAddress, match="moxi ui gateway enable"):
        pairing.mint(tmp_path, None)
    assert not (tmp_path / pairing.PAIR_DIR).exists()


@pytest.mark.parametrize("first", ["passkey", "none"])
def test_one_finish_takes_the_pairing_state_and_a_second_is_refused(phone, first):
    begun = phone.request("POST", "/api/pair/begin", {"code": phone.mint(), "name": "Pixel"})
    pairing_id, options = begun.json()["pairing"], begun.json()["options"]
    credential = Authenticator().create(options)
    one, two = (credential, None) if first == "passkey" else (None, credential)
    assert phone.request("POST", "/api/pair/finish",
                         {"pairing": pairing_id, "credential": one}).status == 200
    again = phone.request("POST", "/api/pair/finish", {"pairing": pairing_id, "credential": two})
    assert again.status == 403 and phone.audit.codes()[-1] == "pairing"
    assert len(Devices.of(phone.state_dir).all()) == 1


def test_racing_finishes_on_one_state_pair_one_device(phone):
    begun = phone.request("POST", "/api/pair/begin", {"code": phone.mint(), "name": "Pixel"})
    pairing_id = begun.json()["pairing"]
    barrier, answers = threading.Barrier(6), []

    def finish():
        barrier.wait()
        answers.append(phone.access._finish_pairing(pairing_id, None)[0])

    threads = [threading.Thread(target=finish) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [200] + [403] * 5
    assert len(Devices.of(phone.state_dir).all()) == 1


def test_a_finish_naming_no_live_state_is_refused(phone):
    assert phone.request("POST", "/api/pair/finish",
                         {"pairing": "x" * 43, "credential": None}).status == 403
    begun = phone.request("POST", "/api/pair/begin", {"code": phone.mint(), "name": "Pixel"})
    phone.clock.now += 121
    assert phone.request("POST", "/api/pair/finish", {"pairing": begun.json()["pairing"],
                                                      "credential": None}).status == 403
    assert phone.audit.codes() == ["pairing", "pairing"]


def test_a_pairing_without_a_passkey_signs_in_and_is_marked(phone):
    done = phone.pair(None)
    assert done.status == 200
    (device,) = Devices.of(phone.state_dir).all()
    assert device.credential is None and device.public_key is None and not device.passkey
    assert phone.request("GET", "/m/fixture/api/read").status == 200


@pytest.mark.parametrize("bad", ["origin", "rp_id", "uv"])
def test_a_new_passkey_with_a_wrong_origin_rp_id_or_no_user_verification_is_refused(phone, bad):
    begun = phone.request("POST", "/api/pair/begin", {"code": phone.mint(), "name": "Pixel"})
    kwargs = {"origin": {"origin": "https://other.example.test"},
              "rp_id": {"rp_id": "other.example.test"}, "uv": {"uv": False}}[bad]
    credential = Authenticator().create(begun.json()["options"], **kwargs)
    answer = phone.request("POST", "/api/pair/finish",
                           {"pairing": begun.json()["pairing"], "credential": credential})
    assert answer.status == 403 and phone.audit.codes() == ["credential"]
    assert Devices.of(phone.state_dir).all() == [] and phone.access.pairings.live() == 0


def test_a_malformed_begin_or_finish_is_a_400_and_spends_nothing(phone):
    code = phone.mint()
    assert phone.request("POST", "/api/pair/begin", {"code": code}).status == 400
    assert phone.request("POST", "/api/pair/begin", {"code": code, "name": ""}).status == 400
    assert phone.request("POST", "/api/pair/begin",
                         {"code": code, "name": "x" * 65}).status == 400
    assert phone.request("POST", "/api/pair/begin",
                         {"code": code, "name": "Pixel"}).status == 200
    assert phone.request("POST", "/api/pair/finish",
                         {"pairing": "p", "credential": "text"}).status == 400


def test_a_check_says_whether_a_code_is_live_and_leaves_it_redeemable(phone):
    code = phone.mint()
    for _ in range(3):
        answer = phone.request("POST", "/api/pair/check", {"code": code})
        assert answer.status == 200 and answer.json() == {"live": True}
        assert answer.header("cache-control") == ["no-store"]
    assert phone.access.pairings.live() == 0 and phone.audit.rows == []
    assert phone.request("POST", "/api/pair/begin",
                         {"code": code, "name": "Pixel"}).status == 200
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": False}


def test_a_check_of_an_expired_unknown_or_misshapen_code_says_not_live(phone):
    code = phone.mint()
    kept = phone.mint()
    phone.clock.now += 119
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": True}
    phone.clock.now += 2
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": False}
    # An expired code's file stays until a redemption sweeps it: a check unlinks nothing.
    assert len(os.listdir(phone.access.tickets.tickets_dir)) == 2
    never_minted = "A" * len(kept)
    for bad in (never_minted, "", "../" + kept, kept + "x" * 200, 7, None, [kept]):
        answer = phone.request("POST", "/api/pair/check", {"code": bad})
        assert answer.status == 200 and answer.json() == {"live": False}, bad
    assert phone.audit.rows == []


def test_a_malformed_check_is_a_400_and_no_address_a_503(phone):
    code = phone.mint()
    assert phone.request("POST", "/api/pair/check", {}).status == 400
    assert phone.request("POST", "/api/pair/check", {"code": code, "name": "Pixel"}).status == 400
    assert phone.request("POST", "/api/pair/check", [code]).status == 400
    assert phone.request("POST", "/api/pair/check", {"code": "x" * 5000}).status == 413
    phone.kept = None
    assert phone.request("POST", "/api/pair/check", {"code": code}).status == 503
    assert phone.request("POST", "/api/pair/begin", {"code": code, "name": "Pixel"}).status == 503
    phone.kept = KEPT
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": True}


def test_a_checked_code_never_reaches_a_log_line_or_an_audit_row(phone, caplog):
    caplog.set_level(logging.DEBUG)
    code = phone.mint()
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": True}
    phone.clock.now += 121
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": False}
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert code not in logged and code not in repr(phone.audit.rows)


def test_past_twenty_devices_a_pairing_is_refused(phone):
    for number in range(DEVICE_LIMIT):
        assert phone.pair(None, name=f"phone {number}", keep=False).status == 200
    answer = phone.pair(None, name="one more", keep=False)
    assert answer.status == 409 and "revoke" in answer.json()["error"]


def test_a_pairing_named_as_a_stale_device_takes_its_place(phone):
    phone.pair(None, name="Pixel", keep=False)
    (old,) = Devices.of(phone.state_dir).all()
    phone.kept = Kept("r2.1", "gw2.example.test", 443, "cloudflare")
    phone.access.tick()
    assert Devices.of(phone.state_dir).get(old.id).stale
    phone.kept = KEPT
    phone.pair(None, name="Pixel", keep=False)
    (new,) = Devices.of(phone.state_dir).all()
    assert new.id != old.id and not new.stale
    assert ("re-pair", {"device": new.id, "replaces": old.id, "passkey": False}) in phone.audit.rows


# --- sign-in ----------------------------------------------------------------------------


def test_a_sign_in_begin_stores_nothing_and_a_finish_signs_in(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    begun = phone.request("POST", "/api/signin/begin", {})
    options = begun.json()["options"]
    assert begun.status == 200 and options["rpId"] == HOST
    assert begun.json() == {"options": options, "ended": None}
    assert options["allowCredentials"] == [] and options["userVerification"] == "required"
    assert phone.access.challenges.spent() == 0 and phone.access.pairings.live() == 0
    done = phone.request("POST", "/api/signin/finish",
                         {"credential": authenticator.get(options)})
    assert done.status == 200 and phone.access.challenges.spent() == 1
    phone.keep(done)
    assert phone.request("GET", "/m/fixture/api/read").status == 200
    assert Devices.of(phone.state_dir).all()[0].sign_count == 1


@pytest.mark.parametrize("bad", ["origin", "rp_id", "uv"])
def test_an_assertion_with_a_wrong_origin_rp_id_or_no_user_verification_is_refused(phone, bad):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    kwargs = {"origin": {"origin": "https://other.example.test"},
              "rp_id": {"rp_id": "other.example.test"}, "uv": {"uv": False}}[bad]
    answer = phone.sign_in(authenticator, **kwargs)
    assert answer.status == 403 and phone.audit.codes()[-1] == "credential"
    assert phone.access.challenges.spent() == 0


def test_a_stale_device_signs_in_to_nothing(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    phone.access.mark_stale(KEPT)
    assert phone.sign_in(authenticator).status == 403
    assert phone.audit.codes()[-1] == "stale"
    assert Devices.of(phone.state_dir).all()[0].stale


def test_a_sign_count_that_goes_backwards_is_refused_and_logged(phone, caplog):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    assert phone.sign_in(authenticator, keep=False, count=5).status == 200
    caplog.set_level(logging.WARNING)
    assert phone.sign_in(authenticator, keep=False, count=3).status == 403
    assert phone.audit.codes()[-1] == "credential"
    assert any("sign count" in record.getMessage() for record in caplog.records)


def test_a_synced_passkey_with_no_count_signs_in_again(phone):
    authenticator = Authenticator(keep_count=False)
    phone.pair(authenticator, keep=False)
    assert phone.sign_in(authenticator, keep=False).status == 200
    assert phone.sign_in(authenticator, keep=False).status == 200


def test_an_unknown_passkey_is_refused_with_no_body(phone):
    answer = phone.sign_in(Authenticator())
    assert answer.status == 403 and answer.body == b""
    assert phone.audit.codes()[-1] == "credential"


@pytest.mark.parametrize("by", ["desk", "cli"])
def test_a_revoked_passkey_is_told_it_was_removed(phone, by):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    (device,) = Devices.of(phone.state_dir).all()
    if by == "desk":
        assert phone.access.revoke(device.id)
    else:  # Another process changes the file; the shell hasn't ticked since.
        assert Devices.of(phone.state_dir).revoke(device.id)
    answer = phone.sign_in(authenticator)
    assert answer.status == 403 and answer.json() == {"reason": "removed"}
    assert answer.header("cache-control") == ["no-store"]
    assert phone.audit.rows[-1] == ("revoked", {"path": "/api/signin/finish"})
    assert phone.access.challenges.spent() == 0


def test_a_passkey_revoked_before_a_restart_is_told_it_was_removed(tmp_path):
    first = Phone(tmp_path)
    authenticator = Authenticator()
    first.pair(authenticator, keep=False)
    (device,) = Devices.of(first.state_dir).all()
    assert first.access.revoke(device.id)
    second = Phone(tmp_path, clock=first.clock)
    answer = second.sign_in(authenticator)
    assert answer.status == 403 and answer.json() == {"reason": "removed"}
    assert second.audit.codes() == ["revoked"]


def test_removed_is_said_before_the_assertion_is_checked_and_after_the_challenge(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.access.revoke(device.id)
    answer = phone.sign_in(authenticator, origin="https://other.example.test")
    assert answer.status == 403 and answer.json() == {"reason": "removed"}
    options = phone.request("POST", "/api/signin/begin", {}).json()["options"]
    phone.clock.now += 61
    late = phone.request("POST", "/api/signin/finish", {"credential": authenticator.get(options)})
    assert late.status == 403 and late.body == b"" and phone.audit.codes()[-1] == "challenge"


def test_every_other_refused_sign_in_has_no_body(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    wrong = phone.sign_in(authenticator, origin="https://other.example.test")
    assert wrong.status == 403 and wrong.body == b""
    phone.access.mark_stale(KEPT)
    stale = phone.sign_in(authenticator)
    assert stale.status == 403 and stale.body == b"" and phone.audit.codes()[-1] == "stale"
    # A device a new pairing replaced is not on the removed list.
    again = Authenticator()
    phone.pair(again, keep=False)
    devices, removed = Devices.of(phone.state_dir).read()
    assert [d.credential for d in devices] == [b64(again.credential_id)] and removed == []
    replaced = phone.sign_in(authenticator)
    assert replaced.status == 403 and replaced.body == b""
    assert phone.audit.codes()[-1] == "credential"
    # A file that can't be read is no refusal: the sign-in can be tried again.
    devices_path(phone.state_dir).write_text("not json")
    unreadable = phone.sign_in(again)
    assert unreadable.status == 503 and unreadable.json() == {"reason": "unread"}
    assert phone.audit.codes()[-1] == "credential"


def test_a_removal_pushed_out_by_twenty_later_ones_is_refused_with_no_body(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.access.revoke(device.id)
    for number in range(REMOVED_LIMIT - 1):
        phone.pair(None, name=f"phone {number}", keep=False)
        assert phone.access.revoke(Devices.of(phone.state_dir).all()[0].id)
    assert phone.sign_in(authenticator).json() == {"reason": "removed"}
    phone.pair(None, name="one more", keep=False)
    assert phone.access.revoke(Devices.of(phone.state_dir).all()[0].id)
    answer = phone.sign_in(authenticator)
    assert answer.status == 403 and answer.body == b""
    assert phone.audit.codes()[-1] == "credential"


def test_a_phone_paired_anew_after_its_removal_signs_in(phone):
    old = Authenticator()
    phone.pair(old, keep=False)
    assert phone.access.revoke(Devices.of(phone.state_dir).all()[0].id)
    new = Authenticator()
    phone.pair(new, keep=False)
    assert phone.sign_in(new, keep=False).status == 200
    assert phone.sign_in(old).json() == {"reason": "removed"}


# --- a session a revoke ended ---------------------------------------------------------


def _ended(phone, **kwargs):
    answer = phone.request("POST", "/api/signin/begin", {}, **kwargs)
    assert answer.status == 200 and sorted(answer.json()) == ["ended", "options"]
    return answer.json()["ended"]


@pytest.mark.parametrize("passkey", [True, False])
def test_begin_says_removed_for_a_session_the_desk_revoked(phone, passkey):
    phone.pair(Authenticator() if passkey else None)
    assert _ended(phone) is None
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.access.revoke(device.id)
    assert _ended(phone) == "removed"
    # The cookie alone says it: begin is an open route and reads no key.
    assert _ended(phone, key=False) == "removed"
    assert _ended(phone, cookie=False) is None
    assert phone.request("GET", "/m/fixture/api/read").status == 403


def test_begin_says_removed_for_a_session_a_revoke_from_another_process_ended(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    assert Devices.of(phone.state_dir).revoke(device.id)
    assert _ended(phone) is None  # The session is still live: nothing has ended it.
    phone.access.tick()
    assert _ended(phone) == "removed"


def test_begin_says_removed_for_every_session_of_the_revoked_device_only(phone):
    authenticator = Authenticator()
    phone.pair(authenticator)
    first = phone.cookie
    phone.sign_in(authenticator)
    second = phone.cookie
    other = Phone.__new__(Phone)
    other.__dict__.update(phone.__dict__)
    other.pair(None, name="tablet")
    device = Devices.of(phone.state_dir).by_credential(b64(authenticator.credential_id))
    assert phone.access.revoke(device.id)
    for cookie in (first, second):
        phone.cookie = cookie
        assert _ended(phone) == "removed"
    assert _ended(other) is None and other.request("GET", "/m/fixture/api/read").status == 200


def test_begin_says_nothing_for_an_aged_session_revoked_later(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    phone.clock.now += IDLE
    assert phone.access.revoke(device.id)
    assert _ended(phone) is None


def test_begin_says_nothing_for_an_aged_session_whose_revoke_the_tick_finds(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    phone.clock.now += MAX_AGE
    assert Devices.of(phone.state_dir).revoke(device.id)
    phone.access.tick()
    assert _ended(phone) is None


def test_begin_says_nothing_for_a_signed_out_session_revoked_later(phone):
    phone.pair(None)
    cookie = phone.cookie
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.request("POST", "/api/signout").status == 200
    assert phone.access.revoke(device.id)
    phone.access.tick()
    phone.cookie = cookie
    assert _ended(phone) is None


def test_begin_says_nothing_for_a_session_of_a_stale_device(phone):
    phone.pair(None)
    phone.kept = Kept("r2.1", "gw2.example.test", 443, "cloudflare")
    phone.access.tick()
    phone.kept = KEPT
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    assert _ended(phone) is None


def test_begin_says_nothing_for_a_session_of_a_replaced_device(phone):
    phone.pair(None)
    cookie = phone.cookie
    (old,) = Devices.of(phone.state_dir).all()
    # The device goes stale in the file only, so its session is still live when a new
    # pairing of the same name takes its place and the tick finds the device gone.
    assert Devices.of(phone.state_dir).stale_of(HOST, "cloudflare") == [old.id]
    phone.pair(None, keep=False)
    (new,) = Devices.of(phone.state_dir).all()
    assert new.id != old.id and phone.access.store.live() == 2
    phone.access.tick()
    assert phone.access.store.live() == 1
    phone.cookie = cookie
    assert _ended(phone) is None


def test_begin_says_nothing_when_the_device_file_cant_be_read(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    path = devices_path(phone.state_dir)
    data = json.loads(path.read_text())
    data["removed"] = [{"device": device.id, "credential": None, "at": phone.clock.now}]
    path.write_text(json.dumps(data)[:-1])
    phone.access.tick()
    phone.clock.now += UNREAD_KEEP_S
    phone.access.tick()
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    assert _ended(phone) is None


def _read(phone):
    return phone.request("GET", "/m/fixture/api/read").status


#: The reads of the device file in one look of the tick: the stale marks', and its own.
LOOK = 2


def test_a_device_file_read_refused_once_keeps_the_sessions(phone, refuse):
    phone.pair(None)
    refuse(devices_path(phone.state_dir), LOOK)
    phone.access.tick()
    assert _read(phone) == 200
    phone.clock.now += 2
    phone.access.tick()
    assert _read(phone) == 200 and phone.access.store.live() == 1


def test_a_read_refused_through_several_looks_keeps_the_sessions_and_a_revoke_ends_its_own(
        phone, refuse):
    phone.pair(None, name="kept")
    kept = (phone.cookie, phone.key)
    phone.pair(None, name="gone")
    gone = next(d for d in Devices.of(phone.state_dir).all() if d.name == "gone")
    path = devices_path(phone.state_dir)
    refuse(path, 3 * LOOK)
    for _ in range(3):
        phone.access.tick()
        phone.clock.now += 2
    assert phone.access.store.live() == 2
    assert phone.access.revoke(gone.id)
    assert _read(phone) == 403 and _ended(phone) == "removed"
    refuse(path, 2 * LOOK)
    for _ in range(3):
        phone.access.tick()
        phone.clock.now += 2
    assert _ended(phone) == "removed"
    phone.cookie, phone.key = kept
    assert _read(phone) == 200 and phone.access.store.live() == 1


def test_a_broken_device_file_keeps_the_sessions_until_the_bound_and_says_so_once(
        phone, caplog):
    caplog.set_level(logging.WARNING, logger="moxi.ui.gateway")
    phone.pair(None)
    path = devices_path(phone.state_dir)
    good = path.read_bytes()

    def spell():
        path.write_bytes(good[:-3])
        phone.access.tick()
        phone.clock.now += UNREAD_KEEP_S - 1
        phone.access.tick()
        assert _read(phone) == 200
        phone.clock.now += 1
        phone.access.tick()
        assert _read(phone) == 403 and _ended(phone) is None
        phone.clock.now += 2
        phone.access.tick()

    spell()
    told = [r for r in caplog.records if "can't be read" in r.getMessage()]
    assert len(told) == 1 and str(path) in told[0].getMessage()
    # The file is read again, a phone signs in, and a second spell is told once more.
    path.write_bytes(good)
    phone.access.tick()
    phone.pair(None, name="again")
    spell()
    told = [r for r in caplog.records if "can't be read" in r.getMessage()]
    assert len(told) == 2


@pytest.mark.parametrize("how", ["refused", "broken"])
def test_no_pairing_or_sign_in_is_accepted_on_an_unread_device_file(phone, refuse, how):
    authenticator = Authenticator()
    assert phone.pair(authenticator, keep=False).status == 200
    path = devices_path(phone.state_dir)
    good = path.read_bytes()
    audited = len(phone.audit.rows)

    def unread():
        if how == "refused":
            refuse(path, 10 ** 6)
        else:
            path.write_bytes(good[:-3])

    def readable():
        refuse(path, 0)
        path.write_bytes(good)

    unread()
    code = phone.mint()
    begun = phone.request("POST", "/api/pair/begin", {"code": code, "name": "Second"})
    assert (begun.status, begun.json()) == (503, {"reason": "unread"})
    readable()
    assert phone.request("POST", "/api/pair/check", {"code": code}).json() == {"live": True}
    begun = phone.request("POST", "/api/pair/begin", {"code": code, "name": "Second"})
    assert begun.status == 200
    unread()
    done = phone.request("POST", "/api/pair/finish",
                         {"pairing": begun.json()["pairing"], "credential": None})
    assert (done.status, done.json()) == (503, {"reason": "unread"})
    started = phone.request("POST", "/api/signin/begin", {})
    assert started.status == 200
    assertion = authenticator.get(started.json()["options"])
    done = phone.request("POST", "/api/signin/finish", {"credential": assertion})
    assert (done.status, done.json()) == (503, {"reason": "unread"})
    assert phone.access.store.live() == 1 and len(phone.audit.rows) == audited
    readable()
    assert path.read_bytes() == good
    assert phone.request("POST", "/api/signin/finish", {"credential": assertion}).status == 200
    done = phone.request("POST", "/api/pair/finish",
                         {"pairing": begun.json()["pairing"], "credential": None})
    assert done.status == 200
    assert [d.name for d in Devices.of(phone.state_dir).all()] == ["Pixel", "Second"]


def test_begin_says_nothing_for_a_cookie_no_session_ever_had(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.access.revoke(device.id)
    phone.cookie = "A" * 43
    assert _ended(phone) is None
    phone.cookie = "not a session id"
    assert _ended(phone) is None


def test_the_note_of_a_removed_session_lasts_as_long_as_a_session_may(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.access.revoke(device.id)
    phone.clock.now += MAX_AGE - 1
    assert _ended(phone) == "removed"
    phone.clock.now += 1
    assert _ended(phone) is None
    # The next note written drops the one that ended.
    phone.pair(None, name="next")
    assert phone.access.revoke(Devices.of(phone.state_dir).all()[0].id)
    assert len(phone.access._removed) == 1


def test_at_most_sixty_four_removed_sessions_are_remembered(phone):
    cookies = []
    for number in range(ENDED_LIMIT + 1):
        phone.clock.now += 1
        phone.pair(None, name=f"phone {number}")
        cookies.append(phone.cookie)
        assert phone.access.revoke(Devices.of(phone.state_dir).all()[0].id)
    assert len(phone.access._removed) == ENDED_LIMIT
    phone.cookie = cookies[0]
    assert _ended(phone) is None
    for cookie in (cookies[1], cookies[-1]):
        phone.cookie = cookie
        assert _ended(phone) == "removed"


def test_a_removed_session_is_noted_before_its_watch_fires(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    id_hash = hashlib.sha256(phone.cookie.encode("ascii")).hexdigest()
    seen = []
    phone.access.store.watch(id_hash, lambda: seen.append(_ended(phone)))
    assert phone.access.revoke(device.id)
    assert seen == ["removed"]


def test_a_restarted_shell_says_removed_only_at_the_passkeys_tap(tmp_path):
    first = Phone(tmp_path)
    authenticator = Authenticator()
    first.pair(authenticator)
    assert first.access.revoke(Devices.of(first.state_dir).all()[0].id)
    second = Phone(tmp_path, clock=first.clock)
    second.cookie, second.key = first.cookie, first.key
    assert _ended(second) is None
    assert second.sign_in(authenticator).json() == {"reason": "removed"}


# --- Rule (open routes) ---------------------------------------------------------------


def test_ten_thousand_begins_from_another_caller_leave_the_users_sign_in_working(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    assert set(phone.repeat(10_000, "POST", "/api/signin/begin", {})) == {200}
    assert phone.access.challenges.spent() == 0
    assert phone.request("POST", "/api/signin/finish",
                         {"credential": Authenticator().get({"rpId": HOST,
                                                             "challenge": b64(b"x" * 56)})}
                         ).status == 403
    assert phone.access.challenges.spent() == 0
    assert phone.sign_in(authenticator).status == 200
    assert phone.access.challenges.spent() == 1


def test_a_challenge_with_a_bad_tag_past_its_expiry_or_used_twice_is_refused(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    # A bad tag: one byte of the signed challenge changed.
    options = phone.request("POST", "/api/signin/begin", {}).json()["options"]
    forged = bytearray(unb64(options["challenge"]))
    forged[0] ^= 1
    assertion = authenticator.get(options, challenge=b64(bytes(forged)))
    assert phone.request("POST", "/api/signin/finish",
                         {"credential": assertion}).status == 403
    # Past its expiry.
    options = phone.request("POST", "/api/signin/begin", {}).json()["options"]
    phone.clock.now += 61
    assert phone.request("POST", "/api/signin/finish",
                         {"credential": authenticator.get(options)}).status == 403
    # Used twice: the second finish, verified as well, finds it spent.
    options = phone.request("POST", "/api/signin/begin", {}).json()["options"]
    assert phone.request("POST", "/api/signin/finish",
                         {"credential": authenticator.get(options)}).status == 200
    assert phone.request("POST", "/api/signin/finish",
                         {"credential": authenticator.get(options)}).status == 403
    assert phone.audit.codes()[-4:] == ["challenge", "challenge", "signin", "challenge"]
    assert phone.access.challenges.spent() == 1


def test_a_shell_restart_honours_no_earlier_challenge(tmp_path):
    first = Phone(tmp_path)
    authenticator = Authenticator()
    first.pair(authenticator, keep=False)
    options = first.request("POST", "/api/signin/begin", {}).json()["options"]
    second = Phone(tmp_path, clock=first.clock)
    assert second.request("POST", "/api/signin/finish",
                          {"credential": authenticator.get(options)}).status == 403
    assert second.audit.codes() == ["challenge"]
    assert second.sign_in(authenticator).status == 200


# --- the session ----------------------------------------------------------------------


def test_the_credential_classes(phone):
    # The open routes and the pages need nothing.
    assert phone.request("POST", "/api/signin/begin", {}).status == 200
    assert phone.request("POST", "/api/pair/check", {"code": "c"}).status == 200
    pair_page = phone.request("GET", "/pair?n=0123456789abcdef")
    assert pair_page.status == 200
    assert pair_page.header("clear-site-data") == ['"cache", "storage"']
    assert pair_page.header("cache-control") == ["no-store"]
    assert "worker-src 'self'" in pair_page.header("content-security-policy")[0]
    script = phone.request("GET", "/signin.js")
    assert script.status == 200 and script.header("clear-site-data") == []
    assert script.header("content-type") == ["text/javascript; charset=utf-8"]
    # Without a session, a route, an asset and a path outside the table are refused.
    for path in ("/m/fixture/api/read", "/m/fixture/app.js", "/nowhere"):
        assert phone.request("GET", path).status == 403
    assert phone.request("POST", "/api/signout", {}).status == 403
    phone.pair(None)
    # An asset needs the cookie; a route needs the cookie and the key.
    assert phone.request("GET", "/m/fixture/app.js", key=False).status == 200
    assert phone.request("GET", "/m/fixture/api/read", key=False).status == 403
    assert phone.request("GET", "/m/fixture/api/read").status == 200
    assert phone.request("GET", "/nowhere").status == 404
    # A navigation passes gate 4 with or without a cookie: the router decides. With no
    # navigation fallback in this table, gate 5 answers it, after the credential.
    assert phone.request("GET", "/m/ui/", cookie=False, navigate=True).status == 404


def test_no_token_class_reaches_anything(phone):
    phone.pair(None)
    answer = phone.request("GET", "/m/fixture/api/read", headers=(("x-moxi-token", "t" * 43),))
    assert answer.status == 403


def test_a_navigation_without_a_cookie_is_sent_to_a_new_signin_url():
    first, second = signin_redirect(), signin_redirect()
    location = dict((k.decode(), v.decode()) for k, v in first[1])["location"]
    assert first[0] == 303 and re.fullmatch(r"/signin\?n=[0-9a-f]{16}", location)
    assert location != dict((k.decode(), v.decode()) for k, v in second[1])["location"]


def test_a_missing_page_is_a_404(tmp_path):
    phone = Phone(tmp_path, pages={})
    assert phone.request("GET", "/signin?n=0123456789abcdef").status == 404


def test_signout_ends_the_session_and_clears_the_cookie(phone):
    phone.pair(None)
    answer = phone.request("POST", "/api/signout", {})
    assert answer.status == 200 and "Max-Age=0" in answer.header("set-cookie")[0]
    assert phone.audit.codes()[-1] == "signout"
    assert phone.request("GET", "/m/fixture/api/read").status == 403


def test_sessions_live_in_memory_only(phone):
    phone.pair(Authenticator())
    names = sorted(p.name for p in phone.state_dir.rglob("*") if p.is_file())
    assert names == ["devices.json", "devices.json.lock"]
    text = devices_path(phone.state_dir).read_text()
    assert phone.cookie not in text and phone.key not in text


def test_a_session_ends_after_twelve_hours_unused_or_seven_days(phone):
    phone.pair(None)
    phone.clock.now += IDLE - 60
    assert phone.request("GET", "/m/fixture/api/read").status == 200
    phone.clock.now += IDLE - 60
    assert phone.request("GET", "/m/fixture/api/read").status == 200
    phone.clock.now += IDLE + 1
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    phone.pair(None, name="other")
    for _ in range(MAX_AGE // (IDLE - 60) + 1):
        phone.clock.now += IDLE - 60
        if phone.request("GET", "/m/fixture/api/read").status != 200:
            break
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    assert phone.access.store.live() == 0


def test_four_sessions_per_device_and_sixteen_in_all_least_recently_used_first(phone):
    authenticator = Authenticator()
    phone.pair(authenticator, keep=False)
    cookies = []
    for _ in range(PER_DEVICE + 1):
        phone.clock.now += 1
        phone.sign_in(authenticator)
        cookies.append((phone.cookie, phone.key))
    assert phone.access.store.live() == PER_DEVICE
    phone.cookie, phone.key = cookies[0]
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    phone.cookie, phone.key = cookies[1]
    assert phone.request("GET", "/m/fixture/api/read").status == 200
    for number in range(LIMIT):
        phone.clock.now += 1
        phone.pair(None, name=f"phone {number}")
    assert phone.access.store.live() == LIMIT
    phone.cookie, phone.key = cookies[-1]
    assert phone.request("GET", "/m/fixture/api/read").status == 403


# --- devices --------------------------------------------------------------------------


def test_revoking_at_the_desk_ends_the_devices_sessions_at_once(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    assert phone.access.revoke(device.id)
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    assert ("revoke", {"device": device.id}) in phone.audit.rows
    assert not phone.access.revoke(device.id)


def test_a_revoke_from_another_process_ends_the_sessions_at_the_next_tick(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    assert Devices.of(phone.state_dir).revoke(device.id)
    assert phone.request("GET", "/m/fixture/api/read").status == 200
    phone.access.tick()
    assert phone.request("GET", "/m/fixture/api/read").status == 403


def test_a_new_host_marks_the_devices_stale_and_ends_their_sessions(phone):
    phone.pair(None)
    (device,) = Devices.of(phone.state_dir).all()
    phone.kept = Kept("r2.1", "gw2.example.test", 443, "cloudflare")
    phone.access.tick()
    assert Devices.of(phone.state_dir).get(device.id).stale
    assert ("mark-stale", {"devices": [device.id]}) in phone.audit.rows
    assert phone.request("GET", "/m/fixture/api/read").status == 403
    # A new port keeps the host: nothing more is marked.
    phone.access.tick()
    assert phone.audit.codes().count("mark-stale") == 1


def test_the_device_files_marks_for_the_tunnels_change_listener(tmp_path):
    devices = Devices.of(tmp_path)
    a = devices.add(name="a", credential=None, public_key=None, sign_count=0, host=HOST,
                    provider="tailscale", change="1")
    b = devices.add(name="b", credential=None, public_key=None, sign_count=0,
                    host="gw2.example.test", provider="tailscale", change="2")
    assert devices.stale_unless("GW2.example.test", "tailscale") == [a.id]
    assert devices.stale_unless("gw2.example.test", "cloudflare") == [b.id]
    assert devices.stale_unless("gw2.example.test", "cloudflare") == []


def _add(devices, name="a", credential=None, **kwargs):
    return devices.add(name=name, credential=credential,
                       public_key="key" if credential else None, sign_count=0, host=HOST,
                       provider="cloudflare", change="1", **kwargs)


def test_revoking_notes_the_device_on_the_removed_list_in_the_same_write(tmp_path):
    clock = Clock()
    devices = Devices.of(tmp_path, clock=clock)
    with_key, without = _add(devices, "a", "cred-a"), _add(devices, "b")
    assert devices.read() == ([with_key, without], [])
    clock.now += 5
    assert devices.revoke(without.id)
    clock.now += 5
    assert devices.revoke(with_key.id) and not devices.revoke(with_key.id)
    assert devices.read() == ([], [Removed(without.id, None, clock.now - 5),
                                   Removed(with_key.id, "cred-a", clock.now)])
    data = json.loads(devices_path(tmp_path).read_text())
    assert data["format"] == 1 and sorted(data) == ["devices", "format", "removed"]
    assert data["removed"][0] == {"device": without.id, "credential": None,
                                  "at": clock.now - 5}


def test_the_removed_list_keeps_the_newest_twenty(tmp_path):
    clock = Clock()
    devices = Devices.of(tmp_path, clock=clock)
    ids = []
    for number in range(REMOVED_LIMIT + 3):
        clock.now += 1
        ids.append(_add(devices, f"phone {number}").id)
        assert devices.revoke(ids[-1])
    removed = devices.read()[1]
    assert [entry.device for entry in removed] == ids[3:]
    assert len(json.loads(devices_path(tmp_path).read_text())["removed"]) == REMOVED_LIMIT


def test_every_other_write_carries_the_removed_list(tmp_path):
    devices = Devices.of(tmp_path)
    gone = _add(devices, "gone", "cred-gone")
    assert devices.revoke(gone.id)
    (entry,) = devices.read()[1]
    kept = _add(devices, "kept", "cred-kept")
    assert devices.read()[1] == [entry]
    devices.used(kept.id, 4)
    assert devices.read()[1] == [entry]
    assert devices.stale_of(HOST, "cloudflare") == [kept.id]
    assert devices.read()[1] == [entry]
    new = _add(devices, "kept", "cred-new", replaces=kept.id)
    assert devices.read() == ([new], [entry])


@pytest.mark.parametrize("removed", [
    None, "text", {"device": "d"}, 7,
    [None, "text", 7, [], {}, {"device": "d"}, {"device": "", "credential": None, "at": 1.0},
     {"device": 5, "credential": None, "at": 1.0}, {"device": "d", "credential": 5, "at": 1.0},
     {"device": "d", "credential": "", "at": 1.0}, {"device": "d", "credential": None, "at": "1"},
     {"device": "d", "credential": None, "at": True},
     {"device": "d", "credential": None, "at": 1.0, "more": 1}],
])
def test_a_malformed_removed_key_or_entry_is_dropped_and_the_devices_load(tmp_path, removed):
    devices = Devices.of(tmp_path)
    device = _add(devices)
    path = devices_path(tmp_path)
    data = json.loads(path.read_text())
    good = {"device": "0123456789abcdef", "credential": "cred", "at": 12.5}
    data["removed"] = [*removed, good] if isinstance(removed, list) else removed
    path.write_text(json.dumps(data))
    expected = [Removed(**good)] if isinstance(removed, list) else []
    assert devices.read() == ([device], expected)
    devices.used(device.id)
    assert json.loads(path.read_text())["removed"] == [e.as_dict() for e in expected]


def test_a_file_written_without_the_removed_list_loads_and_gains_it(tmp_path):
    devices = Devices.of(tmp_path)
    device = _add(devices, "a", "cred-a")
    path = devices_path(tmp_path)
    data = json.loads(path.read_text())
    del data["removed"]
    path.write_text(json.dumps(data))
    assert devices.read() == ([device], [])
    assert devices.revoke(device.id)
    assert [entry.credential for entry in devices.read()[1]] == ["cred-a"]


def test_a_missing_file_gives_no_devices_and_one_that_cant_be_read_raises(tmp_path, refuse):
    devices = Devices.of(tmp_path)
    assert devices.read() == ([], []) and not devices.revoke("0" * 16)
    device = _add(devices, credential="cred-a")
    assert devices.revoke(device.id) and devices.read()[1]
    for broken in (b"not json", b'{"format": 1}', b'{"format": 9, "devices": []}', b"\xff"):
        devices_path(tmp_path).write_bytes(broken)
        for ask in (devices.read, devices.all, lambda: devices.get(device.id),
                    lambda: devices.by_credential("cred-a")):
            with pytest.raises(Unread, match="can't be read"):
                ask()
    devices_path(tmp_path).unlink()
    device = _add(devices)
    # Refused for as long as Windows reads it again, so that it raises on every system.
    refuse(devices_path(tmp_path), 10 ** 6)
    with pytest.raises(Unread, match="can't be read") as raised:
        devices.all()
    assert isinstance(raised.value.__cause__, PermissionError)
    refuse(devices_path(tmp_path), 0)
    assert devices.all() == [device]


def test_a_device_file_that_cant_be_read_is_never_written_over(tmp_path):
    path = devices_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("not json")
    with pytest.raises(Unread):
        Devices(path).add(name="a", credential=None, public_key=None, sign_count=0,
                          host=HOST, provider="cloudflare", change="1")
    assert path.read_text() == "not json"
    with pytest.raises(Unread):
        Devices(path).all()


def test_nothing_imports_webauthn_until_a_passkey_is_checked():
    code = ("import sys, moxi_ui.serve, moxi_ui.page, moxi_ui.gateway.access, "
            "moxi_ui.gateway.desk; print('webauthn' in sys.modules)")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True)
    assert found.stdout.strip() == "False"


def test_the_options_are_json(phone):
    begun = phone.request("POST", "/api/pair/begin", {"code": phone.mint(), "name": "Pixel"})
    json.dumps(begun.json())
