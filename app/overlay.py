"""The floating pill: always-on handle that opens the menu, and live feedback while talking.

A raw Win32 layered window drawn with Pillow, so edges are anti-aliased.
It never takes focus (WS_EX_NOACTIVATE + MA_NOACTIVATE): clicking it leaves the
cursor in the app you were typing in.

  idle       small handle at the bottom of the screen; grows on hover
  click      calls on_click (opens / closes the menu, or finishes hands-free)
  drag       moves it anywhere; on_moved gets the new anchor to save
  listening / locked / working / message   feedback while dictating

It runs its own thread with its own message loop; other threads only call
show / flash / idle.
"""

import ctypes
import ctypes.wintypes as wt
import math
import threading
import time
from collections import deque

from PIL import Image, ImageChops, ImageDraw, ImageFont

# private DLL handles: setting argtypes on the shared ctypes.windll objects would
# change them for pywebview too (it broke window.move)
user32 = ctypes.WinDLL("user32")
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")

WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
ULW_ALPHA = 2
AC_SRC_OVER = 0
AC_SRC_ALPHA = 1
PM_REMOVE = 1
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
MONITOR_DEFAULTTONULL = 0
MONITOR_DEFAULTTOPRIMARY = 1
WM_MOUSEACTIVATE = 0x0021
WM_SETCURSOR = 0x0020
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MA_NOACTIVATE = 3
IDC_HAND = 32649
IDC_SIZEALL = 32646

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD)]


user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
]
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.UpdateLayeredWindow.argtypes = [
    wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
    ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD,
]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]
user32.MonitorFromPoint.restype = wt.HANDLE
user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.SetCapture.argtypes = [wt.HWND]
user32.LoadCursorW.restype = wt.HANDLE
user32.LoadCursorW.argtypes = [wt.HINSTANCE, wt.LPVOID]
user32.SetCursor.argtypes = [wt.HANDLE]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
kernel32.GetModuleHandleW.restype = wt.HMODULE

# palette: off-black glass, one orange accent (matches the app window and icon)
BG = (24, 24, 27)
RIM = (255, 255, 255, 30)
ACCENT = (255, 106, 43)
TEXT = (228, 228, 231)
MUTED = (161, 161, 170)

H = 34        # logical pill height while talking
BARS = 13
DRAG_PX = 4   # movement before a press counts as a drag, not a click


def _font(px: int):
    for name in ("segoeuisb.ttf", "seguisb.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def _cursor() -> tuple[int, int]:
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def default_anchor() -> tuple[int, int]:
    """Bottom centre of the primary monitor's work area (physical pixels)."""
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    mon = user32.MonitorFromPoint(wt.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
    user32.GetMonitorInfoW(mon, ctypes.byref(info))
    r = info.rcWork
    return (r.left + r.right) // 2, r.bottom - 6


def anchor_on_screen(anchor) -> bool:
    try:
        x, y = int(anchor[0]), int(anchor[1])
    except (TypeError, ValueError, IndexError):
        return False
    return bool(user32.MonitorFromPoint(wt.POINT(x, y - 10), MONITOR_DEFAULTTONULL))


class Overlay:
    def __init__(self, level_fn=lambda: 0.0, anchor=None, on_click=None, on_moved=None):
        self.level_fn = level_fn
        self.on_click = on_click or (lambda: None)
        self.on_moved = on_moved or (lambda anchor: None)
        self.state = "idle"
        self.message = ""
        self.label = ""
        self.enabled = True
        self._message_until = 0.0
        self._levels = deque([0.0] * BARS, maxlen=BARS)
        self._alpha = 0.0
        self._grow = 0.0           # 0 = resting handle, 1 = hovered
        self._hwnd = None
        self._scale = 1.0
        self._visible = False
        self._anchor = tuple(anchor) if anchor and anchor_on_screen(anchor) else default_anchor()
        self._rect = (0, 0, 0, 0)  # current window rect, for hover tests
        self._press = None         # (cursor, anchor) while the mouse is down
        self._dragged = False
        self._last_sig = None
        threading.Thread(target=self._run, daemon=True, name="overlay").start()

    # -- public ----------------------------------------------------------------

    @property
    def anchor(self) -> tuple[int, int]:
        return self._anchor

    def show(self, state: str, label: str = "") -> None:
        self.label = label
        if state in ("listening", "locked") and self.state not in ("listening", "locked"):
            self._levels = deque([0.0] * BARS, maxlen=BARS)
        self.state = state

    def flash(self, text: str, seconds: float = 1.6) -> None:
        self.message = text
        self._message_until = time.monotonic() + seconds
        self.state = "message"

    def idle(self) -> None:
        self.state = "idle"

    hide = idle  # dictation finished: back to the resting handle

    # -- window ----------------------------------------------------------------

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        if msg == WM_SETCURSOR:
            user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(
                IDC_SIZEALL if self._dragged else IDC_HAND)))
            return 1
        if msg == WM_LBUTTONDOWN:
            self._press = (_cursor(), self._anchor)
            self._dragged = False
            user32.SetCapture(hwnd)
            return 0
        if msg == WM_MOUSEMOVE and self._press:
            (sx, sy), (ax, ay) = self._press
            cx, cy = _cursor()
            if self._dragged or abs(cx - sx) > DRAG_PX or abs(cy - sy) > DRAG_PX:
                self._dragged = True
                self._anchor = (ax + cx - sx, ay + cy - sy)
            return 0
        if msg == WM_LBUTTONUP and self._press:
            user32.ReleaseCapture()
            self._press = None
            if self._dragged:
                self._dragged = False
                threading.Thread(target=self.on_moved, args=(self._anchor,), daemon=True).start()
            else:
                threading.Thread(target=self.on_click, daemon=True).start()
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _run(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        self._proc = WNDPROC(self._wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = "Talk2TextPill"
        user32.RegisterClassExW(ctypes.byref(wc))
        ex = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self._hwnd = user32.CreateWindowExW(ex, "Talk2TextPill", "Talk2Text pill", WS_POPUP,
                                            0, 0, 10, 10, None, None, hinst, None)
        try:
            self._scale = user32.GetDpiForWindow(self._hwnd) / 96.0
        except Exception:
            self._scale = 1.0

        msg = wt.MSG()
        last_level = 0.0
        last_top = 0.0
        while True:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            now = time.monotonic()
            if self.state == "message" and now > self._message_until:
                self.state = "idle"

            want = 1.0 if self.enabled else 0.0
            if want == 0.0 and self._alpha == 0.0:
                if self._visible:
                    user32.ShowWindow(self._hwnd, SW_HIDE)
                    self._visible = False
                time.sleep(0.05)
                continue
            if self._alpha != want:
                self._alpha = max(0.0, min(1.0, self._alpha + (0.2 if want > self._alpha else -0.2)))

            l, t, r, b = self._rect
            cx, cy = _cursor()
            hovered = self.state == "idle" and (l <= cx < r and t <= cy < b or self._press is not None)
            target = 1.0 if hovered else 0.0
            if abs(self._grow - target) > 0.01:
                self._grow += (target - self._grow) * 0.35
            else:
                self._grow = target

            live = self.state in ("listening", "locked", "working")
            if live and now - last_level > 0.05:
                self._levels.append(self.level_fn() if self.state != "working" else 0.0)
                last_level = now
            sig = (self.state, round(self._grow, 3), self._anchor, round(self._alpha, 2),
                   self.label, self.message)
            if live or sig != self._last_sig:
                self._last_sig = sig
                try:
                    self._paint(now)
                except Exception:
                    pass
            if not self._visible:
                user32.ShowWindow(self._hwnd, SW_SHOWNOACTIVATE)
                self._visible = True
            if now - last_top > 2:  # stay above windows that grab topmost later
                user32.SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                    SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
                last_top = now
            time.sleep(1 / 45 if (live or self._grow not in (0.0, 1.0) or self._press) else 1 / 20)

    # -- drawing ---------------------------------------------------------------

    def _layout(self) -> tuple[float, float]:
        """Logical (width, height) of the visible pill."""
        if self.state == "idle":
            g = self._grow
            return 44 + 30 * g, 9 + 15 * g
        if self.state == "message":
            return _font(13).getlength(self.message) + 32, H
        if self.state == "working":
            return 76, H
        w = 112 + (22 if self.state == "locked" else 0)
        if self.label:
            w += _font(12).getlength(self.label) + 10
        return w, H

    def _paint(self, now: float) -> None:
        s, ss = self._scale, 3
        pw, ph = self._layout()
        pad = 8
        lw, lh = pw + 2 * pad, ph + 2 * pad
        w, h = int(lw * s), int(lh * s)
        k = s * ss
        big = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        x0 = (w * ss - pw * k) / 2
        y0 = (h * ss - ph * k) / 2
        x1, y1 = x0 + pw * k, y0 + ph * k
        if self.state == "idle":
            # invisible (alpha 1) margin so the thin handle is easy to grab
            m = 6 * k
            d.rounded_rectangle([x0 - m, y0 - m, x1 + m, y1 + m], radius=(ph * k) / 2 + m,
                                fill=(0, 0, 0, 1))
        cy = (y0 + y1) / 2
        fill_a = int(200 + 38 * self._grow) if self.state == "idle" else 238
        d.rounded_rectangle([x0, y0, x1, y1], radius=ph * k / 2, fill=BG + (fill_a,),
                            outline=RIM, width=max(1, int(k)))

        if self.state == "idle":
            if self._grow > 0.3:  # hovered: quiet dots hint at "voice"
                a = int(255 * min(1.0, (self._grow - 0.3) / 0.5))
                for i in range(7):
                    bx = (x0 + x1) / 2 + (i - 3) * 6.2 * k
                    r = 1.4 * k
                    d.ellipse([bx - r, cy - r, bx + r, cy + r], fill=ACCENT + (a,))
            img = big.resize((w, h), Image.LANCZOS)
        elif self.state == "message":
            img = big.resize((w, h), Image.LANCZOS)
            ImageDraw.Draw(img).text((w / 2, (y0 + y1) / 2 / ss), self.message,
                                     font=_font(int(13 * s)), fill=TEXT, anchor="mm")
        elif self.state == "working":
            for i in range(3):
                phase = (now * 2.4 - i * 0.28) % 1.0
                a = 0.35 + 0.65 * max(0.0, math.sin(phase * math.pi))
                bx = (x0 + x1) / 2 + (i - 1) * 12 * k
                r = 3 * k
                d.ellipse([bx - r, cy - r, bx + r, cy + r], fill=ACCENT + (int(255 * a),))
            img = big.resize((w, h), Image.LANCZOS)
        else:
            label_w = _font(12).getlength(self.label) + 10 if self.label else 0
            bar_w, gap = 3 * k, 3.2 * k
            bx0 = x0 + (14 + label_w) * k
            for i, lvl in enumerate(self._levels):
                idle = 0.08 + 0.05 * math.sin(now * 5 + i * 0.7)
                bh = max(3 * k, max(idle, lvl) * (H - 14) * k)
                bx = bx0 + i * (bar_w + gap)
                d.rounded_rectangle([bx, cy - bh / 2, bx + bar_w, cy + bh / 2],
                                    radius=bar_w / 2, fill=ACCENT + (255,))
            if self.state == "locked":  # stop square: tap the key or click to finish
                sq = 8 * k
                sx = x1 - 14 * k - sq
                d.rounded_rectangle([sx, cy - sq / 2, sx + sq, cy + sq / 2], radius=2 * k,
                                    fill=TEXT + (230,))
            img = big.resize((w, h), Image.LANCZOS)
            if self.label:
                ImageDraw.Draw(img).text((x0 / ss + 14 * s, cy / ss), self.label,
                                         font=_font(int(12 * s)), fill=MUTED, anchor="lm")
        self._blit(img)

    def _blit(self, img: Image.Image) -> None:
        w, h = img.size
        r, g, b, a = img.split()  # UpdateLayeredWindow wants premultiplied BGRA
        r, g, b = (ImageChops.multiply(c, a) for c in (r, g, b))
        data = Image.merge("RGBA", (b, g, r, a)).tobytes()

        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth, bmi.biHeight = w, -h  # top-down
        bmi.biPlanes, bmi.biBitCount = 1, 32
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(mem, hbmp)
        ctypes.memmove(bits, data, len(data))

        cx, bottom = self._anchor
        left, top = cx - w // 2, bottom - h
        self._rect = (left, top, left + w, top + h)
        dst, size, src = wt.POINT(left, top), wt.SIZE(w, h), wt.POINT(0, 0)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, int(255 * self._alpha), AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(self._hwnd, screen, ctypes.byref(dst), ctypes.byref(size),
                                   mem, ctypes.byref(src), 0, ctypes.byref(blend), ULW_ALPHA)
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)
