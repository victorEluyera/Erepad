"""Linux output for Erepad: virtual controllers, keyboard and mouse through uinput.

Needs the python "evdev" package and write access to /dev/uinput
(linux/install.sh sets that up once). Games, Steam and SDL see each phone as a
real "Microsoft X-Box 360 pad", the same as one plugged in by USB.
"""
import shutil
import subprocess
import threading

from evdev import UInput, AbsInfo, ecodes as e

# Key names the server uses (same names as on Windows) -> Linux key codes
KEYS = {
    "ESC": e.KEY_ESC, "1": e.KEY_1, "2": e.KEY_2, "3": e.KEY_3, "4": e.KEY_4, "TAB": e.KEY_TAB,
    "Q": e.KEY_Q, "W": e.KEY_W, "E": e.KEY_E, "R": e.KEY_R, "T": e.KEY_T, "F": e.KEY_F, "G": e.KEY_G,
    "A": e.KEY_A, "S": e.KEY_S, "D": e.KEY_D, "Z": e.KEY_Z, "X": e.KEY_X, "C": e.KEY_C, "V": e.KEY_V,
    "ENTER": e.KEY_ENTER, "LCTRL": e.KEY_LEFTCTRL, "LSHIFT": e.KEY_LEFTSHIFT, "SPACE": e.KEY_SPACE,
    "LALT": e.KEY_LEFTALT, "UP": e.KEY_UP, "DOWN": e.KEY_DOWN, "LEFT": e.KEY_LEFT, "RIGHT": e.KEY_RIGHT,
}
# Phone keyboard's special keys (same names as on Windows)
VK = {
    "BACKSPACE": e.KEY_BACKSPACE, "TAB": e.KEY_TAB, "ENTER": e.KEY_ENTER, "ESC": e.KEY_ESC,
    "SPACE": e.KEY_SPACE, "PAGEUP": e.KEY_PAGEUP, "PAGEDOWN": e.KEY_PAGEDOWN, "END": e.KEY_END,
    "HOME": e.KEY_HOME, "LEFT": e.KEY_LEFT, "UP": e.KEY_UP, "RIGHT": e.KEY_RIGHT, "DOWN": e.KEY_DOWN,
    "DELETE": e.KEY_DELETE, "WIN": e.KEY_LEFTMETA, "CTRL": e.KEY_LEFTCTRL, "ALT": e.KEY_LEFTALT,
    "SHIFT": e.KEY_LEFTSHIFT, "VOLUP": e.KEY_VOLUMEUP, "VOLDOWN": e.KEY_VOLUMEDOWN, "MUTE": e.KEY_MUTE,
    "PLAYPAUSE": e.KEY_PLAYPAUSE,
}
MOUSE = {"MOUSE_LEFT": e.BTN_LEFT, "MOUSE_RIGHT": e.BTN_RIGHT, "MOUSE_MIDDLE": e.BTN_MIDDLE}

# Typing plain text with a US key layout: character -> (key, needs shift)
_TYPE = {}
for _c in "abcdefghijklmnopqrstuvwxyz":
    _TYPE[_c] = (getattr(e, "KEY_" + _c.upper()), False)
    _TYPE[_c.upper()] = (getattr(e, "KEY_" + _c.upper()), True)
for _i, _c in enumerate("1234567890"):
    _TYPE[_c] = (getattr(e, "KEY_" + _c), False)
    _TYPE["!@#$%^&*()"[_i]] = (getattr(e, "KEY_" + _c), True)
for _c, _k, _s in [(" ", "SPACE", 0), ("\t", "TAB", 0), ("-", "MINUS", 0), ("_", "MINUS", 1), ("=", "EQUAL", 0),
                   ("+", "EQUAL", 1), ("[", "LEFTBRACE", 0), ("{", "LEFTBRACE", 1), ("]", "RIGHTBRACE", 0),
                   ("}", "RIGHTBRACE", 1), ("\\", "BACKSLASH", 0), ("|", "BACKSLASH", 1), (";", "SEMICOLON", 0),
                   (":", "SEMICOLON", 1), ("'", "APOSTROPHE", 0), ('"', "APOSTROPHE", 1), (",", "COMMA", 0),
                   ("<", "COMMA", 1), (".", "DOT", 0), (">", "DOT", 1), ("/", "SLASH", 0), ("?", "SLASH", 1),
                   ("`", "GRAVE", 0), ("~", "GRAVE", 1)]:
    _TYPE[_c] = (getattr(e, "KEY_" + _k), bool(_s))

_lock = threading.Lock()
_kbd = None
_mouse = None
_wheel_rest = [0, 0]  # part-notches of wheel movement not sent yet (120 = one notch)


def _keyboard():
    global _kbd
    if _kbd is None:
        keys = set(KEYS.values()) | set(VK.values()) | {k for k, _ in _TYPE.values()}
        _kbd = UInput({e.EV_KEY: sorted(keys)}, name="Erepad Keyboard")
    return _kbd


def _pointer():
    global _mouse
    if _mouse is None:
        rel = [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL]
        for name in ("REL_WHEEL_HI_RES", "REL_HWHEEL_HI_RES"):  # smooth scrolling, newer kernels
            if hasattr(e, name):
                rel.append(getattr(e, name))
        _mouse = UInput({e.EV_KEY: sorted(MOUSE.values()), e.EV_REL: rel}, name="Erepad Mouse")
    return _mouse


def key(name, down):
    """Game key or mouse button, by the server's key names."""
    with _lock:
        if name in MOUSE:
            dev, code = _pointer(), MOUSE[name]
        elif name in KEYS:
            dev, code = _keyboard(), KEYS[name]
        else:
            return
        dev.write(e.EV_KEY, code, 1 if down else 0)
        dev.syn()


def mouse_move(dx, dy):
    with _lock:
        m = _pointer()
        if dx:
            m.write(e.EV_REL, e.REL_X, int(dx))
        if dy:
            m.write(e.EV_REL, e.REL_Y, int(dy))
        m.syn()


def mouse_wheel(dy=0, dx=0):
    """Same units as Windows: 120 = one wheel notch, positive dy = scroll up, positive dx = right."""
    with _lock:
        m = _pointer()
        for i, (amount, notch, hi) in enumerate(((dy, e.REL_WHEEL, "REL_WHEEL_HI_RES"),
                                                 (dx, e.REL_HWHEEL, "REL_HWHEEL_HI_RES"))):
            if not amount:
                continue
            if hasattr(e, hi):
                m.write(e.EV_REL, getattr(e, hi), int(amount))
            _wheel_rest[i] += int(amount)
            whole = int(_wheel_rest[i] / 120)
            if whole:
                _wheel_rest[i] -= whole * 120
                m.write(e.EV_REL, notch, whole)
        m.syn()


def vk_key(name, down):
    code = VK.get(name)
    if code is None:
        return
    with _lock:
        k = _keyboard()
        k.write(e.EV_KEY, code, 1 if down else 0)
        k.syn()


def _tap(k, code, shift):
    if shift:
        k.write(e.EV_KEY, e.KEY_LEFTSHIFT, 1)
    k.write(e.EV_KEY, code, 1); k.syn()
    k.write(e.EV_KEY, code, 0)
    if shift:
        k.write(e.EV_KEY, e.KEY_LEFTSHIFT, 0)
    k.syn()


def type_text(text):
    text = text[:200]
    other = [c for c in text if c != "\n" and c not in _TYPE]
    if other:
        # Letters a US keyboard can't type (é, emoji…): let the desktop's own tool type them.
        tool = shutil.which("xdotool") or shutil.which("wtype") or shutil.which("ydotool")
        if tool:
            args = [tool, "type", "--", text] if "wtype" not in tool else [tool, "--", text]
            try:
                subprocess.run(args, timeout=10, check=False)
            except Exception:
                pass
            return
    with _lock:
        k = _keyboard()
        for ch in text:
            if ch == "\n":
                _tap(k, e.KEY_ENTER, False)
            elif ch in _TYPE:
                _tap(k, *_TYPE[ch])


class LinuxPad:
    """One virtual Xbox 360 controller. Same buttons, sticks and directions as the
    Windows driver gives, so games map it automatically."""
    name = "xbox"

    BUTTONS = {"A": e.BTN_A, "B": e.BTN_B, "X": e.BTN_X, "Y": e.BTN_Y, "LB": e.BTN_TL, "RB": e.BTN_TR,
               "BACK": e.BTN_SELECT, "START": e.BTN_START, "LS": e.BTN_THUMBL, "RS": e.BTN_THUMBR}
    HAT = {"UP": (e.ABS_HAT0Y, -1), "DOWN": (e.ABS_HAT0Y, 1), "LEFT": (e.ABS_HAT0X, -1), "RIGHT": (e.ABS_HAT0X, 1)}

    def __init__(self):
        stick = AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)
        trig = AbsInfo(value=0, min=0, max=255, fuzz=0, flat=0, resolution=0)
        hat = AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)
        caps = {
            e.EV_KEY: sorted(set(self.BUTTONS.values()) | {e.BTN_MODE}),
            e.EV_ABS: [(e.ABS_X, stick), (e.ABS_Y, stick), (e.ABS_RX, stick), (e.ABS_RY, stick),
                       (e.ABS_Z, trig), (e.ABS_RZ, trig), (e.ABS_HAT0X, hat), (e.ABS_HAT0Y, hat)],
        }
        # Vendor/product of a real wired Xbox 360 pad: SDL, Steam and most games know it.
        self.pad = UInput(caps, name="Microsoft X-Box 360 pad", vendor=0x045E, product=0x028E,
                          version=0x110, bustype=e.BUS_USB)
        self.held = set()

    def _hat(self):
        x = ("RIGHT" in self.held) - ("LEFT" in self.held)
        y = ("DOWN" in self.held) - ("UP" in self.held)
        self.pad.write(e.EV_ABS, e.ABS_HAT0X, x)
        self.pad.write(e.EV_ABS, e.ABS_HAT0Y, y)

    def button(self, bid, v):
        if bid == "LT":
            self.pad.write(e.EV_ABS, e.ABS_Z, round(max(0.0, min(1.0, float(v))) * 255))
        elif bid == "RT":
            self.pad.write(e.EV_ABS, e.ABS_RZ, round(max(0.0, min(1.0, float(v))) * 255))
        elif bid in self.HAT:
            (self.held.add if v else self.held.discard)(bid)
            self._hat()
        elif bid in self.BUTTONS:
            self.pad.write(e.EV_KEY, self.BUTTONS[bid], 1 if v else 0)
        else:
            return
        self.pad.syn()

    def stick(self, sid, x, y):
        # Like the Linux Xbox driver: y is negative when pushed up, the same as the phone sends.
        ax, ay = (e.ABS_X, e.ABS_Y) if sid == "L" else (e.ABS_RX, e.ABS_RY)
        self.pad.write(e.EV_ABS, ax, round(x * 32767))
        self.pad.write(e.EV_ABS, ay, round(y * 32767))
        self.pad.syn()

    def reset(self):
        self.held.clear()
        for b in self.BUTTONS.values():
            self.pad.write(e.EV_KEY, b, 0)
        for a in (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY, e.ABS_Z, e.ABS_RZ, e.ABS_HAT0X, e.ABS_HAT0Y):
            self.pad.write(e.EV_ABS, a, 0)
        self.pad.syn()

    def close(self):
        """Unplug this virtual controller."""
        try:
            self.reset()
        except Exception:
            pass
        self.pad.close()
