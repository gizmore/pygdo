from html import escape

from gdo.base.Application import Application
from gdo.core.GDT_User import GDT_User
from gdo.core.UserLinkToken import UserLinkToken
from gdo.form.MethodForm import MethodForm
from gdo.message.GDT_HTML import GDT_HTML
from gdo.ui.GDT_Link import GDT_Link


class connect(MethodForm):
    """Create a short-lived approval token for connecting another account."""

    @classmethod
    def gdo_trigger(cls) -> str:
        return 'user.connect'

    def gdo_needs_authentication(self) -> bool:
        return True

    def gdo_parameters(self):
        return [GDT_User('slave').not_null()]

    def gdo_create_form(self, form):
        if Application.IS_HTTP:
            form.add_field(GDT_Link('accept_link_request').href(self.gdo_module().href('accept_link')).text(
                'mt_user_accept_link'))
        form.add_field(self.parameters()['slave'])
        super().gdo_create_form(form)

    def form_submitted(self):
        if Application.IS_HTTP and Application.get_request_method() != 'POST':
            Application.status('405 Method Not Allowed')
            return self.empty()
        master = self._env_user
        slave = self.param_value('slave')
        if slave.get_id() == master.get_id() or slave.get_effective_user().get_id() == master.get_id():
            return self.empty('This account is already linked to you.')
        if slave.get_linked_user():
            return self.empty('This account is already linked. Unlink it before creating a new request.')
        token = UserLinkToken.create(master, slave)
        command = f'{slave.get_server().get_trigger()}user.approve {token}'
        if Application.IS_HTTP:
            Application.header('Cache-Control', 'no-store')
            return GDT_HTML().html(
                f'<p>Ask {escape(slave.render_name())} to send this command:</p>'
                f'<pre><code>{escape(command)}</code></pre>'
                f'<p>Approval code: <code>{escape(token)}</code></p>')
        return self.empty(
            f'Ask {slave.render_name()} to send: {command}')
