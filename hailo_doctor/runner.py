"""Run the user's own command and keep what a helper always asks for: the exact command, the whole output, the model file, the HailoRT log."""
import locale
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque

from .collect import find, run

HEAD, TAIL, LOG_TAIL = 60, 200, 60      # lines; a video program can print for hours
AFTER_EXIT_S = 2        # a program it left behind may keep the output open for ever
AFTER_KILL_S = 5        # a process that is stuck inside the driver does not even react to kill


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
    """The last lines that were added since the file had `start` bytes."""
    try:
        with open(path, 'rb') as f:
            f.seek(max(start if start <= _size(path) else 0, _size(path) - 1_000_000))       # smaller than before: the log was rotated, read it from the top
            return f.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return []


def _same(line):
    """Both log files get the same message, but one of them also names the process: [time] [process] [thread]."""
    return re.sub(r'^(\[[^\]]*\])(?: \[\d+\])+', r'\1', line)


def _decode(line):
    try:
        return line.decode('utf-8')
    except UnicodeDecodeError:
        return line.decode(locale.getpreferredencoding(False) or 'utf-8', 'replace')       # a Python program on Windows writes in the system code page


def _open_character(data):
    """How many bytes at the end begin a UTF-8 character whose rest has not arrived yet."""
    for n, b in enumerate(reversed(data[-3:]), 1):
        if b >= 0xC0:
            return n if n < (2 if b < 0xE0 else 3 if b < 0xF0 else 4) else 0
        if b < 0x80:
            break
    return 0


class Output:
    """The first and the last lines of an output of any length."""

    def __init__(self):
        self.head, self.tail, self.count, self.rest = [], deque(maxlen=TAIL), 0, b''
        self._lock = threading.Lock()

    def feed(self, chunk):
        with self._lock:
            *lines, self.rest = (self.rest + chunk).split(b'\n')
            for x in lines:
                self._add(x)
            if len(self.rest) > 200_000:        # a progress bar that never ends its line
                self.rest = self.rest[-20_000:]

    def _add(self, raw):
        x = next((s.rstrip() for s in reversed(_decode(raw[-20_000:]).split('\r')) if s.strip()), '')      # a progress bar writes one line again and again: keep the last state
        x = x if len(x) < 600 else x[:600] + ' [...]'
        (self.head if len(self.head) < HEAD else self.tail).append(x)
        self.count += 1

    def text(self):
        with self._lock:
            if self.rest:
                self._add(self.rest)
                self.rest = b''
            out = self.count - len(self.head) - len(self.tail)
            return '\n'.join(self.head + ([f'[... {out} lines left out ...]'] if out else []) + list(self.tail)).strip()


def _shorten(text):
    o = Output()
    o.feed(text.encode('utf-8', 'replace'))
    return o.text()


def _ended(code, seconds, stopped):
    if code is None:
        return f'could not be stopped after {seconds:.0f} s, not even with kill: it is stuck inside a driver'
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
    return f'{_size(path):,} bytes\n' + _shorten(run(['hailortcli', 'parse-hef', path]) or '(hailortcli was not found)')


def _follow(p, out, gone, done):
    """Thread: show the output live and keep it. A thread, because Ctrl+C cannot interrupt a read on Windows and would lose what was just read."""
    held = b''
    try:
        while True:
            chunk = os.read(p.stdout.fileno(), 65536)
            if gone.is_set():
                return
            out.feed(chunk)
            show = held + chunk
            cut = len(show) - (_open_character(show) if chunk else 0)
            show, held = show[:cut], show[cut:]
            try:
                sys.stdout.write(_decode(show))
                sys.stdout.flush()
            except (OSError, ValueError):       # nobody looks any more ("| head"): keep reading, or the program blocks and never ends
                pass
            if not chunk:
                return
    except (OSError, ValueError):
        pass
    finally:
        done.set()


def _wait(p, done):
    """Until the program ends. The first Ctrl+C reaches the program too and gives it time to finish, the second one kills it."""
    presses, killed_at, ended_at = 0, None, None
    while True:
        try:
            if ended_at is None and p.poll() is not None:
                ended_at = time.monotonic()
            if ended_at is not None and (done.is_set() or time.monotonic() - ended_at > AFTER_EXIT_S):
                return p.returncode, presses > 0
            if killed_at and ended_at is None and time.monotonic() - killed_at > AFTER_KILL_S:
                return None, True
            time.sleep(0.05)
        except KeyboardInterrupt:
            presses += 1
            if presses == 1:
                print('\n----- waiting for your program to end, press Ctrl+C again to kill it -----', flush=True)
            elif killed_at is None and p.poll() is None:
                p.kill()
                killed_at = time.monotonic()


def run_command(cmd):
    """Run cmd, show its output live, and return ([(title, text)], failed)."""
    exe = find(cmd[0])
    shown = subprocess.list2cmdline(cmd) if os.name == 'nt' else ' '.join(shlex.quote(c) for c in cmd)
    parts = [('command', shown)]
    if not exe:
        why = 'this program was not found'
        if os.path.isfile(cmd[0]):
            why = 'this file is there, but it is not marked as a program (chmod +x)'
        elif re.match(r'\w+=', cmd[0]):
            why = 'this sets a variable and is not a program. Write: --run env ' + shown
        return parts + [('result', f'{cmd[0]}: {why}')], True
    logs = {p: _size(p) for p in log_files()}
    env = dict(os.environ, PYTHONUNBUFFERED='1')
    if os.name == 'nt':
        env.setdefault('PYTHONIOENCODING', ':replace')      # output goes to a pipe now: a program that prints an emoji must not crash because of us
    out, gone, done, t0 = Output(), threading.Event(), threading.Event(), time.monotonic()
    # A C or C++ program holds its lines back when it writes to a pipe, and loses them when it crashes.
    by_line = [shutil.which('stdbuf'), '-oL'] if os.name != 'nt' and shutil.which('stdbuf') else []
    try:
        p = subprocess.Popen(by_line + [exe] + cmd[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    except OSError as e:
        return parts + [('result', f'could not start: {e.strerror}')], True
    threading.Thread(target=_follow, args=(p, out, gone, done), daemon=True).start()
    code, stopped = _wait(p, done)
    gone.set()
    if done.is_set():
        p.stdout.close()
    parts.append(('result', _ended(code, time.monotonic() - t0, stopped)))
    parts.append(('output', out.text() or '(the command printed nothing)'))
    seen = set()
    for path, start in logs.items():
        new = [x for x in _new_lines(path, start) if x.strip() and _same(x) not in seen]
        seen.update(map(_same, new))
        if new:
            parts.append(('new lines in hailort.log', _shorten('\n'.join(new[-LOG_TAIL:]))))
    parts += [('model file ' + os.path.basename(m), _model(m)) for m in _models(cmd)]
    return parts, code is None or bool(code) and not stopped
