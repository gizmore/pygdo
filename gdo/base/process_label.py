"""One exec launcher for identifiable Dog subprocesses, including sudo sessions."""
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path


def _validate(short, role):
    if not (re.fullmatch(r'[a-z0-9_-]{1,15}', short) and re.fullmatch(r'[a-z0-9_-]+', role)):
        raise ValueError('Use a fixed ASCII process label; Linux comm is limited to 15 bytes')


def labeled_command(command, short, role):
    """Wrap the final executable, then pass the result to any session wrapper."""
    _validate(short, role)
    if not sys.platform.startswith('linux'):
        return command
    return ['python3', str(Path(__file__).resolve()), short, role, *command]


def _runtime_alias(short, executable):
    # One cached alias per fixed role and Unix user; no extra monitor process.
    # Do not use any existing directory made by another user or a symlink.
    root = Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir())
    directory = root / f'pygdo-process-labels-{os.getuid()}'
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('Process label directory is not private')
    alias = directory / short
    try:
        alias.symlink_to(executable)
    except FileExistsError:
        if not alias.is_symlink() or os.readlink(alias) != executable:
            raise PermissionError('Process label is already used by another executable')
    return alias


def exec_labeled(command, short, role):
    _validate(short, role)
    resolved = shutil.which(command[0])
    if not resolved:
        raise FileNotFoundError(command[0])
    executable = os.path.abspath(resolved)
    basename = os.path.basename(command[0])
    if re.fullmatch(r'python[0-9.]*', basename):
        # CPython needs its genuine argv[0] to find its interpreter/venv.
        argv = [executable, '-X', f'pygdo_role={role}', *command[1:]]
    else:
        argv = [f'{basename} [{role}]', *command[1:]]
    try:
        # Linux takes comm from the name of the executable used for exec.
        os.execv(_runtime_alias(short, executable), argv)
    except OSError:
        # Missing/untrusted/noexec cache: retain the argv label and run normally.
        os.execv(executable, argv)


if __name__ == '__main__':
    if len(sys.argv) < 4:
        sys.exit('Usage: process_label.py SHORT ROLE EXECUTABLE [ARGS...]')
    exec_labeled(sys.argv[3:], sys.argv[1], sys.argv[2])
