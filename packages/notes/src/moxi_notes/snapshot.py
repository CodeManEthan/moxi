"""`moxi-notes-snapshot [--settle]`: one committer pass over the notes repo.

Each pass checks that notes looks after the root, builds notes' spec from config, saves
it when the saved one differs, and runs
the saved spec through repo's committer, which takes its lock once and never waits. The
timer runs this without `--settle`, as `moxi notes snapshot` does: one pass, its line
printed, no duty taken. notes' turns listener runs it detached with `--settle`, which
takes on the commit and push duties the settle steps describe (`moxi_notes.settle`).

Repo's committer writes its own records. The doctor checks whether notes looks after the
root. A failure reading notes' config or saving the spec is the doctor record `snapshot`,
and the next pass that reaches the committer clears it.

After a pass that committed, every way a pass runs (the timer, `moxi notes snapshot` and
`--settle`) exports each row whose export the commit touched, in the same process, one
after another (`export_after`; off with `export.after_snapshot`). The timer and the verb
print each export's lines after the snapshot's; `--settle` prints nothing. An export's
failure never changes the snapshot's result or exit code.

Then every pass, whether it committed or not, lands each row's cloud session branches
(`land_after`, `moxi_notes.land.after_snapshot`; off with `export.auto_land`), a row at
most once every five minutes. The timer and the verb print a line per branch landed after
the exports' lines; what landing writes is committed by the next pass, through the gates.
Landing's failure never changes the snapshot's result or exit code either.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from contextlib import ExitStack

from . import settle as _settle
from . import settings as _settings
from . import spec as _spec

#: The doctor record for a failure before the pass.
RECORD = "snapshot"


def one_pass():
    """Run one pass: `(CommitResult, spec, ran)`. `spec` is None when it could not be
    built; `ran` is True when the committer ran, so the result is its own. Never
    raises."""
    from moxi import doctor, files
    from moxi.config import ConfigError
    from moxi_repo.api import CommitResult, SpecError, commit_saved

    try:
        places = _settings.read()
    except ConfigError as exc:
        doctor.record(_settings.MODULE, f"a snapshot could not start: {exc}", key=RECORD,
                      problem="A snapshot of the notes could not start, because notes' "
                              "settings cannot be read",
                      fix_words="Show notes' settings to find what is wrong, then "
                                "correct it",
                      fix_command=["moxi", "config", "notes"])
        return CommitResult("error", str(exc), spec=_spec.NAME), None, False
    try:
        looks_after_root = _spec.agreed(places.root)
    except _spec.AgreementUnreadable as exc:
        return CommitResult("error", f"Git registrations in {places.root} can't be read: {exc}",
                            spec=_spec.NAME), None, False
    if not looks_after_root:
        return CommitResult("refused", f"notes leaves {places.root} alone. "
                            "Run moxi notes setup to have it looked after.",
                            spec=_spec.NAME), None, False
    spec = _spec.build(places)
    try:
        _spec.ensure_saved(spec)
    except files.LockTimeout:
        return CommitResult("busy", "another pass holds the committer's lock",
                            spec=_spec.NAME), spec, False
    except (SpecError, OSError) as exc:
        doctor.record(_settings.MODULE, f"a snapshot of {spec.root} could not start: "
                                        f"{exc}", key=RECORD,
                      problem="A snapshot of the notes could not start, because its "
                              "settings could not be saved in the notes repo",
                      fix_words="Run notes' setup, which saves them and says what "
                                "stops it",
                      fix_command=["moxi", "notes", "setup"])
        return CommitResult("error", str(exc), spec=_spec.NAME), spec, False
    result = commit_saved(spec.root, _spec.NAME)
    doctor.clear(_settings.MODULE, RECORD)
    return result, spec, True


def export_after(result, spec, *, say=None) -> list:
    """After a pass that committed, the export of each row its commit touched
    (`moxi_notes.export.after_snapshot`): a list of `moxi_notes.export.Ran`. Each pass's
    line and its further lines, indented, go to `say` when given. Never raises."""
    if result.status != "committed" or spec is None or not result.files:
        return []
    try:
        from . import export

        places = _followup_places(spec)
        if places is None:
            return []
        rans = export.after_snapshot(result.files, places=places)
    except Exception:  # noqa: BLE001 - the snapshot's own result stands
        return []
    if say is not None:
        for ran in rans:
            say(ran.line)
            for line in ran.lines:
                say(f"  {line}")
    return rans


def land_after(spec, *, say=None) -> list:
    """After any pass whose spec could be built, land each row's cloud session branches
    (`moxi_notes.land.after_snapshot`): a list of `moxi_notes.land.Landing`. Each line
    goes to `say` when given. Never raises."""
    if spec is None:
        return []
    try:
        from . import land

        places = _followup_places(spec)
        if places is None:
            return []
        landings = land.after_snapshot(places=places)
    except Exception:  # noqa: BLE001 - the snapshot's own result stands
        return []
    if say is not None:
        for landing in landings:
            for line in landing.lines:
                say(line)
    return landings


def _followup_places(spec):
    from .resolve import same

    places = _settings.read()
    if same(places.root, spec.root) and _spec.agreed(places.root):
        return places
    return None


class Real:
    """The settle steps' ops for a real process: the wall clock, real passes, the runtime
    files and the doctor."""

    def __init__(self, *, now=time.time, pass_fn=one_pass):
        from moxi import paths

        self.now = now
        self._pass = pass_fn
        self.spec = None
        self.dir = paths.Layout(_settings.MODULE).runtime_dir()
        self._lock = ExitStack()

    def run_pass(self):
        start = self.now()
        result, spec, ran = self._pass()
        end = self.now()
        if spec is not None:
            self.spec = spec
        export_after(result, spec)
        land_after(spec)
        unpushed = (result.status == "committed" and spec is not None
                    and spec.push is not None and not result.pushed)
        return _settle.Pass(status=result.status, start=start, end=end,
                            held_lock=ran and result.status != "busy",
                            unpushed=unpushed,
                            interval=float(spec.min_interval_s) if spec else 0.0,
                            backoff=float(spec.push_backoff_s) if spec else 300.0,
                            line=result.line())
        yield  # a generator, so the steps can `yield from` it

    def _requests(self):
        return self.dir / _settle.REQUESTS

    def read(self):
        try:
            return _parse(self._requests().read_bytes())
        except OSError:
            return (None, 0)

    def raise_request(self):
        from moxi import files

        seen = []

        def bump(old):
            gen, asked = _parse(old) if old is not None else (None, 0)
            if gen is None:
                gen, asked = uuid.uuid4().hex, 0
            seen.append((gen, asked + 1))
            return json.dumps({"gen": gen, "asked": asked + 1}).encode()

        files.private_dir(self.dir)
        files.update(self._requests(), bump)
        return seen[-1]

    def try_lock(self) -> bool:
        from moxi import files

        files.private_dir(self.dir)
        try:
            self._lock.enter_context(files.lock(self.dir / _settle.LOCK, timeout_s=0))
        except (files.LockTimeout, RuntimeError):
            return False
        return True

    def release(self) -> None:
        self._lock.close()

    def last_commit(self):
        if self.spec is None:
            return None
        from moxi_repo.api import last_commit_time

        try:
            return last_commit_time(self.spec.root, self.spec.author)
        except Exception:  # noqa: BLE001 - no answer means no wait
            return None

    def give_up(self, text: str) -> None:
        from moxi import doctor

        push = text == _settle.PUSH_RECORD_TEXT
        doctor.record(_settings.MODULE, text, key=_settle.RECORD,
                      problem=("The notes repo stayed locked for 5 minutes, so a "
                               "snapshot's push has not gone out yet" if push else
                               "The notes repo stayed locked for 5 minutes, so the last "
                               "edits of ended sessions are not committed"),
                      fix_words=("Run a snapshot by hand, which pushes what waits"
                                 if push else
                                 "Run a snapshot by hand, which commits what waits"),
                      fix_command=["moxi", "notes", "snapshot"])

    def clear_record(self) -> None:
        from moxi import doctor

        doctor.clear(_settings.MODULE, _settle.RECORD)


def _parse(raw: bytes):
    try:
        data = json.loads(raw)
        gen, asked = data["gen"], data["asked"]
        if isinstance(gen, str) and gen and isinstance(asked, int) and asked >= 0:
            return gen, asked
    except (ValueError, KeyError, TypeError):
        pass
    return (None, 0)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="moxi-notes-snapshot",
        description="Commit a snapshot of the notes repo: one pass of notes' spec through "
                    "repo's committer.")
    parser.add_argument("--settle", action="store_true",
                        help="also see an ended session's edits committed and pushed "
                             "(what notes' turns listener passes)")
    args = parser.parse_args(argv)
    if args.settle:
        _settle.run(_settle.settle(Real()))
        return 0
    result, spec, _ = one_pass()
    if result.status == "refused" and spec is None:
        return 0
    print(result.line())
    export_after(result, spec, say=print)
    land_after(spec, say=print)
    return result.exit_code


__all__ = ["RECORD", "one_pass", "export_after", "land_after", "Real", "main"]


if __name__ == "__main__":
    sys.exit(main())
