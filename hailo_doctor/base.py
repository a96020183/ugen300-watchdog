"""What a rule returns, and the building blocks the rule files share.

score: 90+ the message itself says it, 70-89 strong evidence, 60-69 the usual cause of this symptom,
below 60 only a hint: shown as "worth checking", never as the diagnosis.
kind: 'fault' has a fix, 'known' is a known problem without a full fix, 'limit' is how the product works,
'harmless' looks bad in the log but is not the cause of anything.
"""
from dataclasses import dataclass, field

DIAGNOSIS = 60      # findings below this score are hints only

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


def on_pi_os(f):
    return 'rpi' in f.systems and 'ubuntu' not in f.systems


def reinstall(f):
    """Driver, library and Python binding from one source. Which source depends on the system."""
    if on_pi_os(f):
        pkg = {'8': 'hailo-all', '10': 'hailo-h10-all'}.get(f.family, '<package>')
        head = [] if f.family else [note('Hailo-8/8L (AI Kit, AI HAT+): the package is hailo-all. Hailo-10H (AI HAT+ 2): it is hailo-h10-all.')]
        return head + [change('sudo apt update && sudo apt full-upgrade'), change('sudo apt install dkms'),
                       change('sudo apt install --reinstall ' + pkg), change('sudo reboot')]
    line = {'8': '4.x', '10': '5.x'}.get(f.family, '4.x for Hailo-8/8L, 5.x for Hailo-10H')
    if on_windows(f):
        return [look('hailortcli --version'), note('Close every program that uses the chip, remove HailoRT in Settings > Apps, and restart Windows.'),
                note(f'Install HailoRT ({line}) from {DEVZONE}. The Windows installer brings the driver, the library and hailortcli in one version. Then install the Python wheel of the same version.')]
    return [note(f'Download the PCIe driver, HailoRT and the Python wheel, all with the same version ({line}), from {DEVZONE}'),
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
