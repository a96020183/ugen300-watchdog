"""Plumbing tests with a stand-in chip (no UGen300 needed). Run: python -m unittest discover -s tests"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from ugen300_watchdog import ChipGone, ChipHung, ChipProcess, Supervisor, Watch, is_timeout  # noqa: E402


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


class ChipProcessTest(unittest.TestCase):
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
        told = []
        first = chip()
        sup = Supervisor(first, Cpu, remake=chip, retry_s=0.05, on_wedged=told.append)
        try:
            sup._loader.join(5)
            first.unkillable = True
            sup.primary_down(ChipHung('test'))
            wait_up(sup, first)
            self.assertEqual(len(told), 1)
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

    def test_no_heartbeat_right_after_a_call(self):
        sup = Supervisor(chip(), Cpu)
        w = Watch(sup, start=False)
        try:
            sup.call('run', 'x')
            w.tick()
            self.assertEqual(w.log, [])
        finally:
            sup.release()


if __name__ == '__main__':
    unittest.main()
