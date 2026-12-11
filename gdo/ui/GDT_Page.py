import functools

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.GDT import GDT
from gdo.base.LazyImporter import LazyImporter
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Mode
from gdo.base.UserTemp import UserTemp
from gdo.core.GDT_Container import GDT_Container
from gdo.core.GDT_Serialize import GDT_Serialize, SerializeMode
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_TemplateHTML import tplhtml
from gdo.ui.GDT_Bar import GDT_Bar


class GDT_Page(GDT):

    # These are fixed and only filled in init mode of a server run.
    _js: list[str] = []
    _css: list[str] = []
    _link: str = ''
    _meta: str = ''

    _result: GDT
    _method: Method

    _title_bar: GDT_Bar
    _top_bar: GDT_Container  # top response
    _left_bar: GDT_Bar
    _right_bar: GDT_Bar
    _bottom_bar: GDT_Container

    @classmethod
    def clear_assets(cls):
        cls._js = []
        cls._css = []
        cls._link = ''
        cls._meta = ''
        # Application.clear_assets()

    @classmethod
    def instance(cls):
        return Application.get_page()

    def init(self):
        self._title_bar = GDT_Bar('title').horizontal()
        self._top_bar = GDT_Container()
        self._left_bar = GDT_Bar('left').vertical()
        self._right_bar = GDT_Bar('right').vertical().reverse_groups()
        self._bottom_bar = GDT_Container()
        Application.clear_assets()
        return self

    def result(self, result: GDT):
        self._result = result
        return self

    def method(self, method: Method):
        self._method = method
        return self

    def render_txt(self) -> str:
        return self._result.render_txt()

    def render_xml(self) -> str:
        return self._result.render_xml()

    def render_rss(self) -> str:
        return self._result.render_rss()

    def render_html(self):
        active_module = self._method.gdo_module().get_name
        for bar in (self._left_bar, self._right_bar):
            bar._active_module = active_module
        result = ''
        if seconds := self._method.gdo_cached():
            key = self._method._raw_args.get_args_cache_key(self._method)
            if not (result := Cache.get_timed_cache(key)):
                result = self._result.render(Mode.render_html)
                Cache.add_timed_cache(key, seconds, result)
        if not result: result = self._result.render(Mode.render_html)
        user = self.gdo_user().current()
        flash = UserTemp.render_flash(user, not 300 <= Application.get_status_code() < 400)
        html = tplhtml('ui', 'page.html', {
            'lang': Application.get_lang_iso(),
            'result': result,
            'title': self._method.gdo_render_title(),
            'descr': self._method.gdo_render_descr(),
            'keywords': self._method.gdo_render_keywords(),
            'css': self.render_css(),
            'css_inline': self.render_css_inline(),
            'link': self._link,
            'link_inline': self.application().STORAGE.link_inline,
            'meta': self._meta,
            'meta_inline': self.application().STORAGE.meta_inline,
            'js': self.render_js(),
            'js_inline': self.render_js_inline(),
            'flash': flash,
            'top_bar': self._top_bar.render_html(),
            'left_bar': self._left_bar.render_html(),
            'right_bar': self._right_bar.render_html(),
            'title_bar': self._title_bar.render_html(),
            'bottom_bar': self._bottom_bar.render_html(),
        })
        s = GDT_String('html').val(html)
        Application.publish_event('render_html', s)
        return s.get_val()

    def render_js_inline(self) -> str:
        js = self.application().STORAGE.js_inline
        return f'<script>\n{js}\n</script>' if js else ''

    def render_css_inline(self) -> str:
        css = self.application().STORAGE.css_inline
        return f'<script>\n{css}\n</script>' if css else ''

    @classmethod
    def render_js(cls) -> str:
        return cls._render_assets(tuple(cls._js), '<script src="{}"></script>')

    @classmethod
    def render_css(cls) -> str:
        return cls._render_assets(tuple(cls._css), '<link rel="stylesheet" href="{}">')

    @staticmethod
    @functools.lru_cache(maxsize=8)
    def _render_assets(assets: tuple[str, ...], markup: str) -> str:
        # Key on the actual asset list, including its order and versions.
        return '\n'.join(markup.format(url) for url in dict.fromkeys(assets))

    def render_json(self):
        json = {
            'code': Application.get_status_code(),
            'data': self._result.render_json(),
        }
        return GDT_Serialize('json').mode(SerializeMode.JSON).to_val(json)

    def init_sidebars(self):
        bars = (self._left_bar, self._right_bar)
        initial = [len(bar._fields) for bar in bars]
        groups = [[], []]
        for module in sorted(ModuleLoader.instance().enabled(), key=lambda module: module._priority, reverse=True):
            starts = [len(bar._fields) for bar in bars]
            module.gdo_init_sidebar(self)
            for bar, start, entries in zip(bars, starts, groups):
                if len(bar._fields) > start:
                    sort = module.gdo_val('module_sort')
                    entries.append((int(sort) if sort is not None else module._priority,
                                    module.get_name, bar._fields[start:]))

        # Sort the collected groups, not the hooks: those also populate the
        # title and bottom bars. Equal values keep their existing priority order.
        for bar, start, entries in zip(bars, initial, groups):
            del bar._fields[start:]
            for _, name, fields in sorted(entries, key=lambda group: group[0], reverse=True):
                group_start = len(bar._fields)
                bar._group_starts.add(group_start)
                bar._fields.extend(fields)
                for index in range(group_start, len(bar._fields)):
                    bar._entry_modules[index] = name
