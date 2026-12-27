"""The credential chain: one way to turn a secret id into a value, three places to look.

The operator lane resolves its posting credential through this chain, and a module that
sends under a reserved name reads its token through it. The chain is declared in
config.toml:

    [credentials]
    chain = ["env", "keychain", "store"]

and the interface is three methods:

    Chain.get(secret_id, *, owner=None) -> {"value": ..., "note": ...}
    Chain.put(secret_id, value, *, owner) -> the step that took it
    Chain.delete(secret_id, *, owner) -> the steps that held it

THE STEPS, in the order the file declares them:

  1. `env` -- `MOXI_COMMS_SECRET_<KEY>`, for comms' own credentials. The KEY is the
     secret id upper-cased with every run of non-alphanumerics folded to one underscore
     (`env_key` below), so `comms/operator/token` is
     `MOXI_COMMS_SECRET_COMMS_OPERATOR_TOKEN`
     and a role credential already named like a variable (`ANTHROPIC_API_KEY`) keeps its
     own spelling under the prefix. It is read, never written.
  2. `keychain` -- the user's keychain through `keyring` (the macOS Keychain, Windows
     Credential Manager, the Secret Service), imported inside the step so no hook path
     pays for it. A box with no usable keychain backend (a headless Linux box without a
     Secret Service) misses here; it doesn't fail. This step runs only from the account's
     default comms home. A moved comms home records it as skipped.
  3. `store` -- the token store's declared read, `TokenStore.read_secret(owner,
     secret_id)`, with the `owner` that rides down from the caller. A store hit has no
     note: the store is a flat key/value map.

A write goes to the first step that can be written: the keychain when this is the
account's default comms home and it has a backend, else the store.

A MISS IS NOT A FAILURE AND A FAILURE IS NOT A MISS. A step that does not hold the
secret falls through to the next one. A step that BREAKS -- a store file the rest of the
box can read, a keychain backend that raises -- is loud and names the step, because "the
credential is not here" and "I could not tell whether the credential is here" are
different sentences and only one of them is safe to answer with the next step's answer.
When every step misses, one error names the steps tried and the holder, in the caller's
language (the send verb prints it).
"""

from __future__ import annotations

import logging
import os
import re
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from moxi import terminal

if os.name != "nt":
    import pwd

from . import _keychain
from .constants import SECRET_PREFIX_ENV
from .record import RecordError

log = logging.getLogger("comms.secrets")

#: The env step's prefix. `MOXI_COMMS_SECRET_<KEY>`.
STEP_ENV = "env"
STEP_KEYCHAIN = "keychain"
STEP_STORE = "store"

#: The steps, in their default order. A name outside this tuple is refused at config
#: load (`config.load`), not at resolve time: a typo in the chain must fail the box's
#: first read of its own config, not the first send of the day.
STEPS = (STEP_ENV, STEP_KEYCHAIN, STEP_STORE)

#: The keychain service every comms secret is kept under; the user name is
#: `<holder>:<secret id>`.
KEYCHAIN_SERVICE = "moxi-comms"

#: What a box whose config sets no `[credentials] chain` gets (settings.toml's default).
DEFAULT_CHAIN = STEPS


def default_chain() -> tuple:
    """The chain for a box whose config names none."""
    return DEFAULT_CHAIN


def _account_home() -> str | None:
    """This account's home from the user database, or None without an entry. POSIX
    only."""
    try:
        return pwd.getpwuid(os.getuid()).pw_dir or None
    except KeyError:
        return None


def is_default_comms_home(env=None) -> bool:
    """Whether `env` places comms' state in this account's default comms home.

    Root overrides do not belong to the account environment used for comparison. On
    POSIX, the user database places its `HOME`, so a moved process home compares against
    the account's own home.
    """
    from . import paths

    effective_env = dict(os.environ if env is None else env)
    root_envs = (*paths.LAYOUT.locators(), "XDG_DATA_HOME", "XDG_STATE_HOME",
                 "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR",
                 "WIN_PD_OVERRIDE_APPDATA", "WIN_PD_OVERRIDE_LOCAL_APPDATA")
    account_env = dict(effective_env)
    for name in root_envs:
        account_env.pop(name, None)
    if os.name != "nt":
        home = _account_home()
        if home is None:
            return not any(name in effective_env for name in (*root_envs, "HOME"))
        account_env["HOME"] = home
    current = os.path.realpath(paths.state_dir(effective_env))
    account = os.path.realpath(paths.state_dir(account_env))
    return current == account


class SecretError(RecordError):
    """A chain refusal. A `RecordError`, so the send verb's exit 5 is unchanged."""


class SecretNotFound(SecretError):
    """Every step missed. Names the steps tried and the holder."""


class SecretStepFailed(SecretError):
    """One step BROKE. Named, and never quietly treated as a miss."""


KEYRING_CODES = ("keyring-locked", "keyring-timeout")


class KeyringUnavailable(SecretStepFailed):
    """The keyring could not answer. A later operation can try again."""

    def __init__(self, message: str, code: str, problem: str, fix: str = ""):
        super().__init__(message)
        self.code = code
        self.problem = problem
        self.fix = fix

    def doctor_row(self):
        from moxi.doctor import Row

        return Row("comms", "keyring", "warn", self.problem, problem=self.problem,
                   fix_words=self.fix or None)


# One check of the desktop per retry or doctor pass. Back-to-back tells also share
# a short-lived refusal. A fresh retry starts with its own check.
_keyring_pass: ContextVar[dict | None] = ContextVar("keyring_pass", default=None)
_recent_failure: tuple | None = None
_KEYRING_RETRY_S = 2.0


@contextmanager
def keyring_pass(*, reuse_recent: bool = False):
    if _keyring_pass.get() is not None:
        yield
        return
    failures = {}
    recent = _recent_failure
    if reuse_recent and recent is not None and time.monotonic() < recent[0]:
        backend, failure = recent[1:]
        failures[id(backend)] = (backend, failure)
    token = _keyring_pass.set(failures)
    try:
        yield
    finally:
        _keyring_pass.reset(token)


@dataclass(frozen=True)
class SkippedStep:
    """A configured step omitted from operations, with the reason shown to people."""

    name: str
    reason: str

    def describe(self) -> str:
        return f"{self.name} (skipped: {self.reason})"


def env_key(secret_id: str) -> str:
    """The env step's variable name for one secret id, stated once and used everywhere.

    Every run of characters that is not a letter or a digit folds to one underscore and
    the rest upper-cases: `comms/operator/token` becomes
    `MOXI_COMMS_SECRET_COMMS_OPERATOR_TOKEN`,
    `ANTHROPIC_API_KEY` -> `MOXI_COMMS_SECRET_ANTHROPIC_API_KEY`. Two ids that differ only in
    punctuation therefore share a variable, which is why this is the step for comms'
    own credentials with named keys.
    """
    folded = re.sub(r"[^A-Za-z0-9]+", "_", str(secret_id)).strip("_")
    return SECRET_PREFIX_ENV + folded.upper()


def _holder(owner) -> str:
    """WHO the value was asked for, for an error sentence. Never a path, never a value."""
    return str(owner) if owner is not None else "this process's own holder"


class Resolver:
    """One secret id in, `{"value", "note"}` out, or a miss.

    `get` returns None for a MISS (this resolver does not hold it) and raises
    `SecretStepFailed` when it could not tell. `name` is what the chain's error calls it
    and `describe` is the phrase that reads inside a sentence.
    """

    name = ""

    def describe(self, secret_id: str) -> str:
        return self.name

    def get(self, secret_id: str, *, owner=None) -> dict | None:
        raise NotImplementedError

    def put(self, secret_id: str, value: str, *, owner) -> bool:
        """Write `value` under `secret_id` for `owner`: True when this step took it,
        False when this step can't be written (the chain then tries the next one).
        Raises `SecretStepFailed` when the write broke."""
        return False

    def delete(self, secret_id: str, *, owner) -> bool:
        """Remove `secret_id` for `owner` from this step: True when it held it. Raises
        `SecretStepFailed` when the step broke."""
        return False


class EnvResolver(Resolver):
    """Step 1: `MOXI_COMMS_SECRET_<KEY>` out of the injected environment. No note."""

    name = STEP_ENV

    def __init__(self, env=None):
        self.env = env if env is not None else os.environ

    def describe(self, secret_id: str) -> str:
        return f"the environment ({env_key(secret_id)})"

    def get(self, secret_id: str, *, owner=None) -> dict | None:
        value = (self.env.get(env_key(secret_id)) or "").strip()
        if not value:
            return None
        log.info("secret %s: from the environment", secret_id)   # never the value
        return {"value": value, "note": ""}


#: The backend treats macOS' `errSecInteractionNotAllowed` as a locked keychain.
def _unlock_hint() -> tuple[str, str]:
    """How to unlock the login keychain or Secret Service collection."""
    if sys.platform == "darwin":
        return "The login keychain is locked", "run `security unlock-keychain`, then retry."
    if sys.platform.startswith("linux"):
        return ("The keyring is locked", "unlock the desktop keyring that holds the "
                "Secret Service collection (log in to the desktop, or open it in your "
                "keyring manager), then retry.")
    return "The keyring is locked", ""


class KeychainResolver(Resolver):
    """Step 2: the user's keychain, through `keyring`.

    `backend` is a keyring backend to use instead of the one `keyring` picks, for a
    test. A keychain with no usable backend (keyring's null or fail backend, a chainer
    with nothing in it, or `keyring` not importable) is a miss, and can't be written: the
    chain moves on to the store. A backend that raises is a failure naming this step.
    """

    name = STEP_KEYCHAIN

    def __init__(self, backend=None):
        self._backend = backend

    def describe(self, secret_id: str) -> str:
        return "the keychain"

    def available(self) -> bool:
        """Whether this account has a usable backend."""
        return bool(self._call("available", "access", "the keychain", owner=None))

    @staticmethod
    def _user(secret_id: str, owner) -> str:
        return f"{owner}:{secret_id}" if owner is not None else str(secret_id)

    def _call(self, act, what, secret_id, *, owner, value=None):
        global _recent_failure

        failures = _keyring_pass.get()
        key = id(self._backend)
        cached = failures.get(key) if failures is not None else None
        if cached is not None:
            status, detail = cached[1]
        else:
            status, detail = _keychain.request(
                act, KEYCHAIN_SERVICE, self._user(secret_id, owner), value,
                allow_prompt=(self._backend is None and failures is None
                              and terminal.person()),
                backend=self._backend)
            if failures is not None and status in ("locked", "timeout"):
                failures[key] = (self._backend, (status, detail))
                _recent_failure = (time.monotonic() + _KEYRING_RETRY_S, *failures[key])
            elif _recent_failure is not None and _recent_failure[1] is self._backend:
                _recent_failure = None
        if status == "unavailable":
            return None
        if status == "ok":
            return detail
        message = f"cannot {what} {secret_id}: the keychain step failed"
        if status == "timeout":
            problem = "The keyring program did not answer in time."
            fix = "Check that it is running and retry."
            raise KeyringUnavailable(f"{message}. {problem} {fix}",
                                     "keyring-timeout", problem, fix)
        message += f" ({detail})."
        if status in ("locked", "item-locked"):
            problem, fix = _unlock_hint()
            if fix:
                message += f" {problem}: {fix}"
            raise KeyringUnavailable(message, "keyring-locked", f"{problem}.", fix)
        raise SecretStepFailed(message)

    def get(self, secret_id: str, *, owner=None) -> dict | None:
        value = self._call("get", "resolve", secret_id, owner=owner)
        if not value or not value.strip():
            return None
        log.info("secret %s: from the keychain", secret_id)     # never the value
        return {"value": value.strip(), "note": ""}

    def put(self, secret_id: str, value: str, *, owner) -> bool:
        return bool(self._call("put", "write", secret_id, owner=owner, value=value))

    def delete(self, secret_id: str, *, owner) -> bool:
        return bool(self._call("delete", "remove", secret_id, owner=owner))


class StoreResolver(Resolver):
    """Step 2: the custody store's declared read, keyed by the holder that is spending.

    `store` is a `TokenStore`, a path, or None for the configured store; it is a
    CONSTRUCTOR argument, so a test's chain is as fake-able as a test's store.
    """

    name = STEP_STORE

    def __init__(self, store=None, *, env=None):
        from .tokens import TokenStore

        self.env = env if env is not None else os.environ
        self.store = (store if isinstance(store, TokenStore)
                      else TokenStore(store, env=self.env))

    def describe(self, secret_id: str) -> str:
        return "the holder's token store"

    def get(self, secret_id: str, *, owner=None) -> dict | None:
        from .tokens import TokenStoreError

        if owner is None:
            return None                      # a store lookup is keyed by holder
        try:
            value = self.store.read_secret(owner, secret_id)
        except TokenStoreError as exc:
            # A store that refuses (0600 wider than the rule) is not a holder without the
            # key: it is a store that could not be read, and falling through would answer
            # the wrong question. The store's refusals are already caller-shaped.
            raise SecretStepFailed(
                f"cannot resolve the posting credential {secret_id}: the token store "
                f"step failed. {exc}") from None
        if not value:
            return None
        log.info("secret %s: resolved from the token store", secret_id)   # never which
        return {"value": value, "note": ""}

    def put(self, secret_id: str, value: str, *, owner) -> bool:
        from .tokens import TokenStoreError

        try:
            self.store.write_secret(owner, secret_id, value)
        except TokenStoreError as exc:
            raise SecretStepFailed(f"cannot write {secret_id}: the token store step "
                                   f"failed. {exc}") from None
        except OSError as exc:
            raise SecretStepFailed(f"cannot write {secret_id}: the token store step "
                                   f"failed ({exc.strerror or exc}).") from None
        return True

    def delete(self, secret_id: str, *, owner) -> bool:
        from .tokens import TokenStoreError

        try:
            return self.store.delete_secret(owner, secret_id)
        except (TokenStoreError, OSError) as exc:
            raise SecretStepFailed(f"cannot remove {secret_id}: the token store step "
                                   f"failed. {exc}") from None


class Chain(Resolver):
    """The steps in declared order. The only thing the backends hold."""

    name = "chain"

    def __init__(self, steps, *, configured_names=None, skipped=()):
        self.steps = tuple(steps)
        self.configured_names = (tuple(configured_names) if configured_names is not None
                                 else tuple(step.name for step in self.steps))
        self.skipped = tuple(skipped)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(step.name for step in self.steps)

    def __repr__(self) -> str:
        return f"Chain({self.describe_steps()})"

    def describe_steps(self) -> str:
        """The configured steps in order, including each omitted step and its reason."""
        skipped = {step.name: step for step in self.skipped}
        return ", ".join(skipped[name].describe() if name in skipped else name
                         for name in self.configured_names)

    def get(self, secret_id: str, *, owner=None) -> dict:
        tried = []
        for step in self.steps:
            tried.append(step.describe(secret_id))
            found = step.get(secret_id, owner=owner)
            if found is not None:
                return found
        raise SecretNotFound(_not_found(secret_id, owner, tried,
                                        STEP_STORE in self.names))

    def put(self, secret_id: str, value: str, *, owner) -> str:
        """Write `value` into the first step that takes it, and answer that step's name.
        Raises `SecretStepFailed` when that step broke, and `SecretError` when no step
        can be written."""
        for step in self.steps:
            if step.put(secret_id, value, owner=owner):
                log.info("secret %s: written to the %s step", secret_id, step.name)
                return step.name
        raise SecretError(f"cannot write {secret_id}: no step of the credential chain "
                          f"({', '.join(self.names) or 'none'}) can be written.")

    def delete(self, secret_id: str, *, owner) -> list[str]:
        """Remove `secret_id` for `owner` from every step that holds it; the names of
        those steps. A step that breaks raises `SecretStepFailed` after the others ran."""
        removed, failed = [], None
        for step in self.steps:
            try:
                if step.delete(secret_id, owner=owner):
                    removed.append(step.name)
            except SecretStepFailed as exc:
                failed = failed or exc
        if failed is not None:
            raise failed
        return removed


def _not_found(secret_id, owner, tried, has_store) -> str:
    """The one miss sentence, in the caller's language. It names the steps and the
    holder and nothing else: not a path, not a key, and never a value."""
    where = ", then ".join(tried) if tried else "nothing (the chain is empty)"
    if has_store:
        tail = "Provisioning writes it into the store; ask the operator."
    else:
        tail = "Nothing was attempted beyond those steps."
    return (f"cannot resolve the posting credential {secret_id}: tried {where}, and none "
            f"of them holds it for {_holder(owner)}. {tail}")


# --------------------------------------------------------------------------- building

def build(names=None, *, env=None, store=None, keychain=None, keychain_home="") -> Chain:
    """A chain from step NAMES. The one constructor; every backend gets its chain here.

    `store` and `keychain` (a keyring backend) are the injection points a test uses.
    `keychain_home` names the state directory of a moved home allowed to use that
    backend. An unknown name raises `SecretError`; `config.load` refuses it first, so
    this is the second fence.
    """
    names = tuple(names) if names is not None else default_chain()
    steps, skipped = [], []
    for name in names:
        if name == STEP_ENV:
            steps.append(EnvResolver(env=env))
        elif name == STEP_KEYCHAIN:
            from . import paths

            state_dir = paths.state_dir(env)
            real_state_dir = os.path.realpath(state_dir)
            named_home = os.path.realpath(os.path.expanduser(keychain_home)) \
                if keychain_home else ""
            if is_default_comms_home(env) or named_home == real_state_dir:
                steps.append(KeychainResolver(keychain))
            else:
                reason = ("this comms home is not the account's default: "
                          f"{real_state_dir if named_home else state_dir}")
                if named_home:
                    reason += f"; keychain_home names another folder: {named_home}"
                skipped.append(SkippedStep(
                    name, reason))
        elif name == STEP_STORE:
            steps.append(StoreResolver(store, env=env))
        else:
            raise SecretError(
                f"unknown secret resolver {name!r}: the chain's steps are "
                f"{', '.join(STEPS)} (config.toml [credentials] chain).")
    return Chain(steps, configured_names=names, skipped=skipped)


def from_config(cfg=None, *, env=None, store=None) -> Chain:
    """The box's declared chain. `cfg` is a loaded `CommsConfig`, or None to load."""
    if cfg is None:
        from . import config

        cfg = config.load(env=env)
    if store is None and cfg.credentials.store:
        store = cfg.credentials.store
    return build(cfg.credentials.chain, env=env, store=store,
                 keychain_home=cfg.credentials.keychain_home)


__all__ = ["Resolver", "EnvResolver", "KeychainResolver", "StoreResolver", "Chain",
           "SkippedStep",
           "SecretError", "SecretNotFound", "SecretStepFailed", "env_key", "build",
           "from_config", "SECRET_PREFIX_ENV", "STEPS", "DEFAULT_CHAIN", "default_chain",
           "is_default_comms_home", "STEP_ENV", "STEP_KEYCHAIN", "STEP_STORE",
           "KEYCHAIN_SERVICE"]
