"""The light half of the core's write guard.

Importing the core takes its start snapshot before this module installs one dormant
audit hook. The hook imports the resolver and refusal code only for an event that can
write while something says a pytest run may be active (``_no_run_signal``), or before a
child process inherits the clean process's real-place set.

This module deliberately uses only modules the core already loaded. In particular,
``json``, ``dataclasses`` and the guard implementation stay out of a plain core import.
"""

from __future__ import annotations

import sys

from . import _mark

#: The variable that lets a test run the real supervisor. The write guard reads it only
#: to lift unit-folder protection; the supervisor fence uses the same name.
REAL_SUPERVISOR_ENV = "MOXI_TEST_REAL_SUPERVISOR"  # noqa: MX2 -- test plumbing

#: The function ``moxi.paths.register_fence`` registered, in a list of at most one.
FENCE = []

#: The account resolvers as they were when ``moxi.paths`` first armed the guard, before
#: any later patch of them in this process. The judging half resolves the account's
#: places through these, so a patch made after the core is imported cannot move a real
#: place into a test's folders, or out of the account's.
ACCOUNT_HOME_FN = None
SHELL_FN = None

# Audit events which can write a path. Kept here as strings so installing the hook does
# not import ``moxi.writes`` and its dataclass.
_WRITE_EVENTS = frozenset({
    "open", "os.rename", "os.remove", "os.rmdir", "os.mkdir", "os.symlink",
    "os.link", "os.truncate", "os.chmod", "os.chown", "os.utime", "os.setxattr",
    "os.removexattr", "shutil.rmtree", "shutil.copyfile", "shutil.copytree",
    "shutil.move", "sqlite3.connect", "tempfile.mkstemp", "tempfile.mkdtemp",
    "socket.bind",
})

_OS = sys.modules["os"]
_THREAD = sys.modules["_thread"]
_LOCK = _THREAD.allocate_lock()
_IMPLEMENTATION = None
_LOADING_THREAD = None
INSTALLED = False


def install() -> None:
    """Install the dormant audit hook once. Importing the judge is deferred."""
    global INSTALLED
    if INSTALLED:
        return
    INSTALLED = True
    sys.addaudithook(_audit)


def capture_account_resolvers(account_home_fn, shell_fn=None) -> None:
    """Keep the account resolvers ``moxi.paths`` first armed the guard with."""
    global ACCOUNT_HOME_FN, SHELL_FN
    if ACCOUNT_HOME_FN is None:
        ACCOUNT_HOME_FN = account_home_fn
    if SHELL_FN is None and shell_fn is not None:
        SHELL_FN = shell_fn


def _may_write(event: str, args: tuple) -> bool:
    """Whether ``event`` needs the judge, without importing the event reader."""
    if event not in _WRITE_EVENTS:
        return False
    if event != "open":
        return True
    _path, mode, flags = (args + (None, None, None))[:3]
    if isinstance(mode, str) and any(char in mode for char in "wax+"):
        return True
    write_flags = (_OS.O_WRONLY | _OS.O_RDWR | _OS.O_CREAT | _OS.O_APPEND | _OS.O_TRUNC)
    return isinstance(flags, int) and bool(flags & write_flags)


#: The variables whose presence says a pytest run may be active (``moxi.paths``'s
#: run detector reads the same three).
_RUN_SIGNALS = ("PYTEST_CURRENT_TEST", "PYTEST_VERSION", _mark.TEST_RUN_PID_ENV)


def _no_run_signal() -> bool:
    """Whether nothing says a pytest run may be active: none of ``_RUN_SIGNALS`` is set
    and no pytest frame is on a stack. The judge refuses nothing then, so a write is not
    judged and does not load the judging half."""
    if any(name in _OS.environ for name in _RUN_SIGNALS):
        return False
    return not _mark.pytest_frame()


def _implementation():
    """Load and initialize the judging half against the first-import snapshot."""
    global _IMPLEMENTATION, _LOADING_THREAD
    if _IMPLEMENTATION is not None:
        return _IMPLEMENTATION
    own_thread = _THREAD.get_ident()
    if _LOADING_THREAD == own_thread:
        return None
    with _LOCK:
        if _IMPLEMENTATION is None:
            _LOADING_THREAD = own_thread
            try:
                from . import _guard_impl

                _guard_impl.initialize(_mark.start_env,
                                       frame_at_start=_mark.pytest_frame_at_start)
                _IMPLEMENTATION = _guard_impl
            finally:
                _LOADING_THREAD = None
    return _IMPLEMENTATION


def _audit(event: str, args: tuple) -> None:
    if not _may_write(event, args) and event != "subprocess.Popen":
        return
    caller = sys._getframe(1)
    if (caller.f_globals.get("__name__") in ("_frozen_importlib_external",
                                              "importlib._bootstrap_external")
            and caller.f_code.co_name in ("_write_atomic", "set_data")):
        return
    if event != "subprocess.Popen" and _no_run_signal():
        return
    implementation = _implementation()
    if implementation is None:
        return
    if event == "subprocess.Popen":
        implementation.handoff(args)
    else:
        implementation.audit(event, args, caller)


def publish_real_places() -> str | None:
    """Publish the clean process's real set into its environment at arm time.

    Loads the judging half (heavy imports are the caller's to allow: the test
    fence calls this when it arms, before any test, worker or child starts).
    A process outside a fenced run need not call this: its set is still resolved
    lazily from its first-import snapshot at the first judged write.
    """
    implementation = _implementation()
    if implementation is None:
        return None
    return implementation.publish_real_places()


def real_supervisor_lifted() -> bool:
    """Whether this run explicitly permits the real supervisor."""
    return _OS.environ.get(REAL_SUPERVISOR_ENV) == "1"


def __getattr__(name: str):
    """Expose implementation seams to the core's focused guard tests."""
    implementation = _implementation()
    if implementation is None:
        raise AttributeError(name)
    return getattr(implementation, name)


install()
