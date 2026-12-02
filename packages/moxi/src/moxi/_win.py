"""Windows calls the core makes through ctypes: the user's SID, private directories and Job
Objects.

Nothing here runs on another system; every function imports ctypes and binds the Win32
calls it needs when first called, so importing this module costs nothing anywhere.

- `private_dir(path)` makes a directory whose access list grants only the current user,
  and checks it by reading the list back.
- `is_private(path)` reads back whether a path is owned by this user (or this token's
  default owner) and its effective access list grants access to no one else.
- `make_private_dir(path)` creates one such directory and leaves an existing one alone;
  `private_file(path)` creates a new file whose access list grants only the current user.
- `user_sid()` is the current user's SID as text, `S-1-5-21-...`.
- `known_folder(name)` is one of the user's own folders (roaming and local application
  data, the profile), asked of the shell and not read from the environment.
- `pipe_name(handle)` is the name of the pipe a handle is an end of.
- `console(handle)` says whether a handle is a console's.
- `pipe_client_pid(handle)` is the pid of the process at the client end of a named pipe,
  and `pipe_server_pid(handle)` the pid of the process at its server end.
- `Job` is a Job Object: the processes put in it can be ended together, and, made with
  `kill_on_close=True`, they end when the job's last handle closes, which happens when
  the process holding it dies. `Job.start` starts a process inside one, suspended until
  the job holds it; `Job.cpu_s()` is the CPU time of every process the job has held.
- `job_cpu_s(name)` is that CPU time for a named job the calling process is in.
- `is_below_normal()` says whether this process runs below the normal priority class.
- `process_handle(pid)`, `wait_process(handle, timeout_ms)`, `terminate_process(handle)`
  and `close_handle(handle)` open, wait on, end and close one process's handle.
- `resume_process(pid)` lets a process started with `CREATE_SUSPENDED` run.

The module-level imports are the standard library only, and so is everything `Job` and
`is_below_normal` reach: a copy of this file is loaded by path where no `moxi` package
can be imported. Only `private_dir` imports from `moxi`, when it is called.
"""

from __future__ import annotations

import os
from pathlib import Path

# Win32 constants.
_ERROR_FILE_EXISTS = 80
_ERROR_INVALID_PARAMETER = 87
_ERROR_ALREADY_EXISTS = 183
_GENERIC_WRITE = 0x40000000
_CREATE_NEW = 1
_FILE_ATTRIBUTE_NORMAL = 0x80
_SE_FILE_OBJECT = 1
_OWNER_SECURITY_INFORMATION = 0x1
_DACL_SECURITY_INFORMATION = 0x4
_PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
_SE_DACL_PROTECTED = 0x1000
_SDDL_REVISION_1 = 1
_TOKEN_QUERY = 0x0008
_TOKEN_IMPERSONATE = 0x0004
_TOKEN_USER = 1
_TOKEN_OWNER = 4
_ACCESS_ALLOWED_ACE_TYPE = 0
_ACCESS_DENIED_ACE_TYPE = 1
_INHERIT_ONLY_ACE = 0x08
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SYNCHRONIZE = 0x00100000
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 0x102
_WAIT_FAILED = 0xFFFFFFFF
_INFINITE = 0xFFFFFFFF
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800
_JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
_JOB_OBJECT_QUERY = 0x0004
_CREATE_SUSPENDED = 0x00000004
_TH32CS_SNAPTHREAD = 0x00000004
_THREAD_SUSPEND_RESUME = 0x0002
_INVALID_HANDLE = -1
_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
_IDLE_PRIORITY_CLASS = 0x00000040
#: Job accounting counts time in units of 100 ns.
_TICKS_PER_S = 10_000_000
_RESUME_FAILED = 0xFFFFFFFF
#: The process-creation flag that starts a process with its main thread suspended.
CREATE_SUSPENDED = _CREATE_SUSPENDED

_api = None


def _bind():
    """Load the Win32 calls once, with their argument and result types."""
    global _api
    if _api is not None:
        return _api
    import ctypes
    from ctypes import wintypes as w

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    void_pointer = ctypes.c_void_p
    void_pointer_pointer = ctypes.POINTER(ctypes.c_void_p)

    def bind(dll, name, restype, *argtypes):
        fn = getattr(dll, name)
        fn.restype = restype
        fn.argtypes = list(argtypes)
        return fn

    class SECURITY_ATTRIBUTES(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("nLength", w.DWORD), ("lpSecurityDescriptor", void_pointer),
                    ("bInheritHandle", w.BOOL)]

    class ACL(ctypes.Structure):
        _fields_ = [("AclRevision", w.BYTE), ("Sbz1", w.BYTE), ("AclSize", w.WORD),
                    ("AceCount", w.WORD), ("Sbz2", w.WORD)]

    class ACE_HEADER(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("AceType", w.BYTE), ("AceFlags", w.BYTE), ("AceSize", w.WORD)]

    class IO_COUNTERS(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(  # noqa: N801 -- Win32 structure name
            ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", w.LARGE_INTEGER),
                    ("PerJobUserTimeLimit", w.LARGE_INTEGER),
                    ("LimitFlags", w.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", w.DWORD),
                    ("SchedulingClass", w.DWORD)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(  # noqa: N801 -- Win32 structure name
            ctypes.Structure):
        _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(  # noqa: N801 -- Win32 structure name
            ctypes.Structure):
        _fields_ = [("TotalUserTime", w.LARGE_INTEGER),
                    ("TotalKernelTime", w.LARGE_INTEGER),
                    ("ThisPeriodTotalUserTime", w.LARGE_INTEGER),
                    ("ThisPeriodTotalKernelTime", w.LARGE_INTEGER),
                    ("TotalPageFaultCount", w.DWORD),
                    ("TotalProcesses", w.DWORD),
                    ("ActiveProcesses", w.DWORD),
                    ("TotalTerminatedProcesses", w.DWORD)]

    class THREADENTRY32(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD),
                    ("th32ThreadID", w.DWORD), ("th32OwnerProcessID", w.DWORD),
                    ("tpBasePri", w.LONG), ("tpDeltaPri", w.LONG), ("dwFlags", w.DWORD)]

    class Api:
        pass

    api = Api()
    api.ctypes = ctypes
    api.w = w
    api.SECURITY_ATTRIBUTES = SECURITY_ATTRIBUTES
    api.ACL = ACL
    api.ACE_HEADER = ACE_HEADER
    api.JOBOBJECT_EXTENDED_LIMIT_INFORMATION = JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    api.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
    api.THREADENTRY32 = THREADENTRY32
    api.GetCurrentProcess = bind(kernel32, "GetCurrentProcess", w.HANDLE)
    api.CloseHandle = bind(kernel32, "CloseHandle", w.BOOL, w.HANDLE)
    api.LocalFree = bind(kernel32, "LocalFree", void_pointer, void_pointer)
    api.CreateDirectoryW = bind(kernel32, "CreateDirectoryW", w.BOOL, w.LPCWSTR,
                                ctypes.POINTER(SECURITY_ATTRIBUTES))
    api.CreateFileW = bind(kernel32, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD,
                           ctypes.POINTER(SECURITY_ATTRIBUTES), w.DWORD, w.DWORD, w.HANDLE)
    api.OpenProcess = bind(kernel32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    api.WaitForSingleObject = bind(kernel32, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    api.TerminateProcess = bind(kernel32, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    api.CreateJobObjectW = bind(kernel32, "CreateJobObjectW", w.HANDLE, void_pointer, w.LPCWSTR)
    api.SetInformationJobObject = bind(kernel32, "SetInformationJobObject", w.BOOL,
                                       w.HANDLE, ctypes.c_int, void_pointer, w.DWORD)
    api.AssignProcessToJobObject = bind(kernel32, "AssignProcessToJobObject", w.BOOL,
                                        w.HANDLE, w.HANDLE)
    api.TerminateJobObject = bind(kernel32, "TerminateJobObject", w.BOOL, w.HANDLE,
                                  w.UINT)
    api.OpenJobObjectW = bind(kernel32, "OpenJobObjectW", w.HANDLE, w.DWORD, w.BOOL,
                              w.LPCWSTR)
    api.QueryInformationJobObject = bind(kernel32, "QueryInformationJobObject", w.BOOL,
                                         w.HANDLE, ctypes.c_int, void_pointer, w.DWORD,
                                         ctypes.POINTER(w.DWORD))
    api.IsProcessInJob = bind(kernel32, "IsProcessInJob", w.BOOL, w.HANDLE, w.HANDLE,
                              ctypes.POINTER(w.BOOL))
    api.CreateToolhelp32Snapshot = bind(kernel32, "CreateToolhelp32Snapshot", w.HANDLE,
                                        w.DWORD, w.DWORD)
    api.Thread32First = bind(kernel32, "Thread32First", w.BOOL, w.HANDLE,
                             ctypes.POINTER(THREADENTRY32))
    api.Thread32Next = bind(kernel32, "Thread32Next", w.BOOL, w.HANDLE,
                            ctypes.POINTER(THREADENTRY32))
    api.OpenThread = bind(kernel32, "OpenThread", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    api.ResumeThread = bind(kernel32, "ResumeThread", w.DWORD, w.HANDLE)
    api.GetPriorityClass = bind(kernel32, "GetPriorityClass", w.DWORD, w.HANDLE)
    api.OpenProcessToken = bind(advapi32, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD,
                                ctypes.POINTER(w.HANDLE))
    api.GetTokenInformation = bind(advapi32, "GetTokenInformation", w.BOOL, w.HANDLE,
                                   ctypes.c_int, void_pointer, w.DWORD, ctypes.POINTER(w.DWORD))
    api.ConvertSidToStringSidW = bind(advapi32, "ConvertSidToStringSidW", w.BOOL, void_pointer,
                                      ctypes.POINTER(w.LPWSTR))
    api.ConvertStringSecurityDescriptorToSecurityDescriptorW = bind(
        advapi32, "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL,
        w.LPCWSTR, w.DWORD, void_pointer_pointer, ctypes.POINTER(w.ULONG))
    api.GetSecurityDescriptorDacl = bind(advapi32, "GetSecurityDescriptorDacl", w.BOOL, void_pointer,
                                         ctypes.POINTER(w.BOOL), void_pointer_pointer,
                                         ctypes.POINTER(w.BOOL))
    api.GetSecurityDescriptorControl = bind(advapi32, "GetSecurityDescriptorControl",
                                            w.BOOL, void_pointer, ctypes.POINTER(w.WORD),
                                            ctypes.POINTER(w.DWORD))
    api.GetNamedSecurityInfoW = bind(advapi32, "GetNamedSecurityInfoW", w.DWORD,
                                     w.LPCWSTR, ctypes.c_int, w.DWORD, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer)
    api.SetNamedSecurityInfoW = bind(advapi32, "SetNamedSecurityInfoW", w.DWORD,
                                     w.LPWSTR, ctypes.c_int, w.DWORD, void_pointer, void_pointer, void_pointer, void_pointer)
    api.GetAce = bind(advapi32, "GetAce", w.BOOL, void_pointer, w.DWORD, void_pointer_pointer)
    api.EqualSid = bind(advapi32, "EqualSid", w.BOOL, void_pointer, void_pointer)
    api.GetNamedPipeClientProcessId = bind(kernel32, "GetNamedPipeClientProcessId", w.BOOL,
                                           w.HANDLE, ctypes.POINTER(w.ULONG))
    api.GetNamedPipeServerProcessId = bind(kernel32, "GetNamedPipeServerProcessId", w.BOOL,
                                           w.HANDLE, ctypes.POINTER(w.ULONG))
    api.GetFileType = bind(kernel32, "GetFileType", w.DWORD, w.HANDLE)
    api.GetConsoleMode = bind(kernel32, "GetConsoleMode", w.BOOL, w.HANDLE,
                              ctypes.POINTER(w.DWORD))
    api.GetFileInformationByHandleEx = bind(kernel32, "GetFileInformationByHandleEx",
                                            w.BOOL, w.HANDLE, ctypes.c_int, void_pointer, w.DWORD)
    _api = api
    return api


def _error(what: str, code: int | None = None) -> OSError:
    import ctypes

    code = ctypes.get_last_error() if code is None else code
    return OSError(0, f"{what} failed: {ctypes.FormatError(code)}", None, code)


# -- the current user ---------------------------------------------------------------------

class _Sid:
    """A SID read from this process's token, kept in a buffer this object owns."""

    def __init__(self, buffer, pointer: int):
        self._buffer = buffer
        self.pointer = pointer

    def text(self) -> str:
        return _sid_text(self.pointer)


def _token_sid(kind: int) -> _Sid:
    """The token's user SID (`_TOKEN_USER`) or default owner SID (`_TOKEN_OWNER`)."""
    api = _bind()
    ctypes, w = api.ctypes, api.w
    token = w.HANDLE()
    if not api.OpenProcessToken(api.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise _error("OpenProcessToken")
    try:
        size = w.DWORD()
        api.GetTokenInformation(token, kind, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        if not api.GetTokenInformation(token, kind, buffer, size, ctypes.byref(size)):
            raise _error("GetTokenInformation")
    finally:
        api.CloseHandle(token)
    # TOKEN_USER and TOKEN_OWNER both start with a pointer to the SID, inside the buffer.
    pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
    return _Sid(buffer, pointer)


def user_sid() -> str:
    """The current user's SID as text, read from this process's token."""
    return _token_sid(_TOKEN_USER).text()


def _sid_text(pointer: int) -> str:
    api = _bind()
    text = api.w.LPWSTR()
    if not api.ConvertSidToStringSidW(pointer, api.ctypes.byref(text)):
        raise _error("ConvertSidToStringSidW")
    try:
        return text.value
    finally:
        api.LocalFree(api.ctypes.cast(text, api.ctypes.c_void_p))


# -- the user's known folders -------------------------------------------------------------

#: The known folders `known_folder` asks for, by the names the core uses for them.
KNOWN_FOLDERS = {  # noqa: MX3 -- Windows names these Known Folders
    "roaming": "{3EB685DB-65F9-4CF6-A03A-E3EF65729F3D}",  # FOLDERID_RoamingAppData
    "local": "{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}",    # FOLDERID_LocalAppData
    "profile": "{5E6C858F-0E22-4760-9AFE-EA3317B67173}",  # FOLDERID_Profile
}
_KF_FLAG_DONT_VERIFY = 0x00004000


def known_folder(name: str) -> str:  # noqa: MX3 -- Windows names these Known Folders
    """The current user's known folder `name` (`roaming`, `local` or `profile`), asked of
    the shell (`SHGetKnownFolderPath`), never read from an environment variable.

    The call names this process's own token. Without one, the shell expands the
    `%USERPROFILE%` its registry entries hold from the process's environment, and keeps
    the first answer for the life of the process; with the token it reads the account's
    own profile, so every process of the account gets the same folders whatever its
    environment says.

    Raises `OSError` when the shell gives none, as for an account with no profile loaded.
    """
    import ctypes
    from ctypes import wintypes as w

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD),
                    ("Data4", w.BYTE * 8)]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), w.DWORD, w.HANDLE,
                                             ctypes.POINTER(w.LPWSTR)]
    ole32.CLSIDFromString.restype = ctypes.c_long
    ole32.CLSIDFromString.argtypes = [w.LPCWSTR, ctypes.POINTER(GUID)]
    ole32.CoTaskMemFree.restype = None
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    guid = GUID()
    if ole32.CLSIDFromString(KNOWN_FOLDERS[name], ctypes.byref(guid)) != 0:
        raise OSError(f"the known folder id for {name} is not a GUID")
    api = _bind()
    token = w.HANDLE()
    if not api.OpenProcessToken(api.GetCurrentProcess(), _TOKEN_QUERY | _TOKEN_IMPERSONATE,
                                ctypes.byref(token)):
        raise _error("OpenProcessToken")
    found = w.LPWSTR()
    try:
        result = shell32.SHGetKnownFolderPath(ctypes.byref(guid), _KF_FLAG_DONT_VERIFY,
                                              token, ctypes.byref(found))
        path = found.value
    finally:
        ole32.CoTaskMemFree(ctypes.cast(found, ctypes.c_void_p))
        api.CloseHandle(token)
    if result != 0 or not path:
        raise OSError(f"the shell gives no {name} folder for this user "
                      f"(SHGetKnownFolderPath returned {result & 0xFFFFFFFF:#010x})")
    return path


# -- named pipes --------------------------------------------------------------------------

def pipe_client_pid(handle: int) -> int:
    """The pid of the process at the client end of the server end `handle` of a named
    pipe, as the system records it when the client connects. Raises `OSError` when it
    can't be read."""
    api = _bind()
    pid = api.w.ULONG()
    if not api.GetNamedPipeClientProcessId(handle, api.ctypes.byref(pid)):
        raise _error("GetNamedPipeClientProcessId")
    return pid.value


def pipe_server_pid(handle: int) -> int:
    """The pid of the process at the server end of the client end `handle` of a named
    pipe: the process that created the pipe instance it opened. Raises `OSError` when it
    can't be read."""
    api = _bind()
    pid = api.w.ULONG()
    if not api.GetNamedPipeServerProcessId(handle, api.ctypes.byref(pid)):
        raise _error("GetNamedPipeServerProcessId")
    return pid.value


_FILE_TYPE_PIPE = 3
_FILE_NAME_INFO = 2
# FILE_NAME_INFO: a DWORD length in bytes, then that many bytes of UTF-16 name.
_NAME_BUFFER = 4 + 2 * 1024


def pipe_name(handle: int) -> str | None:
    """The name of the pipe `handle` is an end of, as the system gives it
    (`\\name`, without the `\\\\.\\pipe` start), or None when `handle` is no pipe or
    the pipe has no name the system will give. Raises `OSError` for a handle that isn't
    open."""
    api = _bind()
    kind = api.GetFileType(handle)
    if kind != _FILE_TYPE_PIPE:
        if kind == 0 and api.ctypes.get_last_error():
            raise _error("GetFileType")
        return None
    buffer = api.ctypes.create_string_buffer(_NAME_BUFFER)
    if not api.GetFileInformationByHandleEx(handle, _FILE_NAME_INFO, buffer, _NAME_BUFFER):
        return None
    length = int.from_bytes(buffer.raw[:4], "little")
    return buffer.raw[4:4 + min(length, _NAME_BUFFER - 4)].decode("utf-16-le", "replace")


def console(handle: int) -> bool:
    """True when `handle` is a console's: `GetConsoleMode` succeeds on it. A character
    device that is no console, such as `NUL`, fails it, though `isatty()` is true there."""
    api = _bind()
    mode = api.w.DWORD()
    return bool(api.GetConsoleMode(handle, api.ctypes.byref(mode)))


# -- private directories ------------------------------------------------------------------

def private_dir(path: str | os.PathLike) -> None:
    """Make directory `path` (and its parents) so that only the current user can use it.

    The directory is created with an owner of this user and a protected access list
    (nothing inherited from its parent) with one entry: full control for this user,
    passed on to everything made inside it. An existing directory owned by this user (or
    by its token's default owner, the Administrators group for an elevated process) whose
    list grants anyone else is given that list. One owned by anyone else raises
    `PermissionError`. Either way the list is then read back, and `PermissionError` is
    raised unless it grants only this user. Each missing parent is created with the same
    list; a parent that exists is left as it is.
    """
    from .files import _make_dirs

    path = Path(path)
    _make_dirs(path.parent)
    user = _token_sid(_TOKEN_USER)
    sid = user.text()
    descriptor = _descriptor(f"O:{sid}D:P(A;OICI;FA;;;{sid})")
    try:
        if not _create_dir(path, descriptor):
            if not path.is_dir():
                raise NotADirectoryError(f"{path} is not a directory")
            if not _only_user(path, user):
                _take(path, user, descriptor)
    finally:
        _bind().LocalFree(descriptor)
    if not _only_user(path, user):
        raise PermissionError(f"{path} grants access to others than {sid}, and its access "
                              "list could not be set")


def make_private_dir(path: str | os.PathLike) -> bool:
    """Create directory `path`, whose parent must exist, with `private_dir`'s access list,
    and return True. When something is already at `path`, return False and change
    nothing: an existing directory keeps its owner and its list."""
    user = _token_sid(_TOKEN_USER)
    sid = user.text()
    descriptor = _descriptor(f"O:{sid}D:P(A;OICI;FA;;;{sid})")
    try:
        return _create_dir(Path(path), descriptor)
    finally:
        _bind().LocalFree(descriptor)


def private_file(path: str | os.PathLike) -> None:
    """Create the empty file `path`, which must not exist, owned by this user and with a
    protected access list that grants only this user. Raises `FileExistsError` when
    something is already at `path`; the directory it is in is not changed."""
    import errno

    api = _bind()
    ctypes = api.ctypes
    user = _token_sid(_TOKEN_USER)
    sid = user.text()
    descriptor = _descriptor(f"O:{sid}D:P(A;;FA;;;{sid})")
    try:
        attributes = api.SECURITY_ATTRIBUTES(ctypes.sizeof(api.SECURITY_ATTRIBUTES),
                                             descriptor, False)  # noqa: FBT003 -- Win32 fields are positional
        handle = api.CreateFileW(str(path), _GENERIC_WRITE, 0, ctypes.byref(attributes),
                                 _CREATE_NEW, _FILE_ATTRIBUTE_NORMAL, None)
        if handle is None or handle == ctypes.c_void_p(-1).value:
            code = ctypes.get_last_error()
            if code in (_ERROR_FILE_EXISTS, _ERROR_ALREADY_EXISTS):
                raise FileExistsError(errno.EEXIST, "the file exists", str(path))
            raise _error(f"creating {path}", code)
        api.CloseHandle(handle)
    finally:
        api.LocalFree(descriptor)


def _descriptor(sddl: str):
    """A security descriptor made from `sddl`; the caller frees it with `LocalFree`."""
    api = _bind()
    ctypes = api.ctypes
    descriptor = ctypes.c_void_p()
    if not api.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, _SDDL_REVISION_1, ctypes.byref(descriptor), None):
        raise _error("ConvertStringSecurityDescriptorToSecurityDescriptorW")
    return descriptor


def _create_dir(path: Path, descriptor) -> bool:
    """Create directory `path` with `descriptor`; False when something is already there."""
    api = _bind()
    ctypes = api.ctypes
    attributes = api.SECURITY_ATTRIBUTES(ctypes.sizeof(api.SECURITY_ATTRIBUTES),
                                         descriptor, False)  # noqa: FBT003 -- Win32 fields are positional
    if api.CreateDirectoryW(str(path), ctypes.byref(attributes)):
        return True
    code = ctypes.get_last_error()
    if code != _ERROR_ALREADY_EXISTS:
        raise _error(f"creating {path}", code)
    return False


def _take(path: Path, user: _Sid, descriptor) -> None:
    """Give an existing directory of this user's the private list, or refuse."""
    api = _bind()
    ctypes = api.ctypes
    owner = _read(path, _OWNER_SECURITY_INFORMATION)
    try:
        ours = api.EqualSid(owner.owner, user.pointer)
        if not ours:
            default = _token_sid(_TOKEN_OWNER)
            ours = api.EqualSid(owner.owner, default.pointer)
        if not ours:
            raise PermissionError(f"{path} is owned by {_sid_text(owner.owner)}, not by "
                                  f"this user ({user.text()})")
    finally:
        owner.free()
    present, defaulted = api.w.BOOL(), api.w.BOOL()
    dacl = ctypes.c_void_p()
    if not api.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present),
                                         ctypes.byref(dacl), ctypes.byref(defaulted)):
        raise _error("GetSecurityDescriptorDacl")
    code = api.SetNamedSecurityInfoW(
        str(path), _SE_FILE_OBJECT,
        _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, dacl, None)
    if code:
        raise _error(f"setting the access list of {path}", code)


class _Read:
    """What `GetNamedSecurityInfoW` returned; `free()` releases its descriptor."""

    def __init__(self, api, owner, dacl, descriptor):
        self._api = api
        self.owner = owner.value
        self.dacl = dacl.value
        self.descriptor = descriptor

    def free(self) -> None:
        if self.descriptor.value:
            self._api.LocalFree(self.descriptor)
            self.descriptor.value = None


def _read(path: Path, what: int) -> _Read:
    api = _bind()
    ctypes = api.ctypes
    owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    code = api.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, what, ctypes.byref(owner),
                                     None, ctypes.byref(dacl), None,
                                     ctypes.byref(descriptor))
    if code:
        raise _error(f"reading the security of {path}", code)
    return _Read(api, owner, dacl, descriptor)


def _grants_only_user(*, owner_ours: bool, entries) -> bool:
    """Whether an owner and an effective access list grant access to no one else.

    `entries` is None when the path has no access list, else a list of
    `(ace_type, ace_flags, access_mask, is_user)` for each entry. Inherit-only
    entries and deny entries grant nothing and are skipped; an entry of any
    other type than allowed or denied fails, as a missing list does.
    """
    if not owner_ours or entries is None:
        return False
    for ace_type, ace_flags, mask, is_user in entries:
        if ace_flags & _INHERIT_ONLY_ACE:
            continue
        if ace_type == _ACCESS_DENIED_ACE_TYPE:
            continue
        if ace_type != _ACCESS_ALLOWED_ACE_TYPE:
            return False
        if mask and not is_user:
            return False
    return True


def is_private(path: str | os.PathLike) -> bool:
    """Whether `path` is owned by this user (or this token's default owner) and its
    effective access list grants access to no one else. Inherited entries count."""
    api = _bind()
    ctypes = api.ctypes
    user = _token_sid(_TOKEN_USER)
    default = _token_sid(_TOKEN_OWNER)
    read = _read(Path(path), _OWNER_SECURITY_INFORMATION | _DACL_SECURITY_INFORMATION)
    try:
        if not read.owner:
            return False
        owner_ours = bool(api.EqualSid(read.owner, user.pointer)
                          or api.EqualSid(read.owner, default.pointer))
        if not read.dacl:
            return _grants_only_user(owner_ours=owner_ours, entries=None)
        count = ctypes.cast(read.dacl, ctypes.POINTER(api.ACL)).contents.AceCount
        entries = []
        for index in range(count):
            ace = ctypes.c_void_p()
            if not api.GetAce(read.dacl, index, ctypes.byref(ace)):
                raise _error("GetAce")
            header = ctypes.cast(ace, ctypes.POINTER(api.ACE_HEADER)).contents
            mask = ctypes.c_uint32.from_address(ace.value + 4).value
            is_user = (header.AceType == _ACCESS_ALLOWED_ACE_TYPE
                       and bool(api.EqualSid(ace.value + 8, user.pointer)))
            entries.append((header.AceType, header.AceFlags, mask, is_user))
        return _grants_only_user(owner_ours=owner_ours, entries=entries)
    finally:
        read.free()


def _only_user(path: Path, user: _Sid) -> bool:
    """Whether `path`'s access list is protected and allows no one but `user`."""
    api = _bind()
    ctypes = api.ctypes
    read = _read(path, _DACL_SECURITY_INFORMATION)
    try:
        if not read.dacl:
            return False  # no list at all: everyone has full access
        control, revision = api.w.WORD(), api.w.DWORD()
        if not api.GetSecurityDescriptorControl(read.descriptor, ctypes.byref(control),
                                                ctypes.byref(revision)):
            raise _error("GetSecurityDescriptorControl")
        if not control.value & _SE_DACL_PROTECTED:
            return False
        count = ctypes.cast(read.dacl, ctypes.POINTER(api.ACL)).contents.AceCount
        allowed = 0
        for index in range(count):
            ace = ctypes.c_void_p()
            if not api.GetAce(read.dacl, index, ctypes.byref(ace)):
                raise _error("GetAce")
            kind = ctypes.cast(ace, ctypes.POINTER(api.ACE_HEADER)).contents.AceType
            if kind == _ACCESS_DENIED_ACE_TYPE:
                continue
            if kind != _ACCESS_ALLOWED_ACE_TYPE:
                return False
            # ACCESS_ALLOWED_ACE: the header (4 bytes), the mask (4), then the SID.
            if not api.EqualSid(ace.value + 8, user.pointer):
                return False
            allowed += 1
        return allowed > 0
    finally:
        read.free()


# -- one process's handle -----------------------------------------------------------------

def process_handle(pid: int) -> int:
    """A handle on process `pid` that can wait on it, end it and read it."""
    api = _bind()
    handle = api.OpenProcess(
        _SYNCHRONIZE | _PROCESS_TERMINATE | _PROCESS_QUERY_LIMITED_INFORMATION,
        False, pid)  # noqa: FBT003 -- Win32 API arguments are positional
    if not handle:
        exc = _error(f"opening process {pid}")
        if exc.winerror == _ERROR_INVALID_PARAMETER:
            raise ProcessLookupError(f"no process {pid}") from exc
        raise exc
    return int(handle)


def wait_process(handle: int, timeout_ms: int) -> bool:
    """Whether process `handle` ended within `timeout_ms` milliseconds."""
    api = _bind()
    result = api.WaitForSingleObject(handle, timeout_ms)
    if result == _WAIT_OBJECT_0:
        return True
    if result == _WAIT_TIMEOUT:
        return False
    raise _error("WaitForSingleObject")


def terminate_process(handle: int) -> None:
    """End the process `handle` names, with exit code 1."""
    if not _bind().TerminateProcess(handle, 1):
        raise _error("TerminateProcess")


def close_handle(handle: int) -> None:
    """Close `handle`."""
    _bind().CloseHandle(handle)


def resume_process(pid: int) -> None:
    """Let a process started with `CREATE_SUSPENDED` run: resume each of its threads.

    A process started suspended has one thread, its main thread, until it runs. Raises
    `OSError` when the system's thread list can't be read, a thread can't be resumed,
    or the process has no thread.
    """
    api = _bind()
    ctypes = api.ctypes
    snapshot = api.CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
    if snapshot is None or snapshot == ctypes.c_void_p(-1).value:
        raise _error("CreateToolhelp32Snapshot")
    resumed = 0
    try:
        entry = api.THREADENTRY32()
        entry.dwSize = ctypes.sizeof(entry)
        more = api.Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32OwnerProcessID == pid:
                thread = api.OpenThread(_THREAD_SUSPEND_RESUME, False,  # noqa: FBT003 -- Win32 API arguments are positional
                                        entry.th32ThreadID)
                if not thread:
                    raise _error(f"opening thread {entry.th32ThreadID} of process {pid}")
                try:
                    if api.ResumeThread(thread) == _RESUME_FAILED:
                        raise _error(f"resuming thread {entry.th32ThreadID} of process {pid}")
                finally:
                    api.CloseHandle(thread)
                resumed += 1
            more = api.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        api.CloseHandle(snapshot)
    if not resumed:
        raise OSError(f"process {pid} has no thread to resume")


# -- Job Objects --------------------------------------------------------------------------

class Job:
    """A Job Object. `assign(pid)` puts a process in it (the processes it starts later
    join too); `start(args)` starts a process inside it; `terminate()` ends every process
    in it; `cpu_s()` reads the CPU time its processes used; `close()` lets go of it.

    With `kill_on_close=True` every process in the job is ended when the job's last handle
    closes: on `close()`, when this object is garbage collected, or when this process dies.
    With `breakaway=True` a process in the job may start a child outside it
    (`CREATE_BREAKAWAY_FROM_JOB`, which `moxi.proc.spawn(detached=True)` asks for).
    With `name`, the job is made under that name, which another process can open
    (`job_cpu_s`); a name some job already has raises `FileExistsError`, and no job is
    made.
    """

    def __init__(self, *, kill_on_close: bool = False, breakaway: bool = False,
                 name: str | None = None):
        api = _bind()
        self._handle = None
        api.ctypes.set_last_error(0)
        handle = api.CreateJobObjectW(None, name)
        if not handle:
            raise _error("CreateJobObjectW")
        if name is not None and api.ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            # The call opened a job someone else made under this name.
            api.CloseHandle(handle)
            import errno

            raise FileExistsError(errno.EEXIST, "a job with this name exists", name)
        self._handle = handle
        flags = ((_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE if kill_on_close else 0)
                 | (_JOB_OBJECT_LIMIT_BREAKAWAY_OK if breakaway else 0))
        if flags:
            info = api.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = flags
            if not api.SetInformationJobObject(handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                               api.ctypes.byref(info),
                                               api.ctypes.sizeof(info)):
                error = _error("SetInformationJobObject")
                self.close()
                raise error

    def assign(self, pid: int) -> None:
        api = _bind()
        process = api.OpenProcess(
            _PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)  # noqa: FBT003 -- Win32 API arguments are positional
        if not process:
            raise _error(f"opening process {pid}")
        try:
            if not api.AssignProcessToJobObject(self._handle, process):
                raise _error(f"putting process {pid} in a job")
        finally:
            api.CloseHandle(process)

    def start(self, args, **popen_kwargs):
        """Start `args` with `subprocess.Popen(args, **popen_kwargs)` inside this job and
        return the `Popen`.

        The process is created suspended (`CREATE_SUSPENDED` is added to its creation
        flags), put in the job, and only then is its one thread resumed, so it runs no
        instruction outside the job and every process it starts is born inside it. When
        putting it in the job or resuming it fails, the process is ended before it ran,
        waited for, and `OSError` is raised.
        """
        import subprocess

        flags = popen_kwargs.pop("creationflags", 0) | _CREATE_SUSPENDED
        child = subprocess.Popen(args, creationflags=flags, **popen_kwargs)
        try:
            self.assign(child.pid)
            _resume(child.pid)
        except BaseException:
            child.kill()
            child.wait()
            raise
        return child

    def cpu_s(self) -> float:
        """The user plus kernel CPU time, in seconds, of every process this job has held,
        those that ended included."""
        return _job_cpu_s(self._handle)

    def terminate(self, exit_code: int = 1) -> None:
        if self._handle and not _bind().TerminateJobObject(self._handle, exit_code):
            raise _error("TerminateJobObject")

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle:
            _bind().CloseHandle(handle)

    def __enter__(self) -> Job:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - nothing can be done about it at collection
            pass


def _job_cpu_s(handle) -> float:
    api = _bind()
    ctypes = api.ctypes
    info = api.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
    if not api.QueryInformationJobObject(handle, _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
                                         ctypes.byref(info), ctypes.sizeof(info), None):
        raise _error("QueryInformationJobObject")
    return (info.TotalUserTime + info.TotalKernelTime) / _TICKS_PER_S


def _resume(pid: int) -> None:
    """Resume the one thread of the suspended process `pid`, found in a thread snapshot
    (`subprocess` closes the thread handle `CreateProcess` gives it)."""
    api = _bind()
    ctypes = api.ctypes
    snapshot = api.CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
    if not snapshot or snapshot == ctypes.c_void_p(_INVALID_HANDLE).value:
        raise _error("CreateToolhelp32Snapshot")
    try:
        entry = api.THREADENTRY32()
        entry.dwSize = ctypes.sizeof(entry)
        found = api.Thread32First(snapshot, ctypes.byref(entry))
        while found and entry.th32OwnerProcessID != pid:
            found = api.Thread32Next(snapshot, ctypes.byref(entry))
        if not found:
            raise OSError(f"process {pid} has no thread to resume")
        thread_id = entry.th32ThreadID
    finally:
        api.CloseHandle(snapshot)
    thread = api.OpenThread(_THREAD_SUSPEND_RESUME, False, thread_id)  # noqa: FBT003 -- Win32 API arguments are positional
    if not thread:
        raise _error(f"opening thread {thread_id} of process {pid}")
    try:
        if api.ResumeThread(thread) == 0xFFFFFFFF:
            raise _error(f"resuming process {pid}")
    finally:
        api.CloseHandle(thread)


def job_cpu_s(name: str) -> float:
    """The CPU time, in seconds, of every process the job named `name` has held, read by
    a process inside it. Raises `OSError` when no such job opens for query, or when the
    calling process is not in it."""
    api = _bind()
    ctypes = api.ctypes
    handle = api.OpenJobObjectW(_JOB_OBJECT_QUERY, False, name)  # noqa: FBT003 -- Win32 API arguments are positional
    if not handle:
        raise _error(f"opening the job {name}")
    try:
        inside = api.w.BOOL()
        if not api.IsProcessInJob(api.GetCurrentProcess(), handle, ctypes.byref(inside)):
            raise _error("IsProcessInJob")
        if not inside.value:
            raise OSError(f"this process is not in the job {name}")
        return _job_cpu_s(handle)
    finally:
        api.CloseHandle(handle)


def is_below_normal() -> bool:
    """Whether this process runs below the normal priority class (below normal or idle),
    the class every child that asks for none inherits."""
    api = _bind()
    priority = api.GetPriorityClass(api.GetCurrentProcess())
    if not priority:
        raise _error("GetPriorityClass")
    return priority in (_BELOW_NORMAL_PRIORITY_CLASS, _IDLE_PRIORITY_CLASS)
