"""Whether a module's guards name every setting they read.

A module that offers guards says beside its `GUARDS` which of its settings each one
depends on, in `SETTING_KEYS`: a dict from a guard's name to a tuple of dotted setting
names. It names every setting of the module that can move the guard's verdict, through its
switch, its `sessions` function or its judge; `()` says there is none.

`check_setting_keys` holds it to that. It runs each guard's `sessions` function and its
judge on the test's sample calls, each in a new empty home, and records every key read
from the module's `moxi.config.Settings` meanwhile:

    check_setting_keys("usage", guards, {
        "ceiling": [
            Sample("pass", small_record),
            Sample("line", warned_record),
            Sample("refuse", large_record),
        ],
    }, left_out={"ceiling": {"cut_list": "a file on the user's own machine"}})

A sample's `make` is called with the new home's environment, which is the process's too
until the sample ends. It writes the config and the files the sample needs and returns the
call the judge gets. `answer` is what the judge must do with it, so a sample that stops
reaching the branch it was written for fails.

The check sees only what the samples reach: a new branch of a judge needs a sample, as it
needs a test. A setting that a program the judge starts reads is not seen either.
"""

from __future__ import annotations

import contextlib
import importlib
import os
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from moxi import config as moxi_config

#: What a judge may do with a sample call: let it run, let it run with a line for the
#: model, refuse it, or raise.
ANSWERS = ("pass", "line", "refuse", "raise")


@dataclass(frozen=True)
class Sample:
    """One call for a guard's judge: `make(env)` returns it, and `answer` (one of
    `ANSWERS`) is what the judge must do with it."""

    answer: str
    make: Callable[[dict[str, str]], Any]


class _Values(Mapping):
    """A module's setting values that tell `note` each key whose value is taken."""

    def __init__(self, values: Mapping[str, Any], note: Callable[[str], None]):
        self._values, self._note = values, note

    def __getitem__(self, key: str) -> Any:
        value = self._values[key]
        self._note(key)
        return value

    def __contains__(self, key: object) -> bool:
        return key in self._values

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


class _Reads:
    """The keys of one module's settings read while `active`."""

    def __init__(self, module: str):
        self.module = module
        self.keys: set[str] = set()
        self.active = False

    def note(self, key: str) -> None:
        if self.active:
            self.keys.add(key)

    def settings_class(self) -> type:
        reads, plain = self, moxi_config.Settings

        class Settings(plain):
            __slots__ = plain.__slots__        # what the record is built and compared by
            __hash__ = None

            def __init__(self, module, file, schema, values, sources, left_out=None):
                if module == reads.module:
                    values = _Values(values, reads.note)
                super().__init__(module, file, schema, values, sources, left_out)

            def __getitem__(self, key):
                entry = self.schema.entry(key) if isinstance(key, str) else None
                if self.module != reads.module or key in self.values or entry is None \
                        or entry[0] not in self.values:
                    return super().__getitem__(key)
                # A switch table's entry is read by its own name, not the table's.
                reads.note(key)
                return self.values._values[entry[0]].get(entry[1], False)

            def source(self, key):
                if self.module == reads.module:
                    reads.note(key)
                return super().source(key)

        return Settings

    @contextlib.contextmanager
    def watching(self) -> Iterator[None]:
        self.active = True
        try:
            yield
        finally:
            self.active = False


@contextlib.contextmanager
def _new_home() -> Iterator[dict[str, str]]:
    """A new empty home as this process's environment, put back after."""
    before = dict(os.environ)
    # The kit imports pytest, which only a test that runs this has loaded.
    from .testing import short_dir

    with short_dir("sk-") as home_dir:
        env = {k: v for k, v in before.items()
               if not (k.startswith("MOXI_") and k.endswith(("_HOME", "_RUNTIME_DIR")))
               and not k.startswith("XDG_")}
        env.update(HOME=str(home_dir), USERPROFILE=str(home_dir),
                   MOXI_HOME=str(home_dir / "moxi"),
                   CLAUDE_CONFIG_DIR=str(home_dir / ".claude"),
                   CODEX_HOME=str(home_dir / ".codex"))
        os.environ.clear()
        os.environ.update(env)
        try:
            yield env
        finally:
            os.environ.clear()
            os.environ.update(before)


def _target(name: str) -> Callable[[Any], Any]:
    module, _, attr = name.partition(":")
    return getattr(importlib.import_module(module), attr)


def _answer_of(judge: Callable[[Any], Any], call: Any) -> str:
    try:
        answer = judge(call)
    except Exception as exc:  # noqa: BLE001 - raising is one of a judge's answers
        return f"raise ({type(exc).__name__}: {exc})"
    if getattr(answer, "reason", None):
        return "refuse"
    return "line" if getattr(answer, "line", None) else "pass"


def _schema(module: str) -> moxi_config.Schema:
    from moxi import modules

    found = modules.load(module)
    schema = moxi_config.schema_for(found) if found.state == modules.PRESENT else None
    if schema is None:
        raise AssertionError(f"module {module} is {found.state} or has no settings")
    return schema


def check_setting_keys(module: str, guards: Any,
                       samples: Mapping[str, Iterable[Sample]], *,
                       left_out: Mapping[str, Mapping[str, str]] | None = None,
                       also: Mapping[str, Iterable[Callable[[Any], Any]]] | None = None,
                       schema: moxi_config.Schema | None = None) -> None:
    """Raise `AssertionError`, naming everything wrong, unless `guards.SETTING_KEYS` names
    each setting of `module` that each guard of `guards.GUARDS` reads.

    `samples` holds each guard's sample calls by its name; a guard with a judge needs one
    at least. `left_out` holds, by guard, each key it reads that isn't named, with the
    reason. `also` holds, by guard, what runs on its calls beside its judge. `schema` is
    the module's settings schema, read from its announcement when None.

    It fails for a guard `SETTING_KEYS` doesn't name, a name there that is no guard's, a
    key read that is neither named nor left out, a named key the module doesn't declare or
    that an environment variable overrides, a left-out key with no reason, or that is named
    too, or that is no longer read, and a sample whose judge answers something else."""
    schema = schema if schema is not None else _schema(module)
    wrong: list[str] = []
    keys = getattr(guards, "SETTING_KEYS", None)
    if not isinstance(keys, Mapping):
        raise AssertionError(f"{module}'s guards have no SETTING_KEYS beside GUARDS")
    left_out, also = left_out or {}, also or {}
    names = [g.name for g in guards.GUARDS]
    for what, given in (("SETTING_KEYS", keys), ("samples", samples),
                        ("left_out", left_out), ("also", also)):
        wrong += [f"{what} names {n}, which is no guard of {module}'s"
                  for n in given if n not in names]
    for guard in guards.GUARDS:
        if guard.name not in keys:
            wrong.append(f"{guard.name}: SETTING_KEYS doesn't name it")
            continue
        named = keys[guard.name]
        if not isinstance(named, tuple) or not all(isinstance(k, str) for k in named):
            wrong.append(f"{guard.name}: its SETTING_KEYS entry is not a tuple of names")
            continue
        wrong += [f"{guard.name}: {why}" for why in (
            *_undeclared(module, schema, named),
            *_unnamed(module, guard, named, list(samples.get(guard.name, ())),
                      left_out.get(guard.name, {}), also.get(guard.name, ())))]
    if wrong:
        raise AssertionError("\n".join([f"{module}'s SETTING_KEYS:", *wrong]))


def _undeclared(module: str, schema: moxi_config.Schema, named: tuple[str, ...]
                ) -> Iterator[str]:
    for name in named:
        entry = schema.entry(name)
        key = schema.keys.get(entry[0] if entry else name)
        if key is None or key.retired is not None:
            yield f"it names {name}, which {module} doesn't declare"
        elif key.env:
            yield f"it names {name}, which the variable {key.env} overrides"


def _unnamed(module: str, guard: Any, named: tuple[str, ...], samples: list[Sample],
             left_out: Mapping[str, str], also: Iterable[Callable[[Any], Any]]
             ) -> Iterator[str]:
    """What the guard's samples show wrong with `named` and `left_out`."""
    reads = _Reads(module)
    if guard.switch:
        reads.keys.add(guard.switch)
    if guard.judge and not samples:
        yield "it has a judge and no sample"
    plain = moxi_config.Settings
    moxi_config.Settings = reads.settings_class()
    try:
        if guard.sessions:
            with _new_home() as env, reads.watching():
                _target(guard.sessions)(env)
        for i, sample in enumerate(samples, 1):
            with _new_home() as env:
                call = sample.make(env)
                with reads.watching():
                    if guard.sessions:
                        _target(guard.sessions)(dict(call.env) or env)
                    answer = _answer_of(_target(guard.judge), call) if guard.judge else "pass"
                    for fn in also:
                        fn(call)
            if sample.answer not in ANSWERS or answer.split(" ")[0] != sample.answer:
                yield f"sample {i} should answer {sample.answer}, and answered {answer}"
    finally:
        moxi_config.Settings = plain
    for key in sorted(reads.keys - set(named) - set(left_out)):
        yield f"it reads {key}, which its SETTING_KEYS entry doesn't name"
    for key, reason in left_out.items():
        if not reason.strip():
            yield f"{key} is left out with no reason"
        if key in named:
            yield f"{key} is named and left out"
        elif key not in reads.keys:
            yield f"{key} is left out, and no sample reads it any more"


__all__ = [
    "ANSWERS",
    "Sample",
    "check_setting_keys",
]
