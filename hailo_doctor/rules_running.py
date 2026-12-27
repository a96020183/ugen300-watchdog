"""The installation works, but running a model fails, stops or gets slow."""
from .base import APPS_ISSUES, DEVZONE, DRIVERS, PI5_ISSUES, Finding, change, forum, look, note, on_windows, rule
from .facts import ver
from .rules_live import _live, _seen, _usb


@rule
def find_vma(f):
    if f.has(r'find_vma|hailo_vdma_buffer_map\+0x') and not f.has(r'blocked for more than|get_user_pages failed'):
        return Finding('driver-find-vma', 90, 'A known fault in the Hailo-8 driver: it reads the memory map without taking the lock',
                       'Newer kernels check this and print a long warning for every buffer. Inference usually keeps working, but the log fills up. In the driver sources 4.20, 4.21 and 4.23 miss the lock; 4.22 and 4.24 take it.',
                       [look('modinfo -F version hailo_pci'), note(f'Move driver, HailoRT and Python binding together to 4.24.0 ({DRIVERS}/tree/v4.24.0).'),
                        note('Tied to an older version, for example by Frigate? Build that driver with mmap_read_lock/unlock around find_vma in linux/vdma/memory.c.')],
                       f.lines(r'find_vma|vdma_buffer_map'), forum(18304, 18808, 19001, 19079), 'known')
    return None


@rule
def pi_kernel_deadlock(f):
    k = ver(f.kernel) if f.kernel else None
    if f.family == '10':
        return None
    old = next((ver(v) <= (4, 20, 1) for v in (f.driver, f.library) if v), None)      # None: nobody said which version
    blocked = f.has(r'hailo[^\n]*blocked for more than') and 'rpi' in f.systems and old is not False
    sure = f.has(r'get_user_pages failed with -4') or blocked and old
    likely = k and (6, 12, 21) <= k < (6, 12, 60) and 'rpi' in f.systems and f.family == '8' and f.has(r'freez|lock(?:s|ed)? ?up|\bh[au]ng|stuck|second time') and f.library and ver(f.library) <= (4, 20, 1)
    if sure or likely or blocked:
        return Finding('driver-deadlock', 84 if sure else 74 if likely else 68, 'The 4.20 driver locks up on Raspberry Pi kernels after 6.12.20', 'The first run works, a later one hangs inside the driver until you reboot.',
                       [look('uname -r; modinfo -F version hailo_pci'), note('Move to the current hailo-all package (4.23), which needs Raspberry Pi OS Trixie. If you must stay on 4.20, go back to kernel 6.12.20 or 6.6.')],
                       f.lines(r'get_user_pages|blocked for|freez|lock'), forum(14474, 14621, 15359), 'known')
    return None


@rule
def zero_copy(f):
    if f.has(r'Failed map vdma buffer errno: 14|get_user_pages failed with -14'):
        return Finding('gst-zero-copy', 80, 'hailonet shares memory with the camera, and this camera driver does not allow it', 'Since HailoRT 4.19 hailonet uses zero-copy. Buffers from some MIPI/V4L2 drivers cannot be mapped.',
                       [note('Use synchailonet instead of hailonet, or copy the frame first with a videoconvert element.')], f.lines(r'vdma buffer|get_user_pages'), forum(6495))
    return None


@rule
def connection_closed(f):
    if 62 not in f.status:
        return None
    ev = f.lines(r'COMMUNICATION_CLOSED|HRPC|lost comm?unication')
    if 'jetson' in f.systems:
        return Finding('jetson-10h', 82, 'The Hailo-10H does not answer on this Jetson system although its firmware loads', 'Reported on L4T R36.5.0 and R39.2.1 with HailoRT 5.3 and 5.4. JetPack 6.1 (L4T R36.4.x) is reported as working. There is no published fix.',
                       [look('cat /etc/nv_tegra_release; uname -r'), note('Test with JetPack 6.1 on a separate disk, and add your numbers to the open threads.')], ev, forum(19352, 19732), 'known')
    if f.has(r'after[^.\n]{0,40}\d+ ?k?\+? ?(?:frames|minutes|hours|inferences|seconds)|after (?:a while|some time)|continuous|for hours|every few|randomly|long run'):
        return Finding('10h-stops-later', 78, 'The Hailo-10H stops answering after it has run for a while', 'Reported with HailoRT 5.1.1 and 5.2.0. Restarting the program does not help: the chip needs its power cut. There is no published fix.',
                       [change('sudo poweroff'), note('Unplug the power for 30 seconds, then start again.'), look('hailortcli logs runtime'),
                        note('Meanwhile keep the app alive: run the chip in its own process and answer from the CPU when it hangs (that is what ugen300_watchdog does).')], ev, forum(19012), 'known')
    return Finding('chip-server-gone', 58, 'The program on the Hailo-10H that answers requests is gone', 'The chip closed the connection. Mixed versions, a crash on the chip or a lost PCIe link all look like this.',
                   [look('hailortcli logs runtime; sudo dmesg | grep -i hailo | tail -50'), note('Cut the power for 30 seconds and try once. Then check that driver, library and HEF are all the same version.')], ev, forum(18171, 19012))


@rule
def stalls_after_hours(f):
    waits = f.has(r'hailo_vdma_context_wait_for_interrupt')
    if f.family == '10' and 62 not in f.status and (waits or f.has(r'(?:stops?|freez\w*|stall\w*|hang\w*)[^.\n]{0,80}(?:every few hours|\d+[- ]?\d* ?h(?:ours)?\b)|every few hours[^.\n]{0,80}(?:stop|freez|stall|hang)')) and (not f.library or ver(f.library) < (5, 4, 0)):
        return Finding('10h-stalls', 80, 'The Hailo-10H stops returning results after some hours, without any error', 'Reported with 5.1.1: every process waits for the chip at the same moment, and nothing is logged. '
                       'For that user the stalls were gone after moving everything to 5.4.0 (71 hours without one, before that more than three a day).',
                       [note(f'Move driver, firmware, HailoRT, TAPPAS and the HEF files together to 5.4.0 or newer, from {DEVZONE}. Remove the h10 packages of Raspberry Pi OS first.'),
                        note('Until then: restart the program when no result arrives in time. The package ugen300_watchdog in this repository does that and answers from the CPU meanwhile.')],
                       f.lines(r'wait_for_interrupt|every few hours|stops? return|freez'), forum(19950, 20038), 'known')
    return None


@rule
def slows_down(f):
    cma = f.has(r'cma_alloc[^\n]*(?:fail|-16)')
    slow = f.has(r'(?:throughput|fps|performance)[^.\n]{0,60}(?:degrad|drop|decreas|lower and lower)|(?:degrad|drop)[^.\n]{0,40}(?:throughput|fps)|slower and slower')
    if f.family == '10' and (cma or (slow and f.has(r'reboot|over time|continuous|minutes|hours'))):
        return Finding('10h-slows-down', 80, 'The Hailo-10H gets slower the longer it runs, and only a reboot brings the speed back', 'Reported with 5.3.0, not with 5.1.1. The log on the chip shows failed memory allocations (cma_alloc). Hailo could not reproduce it.',
                       [look('hailortcli logs runtime | grep -i cma'), look('hailortcli run2 -t 60 set-net <model.hef>   # repeat and compare'), note('Schedule a reboot, or try 5.1.1 if your models allow it. Other users report that 5.1.1 stops answering after a while, so test it for as long as you need it to run.')], f.lines(r'cma|degrad|fps'), forum(19218), 'known')
    return None


@rule
def ollama_newline(f):
    if f.has(r'control character U\+000A|U\+000A[^\n]*must be escaped'):
        return Finding('ollama-newline', 96, 'A known fault in hailo-ollama 5.3.0: line breaks in a message are not escaped', 'Your request is fine. The 5.3.0 server builds broken JSON from it, so any chat with a line break fails.',
                       [note('Use another version (5.1 and 5.2 are reported as fine), or replace line breaks with spaces before sending.')], f.lines('U.000A'), forum(19159), 'known')
    return None


@rule
def llama_loop(f):
    if f.has(r'llama ?-?3[._]2') and f.has(r'\bloop(?:ing|s)\b|\bin an? (?:\w+ )?loop\b|repeat(?:ing|s)\b|gibberish|garbage|nonsense'):
        return Finding('llama32-hef', 78, 'The llama3.2:3b model file repeats itself on the Hailo-10H', 'Other users see the same with this model, while the Qwen models answer normally. It is the model file, not your setup.',
                       [note('Use qwen2.5-instruct:1.5b or qwen2:1.5b until there is a new build of the model.')], f.lines(r'llama|loop|repeat'), forum(19014), 'known')
    return None


@rule
def device_busy(f):
    if on_windows(f) and f.has(r'LIBUSB_ERROR_ACCESS') and not f.has(r'\| status (?!OK\b)[^|\n]*\| Code [1-9]'):
        # Seen on a UGen300 under Windows: while one program holds the chip, the next one gets LIBUSB_ERROR_ACCESS.
        # (On Linux the same text usually means missing USB permissions, so it is not read as busy there: rules_live.stick_permission.)
        return Finding('device-busy', 86 if 98 in f.status else 74, 'Something else already holds the chip: another program, or another VDevice in the same program',
                       'Over USB only one program can open the chip at a time. The next one gets LIBUSB_ERROR_ACCESS (HAILO_LIBUSB_FAILURE, 98).',
                       [look('tasklist | findstr /i "python hailo"'), note('Close the other program that uses the chip (a web app or a script that is still running), then try again.'),
                        note('Nothing else is running and it still fails: unplug the device for 5 seconds. If that does not help, check the driver in Device Manager.')],
                       f.lines(r'LIBUSB_ERROR_ACCESS|LIBUSB_FAILURE'), ['https://github.com/a96020183/ugen300-watchdog/blob/main/docs/watchdog.md'])
    if not {73, 74} & set(f.status) and not f.has(r'not enough free devices|(?:hailo|pcie?|chip|accelerator|\bh1x\b)[^\n]{0,40}(?:is )?(?:already )?in use(?!\W{0,2}(?:false|no\b))'):
        return None
    if 73 not in f.status and (_live(f) and not _seen(f) or f.lspci_hailo is False and not _usb(f)):
        return None         # no free device because there is none
    if f.has(r'/dev/(?:hailo|h1x-)\d[^\n]{0,60}(?:no such file|does(?: not|n.t) exist|not found|missing|with error 2\b)|no such file[^\n]{0,40}/dev/(?:hailo|h1x-)\d'):
        return None         # without the device file nothing can hold the chip
    m = f.has(r'requested: (\d+), found: (\d+)')
    multi = m and int(m.group(1)) > 1
    return Finding('device-busy', 90, 'The program asks for more Hailo devices than you have' if multi else 'Something else already holds the chip: another program, or another VDevice in the same program',
                   'One chip gives out one VDevice at a time.',
                   [look('sudo lsof /dev/hailo0 /dev/h1x-0 2>/dev/null; ps aux | grep -i hailo'), note('Stop the other program (rpicam-apps, Frigate, hailo-ollama, a crashed run).'),
                    note('Several models in one program: create one VDevice and configure all models on it. Several programs: give them the same group_id "SHARED".'), note('An example with "multi device" in its name needs two chips. With one chip use a single-device example.')],
                   f.lines(r'free devices|IN_USE|OUT_OF_PHYSICAL'), forum(17635, 1224, 18871))


@rule
def service(f):
    if not {77, 78} & set(f.status) and not f.has(r'Make sure HailoRT service is|CHECK_GRPC_STATUS'):
        return None
    ev = f.lines('RPC|service|GRPC|grpcpp')
    if f.has(r'grpcpp_sync_ser[^\n]*(?:fault|segfault)|general protection fault[^\n]*libhailort'):
        return Finding('service-crash', 90, 'The HailoRT service crashes', 'The kernel log shows libhailort crashing inside the service. Your program only sees that the service is gone.',
                       [change('sudo systemctl restart hailort.service'), note('That is a workaround. Reported with 4.20 on Ubuntu 20.04; Hailo recommends 4.23 on Ubuntu 22.04.')], ev, forum(18926))
    if f.family == '10':
        return Finding('service', 80, 'Hailo-10H does not use the multi-process service', 'HailoRT 5 shares the chip between programs by itself.', [note('Remove multi_process_service=True and give the programs the same group_id.')], ev, ['https://github.com/hailo-ai/hailort'])
    docker = [note('In Docker, run the service on the host and share /run/hailo with the container.')] if 'docker' in f.systems else []
    return Finding('service', 86, 'The HailoRT service is not running or not reachable', 'multi_process_service=True sends every call to a background service.',
                   [look('systemctl status hailort.service'), change('sudo systemctl enable --now hailort.service')] + docker + [note('Only one program uses the chip? Then leave multi_process_service off.')], ev, forum(1995, 4889, 13395))


@rule
def old_api_on_10h(f):
    if f.family == '10' and 7 in f.status and f.has(r'configure|InferVStreams|vstream|ConfigureParams'):
        return Finding('old-api', 86, 'This code uses the Hailo-8 API, which does not exist on Hailo-10H', 'VDevice.configure(hef) and InferVStreams only work on Hailo-8.',
                       [note('Use the async API: infer_model = vdevice.create_infer_model(hef), then infer_model.configure() and run_async().')], f.lines('NOT_IMPLEMENTED|configure'), forum(17831))
    return None


@rule
def not_activated(f):
    if 69 in f.status or f.has(r'before its network group is activated'):
        return Finding('not-activated', 85, 'The network group is not activated when the data is sent', 'With the scheduler off, the program has to switch the model on itself.',
                       [note('Put inference inside "with network_group.activate(params):", activate once and not for every frame. Or let the scheduler do it and use the async InferModel API.')], f.lines('activat'), forum(14946, 1469))
    return None


@rule
def buffer_size(f):
    m = f.has(r'(?:Memory size of vstream \S+ does not match the frame count|(Input|Output) buffer size \d+ is different than expected \d+)')
    if not m:
        return None
    out = (m.group(1) or '').lower() == 'output'
    if out:
        why, fix = 'HailoRT compares bytes, not shapes. A factor of 4 means float32 output into a uint8 array.', 'Create the array with the data type of the stream (float32 for NMS output), or set format_type of the stream to the type you want.'
    else:
        why, fix = 'HailoRT compares bytes, not shapes. 0 bytes means the frame is empty or not a contiguous numpy array.', 'Resize the frame to the input shape of the HEF and pass np.ascontiguousarray(frame) with the data type that format_type of the stream names. infer() also wants a batch axis in front: np.expand_dims(frame, 0).'
    return Finding('buffer-size', 88, f'The {"output" if out else "input"} array does not have the size, data type or batch axis that HailoRT expects', why, [look('hailortcli parse-hef <model.hef>   # shapes and formats'), note(fix)], f.lines('buffer size|Memory size'), forum(13191, 1338, 5484))


@rule
def hef_missing(f):
    m = f.has(r'Error opening file (\S+\.hef)\b') or f.has(r'hailort\][^\n]*Error opening file (\S+)')
    if m or 13 in f.status and not f.has(r'power.?measure|measure.?power'):
        return Finding('hef-missing', 94, 'The model file is not where the program looks' + (f': {m.group(1)}' if m else ''), 'The path is wrong, or the download step did not run.',
                       [look('ls -l <path from the message>'), note('Run the download script of the example, or give the full path with --hef-path.')], f.lines('opening file|OPEN_FILE'), forum(4537, 4658))
    return None


@rule
def download_403(f):
    if f.has(r'403[: ]*(?:client error[: ]*)?forbidden|HTTP(?: Error)? ?403') and f.has(r'\.hef|model ?zoo|firmware|amazonaws'):
        return Finding('file-not-published', 82, 'The file does not exist for this chip or version, so the server answers 403', 'The Hailo download server says "403 Forbidden" for files that were never published. It is not a login problem.',
                       [note('Look in the model table of the Model Zoo tag for your chip and version. For Hailo-10H firmware use version 5.x: there is no 4.x firmware for that chip.')], f.lines('403'), forum(19637, 14511) + [APPS_ISSUES + '148'])
    return None


@rule
def power_sensor(f):
    if f.has(r'Failed (?:to start |to set )?power measurement') and f.family == '10':
        return Finding('no-power-sensor', 84, 'This Hailo-10H board probably has no power sensor', 'Hailo says that only the M.2 2280 Starter Kit carries the sensor. The status codes OPEN_FILE_FAILURE and INVALID_ARGUMENT come from the missing sensor, not from a file.',
                       [look('hailortcli fw-control identify --extended   # a board with the sensor lists "Power Measurement" as a feature'), note('Without it, measure at the power supply.')], f.lines('power measurement'), forum(19566), 'limit')
    if f.has(r'POWER_MEASUE?R?EMENT is not supported|Power measurement not supported|does not support power measurements'):
        return Finding('no-power-sensor', 97, 'This module has no power sensor', 'Only some boards carry the sensor chip. Most M.2 modules and the Raspberry Pi HATs do not. Nothing is broken.',
                       [note('Measure at the power supply, or leave the option out.')], f.lines('POWER'), forum(2887, 17916), 'limit')
    return None


@rule
def timeouts(f):
    if 4 not in f.status and not f.has(r'Got timeout in|has timed out'):
        return None
    if f.has(r'Waiting for async pipeline to be ready has timed out') and f.family == '10':
        return Finding('10h-infer-timeout', 66, 'The Hailo-10H identifies itself but never finishes an inference', 'Several AI HAT+ 2 owners report this with the 5.1.1 packages, from the first frame on. No published fix when this rule was written.',
                       [look('hailortcli logs runtime'), look('hailortcli run2 -t 5 set-net <HEF from the Model Zoo tag of your version>'), note('Cut the power for 30 seconds. Check PCIe gen 3 and the 27 W supply.'),
                        note(f'Another user with 5.1.1 and the same kernel moved driver, firmware, HailoRT and HEF together to 5.5.0 from {DEVZONE}, and a model with a large input then worked.')],
                       f.lines('timed out|TIMEOUT'), forum(18868, 20038), 'known')
    return Finding('timeout', 50, 'The chip stopped answering during inference', 'A timeout is only the symptom. A loose cable, mixed versions, or a program that does not read all outputs give the same message.',
                   [look('hailortcli run <model.hef>   # the chip without your program; does not work with language models'), look('sudo dmesg | grep -i -E "hailo|pcie|usb|AER" | tail -40')], f.lines('TIMEOUT|timed out'), forum(12961, 737))


@rule
def driver_operation(f):
    if 36 in f.status:
        return Finding('driver-operation', 40, 'The driver reported a failure, and the reason is only in the kernel log', 'Status 36 is a general error.', [look('sudo dmesg | grep -i hailo | tail -50')], f.lines('DRIVER_'), forum(18354))
    return None


@rule
def pi_gen2(f):
    if 'rpi' in f.systems and f.family == '8' and f.has(r'half (?:the|of)|(?:slow|low|lower)[^.\n]{0,30}(?:fps|performance)|(?:fps|performance)[^.\n]{0,40}(?:slow|lower than|low\b)') \
            and f.has(r'hailortcli|benchmark|model zoo') and not f.has(r'gen ?3|pciex1_gen|camera'):
        return Finding('pcie-gen2', 64, 'The Raspberry Pi runs the chip at PCIe gen 2, half the speed of the published numbers', 'The older AI Kit and other M.2 boards start at gen 2.',
                       [look('sudo lspci -vv | grep -A40 Hailo | grep LnkSta'), change('sudo raspi-config   # Advanced > PCIe Speed')], f.lines('fps|performance'), forum(267))
    return None


@rule
def pipeline_fps(f):
    if f.has(r'(?:stuck at|default|only|limited to|more than|beyond) (?:the )?(?:default )?\d{2} ?fps') and f.has(r'camera|\bimx\d|--input rpi'):
        return Finding('pipeline-fps', 66, 'The camera part of the example limits the frame rate, not the Hailo chip', 'The example asks the camera for a fixed mode, and a later videorate element caps it again.',
                       [look('rpicam-hello --list-cameras'), look('hailortcli run <model.hef>   # the chip alone'), note('Change the frame rate where the pipeline creates the camera source and in the videorate caps, not only on the command line.')], f.lines('fps|frame-rate'), forum(19191, 69))
    return None


@rule
def multisource(f):
    if f.has(r'multi-?source|two (?:video|camera|stream)|multiple (?:camera|stream|video)') and f.has(r'freez|jitter|stall|stuck') and 'rpi' in f.systems and not stalls_after_hours(f):
        return Finding('pi-overload', 66, 'The Raspberry Pi is too slow for this pipeline, not the Hailo chip', 'Decoding, scaling and drawing several streams run on the CPU. Hailo confirmed the limit for the multisource example on the Pi 5.',
                       [look('top -H   # look for gst threads near 100 %'), note('Lower resolution or frame rate at the source, drop frames with a leaky queue, and draw only one window.')], f.lines('freez|jitter|fps'), forum(18370) + [APPS_ISSUES + '114'], 'limit')
    return None


@rule
def hotplug(f):
    if f.has(r'surprise.?down|hot ?-?plug') and f.has(r'crash|reconnect|remov|power(?:ed)? off|support|disconnect'):
        return Finding('no-hotplug', 66, 'The PCIe modules are not made to be removed while the system runs', 'The driver and most host boards do not handle a chip that disappears.',
                       [note('Shut down before touching the cable or the power of the module. If it can lose contact, fix the mounting.')], f.lines('surprise|hot|crash'), forum(18680), 'limit')
    return None


@rule
def segfault(f):
    if f.has(r'segmentation fault|bus error|double free') and f.has(r'basic_pipelines|hailo-rpi5-examples|gst'):
        return Finding('segfault', 50, 'Crash in a GStreamer example', 'Several users fixed this with the complete GStreamer packages and a new venv.',
                       [change('sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav')], f.lines('segmentation|bus error'), [PI5_ISSUES + '100'])
    return None


@rule
def input_file_missing(f):
    m = f.has(r'GstFileSrc[\s\S]{0,200}?No such file "([^"\n]+)"')
    if m:
        return Finding('input-missing', 92, f'The video or picture is not where the program looks: {m.group(1)}', 'A path without a slash in front is looked up from the folder in which you type the command.' if not m.group(1).startswith('/') else 'The path is wrong, or the file was never downloaded.',
                       [look('pwd; ls -l <the path from the message, in quotes>'), note('An example file? Run the download script of the examples first. Your own file? Give the full path.')], f.lines('No such file'), forum(18715))
    return None


@rule
def picture_size_of_a_vlm(f):
    if f.has(r'qwen3-?vl') and (6 in f.status or f.has(r'Failed to generate')):
        return Finding('vlm-picture-size', 78, 'Qwen3-VL-2B wants pictures of 512x288, not the 336x336 of Qwen2-VL', 'The model loads with any size, and the call fails later with HAILO_INVALID_OPERATION.',
                       [look('hailortcli parse-hef <model.hef>   # shows the input size'), note('Resize every picture to 512x288 RGB before you pass it on.')], f.lines('generate|qwen3'), forum(19104))
    return None
