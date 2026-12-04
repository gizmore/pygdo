"""Ordinary same-account TCP reconnect, using the isolated PyGDO test DB."""
import asyncio
import secrets
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.base.ModuleLoader import ModuleLoader
from gdo.chat.method.say_in import say_in
from gdo.core.GDO_Server import GDO_Server


class TcpReconnectTest(IsolatedAsyncioTestCase):
    async def test_same_account_can_log_in_after_disconnect(self):
        root = Path(__file__).resolve().parents[1]
        Application.LOOP = asyncio.get_running_loop()
        Application.init(str(root), "protected/config_test.toml")
        self.assertEqual(Path(Application.CONFIG_PATH).resolve(), root / "protected/config_test.toml")
        Application.init_cli()
        loader = ModuleLoader.instance()
        loader.load_modules_db()
        self.assertIsNotNone(loader.get_module("login"),
                             "Test database needs the login module enabled before testing reconnect")
        loader.init_modules(True, True)
        loader.init_cli()
        db = Application.db()
        db.begin()
        self.addCleanup(db.rollback)
        server = GDO_Server.blank(dict(serv_name="fixture" + secrets.token_hex(4),
                                       serv_connector="tcp", serv_trigger="$")).insert()
        connector = server.get_connector()
        connector._sessions = {}
        # Production accept handler, real loopback sockets on a kernel-assigned port.
        listener = await asyncio.start_server(connector._accept_client, "127.0.0.1", 0)
        port = listener.sockets[0].getsockname()[1]
        username = "fixture" + secrets.token_hex(4)
        password = secrets.token_hex(16)
        async with listener:
            for attempt, expected in enumerate((b"registered and authenticated", b"authentication successful"), 1):
                with self.subTest(connection=attempt):
                    reader, writer = await asyncio.open_connection("127.0.0.1", port)
                    try:
                        self.assertEqual(await asyncio.wait_for(reader.readline(), 3), b"HELO\r\n")
                        writer.write(f"$tcpauth {username} {password}\r\n".encode())
                        await writer.drain()
                        try:
                            reply = await asyncio.wait_for(reader.readline(), 5)
                        except TimeoutError:
                            self.fail(f"connection {attempt}: HELO received, no authentication reply in 5s")
                        self.assertIn(expected, reply.lower())
                        if attempt == 1:
                            origin = server.get_user_by_name(username)
                            linked = await server.get_or_create_user("linked" + secrets.token_hex(4))
                            origin.save_val("user_link", linked.get_id())
                        else:
                            # The linked account is signed out and has no admin permission.
                            # The login belongs to this socket; it must not grant admin.
                            received = asyncio.get_running_loop().create_future()
                            publish = Application.EVENTS.publish

                            async def probe(event, *args, **kwargs):
                                if event == 'new_message' and args[0]._message == '$whoami' and not received.done():
                                    received.set_result(args[0]._env_user)
                                return await publish(event, *args, **kwargs)

                            with patch.object(Application.EVENTS, 'publish', side_effect=probe):
                                writer.write(b"$whoami\r\n")
                                await writer.drain()
                                effective = await asyncio.wait_for(received, 5)
                                await asyncio.wait_for(reader.readline(), 5)
                            self.assertEqual(linked.get_id(), effective.get_id())
                            self.assertTrue(effective.is_authenticated())
                            self.assertFalse(say_in().has_permission(effective, display_error=False))
                            self.assertFalse(linked.is_authenticated())
                    finally:
                        writer.close()
                        await writer.wait_closed()
