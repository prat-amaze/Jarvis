"""The focused window, read with ctypes so there is no extra dependency."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from pydantic import BaseModel

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class ActiveWindow(BaseModel):
    title: str
    pid: int
    hwnd: int
    exe: str | None = None
    # Always None in v1. This field is the seam for the selection-capture
    # slice, so adding it later touches no call site.
    selection: str | None = None


def get_active_window() -> ActiveWindow:
    hwnd = _user32.GetForegroundWindow()
    length = _user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buf, length + 1)

    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

    return ActiveWindow(
        title=buf.value,
        pid=pid.value,
        hwnd=hwnd,
        exe=_process_image_name(pid.value),
    )


def _process_image_name(pid: int) -> str | None:
    """None when the process cannot be opened.

    That is exactly how an elevated target presents itself: UIPI denies us
    the handle, and the same denial is what stops our keyboard hook from
    seeing input and our injection from reaching the window.
    """
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        _kernel32.CloseHandle(handle)
