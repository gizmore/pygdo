from gdo.base.Trans import t
from gdo.base.Util import html
from gdo.core.GDT_Select import GDT_Select


# Compatibility for older Diary checkouts; User no longer registers this setting.
ACL_SETTING = 'user_default_acl'
PRIVATE = '0'
PUBLIC = '1'


class GDT_ACL(GDT_Select):
    """An explicit audience choice; no automatic checks on settings or tables."""

    def gdo_choices(self):
        return {PRIVATE: html(t('acl_private')), PUBLIC: html(t('acl_public'))}
