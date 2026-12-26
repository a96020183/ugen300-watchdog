"""Text in, diagnosis out."""
import re
import sys
from dataclasses import asdict, dataclass, field

from . import rules_device, rules_install, rules_live, rules_more, rules_running, rules_usage, rules_versions  # noqa: F401  (each file registers its rules)
from .base import DIAGNOSIS, RULES, STATED, note, on_windows
from .codes import explain
from .facts import Facts, parse

# Building a model file is a different job with its own tools. Say so instead of guessing.
_COMPILER = (r'hailomz|hailo_sdk_client|dataflow compiler|\bdfc\b|\.onnx|\.har\b|\.alls\b|calib|quantiz(?!ed:)|model ?zoo.{0,30}compil|BackendAllocator|optimize_full')


def _stick(f):
    return f.has(r'ugen[\s_-]*300|usb/\d+:\d+|hailort-usb-driver')


_WANTED = [
    ('lspci -nn', lambda f: not f.lspci_ran and 'windows' not in f.systems and not _stick(f)),
    ('lsusb', lambda f: _stick(f) and not f.has('0b05:1d6f') and 'windows' not in f.systems),
    ('sudo dmesg | grep -i hailo', lambda f: not f.has(r'\bhailo1?x? (?:[0-9a-f]{4}:)?[0-9a-f]{2}:|hailo1?x?: Init') and 'windows' not in f.systems),
    ('hailortcli fw-control identify', lambda f: not f.firmware and not f.status),
    ('dpkg -l | grep -i hailo', lambda f: not f.packages and 'windows' not in f.systems),
    ('uname -r', lambda f: not f.kernel and 'windows' not in f.systems),
]


@dataclass
class Diagnosis:
    facts: Facts
    findings: list = field(default_factory=list)      # score >= 60, best first. Only from 80 on it is called the cause
    hints: list = field(default_factory=list)         # weaker, "worth checking"
    about_compiler: bool = False
    missing: list = field(default_factory=list)       # commands whose output would help
    codes: list = field(default_factory=list)         # (number, name, official meaning)

    @property
    def best(self):
        return self.findings[0] if self.findings else None

    @property
    def sure(self):
        return bool(self.best and self.best.score >= STATED)

    def to_dict(self):
        f = self.facts
        return {
            'verdict': 'diagnosis' if self.sure else 'out-of-scope' if self.about_compiler and not self.best else 'unknown',
            'findings': [{**asdict(x), 'confidence': 'stated' if x.score >= STATED else 'possible'} for x in self.findings], 'hints': [asdict(x) for x in self.hints],
            'status_codes': [{'code': n, 'name': a, 'meaning': b} for n, a, b in self.codes], 'missing': self.missing,
            'facts': {'chip': f.chip, 'driver': f.driver, 'library': f.library, 'firmware': f.firmware, 'kernel': f.kernel, 'python': f.python,
                      'driver_modules': sorted(f.driver_modules), 'packages': f.packages, 'systems': sorted(f.systems), 'chip_on_pcie': f.lspci_hailo},
        }


_LINUX = re.compile(r'\b(?:sudo|dmesg|lspci|lsusb|lsmod|modinfo|dkms|dpkg|apt|uname|systemctl|mokutil|gst-\w+|v4l2-ctl)\b|(?:^|[\s"\'])(?:/(?:etc|sys|lib|usr|dev|boot|var|run)/|~/)')
_USER_PROGRAM = re.compile(r'^== (?:command|result|output|new lines in hailort\.log)\n.*?(?=^== |\Z)', re.M | re.S)


# What cannot be true while the chip answers "fw-control identify" in the same check.
_NOT_WHEN_IT_ANSWERS = {'driver-not-loaded', 'not-on-pcie', 'pcie-adapter', 'pi-pcie-switch', 'firmware-file-missing', 'firmware-boot-timeout', 'windows-code-10', 'device-gone',
                        'pcie-bars', 'not-attached', 'pcie-link', 'usb-nvme-adapter', 'wsl-driver', 'driver-build', 'no-headers', 'secure-boot', 'nothing-found', 'run-is-benchmark'}
_ANSWERS = re.compile(r'^== hailortcli fw-control identify\n(?:(?!== ).*\n)*?Firmware Version:', re.M)
_HAILO = r'hailo|1e60|ugen ?300|\bai (?:hat|kit)\b|\bhef\b|vdevice|vstream|nms_postprocess'      # words that only a text about this chip uses
_ABOUT_HAILO = re.compile(_HAILO + r'|network.?group|numpy|\blibgst|rpicam', re.I)


def _names_hailo(line):
    """The line itself is about Hailo. The name of a folder in a path does not count."""
    return bool(_ABOUT_HAILO.search(re.sub(r'\S*[/\\]\S*', '', line)) or re.search(r'\S*(?:libhailo|/dev/hailo|\.hef\b)', line, re.I))


def _windows_steps(steps):
    out = []
    for s in steps:
        if s.kind != 'note' and _LINUX.search(s.text):
            s = note('Shut the computer down.') if 'poweroff' in s.text else None
        if s:
            out.append(s)
    return out


FAILED = []     # rules that crashed on this text; the tests insist that it stays empty


def _run_rules(f):
    found = {}
    for r in RULES:
        try:
            x = r(f)
        except Exception as exc:        # one broken rule must not take the others with it
            if (r.__name__, repr(exc)) not in FAILED:
                FAILED.append((r.__name__, repr(exc)))
                print(f'hailo-doctor: the check "{r.__name__}" failed ({exc!r}). The others still ran. Please report this.', file=sys.stderr)
            continue
        if x and x.score > found.get(x.id, x).score - 1:
            found[x.id] = x
    return found


def diagnose(text):
    f = parse(text)
    found = _run_rules(f)
    if f.has(r'^== system$') and f.has(r'^== output$'):
        # The output of the user's own program can talk about anything. Only a clear message counts, in a line that is about Hailo itself.
        without = _run_rules(parse(_USER_PROGRAM.sub('', text)))
        for x in found.values():
            if x.id not in without and (x.score < STATED or not any(_names_hailo(e) for e in x.evidence)):
                x.score = min(x.score, DIAGNOSIS - 5)
    if _ANSWERS.search(f.text):
        found = {k: x for k, x in found.items() if k not in _NOT_WHEN_IT_ANSWERS}
    if on_windows(f):
        for x in found.values():
            x.steps = _windows_steps(x.steps)
    if 'nothing-found' in found:
        found = {'nothing-found': found['nothing-found']}      # everything else follows from this
    if not f.has(_HAILO) or f.has(r'enable_hailo\s*: disabled'):
        for x in found.values():        # nobody mentioned the chip: unless a message can only come from HailoRT, this text is about something else
            if x.score < 88:
                x.score = min(x.score, DIAGNOSIS - 5)
    ranked = sorted(found.values(), key=lambda x: (x.kind == 'harmless', -x.score))
    compiler = bool(f.has(_COMPILER)) and not f.has(r'^== system$')      # a path like hailo_model_zoo/x.hef in a live check is not a question about compiling
    if compiler:
        # A post about compiling a model often quotes versions in passing. Only believe explicit messages there.
        ranked = [x for x in ranked if x.score >= 84]
    says = lambda x: x.score >= DIAGNOSIS and x.kind != 'harmless'      # noqa: E731  (a harmless line explains nothing)
    d = Diagnosis(f, [x for x in ranked if says(x)], [x for x in ranked if not says(x)], compiler)
    d.missing = [cmd for cmd, wanted in _WANTED if wanted(f)] if not d.sure and not (compiler and not d.best and not d.hints) else []
    d.codes = [(n,) + explain(n, name, f.major) for n, name in f.names.items() if explain(n, name, f.major)]
    return d
