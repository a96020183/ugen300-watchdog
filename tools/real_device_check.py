"""Check this package on a real Hailo-10H with any HEF you have. Input is random bytes; only plumbing is checked.

    python tools/real_device_check.py --hef yolox_tiny.hef              # calls + kills, about a minute
    python tools/real_device_check.py --hef yolox_tiny.hef --replug 3   # then asks you to pull the stick 3 times
    python tools/real_device_check.py --hef yolox_tiny.hef --from-cpu   # start with the stick unplugged, then plug it in

Writes real_device_check.json. Please attach it to an issue if you run this on hardware the README does not list."""
import argparse
import json
import platform
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ugen300_watchdog import ChipProcess, Supervisor, __version__, read_thermal  # noqa: E402


class OnChip:
    def __init__(self, hef):
        import hailo_platform as hp
        import numpy as np
        self.np, self.version = np, str(getattr(hp, '__version__', 'unknown'))
        self.vdevice = hp.VDevice(hp.VDevice.create_params())
        self.model = self.vdevice.create_infer_model(hef)
        self.model.input().set_format_type(hp.FormatType.UINT8)
        for out in self.model.outputs:
            out.set_format_type(hp.FormatType.FLOAT32)
        self.ctx = self.model.configure()
        self.configured = self.ctx.__enter__()
        self.frame = np.random.default_rng(0).integers(0, 256, self.model.input().shape, dtype=np.uint8)

    def info(self):
        return {'hailort': self.version}

    def once(self):
        out = {o.name: self.np.empty(o.shape, dtype=self.np.float32) for o in self.model.outputs}
        b = self.configured.create_bindings(output_buffers=out)
        b.input().set_buffer(self.frame)
        self.configured.run([b], 5000)
        return 'chip'

    def burst(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.once()
        return 'chip'

    def too_long(self):
        return self.burst(60)

    def thermal(self):
        return read_thermal(self.vdevice)

    def release(self):
        self.ctx.__exit__(None, None, None)
        self.vdevice.release()


def build(hef):
    return OnChip(hef)


class Spare:
    def once(self):
        return 'cpu'

    def burst(self, seconds):
        return 'cpu'

    def too_long(self):
        return 'cpu'


def wait_back(sup, old, limit_s):
    t0 = time.monotonic()
    while sup.primary_failed or sup.primary is old:
        if time.monotonic() - t0 > limit_s or sup.gave_up:
            return None
        time.sleep(0.1)
    return round(time.monotonic() - t0, 1)


def from_cpu(make, limit_s):
    """The app starts while the stick is not plugged in."""
    t0 = time.monotonic()
    sup = Supervisor(None, Spare, remake=make, retry_s=2, max_restarts=10 ** 6, wedged_retry_s=2)
    sup._loader.join(10)
    r = {'package': __version__, 'platform': platform.platform(), 'python': platform.python_version(),
         'first_answer_by': sup.call('once'), 'first_answer_s': round(time.monotonic() - t0, 2), 'lost': 0, 'calls': 0}
    print('>>> plug the stick in now' if sup.primary_failed else 'the chip was already there', flush=True)
    while time.monotonic() - t0 < limit_s and sup.primary_failed:
        r['calls'] += 1
        try:
            sup.call('once')
        except Exception:
            r['lost'] += 1
        time.sleep(0.05)
    r['chip_up'] = not sup.primary_failed
    r['passed'] = r['first_answer_by'] == 'cpu' and r['lost'] == 0 and r['chip_up'] and sup.call('once') == 'chip'
    sup.release()
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hef', required=True)
    ap.add_argument('--calls', type=int, default=200)
    ap.add_argument('--kills', type=int, default=5)
    ap.add_argument('--late', type=int, default=2, help='calls that run past their time limit')
    ap.add_argument('--replug', type=int, default=0)
    ap.add_argument('--from-cpu', action='store_true', help='only check that the app starts without the stick')
    ap.add_argument('--limit-s', type=float, default=120)
    ap.add_argument('--out', default='real_device_check.json')
    a = ap.parse_args()
    hef = str(Path(a.hef).resolve())
    make = lambda: ChipProcess('real_device_check:build', {'hef': hef}, budgets={'once': 8, 'burst': 10, 'too_long': 3}, start_budget_s=60)  # noqa: E731
    if a.from_cpu:
        r = from_cpu(make, a.limit_s)
        Path(a.out).write_text(json.dumps(r, indent=2), encoding='utf-8')
        print(r)
        print('PASSED' if r['passed'] else 'NOT PASSED', '->', a.out)
        return 0 if r['passed'] else 1
    sup = Supervisor(make(), Spare, remake=make, retry_s=2, max_restarts=10 ** 6, wedged_retry_s=5)
    sup._loader.join(10)
    r = {'package': __version__, 'platform': platform.platform(), 'python': platform.python_version(),
         'hailort': sup.primary.info.get('hailort'), 'hef': Path(hef).name, 'first_open_s': sup.primary.info['start_s'],
         'kills': [], 'late': [], 'replugs': []}
    try:
        t0 = time.monotonic()
        got = [sup.call('once') for _ in range(a.calls)]
        r['calls'] = {'n': a.calls, 'on_chip': got.count('chip'), 'mean_ms': round((time.monotonic() - t0) / max(a.calls, 1) * 1000, 1)}
        r['thermal'], r['thermal_s'] = None, []
        for _ in range(5):          # how long one reading keeps the chip from its next call
            t0 = time.monotonic()
            r['thermal'] = sup.primary.thermal()
            r['thermal_s'].append(round(time.monotonic() - t0, 3))
        print(r['calls'], r['thermal'], r['thermal_s'], flush=True)
        for i in range(a.kills):
            old = sup.primary
            threading.Timer(0.5, old.proc.kill).start()
            t0 = time.monotonic()
            by = sup.call('burst', 2.0)
            one = {'answered_by': by, 'answer_s': round(time.monotonic() - t0, 2), 'back_s': wait_back(sup, old, a.limit_s)}
            one['ok'] = by == 'cpu' and one['back_s'] is not None and sup.call('once') == 'chip'
            r['kills'].append(one)
            print('kill', i + 1, one, flush=True)
            if one['back_s'] is None:
                break
        for i in range(a.late if all(k['ok'] for k in r['kills']) else 0):
            old, t0 = sup.primary, time.monotonic()
            by = sup.call('too_long')
            one = {'limit_s': 3, 'answered_by': by, 'answer_s': round(time.monotonic() - t0, 2), 'back_s': wait_back(sup, old, a.limit_s)}
            one['ok'] = by == 'cpu' and one['answer_s'] < 6 and one['back_s'] is not None and sup.call('once') == 'chip'
            r['late'].append(one)
            print('late', i + 1, one, flush=True)
            if one['back_s'] is None:
                break
        for i in range(a.replug if all(k['ok'] for k in r['kills'] + r['late']) else 0):
            old, lost, n = sup.primary, 0, 0
            print(f'>>> {i + 1}/{a.replug}: pull the stick now, wait 5 s, plug it back in', flush=True)
            end = time.monotonic() + a.limit_s
            while time.monotonic() < end and (sup.primary is old or sup.primary_failed):
                n += 1
                try:
                    sup.call('once')
                except Exception:
                    lost += 1
                time.sleep(0.05)
            one = {'calls': n, 'lost': lost, 'back': sup.primary is not old and not sup.primary_failed, 'wedged_seen': sup.wedged}
            one['ok'] = one['back'] and lost == 0 and sup.call('once') == 'chip'
            r['replugs'].append(one)
            print('replug', i + 1, one, flush=True)
    finally:
        r['health'] = sup.health()
        r['passed'] = (r.get('calls', {}).get('on_chip') == a.calls and len(r['kills']) == a.kills and len(r['late']) == a.late and len(r['replugs']) == a.replug
                       and all(x['ok'] for x in r['kills'] + r['late'] + r['replugs']))
        sup.release()
        Path(a.out).write_text(json.dumps(r, indent=2), encoding='utf-8')
        print('PASSED' if r['passed'] else 'NOT PASSED', '->', a.out)
    return 0 if r['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
