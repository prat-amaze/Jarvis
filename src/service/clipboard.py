"""Clipboard read/write and the paste sequence.

Clipboard plus Ctrl+V rather than per-character unicode injection, because
fidelity is the product here. Injected keystrokes outrun slow apps, and
terminals and apps with custom key handling drop or reorder them. A paste
that loses characters is a worse failure than a clipboard that briefly
changes.

ctypes rather than pyperclip: pyperclip wraps these same calls but cannot
report the clipboard sequence number, which is what makes a safe restore
possible.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

import keyboard

from .errors import ClipboardBusy, PasteFailed

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.OpenClipboard.restype = wintypes.BOOL
_user32.GetClipboardData.argtypes = [wintypes.UINT]
_user32.GetClipboardData.restype = wintypes.HANDLE
_user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_user32.SetClipboardData.restype = wintypes.HANDLE
_kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
_kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]


def sequence_number() -> int:
    return int(_user32.GetClipboardSequenceNumber())


def _open_clipboard(attempts: int = 10, delay: float = 0.02) -> None:
    for _ in range(attempts):
        if _user32.OpenClipboard(None):
            return
        time.sleep(delay)
    raise ClipboardBusy("another process is holding the clipboard")


def read_text() -> str | None:
    if not _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    try:
        _open_clipboard()
    except ClipboardBusy:
        return None
    try:
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer)
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        _user32.CloseClipboard()


def has_non_text_content() -> bool:
    """True when the clipboard holds something we could not put back.

    An image or a file list cannot be reconstructed from text, so the caller
    skips the restore rather than silently destroying it.
    """
    if _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return False
    if not _user32.CountClipboardFormats():
        return False
    return True


def write_text(text: str) -> bool:
    _open_clipboard()
    try:
        if not _user32.EmptyClipboard():
            return False
        buf = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(buf)
        handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            return False
        try:
            ctypes.memmove(pointer, buf, size)
        finally:
            _kernel32.GlobalUnlock(handle)
        # Ownership of the handle transfers to the clipboard on success.
        if not _user32.SetClipboardData(CF_UNICODETEXT, handle):
            return False
        return True
    finally:
        _user32.CloseClipboard()


def paste_text(
    text: str,
    settle_ms: int = 100,
    restore_delay_ms: int = 300,
    keystroke: str = "ctrl+v",
) -> str:
    """Put text at the cursor. Returns the outcome status.

    An empty string is refused outright: pasting it still fires the paste
    keystroke and can wipe a live selection.
    """
    if not text.strip():
        raise PasteFailed("refusing to paste empty text")

    previous = read_text()
    preserve = has_non_text_content()
    seq_before = sequence_number()

    if not write_text(text):
        _inject(text)
        return "paste_failed"

    seq_ours = sequence_number()
    if seq_ours == seq_before:
        # The write did not land, so Ctrl+V would paste the old contents.
        _inject(text)
        return "paste_failed"

    if read_text() != text:
        _inject(text)
        return "paste_failed"

    time.sleep(settle_ms / 1000)
    try:
        keyboard.send(keystroke)
    except Exception:
        _inject(text)
        return "paste_failed"

    time.sleep(restore_delay_ms / 1000)

    if preserve:
        # Nothing to restore, and clobbering a non-text clipboard is worse
        # than leaving our text in place.
        return "clipboard_not_restored"

    if previous is None:
        return "ok"

    # Only restore if nobody else wrote in the meantime. Some apps read the
    # clipboard lazily after the keystroke, and restoring too early makes
    # them paste the old contents.
    if sequence_number() != seq_ours:
        return "clipboard_not_restored"

    write_text(previous)
    return "ok"


def _inject(text: str) -> None:
    """Fallback when the clipboard is unusable.

    Character injection loses fidelity in some apps, but working imperfectly
    beats not working.
    """
    try:
        keyboard.write(text, delay=0.001)
    except Exception as exc:
        raise PasteFailed(f"could not deliver text: {exc}") from exc
