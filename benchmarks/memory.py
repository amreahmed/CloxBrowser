"""Process-tree memory accounting for the Firefox replay."""

import sys
from collections import defaultdict
from pathlib import Path


if sys.platform == "linux":
    METRIC = "PSS"

    def _processes():
        for entry in Path("/proc").iterdir():
            if not entry.name.isdecimal():
                continue
            try:
                stat = (entry / "stat").read_bytes()
            except (FileNotFoundError, ProcessLookupError):
                continue  # The process exited during enumeration.
            # A process name can contain spaces and parentheses.
            name, _, fields = stat.rpartition(b") ")
            state, parent, _ = fields.split(maxsplit=2)
            if state != b"Z":
                yield int(entry.name), int(parent), name.partition(b"(")[2].decode(errors="replace")

    def _memory(pid):
        with open(f"/proc/{pid}/smaps_rollup", encoding="ascii") as rollup:
            for line in rollup:
                if line.startswith("Pss:"):
                    return int(line.split()[1]) * 1024, 0
        raise OSError(f"Missing PSS for process {pid}")


elif sys.platform == "win32":
    import ctypes as ct
    from ctypes import wintypes as win

    METRIC = "Private working set"
    TH32CS_SNAPPROCESS = 0x02
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    ERROR_NO_MORE_FILES = 18

    class ProcessEntry(ct.Structure):
        _fields_ = [
            ("dwSize", win.DWORD), ("cntUsage", win.DWORD), ("pid", win.DWORD),
            ("th32DefaultHeapID", ct.c_size_t), ("th32ModuleID", win.DWORD),
            ("cntThreads", win.DWORD), ("parent", win.DWORD), ("pcPriClassBase", win.LONG),
            ("dwFlags", win.DWORD), ("name", win.WCHAR * win.MAX_PATH),
        ]

    class MemoryCountersEx2(ct.Structure):
        # PROCESS_MEMORY_COUNTERS_EX2, available on Windows 11 22H2 and later.
        _fields_ = [
            ("cb", win.DWORD), ("PageFaultCount", win.DWORD),
            ("PeakWorkingSetSize", ct.c_size_t), ("WorkingSetSize", ct.c_size_t),
            ("QuotaPeakPagedPoolUsage", ct.c_size_t), ("QuotaPagedPoolUsage", ct.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ct.c_size_t), ("QuotaNonPagedPoolUsage", ct.c_size_t),
            ("PagefileUsage", ct.c_size_t), ("PeakPagefileUsage", ct.c_size_t),
            ("PrivateUsage", ct.c_size_t), ("PrivateWorkingSetSize", ct.c_size_t),
            ("SharedCommitUsage", ct.c_uint64),
        ]

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = (win.DWORD, win.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = win.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (
        win.HANDLE, ct.POINTER(ProcessEntry),
    )
    kernel.CloseHandle.argtypes = (win.HANDLE,)
    kernel.OpenProcess.argtypes = (win.DWORD, win.BOOL, win.DWORD)
    kernel.OpenProcess.restype = win.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = (win.HANDLE, ct.POINTER(MemoryCountersEx2), win.DWORD)

    def _processes():
        handle = kernel.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if handle == win.HANDLE(-1).value:
            raise ct.WinError(ct.get_last_error())
        try:
            entry = ProcessEntry()
            entry.dwSize = ct.sizeof(entry)
            valid = kernel.Process32FirstW(handle, ct.byref(entry))
            while valid:
                yield entry.pid, entry.parent, entry.name
                valid = kernel.Process32NextW(handle, ct.byref(entry))
            if ct.get_last_error() != ERROR_NO_MORE_FILES:
                raise ct.WinError(ct.get_last_error())
        finally:
            kernel.CloseHandle(handle)

    def _memory(pid):
        handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            counters = MemoryCountersEx2()
            size = ct.sizeof(counters)
            if not kernel.K32GetProcessMemoryInfo(handle, ct.byref(counters), size):
                raise ct.WinError(ct.get_last_error())
            if counters.cb < size:
                raise OSError("Private working set requires Windows 11 22H2 or later")
            return counters.PrivateWorkingSetSize, counters.PrivateUsage
        finally:
            kernel.CloseHandle(handle)


def _tree(root):
    names = {}
    children = defaultdict(list)
    for pid, parent, name in _processes():
        names[pid] = name
        children[parent].append(pid)
    if root not in names:
        raise ProcessLookupError(f"Firefox process {root} is gone")
    pending = [root]
    tree = {}
    while pending:
        pid = pending.pop()
        if pid not in tree:
            tree[pid] = names[pid]
            pending.extend(children[pid])
    return tree


def sample(pid):
    """Return a complete sample or fail if a stable tree cannot be read."""
    if sys.platform not in ("linux", "win32"):
        raise NotImplementedError("Firefox replay supports Linux and Windows")
    for _ in range(3):
        tree = _tree(pid)
        resident = private = 0
        for child in tree:
            try:
                working_set, committed = _memory(child)
            except OSError as error:
                if child not in _tree(pid):
                    break  # An exit invalidates the sample. Start over.
                raise OSError(f"Cannot measure {tree[child]} (PID {child}): {error}") from error
            resident += working_set
            private += committed
        else:
            if _tree(pid) != tree:
                continue
            result = {
                "processes": len(tree),
                "helpers": sorted(p for p, name in tree.items()
                                  if p != pid and name.lower() in ("clox-core", "clox-core.exe")),
                "residentMiB": round(resident / 2**20, 3),
                "metric": METRIC,
            }
            if sys.platform == "win32":
                result["privateBytes"] = private
            return result
    raise RuntimeError("Firefox process tree changed during three consecutive memory samples")
