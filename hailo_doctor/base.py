"""What a rule returns, and the building blocks the rule files share.

score: 90+ the message itself says it, 70-89 strong evidence, 60-69 the usual cause of this symptom,
below 60 only a hint: shown as "worth checking", never as the diagnosis.
kind: 'fault' has a fix, 'known' is a known problem without a full fix, 'limit' is how the product works,
'harmless' looks bad in the log but is not the cause of anything.
"""
from dataclasses import dataclass, field

from .facts import ver

DIAGNOSIS = 60      # findings below this score are hints only
STATED = 80         # from here on the title only repeats what the message says; below, it is a guess and is shown as one

FORUM = 'https://community.hailo.ai/t/'
DRIVERS = 'https://github.com/hailo-ai/hailort-drivers'
DEVZONE = 'https://hailo.ai/developer-zone/software-downloads/'
PI_DOC = 'https://www.raspberrypi.com/documentation/computers/ai.html'
APPS_ISSUES = 'https://github.com/hailo-ai/hailo-apps/issues/'
PI5_ISSUES = 'https://github.com/hailo-ai/hailo-rpi5-examples/issues/'


@dataclass
class Step:
    text: str
    kind: str       # 'look' reads only, 'change' modifies the system, 'note' is a sentence


@dataclass
class Finding:
    id: str
    score: int
    title: str
    why: str
    steps: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    kind: str = 'fault'


RULES = []


def rule(fn):
    RULES.append(fn)
    return fn


def look(cmd):
    return Step(cmd, 'look')


def change(cmd):
    return Step(cmd, 'change')


def note(text):
    return Step(text, 'note')


def forum(*ids):
    return [FORUM + str(i) for i in ids]


def on_windows(f):
    """The computer runs Windows. In a pasted text Windows can also be only the place where somebody opened a terminal."""
    m = f.has(r'^== system\n(\w+)')
    return m.group(1) == 'Windows' if m else 'windows' in f.systems and not f.kernel and not {'rpi', 'wsl', 'jetson', 'docker', 'ubuntu', 'trixie', 'bookworm', 'proxmox', 'yocto'} & f.systems


def other_board(f):
    """A small board that is not a Raspberry Pi. Such posts often name the Raspberry Pi guide too."""
    return bool(f.has(r'orange ?pi|radxa|rock ?(?:pi|5)|rk3588|rockchip|jetson|armbian')) and not f.has(r'^== system')


def on_pi_os(f):
    return 'rpi' in f.systems and 'ubuntu' not in f.systems and not other_board(f)


def reinstall(f):
    """Driver, library and Python binding from one source. Which source depends on the system."""
    if f.has('^inside a container$'):
        return [note('This is a container, and the driver never lives in here: it is installed on the computer that runs the container. Look there first:'), look('modinfo -F version hailo_pci hailo1x_pci   # on the host'),
                note(f'Then put HailoRT of exactly that version into the image (from {DEVZONE}) and start the container with --device /dev/hailo0, or --device /dev/h1x-0 for a Hailo-10H.')]
    if f.family != '8' and not on_windows(f) and f.has(r'ugen[\s_-]*300|0b05:1d6f|hailort-usb-driver'):     # the packages of Raspberry Pi OS are for the PCIe boards
        return [note(f'UGen300 on Linux: install HailoRT 5.x and the package hailort-usb-driver with the same version, from {DEVZONE}.'), note('Then unplug the stick, wait 10 seconds and plug it in again.')]
    line_of = f.family or ({4: '8', 5: '10'}.get(f.major) if not f.library or not f.driver or ver(f.library)[0] == ver(f.driver)[0] else None)
    if on_pi_os(f):
        pkg = {'8': 'hailo-all', '10': 'hailo-h10-all'}.get(line_of, '<package>')
        head = [] if f.family else [note('Hailo-8/8L (AI Kit, AI HAT+): the package is hailo-all. Hailo-10H (AI HAT+ 2): it is hailo-h10-all.')]
        head += [change('sudo apt purge hailort hailort-pcie-driver   # only if you installed .deb files by hand: apt keeps a newer version and the mix stays')]
        return head + [change('sudo apt update && sudo apt full-upgrade'), change('sudo apt install dkms'),
                       change('sudo apt install --reinstall ' + pkg), change('sudo reboot')]
    line = {'8': '4.x', '10': '5.x'}.get(f.family, '4.x for Hailo-8/8L, 5.x for Hailo-10H')
    if on_windows(f):
        return [look('hailortcli --version'), note('Close every program that uses the chip, remove HailoRT in Settings > Apps, and restart Windows.'),
                note(f'Install HailoRT ({line}) from {DEVZONE}. The Windows installer brings the driver, the library and hailortcli in one version. Then install the Python wheel of the same version.')]
    head = []
    if not other_board(f) and not f.systems & {'ubuntu', 'jetson', 'proxmox', 'wsl', 'yocto'} and not f.has(r'^== system|x86_64|amd64|\bintel\b|fedora|arch linux'):      # nobody said which system it is
        pkg = {'8': 'hailo-all', '10': 'hailo-h10-all'}.get(line_of, 'hailo-all')
        head = [change('sudo apt purge hailort hailort-pcie-driver   # Raspberry Pi OS, and only if you once installed .deb files by hand'),
                change(f'sudo apt update && sudo apt install dkms && sudo apt install --reinstall {pkg} && sudo reboot   # Raspberry Pi OS'
                       + ('' if f.family else ' (AI HAT+ 2: hailo-h10-all)')), note('Any other Linux: do not use that line, do this instead.')]
    return head + [note(f'Download the PCIe driver, HailoRT and the Python wheel, all with the same version ({line}), from {DEVZONE}'),
            change('sudo apt install dkms build-essential linux-headers-$(uname -r)'),
            change('sudo dpkg -i hailort-pcie-driver_<version>_all.deb hailort_<version>_<arch>.deb'), change('sudo reboot')]


def clean(f, sure=True):
    """Remove a mixed installation. Old driver files are moved away and not deleted: one of them can belong to the kernel package."""
    if on_windows(f):
        return []
    move = [look("find /lib/modules/$(uname -r) -name 'hailo*.ko*'   # driver files that are still there after the purge"),
            change('sudo mkdir -p /var/backups/hailo-drivers'),
            change("sudo find /lib/modules/$(uname -r) -name 'hailo*.ko*' -exec mv --backup=numbered -t /var/backups/hailo-drivers {} + && sudo depmod -a && sudo update-initramfs -u"),
            note('Raspberry Pi kernels bring their own Hailo-8 driver. If you need that one again, reinstall the linux-image package of your kernel or move the file back.')]
    return [look('dpkg -l | grep -i hailo; dkms status'), change('sudo apt purge <every hailo package from that list>')] + (move if sure else []) + [note('Then install one complete set, and reboot.')]
