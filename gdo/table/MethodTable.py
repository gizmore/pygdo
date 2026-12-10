import functools
from functools import lru_cache
from html import escape
from typing import Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from gdo.base.Application import Application
from gdo.base.Exceptions import GDOException
from gdo.base.GDO import GDO
from gdo.base.GDOSorter import GDOSorter
from gdo.base.GDT import GDT
from gdo.base.Render import Mode, Render
from gdo.base.Result import Result
from gdo.base.Util import module_config_value
from gdo.core.WithGDO import WithGDO
from gdo.form.GDT_Form import GDT_Form
from gdo.form.GDT_Hidden import GDT_Hidden
from gdo.form.GDT_Submit import GDT_Submit
from gdo.form.MethodForm import MethodForm
from gdo.message.GDT_HTML import GDT_HTML
from gdo.table.GDT_PageMenu import GDT_PageMenu
from gdo.table.module_table import module_table
from gdo.table.GDT_Filter import GDT_Filter
from gdo.table.GDT_Order import GDT_Order
from gdo.table.GDT_PageNum import GDT_PageNum
from gdo.table.GDT_Search import GDT_Search
from gdo.table.GDT_Table import GDT_Table, TableMode
from gdo.ui.GDT_Link import GDT_Link


class MethodTable(WithGDO, MethodForm):
    """
    A method that displays a table.
    """

    _curr_table_row_id: int

    def gdo_needs_authentication(self) -> bool:
        """Table views are public unless a subclass restricts access."""
        return False

    def __init__(self):
        super().__init__()
        self._curr_table_row_id = 0

    def parameters(self, reset: bool = False) -> dict[str,GDT]:
        if hasattr(self, '_parameters') and not reset:
            return self._parameters
        params = super().parameters(reset)
        for gdt in self.table_parameters():
            self.init_parameter(gdt)
        return params

    ################
    # Table Params #
    ################

    @functools.cache
    def table_parameters(self) -> Iterator[GDT]:
        if self.gdo_paginated():
            yield GDT_PageNum(self.gdo_paginate_name()).initial('1').positional(self.gdo_page_positional())
        if self.gdo_ordered():
            yield GDT_Order(self.gdo_order_name()).initial([self.gdo_order_default()])
        if self.gdo_filtered():
            yield GDT_Filter(self.gdo_filter_name())
        if self.gdo_searched():
            yield GDT_Search(self.gdo_search_name()).label('search').positional(self.gdo_search_positional())

    def table_order_field(self) -> GDT_Order:
        return self.parameter(self.gdo_order_name())

    def table_filter_field(self) -> GDT_Filter:
        return self.parameter(self.gdo_filter_name())

    def table_search_field(self) -> GDT_Search:
        return self.parameter(self.gdo_search_name())

    def table_reset_href(self) -> str:
        """Return the form URL without this table's state parameters."""
        href = Application.current_href()
        parts = urlsplit(href)
        table_parameters = {
            self.gdo_paginate_name(), self.gdo_order_name(),
            self.gdo_filter_name(), self.gdo_search_name(), 'submit',
        }
        query = [
            (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key not in table_parameters
        ]
        return urlunsplit((
            parts.scheme, parts.netloc, parts.path,
            urlencode(query, doseq=True), parts.fragment,
        ))

    def table_search_form(self) -> GDT_Form:
        reset = self.table_reset_href()
        parts = urlsplit(reset)
        action = urlunsplit(parts._replace(query=''))
        search = self.table_search_field()
        form = GDT_Form().slim().get().href(action).text('info_search')
        # A browser's GET form replaces the action query string on submit.
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            form.add_field(GDT_Hidden(escape(key)).val(value))
        form.add_field(search)
        form.actions().add_field(GDT_Submit().text('search'))
        filtered = self.gdo_filtered()
        if filtered or search.get_val():
            label = 'btn_clear_table_filters' if filtered else 'btn_clear_table_search'
            form.actions().add_field(GDT_Link().href(reset).text(label))
        return form

    def table_paginate_field(self) -> GDT_PageNum:
        return self.parameter(self.gdo_paginate_name())

    #############
    # Page Menu #
    #############
    def get_page_menu(self) -> GDT_PageMenu|GDT_HTML:
        if self.gdo_paginated():
            page_menu = GDT_PageMenu(self.get_name() + '_page_menu')
            page_menu.paginate(self)
            return page_menu
        return GDT_HTML()

    def get_page_menu_run_len(self) -> int:
        return module_table.instance().cfg_page_menu_ipp()

    ##################
    # Abstract table #
    ##################

    def gdo_table(self) -> GDO:
        raise GDOException(f"{self.__class__.__name__} does not implement gdo_table()")

    def gdo_table_mode(self) -> TableMode:
        return TableMode.TABLE

    def gdo_table_headers(self) -> list[GDT]:
        return list(filter(lambda gdt: not gdt.is_hidden(), self.gdo_table().columns().values()))

    def gdo_render_table_headers(self) -> bool:
        """Whether the HTML table should render its column-label row."""
        return True

    @lru_cache(maxsize=None)
    def _table_headers(self) -> list[GDT]:
        return self.gdo_table_headers()

    def gdo_table_result(self) -> Result:
        raise GDOException(f"{self.__class__.__name__} does not implement gdo_table_result()")

     ##################
    # Abstract hooks #
    ##################
    def gdo_create_table(self, table: GDT_Table):
        pass

    def gdo_table_sort_result(self, result: list[GDO]) -> list[GDO]:
        """Apply a table-specific stable ordering after the requested sort."""
        return result

    #####################
    # Abstract Features #
    #####################

    def gdo_max_results(self) -> int:
        return module_config_value('table', 'table_ipp')

    def gdo_page_positional(self) -> bool:
        return True

    def gdo_paginated(self) -> bool:
        return True

    def gdo_render_pagination(self) -> bool:
        return self.gdo_paginated()

    def gdo_render_pagination_top(self) -> bool:
        return self.gdo_render_pagination()

    def gdo_render_pagination_bottom(self) -> bool:
        return self.gdo_render_pagination()

    def get_page_num(self) -> int:
        return self.param_value(self.gdo_paginate_name())

    def get_num_pages(self) -> int:
        return ((self.get_num_results()-1) // self.gdo_paginate_size()) + 1

    def gdo_paginate_size(self) -> int:
        return module_table.instance().cfg_ipp()

    def gdo_paginate_name(self) -> str:
        return 'page'

    def gdo_ordered(self) -> bool:
        return True

    def gdo_order_name(self) -> str:
        return 'o'

    def gdo_order_default(self):
        for gdt in self.gdo_table_headers():
            if gdt.is_orderable():
                return f"{gdt.get_name()} {gdt.default_order()}"

    def gdo_filtered(self) -> bool:
        return True

    def gdo_filter_name(self) -> str:
        return 'f'

    def gdo_searched(self) -> bool:
        return True

    def gdo_search_positional(self) -> bool:
        return False

    def gdo_search_name(self) -> str:
        return 's'

    #########
    # Table #
    #########
    def get_num_results(self) -> int:
        result = self.gdo_table_result()._data
        result = self.apply_table_search_result(result)
        if self.gdo_filtered():
            result = GDOSorter.filter(result, self.parameter(self.gdo_filter_name()))
        return len(result)

    def apply_table_search_result(self, result: list[GDO]) -> list[GDO]:
        if self.gdo_searched():
            search = self.table_search_field().gdo(self.gdo_table())
            result = GDOSorter.search(result, search)
        return result

    @functools.cache
    def get_table(self) -> GDT_Table:
        table = GDT_Table()
        table.method(self)
        self.gdo_create_table(table)
        return table

    def get_table_result(self) -> Result:
        result = self.gdo_table_result()._data
        result = self.apply_table_search_result(result)
        if self.gdo_ordered():
            result = GDOSorter.sort(result, self.parameter(self.gdo_order_name()))
        result = self.gdo_table_sort_result(result)
        if self.gdo_filtered():
            result = GDOSorter.filter(result, self.parameter(self.gdo_filter_name()))
        if self.gdo_paginated():
            result = GDOSorter.paginate(result, self.parameter(self.gdo_paginate_name()), self.gdo_paginate_size())
            if max := self.gdo_max_results():
                result = GDOSorter.limit(result, max)
        return result

    ########
    # Exec #
    ########
    def gdo_execute(self) -> GDT:
        table = self.get_table()
        table.mode(self.gdo_table_mode())
        if self.gdo_paginated():
            self._curr_table_row_id = self.gdo_paginate_size() * (self.table_paginate_field().get_value() - 1)
        else:
            self._curr_table_row_id = 0
        return table

    ##########
    # Render #
    ##########
    def render(self, mode: Mode = Mode.render_html):
        return self.get_table().render(mode)

    def render_gdo(self, gdo: GDO, mode: Mode) -> any:
        if mode == Mode.render_json:
            return { gdt.get_name(): gdt.gdo(gdo).render_json() for gdt in self.gdo_table_headers()}
        self._curr_table_row_id += 1
        return f"{Render.bold(str(self._curr_table_row_id), mode)}-{gdo.render_name()}"

    def render_page(self) -> GDT:
        return self.get_table()
