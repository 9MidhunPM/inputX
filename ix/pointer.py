"""Bounded relative camera motion through a Wayland virtual pointer or evdev."""
from contextlib import closing
import math
import os
import socket
import struct
import time

from .desktop import Fault


def _pack(obj, opcode, payload=b""):
    return struct.pack("=II", obj, ((8 + len(payload)) << 16) | opcode) + payload


def _uint(value):
    return struct.pack("=I", value)


class WaylandPointer:
    """Minimal client for wl_registry and zwlr_virtual_pointer_v1 version 1.

    This connection creates no surfaces and receives no keyboard or pointer data.
    IDs 1..5 are the display, registry, first callback, manager and pointer.
    """
    interface = b"zwlr_virtual_pointer_manager_v1\0"

    def __init__(self, probe=False):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(.35)
        try:
            self.sock.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
            self.sock.sendall(_pack(1, 1, _uint(2)) + _pack(1, 0, _uint(3)))
            name = self._until(3)
            if name is None:
                raise Fault("Wayland virtual pointer unavailable. Check the uinput alternative.")
            if not probe:
                iface = _uint(len(self.interface)) + self.interface.ljust((len(self.interface)+3) & ~3, b"\0")
                bind = _pack(2, 0, _uint(name) + iface + _uint(1) + _uint(4))
                create = _pack(4, 0, _uint(0) + _uint(5))
                self.sock.sendall(bind + create + _pack(1, 0, _uint(6)))
                self._until(6)
        except BaseException:
            self.close()
            raise

    def _read(self, size):
        data = bytearray()
        while len(data) < size:
            more = self.sock.recv(size - len(data))
            if not more:
                raise Fault("Wayland closed the pointer connection")
            data.extend(more)
        return data

    def _until(self, callback):
        name = None
        while True:
            obj, word = struct.unpack("=II", self._read(8))
            opcode, size = word & 65535, word >> 16
            if size < 8 or size % 4:
                raise Fault("Invalid Wayland reply")
            payload = self._read(size - 8)
            if obj == 1 and opcode == 0:
                raise Fault("Wayland rejected the virtual pointer request")
            if obj == callback and opcode == 0:
                return name
            if obj == 2 and opcode == 0:
                ident, n = struct.unpack_from("=II", payload)
                if payload[8:8+n] == self.interface:
                    name = ident

    def move(self, dx, dy):
        now = int(time.monotonic() * 1000) & 0xffffffff
        motion = struct.pack("=Iii", now, dx * 256, dy * 256)
        self.sock.sendall(_pack(5, 0, motion) + _pack(5, 4))  # relative motion + frame

    def close(self):
        self.sock.close()


class UInputPointer:
    def __init__(self):
        if not os.access("/dev/uinput", os.W_OK):
            raise Fault("No write access to /dev/uinput. Use the Wayland backend or a user device ACL.")
        try:
            from evdev import UInput, ecodes
        except ImportError as e:
            raise Fault("Install evdev in the project environment to use uinput") from e
        self.ev = ecodes
        self.device = UInput({ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y],
                              ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT]}, name="InputX Camera")

    def move(self, dx, dy):
        self.device.write(self.ev.EV_REL, self.ev.REL_X, dx)
        self.device.write(self.ev.EV_REL, self.ev.REL_Y, dy)
        self.device.syn()

    def close(self):
        self.device.close()


def degrees_per_count(profile):
    return 1.2 * (.6 * profile.sensitivity + .2) ** 3


class _GameCamera:
    """Use the active companion's per-frame camera instead of a desktop cursor."""
    def __init__(self, bridge):
        self.bridge = bridge

    def close(self):
        pass


def pointer(session):
    session.check()
    if getattr(session, "bridge", None):
        return _GameCamera(session.bridge)
    if session.profile.backend == "wayland":
        return WaylandPointer()
    device = UInputPointer()
    try:
        session.wait(.35)  # allow libinput to attach the new device
        return device
    except BaseException:
        device.close()
        raise


def move(session, device, dx, dy):
    dx, dy = round(dx), round(dy)
    if not 0 < max(abs(dx), abs(dy)) <= 4096:
        raise Fault("Camera movement out of bounds")
    if isinstance(device, _GameCamera):
        current = device.bridge.read()
        gain = degrees_per_count(session.profile)
        pitch = max(-89.9, min(89.9, current["pitch"] + dy * gain))
        device.bridge.rotate(current["yaw"] + dx * gain, pitch)
        return
    sx, sy = session.profile.invert
    steps = max(1, math.ceil(max(abs(dx), abs(dy)) / 18))
    last_x = last_y = 0
    for i in range(1, steps + 1):
        x, y = round(dx * i / steps), round(dy * i / steps)
        session.check()
        device.move((x - last_x) * sx, (y - last_y) * sy)
        last_x, last_y = x, y
        time.sleep(.009)
    session.wait(.085)


def turn(session, direction, degrees=0):
    p = session.profile
    yaw, pitch = {"left": (-(degrees or p.turn), 0), "right": (degrees or p.turn, 0),
                  "up": (0, -(degrees or p.look)), "down": (0, degrees or p.look)}[direction]
    gain = degrees_per_count(p)
    with closing(pointer(session)) as device:
        move(session, device, yaw / gain, pitch / gain)
