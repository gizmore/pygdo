from gdo.base.Application import Application
from gdo.base.Exceptions import GDODBException, GDOParamError
from gdo.base.Method import Method
from gdo.base.Render import Mode
from gdo.core.GDT_Sitemap import GDT_MethodInventory, GDT_Sitemap


class sitemap(Method):

    @classmethod
    def gdo_trigger(cls) -> str:
        return 'sitemap.overview'

    def gdo_render_title(self) -> str:
        return 'Sitemap'

    def gdo_transactional(self) -> bool:
        return False

    def gdo_execute(self) -> GDT_Sitemap | GDT_MethodInventory:
        if self._raw_args.get_mode() in (Mode.render_xml, Mode.render_rss):
            return self.public_sitemap()
        if Application.IS_HTTP:
            Application.header('Cache-Control', 'private, no-store')
            Application.header('X-Robots-Tag', 'noindex')
        return GDT_MethodInventory(self.method_inventory())

    def method_inventory(self) -> dict[str, list[str]]:
        """List permitted methods without executing them or publishing action links."""
        inventory = {}
        is_web = self._env_server.get_connector().get_name().lower() == 'web'
        for module in Application.LOADER.enabled():
            if not module.is_enabled():
                continue
            names = set()
            for method in module.get_methods():
                method.env_copy(self)
                trigger = method.gdo_trigger()
                if (not is_web and not trigger) or method.gdo_method_hidden() or not method.allows_connector():
                    continue
                try:
                    with self.without_permission_cache():
                        if method.has_permission(self._env_user, False):
                            names.add(f'{module.get_name}.{method.get_name()}' if is_web else trigger)
                except (GDOParamError, GDODBException):
                    # A parameter-dependent permission cannot be confirmed here.
                    continue
            if names:
                inventory[module.get_name] = sorted(names)
        return dict(sorted(inventory.items()))

    @staticmethod
    def public_sitemap() -> GDT_Sitemap:
        scheme = 'https' if Application.is_tls() or str(Application.config('core.force_tls', '0')) == '1' else 'http'
        prefix = f'{scheme}://{Application.domain()}{Application.get_current_port()}{Application.web_root().rstrip("/")}'
        start = '/' + Application.main_method_url()
        entries = {'/': 'Home'}
        for module in Application.LOADER.enabled():
            if module.is_enabled():
                for path, label in module.gdo_sitemap_entries():
                    if path.startswith('/') and not path.startswith('//'):
                        entries.setdefault('/' if path == start else path, label)
        return GDT_Sitemap([(prefix + path, label) for path, label in entries.items()])
