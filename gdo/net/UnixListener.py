"""Local transport for the existing TCP connector protocol (Linux)."""

import asyncio
import fcntl
import os
from pathlib import Path
import socket
import stat
import struct
import time


def peer_credentials(sock):
    return struct.unpack('=iII', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))


class UnixListener:
    def __init__(self, path, directory, identity, server):
        self.path = path
        self.directory = directory
        self.identity = identity
        self.server = server

    @classmethod
    async def open(cls, path, callback):
        path = Path(path)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        sock = None
        identity = None
        lock = None
        try:
            info = os.fstat(directory)
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise PermissionError('Unix socket requires an owned 0700 directory')
            lock = os.open(path.name + '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                           0o600, dir_fd=directory)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Keep all path operations inside the verified directory even if its parent is shared.
            address = f'/proc/self/fd/{directory}/{path.name}'
            await cls.retire_stale(directory, path.name, address)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(address)
            info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            identity = (info.st_dev, info.st_ino)
            os.chmod(path.name, 0o600, dir_fd=directory)

            async def accept(reader, writer):
                try:
                    _, uid, _ = peer_credentials(writer.get_extra_info('socket'))
                except (OSError, AttributeError):
                    writer.close()
                    return
                if uid != os.getuid():
                    writer.close()
                    return
                await callback(reader, writer)

            server = await asyncio.start_unix_server(accept, sock=sock, cleanup_socket=False)
            return cls(path, directory, identity, server)
        except BaseException:
            if sock is not None:
                sock.close()
            try:
                if identity is not None:
                    cls.remove_owned(directory, path.name, identity)
            finally:
                os.close(directory)
            raise
        finally:
            if lock is not None:
                os.close(lock)

    @staticmethod
    async def retire_stale(directory, name, address):
        try:
            original = os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        if not stat.S_ISSOCK(original.st_mode) or original.st_uid != os.getuid():
            raise PermissionError('unexpected Unix socket entry')
        try:
            async with asyncio.timeout(.5):
                _, writer = await asyncio.open_unix_connection(address)
        except ConnectionRefusedError:
            current = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (current.st_dev, current.st_ino) != (original.st_dev, original.st_ino):
                raise OSError('Unix socket changed during startup')
            os.rename(name, f'{name}.stale-{time.time_ns()}', src_dir_fd=directory, dst_dir_fd=directory)
        else:
            writer.close()
            await writer.wait_closed()
            raise OSError('Unix socket is already listening')

    @staticmethod
    def remove_owned(directory, name, identity):
        try:
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (info.st_dev, info.st_ino) == identity:
                os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass

    async def close(self):
        self.server.close()
        try:
            await self.server.wait_closed()
        finally:
            try:
                self.remove_owned(self.directory, self.path.name, self.identity)
            finally:
                os.close(self.directory)
