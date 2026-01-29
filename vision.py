"""
Screen Capture and Visual Overlay System
========================================

High-quality screen capture with real-time transparent overlay.
Annotation rendering for spatial knowledge visualization.

OVERLAY DEBUG: test_overlay() function validates live rendering
COORDINATE SAFETY: Only pixel coords used internally, never exposed to model

Version: 3.2
"""

from __future__ import annotations
import ctypes, ctypes.wintypes as w, os, struct, zlib
from datetime import datetime, timedelta
from typing import Any, Final, Literal

SCREENSHOT_QUALITY: Final = 3
_QUALITY_RESOLUTIONS: Final = {1: (1536, 864), 2: (1024, 576), 3: (512, 288)}
SCREENSHOT_WIDTH, SCREENSHOT_HEIGHT = _QUALITY_RESOLUTIONS[SCREENSHOT_QUALITY]
CROSS_SIZE: Final = 30
LINE_THICKNESS: Final = 3
FONT_SIZE: Final = 24
TEXT_MARGIN: Final = 20
MAX_TEXT_WIDTH: Final = 400
ARROW_SIZE: Final = 15
COLOR_RED: Final = 0xFFFF0000
COLOR_GREEN: Final = 0xFF00FF00
COLOR_BLUE: Final = 0xFF0000FF
COLOR_YELLOW: Final = 0xFFFFFF00
COLOR_MAGENTA: Final = 0xFFFF00FF
HICON = w.HANDLE
HCURSOR = w.HANDLE
HBRUSH = w.HANDLE
HGDIOBJ = w.HANDLE
WS_EX_TOPMOST: Final = 0x00000008
WS_EX_LAYERED: Final = 0x00080000
WS_EX_TRANSPARENT: Final = 0x00000020
WS_EX_NOACTIVATE: Final = 0x08000000
WS_POPUP: Final = 0x80000000
SW_SHOWNOACTIVATE: Final = 4
ULW_ALPHA: Final = 0x00000002
FW_BOLD: Final = 700
SRCCOPY: Final = 0x00CC0020
TRANSPARENT_BK: Final = 1
SWP_NOSIZE: Final = 0x0001
SWP_NOMOVE: Final = 0x0002
SWP_NOACTIVATE: Final = 0x0010
HWND_TOPMOST: Final = -1

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]

class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", ctypes.c_uint * 1)]

class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD), ("hCursor", HCURSOR), ("ptScreenPos", w.POINT)]

class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

LRESULT = ctypes.c_int64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
WPARAM = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint
LPARAM = ctypes.c_int64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, WPARAM, LPARAM)

class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", ctypes.c_uint), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", HICON), ("hCursor", HCURSOR), ("hbrBackground", HBRUSH), ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR)]

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32.GetStockObject.restype = HGDIOBJ
user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT

_overlay_hwnd: w.HWND | None = None
_overlay_hdc: int | None = None
_overlay_hbitmap: int | None = None
_overlay_bits: ctypes.c_void_p | None = None
_overlay_width: int = 0
_overlay_height: int = 0

def _window_procedure(hwnd: w.HWND, msg: w.UINT, wparam: WPARAM, lparam: LPARAM) -> LRESULT:
    if msg == 2:
        user32.PostQuitMessage(0)
        return 0
    return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

_window_proc_callback = WNDPROC(_window_procedure)

def init_overlay() -> None:
    global _overlay_hwnd, _overlay_hdc, _overlay_hbitmap, _overlay_bits, _overlay_width, _overlay_height
    _overlay_width = user32.GetSystemMetrics(0)
    _overlay_height = user32.GetSystemMetrics(1)
    hInstance = kernel32.GetModuleHandleW(None)
    class_name = "AIAgentOverlay"
    wc = WNDCLASS()
    wc.style = 0
    wc.lpfnWndProc = ctypes.cast(_window_proc_callback, ctypes.c_void_p)
    wc.cbClsExtra = wc.cbWndExtra = 0
    wc.hInstance = hInstance
    wc.hIcon = None
    wc.hCursor = user32.LoadCursorW(None, 32512)
    wc.hbrBackground = None
    wc.lpszMenuName = None
    wc.lpszClassName = class_name
    atom = user32.RegisterClassW(ctypes.byref(wc))
    if atom == 0:
        err = ctypes.get_last_error()
        if err != 1410:
            raise ctypes.WinError(err)
    ex_style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE
    _overlay_hwnd = user32.CreateWindowExW(ex_style, class_name, "AI Agent Overlay", WS_POPUP, 0, 0, _overlay_width, _overlay_height, 0, 0, hInstance, None)
    if not _overlay_hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    _overlay_hdc = gdi32.CreateCompatibleDC(0)
    bmi = BITMAPINFO()
    ctypes.memset(ctypes.byref(bmi), 0, ctypes.sizeof(bmi))
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = _overlay_width
    bmi.bmiHeader.biHeight = -_overlay_height
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0
    _overlay_bits = ctypes.c_void_p()
    _overlay_hbitmap = gdi32.CreateDIBSection(0, ctypes.byref(bmi), 0, ctypes.byref(_overlay_bits), None, 0)
    if not _overlay_hbitmap:
        raise ctypes.WinError(ctypes.get_last_error())
    gdi32.SelectObject(_overlay_hdc, _overlay_hbitmap)
    ctypes.memset(_overlay_bits, 0, _overlay_width * _overlay_height * 4)
    blend = BLENDFUNCTION(0, 0, 255, 1)
    size = w.SIZE(_overlay_width, _overlay_height)
    pt_src = w.POINT(0, 0)
    pt_dest = w.POINT(0, 0)
    user32.UpdateLayeredWindow(_overlay_hwnd, 0, ctypes.byref(pt_dest), ctypes.byref(size), _overlay_hdc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA)
    user32.ShowWindow(_overlay_hwnd, SW_SHOWNOACTIVATE)

def test_overlay() -> None:
    if _overlay_hwnd is None or _overlay_bits is None:
        print("Overlay not initialized")
        return
    pix_ptr = ctypes.cast(_overlay_bits, ctypes.POINTER(ctypes.c_uint32))
    for y in range(100, 200):
        for x in range(100, 200):
            pix_ptr[y * _overlay_width + x] = COLOR_RED
    for y in range(100, 200):
        for x in range(300, 400):
            pix_ptr[y * _overlay_width + x] = COLOR_GREEN
    for y in range(100, 200):
        for x in range(500, 600):
            pix_ptr[y * _overlay_width + x] = COLOR_BLUE
    gdi32.GdiFlush()
    blend = BLENDFUNCTION(0, 0, 255, 1)
    size = w.SIZE(_overlay_width, _overlay_height)
    pt_src = w.POINT(0, 0)
    pt_dest = w.POINT(0, 0)
    user32.UpdateLayeredWindow(_overlay_hwnd, 0, ctypes.byref(pt_dest), ctypes.byref(size), _overlay_hdc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA)
    user32.SetWindowPos(_overlay_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    print("Test: Look for RED, GREEN, BLUE squares at top-left of screen")
    input("Press Enter if visible (if not visible, overlay system has critical issue)...")
    ctypes.memset(_overlay_bits, 0, _overlay_width * _overlay_height * 4)
    user32.UpdateLayeredWindow(_overlay_hwnd, 0, ctypes.byref(pt_dest), ctypes.byref(size), _overlay_hdc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA)

def _wrap_text(text: str, max_width: int, font_size: int) -> list[str]:
    if not text:
        return []
    words, lines, current_line = text.split(), [], ""
    char_width = font_size // 2
    for word in words:
        test_line = current_line + (" " if current_line else "") + word
        if len(test_line) * char_width <= max_width:
            current_line = test_line
        else:
            if current_line:
                lines.append(current_line)
            current_line = word
    if current_line:
        lines.append(current_line)
    return lines

def _draw_text_wrapped(hdc: int, text: str, x: int, y: int, max_width: int, font_size: int = FONT_SIZE, color: int = COLOR_YELLOW) -> int:
    if not text:
        return 0
    hfont = gdi32.CreateFontW(font_size, 0, 0, 0, FW_BOLD, 0, 0, 0, 1, 0, 0, 5, 0, "Arial")
    old_font = gdi32.SelectObject(hdc, hfont) if hfont else None
    gdi32.SetTextColor(hdc, color & 0x00FFFFFF)
    gdi32.SetBkMode(hdc, TRANSPARENT_BK)
    lines = _wrap_text(text, max_width, font_size)
    line_height = int(font_size * 1.2)
    for i, line in enumerate(lines):
        gdi32.TextOutW(hdc, x, y + (i * line_height), ctypes.c_wchar_p(line), len(line))
    if old_font:
        gdi32.SelectObject(hdc, old_font)
    if hfont:
        gdi32.DeleteObject(hfont)
    return len(lines) * line_height

def _ensure_alpha_for_region(pix_ptr: Any, x: int, y: int, width: int, height: int, screen_w: int, screen_h: int) -> None:
    for j in range(height):
        for i in range(width):
            px, py = x + i, y + j
            if 0 <= px < screen_w and 0 <= py < screen_h:
                idx = py * screen_w + px
                if pix_ptr[idx] & 0x00FFFFFF:
                    pix_ptr[idx] |= 0xFF000000

def _draw_thick_h_line(pix_ptr: Any, y: int, x1: int, x2: int, color: int, width: int, height: int, thickness: int) -> None:
    for dy in range(-thickness // 2, thickness // 2 + 1):
        for ix in range(max(0, x1), min(width, x2 + 1)):
            iy = y + dy
            if 0 <= iy < height:
                pix_ptr[iy * width + ix] = color

def _draw_thick_v_line(pix_ptr: Any, x: int, y1: int, y2: int, color: int, width: int, height: int, thickness: int) -> None:
    for dx in range(-thickness // 2, thickness // 2 + 1):
        for iy in range(max(0, y1), min(height, y2 + 1)):
            ix = x + dx
            if 0 <= ix < width:
                pix_ptr[iy * width + ix] = color

def _draw_rect(pix_ptr: Any, x: int, y: int, w: int, h: int, color: int, screen_w: int, screen_h: int, thickness: int = 2) -> None:
    _draw_thick_h_line(pix_ptr, y, x, x + w, color, screen_w, screen_h, thickness)
    _draw_thick_h_line(pix_ptr, y + h, x, x + w, color, screen_w, screen_h, thickness)
    _draw_thick_v_line(pix_ptr, x, y, y + h, color, screen_w, screen_h, thickness)
    _draw_thick_v_line(pix_ptr, x + w, y, y + h, color, screen_w, screen_h, thickness)

def render_annotations(pix_ptr: Any, hdc: int, annotations: dict[str, Any], screen_w: int, screen_h: int, highlight_label: str | None = None) -> None:
    now = datetime.now()
    for label, data in annotations.items():
        x = int(data.get("x", 0))
        y = int(data.get("y", 0))
        width = int(data.get("width", 100))
        height = int(data.get("height", 100))
        color = COLOR_MAGENTA if label == highlight_label else COLOR_BLUE
        _draw_rect(pix_ptr, x, y, width, height, color, screen_w, screen_h, 2)
        label_text = f"{label}"
        if data.get("confidence", 1.0) < 1.0:
            label_text += f" ({data['confidence']:.0%})"
        try:
            ts = datetime.fromisoformat(data.get("timestamp", ""))
            if now - ts < timedelta(minutes=5):
                label_text += " (recent)"
        except:
            pass
        label_x = max(TEXT_MARGIN, min(x, screen_w - MAX_TEXT_WIDTH - TEXT_MARGIN))
        label_y = max(TEXT_MARGIN, y - 30)
        _draw_text_wrapped(hdc, label_text, label_x, label_y, MAX_TEXT_WIDTH, FONT_SIZE - 4, color)

def _refresh_overlay() -> bool:
    if _overlay_hwnd is None or _overlay_hdc is None or _overlay_bits is None:
        return False
    gdi32.GdiFlush()
    blend = BLENDFUNCTION(0, 0, 255, 1)
    size = w.SIZE(_overlay_width, _overlay_height)
    pt_src = w.POINT(0, 0)
    pt_dest = w.POINT(0, 0)
    result = user32.UpdateLayeredWindow(_overlay_hwnd, 0, ctypes.byref(pt_dest), ctypes.byref(size), _overlay_hdc, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA)
    if not result:
        print(f"WARNING: UpdateLayeredWindow failed: {ctypes.get_last_error()}")
        return False
    user32.SetWindowPos(_overlay_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    return True

def update_overlay(tool: Literal["click", "move", "scroll", "type", "annotate", "recall"], x: int | None = None, y: int | None = None, dx: float | None = None, dy: float | None = None, text: str | None = None, justification: str = "") -> None:
    if _overlay_hwnd is None or _overlay_bits is None or _overlay_hdc is None:
        return
    ctypes.memset(_overlay_bits, 0, _overlay_width * _overlay_height * 4)
    pix_ptr = ctypes.cast(_overlay_bits, ctypes.POINTER(ctypes.c_uint32))
    text_str = justification
    tx, ty = TEXT_MARGIN, TEXT_MARGIN
    match tool:
        case "click":
            px, py = int(x if x is not None else 0), int(y if y is not None else 0)
            x1, x2 = max(0, px - CROSS_SIZE), min(_overlay_width - 1, px + CROSS_SIZE)
            y1, y2 = max(0, py - CROSS_SIZE), min(_overlay_height - 1, py + CROSS_SIZE)
            _draw_thick_h_line(pix_ptr, py, x1, x2, COLOR_RED, _overlay_width, _overlay_height, LINE_THICKNESS)
            _draw_thick_v_line(pix_ptr, px, y1, y2, COLOR_RED, _overlay_width, _overlay_height, LINE_THICKNESS)
            tx = px + CROSS_SIZE + 10
            ty = py + 10
            if tx + MAX_TEXT_WIDTH > _overlay_width - TEXT_MARGIN:
                tx = max(TEXT_MARGIN, px - MAX_TEXT_WIDTH - 10)
            if ty > _overlay_height - 100:
                ty = max(TEXT_MARGIN, py - 80)
        case "move":
            px, py = int(x if x is not None else 0), int(y if y is not None else 0)
            ci = CURSORINFO()
            ci.cbSize = ctypes.sizeof(CURSORINFO)
            if user32.GetCursorInfo(ctypes.byref(ci)) and ci.flags == 1:
                start_x, start_y = ci.ptScreenPos.x, ci.ptScreenPos.y
            else:
                start_x, start_y = _overlay_width // 2, _overlay_height // 2
            dx_arrow, dy_arrow = px - start_x, py - start_y
            length = max(1, int((dx_arrow**2 + dy_arrow**2)**0.5))
            for i in range(length):
                line_x = int(start_x + dx_arrow * i / length)
                line_y = int(start_y + dy_arrow * i / length)
                for dy_offset in range(-LINE_THICKNESS // 2, LINE_THICKNESS // 2 + 1):
                    for dx_offset in range(-LINE_THICKNESS // 2, LINE_THICKNESS // 2 + 1):
                        draw_x, draw_y = line_x + dx_offset, line_y + dy_offset
                        if 0 <= draw_x < _overlay_width and 0 <= draw_y < _overlay_height:
                            pix_ptr[draw_y * _overlay_width + draw_x] = COLOR_GREEN
            for i in range(-ARROW_SIZE, ARROW_SIZE + 1):
                for j in range(-ARROW_SIZE, ARROW_SIZE + 1):
                    if abs(i) + abs(j) <= ARROW_SIZE:
                        arrow_x, arrow_y = px + i, py + j
                        if 0 <= arrow_x < _overlay_width and 0 <= arrow_y < _overlay_height:
                            pix_ptr[arrow_y * _overlay_width + arrow_x] = COLOR_GREEN
            tx = px + ARROW_SIZE + 10
            ty = py + 10
            if tx + MAX_TEXT_WIDTH > _overlay_width - TEXT_MARGIN:
                tx = max(TEXT_MARGIN, px - MAX_TEXT_WIDTH - 10)
            if ty > _overlay_height - 100:
                ty = max(TEXT_MARGIN, py - 80)
        case "scroll":
            for thickness in range(LINE_THICKNESS):
                for ix in range(_overlay_width):
                    if thickness < _overlay_height:
                        pix_ptr[thickness * _overlay_width + ix] = COLOR_RED
                        pix_ptr[(_overlay_height - 1 - thickness) * _overlay_width + ix] = COLOR_RED
                for iy in range(_overlay_height):
                    if thickness < _overlay_width:
                        pix_ptr[iy * _overlay_width + thickness] = COLOR_RED
                        pix_ptr[iy * _overlay_width + (_overlay_width - 1 - thickness)] = COLOR_RED
            cx, cy = _overlay_width // 2, _overlay_height // 2
            dx_val, dy_val = float(dx) if dx is not None else 0.0, float(dy) if dy is not None else 0.0
            if dy_val > 0:
                for i in range(ARROW_SIZE):
                    for t in range(LINE_THICKNESS):
                        if cx - i - t >= 0 and i < _overlay_height:
                            pix_ptr[i * _overlay_width + (cx - i - t)] = COLOR_RED
                        if cx + i + t < _overlay_width and i < _overlay_height:
                            pix_ptr[i * _overlay_width + (cx + i + t)] = COLOR_RED
            if dy_val < 0:
                tip_y = _overlay_height - 1
                for i in range(ARROW_SIZE):
                    for t in range(LINE_THICKNESS):
                        if cx - i - t >= 0 and tip_y - i >= 0:
                            pix_ptr[(tip_y - i) * _overlay_width + (cx - i - t)] = COLOR_RED
                        if cx + i + t < _overlay_width and tip_y - i >= 0:
                            pix_ptr[(tip_y - i) * _overlay_width + (cx + i + t)] = COLOR_RED
            if dx_val > 0:
                tip_x = _overlay_width - 1
                for i in range(ARROW_SIZE):
                    for t in range(LINE_THICKNESS):
                        if cy - i - t >= 0 and tip_x - i >= 0:
                            pix_ptr[(cy - i - t) * _overlay_width + (tip_x - i)] = COLOR_RED
                        if cy + i + t < _overlay_height and tip_x - i >= 0:
                            pix_ptr[(cy + i + t) * _overlay_width + (tip_x - i)] = COLOR_RED
            if dx_val < 0:
                for i in range(ARROW_SIZE):
                    for t in range(LINE_THICKNESS):
                        if cy - i - t >= 0 and i < _overlay_width:
                            pix_ptr[(cy - i - t) * _overlay_width + i] = COLOR_RED
                        if cy + i + t < _overlay_height and i < _overlay_width:
                            pix_ptr[(cy + i + t) * _overlay_width + i] = COLOR_RED
            tx, ty = TEXT_MARGIN, TEXT_MARGIN
        case "type":
            text_val = str(text) if text is not None else ""
            text_str = f'{justification} (Typed "{text_val}")' if justification else f'Typed "{text_val}"'
            tx, ty = TEXT_MARGIN, _overlay_height - 100 if _overlay_height > 100 else TEXT_MARGIN
        case "annotate" | "recall":
            if x is not None and y is not None:
                px, py = int(x), int(y)
                color = COLOR_MAGENTA if tool == "recall" else COLOR_BLUE
                rect_w, rect_h = 100, 100
                _draw_rect(pix_ptr, px, py, rect_w, rect_h, color, _overlay_width, _overlay_height, 3)
                tx = px + rect_w + 10
                ty = py
                if tx + MAX_TEXT_WIDTH > _overlay_width - TEXT_MARGIN:
                    tx = max(TEXT_MARGIN, px - MAX_TEXT_WIDTH - 10)
                if ty > _overlay_height - 100:
                    ty = max(TEXT_MARGIN, py - 80)
    if text_str:
        tx = max(TEXT_MARGIN, min(tx, _overlay_width - MAX_TEXT_WIDTH - TEXT_MARGIN))
        ty = max(TEXT_MARGIN, min(ty, _overlay_height - 100))
        text_height = _draw_text_wrapped(_overlay_hdc, text_str, tx, ty, MAX_TEXT_WIDTH, FONT_SIZE, COLOR_YELLOW)
        _ensure_alpha_for_region(pix_ptr, tx, ty, MAX_TEXT_WIDTH, text_height + 10, _overlay_width, _overlay_height)
    _refresh_overlay()

def close_overlay() -> None:
    global _overlay_hwnd, _overlay_hdc, _overlay_hbitmap, _overlay_bits
    if _overlay_hwnd:
        user32.DestroyWindow(_overlay_hwnd)
    if _overlay_hbitmap:
        gdi32.DeleteObject(_overlay_hbitmap)
    if _overlay_hdc:
        gdi32.DeleteDC(_overlay_hdc)
    user32.UnregisterClassW("AIAgentOverlay", kernel32.GetModuleHandleW(None))
    _overlay_hwnd = _overlay_hdc = _overlay_hbitmap = _overlay_bits = None

def _bilinear_downsample(src_bgra: bytes, src_w: int, src_h: int, dst_w: int, dst_h: int) -> bytes:
    dst_bgra = bytearray(dst_w * dst_h * 4)
    x_ratio, y_ratio = (src_w - 1) / dst_w, (src_h - 1) / dst_h
    for dst_y in range(dst_h):
        for dst_x in range(dst_w):
            src_x, src_y = dst_x * x_ratio, dst_y * y_ratio
            x1, y1 = int(src_x), int(src_y)
            x2, y2 = min(x1 + 1, src_w - 1), min(y1 + 1, src_h - 1)
            x_weight, y_weight = src_x - x1, src_y - y1
            idx_tl, idx_tr = (y1 * src_w + x1) * 4, (y1 * src_w + x2) * 4
            idx_bl, idx_br = (y2 * src_w + x1) * 4, (y2 * src_w + x2) * 4
            dst_idx = (dst_y * dst_w + dst_x) * 4
            for ch in range(4):
                tl, tr, bl, br = src_bgra[idx_tl + ch], src_bgra[idx_tr + ch], src_bgra[idx_bl + ch], src_bgra[idx_br + ch]
                top = tl * (1 - x_weight) + tr * x_weight
                bottom = bl * (1 - x_weight) + br * x_weight
                dst_bgra[dst_idx + ch] = int(top * (1 - y_weight) + bottom * y_weight)
    return bytes(dst_bgra)

def capture_screen(filename: str, annotation: dict[str, Any] | None = None, annotations: dict[str, Any] | None = None) -> bytes:
    screen_dc = user32.GetDC(0)
    src_w, src_h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bmi = BITMAPINFO()
    ctypes.memset(ctypes.byref(bmi), 0, ctypes.sizeof(bmi))
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth, bmi.bmiHeader.biHeight = src_w, -src_h
    bmi.bmiHeader.biPlanes, bmi.bmiHeader.biBitCount = 1, 32
    ppvBits = ctypes.c_void_p()
    hbitmap = gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), 0, ctypes.byref(ppvBits), None, 0)
    if not hbitmap:
        raise ctypes.WinError(ctypes.get_last_error())
    gdi32.SelectObject(mem_dc, hbitmap)
    if not gdi32.BitBlt(mem_dc, 0, 0, src_w, src_h, screen_dc, 0, 0, SRCCOPY):
        raise ctypes.WinError(ctypes.get_last_error())
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    if user32.GetCursorInfo(ctypes.byref(ci)) and ci.flags == 1:
        user32.DrawIcon(mem_dc, ci.ptScreenPos.x, ci.ptScreenPos.y, ci.hCursor)
    if annotations:
        pix_ptr = ctypes.cast(ppvBits, ctypes.POINTER(ctypes.c_uint32))
        render_annotations(pix_ptr, mem_dc, annotations, src_w, src_h)
    if annotation:
        tool = annotation.get("tool", "")
        justification = annotation.get("justification", "")
        match tool:
            case "click":
                px, py = int(annotation.get("px", 0)), int(annotation.get("py", 0))
                for ix in range(max(0, px - CROSS_SIZE), min(src_w, px + CROSS_SIZE + 1)):
                    gdi32.SetPixel(mem_dc, ix, py, 0x000000FF)
                for iy in range(max(0, py - CROSS_SIZE), min(src_h, py + CROSS_SIZE + 1)):
                    gdi32.SetPixel(mem_dc, px, iy, 0x000000FF)
                tx = px + CROSS_SIZE + 10
                ty = py + 10
                if tx > src_w - MAX_TEXT_WIDTH: tx = max(TEXT_MARGIN, px - MAX_TEXT_WIDTH - 10)
                if ty > src_h - 100: ty = max(TEXT_MARGIN, py - 80)
                text_str = justification
            case "move":
                px, py = int(annotation.get("px", 0)), int(annotation.get("py", 0))
                ci = CURSORINFO()
                ci.cbSize = ctypes.sizeof(CURSORINFO)
                if user32.GetCursorInfo(ctypes.byref(ci)) and ci.flags == 1:
                    start_x, start_y = ci.ptScreenPos.x, ci.ptScreenPos.y
                else:
                    start_x, start_y = src_w // 2, src_h // 2
                dx_arrow, dy_arrow = px - start_x, py - start_y
                length = max(1, int((dx_arrow**2 + dy_arrow**2)**0.5))
                for i in range(length):
                    lx, ly = int(start_x + dx_arrow * i / length), int(start_y + dy_arrow * i / length)
                    if 0 <= lx < src_w and 0 <= ly < src_h:
                        gdi32.SetPixel(mem_dc, lx, ly, 0x0000FF00)
                for i in range(-ARROW_SIZE, ARROW_SIZE + 1):
                    for j in range(-ARROW_SIZE, ARROW_SIZE + 1):
                        if abs(i) + abs(j) <= ARROW_SIZE:
                            ax, ay = px + i, py + j
                            if 0 <= ax < src_w and 0 <= ay < src_h:
                                gdi32.SetPixel(mem_dc, ax, ay, 0x0000FF00)
                tx = px + ARROW_SIZE + 10
                ty = py + 10
                if tx > src_w - MAX_TEXT_WIDTH: tx = max(TEXT_MARGIN, px - MAX_TEXT_WIDTH - 10)
                if ty > src_h - 100: ty = max(TEXT_MARGIN, py - 80)
                text_str = justification
            case "scroll":
                for ix in range(src_w):
                    gdi32.SetPixel(mem_dc, ix, 0, 0x000000FF)
                    gdi32.SetPixel(mem_dc, ix, src_h - 1, 0x000000FF)
                for iy in range(src_h):
                    gdi32.SetPixel(mem_dc, 0, iy, 0x000000FF)
                    gdi32.SetPixel(mem_dc, src_w - 1, iy, 0x000000FF)
                tx, ty = TEXT_MARGIN, TEXT_MARGIN
                text_str = justification
            case "type":
                text_val = str(annotation.get("text", ""))
                tx, ty = TEXT_MARGIN, src_h - 100 if src_h > 100 else TEXT_MARGIN
                text_str = f'{justification} (Typed "{text_val}")' if justification else f'Typed "{text_val}"'
            case "annotate":
                label = annotation.get("label", "")
                px, py = int(annotation.get("px", 0)), int(annotation.get("py", 0))
                width, height = int(annotation.get("width", 100)), int(annotation.get("height", 100))
                for t in range(3):
                    for ix in range(max(0, px - t), min(src_w, px + width + t + 1)):
                        if 0 <= py - t < src_h:
                            gdi32.SetPixel(mem_dc, ix, py - t, 0x00FF0000)
                        if 0 <= py + height + t < src_h:
                            gdi32.SetPixel(mem_dc, ix, py + height + t, 0x00FF0000)
                    for iy in range(max(0, py - t), min(src_h, py + height + t + 1)):
                        if 0 <= px - t < src_w:
                            gdi32.SetPixel(mem_dc, px - t, iy, 0x00FF0000)
                        if 0 <= px + width + t < src_w:
                            gdi32.SetPixel(mem_dc, px + width + t, iy, 0x00FF0000)
                tx, ty = px, max(TEXT_MARGIN, py - 30)
                text_str = f"{label}: {justification}"
            case _:
                text_str = None
        if text_str:
            _draw_text_wrapped(mem_dc, text_str, tx, ty, MAX_TEXT_WIDTH, FONT_SIZE)
    src_bgra = ctypes.string_at(ppvBits.value, src_w * src_h * 4)
    user32.ReleaseDC(0, screen_dc)
    gdi32.DeleteDC(mem_dc)
    gdi32.DeleteObject(hbitmap)
    if SCREENSHOT_WIDTH == src_w and SCREENSHOT_HEIGHT == src_h:
        dst_bgra, dst_w, dst_h = src_bgra, src_w, src_h
    else:
        dst_bgra = _bilinear_downsample(src_bgra, src_w, src_h, SCREENSHOT_WIDTH, SCREENSHOT_HEIGHT)
        dst_w, dst_h = SCREENSHOT_WIDTH, SCREENSHOT_HEIGHT
    row_stride = dst_w * 3
    raw_image = bytearray((row_stride + 1) * dst_h)
    for i in range(dst_h):
        src_row = dst_bgra[i * dst_w * 4 : (i + 1) * dst_w * 4]
        dst_idx = i * (row_stride + 1)
        raw_image[dst_idx] = 0
        raw_image[dst_idx + 1 : dst_idx + 1 + row_stride : 3] = src_row[2::4]
        raw_image[dst_idx + 2 : dst_idx + 1 + row_stride : 3] = src_row[1::4]
        raw_image[dst_idx + 3 : dst_idx + 1 + row_stride : 3] = src_row[0::4]
    compressed = zlib.compress(bytes(raw_image))
    png_header = b'\x89PNG\r\n\x1a\n'
    ihdr_data = struct.pack('>2I5B', dst_w, dst_h, 8, 2, 0, 0, 0)
    ihdr_chunk = struct.pack('>I', len(ihdr_data)) + b'IHDR' + ihdr_data + struct.pack('>I', zlib.crc32(b'IHDR' + ihdr_data))
    idat_chunk = struct.pack('>I', len(compressed)) + b'IDAT' + compressed + struct.pack('>I', zlib.crc32(b'IDAT' + compressed))
    iend_chunk = struct.pack('>I', 0) + b'IEND' + struct.pack('>I', zlib.crc32(b'IEND'))
    png_bytes = png_header + ihdr_chunk + idat_chunk + iend_chunk
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    with open(filename, 'wb') as f:
        f.write(png_bytes)
    return png_bytes
