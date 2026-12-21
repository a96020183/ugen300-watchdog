"""Rules for the text that collect.py writes. They only look at its own headings and sentences."""
import re

from .base import DEVZONE, Finding, change, look, note, reinstall, rule


def _live(f):
    return f.has(r'^== system$')


@rule
def nothing_here(f):
    if not _live(f):
        return None
    usb = f.has(r'0b05:1d6f|VID_0B05&PID_1D6F')
    seen = usb or f.lspci_hailo or f.has(r'VEN_1E60|1e60:')
    tool = not f.has('hailortcli is not installed')
    if not seen and not tool:
        return Finding('nothing-found', 97, 'This computer sees no Hailo device, and HailoRT is not installed', 'Start with the device: without it the software has nothing to talk to.',
                       [note('Shut down, connect the module or stick, and run hailo-doctor again. A UGen300 needs a USB-C port with 3 A.'), look('lspci -nn | grep 1e60; lsusb | grep 0b05:1d6f   # Linux')], f.lines('no Hailo device|not installed'))
    if seen and not tool:
        return Finding('hailort-missing', 96, 'The device is there, but HailoRT is not installed', 'The chip needs a driver and the HailoRT library before any program can use it.',
                       reinstall(f) if not usb else [note(f'UGen300: install HailoRT 5.x and the package hailort-usb-driver with the same version, from {DEVZONE}.')], f.lines('0b05:1d6f|VID_0B05|1e60|not installed'))
    if not seen and f.has('^no Hailo device in Device Manager'):
        return Finding('device-gone', 95, 'HailoRT is installed, but Windows sees no Hailo device', 'The software cannot be the reason: the device does not even show up in Device Manager.',
                       [note('Unplug the device, wait 10 seconds and plug it in again, straight into the computer and not through a hub. A UGen300 needs a USB-C port with 3 A.'),
                        note('Still nothing? Try the other end of the cable, another cable and another port. An M.2 card: shut down before you touch it.'), look('hailortcli scan')], f.lines('no Hailo device|devices? not found'))
    return None


@rule
def driver_missing_for_kernel(f):
    if not _live(f) or not f.lspci_hailo or not f.has('^no Hailo driver is loaded'):
        return None
    if f.has('^no Hailo driver is built for this kernel'):
        return Finding('driver-not-loaded', 95, f'There is no Hailo driver for the running kernel {f.kernel or ""}'.strip(), 'The driver is compiled for one kernel version. After a kernel update it has to be built again, which dkms does by itself when the kernel headers are installed.',
                       [look('dkms status; ls /lib/modules')] + reinstall(f), f.lines('no Hailo driver'), ['https://community.hailo.ai/t/18278'])
    return Finding('driver-not-loaded', 92, 'The Hailo driver exists for this kernel but is not loaded', 'Either loading failed, or it was never tried since the last start.',
                   [change('sudo modprobe hailo_pci   # Hailo-10H: hailo1x_pci'), look('sudo dmesg | grep -i hailo | tail -30')], f.lines('no Hailo driver'), ['https://community.hailo.ai/t/564'])


@rule
def chip_hangs(f):
    if _live(f) and f.has(r'^== hailortcli (?:fw-control identify|scan)\n\(no answer within'):
        return Finding('chip-hangs', 88, 'The chip does not answer at all, not even to the question what it is', 'The call was stopped after 15 seconds. A restart of your program cannot help: the chip itself has to start again.',
                       [change('sudo poweroff   # UGen300: unplug the stick instead'), note('Take the power away for 30 seconds, then start and run hailo-doctor again.'), look('sudo dmesg | grep -i hailo | tail -30'),
                        note('It comes back regularly? The package ugen300_watchdog in this repository keeps your app answering meanwhile.')], f.lines('no answer within'), ['https://community.hailo.ai/t/19012'])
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
                           [note('Download the same model for your chip from https://github.com/hailo-ai/hailo_model_zoo (v2.x for Hailo-8/8L, v5.x for Hailo-10H), or compile it again for your chip.')], [chip.group(0), m.group(0)])
    return None
