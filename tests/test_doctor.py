"""hailo_doctor: messages from real reports (shortened) and what the tool must say about them."""
import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from hailo_doctor import __main__ as cli, collect, diagnose, report, runner  # noqa: E402
from hailo_doctor.base import RULES  # noqa: E402
from hailo_doctor.facts import parse  # noqa: E402

PI_OK = """== system
Debian GNU/Linux 13 (trixie)
Raspberry Pi 5 Model B Rev 1.0
Linux kernel 6.12.47+rpt-rpi-2712 aarch64
python 3.13.5

== lspci -nn
0001:00:00.0 PCI bridge [0604]: Broadcom Inc. and subsidiaries BCM2712 PCIe Bridge [14e4:2712] (rev 21)
0001:01:00.0 Co-processor [0b40]: Hailo Technologies Ltd. Hailo-8 AI Processor [1e60:2864] (rev 01)

== loaded driver
hailo_pci: 4.23.0 (loaded)

== packages
ii  hailort                 4.23.0   arm64   HailoRT
ii  hailort-pcie-driver     4.23.0   all     driver

== kernel log
hailo 0001:01:00.0: Failed to write file hailo/hailo8_board_cfg.bin
hailo 0001:01:00.0: Firmware was loaded successfully

== hailortcli --version
HailoRT-CLI version 4.23.0

== python binding
hailo_platform 4.23.0 from /usr/lib/python3/dist-packages/hailo_platform/__init__.py

== hailortcli fw-control identify
Executing on device: 0001:01:00.0
Firmware Version: 4.23.0 (release,app,extended context switch buffer)
Device Architecture: HAILO8
"""

CASES = [   # (expected id, text)
    ('driver-library-mismatch', '[HailoRT] [error] CHECK failed - Driver version (4.18.0) is different from library version (4.19.0)'),
    ('driver-library-mismatch', '[HailoRT] [error] Failed to query driver info, errno 25\nstatus=HAILO_DRIVER_FAIL(36)'),
    ('hef-wrong-chip', 'HEF format is not compatible with device. Device arch: HAILO8L, HEF arch: HAILO8'),
    ('desc-page-size', 'CHECK failed - max_desc_page_size given 16384 is bigger than hw max desc page size 4096'),
    ('device-busy', 'Failed to create vdevice. there are not enough free devices. requested: 1, found: 0\nstatus=HAILO_OUT_OF_PHYSICAL_DEVICES(74)'),
    ('firmware-file-missing', 'hailo: Failed to write file hailo/hailo8_fw.bin\nhailo 0000:01:00.0: Failed writing firmware files. err -2'),
    ('driver-find-vma', 'WARNING: CPU: 2 at include/linux/rwsem.h:80 find_vma+0x6c/0x80\n hailo_vdma_buffer_map+0x90/0x500 [hailo_pci]'),
    ('python-name', "import hailort\nModuleNotFoundError: No module named 'hailort'"),
    ('not-on-pypi', 'pip install hailo_platform\nERROR: No matching distribution found for hailo_platform'),
    ('numpy', "Input buffer size 0 is different than expected 602112 for input 'yolov8m/input_layer1'"),
    ('no-power-sensor', 'POWER_MEASUREMENT is not supported by the device'),
    ('needs-hef', 'I installed the Hailo-8 in Windows and PyTorch. But the python script does not see the accelerator.'),
    ('rpicam-stage', 'No post processing stage found for "object_detect_draw_cv"\nhailo'),
    ('camera-name', "ERROR: from element /GstPipeline:pipeline0/GstLibcameraSrc: Could not find a camera named 'imx708_wide'. hailonet"),
]


def best(text):
    d = diagnose(text)
    return d.best.id if d.best else None


class Diagnosis(unittest.TestCase):
    def test_known_messages(self):
        for want, text in CASES:
            with self.subTest(want):
                self.assertEqual(best(text), want)

    def test_says_unknown_instead_of_guessing(self):
        for text in ('', 'hello', 'My Hailo does not work, please help', 'How do I draw thicker boxes in the detection example?', '\x00\xff' * 50):
            with self.subTest(text[:20]):
                self.assertIsNone(best(text))
        self.assertTrue(diagnose('My Hailo does not work').missing)

    def test_pasted_source_code_is_not_an_error(self):
        self.assertIsNone(best('try:\n    import hailo\nexcept ImportError:\n    exit("Failed to import hailo python module. Make sure you are in hailo virtual environment.")'))

    def test_compiling_a_model_is_out_of_scope(self):
        d = diagnose('hailomz compile yolov8n --ckpt=best.onnx fails with BackendAllocatorException: Mapping Failed')
        self.assertIsNone(d.best)
        self.assertEqual(d.to_dict()['verdict'], 'out-of-scope')

    def test_chip_id_beats_the_name_in_the_text(self):
        self.assertEqual(parse('driver version 4.18.0\nProbing on: 1e60:2864... I also looked at Hailo-15').family, '8')

    def test_every_rule_survives_odd_input(self):
        for text in ('', 'hailo' * 2000, 'status = 999', '== system\n', '\n'.join(t for _, t in CASES)):
            f = parse(text)
            for r in RULES:
                with self.subTest(r.__name__):
                    x = r(f)
                    if x:
                        self.assertTrue(x.title and x.why and 0 < x.score < 100)
                        self.assertIn(x.kind, ('fault', 'known', 'limit', 'harmless'))
                        self.assertTrue(all(s.kind in ('look', 'change', 'note') for s in x.steps))

    def test_steps_that_change_the_system_are_marked(self):
        words = ('sudo apt install', 'sudo apt purge', 'modprobe', 'reboot', 'poweroff', 'pip install', 'tee /etc', 'rm -rf', 'dpkg -i')
        for _, text in CASES:
            for s in (s for x in diagnose(text).findings for s in x.steps if s.kind == 'look'):
                self.assertFalse(any(w in s.text for w in words), s.text)


class LiveCheck(unittest.TestCase):
    def test_healthy_pi(self):
        d = diagnose(PI_OK)
        self.assertEqual([x.id for x in d.findings if x.kind != 'harmless'], [])
        self.assertTrue(cli._healthy(d))

    def test_new_kernel_without_driver(self):
        text = PI_OK.replace('hailo_pci: 4.23.0 (loaded)', 'no Hailo driver is loaded\n\n== driver files for this kernel\nno Hailo driver is built for this kernel').split('== hailortcli fw')[0]
        self.assertEqual(best(text), 'driver-not-loaded')

    def test_device_without_hailort(self):
        text = PI_OK.split('== loaded driver')[0] + '== loaded driver\nno Hailo driver is loaded\n\n== hailortcli --version\nhailortcli is not installed\n'
        self.assertEqual(best(text), 'hailort-missing')

    def test_nothing_connected(self):
        self.assertEqual(best('== system\nWindows 10 build 19045 AMD64\n\n== devices\nno Hailo device in Device Manager\n\n== hailortcli --version\nhailortcli is not installed'), 'nothing-found')

    def test_windows_does_not_see_the_device(self):
        text = '== system\nWindows 11 build 26100 AMD64\n\n== devices\nno Hailo device in Device Manager\n\n== hailortcli --version\nHailoRT-CLI version 5.3.2\n\n== hailortcli scan\nHailo devices not found'
        self.assertEqual(best(text), 'device-gone')
        self.assertFalse([c for c in diagnose(text.replace('no Hailo device in Device Manager', 'x')).missing if 'lspci' in c or 'dmesg' in c])

    def test_chip_that_does_not_answer(self):
        self.assertEqual(best(PI_OK.split('Executing on')[0] + '(no answer within 15 s)'), 'chip-hangs')

    def test_usb_stick_is_not_reported_as_missing_on_pcie(self):
        text = '== system\nUbuntu 24.04\n\n== lspci -nn\n00:00.0 Host bridge [0600]: Intel [8086:4650]\n\n== lsusb\nBus 002 Device 003: ID 0b05:1d6f ASUSTek\n\n== hailortcli --version\nHailoRT-CLI version 5.3.2'
        self.assertNotEqual(best(text), 'not-on-pcie')

    def test_collect_runs_here_and_never_raises(self):
        parts = collect.sections()
        self.assertEqual(parts[0][0], 'system')
        self.assertIn('== system', collect.as_text(parts))

    def test_a_stuck_command_is_stopped(self):
        self.assertIn('no answer', collect.run([sys.executable, '-c', 'import time; time.sleep(30)'], timeout=0.5))
        self.assertIsNone(collect.run(['no-such-program-xyz']))

    def test_collect_only_uses_reading_commands(self):
        with open(collect.__file__, encoding='utf-8') as f:
            src = f.read()
        for bad in ('sudo', 'modprobe', 'reset', 'install\'', 'fw-update', 'write_text', "'w'"):
            self.assertNotIn(bad, src.split('def run')[1].replace('(needs sudo)', ''))


class Report(unittest.TestCase):
    def test_personal_data_is_removed(self):
        text = ('anna@pi5-kitchen:~ $ ls /home/anna/x\nC:\\Users\\Anna\\y  Serial Number: HLLWM2B 192.168.1.20 aa:bb:cc:dd:ee:ff a.b@mail.com hf_abcdefghijklmnop\n'
                'USB\\VID_0B05&PID_1D6F\\R9ABC123 | Code 10')
        out = report.redact(text, names=['anna', 'pi5-kitchen'])
        for bad in ('anna', 'Anna', 'pi5-kitchen', 'HLLWM2B', '192.168', 'aa:bb', 'mail.com', 'hf_abc', 'R9ABC123'):
            self.assertNotIn(bad, out)
        self.assertIn('Code 10', out)

    def test_versions_and_pcie_addresses_stay(self):
        text = '0001:01:00.0 1e60:2864 kernel 6.12.47+rpt, 6.18.40.1-microsoft-standard hailort 4.23.0'
        self.assertEqual(report.redact(text, names=[]), text)

    def test_text_output_marks_changes(self):
        out = report.as_text(diagnose(CASES[0][1]))
        self.assertIn('Most likely cause', out)
        self.assertIn('<- changes the system', out)
        self.assertIn('Source: https://', out)


class Run(unittest.TestCase):
    def go(self, code, *more):
        with contextlib.redirect_stdout(io.StringIO()) as live:
            parts, failed = runner.run_command([sys.executable, '-c', code, *more])
        return dict(parts), failed, live.getvalue()

    def test_command_output_and_exit_code_are_kept(self):
        d, failed, live = self.go('import sys; print("one"); print("HAILO_TIMEOUT(4)", file=sys.stderr); sys.exit(3)', '--hef', 'gone.hef')
        self.assertTrue(failed)
        self.assertIn('exit code 3', d['result'])
        self.assertEqual(d['output'], 'one\nHAILO_TIMEOUT(4)')
        self.assertIn('HAILO_TIMEOUT', live)
        self.assertIn('--hef gone.hef', d['command'])
        self.assertIn('does not exist', d['model file gone.hef'])

    def test_long_output_keeps_the_start_and_the_end(self):
        d, failed, _ = self.go('print("first"); [print("x", i) for i in range(5000)]; print("last")')
        self.assertFalse(failed)
        self.assertTrue(d['output'].startswith('first') and d['output'].endswith('last'))
        self.assertIn('lines left out', d['output'])
        self.assertLess(len(d['output'].split('\n')), 270)

    def test_only_new_log_lines_are_taken(self):
        with tempfile.TemporaryDirectory() as t:
            log, old = os.path.join(t, 'hailort.log'), os.environ.get('HAILORT_LOGGER_PATH')
            with open(log, 'w') as f:
                f.write('old line\n')
            os.environ['HAILORT_LOGGER_PATH'] = t
            try:
                d, _, _ = self.go(f'open({log!r}, "a").write("new line\\n")')
            finally:
                os.environ.pop('HAILORT_LOGGER_PATH') if old is None else os.environ.update(HAILORT_LOGGER_PATH=old)
        self.assertEqual(d['new lines in hailort.log'], 'new line')

    def test_unknown_program(self):
        parts, failed = runner.run_command(['no-such-program-xyz'])
        self.assertTrue(failed and 'not found' in parts[-1][1])

    def test_model_file_does_not_decide_the_chip(self):
        text = '== command\nx\n\n== model file a.hef\nArchitecture HEF was compiled for: HAILO8L\n\n' + PI_OK
        self.assertEqual(parse(text).chip, 'hailo8')

    def test_model_file_for_another_chip(self):
        for line, wrong in (('HEF Compatible for: HAILO10H', True), ('Architecture HEF was compiled for: HAILO8L', False), ('HEF Compatible for: HAILO8, HAILO8L', False)):
            d = diagnose('== model file a.hef\n' + line + '\n\n' + PI_OK)
            self.assertEqual(bool(d.best) and d.best.id == 'hef-wrong-chip', wrong, line)

    @unittest.skipIf(os.name == 'nt', 'needs process groups')
    def test_ctrl_c_ends_the_command_but_not_the_report(self):
        with tempfile.TemporaryDirectory() as t:
            env = dict(os.environ, PYTHONPATH=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
            p = subprocess.Popen([sys.executable, '-m', 'hailo_doctor', '--run', sys.executable, '-c', 'import time; print("frame 1"); time.sleep(60)'], cwd=t, env=env, stdout=subprocess.PIPE, start_new_session=True)
            while b'frame 1' not in p.stdout.readline():
                pass
            os.killpg(p.pid, signal.SIGINT)
            p.communicate(timeout=50)
            with open(os.path.join(t, 'hailo-report.md'), encoding='utf-8') as f:
                post = f.read()
        self.assertEqual(p.returncode, 0)
        self.assertIn('stopped with Ctrl+C', post)
        self.assertIn('frame 1', post)

    def test_healthy_device_but_failed_program(self):
        text = '== command\npython app.py\n\n== result\nexit code 1 after 2.0 s\n\n== output\nKeyError: 3\n\n' + PI_OK
        d = diagnose(text)
        self.assertTrue(cli._healthy(d))
        self.assertIn('look at the program', report.as_text(d, True, True))


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(list(args)), 0)
        return out.getvalue()

    def test_json_from_a_file_in_any_encoding(self):
        for enc in ('utf-8', 'utf-8-sig', 'utf-16'):
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, 'log.txt')
                with open(p, 'w', encoding=enc) as f:
                    f.write(CASES[0][1])
                out = json.loads(self.run_cli('--text', p, '--json'))
            self.assertEqual((out['verdict'], out['findings'][0]['id']), ('diagnosis', 'driver-library-mismatch'))

    def test_run_writes_a_report_file(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'r.md')
            out = self.run_cli('--report', p, '--run', sys.executable, '-c', 'print("rtsp://me:pw123@cam/1 --token abc")')
            with open(p, encoding='utf-8') as f:
                post = f.read()
        self.assertIn('has ended', out)
        self.assertIn('== output', post)
        self.assertIn('What I wanted to do', post)
        self.assertNotIn('pw123', post)
        self.assertNotIn('--token abc', post)

    def test_missing_file_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            cli.main(['--text', 'no-such-file.txt'])
        self.assertEqual(e.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
