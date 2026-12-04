from gdo.base.Application import Application
from gdo.base.GDT import GDT
from gdo.base.ModuleLoader import ModuleLoader
from gdo.core.GDO_File import GDO_File
from gdo.core.GDT_Token import GDT_Token
from gdo.file.GDT_File import GDT_File
from gdo.file.MethodFile import MethodFile


class preview(MethodFile):

    @classmethod
    def gdo_trigger(cls) -> str:
        return ""

    def gdo_parameters(self) -> list[GDT]:
        return [
            GDT_File('file').display_only().not_null(),
            GDT_Token('token').not_null(),
        ]

    def get_file(self) -> GDO_File:
        return self.param_value('file')[0]

    def gdo_execute(self) -> GDT:
        file = self.get_file()
        token = self.param_val('token')
        if not file or token != file.gdo_hash():
            return self.err('err_token')

        Application.header('Cache-Control', 'private, no-store')
        for module in ModuleLoader.instance().enabled():
            check = getattr(module, 'gdo_file_preview_allowed', None)
            if check and not check(file, self._env_user):
                Application.status('403 Forbidden')
                return self.err('err_file_forbidden')
        return self.render_file(file)
