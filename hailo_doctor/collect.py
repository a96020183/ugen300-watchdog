"""Read what this computer knows about its Hailo device. Read-only: nothing here installs, loads, resets or writes.

The result is plain text in the form people paste into a forum, so live checks and pasted text go through the same rules.
"""
import os
import platform
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

TIMEOUT_S = 15      # a stuck chip must not hang the tool that is meant to explain it

_IMPORT = 'import hailo_platform as h; print("hailo_platform", getattr(h, "__version__", "?"), "from", h.__file__)'
_PS = ('Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -match "VEN_1E60|VID_0B05&PID_1D6F" -or $_.Name -match "hailo" } | '
       'ForEach-Object { "$($_.Name) | status $($_.Status) | Code $($_.ConfigManagerErrorCode) | $($_.PNPDeviceID)" }; '
       'Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceName -match "hailo" } | ForEach-Object { "driver version $($_.DriverVersion) ($($_.DeviceName))" }')


def run(cmd, timeout=TIMEOUT_S):
    """Output of a command as text, or None when the program does not exist."""
    if not shutil.which(cmd[0]):
        return None
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=timeout,
                           env=dict(os.environ, LC_ALL='C.UTF-8'))
    except subprocess.TimeoutExpired:
        return f'(no answer within {timeout} s)'
    except OSError as e:
        return f'({e.__class__.__name__})'
    return p.stdout.decode('utf-8', 'replace').strip()


def _grep(text, pattern, tail=80):
    return None if text is None else '\n'.join([x for x in text.split('\n') if re.search(pattern, x, re.I)][-tail:])


def _read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    except OSError:
        return None


def _loaded():
    """Hailo kernel modules that are loaded now, with their version."""
    out = []
    for m in ('hailo1x_pci', 'hailo_pci'):
        if os.path.isdir('/sys/module/' + m):
            out.append(f'{m}: {_read(f"/sys/module/{m}/version") or "version unknown"} (loaded)')
    return '\n'.join(out) or 'no Hailo driver is loaded'


def _kernel_log():
    log = run(['dmesg'])
    if not log or 'not permitted' in log:
        log = run(['journalctl', '-k', '-b', '--no-pager', '-o', 'cat'])
    if log is None or 'not permitted' in log or 'No journal files' in log:
        return '(needs sudo)'
    return _grep(log, r'hailo|find_vma|AER:') or '(no line about Hailo)'


def _firmware_files():
    d = '/lib/firmware/hailo'
    if not os.path.isdir(d):
        return d + ' does not exist'
    return '\n'.join(f'{n} {"" if os.path.exists(os.path.join(d, n)) else "(broken link)"}'.strip() for n in sorted(os.listdir(d)))


def _module_files():
    base = '/lib/modules/' + platform.release()
    hits = [os.path.relpath(os.path.join(r, n), base) for r, _, names in os.walk(base) for n in names if n.startswith('hailo') and '.ko' in n]
    return '\n'.join(hits) or 'no Hailo driver is built for this kernel'


def _packages():
    return _grep(run(['dpkg', '-l']), 'hailo') if shutil.which('dpkg') else _grep(run(['rpm', '-qa']), 'hailo')


def _linux():
    os_name = re.search(r'PRETTY_NAME="?([^"\n]+)', _read('/etc/os-release') or '')
    model = (_read('/proc/device-tree/model') or '').strip('\x00')
    return [
        ('system', lambda: '\n'.join(x for x in (os_name and os_name.group(1), model, f'Linux kernel {platform.release()} {platform.machine()}', 'python ' + platform.python_version()) if x)),
        ('lspci -nn', lambda: run(['lspci', '-nn'])),
        ('lsusb', lambda: _grep(run(['lsusb']), 'hailo|0b05:1d6f')),
        ('loaded driver', _loaded),
        ('driver files for this kernel', _module_files),
        ('dkms status', lambda: _grep(run(['dkms', 'status']), 'hailo')),
        ('packages', _packages),
        ('/lib/firmware/hailo', _firmware_files),
        ('kernel log', _kernel_log),
        ('hailort.service', lambda: run(['systemctl', 'is-active', 'hailort.service'])),
        ('secure boot', lambda: run(['mokutil', '--sb-state'])),
    ]


def _windows():
    v = sys.getwindowsversion()
    return [
        ('system', lambda: f'Windows {11 if v.build >= 22000 else 10} build {v.build} {platform.machine()}\npython {platform.python_version()}'),
        ('devices', lambda: run(['powershell', '-NoProfile', '-NonInteractive', '-Command', _PS], 40) or 'no Hailo device in Device Manager'),
    ]


def sections():
    """[(title, output)], collected in parallel. A check that has nothing to say is left out."""
    jobs = _windows() if os.name == 'nt' else _linux() if sys.platform.startswith('linux') else [('system', lambda: f'{platform.system()} {platform.machine()}: HailoRT only exists for Linux and Windows')]
    jobs += [('hailortcli --version', lambda: run(['hailortcli', '--version']) or 'hailortcli is not installed'),
             ('hailortcli scan', lambda: run(['hailortcli', 'scan'])),
             ('python binding', lambda: _binding())]
    with ThreadPoolExecutor(6) as pool:
        out = list(zip([t for t, _ in jobs], pool.map(lambda j: _safe(j[1]), jobs)))
    out.append(('hailortcli fw-control identify', _safe(lambda: run(['hailortcli', 'fw-control', 'identify']))))    # after scan: one user of the chip at a time
    return [(t, x) for t, x in out if x]


def _binding():
    py = sys.executable or 'python3'
    out = run([py, '-c', _IMPORT]) or ''
    return out.split('\n')[-1]


def _safe(fn):
    try:
        return fn()
    except Exception as e:      # one broken check must not stop the others
        return f'(check failed: {e.__class__.__name__})'


def as_text(parts):
    return '\n\n'.join(f'== {t}\n{x}' for t, x in parts)
