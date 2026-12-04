"""Stage sequential browser uploads in one private slot per session and field."""

import fcntl
import json
import re
from pathlib import Path

from gdo.base.Util import Files


CHUNK_BYTES = 512 * 1024
DEFAULT_MAX_BYTES = 1024 ** 3


class ChunkError(ValueError):
    def __init__(self, status='400 Bad Request'):
        self.status = status


def staged_directory(directory: str) -> str:
    root = Path(directory)
    staged = root / '.flow'
    return str(staged if (staged / '0').is_file() else root) + '/'


def upload_chunk(directory, upload_id, offset, total, name, data, max_bytes=0):
    if not re.fullmatch(r'[0-9a-f]{32}', upload_id):
        raise ChunkError()
    if not all(re.fullmatch(r'[0-9]{1,14}', value) for value in (offset, total)):
        raise ChunkError()
    offset, total = int(offset), int(total)
    if total > (max_bytes or DEFAULT_MAX_BYTES):
        raise ChunkError('413 Content Too Large')
    expected = min(CHUNK_BYTES, total - offset)
    if offset % CHUNK_BYTES or offset >= max(1, total) or len(data) != expected:
        raise ChunkError()
    name = Path(name.replace('\\', '/')).name
    if not name or len(name.encode('utf-8')) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise ChunkError()

    root = Path(directory)
    if offset and not root.is_dir():
        raise ChunkError('409 Conflict')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / '.flow-lock').open('ab') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        work = root / '.flow'
        work.mkdir(mode=0o700, exist_ok=True)
        meta = work / 'metadata'
        partial = work / (upload_id + '.part')
        complete = work / '0'
        new = [upload_id, total, name]
        previous = json.loads(meta.read_text(encoding='utf-8')) if meta.is_file() else None
        if previous != new:
            if offset or (previous and previous[0] == upload_id):
                raise ChunkError('409 Conflict')
            # A fresh selection replaces the previous staged selection only.
            complete.unlink(missing_ok=True)
            if previous:
                (work / (previous[0] + '.part')).unlink(missing_ok=True)
            partial.write_bytes(b'')
            temporary = work / 'metadata.tmp'
            temporary.write_text(json.dumps(new), encoding='utf-8')
            temporary.replace(meta)

        payload = complete if complete.is_file() else partial
        received = payload.stat().st_size
        if offset < received:
            with payload.open('rb') as stream:
                stream.seek(offset)
                if stream.read(len(data)) != data:
                    raise ChunkError('409 Conflict')
        elif offset > received:
            raise ChunkError('409 Conflict')
        elif payload == partial:
            with partial.open('ab') as stream:
                stream.write(data)

        if partial.is_file() and partial.stat().st_size == total:
            (work / 'mime').write_text(Files.mime(str(partial)), encoding='utf-8')
            (work / 'name').write_text(name, encoding='utf-8')
            partial.replace(complete)
