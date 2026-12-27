"""Wrong expectations, examples that do not fit the installation, and pipelines that do not fit the model."""
from .base import DEVZONE, DRIVERS, Finding, change, forum, look, note, on_pi_os, reinstall, rule
from .facts import ver

APPS = 'https://github.com/hailo-ai/hailo-apps'
ZOO = 'https://github.com/hailo-ai/hailo_model_zoo'


# ---- PCIe and packages -----------------------------------------------------------------------------------------------

@rule
def pcie_switch_interrupts(f):
    if f.lspci_hailo and 'rpi' in f.systems and f.has(r'devices? not found|not (?:detected|recogni[sz]ed|found)') and not f.firmware \
            and f.has(r'pcie? switch|\bx10\d\d\b|\bn-?16\b|geekworm|52 ?pi|dual[^\n]{0,20}(?:nvme|m\.2|hat)|(?:2x|two|four|quad)[^\n]{0,12}m\.2|alongside[^\n]{0,20}nvme'):
        return Finding('pi-pcie-switch', 82, 'Behind a PCIe switch the interrupts of the Hailo chip do not reach the Raspberry Pi 5',
                       'lspci shows the chip, but the driver cannot start it. The Pi 5 interrupt controller used by default hands out only 8 vectors; the option no-mip switches to the other one. Several owners of dual M.2 boards fixed it this way.',
                       [look('sudo dmesg | grep -i hailo'), change('add this line to /boot/firmware/config.txt:  dtoverlay=pciex1-compat-pi5,no-mip'), change('sudo reboot')],
                       f.lines(r'switch|x10\d\d|not found|co-processor'), forum(3735) + ['https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm/boot/dts/overlays/README'])
    return None


@rule
def apt_broken(f):
    if not (f.has(r'held broken packages|unmet dependencies|not going to be installed|impossible situation') and f.has('hailo')):
        return None
    ev = f.lines(r'broken|Depends|unmet|not going to be')
    if on_pi_os(f) or (not f.systems & {'ubuntu', 'jetson', 'frigate', 'proxmox'} and 'rpi' in f.systems):
        return Finding('apt-broken', 78, 'The Hailo packages and the rest of the system are from different dates', 'apt cannot combine the new Hailo packages with older or manually installed ones.',
                       [change('sudo apt update && sudo apt full-upgrade'), change('sudo apt autoremove'), change('sudo apt install hailo-all   # Hailo-10H: hailo-h10-all'), look('dpkg -l | grep -i hailo   # remove Hailo .deb files you installed by hand')], ev, forum(11119))
    return Finding('apt-broken', 68, 'The Hailo packages do not fit this system or each other', 'The .deb files must all have the same version, and the Raspberry Pi packages only fit Raspberry Pi OS.', [look('apt-cache policy hailort hailort-pcie-driver; dpkg -l | grep -i hailo')] + reinstall(f), ev, forum(11119))


@rule
def driver_answers_nothing(f):
    if f.has(r'query driver info, errno:? 25'):
        return Finding('driver-library-mismatch', 91, 'The loaded driver and the HailoRT library are not from the same version', 'Error 25 (ENOTTY) means that the driver does not know the request of the library.',
                       [look('modinfo -F version hailo_pci; cat /sys/module/hailo_pci/version'), look('hailortcli --version'), note('After an update, reboot first: the old driver stays loaded until then.')] + reinstall(f),
                       f.lines('errno'), [DRIVERS + '/blob/hailo8/linux/pcie/src/fops.c'])
    return None


@rule
def archive_filter(f):
    if f.has(r'(?:only|no|not|isn.t|can.?t|cannot|unable)[^.\n]{0,60}(?:download|find|available|access|shows)[^.\n]{0,60}(?:older|previous|old|\d\.\d+(?:\.\d+)?)|only[^.\n]{0,40}\d\.\d+[^.\n]{0,30}(?:is|are) available|there is only[^.\n]{0,30}\d\.\d') \
            and f.has(r'developer zone|downloads? page|software downloads|software section') \
            or f.has(r'(?:only|just) (?:shows?|lists?|has|offers?)[^.\n]{0,20}\d\.\d+') and f.has(r'\.whl|\.deb|previous|older'):
        return Finding('older-versions', 84, 'Older versions are in the Developer Zone, behind the "Archive" filter', 'The download page shows only the newest release until you switch the filter.',
                       [note(f'Open {DEVZONE} and set the filter from "Latest" to "Archive".')], f.lines(r'available|download'), forum(17917, 19268), 'limit')
    return None


@rule
def install_guide(f):
    """Questions of the form "how do I install this on ...", with no error to diagnose."""
    if f.status or f.has(r'\berror\b|fail|not work|Traceback') or f.has(r'secure ?boot') or not f.has(r"how (?:can|could|do|should|to)[^.\n?]{0,20}install|couldn't find any information|install[^.\n]{0,60}\bubuntu\b[^.\n]{0,20}\?|could not install the driver|guide[^.\n?]{0,30}install"):
        return None
    if not f.has(r'ubuntu|debian|jetson|rk3588|rockchip|orange ?pi|radxa|arm64|hat\b|driver|hailort'):
        return None
    if on_pi_os(f):
        return None
    ev = f.lines('install')
    board = f.has(r'rk3588|rockchip|orange ?pi|radxa|nxp|imx8')
    steps = [note(f'No .deb for your board or kernel? Build the driver from {DRIVERS} (Hailo-8: branch hailo8, Hailo-10H: branch master) against the kernel headers of the board:'), change('cd linux/pcie && make all && sudo make install')] if board else []
    return Finding('manual-install', 58, 'Outside Raspberry Pi OS you install the parts yourself, all with the same version', 'The package hailo-all only exists on Raspberry Pi OS. Ubuntu, also on a Raspberry Pi, takes the .deb files from the Developer Zone.',
                   reinstall(f) + steps + [look('hailortcli fw-control identify')], ev, forum(16714, 124), 'limit')


# ---- wrong expectations ----------------------------------------------------------------------------------------------

@rule
def frameworks(f):
    if f.has(r'(?:torch|pytorch|tensorflow|keras|onnxruntime|transformers|llama\.cpp|(?<!hailo-)ollama)\b[\s\S]{0,300}(?:does ?n.t|does not|do not|not|without)[^.\n]{0,40}(?:see|detect|use|using|find|recogni)[^.\n]{0,40}(?:accelerator|hailo|npu|chip)') \
            and not f.status and not f.has(r'hailo_platform|\.hef|hailonet|hailortcli'):
        return Finding('needs-hef', 84, 'PyTorch, TensorFlow and similar programs do not use a Hailo chip by themselves', 'The chip only runs models compiled to a .hef file, through HailoRT. There is no "hailo" device in PyTorch.',
                       [look('hailortcli fw-control identify'), note('Start with a ready .hef from the Model Zoo and the Python package hailo_platform. Compile your own model with the Dataflow Compiler.')], f.lines('torch|tensorflow|ollama|transformers'), forum(2508), 'limit')
    return None


@rule
def run_is_a_benchmark(f):
    if f.has(r'hailortcli run\b[^\n]*(?:--input-files|\.hef)') and f.has(r'interpret|output tensor|read the (?:output|result)|get the (?:output|result)|inference results?') and not f.status:
        return Finding('run-is-benchmark', 80, 'hailortcli run measures speed; it is not made to give you inference results', 'It feeds data as fast as possible and reports throughput and latency.',
                       [note('To get results, use the Python or C++ API: VDevice, create_infer_model, run.')], f.lines('hailortcli run'), forum(18214), 'limit')
    return None


@rule
def compiler_host(f):
    if not f.has(r'apt repo|repo\.hailo') and f.has(r'dataflow compiler|\bdfc\b|sw suite|software suite|hailo_dataflow_compiler') and f.has(r'install|available|version|run|wheel') \
            and f.has(r'(?:arm64|aarch64)[^.\n]{0,80}(?:version|wheel|build|support|available)|(?:on|to) (?:my |the |a )?(?:raspberry|rpi|pi ?[45]|jetson|mac\b|macbook|apple)[^.\n]{0,40}(?:dfc|compiler|suite)|(?:dfc|compiler|suite)[^.\n]{0,60}on (?:my |the |a |an )?(?:nvidia )?(?:raspberry|rpi|pi ?[45]|jetson|mac\b|macbook|arm)'):
        return Finding('compiler-host', 86, 'The Dataflow Compiler only runs on x86-64 Linux', 'You compile a model on a PC with Ubuntu (WSL2 works too) and copy the .hef file to the small computer. The chip and HailoRT do run on ARM.',
                       [look('uname -m'), note('No suitable PC? A cloud machine with Ubuntu on x86-64 does the job.')], f.lines('arm64|aarch64|compiler|suite'), forum(14773), 'limit')
    return None


@rule
def zoo_branch(f):
    if f.has(r'hailomz|hailo_model_zoo') and f.family == '8' and f.has(r"SdkFineTune|remove hailo8l|(?:KeyError|FileNotFound|No such file)[^\n]{0,80}hailo8|cannot import name '?\w*' from 'hailo_sdk_client|model ?zoo[^\n]{0,20}v?5\.\d|invalid choice: '?hailo8l?\b"):
        return Finding('zoo-branch', 87, 'The main branch of the Hailo Model Zoo is for Hailo-10H and Hailo-15, not for Hailo-8/8L', 'Version 5.x dropped the Hailo-8 files. Hailo-8 and 8L stay on 2.x.',
                       [note(f'Use a v2.x tag of {ZOO} with the matching Dataflow Compiler: 2.17 with 3.33, 2.16 with 3.32.')], f.lines('hailomz|SdkFineTune|zoo'), forum(18108))
    return None


@rule
def compiler_gpu(f):
    if f.has(r'rtx ?50\d\d|blackwell|sm_120|compute capability 12') and f.has(r'\bdfc\b|dataflow|hailo_sdk|hailomz|hailo optimize') and f.has(r'fail|error|not support|support'):
        return Finding('gpu-too-new', 85, 'The TensorFlow inside the Dataflow Compiler does not know RTX 50 cards yet', 'It has no ready GPU code for this generation, so the optimization step fails or falls back to the CPU.',
                       [change('CUDA_VISIBLE_DEVICES="" <your command>   # CPU only, slower but works'), note('For a fast run use a computer with an RTX 40 or older card.')], f.lines('RTX|SM_120|blackwell'), forum(19409), 'known')
    return None


@rule
def h15(f):
    if f.chips == {'hailo15h'} and not f.has(r'hailo1x_pci|hailortcli') and f.has(r'imx\d+|hailofrontend|camera|sensor|encod|\bisp\b|stream'):
        return Finding('hailo15-vision', 55, 'Hailo-15 is a camera processor with its own support channel', 'The community forum and this tool only cover the accelerators (Hailo-8, 8L, 10H).', [note('Write to Hailo through the product inquiry form on hailo.ai.')], f.lines('hailo.?15'), forum(19354), 'limit')
    return None


@rule
def fw_config_10h(f):
    if f.family == '10' and f.has(r'fw-config') and f.has(r'missing|not (?:available|listed|found|exist)|only lists|unknown'):
        return Finding('fw-config-10h', 80, 'fw-config does not exist for Hailo-10H', 'The user guide covers several chips, and the firmware settings belong to Hailo-8.', [note('Set the power mode in your program through the VDevice/InferModel API.')], f.lines('fw-config'), forum(19560), 'limit')
    return None


@rule
def model_zoo_numbers(f):
    if not f.has(r'(?:fps|performance|speed)') or f.has(r'gst|hailonet|--input rpi') or f.family == '10':
        return None
    if f.has(r'batch(?: ?size)?[^.\n]{0,20}(?:of )?1\b') and f.has(r'batch(?: ?size)?[^.\n]{0,20}(?:of )?(?:8|16|4)\b') and f.has(r'lower|differ|slow|only|drop'):
        return Finding('pcie-gen2', 70, 'With batch size 1 the PCIe connection limits this model, not the chip', 'A model that does not fit in one piece is swapped in parts over PCIe for every batch. A Raspberry Pi has one lane; at gen 2 the swap takes twice as long as at gen 3.',
                       [look('sudo lspci -vv | grep -A40 Hailo | grep LnkSta   # 8GT/s = gen 3'), change('sudo raspi-config   # Advanced > PCIe Speed: gen 3'), note('Same speed after that: use a larger batch, or a model compiled with a newer compiler version.')], f.lines('batch|fps'), forum(11706, 267))
    if f.has(r'model (?:explorer|zoo)[^.\n]{0,80}(?:fps|perform)|(?:fps|results)[^.\n]{0,60}model (?:explorer|zoo)') and f.has(r'\blanes?\b|x[24]\b|pcie'):
        return Finding('reference-numbers', 70, 'The published numbers are measured on a PC with PCIe gen 3 and four lanes', 'With fewer lanes, models that are swapped in parts or have large inputs run slower.', [look('sudo lspci -vv | grep -A40 Hailo | grep LnkSta'), look('hailortcli benchmark <model.hef>')], f.lines('fps|lane'), forum(19106), 'limit')
    return None


# ---- examples and pipelines ------------------------------------------------------------------------------------------

@rule
def examples_setup(f):
    if f.has(r"Hailo python package not found|make sure you'?re in the Hailo virtual environment"):
        return Finding('venv', 82, 'The Python of this terminal does not have the Hailo packages', 'The usual reasons: the environment is not active, or it was made with another Python version than the one of the operating system. The Hailo packages of Raspberry Pi OS only fit its own Python.',
                       [look('python --version; /usr/bin/python3 --version; which -a python3   # different versions, pyenv or conda = the packages stay invisible'), change('source setup_env.sh   # in the hailo-apps folder, in every new terminal'), look('/usr/bin/python3 -c "import hailo_platform, hailo"'), note(f'Your own project instead? Make a virtual environment that sees the system packages, activate it, and install the package from {APPS} in it:'), change('/usr/bin/python3 -m venv --system-site-packages <new venv>')], f.lines('virtual environment|not found'), forum(12979, 3090, 11705))
    if f.has('invalid ELF header'):
        return None         # that is not a library at all, for example a .py file in the place of the .so
    if f.has(r'is not an NMS type|undefined symbol: \w+|Could not load lib \S*(?:lib\w+\.so)|cannot open shared object file[^\n]*post') and f.has(r'gst|tappas|post_?process|hailo-rpi5-examples|basic_pipelines|detection\.py|libgsthailo'):
        old = [note('Your own C++ program with HailoRT 4.20.0? One user got "is not an NMS type" only with 4.20.0. With 4.19.0 for driver and library it worked.')] if f.has('is not an NMS type') else []
        return Finding('examples-too-old', 68, 'The post-processing library may not fit the installed Hailo version', 'The .so files that read the model output are built for one TAPPAS and HailoRT version. After an update, or when the build step failed, they are old or missing.',
                       [look('dpkg -l | grep -i -E "hailort|tappas"')] + old + [note(f'hailo-rpi5-examples and the old TAPPAS apps are no longer updated. Get the newest {APPS} and run its installer:'), change('sudo ./install.sh'), note('Your own post-processing .so: compile it again after every update.')], f.lines('NMS type|undefined symbol|Could not load|shared object'), forum(8361, 2724))
    if f.has(r'hailo-rpi5-examples') and f.has(r'error:[^\n]*(?:shared_ptr|HailoTensor|vstream_info)|vstream_info[^\n]{0,30}missing|compile_postprocess[^\n]*(?:fail|error)'):
        return Finding('examples-too-old', 85, 'hailo-rpi5-examples does not compile against the current TAPPAS', 'The repository is marked as outdated by Hailo.', [note(f'Use {APPS} instead: clone it and run its installer.'), change('sudo ./install.sh')], f.lines('error:|vstream_info'), forum(18394) + ['https://github.com/hailo-ai/hailo-rpi5-examples'])
    return None


@rule
def rpicam_stage(f):
    m = f.has(r'No post processing stage found for "?(\w+)')
    if not m:
        return None
    if m.group(1).endswith('_cv'):
        return Finding('rpicam-stage', 90, f'rpicam-apps was built without OpenCV, so the drawing step {m.group(1)} is missing', 'The Hailo part can still work; only the boxes are not drawn.',
                       [look('ls /usr/lib/*/rpicam-apps-postproc/ /usr/local/lib/*/rpicam-apps-postproc/ 2>/dev/null'), change('sudo apt install --reinstall rpicam-apps rpicam-apps-opencv-postprocess rpicam-apps-hailo-postprocess   # Raspberry Pi OS'),
                        note('Built from source: install libopencv-dev and configure with -Denable_opencv=enabled -Denable_hailo=enabled.')], f.lines('post processing stage'), forum(1269, 2697) + ['https://github.com/raspberrypi/rpicam-apps/blob/main/post_processing_stages/meson.build'])
    return Finding('rpicam-stage', 88, f'rpicam-apps does not have the Hailo step {m.group(1)}', 'The step comes in a separate package, or it has another name in your version.',
                   [change('sudo apt install --reinstall rpicam-apps-hailo-postprocess'), note('Take the .json file from the same version of rpicam-apps. Built from source: configure with -Denable_hailo=enabled.')], f.lines('post processing stage'), forum(2697))


@rule
def camera_source(f):
    if f.has(r'Could not find a camera named'):
        return Finding('camera-name', 90, 'libcamerasrc wants the full camera id, not the sensor name', 'The id looks like /base/axi/pcie@120000/rp1/i2c@88000/imx708@1a.',
                       [look('rpicam-hello --list-cameras'), note('Copy the full path into camera-name, or leave camera-name out if there is only one camera.')], f.lines('camera named'), forum(11633))
    if f.has(r'^(?!.*WARN).*Failed to allocate required memory') and f.has('v4l2src'):
        return Finding('wrong-video-device', 74, 'The pipeline opens a video device that cannot deliver this picture', 'On a Raspberry Pi 5 a ribbon-cable camera is not usable as /dev/video0; it needs libcamera. A USB camera often has another number, or does not offer the size that the script asks for.',
                       [look('v4l2-ctl --list-devices; rpicam-hello --list-cameras'), look('v4l2-ctl -d /dev/video<N> --list-formats-ext'), note('Ribbon-cable camera: start the example with --input rpi. USB camera: --input /dev/video<N>, and a size from the list.')], f.lines('allocate|pool activation|v4l2src'), forum(2654))
    return None


@rule
def hailonet_link(f):
    if f.has(r'could not link \w+ to hailonet'):
        return Finding('hailonet-caps', 78, 'The picture that arrives at hailonet does not have the size or format of the model', 'hailonet only accepts exactly the input of the .hef file. The examples assume 640 x 640 RGB.',
                       [look('hailortcli parse-hef <model.hef>   # the input shape and format'), note('Set network_width, network_height and network_format in the script to these values, and keep videoscale ! videoconvert in front of hailonet.')], f.lines('could not link'), forum(2654, 4778))
    if f.has(r'not-linked') and f.has(r'filesrc|\.mp4|\.mkv|\.avi|video'):
        return Finding('video-file-format', 74, 'GStreamer cannot connect a decoder to this video file', 'The file has another codec or container than the example expects. That is why the supplied videos work and your own does not.',
                       [look('gst-discoverer-1.0 <file>'), change('ffmpeg -i <file> -c:v libx264 -pix_fmt yuv420p -an out.mp4   # writes a new file')], f.lines('not-linked|filesrc'), forum(5232))
    return None


@rule
def class_count(f):
    if f.has(r'expects \d+ inputs,? but (?:the )?model (?:produces|has) \d+'):
        return Finding('model-outputs', 86, 'The model has other outputs than this post-processing step expects', 'It was compiled with different end nodes, for example with one merged output.',
                       [look('hailortcli parse-hef <model.hef>'), note('Compile again with the end nodes of the separate output layers, as in the Model Zoo file for this model family.')], f.lines('expects'), forum(19147))
    if f.has(r'(?:assert\w*|IndexError|out of (?:range|bounds))[^\n]{0,120}class|only (?:the )?(?:first|one|single)[^.\n]{0,30}class[^.\n]{0,60}(?:detect|shown|recogni)|(?:wrong|incorrect) (?:class|label)(?:es|s| names?)?\b') and f.has(r'custom|train|own model|my model'):
        return Finding('class-count', 84, 'The program still expects the classes of the original model', 'Examples and post-processing use the class count and label names of the model they were written for.',
                       [look('hailortcli parse-hef <model.hef>   # "number of classes" in the NMS line'), note('Give the example your own labels file (--labels-json) and set the class count in the post-processing code. Compile with --classes <n>.')], f.lines('class'), forum(18078, 18400))
    return None


@rule
def python_postprocess(f):
    if f.has(r'python[^.\n]{0,60}(?:post[- ]?process|callback|nms)|(?:post[- ]?process|callback)[^.\n]{0,40}python') and f.has(r'slow|only \d+ ?fps|\d+ ?fps|bottleneck|fast enough') and not f.status:
        return Finding('python-postprocess', 72, 'The Python post-processing is the slow part, not the Hailo chip', 'Pure Python loops over thousands of candidate boxes for every frame.',
                       [look('hailortcli run <model.hef>   # the speed of the chip alone'), note('Move the step to C++ (the post-process sources in TAPPAS and hailo-apps are a start), or filter by score with numpy before any loop. Compile NMS into the model where the family allows it.')], f.lines('python|fps'), forum(9268))
    return None


@rule
def vendor_versions(f):
    if f.has(r'(?:degirum|pysdk)[^\n]{0,80}(?:version|not support|updat|upgrad)|(?:version|upgrad|updat)[^\n]{0,80}(?:degirum|pysdk)') and f.has(r"can.?t|cannot|fail|error|support|not work"):
        return Finding('degirum-version', 76, 'This DeGirum PySDK release does not support the installed HailoRT version', 'PySDK works with a fixed list of HailoRT versions and follows new ones later.',
                       [change('pip install --upgrade degirum'), look('degirum sys-info'), note('Not enough? Go back to the HailoRT version named in the PySDK release notes.')], f.lines('degirum|pysdk|version'), forum(18002))
    if 'frigate' in f.systems and f.has(r'(?:old|current|newer|update|pinned|latest)[^.\n]{0,40}(?:driver|hailort)|(?:driver|hailort)[^.\n]{0,40}(?:old|current|newer|update|pinned)') and not f.status:
        return Finding('frigate-pinned', 66, 'Frigate contains a fixed HailoRT version, and the driver on the host has to match it', 'You cannot update one side alone. A newer version needs a Frigate release that contains it.',
                       [look('docker exec frigate hailortcli --version; modinfo -F version hailo_pci'), note('Install the host driver in the version of the container. Follow the Frigate discussions for the next step up.')], f.lines('frigate|driver'), forum(20058) + ['https://github.com/blakeblackshear/frigate/discussions/25095'], 'limit')
    return None


@rule
def monitor_service(f):
    if f.has(r'multi.?process.?service|hailo service') and f.has(r'hrtt|hmon|monitor|utili[sz]ation|profil') and f.has(r'not (?:open|created|available|work)|never|won.t|empty|missing'):
        return Finding('monitor-with-service', 74, 'Monitoring files come from the HailoRT service, not from your program', 'With the multi-process service, the service runs the scheduler. The variables HAILO_MONITOR and HAILO_TRACE only count where the service starts.',
                       [look('systemctl cat hailort.service; cat /etc/default/hailort_service'), change('put HAILO_MONITOR=1 into /etc/default/hailort_service, then: sudo systemctl daemon-reload && sudo systemctl restart hailort.service')], f.lines('hrtt|monitor|multi.?process'), forum(19086))
    return None


@rule
def one_llm(f):
    if f.family == '10' and f.has(r'switch(?:ing)?[^.\n]{0,40}(?:model|llm)|(?:two|2|both|second)[^.\n]{0,20}(?:models?|llms?)[^.\n]{0,60}(?:fail|error|crash|memory)') and f.has(r'llm|whisper|qwen|vlm') and not f.has(r'hailo-ollama'):
        return Finding('release-model', 66, 'The first language model still holds the memory of the Hailo-10H when the second one loads', 'The memory on the module holds a limited number of large models.',
                       [note('Call release() on the old LLM, VLM or Speech2Text object before you create the next one, and keep one single VDevice for all of them.'), look('hailortcli logs runtime')], f.lines('switch|memory|model'), forum(18871) + [APPS])
    return None


@rule
def host_has_no_video(f):
    if 4 in f.status and f.has(r'Cannot query video position|unable to query duration|Cannot open video|VideoCapture[^\n]*(?:fail|error)'):
        return Finding('no-frames', 62, 'The program gets no frames from the video, so the chip has nothing to do and the read times out', 'The OpenCV warnings come before the Hailo timeouts.',
                       [look('ffprobe <file>'), look('hailortcli run <model.hef>   # the chip without your program'), note('Test with another file, or with another OpenCV build.')], f.lines('query|video'), forum(1773))
    return None
