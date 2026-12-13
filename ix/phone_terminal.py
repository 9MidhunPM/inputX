"""Private terminal pairing. A pairing secret is never passed to a subprocess."""
import ctypes as ct
import os
import select
import sys
import time

from .desktop import Fault, hypr_json


class PairingError(Fault):
    """A local display problem with a message safe for the terminal."""


class _QR(ct.Structure):
    _fields_ = [("version", ct.c_int), ("width", ct.c_int), ("data", ct.POINTER(ct.c_ubyte))]


def matrix(url):
    """Read the installed libqrencode matrix in memory, including a four-module quiet zone."""
    try:
        lib = ct.CDLL("libqrencode.so.4")
        encode, release = lib.QRcode_encodeData, lib.QRcode_free
    except (OSError, AttributeError):
        return None
    encode.argtypes = [ct.c_int, ct.c_char_p, ct.c_int, ct.c_int]
    encode.restype = ct.POINTER(_QR)
    release.argtypes = [ct.POINTER(_QR)]
    release.restype = None
    data = url.encode("ascii")
    qr = encode(len(data), data, 0, 0)
    if not qr:
        return None
    try:
        side = qr.contents.width
        if not 21 <= side <= 177:
            return None
        pixels = ct.string_at(qr.contents.data, side*side)
        empty = bytes(side+8)
        return ([empty]*4 +
                [bytes(4) + bytes(p & 1 for p in pixels[i:i+side]) + bytes(4)
                 for i in range(0, len(pixels), side)] + [empty]*5)
    finally:
        release(qr)


def render(url, cols, lines):
    rows = matrix(url)
    # One header line. The last quiet-zone line has no trailing newline,
    # so a 45-module invitation fits even in an 80 by 24 terminal.
    if rows and len(rows[0]) < cols and len(rows)//2 + 1 <= lines:
        glyphs = " ▀▄█"
        art = ["".join(glyphs[a+2*b] for a,b in zip(top, bottom))
               for top,bottom in zip(rows[::2],rows[1::2])]
        return "\x1b[30;107m" + "\x1b[0m\r\n\x1b[30;107m".join(art) + "\x1b[0m"
    label = "One-use link on this display only"
    if cols < 10 or 3 + (len(label)-1)//cols + (len(url)-1)//cols > lines:
        raise PairingError("Enlarge the private terminal and relaunch Companion.")
    return label + "\r\n" + url


class PrivateTerminal:
    """Explicit reveal on the foreground TTY only. Erase the alternate buffer on every exit."""
    def __init__(self):
        self._visible = False
        self._window = None
        self._next_check = 0.
        self._handoff_by = None

    def _tty(self):
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return False
        fd = sys.stdin.fileno()
        return (os.ttyname(fd) == os.ttyname(sys.stdout.fileno())
                and os.tcgetpgrp(fd) == os.getpgrp() and os.environ.get("TERM") != "dumb")

    def _display(self, *, allow_game=False):
        if not self._tty():
            raise PairingError("Use an interactive private terminal for pairing.")
        monitors = hypr_json("monitors")
        if not monitors or any(m.get("mirrorOf") not in (None, "", "none") for m in monitors):
            raise PairingError("Turn off display mirroring before pairing.")
        active = hypr_json("activewindow")
        if not active.get("stableId"):
            raise PairingError("Keep the pairing terminal focused until the phone connects.")
        internal = {m["id"] for m in monitors if m.get("name","").startswith(("eDP","LVDS","DSI"))}
        if internal and active.get("monitor") not in internal:
            raise PairingError("Move the pairing terminal to the laptop screen.")
        if active.get("class") == "com.mojang.minecraft":
            if (allow_game and self._window and active.get("monitor") == self._window[2]
                    and active.get("title","").endswith(" - Singleplayer")):
                return None
            raise PairingError("Keep the pairing terminal focused until the phone connects.")
        return active["stableId"], active.get("pid"), active.get("monitor")

    def prompt(self):
        if not self._tty():
            raise PairingError("Companion needs a private terminal. No pairing link was created.")
        # Some overlay startup warnings leave their ANSI colour active.
        print("\x1b[0mInputX Companion • Mic off • Ctrl + Shift + F10 cancels pairing", flush=True)
        print("Keep this terminal private. Stop sharing or projecting before revealing the code.", flush=True)
        print("Scan, tap Connect on your phone, then wait here for Phone paired before switching windows.", flush=True)
        print("Need to save home first? Type local and press Enter for the laptop controls.", flush=True)
        print("Press Enter on the private laptop display for a QR valid for up to 60 seconds.", flush=True)

    def confirmed(self):
        if not select.select([sys.stdin], [], [], 0)[0]:
            return False
        line = os.read(sys.stdin.fileno(), 128)
        if line in (b"local\n", b"local\r\n"):
            raise PairingError("Use Super + F9 in Minecraft and enter mark home. Then type pair in this terminal.")
        if line not in (b"\n", b"\r\n"):
            raise PairingError("Pairing cancelled")
        self._window = self._display()
        return True

    def requested(self):
        """Only an explicit local word may leave offline mode to request a new QR."""
        try:
            if not self._tty() or not select.select([sys.stdin], [], [], 0)[0]:
                return False
            if os.read(sys.stdin.fileno(), 128) not in (b"pair\n", b"pair\r\n"):
                return False
            self._display()
            return True
        except (OSError, ValueError, Fault):
            # A lost or redirected terminal never takes local controls away.
            return False

    def show(self, url):
        if self._window is None or self._display() != self._window:
            raise PairingError("Private display changed. Pairing cancelled.")
        width, height = os.get_terminal_size(sys.stdout.fileno())
        body = render(url, width, height)
        heading = "Scan now & tap Connect  •  Wait for Phone paired"[:width-1]
        self._visible = True
        sys.stdout.write("\x1b[?1049h\x1b[2J\x1b[H\x1b[?25l"
                         + heading + "\r\n" + body)
        sys.stdout.flush()

    def check(self):
        now = time.monotonic()
        if self._handoff_by is not None and now >= self._handoff_by:
            raise PairingError("Phone pairing was not confirmed. Keep the terminal focused until Phone paired.")
        if self._visible and now >= self._next_check:
            display = self._display(allow_game=True)
            if display is None:
                # The phone may have connected just before the player
                # switched to Minecraft. Hide the QR immediately and let
                # only the outstanding pairing finish. Never queue an arm.
                self.clear()
                self._handoff_by = now + 3
                return
            if display != self._window:
                raise PairingError("Private display changed. Pairing cancelled.")
            self._next_check = now+.2

    def clear(self):
        self._handoff_by = None
        if self._visible:
            sys.stdout.write("\x1b[0m\x1b[2J\x1b[H\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
            self._visible = False
