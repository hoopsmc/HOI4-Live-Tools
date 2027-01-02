"""The Windows functions of hidden play, with their exact types."""

import ctypes as C
from ctypes import wintypes as W

P = C.c_void_p
SIZE = C.c_size_t

# On another system the module still loads, so that the rest of the package can be tested there.
HERE = hasattr(C, "WinDLL")
kernel32 = C.WinDLL("kernel32", use_last_error=True) if HERE else None
user32 = C.WinDLL("user32", use_last_error=True) if HERE else None


def _function(library, name, result, *arguments):
    if library is None:
        return None
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments
    return function


class STARTUPINFO(C.Structure):
    _fields_ = [("cb", W.DWORD), ("reserved", W.LPWSTR), ("desktop", W.LPWSTR), ("title", W.LPWSTR),
                ("x", W.DWORD), ("y", W.DWORD), ("width", W.DWORD), ("height", W.DWORD), ("columns", W.DWORD),
                ("rows", W.DWORD), ("fill", W.DWORD), ("flags", W.DWORD), ("show", W.WORD), ("extra", W.WORD),
                ("extra_data", P), ("stdin", P), ("stdout", P), ("stderr", P)]


class PROCESS_INFORMATION(C.Structure):
    _fields_ = [("process", P), ("thread", P), ("pid", W.DWORD), ("tid", W.DWORD)]


class BASIC_LIMITS(C.Structure):
    _fields_ = [("process_time", C.c_longlong), ("job_time", C.c_longlong), ("flags", W.DWORD), ("minimum", SIZE),
                ("maximum", SIZE), ("processes", W.DWORD), ("affinity", SIZE), ("priority", W.DWORD),
                ("scheduling", W.DWORD)]


class EXTENDED_LIMITS(C.Structure):
    _fields_ = [("basic", BASIC_LIMITS), ("io", C.c_ulonglong * 6), ("process_memory", SIZE), ("job_memory", SIZE),
                ("peak_process", SIZE), ("peak_job", SIZE)]


class PROCESSMEMORY(C.Structure):
    _fields_ = [("length", W.DWORD), ("faults", W.DWORD), ("peak", SIZE), ("working", SIZE), ("pools", SIZE * 4),
                ("committed", SIZE), ("peak_committed", SIZE)]


class MEMORYSTATUS(C.Structure):
    _fields_ = [("length", W.DWORD), ("load", W.DWORD)] + [
        (name, C.c_ulonglong) for name in ("total", "free", "total_page", "free_page", "total_virtual", "free_virtual",
                                           "extended")]


CREATE_SUSPENDED = 0x4
CREATE_UNICODE_ENVIRONMENT = 0x400
BELOW_NORMAL_PRIORITY = 0x4000
KILL_ON_JOB_CLOSE = 0x2000
DESKTOP_ALL = 0x10000000
STILL_RUNNING = 0x102

CreateDesktop = _function(user32, "CreateDesktopW", P, W.LPCWSTR, P, P, W.DWORD, W.DWORD, P)
CloseDesktop = _function(user32, "CloseDesktop", W.BOOL, P)
GetProcessWindowStation = _function(user32, "GetProcessWindowStation", P)
GetUserObjectInformation = _function(user32, "GetUserObjectInformationW", W.BOOL, P, C.c_int, P, W.DWORD, P)
CreateProcess = _function(kernel32, "CreateProcessW", W.BOOL, W.LPCWSTR, W.LPWSTR, P, P, W.BOOL, W.DWORD, P,
                          W.LPCWSTR, C.POINTER(STARTUPINFO), C.POINTER(PROCESS_INFORMATION))
ResumeThread = _function(kernel32, "ResumeThread", W.DWORD, P)
TerminateProcess = _function(kernel32, "TerminateProcess", W.BOOL, P, W.UINT)
WaitForSingleObject = _function(kernel32, "WaitForSingleObject", W.DWORD, P, W.DWORD)
GetExitCodeProcess = _function(kernel32, "GetExitCodeProcess", W.BOOL, P, C.POINTER(W.DWORD))
CloseHandle = _function(kernel32, "CloseHandle", W.BOOL, P)
CreateJobObject = _function(kernel32, "CreateJobObjectW", P, P, W.LPCWSTR)
SetInformationJobObject = _function(kernel32, "SetInformationJobObject", W.BOOL, P, C.c_int, P, W.DWORD)
AssignProcessToJobObject = _function(kernel32, "AssignProcessToJobObject", W.BOOL, P, P)
TerminateJobObject = _function(kernel32, "TerminateJobObject", W.BOOL, P, W.UINT)
ReadProcessMemory = _function(kernel32, "ReadProcessMemory", W.BOOL, P, P, P, SIZE, C.POINTER(SIZE))
GlobalMemoryStatusEx = _function(kernel32, "GlobalMemoryStatusEx", W.BOOL, C.POINTER(MEMORYSTATUS))
GetProcessMemoryInfo = _function(kernel32, "K32GetProcessMemoryInfo", W.BOOL, P, C.POINTER(PROCESSMEMORY), W.DWORD)
GetVolumePathName = _function(kernel32, "GetVolumePathNameW", W.BOOL, W.LPCWSTR, W.LPWSTR, W.DWORD)
GetVolumeInformation = _function(kernel32, "GetVolumeInformationW", W.BOOL, W.LPCWSTR, P, W.DWORD, P, P, P,
                                 W.LPWSTR, W.DWORD)
GetDriveType = _function(kernel32, "GetDriveTypeW", W.UINT, W.LPCWSTR)
GetLongPathName = _function(kernel32, "GetLongPathNameW", W.DWORD, W.LPCWSTR, W.LPWSTR, W.DWORD)


def last_error():
    return C.get_last_error()


def free_gigabytes():
    status = MEMORYSTATUS(length=C.sizeof(MEMORYSTATUS))
    GlobalMemoryStatusEx(C.byref(status))
    return min(status.free, status.free_page) / 2 ** 30


def window_station():
    """The name of the station this process runs in. A new desktop is made inside it."""
    name = C.create_unicode_buffer(256)
    if not GetUserObjectInformation(GetProcessWindowStation(), 2, name, C.sizeof(name), None):
        return "WinSta0"
    return name.value


def file_system(path):
    """(name of the file system, True when the drive belongs to this computer)."""
    root, name = C.create_unicode_buffer(1024), C.create_unicode_buffer(64)
    if not GetVolumePathName(str(path), root, 1024):
        return "", False
    GetVolumeInformation(root.value, None, 0, None, None, None, name, 64)
    return name.value, GetDriveType(root.value) in (2, 3)


def long_path(path):
    """A path without short names such as USERNA~1, which the game does not always follow."""
    room = C.create_unicode_buffer(32768)
    return room.value if GetLongPathName(str(path), room, 32768) else str(path)
