from redis.exceptions import RedisError

from gdo.base.Application import Application
from gdo.core.GDO_User import GDO_User
from gdo.core.GDT_Secret import GDT_Secret
from gdo.form.MethodForm import MethodForm
from gdo.user.LinkRequest import LinkRequest


class LinkCode(GDT_Secret):
    def html_value(self):
        return ''


class accept_link(MethodForm):
    """Accept an account link code while signed in to the named web account."""

    def gdo_connectors(self):
        return 'web'

    def gdo_parameters(self):
        return [LinkCode('token').ascii().maxlen(80).not_null()]

    def gdo_execute(self):
        if Application.IS_HTTP:
            Application.header('Cache-Control', 'no-store')
            Application.header('Referrer-Policy', 'no-referrer')
        return super().gdo_execute()

    def gdo_create_form(self, form):
        form.href(self.href())
        form.text('info_user_accept_link')
        form.add_field(self.parameters()['token'])
        super().gdo_create_form(form)

    def form_submitted(self):
        if not Application.IS_HTTP or Application.get_request_method() != 'POST':
            return self.empty()
        master = self._env_user
        origin = getattr(self, '_env_reply_to', None)
        if (not self.allows_connector() or not master.is_authenticated() or not master.is_member()
                or not master.is_persisted() or master.is_deleted() or
                (origin and origin.get_id() != master.get_id())):
            return self.err('err_user_link_request_account')
        master_id = int(master.get_id())
        token = self.param_val('token')
        slave_id = LinkRequest.slave_id(token)
        if not slave_id or slave_id == master_id:
            return self.err('err_user_link_request_invalid')
        try:
            if not LinkRequest.consume(master_id, slave_id, token):
                return self.err('err_user_link_request_invalid')
        except RedisError:
            return self.err('err_user_link_request_unavailable')
        # A POST runs inside Method's transaction. Lock both fresh rows in id order
        # so two approvals cannot turn unlinked accounts into a link cycle.
        users = GDO_User.table()
        accounts = {int(user.get_id()): user for user in users.select()
                    .where(f'user_id IN ({master_id},{slave_id})').order('user_id').for_update().exec()}
        slave = accounts.get(slave_id)
        master = accounts.get(master_id)
        if not (slave and master and slave.is_member() and master.is_member()
                and not slave.is_deleted() and not master.is_deleted()):
            return self.err('err_user_link_request_invalid')
        if slave.get_linked_user() or master.get_linked_user():
            return self.err('err_user_link_request_linked')
        # Do not silently delegate all existing secondary accounts of this user.
        if users.select('user_id').where(f'user_link={slave_id}').first().for_update().exec().fetch_val():
            return self.err('err_user_link_request_has_dependents')
        slave.save_val('user_link', master.get_id())
        return self.reply('msg_user_link_accepted', (slave.render_name(), master.render_name()))
