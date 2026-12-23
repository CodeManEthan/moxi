"""Windows' separate display: a desktop of one open's own.

`start` makes (or opens again) the desktop `moxi-browsers-<generation>` in this
session's window station with `CreateDesktopW`, and keeps its handle for as long as the
display runs. It is never made the input desktop: nothing here calls `SwitchDesktop`, and
`start` and `healthy` read the input desktop's name (`OpenInputDesktop`) and refuse when
it is this one. A session with no input desktop, such as one reached over SSH, has no
screen of the person's in its window station.

`start_child` starts a program on it: `CreateProcessW` given the desktop in
`STARTUPINFO.lpDesktop`, started suspended, put in a job that ends its processes once
its handle closes (`Job`) and only then let run, so the program and all it starts end when this process ends by any death. The
desktop has no process of its own: Windows removes it once no handle, window or thread
uses it. `windows` lists the top-level windows of given processes on it, and `capture`
draws the largest visible one into a bitmap (`PrintWindow`) from a thread put on the
desktop, so a caller sees whether its browser renders there.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import proc

from . import display
from .places import Places
from .records import Display

PROVIDER = "desktop"
DESKTOP_PREFIX = "moxi-browsers-"
#: The most pixels per row and per column a frame's colours are sampled at.
SAMPLES = 96

_UOI_NAME = 2
_GENERIC_ALL = 0x10000000
_DESKTOP_READOBJECTS = 0x0001
_CREATE_SUSPENDED = 0x00000004
_CREATE_UNICODE_ENVIRONMENT = 0x00000400  # noqa: MX3 -- the Win32 creation flag's own name
_PW_RENDERFULLCONTENT = 0x00000002
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_api = None


@dataclass(frozen=True)
class Window:
    """One top-level window on a desktop."""

    handle: int
    pid: int
    visible: bool
    width: int
    height: int


def _bind():
    global _api
    if _api is not None:
        return _api
    import ctypes
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    def bind(dll, name, restype, *argtypes):
        fn = getattr(dll, name)
        fn.restype = restype
        fn.argtypes = list(argtypes)
        return fn

    class STARTUPINFOW(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR),
                    ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD),
                    ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                    ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD),
                    ("dwFillAttribute", w.DWORD), ("dwFlags", w.DWORD),
                    ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                    ("lpReserved2", ctypes.c_void_p), ("hStdInput", w.HANDLE),
                    ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]

    class PROCESS_INFORMATION(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                    ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

    class BITMAPINFOHEADER(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG),
                    ("biPlanes", w.WORD), ("biBitCount", w.WORD),
                    ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                    ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG),
                    ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]

    class BITMAPINFO(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", w.DWORD * 1)]

    class api:  # noqa: N801 -- a namespace of bound calls
        pass

    api.ctypes = ctypes
    api.w = w
    api.STARTUPINFOW = STARTUPINFOW
    api.PROCESS_INFORMATION = PROCESS_INFORMATION
    api.BITMAPINFO = BITMAPINFO
    api.WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    api.CreateDesktopW = bind(user32, "CreateDesktopW", w.HANDLE, w.LPCWSTR, w.LPCWSTR,
                              ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p)
    api.OpenDesktopW = bind(user32, "OpenDesktopW", w.HANDLE, w.LPCWSTR, w.DWORD,
                            w.BOOL, w.DWORD)
    api.OpenInputDesktop = bind(user32, "OpenInputDesktop", w.HANDLE, w.DWORD, w.BOOL,
                                w.DWORD)
    api.CloseDesktop = bind(user32, "CloseDesktop", w.BOOL, w.HANDLE)
    api.GetProcessWindowStation = bind(user32, "GetProcessWindowStation", w.HANDLE)
    api.GetUserObjectInformationW = bind(user32, "GetUserObjectInformationW", w.BOOL,
                                         w.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                         w.DWORD, ctypes.POINTER(w.DWORD))
    api.EnumDesktopWindows = bind(user32, "EnumDesktopWindows", w.BOOL, w.HANDLE,
                                  api.WNDENUMPROC, w.LPARAM)
    api.GetWindowThreadProcessId = bind(user32, "GetWindowThreadProcessId", w.DWORD,
                                        w.HWND, ctypes.POINTER(w.DWORD))
    api.IsWindowVisible = bind(user32, "IsWindowVisible", w.BOOL, w.HWND)
    api.GetWindowRect = bind(user32, "GetWindowRect", w.BOOL, w.HWND,
                             ctypes.POINTER(w.RECT))
    api.SetThreadDesktop = bind(user32, "SetThreadDesktop", w.BOOL, w.HANDLE)
    api.PrintWindow = bind(user32, "PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)
    api.CreateProcessW = bind(kernel32, "CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR,
                              ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD,
                              ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(STARTUPINFOW),
                              ctypes.POINTER(PROCESS_INFORMATION))
    class IO_COUNTERS(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", w.DWORD), ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    api.JOBOBJECT_EXTENDED_LIMIT_INFORMATION = JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    api.CreateJobObjectW = bind(kernel32, "CreateJobObjectW", w.HANDLE, ctypes.c_void_p,
                                w.LPCWSTR)
    api.SetInformationJobObject = bind(kernel32, "SetInformationJobObject", w.BOOL,
                                       w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
    api.AssignProcessToJobObject = bind(kernel32, "AssignProcessToJobObject", w.BOOL,
                                        w.HANDLE, w.HANDLE)
    api.ResumeThread = bind(kernel32, "ResumeThread", w.DWORD, w.HANDLE)
    api.TerminateProcess = bind(kernel32, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    api.WaitForSingleObject = bind(kernel32, "WaitForSingleObject", w.DWORD, w.HANDLE,
                                   w.DWORD)
    api.CloseHandle = bind(kernel32, "CloseHandle", w.BOOL, w.HANDLE)
    api.CreateCompatibleDC = bind(gdi32, "CreateCompatibleDC", w.HDC, w.HDC)
    api.CreateDIBSection = bind(gdi32, "CreateDIBSection", w.HBITMAP, w.HDC,
                                ctypes.POINTER(BITMAPINFO), w.UINT,
                                ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD)
    api.SelectObject = bind(gdi32, "SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
    api.DeleteObject = bind(gdi32, "DeleteObject", w.BOOL, w.HGDIOBJ)
    api.DeleteDC = bind(gdi32, "DeleteDC", w.BOOL, w.HDC)
    api.GdiFlush = bind(gdi32, "GdiFlush", w.BOOL)
    _api = api
    return api


def _error(what: str) -> OSError:
    api = _bind()
    code = api.ctypes.get_last_error()
    return OSError(code, f"{what} failed: {api.ctypes.FormatError(code).strip()}")


class Job:
    """A job object that ends every process in it once its handle is closed, by
    `close()` or by this process's death; a child's lifeline."""

    def __init__(self):
        api = _bind()
        handle = api.CreateJobObjectW(None, None)
        if not handle:
            raise _error("CreateJobObjectW")
        limits = api.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not api.SetInformationJobObject(handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                           api.ctypes.byref(limits),
                                           api.ctypes.sizeof(limits)):
            exc = _error("SetInformationJobObject")
            api.CloseHandle(handle)
            raise exc
        self._handle = handle

    def assign(self, process_handle) -> None:
        if not _bind().AssignProcessToJobObject(self._handle, process_handle):
            raise _error("AssignProcessToJobObject")

    def close(self) -> None:
        if self._handle:
            _bind().CloseHandle(self._handle)
            self._handle = None


def object_name(handle) -> str:
    """The name of window station or desktop `handle`."""
    api = _bind()
    needed = api.w.DWORD()
    buffer = api.ctypes.create_unicode_buffer(256)
    if not api.GetUserObjectInformationW(handle, _UOI_NAME, buffer,
                                         api.ctypes.sizeof(buffer),
                                         api.ctypes.byref(needed)):
        raise _error("GetUserObjectInformationW")
    return buffer.value


def input_desktop() -> str | None:
    """The name of the desktop that takes the person's input in this session, or None
    when this session has none (a service's, or one reached over SSH)."""
    api = _bind()
    handle = api.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)  # noqa: FBT003 -- Win32 API arguments are positional
    if not handle:
        return None
    try:
        return object_name(handle)
    finally:
        api.CloseDesktop(handle)


def station() -> str:
    """The name of this process's window station."""
    return object_name(_bind().GetProcessWindowStation())


def status(places: Places | None = None, *, program: str | None = None) -> display.Status:
    if sys.platform != "win32":
        return display.Status(PROVIDER, available=False,
                              detail="a desktop of its own is made only on Windows",
                              fix="open on Windows")
    try:
        found = station()
    except OSError as exc:
        return display.Status(PROVIDER, available=False,
                              detail=f"this process's window station can't be read ({exc})",
                              fix="open from a session that has a window station")
    return display.Status(PROVIDER, available=True,
                          detail=f"a desktop of its own in window station {found} for "
                                 "each agent's browser")


def start(places: Places, generation: str, *,
          program: str | None = None) -> DesktopDisplay:
    display.generation_dir(places, generation)
    if sys.platform != "win32":
        raise display.Unavailable("a desktop of its own is made only on Windows",
                                  "open on Windows")
    api = _bind()
    name = DESKTOP_PREFIX + generation
    handle = api.CreateDesktopW(name, None, None, 0, _GENERIC_ALL, None)
    if not handle:
        exc = _error("CreateDesktopW")
        raise display.Unavailable(f"Windows made no desktop {name} ({exc})",
                                  "open from a session that may make desktops")
    try:
        where = station()
        if input_desktop() == name:
            raise display.Unavailable(f"desktop {name} is the input desktop, on the "
                                      "person's screen", "switch the screen back to the "
                                      "person's own desktop")
    except BaseException:
        api.CloseDesktop(handle)
        raise
    record = Display(provider=PROVIDER, proc=None,
                     resources={"desktop": name, "station": where,
                                "generation": generation})
    return DesktopDisplay(record, handle)


class DesktopDisplay:
    """One desktop of an open's own, whose handle this process keeps."""

    def __init__(self, record: Display, handle):
        self.display = record
        self.name = record.resources["desktop"]
        self.full_name = f"{record.resources['station']}\\{self.name}"
        self.env: dict[str, str] = {}
        self._handle = handle

    def child_env(self, base: Mapping[str, str]) -> dict[str, str]:
        return display.child_env(base, self.env)

    def start_child(self, argv: Sequence[str], *, env: Mapping[str, str],
                    cwd: str | None = None) -> display.Child:
        """Start `argv` on this desktop with `child_env(env)`, in a kill-on-close job.
        `argv[0]` is the program's absolute path, never searched for. Raises
        `OSError`."""
        api = _bind()
        ctypes = api.ctypes
        info = api.STARTUPINFOW()
        info.cb = ctypes.sizeof(info)
        desktop = ctypes.create_unicode_buffer(self.full_name)
        info.lpDesktop = ctypes.cast(desktop, api.w.LPWSTR)
        merged = self.child_env(env)
        text = "".join(f"{key}={value}\0" for key, value in
                       sorted(merged.items(), key=lambda item: item[0].upper())) + "\0"
        block = ctypes.create_unicode_buffer(text, len(text))
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(list(argv)))
        made = api.PROCESS_INFORMATION()
        if not api.CreateProcessW(
                argv[0], line, None, None, False,  # noqa: FBT003 -- Win32 API arguments are positional
                _CREATE_SUSPENDED | _CREATE_UNICODE_ENVIRONMENT, block, cwd,
                ctypes.byref(info), ctypes.byref(made)):
            raise _error(f"CreateProcessW of {argv[0]}")
        job = None
        try:
            job = Job()
            job.assign(made.hProcess)
            found = proc.identity(made.dwProcessId)
            if api.ResumeThread(made.hThread) == 0xFFFFFFFF:
                raise _error(f"ResumeThread of process {made.dwProcessId}")
        except BaseException:
            api.TerminateProcess(made.hProcess, 1)
            api.WaitForSingleObject(made.hProcess, 0xFFFFFFFF)
            if job is not None:
                job.close()
            raise
        finally:
            api.CloseHandle(made.hThread)
            api.CloseHandle(made.hProcess)
        return display.Child(made.dwProcessId, found, job)

    def healthy(self) -> str:
        if self._handle is None:
            return f"desktop {self.name} was closed"
        try:
            now = input_desktop()
        except OSError as exc:
            return f"the input desktop can't be read ({exc})"
        if now == self.name:
            return f"desktop {self.name} became the input desktop, on the person's screen"
        return ""

    def windows(self, child: display.Child | None = None) -> list[Window]:
        """The top-level windows on this desktop: those of `child` and the processes it
        started, of any process without one."""
        return _windows(self._handle, None if child is None else _tree(child))

    def capture(self, child: display.Child | None = None) -> display.Frame:
        """The largest visible window `windows(child)` names, drawn on its own. A
        session with no input desktop, such as one reached over SSH, may draw nothing."""
        shown = [one for one in self.windows(child) if one.visible and one.width > 0
                 and one.height > 0]
        if not shown:
            return display.Frame(0, 0, 0)
        biggest = max(shown, key=lambda one: one.width * one.height)
        return _print(self._handle, biggest)

    def close(self) -> None:
        if self._handle is not None:
            _bind().CloseDesktop(self._handle)
            self._handle = None


def probe(record: Display) -> str:
    if sys.platform != "win32":
        return "a desktop of its own is read only on Windows"
    api = _bind()
    name = record.resources.get("desktop", "")
    handle = api.OpenDesktopW(name, 0, False, _DESKTOP_READOBJECTS)  # noqa: FBT003 -- Win32 API arguments are positional
    if not handle:
        return f"desktop {name} has ended"
    api.CloseDesktop(handle)
    if input_desktop() == name:
        return f"desktop {name} is the input desktop, on the person's screen"
    return ""


def dir_in_use(gen_dir: Path) -> bool:
    """A desktop keeps no folder, so no folder is in use by one."""
    return False


def _tree(child: display.Child) -> list[int]:
    found, todo = [child.pid], [child.proc] if child.proc is not None else []
    while todo:
        for one in proc.children(todo.pop()) or []:
            found.append(one.pid)
            todo.append(one)
    return found


def _windows(handle, pids: Sequence[int] | None) -> list[Window]:
    api = _bind()
    ctypes = api.ctypes
    wanted = None if pids is None else set(pids)
    found: list[Window] = []

    def each(hwnd, _param):
        owner = api.w.DWORD()
        api.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if wanted is None or owner.value in wanted:
            rect = api.w.RECT()
            api.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append(Window(int(hwnd), owner.value,
                                visible=bool(api.IsWindowVisible(hwnd)),
                                width=rect.right - rect.left,
                                height=rect.bottom - rect.top))
        return True

    callback = api.WNDENUMPROC(each)
    api.EnumDesktopWindows(handle, callback, 0)
    return found


def _print(handle, window: Window) -> display.Frame:
    """Draw `window` into a bitmap from a thread put on desktop `handle`, which is the
    only way a window on another desktop may be asked to draw."""
    out: list = []
    thread = threading.Thread(target=_print_here, args=(handle, window, out),
                              name="moxi-browsers-capture", daemon=True)
    thread.start()
    thread.join(display.READY_S)
    if not out:
        raise OSError(f"window {window.handle} was not drawn within {display.READY_S:g} s")
    if isinstance(out[0], BaseException):
        raise out[0]
    return out[0]


def _print_here(handle, window: Window, out: list) -> None:
    try:
        out.append(_draw(handle, window))
    except BaseException as exc:  # noqa: BLE001 - handed to the waiting thread
        out.append(exc)


def _draw(handle, window: Window) -> display.Frame:
    api = _bind()
    ctypes = api.ctypes
    if not api.SetThreadDesktop(handle):
        raise _error("SetThreadDesktop")
    width, height = window.width, window.height
    info = api.BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(info.bmiHeader)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    bits = ctypes.c_void_p()
    bitmap = api.CreateDIBSection(None, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    if not bitmap:
        raise _error("CreateDIBSection")
    memory = api.CreateCompatibleDC(None)
    try:
        before = api.SelectObject(memory, bitmap)
        try:
            if not api.PrintWindow(window.handle, memory, _PW_RENDERFULLCONTENT):
                raise _error(f"PrintWindow of window {window.handle}")
            api.GdiFlush()
            pixels = ctypes.string_at(bits, width * height * 4)
        finally:
            api.SelectObject(memory, before)
    finally:
        api.DeleteDC(memory)
        api.DeleteObject(bitmap)
    colours = set()
    for y in range(0, height, max(1, height // SAMPLES)):
        for x in range(0, width, max(1, width // SAMPLES)):
            at = (y * width + x) * 4
            colours.add(pixels[at:at + 3])
    return display.Frame(width, height, len(colours))


__all__ = [
    "DESKTOP_PREFIX",
    "PROVIDER",
    "DesktopDisplay",
    "Job",
    "Window",
    "dir_in_use",
    "input_desktop",
    "object_name",
    "probe",
    "start",
    "station",
    "status",
]
