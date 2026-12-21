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
    return [note(f'Download the PCIe driver, HailoRT and the Python wheel, all with the same version ({line}), from {DEVZONE}'),
            change('sudo apt install dkms build-essential linux-headers-$(uname -r)'),
            change('sudo dpkg -i hailort-pcie-driver_<version>_all.deb hailort_<version>_<arch>.deb'), change('sudo reboot')]


CLEAN = [look("dpkg -l | grep -i hailo; dkms status; find /lib/modules -name 'hailo*'"),
         change('sudo apt purge <every hailo package from that list>'),
         change("sudo find /lib/modules -name 'hailo*.ko*' -delete && sudo depmod -a && sudo update-initramfs -u"),
         note('Then install one complete set, and reboot.')]
