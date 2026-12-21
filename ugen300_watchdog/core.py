"""Child process, supervisor and watch. Standard library only (multiprocessing, threading)."""
import importlib
import itertools
import multiprocessing as mp
import os
import sys
import threading
import time


def is_timeout(exc):
    """Busy or slow, not broken: Python's TimeoutError and HailoRT's own timeout exceptions."""
    return isinstance(exc, TimeoutError) or 'timeout' in type(exc).__name__.lower() or 'HAILO_TIMEOUT' in str(exc)


class ChipHung(RuntimeError):
    """The child gave no answer in time and was killed (an error, deliberately not a timeout)."""


class ChipGone(RuntimeError):
    """The child is not there (killed, crashed or released)."""


class ChipCallError(RuntimeError):
    """An exception raised inside the child, carried over by name and message."""


class ChipBusy(TimeoutError):
    """Another call holds the one call slot."""


class SupervisorSwitching(RuntimeError):
    """The chip failed and the CPU spare is still loading."""


def read_thermal(obj):
    """Temperature of the first physical Hailo device behind `obj` (an object with .vdevice, or a VDevice).
    pyHailoRT: VDevice.get_physical_devices()[0].control.get_chip_temperature() / get_throttling_state()."""
    out = {'at': time.strftime('%Y-%m-%d %H:%M:%S')}
    vdev = getattr(obj, 'vdevice', obj)
    try:
        ctl = vdev.get_physical_devices()[0].control
    except Exception as exc:
        return {**out, 'error': f'no physical device: {exc!r}'[:200]}
    try:
        t = ctl.get_chip_temperature()
        out['ts0_c'], out['ts1_c'] = round(float(t.ts0_temperature), 1), round(float(t.ts1_temperature), 1)
        out['max_c'] = max(out['ts0_c'], out['ts1_c'])
    except Exception as exc:
        out['temperature_error'] = repr(exc)[:200]
    try:
        out['throttling_on'] = bool(ctl.get_throttling_state())
    except Exception as exc:
        out['throttling_error'] = repr(exc)[:200]
    return out


def _build(factory, kwargs):
    mod, fn = factory.split(':')
    return getattr(importlib.import_module(mod), fn)(**kwargs)


def _serve(conn, factory, kwargs):
    """Child process: build the chip object once, then answer one request at a time."""
    try:
        obj = _build(factory, kwargs)
    except BaseException as exc:
        conn.send(('failed', f'{type(exc).__name__}: {exc}'[:400]))
        return
    info = getattr(obj, 'info', None)
    conn.send(('ready', {'pid': os.getpid(), **(info() if callable(info) else {})}))
    while True:
        try:
            cid, method, args, kw = conn.recv()
        except (EOFError, OSError):
            break
        if method == '__release__':
            break
        try:
            if method == '__thermal__':
                out = obj.thermal() if hasattr(obj, 'thermal') else read_thermal(obj)
            else:
                out = getattr(obj, method)(*args, **kw)
            conn.send((cid, True, out))
        except Exception as exc:
            conn.send((cid, False, (type(exc).__name__, str(exc)[:400], is_timeout(exc))))
    try:
        if hasattr(obj, 'release'):
            obj.release()
    finally:
        try:
            conn.send(('released', None))
        except Exception:
            pass


class ChipProcess:
    """The chip object living in a child process. `factory` is 'module:function'; the function runs in the child
    and returns an object whose methods you call with call(name, ...). Budgets: seconds per method name."""

    def __init__(self, factory, kwargs=None, budgets=None, default_budget_s=8.0, wait_s=None,
                 start_budget_s=240.0, release_s=15.0):
        ctx = mp.get_context('spawn')
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=_serve, args=(child, factory, dict(kwargs or {})), name='ugen300', daemon=True)
        self.budgets = {'__thermal__': 5.0, **(budgets or {})}
        self.default_budget_s, self.release_s = default_budget_s, release_s
        self.wait_s = {'__thermal__': 1.0, **(wait_s or {})}
        self.slot = threading.Lock()
        self.ids = itertools.count(1)
        self.dead, self.why_dead, self.unkillable = False, None, False
        self.calls, self.last_call = 0, 0.0
        t0 = time.monotonic()
        self.proc.start()
        child.close()
        if not self.conn.poll(start_budget_s):
            self._kill(f'start-up gave no answer in {start_budget_s:.0f} s')
            raise ChipHung(self.why_dead)
        try:
            kind, info = self.conn.recv()
        except (EOFError, OSError) as exc:
            self._kill('child ended during start-up')
            raise ChipGone(f'child ended during start-up: {exc!r}') from None
        if kind != 'ready':
            self._kill(f'start-up failed: {info}')
            raise RuntimeError(f'chip start-up failed: {info}')
        self.info = {**info, 'start_s': round(time.monotonic() - t0, 1)}

    def _kill(self, why):
        self.dead, self.why_dead = True, why
        print(f'ugen300-watchdog: child killed: {why}', file=sys.stderr, flush=True)
        try:
            self.proc.kill()
            self.proc.join(5)
            self.unkillable = self.proc.is_alive()  # Linux: stuck inside a driver call, holds the device until a reboot
        except Exception:
            pass

    def call(self, method, *args, **kw):
        if self.dead:
            raise ChipGone(f'chip process gone ({self.why_dead})')
        wait = self.wait_s.get(method, 15.0)
        got = self.slot.acquire(timeout=wait) if wait > 0 else self.slot.acquire(blocking=False)
        if not got:
            raise ChipBusy('device busy')
        try:
            if self.dead:
                raise ChipGone(f'chip process gone ({self.why_dead})')
            budget = self.budgets.get(method, self.default_budget_s)
            try:
                self.conn.send((next(self.ids), method, args, kw))
                if not self.conn.poll(budget):
                    self._kill(f'{method} gave no answer in {budget:.1f} s')
                    raise ChipHung(self.why_dead)
                _, ok, out = self.conn.recv()
            except (EOFError, BrokenPipeError, ConnectionError, OSError) as exc:
                self._kill(f'child ended during {method}: {exc!r}')
                raise ChipGone(f'chip process ended ({exc!r})') from None
            self.calls += 1
            if method != '__thermal__':
                self.last_call = time.monotonic()
            if ok:
                return out
            name, msg, timed_out = out
            raise (TimeoutError if timed_out else ChipCallError)(f'{name}: {msg}')
        finally:
            self.slot.release()

    def thermal(self):
        return self.call('__thermal__')

    def release(self):
        if self.dead:
            return
        got = self.slot.acquire(timeout=self.release_s)
        try:
            try:
                self.conn.send((0, '__release__', (), {}))
                if self.conn.poll(self.release_s):
                    self.conn.recv()
                self.proc.join(5)
            except Exception:
                pass
            if self.proc.is_alive():
                self._kill('release gave no answer')
            self.dead, self.why_dead = True, self.why_dead or 'released'
        finally:
            if got:
                self.slot.release()


class Supervisor:
    """Chip first, CPU spare second, and back to the chip after a restart.
    make_spare() builds the CPU object (same method names). remake() builds a new ChipProcess.
    hedge_s {method: s}: past this the CPU answers the same input while the chip finishes (needs a warm spare).
    offload: methods that go to the CPU while Watch says the chip is hot.
    wedged_after: this many failed restarts in a row (or a child that cannot be killed) means a new process does not
    help and a person has to re-plug, power-cycle or reboot. health()['wedged'] turns True, on_wedged(health) is called
    once, and restarts go on every wedged_retry_s in case the device comes back."""

    def __init__(self, primary, make_spare, remake=None, prewarm=True, max_errors=2, max_busy=5, retry_s=10.0,
                 hedge_s=None, offload=(), max_restarts=3, restart_window_s=600.0,
                 wedged_after=3, wedged_retry_s=60.0, on_wedged=None):
        self.primary, self.make_spare, self.remake = primary, make_spare, remake
        self.spare, self.spare_error = None, None
        self.primary_failed, self.gave_up, self.hot = False, False, False
        self.errors, self.hedged = {}, {}
        self.max_errors, self.max_busy, self.retry_s = max_errors, max_busy, retry_s
        self.hedge_s, self.offload = dict(hedge_s or {}), set(offload)
        self.max_restarts, self.restart_window_s = max_restarts, restart_window_s
        self.wedged_after, self.wedged_retry_s, self.on_wedged = wedged_after, wedged_retry_s, on_wedged
        self.wedged, self.failed_restarts, self.restart_error = False, 0, None
        self.recoveries, self.last_failure, self.last_recovery_s, self.failures_at = 0, None, None, []
        self._lock = threading.Lock()
        self._loader = self._remaker = None
        self._released = False
        if prewarm:
            self._load_spare_async()

    def _load_spare_async(self):
        with self._lock:
            if self._loader is None:
                self._loader = threading.Thread(target=self._load_spare, name='cpu-spare', daemon=True)
                self._loader.start()
            return self._loader

    def _load_spare(self):
        try:
            self.spare = self.make_spare()
        except Exception as exc:
            self.spare_error = repr(exc)

    def primary_down(self, exc):
        with self._lock:
            if self.primary_failed:
                return
            self.primary_failed = True
            self.last_failure = (time.strftime('%H:%M:%S'), repr(exc)[:200])
            now = time.monotonic()
            self.failures_at = [t for t in self.failures_at if now - t < self.restart_window_s] + [now]
        try:
            self.primary.release()
        except Exception:
            pass
        self._load_spare_async()
        if self.remake is None or self._released:
            return
        if len(self.failures_at) > self.max_restarts:
            self.gave_up = True
            print(f'ugen300-watchdog: {len(self.failures_at)} failures in {self.restart_window_s:.0f} s, staying on the CPU',
                  file=sys.stderr, flush=True)
            return
        with self._lock:
            if self._remaker is None or not self._remaker.is_alive():
                self._remaker = threading.Thread(target=self._remake_loop, name='chip-restart', daemon=True)
                self._remaker.start()

    def _mark_wedged(self, why):
        if self.wedged:
            return
        self.wedged = True
        print(f'ugen300-watchdog: a new process does not bring the chip back ({why}); re-plug, power-cycle or reboot',
              file=sys.stderr, flush=True)
        if self.on_wedged:
            try:
                self.on_wedged(self.health())
            except Exception as exc:
                print(f'ugen300-watchdog: on_wedged failed: {exc!r}', file=sys.stderr, flush=True)

    def _remake_loop(self):
        t0 = time.monotonic()
        if getattr(self.primary, 'unkillable', False):
            self._mark_wedged('the old child cannot be killed')
        while not self._released:
            try:
                new = self.remake()
            except Exception as exc:
                self.failed_restarts, self.restart_error = self.failed_restarts + 1, repr(exc)[:200]
                if self.failed_restarts >= self.wedged_after:
                    self._mark_wedged(f'{self.failed_restarts} failed restarts')
                pause = self.wedged_retry_s if self.wedged else self.retry_s
                print(f'ugen300-watchdog: restart failed, retrying in {pause:.0f} s: {exc!r}', file=sys.stderr, flush=True)
                time.sleep(pause)
                continue
            if self._released:
                new.release()
                return
            with self._lock:
                self.primary, self.errors = new, {}
                self.primary_failed = False
                self.wedged, self.failed_restarts, self.restart_error = False, 0, None
                self.recoveries += 1
                self.last_recovery_s = round(time.monotonic() - t0, 1)
            return

    def _primary_call(self, method, *args, **kw):
        primary = self.primary
        try:
            out = primary.call(method, *args, **kw)
            self.errors[method] = self.errors['busy ' + method] = 0
            return out
        except Exception as exc:
            if primary is not self.primary:
                raise
            key, limit = ('busy ' + method, self.max_busy) if is_timeout(exc) else (method, self.max_errors)
            self.errors[key] = self.errors.get(key, 0) + 1
            if not is_timeout(exc) or self.errors[key] >= limit:
                self._load_spare_async()
            if self.errors[key] >= limit or primary.dead:
                self.primary_down(exc)
            raise

    def _hedged(self, method, wait_s, *args, **kw):
        box, done = {}, threading.Event()

        def run():
            try:
                box['out'] = self._primary_call(method, *args, **kw)
            except Exception as exc:
                box['err'] = exc
            finally:
                done.set()
        threading.Thread(target=run, name='chip-call', daemon=True).start()
        if done.wait(wait_s) and 'out' in box:
            return box['out']
        if 'err' not in box:
            self.hedged[method] = self.hedged.get(method, 0) + 1
        raise TimeoutError('hedged to the CPU')

    def call(self, method, *args, **kw):
        """The chip if it is up (and not hot, for offload methods); otherwise the CPU spare."""
        if not self.primary_failed and not (self.hot and method in self.offload):
            wait_s = self.hedge_s.get(method)
            try:
                if wait_s and self.spare is not None:
                    return self._hedged(method, wait_s, *args, **kw)
                return self._primary_call(method, *args, **kw)
            except Exception:
                pass
        if self.spare is None:
            raise SupervisorSwitching('chip unavailable; CPU spare loading')
        return getattr(self.spare, method)(*args, **kw)

    def health(self):
        return {'serving': 'host CPU' if self.primary_failed else 'chip', 'gave_up': self.gave_up, 'hot': self.hot,
                'wedged': self.wedged, 'failed_restarts': self.failed_restarts, 'restart_error': self.restart_error,
                'recoveries': self.recoveries, 'last_failure': self.last_failure, 'last_recovery_s': self.last_recovery_s,
                'hedged': self.hedged, 'consecutive_errors': self.errors, 'spare_ready': self.spare is not None,
                'spare_error': self.spare_error,
                'restarting': self._remaker is not None and self._remaker.is_alive()}

    def release(self):
        self._released = True
        for obj in (self.primary, self.spare):
            try:
                if obj is not None and hasattr(obj, 'release'):
                    obj.release()
            except Exception:
                pass


class Watch:
    """Every `every_s`, when no call ran in the last `idle_s`: read the chip temperature (the heartbeat).
    A dead child is replaced before the next call. hot_c / cool_c switch supervisor.hot (offload to the CPU)."""

    def __init__(self, supervisor, every_s=10.0, idle_s=5.0, hot_c=85.0, cool_c=80.0, keep=720, start=True):
        self.sup, self.every_s, self.idle_s, self.hot_c, self.cool_c, self.keep = supervisor, every_s, idle_s, hot_c, cool_c, keep
        self.log, self.found_dead = [], 0
        self._stop = threading.Event()
        if start:
            threading.Thread(target=self._run, name='chip-watch', daemon=True).start()

    def _run(self):
        while not self._stop.wait(self.every_s):
            self.tick()

    def tick(self):
        sup = self.sup
        if sup.primary_failed or time.monotonic() - sup.primary.last_call < self.idle_s:
            return
        try:
            t = sup.primary.thermal()
        except ChipBusy:
            return
        except (ChipHung, ChipGone) as exc:
            self.found_dead += 1
            sup.primary_down(exc)
            return
        except Exception as exc:
            t = {'error': repr(exc)[:200]}
        self.log = (self.log + [t])[-self.keep:]
        top = t.get('max_c')
        if (top is not None and top >= self.hot_c) or t.get('throttling_on'):
            sup.hot = True
        elif top is not None and top <= self.cool_c and not t.get('throttling_on'):
            sup.hot = False

    def summary(self):
        temps = [t['max_c'] for t in self.log if t.get('max_c') is not None]
        return {'readings': len(self.log), 'now_c': temps[-1] if temps else None, 'max_c': max(temps) if temps else None,
                'hot_now': self.sup.hot, 'hot_c': self.hot_c, 'found_dead': self.found_dead,
                'throttled_readings': sum(1 for t in self.log if t.get('throttling_on'))}

    def stop(self):
        self._stop.set()
