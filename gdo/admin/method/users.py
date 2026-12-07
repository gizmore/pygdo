from gdo.base.Application import Application
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.base.Query import Query
from gdo.base.ModuleLoader import ModuleLoader
from gdo.core.GDO_User import GDO_User
from gdo.core.GDT_Container import GDT_Container
from gdo.core.GDT_Field import GDT_Field
from gdo.core.GDT_UserSetting import GDT_UserSetting
from gdo.core.WithObject import WithObject
from gdo.table.MethodQueryTable import MethodQueryTable
from gdo.ui.GDT_Button import GDT_Button
from gdo.ui.GDT_Link import GDT_Link
from gdo.base.util.href import href


def setting_identifier(name: str) -> str:
    """Quote a registered setting name when used as an SQL identifier."""
    return '`' + name.replace('`', '``') + '`'


class GDT_EditUser(GDT_Link):
    """An action column; it must never become part of SQL filtering/sorting."""

    def is_filterable(self) -> bool:
        return False

    def is_orderable(self) -> bool:
        return False


class users(MethodQueryTable):

    @classmethod
    def gdo_trigger(cls) -> str:
        return ''

    def gdo_user_permission(self) -> str | None:
        return 'admin'

    def gdo_execute(self) -> GDT:
        table = super().gdo_execute()
        if self._env_http and Application.is_html() and self._env_user.is_admin():
            button = (GDT_Button('new_user').href(href('admin', 'new_user'))
                      .text('mt_admin_new_user').icon('add'))
            return GDT_Container().vertical().add_fields(button, table)
        return table

    def gdo_paginate_size(self) -> int:
        return 50

    def gdo_order_default(self) -> str:
        return 'gdo_user.user_id ASC'

    def gdo_table(self) -> GDO:
        return GDO_User.table()

    def setting_fields(self) -> list[GDT]:
        ModuleLoader.instance().init_user_settings()
        fields = []
        for name, template in sorted(GDT_UserSetting.KNOWN.items()):
            if not isinstance(template, GDT_Field) or template.is_secret():
                continue
            field = template.copy_as(name)
            render_cell = field.render_cell
            filter_query = field.gdo_filter_query
            search_query = field.gdo_search_query
            column = f'user_settings.{setting_identifier(name)}'

            def render_setting_cell(field=field, render_cell=render_cell) -> str:
                return render_cell() if field.get_val() is not None else '---'

            def render_setting_json(field=field):
                # The table wrapper adds the key.  Returning only the value
                # keeps an unset setting JSON-null rather than nesting it.
                return field.get_val()

            def use_setting_column(callback, *args, field=field, column=column):
                original_name = field.get_name()
                field.name(column)
                try:
                    return callback(*args)
                finally:
                    field.name(original_name)

            def filter_setting_query(gdo, query, callback=filter_query, use_column=use_setting_column):
                return use_column(callback, gdo, query)

            if isinstance(field, WithObject):
                def filter_setting_object_query(gdo, query, field=field, column=column):
                    if not (value := field.get_val()):
                        return
                    table = field._table
                    primary = table.primary_key_column()
                    if name := table.name_column():
                        subquery = table.select().only_select(primary.get_name())
                        name.copy_as(name.get_name()).val(value).gdo_filter_query(table, subquery)
                        query.where(f'{column} IN ({subquery.build_query()})')
                    else:
                        query.where(f'{column}={GDT.quote(value)}')

                filter_setting_query = filter_setting_object_query

            def search_setting_query(query, term, callback=search_query, use_column=use_setting_column):
                return use_column(callback, query, term)

            field.render_cell = render_setting_cell
            field.render_json = render_setting_json
            field.gdo_filter_query = filter_setting_query
            field.gdo_search_query = search_setting_query
            fields.append(field)
        return fields

    def gdo_table_headers(self) -> list[GDT]:
        headers = super().gdo_table_headers()
        edit = GDT_EditUser('edit_user').label('edit')
        return headers[:1] + [edit] + headers[1:] + self.setting_fields()

    def render_edit_user(self, _gdt: GDT, user: GDO_User) -> str:
        return GDT_Link().text('edit').href(
            href('admin', 'edit_user', f'&user={user.get_id()}')
        ).icon('edit').text('edit').render()

    def gdo_table_query(self) -> Query:
        query = super().gdo_table_query().only_select('gdo_user.*')
        fields = self.setting_fields()
        if fields:
            columns = []
            for field in fields:
                name = field.get_name()
                identifier = setting_identifier(name)
                columns.append(f'MAX(CASE WHEN uset_key={GDT.quote(name)} THEN uset_val END) AS {identifier}')
                query.select(f'user_settings.{identifier} AS {identifier}')
            query.join('LEFT JOIN (SELECT uset_user, ' + ', '.join(columns) +
                       ' FROM gdo_usersetting GROUP BY uset_user) user_settings '
                       'ON user_settings.uset_user=gdo_user.user_id')
        return query

    def gdo_table_search_query(self, query: Query, term: str):
        if term:
            escaped = GDT.escape_search(term)
            query.search_where(
                "EXISTS (SELECT 1 FROM gdo_usersetting "
                "WHERE uset_user=gdo_user.user_id "
                f"AND uset_val LIKE '%{escaped}%')")
