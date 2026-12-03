import html

from gdo.base.Application import Application
from gdo.base.GDT import GDT
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_User import GDT_User
from gdo.form.GDT_Form import GDT_Form
from gdo.form.MethodForm import MethodForm
from gdo.mail.GDT_MailAudience import allows_mail
from gdo.mail.Mail import Mail
from gdo.ui.GDT_Title import GDT_Title


class send(MethodForm):

    def gdo_needs_authentication(self) -> bool:
        return False  # The recipient chooses whether guests can contact them.

    def gdo_captcha(self) -> bool:
        return Application.IS_HTTP and (not self._env_user or not self._env_user.is_authenticated())

    def gdo_parameters(self) -> list[GDT]:
        return [
            GDT_User("to").not_null().with_completion(),
            GDT_Title("subject").not_null(),
            GDT_RestOfText("body").label('message').not_null()
        ]

    def gdo_create_form(self, form: GDT_Form) -> None:
        form.add_fields(*self.gdo_parameters())
        super().gdo_create_form(form)

    def form_submitted(self) -> GDT:
        if Application.IS_HTTP and Application.get_request_method() != 'POST':
            return self.err('err_mail_unavailable')
        sender = self._env_user
        to = self.param_value('to').get_effective_user()
        if not allows_mail(to, sender) or not to.get_mail():
            return self.err('err_mail_unavailable')
        mail = Mail.from_bot()
        if sender and sender.is_authenticated():
            if address := sender.get_effective_user().get_mail():
                mail.reply_to(address)
        mail.subject(self.param_val('subject'))
        mail.body(html.escape(self.param_value('body')).replace('\n', '<br>'))
        mail.send_to_user(to)
        return self.msg('msg_mail_send')
