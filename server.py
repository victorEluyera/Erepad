"""Erepad: use your phone as a game controller for this Windows laptop.

Run:  python server.py            (auto: one Xbox controller per phone if vgamepad works, else keyboard+mouse)
      python server.py --mode keyboard
      python server.py --mode xbox

Then open the printed address on your phone (same Wi-Fi).
"""
import argparse
import contextlib
import asyncio
import ctypes
import functools
import http.server
import json
import mimetypes
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import websockets

HTTP_PORT = 8000
WS_PORT = 8765
HTTPS_PORT = 8443  # secure page + game link on one port: phones need https for motion sensors
VERSION = "1.2.0"
# When packed as Erepad.exe, bundled files live in a temporary folder (sys._MEIPASS).
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
STATIC_DIR = BASE_DIR / "static"

# ---------------------------------------------------------------------------
# Keyboard + mouse mapping (edit these to suit your game).
# ---------------------------------------------------------------------------
BUTTON_KEYS = {
    "A": "SPACE",        # jump / confirm
    "B": "LCTRL",        # crouch / back
    "X": "R",            # reload / use
    "Y": "E",            # interact
    "LB": "Q",
    "RB": "F",
    "LT": "MOUSE_RIGHT",  # aim
    "RT": "MOUSE_LEFT",   # shoot
    "UP": "UP", "DOWN": "DOWN", "LEFT": "LEFT", "RIGHT": "RIGHT",
    "START": "ENTER",
    "BACK": "ESC",
    "LS": "LSHIFT",      # left stick click = sprint
    "RS": "V",
}
LEFT_STICK_KEYS = {"up": "W", "down": "S", "left": "A", "right": "D"}
STICK_THRESHOLD = 0.35
MOUSE_SPEED = 18  # pixels per tick at full right-stick tilt (tick = 1/120 s)

# ---------------------------------------------------------------------------
# Keyboard + mouse output: Windows uses SendInput, Linux uses a virtual device (uinput)
# ---------------------------------------------------------------------------
IS_WIN = sys.platform == "win32"
if IS_WIN:
    from win_input import key, mouse_move, mouse_wheel, vk_key, type_text, VK
else:
    from linux_input import key, mouse_move, mouse_wheel, vk_key, type_text, VK
MOUSE_BTN = {"left": "MOUSE_LEFT", "right": "MOUSE_RIGHT", "middle": "MOUSE_MIDDLE"}


class KeyboardBackend:
    name = "keyboard"

    def __init__(self):
        self.held = set()
        self.right = (0.0, 0.0)
        self._acc = [0.0, 0.0]
        self._wake = threading.Event()
        threading.Thread(target=self._mouse_loop, daemon=True).start()

    def _set(self, k, down):
        if down and k not in self.held:
            self.held.add(k); key(k, True)
        elif not down and k in self.held:
            self.held.discard(k); key(k, False)

    def button(self, bid, v):
        k = BUTTON_KEYS.get(bid)
        if k:
            self._set(k, bool(v))

    def stick(self, sid, x, y):
        if sid == "L":
            t = STICK_THRESHOLD
            self._set(LEFT_STICK_KEYS["up"], y < -t)
            self._set(LEFT_STICK_KEYS["down"], y > t)
            self._set(LEFT_STICK_KEYS["left"], x < -t)
            self._set(LEFT_STICK_KEYS["right"], x > t)
        else:
            self.right = (x, y)
            self._wake.set()

    def _mouse_loop(self):
        idle = lambda v: abs(v[0]) <= 0.08 and abs(v[1]) <= 0.08
        while True:
            if idle(self.right):
                # stick at rest: sleep until it moves (no CPU use while idle)
                self._wake.clear()
                if idle(self.right):
                    self._wake.wait()
                continue
            x, y = self.right
            # squared curve: fine aim near the centre, fast at the edge
            self._acc[0] += x * abs(x) * MOUSE_SPEED
            self._acc[1] += y * abs(y) * MOUSE_SPEED
            dx, dy = int(self._acc[0]), int(self._acc[1])
            if dx or dy:
                self._acc[0] -= dx; self._acc[1] -= dy
                mouse_move(dx, dy)
            time.sleep(1 / 120)

    def reset(self):
        for k in list(self.held):
            self._set(k, False)
        self.right = (0.0, 0.0)


class WindowsPad:
    name = "xbox"

    def __init__(self):
        import vgamepad as vg
        self.pad = vg.VX360Gamepad()
        B = vg.XUSB_BUTTON
        self.map = {
            "A": B.XUSB_GAMEPAD_A, "B": B.XUSB_GAMEPAD_B, "X": B.XUSB_GAMEPAD_X, "Y": B.XUSB_GAMEPAD_Y,
            "LB": B.XUSB_GAMEPAD_LEFT_SHOULDER, "RB": B.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "UP": B.XUSB_GAMEPAD_DPAD_UP, "DOWN": B.XUSB_GAMEPAD_DPAD_DOWN,
            "LEFT": B.XUSB_GAMEPAD_DPAD_LEFT, "RIGHT": B.XUSB_GAMEPAD_DPAD_RIGHT,
            "START": B.XUSB_GAMEPAD_START, "BACK": B.XUSB_GAMEPAD_BACK,
            "LS": B.XUSB_GAMEPAD_LEFT_THUMB, "RS": B.XUSB_GAMEPAD_RIGHT_THUMB,
        }

    def button(self, bid, v):
        if bid == "LT":
            self.pad.left_trigger_float(float(v))
        elif bid == "RT":
            self.pad.right_trigger_float(float(v))
        elif bid in self.map:
            (self.pad.press_button if v else self.pad.release_button)(button=self.map[bid])
        self.pad.update()

    def stick(self, sid, x, y):
        # phone: y down is positive; XInput: y up is positive
        if sid == "L":
            self.pad.left_joystick_float(x_value_float=x, y_value_float=-y)
        else:
            self.pad.right_joystick_float(x_value_float=x, y_value_float=-y)
        self.pad.update()

    def reset(self):
        self.pad.reset()
        self.pad.update()

    def close(self):
        """Unplug this virtual controller."""
        try:
            self.reset()
        except Exception:
            pass
        del self.pad


if not IS_WIN:
    from linux_input import LinuxPad as XboxBackend  # noqa: F811  (Linux: uinput controller)
else:
    XboxBackend = WindowsPad


# ---------------------------------------------------------------------------
# Players: every phone is a player. In Xbox mode each player gets their own
# controller (Windows allows up to 4). In keyboard mode all phones share the keys.
# ---------------------------------------------------------------------------
MAX_PLAYERS = 4
COLORS = ["#3ecf8e", "#4c8dff", "#ef5b5b", "#f2c94c"]
KEEP_SEAT_SECONDS = 60  # a dropped phone keeps its controller this long, so games don't see an unplug


class Player:
    def __init__(self, pid, name, slot, backend):
        self.pid, self.name, self.slot, self.backend = pid, name, slot, backend
        self.sockets = set()
        self.ping = None
        self.addr = ""
        self.gone_at = None
        self._rumble_cb = None  # keep a reference so it is not garbage-collected
        self.mouse_held = set()  # mouse buttons / keys this phone is holding down
        self.keys_held = set()

    def welcome(self, hub):
        return {"mode": hub.mode, "slot": self.slot, "color": COLORS[self.slot - 1], "name": self.name,
                "host": HOSTNAME, "ssid": WIFI.get("ssid"),
                # other ways the phone can reach this laptop if the current one fails
                "addrs": [a["ip"] for a in ADDRS if a["via"] != "Virtual (ignore)"]}


class Hub:
    def __init__(self, mode, loop):
        self.mode = mode
        self.loop = loop
        self.players = {}  # pid -> Player
        self.kb = KeyboardBackend() if mode == "keyboard" else None

    def _free_slot(self):
        used = {p.slot for p in self.players.values()}
        return next((s for s in range(1, MAX_PLAYERS + 1) if s not in used), None)

    async def join(self, pid, name, ws):
        p = self.players.get(pid)
        if p is None:
            slot = self._free_slot()
            if slot is None:  # full: give the seat of whoever has been gone longest
                gone = [q for q in self.players.values() if not q.sockets and q.gone_at]
                if not gone:
                    return None
                self.remove(min(gone, key=lambda q: q.gone_at))
                slot = self._free_slot()
            p = Player(pid, name, slot, self.kb)
            self.players[pid] = p  # hold the seat while the controller is plugged in
            if self.mode == "xbox":
                # Plugging in a virtual controller can take a moment; do it off the main
                # loop so the other phones' heartbeats keep flowing.
                try:
                    p.backend = await asyncio.to_thread(XboxBackend)
                except Exception as e:
                    self.players.pop(pid, None)
                    log(f"Could not add a controller: {e}")
                    return None
                if IS_WIN:
                    self._hook_rumble(p)
            log(f"P{slot} joined: {name} ({ws.remote_address[0]})")
        else:
            if not p.sockets:
                log(f"P{p.slot} back: {name} ({ws.remote_address[0]})")
            p.name = name
        p.gone_at = None
        p.sockets.add(ws)
        p.addr = ws.remote_address[0]
        return p

    def _hook_rumble(self, p):
        last = {"on": False}

        def on_rumble(client, target, large_motor, small_motor, led_number, user_data):
            on = max(large_motor, small_motor) > 12
            if on != last["on"]:
                last["on"] = on
                msg = json.dumps({"rumble": 1 if on else 0})
                for ws in list(p.sockets):
                    asyncio.run_coroutine_threadsafe(ws.send(msg), self.loop)

        p._rumble_cb = on_rumble
        try:
            p.backend.pad.register_notification(callback_function=on_rumble)
        except Exception as e:
            log(f"(rumble to phone unavailable: {e})")

    async def release(self, p):
        """Let go of everything this player is holding."""
        p.backend.reset()
        for b in list(p.mouse_held):
            key(MOUSE_BTN[b], False)
        for k in list(p.keys_held):
            vk_key(k, False)
        p.mouse_held.clear()
        p.keys_held.clear()
        if self.mode == "keyboard":
            # the keys are shared, so the other phones send what they still hold
            await self.broadcast({"resync": 1}, skip=p)

    async def broadcast(self, msg, skip=None):
        data = json.dumps(msg)
        for q in list(self.players.values()):
            if q is skip:
                continue
            for ws in list(q.sockets):
                try:
                    await ws.send(data)
                except Exception:
                    pass

    def remove(self, p):
        self.players.pop(p.pid, None)
        if self.mode == "xbox" and p.backend is not None:
            self.loop.run_in_executor(None, p.backend.close)  # unplug off the main loop
        log(f"P{p.slot} left: {p.name}")

    async def kick(self, slot):
        for p in list(self.players.values()):
            if p.slot == slot:
                for ws in list(p.sockets):
                    try:
                        await ws.send('{"kicked":1}')
                        await ws.close()
                    except Exception:
                        pass
                p.backend.reset()
                self.remove(p)

    async def reaper(self):
        while True:
            await asyncio.sleep(5)
            now = time.time()
            for p in list(self.players.values()):
                if not p.sockets and p.gone_at and now - p.gone_at > KEEP_SEAT_SECONDS:
                    self.remove(p)

    def info(self):
        return {
            "app": "erepad", "name": HOSTNAME, "mode": self.mode, "url": URL,
            "ssid": WIFI.get("ssid"), "signal": WIFI.get("signal"), "band": WIFI.get("band"),
            "max": MAX_PLAYERS,
            "players": [
                {"slot": p.slot, "name": p.name, "color": COLORS[p.slot - 1], "online": bool(p.sockets),
                 "ping": p.ping, "addr": p.addr}
                for p in sorted(self.players.values(), key=lambda q: q.slot)
            ],
            "addrs": ADDRS,
            "secure_port": HTTPS_PORT if SECURE_ON else None,
        }


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def clean_name(s):
    s = re.sub(r"[^\w .'-]", "", str(s or ""))[:16].strip()
    return s or "Player"


# ---------------------------------------------------------------------------
# Network info
# ---------------------------------------------------------------------------
HOSTNAME = socket.gethostname()
WIFI = {}
ADDRS = []  # [{"ip", "via"}] every address phones can reach this laptop on
URL = ""
HUB = None
LOOP = None


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _run(cmd, timeout):
    kw = {"creationflags": 0x08000000} if IS_WIN else {}  # no console window flash on Windows
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw).stdout


def wifi_watch_linux():
    """Linux: Wi-Fi name and signal from NetworkManager, addresses from `ip`."""
    while True:
        try:
            for line in _run(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,FREQ", "dev", "wifi"], 5).splitlines():
                parts = line.replace("\\:", "\0").split(":")
                if parts and parts[0] == "yes" and len(parts) >= 4:
                    ssid = parts[1].replace("\0", ":")
                    freq = parts[3].split()[0] if parts[3] else ""
                    band = ("5 GHz" if freq.startswith("5") else "6 GHz" if freq.startswith("6") else "2.4 GHz") if freq else None
                    WIFI.clear()
                    WIFI.update({"ssid": ssid, "signal": parts[2] + "%", "band": band})
                    break
            else:
                WIFI.clear()
        except Exception:
            pass
        try:
            rows = []
            for line in _run(["ip", "-4", "-o", "addr", "show"], 5).splitlines():
                f = line.split()
                if len(f) >= 4 and f[2] == "inet":
                    ip = f[3].split("/")[0]
                    if not ip.startswith(("127.", "169.254.")):
                        rows.append({"ip": ip, "via": nice_iface(f[1])})
            ADDRS[:] = rows
        except Exception:
            pass
        time.sleep(15)


def wifi_watch():
    """Keep WIFI up to date with the laptop's Wi-Fi name and signal."""
    if not IS_WIN:
        return wifi_watch_linux()
    while True:
        try:
            out = _run(["netsh", "wlan", "show", "interfaces"], 5)
            info = {}
            for line in out.splitlines():
                k, _, v = line.partition(":")
                k, v = k.strip(), v.strip()
                if k == "SSID":
                    info["ssid"] = v
                elif k == "Signal":
                    info["signal"] = v
                elif k == "Band":
                    info["band"] = v
            WIFI.clear()
            WIFI.update(info)
        except Exception:
            pass
        try:
            # every network the laptop is on (Wi-Fi, its own hotspot, USB cable from a phone…)
            ps = ("Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and "
                  "$_.IPAddress -notlike '169.254.*' } | Select-Object IPAddress,InterfaceAlias | ConvertTo-Json -Compress")
            out = _run(["powershell", "-NoProfile", "-Command", ps], 10).strip()
            rows = json.loads(out) if out else []
            rows = [rows] if isinstance(rows, dict) else rows
            ADDRS[:] = [{"ip": r["IPAddress"], "via": nice_iface(r["InterfaceAlias"])} for r in rows]
        except Exception:
            pass
        time.sleep(15)


def nice_iface(alias):
    a = alias.lower()
    if "local area connection*" in a:
        return "Laptop hotspot"
    if "wi-fi" in a or "wlan" in a or "wireless" in a:
        return "Wi-Fi"
    if "ethernet" in a and ("rndis" in a or "usb" in a):
        return "USB cable"
    if "bluetooth" in a:
        return "Bluetooth"
    if not IS_WIN:  # Linux names: wlan0 / wlp2s0, eth0 / enp3s0, usb0, docker0, virbr0…
        if a.startswith(("docker", "veth", "virbr", "br-", "vmnet", "vboxnet", "lxc", "tun", "tap", "zt", "tailscale")):
            return "Virtual (ignore)"
        if a.startswith(("usb", "rndis")) or a.startswith("enx"):
            return "USB cable"
        if a.startswith(("wl", "wlan")):
            return "Wi-Fi"
        if a.startswith(("en", "eth")):
            return "Ethernet"
        if a.startswith(("ap", "uap")):
            return "Laptop hotspot"
        return alias
    if "vethernet" in a or "virtual" in a or "vmware" in a or "virtualbox" in a or "wsl" in a:
        return "Virtual (ignore)"
    return alias


def start_http():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")  # lets phones scan for laptops
            self.send_header("Access-Control-Allow-Private-Network", "true")  # lets the landing page see Erepad is running
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/info":
                return self._json(HUB.info() if HUB else {"app": "erepad"})
            if path == "/qr.svg":
                try:
                    import segno
                    svg = segno.make(URL, error="m").svg_inline(scale=10, border=2, dark="#111318", light="#ffffff")
                except Exception:
                    self.send_error(404)
                    return
                body = svg.encode()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.end_headers()
                self.wfile.write(body)
                return
            if path in ("/", "/index.html"):
                return self._page("index.html")
            if path in ("/host", "/host.html"):
                return self._page("host.html")
            return super().do_GET()

        def _page(self, name):
            # never cached, so phones always get the newest version
            body = (STATIC_DIR / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            # browsers ask first before a website may talk to this laptop
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.end_headers()

        def do_POST(self):
            # only the laptop itself may remove players
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                return self._json({"ok": False}, 403)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if self.path.startswith("/kick") and HUB:
                asyncio.run_coroutine_threadsafe(HUB.kick(int(q.get("slot", ["0"])[0])), LOOP)
                return self._json({"ok": True})
            self._json({"ok": False}, 404)

    handler = functools.partial(Handler, directory=str(STATIC_DIR))
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


SECURE_ON = False


def secure_page(path):
    """What the https port answers to a normal (non game-link) request: the phone page
    and its files. The laptop-only screen (/host, removing players) stays on http://localhost."""
    if path == "/info":
        return 200, "application/json", json.dumps(HUB.info() if HUB else {"app": "erepad"}).encode()
    if path == "/qr.svg":
        try:
            import segno
            return 200, "image/svg+xml", segno.make(URL, error="m").svg_inline(scale=10, border=2).encode()
        except Exception:
            return 404, "text/plain", b"not found"
    if path in ("/", "/index.html"):
        path = "/index.html"
    if path in ("/host", "/host.html"):
        return 404, "text/plain", b"not found"
    f = (STATIC_DIR / path.lstrip("/")).resolve()
    if STATIC_DIR.resolve() not in f.parents or not f.is_file():
        return 404, "text/plain", b"not found"
    ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    if ctype.startswith("text/"):
        ctype += "; charset=utf-8"
    return 200, ctype, f.read_bytes()


def secure_process_request(connection, request):
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None  # the game link itself
    from websockets.datastructures import Headers
    from websockets.http11 import Response
    import http as _http
    code, ctype, body = secure_page(urllib.parse.urlparse(request.path).path)
    headers = Headers([("Content-Type", ctype), ("Content-Length", str(len(body))),
                       ("Cache-Control", "no-store"), ("Connection", "close")])
    return Response(code, _http.HTTPStatus(code).phrase, headers, body)


def secure_context():
    """This laptop's own certificate (made once, then reused). None if anything fails:
    Erepad then simply runs without the secure link."""
    global SECURE_ON
    try:
        import ssl
        import tlscert
        ips = [lan_ip()] + [a["ip"] for a in ADDRS if isinstance(a, dict) and a.get("ip")]
        cert, key = tlscert.ensure(ips)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        SECURE_ON = True
        return ctx
    except Exception as e:
        log(f"Secure link is off ({e}). Tilt and air-mouse controls need it.")
        return None


def xbox_works():
    try:
        XboxBackend().close()
        return True
    except Exception:
        return False


def install_driver():
    """First run on a new PC: install the free ViGEmBus driver that lets Windows see
    virtual Xbox controllers. Windows shows its own installer and asks for permission."""
    if not IS_WIN:
        print("=" * 56)
        print(" Erepad can't make controllers yet: it needs access to")
        print(" /dev/uinput. Run this once, then log out and back in:")
        print("   ./install.sh             (in the Erepad Linux folder)")
        print("=" * 56)
        return False
    try:
        import vgamepad
        arch = "x64" if sys.maxsize > 2**32 else "x86"
        msi = Path(vgamepad.__file__).parent / "win" / "vigem" / "install" / arch / f"ViGEmBusSetup_{arch}.msi"
    except Exception:
        return False
    if not msi.exists():
        return False
    print("=" * 56)
    print(" To act as Xbox controllers, Erepad needs a free driver")
    print(" (ViGEmBus). Its installer is opening now: click Yes / Next.")
    print(" Skip it and Erepad works as keyboard + mouse instead.")
    print("=" * 56)
    try:
        subprocess.run(["msiexec", "/i", str(msi)], check=False)
    except Exception:
        return False
    time.sleep(2)
    return True


def already_running():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", HTTP_PORT)) == 0


async def main(mode, open_browser):
    global HUB, LOOP, URL
    if mode in ("auto", "xbox"):
        ok = xbox_works() or (install_driver() and xbox_works())
        if ok:
            mode = "xbox"
        elif mode == "xbox":
            raise SystemExit("Xbox mode needs the ViGEmBus controller driver." if IS_WIN else
                             "Xbox mode needs access to /dev/uinput (see install.sh).")
        else:
            mode = "keyboard"
            print("Using keyboard + mouse mode (no virtual Xbox controller driver).")

    LOOP = asyncio.get_running_loop()
    HUB = hub = Hub(mode, LOOP)

    async def handle(ws):
        p = None
        try:
            async for raw in ws:
                try:
                    m = json.loads(raw)
                    t = m.get("t")
                    if t == "p":  # heartbeat; the phone also tells us its ping
                        if p and isinstance(m.get("rtt"), (int, float)):
                            p.ping = round(m["rtt"])
                        await ws.send('{"t":"p"}')
                    elif t == "hello":
                        if p is None:
                            p = await hub.join(str(m.get("pid", ""))[:40] or str(id(ws)), clean_name(m.get("name")), ws)
                            if p is None:
                                await ws.send(json.dumps({"full": 1, "max": MAX_PLAYERS}))
                                await ws.close()
                                return
                            await ws.send(json.dumps(p.welcome(hub)))
                    elif p is None:
                        continue
                    elif t == "n":
                        p.name = clean_name(m.get("name"))
                        await ws.send(json.dumps(p.welcome(hub)))
                    elif t == "b":
                        p.backend.button(m["id"], m["v"])
                    elif t == "m":  # mouse move
                        mouse_move(max(-3000, min(3000, int(m["dx"]))), max(-3000, min(3000, int(m["dy"]))))
                    elif t == "mb":  # mouse button
                        b = m["b"]
                        if b in MOUSE_BTN:
                            down = bool(m["v"])
                            if down != (b in p.mouse_held):
                                (p.mouse_held.add if down else p.mouse_held.discard)(b)
                                key(MOUSE_BTN[b], down)
                    elif t == "w":  # scroll wheel
                        mouse_wheel(max(-2400, min(2400, int(m.get("dy", 0)))), max(-2400, min(2400, int(m.get("dx", 0)))))
                    elif t == "kt":  # typed text
                        type_text(str(m["text"]))
                    elif t == "kk":  # special key: tap, or hold with v=1 / v=0
                        k = str(m["k"])
                        if k in VK:
                            if "v" not in m:
                                vk_key(k, True); vk_key(k, False)
                            elif m["v"] and k not in p.keys_held:
                                p.keys_held.add(k); vk_key(k, True)
                            elif not m["v"] and k in p.keys_held:
                                p.keys_held.discard(k); vk_key(k, False)
                    elif t == "r":
                        await hub.release(p)
                    elif t == "s":
                        p.backend.stick(m["id"], max(-1.0, min(1.0, float(m["x"]))), max(-1.0, min(1.0, float(m["y"]))))
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
        except websockets.ConnectionClosed:
            pass  # the phone closed this link (it may already be on a fresh one)
        finally:
            if p is not None and ws in p.sockets:
                p.sockets.discard(ws)
                if not p.sockets:  # phone dropped: let go of its buttons, keep its seat for a while
                    p.gone_at = time.time()
                    await hub.release(p)
                    log(f"P{p.slot} dropped: {p.name} (seat kept {KEEP_SEAT_SECONDS}s)")

    threading.Thread(target=wifi_watch, daemon=True).start()
    URL = f"http://{lan_ip()}:{HTTP_PORT}"
    start_http()
    LOOP.create_task(hub.reaper())
    print("=" * 56)
    print(f" Erepad running in {mode.upper()} mode  (up to {MAX_PLAYERS} phones)")
    print(f" On your phones (same Wi-Fi) open:  {URL}")
    print(f" Laptop screen with QR code:        http://localhost:{HTTP_PORT}/host")
    tls = secure_context()
    if tls:
        print(f" Secure link (for tilt controls):   https://{lan_ip()}:{HTTPS_PORT}")
    print(" Press Ctrl+C here to stop.")
    print("=" * 56)
    if open_browser:
        webbrowser.open(f"http://localhost:{HTTP_PORT}/host")
    # Generous built-in ping: the phone runs its own faster heartbeat, so this only
    # cleans up links that are truly gone.
    async with contextlib.AsyncExitStack() as stack:
        await stack.enter_async_context(
            websockets.serve(handle, "0.0.0.0", WS_PORT, compression=None, ping_interval=10, ping_timeout=30))
        if tls:
            # same game link over https/wss, plus the phone page, on one port
            await stack.enter_async_context(
                websockets.serve(handle, "0.0.0.0", HTTPS_PORT, ssl=tls, compression=None, ping_interval=10,
                                 ping_timeout=30, process_request=secure_process_request))
        await asyncio.Future()


def harden_process():
    """Avoid the two common Windows causes of the pad 'freezing'."""
    if not IS_WIN:
        return
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # 1) Quick Edit: clicking inside the console window pauses the whole program
    #    until you press a key. Turn it off for this window.
    h = k32.GetStdHandle(-10)  # STD_INPUT_HANDLE
    mode = ctypes.c_ulong()
    if k32.GetConsoleMode(h, ctypes.byref(mode)):
        ENABLE_QUICK_EDIT, ENABLE_EXTENDED_FLAGS = 0x40, 0x80
        k32.SetConsoleMode(h, (mode.value & ~ENABLE_QUICK_EDIT) | ENABLE_EXTENDED_FLAGS)
    # 2) A heavy game can starve a normal-priority helper. Ask for a little more CPU priority.
    ABOVE_NORMAL_PRIORITY_CLASS = 0x8000
    k32.SetPriorityClass(k32.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS)


if __name__ == "__main__":
    harden_process()
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["auto", "keyboard", "xbox"], default="auto")
    ap.add_argument("--no-browser", action="store_true", help="don't open the laptop screen")
    ap.add_argument("--uninstall", action="store_true", help="remove Erepad from this computer")
    ap.add_argument("link", nargs="?", help="erepad:// link from the landing page")
    args = ap.parse_args()
    if IS_WIN:
        import installer
        if args.uninstall:
            installer.uninstall()
            sys.exit(0)
        # Downloaded copy: install it, start the installed copy, and quit this one.
        passthrough = [a for a in sys.argv[1:] if not a.lower().startswith("erepad:")]
        if installer.install_and_launch(VERSION, passthrough):
            time.sleep(2)
            sys.exit(0)
    elif args.uninstall:
        sys.exit("On Linux, run ./uninstall.sh in the Erepad folder.")
    if already_running():
        print("Erepad is already running on this laptop. Opening its screen…")
        webbrowser.open(f"http://localhost:{HTTP_PORT}/host")
        time.sleep(3)
        sys.exit(0)
    try:
        asyncio.run(main(args.mode, not args.no_browser))
    except KeyboardInterrupt:
        pass
