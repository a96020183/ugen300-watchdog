"""Run the user's own command and keep what a helper always asks for: the exact command, the whole output, the model file, the HailoRT log."""
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time

from .collect import run

HEAD, TAIL, LOG_TAIL = 60, 200, 60      # lines; a video program can print for hours


def log_files():
    """Where HailoRT writes hailort.log (libhailort/src/utils/hailort_logger.cpp): one per user, one in the working folder."""
    user = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Hailo', 'HailoRT') if os.name == 'nt' else os.path.expanduser('~/.hailo/hailort')
    return [os.path.abspath(os.path.join(d, 'hailort.log')) for d in (os.environ.get('HAILORT_LOGGER_PATH') or '.', user)]


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _new_lines(path, start):
    try:
        with open(path, 'rb') as f:
            f.seek(start if start <= _size(path) else 0)       # the log was rotated: read it from the top
            return f.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return []


def _shorten(text):
    lines = [x.split('\r')[-1].rstrip() for x in text.replace('\r\n', '\n').split('\n')]      # progress bars rewrite one line
    if len(lines) > HEAD + TAIL:
        lines = lines[:HEAD] + [f'[... {len(lines) - HEAD - TAIL} lines left out ...]'] + lines[-TAIL:]
    return '\n'.join(x if len(x) < 600 else x[:600] + ' [...]' for x in lines).strip()


def _ended(code, seconds, stopped):
    if stopped:
        return f'stopped with Ctrl+C after {seconds:.0f} s'
    if code < 0:
        try:
            return f'crashed after {seconds:.1f} s: {signal.Signals(-code).name}'
        except ValueError:
            pass
    extra = f' (0x{code:08X})' if code > 0xFFFF else ''
    return f'exit code {code}{extra} after {seconds:.1f} s'


def _models(cmd):
    out = []
    for a in cmd:
        p = a.split('=', 1)[-1]
        if p.lower().endswith('.hef') and p not in out:
            out.append(p)
    return out


def python_of(cmd):
    """The Python a command uses, so that the package check looks in the same place."""
    return shutil.which(cmd[0]) if os.path.basename(cmd[0]).lower().startswith('python') else None


def _model(path):
    if not os.path.isfile(path):
        return 'this file does not exist'
    return f'{_size(path):,} bytes\n' + _shorten(run(['hailortcli', 'parse-hef', path]) or '(hailortcli is not installed)')


def run_command(cmd):
    """Run cmd, show its output live, and return ([(title, text)], failed)."""
    exe = shutil.which(cmd[0])
    shown = subprocess.list2cmdline(cmd) if os.name == 'nt' else ' '.join(shlex.quote(c) for c in cmd)
    parts = [('command', shown)]
    if not exe:
        return parts + [('result', f'{cmd[0]}: this program was not found')], True
    logs = {p: _size(p) for p in log_files()}
    out, stopped, t0 = [], False, time.monotonic()
    try:
        p = subprocess.Popen([exe] + cmd[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONUNBUFFERED='1'))
    except OSError as e:
        return parts + [('result', f'could not start: {e.strerror}')], True
    while True:
        try:
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                break
            out.append(chunk)
            sys.stdout.write(chunk.decode('utf-8', 'replace'))
            sys.stdout.flush()
        except KeyboardInterrupt:       # the program got the same Ctrl+C: let it finish by itself, a second one ends it
            if stopped:
                p.kill()
            stopped = True
    while True:
        try:
            code = p.wait()
            break
        except KeyboardInterrupt:
            if stopped:
                p.kill()
            stopped = True
    p.stdout.close()
    parts.append(('result', _ended(code, time.monotonic() - t0, stopped)))
    parts.append(('output', _shorten(b''.join(out).decode('utf-8', 'replace')) or '(the command printed nothing)'))
    seen = set()
    for path, start in logs.items():
        new = [x for x in _new_lines(path, start) if x.strip() and x not in seen]
        seen.update(new)
        if new:
            parts.append(('new lines in hailort.log', _shorten('\n'.join(new[-LOG_TAIL:]))))
    parts += [('model file ' + os.path.basename(m), _model(m)) for m in _models(cmd)]
    return parts, bool(code) and not stopped
