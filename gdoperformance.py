"""Profile PyGDO's local Message.execute() path as a named user."""
import argparse
import asyncio
from datetime import datetime
import fcntl
from itertools import count
import json
import os
from pathlib import Path
import re
from secrets import randbits
import statistics
import subprocess
import sys
import time
from urllib.parse import parse_qs, parse_qsl, unquote

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.Exceptions import GDOMethodException
from gdo.base.Message import Message
from gdo.base.ParseArgs import ParseArgs
from gdo.base.Render import Mode
from gdo.ui.GDT_Error import GDT_Error

ROOT = Path(__file__).resolve().parent
GHOST_ALIASES = {"ghost", "none", ""}


async def resolve_identity(server, identity):
    from gdo.core.GDO_Session import GDO_Session
    from gdo.core.GDO_User import GDO_User

    if identity == "ghost":
        session = GDO_Session.blank({"sess_token": GDO_Session.DEFAULT_COOKIE})
        return GDO_User.ghost(), session
    if identity == "guest":
        from gdo.core.GDT_UserType import GDT_UserType

        nickname = f"Perf_{randbits(64)}"
        user = await server.create_user(nickname, nickname, GDT_UserType.GUEST)
        session = GDO_Session.for_user(user)
        await user.authenticate(session)
        return user, session
    if user := server.get_user_by_name(identity[:-5]):
        session = GDO_Session.for_user(user)
        return session.get_user(), session
    raise ValueError("unknown web test user")


def parse_request(command):
    if "??" in command:
        raise ValueError("HTTP POST bodies belong to the separate HTTP benchmark; use message arguments here")
    route, _, query = command.partition("?")
    route = route.removeprefix("$").removeprefix("/").removeprefix(".")
    parts = route.split(".")
    if (len(parts) < 3 or not all(re.fullmatch(r"[a-zA-Z0-9_]+", name) for name in parts[:2])
            or "/" in route or "#" in route or f"render_{parts[-1]}" not in Mode.__members__):
        raise ValueError("expected module.method.[path arguments.]renderer, for example core.echo.hello.txt")
    return route, query


class ProfilingMessage(Message):
    completed = False

    def parse_method(self, parser):
        route, _, query = self._message.partition("?")
        parts = route.split(".")
        if len(parts) == 5 and parts[:3] == ["core", "echo", "msg"]:
            parts[2] = "text"
            route = ".".join(parts)
        values = parse_qs(query)
        if language := values.pop("_lang", None):
            Application.set_lang_iso(language[0])
        args = ParseArgs()
        args.add_path_vars(route)
        args.add_get_vars(values)
        method = parser.decorate_method(args.get_method())
        Application.get_page().method(method)
        return method

    def response_mode(self):
        return self._env_mode

    def render_response(self, mode):
        if mode == Mode.render_json:
            top = Application.get_page()._top_bar.render(mode)
            body = self._gdt_result.render(mode) if self._gdt_result is not None else self._result
            return json.dumps({"messages": top, "data": body} if top else body, ensure_ascii=False)
        return super().render_response(mode)

    async def run(self):
        await super().run()
        self.completed = True

    async def deliver(self, with_events=True, with_prefix=True):
        # Method execution and rendering are measured; don't send a network reply.
        pass


async def direct_request(spec, user, server, session):
    route, query = spec
    mode = Mode[f"render_{route.rsplit('.', 1)[-1]}"]
    command = route + ("?" + query if query else "")
    message = ProfilingMessage(server.get_trigger() + command, mode)
    message.env_user(user).env_server(server).env_mode(mode).env_session(session)
    Application.set_session(session)
    await message.execute()
    if not message.completed or message._method.has_error() or isinstance(message._gdt_result, GDT_Error):
        raise RuntimeError("benchmark message failed")
    return message._result


def measure(run, count):
    samples = []
    for _ in range(count):
        start = time.perf_counter_ns()
        run()
        samples.append(time.perf_counter_ns() - start)
    return dict(count=count, total_ns=sum(samples), mean_ns=statistics.mean(samples),
                median_ns=statistics.median(samples), min_ns=min(samples), max_ns=max(samples))


async def clear_benchmark_cache():
    Cache.clear()
    await Application.EVENTS.publish("clear_cache")


def profile_run(runner, yappi, run, count, cold_cache):
    if yappi.is_running():
        yappi.stop()
    yappi.clear_stats()
    yappi.set_clock_type("cpu")
    if cold_cache:
        runner.run(clear_benchmark_cache())
    yappi.start()
    try:
        return measure(run, 1 if cold_cache else count)
    finally:
        yappi.stop()


def performance_directory(logdir):
    directory = logdir / "performance"
    logdir.mkdir(parents=True, mode=0o700, exist_ok=True)
    directory.mkdir(mode=0o700, exist_ok=True)
    if not os.access(directory, os.W_OK | os.X_OK):
        raise PermissionError(f"performance log directory is not writable: {directory}")
    return directory


def record(logdir, row):
    directory = performance_directory(logdir)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        history = []
        if not row.get("parameters_withheld"):
            keys = ("command", "config", "profile")
            for path in sorted(directory.glob("[0-9]" * 8 + "_performance.log")):
                with path.open(encoding="utf-8") as source:
                    for line in source:
                        try:
                            old = json.loads(line)
                        except ValueError:
                            continue
                        if (isinstance(old, dict) and not old.get("parameters_withheld")
                                and all(old.get(key) == row[key] for key in keys)
                                and old.get("identity", old.get("user")) == row.get("identity", row["user"])
                                and isinstance(old.get("mean_ns"), (float, int)) and old["mean_ns"] > 0):
                            history.append(old)
        previous = history[-1] if history else None
        fastest = min(history, key=lambda run: run["mean_ns"], default=None)
        now = datetime.now().astimezone()
        row.update(time=now.isoformat(), previous_runs=len(history), delta_pct=delta(row, previous),
                   fastest_delta_pct=delta(row, fastest),
                   fastest_module_commit=fastest.get("module_commit") if fastest else None)
        path = directory / f"{now:%Y%m%d}_performance.log"
        with open(path, "a", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as out:
            print(json.dumps(row, ensure_ascii=False), file=out)
        return history


def write_yappi_report(logdir, stats):
    directory = performance_directory(logdir)
    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    for index in count(1):
        suffix = f"_{index}" if index > 1 else ""
        path = directory / f"{stamp}{suffix}.yappi.log"
        try:
            out = open(path, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600))
        except FileExistsError:
            continue
        with out:
            stats.print_all(out=out)
        return path


def delta(row, baseline):
    return round(100 * (row["mean_ns"] / baseline["mean_ns"] - 1), 3) if baseline else None


def print_history(row, history, out=None):
    out = sys.stdout if out is None else out
    runs = [*history, row]
    previous_best = min(history, key=lambda run: run["mean_ns"], default=None)
    best = min(runs, key=lambda run: run["mean_ns"])
    headers = ("Time", "Count", "Mean ms", "Change", "Module commit", "Run")
    rows = []
    for run in runs:
        label = "current" if run is row else "previous"
        change = "—"
        if run is best:
            label += " / best"
            if run is row and previous_best is not None:
                change = f"{-delta(run, previous_best):+.2f}%"
                label += " vs previous best"
        else:
            change = f"{-delta(run, best):+.2f}%".replace("-0.00%", "0.00%")
        stamp = str(run.get("time", "?"))
        if len(stamp) >= 19 and stamp[10] == "T":
            stamp = stamp[:19].replace("T", " ")
        rows.append((stamp, str(run.get("count", "?")), f"{run['mean_ns'] / 1_000_000:.3f}",
                     change, str(run.get("module_commit") or "unknown"), label))

    widths = [max(map(len, column)) for column in zip(headers, *rows)]

    def table_line(cells):
        return "  ".join(f"{cell:{'>' if 1 <= i <= 3 else '<'}{widths[i]}}"
                         for i, cell in enumerate(cells)).rstrip()

    print(f"{row['module']}: {len(history)} previous matching run(s)", file=out)
    print(table_line(headers), file=out)
    print("  ".join("-" * width for width in widths), file=out)
    color = out.isatty() and "NO_COLOR" not in os.environ
    for run, cells in zip(runs, rows):
        line = table_line(cells)
        print(f"\x1b[32m{line}\x1b[0m" if run is best and color else line, file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("protected/config.toml"),
                        help="configuration file (default: protected/config.toml)")
    parser.add_argument("--count", type=int, default=500, help="measured method executions (default: %(default)s)")
    parser.add_argument("--cc", type=int, choices=(0, 1), default=0,
                        help="1: clear the configured caches, then measure exactly one execution")
    parser.add_argument("--direct", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("user", help="existing NAME{web}, guest for a fresh guest, or ghost, None, or empty for anonymous")
    parser.add_argument("command")
    args = parser.parse_args()
    identity = "ghost" if args.user.casefold() in GHOST_ALIASES else args.user
    if args.count < 1 or (identity not in ("ghost", "guest") and not re.fullmatch(r"[^{}]+\{web\}", identity)):
        parser.error("use a positive count and an existing NAME{web}, guest, or ghost")
    try:
        spec = parse_request(args.command)
    except ValueError as exc:
        parser.error(str(exc))
    route, query = spec
    names = [name for name, _ in parse_qsl(query, keep_blank_values=True)]
    parts = route.split(".")
    names.extend(unquote(part) for part in parts[2:-1])
    sensitive = any(re.search(r"pass|pwd|token|secret|api.?key|authorization|cookie|^_auth$", name, re.I) for name in names)
    public_route = ".".join([*parts[:2], parts[-1]])
    logged_command = f"{public_route} (parameters withheld)" if sensitive else args.command
    config = (ROOT / args.config).resolve()
    if not config.is_file():
        parser.error(f"configuration file does not exist: {config}")
    module, method = parts[:2]

    from gdo.core.connector.Web import Web
    import yappi

    async def init_application():
        from gdo.base.ModuleLoader import ModuleLoader
        Application.LOOP = asyncio.get_running_loop()
        Application.init(str(ROOT), str(config))
        Application.init_cli()
        loader = ModuleLoader.instance()
        loader.load_modules_db()
        loader.init_modules(True, True)
        return loader

    with asyncio.Runner() as runner:
        loader = runner.run(init_application())
        if not (loaded_module := loader.get_module(module)) or not loaded_module.is_enabled():
            parser.error(f"module '{module}' is not installed or enabled in {config}")
        try:
            loader.get_module_method(module, method)
        except GDOMethodException:
            parser.error(f"unknown benchmark method '{module}.{method}'")
        commit = subprocess.check_output(["git", "-C", str(ROOT / "gdo" / module), "rev-parse", "HEAD"], text=True).strip()
        logdir = ROOT / Application.config("dir.logs", "protected/logs/")
        server = Web.get_server()
        try:
            performance_directory(logdir)
            user, session = runner.run(resolve_identity(server, identity))
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        run = lambda: runner.run(direct_request(spec, user, server, session))
        row = profile_run(runner, yappi, run, args.count, args.cc == 1)
    logged_user = f"{user.get_name()}{{web}}" if identity == "guest" else identity
    stats = yappi.get_func_stats().sort("ttot", "desc")
    report = write_yappi_report(logdir, stats)
    row.update(command=logged_command, parameters_withheld=sensitive, user=logged_user, identity=identity, module=module,
               module_commit=commit, profile="yappi-cpu-message-cold" if args.cc else "yappi-cpu-message",
               config=str(config), yappi_log=report.name)
    history = record(logdir, row)
    print_history(row, history)


if __name__ == "__main__":
    main()
