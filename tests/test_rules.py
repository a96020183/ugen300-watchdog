"""hailo_doctor: at least one example for every finding of every rule. A new rule without an example here fails the test."""
import inspect
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
from hailo_doctor import diagnose, engine  # noqa: E402
from hailo_doctor.base import RULES  # noqa: E402
from hailo_doctor.facts import parse  # noqa: E402
from test_false_alarms import LAPTOP_USB, PI, WIN  # noqa: E402

LSPCI = '0000:01:00.0 Co-processor: Hailo Technologies Ltd. Hailo-8 AI Processor (rev 01)\n'
PI_NO_DRIVER = PI.split('== loaded driver')[0] + '== loaded driver\nno Hailo driver is loaded\n\n== packages\nii  hailort  4.23.0  arm64  HailoRT\n\n== hailortcli --version\nHailoRT-CLI version 4.23.0\n'
PC_NOTHING = LAPTOP_USB.split('== lsusb')[0] + '== loaded driver\nno Hailo driver is loaded\n\n== hailortcli --version\nhailortcli was not found\n'
WIN_GONE = WIN.split('== devices')[0] + '== devices\nno Hailo device in Device Manager\n\n== hailortcli --version\nHailoRT-CLI version 5.3.2\n\n== hailortcli scan\nHailo devices not found\n'

CASES = [   # (rule, expected id, text). The texts are made up: the message itself, in the words of a short post
    # rules_device
    ('driver_build', 'wsl-driver', 'I installed the hailort-pcie-driver package inside WSL2, and there is no /dev/hailo0'),
    ('driver_build', 'driver-kernel', "hailo1x_pci: error: implicit declaration of function 'del_timer_sync'\nuname -r: 6.17.0-8-generic"),
    ('driver_build', 'driver-kernel', 'Building hailo_pci/4.17.0 for kernel 6.8.0-50-generic\nDKMS: build failed'),
    ('driver_build', 'no-headers', 'Error! Your kernel headers for kernel 6.12.47+rpt-rpi-2712 cannot be found.\nThe hailo_pci module was not built'),
    ('driver_build', 'driver-build', 'dpkg: error processing package hailort-pcie-driver (--configure):\n installed hailort-pcie-driver package post-installation script subprocess returned error exit status 1'),
    ('secure_boot', 'secure-boot', "modprobe: ERROR: could not insert 'hailo_pci': Key was rejected by service"),
    ('secure_boot', 'secure-boot', 'Secure Boot is enabled on this PC, and modprobe hailo_pci fails'),
    ('firmware_file_missing', 'firmware-file-missing', 'hailo 0000:01:00.0: Failed to write file hailo/hailo8_fw.bin'),
    ('firmware_file_missing', 'firmware-file-missing', 'hailo1x 0001:01:00.0: Failed writing SOC FIRST_STAGE firmware files. err -2'),
    ('firmware_boot', 'hardware', 'hailortcli logs runtime on the Hailo-10H: DDR failed'),
    ('firmware_boot', 'pcie-link', 'hailo 0000:01:00.0: Timeout waiting for soft reset, boot status 4294967295'),
    ('firmware_boot', 'firmware-boot-timeout', 'hailo 0000:01:00.0: Timeout waiting for firmware file\nhailo 0000:01:00.0: Failed activating board -110'),
    ('firmware_boot', 'board-9-memory', 'hailo1x: Init module. driver version 5.3.0\nhailo1x 0000:01:00.0: Board SKU-ID is: 9\nhailo1x 0000:01:00.0: Failed writing SOC firmware on stage 2'),
    ('link_down_after_fw', 'pcie-power-saving', 'hailo1x 0000:01:00.0: Probing on: 1e60:45c4\nhailo1x 0000:01:00.0: Unable to change power state from D3hot to D0, device inaccessible'),
    ('link_down_after_fw', 'pcie-power-saving', 'Hailo-10H: the PCIe link goes down after the firmware has started\npcieport 0000:00:1c.0: DPC: containment event'),
    ('virtual_machine', 'vm-passthrough', 'Hailo-8 in a Proxmox VM with PCIe passthrough: after a restart of the guest the driver fails'),
    ('virtual_machine', 'vm-passthrough', 'PCIe passthrough to a VM, guest driver hailo_pci 4.19.0: the chip hangs at the first command'),
    ('not_on_pcie', 'usb-nvme-adapter', 'Hailo-8 module in a USB to NVMe adapter: lspci does not show it'),
    ('not_on_pcie', 'not-on-pcie', 'My Hailo-8 is in the second slot of this PC\n00:00.0 Host bridge: Intel Corporation Device 4650\n00:1f.3 Audio device: Intel Corporation Device 7ad0'),
    ('not_on_pcie', 'not-on-pcie', 'Raspberry Pi 5 with the AI HAT+: lspci does not list the Hailo'),
    ('adapter_card', 'pcie-adapter', 'Four Hailo-8 modules on one PCIe card without bifurcation: only one works'),
    ('driver_not_loaded', 'driver-not-loaded', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_DRIVER_NOT_INSTALLED(64)'),
    ('driver_not_loaded', 'driver-not-loaded', LSPCI + "[HailoRT] [error] Can't find hailo pcie class, this may happen if the driver is not installed\nThis started after a kernel update"),
    ('not_attached', 'not-attached', LSPCI + 'hailortcli fw-control identify prints nothing'),
    ('desc_page_size', 'desc-page-size', '[HailoRT] [error] CHECK failed - max_desc_page_size given 16384 is bigger than hw max desc page size 4096'),
    ('harmless_logs', 'harmless-log', 'hailo 0001:01:00.0: Failed to write file hailo/hailo8_fw_cfg.bin'),
    ('harmless_logs', 'pcie-corrected', 'hailo 0000:01:00.0: PCIe Bus Error: severity=Corrected, type=Physical Layer'),
    # rules_live, seen on a real UGen300
    ('device_busy', 'device-busy', 'UGen300 on Windows 11\n[HailoRT] [error] CHECK failed - Failed to open USB device, libusb error: LIBUSB_ERROR_ACCESS\nstatus=HAILO_LIBUSB_FAILURE(98)'),
    ('stick_refuses', 'stick-refuses', '[HailoRT] [error] CHECK_SUCCESS failed with status=12133 - Failed to connect to USB device on port HAILO_INVALID_OPERATION(6)'),
    ('stick_permission', 'stick-permission', 'UGen300 on Ubuntu 24.04\n[HailoRT] [error] CHECK failed - Failed to open USB device, libusb error: LIBUSB_ERROR_ACCESS'),
    ('run_is_not_for_this_chip', 'use-run2', '[HailoRT CLI] [error] CHECK failed - The "run" command is not supported for this device type! Use "run2" instead.'),
    ('weak_usb_port', 'weak-usb-port', '[HailoRT] [warning] USB-C source electrical current advertised: 1.5A. The module may run in reduced-performance mode.'),
    # rules_install
    ('python_import', 'binding-broken', "ModuleNotFoundError: No module named 'hailo_platform.pyhailort._pyhailort'"),
    ('python_import', 'hailort-missing', "[info] HailoRT Version: Not Installed\nModuleNotFoundError: No module named 'hailo_platform'"),
    ('python_import', 'python-name', "ModuleNotFoundError: No module named 'pyhailort'"),
    ('python_import', 'dfc-missing', "ModuleNotFoundError: No module named 'hailo_sdk_client'"),
    ('python_import', 'venv', "ModuleNotFoundError: No module named 'hailo_apps'"),
    ('python_import', 'venv', "ModuleNotFoundError: No module named 'hailo'"),
    ('python_import', 'venv', "Raspberry Pi 5, AI HAT+ 2\nModuleNotFoundError: No module named 'hailo_platform'"),
    ('python_import', 'venv', "Windows 11, Hailo-8\nModuleNotFoundError: No module named 'hailo_platform'"),
    ('wheel', 'wrong-python', 'ERROR: hailort-4.23.0-cp311-cp311-linux_aarch64.whl is not a supported wheel on this platform.'),
    ('other_python', 'wrong-python', 'Raspberry Pi 5, hailo-apps, conda with Python 3.9: install.sh stops, python package not found'),
    ('numpy2', 'numpy', 'A module that was compiled using NumPy 1.x cannot be run in NumPy 2.1.0 as it may crash.\n  File "_pyhailort.cpython-311.so"'),
    ('numpy2', 'numpy', 'hailort 4.23.0 requires numpy<2, but you have numpy 2.2.6 which is incompatible.'),
    ('no_hailortcli', 'hailort-missing', 'bash: hailortcli: command not found'),
    ('no_hailortcli', 'hailort-missing', "'hailortcli' is not recognized as an internal or external command"),
    ('command_from_venv', 'venv', 'zsh: command not found: hailo-detect'),
    ('apt_not_found', 'no-hailo-repo', "E: Failed to fetch https://repo.hailo.ai/dists/stable/InRelease  Could not resolve 'repo.hailo.ai'"),
    ('apt_not_found', 'package-only-on-pi', 'Ubuntu 24.04\nE: Unable to locate package hailo-all'),
    ('apt_not_found', 'apt-index', 'Raspberry Pi OS Lite\nE: Unable to locate package hailo-h10-all'),
    ('apt_not_found', 'apt-index', 'Raspberry Pi 5: E: Unable to locate package hailo-all. The same on Raspberry Pi OS and on Ubuntu 24.04'),
    ('installer_versions', 'hailo-apps-versions', 'hailo-apps, ./install.sh: HailoRT version not detected'),
    ('installer_versions', 'hailo-apps-versions', 'Hailo-8: HailoRT 4.23.0 and TAPPAS 5.2.0 are not a valid combination'),
    ('tappas_version', 'hailo-apps-versions', 'sudo ./install.sh of hailo-apps: hailo-tappas-core is missing'),
    ('locale_error', 'locale', "hailortcli wrapper: UnicodeEncodeError: 'latin-1' codec can't encode character '\\u2705' in position 0"),
    ('gst_plugin', 'gst-plugin', 'WARNING: erroneous pipeline: no element "hailonet"'),
    ('gst_format', 'gst-format', 'hailonet0: streaming stopped, reason not-negotiated (-4)'),
    ('gst_format', 'gst-decoder', 'uridecodebin ! hailonet\nWARNING: Missing decoder: H.265 (Main Profile)'),
    ('gst_no_display', 'no-display', 'I start the Hailo detection example over SSH: cannot open display'),
    ('usb_stick', 'usb-bandwidth', 'UGen300 on Ubuntu: yolov8m gives 40 FPS, much lower than the Model Zoo says'),
    ('usb_stick', 'usb-driver-package', 'UGen300 on Ubuntu 24.04: which package brings hailo_usb_loader?'),
    ('usb_stick', 'usb-python-device', 'Device("usb/2:3") on the UGen300 raises HAILO_NOT_SUPPORTED(79)'),
    ('windows', 'ugen-utility-uv', 'UGen-Utility on Windows 11: No interpreter found for Python 3.12'),
    ('windows', 'windows-code-10', 'Windows 11, Hailo-8: This device cannot start. (Code 10)'),
    ('windows', 'windows-4-19', 'Windows 10, HailoRT 4.19.0: hailortcli fw-control identify fails with errno: 1359'),
    ('windows', 'windows-arm', 'Is there a Hailo-8 installer for Windows 11 on a Snapdragon laptop?'),
    ('windows', 'windows-power-management', 'Windows 10 freezes a minute after boot since the Hailo-8 is in the PC'),
    ('os_choice', 'os-choice', 'Raspberry Pi 5 with the AI HAT+: which OS do I need, Bookworm or Trixie?'),
    ('arm32', 'arm32', 'uname -m prints armv7l, and I find no HailoRT package for it'),
    # rules_live
    ('nothing_here', 'nothing-found', PC_NOTHING),
    ('nothing_here', 'hailort-missing', PC_NOTHING.replace('== loaded driver', '== lsusb\nBus 002 Device 003: ID 0b05:1d6f ASUSTek Computer, Inc. UGen300\n\n== loaded driver')),
    ('nothing_here', 'device-gone', WIN_GONE),
    ('driver_missing_for_kernel', 'driver-not-loaded', PI_NO_DRIVER),
    ('driver_missing_for_kernel', 'driver-not-loaded', PI_NO_DRIVER.replace('== packages', '== driver files for this kernel\nno Hailo driver is built for this kernel\n\n== packages')),
    ('driver_missing_for_kernel', 'driver-not-loaded', PI_NO_DRIVER.replace('python 3.13.5', 'python 3.13.5\ninside a container')),
    ('chip_hangs', 'chip-hangs', PI.split('Executing on')[0] + '(no answer within 15 s)'),
    ('firmware_differs', 'firmware-mismatch', PI.replace('Firmware Version: 4.23.0', 'Firmware Version: 4.20.0')),
    ('binding_not_seen', 'binding-not-seen', PI.replace('hailo_platform 4.23.0 from /usr/lib/python3/dist-packages/hailo_platform/__init__.py', 'hailo_platform is not visible to /usr/bin/python3')),
    ('model_for_another_chip', 'hef-wrong-chip', '== model file yolov8s.hef\nHEF Compatible for: HAILO10H\n\n' + PI),
    # rules_versions
    ('driver_library_mismatch', 'driver-library-mismatch', '[HailoRT] [error] CHECK failed - Driver version (4.23.0) is different from library version (5.3.0)'),
    ('driver_library_mismatch', 'driver-library-mismatch', 'docker run --device /dev/hailo0\n[HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.21.0)'),
    ('driver_library_mismatch', 'driver-library-mismatch', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_INVALID_DRIVER_VERSION(76)'),
    ('driver_ioctl', 'driver-library-mismatch', '[HailoRT] [error] ioctl failed: Inappropriate ioctl for device'),
    ('driver_ioctl', 'driver-library-mismatch', 'PREEMPT_RT kernel\n[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_DRIVER_INVALID_IOCTL(86)'),
    ('onchip_driver_mismatch', 'onchip-driver-mismatch', 'hailo1x 0001:01:00.0: Mismatch Driver version pcie driver 5.4.0 pci_ep driver 5.3.0'),
    ('host_firmware_mismatch', 'firmware-mismatch', '[HailoRT] [error] Unsupported firmware operation. Host: 4.23.0, Device: 4.20.0'),
    ('host_firmware_mismatch', 'firmware-mismatch', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_UNSUPPORTED_FW_VERSION(16)'),
    ('wrong_product_line', 'wrong-product-line', '[HailoRT] [error] Hailo8 devices are only supported in versions 4.x.x'),
    ('wrong_product_line', 'wrong-product-line', '1e60:2864\nHailoRT-CLI version 5.3.0'),
    ('wrong_product_line', 'wrong-product-line', 'UGen300, HailoRT-CLI version 4.23.0'),
    ('two_drivers', 'two-drivers', "sysfs: cannot create duplicate filename '/class/hailo_chardev'"),
    ('two_drivers', 'two-drivers', '0001:01:00.0 Co-processor: Hailo Technologies Ltd. Hailo-10H AI Processor (rev 01)\n\tKernel modules: hailo_pci, hailo1x_pci'),
    ('genai_zoo_conflict', 'mixed-sources', 'dpkg: dependency problems prevent configuration of hailo-gen-ai-model-zoo:\n hailo-gen-ai-model-zoo depends on hailort; however: Package hailort is not installed.'),
    ('library_not_found', 'binding-library-mismatch', 'ImportError: libhailort.so.4.20.0: cannot open shared object file: No such file or directory'),
    ('too_new_binary', 'os-too-old', "ImportError: /lib/aarch64-linux-gnu/libc.so.6: version `GLIBC_2.38' not found (required by /usr/lib/libhailort.so.4.23.0)"),
    ('too_new_binary', 'wrong-python', 'Failed to load plugin libgsthailopython.so: libpython3.11.so.1.0: cannot open shared object file'),
    ('hef_arch', 'hef-wrong-chip', '[HailoRT] [error] HEF format is not compatible with device. Device arch: HAILO8L, HEF arch: HAILO8'),
    ('hef_arch', 'hef-wrong-chip', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_HEF_NOT_COMPATIBLE_WITH_DEVICE(93)'),
    ('hef_version', 'hef-too-new', '[HailoRT] [error] Minimum runtime version for which this HEF was compiled for (4.23.0) is higher than library version (4.20.0)'),
    ('hef_version', 'hef-too-new', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_HEF_NOT_SUPPORTED(92)'),
    ('hef_version', 'not-a-hef', '[HailoRT] [error] Unsupported hef version 779247664'),
    ('hef_version', 'hef-incomplete', '[HailoRT] [error] HEF file length does not match'),
    ('hef_version', 'hef-too-big-for-version', 'UGen300 with HailoRT 5.3.0, creating a Qwen3 LLM: HAILO_TIMEOUT(4)'),
    ('hef_version', 'hef-version', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_HEF_FILE_CORRUPTED(91)'),
    ('llm_hef', 'hef-version', '[HailoRT] [error] Failed to create LLM, status = HAILO_TIMEOUT(4)'),
    # rules_running
    ('find_vma', 'driver-find-vma', 'WARNING: CPU: 1 PID: 900 at include/linux/rwsem.h:80 find_vma+0x6c/0x80\n hailo_vdma_buffer_map+0x90/0x500 [hailo_pci]'),
    ('pi_kernel_deadlock', 'driver-deadlock', 'hailo 0001:01:00.0: get_user_pages failed with -4'),
    ('pi_kernel_deadlock', 'driver-deadlock', 'Raspberry Pi 5 with a Hailo-8L, kernel 6.12.34+rpt-rpi-2712, HailoRT 4.20.0: the second run hangs'),
    ('zero_copy', 'gst-zero-copy', '[HailoRT] [error] Failed map vdma buffer errno: 14'),
    ('connection_closed', 'jetson-10h', 'Jetson Orin Nano, L4T R36.5.0, Hailo-10H: status=HAILO_COMMUNICATION_CLOSED(62)'),
    ('connection_closed', '10h-stops-later', 'Hailo-10H: works at first, after 3 hours only HAILO_COMMUNICATION_CLOSED(62)'),
    ('connection_closed', 'chip-server-gone', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_COMMUNICATION_CLOSED(62)'),
    ('stalls_after_hours', '10h-stalls', 'Hailo-10H with HailoRT 5.2.0: inference stops every few hours and nothing is logged'),
    ('slows_down', '10h-slows-down', 'Hailo-10H: the FPS drops over time until I reboot'),
    ('slows_down', '10h-slows-down', 'Hailo-10H runtime log: cma: cma_alloc: linux,cma: alloc failed, req-size: 512 pages, ret: -16'),
    ('ollama_newline', 'ollama-newline', 'hailo-ollama: invalid string: control character U+000A (LF) must be escaped'),
    ('llama_loop', 'llama32-hef', 'llama3.2:3b on the Hailo-10H keeps repeating the same sentence'),
    ('device_busy', 'device-busy', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_DEVICE_IN_USE(73)'),
    ('device_busy', 'device-busy', '[HailoRT] [error] Failed to create vdevice. there are not enough free devices. requested: 2, found: 1'),
    ('service', 'service-crash', 'grpcpp_sync_ser[812]: segfault at 0 ip 00007f10 in libhailort.so.4.20.0\n[HailoRT] [error] CHECK_GRPC_STATUS failed'),
    ('service', 'service', 'Hailo-10H with multi_process_service=True: status=HAILO_RPC_FAILED(77)'),
    ('service', 'service', '[HailoRT] [error] CHECK_GRPC_STATUS failed, error message: Make sure HailoRT service is enabled and active!'),
    ('old_api_on_10h', 'old-api', 'Hailo-10H: target.configure(hef, params) gives HAILO_NOT_IMPLEMENTED(7)'),
    ('not_activated', 'not-activated', '[HailoRT] [error] Trying to write to vstream before its network group is activated'),
    ('buffer_size', 'buffer-size', "[HailoRT] [error] Input buffer size 307200 is different than expected 1228800 for input 'yolov8s/input_layer1'"),
    ('buffer_size', 'buffer-size', "[HailoRT] [error] Output buffer size 40080 is different than expected 160320 for output 'yolov8s/yolov8_nms_postprocess'"),
    ('hef_missing', 'hef-missing', '[HailoRT] [error] Error opening file yolov8s.hef'),
    ('hef_missing', 'hef-missing', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_OPEN_FILE_FAILURE(13)'),
    ('download_403', 'file-not-published', 'wget yolov11x.hef from the Hailo Model Zoo: ERROR 403: Forbidden'),
    ('power_sensor', 'no-power-sensor', 'hailortcli measure-power: POWER_MEASUREMENT is not supported by the device'),
    ('power_sensor', 'no-power-sensor', 'Hailo-10H, hailortcli measure-power:\n[HailoRT] [error] Failed to start power measurement, status = HAILO_OPEN_FILE_FAILURE(13)'),
    ('timeouts', '10h-infer-timeout', 'AI HAT+ 2: Waiting for async pipeline to be ready has timed out'),
    ('timeouts', 'timeout', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_TIMEOUT(4)'),
    ('driver_operation', 'driver-operation', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_DRIVER_OPERATION_FAILED(36)'),
    ('pi_gen2', 'pcie-gen2', 'Raspberry Pi 5 with the AI Kit: hailortcli benchmark gives half the published FPS'),
    ('pipeline_fps', 'pipeline-fps', 'Hailo detection example with an imx708 camera: stuck at 30 FPS'),
    ('multisource', 'pi-overload', 'Raspberry Pi 5 with a Hailo-8, multisource example: the picture freezes with four streams'),
    ('hotplug', 'no-hotplug', 'Is hotplug supported? I want to remove the Hailo-8 module while the PC is on'),
    ('segfault', 'segfault', 'hailo-rpi5-examples, python basic_pipelines/detection.py: Segmentation fault'),
    ('input_file_missing', 'input-missing', 'filesrc location=clip.mp4 ! decodebin ! hailonet\nERROR: from element /GstPipeline:pipeline0/GstFileSrc:filesrc0: Resource not found.\nNo such file "clip.mp4"'),
    ('input_file_missing', 'input-missing', 'ERROR: from element /GstPipeline:hailo/GstFileSrc:filesrc0: Resource not found.\nNo such file "/data/clip.mp4"'),
    ('picture_size_of_a_vlm', 'vlm-picture-size', 'Hailo-10H, Qwen3-VL-2B-Instruct with a 336x336 picture: HAILO_INVALID_OPERATION(6)'),
    # rules_usage
    ('pcie_switch_interrupts', 'pi-pcie-switch', LSPCI + 'Raspberry Pi 5, dual M.2 HAT with a PCIe switch\nhailortcli scan: Hailo devices not found'),
    ('apt_broken', 'apt-broken', 'Raspberry Pi OS\nThe following packages have unmet dependencies:\n hailo-all : Depends: hailort (= 4.23.0)'),
    ('apt_broken', 'apt-broken', 'Ubuntu 24.04\nThe following packages have unmet dependencies:\n hailort-pcie-driver : Depends: hailort (= 4.23.0)'),
    ('driver_answers_nothing', 'driver-library-mismatch', '[HailoRT] [error] Failed to query driver info, errno 25'),
    ('archive_filter', 'older-versions', 'The developer zone only shows HailoRT 5.5.0. Where is 5.3.0?'),
    ('archive_filter', 'older-versions', 'The Hailo website only lists 4.23.0, and I need an older .deb'),
    ('install_guide', 'manual-install', 'How do I install HailoRT on Ubuntu 24.04?'),
    ('install_guide', 'manual-install', 'How can I install the Hailo driver on an Orange Pi 5?'),
    ('frameworks', 'needs-hef', 'I run yolov8 with PyTorch, and it does not use the Hailo-8 chip'),
    ('run_is_a_benchmark', 'run-is-benchmark', 'hailortcli run yolov8s.hef --input-files frame.bin\nHow do I get the output tensor of this run?'),
    ('compiler_host', 'compiler-host', 'Can I install the Hailo Dataflow Compiler on my Raspberry Pi 5?'),
    ('zoo_branch', 'zoo-branch', "hailomz compile yolov8s --hw-arch hailo8l\nerror: argument --hw-arch: invalid choice: 'hailo8l'"),
    ('compiler_gpu', 'gpu-too-new', 'hailomz optimize on an RTX 5070 fails: SM_120 is not known to this TensorFlow'),
    ('h15', 'hailo15-vision', 'Hailo-15 with an imx678 sensor: which encoder settings do I need?'),
    ('fw_config_10h', 'fw-config-10h', 'hailortcli on my Hailo-10H: the command fw-config is not available'),
    ('model_zoo_numbers', 'pcie-gen2', 'Hailo-8L: batch size 1 gives 40 FPS and batch size 8 gives 120 FPS. Why is batch 1 slower?'),
    ('model_zoo_numbers', 'reference-numbers', 'Hailo-8 on two PCIe lanes: the Model Zoo promises 300 FPS and I see 180'),
    ('examples_setup', 'venv', "Hailo python package not found. Please make sure you're in the Hailo virtual environment."),
    ('examples_setup', 'examples-too-old', 'gst-launch-1.0 with hailofilter: Could not load lib /home/pi/libmy_post.so: undefined symbol: filter_v8'),
    ('examples_setup', 'examples-too-old', 'gst-launch-1.0 with hailofilter: yolov8s/yolov8_nms_postprocess is not an NMS type'),
    ('examples_setup', 'examples-too-old', "hailo-rpi5-examples, compile_postprocess.sh:\nerror: 'class HailoTensor' has no member named 'vstream_info'"),
    ('rpicam_stage', 'rpicam-stage', 'rpicam-hello: No post processing stage found for "object_detect_draw_cv"\nhailo'),
    ('rpicam_stage', 'rpicam-stage', 'rpicam-hello: No post processing stage found for "hailo_yolo_inference"'),
    ('camera_source', 'camera-name', "GstLibcameraSrc: Could not find a camera named 'imx219'. hailonet"),
    ('camera_source', 'wrong-video-device', 'v4l2src device=/dev/video0 ! hailonet\nERROR: Failed to allocate required memory.'),
    ('hailonet_link', 'hailonet-caps', "WARNING: erroneous pipeline: could not link videoconvert0 to hailonet0, hailonet0 can't handle caps video/x-raw, format=NV12"),
    ('hailonet_link', 'video-file-format', 'filesrc location=clip.mkv ! decodebin ! hailonet\nstreaming stopped, reason not-linked (-1)'),
    ('class_count', 'model-outputs', 'hailofilter: the yolov8 decoder expects 6 inputs, but the model has 3'),
    ('class_count', 'class-count', 'Custom model with 5 classes on the Hailo-8: only the first class is detected'),
    ('python_postprocess', 'python-postprocess', 'Hailo-8: with my Python post-processing the whole program is slow, 9 FPS'),
    ('vendor_versions', 'degirum-version', 'degirum PySDK: HailoRT version 4.24.0 is not supported'),
    ('vendor_versions', 'frigate-pinned', 'Frigate with a Hailo-8: may I update the driver on the host to the latest one?'),
    ('monitor_service', 'monitor-with-service', 'With multi_process_service=True the hailortcli monitor table stays empty'),
    ('one_llm', 'release-model', 'Hailo-10H: switching the LLM from qwen2.5 to another model ends in an error'),
    ('host_has_no_video', 'no-frames', 'OpenCV: Cannot query video position: status=0\n[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_TIMEOUT(4)'),
    # rules_more
    ('installer_rights', 'installer-sudo', "hailo-apps, ./install.sh\nmkdir: cannot create directory '/usr/local/hailo': Permission denied"),
    ('command_from_venv', 'venv', 'bash: hailo-detect-simple: command not found'),
    ('import_in_venv', 'venv', 'My conda environment does not find the module: it cannot see the hailo packages'),
    ('lost_while_running', 'lost-while-running', 'Hailo-8, after 20 minutes:\n[HailoRT] [error] Failed launch transfer, errno 6'),
    ('bad_control_response', 'pcie-link', '[HailoRT] [error] MD5 validation of control response failed.'),
    ('bars', 'pcie-bars', 'hailo 0000:01:00.0: Failed reading device BARs, err -12'),
    ('bars', 'lost-while-running', 'hailo1x 0000:01:00.0: Firmware loaded in 949 ms\nhailo1x 0000:01:00.0: Failed to launch transfer\nhailo1x 0000:01:00.0: Failed reading device BARs, device may be disconnected'),
    ('user_config', 'no-user-config', '[HailoRT] [error] Failed to examine user config'),
    ('no_nms_output', 'no-nms-output', 'hailonet: NMS score threshold is set, but there is no NMS output in this model.'),
    ('hailonet_is_hailort', 'gst-plugin', 'gst-inspect-1.0 lists all TAPPAS elements except hailonet'),
    ('postprocess_so', 'examples-too-old', 'hailofilter: libyolo_hailortpp_postprocess.so: cannot open shared object file: No such file or directory'),
    ('wanted_version', 'pi-package-versions', 'Raspberry Pi 5: I need HailoRT 4.21, and apt install hailo-all does not provide it'),
    ('firmware_in_driver', 'firmware-in-driver', 'Where can I download the firmware of the Hailo-8?'),
    ('lanes', 'reference-numbers', 'Is the performance of the Hailo-8 lower in a slot with two lanes?'),
    ('examples_old_packages', 'examples-too-old', "hailo-rpi5-examples since the last apt upgrade: terminate called after throwing 'std::bad_alloc'"),
    ('examples_old_packages', 'examples-too-old', 'hailofilter after the update: terminate called, what(): bad_function_call'),
    ('not_on_pypi', 'not-on-pypi', 'pip install hailort\nERROR: No matching distribution found for hailort'),
    ('not_on_pypi', 'not-on-pypi', 'Raspberry Pi 5: ERROR: No matching distribution found for hailo_platform'),
    ('nms_needs_float32', 'output-format', '[HailoRT] [error] The given output format type UINT8 is not supported, should be HAILO_FORMAT_TYPE_FLOAT32'),
    ('queue_full', 'queue-full', '[HailoRT] [error] CHECK_SUCCESS failed with status=HAILO_QUEUE_IS_FULL(82)'),
    ('empty_frame', 'empty-frame', '[HailoRT] [error] CHECK failed - src size must be 1228800. passed size - 0'),
    ('numpy2_empty_buffer', 'numpy', 'HailoRTException: Memory size of vstream yolov8s/input_layer1 does not match the frame count! (Expected 1228800, got 0)'),
    ('wrong_output_name', 'model-outputs', 'hailofilter: No tensor with name yolov8s/conv63'),
    ('seg_config', 'seg-config', 'Hailo instance segmentation example: HEF version not supported, you will need to provide a config file'),
    ('rpicam_assets', 'rpicam-assets', 'rpicam-hello --post-process-file hailo.json\n/usr/share/rpi-camera-assets/hailo_yolov8_pose.json: cannot open file'),
    ('rpicam_assets', 'rpicam-assets', 'rpicam-hello --post-process-file hailo_yolov8_inference.json\nERROR: *** No such node (hef_file) ***'),
    ('script_shell', 'wrong-shell', 'hailo-apps: setup_env.sh:14: = not found'),
    ('other_module', 'python-requirements', "Hailo object detection example: ModuleNotFoundError: No module named 'loguru'"),
    ('lspci_later', 'not-on-pcie', 'The Hailo-8 sits in the M.2 slot. I typed lspci. The card is not there.'),
    ('dual_m2', 'pi-pcie-switch', 'Raspberry Pi 5 with a dual board for an NVMe SSD and a Hailo-8L: the Hailo is not detected'),
    ('device_arch', 'driver-not-loaded', 'source setup_env.sh\nDevice Architecture not found. Is the Hailo device connected?'),
    ('roi_from_plain_frame', 'roi-outside-pipeline', "hailo.get_roi_from_buffer(): g_type_set_qdata: assertion 'quark != 0' failed"),
    ('api_changed', 'nms-output-shape', "hailo detection script: AttributeError: 'list' object has no attribute 'shape'"),
    ('frigate_plain', 'driver-library-mismatch', 'frigate.detectors.plugins.hailo8l ERROR: status=HAILO_INTERNAL_FAILURE(8)'),
    ('ubsan', 'driver-ubsan', 'UBSAN: array-index-out-of-bounds in /var/lib/dkms/hailo_pci/4.17.0/build/linux/vdma/memory.c:80:5'),
    ('invented_api', 'unknown-api', "import hailo_platform\nAttributeError: 'VDevice' object has no attribute 'load_model'"),
    ('invented_api', 'unknown-api', "ImportError: cannot import name 'HailoRunner' from 'hailo_platform'"),
    ('hat_is_26_tops', 'chip-name', 'Device Architecture: HAILO8\nWhy does it say this instead of Hailo-8L?'),
    ('monitor_env', 'monitor-env', 'hailortcli monitor shows nothing while my program runs'),
    ('monitor_env', 'monitor-10h', 'Hailo-10H, HailoRT 5.1.1: hailortcli monitor lists no program'),
    ('batch_queue', 'batch-too-big', '[HailoRT] [error] batch size 16 is bigger than internal_queue_size 8'),
]

# These only repeat what this computer or HailoRT itself says, so there is no page to point at.
NO_LINK = {
    ('nothing_here', 'nothing-found'),              # neither lspci, lsusb nor the PATH shows anything
    ('nothing_here', 'hailort-missing'),            # hailortcli was not found
    ('nothing_here', 'device-gone'),                # the system does not list the device
    ('firmware_differs', 'firmware-mismatch'),      # two version numbers from hailortcli
    ('binding_not_seen', 'binding-not-seen'),       # the import was tried here
    ('hef_version', 'hef-too-new'),                 # the HailoRT message names the version that it needs
}

H10 = '0001:01:00.0 Co-processor: Hailo Technologies Ltd. Hailo-10H AI Processor (rev 01)\n'
BORDER = [   # (what the tool should answer first, text). Each line was once answered wrongly
    (None, H10 + '\tKernel driver in use: hailo1x_pci\n\tKernel modules: hailo_pci, hailo1x_pci'),       # the right driver runs, the other one is only installed
    ('two-drivers', H10 + '\tKernel modules: hailo1x_pci, hailo_pci'),
    ('usb-driver-package', 'UGen300 on Ubuntu\nhailo_usb_loader: command not found'),
    (None, 'Hailo-10H, Ubuntu, HailoRT 5.4.0\nhailo1x: task python3:123 blocked for more than 120 seconds.'),
    (None, 'Raspberry Pi 5, Hailo-8L, HailoRT 4.23.0\nhailo: task python3:123 blocked for more than 120 seconds.'),
    ('driver-deadlock', 'Raspberry Pi 5, Hailo-8L, HailoRT 4.20.0\nhailo: task python3:123 blocked for more than 120 seconds.'),
    ('pcie-power-saving', 'hailo1x 0000:01:00.0: Probing on: 1e60:45c4\nhailo1x 0000:01:00.0: SOC Firmware Batch loaded\npcieport 0000:00:1c.0: pciehp: Slot(0): Link Down'),
    (None, 'hailo 0000:01:00.0: Probing on: 1e60:2864\nhailo 0000:01:00.0: Firmware loaded\npcieport 0000:00:1c.0: pciehp: Slot(0): Link Down'),     # the computer did see the chip
    ('pcie-power-saving', 'Hailo-10H behind a PCIe switch: It was in D3hot and never came back. Loading the driver with no_power_mode=Y fixed it.'),
    ('10h-slows-down', 'Hailo-10H: throughput degrades over time until reboot. Ruled out: PCIe ASPM L1 / D3hot sleep, policy=performance, mid-bench device state confirmed D0'),
    (None, 'Frigate, Hailo-8: HAILO_OUT_OF_PHYSICAL_DEVICES(74)\nls: cannot access /dev/hailo0: No such file or directory'),         # nothing can hold a device that is not there
    (None, 'What does the option no_power_mode of the Hailo-10H driver do?'),
    ('package-only-on-pi', 'I follow the Raspberry Pi OS guide on an Orange Pi 5: E: Unable to locate package hailo-all'),
    ('package-only-on-pi', 'Raspberry Pi 5 with Ubuntu, not Raspberry Pi OS: E: Unable to locate package hailo-all'),
    ('apt-index', 'Raspberry Pi 5, first Ubuntu, then Raspberry Pi OS: E: Unable to locate package hailo-all'),
    ('wrong-product-line', 'Device Architecture: HAILO8\nFirmware Version: 4.23.0\nHailoRT-CLI version 5.1.1\nLater I want a Hailo-10H'),
    ('10h-slows-down', 'Hailo-10H: fps drops over time, only a reboot helps\nTransform data: true\nQuantized: true'),      # output of "hailortcli run", not a question about compiling
    ('firmware-file-missing', 'hailo 0000:01:00.0: Failed writing firmware files. err -2'),
    (None, 'I ran the install. HailoRT 4.23.0, hailo-tappas-core version 5.1.0'),          # these two belong together
    ('hailo-apps-versions', 'I ran the install. HailoRT 4.23.0, hailo-tappas-core version 5.3.0'),
    ('llama32-hef', 'hailo-ollama llama3.2:3b answers in a loop'),
    ('wrong-python', 'Raspberry Pi 5 hailo-apps ./install.sh: python package not found\n/venv/lib/site-packages/hailort-4.23.0-cp39-linux_aarch64'),
    (None, 'Hailo-8: Failed launch transfer, error (36) after some minutes'),              # 36 is not 6
    ('python-requirements', "hailo example: No module named 'git'"),
    (None, 'Hailo-10H, HailoRT 5.1.1. My script prints HAILO_MONITOR=1 and then crashes'),
    (None, 'WSL: the nvidia driver is fine. How do I use hailo_model_zoo?'),
    ('unknown-api', "AttributeError: 'VDevice' object has no attribute 'create_infer_model'"),
]

RULE = {r.__name__: r for r in RULES}


def promised():
    """{(rule, id)} for every Finding(...) in the source of the rules."""
    return {(r.__name__, i) for r in RULES for i in re.findall(r"\bFinding\('([\w-]+)'", inspect.getsource(r))}


def linked(x):
    return any(s.startswith('https://') for s in x.sources)


def tearDownModule():
    assert not engine.FAILED, engine.FAILED


class EveryRule(unittest.TestCase):
    def test_the_rule_answers(self):
        for name, want, text in CASES:
            with self.subTest(rule=name, id=want, text=text[:80]):
                x = RULE[name](parse(text))
                self.assertEqual(x and x.id, want)

    def test_the_user_sees_it(self):
        for name, want, text in CASES:
            with self.subTest(rule=name, id=want, text=text[:80]):
                d = diagnose(text)
                self.assertIn(want, [x.id for x in d.findings + d.hints])

    def test_border_cases(self):
        for want, text in BORDER:
            with self.subTest(id=want, text=text[:80]):
                d = diagnose(text)
                self.assertEqual(d.best and d.best.id, want)

    def test_no_command_is_made_from_pasted_text(self):
        """People copy the commands. A file name from a post must never become part of one."""
        for name, _, text in CASES:
            for step in RULE[name](parse(text.replace('clip.mp4', 'clip.mp4; reboot'))).steps:
                self.assertFalse(step.kind != 'note' and 'clip.mp4' in step.text, step.text)

    def test_the_way_to_the_same_version(self):
        def steps(text):
            return ' '.join(s.text for s in diagnose(text).best.steps)
        message = 'Unsupported firmware operation. Host: %s, Device: %s'
        self.assertIn('hailo_usb_loader fw-update', steps('UGen300: ' + message % ('5.5.0', '5.3.0')))
        self.assertNotIn('fw-update', steps('UGen300: ' + message % ('5.3.0', '5.5.0')))            # the computer is behind, not the stick
        self.assertNotIn('hailo-h10-all', steps('UGen300: ' + message % ('5.3.0', '5.5.0')))         # that package is for the PCIe boards
        self.assertNotIn('hailo_usb_loader', steps('Hailo-8 and a USB camera: ' + message % ('4.23.0', '4.20.0')))
        self.assertNotIn('apt install', steps('Ubuntu, Hailo-8: HailoRT 4.23.0 and TAPPAS 5.2.0 are not a valid combination'))
        self.assertNotIn('apt install', steps('Ubuntu on a Raspberry Pi: No matching distribution found for hailort'))

    def test_a_file_error_of_the_power_sensor_is_not_a_missing_model(self):
        text = next(t for name, _, t in CASES if name == 'power_sensor' and 'OPEN_FILE_FAILURE' in t)
        self.assertEqual([x.id for x in diagnose(text).findings], ['no-power-sensor'])

    def test_two_computers_side_by_side_are_not_a_wrong_product_line(self):
        one = 'Device Architecture: HAILO8, HailoRT-CLI version 5.1.1'
        two = 'PC 1: Device Architecture: HAILO8, HailoRT-CLI version 4.23.0\nPC 2: Device Architecture: HAILO10H, HailoRT-CLI version 5.1.1'
        self.assertEqual(RULE['wrong_product_line'](parse(one)).id, 'wrong-product-line')
        self.assertIsNone(RULE['wrong_product_line'](parse(two)))
        self.assertIsNone(diagnose(two).best)

    def test_every_finding_has_an_example(self):
        self.assertEqual(len(RULE), len(RULES), 'two rules have the same name')
        self.assertEqual(sorted(promised() - {(name, want) for name, want, _ in CASES}), [], 'no example in CASES')

    def test_every_id_can_be_read_from_the_source(self):
        """promised() only sees Finding('some-id', ...). An id from a variable would escape the test above."""
        for r in RULES:
            src = inspect.getsource(r)
            self.assertEqual(len(re.findall(r'\bFinding\(', src)), len(re.findall(r"\bFinding\('[\w-]+'", src)), r.__name__)
            self.assertIn('Finding(', src, r.__name__)

    def test_every_finding_names_its_source(self):
        bare = set()
        for name, want, text in CASES:
            with self.subTest(rule=name, id=want, text=text[:80]):
                if not linked(RULE[name](parse(text))):
                    bare.add((name, want))
                    self.assertIn((name, want), NO_LINK)
        self.assertEqual(NO_LINK - bare, set(), 'these have a link now: take them out of NO_LINK')


if __name__ == '__main__':
    unittest.main()
