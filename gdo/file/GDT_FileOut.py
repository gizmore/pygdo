from typing import Any

from gdo.base.Application import Application
from gdo.base.GDT import GDT


class GDT_FileOut(GDT):
    """
    Handle sending files to (http) clients.
    """
    _path: str
    _handle: Any = None
    _offset = 0
    _remaining: int | None = None

    def path(self, path: str, offset: int = 0, length: int | None = None):
        self.close()
        self._path = path
        self._offset = offset
        self._remaining = length
        return self

    def close(self):
        if self._handle is not None:
            self._handle.close()
            self._handle = None
        self._remaining = 0

    def __iter__(self):
        return self

    def __next__(self):
        if self._remaining == 0:
            self.close()
            raise StopIteration
        if self._handle is None:
            self._handle = open(self._path, 'rb')
        try:
            if self._offset:
                self._handle.seek(self._offset)
                self._offset = 0
            size = max(1, int(Application.config('file.block_size', '4096')))
            if self._remaining is not None:
                size = min(size, self._remaining)
            if chunk := self._handle.read(size):
                if self._remaining is not None:
                    self._remaining -= len(chunk)
                return chunk
        except Exception:
            self.close()
            raise
        self.close()
        raise StopIteration
