"""Short-lived, single-use requests initiated by a secondary account."""
import hashlib
import re
import secrets

from redis.exceptions import RedisError

from gdo.base.Application import Application
from gdo.base.Cache import Cache


class LinkRequest:
    TTL = 600
    PATTERN = re.compile(r'link1\.([1-9][0-9]{0,19})\.[A-Za-z0-9_-]{32}')
    CONSUME = ("if redis.call('get', KEYS[1]) == ARGV[1] then "
               "return redis.call('del', KEYS[1]) end return 0")

    @staticmethod
    def key(slave_id):
        return f'gdo:{Application.config("core.env", "default")}:user:link-request:{slave_id}'

    @staticmethod
    def stored(master_id, token):
        return f'{master_id}:{hashlib.sha256(token.encode("ascii")).hexdigest()}'

    @classmethod
    def redis(cls):
        if Cache.RCACHE is None:
            raise RedisError('Account link request storage is unavailable')
        return Cache.RCACHE

    @classmethod
    def issue(cls, master_id, slave_id):
        token = f'link1.{slave_id}.{secrets.token_urlsafe(24)}'
        if not cls.redis().set(cls.key(slave_id), cls.stored(master_id, token), ex=cls.TTL):
            raise RedisError('Account link request could not be saved')
        return token

    @classmethod
    def slave_id(cls, token):
        match = cls.PATTERN.fullmatch(token or '')
        return int(match[1]) if match else None

    @classmethod
    def consume(cls, master_id, slave_id, token):
        return bool(cls.redis().eval(cls.CONSUME, 1, cls.key(slave_id), cls.stored(master_id, token)))
