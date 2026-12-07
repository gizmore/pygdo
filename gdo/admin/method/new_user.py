from contextlib import nullcontext
from hashlib import sha256
from html import escape

from gdo.base.Application import Application
from gdo.base.DBLock import DBLock
from gdo.base.Util import module_enabled
from gdo.core.GDO_Server import GDO_Server
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Name import GDT_Name
from gdo.core.GDT_Secret import GDT_Secret
from gdo.form.MethodForm import MethodForm


class _NewPassword(GDT_Secret):
    def html_value(self) -> str:
        return ''

    def validate(self, val) -> bool:
        if not super().validate(val):
            return False
        if val and len(val.encode('utf-8')) > 72:
            return self.error('err_admin_new_user_password_length')
        return True


class _ConfirmEmail(GDT_Bool):
    def render_form(self):
        checked = ' checked' if self.get_val() == '1' else ''
        return (f'<label><input type="checkbox" name="confirm_email" value="1"{checked}> '
                f'{escape(self.render_label())}</label>')


class new_user(MethodForm):
    @classmethod
    def gdo_trigger(cls) -> str:
        return ''

    def gdo_connectors(self) -> str:
        return 'web'

    def gdo_user_permission(self) -> str:
        return 'admin'

    def gdo_transactional(self) -> bool:
        # Keep the name lock held until the account and credentials commit.
        return False

    def gdo_create_form(self, form):
        form.href(self.href()).text('md_admin_new_user')
        form.add_field(GDT_Name('username').not_null().label('admin_new_username'))
        if module_enabled('login'):
            form.add_field(_NewPassword('password').minlen(4).maxlen(72)
                           .label('admin_new_password').attr('autocomplete', 'new-password'))
        if module_enabled('mail'):
            from gdo.mail.GDT_Email import GDT_Email
            form.add_field(GDT_Email('email').label('admin_new_email'))
            form.add_field(_ConfirmEmail('confirm_email').not_null().initial('0')
                           .label('admin_new_confirm_email'))
        super().gdo_create_form(form)

    def gdo_execute(self):
        if not Application.IS_HTTP or not Application.is_html():
            return self.empty()
        if not self._env_user.is_authenticated() or not self._env_user.is_admin():
            Application.status('403 Forbidden')
            return self.empty()
        if Application.get_request_method() != 'POST':
            return self.render_page()
        return super().gdo_execute()

    def forget_password(self):
        if field := self.parameter('password'):
            field.val(None)
        self._raw_args.args.pop('password', None)

    def form_invalid(self):
        self.forget_password()
        return super().form_invalid()

    async def form_submitted(self):
        name = self.param_val('username')
        password = self.param_val('password') if self.parameter('password') else None
        email = self.param_val('email') if self.parameter('email') else None
        confirmed = self.parameter('confirm_email') is not None and self.param_val('confirm_email') == '1'
        self.forget_password()
        if confirmed and not email:
            self.err('err_admin_new_user_email_required')
            return self.render_page()
        server = GDO_Server.get_by_connector('web')
        if not server:
            self.err('err_admin_new_user_no_web')
            return self.render_page()

        db = Application.db()
        if db.is_in_transaction():
            raise RuntimeError('Web account creation needs its own transaction')
        key = sha256(f'{server.get_id()}:{name.casefold()}'.encode()).hexdigest()
        email_lock = nullcontext()
        if confirmed:
            email_key = sha256(f'{server.get_id()}:{email.casefold()}'.encode()).hexdigest()
            email_lock = DBLock(f'admin-new-mail:{email_key[:48]}')
        with DBLock(f'admin-new-user:{key[:48]}'), email_lock:
            if server.get_user_by_name(name):
                self.err('err_admin_new_user_exists')
                return self.render_page()
            if confirmed and server.get_user_with_settings([('email', '=', email),
                                                             ('email_confirmed', 'IS NOT', None)]):
                self.err('err_admin_new_user_email_exists')
                return self.render_page()
            db.begin()
            try:
                user = await server.create_user(name)
                if password:
                    from gdo.login.module_login import module_login
                    module_login.instance().set_password_for(user, password)
                if email:
                    from gdo.mail.module_mail import module_mail
                    module_mail.instance().set_email_for(user, email, confirmed=confirmed)
                db.commit()
            except BaseException:
                db.rollback()
                raise
        self.clear_form()
        self.msg('msg_admin_new_user_created', (name,))
        return self.render_page()
