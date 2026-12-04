from gdo.base.Render import Mode
from gdo.base.WithName import WithName
from gdo.core.GDT_Container import GDT_Container
from gdo.core.GDT_TemplateHTML import tplhtml
from gdo.ui.WithFlow import WithFlow


class GDT_Bar(WithName, GDT_Container):

    __slots__ = ('_flow_horz', '_group_starts', '_entry_modules', '_active_module', '_reverse_groups')

    def __init__(self, name: str = None):
        super().__init__()
        self._name = name
        self._group_starts = set()
        self._entry_modules = {}
        self._active_module = None
        self._reverse_groups = False
        # self.name(name or self.generate_name())

    def reverse_groups(self):
        self._reverse_groups = True
        return self

    def render_html(self, mode: Mode = Mode.render_html):
        return f'<ul id="bar-{self._name}" class="gdt-bar {self.render_class()}">{self.render_bar_fields()}</ul>'
        # return tplhtml('ui', 'bar.html', {
        #         'name': self.get_name(),
        #         'html_class': self.render_class(),
        #         'fields': self.render_bar_fields(),
        #     })

    def render_bar_fields(self):
        fields = []
        indices = range(len(self._fields))
        if self._reverse_groups:
            boundaries = sorted(self._group_starts | {0, len(self._fields)})
            groups = list(zip(boundaries, boundaries[1:]))
            indices = (index for start, end in reversed(groups) for index in range(start, end))
        for index in indices:
            gdt = self._fields[index]
            classes = []
            if index in self._group_starts:
                classes.append('gdt-bar-group-start')
            if self._active_module is not None and self._entry_modules.get(index) == self._active_module:
                classes.append('gdo-active-module')
            class_attr = f' class="{" ".join(classes)}"' if classes else ''
            fields.append(f'<li{class_attr}>{gdt.render_html()}</li>')
        return "\n".join(fields)
