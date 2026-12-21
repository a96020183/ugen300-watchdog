"""Turn a diagnosis into text for people, and clean collected text so that it can be posted."""
import getpass
import os
import re
import socket
import textwrap

_KIND = {'fault': 'Most likely cause', 'known': 'Known problem', 'limit': 'This is how the product works', 'harmless': 'Harmless'}


def _me():
    out = set()
    for fn in (getpass.getuser, socket.gethostname, lambda: os.path.basename(os.path.expanduser('~'))):
        try:
            out.add(fn())
        except Exception:
            pass
    return {x for x in out if x and len(x) > 2 and x.lower() not in ('root', 'user', 'admin', 'hailo', 'raspberrypi', 'runner', 'ubuntu', 'debian', 'home')}


def redact(text, names=None):
    """Remove user and host names, addresses, serial numbers and tokens."""
    for n in sorted(_me() if names is None else names, key=len, reverse=True):
        text = re.sub(r'(?<![\w-])' + re.escape(n) + r'(?![\w-])', '<me>', text, flags=re.I)
    text = re.sub(r'(/home/|/Users/|\\Users\\)[^/\\\s:"\']+', r'\1<me>', text)
    text = re.sub(r'\b[\w.-]+@[\w-]+(?=[:~ ])(?=[^\n]{0,40}[$#])', '<me>@<host>', text)
    text = re.sub(r'\b[\w.+-]+@[\w-]+\.[\w.]+\b', '<email>', text)
    text = re.sub(r'\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b', '<mac>', text, flags=re.I)
    text = re.sub(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.-])', '<ip>', text)
    text = re.sub(r'((?:serial(?: number)?|soc[ _]id|unit level tracking id|part number)\s*[:=]\s*)\S+', r'\1<removed>', text, flags=re.I)
    text = re.sub(r'(USB\\VID_\w+&PID_\w+\\)[^\s|]+', r'\1<removed>', text)
    text = re.sub(r'(\w://)[^/\s@"\']+@', r'\1<login>@', text)         # rtsp://user:password@camera
    text = re.sub(r'(?i)((?:password|passwd|token|api[_-]?key|secret)["\']?\s*[=:]\s*["\']?|--?(?:password|passwd|token|api[_-]?key|secret)\s+)[^\s"\'&]+', r'\1<removed>', text)
    return re.sub(r'\b(?:hf_|sk-|ghp_|github_pat_)[\w-]{10,}', '<token>', text)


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
