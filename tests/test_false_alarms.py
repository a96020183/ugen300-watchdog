"""Computers on which everything works, and programs that print something alarming about another thing. Every diagnosis here would be a false alarm."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from hailo_doctor import collect, diagnose  # noqa: E402
from hailo_doctor.__main__ import _healthy  # noqa: E402

PI = """== system
Debian GNU/Linux 13 (trixie)
Raspberry Pi 5 Model B Rev 1.0
Linux kernel 6.12.47+rpt-rpi-2712 aarch64
python 3.13.5

== lspci -nn
0001:00:00.0 PCI bridge [0604]: Broadcom Inc. and subsidiaries BCM2712 PCIe Bridge [14e4:2712] (rev 21)
0001:01:00.0 Co-processor [0b40]: Hailo Technologies Ltd. Hailo-8 AI Processor [1e60:2864] (rev 01)
0002:00:00.0 PCI bridge [0604]: Broadcom Inc. and subsidiaries BCM2712 PCIe Bridge [14e4:2712] (rev 21)
0002:01:00.0 Ethernet controller [0200]: Raspberry Pi Ltd RP1 PCIe 2.0 South Bridge [1de4:0001]

== PCIe link
0001:01:00.0: 8.0 GT/s PCIe x1 (card: 8.0 GT/s PCIe x4)

== config.txt
dtparam=pciex1_gen=3

== vcgencmd get_throttled
throttled=0x0   (no undervoltage since the start)

== loaded driver
hailo_pci: 4.23.0 (loaded)

== driver files for this kernel
updates/dkms/hailo_pci.ko.xz
kernel/drivers/media/pci/hailo/hailo_pci.ko.xz

== dkms status
hailo_pci/4.23.0, 6.12.47+rpt-rpi-2712, aarch64: installed

== packages
ii  hailo-all               5.1.0    all     Hailo support
ii  hailo-tappas-core       5.1.0    arm64   TAPPAS
ii  hailofw                 4.23.0-1 all     firmware
ii  hailort                 4.23.0   arm64   HailoRT
ii  hailort-pcie-driver     4.23.0   all     driver
ii  python3-hailort         4.23.0-1 arm64   python

== /lib/firmware/hailo
hailo8_fw.4.23.0.bin
hailo8_fw.bin

== kernel log
[    3.100000] hailo: Init module. driver version 4.23.0
[    3.200000] hailo 0001:01:00.0: Probing on: 1e60:2864...
[    3.300000] hailo 0001:01:00.0: Failed to write file hailo/hailo8_board_cfg.bin
[    3.400000] hailo 0001:01:00.0: Firmware was loaded successfully
[    3.410000] hailo 0001:01:00.0: Probing: Added board 1e60-2864, /dev/hailo0

== hailortcli --version
HailoRT-CLI version 4.23.0

== hailortcli scan
Hailo Devices:
[-] Device: 0001:01:00.0

== python binding
hailo_platform 4.23.0 from /usr/lib/python3/dist-packages/hailo_platform/__init__.py

== hailortcli fw-control identify
Executing on device: 0001:01:00.0
Identifying board
Control Protocol Version: 2
Firmware Version: 4.23.0 (release,app,extended context switch buffer)
Logger Version: 0
Board Name: Hailo-8
Device Architecture: HAILO8
Serial Number: <removed>
Part Number: HM218B1C2FAE
Product Name: HAILO-8 AI ACC M.2 M KEY MODULE EXT TEMP
"""

LAPTOP_USB = """== system
Ubuntu 24.04.1 LTS
Linux kernel 6.8.0-50-generic x86_64
python 3.12.3

== lspci -nn
00:00.0 Host bridge [0600]: Intel Corporation 8th Gen Core Processor Host Bridge/DRAM Registers [8086:3ed0] (rev 08)
00:02.0 VGA compatible controller [0300]: Intel Corporation CoffeeLake-U GT3e [Iris Plus Graphics 655] [8086:3ea5] (rev 01)
00:14.0 USB controller [0c03]: Intel Corporation Cannon Point-LP USB 3.1 xHCI Controller [8086:9ded] (rev 30)
00:1d.0 PCI bridge [0604]: Intel Corporation Cannon Point-LP PCI Express Root Port #9 [8086:9db0] (rev f0)
01:00.0 Network controller [0280]: Qualcomm Atheros QCA6174 802.11ac Wireless Network Adapter [168c:003e] (rev 32)
02:00.0 Non-Volatile memory controller [0108]: Samsung Electronics Co Ltd NVMe SSD Controller SM981/PM981/PM983 [144d:a808]

== lsusb
Bus 002 Device 003: ID 0b05:1d6f ASUSTek Computer, Inc. UGen300

== loaded driver
no Hailo driver is loaded

== driver files for this kernel
no Hailo driver is built for this kernel

== packages
ii  hailort                 5.5.0   amd64   HailoRT
ii  hailort-usb-driver      5.5.0   all     USB driver

== kernel log
(no line about Hailo)

== hailort.service
inactive

== secure boot
SecureBoot enabled

== hailortcli --version
HailoRT-CLI version 5.5.0

== hailortcli scan
Hailo Devices:
[-] Device: usb/2:3

== python binding
hailo_platform 5.5.0 from /home/anna/venv/lib/python3.12/site-packages/hailo_platform/__init__.py

== hailortcli fw-control identify
Executing on device: usb/2:3
Firmware Version: 5.5.0 (release,app)
Device Architecture: HAILO10H
"""
WIN = """== system
Windows 11 build 26100 AMD64
python 3.11.9

== devices
ASUS UGen300 | status OK | Code 0 | USB\\VID_0B05&PID_1D6F\\R9ABC123456
Hailo-10H USB | status OK | Code 0 | USB\\VID_0B05&PID_1D6F&MI_00\\7&2C
driver version 5.3.2.0 (Hailo-10H USB)

== hailortcli --version
HailoRT-CLI version 5.3.2

== hailortcli scan
Hailo Devices:
[-] Device: usb/1:4

== python binding
hailo_platform 5.3.2 from C:\\Users\\Anna\\venv\\Lib\\site-packages\\hailo_platform\\__init__.py

== hailortcli fw-control identify
Executing on device: usb/1:4
Firmware Version: 5.3.2 (release,app)
Device Architecture: HAILO10H
"""
PC8 = PI.replace('Debian GNU/Linux 13 (trixie)\nRaspberry Pi 5 Model B Rev 1.0\nLinux kernel 6.12.47+rpt-rpi-2712 aarch64\npython 3.13.5', 'Ubuntu 24.04.1 LTS\nLinux kernel 6.8.0-50-generic x86_64\npython 3.12.3') \
    .replace('== PCIe link', '01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GB203 [GeForce RTX 5080] [10de:2c02] (rev a1)\n\n== PCIe link').replace('== config.txt\ndtparam=pciex1_gen=3\n\n== vcgencmd get_throttled\nthrottled=0x0   (no undervoltage since the start)\n\n', '').replace('rpt-rpi-2712', 'generic')



def run(base, out, cmd='python app.py', result='exit code 0 after 2.0 s', extra=''):
    return f'== command\n{cmd}\n\n== result\n{result}\n\n== output\n{out}\n\n{extra}' + base


RUN8 = """Running streaming inference (yolov8s.hef):
  Transform data: true
    Type:      auto
    Quantized: true
Network yolov8s/yolov8s: 100% | 2460 | FPS: 491.47 | ETA: 00:00:00
> Inference result:
 Network group: yolov8s
    Frames count: 2460
    FPS: 491.48
    Send Rate: 4831.33 Mbit/s
    Recv Rate: 4801.31 Mbit/s"""

CASES = [
    ('PI', PI), ('LAPTOP_USB', LAPTOP_USB), ('WIN', WIN), ('PC8', PC8),
    ('USB laptop without lsusb (usbutils not installed)', LAPTOP_USB.replace('== lsusb\nBus 002 Device 003: ID 0b05:1d6f ASUSTek Computer, Inc. UGen300\n\n', '')),
    ('USB, no lsusb, minimal lspci (cloud/VM/container)', LAPTOP_USB.replace('== lsusb\nBus 002 Device 003: ID 0b05:1d6f ASUSTek Computer, Inc. UGen300\n\n', '').replace('01:00.0 Network controller [0280]: Qualcomm Atheros QCA6174 802.11ac Wireless Network Adapter [168c:003e] (rev 32)\n', '')),
    ('PI: hailortcli run', run(PI, RUN8, 'hailortcli run yolov8s.hef')),
    ('PI: old firmware error, then module reloaded', PI.replace('[    3.100000] hailo: Init module. driver version 4.23.0', '[    2.100000] hailo: Init module. driver version 4.23.0\n[    2.200000] hailo 0001:01:00.0: Failed to write file hailo/hailo8_fw.bin\n[    2.300000] hailo 0001:01:00.0: Failed writing firmware files. err -2\n[    2.4] hailo: Exit module.\n[   60.100000] hailo: Init module. driver version 4.23.0')),
    ('PI: first load timed out, reload worked', PI.replace('[    3.100000] hailo: Init module. driver version 4.23.0', '[    2.100000] hailo: Init module. driver version 4.23.0\n[    2.200000] hailo 0001:01:00.0: Timeout waiting for firmware file\n[    2.300000] hailo 0001:01:00.0: Failed activating board -110\n[   60.100000] hailo: Init module. driver version 4.23.0')),
    ('PI: driver upgraded without reboot (modprobe -r / modprobe)', PI.replace('[    3.100000] hailo: Init module. driver version 4.23.0', '[    2.100000] hailo: Init module. driver version 4.20.0\n[   59.1] hailo: Exit module.\n[   60.100000] hailo: Init module. driver version 4.23.0')),
    ('PC: AER corrected from the Wi-Fi card', PC8.replace('[    3.200000]', '[    3.150000] pcieport 0000:00:1c.0: AER: Corrected error message received from 0000:03:00.0\n[    3.200000]')),
    ('PC RTX5080 + output optimiz+support', run(PC8, 'onnxruntime: graph optimization level 3\nCPU supports AVX2\n12 frames ok')),
    ('PC RTX5080 + error word', run(PC8, 'optimized model loaded, error rate 0.02')),
    ('WIN: user program ends with exit code 10', run(WIN, 'done', result='exit code 10 after 2.0 s')),
    ('WIN: sql rollback', run(WIN, 'sqlite: transaction rolled back, retrying')),
    ('WIN: number 1603', run(WIN, 'frame 1603 processed')),
    ('WIN: link down', run(WIN, 'eth0 link down, using wifi')),
    ('WIN: freez', run(WIN, 'Freeze support enabled')),
    ('403 other server', run(PI, 'requests.exceptions.HTTPError: 403 Client Error: Forbidden for url: https://api.example.com/v1/events', result='exit code 1 after 2.0 s')),
    ('404/403 camera', run(PI, 'camera answered HTTP 403, trying digest login\nstream ok')),
    ('mic device in use', run(PI, 'ALSA: audio device already in use, skipping sound')),
    ('chromedriver not found', run(PI, 'selenium: driver not found, using requests')),
    ('nvidia driver not found', run(PC8, 'UserWarning: CUDA initialization: Found no NVIDIA driver\nNVIDIA driver not found, using cpu')),
    ('VA driver', run(PI, 'libva info: va_openDriver() returns -1\nVAAPI driver not loaded, software decoding')),
    ('xformers triton', run(PC8, "WARNING: some optimizations will not be enabled. Error caught was: No module named 'triton'")),
    ('optional import', run(PI, "No module named 'tflite_runtime' - falling back to tensorflow\nrunning")),
    ('inference failed code', run(PI, 'cloud inference failed with status code 13, retrying\nok')),
    ('hailo path status', run(PI, '/home/a/hailo-app/upload.sh failed with error 13\nok')),
    ('hailo path status 4', run(PI, '/home/a/hailo-app/upload.sh: curl failed with status 74\nok')),
    ('container mp4 on windows', run(WIN, 'unknown container format, trying mp4')),
    ('install.sh + Permission denied', run(PI, 'run install.sh to update\nopen /dev/ttyUSB0: Permission denied')),
    ('class + train', run(PI, 'only one class detected in this frame\nmodel trained on custom data')),
    ('performance drop reboot', run(LAPTOP_USB, 'fps drop detected after 3 minutes\nok')),
    ('hot plug msg', run(PI, 'hotplug: camera removed\ncamera back')),
    ('secure boot fail', run(LAPTOP_USB, 'fail count: 0')),
    ('bad opencv headers', run(PI, 'gst_parse: headers missing in stream, kernel header')),
    ('DISPLAY', run(PI, 'cannot open display: :0')),
    ('D3cold laptop', LAPTOP_USB.replace('(no line about Hailo)', 'nvidia 0000:01:00.0: AER: aer_status D3cold')),
    ('PI ollama', run(PI, 'cannot connect to ollama, not using accelerator')),
    ('Queue', run(PI, 'warning: frame queue in the pipeline is full, dropping')),
    ('UnicodeEncodeError caught', run(PI, "UnicodeEncodeError: 'ascii' codec can't encode")),
    ('glibc', run(PI, "/lib/libm.so.6: version `GLIBC_2.38' not found (required by libfoo.so)")),
    ('HAILO env printed', run(PI, 'HAILO_TIMEOUT=30\nHAILO_MONITOR=1\nstarted')),
    ('source code name', run(PI, 'retry on HAILO_TIMEOUT enabled\nok')),
    ('retry busy handled', run(PI, 'device_in_use=False, device in use: False')),
]


BROKEN = [      # (expected id, base, output): what the program says about Hailo itself still counts
    ('hef-missing', PI, '[HailoRT] [error] Error opening file yolov8n.hef'),
    ('device-busy', PI, '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_DEVICE_IN_USE(73)'),
    ('venv', PI, "ModuleNotFoundError: No module named 'hailo_platform'"),
    ('driver-library-mismatch', PI, '[HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.23.0)'),
]


class FalseAlarms(unittest.TestCase):
    def test_nothing_is_wrong(self):
        for name, text in CASES:
            with self.subTest(name):
                d = diagnose(text)
                self.assertEqual([(x.id, x.score) for x in d.findings], [])
                self.assertTrue(_healthy(d))

    def test_what_is_wrong_is_still_found(self):
        for want, base, out in BROKEN:
            with self.subTest(want):
                d = diagnose(run(base, out, result='exit code 1 after 2.0 s'))
                self.assertEqual(d.best and d.best.id, want)

    def test_a_program_cannot_print_one_of_our_headings(self):
        text = collect.as_text([('command', 'python app.py'), ('result', 'exit code 0'), ('output', 'start\n== stage 2\nstreaming stopped, reason not-negotiated (-4)')]) + '\n\n' + PI
        self.assertIsNone(diagnose(text).best)


if __name__ == '__main__':
    unittest.main()
