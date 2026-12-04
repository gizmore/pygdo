"""Metadata events for Dog's live log, independent of message payloads."""

import asyncio
import re
from datetime import datetime, timezone
from threading import Lock

from gdo.base.Application import Application


_output_lock = Lock()


def _label(value):
    if not isinstance(value, str):
        return 'unknown'
    return re.sub(r'[^A-Za-z0-9_.-]', '_', value[:48]) or 'unknown'


def record(server, direction, event, status, *, layer='message', scope=None,
           connector=None, error=None, redacted_fields=''):
    """Log fixed event labels, never a message, recipient, or exception text.

    Only transport adapters may supply `redacted_fields`, after reducing
    protocol parameters to allowed metadata. Do not pass raw frames here.
    """
    if not Application.IS_DOG:
        return
    name = getattr(server, 'get_name', lambda: None)()
    if connector is None:
        connector = getattr(server, 'get_connector_name', lambda: None)()
    timestamp = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
    fields = [f'{timestamp} DOG_FLOW', f'connector={_label(connector)}', f'server={_label(name)}',
              f'layer={_label(layer)}', f'dir={_label(direction)}', f'event={_label(event)}']
    if scope:
        fields.append(f'scope={_label(scope)}')
    if redacted_fields:
        fields.append(redacted_fields)
    if error is not None:
        fields.append(f'error={_label(type(error).__name__)}')
    fields.append(f'status={_label(status)}')
    try:
        with _output_lock:
            print(' '.join(fields), flush=True)
    except (OSError, ValueError):
        # A broken log sink must not interrupt a connector.
        pass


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
