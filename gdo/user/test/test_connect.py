import os
import re

from gdo.base.Application import Application
from gdo.base.Message import Message
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Mode
from gdo.core.GDO_Server import GDO_Server
from gdo.core.GDO_Session import GDO_Session
from gdo.core.GDO_UserPermission import GDO_UserPermission
from gdo.core.connector.Web import Web
from gdotest.TestUtil import GDOTestCase, WebPlug, cli_plug, web_plug


class ConnectAccountTest(GDOTestCase):
    """A connector account joins a master only after its own approval."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        Application.init(os.path.dirname(__file__ + '/../../../../'))
        loader = ModuleLoader.instance()
        loader.load_modules_db(True)
        loader.init_modules(True, True)
        loader.init_cli()

        web = Web.get_server()
        bash = GDO_Server.get_by_connector('bash')
        self.master = await web.get_or_create_user('LinkMaster')
        self.slave = await bash.get_or_create_user('LinkSlave')
        self.other = await bash.get_or_create_user('LinkOther')
        for user in (self.master, self.slave, self.other):
            user._authenticated = True
            user.save_val('user_link', None)
        await GDO_UserPermission.grant(self.master, 'staff')

    def request_token(self):
        output = cli_plug(self.master, f'$user.connect {self.slave.render_name()}')
        match = re.search(r'\$user\.approve ([0-9]+\.[0-9]+\.[0-9a-f]+\.[0-9]+\.[0-9a-f]{64})', output)
        self.assertIsNotNone(match, output)
        return match.group(1)

    def test_01_connect_requires_the_named_slave_to_approve(self):
        token = self.request_token()
        output = cli_plug(self.other, f'$user.approve {token}')
        self.assertIn('another account', output)
        self.slave.reload()
        self.assertIsNone(self.slave.get_linked_user())

    async def test_02_approval_connects_and_message_keeps_reply_identity(self):
        token = self.request_token()
        output = cli_plug(self.slave, f'$user.approve {token}')
        self.assertIn('connected account', output)
        self.slave.reload()
        self.assertEqual(self.master.get_id(), self.slave.get_linked_user().get_id())
        self.assertEqual(self.master.get_id(), self.slave.get_effective_user().get_id())

        message = Message('$whoami', Mode.render_cli).env_user(self.slave).env_server(
            self.slave.get_server()).env_session(GDO_Session.for_user(self.slave))
        await message.execute()
        self.assertEqual(self.slave.get_id(), message._env_reply_to.get_id())
        self.assertEqual(self.master.get_id(), message._env_user.get_id())
        self.assertIn('connector account is LinkSlave{bash}', message._result)
        self.assertIn(f'linked to {self.master.render_name()}', message._result)

    def test_03_connection_token_cannot_replace_an_existing_link(self):
        token = self.request_token()
        cli_plug(self.slave, f'$user.approve {token}')
        output = cli_plug(self.slave, f'$user.approve {token}')
        self.assertIn('already linked', output)

    def test_04_tampered_token_does_not_connect(self):
        token = self.request_token()
        tampered = token[:-1] + ('0' if token[-1] != '0' else '1')
        output = cli_plug(self.slave, f'$user.approve {tampered}')
        self.assertIn('invalid or has expired', output)
        self.slave.reload()
        self.assertIsNone(self.slave.get_linked_user())

    def test_05_staff_can_hardlink_a_selected_connector_account(self):
        output = cli_plug(self.master, f'$user.hardlink {self.slave.render_name()}')
        self.assertIn('connected account', output)
        self.slave.reload()
        self.assertEqual(self.master.get_id(), self.slave.get_linked_user().get_id())

    def test_06_a_linked_connector_account_can_unlink_itself_with_confirmation(self):
        token = self.request_token()
        cli_plug(self.slave, f'$user.approve {token}')

        output = cli_plug(self.slave, '$user.unlink')
        self.assertIn('--confirm=1', output)
        self.slave.reload()
        self.assertEqual(self.master.get_id(), self.slave.get_linked_user().get_id())

        output = cli_plug(self.slave, '$user.unlink --confirm=1')
        self.assertIn('no longer linked', output)
        self.slave.reload()
        self.assertIsNone(self.slave.get_linked_user())
        self.assertTrue(self.master.is_persisted())

    async def test_secondary_can_request_a_link_and_the_main_can_approve_it_on_web(self):
        source = self.slave.get_server()
        address = f'{self.master.get_name()}{{{self.master.get_server().get_name()}}}'
        private = Message(f'{source.get_trigger()}user.link_me {address}', Mode.render_cli)
        private.env_user(self.slave).env_server(source).env_session(GDO_Session.for_user(self.slave))
        await private.execute()
        match = re.search(r'link1\.[0-9]+\.[A-Za-z0-9_-]{32}', private._result)
        self.assertIsNotNone(match, 'private connector did not issue a link code')
        self.assertIsNone(self.slave.get_linked_user())

        session = GDO_Session.for_user(self.master)
        cookie_name = Application.config('sess.name', GDO_Session.COOKIE_NAME) or GDO_Session.COOKIE_NAME
        WebPlug.COOKIES = {cookie_name: session.cookie_value()}
        connect_page = web_plug('/user.connect.html').exec()
        self.assertTrue('user.accept_link' in connect_page, 'link approval is missing from the authenticated form')
        accepted = web_plug('/user.accept_link.html').post({
            'token': match.group(), 'csrf': 'test-token', 'submit': '1',
        }).exec()
        self.assertTrue('is now linked to' in accepted, 'web approval did not link the account')
        self.assertFalse(match.group() in accepted, 'the approval page echoed the secret code')
        self.slave.reload()
        self.assertEqual(self.master.get_id(), self.slave.get_linked_user().get_id())
