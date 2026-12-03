from gdo.base.Application import Application
from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDT import GDT
from gdo.core.GDO_User import GDO_User
from gdo.date.Time import Time
from gdo.mail.GDO_Mail import GDO_Mail
from gdo.mail.GDT_Email import GDT_Email
from gdo.mail.GDT_MailAudience import GDT_MailAudience, MAIL_AUDIENCE, NO_ONE, allows_mail
from gdo.ui.GDT_Link import GDT_Link
from gdo.base.GDO import GDO


class module_mail(GDO_Module):

    def gdo_classes(self) -> list[type[GDO]]:
        return [
            GDO_Mail,
        ]

    def gdo_friendencies(self) -> list:
        return [
            'gpg',
            'friends',
        ]

    def gdo_subscribe_events(self):
        Application.EVENTS.subscribe('user_profile_links', self.on_user_profile_links)

    def on_user_profile_links(self, user: GDO_User, links):
        viewer = GDO_User.current()
        if allows_mail(user.get_effective_user(), viewer):
            links.add_field(GDT_Link().href(self.href('send', f'&to={user.get_id()}')).icon('edit').text('link_mail_send'))

    def gdo_user_settings(self) -> list[GDT]:
        return [GDT_MailAudience(MAIL_AUDIENCE).not_null().initial(NO_ONE)]

    def gdo_user_config(self) -> list[GDT]:
        from gdo.date.GDT_DateTime import GDT_DateTime
        return [
            GDT_Email('email').obfuscate().hidden(),
            GDT_DateTime('email_confirmed'),
            # Do not expose ``email`` as a generic writable setting: every
            # address must go through the confirmation flow.  The same form
            # also handles accounts which do not have an old address yet.
            GDT_Link('change_mail').href(self.href('change_mail')).text('link_change_mail'),
        ]

    def set_email_for(self, user: GDO_User, email: str, confirmed: bool = True):
        previous_email = user.get_setting_val('email')
        if previous_email != email:
            user.save_setting('email_confirmed', None)
        user.save_setting('email', email)
        if confirmed:
            self.set_mail_confirmed_for(user, previous_email)

    def set_mail_confirmed_for(self, user: GDO_User, previous_email: str = None):
        user.save_setting('email_confirmed', Time.get_date())
        # A confirmation is an action even if the timestamp is unchanged.
        # The address is already stored before this event is published.
        Application.publish_event('user_email_confirmed', user, user.get_setting_val('email'), previous_email)
