"""Windows keyboard and mouse output for Erepad (SendInput)."""
import ctypes
from ctypes import wintypes

# Keys use hardware scan codes so they also work in DirectX games.
SC = {
    "ESC": 0x01, "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "TAB": 0x0F,
    "Q": 0x10, "W": 0x11, "E": 0x12, "R": 0x13, "T": 0x14, "F": 0x21, "G": 0x22,
    "A": 0x1E, "S": 0x1F, "D": 0x20, "Z": 0x2C, "X": 0x2D, "C": 0x2E, "V": 0x2F,
    "ENTER": 0x1C, "LCTRL": 0x1D, "LSHIFT": 0x2A, "SPACE": 0x39, "LALT": 0x38,
    # extended keys (arrows)
    "UP": 0xE048, "DOWN": 0xE050, "LEFT": 0xE04B, "RIGHT": 0xE04D,
}

# ---------------------------------------------------------------------------
# Windows SendInput
# ---------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
ULONG_PTR = ctypes.c_size_t

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
MOUSEEVENTF_MOVE = 0x1
MOUSE_FLAGS = {"MOUSE_LEFT": (0x2, 0x4), "MOUSE_RIGHT": (0x8, 0x10), "MOUSE_MIDDLE": (0x20, 0x40)}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(inp):
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def key(name, down):
    if name in MOUSE_FLAGS:
        inp = INPUT(type=INPUT_MOUSE)
        inp.mi.dwFlags = MOUSE_FLAGS[name][0 if down else 1]
        _send(inp)
        return
    code = SC[name]
    flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
    if code > 0xFF:
        flags |= KEYEVENTF_EXTENDEDKEY
        code &= 0xFF
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki.wScan = code
    inp.ki.dwFlags = flags
    _send(inp)


def mouse_move(dx, dy):
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi.dx, inp.mi.dy, inp.mi.dwFlags = int(dx), int(dy), MOUSEEVENTF_MOVE
    _send(inp)


# ---------------------------------------------------------------------------
# Phone as a wireless mouse + keyboard (works in every mode)
# ---------------------------------------------------------------------------
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
KEYEVENTF_UNICODE = 0x4
VK = {"BACKSPACE": 0x08, "TAB": 0x09, "ENTER": 0x0D, "ESC": 0x1B, "SPACE": 0x20, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
      "END": 0x23, "HOME": 0x24, "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28, "DELETE": 0x2E,
      "WIN": 0x5B, "CTRL": 0x11, "ALT": 0x12, "SHIFT": 0x10,
      "VOLUP": 0xAF, "VOLDOWN": 0xAE, "MUTE": 0xAD, "PLAYPAUSE": 0xB3}
VK_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x5B}


def mouse_wheel(dy=0, dx=0):
    for amount, flag in ((dy, MOUSEEVENTF_WHEEL), (dx, MOUSEEVENTF_HWHEEL)):
        if amount:
            inp = INPUT(type=INPUT_MOUSE)
            inp.mi.dwFlags = flag
            inp.mi.mouseData = ctypes.c_ulong(int(amount) & 0xFFFFFFFF).value
            _send(inp)


def vk_key(name, down):
    code = VK.get(name)
    if code is None:
        return
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki.wVk = code
    inp.ki.dwFlags = (0 if down else KEYEVENTF_KEYUP) | (KEYEVENTF_EXTENDEDKEY if code in VK_EXTENDED else 0)
    _send(inp)


def type_text(text):
    for ch in text[:200]:
        if ch == "\n":
            vk_key("ENTER", True); vk_key("ENTER", False)
            continue
        units = ch.encode("utf-16-le")
        for i in range(0, len(units), 2):
            u = int.from_bytes(units[i:i + 2], "little")
            for up in (0, KEYEVENTF_KEYUP):
                inp = INPUT(type=INPUT_KEYBOARD)
                inp.ki.wScan = u
                inp.ki.dwFlags = KEYEVENTF_UNICODE | up
                _send(inp)
