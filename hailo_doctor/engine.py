"""Text in, diagnosis out."""
from dataclasses import asdict, dataclass, field

from . import rules_device, rules_install, rules_live, rules_more, rules_running, rules_usage, rules_versions  # noqa: F401  (each file registers its rules)
from .base import DIAGNOSIS, RULES
from .codes import MEANING
from .facts import Facts, parse

# Building a model file is a different job with its own tools. Say so instead of guessing.
_COMPILER = (r'hailomz|hailo_sdk_client|dataflow compiler|\bdfc\b|\.onnx|\.har\b|\.alls\b|calib|quantiz|model ?zoo.{0,30}compil|BackendAllocator|optimize_full')
_WANTED = [
    ('lspci -nn', lambda f: not f.lspci_ran and 'windows' not in f.systems),
    ('sudo dmesg | grep -i hailo', lambda f: not f.has(r'\bhailo1?x? (?:[0-9a-f]{4}:)?[0-9a-f]{2}:|hailo1?x?: Init') and 'windows' not in f.systems),
    ('hailortcli fw-control identify', lambda f: not f.firmware and not f.status),
    ('dpkg -l | grep -i hailo', lambda f: not f.packages and 'windows' not in f.systems),
    ('uname -r', lambda f: not f.kernel and 'windows' not in f.systems),
]


@dataclass
class Diagnosis:
    facts: Facts
    findings: list = field(default_factory=list)      # score >= 60, best first
    hints: list = field(default_factory=list)         # weaker, "worth checking"
    about_compiler: bool = False
    missing: list = field(default_factory=list)       # commands whose output would help
    codes: list = field(default_factory=list)         # (number, name, official meaning)

    @property
    def best(self):
        return self.findings[0] if self.findings else None

    def to_dict(self):
        f = self.facts
        return {
            'verdict': 'diagnosis' if self.best else 'out-of-scope' if self.about_compiler else 'unknown',
            'findings': [asdict(x) for x in self.findings], 'hints': [asdict(x) for x in self.hints],
            'status_codes': [{'code': n, 'name': a, 'meaning': b} for n, a, b in self.codes], 'missing': self.missing,
            'facts': {'chip': f.chip, 'driver': f.driver, 'library': f.library, 'firmware': f.firmware, 'kernel': f.kernel, 'python': f.python,
                      'driver_modules': sorted(f.driver_modules), 'packages': f.packages, 'systems': sorted(f.systems), 'chip_on_pcie': f.lspci_hailo},
        }


def diagnose(text):
    f = parse(text)
    found = {}
    for r in RULES:
        x = r(f)
        if x and x.score > found.get(x.id, x).score - 1:
            found[x.id] = x
    if 'nothing-found' in found:
        found = {'nothing-found': found['nothing-found']}      # everything else follows from this
    ranked = sorted(found.values(), key=lambda x: (x.kind == 'harmless', -x.score))
    compiler = bool(f.has(_COMPILER)) and not f.has(r'^== system$')      # a path like hailo_model_zoo/x.hef in a live check is not a question about compiling
    if compiler:
        # A post about compiling a model often quotes versions in passing. Only believe explicit messages there.
        ranked = [x for x in ranked if x.score >= 84]
    d = Diagnosis(f, [x for x in ranked if x.score >= DIAGNOSIS], [x for x in ranked if x.score < DIAGNOSIS], compiler)
    d.missing = [cmd for cmd, wanted in _WANTED if wanted(f)] if not d.best and not (compiler and not d.hints) else []
    d.codes = [(n,) + MEANING[n] for n in f.status if n in MEANING]
    return d
