from gdo.base.Application import Application
from gdo.base.Exceptions import GDODBException, GDOParamError
from gdo.base.GDT import GDT
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Mode, Render
from gdo.base.Trans import t
from gdo.base.Util import html
from gdo.core.Connector import Connector
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UInt import GDT_UInt
from gdo.language.GDT_Trans import GDT_Trans
from gdo.message.GDT_Bold import GDT_Bold
from gdo.message.GDT_Colored import GDT_Colored
from gdo.message.GDT_Glyph import GDT_Glyph
from gdo.message.GDT_HTML import GDT_HTML
from gdo.message.GDT_PRE import GDT_PRE
from gdo.message.GDT_Span import GDT_Span


class help(Method):

    @classmethod
    def gdo_trigger(cls) -> str:
        return 'help'

    def gdo_needs_authentication(self) -> bool:
        return False

    def gdo_connectors(self) -> str:
        return Connector.text_connectors()

    def gdo_parameters(self) -> list[GDT]:
        return [
            GDT_Bool('short').not_null().initial('0'),
            GDT_Bool('sheet').not_null().initial('0'),
            GDT_UInt('page').min(1).initial('1'),
            GDT_String('trigger').positional(),
        ]

    def get_trigger(self):
        return self.param_val('trigger')

    def gdo_execute(self) -> GDT:
        # A full command listing is noisy in a public room and may expose
        # administrative commands to bystanders.  Keep help requested from a
        # channel private to the caller as an IRC NOTICE where supported.
        message = getattr(self, '_message', None)
        if message and message._env_channel:
            message.reply_privately(notice=True)
        trigger = self.get_trigger()
        if self.param_value('sheet', False):
            return self.show_cheat_sheet(trigger)
        if trigger:
            return self.show_help_for(trigger)
        else:
            return self.show_all_commands()

    def show_help_for(self, trigger) -> GDT:
        loader = ModuleLoader.instance()
        if method := loader.get_method(trigger):
            method.env_copy(self)
            if method.allows_connector():
                return self.command_help(Render.bold(trigger, Application.get_mode()), method)
        return self.err('err_module', (html(trigger)))

    @staticmethod
    def command_help(trigger, method):
        return GDT_String('help').text('msg_help_for', (trigger, method.gdo_render_descr(), method.render_cli_usage()))

    def show_cheat_sheet(self, module_name: str | None = None) -> GDT:
        rows = []
        with self.without_permission_cache():
            for trigger, klass in ModuleLoader.instance()._methods.items():
                method = klass()
                method.env_copy(self)
                module = method.gdo_module()
                if module_name and module.get_name.casefold() != module_name.casefold():
                    continue
                try:
                    allowed = method.allows_connector() and method.has_permission(self._env_user, False)
                except (GDOParamError, GDODBException):
                    allowed = False
                rows.append((trigger, method, allowed))
        if not rows:
            return GDT_String('help').text('msg_help_cheat_sheet_empty')
        rows.sort(key=lambda row: row[0])

        footer = ''
        if Application.get_mode() == Mode.render_irc:
            # IRC sends every line as a separate notice. Avoid enqueuing the
            # entire installation's command reference in one request.
            size = 5
            pages = (len(rows) + size - 1) // size
            page = min(self.param_value('page'), pages)
            rows = rows[(page - 1) * size:page * size]
            if pages > 1:
                footer = t('msg_help_cheat_sheet_page', (page, pages))

        output = GDT_PRE()
        for index, (trigger, method, allowed) in enumerate(rows):
            if index:
                output.add_field(GDT_Glyph('\n\n'))
            descr, usage = '', f'Usage: {trigger}'
            try:
                descr = method.gdo_render_descr().strip()
                usage = method.render_cli_usage().strip()
            except (GDOParamError, GDODBException):
                allowed = False
            output.add_field(GDT_HTML().text(f'### {trigger}'))
            if not allowed:
                output.add_fields(GDT_Glyph(' '), GDT_Colored('red').add_field(GDT_Glyph('(NO!)')))
            output.add_field(GDT_HTML().text(f'\n{descr}\n{usage}' if descr else f'\n{usage}'))
        if footer:
            output.add_field(GDT_HTML().text(f'\n\n{footer}'))
        return output

    def show_all_commands(self):
        loader = ModuleLoader.instance()
        grouped = {}
        meths = loader._meths if self.param_value('short') else loader._methods
        for klass in meths.values():
            method = klass()
            module_name = method.gdo_module().render_name()
            method.env_copy(self)
            if method.allows_connector() and not method.gdo_method_hidden():
                trigger = method.gdo_trigger()
                if module_name not in grouped:
                    grouped[module_name] = []
                # Some commands decide permissions from a required argument
                # (for example Logs/UserMethod).  `$help` has no argument to
                # supply here, so list those commands as unavailable instead
                # of aborting the complete command list.
                try:
                    allowed = method.has_permission(self._env_user, False)
                except (GDOParamError, GDODBException):
                    allowed = False
                if allowed:
                    trigger_colored = 'green'
                else:
                    trigger_colored = 'red'
                grouped[module_name].append([trigger, trigger_colored])

        grouped_sorted = {module: sorted(triggers, key=lambda x: x[0]) for module, triggers in sorted(grouped.items())}

        output = GDT_Span().add_field(GDT_Trans().text('msg_help_commands_prefix'))
        for group_index, (module, triggers) in enumerate(grouped_sorted.items()):
            if group_index:
                output.add_field(GDT_Glyph(', '))
            output.add_field(GDT_Bold().add_field(GDT_Glyph(module)))
            output.add_field(GDT_Glyph(': '))
            for trigger_index, (trigger, color) in enumerate(triggers):
                if trigger_index:
                    output.add_field(GDT_Glyph(', '))
                output.add_field(GDT_Colored(color).add_field(GDT_Glyph(trigger)))
        return output.add_field(GDT_Trans().text('msg_help_commands_suffix'))
