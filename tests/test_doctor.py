"""hailo_doctor: messages from real reports (shortened) and what the tool must say about them."""
import ast
import contextlib
import getpass
import glob
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from hailo_doctor import __main__ as cli, collect, diagnose, engine, report, runner  # noqa: E402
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
    ('hailort-missing', "[info] HailoRT Version: Not Installed\nModuleNotFoundError: No module named 'hailo_platform'"),
    ('binding-broken', "ModuleNotFoundError: No module named 'hailo_platform.pyhailort._pyhailort'"),
    ('hef-incomplete', '[HailoRT] [error] HEF file length does not match'),
    ('wsl-driver', 'WSL2, Ubuntu 22.04: Failed to install PCIe driver to the DKMS tree of hailort-pcie-driver'),
]


def best(text):
    d = diagnose(text)
    return d.best.id if d.best else None


def tearDownModule():
    assert not engine.FAILED, engine.FAILED


class Diagnosis(unittest.TestCase):
    def test_one_broken_rule_does_not_stop_the_others(self):
        def broken(f):
            raise KeyError('x')
        with mock.patch.object(engine, 'RULES', [broken] + engine.RULES), mock.patch.object(engine, 'FAILED', []), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(best('HAILO_DEVICE_IN_USE(73)'), 'device-busy')
            self.assertIn('"broken" failed', err.getvalue())

    def test_known_messages(self):
        for want, text in CASES:
            with self.subTest(want):
                self.assertEqual(best(text), want)

    def test_says_unknown_instead_of_guessing(self):
        for text in ('', 'hello', 'My Hailo does not work, please help', 'How do I draw thicker boxes in the detection example?', '\x00\xff' * 50):
            with self.subTest(text[:20]):
                self.assertIsNone(best(text))
        self.assertTrue(diagnose('My Hailo does not work').missing)

    def test_a_guess_is_called_a_guess(self):
        said = diagnose(CASES[0][1])
        self.assertEqual(said.to_dict()['findings'][0]['confidence'], 'stated')
        self.assertNotIn('guess', report.as_text(said))
        d = diagnose('Driver and library version mismatch, my Hailo-8 does not start')
        self.assertEqual(d.to_dict()['findings'][0]['confidence'], 'possible')
        self.assertEqual(d.to_dict()['verdict'], 'unknown')
        self.assertTrue(d.missing)
        for words in ('I do not know the cause', 'Worth checking: ', 'This is a guess'):
            self.assertIn(words, report.as_text(d))
        self.assertNotIn('What the output says', report.as_text(d))

    def test_a_kernel_error_number_is_not_a_hailort_status(self):
        for n in (2, 12, 17, 19, 22):
            self.assertEqual(diagnose(f'hailo: probe of 0001:01:00.0 failed with error -{n}').codes, [])
        self.assertEqual([c[0] for c in diagnose('[HailoRT] [error] failed with status=2').codes], [2])
        self.assertEqual([c[0] for c in diagnose('libhailort failed with error: 13 (HAILO_OPEN_FILE_FAILURE)').codes], [13])

    def test_the_stick_is_looked_for_on_usb(self):
        self.assertIn('lsusb', diagnose('My UGen300 does nothing on Ubuntu').missing)
        self.assertNotIn('lspci -nn', diagnose('My UGen300 does nothing on Ubuntu').missing)
        self.assertIn('lspci -nn', diagnose('My Hailo-8 does nothing on Ubuntu').missing)

    def test_text_about_something_else_gets_no_diagnosis(self):
        text = 'Raspberry Pi 5 with a dual board: both the SSD and the network card are not detected behind the PCIe switch'
        self.assertIsNone(best(text))
        self.assertIsNone(best('rpicam-apps build summary\n    enable_hailo         : disabled\n' + text))

    def test_a_harmless_line_is_not_a_cause(self):
        d = diagnose('hailo 0001:01:00.0: Failed to write file hailo/hailo8_board_cfg.bin')
        self.assertIsNone(d.best)
        self.assertIn('Not the cause: ', report.as_text(d))

    def test_another_board_is_not_raspberry_pi_os(self):
        text = 'I followed the Raspberry Pi guide on my Orange Pi 5 Plus: E: Unable to locate package hailo-all'
        self.assertEqual(best(text), 'package-only-on-pi')
        self.assertFalse(any('hailo-all' in x.text for x in diagnose(text).best.steps if x.kind == 'change'))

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

    def test_no_step_hides_a_changing_command_in_a_sentence(self):
        words = re.compile(r'\bsudo\b|make install|pip install|apt install|modprobe -|install\.sh|rm -')
        for path in glob.glob(os.path.join(os.path.dirname(collect.__file__), '*.py')):
            with open(path, encoding='utf-8') as fh:
                tree = ast.parse(fh.read())
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'note':
                    said = ' '.join(c.value for c in ast.walk(n) if isinstance(c, ast.Constant) and isinstance(c.value, str))
                    self.assertIsNone(words.search(said), f'{path}:{n.lineno}')

    def test_without_a_system_both_ways_to_reinstall_are_named(self):
        text = '[HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.23.0)'
        steps = lambda t: '\n'.join(s.text for s in diagnose(t).best.steps)      # noqa: E731
        for t, pi, other in ((text, True, True), (text + '\nRaspberry Pi 5', True, False), (text + '\nUbuntu 24.04', False, True), (text + '\nWindows 11', False, False)):
            self.assertEqual('--reinstall hailo-all' in steps(t), pi, t)
            self.assertEqual('dpkg -i' in steps(t), other, t)

    def test_nothing_is_deleted_from_the_kernel(self):
        x = diagnose('1e60:45c4\nDriver version (4.23.0) is different from library version (5.3.0)').best
        text = '\n'.join(s.text for s in x.steps)
        self.assertNotIn('-delete', text)
        self.assertIn('mv --backup=numbered', text)

    def test_same_number_other_meaning_in_version_4(self):
        for text, name in (('HailoRT-CLI version 4.23.0\nhailo failed with status 81', 'HAILO_OUT_OF_HOST_CMA_MEMORY'),
                           ('HailoRT-CLI version 5.5.0\nhailo failed with status 81', 'HAILO_RESOURCE_EXHAUSTED'),
                           ('HailoRT-CLI version 5.5.0\nHAILO_OUT_OF_HOST_CMA_MEMORY(81)', 'HAILO_OUT_OF_HOST_CMA_MEMORY')):
            self.assertEqual([c[1] for c in diagnose(text).codes], [name])

    def test_errors_of_other_programs_are_not_hailo_errors(self):
        for text in ('Error opening file /home/a/test.jpg', 'failed with error 13: Permission denied: /dev/ttyUSB0'):
            self.assertIsNone(best(text))
        self.assertEqual(best('[HailoRT] [error] Error opening file yolov8s.hef'), 'hef-missing')

    def test_recent_reports(self):
        self.assertEqual(best('AI HAT+ 2, HailoRT 5.1.1: every few hours inference stops in all processes. Thread in hailo_vdma_context_wait_for_interrupt'), '10h-stalls')
        self.assertIsNone(best('AI HAT+ 2, HailoRT 5.5.0: thread in hailo_vdma_context_wait_for_interrupt'))
        self.assertEqual(best('Hailo-10H 5.5.0: the device was in D3hot and never came back'), 'pcie-power-saving')

    def test_a_large_model_file_on_an_old_version(self):
        self.assertEqual(best('UGen300, HailoRT 5.3.0. Loading Qwen3-4B-Instruct-2507.hef: HAILO_HEF_FILE_CORRUPTED(91)'), 'hef-too-big-for-version')
        for text in ('UGen300, HailoRT 5.5.0. Loading Qwen3-4B-Instruct-2507.hef: HAILO_HEF_FILE_CORRUPTED(91)', 'AI HAT+ HailoRT 4.23.0 yolov8s.hef HAILO_HEF_FILE_CORRUPTED(91)'):
            self.assertNotEqual(best(text), 'hef-too-big-for-version')

    def test_a_very_long_text_does_not_take_minutes(self):
        t0 = time.monotonic()
        diagnose('hailo driver error ' * 6500)
        self.assertLess(time.monotonic() - t0, 10)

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

    def test_healthy_devices_stay_healthy(self):
        """Every one of these was once reported as a fault."""
        binding = 'hailo_platform 4.23.0 from /usr/lib/python3/dist-packages/hailo_platform/__init__.py'
        chatty = '== command\npython app.py\n\n== output\nfrigate container started, update your driver soon\nError opening file /home/a/test.jpg\nreboot needed after hours\n\n'
        for text in (PI_OK.replace(binding, 'hailo_platform is not visible to /home/a/venv/bin/python or /usr/bin/python3'),
                     PI_OK + '\n== secure boot\nSecureBoot enabled\n', chatty + PI_OK,
                     PI_OK.replace('trixie', 'trixie') + '\n== lsusb\nBus 002 Device 003: ID 0b05:1d6f ASUSTek UGen300\nii  hailort-usb-driver 5.5.0 all USB driver'):
            d = diagnose(text)
            self.assertEqual([x.id for x in d.findings if x.kind != 'harmless'], [], text[:200])
            self.assertTrue(cli._healthy(d))

    def test_old_firmware_is_not_healthy(self):
        d = diagnose(PI_OK.replace('Firmware Version: 4.23.0', 'Firmware Version: 4.19.0'))
        self.assertEqual(d.best.id, 'firmware-mismatch')
        self.assertFalse(cli._healthy(d))

    def test_no_lspci_does_not_mean_no_device(self):
        text = '== system\nDebian GNU/Linux 12\nLinux kernel 6.6.31 aarch64\ninside a container\n\n== PCIe link\n0000:01:00.0: 8.0 GT/s PCIe x1 (card: 8.0 GT/s PCIe x4)\n\n== loaded driver\nhailo_pci: 4.23.0 (loaded)\n\n== hailortcli --version\nhailortcli was not found'
        self.assertEqual(best(text), 'hailort-missing')

    def test_no_device_is_not_a_busy_device(self):
        text = ('== system\nUbuntu 24.04\nLinux kernel 6.8.0-50-generic x86_64\n\n== output\nthere are not enough free devices. requested: 1, found: 0\nHAILO_OUT_OF_PHYSICAL_DEVICES(74)\n\n'
                '== lspci -nn\n00:00.0 Host bridge [0600]: Intel [8086:4650]\n\n== packages\nii  hailort 5.5.0 amd64 HailoRT\nii  hailort-usb-driver 5.5.0 all USB driver\n\n== hailortcli --version\nHailoRT-CLI version 5.5.0')
        self.assertEqual(best(text), 'device-gone')

    def test_a_chip_that_hangs_beats_what_the_program_said(self):
        text = '== output\nHAILO_DEVICE_IN_USE(73)\n\n' + PI_OK.split('Executing on')[0] + '(no answer within 15 s)'
        self.assertEqual(best(text), 'chip-hangs')

    def test_steps_fit_the_system_and_the_chip(self):
        win = '== system\nWindows 11 build 26100 AMD64\n\n== devices\nHailo-8 | status OK | Code 0 | PCI\\VEN_1E60&DEV_2864\n\n== hailortcli --version\n'
        for text in (win + 'hailortcli was not found', win + 'HailoRT-CLI version 4.21.0\n[HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.21.0)',
                     win + 'HailoRT-CLI version 4.21.0\n\n== hailortcli scan\n(no answer within 15 s)'):
            steps = diagnose(text).best.steps
            self.assertTrue(steps)
            for s in steps:
                self.assertNotRegex(s.text, r'\b(?:sudo|apt|dkms|modinfo|dmesg|lspci)\b')
        ten = PI_OK.replace('1e60:2864', '1e60:45c4').replace('Hailo-8 AI', 'Hailo-10H AI').split('== loaded driver')[0] + '== loaded driver\nno Hailo driver is loaded\n\n== hailortcli --version\nHailoRT-CLI version 5.5.0'
        self.assertIn('sudo modprobe hailo1x_pci', [s.text for s in diagnose(ten).best.steps])

    def test_new_kernel_without_driver(self):
        text = PI_OK.replace('hailo_pci: 4.23.0 (loaded)', 'no Hailo driver is loaded\n\n== driver files for this kernel\nno Hailo driver is built for this kernel').split('== hailortcli fw')[0]
        self.assertEqual(best(text), 'driver-not-loaded')

    def test_device_without_hailort(self):
        text = PI_OK.split('== loaded driver')[0] + '== loaded driver\nno Hailo driver is loaded\n\n== hailortcli --version\nhailortcli was not found\n'
        self.assertEqual(best(text), 'hailort-missing')

    def test_nothing_connected(self):
        self.assertEqual(best('== system\nWindows 10 build 19045 AMD64\n\n== devices\nno Hailo device in Device Manager\n\n== hailortcli --version\nhailortcli was not found'), 'nothing-found')

    # From a UGen300 on Windows 10 while another process held the chip (12-28 notebook check, step 3).
    WIN_USB_BUSY = ('== system\nWindows 10 build 19045 AMD64\npython 3.10.11\n\n'
                    '== devices\nUGen300 USB AI Accelerator (Hailo-10H) | status OK | Code 0 | USB\\VID_0B05&PID_1D6F\\<removed>\n\n'
                    '== hailortcli --version\nHailoRT-CLI version 5.3.2\n\n== hailortcli scan\nHailo Devices:\n[-] Device: usb/001:003\n\n'
                    '== hailortcli fw-control identify\n'
                    '[HailoRT] [error] CHECK failed - Failed to open USB device, libusb error: LIBUSB_ERROR_ACCESS\n'
                    '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_LIBUSB_FAILURE(98) - Failed to connect to server\n')

    def test_usb_chip_held_by_another_program_on_windows(self):
        self.assertEqual(best(self.WIN_USB_BUSY), 'device-busy')

    def test_libusb_access_alone_is_only_worth_checking(self):
        d = diagnose('UGen300 on Windows 11\n[HailoRT] [error] CHECK failed - Failed to open USB device, libusb error: LIBUSB_ERROR_ACCESS')
        self.assertEqual((d.findings[0].id, d.sure), ('device-busy', False))

    def test_libusb_access_is_not_called_busy_elsewhere(self):
        linux = self.WIN_USB_BUSY.replace('Windows 10 build 19045 AMD64', 'Ubuntu 24.04 LTS\nLinux kernel 6.8.0 x86_64').replace(
            'UGen300 USB AI Accelerator (Hailo-10H) | status OK | Code 0 | USB\\VID_0B05&PID_1D6F\\<removed>', 'Bus 001 Device 003: ID 0b05:1d6f')
        self.assertNotEqual(best(linux), 'device-busy')                     # on Linux this is usually USB permissions
        lines = self.WIN_USB_BUSY.split('identify\n')[1]
        for place in ('UGen300 on Windows 11 with WSL2 (Ubuntu 22.04)\n', 'It works on my Windows 11 PC. On Ubuntu 24.04 I get this:\n'):
            self.assertNotEqual(best(place + lines), 'device-busy', place)
        broken = self.WIN_USB_BUSY.replace('status OK | Code 0', 'status Error | Code 28')
        self.assertNotEqual(best(broken), 'device-busy')                    # Device Manager reports a driver problem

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

    def test_a_process_that_cannot_be_killed_does_not_hold_us(self):
        with mock.patch.object(subprocess.Popen, 'kill', lambda self: None):
            t0 = time.monotonic()
            out = collect.run([sys.executable, '-c', 'import time; time.sleep(6)'], timeout=0.5)
        self.assertLess(time.monotonic() - t0, 5)
        self.assertIn('cannot be stopped', out)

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

    def test_every_known_kind_of_personal_data(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'redact_cases.json'), encoding='utf-8') as f:
            cases = json.loads(f.read().replace('\u00a6', ''))      # the mark keeps the invented keys from looking like real ones to a scanner
        self.assertGreater(len(cases), 100)
        for c in cases:
            with self.subTest(c['text'][:60]), mock.patch.object(getpass, 'getuser', lambda: c.get('account', 'nobody-here')):
                out = report.redact(c['text'], None if 'account' in c else c.get('names', []))
                self.assertEqual([x for x in c['remove'] if x in out], [], out)
                self.assertEqual([x for x in c['keep'] if x not in out], [], out)

    def test_nothing_is_removed_from_a_healthy_report(self):
        self.assertEqual(report.redact(PI_OK, names=[]), PI_OK)

    def test_versions_and_pcie_addresses_stay(self):
        text = '0001:01:00.0 1e60:2864 kernel 6.12.47+rpt, 6.18.40.1-microsoft-standard hailort 4.23.0'
        self.assertEqual(report.redact(text, names=[]), text)

    def test_text_output_marks_changes(self):
        out = report.as_text(diagnose(CASES[0][1]))
        self.assertIn('What the output says', out)
        self.assertIn('<- changes the system', out)
        self.assertIn('Source: https://', out)


class Run(unittest.TestCase):
    def go(self, code, *more):
        with contextlib.redirect_stdout(io.StringIO()) as live:
            parts, failed = runner.run_command([sys.executable, '-c', code, *more])
        return dict(parts), failed, live.getvalue()

    def test_why_a_command_was_not_found(self):
        self.assertIn('env FOO=1', dict(runner.run_command(['FOO=1', 'python'])[0])['result'])
        self.assertIn('not found', dict(runner.run_command(['no-such-program'])[0])['result'])

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_exe_may_be_left_out_after_a_folder(self):
        with tempfile.TemporaryDirectory() as d:
            name = os.path.join(d, 'my_app')
            open(name + '.exe', 'wb').close()
            self.assertEqual(collect.find(name).lower(), (name + '.exe').lower())

    @unittest.skipUnless(os.name != 'nt' and shutil.which('gcc') and shutil.which('stdbuf'), 'needs Linux, gcc and stdbuf')     # on Windows such lines can be lost, see README
    def test_the_lines_before_a_crash_of_a_c_program(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'a.c'), 'w') as f:
                f.write('#include <stdio.h>\n#include <stdlib.h>\nint main(){puts("before the crash");abort();}')
            subprocess.run(['gcc', os.path.join(d, 'a.c'), '-o', os.path.join(d, 'a')], check=True)
            with contextlib.redirect_stdout(io.StringIO()):
                parts, failed = runner.run_command([os.path.join(d, 'a')])
        self.assertTrue(failed)
        self.assertIn('before the crash', dict(parts)['output'])
        self.assertIn('SIGABRT', dict(parts)['result'])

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

    def test_carriage_returns_do_not_swallow_lines(self):
        d, _, _ = self.go('import sys; sys.stdout.buffer.write(b"found 1 device\\r\\r\\n 10%\\r 50%\\r100%\\r")')
        self.assertEqual(d['output'], 'found 1 device\n100%')

    def test_a_program_that_prints_an_emoji_still_works(self):
        with mock.patch.dict(os.environ):
            os.environ.pop('PYTHONIOENCODING', None)
            os.environ.pop('PYTHONUTF8', None)
            d, failed, _ = self.go('print("\\u2705 \\u4e2d\\u6587 done")')
        self.assertFalse(failed, d)
        self.assertIn('done', d['output'])

    def test_a_program_left_behind_does_not_hold_the_report(self):
        t0 = time.monotonic()
        d, failed, _ = self.go('import subprocess, sys; subprocess.Popen([sys.executable, "-c", "import time; time.sleep(12)"]); print("main ends")')
        self.assertLess(time.monotonic() - t0, 9)
        self.assertEqual((failed, d['output']), (False, 'main ends'))

    def test_hours_of_output_do_not_fill_the_memory(self):
        o = runner.Output()
        for _ in range(300):
            o.feed(b'x' * 99_999 + b'\n' + b'progress\r' * 5_000)
        self.assertLess(len(o.rest) + sum(map(len, o.head)) + sum(map(len, o.tail)), 400_000)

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

    def test_the_two_log_files_say_the_same_thing_once(self):
        """HailoRT writes each message into two files, and one of them also names the process."""
        one = '[2026-12-28 02:21:41.173] [18188] [HailoRT] [info] [vdevice.cpp:229] Creating vdevice'
        two = one.replace('] [18188]', '] [12948] [18188]')
        self.assertEqual(runner._same(one), runner._same(two))
        self.assertNotEqual(runner._same(one), runner._same(two.replace('Creating', 'Closing')))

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
            p = subprocess.Popen([sys.executable, '-m', 'hailo_doctor', '--run', sys.executable, '-c', 'import time; print("frame 1"); time.sleep(60)'], cwd=t, env=env, stdout=subprocess.PIPE, start_new_session=True,
                                 preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))     # a shell starts background jobs with Ctrl+C switched off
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

    def test_ctrl_c_during_the_check_does_not_cost_the_report(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(collect, 'sections', side_effect=KeyboardInterrupt):
            p = os.path.join(d, 'r.md')
            self.run_cli('--report', p, '--run', sys.executable, '-c', 'print("kept 123")')
            with open(p, encoding='utf-8') as f:
                text = f.read()
        self.assertIn('kept 123', text)
        self.assertIn('stopped with Ctrl+C', text)

    def test_json_and_a_report_file_together(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(collect, 'sections', lambda p=None: [('system', 'Debian')]):
            p = os.path.join(d, 'r.md')
            out = json.loads(self.run_cli('--json', '--report', p))
            self.assertTrue(os.path.getsize(p))
        self.assertTrue(out['report_file'])

    def test_a_file_name_that_is_not_text(self):
        with tempfile.TemporaryDirectory() as d:
            p = cli._save(os.path.join(d, 'r.md'), 'caf\udce9.mp4')
            self.assertTrue(os.path.getsize(p))

    def test_a_healthy_report_of_somebody_else(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'r.md')
            with open(p, 'w', encoding='utf-8') as f:
                f.write(report.markdown(PI_OK, 'x'))
            self.assertIn('No problem found', self.run_cli('--text', p))
            self.assertEqual(json.loads(self.run_cli('--text', p, '--json'))['verdict'], 'healthy')

    def test_backticks_in_the_output_do_not_end_the_block(self):
        self.assertIn('\n`````text\n', report.markdown('a\n````\nb', 'x'))

    def test_a_reader_that_goes_away(self):
        """hailo-doctor --run ... | head -1: the program must not block, and the report must be written."""
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'r.md')
            root = os.path.dirname(os.path.dirname(os.path.abspath(collect.__file__)))
            q = subprocess.Popen([sys.executable, '-m', 'hailo_doctor', '--report', p, '--run', sys.executable, '-c', 'for i in range(60000): print("line", i)'],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=root)
            q.stdout.readline()
            q.stdout.close()
            err = q.stderr.read()
            q.stderr.close()
            self.assertEqual((q.wait(100), err), (0, b''))
            with open(p, encoding='utf-8') as f:
                self.assertIn('line 59999', f.read())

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

    def test_json_holds_no_serial_number(self):
        text = '== system\nWindows 11 build 26100 AMD64\n\n== devices\nUGen300 | status OK | Code 0 | USB\\VID_0B05&PID_1D6F\\R9ABC123456\n\n== hailortcli --version\nhailortcli was not found'
        with mock.patch.object(collect, 'as_text', lambda parts: text), mock.patch.object(collect, 'sections', lambda *a: []):
            out = self.run_cli('--json')
        self.assertNotIn('R9ABC123456', out)
        self.assertEqual(json.loads(out)['findings'][0]['id'], 'hailort-missing')

    def test_options_of_the_command_are_not_ours(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'r.md')
            for extra in ([], ['--']):
                out = self.run_cli('--report', p, '--run', *extra, sys.executable, '-c', 'import sys; print("got", sys.argv[1:])', '--json', '--version')
                self.assertIn("got ['--json', '--version']", out)

    def test_an_old_report_is_kept_and_a_bad_path_is_told_first(self):
        here = os.getcwd()
        with tempfile.TemporaryDirectory() as t:
            os.chdir(t)
            try:
                self.assertEqual(cli._report_path(), 'hailo-report.md')
                self.assertEqual(os.listdir(t), [])
                open('hailo-report.md', 'w').close()
                self.assertRegex(cli._report_path(), r'^hailo-report-\d{8}-\d{6}\.md$')
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit), mock.patch.object(runner, 'run_command', lambda c: self.fail('it ran')):
                    cli.main(['--report', os.path.join(t, 'no', 'r.md'), '--run', sys.executable, '-c', '1'])
            finally:
                os.chdir(here)

    def test_missing_file_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            cli.main(['--text', 'no-such-file.txt'])
        self.assertEqual(e.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
