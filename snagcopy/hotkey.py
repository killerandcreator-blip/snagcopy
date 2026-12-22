"""Global hotkeys and shortcut parsing/capture for SnagCopy.

The hotkey uses Win32 ``RegisterHotKey`` instead of a keyboard hook: Windows
delivers a normal ``WM_HOTKEY`` message even when SnagCopy is in the
background, it needs no administrator rights, and it adds zero idle CPU load.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable, Optional, Tuple

from .winapi import kernel32, user32

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_MOD_ALIASES = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
    "super": MOD_WIN,
}
# Display/canonical order: Win first (matches Windows conventions), then Ctrl, Alt, Shift.
_MOD_ORDER = ((MOD_WIN, "win", "Win"), (MOD_CONTROL, "ctrl", "Ctrl"), (MOD_ALT, "alt", "Alt"), (MOD_SHIFT, "shift", "Shift"))
_REQUIRED_MODS = MOD_CONTROL | MOD_ALT | MOD_WIN

# Names accepted when parsing a shortcut string.
_KEY_ALIASES = {
    "space": 0x20,
    "spacebar": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "bksp": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "ins": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "prtscn": 0x2C,
    "pause": 0x13,
    "capslock": 0x14,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "`": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    "num0": 0x60,
    "num1": 0x61,
    "num2": 0x62,
    "num3": 0x63,
    "num4": 0x64,
    "num5": 0x65,
    "num6": 0x66,
    "num7": 0x67,
    "num8": 0x68,
    "num9": 0x69,
    "multiply": 0x6A,
    "add": 0x6B,
    "subtract": 0x6D,
    "decimal": 0x6E,
    "divide": 0x6F,
}

# Preferred (canonical) lowercase name written to settings.json for each VK.
_CANONICAL_KEY = {
    0x20: "space",
    0x09: "tab",
    0x0D: "enter",
    0x1B: "esc",
    0x08: "backspace",
    0x2E: "delete",
    0x2D: "insert",
    0x24: "home",
    0x23: "end",
    0x21: "pageup",
    0x22: "pagedown",
    0x25: "left",
    0x26: "up",
    0x27: "right",
    0x28: "down",
    0x2C: "printscreen",
    0x13: "pause",
    0x14: "capslock",
    0x90: "numlock",
    0x91: "scrolllock",
    0xC0: "`",
    0xBD: "-",
    0xBB: "=",
    0xDB: "[",
    0xDD: "]",
    0xDC: "\\",
    0xBA: ";",
    0xDE: "'",
    0xBC: ",",
    0xBE: ".",
    0xBF: "/",
    0x60: "num0",
    0x61: "num1",
    0x62: "num2",
    0x63: "num3",
    0x64: "num4",
    0x65: "num5",
    0x66: "num6",
    0x67: "num7",
    0x68: "num8",
    0x69: "num9",
    0x6A: "multiply",
    0x6B: "add",
    0x6D: "subtract",
    0x6E: "decimal",
    0x6F: "divide",
}

_NICE_KEY = {
    0x20: "Space",
    0x09: "Tab",
    0x0D: "Enter",
    0x1B: "Esc",
    0x08: "Backspace",
    0x2E: "Delete",
    0x2D: "Insert",
    0x24: "Home",
    0x23: "End",
    0x21: "PageUp",
    0x22: "PageDown",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x2C: "PrintScreen",
    0x13: "Pause",
    0x14: "CapsLock",
    0x90: "NumLock",
    0x91: "ScrollLock",
    0x6A: "Num *",
    0x6B: "Num +",
    0x6D: "Num -",
    0x6E: "Num .",
    0x6F: "Num /",
}
for _i in range(10):
    _NICE_KEY[0x60 + _i] = f"Num {_i}"


# ---------------------------------------------------------------------------
# Shortcut string helpers
# ---------------------------------------------------------------------------


def _key_to_vk(name: str) -> Optional[int]:
    """Translate a key name such as ``x``, ``f5`` or ``space`` to a VK code."""
    if len(name) == 1:
        if name.isascii() and name.isalnum():
            return ord(name.upper())
        if name.isprintable():
            try:
                user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
                user32.VkKeyScanW.restype = ctypes.c_short
                scan = user32.VkKeyScanW(name)
                if scan != -1:
                    return scan & 0xFF
            except OSError:
                pass
        return None
    if name in _KEY_ALIASES:
        return _KEY_ALIASES[name]
    if name.startswith("f") and name[1:].isdigit():
        number = int(name[1:])
        if 1 <= number <= 24:
            return 0x70 + number - 1
    return None


def parse_hotkey(combo: str) -> Tuple[int, int]:
    """Parse ``"win+shift+x"`` into ``(modifier_mask, virtual_key)``.

    Raises ``ValueError`` with a user-presentable message for invalid input.
    """
    if not isinstance(combo, str) or not combo.strip():
        raise ValueError("The shortcut is empty.")
    parts = [part.strip().lower() for part in combo.replace(" ", "").split("+")]
    parts = [part for part in parts if part]
    if len(parts) < 2:
        raise ValueError("Use at least one modifier plus a key, for example Win+Shift+X.")
    key_name = parts[-1]
    mods = 0
    for part in parts[:-1]:
        if part not in _MOD_ALIASES:
            raise ValueError(f"Unknown modifier '{part}'. Use Ctrl, Alt, Shift or Win.")
        mods |= _MOD_ALIASES[part]
    if not mods & _REQUIRED_MODS:
        raise ValueError("The shortcut must include Ctrl, Alt or Win.")
    vk = _key_to_vk(key_name)
    if vk is None:
        raise ValueError(f"Unsupported key '{key_name}'.")
    return mods, vk


def _canonical_key_name(vk: int) -> Optional[str]:
    if 0x41 <= vk <= 0x5A:
        return chr(vk).lower()
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    return _CANONICAL_KEY.get(vk)


def normalize_hotkey(combo: str) -> str:
    """Return the canonical storage form, e.g. ``"win+shift+x"``."""
    mods, vk = parse_hotkey(combo)
    key_name = _canonical_key_name(vk)
    if key_name is None:
        raise ValueError(f"Unsupported key (virtual-key code 0x{vk:02X}).")
    parts = [name for bit, name, _ in _MOD_ORDER if mods & bit]
    parts.append(key_name)
    return "+".join(parts)


def format_hotkey(combo: str) -> str:
    """Return the display form, e.g. ``"Win + Shift + X"``."""
    try:
        mods, vk = parse_hotkey(combo)
    except ValueError:
        return combo
    parts = [label for bit, _, label in _MOD_ORDER if mods & bit]
    parts.append(_display_key(vk))
    return " + ".join(parts)


def _display_key(vk: int) -> str:
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if vk in _NICE_KEY:
        return _NICE_KEY[vk]
    if 0x20 < vk < 0x7F:
        return chr(vk).upper()
    return f"0x{vk:02X}"


# ---------------------------------------------------------------------------
# Global hotkey listener (RegisterHotKey + dedicated message loop)
# ---------------------------------------------------------------------------

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL


class GlobalHotkey:
    """Registers one system-wide hotkey and invokes ``callback`` on press.

    ``callback`` runs on the listener thread, so it must be thread-safe (the
    application simply posts to its main-thread queue).
    """

    HOTKEY_ID = 0x5154  # arbitrary application id ("QT")

    def __init__(
        self,
        combo: str,
        callback: Callable[[], None],
        on_failure: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.combo = combo
        self.callback = callback
        self.on_failure = on_failure
        self.ok = False
        self.error = ""
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._ready = threading.Event()

    def start(self, timeout: float = 2.5) -> bool:
        self._thread = threading.Thread(target=self._run, name="SnagCopyHotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.ok

    def stop(self, timeout: float = 1.5) -> None:
        thread_id = self._thread_id
        if thread_id:
            try:
                user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout)
        self.ok = False

    # -- listener thread -------------------------------------------------
    def _run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        try:
            mods, vk = parse_hotkey(self.combo)
        except ValueError as exc:
            self.error = str(exc)
            self._ready.set()
            self._notify_failure()
            return

        if not user32.RegisterHotKey(None, self.HOTKEY_ID, mods | MOD_NOREPEAT, vk):
            code = ctypes.get_last_error()
            if code == ERROR_HOTKEY_ALREADY_REGISTERED:
                self.error = (
                    f"{format_hotkey(self.combo)} is already registered by another program."
                )
            else:
                self.error = (
                    f"Windows rejected {format_hotkey(self.combo)} (error {code}). "
                    "It may be reserved by the system."
                )
            self._ready.set()
            self._notify_failure()
            return

        self.ok = True
        self._ready.set()
        log.info("Global hotkey registered: %s", self.combo)

        message = wintypes.MSG()
        try:
            while True:
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result == 0 or result == -1:
                    break
                if message.message == WM_HOTKEY and int(message.wParam) == self.HOTKEY_ID:
                    try:
                        self.callback()
                    except Exception:
                        log.exception("Hotkey callback failed")
                else:
                    user32.TranslateMessage(ctypes.byref(message))
                    user32.DispatchMessageW(ctypes.byref(message))
        finally:
            user32.UnregisterHotKey(None, self.HOTKEY_ID)
            self.ok = False

    def _notify_failure(self) -> None:
        log.warning("Hotkey registration failed: %s", self.error)
        if self.on_failure is not None:
            try:
                self.on_failure(self.error)
            except Exception:
                log.exception("Hotkey failure callback raised")


# ---------------------------------------------------------------------------
# Shortcut recorder (low-level keyboard hook used only while recording)
# ---------------------------------------------------------------------------

WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104

_MODIFIER_VKS = {
    0x10, 0x11, 0x12,  # generic Shift / Control / Alt
    0x5B, 0x5C,  # left / right Windows key
    0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,  # left/right Shift, Control, Alt
}


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HANDLE


def _key_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


class HotkeyRecorder(threading.Thread):
    """Capture the next key combination the user presses.

    ``on_result(combo, error)`` is called exactly once from a background
    thread: ``combo`` is a normalized shortcut such as ``"win+shift+x"``,
    or ``None`` if recording was cancelled (Esc), failed, or the combination
    was unusable (then ``error`` explains why).
    """

    def __init__(self, on_result: Callable[[Optional[str], str], None]) -> None:
        super().__init__(daemon=True, name="SnagCopyHotkeyRecorder")
        self.on_result = on_result
        self.error = ""
        self._thread_id: Optional[int] = None
        self._hook = None
        self._hook_proc = None
        self._done = threading.Event()
        self._started = threading.Event()
        self._finished = False

    def start(self) -> None:  # type: ignore[override]
        super().start()
        self._started.wait(2.0)

    def stop(self) -> None:
        self._finish(None, "", notify=False)
        if self.is_alive():
            self.join(1.0)

    def run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._hook_proc = _HOOKPROC(self._hook_callback)
        self._hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._hook_proc, kernel32.GetModuleHandleW(None), 0
        )
        if not self._hook:
            self.error = (
                "Windows did not allow the keyboard recorder to start "
                f"(error {ctypes.get_last_error()}). You can type the shortcut instead."
            )
            self._started.set()
            self._finish(None, self.error)
            return
        self._started.set()
        message = wintypes.MSG()
        while True:
            result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if result == 0 or result == -1:
                break
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        try:
            user32.UnhookWindowsHookEx(self._hook)
        except OSError:
            pass
        self._hook = None

    def _hook_callback(self, ncode: int, wparam: int, lparam: int) -> int:
        swallow = False
        try:
            if (
                ncode == HC_ACTION
                and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                and not self._done.is_set()
            ):
                kb = ctypes.cast(lparam, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                vk = int(kb.vkCode)
                if vk not in _MODIFIER_VKS:
                    mods = 0
                    if _key_down(0x11):
                        mods |= MOD_CONTROL
                    if _key_down(0x12):
                        mods |= MOD_ALT
                    if _key_down(0x10):
                        mods |= MOD_SHIFT
                    if _key_down(0x5B) or _key_down(0x5C):
                        mods |= MOD_WIN
                    if vk == 0x1B and not mods:
                        swallow = self._finish(None, "", notify=True)
                    elif not mods & _REQUIRED_MODS:
                        swallow = self._finish(
                            None, "Include Ctrl, Alt or Win in the shortcut.", notify=True
                        )
                    else:
                        try:
                            combo = normalize_hotkey_from_vk(mods, vk)
                        except ValueError as exc:
                            swallow = self._finish(None, str(exc), notify=True)
                        else:
                            swallow = self._finish(combo, "", notify=True)
        except Exception as exc:  # never let an exception escape into the hook
            log.exception("Hotkey recorder error")
            swallow = self._finish(None, f"Recording failed: {exc}", notify=True)
        if swallow:
            # Swallow the key that completed recording so it does not reach
            # the dialog or the previously active application.
            return 1
        return user32.CallNextHookEx(None, ncode, wparam, lparam)

    def _finish(self, combo: Optional[str], error: str, notify: bool = True) -> bool:
        """Stop recording; returns True only for the call that ended it."""
        if self._finished:
            return False
        self._finished = True
        self._done.set()
        thread_id = self._thread_id
        if thread_id:
            try:
                user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
            except OSError:
                pass
        if notify:
            try:
                self.on_result(combo, error)
            except Exception:
                log.exception("Hotkey recorder callback raised")
        return True


def normalize_hotkey_from_vk(mods: int, vk: int) -> str:
    """Build the canonical shortcut string from a recorded modifier mask + VK."""
    key_name = _canonical_key_name(vk)
    if key_name is None:
        raise ValueError("That key cannot be used in a shortcut. Try letters, numbers or F-keys.")
    parts = [name for bit, name, _ in _MOD_ORDER if mods & bit]
    parts.append(key_name)
    return "+".join(parts)
