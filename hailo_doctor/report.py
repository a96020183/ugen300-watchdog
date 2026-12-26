"""Turn a diagnosis into text for people, and clean collected text so that it can be posted."""
import getpass
import os
import re
import socket
import textwrap

_KIND = {'fault': 'Most likely cause', 'known': 'Known problem', 'limit': 'This is how the product works', 'harmless': 'Harmless'}


_ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]')
# Words that a report needs. An account or a host with such a name is only removed from paths and prompts.
_COMMON = set('root user admin home test dev python linux windows ubuntu debian raspberry raspberrypi orangepi radxa rock jetson tegra nvidia asus docker frigate homeassistant '
              'proxmox pve localhost runner hailo hailo8 hailo8l hailo10h model camera error driver kernel'.split())
_SECRET = r'(?:pass(?:word|wd|phrase|code)?|pwd|psk|secret|(?:secret|private|access|api|auth)[_-]?(?:access[_-]?)?key(?:[_-]?id)?|token)'
_VALUE = r'(?:"[^"\n]*"|\'[^\'\n]*\'|[^\s"\'&,;)]+)'


def _me():
    out = set()
    for fn in (getpass.getuser, socket.gethostname, lambda: socket.gethostname().split('.')[0], lambda: os.path.basename(os.path.expanduser('~')), lambda: os.environ.get('SUDO_USER')):
        try:
            out.add(fn())
        except Exception:
            pass
    return {x for x in out if x and (len(x) > 2 or not x.isascii())}


def _ip(m):
    """Four numbers can also be a version: opencv-python 4.10.0.84, driver version 5.3.2.0."""
    before = m.string[max(0, m.start() - 40):m.start()]
    return m.group(0) if re.search(r'(?:version\W{0,3}|==|[\w-]*(?:python|headless|driver)[\w-]*\s+|\bv|server |compiled for |\(\d )$', before, re.I) else '<ip>'


def _secret(m):
    """A plain number after "token" or "pass" is a count, and a path after PWD= is a folder."""
    key, value = m.group(2).lower(), m.group(3)
    return m.group(0) if value[0] == '/' or key in ('token', 'pass') and re.fullmatch(r'[\d.]+', value) else m.group(1) + '<removed>'


def redact(text, names=None):
    """Remove user and host names, addresses, serial numbers and passwords, as far as they can be recognised."""
    text = _ANSI.sub('', text)
    text = re.sub(r'(?i)(rtsps?://)[^\s"\']+@', r'\1<login>@', text)        # a camera password holds any character; this comes before the e-mail rule
    text = re.sub(r'(\w://)[^/\s"\']+@', r'\1<login>@', text)
    text = re.sub(r'\bgit@[\w.-]+:\S+', '<git remote>', text)
    text = re.sub(r'(?s)(-----BEGIN [A-Z ]*PRIVATE KEY-----).*?(-----END|\Z)', r'\1 <removed> \2', text)
    text = re.sub(r'(?i)((?:hooks\.slack\.com/services|discord(?:app)?\.com/api/webhooks)/)\S+', r'\1<removed>', text)
    text = re.sub(r'(?<![\w:\\])(\\\\+)(?=[A-Za-z0-9])[\w.-]+(?=\\)', r'\1<host>', text)                       # \\server\share
    for n in sorted((x for x in (_me() if names is None else names) if x.lower() not in _COMMON), key=len, reverse=True):
        text = re.sub(r'(?<![\w-])' + re.escape(n) + r'(?![\w-])', '<me>', text, flags=re.I)
    text = re.sub(r'(?i)([/\\]Users\\+)(?:[^/\\:"\'\n]+(?=\\)|[^/\\\s:"\']+)', r'\1<me>', text)      # a Windows name may hold a space; Python prints \\ twice
    text = re.sub(r'(?i)(/home/|/Users/|(?:/run)?/media/)[^/\\\s:"\']+', r'\1<me>', text)
    text = re.sub(r'\b[\w.-]+@[\w-]+(?=[:~ ])(?=[^\n]{0,200}[$#])', '<me>@<host>', text)
    text = re.sub(r'\b[\w.+-]+@[\w-]+\.[\w.]+\b', '<email>', text)
    text = re.sub(r'(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b', '<mac>', text)
    text = re.sub(r'(?i)(?<![\w:])(?=[0-9a-f:]*\d)(?:(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}|(?:[0-9a-f]{1,4}:){1,6}(?::[0-9a-f]{1,4}){1,6})(?![\w:])', '<ip>', text)
    text = re.sub(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d|-microsoft)', _ip, text)
    text = re.sub(r'(?i)((?:(?<![a-z])serial(?:[ _-]?(?:number|no))?|\bs/n|\bsoc[ _]id|\bult id|unit level tracking id)["\']?[ \t]*[:=|][ \t]*["\']?)[^\s"\',)|]+', r'\1<removed>', text)
    text = re.sub(r'(/by-id/)[^\s"\']+', r'\1<removed>', text)
    text = re.sub(r'(?i)(\b(?:lat|lon|lng|latitude|longitude)["\']?\s*[=:]\s*)-?\d+\.\d{3,}', r'\1<removed>', text)
    text = re.sub(r'(\biSerial\s+\d+\s+)\S+', r'\1<removed>', text)
    text = re.sub(r'(?i)(USB\\+VID_\w+&PID_\w+(?:&\w+)*\\+)[^\s|"\']+', r'\1<removed>', text)
    text = re.sub(r'(?i)(\bE?SSID["\']?\s*[=:]\s*)' + _VALUE, r'\1<removed>', text)
    text = re.sub(r'(?i)(\bAuthorization["\']?\s*[=:]\s*["\']?(?:Bearer|Basic|Token)\s+|\bBearer\s+)[\w.~+/=-]{8,}', r'\1<removed>', text)
    text = re.sub(r'(?i)((?<!first )(?<![a-z])(?:[\w-]*[_-])?(' + _SECRET + r')["\']?[ \t]*[=:][ \t]*)(' + _VALUE + ')', _secret, text)       # KEY=value, key: value
    text = re.sub(r'(?i)(--?(?:[\w-]*[_-])?' + _SECRET + r'["\']?,?[ \t]+)' + _VALUE, r'\1<removed>', text)                               # --key value, '--key', 'value'
    text = re.sub(r'(?i)(\bwifi connect\s+)\S+(\s+password\s+)' + _VALUE, r'\1<removed>\2<removed>', text)
    text = re.sub(r'(\s-u\s+[^\s:"\']+:)[^\s"\']+', r'\1<removed>', text)                                                                  # curl -u name:password
    text = re.sub(r'\beyJ[\w-]{10,}\.[\w-]+(?:\.[\w-]+)?', '<token>', text)
    return re.sub(r'\b(?:hf_|sk-|gh[pousr]_|github_pat_|glpat-|xox[abprs]-|AIza|AKIA|ASIA|dckr_pat_|pypi-)[\w-]{10,}', '<token>', text)


def redact_all(x):
    """The same for every string in a JSON-like object. Cleaning the finished JSON would miss escaped text."""
    if isinstance(x, dict):
        return {k: redact_all(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [redact_all(v) for v in x]
    return redact(x) if isinstance(x, str) else x


def _wrap(text, indent):
    return textwrap.fill(text, 100, initial_indent=indent, subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)


def _steps(steps):
    out, n = [], 0
    for s in steps:
        if s.kind == 'note':
            out.append(_wrap(s.text, '     '))
        else:
            out.append(f'     $ {s.text}' + ('      <- changes the system' if s.kind == 'change' else ''))
    return out


def markdown(text, version):
    """Collected text as a post for a forum or an issue."""
    return ('**What I wanted to do:**\n\n**What happened instead:**\n\n**What changed before it stopped working:**\n\n'
            f'<!-- Please read the block below before you post it. -->\n````text\n{text}\n\ncollected with hailo-doctor {version}\n````\n')


def as_text(d, healthy=False, failed=False):
    f, out = d.facts, []
    known = [('chip', f.chip), ('driver', f.driver), ('HailoRT', f.library), ('firmware', f.firmware), ('kernel', f.kernel)]
    line = ', '.join(f'{k} {v}' for k, v in known if v)
    if line:
        out += ['Found: ' + line, '']
    if healthy and failed:
        out += ['The installation is fine: the chip answers, and its driver, library and firmware fit together.',
                'So look at the program, the model file or the input first. The output of your command is in the report.', '']
    elif healthy:
        out += ['No problem found: the chip answers, and its driver, library and firmware fit together.', '']
    if d.best:
        for i, x in enumerate(d.findings[:3]):
            out += [(_KIND[x.kind] if i == 0 else 'Also possible') + ': ' + x.title, _wrap(x.why, '  ')]
            if i == 0:
                out += ['  Seen in:'] + ['     ' + e for e in x.evidence] if x.evidence else []
            out += ['  What to do:'] + _steps(x.steps) + (['  Source: ' + '  '.join(x.sources[:3])] if x.sources else []) + ['']
    elif healthy:
        pass
    elif d.about_compiler:
        out += ['This looks like a question about compiling a model. This tool only covers installing and running.',
                'Better places: https://github.com/hailo-ai/hailo_model_zoo and the Dataflow Compiler guide.', '']
    else:
        out += ['I do not know the cause. There is not enough in this text to say.', '']
    for x in ([] if d.best else d.hints[:2]):
        out += ['Worth checking: ' + x.title, _wrap(x.why, '  ')] + _steps(x.steps) + ['']
    if d.codes:
        out += ['Status codes in the text:'] + [f'  {n} {name}: {meaning}' for n, name, meaning in d.codes] + ['']
    if d.missing and not healthy:
        out += ['The output of these commands would help:'] + ['     $ ' + c for c in d.missing] + ['']
    return '\n'.join(out).rstrip() + '\n'
