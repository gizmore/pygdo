from gdo.admin.GDT_Module import GDT_Module
from gdo.base.Exceptions import GDOException
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.base.ModuleLoader import ModuleLoader
from gdo.core.GDT_AutoInc import GDT_AutoInc
from gdo.core.GDT_String import GDT_String


class GDO_GDOTable(GDO):

    def gdo_persistent(self) -> bool:
        return True

    def gdo_columns(self) -> list[GDT]:
        return [
            GDT_AutoInc('gdot_id'),
            GDT_Module('gdot_module').not_null(),
            GDT_String('gdot_name').not_null(),
        ]

    @classmethod
    def register_table(cls, class_name: type[GDO]):
        module_id = class_name.gdo_module().get_id()
        if not module_id or module_id == '0':
            raise GDOException(f"GDO table owner is not installed: {class_name.__name__}")
        if row := cls.table().get_by('gdot_name', class_name.__name__):
            old_id = row.gdo_val('gdot_module')
            if old_id != module_id:
                from gdo.base.GDO_Module import GDO_Module
                modules = GDO_Module.table()
                old_module = modules.select('module_id').where(f'module_id={modules.quote(old_id)}')
                if old_module.first().nocache().exec().fetch_val() is not None:
                    raise GDOException(f"GDO table belongs to another module: {class_name.__name__}")
                # Reinstallation can assign a new module ID. Keep the table ID
                # stable for translations and other references to this registry.
                row.save_val('gdot_module', module_id)
        else:
            cls.blank({
                'gdot_module': module_id,
                'gdot_name': class_name.__name__,
            }).insert()

    def get_ref_table(self) -> GDO:
        module_id = self.gdo_val('gdot_module')
        table_name = self.gdo_val('gdot_name')
        loader = ModuleLoader.instance()
        loader.load_modules_fs()
        for module in loader._cache.values():
            if module.get_id() != module_id:
                continue
            for gdo_class in module.gdo_classes():
                if gdo_class.__name__ == table_name:
                    return gdo_class.table()
            break
        raise GDOException(f"Unknown GDO table reference: {module_id}:{table_name}")
