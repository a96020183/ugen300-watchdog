"""Rules learned from the second practice round: examples, kernel messages of a running chip, wanted versions."""
from .base import DEVZONE, Finding, change, forum, look, note, on_pi_os, rule
from .facts import ver
from .rules_usage import APPS


@rule
def installer_rights(f):
    if f.has(r'install\.sh') and f.has(r'cannot create directory|mkdir[^\n]*Permission denied|/usr/local/hailo[^\n]*Permission denied|Permission denied[^\n]*/usr/local|install\.sh[^\n]*Permission denied') and f.has(r'hailo'):
        return Finding('installer-sudo', 88, 'The installer has no right to create its folders', 'The hailo-apps installer writes to /usr/local/hailo.', [change('sudo ./install.sh')], f.lines('cannot create|Permission denied'), forum(17518))
    return None


@rule
def command_from_venv(f):
    m = f.has(r'(hailo-[a-z-]+|hailo_[a-z_]+)\W{0,3}(?:: )?command not found') or f.has(r'command not found: (hailo-[a-z-]+)')
    if m and not m.group(1).startswith(('hailo-ollama', 'hailo_usb_loader')):
        return Finding('venv', 86, f'{m.group(1)} only exists inside the Hailo environment', 'The hailo-apps commands are installed into the virtual environment.', [change('source setup_env.sh   # in the hailo-apps folder, in every new terminal'), note('Not there after that? Run the installer again and read the first error:'), change('sudo ./install.sh')],
                       f.lines('command not found'), forum(17011))
    return None


@rule
def import_in_venv(f):
    if f.has(r'(?:virtual ?env\w*|\bvenv\b|conda|visual studio|vs ?code)[^.\n]{0,120}(?:can.?t|cannot|not|unable)[^.\n]{0,40}(?:import|find|see)[^\n]{0,80}hailo|(?:can.?t|cannot|unable)[^.\n]{0,40}import[^.\n]{0,60}hailo[^\n]{0,80}(?:virtual ?env|\bvenv\b)') and not f.has('No module named'):
        return Finding('venv', 80, 'The virtual environment does not see the Hailo packages of the system', 'apt installs them for the system Python. A normal venv hides them.',
                       [change('/usr/bin/python3 -m venv --system-site-packages <new venv>'), look('<new venv>/bin/python -c "import hailo_platform; print(hailo_platform.__version__)"')], f.lines('import|environment'), forum(3104, 4990))
    return None


@rule
def lost_while_running(f):
    if f.family != '10' and f.has(r'Failed launch transfer[^\n]*(?<!\d)-?(?:6|14)\b|device file /dev/hailo\d? with error 6|state out of sync|FW_CONTROL_FAILURE[\s\S]{0,400}after|not responding to[^\n]*control') and f.has(r'after|sometimes|minutes|hours|random|intermittent|period'):
        return Finding('lost-while-running', 68, 'The chip leaves the PCIe bus, or stops answering, while it works', 'The driver could still talk to it before. That points to the PCIe link, heat or power, and in some reports to an old driver.',
                       [look('sudo dmesg | grep -i -E "hailo|pcie|AER" | tail -60'), look('hailortcli measure-power 2>/dev/null; hailortcli fw-control identify'), note('Switch PCIe power saving off (kernel parameter pcie_aspm.policy=performance; pcie_aspm=off only tells the kernel to leave the BIOS setting alone) and try gen 2 instead of gen 3.'),
                        note('Update driver, library and firmware together to 4.23 or newer, and cool the module.')], f.lines('launch transfer|error 6|out of sync'), forum(2929, 9374))
    return None


@rule
def bad_control_response(f):
    if f.has(r'MD5 validation of (?:control|internal) response failed'):
        return Finding('pcie-link', 74, 'The answer of the chip arrives damaged', 'Driver and library read an answer whose checksum is wrong. Reported cause: a bad M.2 slot. Mixed versions of driver and library can look the same.',
                       [look('hailortcli --version; modinfo -F version hailo_pci'), note('Same version on both sides? Then move the module to another slot or computer.')], f.lines('MD5'), forum(16585))
    return None


@rule
def bars(f):
    if f.has(r'Failed reading device BARs') and f.has(r'Firmware loaded in|Firmware Batch loaded|Failed (?:to )?launch transfer'):       # it had registers before
        return Finding('lost-while-running', 76, 'The chip was there and then left the PCIe bus', 'The firmware loaded and the chip worked, so the driver could reach its registers. Later nothing answers any more. That points to the PCIe link, power or heat.',
                       [look('sudo lspci -vv -d 1e60: | grep -i -E "LnkCap|LnkSta|DevSta|CESta"'), note('To get it back without a restart, remove the device and scan again (the address is the first column of lspci):'),
                        change('echo 1 | sudo tee /sys/bus/pci/devices/0000:01:00.0/remove; echo 1 | sudo tee /sys/bus/pci/rescan'),
                        note('So that it does not come back: limit the slot to PCIe gen 2, and cool the module.' + (' On a Hailo-10H also try the driver option no_power_mode=Y.' if f.family == '10' else ''))], f.lines('BARs|launch transfer|disconnected'), forum(19794))
    if f.has(r'Failed reading device BARs|BAR \d[^\n]*(?:no space|can.t assign|failed to assign)'):
        return Finding('pcie-bars', 86, 'The computer gave the chip no memory window on PCIe', 'The driver finds the chip but cannot reach its registers. This is a setting of the board (BIOS or device tree), not of HailoRT.',
                       [look('sudo dmesg | grep -i -E "BAR|pci.*assign"'), look('sudo lspci -vv -d 1e60:'), note('PC: turn "Above 4G decoding" on or off in the BIOS and update it. ARM board: enlarge the PCIe memory range in the device tree.')], f.lines('BAR'), forum(2051))
    return None


@rule
def user_config(f):
    if f.has(r'Failed to examine user config|user config[^\n]*(?:not loaded|not supported)'):
        return Finding('no-user-config', 88, 'This board has no stored firmware settings to read', 'Only Hailo M.2 modules keep a user configuration in their own memory. The Raspberry Pi HATs have none. The chip works normally.', [note('Set clock or power options in your program instead.')], f.lines('user config'), forum(17414), 'limit')
    return None


@rule
def no_nms_output(f):
    if f.has(r'there is no NMS output in this model|NMS score threshold is set'):
        return Finding('no-nms-output', 92, 'The script sets NMS thresholds, but this model has no NMS step inside', 'The option nms-score-threshold only works for models that were compiled with NMS.',
                       [look('hailortcli parse-hef <model.hef>'), note('Remove nms-score-threshold and nms-iou-threshold from hailonet, and use the post-processing that belongs to this model.')], f.lines('NMS'), forum(4761))
    return None


@rule
def hailonet_is_hailort(f):
    if f.has(r'(?:all|other)[^.\n]{0,60}(?:except|but not|besides)[^.\n]{0,20}hailonet'):
        return Finding('gst-plugin', 88, 'hailonet belongs to HailoRT, not to TAPPAS', 'The TAPPAS package brings the other elements.', [note('Install the hailort .deb in the same system or container. It also contains libgsthailo.so.'), look('gst-inspect-1.0 hailonet')], f.lines('hailonet'), forum(16099))
    return None


@rule
def postprocess_so(f):
    if f.has(r'lib(?:yolo|\w+_post|\w+postprocess)\w*\.so\W{0,3}[^\n]{0,30}(?:not found|cannot open|No such file)|(?:not found|cannot open|No such file)[^\n]{0,60}lib(?:yolo|\w+_post)\w*\.so'):
        return Finding('examples-too-old', 89, 'The post-processing library of the example was not built or installed', 'TAPPAS and hailo-apps compile these .so files during their own installation. Names and folders changed between versions.',
                       [look("find / -name 'libyolo_hailortpp*' 2>/dev/null"), note(f'Get the newest {APPS}. Its installer downloads the models and builds the libraries:'), change('sudo ./install.sh'), change('hailo-compile-postprocess   # inside its environment: repeats only this part')], f.lines(r'\.so'), forum(8181))
    return None


@rule
def wanted_version(f):
    """No error: the person asks for another version than apt offers."""
    if f.status or not on_pi_os(f) and 'rpi' not in f.systems:
        return None
    if f.has(r'hailo-all') and f.has(r'(?:want|need|like to|how (?:can|do) i|upgrade|get)[^\n]{0,60}\d\.\d+') and f.has(r'only 4\.\d+|the version[^.\n]{0,20}4\.\d+|does not provide|get the version'):
        return Finding('pi-package-versions', 74, 'The hailo-all version is fixed by Raspberry Pi OS: Trixie has 4.23, Bookworm stays at 4.20', 'Raspberry Pi maintains these packages, not Hailo.',
                       [look('apt-cache madison hailort hailo-tappas-core hailo-all'), change('sudo apt install hailort=<version> hailo-tappas-core=<version>   # an older one from that list'), note(f'Another version: remove the packages and install driver, library and wheel from {DEVZONE}, all with the same number.')],
                       f.lines('hailo-all|version'), forum(14279, 17764), 'limit')
    return None


@rule
def firmware_in_driver(f):
    if f.has(r'firmware') and f.has(r'(?:cannot|can.t|not) find[^.\n]{0,40}firmware|where[^.\n]{0,40}firmware|request firmware') and not f.status and f.family != '10' and not f.has(r'dmesg|Failed to write|recipe|bitbake'):
        return Finding('firmware-in-driver', 70, 'The firmware comes with the PCIe driver package; there is no separate download to install', 'The driver sends it to the chip at every start.', [look('ls -l /lib/firmware/hailo/; hailortcli fw-control identify'), change('sudo reboot   # after a driver update, so that the new firmware is loaded')], f.lines('firmware'), forum(16840), 'limit')
    return None


@rule
def lanes(f):
    if f.has(r'(?:2|two|1|one|single|4)[- ]?lanes?\b|x[1-4] (?:lane|interface|slot)') and f.has(r'performance|penalty|\btops\b|limited') and not f.has(r'\bcsi\b|\bimx\d+|libcamera') and f.has(r'\?') and not f.status and not f.has(r'not (?:recogni|detect|found)|fail'):
        return Finding('reference-numbers', 70, 'Fewer PCIe lanes do not slow the chip itself, only the transfer', 'Small models that fit in one piece run at full speed. Models that are swapped in parts, or have large inputs and outputs, get slower.', [look('hailortcli benchmark <model.hef>   # on the slot you have')], f.lines('lane|TOPS'), forum(59, 19106), 'limit')
    return None


@rule
def examples_old_packages(f):
    if f.has(r'hailo-rpi5-examples|basic_pipelines') and f.has(r'std::bad_alloc|update|upgrad') and f.has(r'bad_alloc') or (f.has(r'compute_buffer_size|bad_function_call') and f.has('after')):
        return Finding('examples-too-old', 62, 'The examples may still use libraries built for the older Hailo version', 'The post-processing code and the model files have to match the new packages. In one report nothing but a fresh installation of the system helped.',
                       [look('dpkg -l | grep -i hailo'), note(f'Get a fresh copy of {APPS}. Its installer builds the libraries and downloads matching models:'), change('sudo ./install.sh')], f.lines('bad_alloc|updat'), forum(15048))
    return None


# ---- third practice round ---------------------------------------------------------------------------------------------

@rule
def not_on_pypi(f):
    if f.has(r'No matching distribution found for (?:hailo[_-]?platform|hailort|pyhailort|hailo)\b|pip3? install (?:hailo[_-]platform|hailort|pyhailort)\s*$'):
        return Finding('not-on-pypi', 90, 'The Hailo Python package is not on PyPI, so pip cannot find it by name', 'It is called hailort as a file and hailo_platform when you import it.',
                       [change('sudo apt install python3-hailort   # Raspberry Pi OS; Hailo-10H: python3-h10-hailort')] if on_pi_os(f) else
                       [note(f'Download the wheel that matches your HailoRT version, Python version and processor from {DEVZONE}, then:'), change('pip install hailort-<version>-cp3xx-cp3xx-linux_<arch>.whl')], f.lines('matching distribution|pip'), forum(14166))
    return None


@rule
def nms_needs_float32(f):
    if f.has(r'given output format type \w+ is not (?:supported|valid)'):
        return Finding('output-format', 94, 'This model output is only available as FLOAT32', 'NMS runs inside HailoRT and returns boxes and scores as float32. The program asks for another type.',
                       [note('Create the output with format_type=FormatType.FLOAT32 (Python) or HAILO_FORMAT_TYPE_FLOAT32 (C++), and use a float32 buffer.')], f.lines('output format type'), forum(12650))
    return None


@rule
def queue_full(f):
    if 82 in f.status or f.has(r'queue in the pipeline is full'):
        return Finding('queue-full', 88, 'The program sends frames faster than the chip returns them', 'run_async() only puts a frame into a queue, and the queue is full.',
                       [note('Before every run_async() call wait_for_async_ready(timeout) and keep the returned job or wait for it. Keep the buffers alive until the callback has run.')], f.lines('queue'), forum(16791))
    return None


@rule
def empty_frame(f):
    m = f.has(r'src size must be \d+\. passed size - 0')
    if m:
        return Finding('empty-frame', 86, 'An empty frame is passed to the chip', 'The step before hailonet, or your own code, delivers 0 bytes.',
                       [note('GStreamer: put a queue and videoconvert ! videoscale in front of hailonet and check the camera source alone. Python: check that the capture returned a frame, and use numpy below 2 with older HailoRT.')], f.lines('src size'), forum(2523))
    return None


@rule
def numpy2_empty_buffer(f):
    if f.has(r'(?:does not match the frame count! \(Expected \d+, got 0\)|Input buffer size 0 is different)'):
        return Finding('numpy', 90, 'HailoRT sees 0 bytes in your array: most often NumPy 2 with an older HailoRT Python package', 'The older packages were made for NumPy 1. Several users with exactly this message fixed it by going back to NumPy 1. Otherwise the array is not contiguous.',
                       [look('python3 -c "import numpy; print(numpy.__version__)"'), change('pip install "numpy<2"'), note('NumPy is already below 2? Pass np.ascontiguousarray(frame) with the size and data type of the input.')], f.lines('buffer size 0|got 0'), forum(1674, 3645))
    return None


@rule
def wrong_output_name(f):
    if f.has(r'No tensor with name \S+|VStream \S+ not found in sorted output names'):
        return Finding('model-outputs', 88, 'The post-processing looks for an output that this model does not have', 'The .hef file and the function name or JSON file of the post-processing belong to different models.',
                       [look('hailortcli parse-hef <model.hef>   # names of the outputs'), note('Use the function (function-name=...) and config file of the same model family, or compile the model with the original end nodes. hailomz writes the network name into the output names, and older TAPPAS code expects that exact name.')],
                       f.lines('tensor with name|not found in sorted'), forum(7044, 14028, 1166))
    return None


@rule
def seg_config(f):
    if f.has(r'HEF version not supported, you will need to provide a config file|hailo postprocess config file not found'):
        return Finding('seg-config', 86, 'The segmentation example needs a JSON config file that fits your model', 'It only knows the supplied models by name. The files come with the download step of the examples.',
                       [change('hailo-download-resources   # inside the hailo-apps environment'), note('Own model: start from the JSON file of the same model family (yolov5n_seg.json, yolov8 has another decoder) and pass its path to the pipeline.')], f.lines('config file'), forum(15029, 14066, 13145))
    return None


@rule
def rpicam_assets(f):
    if f.has(r'rpicam-|post-process-file') and f.has(r'/rpi-camera-assets/\S+: cannot open'):
        return Finding('rpicam-assets', 88, 'The JSON file for the camera program is not on this computer', 'The hailo_*.json files belong to rpicam-apps, not to HailoRT or the Model Zoo, and the package does not bring all of them.',
                       [look('ls /usr/share/rpi-camera-assets/ | grep hailo; rpicam-hello --version'), change('sudo apt update && sudo apt full-upgrade && sudo apt install hailo-all rpicam-apps'),
                        note('Still missing? Take that one file from the folder assets of https://github.com/raspberrypi/rpicam-apps, at the tag of your version, and copy it into /usr/share/rpi-camera-assets/.')], f.lines('cannot open'), forum(15395))
    if f.has(r'rpicam-|post-process-file') and f.has(r'No such node \(?hef_file|[Uu]nexpected lores format'):
        return Finding('rpicam-assets', 82, 'The JSON file does not fit the installed version of rpicam-apps', 'Files copied from GitHub change with every version. The installed ones match the installed program.',
                       [look('ls /usr/share/rpi-camera-assets/ | grep hailo; rpicam-hello --version'), change('sudo apt update && sudo apt full-upgrade && sudo apt install hailo-all rpicam-apps'), note('Then use /usr/share/rpi-camera-assets/hailo_*.json and drop the --lores options.')], f.lines('hef_file|lores'), forum(6257, 7397))
    return None


@rule
def script_shell(f):
    if f.has(r'setup_env\.sh:\d+: (?:=|==)? ?not found|setup_env\.sh[^\n]*(?:bad substitution|\[\[: not found)|source: not found'):
        return Finding('wrong-shell', 90, 'The setup script needs bash, and another shell runs it', 'zsh and sh read "==" and "[[" differently.', [change('bash   # then: source setup_env.sh')], f.lines('not found|substitution'), forum(1839))
    return None


@rule
def other_module(f):
    m = f.has(r"No module named '?([\w.]+)'?")
    if m and not m.group(1).lower().startswith(('hailo', 'pyhailo', 'degirum', 'libcamera', 'picamera', 'gi.')) and m.group(1) != 'gi' and f.has(r'hailo') and not f.has(r'hailomz|hailo_sdk|\bdfc\b|dataflow'):
        return Finding('python-requirements', 84, f'The Python package {m.group(1)} that this example needs is not installed here', 'This is not a Hailo part. Each example lists its packages in requirements.txt.',
                       [look('which python; pip --version   # both must be in the same environment'), change('pip install -r requirements.txt   # in the folder of the example, with its environment active')], f.lines('No module named'), forum(5221, 5235))
    return None


@rule
def lspci_later(f):
    """'I typed lspci, but my device does not appear' spread over sentences."""
    if f.lspci_hailo is None and not f.status and f.has(r'\blspci\b[\s\S]{0,120}(?:does ?n.t|does not|not|never) (?:appear|show|listed|there)|not detected[\s\S]{0,40}\blspci\b'):
        arm = f.has(r'zynq|xilinx|imx|fpga|petalinux')
        return Finding('not-on-pcie', 80, 'The computer does not see the chip at all, so this is not a driver problem', 'lspci lists devices even without a driver. No Hailo line means cable, slot, power or board.',
                       [note('Check that the slot really has PCIe lanes (many M.2 slots are SATA only), reseat the module and test it in another computer.')] + ([note('Own board or FPGA: the PCIe root port, its reset (PERST#), clock and lane settings must be right before the driver matters.')] if arm else []) + [look('lspci -nn | grep 1e60; sudo dmesg | grep -i pci')],
                       f.lines('lspci|detect'), forum(17629, 19571))
    return None


@rule
def dual_m2(f):
    if 'rpi' in f.systems and f.lspci_hailo is None and f.has(r'(?:both|alongside|together with|dual)[^\n]{0,60}(?:ssd|nvme)|(?:ssd|nvme)[^\n]{0,40}(?:and|with)[^\n]{0,30}hailo') and f.has(r'(?:not|cannot|can.t)[^.\n]{0,20}(?:detect|recogni|found|seen)'):
        return Finding('pi-pcie-switch', 66, 'The dual M.2 board and its PCIe switch, not the Hailo module', 'The Raspberry Pi 5 has one PCIe lane, and the board shares it with a switch chip. Behind a switch the Hailo interrupts often need another setting.',
                       [look('lspci -nn; sudo dmesg | grep -i hailo'), change('add this line to /boot/firmware/config.txt:  dtoverlay=pciex1-compat-pi5,no-mip   # when lspci shows the Hailo'), note('lspci does not show it: test the Hailo module alone in the board, use the 27 W supply and PCIe gen 2.')], f.lines('ssd|nvme|detect'), forum(17759, 3735))
    return None


@rule
def device_arch(f):
    if f.has(r'Device Architecture not found|Could not auto-?detect Hailo architecture|Hailo device not (?:found|detected)[^\n]*architecture'):
        return Finding('driver-not-loaded', 76, 'The script asks the chip for its type and gets no answer', 'The setup script runs hailortcli fw-control identify. That fails when the driver is not loaded or the chip is not visible.',
                       [look('hailortcli fw-control identify'), look('lspci -nn | grep 1e60   # no line = cable, slot or power'), look('sudo dmesg | grep -i hailo')], f.lines('rchitecture'), forum(17809))
    return None


@rule
def roi_from_plain_frame(f):
    if f.has(r"g_type_set_qdata: assertion .quark != 0"):
        return Finding('roi-outside-pipeline', 80, 'The TAPPAS functions get a picture that did not come through a Hailo GStreamer pipeline', 'hailo.get_roi_from_buffer() reads data that hailonet attached to a GStreamer buffer. An OpenCV or numpy frame has none, and two GStreamer copies in one process give the same message.',
                       [note('Run hailonet and hailofilter in the pipeline and read the results in its callback. For OpenCV frames use the HailoRT API (hailo_platform) instead.')], f.lines('quark'), forum(4828, 5010))
    return None


@rule
def api_changed(f):
    if f.has(r'invalid index to scalar variable|.list. object has no attribute .shape.') and f.has(r'hailo'):
        return Finding('nms-output-shape', 70, 'The code expects the detections in another shape than HailoRT returns', 'With NMS inside the model, HailoRT returns a list with one array per class, not one big array. The nesting changed with HailoRT and picamera2 versions (4.19).',
                       [look('hailortcli parse-hef <model.hef>'), note('Take the example from the version you have installed. Loop over the classes: for class_id, boxes in enumerate(results).')], f.lines('scalar variable|no attribute'), forum(7027, 3053))
    return None


@rule
def frigate_plain(f):
    if 'frigate' in f.systems and f.has(r'HAILO_INTERNAL_FAILURE|hailo8l\s+ERROR|detectors\.plugins\.hailo'):
        return Finding('driver-library-mismatch', 66, 'The Hailo driver on the host may not have the version that this Frigate release contains', 'Frigate brings its own HailoRT. Each release fits exactly one driver version.',
                       [look('docker exec frigate hailortcli --version; modinfo -F version hailo_pci'), note('Install the host driver in the version of the container, or change to the Frigate release that contains yours.')], f.lines('plugins.hailo|INTERNAL_FAILURE'), forum(13629, 7454))
    return None


# ---- fourth practice round -------------------------------------------------------------------------------------------

@rule
def ubsan(f):
    if f.has(r'UBSAN[^\n]*array-index-out-of-bounds') and f.has('hailo'):
        return Finding('driver-ubsan', 82, 'A kernel check warns about how the driver declares an array', 'Newer kernels (Ubuntu 24.04 and others) print this once when the driver starts. It is a warning about the source code. The chip normally still works.',
                       [look('hailortcli fw-control identify   # an answer means the chip works'), note('Newer driver versions are written for these kernels: update driver, library and wheel together.')], f.lines('UBSAN'), forum(2009), 'known')
    return None


@rule
def invented_api(f):
    m = f.has(r"'(VDevice|HEF|InferModel|ConfiguredInferModel|Device)' object has no attribute '(\w+)'|cannot import name '(\w+)' from 'hailo_platform")
    if m:
        name = m.group(2) or m.group(3)
        return Finding('unknown-api', 86, f'The HailoRT Python package has no "{name}"', 'The code was written for another version, or by an AI assistant that made up the name.',
                       [look('python3 -c "import hailo_platform; print(hailo_platform.__version__, dir(hailo_platform))"'), note(f'Start from an example that belongs to your version: {APPS} (folder hailo_apps/python/standalone_apps).')],
                       f.lines('no attribute|cannot import'), forum(14458))
    return None


@rule
def hat_is_26_tops(f):
    if f.has(r'Device Architecture: ?HAILO8\b') and f.has(r'(?:8l|13 ?tops)[^\n]{0,80}(?:not detected|default|wrong|instead)|instead of (?:the )?hailo-?8l'):
        return Finding('chip-name', 78, 'The chip is a Hailo-8 (26 TOPS), not a Hailo-8L', 'The chip reports its own type. The AI HAT+ is sold in both versions.', [note('Use model files for hailo8. Files for hailo8l also run on it, only slower.')], f.lines('Architecture'), forum(6848), 'limit')
    return None


@rule
def monitor_env(f):
    if f.has(r'(?:hailortcli |hailo[ _-]?)monitor[\s\S]{0,300}?(?:not (?:work|show|display|support)|n.t (?:work|show|display|see)|empty|blank|nothing|\bno (?:output|program|data|device|model|network)|unsupported)') and f.family == '10' and f.library and (5, 0, 0) <= ver(f.library) < (5, 3, 0):
        return Finding('monitor-10h', 86, f'hailortcli monitor does not work on a Hailo-10H with HailoRT {f.library}', 'Support for this chip came with 5.3.0. Before that the monitor stays empty, also with HAILO_MONITOR=1.',
                       [note(f'Move driver, HailoRT and the Python wheel together to 5.3.0 or newer, from {DEVZONE}')], f.lines('monitor'), forum(18518), 'known')
    if f.has(r'(?:hailo[ _-]?monitor|hailortcli monitor)\b[^.\n]{0,60}(?:not work|fail|nothing|no output|empty|does ?n.t)') and not f.has(r'multi.?process.?service|hailo service'):
        return Finding('monitor-env', 72, 'The monitor only shows programs that were started with HAILO_MONITOR=1', 'The program that runs the model writes the numbers, not the monitor itself. The program must also use the scheduler (VDevice). The stress test of hailo-integration-tool never shows up.',
                       [change('export HAILO_MONITOR=1   # in the terminal of your program, before you start it'), look('hailortcli monitor   # in a second terminal, same user and same container')], f.lines('monitor'), forum(7036, 121))
    return None


@rule
def batch_queue(f):
    if f.has(r'bigger than internal_queue_size'):
        return Finding('batch-too-big', 88, 'The batch size is larger than the queues that were reserved when the model was first loaded', 'The first configuration decides how much memory is reserved.', [note('Use a smaller batch, or create all models with their largest batch size at the start.')], f.lines('internal_queue_size'), forum(6788))
    return None
