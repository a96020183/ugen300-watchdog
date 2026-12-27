"""Does reading the temperature drop the USB connection? The same model runs all the time, only the way of reading changes:
    reopen   opens the physical device for every reading (what read_thermal does)
    keep     opens it once and keeps it
Six parts of 5 minutes in the order A B B A A B, one reading every half second. Takes 30 minutes, or 60 if one round is not enough.

    python tools/thermal_ab.py --hef yolox_tiny.hef

How to read the result (written down before the first run):
    reopen drops 5 times or more, keep never    opening the device again is the cause
    reopen drops 1 to 4 times, keep never       not enough: a second round runs by itself
    both drop                                   not the way of reading: look at the cable, the port, the power
    only keep drops                             do not keep the device open
    neither drops                               not repeated at this rate"""
import argparse
import json
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from real_device_check import OnChip  # noqa: E402
from ugen300_watchdog import ChipProcess, __version__, read_thermal  # noqa: E402

ORDER = ['reopen', 'keep', 'keep', 'reopen', 'reopen', 'keep']


class Both(OnChip):
    dev = ctl = None

    def reopen(self):
        r = read_thermal(self.vdevice)
        return r.get('max_c'), r.get('error') or r.get('temperature_error')

    def keep(self):
        try:
            if self.ctl is None:
                self.dev = self.vdevice.get_physical_devices()[0]
                self.ctl = self.dev.control
            t = self.ctl.get_chip_temperature()
            return round(max(float(t.ts0_temperature), float(t.ts1_temperature)), 1), None
        except Exception as e:
            self.dev = self.ctl = None
            return None, repr(e)[:200]

    def release(self):
        self.dev = self.ctl = None
        super().release()


def build(hef):
    return Both(hef)


def verdict(r):
    a, b = (sum(len(x['drops']) for x in r['segments'] if x['way'] == w) for w in ('reopen', 'keep'))
    if a and b:
        return a, b, 'both drop: not the way of reading'
    if b:
        return a, b, 'only keep drops: do not change to keep'
    return a, b, 'reopen causes it' if a >= 5 else 'not enough evidence' if a else 'no drop in either'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hef', required=True)
    ap.add_argument('--minutes', type=float, default=5, help='of each segment')
    ap.add_argument('--every-s', type=float, default=0.5)
    ap.add_argument('--back-s', type=float, default=120, help='how long to wait for the chip after a drop')
    ap.add_argument('--out', default='thermal_ab.json')
    a = ap.parse_args()

    def make():
        return ChipProcess('thermal_ab:build', {'hef': str(Path(a.hef).resolve())}, budgets={'once': 8, 'reopen': 15, 'keep': 15}, start_budget_s=60)

    def again():        # open it again after a drop, for at most --back-s seconds
        end = time.monotonic() + a.back_s
        while True:
            try:
                return make()
            except Exception as e:
                if time.monotonic() > end:
                    raise RuntimeError(f'the chip did not come back in {a.back_s:.0f} s: {e!r}'[:400]) from None
                time.sleep(2)
    r = {'package': __version__, 'platform': platform.platform(), 'hef': Path(a.hef).name, 'every_s': a.every_s, 'segments': []}

    def save():
        Path(a.out).write_text(json.dumps(r, indent=1, default=str), encoding='utf-8')
    chip, t0 = None, time.monotonic()
    try:
        chip = make()
        r['hailort'] = chip.info.get('hailort')
        todo = list(ORDER)
        while todo:
            way = todo.pop(0)
            s = {'way': way, 'at_min': round((time.monotonic() - t0) / 60, 1), 'calls': 0, 'readings': 0, 'read_errors': [], 'drops': [], 'max_c': 0, 'read_s': [], 'slowest_call_s': 0}
            r['segments'].append(s)
            end, next_read = time.monotonic() + a.minutes * 60, 0
            while time.monotonic() < end:
                doing, t1 = 'once', time.monotonic()
                try:
                    chip.call('once')
                    s['calls'] += 1
                    s['slowest_call_s'] = max(s['slowest_call_s'], round(time.monotonic() - t1, 2))
                    if time.monotonic() >= next_read:
                        doing, t1 = way, time.monotonic()
                        c, why = chip.call(way)
                        s['read_s'].append(round(time.monotonic() - t1, 3))
                        next_read = time.monotonic() + a.every_s
                        if why:         # no reading, but the chip may still be there: the next call shows it
                            s['read_errors'] = (s['read_errors'] + [why])[:20]
                        else:
                            s['readings'] += 1
                            s['max_c'] = max(s['max_c'], c)
                except Exception as e:
                    s['drops'].append({'clock': time.strftime('%H:%M:%S'), 'doing': doing, 'after_s': round(time.monotonic() - t1, 2), 'since_read_s': round(t1 - next_read + a.every_s, 2) if next_read else None, 'why': repr(e)[:300]})
                    print('drop:', way, s['drops'][-1], flush=True)
                    chip.release()
                    time.sleep(1)
                    chip, next_read = again(), 0
                    save()
            t = sorted(s['read_s'])
            s['read_s'] = {'n': len(t), 'median': t[len(t) // 2], 'max': t[-1]} if t else {}
            save()
            chip.release()              # every part starts with a freshly opened device
            time.sleep(2)
            chip = again()
            print({k: s[k] for k in ('way', 'calls', 'readings', 'max_c', 'read_s')}, 'drops', len(s['drops']), flush=True)
            if not todo and len(r['segments']) == len(ORDER) and verdict(r)[2] == 'not enough evidence':
                todo = list(ORDER)
                print('one more round', flush=True)
    except Exception as e:
        r['stopped'] = repr(e)[:800]
        print('stopped:', r['stopped'], flush=True)
    finally:
        if chip:
            chip.release()
        r['drops_reopen'], r['drops_keep'], r['verdict'] = verdict(r)
        if 'stopped' in r:
            r['verdict'] = 'not finished; so far: ' + r['verdict']
        r['minutes'] = round((time.monotonic() - t0) / 60, 1)
        save()
        print('reopen', r['drops_reopen'], 'keep', r['drops_keep'], '->', r['verdict'])
    return 1 if 'stopped' in r else 0


if __name__ == '__main__':
    sys.exit(main())
