from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from gdo.base.Exceptions import GDOException
from gdo.base.GDT import GDT
from gdo.message.editor.HTML2GDT import HTML2GDT

if TYPE_CHECKING:
    from purifier.purifier import HTMLPurifier


class Editor:

    @classmethod
    def get_name(cls) -> str:
        raise GDOException(f"{cls.__name__} has to implement get_name()")

    @classmethod
    def to_html(cls, input: str) -> str:
        return cls.filter_html(input)

    @classmethod
    def from_html(cls, html: str) -> str:
        """Serialize canonical HTML for this editor's input field.

        HTML is currently the built-in editor, but keeping this conversion at
        the editor boundary means PM storage remains correct when other
        editors are added later.
        """
        return cls.filter_html(html)

    @classmethod
    def filter_html(cls, html: str) -> str:
        purifier = cls.get_purifier()
        return purifier.feed(html) if html else ''

    @classmethod
    @functools.cache
    def get_purifier(cls) -> HTMLPurifier:
        from purifier.purifier import HTMLPurifier

        return HTMLPurifier({
            'div': ['style'],
            'span': ['style'],
            'a': ['href', 'style'],
            'p': [],
            'b': [],
            'i': [],
            'u': [],
            's': [],
            'strike': [],
            'del': [],
            'br': [],
            'hr': [],
            'pre': [],
            'h1': [],
            'h2': [],
            'h3': [],
            'h4': [],
            'h5': [],
            'h6': [],
        })

    @classmethod
    def parse_tree(cls, html: str) -> GDT:
        return HTML2GDT().parse(html)
