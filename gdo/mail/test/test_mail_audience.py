import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.mail.GDT_MailAudience import MAIL_AUDIENCE, allows_mail
from gdo.mail.method.send import send
from gdo.mail.module_mail import module_mail


def user(authenticated=False, member=False):
    account = Mock()
    account.is_persisted.return_value = True
    account.is_deleted.return_value = False
    account.is_ghost.return_value = False
    account.is_authenticated.return_value = authenticated
    account.is_member.return_value = member
    account.get_effective_user.return_value = account
    return account


class MailAudienceTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_html)

    def test_default_and_invalid_audiences_deny(self):
        setting, = module_mail().gdo_user_settings()
        self.assertEqual(MAIL_AUDIENCE, setting.get_name())
        self.assertEqual('none', setting.get_initial())
        with patch('gdo.mail.GDT_MailAudience.GDO_UserSetting.get_setting') as fetch:
            for value in (None, '', 'none', 'unexpected'):
                fetch.return_value = None if value is None else Mock(get_val=Mock(return_value=value))
                self.assertFalse(allows_mail(user(), user(True, True)))

    def test_audiences_distinguish_guests_members_and_confirmed_friends(self):
        recipient, member, guest, unauthed = user(), user(True, True), user(), user(False, True)
        with patch('gdo.mail.GDT_MailAudience.GDO_UserSetting.get_setting') as fetch, \
             patch('gdo.mail.GDT_MailAudience.friends_enabled', return_value=True) as enabled, \
             patch('gdo.friends.FriendService.FriendService.are_friends', return_value=False) as friendship:
            for key, expected in (('anyone', [True, True, True]), ('guests', [False, True, True]),
                                  ('members', [True, False, False]), ('friends', [False, False, False])):
                fetch.return_value.get_val.return_value = key
                self.assertEqual(expected, [allows_mail(recipient, sender) for sender in (member, guest, unauthed)])
            friendship.assert_called_once_with(member, recipient)
            friendship.return_value = True
            self.assertTrue(allows_mail(recipient, member))
            enabled.return_value = False
            self.assertFalse(allows_mail(recipient, member))
            self.assertEqual(2, friendship.call_count)

    def test_denial_neither_reads_address_nor_creates_mail(self):
        method, recipient = send(), user()
        method._env_user = user()
        with patch.object(Application, 'IS_HTTP', False), \
             patch.object(method, 'param_value', return_value=recipient), \
             patch.object(method, 'err') as err, \
             patch('gdo.mail.method.send.allows_mail', return_value=False), \
             patch('gdo.mail.method.send.Mail.from_bot') as mail:
            method.form_submitted()
        recipient.get_mail.assert_not_called()
        mail.assert_not_called()
        err.assert_called_once_with('err_mail_unavailable')

    def test_permitted_guest_sends_plain_text_without_reply_address(self):
        method, recipient, guest = send(), user(), user()
        method._env_user = guest
        recipient.get_mail.return_value = 'recipient@example.test'
        with patch.object(Application, 'IS_HTTP', True), \
             patch.object(Application, 'get_request_method', return_value='POST'), \
             patch.object(method, 'param_value', side_effect={'to': recipient, 'body': '<b>literal</b>'}.__getitem__), \
             patch.object(method, 'param_val', return_value='Subject'), patch.object(method, 'msg'), \
             patch('gdo.mail.method.send.allows_mail', return_value=True), \
             patch('gdo.mail.method.send.Mail.from_bot') as mail:
            method.form_submitted()
        mail.return_value.body.assert_called_once_with('&lt;b&gt;literal&lt;/b&gt;')
        mail.return_value.send_to_user.assert_called_once_with(recipient)
        mail.return_value.reply_to.assert_not_called()
        guest.get_mail.assert_not_called()

    def test_get_cannot_send(self):
        method = send()
        with patch.object(Application, 'IS_HTTP', True), \
             patch.object(Application, 'get_request_method', return_value='GET'), \
             patch.object(method, 'err'), patch('gdo.mail.method.send.Mail.from_bot') as mail:
            method.form_submitted()
        mail.assert_not_called()
