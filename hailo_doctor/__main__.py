"""hailo-doctor: check this computer, or explain pasted output."""
import argparse
import errno
import json
import os
import sys
import tempfile
import time

from . import __version__, collect, report, runner
from .engine import diagnose
from .facts import ver

DEFAULT_REPORT = 'hailo-report.md'


def _healthy(d):
    f = d.facts
    return bool(all(x.kind == 'harmless' for x in d.findings) and f.firmware and f.library and (not f.driver or f.driver == f.library)
                and ver(f.firmware)[:2] == ver(f.library)[:2])


def _writable(path):
    """None, or the reason why the file cannot be written. Asked before a long run, not after it."""
    new = not os.path.exists(path)
    try:
        open(path, 'a').close()
        if new:
            os.remove(path)
    except OSError as e:
        return e.strerror or e.__class__.__name__
    return None


def _report_path():
    """hailo-report.md here, a dated name when there is one already, the temporary folder when this folder is read-only."""
    name = DEFAULT_REPORT if not os.path.exists(DEFAULT_REPORT) else time.strftime('hailo-report-%Y%m%d-%H%M%S.md')
    return name if not _writable(name) else os.path.join(tempfile.gettempdir(), name)


def _save(path, post):
    try:
        with open(path, 'w', encoding='utf-8', errors='replace') as fh:     # replace: a file name on Linux can hold bytes that are not text
            fh.write(post)
    except OSError:         # the disk filled up during the run, or the program removed the folder
        path = os.path.join(tempfile.gettempdir(), time.strftime('hailo-report-%Y%m%d-%H%M%S.md'))
        with open(path, 'w', encoding='utf-8', errors='replace') as fh:
            fh.write(post)
    return path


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
    argv = list(sys.argv[1:] if argv is None else argv)
    cut = argv.index('--run') if '--run' in argv else len(argv)
    a = p.parse_args(argv[:cut])
    if cut < len(argv):
        a.run = argv[cut + 1:][argv[cut + 1:cut + 2] == ['--']:]        # everything after --run belongs to the user's command, also -h and --version
    if a.run is not None and (not a.run or a.text or a.json):
        p.error('--run needs a command and works without --text and --json')
    path = a.report or (_report_path() if a.run else None)
    if path and path != '-' and _writable(path):
        p.error(f'cannot write {path}: {_writable(path)}')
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
            try:
                print('\n----- the command has ended, now checking the device -----\n', flush=True)
            except OSError:     # nobody reads the screen any more; the report is still wanted
                pass
        try:
            checked = collect.sections(a.run and runner.python_of(a.run))
        except KeyboardInterrupt:       # the output of the command is worth more than the check
            checked = [('system', 'The check of this computer was stopped with Ctrl+C.')]
        text = collect.as_text(ran + checked)
    d = diagnose(text)
    healthy = _healthy(d) and bool(d.facts.has('^== system$'))      # also when somebody sends a report of a computer that is fine
    if path and path != '-':
        path = _save(path, report.markdown(report.redact(text), __version__))       # first of all: nothing below may cost the report
    if a.json:
        out = d.to_dict()
        if healthy:
            out['verdict'] = 'healthy'
        if a.report:
            out['report'] = report.redact(text)
            out['report_file'] = None if path == '-' else path
        print(json.dumps(out if a.text else report.redact_all(out), indent=2, ensure_ascii=False))
        return 0
    print(report.as_text(d, healthy) if a.text else report.redact(report.as_text(d, healthy, failed)))
    if path:
        if path == '-':
            print('----- copy from here -----\n' + report.markdown(report.redact(text), __version__) + '----- to here -----')
        else:
            print(f'Report for a forum post or an issue: {path}\nNames, addresses and serial numbers are removed as far as they are recognised. Please read it before you post it.')
    return 0


def entry():
    try:
        code = main()
        sys.stdout.flush()
        return code
    except OSError as e:
        if e.errno not in (errno.EPIPE, errno.EINVAL):      # Windows says EINVAL
            raise
        # "| head": the reader has gone, and a report has been written before the first line of ours
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


if __name__ == '__main__':
    sys.exit(entry())
