"""Desktop shortcuts, expressed as e.g. Ctrl+Alt+q or XF86Calculator."""
import re
import os
import shlex
import subprocess
import sys
from pathlib import Path

from gdo.core.GDT_String import GDT_String


class GDT_Keystroke(GDT_String):
    MODS = {'ctrl': 'Primary', 'alt': 'Alt', 'shift': 'Shift', 'super': 'Super'}
    KEY = r'(?:XF86[A-Za-z0-9_]+|F(?:[1-9]|[12]\d|3[0-5])|KP_[A-Za-z0-9_]+|Pause|Scroll_Lock|Print)'

    def __init__(self, name):
        super().__init__(name)
        self.maxlen(48)

    @classmethod
    def parse(cls, value):
        *mods, key = value.split('+')
        mods = [m.lower() for m in mods]
        if len(set(mods)) != len(mods) or not set(mods) <= cls.MODS.keys():
            raise ValueError('Invalid shortcut modifier')
        if re.fullmatch('[a-zA-Z0-9]', key) and set(mods) - {'shift'}:
            key = key.lower()
        elif not re.fullmatch(cls.KEY, key, re.ASCII):
            raise ValueError('Invalid shortcut key')
        return ''.join(f'<{v}>' for k, v in cls.MODS.items() if k in mods) + key, key

    def validate(self, val):
        if not super().validate(val):
            return False
        if val:
            try:
                self.parse(val)
            except ValueError:
                return self.error('err_str_pattern', ('XF86Calculator, F9, Ctrl+Alt+q',))
        return True


def install_shortcut(script, action, value):
    """Update only our own XFCE bindings. Never replace another command."""
    if not os.geteuid() or not os.getenv('DISPLAY') or not os.getenv('DBUS_SESSION_BUS_ADDRESS', '').startswith('unix:'):
        return False
    script = str(Path(script).resolve())
    if not re.fullmatch('[A-Z][A-Z0-9_]{0,39}', action):
        raise ValueError('Invalid shortcut action')
    prefix = [sys.executable, str(Path(__file__).with_name('FastHotkey.py')), str(script), action]
    query = ['xfconf-query', '-c', 'xfce4-keyboard-shortcuts']
    def run(*args):
        return subprocess.run([*query, *args], capture_output=True, text=True, timeout=3, check=True).stdout

    accel, key = GDT_Keystroke.parse(value) if value else ('', '')
    target = '/commands/custom/' + accel
    owned = set()
    for line in run('-lv').splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        name, command = parts
        try:
            ours = shlex.split(command)[1:-1] == prefix[1:]
        except ValueError:
            ours = False
        if ours and name.startswith('/commands/custom/'):
            owned.add(name)
        elif accel and name.split('/')[-1].replace('<Control>', '<Primary>') == accel:
            return False
    if value:
        run('-p', target, *([] if target in owned else ['-n', '-t', 'string']), '-s', shlex.join(prefix + [key]))
    for name in owned - {target}:
        run('-p', name, '-r')
    return True
