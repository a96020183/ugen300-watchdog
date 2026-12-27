"""Plumbing tests with a stand-in chip (no UGen300 needed). Run: python -m unittest discover -s tests"""
import gc
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import weakref
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import ugen300_watchdog  # noqa: E402
from ugen300_watchdog import core  # noqa: E402
from ugen300_watchdog import ChipGone, ChipHung, ChipProcess, Supervisor, SupervisorSwitching, Watch, is_timeout, read_thermal  # noqa: E402


class Cpu:
    def run(self, x):
        return {'by': 'cpu'}


def chip(**kw):
    return ChipProcess('fake_chip:build', kw, budgets={'run': 2.0})


def wait_up(sup, old=None, s=60):
    end = time.time() + s
    while sup.primary_failed or (old is not None and sup.primary is old):
        assert time.time() < end, 'chip did not come back'
        time.sleep(0.1)


class PackageTest(unittest.TestCase):
    def test_every_error_can_be_imported_from_the_package(self):
        core = ugen300_watchdog.core
        for name, x in vars(core).items():
            if isinstance(x, type) and issubclass(x, Exception) and x.__module__ == core.__name__:
                self.assertIn(name, ugen300_watchdog.__all__)
                self.assertIs(getattr(ugen300_watchdog, name), x)


class ChipProcessTest(unittest.TestCase):
    def test_nothing_is_printed_when_python_cleans_up(self):
        """Python 3.14 printed 'BufferError: Existing exports of data' for every call that had failed."""
        seen, old = [], sys.unraisablehook
        sys.unraisablehook = lambda u: seen.append(repr(u.exc_value))
        try:
            c = chip()
            kept = []
            for x in ('BOOM', 'BUSY', 'x'):
                try:
                    c.call('run', x)
                except Exception as exc:
                    kept.append([exc])
                    kept[-1].append(kept[-1])       # a cycle, so that only the collector can free it
            c.release()
            del kept, c
            gc.collect()
        finally:
            sys.unraisablehook = old
        self.assertEqual(seen, [])

    def test_runs_in_a_child(self):
        c = chip()
        try:
            self.assertNotEqual(c.call('run', 'x')['by'], os.getpid())
            self.assertEqual(c.info['model'], 'fake')
            self.assertEqual(c.thermal()['max_c'], 41.5)
        finally:
            c.release()
        self.assertFalse(c.proc.is_alive())

    def test_hang_is_killed_in_budget(self):
        c = chip()
        t0 = time.monotonic()
        with self.assertRaises(ChipHung):
            c.call('run', 'HANG')
        self.assertLess(time.monotonic() - t0, 4)
        self.assertFalse(c.proc.is_alive())
        self.assertFalse(is_timeout(ChipHung('x')))

    def test_crash_and_errors(self):
        c = chip()
        with self.assertRaises(TimeoutError):
            c.call('run', 'BUSY')
        with self.assertRaises(RuntimeError):
            c.call('run', 'BOOM')
        self.assertFalse(c.dead)
        with self.assertRaises(ChipGone):
            c.call('run', 'CRASH')
        self.assertTrue(c.dead)

    def test_failed_start(self):
        with self.assertRaises(RuntimeError):
            chip(fail=True)


    def test_a_child_that_dies_at_once_is_noticed_at_once(self):
        t0 = time.monotonic()
        with self.assertRaises(ChipGone):
            ChipProcess('fake_chip:dies', start_budget_s=60)
        self.assertLess(time.monotonic() - t0, 20)

    def test_an_interrupted_call_does_not_shift_the_answers(self):
        c = chip()
        try:
            c.conn = InterruptOnce(c.conn)
            with self.assertRaises(KeyboardInterrupt):
                c.call('echo', 'first', 0.5)
            self.assertEqual(c.call('echo', 'second'), 'second')
            self.assertEqual(c.call('echo', 'third'), 'third')
        finally:
            c.release()
        self.assertEqual(c.why_dead, 'released')

    def test_a_child_that_does_not_read_is_killed_in_budget(self):
        c = chip()
        c.conn = InterruptOnce(c.conn)
        with self.assertRaises(KeyboardInterrupt):
            c.call('run', 'HANG')
        t0 = time.monotonic()
        with self.assertRaises(ChipHung):
            c.call('run', bytes(20_000_000))        # does not fit into the pipe, so sending it blocks
        self.assertLess(time.monotonic() - t0, 7)


class InterruptOnce:
    """The pipe, with a Ctrl+C during the first wait."""

    def __init__(self, conn):
        self.conn, self.done = conn, False

    def poll(self, s):
        if not self.done:
            self.done = True
            time.sleep(0.1)
            raise KeyboardInterrupt
        return self.conn.poll(s)

    def __getattr__(self, name):
        return getattr(self.conn, name)


class Cpu2(Cpu):
    def echo(self, x, wait_s=0):
        return 'cpu'


class SupervisorTest(unittest.TestCase):
    def test_hang_cpu_then_back(self):
        sup = Supervisor(chip(), Cpu, remake=chip, retry_s=0.2)
        try:
            first = sup.call('run', 'x')['by']
            self.assertEqual(sup.call('run', 'HANG')['by'], 'cpu')
            wait_up(sup)
            self.assertNotIn(sup.call('run', 'x')['by'], ('cpu', first))
            self.assertEqual(sup.health()['recoveries'], 1)
        finally:
            sup.release()

    def test_slow_turn_hedged(self):
        sup = Supervisor(chip(), Cpu, remake=chip, hedge_s={'run': 0.5})
        try:
            sup._loader.join(5)
            t0 = time.monotonic()
            self.assertEqual(sup.call('run', 'SLOW')['by'], 'cpu')
            self.assertLess(time.monotonic() - t0, 1.2)
            time.sleep(1.5)
            self.assertFalse(sup.primary_failed)
            self.assertEqual(sup.health()['hedged'], {'run': 1})
        finally:
            sup.release()

    def test_gives_up_after_too_many_failures(self):
        sup = Supervisor(chip(), Cpu, remake=chip, retry_s=0.2, max_restarts=1)
        try:
            sup.call('run', 'CRASH')
            wait_up(sup)
            sup.call('run', 'CRASH')
            time.sleep(1)
            self.assertTrue(sup.health()['gave_up'])
            self.assertEqual(sup.call('run', 'x')['by'], 'cpu')
            self.assertTrue(sup.retry())        # somebody has re-plugged it
            self.assertFalse(sup.retry())
            wait_up(sup)
            self.assertNotEqual(sup.call('run', 'x')['by'], 'cpu')
        finally:
            sup.release()

    def test_a_hot_chip_is_used_while_there_is_no_spare(self):
        def spare():
            raise RuntimeError('no CPU model here')
        sup = Supervisor(chip(), spare, offload={'run'})
        try:
            sup.hot = True
            self.assertNotEqual(sup.call('run', 'x')['by'], 'cpu')
        finally:
            sup.release()

    def test_wedged_chip_is_reported_then_comes_back(self):
        plugged, told = {'in': False}, []

        def remake():
            if not plugged['in']:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            return chip()
        sup = Supervisor(chip(), Cpu, remake=remake, retry_s=0.05, wedged_after=2, wedged_retry_s=0.2, on_wedged=told.append)
        try:
            sup._loader.join(5)
            self.assertEqual(sup.call('run', 'CRASH')['by'], 'cpu')
            end = time.time() + 10
            while not told:
                self.assertLess(time.time(), end, 'wedged was never reported')
                time.sleep(0.02)
            self.assertTrue(told[0]['wedged'])
            self.assertIn('HAILO_OUT_OF_PHYSICAL_DEVICES', told[0]['restart_error'])
            self.assertEqual(sup.call('run', 'x')['by'], 'cpu')
            plugged['in'] = True
            wait_up(sup)
            self.assertNotEqual(sup.call('run', 'x')['by'], 'cpu')
            self.assertFalse(sup.health()['wedged'])
            self.assertEqual(len(told), 1)
        finally:
            sup.release()

    def test_child_that_cannot_be_killed_is_wedged(self):
        """Linux: a process that is stuck inside the driver ignores kill. No second process may be started into the same trap."""
        told, started = [], []
        first = chip()
        really_kill, first.proc.kill = first.proc.kill, lambda: None

        def remake():
            started.append(1)
            return chip()
        sup = Supervisor(first, Cpu, remake=remake, retry_s=0.05, wedged_retry_s=0.1, on_wedged=told.append)
        try:
            sup._loader.join(5)
            self.assertEqual(sup.call('run', 'HANG')['by'], 'cpu')
            self.assertTrue(first.unkillable)
            time.sleep(0.5)
            self.assertEqual((len(told), started), (1, []))
            self.assertTrue(sup.health()['wedged'])
            really_kill()
            wait_up(sup, first)
            self.assertFalse(sup.health()['wedged'])
        finally:
            really_kill()
            sup.release()

    def test_the_app_ends_although_the_child_cannot_be_killed(self):
        """Python 3.13 and newer on Linux waited for the stuck child for ever."""
        app = Path(tempfile.mkdtemp()) / 'app.py'
        app.write_text("""import time
from ugen300_watchdog import ChipHung, ChipProcess
if __name__ == '__main__':
    c = ChipProcess('fake_chip:build', budgets={'echo': 0.5})
    c.proc.kill = lambda: None
    try:
        c.call('echo', 1, 25)
    except ChipHung:
        print('stuck', c.unkillable)
""")
        t0, said = time.time(), app.with_name('said.txt')
        with open(said, 'wb') as f:         # not a pipe: the stuck child would keep it open
            subprocess.run([sys.executable, str(app)], env=dict(os.environ, PYTHONPATH=os.pathsep.join([str(HERE.parent), str(HERE)])),
                           stdout=f, stderr=subprocess.DEVNULL, timeout=60)
        self.assertEqual(said.read_text().split(), ['stuck', 'True'])
        self.assertLess(time.time() - t0, 20)

    def test_calls_in_the_way_of_each_other_are_not_a_fault(self):
        sup = Supervisor(ChipProcess('fake_chip:build', budgets={'echo': 9}, wait_s={'echo': 0}), Cpu2, remake=chip, max_busy=2)
        try:
            sup._loader.join(5)
            t = threading.Thread(target=sup.call, args=('echo', 'a', 1.5))
            t.start()
            time.sleep(0.4)
            for _ in range(5):
                self.assertEqual(sup.call('echo', 'b'), 'cpu')
            t.join()
            self.assertFalse(sup.primary_failed)
            self.assertEqual(sup.call('echo', 'c'), 'c')
        finally:
            sup.release()

    def test_wrong_input_does_not_take_the_chip_down(self):
        class Picky(Cpu):
            def run(self, x):
                raise ValueError('bad input')
        sup = Supervisor(chip(), Picky, remake=chip)
        try:
            sup._loader.join(5)
            for _ in range(4):
                with self.assertRaises(ValueError):
                    sup.call('run', 'BOOM')
                with self.assertRaises(ValueError):
                    sup.call('run', lambda: 0)      # cannot be sent to another process
            self.assertFalse(sup.primary_failed)
        finally:
            sup.release()

    def test_the_caller_does_not_wait_for_the_release(self):
        os.environ['FAKE_CHIP_RELEASE_S'] = '3'
        sup = Supervisor(chip(), Cpu, remake=chip, max_errors=1)
        try:
            sup._loader.join(5)
            t0 = time.monotonic()
            self.assertEqual(sup.call('run', 'BOOM')['by'], 'cpu')
            self.assertLess(time.monotonic() - t0, 1)
            del os.environ['FAKE_CHIP_RELEASE_S']
            wait_up(sup)
        finally:
            os.environ.pop('FAKE_CHIP_RELEASE_S', None)
            sup.release()

    def test_starts_without_the_device(self):
        plugged = {'in': False}

        def remake():
            if not plugged['in']:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            return chip()
        sup = Supervisor(None, Cpu, remake=remake, retry_s=0.1, wedged_retry_s=0.1)
        w = Watch(sup, start=False)
        try:
            sup._loader.join(5)
            w.tick()
            self.assertEqual(sup.call('run', 'x')['by'], 'cpu')
            plugged['in'] = True
            wait_up(sup)
            self.assertNotEqual(sup.call('run', 'x')['by'], 'cpu')
        finally:
            sup.release()

    def test_a_spare_that_does_not_load_is_reported_and_tried_again(self):
        ok = {'now': False}

        def spare():
            if not ok['now']:
                raise OSError('model.bin is missing')
            return Cpu()
        sup = Supervisor(chip(), spare, remake=chip, retry_s=0.1, max_errors=9)
        try:
            sup._loader.join(5)
            with self.assertRaises(SupervisorSwitching) as e:
                sup.call('run', 'BOOM')
            self.assertIn('model.bin is missing', str(e.exception))
            self.assertIn('bad input', str(e.exception))
            ok['now'], by, end = True, None, time.time() + 10
            while by != 'cpu':
                self.assertLess(time.time(), end, 'the spare was never loaded again')
                time.sleep(0.05)
                try:
                    by = sup.call('run', 'BOOM')['by']
                except SupervisorSwitching:
                    pass
            self.assertIsNone(sup.health()['spare_error'])
        finally:
            sup.release()


class WatchTest(unittest.TestCase):
    def test_heartbeat_and_heat(self):
        tf = Path(tempfile.mkdtemp()) / 't.txt'
        tf.write_text('50')
        os.environ['FAKE_CHIP_TEMP_FILE'] = str(tf)
        sup = Supervisor(chip(), Cpu, remake=chip, retry_s=0.2, offload={'run'})
        w = Watch(sup, idle_s=0, start=False)
        try:
            w.tick()
            self.assertNotEqual(sup.call('run', 'x')['by'], 'cpu')
            tf.write_text('90')
            w.tick()
            self.assertEqual(sup.call('run', 'x')['by'], 'cpu', 'hot: offloaded')
            tf.write_text('79')
            w.tick()
            self.assertNotEqual(sup.call('run', 'x')['by'], 'cpu')
            old = sup.primary
            old.proc.kill()
            old.proc.join(5)
            w.tick()
            self.assertEqual(w.found_dead, 1)
            wait_up(sup, old)
            self.assertEqual(w.summary()['max_c'], 90.0)
        finally:
            del os.environ['FAKE_CHIP_TEMP_FILE']
            w.stop()
            sup.release()

    def test_a_bad_reading_does_not_end_the_heartbeat(self):
        sup = Supervisor(chip(), Cpu)
        sup.primary.thermal = lambda: None
        w = Watch(sup, every_s=0.05, idle_s=0)
        try:
            time.sleep(0.4)
            self.assertGreater(len(w.log), 2)
            sup.primary.thermal = lambda: 1 / 0
            time.sleep(0.2)
            sup.primary.thermal = lambda: {'max_c': 44}
            time.sleep(0.3)
            self.assertEqual(w.summary()['now_c'], 44)
        finally:
            w.stop()
            sup.release()

    def test_no_heartbeat_right_after_a_call(self):
        sup = Supervisor(chip(), Cpu)
        w = Watch(sup, start=False)
        try:
            sup.call('run', 'x')
            w.tick()
            self.assertEqual(w.log, [])
            w._read_at -= w.busy_every_s        # an app that never pauses still gets a reading now and then
            w.tick()
            self.assertEqual(len(w.log), 1)
            sup.call('run', 'x')
            w.tick()
            self.assertEqual(len(w.log), 1)
        finally:
            sup.release()


class _FakeVDevice:
    """Like pyHailoRT 5.3.2: a physical Device's .control stops working once that Device object is collected."""
    def __init__(self, throttling_unsupported=False):
        self.throttling_unsupported, self.throttling_asked = throttling_unsupported, 0

    def get_physical_devices(self):
        return [_FakeDevice(self)]


class _FakeDevice:
    def __init__(self, vdev):
        self.vdev = vdev

    @property
    def control(self):
        return _FakeControl(self)


class _FakeControl:
    def __init__(self, dev):
        self.dev, self.vdev = weakref.ref(dev), dev.vdev

    def _alive(self):
        if self.dev() is None:
            raise RuntimeError("The device in use has been released. This can happen if 'device.release()' has been called")

    def get_chip_temperature(self):
        self._alive()
        return types.SimpleNamespace(ts0_temperature=40.5, ts1_temperature=40.3)

    def get_throttling_state(self):
        self._alive()
        self.vdev.throttling_asked += 1
        if self.vdev.throttling_unsupported:
            raise RuntimeError('libhailort failed with error: 16 (HAILO_UNSUPPORTED_FW_VERSION)')
        return False


class ReadThermalTest(unittest.TestCase):
    def setUp(self):
        core._NO_THROTTLING_STATE.clear()

    tearDown = setUp

    def test_the_fake_behaves_like_the_real_chip(self):
        ctl = _FakeVDevice().get_physical_devices()[0].control      # the one-liner that read nothing on the UGen300
        with self.assertRaises(RuntimeError):
            ctl.get_chip_temperature()

    def test_keeps_the_device_while_reading(self):
        t = read_thermal(_FakeVDevice())
        self.assertEqual((t.get('max_c'), t.get('throttling_on')), (40.5, False), t)

    def test_unsupported_throttling_is_asked_once(self):
        v = _FakeVDevice(throttling_unsupported=True)
        reads = [read_thermal(v) for _ in range(3)]
        self.assertEqual(v.throttling_asked, 1)
        self.assertTrue(all(t.get('max_c') == 40.5 and 'throttling_on' not in t and t.get('throttling_error') for t in reads), reads)


if __name__ == '__main__':
    unittest.main()
