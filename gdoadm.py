import argparse
import asyncio
import getpass
import os
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from gdo.base.Application import Application
from gdo.base.GDT import GDT
from gdo.base.Logger import Logger
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Render, Mode
from gdo.base.Util import Files, module_enabled, Arrays, err
from gdo.core.GDO_Permission import GDO_Permission
from gdo.core.GDO_Server import GDO_Server
from gdo.core.GDO_UserPermission import GDO_UserPermission
from gdo.core.method.clear_cache import clear_cache
from gdo.install.Config import Config
from gdo.install.Installer import Installer
from gdoproviders import MULTI_PROVIDERS, git_remote_url


class App:

    async def argparser(self):
        parser = argparse.ArgumentParser(
            description='PyGdo admin utility.',
            usage='''gdo_adm.sh <command> [<args>]
            The Commands are:
            configure   Re-/Create the protected/config.toml. Use -i for interactive prompts.
            database    Show Database setup help how to create a database and user.
            setenv      Append pygdo/bin/ to your PATH env variables. Use -x to really do it. This is optional.
            webconfig   Show apache or nginx config.
            provide     Download modules and dependencies
            install     Install modules.
            migrate     Auto-Migrate the database for modules.
            admin       Create a user that is admin
            wipe        Remove modules from the database.
            cc          Clear redis cache.
            update      Triggers after update hooks.
            skel        Create a module skeleton inside an existing module folder.
            pypp        Filter the sourcecode through pypp - the python pre-processor.
            yarn        Run the yarn bundler for all modules.
        ''')
        parser.add_argument('command', help='subcommand to run')
        args = parser.parse_args(sys.argv[1:2])
        if not hasattr(self, args.command):
            print('Unrecognized command')
            parser.print_help()
            exit(1)
        await getattr(self, args.command)()

    async def pypp(self):
        print("Running pypp")
        import pypp.pypp
        pp = pypp.pypp.PyPP()
        pp.preprocess_path(Application.file_path(), True)
        print('pypp done!')

    async def yarn(self):
        await self._run_yarn_script()
        print('All done')

    async def configure(self):
        Files.create_dir(Application.file_path('files/'))
        Files.create_dir(Application.file_path('protected/'))
        loader = ModuleLoader.instance()
        loader.load_modules_fs()
        loader.init_modules(False, False)
        parser = argparse.ArgumentParser(description='Configure modules. Example: ./gdo_adm.sh configure --interactive --unittests')
        parser.add_argument('--interactive', '-i', action='store_true')
        parser.add_argument('--unittests', '-u', action='store_true')
        args = parser.parse_args(sys.argv[2:])
        path = Application.CONFIG_PATH
        data = Config.data(Application.CONFIG)
        if args.unittests:
            import unittest
            Application.init(os.path.dirname(__file__))
        if args.interactive:
            self.configure_interactive(path, data)
        else:
            Config.rewrite(path, data)
        print("All Done!")

    async def cc(self):
        loader = ModuleLoader.instance()
        loader.load_modules_db()
        loader.load_modules_fs()
        loader.init_modules(True, True)
        await clear_cache().gdo_execute()
        print("Caches cleared!")

    async def database(self):
        parser = argparse.ArgumentParser(description='Print help for a database setup.')
        parser.add_argument('--mysql', '--mariadb', '-m', action='store_true', default=True)
        args = parser.parse_args(sys.argv[2:])

        db_name = Application.config('db.name')
        db_user = Application.config('db.user')
        db_pass = Application.config('db.pass')

        if args.mysql:
            print("Create a database with these commands:\n")
            print("sudo mysql # starts mysql client session as root user\n")
            print("Inside MariaDB:\n")
            print(f"CREATE DATABASE {db_name};")
            print(f"CREATE USER {db_user}@localhost identified by '{db_pass}';")
            print(f"GRANT ALL ON {db_name}.* to {db_user}@localhost;")
        else:
            parser.print_help()

    async def setenv(self):
        parser = argparse.ArgumentParser(description='Append pygdo/bin/ to your PATH environment variables or help howto.')
        parser.add_argument('-x', '--execute', action='store_true')
        args = parser.parse_args(sys.argv[2:])

        paths = os.getenv('PATH').split(os.pathsep)
        in_path = any('pygdo/bin' in path for path in paths)

        if in_path:
            print("pygdo/bin is already in your PATH.")
            exit(0)

        pygdo_path = Application.file_path('bin/')
        if not args.execute:
            code = f'export PATH=\\"{pygdo_path}:\\$PATH\\"'
            code = f"echo {code} >> ~/.bashrc"
            print(f"To add pygdo cli, please exceute:\n\n{code}\nsource ~/.bashrc\n")
            exit(0)
        else:
            code = f'export PATH="{pygdo_path}:$PATH"'
            file = os.path.expanduser("~/.bashrc")
            Files.append_content(file, f"\n# Added by pygdo admin utility:\n{code}\n\n")
            print(f'Added {code} to your .bashrc')
            print("Now execute\n\nsource ~/.bashrc\n")

    async def webconfig(self):
        parser = argparse.ArgumentParser(description='Print webserver config. Example: ./gdo_adm.sh webconfig --apache')
        parser.add_argument('--apache', '-a', action='store_true')
        parser.add_argument('--nginx', '-n', action='store_true')
        args = parser.parse_args(sys.argv[2:])
        if args.apache:
            GLOBAL = "{GLOBAL}"
            user = getpass.getuser()
            domain = Application.domain()
            pygdo_home = Application.PATH
            python_home = os.path.abspath(sys.executable + "/../../") + "/"
            print(f"""
<VirtualHost *:80>
    ServerName {domain}
    WSGIScriptReloading On
    WSGIProcessGroup pygdo
    WSGIDaemonProcess pygdo user={user} group={user} threads=5 python-home={python_home} home={pygdo_home}
    WSGIScriptAlias / {pygdo_home}index_wsgi.py  process-group=pygdo application-group=%{GLOBAL}
    AllowEncodedSlashes NoDecode
    DocumentRoot "{pygdo_home}"
    <Directory "{pygdo_home}">
        Options +FollowSymLinks +Indexes +ExecCGI
        AllowOverride All
        Require all granted
    </Directory>
    ErrorLog /home/{user}/pygdo.error.log
    CustomLog /home/{user}/pygdo.access.log combined
</VirtualHost>
""")
        elif args.nginx:
            print("""TODO!""")
            print("curl -X PUT --data-binary @pygdo.asgi.django.conf --unix-socket /opt/homebrew/var/run/unit/control.sock http://localhost:31336/config")
        else:
            print("Error: Use webconfig --apache or --nginx")

    def configure_interactive(self, path: str, data: dict[str, GDT]):
        pass

    def _load_provider_toml(self) -> dict:
        return Installer.load_provider_toml()

    @staticmethod
    def _provider_name(url):
        return url.rstrip('/').rsplit('/', 1)[-1].removesuffix('.git')

    @staticmethod
    def _provider_choice(name, urls, args, multi, *, force_prompt=False):
        urls = [git_remote_url(url, args.ssh) for url in urls]
        if not force_prompt and (not multi or args.yes):
            return urls[0]
        print(f'Choose a provider for {name}:')
        for i, url in enumerate(urls, 1):
            print(f'{i}) {url}')
        while True:
            try:
                reply = input(f'Provider [1–{len(urls)}, default 1]: ').strip()
            except (EOFError, KeyboardInterrupt):
                print('\nProvider selection cancelled.', file=sys.stderr)
                raise SystemExit(1) from None
            if reply and (match := next((url for url in urls if App._provider_name(url) == reply), None)):
                return match
            try:
                selected = int(reply or '1')
            except ValueError:
                selected = 0
            if 1 <= selected <= len(urls):
                return urls[selected - 1]
            print(f'Enter a number from 1 to {len(urls)}.')

    @staticmethod
    def _clone_provider(gdo_dir, name, url, multi, *, replace_from=()):
        path = os.path.join(gdo_dir, name)
        if not multi:
            subprocess.run(['git', 'clone', url, path], check=True)
            return
        checkout_name = App._provider_name(url)
        if not re.fullmatch(r'pygdo-[a-zA-Z0-9_-]+', checkout_name):
            raise SystemExit(f'Invalid provider checkout name: {checkout_name}')
        previous = None
        if os.path.lexists(path):
            if not os.path.islink(path) or (previous := os.readlink(path)) not in replace_from:
                raise SystemExit(f'Refusing to replace existing module path: {path}')
        checkout = os.path.join(gdo_dir, checkout_name)
        if os.path.lexists(checkout):
            if os.path.islink(checkout) or not os.path.isdir(os.path.join(checkout, '.git')):
                raise SystemExit(f'Not a provider checkout: {checkout}')
            result = subprocess.run(['git', 'config', '--file', os.path.join(checkout, '.git', 'config'),
                                     '--get', 'remote.origin.url'], capture_output=True, text=True)
            if result.returncode or git_remote_url(result.stdout.strip(), False) != git_remote_url(url, False):
                raise SystemExit(f'Provider checkout has a different or missing origin: {checkout}')
        else:
            subprocess.run(['git', 'clone', url, checkout], check=True)
        if previous is None:
            os.symlink(checkout_name, path)
        elif previous != checkout_name:
            with TemporaryDirectory(prefix='.provider-', dir=gdo_dir) as stage:
                link = os.path.join(stage, name)
                os.symlink(checkout_name, link)
                if not os.path.islink(path) or os.readlink(path) != previous:
                    raise SystemExit(f'Provider changed during selection: {path}')
                os.replace(link, path)

    def _switch_provider(self, parser, args, providers):
        name = args.multi.lower()
        if not re.fullmatch(r'[a-z][a-z0-9_]*', name) or name not in providers:
            parser.error(f'Unknown multi-provider module: {name}')
        urls = providers[name][0]
        if not urls or (name not in MULTI_PROVIDERS and len(urls) < 2):
            parser.error(f'{name} is not a multi-provider module')
        choices = {self._provider_name(url): url for url in urls}
        if args.modules:
            if args.modules not in choices:
                parser.error(f'Unknown provider for {name}: {args.modules}. Available: {", ".join(choices)}')
            url = git_remote_url(choices[args.modules], args.ssh)
        else:
            url = self._provider_choice(name, urls, args, True, force_prompt=True)
        self._clone_provider(Application.file_path('gdo/'), name, url, True, replace_from=choices)
        print(f'{name} -> {self._provider_name(url)} (source only; no install or migration run)')

    async def provide(self):
        """
        GIT clone a module and it's dependencies.
        """
        parser = argparse.ArgumentParser(description='Download modules or switch providers. '
                                                    'Example: ./gdo_adm.sh provide -m dbms pygdo-dbms-mysql')
        parser.add_argument('modules', metavar='MODULES_OR_PROVIDER', nargs='?',
                            help='Comma-separated module names, or a provider repo name with -m')
        parser.add_argument('-y', '--yes', action='store_true', help='Skip prompts and select the first provider')
        parser.add_argument('-s', '--ssh', action='store_true')
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('-a', '--all', action='store_true')
        mode.add_argument('-m', '--multi', metavar='MODULE',
                          help='Switch provider, cloning it if missing; prompt if no provider is given')
        parser.add_argument('--no-install', action='store_true',
                            help='Only provide modules; do not start installation')
        args = parser.parse_args(sys.argv[2:])

        providers = self._load_provider_toml()
        if args.multi:
            return self._switch_provider(parser, args, providers)
        loader = ModuleLoader.instance()
        on_disk = loader.load_modules_fs()

        if not args.modules and not args.all:
            print(f"There are {len(providers.keys())} modules known to me:")
            decorated = []
            for name in providers.keys():
                bold = not (name in on_disk and on_disk[name].is_core_module())
                green = loader.module_installed(name)
                name = Render.underline(name, Mode.render_cli) if providers[name][2] else name
                name = Render.bold(name, Mode.render_cli) if bold else name
                name = Render.green(name, Mode.render_cli) if green else name
                decorated.append(name)
            print(', '.join(decorated))
            exit(0)

        if args.all:
            wanted = providers.keys()
        else:
            wanted = args.modules.lower().split(',')

        unknown = []
        for name in wanted:
            if name not in providers and name not in on_disk:
                unknown.append(name)
        if unknown:
            print(f"Unknown modules: {', '.join(unknown)}")
            exit(1)
        # Follow provider dependencies even when the requested module itself
        # is already present; one of its dependencies may still be missing.
        seen = set()
        pending = list(wanted)
        missing = []
        while pending:
            name = pending.pop(0)
            if name in seen:
                continue
            seen.add(name)
            if name not in providers and name not in on_disk:
                print(f'Unknown dependency: {name}', file=sys.stderr)
                raise SystemExit(1)
            if name not in on_disk:
                missing.append(name)
            pending.extend(providers[name][1] if name in providers else on_disk[name].gdo_dependencies())
        if not missing:
            print(f"All wanted modules and their dependencies are on disk. You can ./gdo_adm.sh install {args.modules} now.")
            if args.no_install:
                return
            if not args.yes:
                choice = input('Install the existing modules now? [y/N]: ').strip().lower()
                if choice != 'y':
                    exit(0)
            process_args = ["./gdo_adm.sh", "install"]
            if args.yes:
                process_args.append('--yes')
            process_args.append('--all' if args.all else args.modules)
            subprocess.run(process_args, check=True)
            exit(0)
        need = missing
        print(f"You need to clone {len(need)} modules: {', '.join(need)}.")
        choices = {}
        for name in need:
            urls = providers[name][0]
            multi = name in MULTI_PROVIDERS or len(urls) > 1
            choices[name] = (self._provider_choice(name, urls, args, multi), multi)
        print(f"I will provide {len(choices)} modules:")
        for name, (url, _) in choices.items():
            print(f"{name}: {url}")
        if not args.yes:
            try:
                input("Is that OK? Press Enter.")
            except (EOFError, KeyboardInterrupt):
                print('\nProvisioning cancelled.', file=sys.stderr)
                raise SystemExit(1) from None
        old_dir = Application.file_path()
        gdo_dir = Application.file_path('gdo/')
        try:
            for name, (url, multi) in choices.items():
                self._clone_provider(gdo_dir, name, url, multi)
        finally:
            os.chdir(old_dir)
        self.post_install()
        print("All done!")

    def post_install(self):
        print("Installing requirements.")
        subprocess.run("./gdo_requirements.sh", check=True)
        print("Running post install scripts.")
        subprocess.run("./gdo_post_install.sh", check=True)
        if Application.config('core.env') == 'prod':
            print("Running pypp preprocessor.")
            subprocess.run(["pypp", "-r", Application.file_path()], check=True)

    async def install(self):
        loader = ModuleLoader.instance()
        parser = argparse.ArgumentParser(description='Install modules. Example: ./gdo_adm.sh install --all or ./gdo_adm.sh install Core|Dog*')
        parser.add_argument('--reinstall', action='store_true')
        parser.add_argument('--strict', action='store_true', help='Stop when a module installation fails')
        parser.add_argument('-a', '--all', action='store_true')
        parser.add_argument('-y', '--yes', action='store_true')
        parser.add_argument('module', nargs='?')
        args = parser.parse_args(sys.argv[2:])
        reinstall = args.reinstall

        if args.all:
            modules = list(loader.load_modules_fs('*', reinstall).values())
        elif args.module:
            modules = loader.load_modules_fs(args.module.lower(), reinstall)
            modules = list(modules.values())
        else:
            modules = []
        if not modules:
            print("No modules found!", file=sys.stderr)
            exit(-1)

        # await self._run_requirement_scripts()
        # await self._run_yarn_script()
        # loader.init_user_settings()
        loader.load_modules_fs()
        loader.init_user_settings()
        await Installer.install_modules(modules, True, strict=args.strict)
        await self.cc()
        print("All Done!")

    async def admin(self):
        parser = argparse.ArgumentParser(
            description='Create / assign an admin user for a server or connector. '
                        'Example: ./gdo_adm.sh admin web gizmore 11111111 gizmore@gizmore.org'
        )
        parser.add_argument('server', help='server name or connector name')
        parser.add_argument('username')
        parser.add_argument('password')
        parser.add_argument('email', nargs='?')
        args = parser.parse_args(sys.argv[2:])

        loader = ModuleLoader.instance()
        loader.load_modules_db()
        loader.init_modules(False, True)

        server = GDO_Server.get_by_name_or_connector(args.server)

        if not server:
            err(f'Unknown server')
            return

        user = await server.get_or_create_user(args.username)
        for perm in GDO_Permission.table().select().exec():
            await GDO_UserPermission.grant_permission(user, perm)

        if module_enabled('login'):
            from gdo.login.module_login import module_login
            module_login.instance().set_password_for(user, args.password)

        email = args.email
        if email and module_enabled('mail'):
            from gdo.mail.module_mail import module_mail
            module_mail.instance().set_email_for(user, email)

        print("All Done!")

    async def wipe(self):
        parser = argparse.ArgumentParser(description='Remove modules. Example: ./gdo_adm.sh wipe --all OR ./gdo_adm.sh wipe ma*,irc ')
        parser.add_argument('--all', '-a', action='store_true')
        parser.add_argument('module', nargs='?')
        args = parser.parse_args(sys.argv[2:])
        if args.all:
            Application.db().query(f"DROP DATABASE IF EXISTS {Application.db().db_name}")
            Application.db().query(f"CREATE DATABASE {Application.db().db_name}")
            print("Wiping all modules...")
            Files.empty_dir(Application.files_path())
        elif args.module:
            loader = ModuleLoader.instance()
            wanted = loader.load_modules_fs(args.module, False)
            loader.load_modules_fs()
            installed = {module.get_name: module for module in loader.load_modules_db(None)}
            wanted = {name: installed[name] for name in wanted if name in installed}
            missing = set(loader.load_modules_fs(args.module, False)) - set(wanted)
            for name in sorted(missing):
                print(f"Module {name} is not installed.")

            conflicts = self.wipe_conflicts(wanted, installed)
            if conflicts:
                for name, dependents in conflicts.items():
                    print(
                        f"Cannot wipe {name}: installed modules depend on it: "
                        f"{', '.join(dependents)}. Include them explicitly, e.g. "
                        f"./gdo_adm.sh wipe {','.join([name, *dependents])}"
                    )
                return

            for module in self.wipe_order(wanted):
                print(f"Wiping module {module.get_name}")
                Installer.wipe(module)
        else:
            parser.print_help()
            return
        await clear_cache().gdo_execute()
        print("All Done!")

    @staticmethod
    def wipe_conflicts(wanted: dict, installed: dict) -> dict[str, list[str]]:
        """Return installed reverse dependencies missing from a wipe request."""
        wanted_names = set(wanted)
        conflicts: dict[str, list[str]] = {}
        for name in wanted_names:
            dependents = [
                candidate_name
                for candidate_name, candidate in installed.items()
                if name in candidate.gdo_dependencies() and candidate_name not in wanted_names
            ]
            if dependents:
                conflicts[name] = sorted(dependents)
        return conflicts

    @staticmethod
    def wipe_order(wanted: dict) -> list:
        """Remove dependent modules before the modules they depend on."""
        pending = dict(wanted)
        ordered = []
        while pending:
            leaves = [
                name for name in pending
                if not any(name in module.gdo_dependencies() for module in pending.values())
            ]
            if not leaves:
                # Cycles cannot have a safe dependency order, but every
                # conflicting module was explicitly requested by the caller.
                leaves = list(pending)
            for name in sorted(leaves):
                ordered.append(pending.pop(name))
        return ordered

    async def migrate(self):
        parser = argparse.ArgumentParser(
            description='Migrate database tables of already installed modules.')
        parser.add_argument('--all', '-a', action='store_true')
        parser.add_argument('module', nargs='?')
        args = parser.parse_args(sys.argv[2:])
        selected = '*' if args.all else args.module
        if not selected:
            parser.print_help()
            return

        loader = ModuleLoader.instance()
        loader.load_modules_db(True)
        modules = loader.load_modules_fs(selected, True)
        if not modules:
            print('No installed modules found to migrate!', file=sys.stderr)
            raise SystemExit(1)
        # Load declarations and settings without running runtime or install
        # hooks, which may depend on the very columns being migrated.
        loader.init_gdts()
        Installer.migrate_modules(list(modules.values()))
        print("All done!")

    async def update(self):
        parser = argparse.ArgumentParser(description='Execute functions required after an update like clear_cache')
        args = parser.parse_args(sys.argv[2:])
        loader = ModuleLoader.instance()
        loader.load_modules_db()
        loader.init_modules(True, True)
        await self._run_yarn_script()
        await self._run_requirement_scripts()
        await clear_cache().gdo_execute()
        for module in loader.enabled():
            await module.gdo_install()
        if Application.config('core.pypp') == '1':
            await self.pypp()
        print("All done!")

    async def skel(self):
        parser = argparse.ArgumentParser(
            description='Create a module skeleton because we are lazy. Example: ./gdo_adm.sh skel module_name. The folder gdo/module_name has to exist. Usually you clone your repo manually and then run skel on the almost empty folder.')
        parser.add_argument('modulename')
        parser.add_argument('--yes', action='store_true', help='Skip the overwrite prompt')
        args = parser.parse_args(sys.argv[2:])
        name = args.modulename
        base = Application.file_path(f'gdo/{name}/')

        if not Files.is_dir(base):
            print(f"Module folder {base} doesn't exist.")
            return

        print(f"Creating basic module_{name} structure in {base}")
        if not args.yes:
            input("This will overwrite files, ok?")

        Files.put_contents(f"{base}__init__.py", f'from gdo.{name}.module_{name} import module_{name}\n')
        Files.put_contents(
            f"{base}module_{name}.py",
            f"""from __future__ import annotations

from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.ui.GDT_Link import GDT_Link

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gdo.ui.GDT_Page import GDT_Page


class module_{name}(GDO_Module):

    def gdo_classes(self) -> list[type[GDO]]:
        return []

    async def gdo_install(self):
        pass

    def gdo_module_config(self) -> list[GDT]:
        return []

    def gdo_user_config(self) -> list[GDT]:
        return []

    def gdo_user_settings(self) -> list[GDT]:
        return []

    def gdo_init(self):
        pass

    def gdo_load_scripts(self, page: 'GDT_Page'):
        self.add_js('js/pygdo-{name}.js')
        self.add_css('css/pygdo-{name}.css')

    def gdo_init_sidebar(self, page: 'GDT_Page'):
        page._left_bar.add_field(GDT_Link().href(self.href('overview')).text('module_{name}'))
""")

        Files.copy(Application.file_path('LICENSE'), f"{base}LICENSE")
        Files.create_dir(f"{base}js/")
        Files.put_contents(f"{base}js/pygdo-{name}.js", f'"use strict";\nwindow.gdo.{name} = {{\n    gdo_init: function() {{\n    }},\n}};\n')
        Files.create_dir(f"{base}css/")
        Files.put_contents(f"{base}css/pygdo-{name}.css", f'/* AUTO GENERATED */\n')
        Files.create_dir(f"{base}lang/")
        Files.put_contents(f"{base}lang/{name}_en.toml", f'module_{name} = "{name.title()}"\n\nmt_{name}_overview = "{name}s"\nmd_{name}_overview = "Overview of {name}"\n')
        Files.create_dir(f"{base}method/")
        Files.put_contents(f"{base}method/__init__.py", '\n')
        Files.put_contents(f"{base}method/overview.py", f"""from gdo.base.GDT import GDT
from gdo.form.GDT_Form import GDT_Form
from gdo.form.MethodForm import MethodForm


class overview(MethodForm):
    def gdo_parameters(self) -> list[GDT]:
        return []

    def gdo_create_form(self, form: GDT_Form) -> None:
        super().gdo_create_form(form)

    def form_submitted(self):
        return self.msg('%s', 'Yeah!')
    
""")
        ignore = [
            '__pycache__/',
            '*.pclprof',
            'node_modules/',
            'yarn.lock',
            '*secret*',
        ]
        Files.put_contents(f"{base}.gitignore", "\n".join(ignore) + '\n')
        Files.create_dir(f"{base}tpl/")
        Files.touch(f"{base}requirements.txt", mode=0o644, create=True)
        Files.put_contents(f"{base}package.json", """{
  "dependencies": {}
}
""")
        Files.create_dir(f"{base}test/")
        Files.put_contents(f"{base}test/test_{name}.py", f"""import os
import unittest

from gdo.base.Application import Application
from gdo.base.ModuleLoader import ModuleLoader
from gdo.{name}.module_{name} import module_{name}
from gdotest.TestUtil import cli_plug, reinstall_module, cli_gizmore, GDOTestCase, WebPlug, install_module, web_plug


class module_{name}_Test(GDOTestCase):

    async def asyncSetUp(self):
        await super().asyncSetUp()
        Application.init(os.path.dirname(__file__ + "/../../../../"))
        loader = ModuleLoader.instance()
        install_module('{name}')
        loader.load_modules_db(True)
        WebPlug.COOKIES = {{}}
        Application.init_cli()
        loader.init_modules(True, True)
        loader.init_cli()

    def test_00_reinstall(self):
        reinstall_module('{name}')
        self.assertIs(type(module_{name}.instance()), module_{name}, "Cannot re-install module {name}.")

    def test_03_overview_cli(self):
        giz =  cli_gizmore()
        out = cli_plug(giz, "${name}.overview")
        self.assertIsNotNone(out, '${name}.overview does not work.')

    def test_02_overview_web(self):
        giz =  cli_gizmore()
        out = web_plug("{name}.overview.html")
        self.assertIsNotNone(out, '{name}.overview.html does not work.')


if __name__ == '__main__':
    unittest.main()
""")

        print(f"Skeleton for module_{name} has been (re)written.")

    async def _run_yarn_script(self):
        print("Running ./gdo_yarn.sh")
        result = subprocess.run([Application.file_path('gdo_yarn.sh')], capture_output=True, text=True)
        print(result.stdout)
        print(result.stderr, file=sys.stderr)

    async def _run_requirement_scripts(self):
        print("Running ./gdo_requirements.sh")
        result = subprocess.run([Application.file_path('gdo_requirements.sh')], capture_output=True, text=True)
        print(result.stdout)
        print(result.stderr, file=sys.stderr)


async def run_pygdo_admin():
    try:
        Application.LOOP = asyncio.get_running_loop()
        path = os.path.dirname(__file__) + "/"
        parser = argparse.ArgumentParser()
        parser.add_argument('--config', '-c', nargs='?', default='protected/config.toml')
        parser.add_argument('--unittests', '-u', action='store_true')
        args, rest = parser.parse_known_args()
        sys.argv = sys.argv[0:1]
        sys.argv.extend(rest)
        config_file = args.config
        if args.unittests:
            Application.IS_TEST = True
            config_file = 'protected/config_test.toml'
        Application.init(path, config_file)
        Application.init_common()
        try:
            Application.init_cli()
        except Exception as ex:
            Logger.exception(ex)
        await App().argparser()
        if out := Application.get_page()._top_bar.render(Mode.render_cli):
            print(out)
    except Exception as ex:
        Logger.exception(ex)
        raise ex


if __name__ == "__main__":
    asyncio.run(run_pygdo_admin())
