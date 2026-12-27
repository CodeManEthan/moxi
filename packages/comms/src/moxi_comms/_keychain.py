"""Bounded calls to the keyring backend. The child owns any prompt policy changes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import redirect_stdout

from moxi import terminal

TIMEOUT_S = 2.0
PROMPT_TIMEOUT_S = 30.0
_BACKEND_ENV = "PYTHON_KEYRING_BACKEND"
_NO_BACKENDS = ("keyring.backends.null.Keyring", "keyring.backends.fail.Keyring")
#: macOS reports this status when a keychain operation needs a prompt.
_MAC_INTERACTION_NOT_ALLOWED = "-25308"
_MAC_UNLOCKED = 1
_HELPER_WORDS = (sys.executable, "-P", "-m", "moxi_comms._keychain")


def request(act, service, user, value, *, allow_prompt: bool, backend=None):
    """Return (status, value or failure text), using pipes for credentials."""
    if backend is not None:
        return _operate(act, service, user, value, allow_prompt=allow_prompt,
                        backend=backend)
    if os.environ.get(_BACKEND_ENV) in _NO_BACKENDS:
        return "unavailable", None
    try:
        result = subprocess.run(
            _HELPER_WORDS,
            input=json.dumps([act, service, user, value, allow_prompt, sys.argv[0]]),
            encoding="utf-8", capture_output=True,
            timeout=PROMPT_TIMEOUT_S if allow_prompt else TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError as exc:
        return "failed", type(exc).__name__
    if result.returncode == 0:
        try:
            status, answer = json.loads(result.stdout)
        except (TypeError, ValueError):
            pass
        else:
            return status, answer
    return "failed", "the keyring helper did not return a result"


class _Locked(Exception):
    pass


class _ItemLocked(_Locked):
    pass


def _ensure_open(obj, error):
    if obj.is_locked():
        raise error()


def _linux_guards(act, service, user, *, allow_prompt: bool):
    """Guard SecretStorage's unlock and prompt calls for the life of this child."""
    from keyring.backends import SecretService

    storage = getattr(SecretService, "secretstorage", None)
    if storage is None:
        return

    def preferred(backend):
        conn = storage.dbus_init()
        try:
            path = getattr(backend, "preferred_collection", None)
            try:
                collection = terminal.secret_service_collection(storage, conn, path=path)
            except storage.ItemNotFoundException:
                if path is not None or not allow_prompt:
                    raise
                collection = storage.get_default_collection(conn)
            _ensure_open(collection, _Locked)
            if act == "put":
                query = backend._query(service, user, application=backend.appid)
                for item in collection.search_items(query):
                    _ensure_open(item, _ItemLocked)
        except BaseException:
            conn.close()
            raise
        return collection

    def check_item(_backend, item):
        _ensure_open(item, _ItemLocked)

    def no_prompt(*_args, **_kwargs):
        raise _Locked("the Secret Service requires a prompt")

    def no_item_prompt(*_args, **_kwargs):
        raise _ItemLocked("the Secret Service item requires a prompt")

    SecretService.Keyring.get_preferred_collection = preferred
    SecretService.Keyring.unlock = check_item
    if not allow_prompt:
        storage.collection.exec_prompt = no_prompt
        storage.item.exec_prompt = no_item_prompt


def _mac_guards(*, allow_prompt: bool):
    import ctypes
    from ctypes.util import find_library

    security = ctypes.CDLL(find_library("Security"))
    if not allow_prompt:
        forbid = security.SecKeychainSetUserInteractionAllowed
        forbid.argtypes = [ctypes.c_ubyte]
        if forbid(0):
            raise RuntimeError("could not turn off keychain prompts")
    copy_default = security.SecKeychainCopyDefault
    copy_default.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    default = ctypes.c_void_p()
    if copy_default(ctypes.byref(default)):
        return
    try:
        get_status = security.SecKeychainGetStatus
        get_status.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        status = ctypes.c_uint32()
        if get_status(default, ctypes.byref(status)) == 0 and not status.value & _MAC_UNLOCKED:
            raise _Locked()
    finally:
        release = security.CFRelease
        release.argtypes = [ctypes.c_void_p]
        release.restype = None
        release(default)


def _backend(backend):
    try:
        if backend is None:
            import keyring

            backend = keyring.get_keyring()
        priority = backend.priority
        return backend if priority and priority > 0 else None
    except TimeoutError:
        raise
    except Exception:  # noqa: BLE001 -- keyring and its backends are optional
        return None


def _operate(act, service, user, value, *, allow_prompt: bool, backend=None):
    try:
        from keyring.errors import KeyringLocked
    except ImportError:
        return "unavailable", None

    try:
        if backend is None and sys.platform.startswith("linux"):
            _linux_guards(act, service, user, allow_prompt=allow_prompt)
        use_native_mac = backend is None and sys.platform == "darwin"
        backend = _backend(backend)
        if backend is None:
            return "unavailable", None
        if use_native_mac and act != "available":
            from keyring.backends.chainer import ChainerBackend
            from keyring.backends.macOS import Keyring

            if isinstance(backend, (Keyring, ChainerBackend)):
                _mac_guards(allow_prompt=allow_prompt)
        if act == "get":
            return "ok", backend.get_password(service, user)
        if act == "put":
            backend.set_password(service, user, value)
        if act == "delete":
            if backend.get_password(service, user) is None:
                return "ok", False
            backend.delete_password(service, user)
        return "ok", True
    except Exception as exc:  # noqa: BLE001 -- translate backend failures at the boundary
        if isinstance(exc, TimeoutError):
            return "timeout", None
        message = str(exc)
        if value:
            message = message.replace(value, "[redacted]")
        detail = type(exc).__name__ + (f": {message}" if message else "")
        if isinstance(exc, _ItemLocked):
            return "item-locked", detail
        cause = exc.__cause__ or exc
        if (isinstance(exc, (KeyringLocked, _Locked))
                or type(cause).__name__ == "LockedException"
                or getattr(cause, "name", "") == "org.freedesktop.Secret.Error.IsLocked"
                or (sys.platform == "darwin" and _MAC_INTERACTION_NOT_ALLOWED in message)):
            return "locked", detail
        return "failed", detail


def _main() -> None:
    act, service, user, value, allow_prompt, program = json.load(sys.stdin)
    sys.argv[0] = program
    with redirect_stdout(sys.stderr):
        answer = _operate(act, service, user, value, allow_prompt=allow_prompt)
    json.dump(answer, sys.stdout)


if __name__ == "__main__":
    _main()
