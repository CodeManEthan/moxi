"""A one-off probe of GitHub's hosted macOS and Windows runners: how they read and
signal processes (macOS) and what a new console's window is (Windows). Not merged."""

import os
import subprocess
import sys
import textwrap
import time


def show(label, call):
    try:
        print(f"{label}: {call()!r}", flush=True)
    except BaseException as exc:  # noqa: BLE001 - a probe reports everything
        print(f"{label}: RAISED {type(exc).__name__}: {exc!r} errno={getattr(exc, 'errno', None)}",
              flush=True)


def sh(argv):
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    print(f"$ {' '.join(argv)} -> {done.returncode}\n{done.stdout}{done.stderr}", flush=True)


def mac():
    import ctypes
    import ctypes.util
    import signal

    import psutil
    from moxi import proc as core

    sh(["sw_vers"])
    sh(["id"])
    sh(["csrutil", "status"])
    print("executable", sys.executable, os.path.realpath(sys.executable))
    sh(["ps", "-o", "pid,ppid,pgid,uid,user,command", "-p",
        ",".join(str(p.pid) for p in [psutil.Process()] + psutil.Process().parents())])

    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)

    def raw_procargs(pid):
        mib = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
        buf = ctypes.create_string_buffer(1 << 20)
        size = ctypes.c_size_t(1 << 20)
        rc = libc.sysctl(mib, 3, buf, ctypes.byref(size), None, ctypes.c_size_t(0))
        return rc, ctypes.get_errno(), size.value, buf.raw[:min(size.value, 160)]

    for label, pid in [("self", os.getpid()), ("parent", os.getppid())]:
        show(f"{label} raw PROCARGS2", lambda pid=pid: raw_procargs(pid))
        show(f"{label} core.cmdline", lambda pid=pid: core.cmdline(pid))
        show(f"{label} psutil cmdline", lambda pid=pid: psutil.Process(pid).cmdline())

    child = subprocess.Popen(["opencode", "-c", "import sys; sys.stdin.read()"],
                             executable=sys.executable, stdin=subprocess.PIPE)
    time.sleep(1)
    show("child raw PROCARGS2", lambda: raw_procargs(child.pid))
    show("child core._cmdline", lambda: core._cmdline(child.pid))
    show("child psutil cmdline", lambda: psutil.Process(child.pid).cmdline())
    show("child psutil exe", lambda: psutil.Process(child.pid).exe())
    show("child psutil name", lambda: psutil.Process(child.pid).name())
    show("child identity", lambda: core.identity(child.pid))
    sh(["ps", "-o", "pid,ppid,pgid,uid,command", "-p", str(child.pid)])
    child.kill()
    child.wait()
    child.stdin.close()

    sleeper = subprocess.Popen(["sleep", "30"], start_new_session=True)
    time.sleep(0.3)
    show("sleeper getpgid", lambda: os.getpgid(sleeper.pid))
    show("killpg sleeper SIGKILL", lambda: os.killpg(sleeper.pid, signal.SIGKILL))
    show("sleeper wait 5", lambda: sleeper.wait(5))

    original = core._signal_group

    def loud(pgid, signum):
        try:
            os.killpg(pgid, signum)
            print(f"  killpg({pgid}, {signum}) ok", flush=True)
        except OSError as exc:
            print(f"  killpg({pgid}, {signum}) REFUSED {exc!r}", flush=True)

    core._signal_group = loud
    stub = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "probe-stub")
    with open(stub, "w") as fh:
        fh.write(f"#!/bin/sh\n\"exec\" '{sys.executable}' \"$0\" \"$@\"\n"
                 "import time\ntime.sleep(30)\n")
    os.chmod(stub, 0o755)
    for argv in (["sleep", "30"], [stub]):
        began = time.monotonic()
        show(f"core.run {argv} timeout 0.5 SIGKILL",
             lambda argv=argv: core.run(argv, timeout_s=0.5, first_signal="SIGKILL"))
        print(f"  took {time.monotonic() - began:.1f}s", flush=True)
    core._signal_group = original

    began = time.monotonic()
    show("core.tie short child", lambda: core.tie([sys.executable, "-c", "import time; time.sleep(2)"]).wait(20))
    print(f"  took {time.monotonic() - began:.1f}s", flush=True)


CHILD = textwrap.dedent("""\
    import ctypes, ctypes.wintypes as w, json, os, sys, time
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u = ctypes.WinDLL("user32", use_last_error=True)
    out = sys.argv[1]
    def note(**kw):
        with open(out, "a") as fh:
            fh.write(json.dumps(kw) + "\\n")
    HANDLER = ctypes.WINFUNCTYPE(w.BOOL, w.DWORD)
    def on(ev):
        note(event=ev)
        time.sleep(1)
        return False
    h = HANDLER(on)
    k.SetConsoleCtrlHandler(None, False)
    k.SetConsoleCtrlHandler(h, True)
    hwnd = k.GetConsoleWindow()
    cls = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, cls, 256)
    owner = w.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    plist = (w.DWORD * 16)()
    n = k.GetConsoleProcessList(plist, 16)
    note(pid=os.getpid(), hwnd=hwnd, cls=cls.value, owner=owner.value,
         visible=bool(u.IsWindowVisible(hwnd)), procs=list(plist[:n]))
    time.sleep(60)
    """)

HELPER = textwrap.dedent("""\
    import ctypes, ctypes.wintypes as w, sys
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u = ctypes.WinDLL("user32", use_last_error=True)
    k.FreeConsole()
    if not k.AttachConsole(int(sys.argv[1])):
        raise SystemExit(f"attach: {ctypes.get_last_error()}")
    k.SetConsoleCtrlHandler(None, True)
    hwnd = k.GetConsoleWindow()
    cls = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, cls, 256)
    owner = w.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    ok = u.PostMessageW(hwnd, 0x0010, 0, 0) if sys.argv[2] == "post" else 1
    print("helper", hwnd, cls.value, owner.value, "post", ok, ctypes.get_last_error(), flush=True)
    """)


def win():
    import psutil

    sh(["cmd", "/c", "ver"])
    show("session", lambda: psutil.Process().as_dict(["username"]))
    sh(["reg", "query", r"HKCU\Console\%%Startup"])
    sh(["reg", "query", r"HKCU\Console"])
    sh(["powershell", "-NoProfile", "-Command",
        "Get-AppxPackage *WindowsTerminal* | Select Name,Version; "
        "(Get-Process -Id $PID).SessionId; [Environment]::UserInteractive; "
        "Get-Process conhost,OpenConsole,WindowsTerminal -ErrorAction SilentlyContinue | "
        "Select Id,ProcessName,SessionId"])
    for how in ("post", "kill-host"):
        notes = os.path.join(os.environ.get("RUNNER_TEMP", "."), f"console-{how}.jsonl")
        child = subprocess.Popen([sys.executable, "-c", CHILD, notes],
                                 creationflags=subprocess.CREATE_NEW_CONSOLE)
        time.sleep(3)
        show(f"[{how}] children of child",
             lambda: [(c.pid, c.name()) for c in psutil.Process(child.pid).children(True)])
        if how == "post":
            sh([sys.executable, "-c", HELPER, str(child.pid), "post"])
        else:
            sh([sys.executable, "-c", HELPER, str(child.pid), "look"])
            hosts = [c for c in psutil.Process(child.pid).children(True)
                     if c.name().lower() in ("conhost.exe", "openconsole.exe")]
            show(f"[{how}] hosts", lambda: [(h.pid, h.name(), h.cmdline()) for h in hosts])
            for h in hosts:
                show(f"[{how}] kill host {h.pid}", h.kill)
        try:
            code = child.wait(15)
        except subprocess.TimeoutExpired:
            code = "still running"
            child.kill()
        print(f"[{how}] child ended: {code}", flush=True)
        if os.path.exists(notes):
            print(open(notes).read(), flush=True)


if __name__ == "__main__":
    mac() if sys.platform == "darwin" else win()
