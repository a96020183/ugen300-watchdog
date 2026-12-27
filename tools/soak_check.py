"""An hour of calls. Every two minutes the child process is killed in the middle of a call. Counts every call that got no answer.

    python tools/soak_check.py --hef yolox_tiny.hef                 # an hour
    python tools/soak_check.py --hef yolox_tiny.hef --minutes 5 --every-s 20"""
import argparse
import json
import platform
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from real_device_check import Spare  # noqa: E402
from ugen300_watchdog import ChipProcess, Supervisor, Watch, __version__  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hef', required=True)
    ap.add_argument('--minutes', type=float, default=60)
    ap.add_argument('--every-s', type=float, default=120)
    ap.add_argument('--out', default='soak_check.json')
    a = ap.parse_args()
    make = lambda: ChipProcess('real_device_check:build', {'hef': str(Path(a.hef).resolve())}, budgets={'once': 8, 'burst': 10}, start_budget_s=60)  # noqa: E731
    r = {'package': __version__, 'platform': platform.platform(), 'hef': Path(a.hef).name, 'minutes': 0, 'calls': 0, 'chip': 0, 'cpu': 0, 'lost': 0, 'errors': [], 'kills': 0, 'back_s': [], 'slowest_s': 0, 'slowest': [], 'thermal_s': []}
    sup = watch = killed_at = None
    try:
        sup = Supervisor(make(), Spare, remake=make, retry_s=2, max_restarts=10 ** 6, wedged_retry_s=5)
        r['hailort'] = sup.primary.info.get('hailort')
        sup._loader.join(10)
        watch = Watch(sup)
        t0 = time.monotonic()
        tick, readings, gaps, over = watch.tick, [], [], threading.Event()

        def timed():        # how long one reading keeps the chip from the next call
            n, a0 = len(watch.log), time.monotonic()
            tick()
            if len(watch.log) > n:
                r['thermal_s'].append(round(time.monotonic() - a0, 3))
                readings.append((a0, time.monotonic()))
        watch.tick = timed

        def pulse():        # a thread that only sleeps: when it is late too, the whole computer stood still
            last = time.monotonic()
            while not over.wait(0.05):
                now = time.monotonic()
                if now - last > 0.3:
                    gaps.append((last, now))
                last = now
        threading.Thread(target=pulse, daemon=True).start()

        def shared(spans, a, b):
            return round(sum(max(0.0, min(b, y) - max(a, x)) for x, y in spans[-50:]), 2)
        next_kill, old, seen = t0 + a.every_s, None, t0
        while time.monotonic() - t0 < a.minutes * 60:
            now = time.monotonic()
            if killed_at is None and now >= next_kill and now - t0 < a.minutes * 60 - 30 and not sup.primary_failed:
                old, killed_at, next_kill = sup.primary, now, now + a.every_s
                threading.Timer(0.3, old.proc.kill).start()
                method, args = 'burst', (1.0,)
            else:
                method, args = 'once', ()
            r['calls'] += 1
            t1 = time.monotonic()
            try:
                by = sup.call(method, *args)
                r[by] += 1
            except Exception as e:
                by = 'lost'
                r['lost'] += 1
                r['errors'] = (r['errors'] + [repr(e)[:200]])[:20]
            took = round(time.monotonic() - t1, 2)
            r['slowest_s'] = max(r['slowest_s'], took)
            if took > 0.3:
                time.sleep(0.12)        # let the two other threads write down what they saw
                end = t1 + took
                r['slowest'].append({'s': took, 'call': method, 'by': by, 'at_s': round(t1 - t0, 1), 'clock': time.strftime('%H:%M:%S'), 'since_kill_s': None if killed_at is None else round(t1 - killed_at, 1),
                                     'reading_s': shared(readings, t1, end), 'computer_stalled_s': shared(gaps, t1, end)})
                r['slowest'] = sorted(r['slowest'], key=lambda x: -x['s'])[:60]
            if killed_at is not None and sup.primary is not old and not sup.primary_failed:
                r['kills'] += 1
                r['back_s'].append(round(time.monotonic() - killed_at, 1))
                killed_at = None
            if now - seen > 60:
                seen = now
                r['minutes'] = round((now - t0) / 60, 1)
                Path(a.out).write_text(json.dumps(r, indent=1, default=str), encoding='utf-8')
                print({k: r[k] for k in ('minutes', 'calls', 'chip', 'cpu', 'lost', 'kills')}, flush=True)
            time.sleep(0.02 if sup.primary_failed else 0)
        r['minutes'] = round((time.monotonic() - t0) / 60, 1)
    except Exception as e:
        r['stopped'] = repr(e)[:800]
        print('stopped:', r['stopped'], flush=True)
    finally:
        r['passed'] = 'stopped' not in r and r['lost'] == 0 and r['kills'] > 0 and killed_at is None
        if watch:
            watch.stop()
            r['watch'] = watch.summary()
        if sup:
            r['health'] = sup.health()
            sup.release()
        Path(a.out).write_text(json.dumps(r, indent=1, default=str), encoding='utf-8')
        print('PASSED' if r['passed'] else 'NOT PASSED', '->', Path(a.out).name)
    return 0 if r['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
