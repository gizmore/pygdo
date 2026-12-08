from __future__ import annotations

import sys

from typing_extensions import Self

from typing import TYPE_CHECKING, Iterator

from gdo.base.Logger import Logger
from gdo.base.Trans import t
from gdo.base.WithPygdo import WithPygdo

if TYPE_CHECKING:
    from gdo.base.Method import Method
    from gdo.base.GDO_Module import GDO_Module

import glob
import importlib

from gdo.base.Application import Application
from gdo.base.Exceptions import GDOException, GDODBException, GDOMethodException
from gdo.base.GDO_ModuleVal import GDO_ModuleVal
from gdo.base.Result import ResultType
from gdo.base.Util import Files, html


class ModuleLoader:
    _cache: dict[str, 'GDO_Module'] # name
    _methods: dict[str, type['Method']] # trigger
    _meths: dict[str, type['Method']] # trigger
    _enabled: list['GDO_Module']

    @classmethod
    def instance(cls) -> Self:
        return Application.LOADER

    def enabled(self) -> list['GDO_Module']:
        return self._enabled

    def reset(self):
        self._cache.clear()

    def gdo_import(self, name: str) -> 'GDO_Module':
        mn = importlib.import_module(f"gdo.{name}")
        if klass := mn.__dict__.get(f"module_{name}"):
            if name not in self._cache:
                self._cache[name] = module = klass.blank({
                    'module_name': name,
                    'module_enabled': '0',
                })
            else:
               module = self._cache[name]
            return module
        raise GDOException(t('err_module', (html(name),)))

    def __init__(self):
        self._cache = {}
        self._enabled = []
        self._methods = {}
        self._meths = {}

    def get_module(self, module_name: str) -> 'GDO_Module':
        return self._cache.get(module_name, None)

    def get_method_type(self, method_trigger: str) -> type[Method]|None:
        trig = method_trigger.lower()
        return self._methods.get(trig, self._meths.get(trig))

    def get_method(self, method_trigger: str) -> Method | None:
        if klass := self.get_method_type(method_trigger):
            return klass()
        return None

    def sort_cache(self):
        cc = sorted(self._cache.items(), key=lambda mod: mod[1]._priority)
        self._cache = {k: v for k, v in cc}
        return self

    def sort_module_dict(self, modules: dict[str,GDO_Module]):
        cc = sorted(modules.items(), key=lambda mod: mod[1]._priority)
        return {k: v for k, v in cc}

    def load_modules_fs(self, pattern='*', installed=False):
        loaded = {}
        patterns = pattern.lower().split(',')
        for pattern in patterns:
            path = Application.file_path('gdo/')
            matches = glob.glob(pattern, root_dir=path)
            if not matches:
                print(f"Pattern {pattern} does not match any module.", file=sys.stderr)
            for dirname in matches:
                # Provider checkouts are activated through their module alias.
                if not dirname.startswith(('_', 'pygdo-')):
                    if Files.is_dir(path + dirname):
                        if module := self.load_module_fs(dirname, installed):
                            loaded[dirname] = module
        self.sort_cache()
        return self.sort_module_dict(loaded)

    def load_module_fs(self, modulename, installed=False):
        if module := self._cache.get(modulename):
            if installed and not module.installed():
                return None
            return module
        if installed and not self.module_installed(modulename):
            return None
        try:
            module = self.gdo_import(modulename)
            if not module:
                raise GDOException(f"Cannot import module {modulename}")
            return module
        except Exception as ex:
            Logger.exception(ex, f'Error importing module {modulename}.')
            return None

    def module_installed(self, modulename: str) -> bool:
        from gdo.base.GDO_Module import GDO_Module
        try:
            if GDO_Module.table().get_by_name(modulename, True):
                return True
        except GDODBException:
            pass
        return False

    def on_module_installed(self, module: 'GDO_Module'):
        self._cache[module.get_name] = module
        module.init()
        # self.init_user_settings()

    def after_delete(self, module: GDO_Module):
        pass
        # if module.get_name in self._cache:
        #     del self._cache[module.get_name]

    def load_modules_db(self, enabled: None | bool = True):
        from gdo.base.GDO_Module import GDO_Module
        back = []
        query = GDO_Module.table().select()
        if isinstance(enabled, bool):
            query.where(f"module_enabled=%i" % enabled)
        result = query.order('module_sort,module_priority').exec()
        for db in result:
            try:
                fs = self.gdo_import(db.gdo_val('module_name'))
                fs.vals(db._vals)
                back.append(fs.all_dirty(False))
            except Exception as ex:
                Logger.exception(ex, f"Error loading module {db.gdo_val('module_name')}.")
        self._enabled = back
        return back

    def load_module_db(self, modulename, enabled=False):
        try:
            from gdo.base.GDO_Module import GDO_Module
            db = GDO_Module.table().get_by_name(modulename)
            fs = self.gdo_import(modulename)
            if db:
                fs.vals(db._vals)
            else:
                return None
            if enabled and not fs.is_enabled():
                return None
            return fs
        except Exception as ex:
            Logger.exception(ex, 'load_module_db')
            return None

    def init_user_settings(self):
        from gdo.core.GDT_UserSetting import GDT_UserSetting
        from gdo.core.GDT_Field import GDT_Field
        # self.load_modules_fs()
        for module in self._cache.values():
            for gdt in module.gdo_user_config():
                if isinstance(gdt, GDT_Field):
                    GDT_UserSetting.register(gdt.writable(False))
            for gdt in module.gdo_user_settings():
                if isinstance(gdt, GDT_Field):
                    GDT_UserSetting.register(gdt)

    def init_gdts(self):
        """Register schema choices and user settings without starting modules."""
        # An installed but disabled provider may still have stored values in
        # another module's enum. Import its declarations without enabling it.
        active = self._enabled
        try:
            installed = self.load_modules_db(None)
        finally:
            self._enabled = active
        for module in installed:
            module.gdo_init_gdts()
        self.load_module_vars()
        self.init_user_settings()

    def init_modules(self, enabled: bool = True, load_vals: bool = False):
        if load_vals:
            self.load_module_vars()
            self.init_user_settings()
        page = Application.get_page()
        page.clear_assets()
        for module in self._cache.values():
            if enabled and not module.is_enabled():
                continue
            if module.is_persisted():
                module.init()

    def reload_modules(self):
        for module in self._cache.values():
            if module.is_enabled():
                module._inited = False
        self.init_modules(True, True)

    def load_module_vars(self):
        result = GDO_ModuleVal.table().select('module_name, mv_key, mv_val').join_object('mv_module').all().exec(False).iter(ResultType.ROW)
        for config in result:
            module_name, key, val = config
            if module := self.get_module(module_name):
                # A module upgrade can legitimately remove a setting. Keep
                # the obsolete persisted value from preventing the module
                # registry from loading.
                if column := module.config_column(key):
                    column.initial(val)

    def init_cli(self):
        """
        Init all methods
        """
        for module in self._cache.values():
            try:
                methods = module.get_method_klasses()
            except Exception as ex:
                Logger.exception(ex, f'Error loading methods for module {module.get_name}.')
                continue
            for method in methods.values():
                try:
                    if trigger := method.gdo_trigger():
                        self._methods[trigger.lower()] = method
                        if trig := method.gdo_trig():
                            self._meths[trig.lower()] = method
                        else:
                            self._meths[trigger.lower()] = method
                except Exception as ex:
                    Logger.exception(ex, f"Error registering method {method.__module__}.{method.__name__}.")

    def get_module_method(self, module_name: str, method_name: str) -> Method:
        module = self.get_module(module_name)
        try:
            return module.get_method(method_name)
        except GDOMethodException:
            # IPC and public routing use ``module.trigger``.  A method may
            # have a Python filename such as ``irc_raw`` while exposing the
            # deliberately nicer trigger ``irc.raw``.
            return module.get_method_by_trigger(f'{module_name}.{method_name}')
