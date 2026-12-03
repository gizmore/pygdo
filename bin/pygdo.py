import argparse
import asyncio
import functools
import os
import pwd
import sys
import signal
from copy import copy
from asyncio.exceptions import CancelledError
from threading import Thread

from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.shortcuts import PromptSession

RUNNING = 1

async def event_pump():
    global RUNNING
    from gdo.base.Application import Application
    while RUNNING:
        Application.tick()
        await Application.EVENTS.update_timers(Application.TIME)
        await Application.execute_queue()
        await asyncio.sleep(0.5)

async def pygdo(line: str = None, config: str = 'protected/config.toml'):
    from gdo.base.Application import Application
    from gdo.base.ModuleLoader import ModuleLoader
    from gdo.base.Util import Files

    parser = argparse.ArgumentParser(description='Run a pygdo command or the pygdo repl interpreter.')
    parser.add_argument('--test', action='store_true')
    parser.add_argument('--dogmode', action='store_true')
    parser.add_argument('--config', nargs='?', const=config, default=config)
    args, rest = parser.parse_known_args(sys.argv[1:])

    Application.IS_DOG = True
    Application.init(os.path.dirname(__file__) + "/../", args.config)
    Application.init_common()
    loader = ModuleLoader.instance()
    loader.load_modules_db()
    loader.init_modules(True, True)
    Application.init_cli()
    loader.init_cli()
    Files.create_dir(Application.files_path('repl/'))

    # if args.dogmode:
    #     global RUNNING
    #     from gdo.core.method.launch import launch
    #     print("Dogmode!")
    #     Files.put_contents(launch.lock_path(), str(os.getpid()))
    #     RUNNING = 2

    if line:
        if line == 'repl':
            await repl()
        else:
            await process_line(line)
    elif len(rest):
        args = []
        for arg in rest:
            if len(args):
                args.append(f'"{arg}"')
            else:
                args.append(arg)
        await process_line(" ".join(args))
    else:
        await repl()


async def get_parser():
    from gdo.base.Application import Application
    from gdo.base.Parser import Parser
    from gdo.base.Render import Mode
    from gdo.base.Util import CLI
    from gdo.core.GDO_Session import GDO_Session
    origin = await CLI.get_current_user()
    server = origin.get_server()
    channel = None
    if getattr(Application.STORAGE, 'cli_channel_mode', True):
        channel = server.get_or_create_channel(origin.gdo_val('user_name'))
    session = GDO_Session.for_user(origin)
    user = cli_effective_user(origin)
    Application.set_current_user(user)
    return Parser(Mode.render_cli, user, server, channel, session)


def cli_effective_user(origin):
    """Only inherit linked-account authority for the real local identity."""
    if origin.get_name() != pwd.getpwuid(os.geteuid()).pw_name:
        return origin
    user = copy(origin.get_effective_user())
    user._authenticated = origin.is_authenticated()
    return user


def prepare_repl_response(message, result):
    from gdo.base.Render import Mode
    message.result_gdt(result)
    message.result(message.render_response(Mode.render_cli), Mode.render_cli)


def owner_repl_uses_allmighty(origin):
    from gdo.core.module_core import module_core
    if not sys.stdin.isatty() or not module_core.instance().get_config_value('owner_repl_allmighty'):
        return False
    if origin.get_name() != pwd.getpwuid(os.geteuid()).pw_name:
        return False
    if not origin.is_authenticated() or origin.is_system():
        return False
    owner = origin.get_effective_user()
    return not owner.is_system() and owner.has_permission('owner')


async def process_line(line: str, *, from_repl: bool = False) -> None:
    from gdo.base.Exceptions import GDOParamError, GDOModuleException, GDOError
    from gdo.base.Application import Application
    from gdo.base.Render import Render, Mode
    from gdo.core.connector.Bash import Bash
    from gdo.base.Message import Message
    from gdo.base.Util import CLI
    try:
        server = Bash.get_server()
        user = await CLI.get_current_user()
        trigger = server.get_trigger()
        if from_repl and line.strip() and not line.startswith(trigger) and owner_repl_uses_allmighty(user):
            try:
                from gdo.mira.util import send_repl_prompt
                await asyncio.to_thread(send_repl_prompt, line)
            except Exception:
                # Fail closed: never re-route an owner prompt through chat.
                print("Allmighty: could not submit to Mira's Codex.")
            return
        parser = await get_parser()
        message = Message(line, Mode.render_cli)
        message.env_server(server).env_user(user, True)
        await Application.EVENTS.publish('new_message', message)
        line = message._message
        if line.startswith(trigger):
            method = parser.parse_line(line[1:])
            method.env_reply_to(user)
            Application.fresh_page().method(method)
            gdt = method.execute()
            while asyncio.iscoroutine(gdt):
                gdt = await gdt
            await Application.execute_queue()
            prepare_repl_response(message, gdt)
            Application.IS_LOCAL_CLI_COMMAND = True
            try:
                await message.deliver()
            finally:
                Application.IS_LOCAL_CLI_COMMAND = False
            method._env_session.save()
    except (GDOParamError, GDOModuleException, GDOError) as ex:
        print(Render.red(str(ex), Mode.render_cli))

def handle_sigusr1(self, event: str, args: any = None):
    global RUNNING
    from gdo.base.Application import Application
    from gdo.base.IPC import IPC
    asyncio.create_task(IPC.dog_execute_events(), loop=Application.LOOP)


def repl_key_bindings():
    bindings = KeyBindings()

    @bindings.add('c-c')
    def interrupt(event):
        if event.current_buffer.text:
            event.current_buffer.reset()
        else:
            event.app.exit(exception=KeyboardInterrupt, style='class:aborting')

    return bindings

async def repl():
    from gdo.base.Application import Application
    from gdo.base.Exceptions import GDOModuleException, GDOError
    from gdo.base.Util import CLI
    from gdo.base.IPC import IPC
    from gdo.base.Cache import Cache
    from gdo.base.Util import gdo_print
    from gdo.core.connector.Bash import Bash
    global RUNNING
    asyncio.create_task(event_pump())
    # thread = ConsoleThread()
    # thread.start()
    if not sys.stdin.isatty():
        print("Terminal is no tty.")
    user = await CLI.get_current_user()
    Application.IS_REPL = True
    subscriber = Cache.RCACHE.pubsub(ignore_subscribe_messages=True) if Cache.RCACHE else None
    if subscriber:
        subscriber.subscribe(Bash.repl_channel(user.get_id()))

    async def receive_replies():
        while RUNNING:
            event = subscriber.get_message(timeout=0)
            if event and event.get('type') == 'message':
                data = event['data']
                gdo_print(data.decode('utf-8', errors='replace') if isinstance(data, bytes) else str(data))
            await asyncio.sleep(0.2)

    receiver = asyncio.create_task(receive_replies()) if subscriber else None
    IPC.send('base.dogpid_update')
    if RUNNING == 2:
        signal.signal(signal.SIGUSR1, handler=handle_sigusr1)
    session = PromptSession(
        history=FileHistory(Application.files_path(f'repl/{user.get_name()}.txt')),
        key_bindings=repl_key_bindings(),
    )
    with patch_stdout():
        while RUNNING:
            try:
                input_line = await session.prompt_async(">>> ")
                if input_line:
                    if input_line.lower() == "exit":
                        break
                    await process_line(input_line, from_repl=True)
            except (GDOModuleException, GDOError) as ex:
                print(str(ex))
            except (KeyboardInterrupt, EOFError, CancelledError):
                print("\nExiting...")
                break
            except Exception as ex:
                from gdo.base.Logger import Logger
                Logger.exception(ex)
        RUNNING = 0
        if receiver:
            receiver.cancel()
            try:
                await receiver
            except asyncio.CancelledError:
                pass
        if subscriber:
            subscriber.close()
        Application.IS_REPL = False
        # Thread.join()

async def launcher(line: str = None, config: str = 'protected/config.toml'):
    """Launch PyGDO with an optional configuration file.

    Embedded callers (debug helpers, tests and alternate Dog instances) can
    now select a config without mutating ``sys.argv``. The command-line
    ``--config`` argument still takes precedence.
    """
    parent_dir = os.path.dirname(os.path.abspath(__file__ + "/../"))
    sys.path.append(parent_dir)
    from gdo.base.Application import Application
    from gdo.base.ErrorMail import install_async_exception_handler
    Application.LOOP = asyncio.get_running_loop()
    install_async_exception_handler(Application.LOOP)
    await pygdo(line, config)


if __name__ == '__main__':
    try:
        asyncio.run(launcher())
    except Exception as ex:
        from gdo.base.Logger import Logger
        Logger.exception(ex, 'Unhandled CLI exception')
        raise
