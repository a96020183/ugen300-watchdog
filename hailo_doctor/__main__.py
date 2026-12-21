"""hailo-doctor: check this computer, or explain pasted output."""
import argparse
import json
import sys

from . import collect, report
from .engine import diagnose


def _healthy(d):
    f = d.facts
    return bool(all(x.kind == 'harmless' for x in d.findings) and f.firmware and f.library and (not f.driver or f.driver == f.library))


def main(argv=None):
    p = argparse.ArgumentParser(prog='hailo-doctor', description='Finds out why a Hailo-8, Hailo-10H or ASUS UGen300 does not work. It only reads; it never changes your system.',
                                epilog='Unofficial community tool, not affiliated with ASUS or Hailo.')
    p.add_argument('--text', metavar='FILE', help='explain this text (terminal output, dmesg, a forum post) instead of checking this computer; - reads standard input')
    p.add_argument('--json', action='store_true', help='machine-readable result')
    p.add_argument('--report', action='store_true', help='also print what was collected, with names, addresses and serial numbers removed, ready to post')
    a = p.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, 'reconfigure'):
            s.reconfigure(encoding='utf-8', errors='replace')
    if a.text:
        try:
            if a.text == '-':
                raw = sys.stdin.buffer.read()
            else:
                with open(a.text, 'rb') as fh:
                    raw = fh.read()
        except OSError as e:
            p.error(f'cannot read {a.text}: {e.strerror}')
        text = raw.decode('utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', 'replace')     # PowerShell 5 writes UTF-16
    else:
        text = collect.as_text(collect.sections())
    d = diagnose(text)
    healthy = not a.text and _healthy(d)
    if a.json:
        out = d.to_dict()
        if healthy:
            out['verdict'] = 'healthy'
        if a.report:
            out['report'] = report.redact(text)
        print(report.redact(json.dumps(out, indent=2, ensure_ascii=False)) if not a.text else json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(report.as_text(d, healthy) if a.text else report.redact(report.as_text(d, healthy)))
        if a.report:
            print('----- copy from here -----\n' + report.redact(text) + '\n----- to here -----')
    return 0


if __name__ == '__main__':
    sys.exit(main())
