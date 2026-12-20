from gdo.admin.GDT_Module import GDT_Module
from gdo.base.Application import Application
from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDO_ModuleVal import GDO_ModuleVal
from gdo.base.GDT import GDT
from gdo.base.Method import Method
from gdo.core.GDT_Name import GDT_Name
from gdo.core.GDT_String import GDT_String


class ipc_modconf(Method):
    """
    Update a module config.
    """

    @classmethod
    def gdo_trigger(cls) -> str:
        return ''

    def gdo_parameters(self) -> list[GDT]:
        return [
            GDT_Module('module').not_null(),
            GDT_Name('key').not_null(),
            GDT_String('value').not_null(),
        ]

    def get_module(self) -> GDO_Module:
        return self.param_value('module')

    async def gdo_execute(self) -> GDT:
        """
        Only update the module config.
        """
        module = self.get_module()
        key = self.param_val('key')
        val = self.param_val('value')
        gdt = module.module_config().get(key)
        if Application.IS_HTTP and gdt is not None:
            # Dog already committed the value. Replaying a delayed notification
            # must not write an old mode back or send it back to Dog.
            row = GDO_ModuleVal.table().get_by_id(module.get_id(), key)
            if row:
                gdt.val(row.gdo_val('mv_val'))
            return self.empty()
        if gdt is not None and gdt.validate(val):
            await module.save_config_val(key, val)
        return self.empty()
