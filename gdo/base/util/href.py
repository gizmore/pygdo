from gdo.base.Application import Application
from urllib.parse import parse_qsl, quote, urlencode


def _segment(value: str) -> str:
    """Encode a point-separated URL segment through Apache and PyGDO."""
    # Apache decodes the path once before it reaches PyGDO. Keep an escaped
    # point for ParseArgs, where it is decoded only after route splitting.
    return quote(str(value), safe='').replace('.', '%252E')


def href(module_name: str, method_name: str, append: str = '', fmt: str = 'html', positional: tuple|list = ()):
    """Build ``module.method.positional.option.value.format`` URLs.

    ``append`` remains a convenient API for existing callers. Normal entries
    become option/value pairs in the filename; only technical ``_`` entries
    remain query parameters.
    """
    technical = []
    options = []
    for key, value in parse_qsl(append.lstrip('&'), keep_blank_values=True) if append else []:
        if key.startswith('_'):
            technical.append((key, value))
        else:
            options.extend((key, value))
    if not any(key == '_lang' for key, _value in technical):
        technical.append(('_lang', Application.get_lang_iso()))
    parts = [module_name, method_name, *map(_segment, positional), *map(_segment, options), fmt]
    return f"/{'.'.join(parts)}?{urlencode(technical, doseq=True)}"


def absolute_url(path: str) -> str:
    """Convert an already site-root-relative path to an absolute URL."""
    return f'{Application.PROTOCOL}://{Application.domain()}{Application.get_current_port()}{path}'


def url(module_name: str, method_name: str, append: str = '', fmt: str = 'html', positional: tuple|list = ()):
    return absolute_url(Application.web_root().rstrip('/') + href(module_name, method_name, append, fmt, positional))
