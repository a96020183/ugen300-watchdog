"""The failure the watchdog was made for: a language model that stops in the middle of an answer.
Kills the child process while the chip generates, and lets some generations run past their time limit.

    python tools/llm_check.py --hef Qwen2-1.5B-Instruct.hef         # Hailo-10H only, a few minutes"""
import argparse
import json
import platform
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ugen300_watchdog import ChipProcess, Supervisor, __version__, read_thermal  # noqa: E402

ASK = [{'role': 'user', 'content': 'Write a long story about a lighthouse keeper and a storm.'}]


class OnChip:
    def __init__(self, hef):
        import hailo_platform as hp
        from hailo_platform.genai import LLM
        self.version = str(getattr(hp, '__version__', 'unknown'))
        self.vdevice = hp.VDevice(hp.VDevice.create_params())
        self.llm = LLM(self.vdevice, hef)

    def info(self):
        return {'hailort': self.version}

    def say(self, tokens):
        self.llm.clear_context()
        t0 = time.monotonic()
        text = self.llm.generate_all(prompt=ASK, max_generated_tokens=tokens)
        return {'by': 'chip', 'chars': len(text), 's': round(time.monotonic() - t0, 2)}

    def too_long(self, tokens):
        return self.say(tokens)

    def thermal(self):
        return read_thermal(self.vdevice)

    def release(self):
        self.llm.release()
        self.vdevice.release()


def build(hef):
    return OnChip(hef)


class Spare:
    def say(self, tokens):
        return {'by': 'cpu'}

    def too_long(self, tokens):
        return {'by': 'cpu'}


def back(sup, old, limit_s):
    t0 = time.monotonic()
    while sup.primary_failed or sup.primary is old:
        if time.monotonic() - t0 > limit_s or sup.gave_up:
            return None
        time.sleep(0.1)
    return round(time.monotonic() - t0, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hef', required=True)
    ap.add_argument('--kills', type=int, default=10)
    ap.add_argument('--late', type=int, default=3)
    ap.add_argument('--out', default='llm_check.json')
    a = ap.parse_args()
    make = lambda: ChipProcess('llm_check:build', {'hef': str(Path(a.hef).resolve())}, budgets={'say': 60, 'too_long': 3}, start_budget_s=240)  # noqa: E731
    r = {'package': __version__, 'platform': platform.platform(), 'python': platform.python_version(), 'hef': Path(a.hef).name, 'normal': [], 'kills': [], 'late': []}
    sup = None
    try:
        sup = Supervisor(make(), Spare, remake=make, retry_s=2, max_restarts=10 ** 6, wedged_retry_s=5)
        r['hailort'], r['first_open_s'] = sup.primary.info.get('hailort'), sup.primary.info['start_s']
        sup._loader.join(10)
        for _ in range(3):
            r['normal'].append(sup.call('say', 64))
        r['thermal'] = sup.primary.thermal()
        print(r['normal'], r['thermal'], flush=True)
        for kind, n in (('kills', a.kills), ('late', a.late)):
            for i in range(n):
                old, t0, lost = sup.primary, time.monotonic(), False
                if kind == 'kills':
                    threading.Timer(1.5, old.proc.kill).start()
                try:
                    got = sup.call('say', 400) if kind == 'kills' else sup.call('too_long', 400)
                except Exception as e:
                    got, lost = {'by': repr(e)[:200]}, True
                one = {'answered_by': got['by'], 'answer_s': round(time.monotonic() - t0, 2), 'lost': lost, 'back_s': back(sup, old, 300)}
                one['ok'] = got['by'] == 'cpu' and one['back_s'] is not None and sup.call('say', 16)['by'] == 'chip'
                r[kind].append(one)
                print(kind, i + 1, one, flush=True)
                Path(a.out).write_text(json.dumps(r, indent=2, default=str), encoding='utf-8')
                if one['back_s'] is None:
                    break
    except Exception as e:
        r['stopped'] = repr(e)[:800]
        print('stopped:', r['stopped'], flush=True)
    finally:
        r['passed'] = 'stopped' not in r and len(r['kills']) == a.kills and len(r['late']) == a.late and all(x['ok'] for x in r['kills'] + r['late'])
        if sup:
            r['health'] = sup.health()
            sup.release()
        Path(a.out).write_text(json.dumps(r, indent=2, default=str), encoding='utf-8')
        print('PASSED' if r['passed'] else 'NOT PASSED', '->', Path(a.out).name)
    return 0 if r['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
