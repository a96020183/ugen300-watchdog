"""Turn pasted text (terminal output, dmesg, dpkg, a forum post) into facts. No guessing: unknown stays None."""
import re
from dataclasses import dataclass, field

from .codes import NUMBER

_TRANS = str.maketrans({'“': '"', '”': '"', '„': '"', '‘': "'", '’': "'", '‛': "'", '–': '-', '—': '-', '−': '-', '‑': '-',
                        '\u00ad': '-', '\u200b': '', '\ufeff': '', '\u00a0': ' ', '…': '...'})
_ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
V = r'(\d+\.\d+(?:\.\d+)?)'


# Pasted source code mentions errors that did not happen: print("Failed ..."), raise RuntimeError("No device").
_CODE = re.compile(r'^[ \t]*(?:print|exit|sys\.exit|raise|log(?:ging|ger)?\.\w+|parser\.add_argument|std::c(?:out|err)|f?printf|echo)\b *(?:\(|<<|\w+\(|["\'])[^\n]*$', re.M)


_HAILO_LINE = re.compile(r'hailo|\bhef\b|CHECK_|v(?:device|stream|dma)|network.?group', re.I)
MAX_TEXT, MAX_LINE = 2_000_000, 2_000


def clean(text):
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT // 2] + '\n[...]\n' + text[-MAX_TEXT // 2:]
    text = re.sub(r'([^\n]{%d})(?=[^\n])' % MAX_LINE, r'\1\n', text)       # the rules need seconds for a line of 100,000 characters
    text = re.sub(r'[^\n]*hypervisor \(qemu\) binaries[^\n]*', '', text)     # needrestart prints this on every Raspberry Pi
    text = _CODE.sub('', _ANSI.sub('', text.translate(_TRANS)).replace('\r\n', '\n'))
    return text.replace('\\_', '_').replace('\\[', '[').replace('\\]', ']')


def ver(s):
    """'6.12.47+rpt' -> (6, 12, 47). Missing parts are 0."""
    n = [int(x) for x in re.findall(r'\d+', (s or '').split('+')[0].split('-')[0])[:3]]
    return tuple(n + [0] * (3 - len(n)))


@dataclass
class Facts:
    text: str = ''
    chip: str = None            # 'hailo8', 'hailo8l', 'hailo10h', 'hailo15h'
    chips: set = field(default_factory=set)
    driver: str = None          # PCIe driver version
    library: str = None         # libhailort version
    firmware: str = None
    driver_modules: set = field(default_factory=set)   # {'hailo_pci', 'hailo1x_pci'}
    packages: dict = field(default_factory=dict)       # Debian and pip packages that mention hailo
    kernel: str = None
    systems: set = field(default_factory=set)          # rpi windows wsl jetson docker proxmox ubuntu debian ...
    python: str = None
    status: list = field(default_factory=list)         # HailoRT status codes, in order of appearance
    names: dict = field(default_factory=dict)          # code: the name that stands in the text, or None
    lspci_ran: bool = False
    lspci_hailo: bool = None    # None = no lspci output in the text

    @property
    def family(self):
        """'8' for Hailo-8/8L/8R, '10' for Hailo-10H/15H, None when unknown or when both are mentioned."""
        return _family(self.chip) if self.chip else None

    @property
    def major(self):
        return ver(self.library)[0] if self.library else ver(self.driver)[0] if self.driver else None

    def has(self, pattern):
        return re.search(pattern, self.text, re.I | re.M)

    def lines(self, pattern, limit=3):
        """Lines that match, for showing as evidence."""
        out, rx = [], re.compile(pattern, re.I)
        for line in self.text.split('\n'):
            if rx.search(line) and line.strip() not in out:
                out.append(line.strip())
                if len(out) == limit:
                    break
        return [x if len(x) < 220 else x[:217] + '...' for x in out]


def _first(text, *patterns):
    for p in patterns:
        m = re.search(p, text, re.I | re.M)
        if m:
            return m.group(1)
    return None


_CHIP_NAMES = {
    'hailo8l': r'hailo[\s_-]*8[\s_-]*l\b|\bh8l\b',
    'hailo8': r'hailo[\s_-]*8r?\b(?![\s_-]*l\b)|\bh8\b',
    'hailo10h': r'hailo[\s_-]*10[\s_-]*[hl]?\b|\bh10h?\b(?!-)|ugen[\s_-]*300',
    'hailo15h': r'hailo[\s_-]*15[\s_-]*[hl]?\b',
}
_PRODUCTS = {       # weaker: people mix these names up
    'hailo10h': r'\bai[\s_-]*hat\s*\+?\s*(?:2|two)\b(?![\d.])|\bai ?\+ ?2 hat|40[\s-]*tops|h10-hailort|hailo-h10-all',
    'hailo8l': r'13[\s-]*tops|\bai kit\b',
    'hailo8': r'26[\s-]*tops|\bai[\s_-]*hat\b(?!\s*\+?\s*2\b)',
}


def _family(chip):
    return '8' if chip.startswith('hailo8') else '10'


def _chip(t, f):
    # What the device itself says beats what the person writes.
    m = _first(t, r'Device Architecture:\s*(HAILO\w+)', r'Hailo Architecture:\s*(hailo\w+)', r'Device arch:\s*(HAILO\w+)', r'hailo_arch["=:\s]+(hailo\d+\w*)')
    if m:
        f.chip = m.lower()
    elif re.search(r'1e60:45c4', t, re.I):
        f.chip = 'hailo10h'
    elif re.search(r'1e60:2864', t, re.I):       # the id is the same for Hailo-8 and 8L
        f.chip = 'hailo8l' if re.search(_CHIP_NAMES['hailo8l'], t, re.I) else 'hailo8'
    n = {c: len(re.findall(p, t, re.I)) for c, p in _CHIP_NAMES.items()}
    n = {c: k for c, k in n.items() if k} or {c: 1 for c, p in _PRODUCTS.items() if re.search(p, t, re.I)}
    f.chips = set(n)
    if f.chip or not n:
        return
    fam = {}
    for c, k in n.items():
        fam[_family(c)] = fam.get(_family(c), 0) + k
    # Both families named: believe the clear majority, otherwise leave it open.
    top = max(fam, key=fam.get)
    if len(fam) > 1 and fam[top] < 2 * min(fam.values()) + 1:
        return
    mine = [c for c in n if _family(c) == top]
    f.chip = 'hailo8l' if 'hailo8l' in mine else mine[0]      # lspci prints "Hailo-8" for an 8L too


def _versions(t, f):
    m = re.search(r'Driver version \(' + V + r'\) is different from library version \(' + V, t, re.I)
    if m:
        f.driver, f.library = m.group(1), m.group(2)
    for name, v in re.findall(r'^\s*i[iUF]\s+((?:lib|python3-|h10-)?[\w.+-]*hailo[\w.+-]*)(?::\w+)?\s+(\d[\w.+~-]*)', t, re.M | re.I):
        f.packages[name.lower()] = v
    for name, v in re.findall(r'^\s*((?:h10-|python3-)?hailo[\w-]*)/\S*now (\d[\w.+~-]*) \S+ \[(?:installed|upgradable)', t, re.M | re.I):
        f.packages.setdefault(name.lower(), v)
    p = f.packages
    f.library = f.library or _first(t, r'HailoRT-CLI version:?\s*' + V, r'libhailort(?:\.so)?[ .:]*(?:version[: ]*)?' + V) or \
        next((_first(p[k], V) for k in ('hailort', 'h10-hailort') if k in p), None) or \
        _first(t, r'\bhailort(?:_|\s*[=:]*\s*(?:version|runtime|library|lib)?[\s:=v]*)' + V, r'HailoRT\W{0,12}(?:version\W{0,6})?v?' + V)
    inits = re.findall(r'Init module\. driver version ' + V, t, re.I)      # the last one is the driver that runs now
    f.driver = f.driver or _first(t, r'^hailo(?:1x)?_pci: ' + V + r'[^\n]*\(loaded\)$') or (inits[-1] if inits else None) or _first(t, r'hailo(?:1x)?_pci[/ ,:v]+' + V) or \
        next((_first(p[k], V) for k in ('hailort-pcie-driver', 'h10-hailort-pcie-driver', 'hailo-dkms') if k in p), None) or \
        _first(t, r'hailort-(?:pcie|usb)-driver[_ =:v]+' + V, r'pcie[ -]driver\W{0,4}(?:version\W{0,4})?v?' + V, r'^\W*driver(?: version)?\W{1,4}v?' + V)
    f.firmware = _first(t, r'Firmware Version:\s*' + V)
    f.driver_modules = {m for m in re.findall(r'\b(hailo1x_pci|hailo_pci)\b', t)}


def _system(t, f):
    f.kernel = _first(t, r'\bLinux \S+ (\d+\.\d+\.\d+[\w.+~-]*)', r'uname -r\D{0,20}?(\d+\.\d+\.\d+[\w.+~-]*)',
                      r'kernel(?: version)?(?: is)?\W{0,8}(?:linux\s*)?v?(\d+\.\d+(?:\.\d+)?[\w.+~-]*)', r'\b(\d\.\d+\.\d+\+rpt[\w.-]*)')
    for name, p in {
        'rpi': r'raspberry|raspbian|\brpi\b|\bpi ?[45]\b|rpt-rpi|ai hat|\brpi5\b|raspi', 'windows': r'windows (?:10|11)|win ?1[01]\b|device manager|\.msi\b|\.exe\b|pnputil',
        'wsl': r'\bwsl ?2?\b', 'jetson': r'jetson|jetpack|\btegra\b|\bl4t\b|-tegra', 'docker': r'\bdocker\b|\bcontainers?\b|podman|\blxc\b',
        'frigate': r'frigate', 'homeassistant': r'home ?assistant|\bhaos\b', 'proxmox': r'proxmox|-pve\b', 'vm': r'virtual ?machine|\bvfio\b|pass ?through|\bqemu\b|\bvm\b|virtualbox|hyper-v|esxi|vmware',
        'ubuntu': r'ubuntu', 'trixie': r'trixie|debian[^\n]{0,20}\b13\b', 'bookworm': r'bookworm|debian[^\n]{0,20}\b12\b', 'conda': r'conda',
        'yocto': r'yocto|bitbake|meta-hailo|petalinux|buildroot', 'arm32': r'\barmv7|armhf\.deb|32-bit (?:arm|linux|os|raspberry)',
    }.items():
        if re.search(p, t, re.I):
            f.systems.add(name)
    f.python = _first(t, r'python\s*(?:version)?\W{0,4}(3\.\d+)', r'\bpython(3\.\d+)', r'site-packages.*cp(3\d+)')
    if f.python and '.' not in f.python:        # cp311 is Python 3.11
        f.python = '3.' + f.python[1:]


def parse(text):
    f = Facts(text=clean(text))
    t = f.text
    _chip(re.sub(r'^== model file .*?(?=^== |\Z)', '', t, flags=re.M | re.S), f)       # a model file says what it was built for, not what is plugged in
    _versions(t, f)
    _system(t, f)
    codes = {}
    for name, n in re.findall(r'\b(HAILO_[A-Z0-9_]+)\s*\((\d{1,2})\)', t):
        codes.setdefault(int(n), name)
    for name in re.findall(r'\b(HAILO_[A-Z0-9_]{4,})\b', t):
        if name in NUMBER:
            codes.setdefault(NUMBER[name], name)
    for line in t.split('\n'):
        if _HAILO_LINE.search(re.sub(r'(?<![\w\]])[\w.~-]*(?:/[\w.~-]+)+', '', line)):         # other programs fail with numbers too, also those in a folder with "hailo" in its name
            for n in re.findall(r'(?:failed with status|status ?code|failed with error|HailoRTStatusException)[^\w-]{0,4}(\d{1,2})\b', line):       # "error -2" is a number of the Linux kernel, not of HailoRT
                codes.setdefault(int(n), None)
    f.names = {k: v for k, v in codes.items() if k}
    f.status = list(f.names)
    # lspci: only trust "no Hailo" when lspci output is really in the text.
    if re.search(r'^\s*(?:[0-9a-f]{4}:)?[0-9a-f]{2}:[0-9a-f]{2}\.\d\s+\S', t, re.M | re.I):
        f.lspci_ran = True
        f.lspci_hailo = bool(re.search(r'^\s*(?:[0-9a-f]{4}:)?[0-9a-f]{2}:[0-9a-f]{2}\.\d.*(?:hailo|1e60:)', t, re.M | re.I))
    elif re.search(r'(?:co-processor|\[?1e60:)[^\n]*(?:hailo|2864|45c4)', t, re.I):
        f.lspci_ran = f.lspci_hailo = True
    return f
