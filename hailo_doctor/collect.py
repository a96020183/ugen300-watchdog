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


def find(name):
    """Full path of a program. The Windows installer of HailoRT does not always put its folder on the PATH."""
    if os.name == 'nt' and os.path.dirname(name) and not os.path.splitext(name)[1] and os.path.isfile(name + '.exe'):
        return name + '.exe'        # Python before 3.12 does not add .exe to a name that has a folder in front
    return shutil.which(name) or (name == 'hailortcli' and os.name == 'nt'
                                  and shutil.which(name, path=os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'HailoRT', 'bin'))) or None


def run(cmd, timeout=TIMEOUT_S):
    """Output of a command as text, or None when the program does not exist."""
    exe = find(cmd[0])
    if not exe:
        return None
    try:
        p = subprocess.Popen([exe] + cmd[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             env=dict(os.environ, LC_ALL='C.UTF-8', HAILORT_LOGGER_PATH='NONE'))     # NONE: HailoRT writes no log file for our own questions
    except OSError as e:
        return f'({e.__class__.__name__})'
    try:
        return p.communicate(timeout=timeout)[0].decode('utf-8', 'replace').strip()
    except subprocess.TimeoutExpired:
        p.kill()
    try:
        p.communicate(timeout=2)
    except subprocess.TimeoutExpired:       # do not wait for it: a process that is stuck inside a driver call only ends with a reboot
        return f'(no answer within {timeout} s, and the process cannot be stopped: it is stuck inside the driver)'
    return f'(no answer within {timeout} s)'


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
    if not log or re.search('not permitted|No journal files|not seeing messages|insufficient permissions', log):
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


def _usb():
    """The UGen300 on USB. Small systems and containers do not have lsusb, the kernel knows it anyway."""
    out = _grep(run(['lsusb']), 'hailo|0b05:1d6f')
    base = '/sys/bus/usb/devices'
    for n in sorted(os.listdir(base)) if not out and os.path.isdir(base) else []:
        if (_read(f'{base}/{n}/idVendor'), _read(f'{base}/{n}/idProduct')) == ('0b05', '1d6f'):
            return f'{n}: ID 0b05:1d6f {_read(f"{base}/{n}/product") or ""}'.strip()
    return out


def _pcie_link():
    """Speed and width of the link, for example "5.0 GT/s PCIe x1 (card: 8.0 GT/s PCIe x4)"."""
    base, out = '/sys/bus/pci/devices', []
    for n in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        if _read(f'{base}/{n}/vendor') == '0x1e60':
            v = [_read(f'{base}/{n}/{k}') or '?' for k in ('current_link_speed', 'current_link_width', 'max_link_speed', 'max_link_width')]
            out.append(f'{n}: {v[0]} x{v[1]} (card: {v[2]} x{v[3]})')
    return '\n'.join(out)


def _pi_config():
    text = _read('/boot/firmware/config.txt') or _read('/boot/config.txt')
    return text and '\n'.join(x for x in text.split('\n') if re.search(r'pcie|hailo', x, re.I) and not x.lstrip().startswith('#'))


def _throttled():
    x = run(['vcgencmd', 'get_throttled'])
    return x and x + ('   (no undervoltage since the start)' if x.endswith('=0x0') else '   (not 0x0: undervoltage or heat since the start)' if '=0x' in x else '')


def _tappas():
    for n in ('hailo-tappas-core', 'hailo_tappas'):
        x = run(['pkg-config', '--modversion', n])
        if x and re.match(r'\d', x):
            return f'{n} {x}'
    return None


def _linux():
    os_name = re.search(r'PRETTY_NAME="?([^"\n]+)', _read('/etc/os-release') or '')
    model = (_read('/proc/device-tree/model') or '').strip('\x00')
    return [
        ('system', lambda: '\n'.join(x for x in (os_name and os_name.group(1), model, f'Linux kernel {platform.release()} {platform.machine()}', 'python ' + platform.python_version(), os.path.exists('/.dockerenv') and 'inside a container') if x)),
        ('lspci -nn', lambda: run(['lspci', '-nn'])),
        ('lsusb', _usb),
        ('PCIe link', _pcie_link),
        ('config.txt', _pi_config),
        ('vcgencmd get_throttled', _throttled),
        ('loaded driver', _loaded),
        ('driver files for this kernel', _module_files),
        ('dkms status', lambda: _grep(run(['dkms', 'status']), 'hailo')),
        ('packages', _packages),
        ('TAPPAS', _tappas),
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


def sections(python=None):
    """[(title, output)], collected in parallel. A check that has nothing to say is left out."""
    jobs = _windows() if os.name == 'nt' else _linux() if sys.platform.startswith('linux') else [('system', lambda: f'{platform.system()} {platform.machine()}: HailoRT only exists for Linux and Windows')]
    jobs += [('hailortcli --version', lambda: run(['hailortcli', '--version']) or 'hailortcli was not found'),
             ('hailortcli scan', lambda: run(['hailortcli', 'scan'])),
             ('python binding', lambda: _binding(python))]
    with ThreadPoolExecutor(6) as pool:
        out = list(zip([t for t, _ in jobs], pool.map(lambda j: _safe(j[1]), jobs)))
    out.append(('hailortcli fw-control identify', _safe(lambda: run(['hailortcli', 'fw-control', 'identify']))))    # after scan: one user of the chip at a time
    return [(t, x) for t, x in out if x]


def _binding(python=None):
    """Which Python sees hailo_platform: the one of the user's command when there is one, else this one and then the one of the system."""
    tried = [python] if python else [sys.executable or 'python3'] + ['/usr/bin/python3'] * (os.name != 'nt')
    for py in tried:
        out = (run([py, '-c', _IMPORT]) or '').split('\n')[-1]
        if out.startswith('hailo_platform ') or out.startswith('(no answer'):
            return out
    # Not a fault by itself: C++, GStreamer and rpicam-apps do not need it. The real import error is in the output of the user's program.
    return 'hailo_platform is not visible to ' + ' or '.join(tried)


def _safe(fn):
    try:
        return fn()
    except Exception as e:      # one broken check must not stop the others
        return f'(check failed: {e.__class__.__name__})'


def as_text(parts):
    # A program can print "== something" itself. That must not look like one of our headings.
    return '\n\n'.join(f'== {t}\n' + re.sub(r'(?m)^== ', ' == ', x) for t, x in parts)
