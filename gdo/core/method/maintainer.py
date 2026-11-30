from gdo.base.Method import Method
from gdo.base.Util import module_enabled
from gdo.core.GDT_String import GDT_String


class maintainer(Method):
    """Show the maintainer and URL recorded in the optional ITMB inventory."""

    def gdo_parameters(self):
        if module_enabled('gdo_website'):
            from gdo.gdo_website.GDT_ITMB_Module import GDT_ITMB_Module

            return [GDT_ITMB_Module('repo').maxlen(104).not_null().positional()]
        return [GDT_String('repo').ascii().maxlen(104).not_null().positional()]

    def gdo_execute(self):
        if not module_enabled('gdo_website'):
            return self.err('err_core_maintainer_inventory_unavailable')
        repo = self.param_value('repo')
        name = repo.gdo_val('mod_fqmn')
        owner = repo.column('mod_maintainer').get_value() or 'unknown/3rdparty'
        if url := repo.gdo_val('mod_github_url'):
            return self.reply('msg_core_maintainer_repo', (name, owner, url))
        return self.reply('msg_core_maintainer_repo_no_url', (name, owner))
