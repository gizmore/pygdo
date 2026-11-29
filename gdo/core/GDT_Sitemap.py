from html import escape
from xml.etree.ElementTree import Element, SubElement, indent, tostring

from gdo.base.GDT import GDT


class GDT_Sitemap(GDT):
    def __init__(self, entries: list[tuple[str, str]]):
        super().__init__()
        self.entries = entries

    def render_xml(self) -> str:
        root = Element('urlset', {'xmlns': 'http://www.sitemaps.org/schemas/sitemap/0.9'})
        for url, _label in self.entries:
            SubElement(SubElement(root, 'url'), 'loc').text = url
        indent(root)
        return tostring(root, encoding='utf-8', xml_declaration=True).decode('utf-8')

    def render_txt(self) -> str:
        return '\n'.join(['Sitemap:', *(f'• {label}: {url}' for url, label in self.entries)])

    def render_html(self) -> str:
        links = ''.join(f'<li><a href="{escape(url)}">{escape(label)}</a></li>' for url, label in self.entries)
        return f'<h1>Sitemap</h1><ul>{links}</ul>'


class GDT_MethodInventory(GDT):
    def __init__(self, modules: dict[str, list[str]]):
        super().__init__()
        self.modules = modules

    def render_txt(self) -> str:
        total = sum(map(len, self.modules.values()))
        lines = [f'Sitemap: {total} methods']
        lines.extend(f'{module}: {", ".join(methods)}' for module, methods in self.modules.items())
        return '\n'.join(lines)

    def render_html(self) -> str:
        sections = []
        for module, methods in self.modules.items():
            entries = ''.join(f'<li><code>{escape(method)}</code></li>' for method in methods)
            sections.append(f'<details><summary>{escape(module)} ({len(methods)})</summary><ul>{entries}</ul></details>')
        return '<h1>Method overview</h1>' + ''.join(sections)
