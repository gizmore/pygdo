from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Trans import t
from gdo.base.Util import html
from gdo.core.GDO_UserSetting import GDO_UserSetting
from gdo.core.GDT_Select import GDT_Select


MAIL_AUDIENCE = 'mail_inbound_audience'
NO_ONE = 'none'


def friends_enabled():
    loader = ModuleLoader.instance()
    module = loader and loader.get_module('friends')
    return bool(module and module.is_enabled())


class GDT_MailAudience(GDT_Select):
    def gdo_choices(self):
        choices = ['none', 'members', 'guests', 'anyone']
        if friends_enabled():
            choices.insert(1, 'friends')
        return {key: html(t(f'mail_audience_{key}')) for key in choices}


def allows_mail(recipient, sender):
    """The recipient opts in explicitly; use the stored value, not a cached user setting."""
    if not recipient or not recipient.is_persisted() or recipient.is_deleted():
        return False
    setting = GDO_UserSetting.get_setting(recipient, MAIL_AUDIENCE)
    audience = setting.get_val() if setting else NO_ONE
    if audience not in ('anyone', 'guests', 'members', 'friends'):
        return False
    member = False
    if sender and not sender.is_ghost():
        account = sender.get_effective_user()
        if sender.is_deleted() or account.is_deleted():
            return False
        member = sender.is_authenticated() and account.is_member()
    if audience == 'anyone':
        return True
    if audience == 'guests':
        return not member
    if audience == 'members':
        return member
    if member and friends_enabled():
        from gdo.friends.FriendService import FriendService
        return FriendService.are_friends(sender, recipient)
    return False
