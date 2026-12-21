"""hailo-doctor: check this computer, or explain pasted output."""
import argparse
import json
import sys

from . import __version__, collect, report, runner
from .engine import diagnose


def _healthy(d):
    f = d.facts
    return bool(all(x.kind == 'harmless' for x in d.findings) and f.firmware and f.library and (not f.driver or f.driver == f.library))


def _pasted(p, path):
    try:
        if path == '-':
            raw = sys.stdin.buffer.read()
        else:
            with open(path, 'rb') as fh:
                raw = fh.read()
    except OSError as e:
        p.error(f'cannot read {path}: {e.strerror}')
    return raw.decode('utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', 'replace')     # PowerShell 5 writes UTF-16


def main(argv=None):
    p = argparse.ArgumentParser(prog='hailo-doctor', description='Checks a Hailo-8, Hailo-10H or ASUS UGen300 and collects everything a helper needs in one report. It only reads; it never changes your system.',
                                epilog='Unofficial community tool, not affiliated with ASUS or Hailo.')
    p.add_argument('--version', action='version', version=__version__)
    p.add_argument('--text', metavar='FILE', help='explain this text (terminal output, dmesg, a forum post) instead of checking this computer; - reads standard input')
    p.add_argument('--json', action='store_true', help='machine-readable result')
    p.add_argument('--report', nargs='?', const='-', metavar='FILE', help='also write what was collected, with names, addresses and serial numbers removed, ready to post')
    p.add_argument('--run', nargs=argparse.REMAINDER, metavar='COMMAND', help='run your own command first and add its output, its model file and the HailoRT log; must be the last option')
    a = p.parse_args(argv)
    if a.run is not None and (not a.run or a.text or a.json):
        p.error('--run needs a command and works without --text and --json')
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, 'reconfigure'):
            s.reconfigure(encoding='utf-8', errors='replace')
    failed = False
    if a.text:
        text = _pasted(p, a.text)
    else:
        ran = []
        if a.run:
            ran, failed = runner.run_command(a.run)
            print('\n----- the command has ended, now checking the device -----\n', flush=True)
        text = collect.as_text(ran + collect.sections(a.run and runner.python_of(a.run)))
    d = diagnose(text)
    healthy = not a.text and _healthy(d)
    if a.json:
        out = d.to_dict()
        if healthy:
            out['verdict'] = 'healthy'
        if a.report:
            out['report'] = report.redact(text)
        print(report.redact(json.dumps(out, indent=2, ensure_ascii=False)) if not a.text else json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    print(report.as_text(d, healthy) if a.text else report.redact(report.as_text(d, healthy, failed)))
    if a.report or a.run:
        path = a.report or 'hailo-report.md'
        post = report.markdown(report.redact(text), __version__)
        if path == '-':
            print('----- copy from here -----\n' + post + '----- to here -----')
        else:
            try:
                with open(path, 'w', encoding='utf-8') as fh:
                    fh.write(post)
            except OSError as e:
                p.error(f'cannot write {path}: {e.strerror}')
            print(f'Report for a forum post or an issue: {path}\nNames, addresses and serial numbers are removed as far as they are recognised. Please read it before you post it.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
