"""What other modules contribute to projects: kinds, field defaults, remove refusals and
questions about an add or a set.

A module that depends on projects declares one entry in the entry-point group
`moxi.projects`, named by the module and pointing at a small module of its own:

    [project.entry-points."moxi.projects"]
    notes = "moxi_notes.projects_link"

That module declares `INTERFACE`, the version of this contract it implements; this code
reads versions 1 to 4. Interface 1 offers either or both of:

- `KINDS`: a mapping of kind name to `(doc, check)`. `check(fields)` gets the proposed row
  as a dict (`key`, `root`, `kind`, `lead`, `notes_root`, `dirs`) and returns a sentence
  refusing it, or None.
- `refuse_remove(project)`: gets the `moxi_projects.api.Project` about to be removed and
  returns one sentence naming what still holds it and the command that frees it, or None.

Interface 2 is interface 1 plus, each optional:

- `prepare(fields)`: gets the fields `add` was given by the user (always `key` and `kind`,
  and whichever of `root`, `lead`, `notes_root` and `dirs` the user passed; never another
  module's defaults) and returns a dict of defaults, or None. Under interfaces 2 and 3 it
  may default only `root` and `notes_root`; each value is a string, an absolute path, or
  None for no default.
- a `KINDS` value of three, `(doc, check, mint)`, where `mint` says how `add --create`
  makes a root of that kind: `"git"` (a directory, then `git init`), `"dir"` (a directory
  only) or `"refuse"`. A value of two means `"git"`. Under interface 1 a value of three is
  the wrong length.

Interface 3 is interface 2 plus, offered both or neither:

- `questions(fields)`: gets the project as a dict (`key`, `root`, `kind`, `lead`,
  `notes_root`, and `mint`, the mint `add --create` makes, or None). A page read can ask
  before the write, so `lead` may be a name typed so far. At a set, an opted-in link also
  gets `changed`, a list of field names that changed (or would change on a page read).
  The function returns a list of questions, or None. Each is a dict: `key` (a name unique
  within the module: a lower-case letter, then lower-case letters, digits and `_`),
  `text` (one plain sentence), `later` (the command that sets it later), and, each
  optional, `choices` (a list of answers; none means any text),
  `suggested` (the answer offered as the default), `preset` (an answer already settled,
  say by a setting: projects acts on it without asking) and `after` (`[key, value]`: put
  only once the module's earlier question `key` is answered `value`). A `suggested` or
  `preset` must be one of the choices, where there are choices. Read as a
  `moxi_projects.api.Question`.
- `answer(project, key, value)`: acts on the answer `value` to the question `key` after
  the row is written. It may return one sentence saying what it did, or None. It may
  write: it runs after the add or set, outside the store's lock. If it raises, the project
  keeps the written row and the reply names the failure and the question's `later`.

A link can also declare `ASKS_ON_SET = True` to receive set questions. Projects checks
it as a bool from interface 3 onward. Omit it or set it to False to ask only on add.

A link can also offer `on_removed(project)`, read from interface 3 onward, as
`ASKS_ON_SET` is: it gets the `moxi_projects.api.Project` a remove just took away, after
the row is gone and outside the store's lock, so that the module lets go of what it keeps
under the project's key. It may write. It returns None, or one sentence naming what it
could not let go of and the command that does. A remove that has deleted the row stands
whatever this does: a sentence it returns, and one that names the module when it raises
or answers other than a sentence or None, goes into the remove's answer.

A link can also offer `mark_public(project, github)`, read from interface 3 onward, as
`on_removed` is: it gets the `moxi_projects.api.Project` whose folder was just connected to
a new public GitHub repo, and `github`, that repo's `ACCOUNT/NAME`, and turns on the module's
check for a public repo there. It returns the lines to show the person, a list of strings,
never empty. It runs git and writes the repo's own Git config, so it may start a
subprocess and write; it runs no network call. Whatever it raises goes to the caller, the
page's `POST /api/github-create`, which keeps the repo and says the check is off.

Interface 4 is interface 3 and lets `prepare(fields)` also default `dirs`, a mapping of
directory name (valid by `rules.check_dir_name`) to a path string (absolute, or relative
with no `..` part) or None for no default.

Every other contribution function does local reads only: no subprocess, no network, no
writes. `answer`, `on_removed` and `mark_public` are the ones that may write, as each says.

The group is read afresh by every `load()`, so a long-lived process sees a module
installed after it started. The read API's `list_projects`, `get` and `for_path` never
read it.

A broken contribution blocks only the acts it bears on, and every block names the module
and the fix (repair it or uninstall it):

- An entry that won't load (its import fails, its `INTERFACE` is not 1 to 4, its `KINDS`
  is not a mapping, its `ASKS_ON_SET` is not a bool, a function it offers is not callable,
  or it offers one of `questions` and `answer` without the other) blocks `remove`, since it
  can't say whether it holds the project, and `add` or `set` of a kind no loaded entry
  declares, since it may be that kind's home (for a `set`, whether the set names the kind
  or the row keeps it).
- Any other `add` goes ahead without it. Its `prepare` is not called, so it fills no
  field and checks nothing, and the add's answer carries a warning that names every
  entry skipped and the fix.
- A kind declared twice, by two modules or by one module over a built-in kind, or
  declared with a value of the wrong shape, blocks `add` and `set` of that kind alone,
  and `set` of any field on a row of that kind. A blocked kind is not among the kinds
  found; it is named among the broken ones.
- A `questions` that raises or answers out of shape puts none of its module's questions:
  the written row stays and the reply carries a warning naming the module and the fix.
"""

from __future__ import annotations

import importlib
import os
import re
from collections.abc import Callable, Mapping, Sequence

import moxi.modules

from . import api
from .api import DEFAULT_KIND, Kind, Kinds, Project, Question
from .errors import Broken, Refused, Usage
from .rules import (check_agent, check_dir_name, check_dir_path, check_key,
                    check_kind_name, check_root)

#: The entry-point group other modules contribute through.
GROUP = "moxi.projects"
#: The versions of the contract this code reads.
INTERFACES = frozenset({1, 2, 3, 4})
#: How `add --create` may make a root.
MINTS = ("git", "dir", "refuse")
#: The fields a `prepare` may default (interface 4 adds `dirs`).
DEFAULTABLE = (
    "dirs",
    "notes_root",
    "root",
)
_DEFAULTABLE_V2 = ("root", "notes_root")
#: The kinds projects itself declares: labels, with no rule on their roots.
BUILT_IN = {
    "project": "a code project: a directory, usually a git repository",
    "agent": "an agent's home directory",
}
#: The module name built-in kinds carry.
OWN = "projects"


def _fix(module: str) -> str:
    return f"repair {module} or uninstall it (`moxi uninstall {module}`)"


def _describe(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {text[0]}" if text else type(exc).__name__


class Declared:
    """One kind as declared: the public `Kind`, and its `check` (None for a built-in)."""

    __slots__ = ("kind", "check")

    def __init__(self, kind: Kind, check: Callable[[dict], object] | None):
        self.kind = kind
        self.check = check

    @property
    def name(self) -> str:
        return self.kind.name

    @property
    def module(self) -> str:
        return self.kind.module

    def check_row(self, row: Mapping[str, object],
                  supplied: Mapping[str, tuple[str, str]] | None = None) -> None:
        """Run the kind's check on `row`, the row about to be written. A refusal raises
        `Refused` (exit 3), saying which module supplied any defaulted field in
        `supplied` (`{field: (value, module)}`); a check that raises, or answers with
        something other than a sentence or None, raises `Broken` (exit 1)."""
        if self.check is None:
            return
        try:
            said = self.check(dict(row))
        except Exception as exc:  # noqa: BLE001 - a raising check is the module's fault
            raise Broken(self.module, f"{self.module}'s check of kind {self.name!r} "
                                      f"raised {_describe(exc)}", _fix(self.module)) from exc
        if said is None:
            return
        if not isinstance(said, str) or not said.strip():
            raise Broken(self.module, f"{self.module}'s check of kind {self.name!r} answered "
                                      f"{said!r}, not a sentence or None", _fix(self.module))
        by = "".join(f" ({field} supplied by {module})"
                     for field, (_value, module) in sorted((supplied or {}).items()))
        raise Refused(f"kind {self.name!r} ({self.module}) refuses the row: "
                      f"{said.strip()}{by}",
                      "change the fields it names" + (", or pass them yourself" if by else ""))


class Contribution:
    """One entry of the group that loaded: its module, interface and offerings."""

    __slots__ = ("module", "name", "interface", "kinds", "bad_kinds", "refuse_remove",
                 "prepare", "questions", "answer", "asks_on_set", "on_removed",
                 "mark_public")

    def __init__(self, module: str, name: str, interface: int,
                 kinds: dict[str, Declared], bad_kinds: dict[str, str],
                 refuse_remove: Callable | None, prepare: Callable | None,
                 questions: Callable | None = None, answer: Callable | None = None, *,
                 asks_on_set: bool = False, on_removed: Callable | None = None,
                 mark_public: Callable | None = None):
        self.module = module
        self.name = name
        self.interface = interface
        self.kinds = kinds
        self.bad_kinds = bad_kinds
        self.refuse_remove = refuse_remove
        self.prepare = prepare
        self.questions = questions
        self.answer = answer
        self.asks_on_set = asks_on_set
        self.on_removed = on_removed
        self.mark_public = mark_public


def _kind_value(module: str, name: str, value: object, interface: int
                ) -> tuple[Declared | None, str | None]:
    """A `KINDS` value read as a `Declared`, or the reason it has the wrong shape."""
    try:
        check_kind_name(name)
    except Refused as exc:
        return None, exc.reason
    lengths = (2,) if interface == 1 else (2, 3)
    if not isinstance(value, tuple | list) or len(value) not in lengths:
        want = "(doc, check)" if interface == 1 else "(doc, check) or (doc, check, mint)"
        return None, (f"kind {name!r}: its value is {value!r}; interface {interface} takes "
                      f"{want}")
    doc, check, *rest = value
    mint = rest[0] if rest else "git"
    if not isinstance(doc, str):
        return None, f"kind {name!r}: its doc is {doc!r}, not a string"
    if not callable(check):
        return None, f"kind {name!r}: its check is {check!r}, not callable"
    if mint not in MINTS:
        return None, (f"kind {name!r}: its mint is {mint!r}, not one of "
                      f"{', '.join(MINTS)}")
    return Declared(Kind(name=name, doc=doc, module=module, mint=mint), check), None


def _read(ext: moxi.modules.Extension) -> Contribution:
    """Load one entry, or raise `ValueError` with the reason it won't load."""
    try:
        target = ext.load()
    except moxi.modules.ExtensionError as exc:
        raise ValueError(exc.reason) from exc
    interface = getattr(target, "INTERFACE", None)
    if isinstance(interface, bool) or interface not in INTERFACES:
        raise ValueError(f"its INTERFACE is {interface!r}; this version of projects reads "
                         f"{' and '.join(str(i) for i in sorted(INTERFACES))}")
    declared = getattr(target, "KINDS", None)
    if declared is None:
        declared = {}
    if not isinstance(declared, Mapping):
        raise ValueError(f"its KINDS is {type(declared).__name__}, not a mapping")
    refuse_remove = getattr(target, "refuse_remove", None)
    if refuse_remove is not None and not callable(refuse_remove):
        raise ValueError("its refuse_remove is not callable")
    prepare = getattr(target, "prepare", None) if interface >= 2 else None
    if prepare is not None and not callable(prepare):
        raise ValueError("its prepare is not callable")
    questions = getattr(target, "questions", None) if interface >= 3 else None
    answer = getattr(target, "answer", None) if interface >= 3 else None
    asks_on_set = getattr(target, "ASKS_ON_SET", False) if interface >= 3 else False
    if not isinstance(asks_on_set, bool):
        raise ValueError("its ASKS_ON_SET is not a bool")
    on_removed = getattr(target, "on_removed", None) if interface >= 3 else None
    mark_public = getattr(target, "mark_public", None) if interface >= 3 else None
    for name, offered in (("questions", questions), ("answer", answer),
                          ("on_removed", on_removed), ("mark_public", mark_public)):
        if offered is not None and not callable(offered):
            raise ValueError(f"its {name} is not callable")
    if (questions is None) != (answer is None):
        have, lacks = ("questions", "answer") if answer is None else ("answer", "questions")
        raise ValueError(f"it offers {have} without {lacks}; interface 3 takes both or "
                         "neither")
    kinds: dict[str, Declared] = {}
    bad: dict[str, str] = {}
    for name, value in declared.items():
        if not isinstance(name, str):
            raise ValueError(f"its KINDS holds the name {name!r}, not a string")
        good, reason = _kind_value(ext.module, name, value, interface)
        if good is not None:
            kinds[name] = good
        else:
            bad[name] = reason
    return Contribution(ext.module, ext.name, interface, kinds, bad, refuse_remove, prepare,
                        questions, answer, asks_on_set=asks_on_set,
                        on_removed=on_removed, mark_public=mark_public)


class Contributions:
    """What the group held at one reading: the entries that loaded, and those that won't
    as `(module, reason)` pairs."""

    def __init__(self, loaded: list[Contribution], unloadable: list[tuple[str, str]]):
        self.loaded = tuple(loaded)
        self.unloadable = tuple(unloadable)
        self._table = self._build()

    def _build(self) -> dict[str, tuple[Declared | None, str | None, tuple[str, ...]]]:
        """Each kind name: `(declared, None, modules)` when it may be used, or
        `(None, reason, modules)` when it is blocked."""
        claims: dict[str, list[tuple[str, Declared | None, str | None]]] = {}
        for name, doc in BUILT_IN.items():
            claims[name] = [(OWN, Declared(Kind(name=name, doc=doc, module=OWN,
                                                 mint="git"), None), None)]
        for c in self.loaded:
            for name, declared in c.kinds.items():
                claims.setdefault(name, []).append((c.module, declared, None))
            for name, reason in c.bad_kinds.items():
                claims.setdefault(name, []).append((c.module, None, reason))
        table = {}
        for name, claimants in claims.items():
            modules = tuple(module for module, _d, _r in claimants)
            if len(claimants) > 1:
                if name in BUILT_IN:
                    others = ", ".join(m for m in modules if m != OWN)
                    reason = (f"kind {name!r} is built in to projects and {others} declares "
                              "it again")
                else:
                    reason = f"kind {name!r} is declared by {', '.join(modules)}"
                table[name] = (None, reason, modules)
                continue
            _module, declared, reason = claimants[0]
            table[name] = (declared, reason, modules)
        return table

    def kinds(self) -> Kinds:
        """The kinds that may be used, by name, and every unloadable entry and blocked
        kind as `(module, reason)` pairs."""
        found = tuple(declared.kind for name, (declared, _r, _m) in sorted(self._table.items())
                      if declared is not None)
        broken = list(self.unloadable)
        for name, (declared, reason, modules) in sorted(self._table.items()):
            if declared is None:
                broken.extend((module, reason) for module in modules if module != OWN)
        return Kinds(found=found, broken=tuple(broken))

    def names(self) -> frozenset[str]:
        """Every kind name some module declares, usable or blocked."""
        return frozenset(self._table)

    def blocked(self) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
        """Each blocked kind as `(name, reason, modules)`, by name; `modules` leaves out
        projects itself."""
        return tuple((name, reason, tuple(m for m in modules if m != OWN))
                     for name, (declared, reason, modules) in sorted(self._table.items())
                     if declared is None)

    def require_loaded(self, act: str) -> None:
        """`Broken` when any entry won't load: `remove` stops past it, since it could hold
        the project."""
        if not self.unloadable:
            return
        modules = tuple(dict.fromkeys(module for module, _r in self.unloadable))
        why = "; ".join(f"{module}: {reason}" for module, reason in self.unloadable)
        raise Broken(modules, f"{act} can't go ahead while a contribution to projects "
                              f"won't load ({why})",
                     "; ".join(_fix(m) for m in modules))

    def skipped(self) -> str | None:
        """The warning an `add` carries while some entry won't load, naming every one
        skipped, why, and the fix; None while every entry loaded."""
        if not self.unloadable:
            return None
        modules = tuple(dict.fromkeys(module for module, _r in self.unloadable))
        why = "; ".join(f"{module}: {reason}" for module, reason in self.unloadable)
        one = len(modules) == 1
        names = modules[0] if one else f"{', '.join(modules[:-1])} and {modules[-1]}"
        return (f"skipped {names}, which won't load ({why}), so "
                f"{'its' if one else 'their'} defaults and checks were not applied; fix: "
                + "; ".join(_fix(m) for m in modules))

    def kind(self, name: str, act: str) -> Declared:
        """The kind `name` for `act` (`add` or `set`), or why it can't be used.

        A blocked kind raises `Broken` (exit 1). An unknown kind raises `Refused` (exit 3)
        when every entry loaded, and `Broken` naming the unloadable modules when some
        entry won't load, since that entry may be its home."""
        entry = self._table.get(name)
        if entry is not None:
            declared, reason, modules = entry
            if declared is not None:
                return declared
            culprits = tuple(m for m in modules if m != OWN)
            fix = ("; ".join(_fix(m) for m in culprits) if len(culprits) == 1
                   else f"uninstall all but one of {', '.join(culprits)}")
            raise Broken(culprits, f"{act} of kind {name!r} is blocked: {reason}", fix)
        if self.unloadable:
            modules = tuple(dict.fromkeys(module for module, _r in self.unloadable))
            raise Broken(modules, f"kind {name!r} is unknown, and {', '.join(modules)} "
                                  "won't load, so it may be the kind's home",
                         "; ".join(_fix(m) for m in modules))
        raise Refused(f"kind {name!r} is unknown",
                      "`moxi projects kinds` lists the kinds; a module may contribute more")

    def defaults(self, fields: Mapping[str, object], *,
                 notes_installed: bool | None = None) -> dict[str, tuple[str, str]]:
        """The defaults the contributions supply for an `add` given `fields`, as
        `{field: (value, module)}` (directory entries keyed as `dirs.<name>`).

        Every loaded interface 2+ entry's `prepare` is called with a copy of the user's
        `fields`; an entry that won't load is skipped (`skipped` says so). A default fills
        only a field (or `dirs` entry) the user left unset: a default for a field in
        `fields` is neither merged nor compared. A value of None is no default. Under
        interfaces 2 and 3 a default may name only `root` and `notes_root`, each an
        absolute path given as a string; interface 4 also takes `dirs`, a mapping of
        directory name to a path string (absolute, or relative with no `..` part) or None.
        A `notes_root` default is dropped unchecked while notes is not installed
        (`notes_installed` overrides that test). Any other name, a value of the wrong
        shape, an invalid path, or a `prepare` that raises or answers other than a dict
        or None is `Broken` naming the module. Two modules defaulting one field or `dirs`
        entry to different values is `Broken` naming both; the user settles it by passing
        the field.
        """
        proposals: dict[str, list[tuple[str, str]]] = {}
        dir_proposals: dict[str, list[tuple[str, str]]] = {}
        user_dirs = fields.get("dirs") or {}
        for c in self.loaded:
            if c.prepare is None:
                continue
            call_fields = dict(fields)
            if "dirs" in call_fields:
                call_fields["dirs"] = dict(call_fields["dirs"])
            try:
                said = c.prepare(call_fields)
            except Exception as exc:  # noqa: BLE001 - a raising prepare is the module's
                raise Broken(c.module, f"{c.module}'s prepare raised {_describe(exc)}",
                             _fix(c.module)) from exc
            if said is None:
                continue
            if not isinstance(said, Mapping):
                raise Broken(c.module, f"{c.module}'s prepare answered "
                                       f"{type(said).__name__}, not a dict or None",
                             _fix(c.module))
            allowed = DEFAULTABLE if c.interface >= 4 else _DEFAULTABLE_V2
            for name, value in said.items():
                if name not in allowed:
                    allowed_words = ("root, notes_root and dirs" if c.interface >= 4
                                     else "root and notes_root")
                    raise Broken(c.module, f"{c.module}'s prepare defaults {name!r}; a "
                                           f"default may name only {allowed_words}",
                                 _fix(c.module))
                if value is None:
                    continue
                if name == "dirs":
                    if not isinstance(value, Mapping):
                        raise Broken(c.module, f"{c.module}'s prepare defaults dirs to "
                                               f"{value!r}, not a dict or None",
                                     _fix(c.module))
                    for dir_name, dir_path in value.items():
                        try:
                            checked_name = check_dir_name(dir_name)
                        except Refused as exc:
                            raise Broken(c.module, f"{c.module}'s prepare defaults dir "
                                                   f"{dir_name!r}: {exc.reason}",
                                         _fix(c.module)) from exc
                        if dir_path is None:
                            continue
                        if not isinstance(dir_path, str):
                            raise Broken(c.module, f"{c.module}'s prepare defaults dir "
                                                   f"{checked_name!r} to {dir_path!r}, "
                                                   "not a string", _fix(c.module))
                        if checked_name in user_dirs:
                            continue
                        try:
                            checked_path = check_dir_path(dir_path, checked_name)
                        except Refused as exc:
                            raise Broken(c.module, f"{c.module}'s prepare defaults dir "
                                                   f"{checked_name!r} to {dir_path!r}: "
                                                   f"{exc.reason}",
                                         f"{_fix(c.module)}, or pass --dir "
                                         f"{checked_name}=PATH yourself") from exc
                        dir_proposals.setdefault(checked_name, []).append(
                            (checked_path, c.module))
                    continue
                if name == "notes_root":
                    if notes_installed is None:
                        notes_installed = notes_present()
                    if not notes_installed:
                        continue
                if not isinstance(value, str):
                    raise Broken(c.module, f"{c.module}'s prepare defaults {name} to "
                                           f"{value!r}, not a string", _fix(c.module))
                if fields.get(name) is not None:
                    continue
                if not os.path.isabs(value) or "\0" in value:
                    raise Broken(c.module, f"{c.module}'s prepare defaults {name} to "
                                           f"{value!r}, not an absolute path",
                                 f"{_fix(c.module)}, or pass --{name.replace('_', '-')} "
                                 "yourself")
                proposals.setdefault(name, []).append((os.path.normpath(value), c.module))
        out: dict[str, tuple[str, str]] = {}
        for name, said in proposals.items():
            values = {os.path.normcase(value) for value, _m in said}
            if len(values) > 1:
                modules = tuple(dict.fromkeys(module for _v, module in said))
                spelled = "; ".join(f"{module} says {value}" for value, module in said)
                raise Broken(modules, f"the modules disagree on the default {name}: "
                                      f"{spelled}",
                             f"pass --{name.replace('_', '-')} yourself to settle it")
            out[name] = said[0]
        for dir_name, said in dir_proposals.items():
            values = {os.path.normcase(value) for value, _m in said}
            if len(values) > 1:
                modules = tuple(dict.fromkeys(module for _v, module in said))
                spelled = "; ".join(f"{module} says {value}" for value, module in said)
                raise Broken(modules, f"the modules disagree on the default dir "
                                      f"{dir_name!r}: {spelled}",
                             f"pass --dir {dir_name}=PATH yourself to settle it")
            out[f"dirs.{dir_name}"] = said[0]
        return out

    def remove_refusals(self, project: Project) -> list[tuple[str, str]]:
        """Every contribution's refusal to remove `project`, as `(module, sentence)`
        pairs; empty when none holds it.

        Refuses first, as `remove` does, while any entry won't load. A `refuse_remove`
        that raises, or answers other than a sentence or None, is `Broken` naming the
        module. Ask this outside any write transaction, so a slow contribution never holds
        the store's lock."""
        self.require_loaded("remove")
        out = []
        for c in self.loaded:
            said = _ask_remove(c, project)
            if said is not None:
                out.append((c.module, said))
        return out

    def remove_check(self, project: Project) -> list[tuple[str, str, str | None]]:
        """What a remove of `project` would meet from the contributions now, as
        `(module, sentence, fix)` rows, without stopping at the first: each entry that
        won't load (its reason and fix), then each loaded one's refusal (its sentence,
        which carries its own fix, so `fix` is None), or, for a `refuse_remove` that
        raises or answers out of shape, the reason and fix of that `Broken`. Empty when
        a remove would meet none. Never raises for a contribution's fault. Ask this
        outside any write transaction, as `remove_refusals`."""
        out: list[tuple[str, str, str | None]] = [
            (module, reason, _fix(module)) for module, reason in self.unloadable]
        for c in self.loaded:
            try:
                said = _ask_remove(c, project)
            except Broken as exc:
                out.append((c.module, exc.reason, exc.fix))
                continue
            if said is not None:
                out.append((c.module, said, None))
        return out

    def tell_removed(self, project: Project) -> list[str]:
        """Tell every loaded entry that offers `on_removed` that `project` was removed,
        in load order, each whatever the one before it did. Returns the sentences for the
        remove's answer: each one an entry returned, and, for an entry that raised or
        answered other than a sentence or None, one naming the module, what it said and
        the fix. Never raises: the row is gone already. Call it after the delete's write,
        outside any write transaction, since an entry may write."""
        said: list[str] = []
        for c in self.loaded:
            if c.on_removed is None:
                continue
            try:
                answer = c.on_removed(project)
            except Exception as exc:  # noqa: BLE001 - a raising link never undoes a remove
                fix = getattr(exc, "fix", None)
                said.append(f"{c.module} could not be told that project {project.key!r} "
                            f"was removed ({_describe(exc)}), so what it keeps under "
                            f"that name stays; fix: "
                            f"{fix if isinstance(fix, str) and fix else _fix(c.module)}")
                continue
            if answer is None:
                continue
            if not isinstance(answer, str) or not answer.strip():
                said.append(f"{c.module}'s on_removed answered {answer!r}, not a sentence "
                            f"or None, so what it keeps under the name "
                            f"{project.key!r} may stay; fix: {_fix(c.module)}")
                continue
            said.append(_one_line(answer))
        return said

    @property
    def offers_mark_public(self) -> bool:
        """Whether a loaded entry offers `mark_public`."""
        return any(c.mark_public is not None for c in self.loaded)

    def mark_public(self, project: Project, github: str) -> list[str]:
        """Call `mark_public(project, github)` of every loaded entry that offers it, in
        load order, and give back their lines together. Raises whatever one raises, and
        `ValueError` for one that answers other than a list of strings that isn't empty;
        an entry after it isn't called then."""
        lines: list[str] = []
        for c in self.loaded:
            if c.mark_public is None:
                continue
            said = c.mark_public(project, github)
            if (not isinstance(said, list) or not said
                    or not all(isinstance(line, str) for line in said)):
                raise ValueError(f"{c.module}'s mark_public answered {said!r}, not a list "
                                 "of lines")
            lines += said
        return lines

    def questions(self, fields: Mapping[str, object]
                  ) -> tuple[tuple[Question, ...], list[str]]:
        """The questions for `fields` in load order. If `changed` is in `fields`, only
        links that opt into set questions are asked. A module whose questions raise or
        answer out of shape gets a warning and contributes no questions."""
        found: list[Question] = []
        warnings: list[str] = []
        on_set = "changed" in fields
        for c in self.loaded:
            if c.questions is None or (on_set and not c.asks_on_set):
                continue
            try:
                said = c.questions(dict(fields))
            except Exception as exc:  # noqa: BLE001 - a raising questions is the module's
                warnings.append(_skipped_questions(c.module, f"raised {_describe(exc)}"))
                continue
            try:
                found.extend(_read_questions(c.module, said))
            except ValueError as exc:
                warnings.append(_skipped_questions(c.module, str(exc)))
        return tuple(found), warnings

    def settle(self, questions: Sequence[Question], project: Project, *,
               given: Mapping[tuple[str, str], str] | None = None,
               ask: Callable[[Question], str | None] | None = None,
               on_set: bool = False) -> Settled:
        """Answer `questions` for the project just written and act on each answer.

        In order, each question whose `after` is met (its earlier question answered that
        value; else it is passed over) takes its `preset`, else the answer in `given`
        (keyed by `(module, key)`), else what `ask` returns (None for no answer). One
        with no answer is not asked: `Settled.asked` gets a line naming the command that
        sets it later. An answer that isn't one of the choices (matched ignoring case and
        surrounding spaces), or an `answer` that raises, keeps the written row and
        puts a warning naming the failure and that command."""
        by_module = {c.module: c for c in self.loaded if c.answer is not None}
        settled = Settled()
        values: dict[tuple[str, str], str] = {}
        for q in questions:
            if q.after is not None and values.get((q.module, q.after[0])) != q.after[1]:
                continue
            value = q.preset
            if value is None and given is not None:
                value = given.get((q.module, q.key))
            if value is None and ask is not None:
                value = ask(q)
            if value is None:
                settled.asked.append(asked_line(q))
                continue
            try:
                value = _choice(q, value)
            except ValueError as exc:
                settled.warnings.append(f"{q.module} can't take {value!r} for {q.key!r}: "
                                        f"{exc}; to set it: {q.later}")
                continue
            values[(q.module, q.key)] = value
            try:
                said = by_module[q.module].answer(project, q.key, value)
            except Exception as exc:  # noqa: BLE001 - a failing answer leaves the row as it is
                act = "updated" if on_set else "added"
                settled.warnings.append(f"{q.module}'s answer to {q.key!r} failed "
                                        f"({_describe(exc)}), so the project is {act} "
                                        f"without it; to set it: {q.later}")
                continue
            settled.answered.append({"module": q.module, "key": q.key, "value": value})
            if isinstance(said, str) and said.strip():
                settled.notes.append(f"{q.module}: {_one_line(said)}")
        return settled


class Settled:
    """What `Contributions.settle` came to: `answered` (`{module, key, value}` for each
    answer acted on), `asked` (a line per question not asked, naming the command that
    sets it later), `notes` (what each answer said it did) and `warnings` (an answer
    that failed or didn't fit, with that command)."""

    __slots__ = ("answered", "asked", "notes", "warnings")

    def __init__(self):
        self.answered: list[dict[str, str]] = []
        self.asked: list[str] = []
        self.notes: list[str] = []
        self.warnings: list[str] = []


def asked_line(q: Question) -> str:
    """The line naming how to answer question `q` later."""
    suggested = f" (suggested: {q.suggested})" if q.suggested is not None else ""
    return f"{q.module} asks: {q.text}{suggested}; to set it later: {q.later}"


def _choice(q: Question, value: object) -> str:
    """`value` as an answer to `q`: one of its choices as spelled there, or for a question
    with none, the text stripped. Raises `ValueError` with the reason otherwise."""
    if not isinstance(value, str):
        raise ValueError(f"an answer is text, not {type(value).__name__}")
    value = value.strip()
    if not q.choices:
        return value
    for choice in q.choices:
        if choice.casefold() == value.casefold():
            return choice
    raise ValueError(f"the answers are {', '.join(q.choices)}")


def _skipped_questions(module: str, why: str) -> str:
    return (f"skipped {module}'s questions, since its questions {why}, so none of them "
            f"was put; fix: {_fix(module)}")


#: The fields a question may give, and those it must.
_QUESTION_FIELDS = frozenset({"key", "text", "later", "choices", "suggested", "preset",
                              "after"})
_QUESTION_NEEDS = ("key", "text", "later")
#: What a question's key may be.
QUESTION_KEY = re.compile(r"[a-z][a-z0-9_]*")


def _read_questions(module: str, said: object) -> list[Question]:
    """`said`, a `questions` answer, read as `Question`s, or `ValueError` naming what is
    out of shape."""
    if said is None:
        return []
    if not isinstance(said, list | tuple):
        raise ValueError(f"answered {type(said).__name__}, not a list or None")
    out: list[Question] = []
    seen: dict[str, Question] = {}
    for item in said:
        if not isinstance(item, Mapping):
            raise ValueError(f"answered a question as {type(item).__name__}, not a dict")
        extra = set(item) - _QUESTION_FIELDS
        if extra:
            raise ValueError(f"gave a question the field {sorted(map(str, extra))[0]!r}")
        for name in _QUESTION_NEEDS:
            value = item.get(name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"gave a question no {name}")
        key = item["key"].strip()
        if not QUESTION_KEY.fullmatch(key):
            raise ValueError(f"gave a question the key {key!r}; a key is a lower-case "
                             "letter, then lower-case letters, digits and _")
        if key in seen:
            raise ValueError(f"put the question {key!r} twice")
        choices = item.get("choices") or ()
        if not isinstance(choices, list | tuple) or not all(
                isinstance(c, str) and c.strip() for c in choices):
            raise ValueError(f"gave the question {key!r} choices that aren't a list of text")
        choices = tuple(c.strip() for c in choices)
        if len({c.casefold() for c in choices}) != len(choices):
            raise ValueError(f"gave the question {key!r} one choice twice")
        picked = {}
        for name in ("suggested", "preset"):
            value = item.get(name)
            if value is not None:
                if not isinstance(value, str):
                    raise ValueError(f"gave the question {key!r} a {name} that isn't text")
                value = value.strip()
                if choices and value not in choices:
                    raise ValueError(f"gave the question {key!r} the {name} {value!r}, "
                                     "not one of its choices")
            picked[name] = value
        after = item.get("after")
        if after is not None:
            if (not isinstance(after, list | tuple) or len(after) != 2
                    or not all(isinstance(a, str) for a in after)):
                raise ValueError(f"gave the question {key!r} an after that isn't "
                                 "[key, value]")
            earlier = seen.get(after[0])
            if earlier is None:
                raise ValueError(f"put the question {key!r} after {after[0]!r}, which it "
                                 "hasn't put before it")
            if earlier.choices and after[1] not in earlier.choices:
                raise ValueError(f"put the question {key!r} after the answer {after[1]!r}, "
                                 f"not one of {after[0]!r}'s choices")
            after = (after[0], after[1])
        q = Question(module=module, key=key, text=_one_line(item["text"]), choices=choices,
                     suggested=picked["suggested"], preset=picked["preset"], after=after,
                     later=_one_line(item["later"]))
        seen[key] = q
        out.append(q)
    return out


def _ask_remove(c: Contribution, project: Project) -> str | None:
    """`c`'s sentence refusing to remove `project`, stripped, or None when it has none.
    Raises `Broken` naming the module for a `refuse_remove` that raises, or answers other
    than a sentence or None."""
    if c.refuse_remove is None:
        return None
    try:
        said = c.refuse_remove(project)
    except Exception as exc:  # noqa: BLE001 - a raising refusal is the module's
        raise Broken(c.module, f"{c.module}'s refuse_remove raised "
                               f"{_describe(exc)}", _fix(c.module)) from exc
    if said is None:
        return None
    if not isinstance(said, str) or not said.strip():
        raise Broken(c.module, f"{c.module}'s refuse_remove answered {said!r}, not "
                               "a sentence or None", _fix(c.module))
    return said.strip()


def load() -> Contributions:
    """Read the group afresh and load every entry. Never raises: an entry that won't load
    is listed in `unloadable` with the reason, on one line."""
    importlib.invalidate_caches()
    loaded: list[Contribution] = []
    unloadable: list[tuple[str, str]] = []
    for ext in moxi.modules.extensions(GROUP):
        try:
            loaded.append(_read(ext))
        except ValueError as exc:
            unloadable.append((ext.module, f"the entry {ext.name} won't load: "
                                           f"{_one_line(str(exc))}"))
        except Exception as exc:  # noqa: BLE001 - one entry never stops the reading
            text = _one_line(str(exc))
            said = f"{type(exc).__name__}: {text}" if text else type(exc).__name__
            unloadable.append((ext.module, f"the entry {ext.name} won't load: {said}"))
    return Contributions(loaded, unloadable)


def _one_line(text: str) -> str:
    """`text` with every run of whitespace, line breaks included, folded to one space, so
    a reason keeps all its lines and still prints as one."""
    return " ".join(text.split())


def notes_present() -> bool:
    """Whether notes is installed: `notes_root` is written only while it is."""
    return moxi.modules.present("notes")


def _notes_gate(*, notes_installed: bool | None) -> None:
    if not (notes_present() if notes_installed is None else notes_installed):
        raise Refused("a notes root is stored only while notes is installed",
                      "run `moxi install notes`, or leave the notes root out")


class Planned:
    """An `add` checked and ready to write: `row` (the fields `store.insert` takes),
    `supplied` (`{field: (value, module)}` for each defaulted field), `kind`, the
    `Declared` kind, whose `kind.mint` says how `--create` makes the root, and
    `warnings`, the sentences the add's answer carries (an entry skipped since it won't
    load)."""

    __slots__ = ("row", "supplied", "kind", "warnings")

    def __init__(self, row: dict, supplied: dict[str, tuple[str, str]], kind: Declared,
                 warnings: list[str] | None = None):
        self.row = row
        self.supplied = supplied
        self.kind = kind
        self.warnings = list(warnings or [])

    def insert(self, conn) -> Project:
        """Write the row on `conn`, inside the write sequence (`store.writing`). A
        refusal the store makes (a taken root, say) names the module that supplied any
        defaulted field."""
        from . import store

        try:
            return store.insert(conn, **self.row)
        except Refused as exc:
            if not self.supplied:
                raise
            raise self.annotate(exc) from exc

    def annotate(self, exc: Refused) -> Refused:
        """`exc` with the module that supplied each defaulted field named, or `exc`
        itself when no field was defaulted."""
        if not self.supplied:
            return exc
        by = "".join(f" ({field} supplied by {module})"
                     for field, (_value, module) in sorted(self.supplied.items()))
        return Refused(exc.reason + by, exc.fix)


def plan_add(key: str, *, kind: str = DEFAULT_KIND, root: str | None = None,
             lead: str | None = None, notes_root: str | None = None,
             dirs: Mapping[str, str] | None = None,
             contributions: Contributions | None = None,
             notes_installed: bool | None = None) -> Planned:
    """Check an `add` against every rule before anything is made or written.

    In order: the key's rules; a typed `notes_root` only while notes is installed
    (`notes_installed` overrides that test); while some entry won't load, a kind some
    module declares (else `Broken`, since that entry may be the kind's home); the
    defaults the loaded contributions supply for fields (and `dirs` entries) the user
    left unset, merged; a root, typed or defaulted (else `Usage`, exit 2); the root,
    notes root, dirs and lead rules; the kind, usable (`Contributions.kind`); then the
    kind's check on the merged row. Typed paths must already be absolute
    (`rules.absolutize` or `rules.expand_dir_path` makes a command line's so).

    An entry that won't load is skipped otherwise: the plan carries the warning
    `Contributions.skipped` gives.

    Whether the key or root is taken is checked by the write itself (`Planned.insert`).
    """
    key = check_key(key)
    kind = check_kind_name(kind)
    if notes_root is not None:
        _notes_gate(notes_installed=notes_installed)
    checked_dirs: dict[str, str] = {}
    if dirs is not None:
        if not isinstance(dirs, Mapping):
            raise Refused("dirs must be a mapping of name to path",
                          "pass --dir NAME=PATH")
        for dir_name, dir_path in sorted(dirs.items()):
            checked_name = check_dir_name(dir_name)
            checked_dirs[checked_name] = check_dir_path(dir_path, checked_name)
    contributions = contributions if contributions is not None else load()
    if contributions.unloadable and kind not in contributions.names():
        contributions.kind(kind, "add")
    skipped = contributions.skipped()
    fields: dict[str, object] = {"key": key, "kind": kind}
    if root is not None:
        fields["root"] = check_root(root)
    if lead is not None:
        fields["lead"] = lead
    if notes_root is not None:
        fields["notes_root"] = check_root(notes_root, "notes_root")
    if checked_dirs:
        fields["dirs"] = dict(checked_dirs)
    supplied = contributions.defaults(fields, notes_installed=notes_installed)
    row_dirs = dict(checked_dirs)
    row: dict[str, object] = {"key": key, "root": fields.get("root"), "kind": kind,
                              "lead": None if lead is None else check_agent(lead, "lead"),
                              "notes_root": fields.get("notes_root"), "dirs": row_dirs}
    for name, (value, _module) in supplied.items():
        if name.startswith("dirs."):
            row_dirs[name[len("dirs."):]] = value
        else:
            row[name] = value
    if row["root"] is None:
        unloadable = tuple(dict.fromkeys(module for module, _r in contributions.unloadable))
        maybe = (f" ({', '.join(unloadable)} won't load, and may be the one that would)"
                 if unloadable else "")
        raise Usage(f"project {key!r} needs a root, and no installed module supplies one "
                    f"for kind {kind!r}{maybe}", "pass --root DIR")
    declared = contributions.kind(kind, "add")
    declared.check_row(row, supplied)
    return Planned(row, supplied, declared, [skipped] if skipped else [])


def plan_set(key: str, *, contributions: Contributions | None = None,
             notes_installed: bool | None = None, **changes) -> Declared | None:
    """Check a `set` of `changes` on project `key` before it is written; return the kind
    whose check passed, or None when none ran.

    `changes` holds the fields named (`root`, `kind`, `lead`, `notes_root`, `dirs`; None
    clears `lead` and `notes_root`, and a `dirs` mapping maps each directory name to a
    path or None to clear it). A `set` never takes defaults. A typed `notes_root` needs
    notes installed. The row's kind, named or kept, must be usable (`Contributions.kind`)
    and has its check run on the row as it would stand. A blocked kind is `Broken`. An
    unknown kind is `Broken` while some entry won't load, since that entry may be its home
    and its check can't run. Else a named unknown kind is `Refused`, and a kept one, whose
    module is gone, stays as a label with no check. A set of a usable kind goes ahead past
    an entry that won't load. Raises `NotFound` for an unknown key.
    """
    unknown = set(changes) - {"root", "kind", "lead", "notes_root", "dirs"}
    if unknown:
        raise Usage(f"set can't change {', '.join(sorted(unknown))}",
                    "it changes root, kind, lead, notes_root and dirs")
    if changes.get("notes_root") is not None:
        _notes_gate(notes_installed=notes_installed)
    current = api.get(key)
    contributions = contributions if contributions is not None else load()
    row: dict[str, object] = {"key": current.key, "root": current.root,
                              "kind": current.kind, "lead": current.lead,
                              "notes_root": current.notes_root,
                              "dirs": dict(current.dirs)}
    for name, value in changes.items():
        if name == "dirs":
            if not isinstance(value, Mapping):
                raise Refused("dirs must be a mapping of name to path or None",
                              "pass --dir NAME=PATH or --no-dir NAME")
            updated_dirs = dict(current.dirs)
            for dir_name, dir_value in sorted(value.items()):
                checked_name = check_dir_name(dir_name)
                if dir_value is None:
                    updated_dirs.pop(checked_name, None)
                else:
                    updated_dirs[checked_name] = check_dir_path(dir_value, checked_name)
            row["dirs"] = updated_dirs
        elif value is None:
            row[name] = None
        elif name in ("root", "notes_root"):
            row[name] = check_root(value, name)
        elif name == "lead":
            row[name] = check_agent(value, "lead")
        else:
            row[name] = check_kind_name(value)
    if "kind" in changes:
        declared = contributions.kind(row["kind"], "set")
    else:
        try:
            declared = contributions.kind(row["kind"], "set")
        except Refused:
            # Unknown while every entry loaded: its module is gone, so no check is owed.
            declared = None
    if declared is not None:
        declared.check_row(row)
    return declared


__all__ = ["GROUP", "INTERFACES", "MINTS", "DEFAULTABLE", "BUILT_IN", "OWN", "Declared",
           "Contribution", "Contributions", "Settled", "Planned", "asked_line", "load",
           "notes_present", "plan_add", "plan_set"]
