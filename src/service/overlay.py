"""Listening overlay: the animated ring shown while the push-to-talk key is held.

The GIF has an opaque near-black background, so it cannot be blitted onto the
desktop as-is. Screen blending against an unknown backdrop is approximated by
turning brightness into alpha and premultiplying the colour, which is the form
UpdateLayeredWindow expects.
"""

import ctypes
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PIL import Image

# Brightness at or below this counts as empty background and gets alpha 0.
BACKGROUND_CUTOFF = 20

# Shapes the alpha ramp so dim plasma edges fade out instead of ending abruptly.
ALPHA_GAMMA = 0.8

WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_POPUP = 0x80000000

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01

SW_SHOWNOACTIVATE = 4
SW_HIDE = 0

MONITOR_DEFAULTTOPRIMARY = 1
MONITOR_DEFAULTTONEAREST = 2

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", wintypes.BYTE),
        ("BlendFlags", wintypes.BYTE),
        ("SourceConstantAlpha", wintypes.BYTE),
        ("AlphaFormat", wintypes.BYTE),
    ]


class WNDCLASS(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


# 64-bit handles do not fit in a plain int, so every handle-returning call needs
# an explicit restype or the value gets truncated.
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = [ctypes.POINTER(POINT), wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASS)]
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND,
    wintypes.HDC,
    ctypes.POINTER(POINT),
    ctypes.POINTER(SIZE),
    wintypes.HDC,
    ctypes.POINTER(POINT),
    wintypes.DWORD,
    ctypes.POINTER(BLENDFUNCTION),
    wintypes.DWORD,
]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]


def load_gif_frames(path: Path) -> tuple[list[np.ndarray], int]:
    """Decode an animated GIF into premultiplied BGRA frames.

    Returns the frames as uint8 arrays shaped (height, width, 4) in BGRA order,
    plus the per-frame duration in milliseconds.
    """
    with Image.open(path) as image:
        duration = image.info.get("duration", 40)
        frames: list[np.ndarray] = []

        for index in range(image.n_frames):
            image.seek(index)
            rgb = np.asarray(image.convert("RGB"), dtype=np.float32)

            alpha = (rgb.max(axis=2) - BACKGROUND_CUTOFF) / (255 - BACKGROUND_CUTOFF)
            alpha = np.clip(alpha, 0.0, 1.0) ** ALPHA_GAMMA

            colour = (rgb * alpha[..., None]).round().astype(np.uint8)
            frames.append(
                np.ascontiguousarray(
                    np.dstack(
                        [
                            colour[..., 2],
                            colour[..., 1],
                            colour[..., 0],
                            (alpha * 255).round().astype(np.uint8),
                        ]
                    )
                )
            )

    return frames, duration


def apply_opacity(frame: np.ndarray, factor: float) -> np.ndarray:
    """Scale a premultiplied frame's opacity, keeping rgb <= alpha."""
    scaled = np.round(frame.astype(np.float32) * factor)
    alpha = scaled[..., 3:4]
    rgb = np.minimum(scaled[..., :3], alpha)
    return np.ascontiguousarray(np.dstack([rgb, alpha]).astype(np.uint8))


class ListeningOverlay:
    """A click-through, always-on-top layered window that plays the GIF.

    The window never takes focus and ignores the mouse, so it can sit over
    whatever the user is typing in. Visibility is driven by show() and hide(),
    which fade the ring in and out rather than popping it.
    """

    def __init__(
        self,
        frames: list[np.ndarray],
        duration_ms: int,
        fade_ms: int = 220,
        scale: float = 1.0,
        monitor: str = "primary",
    ) -> None:
        if scale != 1.0:
            height, width = frames[0].shape[:2]
            resized = []
            for frame in frames:
                image = Image.fromarray(frame[..., ::-1], "RGBA")
                image = image.resize(
                    (int(width * scale), int(height * scale)), Image.LANCZOS
                )
                resized.append(np.ascontiguousarray(np.asarray(image)[..., ::-1]))
            frames = resized

        self._frames = frames
        self._duration = duration_ms / 1000.0
        self._fade_seconds = fade_ms / 1000.0
        self._height, self._width = frames[0].shape[:2]
        self._monitor = monitor
        self._class_name = "JarvisListeningOverlay"
        self._hwnd = None
        self._wndproc = None
        self._position = POINT(0, 0)
        self._class_registered = False

        self._visible = threading.Event()
        self._quit = threading.Event()
        self._was_visible = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def show(self) -> None:
        """Fade the ring in."""
        self._visible.set()

    def hide(self) -> None:
        """Fade the ring out."""
        self._visible.clear()

    def close(self) -> None:
        """Stop the animation thread and destroy the window."""
        self._quit.set()
        self._visible.clear()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        try:
            self._create_window()
            self._animate()
        finally:
            self._destroy_window()

    def _create_window(self) -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass

        instance = kernel32.GetModuleHandleW(None)

        if not self._class_registered:
            # The callback must outlive the window, or Windows calls into freed
            # memory. Keep a reference on the instance.
            self._wndproc = WNDPROC(self._wnd_proc)
            window_class = WNDCLASS()
            window_class.style = 0x0008  # CS_DBLCLKS
            window_class.lpfnWndProc = self._wndproc
            window_class.hInstance = instance
            window_class.lpszClassName = self._class_name
            user32.RegisterClassW(ctypes.byref(window_class))
            self._class_registered = True

        x, y = self._anchor_position()

        self._hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED
            | WS_EX_TOPMOST
            | WS_EX_NOACTIVATE
            | WS_EX_TRANSPARENT
            | WS_EX_TOOLWINDOW,
            self._class_name,
            "Jarvis",
            WS_POPUP,
            x,
            y,
            self._width,
            self._height,
            None,
            None,
            instance,
            None,
        )
        if not self._hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

        self._position = POINT(x, y)
        self._prepare_dib()
        user32.ShowWindow(self._hwnd, SW_SHOWNOACTIVATE)

    def _anchor_position(self) -> tuple[int, int]:
        """Bottom-centre of the target monitor, just above the taskbar."""
        if self._monitor == "cursor":
            cursor = POINT()
            user32.GetCursorPos(ctypes.byref(cursor))
            monitor = user32.MonitorFromPoint(cursor, MONITOR_DEFAULTTONEAREST)
        else:
            monitor = user32.MonitorFromWindow(None, MONITOR_DEFAULTTOPRIMARY)

        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(monitor, ctypes.byref(info))

        work = info.rcWork
        x = work.left + (work.right - work.left - self._width) // 2
        y = work.bottom - self._height - 24
        return x, y

    def _prepare_dib(self) -> None:
        self._screen_dc = user32.GetDC(None)
        self._mem_dc = gdi32.CreateCompatibleDC(self._screen_dc)

        header = BITMAPINFO()
        header.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.bmiHeader.biWidth = self._width
        header.bmiHeader.biHeight = -self._height  # top-down
        header.bmiHeader.biPlanes = 1
        header.bmiHeader.biBitCount = 32
        header.bmiHeader.biCompression = 0  # BI_RGB

        bits = ctypes.c_void_p()
        self._bitmap = gdi32.CreateDIBSection(
            self._mem_dc,
            ctypes.byref(header),
            0,
            ctypes.byref(bits),
            None,
            0,
        )
        if not self._bitmap:
            raise ctypes.WinError(ctypes.get_last_error())

        gdi32.SelectObject(self._mem_dc, self._bitmap)
        self._buffer = np.ctypeslib.as_array(
            ctypes.cast(bits, ctypes.POINTER(ctypes.c_ubyte)),
            shape=(self._height, self._width, 4),
        )

    def _blit(self, frame: np.ndarray) -> None:
        np.copyto(self._buffer, frame)

        source = POINT(0, 0)
        size = SIZE(self._width, self._height)
        blend = BLENDFUNCTION(
            BlendOp=AC_SRC_OVER,
            BlendFlags=0,
            SourceConstantAlpha=255,
            AlphaFormat=AC_SRC_ALPHA,
        )

        user32.UpdateLayeredWindow(
            self._hwnd,
            self._screen_dc,
            ctypes.byref(self._position),
            ctypes.byref(size),
            self._mem_dc,
            ctypes.byref(source),
            0,
            ctypes.byref(blend),
            ULW_ALPHA,
        )

    def _animate(self) -> None:
        opacity = 0.0
        started = time.perf_counter()
        last_tick = started

        while not self._quit.is_set():
            now = time.perf_counter()
            delta = now - last_tick
            last_tick = now

            if self._visible.is_set():
                opacity = min(1.0, opacity + delta / self._fade_seconds)
            else:
                opacity = max(0.0, opacity - delta / self._fade_seconds)

            elapsed = now - started
            index = int(elapsed / self._duration) % len(self._frames)

            if opacity > 0.001:
                self._blit(apply_opacity(self._frames[index], opacity))
            elif self._was_visible:
                self._blit(apply_opacity(self._frames[index], 0.0))

            self._was_visible = opacity > 0.001
            self._pump_messages()
            time.sleep(0.016)

    def _pump_messages(self) -> None:
        message = wintypes.MSG()
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))

    def _destroy_window(self) -> None:
        if self._hwnd:
            user32.ShowWindow(self._hwnd, SW_HIDE)
            user32.DestroyWindow(self._hwnd)
            self._hwnd = None
        if getattr(self, "_mem_dc", None):
            gdi32.DeleteDC(self._mem_dc)
            self._mem_dc = None
        if getattr(self, "_screen_dc", None):
            user32.ReleaseDC(None, self._screen_dc)
            self._screen_dc = None

    def _wnd_proc(self, hwnd, message, wparam, lparam):
        if message == 0x0002:  # WM_DESTROY
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)


if __name__ == "__main__":
    gif = Path(__file__).resolve().parents[1] / "media" / "jarvis_listening.gif"
    decoded, frame_ms = load_gif_frames(gif)
    print(f"{len(decoded)} frames, {frame_ms}ms each, shape {decoded[0].shape}")

    ring = ListeningOverlay(decoded, frame_ms, scale=0.75)
    print("showing in 1s...")
    time.sleep(1)
    ring.show()
    time.sleep(4)
    print("hiding...")
    ring.hide()
    time.sleep(1)
    ring.close()
    print("done")
