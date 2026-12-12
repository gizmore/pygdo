import asyncio
import os
import signal
import sys
import time
from functools import lru_cache

from gdo.base.Application import Application
from gdo.base.Database import Database
from gdo.base.GDT import GDT
from gdo.base.IPC import IPC
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.Util import Files
from gdo.core.Connector import Connector
from gdo.core.GDO_Permission import GDO_Permission
from gdo.core.GDO_Server import GDO_Server
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_UInt import GDT_UInt
from gdo.core.method.die import die
from gdo.date.GDT_Duration import GDT_Duration
from gdo.date.Time import Time


class launch(Method):

    SERVERS: list[GDO_Server] = []
    LAUNCH_LEVEL = 0

    _signaled: bool

    def __init__(self):
        super().__init__()
        self._signaled = False

    @classmethod
    def gdo_trigger(cls) -> str:
        return 'launch'

    def gdo_user_permission(self) -> str | None:
        return GDO_Permission.OWNER

    def gdo_connectors(self) -> str:
        return 'bash'

    def gdo_transactional(self) -> bool:
        return False

    def gdo_parameters(self) -> list[GDT]:
        return [
            GDT_Bool('force').not_null().initial('0'),
            GDT_UInt('coward').pattern(r'^[0-3]$').max(3).tooltip('tt_launch_coward'),
            GDT_Duration('dog_msleep').not_null().initial('25ms'),
        ]

    def is_forced(self) -> bool:
        return self.param_value('force')

    def sleep_ms(self) -> float:
        return self.param_value('dog_msleep')

    async def gdo_execute(self) -> GDT:
        if self.is_forced():
            Files.remove(self.lock_path())
        if self.is_running():
            return self.err('err_dog_already_running')
        level = self.param_value('coward')
        core = self.gdo_module()
        lock_path = self.lock_path()
        Files.put_contents(lock_path, str(os.getpid()))
        try:
            if level is not None:
                await core.save_config_val('launch_level', str(level))
            type(self).LAUNCH_LEVEL = core.get_config_value('launch_level')
            Application.IS_DOG = True
            signal.signal(signal.SIGUSR1, self.handle_sigusr1)
            IPC.send('base.ipc_dogpid')
            await self.mainloop()
        finally:
            type(self).LAUNCH_LEVEL = 0
            Files.remove(lock_path)
        if Application.RESTARTING:
            Application.RESTARTING = False
            os.execv(sys.executable, [sys.executable, *sys.argv])
        return self.reply('msg_all_done')

    @classmethod
    def lock_path(cls) -> str:
        """Keep Dog locks separate for independently configured instances."""
        return Application.file_path(f'{Application.config("core.env")}.pid')

    def is_running(self):
        return Files.is_file(self.lock_path())

    _ipc = None
    @classmethod
    def ipc(cls):
        if not cls._ipc:
            cls._ipc = _ipc
        return cls._ipc

    async def ping_db(self):
        Application.db().query('SELECT 1 FROM DUAL')

    async def mainloop(self):
        from gdo.base.IPC import IPC
        Logger.debug("Launching DOG Bot")
        sleep_ms = self.sleep_ms()
        Application.EVENTS.add_timer_async(Time.ONE_HOUR * 787, self.ping_db, 3_999_999_999)
        flow_stop = asyncio.Event()
        flow_task = asyncio.create_task(Logger.flow_worker(flow_stop), name='dog-flow-log')
        try:
            type(self).SERVERS = type(self).enabled_servers()
            Logger.debug(f'Dog launch level: {type(self).LAUNCH_LEVEL}.')
            await Application.EVENTS.publish('dog_started')
            while Application.RUNNING:
                Application.tick()
                if self.tried_connecting():
                    await Application.EVENTS.update_timers(Application.TIME)
                for server in type(self).SERVERS:
                    await type(self).mainloop_step_server(server)
                await Application.execute_queue()
                await IPC.dog_check_for_ipc()
                if self._signaled:
                    self._signaled = False
                    await IPC.dog_execute_events()
                await asyncio.sleep(sleep_ms)
            asyncio.gather(*Application.TASKS)
        except KeyboardInterrupt as ex:
            die().input('message', 'CTRL-C got pressed!').gdo_execute
            time.sleep(1)
        finally:
            flow_stop.set()
            await flow_task

    def handle_sigusr1(self, event: str, args: any):
        self._signaled = True

    def tried_connecting(self):
        return Application.runtime() > 30

    @classmethod
    def server_allowed(cls, server: GDO_Server) -> bool:
        if not cls.LAUNCH_LEVEL:
            return True
        name = server.get_connector_name()
        connector = Connector.get_by_name(name) if name else None
        return connector is not None and connector.gdo_launch_level() >= cls.LAUNCH_LEVEL

    @classmethod
    def enabled_servers(cls) -> list[GDO_Server]:
        return [server for server in GDO_Server.table().all('serv_enabled') if cls.server_allowed(server)]

    @classmethod
    async def mainloop_step_server(cls, server: GDO_Server):
        if not server._has_loop and cls.server_allowed(server):
            Logger.debug(f"step server {server.render_name()}")
            server._has_loop = True
            server._loop_task = asyncio.create_task(server.loop(), name=server.get_name())
            Application.TASKS.append(server._loop_task)

    @classmethod
    async def enable_server(cls, server: GDO_Server) -> bool:
        if not cls.server_allowed(server):
            return False
        server.save_val('serv_enabled', '1')
        if server not in cls.SERVERS:
            cls.SERVERS.append(server)
        await cls.mainloop_step_server(server)
        return True

    @classmethod
    async def disable_server(cls, server: GDO_Server):
        server.save_val('serv_enabled', '0')
        cls.SERVERS[:] = [known for known in cls.SERVERS if known.get_id() != server.get_id()]
        await server.stop_loop()
