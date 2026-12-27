"""Python, packages, installers, GStreamer, the USB stick and Windows."""
from .base import APPS_ISSUES, DEVZONE, PI5_ISSUES, Finding, change, forum, look, note, on_pi_os, on_windows, other_board, reinstall, rule
from .facts import ver


@rule
def python_import(f):
    m = f.has(r"No module named '?(hailo_platform|pyhailort|hailort|hailo_apps_infra|hailo_apps|hailo_sdk_client|hailo)\b") or \
        f.has(r"(?:not found|cannot|can't|fail\w*)[^\n]{0,20}import (hailo_platform|hailort|hailo)\b") or \
        f.has(r'\b(?:import|from) (hailo_platform|hailort|hailo_sdk_client|hailo)\b[^\n]{0,60}(?:fail|not found|error|empty|not working)')
    if not m:
        return None
    name, ev = m.group(1), f.lines(r'No module named|import hailo')
    venv = 'The usual reasons: the virtual environment does not see the system packages, or this is another Python version (pyenv, conda) than the one the package was built for.'
    which = look('python --version; /usr/bin/python3 --version; which -a python3   # the package only fits the Python version it was built for')
    if f.has(r"No module named '?hailo_platform\.pyhailort\._pyhailort"):
        return Finding('binding-broken', 84, 'The Python package is there, but its compiled part does not fit this Python or this HailoRT', 'hailo_platform was found. The file _pyhailort inside it is made for one Python version, one processor type and one HailoRT version.',
                       [which, look('python -c "import hailo_platform, os; print(os.listdir(hailo_platform.__path__[0] + \'/pyhailort\'))"   # cp311 in the file name = Python 3.11'),
                        note('Install driver, library and wheel again, all three with the same version, and the wheel for your Python version. For one user installing the driver again was enough.')], ev,
                       ['https://github.com/hailo-ai/Hailo-Application-Code-Examples/issues/136'])
    if name == 'hailo_platform' and f.has(r'HailoRT Version: Not Installed'):
        return Finding('hailort-missing', 91, 'HailoRT is not installed on this computer', 'The check of the Dataflow Compiler says so. hailo_platform is the Python part of HailoRT and does not come with the compiler.',
                       [note(f'Install the HailoRT package and the Python wheel of the same version, for your Python version, from {DEVZONE}. To compile a model you need neither, and a chip is only needed to run one.')], f.lines('Not Installed|No module named'), forum(12168))
    if name in ('hailort', 'pyhailort'):
        return Finding('python-name', 88, f'The Python module is called hailo_platform, not {name}', 'The package is named hailort, but you import hailo_platform.',
                       [look('python3 -c "import hailo_platform; print(hailo_platform.__version__)"')], ev, forum(9498, 18527))
    if name == 'hailo_sdk_client':
        return Finding('dfc-missing', 84, 'The Dataflow Compiler is not installed in this Python environment', 'hailo_sdk_client belongs to the compiler, which is separate from HailoRT and needs Linux on x86-64.',
                       [look('which python; pip list | grep -i hailo'), note('Install the hailo_dataflow_compiler wheel in its own environment, or use the Hailo AI Software Suite docker image. Start Jupyter from that same environment.')], ev, forum(18596, 2585))
    if name.startswith('hailo_apps'):
        return Finding('venv', 84, 'The hailo-apps package is not installed in the Python that runs the script', 'Each new terminal has to activate the environment first.',
                       [look('which python; pip show hailo-apps'), change('source setup_env.sh   # in the repository folder'), note('Not there? Run the installer again and read the first error:'), change('sudo ./install.sh')], ev, forum(13709))
    if name == 'hailo':
        fix = change('sudo apt install --reinstall python3-hailo-tappas') if on_pi_os(f) else note('Install hailo-tappas-core and its Python binding from the Developer Zone. The apt package only exists on Raspberry Pi OS.')
        return Finding('venv', 82, 'The Python module "hailo" (from TAPPAS) is not visible to this Python', 'It comes with hailo-tappas-core, not with HailoRT. ' + venv,
                       [look('/usr/bin/python3 -c "import hailo; print(hailo.__file__)"   # works here? Then only the environment is wrong'), which, fix, change('/usr/bin/python3 -m venv --system-site-packages <new venv>')], ev, forum(10139, 17951, 11705, 7641))
    if on_pi_os(f):
        fix = [change('sudo apt install --reinstall ' + ('python3-h10-hailort' if f.family == '10' else 'python3-hailort')), change('/usr/bin/python3 -m venv --system-site-packages <new venv>')]
    elif on_windows(f) or f.has(r'\bin windows\b|\bnot (?:work\w* )?(?:on|in|under) windows'):
        fix = [note('The HailoRT installer for Windows leaves the Python part out unless you select it. Run the installer again, choose the Python component, and install the .whl file for your Python version that it brings.')]
    else:
        fix = [note(f'Install the wheel that has the same version as HailoRT and matches your Python version, from {DEVZONE}')]
    return Finding('venv', 85, 'hailo_platform (the HailoRT Python binding) is not visible to this Python', venv,
                   [look('/usr/bin/python3 -c "import hailo_platform; print(hailo_platform.__file__)"   # works here? Then only the environment is wrong'), which] + fix, ev, forum(1927, 13710, 1815))


@rule
def wheel(f):
    if f.has(r'is not a supported wheel on this platform'):
        return Finding('wrong-python', 92, 'This wheel is for another Python version or processor', 'cp311 in the file name means Python 3.11, cp313 means 3.13. aarch64 is ARM, x86_64 is a PC.',
                       [look('python --version; uname -m'), note('Download the wheel whose name matches both. On Raspberry Pi OS use the apt package python3-hailort instead.')], f.lines('supported wheel'), forum(17896))
    return None


@rule
def other_python(f):
    if f.python and on_pi_os(f) and ver(f.python) < (3, 11, 0) and f.has(r'python package not found|install\.sh|subprocess-exited|no hailo_tappas|No module named'):
        return Finding('wrong-python', 76, f'Python {f.python} is not the one the Raspberry Pi packages are built for', 'They only work with the system Python: 3.11 on Bookworm, 3.13 on Trixie.',
                       [look('/usr/bin/python3 --version; which python3'), note('Leave conda or pyenv, delete the old venv, and run the installer with /usr/bin/python3.')], f.lines(r'python ?3|conda'), forum(11705) + [PI5_ISSUES + '112'])
    return None


@rule
def numpy2(f):
    if f.has(r'compiled using NumPy 1\.x|_ARRAY_API not found|numpy\.core\.multiarray failed to import|numpy\.dtype size changed'):
        return Finding('numpy', 90, 'NumPy 2 is installed, but this module was built for NumPy 1', 'The two are not binary compatible.', [change('pip install "numpy<2"')], f.lines('numpy'), forum(16612))
    if f.has(r'hailort \S+ requires numpy ?<'):
        return Finding('numpy', 90, 'Another package has replaced NumPy 1 with NumPy 2, and the HailoRT Python package needs NumPy 1', 'pip prints this as an error but installs NumPy 2 anyway. Newer releases of opencv-python ask for it.',
                       [change('pip install "numpy<2"'), look('pip check   # names the package that still wants NumPy 2'), note('OpenCV? 4.12 and newer want NumPy 2. Keep the OpenCV package that you use below 4.12.')], f.lines('requires numpy'), forum(18326))
    return None


@rule
def no_hailortcli(f):
    if f.has(r"hailortcli\W{0,4}(?:command )?not found|command not found: hailortcli|'hailortcli' is not recognized"):
        return Finding('hailort-missing', 80, 'HailoRT is not installed here, or its folder is not on the PATH', 'hailortcli is part of the HailoRT package. Did an installation run before this? Then its first error is the real problem.',
                       [look('Test-Path "$env:ProgramFiles\\HailoRT\\bin\\hailortcli.exe"' if on_windows(f) else 'ls -l /usr/bin/hailortcli /usr/local/bin/hailortcli; dpkg -l | grep -i hailo')] + reinstall(f), f.lines('hailortcli'), ['https://github.com/hailo-ai/hailort'])
    return None


@rule
def apt_not_found(f):
    if f.has(r'repo\.hailo\.ai|hailo[^\n]{0,60}apt repo'):
        return Finding('no-hailo-repo', 85, 'There is no public Hailo apt repository', 'Guides that use repo.hailo.ai do not work. Raspberry Pi OS has the packages in its own repository; everyone else downloads .deb files.',
                       reinstall(f), f.lines(r'repo'), forum(18277, 18257))
    if not f.has(r'Unable to locate package h(?:ailo|10)\S*|hailo[^\n]{0,60}(?:could not be found|has no installation candidate)|cannot install (?:hailort or )?hailo-all'):
        return None
    ev = f.lines(r'locate package|could not be found|no installation')
    tried_both = 'rpi' in f.systems and not other_board(f) and f.has(r'raspberry(?: pi)? os\b|raspbian|raspios') and \
        not f.has(r'(?:\bnot?\b|n.t\b|instead of|rather than)[^.\n]{0,20}(?:raspberry(?: pi)? os\b|raspbian|raspios)')
    if not on_pi_os(f) and not tried_both:
        return Finding('package-only-on-pi', 88, 'hailo-all only exists on Raspberry Pi OS', 'Ubuntu and plain Debian do not have it, not even on a Raspberry Pi.', reinstall(f) + [note('Or use Raspberry Pi OS, 64-bit.')], ev, forum(17896, 3454, 13020))
    return Finding('apt-index', 80, 'apt does not know the package on this system', 'Several things give this message: an old package list, a 32-bit system, an image that is not Raspberry Pi OS, or a release for which the package is not published (yet).',
                   [look('uname -m; cat /etc/os-release; ls /etc/apt/sources.list.d/   # it has to be aarch64 and list the Raspberry Pi repository'), change('sudo apt update && sudo apt full-upgrade'),
                    look('apt-cache policy hailo-all hailo-h10-all'),
                    note('System right and list fresh? Then the package is missing for your release. Right after a new Raspberry Pi OS came out it was, and the release before it worked. A short outage of the server looks the same: try again an hour later. Errors while apt reads or writes files point to a bad SD card.')], ev, forum(3454, 10141, 17849, 18408))


@rule
def installer_versions(f):
    if not f.has(r'not a valid combination|is not in valid versions|HailoRT version not detected|Could not get package summary|No SUMMARY output|Missing: HailoRT Python binding|not in the list of required versions|TAPPAS version does not match|HailoRT not detected'):
        return None
    tappas = f.has(r'TAPPAS\W{1,3}5\.[2-9]') and f.has('hailo-?8')
    if f.has('not in the list of required versions'):
        why = 'The examples folder is older than the installed packages.'
    elif f.library and ver(f.library) > (5, 3, 0):
        why = f'Older hailo-apps releases stop at 5.3.0, and {f.library} is installed.'
    elif tappas:
        why = 'HailoRT 4.23 needs TAPPAS 5.1.0. TAPPAS 5.2 and newer are for Hailo-10H.'
    else:
        why = 'It looks for known version numbers and for the Raspberry Pi package names, so a wheel inside a venv, a package under another name or a half-removed package is not found.'
    fix = [] if not tappas else [change('sudo apt install hailo-tappas-core=5.1.0 python3-hailo-tappas=5.1.0')] if on_pi_os(f) else [note(f'Install TAPPAS 5.1.0 from {DEVZONE}.')]
    return Finding('hailo-apps-versions', 86, 'The hailo-apps installer does not accept the installed versions', why,
                   [look('hailortcli --version; dpkg -l | grep -i hailo')] + fix + [note('Get the newest https://github.com/hailo-ai/hailo-apps (the old name was hailo-apps-infra), then run its installer again:'), change('sudo ./install.sh'),
                    note('Changed the chip or the packages a moment ago? Reboot first: without a running driver the check finds nothing.')],
                   f.lines(r'valid|not detected|SUMMARY|Missing|required versions'), forum(19211, 19747, 19170, 18527, 18681))


@rule
def tappas_version(f):
    m, lib = f.has(r'tappas[^\n]{0,60}version (5\.\d+)'), ver(f.library) if f.library else None
    wrong = m and lib and ver(m.group(1))[:2] != ((5, 1) if lib[0] == 4 else lib[:2])
    if (wrong or f.has(r'tappas[^\n]{0,60}(?:not found|cannot find|could not|missing)|cannot find tappas')) and f.has(r'\bapt\b|install'):
        return Finding('hailo-apps-versions', 62, 'The TAPPAS version does not fit the HailoRT version', 'HailoRT 4.23 goes with TAPPAS 5.1.0. HailoRT 5.x goes with the TAPPAS of the same number.',
                       [look('dpkg -l | grep -i -E "hailort|tappas"'), change('sudo apt install hailo-tappas-core=<matching version>') if on_pi_os(f) else note(f'Install the matching version from {DEVZONE}.')], f.lines('tappas'), forum(19211) + [APPS_ISSUES + '140'])
    return None


@rule
def locale_error(f):
    if f.has(r"UnicodeEncodeError: '(?:latin-1|ascii|charmap|cp\d+)'"):
        return Finding('locale', 92, 'The terminal is not set to UTF-8, and the program prints a character that it cannot show', 'Python stops at the first such character, often an emoji. Hailo itself is fine.',
                       [change('$env:PYTHONUTF8 = 1   # PowerShell, for this window') if on_windows(f) else change('export PYTHONUTF8=1 LANG=C.UTF-8 LC_ALL=C.UTF-8'), note('Then run the same command again.')], f.lines('UnicodeEncode'), forum(17249))
    return None


# ---- GStreamer -------------------------------------------------------------------------------------------------------

@rule
def gst_plugin(f):
    if f.has(r"no (?:such )?element (?:or plugin )?['\"]?(?:hailo\w+|synchailonet)|libgsthailo\w*\.so[^\n]*cannot open"):
        return Finding('gst-plugin', 84, 'GStreamer cannot load the Hailo plugin', 'hailonet comes with HailoRT. hailofilter, hailooverlay and the others come with TAPPAS core. If both are installed, the plugin was built for another HailoRT version, or GStreamer remembered an earlier failure.',
                       [look('dpkg -l | grep -i -E "hailort|tappas"; gst-inspect-1.0 hailo; gst-inspect-1.0 hailotools'), change('rm -rf ~/.cache/gstreamer-1.0'),
                        note('Install HailoRT and hailo-tappas-core versions that belong together (4.23 with 5.1.0). In a container they must be installed inside the container.')], f.lines('element|libgsthailo'), forum(17896, 16222, 13757))
    return None


@rule
def gst_format(f):
    if f.has(r'not-negotiated|gst_pad_push failed with status = -4'):
        return Finding('gst-format', 72, 'Two neighbouring GStreamer elements do not agree on a picture format', 'Often the camera (or OBS) does not deliver the size, format or frame rate that the pipeline demands.',
                       [look('v4l2-ctl -d <device> --list-formats-ext'), look('GST_DEBUG=3 <your command>'), note('Ask the source for a format it really has, and put videoconvert ! videoscale right behind it and before the display.')], f.lines('negotiated|status = -4'), forum(2236, 8487, 18786))
    if f.has(r'Missing decoder|Unsupported pixel format') and f.has(r'gst|decodebin'):
        return Finding('gst-decoder', 68, 'GStreamer has no working decoder for this stream', 'decodebin picks a decoder by itself, and the hardware decoder of the Pi cannot handle every stream. An extra audio or data track can also be the part without a decoder.',
                       [look('gst-discoverer-1.0 <uri>'), look('GST_DEBUG=2 <your command>'), note('Name the elements yourself (rtspsrc ! rtph265depay ! h265parse ! avdec_h265), or disable v4l2slh265dec in the GStreamer registry.')], f.lines('decoder|pixel format'), forum(18726))
    return None


@rule
def gst_no_display(f):
    if f.has(r'cannot open display|could not open display|Could not initiali[sz]e (?:X11|Wayland)|(?:over|via|using|through) ssh|ssh into') and f.has(r'State change failed|display|window'):
        return Finding('no-display', 66, 'There is no screen for the video window', 'Over SSH the program has nowhere to open its window.', [change('export DISPLAY=:0   # shows it on the screen of the device'), note('Or replace the video sink with fakesink or a file.')], f.lines('display|ssh'), forum(9270))
    return None


# ---- UGen300 and Windows ---------------------------------------------------------------------------------------------

@rule
def usb_stick(f):
    if not f.has(r'ugen[\s_-]*300|usb/\d+:\d+|hailo_usb_loader|hailort-usb-driver') or 'windows' in f.systems:
        return None
    if f.has(r'fps[^\n]{0,60}(?:lower|slow|less|low)|(?:lower|slow|less)[^\n]{0,40}(?:fps|model zoo|reference)'):
        return Finding('usb-bandwidth', 74, 'The USB connection may be the slow part', 'One user measured 40 instead of 50 frames per second. A longer cable from another maker only ran at 5 Gbit/s. With the cable from the box (10 Gbit/s) the stick reached the published number.',
                       [look('lsusb -t   # 10000M is good, 5000M or 480M means a slower port or cable'), note('Use the cable that came with the stick and a direct USB 3.2 gen 2 port, best one that gives 3 A.')], f.lines('fps'), forum(19320), 'limit')
    if 'hailort-usb-driver' not in f.packages and f.has(r'hailo_usb_loader|usb (?:linux )?driver|usb package|\.swu'):
        return Finding('usb-driver-package', 78, 'The UGen300 needs the package hailort-usb-driver, which is separate from HailoRT', 'It brings hailo_usb_loader, the device images and the udev rules. The source repository does not contain them.',
                       [note(f'Download hailort-usb-driver with the same version as HailoRT from {DEVZONE}. Do not choose a Python version in the filter: that hides the package.'), look('lsusb | grep 0b05:1d6f; ls /lib/firmware/hailo/hailo10h_usb')], f.lines('usb'), forum(20004, 19479))
    if 79 in f.status:
        return Finding('usb-python-device', 72, 'Device() does not work with the USB stick', 'The low-level Device class expects a PCIe chip. Applications use VDevice.', [note('Use VDevice() instead of Device(), and create_infer_model() for inference.')], f.lines('NOT_SUPPORTED|usb/'), forum(19565), 'limit')
    return None


@rule
def windows(f):
    if 'windows' not in f.systems:
        return None
    if f.has(r'os error 193|No interpreter found for Python 3\.12'):
        return Finding('ugen-utility-uv', 95, 'The UGen-Utility installer tries to run a compressed Python archive', 'It hands a .tar.gz to a newer uv, and Windows answers with error 193.',
                       [note('Take the Python archive and the wheels from the extracted "packages" folder, unpack Python with 7-Zip and create the .venv by hand. The steps are in the thread.')], f.lines('193|interpreter'), forum(20083))
    if f.has(r'(?<!exit )(?<!status )\bCode 10\b|DEVICE_POWER_FAILURE|(?:error|code|install|msi)[^\n]{0,40}\b1603\b|(?:install|setup|msi)[^\n]{0,80}(?:roll(?:s|ed|ing)? ?back|rollback)|(?:roll(?:s|ed|ing)? ?back|rollback)[^\n]{0,40}install'):
        return Finding('windows-code-10', 85, 'The Windows driver starts the chip before the firmware files are in place', 'Windows shows Code 10 and the HailoRT installer rolls back, which also removes the firmware again.',
                       [note('Way 1, reported as working: install an older HailoRT of the same line first, then the new one on top.'),
                        note('Way 2: extract the MSI (msiexec /a), copy its firmware files to where the driver expects them, then disable and enable the device in Device Manager. The steps are in the thread.'),
                        look('Get-PnpDevice | Where-Object FriendlyName -match "Hailo" | Format-List Status,Problem,InstanceId')], f.lines(r'Code 10|1603|roll|POWER_FAILURE'), forum(19800, 20029))
    if f.has(r'errno:? ?1359'):
        return Finding('windows-4-19', 82, 'HailoRT 4.19 for Windows cannot send commands to this chip', 'scan works, fw-control fails with 1359. The same machine worked with 4.18.', [note('Use another version, driver and library together.')], f.lines('1359'), forum(6937))
    if f.has(r'arm64|arm 64|snapdragon|windows on arm'):
        return Finding('windows-arm', 74, 'There is no Hailo driver for Windows on ARM', 'The Windows installer is x86-64 only.', [note('Use Linux on that machine, or an x86-64 PC.')], f.lines('arm'), forum(18985), 'limit')
    if f.family == '8' and f.has(r'freez|reboot|blue ?screen|BSOD|error accessing') and f.has(r'install|boot|driver'):
        return Finding('windows-power-management', 66, 'Windows power management switches the Hailo-8 off', 'Hailo gave this as the immediate fix for freezes and lost devices on Windows.',
                       [note('Device Manager > Hailo device > Properties > Power Management: clear "Allow the computer to turn off this device".')], f.lines(r'freez|reboot|access'), forum(16853))
    return None


# ---- limits ----------------------------------------------------------------------------------------------------------

@rule
def os_choice(f):
    if on_pi_os(f) and not f.has(r'^\[ *\d+\.\d+\]') and f.has(r'(?:which|what) os\b|require[^\n]{0,30}(?:trixie|bookworm)|which version of (?:raspberry|the os)'):
        return Finding('os-choice', 66, 'Use Raspberry Pi OS Trixie, 64-bit', 'Current hailo-apps and the 4.23 and 5.x packages are made for Trixie. Bookworm stays at 4.20.', reinstall(f), f.lines('trixie|bookworm|which os'), forum(19180, 18422), 'limit')
    return None


@rule
def arm32(f):
    if 'arm32' in f.systems:
        return Finding('arm32', 66, 'HailoRT has no packages for 32-bit ARM', 'Only aarch64 and x86-64 are released.', [look('uname -m')], f.lines('armv7|armhf|32-bit'), forum(19571), 'limit')
    return None
