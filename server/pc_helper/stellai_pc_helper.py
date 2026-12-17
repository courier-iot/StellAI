#!/usr/bin/env python3
"""StellAI PC helper: lets Stella use the programs on this computer (0.64).

It runs under your own login and connects out to your StellAI server, so nothing on this computer listens for
connections. Stella sends one small step at a time (open a program, read a window, press a button, type, look at a
window); this program carries it out and answers.

What it does by itself, whatever the server says:
  - A sign is on the screen the whole time she's using the computer, with a STOP button. No sign, no control.
  - STOP (the sign, the web chat, pushing the mouse into the top left corner, or `--stop`) ends everything until a
    person sitting here, or the owner in the web chat, lets her continue.
  - Password managers, sign-in and permission prompts, and StellAI's own windows (where requests are approved) are off
    limits: not shown, not read, not pressed. You can add more words in Settings → Computers.
  - Password boxes are never read or filled in.
  - Commands, typing into a terminal, deleting, and buttons that send, buy, install or delete need your OK. The helper
    decides that from what's really under the pointer, and the OK counts for that exact step only.
  - Files: only your home folder, without hidden folders; nothing is overwritten; deleting means the trash.

Windows: the packaged StellAI-PC-Helper.exe. Linux: Python 3 with python3-gi, gir1.2-atspi-2.0 (reading buttons by
name), python3-tk (the sign) and python3-pil (smaller pictures); an X11 session (Linux Mint's default).

    stellai_pc_helper.py --pair http://SERVER:8092 CODE [--name "Mint PC"]
    stellai_pc_helper.py                (run; started at login after pairing)
    stellai_pc_helper.py --stop | --resume | --status | --check | --remove
"""
import argparse
import base64
import ctypes
import ctypes.util
import hashlib
import io
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib

VERSION = "1.0.1"
WINDOWS = os.name == "nt"
HOME = os.path.realpath(os.path.expanduser("~"))
DATA = os.environ.get("STELLAI_PC_DIR") or (
    os.path.join(os.environ.get("LOCALAPPDATA", HOME), "StellAI-PC") if WINDOWS else
    os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"), "stellai-pc"))
NO_WINDOW = 0x08000000 if WINDOWS else 0
MAX_TEXT = 20_000
MAX_ELEMENTS = 160
TOKEN_SECONDS = 1800

# ---- what's off limits, and what needs an OK --------------------------------------------------------------------------
BLOCKED_APPS = re.compile(
    r"keepass|bitwarden|1password|lastpass|dashlane|enpass|proton.?pass|nordpass|seahorse|kwallet|gnome-keyring|"
    r"polkit|pinentry|gksu|kdesu|lxqt-sudo|ssh-askpass|consent\.exe|credentialui|logonui|lockapp|stellai|"
    r"cinnamon-screensaver|gnome-screensaver|swaylock|i3lock", re.I)
BLOCKED_TITLES = re.compile(
    r"stellai|authentication (is )?required|authenticate$|user account control|windows security|"
    r"unlock (keyring|login)|keepass|bitwarden|1password|lastpass|password manager|passwords? (and autofill|vault)", re.I)
TERMINALS = re.compile(
    r"terminal|konsole|xterm|alacritty|kitty|tilix|terminator|guake|wezterm|\burxvt|\bst\b|powershell|pwsh|cmd\.exe|"
    r"windowsterminal|wt\.exe|conhost|mintty|putty|warp|hyper", re.I)
SENDERS = re.compile(
    r"thunderbird|evolution|geary|outlook|mailspring|signal|telegram|discord|slack|teams|whatsapp|element|fractal|"
    r"hexchat|pidgin|zoom|skype", re.I)
RISKY_NAMES = re.compile(
    r"\b(delete|remove|erase|format|wipe|empty (the )?(trash|bin)|discard|don'?t save|reset|factory|uninstall|install|"
    r"send|submit|post|publish|share|upload|reply|forward|buy|purchase|pay|order|checkout|subscribe|donate|transfer|"
    r"sign|accept|agree|authori[sz]e|allow|grant|approve|confirm|shut ?down|restart|reboot|log ?out|"
    r"turn off|disable|overwrite|replace|merge|deploy|commit|push|"
    # the same for the other languages StellAI speaks (the most important ones)
    r"enviar|eliminar|borrar|comprar|pagar|instalar|desinstalar|publicar|aceptar|aceitar|confirmar|excluir|apagar|"
    r"envoyer|supprimer|effacer|acheter|payer|installer|désinstaller|publier|accepter|confirmer|"
    r"senden|löschen|entfernen|kaufen|bezahlen|bestellen|installieren|deinstallieren|veröffentlichen|akzeptieren|bestätigen)\b|"
    r"送信|削除|購入|支払|注文|インストール|公開|同意|承認|发送|删除|购买|支付|付款|安装|卸载|发布|同意|确认", re.I)
RISKY_KEYS = re.compile(r"^(shift\+delete|delete|ctrl\+shift\+delete|alt\+f4|ctrl\+alt\+.*|ctrl\+enter|win\+r|super.*|"
                        r"win(\+.*)?|alt\+f2|shift\+insert)$")
EXECUTABLES = re.compile(r"\.(exe|bat|cmd|com|msi|ps1|vbs|js|jse|wsf|scr|reg|lnk|desktop|sh|run|appimage|jar|py|deb|rpm|hta|cpl)$", re.I)


class Refused(Exception):
    """She may not do that (the message says why, in plain words)."""


class NeedsOk(Exception):
    """A person has to allow this exact step first."""

    def __init__(self, title, detail=""):
        super().__init__(title)
        self.title, self.detail = title, detail


# ---- settings ------------------------------------------------------------------------------------------------------------
def conf_path(name="config.json"):
    return os.path.join(DATA, name)


def load_conf():
    try:
        with open(conf_path(), encoding="utf-8") as f:
            c = json.load(f)
            return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def save_conf(c):
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    tmp = conf_path() + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1)
    os.replace(tmp, conf_path())


def log(text):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(text)
    try:
        os.makedirs(DATA, mode=0o700, exist_ok=True)
        p = conf_path("helper.log")
        if os.path.exists(p) and os.path.getsize(p) > 500_000:
            os.replace(p, p + ".1")
        with open(p, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if sys.stdout:
        try:
            print(line, flush=True)
        except (OSError, ValueError):
            pass


# ---- pictures: PNG without any extra package, smaller JPEG when Pillow is there --------------------------------------------
def encode_picture(w, h, rgb, max_side=1600):
    """(bytes, mime, width, height) from raw RGB."""
    try:
        from PIL import Image
        im = Image.frombytes("RGB", (w, h), bytes(rgb))
        if max(w, h) > max_side:
            k = max_side / max(w, h)
            im = im.resize((max(1, round(w * k)), max(1, round(h * k))))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
        return out.getvalue(), "image/jpeg", im.width, im.height
    except ImportError:
        pass
    step = w * 3
    raw = b"".join(b"\0" + bytes(rgb[y * step:(y + 1) * step]) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    return png, "image/png", w, h


def overlaps(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


# ==== Linux (X11) ===========================================================================================================
class X11Desktop:
    """Windows, mouse, keyboard and pictures straight through Xlib and XTest (both are part of every X11 desktop), and
    the accessibility layer (AT-SPI) for reading and pressing things by name."""
    MODS = {"ctrl": 0xFFE3, "control": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9, "super": 0xFFEB, "win": 0xFFEB, "meta": 0xFFEB}
    KEYS = {"enter": 0xFF0D, "return": 0xFF0D, "tab": 0xFF09, "escape": 0xFF1B, "esc": 0xFF1B, "backspace": 0xFF08,
            "delete": 0xFFFF, "home": 0xFF50, "end": 0xFF57, "pageup": 0xFF55, "pagedown": 0xFF56, "left": 0xFF51,
            "up": 0xFF52, "right": 0xFF53, "down": 0xFF54, "space": 0x20, "insert": 0xFF63, "menu": 0xFF67,
            "plus": 0x2B, "minus": 0x2D, **{f"f{i}": 0xFFBD + i for i in range(1, 13)}}

    def __init__(self):
        if not os.environ.get("DISPLAY"):
            raise RuntimeError("there's no desktop session here (no DISPLAY)")
        x = self.x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        try:
            t = self.t = ctypes.CDLL(ctypes.util.find_library("Xtst") or "libXtst.so.6")
        except OSError:
            raise RuntimeError("libXtst is missing (install libxtst6)")
        P, U, I, S = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_char_p
        self.P, self.U = P, U

        def sig(lib, name, res, *args):
            f = getattr(lib, name)
            f.restype, f.argtypes = res, list(args)
        PU, PI, PUI = ctypes.POINTER(U), ctypes.POINTER(I), ctypes.POINTER(ctypes.c_uint)
        sig(x, "XInitThreads", I)
        sig(x, "XOpenDisplay", P, S)
        sig(x, "XDefaultRootWindow", U, P)
        sig(x, "XInternAtom", U, P, S, I)
        sig(x, "XGetWindowProperty", I, P, U, U, ctypes.c_long, ctypes.c_long, I, U, PU, PI, PU, PU, ctypes.POINTER(P))
        sig(x, "XFree", I, P)
        sig(x, "XQueryTree", I, P, U, PU, PU, ctypes.POINTER(PU), PUI)
        sig(x, "XGetGeometry", I, P, U, PU, PI, PI, PUI, PUI, PUI, PUI)
        sig(x, "XTranslateCoordinates", I, P, U, U, I, I, PI, PI, PU)
        sig(x, "XFetchName", I, P, U, ctypes.POINTER(P))
        sig(x, "XQueryPointer", I, P, U, PU, PU, PI, PI, PI, PI, PUI)
        sig(x, "XGetInputFocus", I, P, PU, PI)
        sig(x, "XSetInputFocus", I, P, U, I, U)
        sig(x, "XRaiseWindow", I, P, U)
        sig(x, "XMapRaised", I, P, U)
        sig(x, "XKillClient", I, P, U)
        sig(x, "XSendEvent", I, P, U, I, ctypes.c_long, P)
        sig(x, "XSync", I, P, I)
        sig(x, "XKeysymToKeycode", ctypes.c_ubyte, P, U)
        sig(x, "XkbKeycodeToKeysym", U, P, ctypes.c_ubyte, I, I)
        sig(x, "XDisplayKeycodes", I, P, PI, PI)
        sig(x, "XChangeKeyboardMapping", I, P, I, I, PU, I)
        sig(x, "XGetKeyboardMapping", PU, P, ctypes.c_ubyte, I, PI)
        sig(x, "XGetImage", P, P, U, I, I, ctypes.c_uint, ctypes.c_uint, U, I)
        sig(x, "XDestroyImage", I, P)
        sig(x, "XGetWindowAttributes", I, P, U, P)
        sig(t, "XTestFakeKeyEvent", I, P, ctypes.c_uint, I, U)
        sig(t, "XTestFakeButtonEvent", I, P, ctypes.c_uint, I, U)
        sig(t, "XTestFakeMotionEvent", I, P, I, I, I, U)
        # A window can vanish between two calls: X's own handler would end this program, so errors are ignored here
        self._err = ctypes.CFUNCTYPE(I, P, P)(lambda d, e: 0)
        x.XSetErrorHandler(self._err)
        x.XInitThreads()
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise RuntimeError("can't open the desktop (DISPLAY " + os.environ["DISPLAY"] + ")")
        self.root = x.XDefaultRootWindow(self.d)
        self.atoms = {}
        self.a11y = None
        self.a11y_error = ""
        try:
            self.a11y = AtspiReader()
        except Exception as e:   # noqa: BLE001 - reading by name is a bonus; everything else works without it
            self.a11y_error = str(e) or type(e).__name__
        self.wayland = bool(os.environ.get("WAYLAND_DISPLAY"))

    def caps(self):
        return {"read": bool(self.a11y), "read_error": self.a11y_error, "input": not self.wayland,
                "picture": not self.wayland,
                "note": "This is a Wayland session: programs there can't be seen or controlled from outside. Choose the X11 "
                        "session when you sign in." if self.wayland else ""}

    # ---- properties
    def atom(self, name):
        if name not in self.atoms:
            self.atoms[name] = self.x.XInternAtom(self.d, name.encode(), 0)
        return self.atoms[name]

    def prop(self, win, name):
        """A window property: a list of numbers, or bytes; None when it isn't set."""
        U = self.U
        kind, fmt, n, after, data = U(), ctypes.c_int(), U(), U(), self.P()
        if self.x.XGetWindowProperty(self.d, win, self.atom(name), 0, 4096, 0, 0, ctypes.byref(kind), ctypes.byref(fmt),
                                     ctypes.byref(n), ctypes.byref(after), ctypes.byref(data)) or not data:
            return None
        try:
            if fmt.value == 32:
                return list(ctypes.cast(data, ctypes.POINTER(U))[:n.value])
            return ctypes.string_at(data, n.value)
        finally:
            self.x.XFree(data)

    def children(self, win):
        U = self.U
        r, p, kids, n = U(), U(), ctypes.POINTER(U)(), ctypes.c_uint()
        if not self.x.XQueryTree(self.d, win, ctypes.byref(r), ctypes.byref(p), ctypes.byref(kids), ctypes.byref(n)):
            return []
        out = list(kids[:n.value]) if n.value else []
        if kids:
            self.x.XFree(ctypes.cast(kids, self.P))
        return out

    def parent(self, win):
        U = self.U
        r, p, kids, n = U(), U(), ctypes.POINTER(U)(), ctypes.c_uint()
        if not self.x.XQueryTree(self.d, win, ctypes.byref(r), ctypes.byref(p), ctypes.byref(kids), ctypes.byref(n)):
            return 0
        if kids:
            self.x.XFree(ctypes.cast(kids, self.P))
        return p.value

    def rect(self, win):
        U, I, C = self.U, ctypes.c_int, ctypes.c_uint
        r, x, y, w, h, b, dep = U(), I(), I(), C(), C(), C(), C()
        if not self.x.XGetGeometry(self.d, win, ctypes.byref(r), ctypes.byref(x), ctypes.byref(y), ctypes.byref(w),
                                   ctypes.byref(h), ctypes.byref(b), ctypes.byref(dep)):
            return None
        child = U()
        self.x.XTranslateCoordinates(self.d, win, self.root, 0, 0, ctypes.byref(x), ctypes.byref(y), ctypes.byref(child))
        return [x.value, y.value, w.value, h.value]

    def viewable(self, win):
        buf = (ctypes.c_byte * 256)()
        if not self.x.XGetWindowAttributes(self.d, win, ctypes.cast(buf, self.P)):
            return False
        return struct.unpack_from("i", bytes(buf), 92)[0] == 2        # XWindowAttributes.map_state (64-bit) == IsViewable

    def title(self, win):
        t = self.prop(win, "_NET_WM_NAME") or self.prop(win, "WM_NAME")
        return t.decode("utf-8", "replace").strip("\0") if isinstance(t, bytes) else ""

    def app_of(self, win):
        """(program name, process id)"""
        pid = (self.prop(win, "_NET_WM_PID") or [0])
        pid = int(pid[0]) if isinstance(pid, list) and pid else 0
        cls = self.prop(win, "WM_CLASS")
        name = cls.decode("utf-8", "replace").split("\0")[-2 if cls.endswith(b"\0") else -1] if isinstance(cls, bytes) and cls else ""
        if not name and pid:
            try:
                with open(f"/proc/{pid}/comm") as f:
                    name = f.read().strip()
            except OSError:
                pass
        return (name or "program").lower(), pid

    def _info(self, win):
        app, pid = self.app_of(win)
        return {"id": int(win), "title": self.title(win), "app": app, "pid": pid, "rect": self.rect(win) or [0, 0, 0, 0]}

    def windows(self):
        """Open windows, the front one first."""
        ids = self.prop(self.root, "_NET_CLIENT_LIST_STACKING") or self.prop(self.root, "_NET_CLIENT_LIST")
        if not isinstance(ids, list):                          # no window manager: the top-level windows themselves
            ids = [w for w in self.children(self.root) if self.viewable(w) and (self.title(w) or self.prop(w, "WM_CLASS"))]
        out = []
        for w in reversed(ids):
            types = self.prop(w, "_NET_WM_WINDOW_TYPE") or []
            if isinstance(types, list) and {self.atom("_NET_WM_WINDOW_TYPE_DESKTOP"), self.atom("_NET_WM_WINDOW_TYPE_DOCK")} & set(types):
                continue
            state = self.prop(w, "_NET_WM_STATE") or []
            i = self._info(w)
            if i["rect"][2] > 1:
                i["minimized"] = isinstance(state, list) and self.atom("_NET_WM_STATE_HIDDEN") in state
                out.append(i)
        act = self._active_id()
        out.sort(key=lambda i: i["id"] != act)
        return out

    def _top(self, win):
        """The client window a (sub)window belongs to."""
        ids = self.prop(self.root, "_NET_CLIENT_LIST")
        seen = 0
        while win and win != self.root and seen < 30:
            if (isinstance(ids, list) and win in ids) or (not isinstance(ids, list) and self.parent(win) == self.root):
                return win
            up = self.parent(win)
            if up == self.root and isinstance(ids, list):      # a window manager's frame: the client is inside it
                stack = [win]
                while stack:
                    c = stack.pop()
                    if c in ids:
                        return c
                    stack += self.children(c)
                return win
            win, seen = up, seen + 1
        return 0

    def _active_id(self):
        a = self.prop(self.root, "_NET_ACTIVE_WINDOW")
        if isinstance(a, list) and a and a[0]:
            return int(a[0])
        f, r = self.U(), ctypes.c_int()
        self.x.XGetInputFocus(self.d, ctypes.byref(f), ctypes.byref(r))
        return int(self._top(f.value)) if f.value > 1 else 0

    def active(self):
        w = self._active_id()
        return self._info(w) if w else None

    def window_at(self, x, y):
        child, win = self.U(), self.root
        a, b = ctypes.c_int(), ctypes.c_int()
        self.x.XTranslateCoordinates(self.d, self.root, self.root, int(x), int(y), ctypes.byref(a), ctypes.byref(b), ctypes.byref(child))
        if not child.value:
            return None
        win = self._top(child.value) or child.value
        return self._info(win)

    def _client_message(self, win, kind, *data):
        ev = (ctypes.c_long * 24)()
        ctypes.memset(ev, 0, ctypes.sizeof(ev))
        raw = struct.pack("i4xQi4xQQQi4x5q", 33, 0, 1, self.d, win, self.atom(kind), 32, *(list(data) + [0] * 5)[:5])
        ctypes.memmove(ev, raw, len(raw))
        self.x.XSendEvent(self.d, self.root, 0, 0x180000, ctypes.cast(ev, self.P))
        self.x.XSync(self.d, 0)

    def focus(self, win):
        if self.prop(self.root, "_NET_SUPPORTED") is not None:
            self._client_message(win, "_NET_ACTIVE_WINDOW", 2, 0, 0)
        else:
            self.x.XMapRaised(self.d, win)
            self.x.XSetInputFocus(self.d, win, 1, 0)
        self.x.XSync(self.d, 0)
        for _ in range(20):
            if self._active_id() == win:
                return True
            time.sleep(0.05)
        return False

    def close(self, win):
        self._client_message(win, "_NET_CLOSE_WINDOW", 0, 2) if self.prop(self.root, "_NET_SUPPORTED") is not None else \
            self._delete_window(win)

    def _delete_window(self, win):
        ev = (ctypes.c_long * 24)()
        raw = struct.pack("i4xQi4xQQQi4x5q", 33, 0, 1, self.d, win, self.atom("WM_PROTOCOLS"), 32,
                          self.atom("WM_DELETE_WINDOW"), 0, 0, 0, 0)
        ctypes.memmove(ev, raw, len(raw))
        self.x.XSendEvent(self.d, win, 0, 0, ctypes.cast(ev, self.P))
        self.x.XSync(self.d, 0)

    # ---- pictures
    def picture(self, rect):
        sx, sy, sw, sh = self.rect(self.root)
        x, y = max(0, rect[0]), max(0, rect[1])
        w, h = min(rect[0] + rect[2], sw) - x, min(rect[1] + rect[3], sh) - y
        if w < 2 or h < 2:
            raise Refused("that window isn't on the screen")
        img = self.x.XGetImage(self.d, self.root, x, y, w, h, 0xFFFFFFFF, 2)
        if not img:
            raise Refused("couldn't take a picture of the screen")
        try:
            # XImage (64-bit): width, height, xoffset, format; char *data; byte_order … bits_per_pixel
            head = ctypes.string_at(img, 64)
            iw, ih = struct.unpack_from("ii", head, 0)
            data = struct.unpack_from("Q", head, 16)[0]
            stride, bpp = struct.unpack_from("ii", head, 44)
            if bpp != 32:
                raise Refused("this screen's colour depth isn't supported")
            raw = ctypes.string_at(data, stride * ih)
        finally:
            self.x.XDestroyImage(img)
        if stride != iw * 4:
            raw = b"".join(raw[r * stride:r * stride + iw * 4] for r in range(ih))
        rgb = bytearray(iw * ih * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
        return iw, ih, rgb, [x, y, iw, ih]

    def screen(self):
        return self.rect(self.root)

    # ---- mouse and keyboard
    def pointer(self):
        U, I = self.U, ctypes.c_int
        r, c, x, y, a, b, m = U(), U(), I(), I(), I(), I(), ctypes.c_uint()
        self.x.XQueryPointer(self.d, self.root, ctypes.byref(r), ctypes.byref(c), ctypes.byref(x), ctypes.byref(y),
                             ctypes.byref(a), ctypes.byref(b), ctypes.byref(m))
        return x.value, y.value

    def move(self, x, y):
        self.t.XTestFakeMotionEvent(self.d, -1, int(x), int(y), 0)
        self.x.XSync(self.d, 0)

    def click(self, x, y, button="left", double=False):
        b = {"left": 1, "middle": 2, "right": 3}[button]
        self.move(x, y)
        time.sleep(0.04)
        for _ in range(2 if double else 1):
            self.t.XTestFakeButtonEvent(self.d, b, 1, 0)
            self.t.XTestFakeButtonEvent(self.d, b, 0, 0)
            self.x.XSync(self.d, 0)
            time.sleep(0.06)

    def scroll(self, x, y, steps):
        self.move(x, y)
        for _ in range(min(50, abs(steps))):
            b = 4 if steps > 0 else 5
            self.t.XTestFakeButtonEvent(self.d, b, 1, 0)
            self.t.XTestFakeButtonEvent(self.d, b, 0, 0)
        self.x.XSync(self.d, 0)

    def _key(self, code, down):
        self.t.XTestFakeKeyEvent(self.d, code, 1 if down else 0, 0)

    def keys(self, combo):
        parts = combo.lower().split("+")
        mods, key = parts[:-1], parts[-1]
        sym = self.KEYS.get(key) or (ord(key) if len(key) == 1 else 0)
        if not sym or any(m not in self.MODS for m in mods):
            raise Refused(f"I don't know the key {combo}")
        codes = [self.x.XKeysymToKeycode(self.d, self.MODS[m]) for m in mods]
        code = self.x.XKeysymToKeycode(self.d, sym)
        if not code:
            raise Refused(f"this keyboard has no {combo}")
        if len(key) == 1 and self.x.XkbKeycodeToKeysym(self.d, code, 0, 0) != sym and "shift" not in mods:
            codes.append(self.x.XKeysymToKeycode(self.d, self.MODS["shift"]))
        for c in codes:
            self._key(c, True)
        self._key(code, True)
        self._key(code, False)
        for c in reversed(codes):
            self._key(c, False)
        self.x.XSync(self.d, 0)
        time.sleep(0.03)

    KEY_PAUSE = 0.4         # how long programs get to notice that a key changed, or to read what was typed

    def type(self, text, stopped):
        lo, hi, per = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        self.x.XDisplayKeycodes(self.d, ctypes.byref(lo), ctypes.byref(hi))
        spare = []
        m = self.x.XGetKeyboardMapping(self.d, lo.value, hi.value - lo.value + 1, ctypes.byref(per))
        for c in range(hi.value, lo.value - 1, -1):            # keys this keyboard doesn't use, lent to other letters (é, €, 字)
            row = (c - lo.value) * per.value
            if not any(m[row + i] for i in range(per.value)):
                spare.append(c)
        self.x.XFree(ctypes.cast(m, self.P))
        shift = self.x.XKeysymToKeycode(self.d, self.MODS["shift"])

        def symbol(ch):
            return ord(ch) if ord(ch) < 0x100 else 0x01000000 | ord(ch)

        def own_key(sym):                                      # (key, shift or not) on this keyboard, or None
            code = self.x.XKeysymToKeycode(self.d, sym)
            level = next((lv for lv in (0, 1) if code and self.x.XkbKeycodeToKeysym(self.d, code, 0, lv) == sym), None)
            return None if level is None or code in spare else (code, level)
        lent = {}

        def lend(rest):
            """Lends spare keys to the next letters that need one, all at once. A program looks a key up when it gets
            round to it, which can be a good moment after it was pressed: a key only changes hands after a pause."""
            if lent:
                time.sleep(self.KEY_PAUSE)
            lent.clear()
            for ch in rest:
                sym = symbol(ch)
                if ch in "\n\t" or sym in lent or own_key(sym):
                    continue
                if len(lent) == len(spare):
                    break
                lent[sym] = spare[len(lent)]
            for sym, code in lent.items():
                self.x.XChangeKeyboardMapping(self.d, code, 2, (self.U * 2)(sym, sym), 1)
            self.x.XSync(self.d, 0)
            time.sleep(self.KEY_PAUSE)
        used = False
        try:
            for i, ch in enumerate(text):
                if stopped():
                    raise Refused("stopped")
                if ch in "\n\t":
                    self.keys("enter" if ch == "\n" else "tab")
                    continue
                sym = symbol(ch)
                key = (lent[sym], 0) if sym in lent else own_key(sym)
                if key is None:
                    if not spare:
                        raise Refused(f"can't type {ch!r} on this keyboard")
                    used = True
                    lend(text[i:])
                    key = (lent[sym], 0)
                code, level = key
                if level:
                    self._key(shift, True)
                self._key(code, True)
                self._key(code, False)
                if level:
                    self._key(shift, False)
                self.x.XSync(self.d, 0)
                time.sleep(0.008)
        finally:
            if used:
                time.sleep(self.KEY_PAUSE)
                for code in spare:
                    self.x.XChangeKeyboardMapping(self.d, code, 2, (self.U * 2)(0, 0), 1)
                self.x.XSync(self.d, 0)

    # ---- things by name
    def elements(self, win):
        if not self.a11y:
            return None
        return self.a11y.elements(win)

    def focused(self):
        return self.a11y.focused(self.active()) if self.a11y else None

    # ---- programs
    def programs(self):
        out, seen = [], set()
        dirs = [os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local/share")] + \
            (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") + \
            ["/var/lib/flatpak/exports/share", os.path.join(HOME, ".local/share/flatpak/exports/share"), "/var/lib/snapd/desktop"]
        for d in dirs:
            folder = os.path.join(d, "applications")
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for n in names:
                if not n.endswith(".desktop") or n in seen:
                    continue
                seen.add(n)
                e = self._desktop_file(os.path.join(folder, n))
                if e:
                    out.append(e)
        return sorted(out, key=lambda e: e["name"].lower())

    @staticmethod
    def _desktop_file(path):
        vals, here = {}, False
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        here = line == "[Desktop Entry]"
                    elif here and "=" in line and not line.startswith("#"):
                        k, _, v = line.partition("=")
                        vals.setdefault(k.strip(), v.strip())
        except OSError:
            return None
        if vals.get("Type", "Application") != "Application" or vals.get("NoDisplay") == "true" or vals.get("Hidden") == "true" \
                or not vals.get("Exec") or not vals.get("Name"):
            return None
        return {"name": vals["Name"], "id": os.path.basename(path)[:-8], "exec": vals["Exec"],
                "about": (vals.get("GenericName") or vals.get("Comment") or "")[:80],
                "terminal": vals.get("Terminal") == "true", "class": vals.get("StartupWMClass", "")}

    def launch(self, entry, arg=""):
        import shlex
        parts = []
        for p in shlex.split(entry["exec"]):
            if p in ("%f", "%F", "%u", "%U"):
                if arg:
                    parts.append(arg)
            elif p in ("%i", "%c", "%k"):
                continue
            else:
                parts.append(re.sub(r"%[a-zA-Z]", "", p).replace("%%", "%"))
        subprocess.Popen(parts, cwd=HOME, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)

    def open_path(self, target):
        exe = shutil.which("xdg-open")
        if not exe:
            raise Refused("xdg-open isn't installed (xdg-utils)")
        subprocess.Popen([exe, target], cwd=HOME, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)

    def trash(self, path):
        exe = shutil.which("gio")
        if not exe:
            raise Refused("the trash isn't available here (gio is missing), so nothing is deleted")
        p = subprocess.run([exe, "trash", "--", path], capture_output=True, text=True, timeout=60)
        if p.returncode:
            raise Refused("couldn't move it to the trash: " + p.stderr.strip()[:200])

    def shell(self, command):
        return ["bash", "-c", command]


class AtspiReader:
    """Linux's accessibility layer: every button, box and menu of a window, by name."""
    ROLES = {"push button": "button", "toggle button": "toggle", "check box": "checkbox", "radio button": "radio",
             "text": "text box", "entry": "text box", "password text": "password box", "menu": "menu", "menu item": "menu item",
             "check menu item": "menu item", "radio menu item": "menu item", "link": "link", "page tab": "tab",
             "combo box": "dropdown", "list item": "list item", "table cell": "cell", "tree item": "list item",
             "spin button": "number box", "slider": "slider", "label": "text", "heading": "heading", "paragraph": "text",
             "document web": "page", "terminal": "terminal", "icon": "icon", "static": "text", "button": "button"}

    def __init__(self):
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        self.A = Atspi
        Atspi.init()
        try:
            Atspi.set_timeout(1500, 4000)            # a program that hangs doesn't hang her
        except (AttributeError, TypeError):
            pass

    def _frame(self, win):
        desk, best = self.A.get_desktop(0), None
        for i in range(desk.get_child_count()):
            app = desk.get_child_at_index(i)
            if not app:
                continue
            try:
                if win["pid"] and app.get_process_id() != win["pid"]:
                    continue
                for j in range(app.get_child_count()):
                    fr = app.get_child_at_index(j)
                    if fr and (fr.get_name() or "") == win["title"]:
                        return fr
                    if fr and win["pid"] and best is None:
                        best = fr
            except Exception:   # noqa: BLE001 - a program closing while we look
                continue
        return best

    def _state(self, o, name):
        try:
            return o.get_state_set().contains(getattr(self.A.StateType, name))
        except Exception:   # noqa: BLE001
            return False

    def elements(self, win):
        frame = self._frame(win)
        if frame is None:
            return None
        out, stack, seen = [], [(frame, 0)], 0
        end = time.time() + 8
        while stack and len(out) < MAX_ELEMENTS and seen < 6000 and time.time() < end:
            o, depth = stack.pop()
            seen += 1
            try:
                role = o.get_role_name()
                kind = self.ROLES.get(role)
                showing = self._state(o, "SHOWING") or depth < 2
                if not showing:
                    continue
                if kind:
                    e = self._element(o, kind)
                    if e:
                        out.append(e)
                for i in reversed(range(min(400, o.get_child_count()))):
                    c = o.get_child_at_index(i)
                    if c:
                        stack.append((c, depth + 1))
            except Exception:   # noqa: BLE001
                continue
        return out

    def _element(self, o, kind):
        name = " ".join((o.get_name() or o.get_description() or "").split())[:120]
        value = ""
        if kind in ("text box", "text", "terminal", "number box", "heading") and not (kind in ("text", "heading") and name):
            try:
                n = self.A.Text.get_character_count(o)
                value = self.A.Text.get_text(o, 0, min(n, 2000)).replace("￼", "").strip()
            except Exception:   # noqa: BLE001
                value = ""
        if not name and not value and kind not in ("text box", "password box", "dropdown"):
            return None
        try:
            r = self.A.Component.get_extents(o, self.A.CoordType.SCREEN)
            rect = [r.x, r.y, r.width, r.height]
        except Exception:   # noqa: BLE001
            rect = [0, 0, 0, 0]
        return {"kind": kind, "name": name, "value": value, "rect": rect, "enabled": self._state(o, "SENSITIVE"),
                "on": self._state(o, "CHECKED") if kind in ("checkbox", "radio", "toggle", "menu item") else None, "_o": o}

    def press(self, e):
        o = e["_o"]
        try:
            n = self.A.Action.get_n_actions(o)
            for i in range(n):
                if (self.A.Action.get_action_name(o, i) or "").lower() in ("click", "press", "activate", "jump", "toggle", "select", "open"):
                    return bool(self.A.Action.do_action(o, i))
        except Exception:   # noqa: BLE001
            pass
        return False

    def set_text(self, e, text):
        try:
            return bool(self.A.EditableText.set_text_contents(e["_o"], text))
        except Exception:   # noqa: BLE001
            return False

    def focused(self, win):
        for e in (self.elements(win) or []) if win else []:
            if self._state(e["_o"], "FOCUSED"):
                return e
        return None


# ==== Windows ===============================================================================================================
class WinDesktop:
    """Windows, mouse and keyboard through user32, pictures through Pillow, and UI Automation (the uiautomation package)
    for reading and pressing things by name."""
    VK = {"enter": 0x0D, "return": 0x0D, "tab": 9, "escape": 0x1B, "esc": 0x1B, "backspace": 8, "delete": 0x2E, "home": 0x24,
          "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "space": 0x20,
          "insert": 0x2D, "menu": 0x5D, "plus": 0xBB, "minus": 0xBD, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
    MODS = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "super": 0x5B, "meta": 0x5B}

    def __init__(self):
        from ctypes import wintypes
        self.wt = wintypes
        self.u, self.k = ctypes.windll.user32, ctypes.windll.kernel32
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)       # real pixels, also on scaled screens
        except (AttributeError, OSError):
            self.u.SetProcessDPIAware()
        for name, args in (("GetWindowTextLengthW", [wintypes.HWND]), ("IsWindowVisible", [wintypes.HWND]),
                           ("GetWindowTextW", [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
                           ("GetWindowRect", [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
                           ("GetWindowThreadProcessId", [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
                           ("IsIconic", [wintypes.HWND]), ("ShowWindow", [wintypes.HWND, ctypes.c_int]),
                           ("SetForegroundWindow", [wintypes.HWND]), ("GetWindowLongW", [wintypes.HWND, ctypes.c_int]),
                           ("PostMessageW", [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]),
                           ("GetAncestor", [wintypes.HWND, ctypes.c_uint])):
            getattr(self.u, name).argtypes = args
        self.u.GetForegroundWindow.restype = wintypes.HWND
        self.u.GetAncestor.restype = wintypes.HWND
        self.u.WindowFromPoint.restype = wintypes.HWND
        self.u.WindowFromPoint.argtypes = [wintypes.POINT]
        self.k.OpenProcess.restype = wintypes.HANDLE
        self.k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.k.CloseHandle.argtypes = [wintypes.HANDLE]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        class _U(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]
        self.INPUT, self._U, self.MI, self.KI = INPUT, _U, MOUSEINPUT, KEYBDINPUT
        self.u.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
        self.ua, self.a11y_error, self._init = None, "", None
        try:
            import uiautomation
            self.ua = uiautomation
            uiautomation.SetGlobalSearchTimeout(2)
        except Exception as e:   # noqa: BLE001
            self.a11y_error = str(e) or type(e).__name__
        self._apps = (0, [])

    def worker_thread(self):
        """UI Automation wants each thread that uses it to say so."""
        if self.ua and self._init is None:
            self._init = self.ua.UIAutomationInitializerInThread()

    def caps(self):
        return {"read": bool(self.ua), "read_error": self.a11y_error, "input": True, "picture": True,
                "note": "Programs running as administrator can't be controlled from here."}

    def _info(self, h):
        n = self.u.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        self.u.GetWindowTextW(h, buf, n + 1)
        pid, r = self.wt.DWORD(), self.wt.RECT()
        self.u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        self.u.GetWindowRect(h, ctypes.byref(r))
        return {"id": int(h), "title": buf.value, "app": self._exe(pid.value), "pid": pid.value,
                "rect": [r.left, r.top, r.right - r.left, r.bottom - r.top], "minimized": bool(self.u.IsIconic(h))}

    def _exe(self, pid):
        p = self.k.OpenProcess(0x1000, False, pid)
        if not p:
            return "program"
        try:
            buf, n = ctypes.create_unicode_buffer(1024), self.wt.DWORD(1024)
            ok = self.k.QueryFullProcessImageNameW(p, 0, buf, ctypes.byref(n))
            return os.path.basename(buf.value).lower() if ok else "program"
        finally:
            self.k.CloseHandle(p)

    def windows(self):
        ids = []
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, self.wt.HWND, self.wt.LPARAM)

        def each(h, _):
            if self.u.IsWindowVisible(h) and self.u.GetWindowTextLengthW(h) and not self.u.GetWindowLongW(h, -20) & 0x80:
                cloaked = ctypes.c_int()                      # a sleeping Store app has an invisible window
                try:
                    ctypes.windll.dwmapi.DwmGetWindowAttribute(self.wt.HWND(h), 14, ctypes.byref(cloaked), 4)
                except (AttributeError, OSError):
                    pass
                if not cloaked.value:
                    ids.append(h)
            return True
        self.u.EnumWindows(proto(each), 0)                    # front to back
        out = [self._info(h) for h in ids]
        return [w for w in out if w["title"] != "Program Manager"]

    def active(self):
        h = self.u.GetForegroundWindow()
        return self._info(h) if h else None

    def window_at(self, x, y):
        h = self.u.WindowFromPoint(self.wt.POINT(int(x), int(y)))
        h = self.u.GetAncestor(h, 2) if h else None
        return self._info(h) if h else None

    def focus(self, h):
        if self.u.IsIconic(h):
            self.u.ShowWindow(h, 9)
        self._send_keys([(0x12, True), (0x12, False)])        # Windows only lets a program that just had input change windows
        self.u.SetForegroundWindow(h)
        for _ in range(20):
            if self.u.GetForegroundWindow() == h:
                return True
            time.sleep(0.05)
        return False

    def close(self, h):
        self.u.PostMessageW(h, 0x0010, 0, 0)

    def screen(self):
        g = self.u.GetSystemMetrics
        return [g(76), g(77), g(78), g(79)]

    def picture(self, rect):
        from PIL import ImageGrab
        s = self.screen()
        x, y = max(s[0], rect[0]), max(s[1], rect[1])
        x2, y2 = min(s[0] + s[2], rect[0] + rect[2]), min(s[1] + s[3], rect[1] + rect[3])
        if x2 - x < 2 or y2 - y < 2:
            raise Refused("that window isn't on the screen")
        im = ImageGrab.grab((x, y, x2, y2), all_screens=True).convert("RGB")
        return im.width, im.height, im.tobytes(), [x, y, im.width, im.height]

    def pointer(self):
        p = self.wt.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def _send(self, items):
        arr = (self.INPUT * len(items))(*items)
        if self.u.SendInput(len(items), arr, ctypes.sizeof(self.INPUT)) != len(items):
            raise Refused("Windows didn't accept the input (a program running as administrator is in front?)")

    def _mouse(self, flags, data=0):
        self._send([self.INPUT(0, self._U(mi=self.MI(0, 0, data & 0xFFFFFFFF, flags, 0, 0)))])

    def _send_keys(self, pairs):
        ext = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D}
        self._send([self.INPUT(1, self._U(ki=self.KI(vk, 0, (0 if down else 2) | (1 if vk in ext else 0), 0, 0))) for vk, down in pairs])

    def move(self, x, y):
        self.u.SetCursorPos(int(x), int(y))

    def click(self, x, y, button="left", double=False):
        d, u = {"left": (2, 4), "right": (8, 16), "middle": (32, 64)}[button]
        self.move(x, y)
        time.sleep(0.04)
        for _ in range(2 if double else 1):
            self._mouse(d)
            self._mouse(u)
            time.sleep(0.06)

    def scroll(self, x, y, steps):
        self.move(x, y)
        for _ in range(min(50, abs(steps))):
            self._mouse(0x0800, 120 if steps > 0 else -120)
            time.sleep(0.01)

    def keys(self, combo):
        parts = combo.lower().split("+")
        mods, key = parts[:-1], parts[-1]
        if any(m not in self.MODS for m in mods):
            raise Refused(f"I don't know the key {combo}")
        down = [self.MODS[m] for m in mods]
        vk = self.VK.get(key)
        if vk is None and len(key) == 1:
            r = self.u.VkKeyScanW(ctypes.c_wchar(key))
            if r & 0xFFFF != 0xFFFF:
                vk = r & 0xFF
                if (r >> 8) & 1 and 0x10 not in down:
                    down.append(0x10)
        if not vk:
            raise Refused(f"I don't know the key {combo}")
        self._send_keys([(m, True) for m in down] + [(vk, True), (vk, False)] + [(m, False) for m in reversed(down)])
        time.sleep(0.03)

    def type(self, text, stopped):
        for ch in text:
            if stopped():
                raise Refused("stopped")
            if ch in "\n\t":
                self.keys("enter" if ch == "\n" else "tab")
                continue
            raw = ch.encode("utf-16-le")
            units = struct.unpack(f"<{len(raw) // 2}H", raw)
            self._send([self.INPUT(1, self._U(ki=self.KI(0, c, 4 | up, 0, 0))) for up in (0, 2) for c in units])
            time.sleep(0.006)

    KINDS = {"ButtonControl": "button", "SplitButtonControl": "button", "CheckBoxControl": "checkbox", "RadioButtonControl": "radio",
             "EditControl": "text box", "DocumentControl": "text box", "MenuItemControl": "menu item", "HyperlinkControl": "link",
             "TabItemControl": "tab", "ComboBoxControl": "dropdown", "ListItemControl": "list item", "TreeItemControl": "list item",
             "DataItemControl": "cell", "SpinnerControl": "number box", "SliderControl": "slider", "TextControl": "text",
             "HeaderItemControl": "heading"}

    def elements(self, win):
        if not self.ua:
            return None
        top = self.ua.ControlFromHandle(win["id"])
        if not top:
            return None
        out, stack, seen, end = [], [top], 0, time.time() + 8
        while stack and len(out) < MAX_ELEMENTS and seen < 4000 and time.time() < end:
            c = stack.pop()
            seen += 1
            try:
                if c is not top and c.IsOffscreen:
                    continue
                kind = self.KINDS.get(c.ControlTypeName)
                if kind:
                    e = self._element(c, kind)
                    if e:
                        out.append(e)
                stack += list(reversed(c.GetChildren()[:400]))
            except Exception:   # noqa: BLE001 - it closed while we looked
                continue
        return out

    def _element(self, c, kind):
        name, value, on = " ".join((c.Name or "").split())[:120], "", None
        P = self.ua.PatternId
        if kind in ("text box", "number box", "dropdown"):
            if c.IsPassword:
                kind = "password box"
            else:
                p = c.GetPattern(P.ValuePattern)
                value = (p.Value or "")[:2000] if p else ""
                if not value and kind == "text box":
                    p = c.GetPattern(P.TextPattern)
                    value = p.DocumentRange.GetText(2000) if p else ""
        if kind in ("checkbox", "button"):
            p = c.GetPattern(P.TogglePattern)
            on = bool(p.ToggleState) if p else None
        if not name and not value and kind not in ("text box", "password box", "dropdown"):
            return None
        r = c.BoundingRectangle
        return {"kind": kind, "name": name, "value": value.strip(), "rect": [r.left, r.top, r.right - r.left, r.bottom - r.top],
                "enabled": bool(c.IsEnabled), "on": on, "_o": c}

    def press(self, e):
        P = self.ua.PatternId
        for pid, act in ((P.InvokePattern, "Invoke"), (P.TogglePattern, "Toggle"), (P.SelectionItemPattern, "Select"),
                         (P.ExpandCollapsePattern, "Expand")):
            try:
                p = e["_o"].GetPattern(pid)
                if p:
                    getattr(p, act)()
                    return True
            except Exception:   # noqa: BLE001
                continue
        return False

    def set_text(self, e, text):
        try:
            p = e["_o"].GetPattern(self.ua.PatternId.ValuePattern)
            if p and not p.IsReadOnly:
                p.SetValue(text)
                return True
        except Exception:   # noqa: BLE001
            pass
        return False

    def focused(self):
        if not self.ua:
            return None
        try:
            c = self.ua.GetFocusedControl()
            kind = self.KINDS.get(c.ControlTypeName, "") if c else ""
            if c and c.IsPassword:
                return {"kind": "password box", "name": c.Name or ""}
            return {"kind": kind, "name": c.Name or ""} if c else None
        except Exception:   # noqa: BLE001
            return None

    def programs(self):
        at, apps = self._apps
        if apps and time.time() - at < 600:
            return apps
        p = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, timeout=60, creationflags=NO_WINDOW)
        try:
            rows = json.loads(p.stdout.decode("utf-8", "replace") or "[]")
        except ValueError:
            rows = []
        rows = rows if isinstance(rows, list) else [rows]
        apps = sorted(({"name": str(r.get("Name") or ""), "id": str(r.get("AppID") or ""), "about": "", "terminal": False, "class": ""}
                       for r in rows if isinstance(r, dict) and r.get("Name")), key=lambda e: e["name"].lower())
        self._apps = (time.time(), apps)
        return apps

    def launch(self, entry, arg=""):
        if arg:
            raise Refused("open the file itself instead (it opens in its usual program)")
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + entry["id"]], creationflags=NO_WINDOW)

    def open_path(self, target):
        os.startfile(target)   # noqa: S606

    def trash(self, path):
        wt = self.wt

        class OP(ctypes.Structure):
            _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT), ("pFrom", wt.LPCWSTR), ("pTo", wt.LPCWSTR), ("fFlags", ctypes.c_uint16),
                        ("aborted", wt.BOOL), ("maps", ctypes.c_void_p), ("title", wt.LPCWSTR)]
        op = OP(None, 3, path + "\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)     # recycle bin, no dialogs
        if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or op.aborted or os.path.exists(path):
            raise Refused("couldn't move it to the recycle bin")

    def shell(self, command):
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]


# ==== the sign ================================================================================================================
class Sign:
    """The bar at the top of the screen while she's using the computer, with STOP. Runs Tk on the main thread."""

    def __init__(self, helper):
        self.h, self.ok, self.error, self.rect = helper, False, "", [0, 0, 0, 0]

    def run(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as e:   # noqa: BLE001
            self.error = f"can't show the sign: {e}"
            log(self.error)
            return False
        root.withdraw()
        root.title("StellAI: in control")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#b3121d")
        text = tk.Label(root, text="", bg="#b3121d", fg="white", font=("Sans", 11, "bold"), padx=14, pady=7)
        text.pack(side="left")
        btn = tk.Button(root, text="STOP", font=("Sans", 11, "bold"), bg="white", fg="#b3121d", relief="flat", padx=12)
        btn.pack(side="left", padx=(0, 8), pady=5)
        btn.configure(command=lambda: self.h.resume("this computer") if self.h.stopped else self.h.stop("the sign on this computer"))
        self.ok, self.error, shown = True, "", None

        def tick():
            nonlocal shown
            if self.h.quit.is_set():
                root.destroy()
                return
            msg = self.h.sign_text()
            if msg != shown:
                shown = msg
                if msg:
                    text.configure(text=msg)
                    btn.configure(text="Let her continue" if self.h.stopped else "STOP")
                    root.deiconify()
                    root.update_idletasks()
                    w, hh = root.winfo_reqwidth(), root.winfo_reqheight()
                    x = (root.winfo_screenwidth() - w) // 2
                    root.geometry(f"+{x}+0")
                    root.lift()
                    self.rect = [x, 0, w, hh]
                else:
                    root.withdraw()
                    self.rect = [0, 0, 0, 0]
            elif msg:
                root.lift()
            root.after(150, tick)
        tick()
        root.mainloop()
        return True


# ==== carrying out steps ======================================================================================================
class Helper:
    def __init__(self, desktop, conf):
        self.d, self.conf = desktop, conf
        self.sign = Sign(self)
        self.quit = threading.Event()
        self.stopped = os.path.exists(conf_path("stopped"))
        self.session = {"until": 0, "goal": ""}
        self.looking = 0
        self.extra_block = None
        self.refs = {}            # window id -> its things, as last read
        self.tokens = {}          # steps waiting for an OK
        self.lock = threading.Lock()

    # ---- stop and sign
    def stop(self, by):
        self.stopped = True
        self.session = {"until": 0, "goal": ""}
        self.tokens.clear()
        os.makedirs(DATA, mode=0o700, exist_ok=True)
        with open(conf_path("stopped"), "w") as f:
            f.write(str(by))
        log(f"stopped by {by}")
        threading.Thread(target=self._tell, args=("stopped", by), daemon=True).start()

    def resume(self, by):
        try:
            os.remove(conf_path("stopped"))
        except OSError:
            pass
        self.stopped = False
        log(f"allowed again by {by}")
        threading.Thread(target=self._tell, args=("resumed", by), daemon=True).start()

    def _tell(self, what, by):
        try:
            hub(self.conf, "POST", "/pc/hello", {**self.hello(), "event": what, "by": by}, timeout=8)
        except Exception as e:   # noqa: BLE001 - the stop itself never depends on the network
            log(f"couldn't tell the server: {e}")

    def sign_text(self):
        name = self.conf.get("assistant") or "Stella"
        if self.stopped:
            return f"{name} is stopped on this computer"
        if time.time() < self.session["until"]:
            g = self.session["goal"]
            return f"{name} is using this computer" + (f": {g[:70]}" if g else "")
        if time.time() < self.looking:
            return f"{name} is looking at this computer"
        return ""

    def is_stopped(self):
        if not self.stopped and os.path.exists(conf_path("stopped")):    # --stop from a terminal
            self.stopped, self.session = True, {"until": 0, "goal": ""}
        elif self.stopped and not os.path.exists(conf_path("stopped")):  # --resume
            self.stopped = False
        return self.stopped

    def _guard(self, control):
        if self.is_stopped():
            raise Refused("stopped on this computer. A person has to let her continue (the sign there, or Settings → Computers)")
        if not self.sign.ok:
            raise Refused(self.sign.error or "the sign isn't on the screen yet, so nothing is done")
        s = self.d.screen()
        if control and self.d.pointer() == (s[0], s[1]):
            self.stop("the mouse in the top left corner")
            raise Refused("stopped: the mouse was pushed into the top left corner")
        if control and time.time() > self.session["until"]:
            raise Refused("no session: the owner hasn't allowed using this computer right now")
        if not control:
            fresh = time.time() > max(self.looking, self.session["until"])
            self.looking = time.time() + 6
            if fresh:
                time.sleep(0.35)               # the sign is up before the first look

    # ---- what's off limits
    def blocked(self, win):
        if not win:
            return True
        if BLOCKED_APPS.search(win["app"]) or BLOCKED_TITLES.search(win["title"]):
            return True
        return bool(self.extra_block and (self.extra_block.search(win["title"]) or self.extra_block.search(win["app"])))

    def _window(self, cmd, front=False):
        """The window a step is about, checked again now: the same program, and not off limits."""
        wins = self.d.windows()
        want = cmd.get("window")
        if want in (None, "", 0):
            w = self.d.active()
        else:
            w = next((x for x in wins if x["id"] == int(want)), None)
        if not w:
            raise Refused("that window isn't open any more")
        if self.blocked(w):
            raise Refused("that window is off limits for her (passwords, permission prompts, StellAI itself, or your own list)")
        if cmd.get("app") and w["app"] != cmd["app"]:
            raise Refused(f"a different program is there now ({w['app']})")
        if front:
            a = self.d.active()
            if not a or a["id"] != w["id"]:
                if not self.d.focus(w["id"]):
                    raise Refused(f"couldn't bring {w['title'] or w['app']} to the front")
                time.sleep(0.15)
            w = next((x for x in self.d.windows() if x["id"] == w["id"]), None)      # the title may have changed
            if not w or self.blocked(w):
                raise Refused("that window is off limits for her")
        return w

    def _public(self, w):
        return {k: w[k] for k in ("id", "title", "app", "rect")} | {"minimized": bool(w.get("minimized"))}

    # ---- reading
    def do_windows(self, cmd):
        a = self.d.active()
        wins = [w for w in self.d.windows() if not self.blocked(w)]
        return {"windows": [self._public(w) | {"front": bool(a and a["id"] == w["id"])} for w in wins[:40]]}

    def do_programs(self, cmd):
        want = str(cmd.get("find") or "").lower()
        apps = [p for p in self.d.programs() if not BLOCKED_APPS.search(p["name"] + " " + p["id"])]
        if want:
            apps = [p for p in apps if want in (p["name"] + " " + p["id"] + " " + p["about"]).lower()]
        return {"programs": [{"name": p["name"], "about": p["about"]} for p in apps[:120]], "count": len(apps)}

    def do_read(self, cmd):
        w = self._window(cmd)
        els = self.d.elements(w)
        if els is None:
            return {"window": self._public(w), "things": [], "by_name": False}
        self.refs[w["id"]] = els
        out = []
        for i, e in enumerate(els, 1):
            r = {"n": i, "kind": e["kind"], "name": e["name"]}
            if e["kind"] != "password box" and e["value"] and e["value"] != e["name"]:
                r["value"] = e["value"][:1500]
            if e.get("on") is not None:
                r["on"] = e["on"]
            if not e["enabled"]:
                r["off"] = True
            out.append(r)
        if len(self.refs) > 20:
            self.refs.pop(next(iter(self.refs)))
        return {"window": self._public(w), "things": out, "by_name": True, "more": len(els) >= MAX_ELEMENTS}

    def do_picture(self, cmd):
        wins = [w for w in self.d.windows() if not w.get("minimized")]
        if cmd.get("whole"):
            rect, w = self.d.screen(), None
        else:
            w = self._window(cmd, front=time.time() < self.session["until"])
            rect = w["rect"]
        for o in wins:
            if self.blocked(o) and o["title"] != "StellAI: in control" and overlaps(o["rect"], rect):
                raise Refused("something off limits (a password manager, a permission prompt, StellAI) is on that part of the "
                              "screen, so no picture was taken")
        iw, ih, rgb, real = self.d.picture(rect)
        data, mime, pw, ph = encode_picture(iw, ih, rgb)
        out = {"picture": base64.b64encode(data).decode(), "mime": mime, "width": pw, "height": ph, "area": real}
        if w:
            out["window"] = self._public(w)
        if cmd.get("places") and w:             # for testing her aim: where named things really are
            els = self.d.elements(w) or []
            names = [e["name"].lower() for e in els]
            out["places"] = [{"name": e["name"], "kind": e["kind"], "rect": e["rect"]} for e in els
                             if e["name"] and names.count(e["name"].lower()) == 1 and e["rect"][2] > 8 and e["rect"][3] > 8
                             and e["kind"] in ("button", "toggle", "checkbox", "radio", "menu", "menu item", "tab", "link", "dropdown")
                             and real[0] <= e["rect"][0] and real[1] <= e["rect"][1]
                             and e["rect"][0] + e["rect"][2] <= real[0] + real[2] and e["rect"][1] + e["rect"][3] <= real[1] + real[3]]
        return out

    # ---- doing
    def _element(self, w, cmd):
        els = self.refs.get(w["id"])
        n = int(cmd.get("n") or 0)
        if not els or not 1 <= n <= len(els):
            raise Refused("read that window first, then use a number from the list")
        e = els[n - 1]
        if cmd.get("name") and cmd["name"] != e["name"]:
            raise Refused("the window changed; read it again")
        now = self.d.elements(w)                 # the window may have changed since: the same thing must still be there
        if now is not None:
            hit = [x for x in now if x["kind"] == e["kind"] and x["name"] == e["name"]]
            same = [x for x in hit if x["rect"] == e["rect"]] or hit
            if not same:
                raise Refused("the window changed; read it again")
            e = same[0]
        return e

    def _ask(self, cmd, title, detail=""):
        """Raises NeedsOk unless the owner already allowed exactly this step."""
        key = hashlib.sha256((title + "\0" + detail).encode()).hexdigest()
        tok = self.tokens.pop(str(cmd.get("token") or ""), None)
        if tok and tok[0] == key and time.time() < tok[1]:
            return
        raise NeedsOk(title, detail)

    def do_open(self, cmd):
        what = str(cmd.get("what") or "").strip()
        if re.match(r"https?://", what, re.I):
            self.d.open_path(what)
            return {"opened": what}
        if os.path.sep in what or what.startswith("~") or (WINDOWS and re.match(r"[A-Za-z]:", what)):
            p = self._path(what)
            if not os.path.exists(p):
                raise Refused("there's no such file")
            if not os.path.isdir(p) and (EXECUTABLES.search(p) or (not WINDOWS and os.access(p, os.X_OK))):
                self._ask(cmd, f"Run the program {os.path.basename(p)}?", p)
            self.d.open_path(p)
            return {"opened": p}
        prog = self.find_program(what)
        before = {w["id"] for w in self.d.windows()}
        self.d.launch(prog)
        for _ in range(60):                      # up to 12 s: a hard drive takes a while
            time.sleep(0.2)
            new = [w for w in self.d.windows() if w["id"] not in before]
            if new:
                time.sleep(0.4)
                if self.blocked(new[0]):
                    return {"opened": prog["name"], "note": "a window that's off limits for her came up"}
                return {"opened": prog["name"], "window": self._public(new[0])}
            if self.is_stopped():
                raise Refused("stopped")
        return {"opened": prog["name"], "note": "started, but no new window yet (it may still be loading, or it was already open)"}

    def find_program(self, what):
        want = what.lower().strip()
        apps = self.d.programs()
        hit = [p for p in apps if p["name"].lower() == want or p["id"].lower() == want] or \
            [p for p in apps if p["name"].lower().startswith(want)] or [p for p in apps if want in p["name"].lower()] or \
            [p for p in apps if want and want in (p["about"] + " " + p["id"]).lower()]
        if not hit or not want:
            raise Refused(f"there's no program called {what} here")
        if BLOCKED_APPS.search(hit[0]["name"] + " " + hit[0]["id"]):
            raise Refused(f"{hit[0]['name']} is off limits for her")
        return hit[0]

    def do_focus(self, cmd):
        return {"window": self._public(self._window(cmd, front=True))}

    def do_close(self, cmd):
        w = self._window(cmd)
        self.d.close(w["id"])
        for _ in range(15):
            time.sleep(0.2)
            if not any(x["id"] == w["id"] for x in self.d.windows()):
                return {"closed": w["title"]}
        return {"closed": "", "note": "it's still open; it may be asking whether to save (read the windows again)"}

    def do_press(self, cmd):
        w = self._window(cmd, front=True)
        e = self._element(w, cmd)
        if not e["enabled"]:
            raise Refused(f"{e['name']} is greyed out")
        if RISKY_NAMES.search(e["name"]) and e["kind"] not in ("text", "heading", "text box", "menu"):   # (opening a menu is fine)
            self._ask(cmd, f"Press “{e['name']}” in {w['app']}?", w["title"])
        reader = getattr(self.d, "a11y", None) or self.d
        if not reader.press(e):
            self._click_at(w, e["rect"][0] + e["rect"][2] // 2, e["rect"][1] + e["rect"][3] // 2, cmd, checked=e["name"])
        time.sleep(0.4)
        return {"pressed": e["name"] or e["kind"]}

    def _in_terminal(self, w, e=None):
        if TERMINALS.search(w["app"]) or (e and (e["kind"] == "terminal" or TERMINALS.search(e.get("name") or ""))):
            return True
        return False

    def do_type(self, cmd):
        text = str(cmd.get("text") or "")
        if not text:
            raise Refused("type what?")
        if len(text) > MAX_TEXT:
            raise Refused("that's too much to type at once; make it a file instead")
        w = self._window(cmd, front=True)
        reader = getattr(self.d, "a11y", None) or self.d
        if cmd.get("n"):
            e = self._element(w, cmd)
            if e["kind"] == "password box":
                raise Refused("she never fills in passwords; the person has to")
            if self._in_terminal(w, e) or "\n" in text and SENDERS.search(w["app"]):
                self._ask(cmd, f"Type this into {w['app']}?", text[:3000])
            elif reader.set_text(e, text):
                return {"typed": len(text), "into": e["name"] or e["kind"]}
            self._click_at(w, e["rect"][0] + e["rect"][2] // 2, e["rect"][1] + e["rect"][3] // 2, cmd, checked=e["name"])
            self.d.keys("ctrl+a")
        else:
            e = self.d.focused()
            if e and e["kind"] == "password box":
                raise Refused("she never fills in passwords; the person has to")
            if self._in_terminal(w, e):
                self._ask(cmd, f"Type this into {w['app']}?", text[:3000])
            elif "\n" in text and SENDERS.search(w["app"]):
                self._ask(cmd, f"Type and send this in {w['app']}?", text[:3000])
        a = self.d.active()
        if not a or a["id"] != w["id"] or self.blocked(a):
            raise Refused("another window came to the front, so nothing was typed")
        self.d.type(text, lambda: self.is_stopped() or (self.d.active() or {}).get("id") != w["id"])
        return {"typed": len(text)}

    def do_keys(self, cmd):
        combo = re.sub(r"\s+", "", str(cmd.get("keys") or "").lower())
        w = self._window(cmd, front=True)
        e = self.d.focused()
        if RISKY_KEYS.match(combo) and not (combo == "delete" and e and e["kind"] == "text box"):
            self._ask(cmd, f"Press {combo} in {w['app']}?", w["title"])
        elif combo in ("enter", "return") and (self._in_terminal(w, e) or SENDERS.search(w["app"])):
            self._ask(cmd, f"Press Enter in {w['app']}?", w["title"])
        elif self._in_terminal(w, e) and combo not in ("ctrl+c", "up", "down", "escape", "esc", "pageup", "pagedown"):
            self._ask(cmd, f"Press {combo} in {w['app']}?", w["title"])
        a = self.d.active()
        if not a or a["id"] != w["id"]:
            raise Refused("another window came to the front, so nothing was pressed")
        self.d.keys(combo)
        return {"pressed": combo}

    def _under(self, w, x, y):
        """The smallest named thing at a point, when the accessibility layer knows it."""
        best = None
        for e in self.d.elements(w) or []:
            r = e["rect"]
            if r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3] and (best is None or r[2] * r[3] <= best["rect"][2] * best["rect"][3]):
                best = e
        return best

    def _click_at(self, w, x, y, cmd, button="left", double=False, checked=None, said=""):
        if not (w["rect"][0] <= x < w["rect"][0] + w["rect"][2] and w["rect"][1] <= y < w["rect"][1] + w["rect"][3]):
            raise Refused("that point is outside the window")
        s = self.sign.rect
        if s[0] <= x < s[0] + s[2] and s[1] <= y < s[1] + s[3]:
            raise Refused("the sign is there; move the window first")
        at = self.d.window_at(x, y)
        if not at or at["id"] != w["id"]:
            if not at or self.blocked(at) or at["pid"] != w["pid"] or not w["pid"]:       # its own menus and popups are fine
                raise Refused("another window is in front at that point")
        if checked is None:
            e = self._under(w, x, y)
            if e and e["kind"] == "password box":
                raise Refused("that's a password box")
            name = (e or {}).get("name") or ""
            if RISKY_NAMES.search(name) or RISKY_NAMES.search(said):
                self._ask(cmd, f"Click “{name or said}” in {w['app']}?", w["title"])
            elif not e and w["app"] and SENDERS.search(w["app"]):
                self._ask(cmd, f"Click “{said or 'there'}” in {w['app']}?", w["title"])
        self.d.click(x, y, button, double)

    def do_click(self, cmd):
        w = self._window(cmd, front=True)
        x, y = int(cmd["x"]), int(cmd["y"])
        self._click_at(w, x, y, cmd, "right" if cmd.get("button") == "right" else "left", bool(cmd.get("double")),
                       said=str(cmd.get("target") or "")[:80])
        time.sleep(0.4)
        return {"clicked": [x, y]}

    def do_scroll(self, cmd):
        w = self._window(cmd, front=True)
        r = w["rect"]
        at = self.d.window_at(r[0] + r[2] // 2, r[1] + r[3] // 2)
        if not at or at["id"] != w["id"]:
            raise Refused("another window is in front of it")
        self.d.scroll(r[0] + r[2] // 2, r[1] + r[3] // 2, int(cmd.get("steps") or -5))
        return {"scrolled": int(cmd.get("steps") or -5)}

    # ---- commands and files
    def do_run(self, cmd):
        c = str(cmd.get("command") or "").strip()
        if not c:
            raise Refused("run what?")
        self._ask(cmd, "Run this command?", c)
        limit = max(5, min(300, int(cmd.get("seconds") or 60)))
        kw = {"creationflags": NO_WINDOW} if WINDOWS else {"start_new_session": True}
        p = subprocess.Popen(self.d.shell(c), cwd=HOME, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        buf = []

        def pump():
            size = 0
            for chunk in iter(lambda: p.stdout.read1(8192), b""):
                if size < 400_000:
                    buf.append(chunk)
                    size += len(chunk)
        t = threading.Thread(target=pump, daemon=True)
        t.start()
        end, why = time.time() + limit, ""
        while p.poll() is None:
            if time.time() > end or self.is_stopped():
                why = "stopped" if self.stopped else f"ended after {limit} s"
                if WINDOWS:
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
                else:
                    try:
                        os.killpg(p.pid, 9)
                    except OSError:
                        pass
                p.wait(5)
                break
            time.sleep(0.05)
        t.join(1)
        out = b"".join(buf).decode("utf-8", "replace")
        return {"exit_code": p.returncode, "output": out[-12_000:], **({"note": why} if why else {})}

    def _path(self, p):
        p = str(p or "").strip() or "~"
        if p == "~" or p[:2] in ("~/", "~\\"):
            p = HOME + p[1:]
        if not os.path.isabs(p):
            p = os.path.join(HOME, p)
        real = os.path.realpath(p)
        if real != HOME and not real.startswith(HOME + os.path.sep):
            raise Refused("only files in your home folder")
        rel = os.path.relpath(real, HOME)
        if rel != "." and (any(x.startswith(".") for x in rel.split(os.path.sep)) or (WINDOWS and rel.lower().split(os.path.sep)[0] == "appdata")):
            raise Refused("hidden folders (settings, keys, browser data) are off limits")
        if re.search(r"\.(kdbx?|key|pem|pfx|p12|ppk|gpg|asc)$|wallet|passwords?\.", os.path.basename(real), re.I):
            raise Refused("that looks like a file with keys or passwords, so it's off limits")
        return real

    def do_files(self, cmd):
        act = str(cmd.get("do") or "list")
        p = self._path(cmd.get("path"))
        if act == "list":
            if not os.path.isdir(p):
                raise Refused("there's no such folder")
            rows = []
            for e in sorted(os.scandir(p), key=lambda e: (not e.is_dir(), e.name.lower())):
                if e.name.startswith("."):
                    continue
                try:
                    st = e.stat()
                    rows.append({"name": e.name, "folder": e.is_dir(), "kb": round(st.st_size / 1024, 1),
                                 "changed": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
                except OSError:
                    continue
            return {"path": p, "files": rows[:300], "count": len(rows)}
        if act == "find":
            want, hits, end = str(cmd.get("find") or "").lower(), [], time.time() + 20
            if not want:
                raise Refused("find what?")
            for base, dirs, names in os.walk(p):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() != "appdata" and d != "node_modules"]
                hits += [os.path.join(base, n) for n in dirs + names if want in n.lower() and not n.startswith(".")]
                if len(hits) >= 100 or time.time() > end:
                    break
            return {"found": hits[:100]}
        if act == "read":
            if not os.path.isfile(p):
                raise Refused("there's no such file")
            with open(p, "rb") as f:
                raw = f.read(MAX_TEXT * 4)
            if b"\0" in raw[:4000]:
                raise Refused("that isn't a text file; open it in its program instead")
            return {"path": p, "text": raw.decode("utf-8", "replace")[:MAX_TEXT], "size": os.path.getsize(p)}
        if act == "new_folder":
            os.makedirs(p, exist_ok=False)
            return {"made": p}
        if act == "write":
            if os.path.exists(p):
                raise Refused("that file is already there; she never overwrites one")
            with open(p, "x", encoding="utf-8") as f:
                f.write(str(cmd.get("text") or "")[:2_000_000])
            return {"made": p}
        if not os.path.exists(p):
            raise Refused("there's no such file")
        if p == HOME:
            raise Refused("not your whole home folder")
        if act == "trash":
            self._ask(cmd, f"Move {os.path.basename(p)} to the trash?", p)
            self.d.trash(p)
            return {"trashed": p}
        if act in ("copy", "move"):
            to = self._path(cmd.get("to"))
            if os.path.isdir(to):
                to = os.path.join(to, os.path.basename(p))
            if os.path.exists(to):
                raise Refused(f"{to} is already there; she never overwrites one")
            if os.path.isdir(p) and (to + os.path.sep).startswith(p + os.path.sep):
                raise Refused("a folder can't go inside itself")
            if act == "copy":
                shutil.copytree(p, to, symlinks=True) if os.path.isdir(p) else shutil.copy2(p, to)
            else:
                shutil.move(p, to)
            return {("copied" if act == "copy" else "moved"): p, "to": to}
        raise Refused("files: list, find, read, write, new_folder, copy, move, trash")

    # ---- one command from the server
    LOOKS = {"windows", "programs", "read", "picture"}
    ACTS = {"open", "focus", "close", "press", "type", "keys", "click", "scroll", "run", "files"}

    def handle(self, cmd):
        name = str(cmd.get("cmd") or "")
        try:
            if name == "session":
                if self.is_stopped():
                    raise Refused("stopped on this computer. A person has to let her continue")
                self.session = {"until": time.time() + min(3600, float(cmd.get("seconds") or 0)), "goal": str(cmd.get("goal") or "")[:120]}
                if cmd.get("seconds") and self.sign.ok:
                    time.sleep(0.4)            # the sign is up before anything moves
                return {"ok": True}
            if name == "stop":
                self.stop(str(cmd.get("by") or "the web chat"))
                return {"ok": True}
            if name == "resume":
                self.resume(str(cmd.get("by") or "the web chat"))
                return {"ok": True}
            if name not in self.LOOKS | self.ACTS:
                raise Refused(f"this helper doesn't know “{name}” (is it older than the server?)")
            self._guard(control=name in self.ACTS)
            return {"ok": True, **getattr(self, "do_" + name)(cmd)}
        except NeedsOk as e:
            tok = uuid.uuid4().hex
            self.tokens[tok] = (hashlib.sha256((e.title + "\0" + e.detail).encode()).hexdigest(), time.time() + TOKEN_SECONDS)
            for k in [k for k, v in self.tokens.items() if v[1] < time.time()]:
                self.tokens.pop(k, None)
            return {"ok": False, "needs_ok": e.title, "detail": e.detail, "token": tok}
        except Refused as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:   # noqa: BLE001 - one bad step never ends the helper
            log(f"{name}: {type(e).__name__}: {e}")
            return {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}

    def hello(self):
        return {"version": VERSION, "name": self.conf.get("name") or socket.gethostname(), "host": socket.gethostname(),
                "os": "windows" if WINDOWS else "linux", "caps": {**self.d.caps(), "sign": self.sign.ok, "sign_error": self.sign.error},
                "stopped": self.is_stopped()}

    def apply(self, answer):
        words = [str(w).strip() for w in (answer.get("blocked") or []) if str(w).strip()]
        self.extra_block = re.compile("|".join(re.escape(w) for w in words), re.I) if words else None
        if answer.get("assistant"):
            self.conf["assistant"] = str(answer["assistant"])[:30]

    def watch(self):
        """A second connection just for STOP, so it works in the middle of a step too."""
        while not self.quit.is_set():
            try:
                r = hub(self.conf, "GET", "/pc/watch", timeout=40)
                if r.get("stop") and not self.stopped:
                    self.stop(str(r.get("by") or "the web chat"))
            except Exception:   # noqa: BLE001 - loop() reports connection trouble
                self.quit.wait(5)

    def loop(self):
        if hasattr(self.d, "worker_thread"):
            self.d.worker_thread()
        delay, told = 2, False
        while not self.quit.is_set():
            try:
                if not told:
                    for _ in range(40):                      # give the sign a moment to appear first
                        if self.sign.ok or self.sign.error:
                            break
                        time.sleep(0.1)
                    self.apply(hub(self.conf, "POST", "/pc/hello", self.hello(), timeout=15))
                    log("connected to " + self.conf["server"])
                    told, delay = True, 2
                cmd = hub(self.conf, "GET", "/pc/poll", timeout=40)
                if cmd.get("hello"):                          # the server restarted, or the settings changed
                    told = False
                if cmd.get("id"):
                    r = self.handle(cmd)
                    hub(self.conf, "POST", "/pc/result/" + str(cmd["id"]), r, timeout=60)
            except urllib.error.HTTPError as e:
                told = False
                if e.code in (401, 403) and load_conf().get("key") not in (None, self.conf.get("key")):
                    self.conf.update(load_conf())             # paired again: go on with the new key
                    delay = 1
                elif e.code in (401, 403):
                    log("the server doesn't accept this computer any more (removed in Settings → Computers?). Pair it again.")
                    delay = 300
                else:
                    log(f"the server said {e.code}")
                    delay = min(60, delay * 2)
                self.quit.wait(delay)
            except Exception as e:   # noqa: BLE001 - the network went away, the server restarts: try again
                if told:
                    log(f"lost the server: {e}")
                told = False
                self.session = {"until": 0, "goal": ""}      # nobody in charge: control ends
                self.quit.wait(delay)
                delay = min(60, delay * 2)


# ==== the server ==============================================================================================================
def hub(conf, method, path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(conf["server"].rstrip("/") + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "User-Agent": "StellAI-PC-Helper/" + VERSION,
                                          **({"Authorization": "Bearer " + conf["key"]} if conf.get("key") else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def pair(server, code, name=""):
    server = server.strip().rstrip("/")
    if not re.match(r"https?://", server):
        server = "http://" + server
    if not re.search(r":\d+$", server.split("//", 1)[1]) and server.startswith("http://"):
        server += ":8092"
    name = name or socket.gethostname()
    old = load_conf()
    try:
        r = hub({"server": server}, "POST", "/pc/redeem", {"code": code.strip(), "name": name,
                                                           **({"replaces": old["key"]} if old.get("key") and old.get("server") == server else {}),
                                                           "os": "windows" if WINDOWS else "linux"}, timeout=20)
    except urllib.error.HTTPError as e:
        try:
            raise SystemExit("Not paired: " + json.loads(e.read())["error"])
        except (ValueError, KeyError):
            raise SystemExit(f"Not paired: the server said {e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(f"Can't reach {server} ({getattr(e, 'reason', e)})")
    save_conf({"server": server, "key": r["key"], "id": r["id"], "name": name})
    autostart(True)
    print(f"Paired: this computer is “{name}” in Settings → Computers.")


def own_command():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    exe = sys.executable
    if WINDOWS and os.path.exists(exe.replace("python.exe", "pythonw.exe")):
        exe = exe.replace("python.exe", "pythonw.exe")
    return [exe, os.path.abspath(__file__)]


def autostart(on):
    if WINDOWS:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, "StellAI-PC-Helper", 0, winreg.REG_SZ, subprocess.list2cmdline(own_command()))
            else:
                try:
                    winreg.DeleteValue(k, "StellAI-PC-Helper")
                except OSError:
                    pass
        return
    d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"), "autostart")
    f = os.path.join(d, "stellai-pc-helper.desktop")
    if on:
        import shlex
        os.makedirs(d, exist_ok=True)
        with open(f, "w", encoding="utf-8") as out:
            out.write("[Desktop Entry]\nType=Application\nName=StellAI PC helper\nComment=Lets Stella use programs here when you "
                      f"ask her to\nExec={' '.join(shlex.quote(c) for c in own_command())}\nX-GNOME-Autostart-enabled=true\n")
    elif os.path.exists(f):
        os.remove(f)


def single_instance():
    """Only one helper at a time. Returns the lock to keep, or None when one is already running."""
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    f = open(conf_path("lock"), "a+")
    try:
        if WINDOWS:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def make_desktop():
    return WinDesktop() if WINDOWS else X11Desktop()


def check_here():
    """--check: what works on this computer (also GitHub's test of the Windows build)."""
    out = {"version": VERSION, "os": sys.platform}
    try:
        d = make_desktop()
        out.update(d.caps())
        out["windows"] = len(d.windows())
        out["programs"] = len(d.programs())
        w, h, rgb, _ = d.picture(d.screen())
        out["picture_test"] = [w, h, len(encode_picture(w, h, rgb)[0])]
    except Exception as e:   # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"
    try:
        import tkinter
        tkinter.Tk().destroy()
        out["sign"] = True
    except Exception as e:   # noqa: BLE001
        out["sign"], out["sign_error"] = False, str(e)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lets Stella use the programs on this computer.")
    ap.add_argument("--pair", nargs=2, metavar=("SERVER", "CODE"))
    ap.add_argument("--name", default="")
    for f in ("stop", "resume", "status", "check", "remove"):
        ap.add_argument("--" + f, action="store_true")
    ap.add_argument("--quiet", action="store_true", help="don't ask for a code when it isn't paired")
    ap.add_argument("--out", default="", help="with --check: write the result to this file")
    a = ap.parse_args(argv)
    conf = load_conf()
    if a.check:
        text = json.dumps(check_here(), indent=1)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
        elif sys.stdout:
            print(text)
        return 0
    if a.stop or a.resume:
        os.makedirs(DATA, mode=0o700, exist_ok=True)
        if a.stop:
            with open(conf_path("stopped"), "w") as f:
                f.write("this computer")
        elif os.path.exists(conf_path("stopped")):
            os.remove(conf_path("stopped"))
        return 0
    if a.status:
        print(json.dumps({"paired": bool(conf.get("key")), "server": conf.get("server"), "name": conf.get("name"),
                          "stopped": os.path.exists(conf_path("stopped"))}, indent=1))
        return 0
    if a.remove:
        autostart(False)
        shutil.rmtree(DATA, ignore_errors=True)
        print("Removed from this computer. Remove it in Settings → Computers too.")
        return 0
    if a.pair:
        try:
            pair(a.pair[0], a.pair[1], a.name)
        except SystemExit as e:
            if WINDOWS and getattr(sys, "frozen", False):     # no console to say it in
                ctypes.windll.user32.MessageBoxW(None, str(e), "StellAI PC helper", 0x30)
            raise
        conf = load_conf()
    if not conf.get("key"):
        if WINDOWS and getattr(sys, "frozen", False) and not a.quiet:
            conf = pair_window() or {}
        if not conf.get("key"):
            print("This computer isn't paired yet. In Stella's web chat: Settings → Computers → Add a computer.")
            return 2
    lock = single_instance()
    if not lock:
        print("The helper is already running.")
        return 0
    h = Helper(make_desktop(), conf)
    threading.Thread(target=h.loop, daemon=True, name="steps").start()
    threading.Thread(target=h.watch, daemon=True, name="stop").start()
    try:
        if not h.sign.run():
            log("no sign: she can't use this computer until it works (Linux: install python3-tk)")
            while not h.quit.wait(60):
                pass
    except KeyboardInterrupt:
        pass
    h.quit.set()
    return 0


def pair_window():
    """Windows: asks for the server's address and the code, when the helper is started by hand."""
    import tkinter as tk
    from tkinter import messagebox
    root, got = tk.Tk(), {}
    root.title("StellAI PC helper")
    tk.Label(root, text="In Stella's web chat, open Settings → Computers → Add a computer,\nthen copy the address and the code here.",
             justify="left").grid(row=0, column=0, columnspan=2, padx=16, pady=(16, 8), sticky="w")
    entries = {}
    for i, (k, label) in enumerate((("server", "Server address"), ("code", "Code"), ("name", "Name for this PC")), 1):
        tk.Label(root, text=label).grid(row=i, column=0, padx=16, pady=4, sticky="w")
        entries[k] = tk.Entry(root, width=34)
        entries[k].grid(row=i, column=1, padx=(0, 16), pady=4)
    entries["name"].insert(0, socket.gethostname())

    def go():
        try:
            pair(entries["server"].get(), entries["code"].get(), entries["name"].get())
            got.update(load_conf())
            root.destroy()
        except SystemExit as e:
            messagebox.showerror("StellAI PC helper", str(e))
    tk.Button(root, text="Connect", command=go).grid(row=4, column=1, padx=16, pady=14, sticky="e")
    root.mainloop()
    return got


if __name__ == "__main__":
    sys.exit(main())
