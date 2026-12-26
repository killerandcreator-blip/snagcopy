"""Thin, dependency-free wrappers around the Windows APIs SnagCopy needs.

Only ctypes + the standard library are used here so that hotkeys, clipboard
access, DPI handling and the Windows startup entry work even if optional
third-party packages are missing.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import Optional, Tuple

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Correct 64-bit-safe prototypes for the window functions used below.
# (Without these, ctypes assumes 32-bit ints and can truncate HWNDs.)
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

# ---------------------------------------------------------------------------
# DPI awareness
# ---------------------------------------------------------------------------


def enable_dpi_awareness() -> bool:
    """Make the process per-monitor DPI aware.

    Without this, Tk reports logical pixels on scaled displays while screen
    capture works in physical pixels, which shifts every selection rectangle.
    Must be called before Tk is initialised.
    """
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4
        if fn(ctypes.c_void_p(-4)):
            return True
    except (AttributeError, OSError):
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        if shcore.SetProcessDpiAwareness(2) == 0:  # PROCESS_PER_MONITOR_DPI_AWARE
            return True
    except (AttributeError, OSError):
        pass
    try:
        return bool(user32.SetProcessDPIAware())
    except (AttributeError, OSError):
        return False


# ---------------------------------------------------------------------------
# Screen / monitor geometry
# ---------------------------------------------------------------------------


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def virtual_screen_rect() -> Tuple[int, int, int, int]:
    """Bounding box of all monitors as ``(left, top, width, height)``."""
    left = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    top = user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
    width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    height = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
    if width <= 0 or height <= 0:
        width = user32.GetSystemMetrics(0)
        height = user32.GetSystemMetrics(1)
        left = top = 0
    return int(left), int(top), int(width), int(height)


def primary_screen_size() -> Tuple[int, int]:
    """Width and height of the primary monitor in physical pixels."""
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def monitor_work_area_at(x: int, y: int) -> Optional[Tuple[int, int, int, int]]:
    """Work area (screen minus taskbar) of the monitor nearest to ``(x, y)``."""
    try:
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        hmon = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)  # NEAREST
        if not hmon:
            return None
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return None
        r = info.rcWork
        return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except OSError:
        return None


def cursor_pos() -> Tuple[int, int]:
    try:
        pt = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except OSError:
        pass
    return 0, 0


def get_foreground_window() -> int:
    try:
        return int(user32.GetForegroundWindow() or 0)
    except OSError:
        return 0


def _window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    try:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    except OSError:
        return 0
    return int(pid.value)


def force_foreground(window) -> None:
    """Best-effort attempt to give a Tk Toplevel keyboard focus.

    ``overrideredirect`` windows are not always activated by Tk alone, so we
    also ask the shell to bring the native window to the foreground.
    """
    try:
        hwnd = int(window.winfo_id())
        parent = int(user32.GetParent(hwnd) or 0) or hwnd
        user32.ShowWindow(parent, 5)  # SW_SHOW
        user32.SetForegroundWindow(parent)
        if parent != hwnd:
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    try:
        window.focus_force()
    except Exception:
        pass


def restore_foreground(previous_hwnd: int) -> bool:
    """Return focus to ``previous_hwnd`` unless the user moved on meanwhile."""
    if not previous_hwnd or not user32.IsWindow(previous_hwnd):
        return False
    try:
        current = int(user32.GetForegroundWindow() or 0)
        if current and current != previous_hwnd:
            if _window_pid(current) != os.getpid():
                # The user activated another program while OCR was running.
                return False
        return bool(user32.SetForegroundWindow(previous_hwnd))
    except OSError:
        return False


def make_no_activate(window) -> None:
    """Mark a Tk Toplevel as non-activating so notifications never steal focus."""
    try:
        hwnd = int(window.winfo_id())
        parent = int(user32.GetParent(hwnd) or 0) or hwnd
    except Exception:
        return
    gwl_exstyle = -20
    ws_ex_noactivate = 0x08000000
    ws_ex_toolwindow = 0x00000080
    for h in {hwnd, parent}:
        try:
            style = user32.GetWindowLongW(h, gwl_exstyle)
            user32.SetWindowLongW(h, gwl_exstyle, style | ws_ex_noactivate | ws_ex_toolwindow)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Clipboard
# ---------------------------------------------------------------------------

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

try:
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL
except AttributeError:  # pragma: no cover
    pass


def set_clipboard_text(text: str, retries: int = 15, delay: float = 0.04) -> Tuple[bool, str]:
    """Put ``text`` on the clipboard as Unicode text.

    Returns ``(True, "")`` on success or ``(False, reason)``. The clipboard is
    a shared, single-owner resource, so opening it is retried for a short
    while in case another program is holding it.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    payload = (normalized + "\x00").encode("utf-16-le")

    opened = False
    for _ in range(max(1, retries)):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(delay)
    if not opened:
        return False, "The clipboard is busy (another program is using it). Please try again."

    try:
        if not user32.EmptyClipboard():
            return False, "Windows did not allow the clipboard to be cleared."
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
        if not handle:
            return False, "Not enough memory to copy the text."
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            kernel32.GlobalFree(handle)
            return False, "Could not write to clipboard memory."
        try:
            ctypes.memmove(pointer, payload, len(payload))
        finally:
            kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            error = ctypes.get_last_error()
            kernel32.GlobalFree(handle)
            return False, f"Windows rejected the clipboard data (error {error})."
        # After SetClipboardData succeeds the system owns ``handle``.
        return True, ""
    finally:
        user32.CloseClipboard()


def get_clipboard_text(retries: int = 12, delay: float = 0.025) -> Optional[str]:
    """Read Unicode text from the clipboard (used by diagnostics/tests).

    Right after a copy Windows can hand the clipboard over to a clipboard
    manager for a few milliseconds, during which the text format is briefly
    unavailable; retry instead of treating that as an empty clipboard.
    """
    for attempt in range(max(1, retries)):
        if user32.OpenClipboard(None):
            try:
                if user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                    handle = user32.GetClipboardData(CF_UNICODETEXT)
                    if handle:
                        pointer = kernel32.GlobalLock(handle)
                        if pointer:
                            try:
                                return ctypes.wstring_at(pointer)
                            finally:
                                kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()
        elif attempt + 1 < max(1, retries):
            time.sleep(delay)
            continue
        if attempt + 1 < max(1, retries):
            time.sleep(delay)
    return None


# ---------------------------------------------------------------------------
# Single instance
# ---------------------------------------------------------------------------

_instance_mutex = None


def acquire_single_instance(name: str = "SnagCopy_SingleInstance") -> bool:
    """Return True if this is the only running copy in the session."""
    global _instance_mutex
    try:
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        handle = kernel32.CreateMutexW(None, False, "Local\\" + name)
        error = ctypes.get_last_error()
        if not handle:
            return True  # cannot create a mutex: never block startup because of it
        _instance_mutex = handle  # keep the handle alive for the process lifetime
        return error != 183  # ERROR_ALREADY_EXISTS
    except OSError:
        return True


# ---------------------------------------------------------------------------
# Message boxes
# ---------------------------------------------------------------------------

MB_OK = 0x0
MB_ICONERROR = 0x10
MB_ICONWARNING = 0x30
MB_ICONINFORMATION = 0x40
MB_TOPMOST = 0x40000


def message_box(text: str, title: str = "SnagCopy", flags: int = MB_OK | MB_ICONINFORMATION) -> int:
    try:
        user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
        user32.MessageBoxW.restype = ctypes.c_int
        return int(user32.MessageBoxW(None, text, title, flags | MB_TOPMOST))
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# Package identity (MSIX / Microsoft Store build)
# ---------------------------------------------------------------------------

_packaged: Optional[bool] = None


def _is_snagcopy_family_name(name: str) -> bool:
    """True for both sideloaded and Microsoft Store SnagCopy package families.

    Sideload build: Identity Name="SnagCopy" -> "SnagCopy_<publisher hash>".
    Store build: Partner Center identity names look like
    "<publisher id><publisher>.SnagCopy", giving
    "<publisher id><publisher>.SnagCopy_<publisher hash>".
    """
    family = (name or "").lower()
    return family.startswith("snagcopy_") or ".snagcopy_" in family


def is_packaged() -> bool:
    """True when running inside the SnagCopy MSIX package.

    Python from the Microsoft Store also has a package identity of its own, so
    checking for *any* identity is not enough: the family name must belong to
    SnagCopy. (The unpackaged exe, and Python launched from a venv, are both
    treated as unpackaged.)
    """
    global _packaged
    if _packaged is not None:
        return _packaged
    try:
        fn = kernel32.GetCurrentPackageFamilyName
        fn.argtypes = [ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
        fn.restype = wintypes.LONG
        length = wintypes.UINT(256)
        buffer = ctypes.create_unicode_buffer(256)
        result = fn(ctypes.byref(length), buffer)
        _packaged = result == 0 and _is_snagcopy_family_name(buffer.value)
    except Exception:
        _packaged = False
    return _packaged


def _reset_packaged_cache() -> None:
    """Testing helper: forget the cached package-identity probe."""
    global _packaged
    _packaged = None


# ---------------------------------------------------------------------------
# Start with Windows
#
# Unpackaged builds use the per-user HKCU Run key. MSIX builds use a
# declarative startupTask in AppxManifest.xml controlled through the WinRT
# StartupTask API (Task Manager shows it under Startup).
# ---------------------------------------------------------------------------

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "SnagCopy"
STARTUP_TASK_ID = "SnagCopyStartup"
# Application/@Id in Packaging/AppxManifest.xml. The sideload package family
# name is "SnagCopy_<publisher hash>"; Store builds use Partner Center's
# identity name, usually "<id><publisher>.SnagCopy_<publisher hash>".
# _is_snagcopy_family_name() accepts both forms.
PACKAGE_FAMILY_PREFIX = "SnagCopy_"


def startup_command() -> str:
    """Command line that launches SnagCopy without a console window."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else exe
    script = Path(__file__).resolve().parent.parent / "run_snagcopy.pyw"
    return f'"{interpreter}" "{script}"'


def _registry_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE)
            return bool(value)
    except OSError:
        return False


def _set_registry_startup(enabled: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def _startup_state_names():
    from winrt.windows.applicationmodel import StartupTaskState

    return StartupTaskState


async def _get_packaged_startup_task():
    from winrt.windows.applicationmodel import StartupTask

    return await StartupTask.get_async(STARTUP_TASK_ID)


async def _enable_packaged_startup_task(task):
    return await task.request_enable_async()


def _get_startup_task():
    import asyncio

    return asyncio.run(_get_packaged_startup_task())


def _packaged_startup_enabled() -> bool:
    try:
        task = _get_startup_task()
        if task is None:
            return False
        state = _startup_state_names()
        return task.state in (state.ENABLED, state.ENABLED_BY_POLICY)
    except Exception:
        return False


def is_startup_enabled() -> bool:
    """Whether "Start with Windows" is currently active for this build."""
    if is_packaged():
        return _packaged_startup_enabled()
    return _registry_startup_enabled()


def configure_startup(enabled: bool) -> Tuple[bool, str]:
    """Enable or disable startup, returning ``(ok, error_message)``."""
    if not is_packaged():
        if _set_registry_startup(bool(enabled)):
            return True, ""
        return False, (
            "SnagCopy could not update the Windows startup entry. "
            "Your security software may be blocking registry changes under "
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run."
        )

    try:
        import asyncio

        state = _startup_state_names()
        task = _get_startup_task()
        if task is None:
            return False, (
                "The packaged startup task is not registered yet. Open SnagCopy "
                "once from the Start menu, then try again."
            )
        active_states = (state.ENABLED, state.ENABLED_BY_POLICY)
        if enabled:
            if task.state in active_states:
                return True, ""
            if task.state in (state.DISABLED_BY_USER, state.DISABLED_BY_POLICY):
                return False, (
                    "Windows has turned off SnagCopy's startup task in Task Manager "
                    "(Startup apps). Turn it on there, then try again."
                )
            new_state = asyncio.run(_enable_packaged_startup_task(task))
            if new_state in active_states:
                return True, ""
            return False, (
                "Windows did not enable the SnagCopy startup task. "
                "Check Task Manager > Startup apps."
            )
        task.disable()
        if task.state in active_states:
            return False, "Windows did not disable the SnagCopy startup task."
        return True, ""
    except Exception as exc:
        return False, f"Windows could not update the startup task: {exc}"


def set_startup(enabled: bool) -> bool:
    """Enable or disable startup (without the detailed error message)."""
    ok, _error = configure_startup(enabled)
    return ok


def startup_kind() -> str:
    """Description used by diagnostics and tests."""
    return "MSIX startupTask" if is_packaged() else "HKCU Run registry entry"
