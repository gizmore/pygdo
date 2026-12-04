"""Metadata events for Dog's live log, independent of message payloads."""

import asyncio
import re

from gdo.base.Application import Application
from gdo.base.Logger import Logger


_unsafe_label = re.compile(r'[^A-Za-z0-9_.-]')


def _label(value):
    if not isinstance(value, str):
        return 'unknown'
    return _unsafe_label.sub('_', value[:48]) or 'unknown'


def record(server, direction, event, status, *, layer='message', scope=None,
           connector=None, error=None, redacted_fields=''):
    """Log fixed event labels, never a message, recipient, or exception text.

    Ignore the legacy `redacted_fields` argument. Only protocol names and
    status labels are needed; raw frames must never reach this sink.
    """
    if not Application.IS_DOG:
        return
    name = getattr(server, 'get_name', lambda: None)()
    endpoint = _label(name or connector)
    peer = 'wire' if layer == 'wire' else scope if scope in ('channel', 'session') else 'user'
    if direction == 'in':
        fields = [f'{endpoint} << {peer}']
    elif direction == 'out':
        fields = [f'{peer} << {endpoint}']
    else:
        fields = [endpoint]
    if event != 'message':
        fields.append(_label(event))
    if error is not None:
        fields.append(_label(type(error).__name__))
    if status not in ('received', 'handoff', 'written'):
        fields.append(_label(status))
    Logger.flow(' '.join(fields))


async def outbound(server, scope, send, *args, status='handoff', event='message', layer='message'):
    """Log the connector call's outcome without claiming remote delivery."""
    try:
        result = await send(*args)
    except asyncio.CancelledError:
        record(server, 'out', event, 'cancelled', scope=scope, layer=layer)
        raise
    except Exception as error:
        record(server, 'out', event, 'failed', scope=scope, layer=layer, error=error)
        raise
    else:
        record(server, 'out', event, status, scope=scope, layer=layer)
        return result
