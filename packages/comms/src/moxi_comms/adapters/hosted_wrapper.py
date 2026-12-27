"""Shared launch pieces for comms wrappers that run a turns host."""

from __future__ import annotations

import logging
import os
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from moxi import exit as moxi_exit
from moxi import files as moxi_files

from ..paths import claim_socket, log_dir, runtime_root
from . import headless as headless_mod
from .word import BOUND, await_word, exit_of


#: What a plan says of a launch that goes without comms' start text.
START_TEXT_OFF_LINE = "  start text comms' own is off for this launch"


def sessions_dir(env=None) -> Path:
    """The runtime parent of the directories made for wrapped sessions."""
    return runtime_root(env) / "comms-sessions"


@dataclass
class HostedLaunch:
    """The launch data shared by wrappers that start a turns host."""

    agent: object
    source: str
    cwd: str
    flags: list
    options: dict
    window: bool
    comms_path: str | None = None
    comms_path_class: str | None = None
    key: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    #: Where comms' daemon serves the tools (served), and why not where it doesn't.
    tools_url: str | None = None
    tools_why: str = ""
    #: Whether the launch asked for the tools (`--comms-tools`).
    tools_asked: bool = False
    #: Whether the agent's shell sends (`shell_send.answer`), or None where it wasn't
    #: asked: then a served launch gives the tools, and any other keeps its words files in
    #: its working folder.
    shell_answer: object = None
    resume: str | None = None
    exit_rule: headless_mod.ExitRule | None = None
    brief: str | None = None
    #: Whether the launch goes without comms' start text (`context.leaves_start_text_out`).
    start_text_off: bool = False
    #: The caller's own instructions file, for a wrapper that takes one; None for none.
    caller_instructions_path: str | None = None

    KIND: ClassVar[str] = "hosted"
    INSTRUCTIONS_NAME: ClassVar[str] = "instructions.md"
    BRIEF_NAME: ClassVar[str] = "brief.md"

    def __post_init__(self) -> None:
        # The agent carries whether its session gets comms' start text, so its adapter
        # knows it in every process, the Windows one its spec starts included.
        self.agent.without_start_text = not self.gets_start_text

    @property
    def gets_start_text(self) -> bool:
        """Whether the session gets comms' start text (`context.gets_start_text`), by
        what this wrapper writes and its harness: the agent's, else the launch's kind."""
        from ..context import gets_start_text

        return gets_start_text(off=self.start_text_off,
                               harness=getattr(self.agent, "harness", None) or self.KIND,
                               writes_layer_one=self.writes_layer_one)

    @property
    def gives_tools(self) -> bool:
        """Whether the agent gets comms' tools (given): served, and asked for or needed
        by its shell (`session.tools_given`)."""
        from .session import tools_given

        return tools_given(self.tools_url, asked=self.tools_asked, answer=self.shell_answer)

    @property
    def given_url(self) -> str | None:
        """The URL the launch stamps for comms' tools: the served one where they are
        given, else None."""
        return self.tools_url if self.gives_tools else None

    def stamp_message_file_dir(self, env: dict) -> None:
        """Stamp `env` for an agent that keeps its words files in its working folder
        (`session.stamp_message_file_dir`)."""
        from .session import stamp_message_file_dir

        stamp_message_file_dir(env, given=self.gives_tools, answer=self.shell_answer)

    def tools_lines(self) -> list[str]:
        """The launch print's tools line: the tools given, the shell the agent sends
        from where they are served and not given, nothing where they aren't served."""
        from .session import shell_line, tools_line

        if self.gives_tools:
            return [tools_line(self.tools_url, asked=self.tools_asked,
                               answer=self.shell_answer)]
        if self.tools_url is not None:
            return [shell_line(self.shell_answer)]
        return []

    @property
    def headless(self) -> bool:
        return self.exit_rule is not None

    @property
    def dir(self) -> Path:
        return sessions_dir() / f"{self.KIND}-{self.key}"

    @property
    def claim_socket(self) -> Path:
        """The adapter's claim socket, named for the session's directory."""
        return claim_socket(self.dir.name)

    @property
    def instructions(self) -> Path:
        return self.dir / self.INSTRUCTIONS_NAME

    @property
    def writes_layer_one(self) -> bool:
        """Whether the wrapper writes layer one to the host's instructions file."""
        return not self.start_text_off

    @property
    def host_instructions(self) -> str | None:
        """The instructions file the host is given: the wrapper's own, which holds layer
        one, else the caller's file as it is, else None."""
        if self.writes_layer_one:
            return str(self.instructions)
        return self.caller_instructions_path

    @property
    def instructions_args(self) -> list[str]:
        """The host's words for `host_instructions`; none when there is no file."""
        path = self.host_instructions
        return [] if path is None else ["--instructions-file", path]

    @property
    def brief_path(self) -> Path:
        return self.dir / self.BRIEF_NAME

    def log_path(self) -> Path:
        """Where the session's adapter writes its log."""
        return log_dir() / f"{self.KIND}-{self.key}.log"

    def host_argv(self, host) -> list[str]:
        return [str(host), "--cwd", self.cwd, *self.flags, *self.instructions_args]

    def write(self) -> Path:
        """Make the session's private runtime directory and return it."""
        moxi_files.private_dir(self.dir.parent)
        moxi_files.private_dir(self.dir)
        return self.dir

    def write_instructions(self, text: str) -> Path:
        """Write the host's instructions to their private file."""
        moxi_files.atomic_write(self.instructions, text, mode=0o600)
        return self.instructions

    def write_brief(self) -> Path:
        """Write a headless launch's brief to its private file."""
        moxi_files.atomic_write(self.brief_path, self.brief or "", mode=0o600)
        return self.brief_path


def headless_plan(args, *, harness: str, refused, state_noun: str) -> tuple:
    """Read the common headless flags, including the hosted-wrapper refusals."""
    if args.headless:
        if args.identity is not None:
            raise refused("--headless goes with --name: a roster launch is not headless")
        clash = [flag for flag, value in (("--window", args.window),
                                          ("--no-window", args.no_window),
                                          ("--resume", args.resume is not None)) if value]
        if clash:
            raise refused(f"--headless runs no window and starts a new {state_noun}; drop "
                          f"{', '.join(clash)}")
    try:
        return headless_mod.launch_plan(headless=args.headless, exit_values=args.exit,
                                        brief=args.brief, brief_file=args.brief_file,
                                        harness=harness)
    except ValueError as exc:
        raise refused(str(exc)) from None


def launch(item, binary: str, argv: list[str], env: dict, *, adapter_process,
           who: str, prog: str, ready_wait: float, exec_=os.execve,
           after_bind=None, on_refused=None, spawn_and_wait=None) -> int:
    """Start an adapter, await its bind, then exec or spawn the hosted program.

    ``adapter_process`` runs in the detached adapter child. ``after_bind`` performs a
    wrapper's writes that must happen after the name is held. On Windows the wrapper's
    ``spawn_and_wait`` callback keeps its platform-specific adapter and host protocol.
    """
    from moxi import proc as moxi_proc

    from .claude_adapter import watch_root

    if sys.platform == "win32":
        if spawn_and_wait is None:                           # pragma: no cover - misuse
            raise RuntimeError("a Windows hosted launch needs spawn_and_wait")
        return spawn_and_wait()
    harness_pid = os.getpid()
    root = moxi_proc.identity(harness_pid)
    r, w = os.pipe()
    life_r, life_w = os.pipe() if item.headless else (None, None)
    child = os.fork()
    if child == 0:                                         # pragma: no cover - forked
        code = 70
        try:
            os.close(r)
            if life_r is not None:
                os.close(life_r)
            os.setsid()
            if os.fork() == 0:
                code = 70
                try:
                    handle = watch_root(root, w)
                    if handle is not None:
                        code = adapter_process(harness_pid, handle, w)
                finally:
                    os._exit(code)
            code = 0
        finally:
            os._exit(code)
    os.close(w)
    if life_w is not None:
        os.close(life_w)
    os.waitpid(child, 0)
    word = await_word(r, ready_wait, notice=lambda: print(
        f"{prog}: waiting for the comms daemon to bind {who} (up to {ready_wait:g}s)",
        file=sys.stderr, flush=True))
    os.close(r)
    if (word is None or word[0] != BOUND) and life_r is not None:
        os.close(life_r)
    if word is None:
        print(f"{prog}: {who} was not launched: the comms daemon did not answer in "
              f"{ready_wait:g}s; try again, or run moxi comms doctor (its log: "
              f"{item.log_path()})", file=sys.stderr)
        return moxi_exit.TEMPFAIL
    if word[0] != BOUND:
        code, why = word
        print(f"{prog}: {who} was not launched: "
              f"{why or 'the adapter ended before it bound'} (its log: "
              f"{item.log_path()})", file=sys.stderr)
        if on_refused is not None:
            on_refused()
        return exit_of(code)
    if after_bind is not None:
        after_bind()
    if life_r is not None:
        env = moxi_proc.exec_env(life_r, env)
    return exec_(binary, argv, env)


def _open_log(path) -> int:
    """A descriptor on an adapter's log `path`, opened to append and created 0600. The
    adapter's standard streams go to it, and so do its wrapper's own lines; on Windows it
    is also the adapter's stderr from its start. A log a person reads, written by a
    child's streams, is not a record `moxi.files` writes, so the wrapper adapters open
    theirs here alone."""
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)


def adapter_stdio(env: dict, log_path, *, stdin_lifeline: bool = False) -> None:
    """Install an adapter's environment and private log on its standard streams."""
    os.environ.clear()
    os.environ.update(env)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    out = _open_log(log_path)
    if not stdin_lifeline:
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.close(null)
    os.dup2(out, 1)
    os.dup2(out, 2)
    os.close(out)
    sys.stdout = os.fdopen(1, "w", buffering=1)
    sys.stderr = os.fdopen(2, "w", buffering=1)
    logging.basicConfig(level="INFO", stream=sys.stderr, force=True,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")


__all__ = ["HostedLaunch", "START_TEXT_OFF_LINE", "_open_log", "adapter_stdio",
           "headless_plan", "launch", "sessions_dir"]
