"""Turn a diagnosis into text for people, and clean collected text so that it can be posted."""
import getpass
import os
import re
import socket
import textwrap

from .base import STATED

_KIND = {'fault': 'What the output says', 'known': 'Known problem', 'limit': 'This is how the product works', 'harmless': 'Harmless'}
_GUESS = 'This is a guess. Confirm it before you change anything.'
_ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]')
# Words that a report needs. An account or a host with such a name is only removed from paths and prompts.
_COMMON = set('root user admin home test dev python linux windows ubuntu debian raspberry raspberrypi orangepi radxa rock jetson tegra nvidia asus docker frigate homeassistant '
              'proxmox pve localhost runner hailo hailo8 hailo8l hailo10h model camera error driver kernel'.split())
# Long words count anywhere in a name (dbpassword, rtspPassword). Short ones only as a word of their own (user-pw, camPwd), or "bypass" and "compass" would match.
_LONG = r'[\w-]{0,60}?(?:password|passwd|passphrase|passcode|passwort|secret(?!s)|(?:secret|private|access|api|auth)[_-]?(?:access[_-]?)?key(?:[_-]?id)?|auth[_-]?token|credentials?|loginpas)\d*'
_SHORT = r'(?:(?:[\w-]{0,60}[_-])?|(?-i:[\w-]{0,60}?[a-z0-9](?=[A-Z])))(?:pass?|pwd?|psk|token)'
_SECRET = r'(?<![A-Za-z0-9])(' + _LONG + '|' + _SHORT + ')'
_VALUE = r'(?!<removed>)(?:"[^"\n]*"|\'[^\'\n]*\'|[^\s"\']+)'       # up to the next space: a password may hold , ; ) and &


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
    before, first = m.string[max(0, m.start() - 40):m.start()], int(m.group(0).split('.')[0])
    if re.search(r'(?:version\W{0,3}|==|\bv|compiled for |\(\d )$', before, re.I):
        return m.group(0)
    named = re.search(r'(?:hailo\w*|opencv|python|headless|driver)[\w-]*(?: driver)?(?:\s+|: ?|\(|=)$', before, re.I)
    return m.group(0) if named and first < 100 and first not in (10, 127) and m.string[m.end():m.end() + 1] != ':' else '<ip>'


def _secret(m):
    """A plain number after "token" or "pass" is a count, and a path after PWD= is a folder."""
    key, value = m.group(2).lower(), m.group(3).rstrip(',;)')
    if value[:1] == '/' or value in ('None', 'null') or key.endswith(('token', 'pass')) and re.fullmatch(r'[\d.]{0,7}', value):
        return m.group(0)
    return m.group(1) + '<removed>'


def _short_options(m):
    """-p and -P hold a password for these programs. For most others they are a port."""
    return m.group(1) + re.sub(r'(\s-[pP][ =]?)(?=\S)' + _VALUE, r'\1<removed>', m.group(2))


def redact(text, names=None):
    """Remove user and host names, addresses, serial numbers and passwords, as far as they can be recognised."""
    text = _ANSI.sub('', text)
    text = re.sub(r'(?i)(rtsps?://)[^\s"\']{1,300}@', r'\1<login>@', text)        # a camera password holds any character; this comes before the e-mail rule
    text = re.sub(r'(\w://)[^/\s"\']+@', r'\1<login>@', text)
    text = re.sub(r'\bgit@[\w.-]+:\S+', '<git remote>', text)
    text = re.sub(r'(?s)(-----BEGIN [A-Z ]*PRIVATE KEY-----).*?(-----END|\Z)', r'\1 <removed> \2', text)
    text = re.sub(r'(?i)((?:hooks\.slack\.com/services|discord(?:app)?\.com/api/webhooks)/)\S+', r'\1<removed>', text)
    text = re.sub(r'(?<![\w:\\])(\\\\+)(?=[A-Za-z0-9])[\w.-]+(?=\\)', r'\1<host>', text)                       # \\server\share
    mine = [x for x in (_me() if names is None else names) if x.lower() not in _COMMON]
    for n in sorted(mine, key=len, reverse=True):
        text = re.sub(r'(?<![^\W_])' + re.escape(n) + r'(?![^\W_])', '<me>', text, flags=re.I)
        if not n.isascii():         # JSON writes 王 as \u738b, the repr() of bytes as \xe7\x8e\x8b
            text = re.sub(re.escape(repr(n.encode())[2:-1]), '<me>', text, flags=re.I)
            text = re.sub(r'\\?'.join(re.escape(x) for x in re.findall(r'\\u[0-9a-f]{4}|.', n.encode('ascii', 'backslashreplace').decode())), '<me>', text, flags=re.I)
    text = re.sub(r'(?i)(\\Users\\+|\\Documents and Settings\\+)[^/\\:"\'\n<>|]{1,60}(?=[\\"\'>])', r'\1<me>', text)
    text = re.sub(r'(?i)([/\\]Users\\+)(?!<me>)(?:(?:\\{1,2}u[0-9a-f]{4}|[^/\\:"\'\n])+(?=\\)|[^/\\\s:"\']+)', r'\1<me>', text)      # a Windows name may hold a space; Python prints \\ twice
    text = re.sub(r'(?i)((["\'])(?:/home|/Users)/)[^/"\'\n]{1,60}(?=/|\2)', r'\1<me>', text)
    text = re.sub(r'(?i)(\\home\\+)[^/\\\s:"\']+', r'\1<me>', text)
    text = re.sub(r'(?i)((?:\b[a-z]:|/mnt/[a-z]|(?<![\w/]))/Users/)[^/\\:"\'\n]{1,60}(?=/)', r'\1<me>', text)
    text = re.sub(r'(?i)(/home/|/Users/|(?<!\w)(?:/run)?/media/)(?:\\{1,2}u[0-9a-f]{4}|\\{1,2}x[0-9a-f]{2}|\\ |[^/\\\s:"\'])+', r'\1<me>', text)
    text = re.sub(r'\b[\w.-]{1,64}@[\w-]{1,64}(?=[:~ ])(?=[^\n]{0,200}[$#%>])', '<me>@<host>', text)
    text = re.sub('\\b\\w{1,64}\u327f[\\w.-]+', '<me>@<host>', text)        # the prompt of Kali Linux
    text = re.sub(r'(?m)^((?:[A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d|\d{4}-\d\d-\d\dT[\d:.+-]+) )[\w.-]+(?= [\w./-]+(?:\[\d+\])?:)', r'\1<host>', text)      # a line of the system log
    text = re.sub(r'(\bLinux )(?!kernel\b)[\w.-]+(?= \d+\.\d+\.\d+\S* #)', r'\1<host>', text)                             # uname -a
    text = re.sub(r'(?i)([?&]user(?:name)?=)[^\s"\'&]+', r'\1<me>', text)
    text = re.sub(r'(?im)((?<![?&])\b(?:USER|LOGNAME|SUDO_USER|USERNAME|HOSTNAME|COMPUTERNAME|USERDOMAIN)["\']?[=:][ \t]*)(?!root\b)' + _VALUE + r'(?: [A-Z]\w+$)?', r'\1<me>', text)
    text = re.sub(r'(\b[ug]id=\d+|\bgroups=\d+)\((?!root|sudo|video|render|docker|plugdev|dialout|adm|users)[\w.-]+\)', r'\1(<me>)', text)
    text = re.sub(r'[\w.-]{1,64}( : TTY=)', r'<me>\1', text)
    text = re.sub(r'(?im)((?:^Author:|\buser\.name[= ]|\bHost Name:|\bRegistered Owner:|\bHOMEPATH=|\bUSERPROFILE=)[ \t]*)[^\n<]+', r'\1<me> ', text)
    text = re.sub(r'(?m)^([-dlcbs][-rwxsStT]{9}[.+@]? +\d+ )(?!root )[\w.-]+ +[\w.-]+(?= +[\d.,]+[KMG]? )', r'\1<me> <me>', text)       # ls -l
    text = re.sub(r'(?i)\b[\w.+-]{1,64}%40[\w-]{1,64}\.[\w.]{2,}', '<email>', text)
    text = re.sub(r'\b[\w.+-]{1,64}@[\w-]{1,64}(?:\.[\w-]{1,64}){0,6}\.[^\W\d_]{2,}\b', '<email>', text)       # the last part has no digit: hailo-apps@v25.7.0 is a version
    text = re.sub(r'(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b', '<mac>', text)
    text = re.sub(r'(?i)(?<![\w:])(?=[0-9a-f:]*\d)(?:(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}|(?:[0-9a-f]{1,4}:){1,6}(?::[0-9a-f]{1,4}){1,6})(?![\w:])', '<ip>', text)
    text = re.sub(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d|-microsoft)', _ip, text)
    text = re.sub(r'(?i)((?:(?<![a-z])serial(?:[ _-]?(?:number|no|short))?|\bs/n|\bsoc[ _]id|\bult id|unit level tracking id)[}"\']{0,2}[ \t]*[:=|]{1,2}[ \t]*["\']?)[^\s"\',)|]+', r'\1<removed>', text)
    text = re.sub(r'(?i)(\bserial ?number[ \t\r]*(?:is |\n)?[ \t]*)(?=[A-Z0-9-]*\d)[A-Z0-9-]{6,}\b', r'\1<removed>', text)
    text = re.sub(r'(/by-id/)[^\s"\']+', r'\1<removed>', text)
    text = re.sub(r'(?i)(\b(?:lat|lon|lng|latitude|longitude)["\']?\s*[=:]\s*)-?\d+\.\d{3,}(?!\d|\s*(?:[mu\u00b5]?s|fps|%)\b)', r'\1<removed>', text)       # "lat: 12.345 ms" is a latency
    text = re.sub(r'(\biSerial\s+\d+\s+)[^\n]+', r'\1<removed>', text)
    text = re.sub(r'(?i)(USB\\+VID_\w+&PID_\w+(?:&\w+)*\\+)[^\s|"\']+', r'\1<removed>', text)
    text = re.sub(r'(?i)(\bE?SSID["\']?\s*[=:]\s*)(?:"[^"\n]*"|\'[^\'\n]*\'|[^\n,;]+)', r'\1<removed>', text)
    text = re.sub(r'(?i)(\bwlan connect\b[^\n]*?\b(?:name|ssid)=)' + _VALUE, r'\1<removed>', text)
    text = re.sub(r'(?i)(\bmachine[ -]id["\']?[:= ]+)[0-9a-f]{32}\b', r'\1<removed>', text)
    text = re.sub(r'(?i)(\benx|\bwlx|\bmac[: ]+)[0-9a-f]{12}\b', r'\1<mac>', text)
    text = re.sub(r'\bip-\d+-\d+-\d+-\d+\b', '<ip>', text)
    text = re.sub(r'(rtmps?://[^\s/]+/[\w-]+/)[^\s"\']+', r'\1<removed>', text)
    text = re.sub(r'(?i)(\bAuthorization["\']?\s*[=:]\s*["\']?(?:Bearer|Basic|Token)\s+|\bBearer\s+)[\w.~+/=-]{8,}', r'\1<removed>', text)
    text = re.sub(r'(?i)(["\'])(--?' + _SECRET + r'=)[^"\'\n]*\1', r'\1\2<removed>\1', text)                                          # '--password=two words'
    text = re.sub(r'(?i)([?&]' + _SECRET + r'=)[^\s"\'&]+', r'\1<removed>', text)
    text = re.sub(r'(?i)([?&](?:sig|signature|x-amz-[\w-]+|key|auth|code)=)[^\s"\'&]+', r'\1<removed>', text)                               # in the address of a web page
    text = re.sub(r'(\bbot)\d{6,12}:[\w-]{30,}', r'\1<token>', text)                                                                     # Telegram
    text = re.sub(r'(?i)((?:Set-)?\bCookie["\']?[:=][ \t]*)[^\n]+', r'\1<removed>', text)
    text = re.sub(r'(?i)((?:\u5bc6[\u78bc\u7801]|\u53e3\u4ee4|kennwort|contrase\u00f1a|mot de passe|\u043f\u0430\u0440\u043e\u043b\u044c)[ \t]*[:=\uff1a][ \t]*)' + _VALUE, r'\1<removed>', text)
    text = re.sub(r'(\bwpa_passphrase[ \t]+)' + _VALUE + r'[ \t]+' + _VALUE, r'\1<removed> <removed>', text)
    text = re.sub(r'(\b(?:docker login|podman login|sshpass|mosquitto_\w+|mysql\w*)\b)([^\n]*)', _short_options, text)
    text = re.sub(r'(?i)((?<!first )(?!(?-i:PASS: ))' + _SECRET + r'["\']?[ \t]*[=:\uff1a][ \t]*)(' + _VALUE + ')', _secret, text)              # KEY=value, key: value
    text = re.sub(r'(?i)((?<![\w-])--?' + _SECRET + r'["\']?,?[ \t]+)(' + _VALUE + ')', _secret, text)                                    # --key value, '--key', 'value'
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
    fence = '`' * max(4, 1 + max((len(x) for x in re.findall('`+', text)), default=0))      # the output may hold such marks itself
    return ('**What I wanted to do:**\n\n**What happened instead:**\n\n**What changed before it stopped working:**\n\n'
            f'<!-- Please read the block below before you post it. -->\n{fence}text\n{text}\n\ncollected with hailo-doctor {version}\n{fence}\n')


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
    if d.best and not d.sure:
        out += ['I do not know the cause. This looks similar to other reports, so check it first:', '']
    if d.best:
        for i, x in enumerate(d.findings[:3]):
            sure = x.score >= STATED
            out += [(('Also: ' if i else _KIND[x.kind] + ': ') if sure else 'Worth checking: ') + x.title, _wrap(x.why + ('' if sure or i else ' ' + _GUESS), '  ')]
            if i == 0:
                out += ['  Based on:'] + ['     ' + e for e in x.evidence] if x.evidence else []
            out += ['  What to do:'] + _steps(x.steps) + (['  Source: ' + '  '.join(x.sources[:3])] if x.sources else []) + ['']
    elif healthy:
        pass
    elif d.about_compiler:
        out += ['This looks like a question about compiling a model. This tool only covers installing and running.',
                'Better places: https://github.com/hailo-ai/hailo_model_zoo and the Dataflow Compiler guide.', '']
    else:
        out += ['I do not know the cause. There is not enough in this text to say.', '']
    for x in ([] if d.best else d.hints[:2]):
        out += [('Not the cause: ' if x.kind == 'harmless' else 'Worth checking: ') + x.title, _wrap(x.why, '  ')] + _steps(x.steps) + ['']
    if d.codes:
        out += ['Status codes in the text:'] + [f'  {n} {name}: {meaning}' for n, name, meaning in d.codes] + ['']
    if d.missing and not healthy:
        out += ['The output of these commands would help:'] + ['     $ ' + c for c in d.missing] + ['']
    return '\n'.join(out).rstrip() + '\n'
