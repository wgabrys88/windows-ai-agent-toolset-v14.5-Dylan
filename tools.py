"""
Windows Input Injection - Production Grade
==========================================

Low-level Windows input simulation using SendInput API.
High-DPI aware, Unicode support, robust error handling.

Version: 3.2
"""

from __future__ import annotations
import ctypes, ctypes.wintypes as w, time
from typing import Final

INPUT_MOUSE: Final = 0
INPUT_KEYBOARD: Final = 1
MOUSEEVENTF_MOVE: Final = 0x0001
MOUSEEVENTF_ABSOLUTE: Final = 0x8000
MOUSEEVENTF_LEFTDOWN: Final = 0x0002
MOUSEEVENTF_LEFTUP: Final = 0x0004
MOUSEEVENTF_WHEEL: Final = 0x0800
MOUSEEVENTF_HWHEEL: Final = 0x01000
KEYEVENTF_KEYUP: Final = 0x0002
KEYEVENTF_UNICODE: Final = 0x0004
INPUT_DELAY: Final = 0.05
WHEEL_DELTA: Final = 120
ULONG_PTR = ctypes.c_size_t

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]

class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", w.DWORD), ("wParamL", w.WORD), ("wParamH", w.WORD)]

class _INPUTunion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

class INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [("type", w.DWORD), ("union", _INPUTunion)]

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_SendInput = _user32.SendInput
_SendInput.argtypes = (w.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_SendInput.restype = w.UINT

def set_dpi_awareness() -> None:
    try:
        ctypes.WinDLL("Shcore", use_last_error=True).SetProcessDpiAwareness(2)
    except:
        try:
            _user32.SetProcessDPIAware()
        except:
            pass

def _normalize_coordinates(x_pixel: int, y_pixel: int) -> tuple[int, int]:
    sw = _user32.GetSystemMetrics(0)
    sh = _user32.GetSystemMetrics(1)
    if sw <= 0 or sh <= 0:
        raise RuntimeError("Invalid screen dimensions")
    abs_x = max(0, min(65535, int(x_pixel * 65535 / (sw - 1))))
    abs_y = max(0, min(65535, int(y_pixel * 65535 / (sh - 1))))
    return abs_x, abs_y

def mouse_move(x_pixel: int, y_pixel: int) -> None:
    abs_x, abs_y = _normalize_coordinates(x_pixel, y_pixel)
    inputs = (INPUT * 1)()
    inputs[0].type = INPUT_MOUSE
    inputs[0].mi = MOUSEINPUT(abs_x, abs_y, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, 0, 0)
    if _SendInput(1, inputs, ctypes.sizeof(INPUT)) != 1:
        raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(INPUT_DELAY)

def mouse_click(x_pixel: int, y_pixel: int) -> None:
    abs_x, abs_y = _normalize_coordinates(x_pixel, y_pixel)
    inputs = (INPUT * 3)()
    inputs[0].type = INPUT_MOUSE
    inputs[0].mi = MOUSEINPUT(abs_x, abs_y, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, 0, 0)
    inputs[1].type = INPUT_MOUSE
    inputs[1].mi = MOUSEINPUT(abs_x, abs_y, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_LEFTDOWN, 0, 0)
    inputs[2].type = INPUT_MOUSE
    inputs[2].mi = MOUSEINPUT(abs_x, abs_y, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_LEFTUP, 0, 0)
    if _SendInput(3, inputs, ctypes.sizeof(INPUT)) != 3:
        raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(INPUT_DELAY)

def type_text(text: str) -> None:
    if not text:
        return
    for char in text:
        utf16_bytes = char.encode('utf-16le')
        for i in range(0, len(utf16_bytes), 2):
            code_unit = utf16_bytes[i] | (utf16_bytes[i + 1] << 8)
            inp_down = INPUT(type=INPUT_KEYBOARD)
            inp_down.ki = KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE, 0, 0)
            if _SendInput(1, ctypes.byref(inp_down), ctypes.sizeof(INPUT)) != 1:
                raise ctypes.WinError(ctypes.get_last_error())
            inp_up = INPUT(type=INPUT_KEYBOARD)
            inp_up.ki = KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
            if _SendInput(1, ctypes.byref(inp_up), ctypes.sizeof(INPUT)) != 1:
                raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(INPUT_DELAY)

def scroll(dx: float = 0, dy: float = 0) -> None:
    events: list[INPUT] = []
    if dy != 0:
        steps = max(1, abs(int(dy)) // 100)
        delta = WHEEL_DELTA * (1 if dy > 0 else -1)
        for _ in range(steps):
            inp = INPUT(type=INPUT_MOUSE)
            inp.mi = MOUSEINPUT(0, 0, delta, MOUSEEVENTF_WHEEL, 0, 0)
            events.append(inp)
    if dx != 0:
        steps = max(1, abs(int(dx)) // 100)
        delta = WHEEL_DELTA * (1 if dx > 0 else -1)
        for _ in range(steps):
            inp = INPUT(type=INPUT_MOUSE)
            inp.mi = MOUSEINPUT(0, 0, delta, MOUSEEVENTF_HWHEEL, 0, 0)
            events.append(inp)
    if not events:
        return
    arr = (INPUT * len(events))(*events)
    if _SendInput(len(events), arr, ctypes.sizeof(INPUT)) != len(events):
        raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(INPUT_DELAY)
