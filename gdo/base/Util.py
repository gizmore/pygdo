from __future__ import annotations
import csv, gzip
from typing import Optional, List, IO
from decimal import Decimal, InvalidOperation

import string
import functools

import asyncio
from functools import lru_cache

import magic

import getpass
import hashlib
import os.path
import random
import re
import secrets
import shutil
import sys
import urllib.parse
from collections import OrderedDict
from html import unescape
from itertools import product
from typing import Sequence, Any

import msgspec.json

from gdo.base.Logger import Logger
from gdo.base.Render import Mode

from prompt_toolkit.shortcuts import print_formatted_text as pt_print
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.application.current import get_app_session
from prompt_toolkit.utils import get_cwidth

from gdo.base.WithPygdo import WithPygdo


ANSI_ESCAPE = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')


def terminal_wrap(text: str, width: int) -> str:
    """Wrap terminal text at whitespace without counting ANSI escape codes.

    Terminals otherwise hard-wrap a long ``$help`` response at their pane
    boundary, which can split command names one character at a time.  Leave a
    column spare for the terminal's auto-wrap behaviour and insert our own
    newlines only between words.  A single word wider than the pane naturally
    remains intact as far as the terminal permits.
    """
    if width < 1:
        return text

    lines: list[str] = []
    line = ''
    line_width = 0
    word = ''
    word_width = 0
    whitespace = ''

    def flush_word() -> None:
        nonlocal line, line_width, word, word_width, whitespace
        if not word:
            return
        gap_width = get_cwidth(whitespace)
        if line and line_width + gap_width + word_width > width:
            lines.append(line)
            line = word
            line_width = word_width
        else:
            line += whitespace + word
            line_width += gap_width + word_width
        word = ''
        word_width = 0
        whitespace = ''

    index = 0
    while index < len(text):
        if match := ANSI_ESCAPE.match(text, index):
            word += match.group(0)
            index = match.end()
            continue
        char = text[index]
        index += 1
        if char == '\n':
            flush_word()
            lines.append(line)
            line = ''
            line_width = 0
            whitespace = ''
        elif char.isspace():
            flush_word()
            if line:
                whitespace += char
        else:
            word += char
            word_width += get_cwidth(char)

    flush_word()
    if line or not lines:
        lines.append(line)
    return '\n'.join(lines)


def gdo_print(s: str, end="\n"):
    # Prompt-toolkit prints through the active tmux/terminal output.  Its
    # auto-wrap is character based, so wrap beforehand using that output's
    # current pane width.
    columns = get_app_session().output.get_size().columns
    pt_print(ANSI(terminal_wrap(s, max(1, columns - 1))), end=end)


def hdr(name: str, value: str):
    WithPygdo.application().header(name, value)


def html(s: str, mode: Mode = Mode.render_html):
    return Strings.html(s, mode)


def urlencode(s: str):
    return urllib.parse.quote_plus(s)


def jsn(obj: any):
    return msgspec.json.encode(obj)

def bytelen(s: str, encoding: str = 'utf-8') -> int:
    """
    Get size of a string in bytes without codecs
    By ChatGPT and gizmore :)
    """
    if isinstance(s, bytes):
        return len(s)

    return len(s.encode(encoding))


def err(key: str, args: tuple = None, title: str = 'PyGDO'):
    error = WithPygdo.gdt_error()().text(key, args).title_raw(title)
    WithPygdo.application().get_page()._top_bar.add_field(error)


def err_raw(message: str, title: str = 'PyGDO'):
    err('%s', (message,))


def msg(key: str, args: tuple = None, title: str = 'PyGDO', no_log: bool = False):
    from gdo.ui.GDT_Success import GDT_Success
    message = WithPygdo.gdt_success()().text(key, args).title_raw(title).no_log(no_log)
    WithPygdo.application().get_page()._top_bar.add_field(message)


def dump(*obj: any):
    from gdo.base.Logger import Logger
    for o in obj:
        msg = jsn(o)
        Logger.debug(msg)
        err_raw(msg)

@lru_cache(maxsize=None)
def get_module(module_name: str):
    from gdo.base.ModuleLoader import ModuleLoader
    return ModuleLoader.instance().get_module(module_name)

def module_enabled(module_name: str) -> bool:
    if module := get_module(module_name):
        return module.is_enabled()
    return False

def module_config_var(module_name: str, var_name: str) -> str:
    return get_module(module_name).get_config_val(var_name)

def module_config_value(module_name: str, var_name: str) -> Any:
    return get_module(module_name).get_config_value(var_name)

class CLI:

    @staticmethod
    async def get_current_user():
        from gdo.core.connector.Bash import Bash
        name = os.environ.get('PYGDO_USER') or getpass.getuser()
        return await Bash.get_server().get_or_create_user(name)

class StringsUtil:

    UTF8_LOOKALIKES = str.maketrans({
        'a': 'а', 'c': 'с', 'e': 'е', 'i': 'і', 'j': 'ј', 'o': 'о', 'p': 'р', 's': 'ѕ', 'x': 'х', 'y': 'у',
        'A': 'А', 'B': 'Β', 'C': 'С', 'E': 'Е', 'H': 'Н', 'I': 'І', 'J': 'Ј', 'K': 'Κ', 'M': 'Μ', 'N': 'Ν',
        'O': 'О', 'P': 'Р', 'S': 'Ѕ', 'T': 'Τ', 'X': 'Χ', 'Y': 'Υ', 'Z': 'Ζ',
    })

    @staticmethod
    def utf8obfuscate(s: str) -> str:
        """Keep text readable while preventing ASCII-only nickname highlights."""
        return s.translate(StringsUtil.UTF8_LOOKALIKES)

    UTF8_LOOKALIKES_REVERSE = str.maketrans({
        value: key
        for key, value in {
            'a': 'а', 'c': 'с', 'e': 'е', 'i': 'і', 'j': 'ј', 'o': 'о', 'p': 'р', 's': 'ѕ', 'x': 'х', 'y': 'у',
            'A': 'А', 'B': 'Β', 'C': 'С', 'E': 'Е', 'H': 'Н', 'I': 'І', 'J': 'Ј', 'K': 'Κ', 'M': 'Μ', 'N': 'Ν',
            'O': 'О', 'P': 'Р', 'S': 'Ѕ', 'T': 'Τ', 'X': 'Χ', 'Y': 'Υ', 'Z': 'Ζ',
        }.items()
    })

    @staticmethod
    def utf8deobfuscate(s: str) -> str:
        """Recover ASCII input copied from an obfuscated display name."""
        return s.translate(StringsUtil.UTF8_LOOKALIKES_REVERSE)


class Strings(StringsUtil):

    @staticmethod
    def seo(value: str) -> str:
        """Turn text into an ASCII-only, underscore-separated SEO token."""
        return re.sub(r'[^A-Za-z0-9]+', '_', value or '').strip('_')

    @staticmethod
    def substr_from(s: str, frm: str, default='') -> str:
        """Return substring from the first occurrence of `frm` in `s`, or `default` if `frm` is not found."""
        index = s.find(frm)
        return s[index + len(frm):] if index >= 0 else default

    @staticmethod
    def substr_to(s: str, to: str, default='') -> str:
        """Return substring up to (excluding) the first occurrence of `to` in `s`, or `default` if `to` is not found."""
        index = s.find(to)
        return s[:index] if index >= 0 else default

    @staticmethod
    def rsubstr_from(s: str, frm: str, default='') -> str:
        """Return substring from the last occurrence of `frm` in `s`, or `default` if `frm` is not found."""
        index = s.rfind(frm)
        return s[index + len(frm):] if index >= 0 else default

    @staticmethod
    def rsubstr_to(s: str, to: str, default='') -> str:
        """Return substring up to (excluding) the last occurrence of `to` in `s`, or `default` if `to` is not found."""
        index = s.rfind(to)
        return s[:index] if index >= 0 else default

    HTML_ESCAPE_TABLE = str.maketrans({
        '&': '&amp;',
        '"': '&quot;',
        "'": '&#039;',
        '<': '&lt;',
        '>': '&gt;',
    })

    @staticmethod
    def html(s: str, mode: Mode = Mode.render_html) -> str:
        if mode.is_html() and s is not None:
            return s.translate(Strings.HTML_ESCAPE_TABLE)
        return s or ''

    PATTERN_HTML2TEXT_A = re.compile(r'<a\s*href="([^"]+)">([^"]+)</a>', re.IGNORECASE)
    PATTERN_HTML2TEXT_T = re.compile(r'<[^>]+>')
    PATTERN_BR2NL = re.compile(r'<\s*br\s*/?\s*>', re.IGNORECASE)

    @classmethod
    def html_to_text(cls, html: str):
        html = cls.PATTERN_HTML2TEXT_A.sub(r'\1 (\2)', html)
        html = cls.br2nl(html)
        html = cls.PATTERN_HTML2TEXT_T.sub('', html)
        return unescape(html)

    @classmethod
    def br2nl(cls, s: str):
        return cls.PATTERN_BR2NL.sub('\n', s)

    @classmethod
    def split_boundary(cls, text: str, chunk_size: int):
        """
        (c) ChatGPT
        """
        # Check if the text is shorter than the chunk size
        if len(text) <= chunk_size:
            return [text]

        # Find the nearest word boundary to the chunk size
        boundary_index = chunk_size
        while boundary_index > 0 and not text[boundary_index].isspace():
            boundary_index -= 1

        # If no word boundary was found, split at the chunk size
        if boundary_index == 0:
            return [text[:chunk_size]] + cls.split_boundary(text[chunk_size:], chunk_size)

        # Otherwise, split at the word boundary
        return [text[:boundary_index]] + cls.split_boundary(text[boundary_index:], chunk_size)

    @classmethod
    def regex_first(cls, pattern: str, string: str):
        """
        Get the first matching group value of a string match
        """
        match = re.search(pattern, string)
        return match.group(1) if match else None

    @staticmethod
    def replace_all(s: str, replace: dict):
        for search, r in replace.items():
            s = s.replace(search, r)
        return s


class Files:

    @classmethod
    def exists(cls, path: str) -> bool:
        return os.path.exists(path)

    @classmethod
    def human_file_size(cls, num: int, div: int = 1000, suffix: str = "B") -> str:
        num = int(num or 0)
        for unit in ("", "Ki", "Mi", "Gi", "Ti", "Pi", "Ei", "Zi"):
            if num < div:
                return f"{num:3.1f}{unit}{suffix}"
            num /= div
        return f"{num:.1f}Yi{suffix}"

    @classmethod
    def human_to_file_size(cls, value: str | int | float | None, div: int = 1000) -> int | None:
        """Convert a human-readable file size into an integral byte count."""
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return int(value) if value >= 0 else None
        match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*([kmgtpezy]?)(?:i)?b?\s*', value, re.IGNORECASE)
        if not match:
            return None
        number, unit = match.groups()
        try:
            multiplier = Decimal(div) ** ('kmgtpezy'.index(unit.lower()) + 1) if unit else Decimal(1)
            result = Decimal(number) * multiplier
        except (InvalidOperation, ValueError):
            return None
        return int(result)

    @classmethod
    def is_file(cls, path: str) -> bool:
        return os.path.isfile(path)

    @classmethod
    def is_dir(cls, path: str) -> bool:
        return os.path.isdir(path)

    @classmethod
    def empty_dir(cls, path: str) -> bool:
        cls.delete_dir(path)
        return cls.create_dir(path)

    @classmethod
    def delete_dir(cls, path: str, allow_non_exist=True) -> bool:
        if not Files.is_dir(path):
            return allow_non_exist
        shutil.rmtree(path)
        return True

    @classmethod
    def create_dir(cls, path: str, mode: int=0) -> bool:
        chmod = mode or int(WithPygdo.application().config('file.mode.dir', "0o0700"), 0)
        created = []
        parent = os.path.normpath(path)
        while not os.path.exists(parent):
            created.append(parent)
            new_parent = os.path.dirname(parent)
            if not new_parent or new_parent == parent:
                break
            parent = new_parent
        old_umask = os.umask(0)
        try:
            os.makedirs(path, mode=chmod, exist_ok=True)
        finally:
            os.umask(old_umask)
        for dir_name in reversed(created):
            os.chmod(dir_name, chmod)
        return True

    @classmethod
    async def acreate_dir(cls, dir_name: str, exist_ok: bool = True) -> bool:
        mode = WithPygdo.application().config('file.mode.dir', "0o0700")
        mode = int(mode, 0) if isinstance(mode, str) else int(mode)
        await asyncio.to_thread(os.makedirs, dir_name, exist_ok=exist_ok, mode=mode)
        return True

    @classmethod
    def remove(cls, path: str) -> bool:
        if os.path.isfile(path):
            os.remove(path)
            return True
        return False

    @classmethod
    def touch(cls, path: str, mode: int=0, create: bool = True) -> bool:
        if create and not os.path.isfile(path):
            cls.put_contents(path, '', mode)
            return True
        time = WithPygdo.application().TIME
        os.utime(path, (time, time))
        return True

    @classmethod
    def copy(cls, src: str, dst: str) -> bool:
        # This utility copies application data, not ownership or mode bits.
        # ``shutil.copy`` also calls copymode(), which fails when a shared
        # storage file was originally created by another service account.
        shutil.copyfile(src, dst)
        return True

    @classmethod
    def move(cls, src: str, dst: str, create_dir: bool=False) -> bool:
        if create_dir and '/' in dst:
            cls.create_dir(Strings.rsubstr_to(dst, '/'))
        shutil.move(src, dst)
        return True

    @classmethod
    def put_contents(cls, path: str, contents: str|bytes, mode: int = 0) -> bool:
        data = contents.encode() if isinstance(contents, str) else contents
        os.makedirs(os.path.dirname(path), exist_ok=True)
        old_umask = os.umask(0)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode or int(WithPygdo.application().config('file.mode.file', 0o600), 0))
        finally:
            os.umask(old_umask)
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        return True

    @classmethod
    def append_content(cls, path: str, contents: str|bytes) -> bool:
        contents = contents.encode() if isinstance(contents, str) else contents
        with open(path, "ab") as f:
            f.write(contents)
        return True


    @staticmethod
    def get_contents(path: str, throw: bool = True):
        try:
            with open(path, 'r', encoding='UTF-8') as f:
                return f.read()
        except FileNotFoundError as ex:
            if throw:
                raise ex
            return ''

    EXT_TYPES = {'css': 'text/css', 'js': 'application/javascript', 'ico': 'image/x-icon'}

    @staticmethod
    @functools.lru_cache()
    def mime(path: str) -> str:
        ext = Strings.rsubstr_from(path, '.')
        return Files.EXT_TYPES[ext] if ext in Files.EXT_TYPES else magic.from_file(path, mime=True)

    @staticmethod
    def size(path: str) -> int:
        return os.path.getsize(path)

    @classmethod
    def dir_size_recursive(cls, dir_name: str) -> int:
        total_size = 0
        with os.scandir(dir_name) as entries:
            for entry in entries:
                try:
                    if entry.is_file(follow_symlinks=False):
                        total_size += entry.stat().st_size
                    elif entry.is_dir(follow_symlinks=False):
                        total_size += cls.dir_size_recursive(entry.path)
                except PermissionError as ex:
                    Logger.exception(ex, 'PermissionError for '+entry.path)
        return total_size

    @classmethod
    def md5(cls, path: str) -> str:
        hash_md5 = hashlib.md5()
        block_size = int(WithPygdo.application().config('file.block_size', "4096"))
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(block_size), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()

    @classmethod
    def dirname(cls, path: str) -> str:
        return os.path.dirname(path)

    @classmethod
    def move(cls, src: str, dest: str) -> bool:
        os.rename(src, dest)
        return True

    @classmethod
    def copy_dir(cls, src: str, dest: str, copy_function=shutil.copyfile):
        """Copy a directory tree without imposing source metadata on its target."""
        for root, _dirs, files in os.walk(src):
            target_dir = os.path.join(dest, os.path.relpath(root, src))
            os.makedirs(target_dir, exist_ok=True)
            for filename in files:
                copy_function(
                    os.path.join(root, filename),
                    os.path.join(target_dir, filename),
                )
        return True


class Arrays:
    """
    List and Dictionary utilities.
    """
    @classmethod
    def walk(cls, dictionary: dict, path: str):
        """
        Access a nested dictionary via a path separated by dot.
        """
        keys = path.split('.')
        value = dictionary
        for key in keys:
            value = value.get(key)
            if value is None:
                return None
        return value

    @classmethod
    def reverse_dict(cls, dic: dict) -> dict:
        """
        Reverse a dictionary.
        """
        return OrderedDict(reversed(list(dic.items())))

    @classmethod
    def unique(cls, lst: list) -> list:
        """
        Return only unique items of a list
        """
        return list(set(lst))

    @classmethod
    def chunkify(cls, lst: list, chunk_size: int) -> list:
        """
        Split a list into chunks of a specified size.

        Args:
            lst (list): The list to split.
            chunk_size (int): The size of each chunk.

        Returns:
            list: A list of lists, each containing elements of the original list in chunks.
        """
        return [lst[i:i + chunk_size] for i in range(0, len(lst), chunk_size)]

    @classmethod
    def recursive_map(cls, seq, func, out=''):
        for item in seq:
            if isinstance(item, Sequence):
                yield type(item)
                cls.recursive_map(item, func)
            else:
                yield func(item)

    @classmethod
    def map_dict_values_only(cls, f: callable, dic: dict) -> dict:
        """
        Map a dict recursively but only touch values.
        """
        for key, val in dic.items():
            if isinstance(val, dict):
                dic[key] = cls.map_dict_values_only(f, val)
            else:
                dic[key] = f(val)
        return dic

    @classmethod
    def dict_index(cls, dic: dict[str, any], value):
        index_no = list(dic.values()).index(value)
        return list(dic.keys())[index_no]

    @classmethod
    def human_join(cls, lst: list[str], conn: str = 'and') -> str:
        from gdo.base.Trans import t
        if len(lst) == 0:
            return ''
        elif len(lst) == 1:
            return lst[0]
        else:
            return f"{', '.join(lst[:-1])} {t(conn)} {lst[-1]}"

    @classmethod
    def empty(cls, vals: list[str]) -> bool:
        return not vals or len(vals) == 0 or (len(vals) == 1 and not vals[0])

    @classmethod
    def mem_size(cls, obj: any, seen: set[any] = None) -> int:
        """Recursively find size of objects in bytes."""
        size = sys.getsizeof(obj)
        if seen is None:
            seen = set()
        obj_id = id(obj)
        if obj_id in seen:
            return 0
        seen.add(obj_id)
        if isinstance(obj, dict):
            size += sum(cls.mem_size(k, seen) + cls.mem_size(v, seen) for k, v in obj.items())
        elif isinstance(obj, (list, tuple, set, frozenset)):
            size += sum(cls.mem_size(i, seen) for i in obj)
        return size

    @staticmethod
    def extend_unknown(target: dict, source: dict) -> dict:
        """Extend target with keys from source, but only if they are not already present."""
        for k, v in source.items():
            target.setdefault(k, v)
        return target


class Random:

    # Keep one representative of easily confused groups such as B/8, S/5
    # and Z/2. O/0 and I/L/1 are omitted entirely.
    READABLE_CODE_ALPHABET = '23456789ACDEFHJKMNPQRTUVWXY'

    _seed: int
    _old_state: any

    def __init__(self, seed: int):
        self._seed = seed
        self._old_state = random.getstate()

    def __enter__(self):
        Random.init(self._seed)

    def __exit__(self, *a):
        random.setstate(self._old_state)

    @staticmethod
    def init(seed: int):
        random.seed(seed)

    @staticmethod
    def token(length: int):
        return secrets.token_hex(length)

    @classmethod
    def readable_code(cls, length: int) -> str:
        """Generate an uppercase code meant to be transcribed by a person."""
        return ''.join(secrets.choice(cls.READABLE_CODE_ALPHABET) for _ in range(length))

    @staticmethod
    def rand(lo: int = 0, hi: int = sys.maxsize):
        return lo + secrets.randbelow(hi - lo + 1)

    @staticmethod
    def randf(lo: float = 0.0, hi: float = 1.0):
        r = secrets.randbits(53) / (1 << 53)
        return lo + (hi - lo) * r

    @staticmethod
    def mrand(lo: int = 0, hi: int = sys.maxsize):
        return random.randint(lo, hi)

    @staticmethod
    def mrandf(lo: float = None, hi: float = None):
        if lo is None:
            lo = -sys.float_info.max
        if hi is None:
            hi = sys.float_info.max
        return random.uniform(lo, hi)

    @staticmethod
    def dict_key(dic: dict):
        """
        Return a random dictionary key
        """
        keys = list(dic.keys())
        return Random.list_item(keys)

    @staticmethod
    def list_item(lst: list):
        if lst:
            index = Random.mrand(0, len(lst) - 1)
            return lst[index]
        return None


class Permutations:
    def __init__(self, values: list[list[int|str|float]]):
        self.values = values
        self.count = self.count_permutations(values)
        self.last_permutation = [0] * len(values)

    @staticmethod
    def count_permutations(values):
        return len(list(product(*values)))

    def generate(self):
        yield self.get_current_permutation()
        for _ in range(1, self.count):
            self.update_next_permutation()
            yield self.get_current_permutation()

    def get_current_permutation(self):
        return [self.values[i][self.last_permutation[i]] for i in range(len(self.values))]

    def update_next_permutation(self):
        for i in range(len(self.values)):
            self.last_permutation[i] += 1
            if self.last_permutation[i] < len(self.values[i]):
                break
            self.last_permutation[i] = 0


class NumericUtil:

    DIGITS = string.digits + string.ascii_uppercase + string.ascii_lowercase + "+/"
    DIGITS_BASE64 = string.ascii_uppercase + string.ascii_lowercase + string.digits + "+/"

    @staticmethod
    def clamp(num, _min=None, _max=None):
        if _min is not None and num < _min: return _min
        if _max is not None and num > _max: return _max
        return num

    @staticmethod
    def output_prefix(base: int) -> str:
        return {2: '0b', 8: '0o', 16: '0x'}.get(base, '')

    @staticmethod
    def to_base(n: int, base: int, charset: str = DIGITS) -> str:
        if n == 0:
            return charset[0]
        neg = n < 0
        n = abs(n)
        result = []
        while n > 0:
            result.append(charset[n % base])
            n //= base
        if neg:
            result.append('-')
        return ''.join(reversed(result))

    @staticmethod
    def from_base(s: str, base: int, charset: str = DIGITS) -> int:
        s = s.strip()
        neg = 1
        if s.startswith('-'):
            neg = -1
            s = s[1:]
        num = 0
        for char in s:
            if char not in charset:
                raise ValueError(f"Invalid character {char} for NumericUtil encoding")
            num = num * base + charset.index(char)
        return num * neg


class CSV:

    @staticmethod
    def gzopen(path: str, encoding: str = 'utf-8') -> IO[str]:
        return gzip.open(path, 'rt', encoding=encoding, newline='')

    @staticmethod
    def parseGZLine(fp: IO[str]) -> Optional[List[str]]:
        try:
            return next(csv.reader(fp))
        except StopIteration:
            return None
