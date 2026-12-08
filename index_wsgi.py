import os.path
import asyncio
from contextvars import copy_context
from io import BytesIO
from urllib.parse import parse_qs, quote, unquote
from multipart import MultipartParser

from gdo.base.IPC import IPC
from gdo.base.ParseArgs import ParseArgs
from gdo.base.Application import Application
from gdo.base.Exceptions import GDOModuleException, GDOMethodException, GDOParamNameException
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.base.GDT_RawResponse import GDT_RawResponse
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Mode
from gdo.base.Trans import t
from gdo.base.Util import (Strings, Files, bytelen, html)
from gdo.base.method.client_error import client_error
from gdo.base.method.dir_server import dir_server
from gdo.base.method.file_server import file_server
from gdo.base.method.server_error import server_error
from gdo.core.GDO_Session import GDO_Session
from gdo.core.method.not_found import not_found
from gdo.file.GDO_SeoFile import GDO_SeoFile
from gdo.file.GDT_FileOut import GDT_FileOut
from gdo.ui.GDT_Error import GDT_Error
from gdo.base.Cache import Cache
from gdo.base.ImportTracker import ImportTracker #PYPP#DELETE#

FRESH = True
SIDEBARS = False
REQUEST_COUNT = 0

def is_multipart_post(environ):
    return (environ['REQUEST_METHOD'] == 'POST' and
            environ.get('CONTENT_TYPE', '').startswith('multipart/form-data'))


def set_request_user(user, requested_language):
    """Restore user context, then apply a valid request-local language override."""
    from gdo.base.Trans import Trans
    Application.set_current_user(user)
    if isinstance(requested_language, str) and requested_language in Trans.CACHE:
        Application.set_lang_iso(requested_language)

def display_top_malloc(snapshot, f, limit=200, key_type='lineno'):
    import tracemalloc, linecache
    # snapshot = snapshot.filter_traces((
    #     tracemalloc.Filter(False, "<frozen importlib._bootstrap>"),
    #     tracemalloc.Filter(False, "<unknown>"),
    # ))
    top_stats = snapshot.statistics(key_type)

    print("Top %s lines" % limit, file=f)
    for index, stat in enumerate(top_stats[:limit], 1):
        frame = stat.traceback[0]
        filename = os.sep.join(frame.filename.split(os.sep)[-2:])
        print("#%s: %s:%s: %.1f KiB"
              % (index, filename, frame.lineno, stat.size / 1024), file=f)
        line = linecache.getline(frame.filename, frame.lineno).strip()
        if line:
            print('    %s' % line, file=f)

    other = top_stats[limit:]
    if other:
        size = sum(stat.size for stat in other)
        print("%s other: %.1f KiB" % (len(other), size / 1024), file=f)
    total = sum(stat.size for stat in top_stats)
    print("Total allocated size: %.1f KiB" % (total / 1024), file=f)



def aiorun(coro):
    while asyncio.iscoroutine(coro):
        loop = Application.REQUEST_LOOP.get()
        coro = loop.run_until_complete(coro)
    return coro

def application(environ, start_response):
    # A response may be streamed and interleaved with another request on the
    # same thread. Resume its generator in its own context on every iteration.
    context = copy_context()
    response = _application(environ, start_response)
    try:
        while True:
            try:
                chunk = context.run(next, response)
            except StopIteration:
                return
            yield chunk
    finally:
        context.run(response.close)

def _application(environ, start_response):
    loop = asyncio.new_event_loop()
    token = Application.REQUEST_LOOP.set(loop)
    try:
        from gdo.base.ErrorMail import install_async_exception_handler
        install_async_exception_handler(loop)
        yield from pygdo_application(environ, start_response)
    finally:
        if not loop.is_closed():
            loop.close()
        Application.REQUEST_LOOP.reset(token)

def pygdo_application(environ, start_response):
    """
    The PyGDO Rendering core and http  method proxy
    """
    url = 'core.welcome.html'
    try:
        global FRESH
        global SIDEBARS
        SIDEBARS = False
        #PYPP#START#
        global REQUEST_COUNT
        REQUEST_COUNT += 1
        GDT.GDT_MAX = 0
        GDO.GDO_MAX = 0
        GDT.GDT_COUNT = 0
        GDO.GDO_COUNT = 0
        GDT.GDT_ALIVE = 0
        GDO.GDO_ALIVE = 0
        IPC.COUNT = 0
        Cache.clear_stats()
        Application.DB_TRANSACTIONS = 0
        Application.EVENT_COUNT = 0
        Logger.LINES_WRITTEN = 0
        #PYPP#END#

        if FRESH:
            Logger.init(os.path.dirname(__file__) + "/protected/logs/")
            Application.init(os.path.dirname(__file__))
            Application.init_web(environ)
            loader = ModuleLoader.instance()
            loader.load_modules_db()
            loader.init_modules(True, True)
            from gdo.base.Trans import Trans
            Application.is_http(True)
            aiorun(IPC.web_register_ipc())
            FRESH = False
            #PYPP#START#
            if Application.config('debug.profiler') == '1':
                import yappi
                yappi.start()
            if Application.config('debug.memory') == '1':
                import tracemalloc
                tracemalloc.start()
            if Application.config('debug.imports') == '1':
                ImportTracker.enable()
            #PYPP#END#
        else:
            Application.tick()
            Application.init_common()
            Application.init_web(environ)
            Application.init_thread(None)
            Cache.clear_ocache()

        qs = parse_qs(environ['QUERY_STRING'])
        # PATH_INFO is required by WSGI, but keep direct/unit-test calls
        # compatible with minimal environ stubs as well.
        path_info = environ.get('PATH_INFO', '/')
        welcome_url = Application.main_method_url()
        if path_info == '/' and '_url' not in qs:
            url = welcome_url

        Application.request_method(environ['REQUEST_METHOD'])
        args = ParseArgs()

        if '_url' in qs:
            # ``parse_qs()`` already unquotes the query value once.  A second
            # unquote here would turn an escaped route separator (``%2E``)
            # into a literal point before ParseArgs can split the route.
            url = Strings.substr_from(qs['_url'][0], '/', qs['_url'][0])
            # The Apache WSGI rewrite can expose its internal entry script as
            # ``?_url=index_wsgi.py/<path>``.  It is not part of the public
            # PyGDO path and would otherwise make directory routes resolve
            # below a fictitious ``index_wsgi.py`` directory.
            script_file = os.path.basename(__file__)
            if url.lstrip('/').startswith(script_file + '/'):
                url = url.lstrip('/')[len(script_file):]
            # Do not add Apache's original internal route again below via
            # ``add_get_vars()``; it would overwrite the normalized value.
            del qs['_url']
            if not url:
                url = welcome_url
        elif path_info != '/':
            # WSGI's PATH_INFO has already percent-decoded the path.  Use the
            # raw request target so ParseArgs can split on literal points
            # before decoding `%2E` inside a route segment.  mod_wsgi may
            # prefix REQUEST_URI with the ScriptAlias target, so remove that
            # internal script name before resolving files/directories.
            raw_url = environ.get('REQUEST_URI', path_info).split('?', 1)[0]
            script_name = environ.get('SCRIPT_NAME', '').rstrip('/')
            if script_name and raw_url.startswith(script_name + '/'):
                raw_url = raw_url[len(script_name):]
            else:
                script_file = os.path.basename(__file__)
                if raw_url.lstrip('/').startswith(script_file + '/'):
                    raw_url = raw_url.lstrip('/')[len(script_file):]
            url = raw_url.lstrip('/')

        args.add_arg('_url', url)

        lang = qs.get('_lang', [None])[0]

        path = Application.file_path(url)
        seo_url = url

        # Decode only for an actual static file. Method routes must retain
        # encoded separators until ParseArgs has split their components.
        decoded_url = unquote(url)
        if decoded_url != url and '\\' not in decoded_url and not any(part in ('.', '..') for part in decoded_url.split('/')):
            decoded_path = Application.file_path(decoded_url)
            root = os.path.realpath(Application.file_path())
            if os.path.commonpath((root, os.path.realpath(decoded_path))) == root and Files.is_file(decoded_path):
                url, path = decoded_url, decoded_path
                args.add_arg('_url', url)
                seo_url = quote(seo_url, safe='/%')

        if file := GDO_SeoFile.get_by_url(seo_url):
            session = GDO_Session.start(False)
            user = session.get_user()
            set_request_user(user, lang)
            method = file_server().env_server(user.get_server()).env_user(user).env_session(session).input('_url', file.get_file().get_short_path()).input('render_md', qs.get('render_md', ['0'])[0]).explicitly_allowed()
            gdt = method.execute()
            gdt = aiorun(gdt)
            if isinstance(gdt, GDT_RawResponse):
                body = gdt.prepare()
                start_response(Application.get_status(), Application.get_headers())
                yield body
                return
            if isinstance(gdt, GDT_FileOut):
                headers = Application.get_headers()
                start_response(Application.get_status(), headers)
                yield from gdt
                return
            if getattr(method, '_markdown_rendered', False):
                Application.get_page().init_sidebars()
                Application.header('Content-Type', 'text/html; charset=UTF-8')
            headers = Application.get_headers()
            start_response(Application.get_status(), headers)
            yield Application.get_page().method(method).result(gdt).render(Mode.render_html).encode()
            return
        if Files.is_file(path):
            session = GDO_Session.start(False)
            user = session.get_user()
            set_request_user(user, lang)
            method = file_server().env_server(user.get_server()).args(args).env_user(user).env_session(session).input('render_md', qs.get('render_md', ['0'])[0])
            gdt = method.execute()
            gdt = aiorun(gdt)
            if isinstance(gdt, GDT_RawResponse):
                body = gdt.prepare()
                start_response(Application.get_status(), Application.get_headers())
                yield body
                return
            if isinstance(gdt, GDT_FileOut):
                headers = Application.get_headers()
                start_response(Application.get_status(), headers)
                yield from gdt
                return
            # A forbidden file must still send its regular error response.
            # Returning without calling ``start_response`` makes mod_wsgi
            # turn the intentional 403 into a generic 500.
            Application.header('Content-Type', 'text/html; charset=UTF-8')
            if getattr(method, '_markdown_rendered', False):
                Application.get_page().init_sidebars()
            headers = Application.get_headers()
            start_response(Application.get_status(), headers)
            if Application.get_status().startswith('304'):
                return
            yield Application.get_page().method(method).result(gdt).render(Mode.render_html).encode()
            return
        else:
            if Files.is_dir(path):
                session = GDO_Session.start(False)
                user = session.get_user()
                server = user.get_server()
                method = dir_server().env_user(user, False).env_session(session).env_server(server)
                # qs['_url'] = Strings.substr_from(''
                args.add_get_vars(qs)
                method._raw_args = args
            else:
                session = GDO_Session.start(True)
                user = session.get_user()
                server = user.get_server()
                args.add_path_vars(url)
                args.add_get_vars(qs)
                method = args.get_method().env_user(user).env_session(session).env_server(server)
            set_request_user(user, lang)
            Application.status("200 OK")
            if Application.config('log.request', '0') == '1':
                Logger.request(url, str(qs))
            if not method:
                method = not_found().env_server(server).env_user(session.get_user())

            raw_limit = method.gdo_raw_post_limit()
            if raw_limit and environ['REQUEST_METHOD'] == 'POST':
                try:
                    length = int(environ.get('CONTENT_LENGTH') or '-1')
                except ValueError:
                    length = -1
                if length < 0 or length > raw_limit:
                    status = '413 Payload Too Large' if length > raw_limit else '400 Bad Request'
                    start_response(status, [('Content-Length', '0')])
                    return
                body = environ['wsgi.input'].read(length)
                if len(body) != length:
                    start_response('400 Bad Request', [('Content-Length', '0')])
                    return
                environ['pygdo.raw_body'] = body
            elif is_multipart_post(environ):
                    ctype = environ.get('CONTENT_TYPE', '')
                    length = int(environ.get('CONTENT_LENGTH', 0))
                    body = environ['wsgi.input'].read(length)
                    _, params = ctype.split(";", 1)
                    boundary = params.strip().split("=", 1)[1]
                    parser = MultipartParser(BytesIO(body), boundary.encode())
                    fields = {}
                    for part in parser:
                        if part.filename:
                            args.add_file(part.name, part.filename, part.raw)
                        else:
                            fields.setdefault(part.name, []).append(part.value)
                    args.add_post_vars(fields)

            elif environ['REQUEST_METHOD'] == 'POST':  # POST PARAMS
                content_length = int(environ.get('CONTENT_LENGTH', 0))
                post_data = environ['wsgi.input'].read(content_length)
                try:
                    post_variables = parse_qs(post_data.decode('utf-8'), errors='strict')
                except UnicodeDecodeError:
                    response = t('err_post_encoding').encode('utf-8')
                    start_response('409 Conflict', [
                        ('Content-Type', 'text/plain; charset=UTF-8'),
                        ('Cache-Control', 'private, no-store'),
                        ('Content-Length', str(len(response))),
                    ])
                    yield response
                    return
                args.add_post_vars(post_variables)

            try:
                result = method.execute()
                result = aiorun(result)
            except Exception as ex:
                result = GDT_Error.from_exception(ex, method.gdo_module().render_name())

            # ``aiorun()`` executes the method in a separate asyncio task.
            # ContextVar changes made by login/logout therefore stay in that
            # task, while this WSGI request continues in its original context.
            # The session is authoritative after the method ran, so restore
            # the rendering context before building sidebars and core JS.
            set_request_user(session.get_user(), lang)

            if isinstance(result, GDT_RawResponse):
                session.save()
                body = result.prepare()
                start_response(Application.get_status(), Application.get_headers())
                yield body
                return

            if type(result) is GDT_FileOut:
                session.save()
                headers = Application.get_headers()
                start_response(Application.get_status(), headers)
                yield from result
                return
            
            mode = args.get_mode()
            if mode.value < 10:
                Application.header('Content-Type', 'text/html; Charset=UTF-8')
            elif mode == Mode.render_json:
                Application.header('Content-Type', 'application/json; Charset=UTF-8')
            elif mode == Mode.render_txt:
                Application.header('Content-Type', 'text/plain; Charset=UTF-8')
            elif mode == Mode.render_xml:
                Application.header('Content-Type', 'application/xml; Charset=UTF-8')
            elif mode == Mode.render_rss:
                Application.header('Content-Type', 'application/rss+xml; Charset=UTF-8')

            page = Application.get_page()
            result = page.result(result).method(method)
            if mode == Mode.render_html:
                page.init_sidebars()
                SIDEBARS = True

            # asyncio.gather(*Application.TASKS)
            # Application.TASKS = []

            session.save()
            headers = Application.get_headers()
            response = result.render(mode)
            if hasattr(response, 'encode'):
                response = response.encode()
            headers.extend([('Content-Length', str(len(response)))])
            start_response(Application.get_status(), headers)

            yield response
            # generator = ChunkedResponse(response)
            # yield from generator.wsgi_generator()

            #PYPP#START#
            if Application.config('debug.memory', '0') == '1':
                if qs.get('__yappi', None):
                    import tracemalloc
                    with open(Application.file_path('temp/yappi_mem.log'), 'a') as f:
                        snapshot = tracemalloc.take_snapshot()
                        display_top_malloc(snapshot, f)
            if Application.config('debug.imports') == '1':
                if qs.get('__yappi', None):
                    ImportTracker.write_to_file(Application.file_path('temp/yappi_imports.log'))
                    ImportTracker.reset()
            if Application.config('debug.profiler') == '1':
                if qs.get('__yappi', None):
                    with open(Application.file_path('temp/yappi.log'), 'a') as f:
                        import yappi
                        yappi.get_func_stats().sort('ncall', 'desc').print_all(out=f, columns={
                            0: ("name", 64),
                            1: ("ncall", 12),
                            2: ("tsub", 8),
                            3: ("ttot", 8),
                            4: ("tavg", 8)})
            #PYPP#END#
    except (GDOModuleException, GDOMethodException) as ex:
        yield error_page(ex, start_response, not_found(), '404 Not Found')
    except GDOParamNameException as ex:
        yield error_page(ex, start_response, client_error().exception(ex), '409 User Error')
    except Exception as ex:
        try:
            Logger.exception(ex)
        except Exception:
            pass  # A broken logger must not prevent the fallback response.
        try:
            yield error_page(ex, start_response, server_error(), "500 Fatal Error", '1')
        except Exception as render_error:
            Logger.exception(render_error)
            from gdo.base.WebError import exception_text
            msg = exception_text(ex)
            response_headers = [
                ('Content-Type', 'text/plain; Charset=UTF-8'),
                ('Cache-Control', 'private, no-store'),
                ('Content-Length', str(bytelen(msg)))
            ]
            status = '500 PyGDO Totally Fatal Error'
            start_response(status, response_headers)
            yield msg.encode('UTF-8')


def error_page(ex, start_response, method: Method, status: str, trace: str = None):
    global SIDEBARS
    loader = ModuleLoader.instance()
    if trace:
        result = GDT_Error.from_exception(ex, method.gdo_module().render_name())
    else:
        result = GDT_Error().title_raw(method.gdo_module().render_name()).text_raw(str(ex))
    page = Application.get_page()
    if not SIDEBARS:
        for module in loader.enabled():
            module.gdo_init_sidebar(page)
    response_body = page.method(method).result(result).render(Mode.render_html)
    response_headers = [
        ('Content-Type', 'text/html; Charset=UTF-8'),
        ('Cache-Control', 'private, no-store'),
        ('Content-Length', str(bytelen(response_body)))
    ]
    start_response(status, response_headers)
    return response_body.encode('UTF-8')
