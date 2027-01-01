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
- `open_shared(path)` opens a file to read it, as a descriptor, letting other processes
  rename, replace and delete it meanwhile.
- `user_sid()` is the current user's SID as text, `S-1-5-21-...`; `account_sid(name)` is
  the SID of the account a name stands for, or None when Windows can't resolve it.
- `known_folder(name)` is one of the user's own folders (roaming and local application
  data, the profile), asked of the shell and not read from the environment;
  `hold_known_folders()` asks for them all at once and keeps the answers.
- `pipe_name(handle)` is the name of the pipe a handle is an end of.
- `console(handle)` says whether a handle is a console's.
- `lock_shared(handle, offset)` tries once to lock one byte of a file shared, and
  `unlock_byte(handle, offset)` lets that byte go.
- `pipe_client_pid(handle)` is the pid of the process at the client end of a named pipe,
  and `pipe_server_pid(handle)` the pid of the process at its server end.
- `Job` is a Job Object: the processes put in it can be ended together, and, made with
  `kill_on_close=True`, they end when the job's last handle closes, which happens when
  the process holding it dies. Made with `memory_mib`, its processes together may commit
  no more than that, and the first commit past it ends the whole job. `Job.start` starts
  a process inside one, suspended until the job holds it; `Job.cpu_s()` is the CPU time
  of every process the job has held, and `Job.running()` how many of them the job still
  counts. `Job.end(timeout_s)` terminates the job and waits until the processes it held
  are gone, within that bound, and says whether they were (`JobEnd`).
- `job_cpu_s(name)` is that CPU time for a named job the calling process is in.
- `cap_job_name(kind, pid)` names the job a memory cap puts process `pid` in;
  `cap_root_name()` names a cell that holds that pid (`Job.name_root`), for the cap's
  environment to carry; and `cap_job_limit(ancestors, root_name)` finds the nearest job
  that holds the calling process with a memory limit: a cap's job found through that
  cell, or named for the process or an ancestor, or its own job.
- `is_below_normal()` says whether this process runs below the normal priority class, and
  `lower_priority()` puts it in the class below normal.
- `process_handle(pid)`, `wait_process(handle, timeout_ms)`, `terminate_process(handle)`
  and `close_handle(handle)` open, wait on, end and close one process's handle.
- `PseudoConsole` is a pseudo-console (ConPTY) of a given size with one process started
  on it inside a `Job`, whose output it reads and to whose input it writes keys, and `pseudo_console_here()` says whether this Windows has one
  (Windows 10 1809 and later). Its calls are bound apart from the rest, so a Windows
  without them loses nothing else.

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
_ERROR_LOCK_VIOLATION = 33
_ERROR_ALREADY_EXISTS = 183
_GENERIC_WRITE = 0x40000000
_GENERIC_READ = 0x80000000
_FILE_SHARE_ALL = 0x1 | 0x2 | 0x4
_CREATE_NEW = 1
_OPEN_EXISTING = 3
_ERROR_FILE_NOT_FOUND = 2
_ERROR_PATH_NOT_FOUND = 3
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
_INFINITE = 0xFFFFFFFF
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x0100
_JOB_OBJECT_LIMIT_JOB_MEMORY = 0x0200
_JOB_OBJECT_ASSOCIATE_COMPLETION_PORT_INFORMATION = 7
_JOB_OBJECT_MSG_JOB_MEMORY_LIMIT = 10
# The completion keys of a job's own messages and of the one that stops its port's thread.
_JOB_KEY = 1
_STOP_KEY = 2
#: The exit code every process of a job ended past its memory limit gets: Windows'
#: STATUS_NO_MEMORY.
MEMORY_EXIT = 0xC0000017
_JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
_JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3
_ERROR_MORE_DATA = 234
_JOB_OBJECT_QUERY = 0x0004
_PAGE_READWRITE = 0x04
_FILE_MAP_WRITE = 0x0002
_FILE_MAP_READ = 0x0004
_CREATE_SUSPENDED = 0x00000004
_TH32CS_SNAPTHREAD = 0x00000004
_THREAD_SUSPEND_RESUME = 0x0002
_INVALID_HANDLE = -1
_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
_IDLE_PRIORITY_CLASS = 0x00000040
#: Job accounting counts time in units of 100 ns.
_TICKS_PER_S = 10_000_000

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

    class JOBOBJECT_ASSOCIATE_COMPLETION_PORT(  # noqa: N801 -- Win32 structure name
            ctypes.Structure):
        _fields_ = [("CompletionKey", void_pointer), ("CompletionPort", w.HANDLE)]

    class OVERLAPPED(ctypes.Structure):
        # Offset and OffsetHigh share a union with a pointer, which is no wider than both.
        _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                    ("Offset", w.DWORD), ("OffsetHigh", w.DWORD), ("hEvent", w.HANDLE)]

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
    api.JOBOBJECT_ASSOCIATE_COMPLETION_PORT = JOBOBJECT_ASSOCIATE_COMPLETION_PORT
    api.THREADENTRY32 = THREADENTRY32
    api.OVERLAPPED = OVERLAPPED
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
    api.CreateIoCompletionPort = bind(kernel32, "CreateIoCompletionPort", w.HANDLE,
                                      w.HANDLE, w.HANDLE, ctypes.c_size_t, w.DWORD)
    api.GetQueuedCompletionStatus = bind(kernel32, "GetQueuedCompletionStatus", w.BOOL,
                                         w.HANDLE, ctypes.POINTER(w.DWORD),
                                         ctypes.POINTER(ctypes.c_size_t),
                                         void_pointer_pointer, w.DWORD)
    api.PostQueuedCompletionStatus = bind(kernel32, "PostQueuedCompletionStatus", w.BOOL,
                                          w.HANDLE, w.DWORD, ctypes.c_size_t, void_pointer)
    api.OpenJobObjectW = bind(kernel32, "OpenJobObjectW", w.HANDLE, w.DWORD, w.BOOL,
                              w.LPCWSTR)
    api.QueryInformationJobObject = bind(kernel32, "QueryInformationJobObject", w.BOOL,
                                         w.HANDLE, ctypes.c_int, void_pointer, w.DWORD,
                                         ctypes.POINTER(w.DWORD))
    api.IsProcessInJob = bind(kernel32, "IsProcessInJob", w.BOOL, w.HANDLE, w.HANDLE,
                              ctypes.POINTER(w.BOOL))
    api.CreateFileMappingW = bind(kernel32, "CreateFileMappingW", w.HANDLE, w.HANDLE,
                                  void_pointer, w.DWORD, w.DWORD, w.DWORD, w.LPCWSTR)
    api.OpenFileMappingW = bind(kernel32, "OpenFileMappingW", w.HANDLE, w.DWORD, w.BOOL,
                                w.LPCWSTR)
    api.MapViewOfFile = bind(kernel32, "MapViewOfFile", void_pointer, w.HANDLE, w.DWORD,
                             w.DWORD, w.DWORD, ctypes.c_size_t)
    api.UnmapViewOfFile = bind(kernel32, "UnmapViewOfFile", w.BOOL, void_pointer)
    api.CreateToolhelp32Snapshot = bind(kernel32, "CreateToolhelp32Snapshot", w.HANDLE,
                                        w.DWORD, w.DWORD)
    api.Thread32First = bind(kernel32, "Thread32First", w.BOOL, w.HANDLE,
                             ctypes.POINTER(THREADENTRY32))
    api.Thread32Next = bind(kernel32, "Thread32Next", w.BOOL, w.HANDLE,
                            ctypes.POINTER(THREADENTRY32))
    api.OpenThread = bind(kernel32, "OpenThread", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    api.ResumeThread = bind(kernel32, "ResumeThread", w.DWORD, w.HANDLE)
    api.GetPriorityClass = bind(kernel32, "GetPriorityClass", w.DWORD, w.HANDLE)
    api.SetPriorityClass = bind(kernel32, "SetPriorityClass", w.BOOL, w.HANDLE, w.DWORD)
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
    api.LookupAccountNameW = bind(advapi32, "LookupAccountNameW", w.BOOL, w.LPCWSTR,
                                  w.LPCWSTR, void_pointer, ctypes.POINTER(w.DWORD),
                                  w.LPWSTR, ctypes.POINTER(w.DWORD),
                                  ctypes.POINTER(ctypes.c_int))
    api.GetAce = bind(advapi32, "GetAce", w.BOOL, void_pointer, w.DWORD, void_pointer_pointer)
    api.EqualSid = bind(advapi32, "EqualSid", w.BOOL, void_pointer, void_pointer)
    api.GetNamedPipeClientProcessId = bind(kernel32, "GetNamedPipeClientProcessId", w.BOOL,
                                           w.HANDLE, ctypes.POINTER(w.ULONG))
    api.GetNamedPipeServerProcessId = bind(kernel32, "GetNamedPipeServerProcessId", w.BOOL,
                                           w.HANDLE, ctypes.POINTER(w.ULONG))
    api.GetFileType = bind(kernel32, "GetFileType", w.DWORD, w.HANDLE)
    api.GetConsoleMode = bind(kernel32, "GetConsoleMode", w.BOOL, w.HANDLE,
                              ctypes.POINTER(w.DWORD))
    api.LockFileEx = bind(kernel32, "LockFileEx", w.BOOL, w.HANDLE, w.DWORD, w.DWORD,
                          w.DWORD, w.DWORD, ctypes.POINTER(OVERLAPPED))
    api.UnlockFileEx = bind(kernel32, "UnlockFileEx", w.BOOL, w.HANDLE, w.DWORD, w.DWORD,
                            w.DWORD, ctypes.POINTER(OVERLAPPED))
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


def account_sid(name: str) -> str | None:
    """The SID, as text, of the account `name` stands for (`DOMAIN\\user`, `user@domain`
    or a bare name), or None when Windows can't resolve it."""
    api = _bind()
    ctypes, w = api.ctypes, api.w
    size, domain_size, use = w.DWORD(), w.DWORD(), ctypes.c_int()
    # The first call fails and gives the two sizes; for an unknown name both stay 0.
    api.LookupAccountNameW(None, name, None, ctypes.byref(size), None,
                           ctypes.byref(domain_size), ctypes.byref(use))
    if not size.value:
        return None
    buffer = ctypes.create_string_buffer(size.value)
    domain = ctypes.create_unicode_buffer(domain_size.value or 1)
    if not api.LookupAccountNameW(None, name, buffer, ctypes.byref(size), domain,
                                  ctypes.byref(domain_size), ctypes.byref(use)):
        return None
    return _sid_text(ctypes.addressof(buffer))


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
#: The folders `hold_known_folders` read, by name: `known_folder` gives these from then on.
_held_folders: dict[str, str] = {}  # noqa: MX3 -- Windows names these Known Folders


def known_folder(name: str) -> str:  # noqa: MX3 -- Windows names these Known Folders
    """The current user's known folder `name` (`roaming`, `local` or `profile`), asked of
    the shell (`SHGetKnownFolderPath`), never read from an environment variable.

    The call names this process's own token. Without one, the shell expands the
    `%USERPROFILE%` its registry entries hold from the process's environment, and keeps
    the first answer for the life of the process; with the token it reads the account's
    own profile, so every process of the account gets the same folders whatever its
    environment says.

    Once `hold_known_folders` has run, the folder it read is given without asking again.

    Raises `OSError` when the shell gives none, as for an account with no profile loaded.
    """
    if name in _held_folders:
        return _held_folders[name]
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


def hold_known_folders() -> None:  # noqa: MX3 -- Windows names these Known Folders
    """Ask the shell for every folder `KNOWN_FOLDERS` names now, and have `known_folder`
    give these answers for the rest of the process, so it can name them when it may no
    longer load a library (the render audit hook refuses `ctypes.dlopen`). A folder the
    shell gives none for is not held, and is asked for again."""
    for name in KNOWN_FOLDERS:
        try:
            _held_folders[name] = known_folder(name)
        except OSError:
            continue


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


# -- byte locks ---------------------------------------------------------------------------

_LOCKFILE_FAIL_IMMEDIATELY = 0x1


def _at(api, offset: int):
    """An OVERLAPPED that names the byte at `offset`."""
    at = api.OVERLAPPED()
    at.Offset = offset & 0xFFFFFFFF
    at.OffsetHigh = offset >> 32
    return at


def lock_shared(handle: int, offset: int) -> bool:
    """Try once to lock the one byte at `offset` of the file `handle` is open on, shared:
    True when held, False when another handle holds it exclusively (any process's, this
    one's included). Any other failure raises `OSError`."""
    api = _bind()
    at = _at(api, offset)
    if api.LockFileEx(handle, _LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, api.ctypes.byref(at)):
        return True
    code = api.ctypes.get_last_error()
    if code == _ERROR_LOCK_VIOLATION:
        return False
    raise _error("LockFileEx", code)


def unlock_byte(handle: int, offset: int) -> None:
    """Let go of this handle's lock on the one byte at `offset`. Raises `OSError` when it
    holds none."""
    api = _bind()
    if not api.UnlockFileEx(handle, 0, 1, 0, api.ctypes.byref(_at(api, offset))):
        raise _error("UnlockFileEx")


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


def open_shared(path: str | os.PathLike) -> int:
    """A read-only descriptor of the file `path`, opened with every share mode, delete
    included, so another process may rename or delete the file while it is open
    (Python's own `open` leaves delete out, and a rename of the file then fails). A
    replace of another file over `path` still fails while it is open.
    Raises `FileNotFoundError` when nothing is at `path`, `OSError` for any other
    failure."""
    import errno
    import msvcrt

    api = _bind()
    ctypes = api.ctypes
    handle = api.CreateFileW(str(path), _GENERIC_READ, _FILE_SHARE_ALL, None,
                             _OPEN_EXISTING, _FILE_ATTRIBUTE_NORMAL, None)
    if handle is None or handle == ctypes.c_void_p(-1).value:
        code = ctypes.get_last_error()
        if code in (_ERROR_FILE_NOT_FOUND, _ERROR_PATH_NOT_FOUND):
            raise FileNotFoundError(errno.ENOENT, "no such file", str(path))
        raise _error(f"opening {path}", code)
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        api.CloseHandle(handle)
        raise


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


def _only_user(path: Path, user: _Sid, *, inherited: bool = False) -> bool:
    """Whether `path`'s access list is protected and allows no one but `user`. With
    `inherited`, a list taken from the parent (not protected) counts too when it allows no
    one but `user`."""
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
        if not control.value & _SE_DACL_PROTECTED and not inherited:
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


def wait_handle(pid: int) -> int | None:
    """A handle on process `pid` that can only wait on it and read it, or None where
    this account may not open it. A pid that names no process raises
    `ProcessLookupError`. While the handle is open the pid names that process alone."""
    api = _bind()
    handle = api.OpenProcess(_SYNCHRONIZE | _PROCESS_QUERY_LIMITED_INFORMATION,
                             False, pid)  # noqa: FBT003 -- Win32 API arguments are positional
    if not handle:
        exc = _error(f"opening process {pid}")
        if exc.winerror == _ERROR_INVALID_PARAMETER:
            raise ProcessLookupError(f"no process {pid}") from exc
        return None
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


# -- Job Objects --------------------------------------------------------------------------

class Job:
    """A Job Object. `assign(pid)` puts a process in it (the processes it starts later
    join too); `start(args)` starts a process inside it; `terminate()` starts the end of
    every process in it; `end(timeout_s)` terminates it and waits until those processes
    are gone; `cpu_s()` reads the CPU time its processes used; `running()` reads how many
    of them the job counts; `close()` lets go of it.

    With `kill_on_close=True` every process in the job is ended when the job's last handle
    closes: on `close()`, when this object is garbage collected, or when this process dies.
    With `breakaway=True` a process in the job may start a child outside it
    (`CREATE_BREAKAWAY_FROM_JOB`, which `moxi.proc.spawn(detached=True)` asks for).
    With `name`, the job is made under that name, which another process can open
    (`job_cpu_s`); a name some job already has raises `FileExistsError`, and no job is
    made. `name_root(name, pid)` makes a cell, held as long as the job is, that says which
    pid a named cap job is named for.

    With `memory_mib`, the processes in the job may commit at most that many MiB of
    private memory together. The commit that would pass it fails in the process that
    made it, and the job's message for it reaches a thread of this process, which
    terminates the whole job with `MEMORY_EXIT`, so a process that caught the failure
    ends too; `memory_ended` is then True. The thread holds the job's completion port,
    so the limit ends the job only while this process lives and keeps the job: a caller
    makes it `kill_on_close` too, so the job's processes end with this process.
    """

    def __init__(self, *, kill_on_close: bool = False, breakaway: bool = False,
                 name: str | None = None, memory_mib: int | None = None):
        api = _bind()
        self._handle = None
        self._port = None
        self._root = None
        self._thread = None
        self.memory_ended = False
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
                 | (_JOB_OBJECT_LIMIT_BREAKAWAY_OK if breakaway else 0)
                 | (_JOB_OBJECT_LIMIT_JOB_MEMORY if memory_mib else 0))
        if memory_mib:
            self._watch_memory(api, handle)
        if flags:
            info = api.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = flags
            if memory_mib:
                info.JobMemoryLimit = int(memory_mib) << 20
            if not api.SetInformationJobObject(handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                               api.ctypes.byref(info),
                                               api.ctypes.sizeof(info)):
                error = _error("SetInformationJobObject")
                self.close()
                raise error

    def _watch_memory(self, api, handle) -> None:
        """Give the job a completion port and start the thread that ends the job at its
        memory limit's message."""
        import threading

        port = api.CreateIoCompletionPort(_INVALID_HANDLE, None, 0, 1)
        if not port:
            error = _error("CreateIoCompletionPort")
            self.close()
            raise error
        self._port = port
        link = api.JOBOBJECT_ASSOCIATE_COMPLETION_PORT(_JOB_KEY, port)
        if not api.SetInformationJobObject(
                handle, _JOB_OBJECT_ASSOCIATE_COMPLETION_PORT_INFORMATION,
                api.ctypes.byref(link), api.ctypes.sizeof(link)):
            error = _error("SetInformationJobObject")
            self.close()
            raise error
        self._thread = threading.Thread(target=self._port_loop, args=(api, handle, port),
                                        name="moxi-job-memory", daemon=True)
        self._thread.start()

    def _port_loop(self, api, handle, port) -> None:
        ctypes = api.ctypes
        message, key = api.w.DWORD(), ctypes.c_size_t()
        overlapped = ctypes.c_void_p()
        while api.GetQueuedCompletionStatus(port, ctypes.byref(message), ctypes.byref(key),
                                            ctypes.byref(overlapped), _INFINITE):
            if key.value == _STOP_KEY:
                return
            if key.value == _JOB_KEY and message.value == _JOB_OBJECT_MSG_JOB_MEMORY_LIMIT:
                self.memory_ended = True
                api.TerminateJobObject(handle, MEMORY_EXIT)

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

    def name_root(self, name: str, pid: int) -> None:
        """Make the cell `name` (from `cap_root_name`) hold `pid`, the process this cap
        job is named for, until the job is closed. A process whose environment carries
        `name` then finds the job through it (`cap_job_limit`), whichever of its parents
        have ended. A name some cell already has is left as it is."""
        api = _bind()
        ctypes = api.ctypes
        ctypes.set_last_error(0)
        cell = api.CreateFileMappingW(_INVALID_HANDLE, None, _PAGE_READWRITE, 0,
                                      ctypes.sizeof(ctypes.c_uint32), name)
        if not cell:
            raise _error("CreateFileMappingW")
        if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            api.CloseHandle(cell)
            return
        try:
            view = api.MapViewOfFile(cell, _FILE_MAP_WRITE, 0, 0, ctypes.sizeof(ctypes.c_uint32))
            if not view:
                raise _error("MapViewOfFile")
            ctypes.c_uint32.from_address(view).value = pid
            api.UnmapViewOfFile(view)
        except BaseException:
            api.CloseHandle(cell)
            raise
        self.close_root()
        self._root = cell

    def close_root(self) -> None:
        """Let go of the cell `name_root` made, if any."""
        cell, self._root = self._root, None
        if cell:
            _bind().CloseHandle(cell)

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

    def running(self) -> int:
        """How many processes the job counts as active: its accounting's
        `ActiveProcesses`. It says nothing of their end after `terminate()`: the job
        stops counting a process it terminates at once, while the process may run on for
        a while (`end` waits for that)."""
        return _job_accounting(self._handle).ActiveProcesses

    def pids(self) -> list[int]:
        """The ids of the processes the job holds now (`JobObjectBasicProcessIdList`)."""
        return _job_pids(self._handle)

    def terminate(self, exit_code: int = 1) -> None:
        """Start the end of every process in the job: they may run on for a while."""
        if self._handle and not _bind().TerminateJobObject(self._handle, exit_code):
            raise _error("TerminateJobObject")

    def end(self, timeout_s: float, exit_code: int = 1) -> JobEnd:
        """Terminate the job and wait until every process it held is gone, within
        `timeout_s` seconds all told, and say whether they were (`JobEnd`).

        A wait handle on each process is taken before the terminate, from the job's list
        of process ids, which is read again until it shows no process not seen yet (and
        once more after the terminate): a process started while the list is read is
        waited for too. A process gone before its handle is taken counts as gone; one this
        account may not open is not waited for, and `JobEnd.unopened` names it. A list that
        can't be read is `JobEnd.error`: what was found by then is still waited for. A
        terminate that fails raises `OSError`. Every handle taken is closed on every path.
        A closed job ends nothing and returns at once."""
        if not self._handle:
            return JobEnd((), (), None)
        return _end_listed(_JobCalls(self), timeout_s, exit_code)

    def close(self) -> None:
        port, self._port = self._port, None
        if port:
            api = _bind()
            api.PostQueuedCompletionStatus(port, 0, _STOP_KEY, None)
            if self._thread is not None:
                import threading

                if self._thread is not threading.current_thread():
                    self._thread.join(5)
            api.CloseHandle(port)
        self.close_root()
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


def _job_accounting(handle):
    """The job's `JOBOBJECT_BASIC_ACCOUNTING_INFORMATION`."""
    api = _bind()
    ctypes = api.ctypes
    info = api.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
    if not api.QueryInformationJobObject(handle, _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
                                         ctypes.byref(info), ctypes.sizeof(info), None):
        raise _error("QueryInformationJobObject")
    return info


def _job_pids(handle) -> list[int]:
    """The ids of the processes job `handle` holds. The list is read into room for as
    many ids as the job says it holds, again while that grows between two reads: a list
    cut short fails (ERROR_MORE_DATA) or holds fewer ids than the job says it holds."""
    api = _bind()
    ctypes = api.ctypes
    room = 16
    while True:
        class PidList(ctypes.Structure):  # JOBOBJECT_BASIC_PROCESS_ID_LIST with `room` ids
            _fields_ = [("NumberOfAssignedProcesses", api.w.DWORD),
                        ("NumberOfProcessIdsInList", api.w.DWORD),
                        ("ProcessIdList", ctypes.c_size_t * room)]

        info = PidList()
        if api.QueryInformationJobObject(handle, _JOB_OBJECT_BASIC_PROCESS_ID_LIST,
                                         ctypes.byref(info), ctypes.sizeof(info), None):
            listed = min(int(info.NumberOfProcessIdsInList), room)
            if listed < room or int(info.NumberOfAssignedProcesses) <= room:
                return [int(pid) for pid in info.ProcessIdList[:listed]]
        else:
            code = ctypes.get_last_error()
            if code != _ERROR_MORE_DATA:
                raise _error("QueryInformationJobObject", code)
        room = max(room * 2, int(info.NumberOfAssignedProcesses) + 8)


class JobEnd(tuple):
    """What `Job.end` found: `left`, the ids of the processes it held a handle on that
    were not gone within its bound; `unopened`, those this account may not open, whose
    end it could not wait for; `error`, the `OSError` of a list of the job's processes
    that could not be read, or None. `gone` is whether every process was seen gone."""

    __slots__ = ()

    def __new__(cls, left: tuple[int, ...], unopened: tuple[int, ...],
                error: OSError | None):
        return super().__new__(cls, (tuple(left), tuple(unopened), error))

    @property
    def left(self) -> tuple[int, ...]:
        return self[0]

    @property
    def unopened(self) -> tuple[int, ...]:
        return self[1]

    @property
    def error(self) -> OSError | None:
        return self[2]

    @property
    def gone(self) -> bool:
        return not self.left and not self.unopened and self.error is None


class _JobCalls:
    """The Windows calls `_end_listed` makes for one job."""

    def __init__(self, job: Job):
        self.job = job

    def pids(self) -> list[int]:
        return self.job.pids()

    def open(self, pid: int) -> int | None:
        """A wait handle on `pid`, or None where it may not be opened. A pid that names
        no process, or now names one outside the job (its process ended and the pid was
        given again), raises `ProcessLookupError`."""
        handle = wait_handle(pid)
        if handle is None:
            return None
        api = _bind()
        inside = api.w.BOOL()
        if api.IsProcessInJob(handle, self.job._handle, api.ctypes.byref(inside)) \
                and not inside.value:
            api.CloseHandle(handle)
            raise ProcessLookupError(f"process {pid} is not in the job")
        return handle

    def terminate(self, exit_code: int) -> None:
        self.job.terminate(exit_code)

    def wait(self, handle: int, timeout_ms: int) -> bool:
        return wait_process(handle, timeout_ms)

    def close(self, handle: int) -> None:
        close_handle(handle)


def _end_listed(calls, timeout_s: float, exit_code: int) -> JobEnd:
    """`Job.end` through `calls`, which lists the job's pids, opens a wait handle on one
    (None where it may not; `ProcessLookupError` where it is gone), terminates the job,
    waits on a handle for some milliseconds and closes one: the decisions are here, the
    Windows calls in `_JobCalls`."""
    import math
    import time

    deadline = time.monotonic() + max(timeout_s, 0.0)
    held: dict[int, int] = {}
    seen: set[int] = set()
    unopened: list[int] = []
    error: list[OSError] = []

    def gather() -> None:
        # Read the list until it shows no process not seen yet, or the bound has passed.
        while not error:
            try:
                fresh = [pid for pid in calls.pids() if pid not in seen]
            except OSError as exc:
                error.append(exc)
                return
            if not fresh:
                return
            for pid in fresh:
                seen.add(pid)
                try:
                    handle = calls.open(pid)
                except ProcessLookupError:
                    continue            # gone already
                if handle is None:
                    unopened.append(pid)
                else:
                    held[pid] = handle
            if time.monotonic() >= deadline:
                return

    try:
        gather()
        calls.terminate(exit_code)
        gather()
        left = []
        for pid, handle in held.items():
            remaining_ms = math.ceil(max(deadline - time.monotonic(), 0.0) * 1000)
            try:
                if not calls.wait(handle, remaining_ms):
                    left.append(pid)
            except OSError as exc:
                left.append(pid)
                if not error:
                    error.append(exc)
        return JobEnd(tuple(left), tuple(unopened), error[0] if error else None)
    finally:
        for handle in held.values():
            calls.close(handle)


def _job_cpu_s(handle) -> float:
    info = _job_accounting(handle)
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


#: The kinds a cap's job is named by.
CAP_KINDS = ("run", "job")


def cap_job_name(kind: str, pid: int) -> str:
    """The name of the job a memory cap of `kind` (`run` or `job`) puts process `pid` in:
    `Local\\moxi-cap-<kind>-<pid>`, in this session's namespace."""
    if kind not in CAP_KINDS:
        raise ValueError(f"a cap's kind is one of {', '.join(CAP_KINDS)}, not {kind!r}")
    return f"Local\\moxi-cap-{kind}-{pid}"


def cap_root_name() -> str:
    """A new name for the cell a cap job's maker puts its root's pid in (`Job.name_root`):
    `Local\\moxi-cap-root-<this pid>-<random hex>`. The maker puts the name in the
    root's environment before the root starts, when the root's pid is not yet known."""
    import secrets

    return f"Local\\moxi-cap-root-{os.getpid()}-{secrets.token_hex(6)}"


def _root_pid(api, name: str) -> int | None:
    """The pid the cell `name` holds, or None when no such cell opens or it holds none."""
    ctypes = api.ctypes
    cell = api.OpenFileMappingW(_FILE_MAP_READ, False, name)  # noqa: FBT003 -- Win32 API arguments are positional
    if not cell:
        return None
    try:
        view = api.MapViewOfFile(cell, _FILE_MAP_READ, 0, 0, ctypes.sizeof(ctypes.c_uint32))
        if not view:
            return None
        try:
            return ctypes.c_uint32.from_address(view).value or None
        finally:
            api.UnmapViewOfFile(view)
    finally:
        api.CloseHandle(cell)


def cap_job_limit(ancestors, root_name: str | None = None) -> tuple[str, int] | None:
    """The nearest job holding the calling process that has a memory limit, as (kind,
    bytes): a cap's job named by `cap_job_name` that holds the calling process, looked
    for first under the pid the cell `root_name` holds (`Job.name_root`), then for the
    calling process itself and, nearest first, for each pid of `ancestors`; else its own
    job (kind `""`, as nothing names it). Where the own job has a limit other than that
    cap's job, it is a job inside the cap's, and nearer, so the own job is the answer. A
    job's limit is its job-wide one, else its per-process one. None when no such job is
    found; `OSError` when the own job can't be read.

    The own job alone is not enough: Windows reads only the innermost job a process is
    in, a launcher between the cap's job and the process (a virtual environment's
    `python.exe`) puts its own job inside, and a process a capped run's root started sits
    in the cap's job, which is named for the root, not for it. The ancestors alone are
    not enough either: a process whose parent has ended has no parent to walk past, so
    the cap's maker gives its root's environment the cell's name, and every process
    started under the root that keeps that environment reads the root's pid there."""
    api = _bind()
    ctypes = api.ctypes
    me = api.GetCurrentProcess()
    inside = api.w.BOOL()
    if not api.IsProcessInJob(me, None, ctypes.byref(inside)):
        raise _error("IsProcessInJob")
    if not inside.value:
        return None
    own = _job_limit(None)
    pids = [os.getpid(), *ancestors]
    root = _root_pid(api, root_name) if root_name else None
    if root is not None:
        pids.insert(0, root)
    for pid in pids:
        found = _cap_job_holding(api, me, pid)
        if found is not None:
            return found if own is None or own == found[1] else ("", own)
    return None if own is None else ("", own)


def _cap_job_holding(api, me, pid: int) -> tuple[str, int] | None:
    """(kind, bytes) for a cap's job named for `pid` that holds process `me` and has a
    memory limit, or None."""
    ctypes = api.ctypes
    for kind in CAP_KINDS:
        handle = api.OpenJobObjectW(_JOB_OBJECT_QUERY, False, cap_job_name(kind, pid))  # noqa: FBT003 -- Win32 API arguments are positional
        if not handle:
            continue
        try:
            held = api.w.BOOL()
            if not (api.IsProcessInJob(me, handle, ctypes.byref(held)) and held.value):
                continue
            limit = _job_limit(handle)
            if limit is not None:
                return kind, limit
        finally:
            api.CloseHandle(handle)
    return None


def _job_limit(handle) -> int | None:
    """The memory limit, in bytes, of job `handle` (None: the calling process's own),
    or None when it has none."""
    api = _bind()
    ctypes = api.ctypes
    info = api.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    if not api.QueryInformationJobObject(handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                         ctypes.byref(info), ctypes.sizeof(info), None):
        raise _error("QueryInformationJobObject")
    flags = info.BasicLimitInformation.LimitFlags
    if flags & _JOB_OBJECT_LIMIT_JOB_MEMORY:
        return int(info.JobMemoryLimit)
    if flags & _JOB_OBJECT_LIMIT_PROCESS_MEMORY:
        return int(info.ProcessMemoryLimit)
    return None


def is_below_normal() -> bool:
    """Whether this process runs below the normal priority class (below normal or idle),
    the class every child that asks for none inherits."""
    api = _bind()
    priority = api.GetPriorityClass(api.GetCurrentProcess())
    if not priority:
        raise _error("GetPriorityClass")
    return priority in (_BELOW_NORMAL_PRIORITY_CLASS, _IDLE_PRIORITY_CLASS)


def lower_priority() -> bool:
    """Put this process in the below-normal priority class, unless it already runs below
    normal. Returns whether it runs below normal now, read back: a job that sets the class
    of its processes keeps its own, and the call still succeeds."""
    if is_below_normal():
        return True
    api = _bind()
    if not api.SetPriorityClass(api.GetCurrentProcess(), _BELOW_NORMAL_PRIORITY_CLASS):
        raise _error("SetPriorityClass")
    return is_below_normal()


# -- pseudo-consoles ----------------------------------------------------------------------

_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_UNICODE_ENVIRONMENT = 0x00000400  # noqa: MX3 -- the Win32 flag's own name
_STARTF_USESTDHANDLES = 0x00000100
_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_THREAD_TERMINATE = 0x0001
_ERROR_BROKEN_PIPE = 109
_ERROR_OPERATION_ABORTED = 995

_console_api = None


def pseudo_console_here() -> bool:
    """Whether this Windows has a pseudo-console (`CreatePseudoConsole`, Windows 10 1809
    and later)."""
    import ctypes

    return hasattr(ctypes.WinDLL("kernel32"), "CreatePseudoConsole")


def _bind_console():
    """Load the pseudo-console calls once, apart from `_bind`, so a Windows without them
    breaks nothing else."""
    global _console_api
    if _console_api is not None:
        return _console_api
    api = _bind()
    ctypes = api.ctypes
    w = api.w
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def bind(name, restype, *argtypes):
        fn = getattr(kernel32, name)
        fn.restype = restype
        fn.argtypes = list(argtypes)
        return fn

    class COORD(ctypes.Structure):
        _fields_ = [("X", w.SHORT), ("Y", w.SHORT)]

    class STARTUPINFOW(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR),
                    ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD),
                    ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                    ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD),
                    ("dwFillAttribute", w.DWORD), ("dwFlags", w.DWORD),
                    ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                    ("lpReserved2", ctypes.c_void_p), ("hStdInput", w.HANDLE),
                    ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]

    class STARTUPINFOEXW(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                    ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

    handle_pointer = ctypes.POINTER(w.HANDLE)
    api.COORD = COORD
    api.STARTUPINFOEXW = STARTUPINFOEXW
    api.PROCESS_INFORMATION = PROCESS_INFORMATION
    api.CreatePipe = bind("CreatePipe", w.BOOL, handle_pointer, handle_pointer,
                          ctypes.c_void_p, w.DWORD)
    api.CreatePseudoConsole = bind("CreatePseudoConsole", ctypes.c_long, COORD, w.HANDLE,
                                   w.HANDLE, w.DWORD, ctypes.POINTER(ctypes.c_void_p))
    api.ClosePseudoConsole = bind("ClosePseudoConsole", None, ctypes.c_void_p)
    api.InitializeProcThreadAttributeList = bind(
        "InitializeProcThreadAttributeList", w.BOOL, ctypes.c_void_p, w.DWORD, w.DWORD,
        ctypes.POINTER(ctypes.c_size_t))
    api.UpdateProcThreadAttribute = bind(
        "UpdateProcThreadAttribute", w.BOOL, ctypes.c_void_p, w.DWORD, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p)
    api.DeleteProcThreadAttributeList = bind("DeleteProcThreadAttributeList", None,
                                             ctypes.c_void_p)
    api.CreateProcessW = bind("CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR,
                              ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD,
                              ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(STARTUPINFOEXW),
                              ctypes.POINTER(PROCESS_INFORMATION))
    api.ReadFile = bind("ReadFile", w.BOOL, w.HANDLE, ctypes.c_void_p, w.DWORD,
                        ctypes.POINTER(w.DWORD), ctypes.c_void_p)
    api.WriteFile = bind("WriteFile", w.BOOL, w.HANDLE, ctypes.c_void_p, w.DWORD,
                         ctypes.POINTER(w.DWORD), ctypes.c_void_p)
    api.GetExitCodeProcess = bind("GetExitCodeProcess", w.BOOL, w.HANDLE,
                                  ctypes.POINTER(w.DWORD))
    api.CancelSynchronousIo = bind("CancelSynchronousIo", w.BOOL, w.HANDLE)
    _console_api = api
    return api


class PseudoConsole:
    """One pseudo-console of `columns` by `rows`, made with `CreatePseudoConsole`, and
    the one process started on it.

    `start(command_line, env=, cwd=, job=)` starts the process on it, suspended, puts it
    in `job` and only then lets it run, and returns its pid. `read()` waits for the next
    bytes the console writes and returns them, or b"" once the console is closed and all
    it wrote is read; a console whose output is not read stops, so one thread reads
    while another waits on the process. `exit_code()` is the process's exit code, or None
    while it runs (or before it started), and `wait(timeout_ms)` says whether it ended in
    that time (true when none was started); `terminate()` ends it with exit code 1.
    `close_console()` closes the console (`ClosePseudoConsole`), which ends what is still
    attached to it; `cancel_io(thread_id)` stops a `read` or `write` another thread is
    blocked in; `close()` closes the console and lets go of every handle.

    `write(data)` writes bytes to the console's input, which the console reads as keys
    (`\r` Enter, `\x1b` Esc, `\x03` Ctrl+C), and returns how many it took. It waits
    while the input pipe is full, so a caller that must not wait writes from a thread of
    its own; a console that no longer reads its input raises `OSError`. Nothing else is
    ever written there: the input's write end is held open until `close`, so the console
    never sees its input end.
    """

    def __init__(self, columns: int, rows: int):
        api = _bind_console()
        ctypes = api.ctypes
        self._handles: list = []
        self._console = None
        self._process = None
        self.pid: int | None = None
        in_read, in_write = api.w.HANDLE(), api.w.HANDLE()
        out_read, out_write = api.w.HANDLE(), api.w.HANDLE()
        if not api.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), None, 0):
            raise _error("CreatePipe")
        self._handles.append(in_write.value)
        self._in_write = in_write.value
        try:
            if not api.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), None, 0):
                raise _error("CreatePipe")
            self._handles.append(out_read.value)
            self._out_read = out_read.value
            console = ctypes.c_void_p()
            result = api.CreatePseudoConsole(api.COORD(columns, rows), in_read, out_write,
                                             0, ctypes.byref(console))
            if result != 0:
                raise _error("CreatePseudoConsole", result & 0xFFFF)
            self._console = console.value
        except BaseException:
            self.close()
            raise
        finally:
            # The console holds its own copies of the ends it was given.
            api.CloseHandle(in_read)
            if out_write.value:
                api.CloseHandle(out_write)

    def start(self, command_line: str, *, env: dict[str, str] | None, cwd, job) -> int:
        """Start `command_line` on this console with the whole environment `env` (None:
        this process's) in folder `cwd` (None: this process's), put it in `job` (a `Job`)
        before it runs, and return its pid. A process that can't be put there is ended
        before it ran, and the failure raised."""
        api = _bind_console()
        ctypes = api.ctypes
        size = ctypes.c_size_t()
        api.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        if not api.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
            raise _error("InitializeProcThreadAttributeList")
        try:
            if not api.UpdateProcThreadAttribute(
                    attributes, 0, _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, self._console,
                    ctypes.sizeof(ctypes.c_void_p), None, None):
                raise _error("UpdateProcThreadAttribute")
            info = api.STARTUPINFOEXW()
            info.StartupInfo.cb = ctypes.sizeof(info)
            # The standard handles are given empty, so the child takes the console's own;
            # without the flag it would take this process's (a pipe, under a test runner
            # or over SSH) and write nothing to the console.
            info.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
            info.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
            block = None
            if env is not None:
                text = "".join(f"{key}={value}\0" for key, value in
                               sorted(env.items(), key=lambda item: item[0].upper())) + "\0"
                block = ctypes.create_unicode_buffer(text, len(text))
            line = ctypes.create_unicode_buffer(command_line)
            made = api.PROCESS_INFORMATION()
            if not api.CreateProcessW(
                    None, line, None, None, False,  # noqa: FBT003 -- Win32 API arguments are positional
                    _EXTENDED_STARTUPINFO_PRESENT | _CREATE_SUSPENDED
                    | _CREATE_UNICODE_ENVIRONMENT, block,
                    None if cwd is None else os.fspath(cwd), ctypes.byref(info),
                    ctypes.byref(made)):
                raise _error("CreateProcessW")
        finally:
            api.DeleteProcThreadAttributeList(attributes)
        self._process = made.hProcess
        self.pid = made.dwProcessId
        try:
            job.assign(made.dwProcessId)
            if api.ResumeThread(made.hThread) == 0xFFFFFFFF:
                raise _error(f"resuming process {made.dwProcessId}")
        except BaseException:
            api.TerminateProcess(made.hProcess, 1)
            api.WaitForSingleObject(made.hProcess, _INFINITE)
            raise
        finally:
            api.CloseHandle(made.hThread)
        return made.dwProcessId

    def read(self) -> bytes:
        api = _bind_console()
        ctypes = api.ctypes
        buffer = ctypes.create_string_buffer(65536)
        got = api.w.DWORD()
        if api.ReadFile(self._out_read, buffer, len(buffer), ctypes.byref(got), None):
            return buffer.raw[:got.value]
        code = ctypes.get_last_error()
        if code in (_ERROR_BROKEN_PIPE, _ERROR_OPERATION_ABORTED):
            return b""
        raise _error("ReadFile", code)

    def write(self, data: bytes) -> int:
        api = _bind_console()
        ctypes = api.ctypes
        buffer = ctypes.create_string_buffer(data, len(data))
        took = api.w.DWORD()
        if not api.WriteFile(self._in_write, buffer, len(data), ctypes.byref(took), None):
            raise _error("WriteFile", ctypes.get_last_error())
        return took.value

    def exit_code(self) -> int | None:
        api = _bind_console()
        if not self._process:
            return None
        if api.WaitForSingleObject(self._process, 0) != _WAIT_OBJECT_0:
            return None
        code = api.w.DWORD()
        if not api.GetExitCodeProcess(self._process, api.ctypes.byref(code)):
            raise _error("GetExitCodeProcess")
        return code.value

    def wait(self, timeout_ms: int) -> bool:
        return not self._process or wait_process(self._process, timeout_ms)

    def terminate(self) -> None:
        """End the process this console started, with exit code 1, if it still runs."""
        if self._process and self.exit_code() is None:
            _bind_console().TerminateProcess(self._process, 1)

    def close_console(self) -> None:
        console, self._console = self._console, None
        if console:
            _bind_console().ClosePseudoConsole(console)

    def cancel_io(self, thread_id: int) -> None:
        api = _bind_console()
        thread = api.OpenThread(_THREAD_TERMINATE, False, thread_id)  # noqa: FBT003 -- Win32 API arguments are positional
        if thread:
            try:
                api.CancelSynchronousIo(thread)
            finally:
                api.CloseHandle(thread)

    def close(self) -> None:
        self.close_console()
        api = _bind_console()
        handles, self._handles = self._handles, []
        if self._process:
            handles.append(self._process)
            self._process = None
        for handle in handles:
            api.CloseHandle(handle)
