import asyncio
import os
import subprocess
import sys
import unittest
import uuid
from unittest.mock import AsyncMock

from gdo.core.LocalKeys import address, listen


class SocketChecks(unittest.TestCase):
    async def press_release(self):
        script = '/tmp/' + uuid.uuid4().hex
        events = asyncio.Queue()

        async def publish(event, key):
            events.put_nowait((event, key))

        async with await listen(script, {os.geteuid()}, {'NUM_1'}, publish):
            first, primary = await asyncio.open_unix_connection(address(script))
            primary.write(b'down NUM_1\n')
            self.assertEqual(b'+', await first.readexactly(1))
            self.assertEqual(('key_down', 'NUM_1'), await asyncio.wait_for(events.get(), 1))
            repeat, duplicate = await asyncio.open_unix_connection(address(script))
            duplicate.write(b'down NUM_1\n')
            self.assertEqual(b'=', await repeat.readexactly(1))
            duplicate.close()
            await duplicate.wait_closed()
            primary.write(b'up\n')
            self.assertEqual(('key_up', 'NUM_1'), await asyncio.wait_for(events.get(), 1))
            self.assertTrue(events.empty())
            primary.close()
            await primary.wait_closed()

    async def unauthorized(self):
        script = '/tmp/' + uuid.uuid4().hex
        publish = AsyncMock()
        async with await listen(script, set(), {'NUM_1'}, publish):
            reader, writer = await asyncio.open_unix_connection(address(script))
            self.assertEqual(b'!', await reader.readexactly(1))
            writer.close()
            await writer.wait_closed()
        publish.assert_not_awaited()


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux peer credentials and abstract Unix sockets required')
class LocalKeyTest(unittest.TestCase):
    def run_isolated(self, check):
        # The database integration tests patch asyncio globally with
        # nest_asyncio; run real sockets on the native loop used by Dog.
        result = subprocess.run([sys.executable, '-m', 'gdo.core.test.test_local_keys', check],
                                timeout=5, capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_real_socket_delivers_press_release_and_suppresses_repeat(self):
        self.run_isolated('press_release')

    def test_unauthorized_peer_cannot_publish(self):
        self.run_isolated('unauthorized')


if __name__ == '__main__':
    asyncio.run(getattr(SocketChecks(), sys.argv[1])())
