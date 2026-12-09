"""Bounded local key edges for Dog, with no keyboard capture in the server."""

import hashlib
import os
import socket
import struct

DEFAULT_CONFIG = 'protected/config.toml'


def address(cli_script):
    digest = hashlib.sha256(os.fsencode(os.path.realpath(cli_script))).hexdigest()[:32]
    return '\0pygdo-keys-' + digest


async def listen(cli_script, allowed_uids, allowed_keys, publish):
    import asyncio

    held = set()
    keys = {key.encode('ascii') for key in allowed_keys}

    async def handle(reader, writer):
        edge = None
        try:
            peer = writer.get_extra_info('socket')
            credential = struct.Struct('iII')
            _, uid, _ = credential.unpack(peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, credential.size))
            if uid not in allowed_uids:
                writer.write(b'!')
                return
            data = (await asyncio.wait_for(reader.readuntil(b'\n'), timeout=.2))[:-1]
            if not data.startswith(b'down ') or data[5:] not in keys:
                writer.write(b'!')
                return
            key = data[5:].decode('ascii')
            if key in held:
                writer.write(b'=')  # X11 auto-repeat must not start another clip.
                return
            edge = key
            held.add(edge)
            writer.write(b'+')
            await writer.drain()
            await publish('key_down', key)
            # One held key per connection. EOF is also a release, so a client
            # crash or a lost X connection cannot leave a jingle latched on.
            await asyncio.wait_for(reader.readuntil(b'\n'), timeout=60)
        except (OSError, EOFError, TimeoutError, asyncio.LimitOverrunError):
            pass
        finally:
            try:
                if edge is not None:
                    try:
                        await publish('key_up', edge)
                    finally:
                        held.remove(edge)
            finally:
                writer.close()

    return await asyncio.start_unix_server(handle, path=address(cli_script), backlog=16, limit=64)
