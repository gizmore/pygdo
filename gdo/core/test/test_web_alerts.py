import unittest
from unittest.mock import MagicMock, Mock, patch

from gdo.base.Cache import Cache
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.core.connector.Web import Web
from gdo.core.WebAlerts import WebAlerts
from gdo.core.method.web_heartbeat import web_heartbeat
from gdo.core.module_core import module_core
from gdo.date.GDT_Duration import GDT_Duration


def account():
    user = Mock()
    user.get_id.return_value = '042'
    user.get_effective_user.return_value = user
    user.get_mail.return_value = None
    return user


class WebAlertsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = account()
        self.redis = Mock()
        self.redis.exists.return_value = 0
        cm = self.redis.pipeline.return_value = MagicMock()
        self.pipe = cm.__enter__.return_value
        self.pipe.rpush.return_value = self.pipe.ltrim.return_value = self.pipe
        self.pipe.expire.return_value = self.pipe.set.return_value = self.pipe
        self.pipe.lpop.return_value = self.pipe
        self.online, self.pending = 'web:alerts:user:42:online', 'web:alerts:user:42:pending'
        self.enterContext(patch.object(Cache, 'RCACHE', self.redis))
        self.mail = self.enterContext(patch('gdo.mail.Mail.Mail.from_bot'))
        self.mail_send = self.mail.return_value.subject.return_value.body.return_value.send_to_user

    def test_core_config_exports_heartbeat_duration_in_milliseconds(self):
        core = module_core()
        with patch('gdo.base.Application.Application.get_mode', return_value=None):
            config = {field.get_name(): field for field in core.gdo_module_config()}
        field = config['web_heartbeat_interval']
        self.assertIsInstance(field, GDT_Duration)
        self.assertEqual('15s', field.get_initial())
        with (patch('gdo.core.module_core.GDO_User.current', return_value=self.user),
              patch.object(core, 'get_config_value', return_value=7.5) as setting,
              patch.object(core, 'href', return_value='/core.web_heartbeat.json'),
              patch('gdo.core.module_core.Application.config', return_value='/')):
            self.assertEqual(7500, core.get_core_js()['webHeartbeatMs'])
            setting.assert_called_once_with('web_heartbeat_interval')

    def test_online_posts_to_numeric_queue_without_email(self):
        self.redis.exists.return_value = 1
        self.user.get_mail.return_value = 'confirmed@example.test'
        WebAlerts.send(self.user, 'Hello')
        self.redis.exists.assert_called_once_with(self.online)
        self.mail.assert_not_called()
        self.pipe.rpush.assert_called_once_with(self.pending, 'Hello')
        self.pipe.ltrim.assert_called_once_with(self.pending, -50, -1)
        self.pipe.expire.assert_called_once_with(self.pending, 7 * 86400)

    async def test_private_guest_channels(self):
        sessions = []
        for i in (1, 2):
            session = Mock()
            session.get_id.return_value = str(i)
            session.get_token.return_value = f'guest-{i}'
            session.cookie_value.return_value = f'{i}:guest-{i}'
            session.get_uid.return_value = '0'
            sessions.append(session)
        first, second = sessions
        self.user.is_authenticated.return_value = False
        web = Web()
        channel = web.get_session_channel(first)
        msg = Mock(_env_channel=channel, _result='Hello <guest>', _result_mode=Mode.render_txt)
        self.assertTrue(await web.send_to_channel(msg))
        key, payload = self.pipe.rpush.call_args.args
        self.assertNotIn('guest-1', key)
        self.pipe.expire.assert_called_once_with(key, 900)
        messages = {key: payload.encode()}
        self.redis.lpop.side_effect = lambda k: messages.pop(k, None)
        for session, expected in ((second, {}), (first, {'session_alerts': 'Hello <guest>'}), (first, {})):
            data = {}
            with patch.object(Application, 'has_session', return_value=True), patch.object(
                    Application, 'get_session', return_value=session):
                await WebAlerts.on_web_heartbeat(self.user, {'session_alerts', 'alerts'}, data)
            self.assertEqual(expected, data)
        self.mail.assert_not_called()
        first.get_uid.return_value = '42'
        self.assertNotEqual(channel, web.get_session_channel(first))
        first.is_persisted.return_value = False
        self.assertIsNone(web.get_session_channel(first))

    def test_offline_with_confirmed_mail_does_not_leave_a_redis_copy(self):
        self.user.get_mail.return_value = 'confirmed@example.test'
        self.mail_send.return_value = True
        WebAlerts.send(self.user, '<hello>')
        self.mail_send.assert_called_once_with(self.user, allow_debug=False)
        self.mail.return_value.subject.return_value.body.assert_called_once_with('&lt;hello&gt;')
        self.redis.pipeline.assert_not_called()

    def test_missing_email_or_mail_failure_queues_for_later(self):
        WebAlerts.send(self.user, 'No address')
        self.mail.assert_not_called()
        self.pipe.rpush.assert_called_once_with(self.pending, 'No address')
        self.user.get_mail.return_value = 'confirmed@example.test'
        self.mail_send.side_effect = OSError('SMTP unavailable')
        with patch('gdo.core.WebAlerts.Logger.warning'):
            WebAlerts.send(self.user, 'Retry in browser')
        self.pipe.rpush.assert_called_with(self.pending, 'Retry in browser')

    def test_poll_refreshes_presence_and_pops_one_message(self):
        self.pipe.execute.return_value = [True, 'Quäk'.encode()]
        self.assertEqual('Quäk', WebAlerts.poll(self.user))
        self.pipe.set.assert_called_once_with(self.online, '1', ex=45)
        self.pipe.lpop.assert_called_once_with(self.pending)

    async def test_only_same_origin_posts_publish_requested_topics(self):
        from gdo.base.Events import Events

        endpoint = web_heartbeat.__new__(web_heartbeat)
        endpoint.param_val = Mock(return_value='alerts,online,online')
        with (patch('gdo.core.method.web_heartbeat.Application') as app,
              patch('gdo.core.method.web_heartbeat.GDO_User.current', return_value=self.user),
              patch.object(WebAlerts, 'poll', return_value='Hello') as poll):
            app.EVENTS = Events()
            app.EVENTS.subscribe('web_heartbeat', WebAlerts.on_web_heartbeat)

            async def online(user, topics, data):
                self.assertIs(user, self.user)
                self.assertEqual({'alerts', 'online'}, topics)
                data['online'] = {'users': 2}

            app.EVENTS.subscribe('web_heartbeat', online)
            for method, headers in (
                ('GET', {'HTTP_X_PYGDO_HEARTBEAT': '1'}),
                ('POST', {}),
                ('POST', {'HTTP_X_PYGDO_HEARTBEAT': '1', 'HTTP_SEC_FETCH_SITE': 'cross-site'}),
            ):
                app.get_request_method.return_value = method
                app.get_client_header.side_effect = headers.get
                self.assertEqual({}, (await endpoint.gdo_execute()).render_json())
            app.get_client_header.side_effect = {'x-pygdo-heartbeat': '1', 'sec-fetch-site': 'same-origin'}.get
            self.user.is_authenticated.return_value = False
            self.assertEqual({'online': {'users': 2}}, (await endpoint.gdo_execute()).render_json())
            poll.assert_not_called()
            self.user.is_authenticated.return_value = True
            self.assertEqual({'online': {'users': 2}, 'alerts': 'Hello'}, (await endpoint.gdo_execute()).render_json())
            poll.assert_called_once_with(self.user)
