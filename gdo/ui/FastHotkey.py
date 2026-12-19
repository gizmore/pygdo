"""Local keypad shortcut client; the fast path only imports the standard library."""

import ctypes
import importlib.util
import os
import socket
import sys
import time
from pathlib import Path

class X11Key:
    """Query just the invoking key; never forward other pressed keys."""

    def __init__(self, keysym):
        self.x11 = ctypes.CDLL('libX11.so.6')
        for name, result, args in (
            ('XOpenDisplay', ctypes.c_void_p, [ctypes.c_char_p]),
            ('XCloseDisplay', ctypes.c_int, [ctypes.c_void_p]),
            ('XStringToKeysym', ctypes.c_ulong, [ctypes.c_char_p]),
            ('XKeysymToKeycode', ctypes.c_ubyte, [ctypes.c_void_p, ctypes.c_ulong]),
            ('XQueryKeymap', ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p]),
        ):
            method = getattr(self.x11, name)
            method.restype, method.argtypes = result, args
        self.display = self.x11.XOpenDisplay(None)
        if not self.display:
            raise OSError('X11 display unavailable')
        self.code = self.x11.XKeysymToKeycode(self.display, self.x11.XStringToKeysym(keysym.encode('ascii')))
        if not self.code:
            self.close()
            raise OSError('X11 key not found')
        self.bits = (ctypes.c_ubyte * 32)()

    def pressed(self):
        self.x11.XQueryKeymap(self.display, self.bits)
        return bool(self.bits[self.code // 8] & (1 << (self.code % 8)))

    def close(self):
        self.x11.XCloseDisplay(self.display)


def send_key(cli_script, slot, keysym):
    """Return False only when nothing could have been delivered."""
    if not sys.platform.startswith('linux'):
        return False
    try:
        tracker = X11Key(keysym)
    except OSError:
        return False
    # Running as an XFCE action does not load PyGDO or open a database.
    try:
        wire = Path(cli_script).resolve().parents[1] / 'gdo' / 'core' / 'LocalKeys.py'
        spec = importlib.util.spec_from_file_location('pygdo_key_wire', wire)
        if not spec or not spec.loader:
            return False
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except OSError:
            return False
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.settimeout(.2)
            try:
                peer.connect(module.address(cli_script))
            except OSError:
                return False
            try:
                peer.sendall(f'down {slot}\n'.encode('ascii'))
                result = peer.recv(1)
                if result == b'!':
                    return False
                if result == b'+':
                    deadline = time.monotonic() + 60
                    while tracker.pressed() and time.monotonic() < deadline:
                        time.sleep(.008)
                    peer.sendall(b'up\n')
            except OSError:
                pass  # Never repeat a possibly delivered press.
            return True
    finally:
        tracker.close()


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(2)
    sys.exit(0 if send_key(*sys.argv[1:]) else 1)
