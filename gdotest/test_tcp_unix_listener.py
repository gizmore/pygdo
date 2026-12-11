import asyncio
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from gdo.net.UnixListener import UnixListener


class TcpUnixListenerTest(IsolatedAsyncioTestCase):
    async def test_opens_private_socket_with_the_same_stream_callback(self):
        async def handler(reader, writer):
            try:
                writer.write(b'HELO\r\n')
                await writer.drain()
                self.assertEqual(await reader.readline(), b'$tcpauth fixture local-test\n')
            finally:
                writer.close()

        with TemporaryDirectory() as root:
            path = Path(root) / 'dog' / 'dog.sock'
            listener = await UnixListener.open(path, handler)
            try:
                self.assertEqual(0o700, path.parent.stat().st_mode & 0o777)
                self.assertEqual(0o600, path.stat().st_mode & 0o777)
                reader, writer = await asyncio.open_unix_connection(path)
                writer.write(b'$tcpauth fixture local-test\n')
                await writer.drain()
                self.assertEqual(await reader.read(), b'HELO\r\n')
                writer.close()
                await writer.wait_closed()
            finally:
                await listener.close()
            self.assertFalse(path.exists())

    async def test_foreign_unix_uid_is_not_passed_to_tcp_session(self):
        async def unexpected(_reader, _writer):
            self.fail('unexpected client reached the TCP handler')

        with (TemporaryDirectory() as root,
              patch('gdo.net.UnixListener.peer_credentials', return_value=(10, 4_294_967_294, 10))):
            path = Path(root) / 'dog.sock'
            listener = await UnixListener.open(path, unexpected)
            try:
                reader, writer = await asyncio.open_unix_connection(path)
                self.assertEqual(await asyncio.wait_for(reader.read(), 1), b'')
                writer.close()
                await writer.wait_closed()
            finally:
                await listener.close()

    async def test_stale_socket_is_archived_but_other_entries_are_left_alone(self):
        accepted = asyncio.Event()

        async def unused(_reader, writer):
            writer.close()
            await writer.wait_closed()
            accepted.set()

        with TemporaryDirectory() as root:
            path = Path(root) / 'dog.sock'
            original = path.with_name('original')
            original.write_text('leave me alone', encoding='ascii')
            path.symlink_to(original)
            with self.assertRaises(PermissionError):
                await UnixListener.open(path, unused)
            self.assertTrue(path.is_symlink())
            self.assertEqual('leave me alone', original.read_text())
            path.unlink()
            with socket.socket(socket.AF_UNIX) as stale:
                stale.bind(str(path))
            listener = await UnixListener.open(path, unused)
            self.assertEqual(1, len(list(path.parent.glob('dog.sock.stale-*'))))
            try:
                with self.assertRaises(OSError):
                    await UnixListener.open(path, unused)
                await asyncio.wait_for(accepted.wait(), 1)
                self.assertTrue(path.is_socket())
            finally:
                await listener.close()
