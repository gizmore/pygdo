from html import escape

from redis.exceptions import RedisError

from gdo.base.Cache import Cache
from gdo.base.Logger import Logger


class WebAlerts:
    PRESENCE_TTL = 45
    QUEUE_TTL = 7 * 86400
    MAX_MESSAGES = 50
    MAX_TEXT = 4000

    @classmethod
    async def on_web_heartbeat(cls, user, topics, data):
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
        with redis.pipeline() as pipe:
            pipe.rpush(pending_key, text).ltrim(pending_key, -cls.MAX_MESSAGES, -1)
            pipe.expire(pending_key, cls.QUEUE_TTL).execute()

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
