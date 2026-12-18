from dataclasses import dataclass
from hashlib import sha256
from html import escape

from redis.exceptions import RedisError

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.Logger import Logger


@dataclass(frozen=True, repr=False)
class WebSessionChannel:
    """Transient address, never a public GDO_Channel or a browser-supplied ID."""
    _key: str

    @classmethod
    def for_session(cls, session):
        if (not session or not session.is_persisted() or not session.get_id()
                or not session.get_token() or session.get_token() == session.DEFAULT_COOKIE):
            return None
        identity = f'{session.cookie_value()}:{session.get_uid()}'
        return cls(sha256(identity.encode()).hexdigest())

    def pending_key(self):
        return f'web:alerts:session:{self._key}:pending'

    def send(self, text):
        text = text.strip()[:WebAlerts.MAX_TEXT]
        if not text:
            return False
        if Cache.RCACHE is None:
            raise RuntimeError('Session messaging requires Redis.')
        WebAlerts.enqueue(Cache.RCACHE, self.pending_key(), text, 900)
        return True


class WebAlerts:
    PRESENCE_TTL = 45
    QUEUE_TTL = 7 * 86400
    MAX_MESSAGES = 50
    MAX_TEXT = 4000

    @classmethod
    async def on_web_heartbeat(cls, user, topics, data):
        if 'session_alerts' in topics and Cache.RCACHE is not None and Application.has_session():
            channel = WebSessionChannel.for_session(Application.get_session())
            if channel:
                try:
                    text = Cache.RCACHE.lpop(channel.pending_key())
                    if text is not None:
                        data['session_alerts'] = text.decode() if isinstance(text, bytes) else text
                except RedisError:
                    Logger.warning('Could not poll browser session messages.')
        if ('alerts' in topics and user.is_authenticated()
                and user.is_member() and user.is_persisted()):
            data['alerts'] = cls.poll(user)

    @classmethod
    def _keys(cls, user):
        uid = int(user.get_id())
        return f'web:alerts:user:{uid}:online', f'web:alerts:user:{uid}:pending'

    @classmethod
    def send(cls, user, text):
        text = text.strip()[:cls.MAX_TEXT]
        if not text or not user.is_persisted():
            return
        user = user.get_effective_user()
        online_key, pending_key = cls._keys(user)
        redis = Cache.RCACHE
        online = False
        if redis is not None:
            try:
                online = bool(redis.exists(online_key))
            except RedisError:
                Logger.warning('Could not read web alert presence from Redis.')
        if not online and user.get_mail():
            from gdo.mail.Mail import Mail
            try:
                mail = Mail.from_bot().subject('PyGDO notification').body(escape(text))
                if mail.send_to_user(user, allow_debug=False):
                    return
            except Exception:
                # SMTP failures can contain personal data; do not log the payload or address.
                Logger.warning('Web alert email failed; keeping the notification for the browser.')
        if redis is None:
            raise RuntimeError('Web alert could not be delivered: Redis is disabled.')
        cls.enqueue(redis, pending_key, text, cls.QUEUE_TTL)

    @classmethod
    def enqueue(cls, redis, pending_key, text, ttl):
        with redis.pipeline() as pipe:
            pipe.rpush(pending_key, text).ltrim(pending_key, -cls.MAX_MESSAGES, -1)
            pipe.expire(pending_key, ttl).execute()

    @classmethod
    def poll(cls, user):
        if (redis := Cache.RCACHE) is None:
            return None
        online_key, pending_key = cls._keys(user.get_effective_user())
        with redis.pipeline() as pipe:
            pipe.set(online_key, '1', ex=cls.PRESENCE_TTL).lpop(pending_key)
            _, text = pipe.execute()
        # LPOP is atomic, so multiple tabs cannot pick up the same alert.
        return text.decode() if isinstance(text, bytes) else text
