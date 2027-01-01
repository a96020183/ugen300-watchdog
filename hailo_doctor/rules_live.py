"""Rules for the text that collect.py writes. They only look at its own headings and sentences."""
import re

from .base import DEVZONE, Finding, change, forum, look, note, on_windows, reinstall, rule
from .facts import ver


def _live(f):
    return f.has(r'^== system$')


def _usb(f):
    return f.has(r'0b05:1d6f|VID_0B05&PID_1D6F')


def _seen(f):
    """Something shows that the chip is connected. lspci is missing on small systems and in containers."""
    return _usb(f) or f.lspci_hailo or f.has(r'VEN_1E60|1e60:|^== PCIe link$|_pci: [^\n]*\(loaded\)$') or f.firmware


@rule
def nothing_here(f):
    if not _live(f):
        return None
    seen = _seen(f)
    tool = not f.has('hailortcli was not found') or 'hailort' in f.packages or 'h10-hailort' in f.packages or f.has(r'^hailo_platform \d')
    if not seen and not tool:
        return Finding('nothing-found', 97, 'This computer sees no Hailo device, and HailoRT is not installed', 'Start with the device: without it the software has nothing to talk to.',
                       [note('Shut down, connect the module or stick, and run hailo-doctor again. A UGen300 wants a USB-C port with 3 A. With 1.5 A it works, but HailoRT warns that it may be slower.'),
                        look('Get-PnpDevice -PresentOnly | Where-Object InstanceId -match "VEN_1E60|VID_0B05&PID_1D6F"' if on_windows(f) else 'lspci -nn | grep 1e60; lsusb | grep 0b05:1d6f')],
                       f.lines('no Hailo device|hailortcli was not found'))
    if seen and not tool:
        return Finding('hailort-missing', 96, 'The device is there, but HailoRT is not installed', 'The chip needs a driver and the HailoRT library before any program can use it.',
                       reinstall(f) if not _usb(f) or on_windows(f) else [note(f'UGen300: install HailoRT 5.x and the package hailort-usb-driver with the same version, from {DEVZONE}.')],
                       f.lines('0b05:1d6f|VID_0B05|1e60|hailortcli was not found'))
    windows, stick = f.has('^no Hailo device in Device Manager'), 'hailort-usb-driver' in f.packages
    if not seen and (windows or stick and f.lspci_hailo is not True):
        return Finding('device-gone', 95, 'HailoRT is installed, but ' + ('Windows' if windows else 'this computer') + ' sees no Hailo device', 'The software cannot be the reason: the device does not even show up in ' + ('Device Manager.' if windows else 'lsusb.'),
                       [note('Unplug the device, wait 10 seconds and plug it in again, straight into the computer and not through a hub. The port should give 3 A. With 1.5 A a UGen300 works, but HailoRT warns that it may be slower.'),
                        note('Still nothing? Try the other end of the cable, another cable and another port. An M.2 card: shut down before you touch it.'), look('hailortcli scan')],
                       f.lines('no Hailo device|devices? not found|hailort-usb-driver'))
    return None


@rule
def driver_missing_for_kernel(f):
    if not _live(f) or not f.lspci_hailo or not f.has('^no Hailo driver is loaded'):
        return None
    if f.has('^inside a container$'):
        return Finding('driver-not-loaded', 92, 'The Hailo driver is not loaded on the computer that runs this container', 'A container uses the driver of its host. Nothing that you install in here can replace it.',
                       reinstall(f), f.lines('no Hailo driver is loaded|inside a container'), ['https://community.hailo.ai/t/2358'])
    if f.has('^no Hailo driver is built for this kernel'):
        return Finding('driver-not-loaded', 95, f'There is no Hailo driver for the running kernel {f.kernel or ""}'.strip(), 'The driver is compiled for one kernel version. After a kernel update it has to be built again, which dkms does by itself when the kernel headers are installed.',
                       [look('dkms status; ls /lib/modules')] + reinstall(f), f.lines('no Hailo driver'), ['https://community.hailo.ai/t/18278'])
    module = {'8': 'hailo_pci', '10': 'hailo1x_pci'}.get(f.family, '<hailo_pci for Hailo-8, hailo1x_pci for Hailo-10H>')
    return Finding('driver-not-loaded', 92, 'The Hailo driver exists for this kernel but is not loaded', 'Either loading failed, or it was never tried since the last start.',
                   [change('sudo modprobe ' + module), look('sudo dmesg | grep -i hailo | tail -30')], f.lines('no Hailo driver'), ['https://community.hailo.ai/t/564'])


@rule
def chip_hangs(f):
    if _live(f) and f.has(r'^== hailortcli (?:fw-control identify|scan)\n\(no answer within'):
        off = [note('Unplug the stick, wait 10 seconds and plug it in again.')] if _usb(f) else [change('sudo poweroff'), note('Take the power away for 30 seconds, then start and run hailo-doctor again.')]
        return Finding('chip-hangs', 92, 'The chip does not answer at all, not even to the question what it is', 'The call was stopped after 15 seconds. A restart of your program cannot help: the chip itself has to start again.',
                       off + [look('sudo dmesg | grep -i hailo | tail -30'),
                              note('It comes back regularly? The package ugen300_watchdog in this repository keeps your app answering meanwhile.')], f.lines('no answer within'), ['https://community.hailo.ai/t/19012'])
    return None


@rule
def stick_permission(f):
    """On Windows the same message means that another program holds the stick: device_busy."""
    if not f.has('LIBUSB_ERROR_ACCESS') or on_windows(f):
        return None
    return Finding('stick-permission', 72, 'This user may not open the stick, or another program holds it', 'On Linux, libusb says "access" when the rights are missing. The package hailort-usb-driver normally sets them.',
                   [look('ls -l /dev/bus/usb/*/*; id'), look('ps aux | grep -i hailo'), note('Unplug the stick and plug it in again after installing hailort-usb-driver.')], f.lines('LIBUSB_ERROR'), ['https://libusb.sourceforge.io/api-1.0/group__libusb__dev.html'])


@rule
def stick_refuses(f):
    """Seen on a UGen300 with HailoRT 5.3.2. The status behind this sentence is the chip's own answer (usb_host_side.cpp), not libusb's."""
    if not f.has(r'Failed to connect to USB device on port[^\n]*(?:INVALID_OPERATION|\(6\))'):
        return None
    return Finding('stick-refuses', 84, 'The stick answers, but it refuses every new connection', 'The USB cable, the driver and the rights are fine: this status comes from the stick itself. It was seen after a program had released its VDevice while it still held an object from get_physical_devices().',
                   [note('Close every program that uses the stick.'), note('Unplug the stick, wait 10 seconds and plug it in again: that cuts its power. Nobody has tried this on exactly this fault yet. The one stick seen like this still refused after 9 minutes and worked again 17 hours later. The computer had slept for 11 of those hours, and that can cut the power too.'),
                    note('Your own program reads the temperature? Let go of the object from get_physical_devices() before you release the VDevice.')],
                   f.lines('Failed to connect to USB device on port'), ['https://github.com/a96020183/ugen300-watchdog/blob/main/docs/watchdog.md'])


@rule
def run_is_not_for_this_chip(f):
    if f.has(r'The "run" command is not supported for this device type'):
        return Finding('use-run2', 95, '"hailortcli run" does not work with this chip, "hailortcli run2" does', 'The old command is only for the Hailo-8 family.',
                       [look('hailortcli run2 -t 5 set-net <model.hef>')], f.lines('is not supported for this device type'), ['https://github.com/a96020183/ugen300-watchdog/blob/main/docs/watchdog.md'], 'limit')
    return None


@rule
def weak_usb_port(f):
    m = f.has(r'USB-C source electrical current advertised: ([\d.]+) ?A')
    if m and float(m.group(1).rstrip('.')) < 3:
        return Finding('weak-usb-port', 40, f'This USB-C port offers only {m.group(1)} A', 'The stick works, but HailoRT says that it may run slower. It wants 3 A.',
                       [note('Try another USB-C port, or a powered USB-C hub that offers 3 A.')], f.lines('current advertised'), ['https://github.com/a96020183/ugen300-watchdog/blob/main/docs/watchdog.md'], 'limit')
    return None


@rule
def firmware_differs(f):
    if _live(f) and f.firmware and f.library and ver(f.firmware)[:2] != ver(f.library)[:2]:
        return Finding('firmware-mismatch', 71, f'The firmware on the chip is {f.firmware} and HailoRT is {f.library}', 'The driver loads the firmware when the chip starts. After an upgrade the old one keeps running until the power was off once.',
                       [change('sudo poweroff'), note('Unplug the power for 30 seconds, then start again.'), look('ls -l /lib/firmware/hailo; hailortcli fw-control identify')], f.lines(r'Firmware Version|HailoRT-CLI version'))
    return None


@rule
def binding_not_seen(f):
    if _live(f) and f.has('^hailo_platform is not visible to'):
        return Finding('binding-not-seen', 30, 'hailo_platform is not visible to this Python', 'That only matters for Python programs that import it. A virtual environment does not see the system packages by itself.',
                       [change('python3 -m venv --system-site-packages <new venv>') if not on_windows(f) else note(f'Install the wheel that has the same version as HailoRT and matches your Python version, from {DEVZONE}')], f.lines('is not visible to'))
    return None


@rule
def model_for_another_chip(f):
    """hailortcli parse-hef: "HEF Compatible for: HAILO10H" (5.x), "Architecture HEF was compiled for: HAILO8L" (4.x)."""
    chip = re.search(r'Device Architecture:\s*(HAILO\w+)', f.text)
    for name, body in re.findall(r'^== model file ([^\n]+)\n(.*?)(?=^== |\Z)', f.text, re.M | re.S) if _live(f) and chip else ():
        m = re.search(r'(?:HEF Compatible for|Architecture HEF was compiled for):\s*([^\n]+)', body)
        made_for = set(re.findall(r'HAILO\w+', m.group(1))) if m else set()
        if made_for and chip.group(1) not in made_for and not (chip.group(1) == 'HAILO8' and 'HAILO8L' in made_for):       # an 8L model also runs on a Hailo-8
            return Finding('hef-wrong-chip', 97, f'{name} was built for {", ".join(sorted(made_for))}, but this chip is a {chip.group(1)}', 'A HEF file only runs on the chip type it was compiled for.',
                           [note('Download the same model for your chip from https://github.com/hailo-ai/hailo_model_zoo (v2.x for Hailo-8/8L, v5.x for Hailo-10H), or compile it again for your chip.')], [chip.group(0), m.group(0)], forum(4917))
    return None
