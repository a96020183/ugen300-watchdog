"""Versions that do not belong together: driver, library, firmware, chip, model file."""
from .base import DEVZONE, DRIVERS, PI5_ISSUES, Finding, change, forum, look, note, on_windows, reinstall, rule, clean
from .facts import ver


@rule
def driver_library_mismatch(f):
    m = f.has(r'Driver version \(([\d.]+)\) is different from library version \(([\d.]+)\)')
    said = f.has(r'driver (?:version )?mismatch|(?:version mismatch|mismatch).{0,60}driver|driver.{0,60}version (?:mismatch|miss ?match)|version library miss ?match')
    if not m and 76 not in f.status and not said:
        return None
    ev = f.lines(r'different from library|INVALID_DRIVER_VERSION|mis+ ?match')
    d, lib = m.groups() if m else (f.driver, f.library)
    if d and lib and ver(d)[0] != ver(lib)[0]:
        return Finding('driver-library-mismatch', 96, f'The driver is {d} but the library is {lib}: two product lines are mixed',
                       'HailoRT 4.x is only for Hailo-8/8L, 5.x only for Hailo-10H/15H. Both sets are partly installed.',
                       clean(f) + reinstall(f), ev, forum(18606, 18681) + [DRIVERS])
    if {'docker', 'frigate', 'homeassistant'} & f.systems and not f.packages:
        return Finding('driver-library-mismatch', 95, f'The driver on the host ({d or "?"}) and HailoRT in the container ({lib or "?"}) are different versions',
                       'The driver always comes from the host, the library comes from the container image. They must be exactly the same version.',
                       [look('modinfo -F version hailo_pci hailo1x_pci'), look('docker exec <container> hailortcli --version'),
                        note(f'Install the host driver in the version the container uses, for example from the matching tag of {DRIVERS}.'), change('sudo reboot')],
                       ev, forum(2358, 16222, 20058))
    why = 'HailoRT refuses to talk to a driver of another version.'
    if 'rpi' in f.systems and f.family == '10':
        why += (' On a Raspberry Pi this happens when packages from the Raspberry Pi repository (h10-hailort) are mixed with .deb files from the Hailo Developer Zone (hailort). Use one source only.')
    elif 'rpi' in f.systems:
        why += ' On a Raspberry Pi the usual reason: the kernel image ships its own older driver, and the new one was never built because dkms is missing.'
    return Finding('driver-library-mismatch', 95 if m or 76 in f.status else 78,
                   f'The PCIe driver ({d or "?"}) and the HailoRT library ({lib or "?"}) are different versions', why,
                   [look('modinfo hailo_pci hailo1x_pci 2>/dev/null | grep -E "^(filename|version)"'), look('dkms status')] + reinstall(f)
                   + ([] if on_windows(f) else [note('Still the old driver after the reboot? The modinfo line shows which file is loaded. Move that file away, then run:'),
                                                change('sudo depmod -a && sudo update-initramfs -u && sudo reboot')]),
                   ev, forum(18373, 18380, 18452, 1985))


@rule
def driver_ioctl(f):
    if f.has(r'inappropriate ioctl for device|DRIVER_INVALID_IOCTL|DRIVER_INVALID_RESPONSE') or {85, 86} & set(f.status) or f.has(r'hailo_chardev/hailo0/(?:accelerator_type|board_location)'):
        custom = f.has(r'custom kernel|\bPREEMPT_RT\b|\brt\b[^\n]{0,20}(?:patch|kernel)|(?:compil|patch)\w*[^\n]{0,20}kernel')
        return Finding('driver-library-mismatch', 90, 'The loaded driver and the HailoRT library are not from the same version',
                       'The library sent a request this driver does not know. One of the two was built from another tag or branch, or an old driver is still loaded.',
                       [look('cat /sys/module/hailo_pci/version /sys/module/hailo1x_pci/version'), look('hailortcli --version'),
                        note(f'Built from source? Check out the same tag for both. For Hailo-8/8L the master branch of {DRIVERS} is wrong: use the hailo8 branch or a v4.x tag.')]
                       + ([note(f'Your own kernel? The driver has to be built against the headers of exactly that kernel: in linux/pcie of {DRIVERS} (same version as HailoRT) run'), change('sudo make all && sudo make install && sudo modprobe hailo_pci')] if custom else []) + reinstall(f),
                       f.lines(r'ioctl|INVALID_RESPONSE|accelerator_type'), forum(17932, 17983))


@rule
def onchip_driver_mismatch(f):
    m = f.has(r'Mismatch Driver version pcie driver ([\d:.]+) pci_ep driver ([\d:.]+)')
    if m:
        return Finding('onchip-driver-mismatch', 98, f'The chip still runs system {m.group(2)} while the host driver is {m.group(1)}',
                       'The Hailo-10H runs its own small Linux. Old firmware files, or a reboot that does not cut the power to the board, leave the old one running.',
                       [look('ls -lR /lib/firmware/hailo; modinfo -F version hailo1x_pci'),
                        note('Put the firmware files of the driver version in /lib/firmware/hailo, and rebuild the initramfs if it contains them.'),
                        change('sudo poweroff'), note('Unplug the power for 30 seconds, then start again.')],
                       f.lines('Mismatch Driver version'), forum(19758))


@rule
def host_firmware_mismatch(f):
    m = f.has(r'Unsupported firmware operation\. Host: ([\d.]+), Device: ([\d.]+)')
    if not m and 16 not in f.status and not f.has(r'its firmware version is incompatible|not allowed when FW version in not supported'):
        return None
    a, b = (x.rstrip('.') for x in m.groups()) if m else ('?', '?')
    if m and ver(a) < ver(b):
        steps = [note(f'Move driver and HailoRT here to {b}, the version of the firmware.')] + reinstall(f)
    elif f.has(r'ugen ?300|usb/\d+:\d+|0b05:1d6f|hailort-usb-driver|hailo_usb_loader'):
        steps = [change('hailo_usb_loader fw-update')]
    else:
        steps = [look('ls -l /lib/firmware/hailo; hailortcli fw-control identify')] + reinstall(f) + [note('Cut the power once after the upgrade. A reboot may not be enough.')]
    why = 'The driver loads the firmware from /lib/firmware/hailo at power-up. An old file there, or no power cycle after the upgrade, gives this.'
    if m and ver(a) < ver(b):
        why = 'Here the firmware is the newer one, so HailoRT on this computer (or in this container) is what has to be updated.'
    return Finding('firmware-mismatch', 90, f'HailoRT ({a}) and the firmware on the chip ({b}) are different versions', why,
                   steps, f.lines(r'Unsupported firmware|firmware version is incompatible|UNSUPPORTED_FW'), forum(1782) + [PI5_ISSUES + '142'])


@rule
def wrong_product_line(f):
    if f.has(r'Hailo8 devices are only supported in versions 4|Hailo1X Devices are only supported in versions 5') or 75 in f.status:
        return Finding('wrong-product-line', 97, 'This HailoRT version does not support this chip',
                       'HailoRT 4.x is for Hailo-8/8L, 5.x is for Hailo-10H/15H. Neither supports the other.',
                       clean(f) + reinstall(f), f.lines(r'only supported in versions|DEVICE_ARCHITECTURE'), forum(17598, 18606) + [DRIVERS])
    if not f.family:
        return None
    want = 4 if f.family == '8' else 5
    wrong = [(n, v) for n, v in (('driver', f.driver), ('HailoRT', f.library)) if v and ver(v)[0] in (4, 5) and ver(v)[0] != want]
    loaded = f.has(r'hailo1x (?:[0-9a-f]{4}:)?[0-9a-f]{2}:') if want == 4 else None
    if not wrong and not loaded or {'hailo_pci', 'hailo1x_pci'} <= f.driver_modules:
        return None                                     # both drivers present: the two-drivers rule explains it better
    if f.has(r'Device Architecture:\s*HAILO8') and f.has(r'Device Architecture:\s*HAILO1[05]') and not f.has('^== system$'):
        return None                                     # somebody compares two computers, each with its own chip and version
    # A chip id or a dmesg line is proof. A product name in a sentence is weaker.
    proof = loaded or f.has(r'1e60:\w{4}|Device Architecture:|Probing on')
    found = f'{wrong[0][0]} {wrong[0][1]}' if wrong else 'the hailo1x driver'
    if want == 4:
        title, why = f'Hailo-8/8L needs HailoRT 4.x, not {found}', 'Version 5 is not an upgrade of version 4. It is a separate line for Hailo-10H and Hailo-15H, so the newest download is the wrong one for this chip.'
    else:
        title, why = f'Hailo-10H needs HailoRT 5.x, not {found}', 'The 4.x packages only know Hailo-8/8L. AI HAT+ 2 and UGen300 have a Hailo-10H.'
    src = 'hailo8 branch or a v4.x tag' if want == 4 else 'master branch or a v5.x tag'
    return Finding('wrong-product-line', 93 if proof else 82, title, why, ([] if on_windows(f) else [note(f'Driver from source: use the {src} of {DRIVERS}.')]) + clean(f, bool(proof)) + reinstall(f),
                   f.lines(r'hailo1x|driver version|(?:hailort|driver)[^\n]*[45]\.\d+\.\d'), forum(18519, 18606, 17598) + [DRIVERS])


@rule
def two_drivers(f):
    if f.has(r"cannot create duplicate filename '?/class/hailo_chardev|Failed to create class for chrdev") or \
            (f.family == '10' and f.has(r'Kernel modules:[^\n]*(?:hailo_pci[^\n]*hailo1x_pci|hailo1x_pci[^\n]*hailo_pci)') and not f.has(r'Kernel driver in use: hailo1x_pci')):
        return Finding('two-drivers', 98, 'The old hailo_pci driver is loaded first and blocks the Hailo-10H driver (hailo1x_pci)',
                       'Both drivers register the same device class. The Raspberry Pi kernel ships the Hailo-8 driver, so the Hailo-10H driver cannot start.',
                       [look('lsmod | grep hailo'), change('echo "blacklist hailo_pci" | sudo tee /etc/modprobe.d/hailo-blacklist.conf'), change('sudo update-initramfs -u && sudo reboot')],
                       f.lines(r'duplicate filename|Failed to create class|Kernel modules'), forum(18986))
    return None


@rule
def genai_zoo_conflict(f):
    if f.has(r'hailo[-_]gen[-_]ai[-_]model[-_]zoo') and f.has(r'depends? on:? hailort|dependency (?:conflict|problem)|libhailort\.so\.5\.\d+\.\d+: cannot open|uninstallable|conflicts?\b'):
        return Finding('mixed-sources', 93, 'hailo-gen-ai-model-zoo from the Developer Zone does not fit the Raspberry Pi packages for Hailo-10H',
                       'It depends on a package called "hailort". Raspberry Pi OS calls the same library "h10-hailort", so apt sees a conflict or pulls in the Hailo-8 library.',
                       [note('Way 1: stay on the Raspberry Pi packages and use the model zoo of the same version.'), look('apt list -a hailo-gen-ai-model-zoo h10-hailort'),
                        note('Way 2: remove all Raspberry Pi Hailo packages, then install driver, HailoRT and model zoo from the Developer Zone, all the same version.')],
                       f.lines(r'gen[-_]ai[-_]model|libhailort|depends'), forum(19226, 20088))
    return None


@rule
def library_not_found(f):
    m = f.has(r'libhailort\.so\.?([\d.]*\d)?: cannot open shared object')
    if not m:
        return None
    have = f.packages.get('hailort') or f.packages.get('h10-hailort')
    get = [note(f'Install HailoRT {m.group(1) or ""} with the driver of the same version, from {DEVZONE}. It exists for Linux on x86-64 and aarch64 and for Windows, not for macOS.')] if not have else []
    return Finding('binding-library-mismatch', 92, f'This program was built for HailoRT {m.group(1) or "?"}, and that library is not installed' + (f' ({have} is)' if have else ''),
                   'The Python wheel, GStreamer plugin or app and the installed libhailort come from different versions.',
                   [look('ls -l /usr/lib/libhailort.so* /usr/lib/*/libhailort.so*'), look('dpkg -l | grep -i hailort; pip list | grep -i hailo')] + get +
                   [note('Another HailoRT version is there already? Install the wheel or app with the same version as the installed library. On Raspberry Pi OS do not pip-install a wheel: use the package python3-hailort.')],
                   f.lines(r'libhailort\.so'), forum(13710))


@rule
def too_new_binary(f):
    m = f.has(r"version [`'\"]?(GLIBC(?:XX)?_[\d.]+)[`'\"]? not found")
    if m:
        return Finding('os-too-old', 91, f'A file was built for a newer operating system ({m.group(1)} is missing)',
                       'The package in the traceback was compiled on a newer distribution than yours, usually a Trixie package on Bookworm.',
                       [look('cat /etc/os-release'), note('Use the packages made for your release, or upgrade the system. Remove copies in /usr/local/lib/python3*/dist-packages that were installed by hand.')],
                       f.lines(r'GLIBC'), forum(18374, 2081))
    if f.has(r'libpython3\.\d+\.so[\d.]*: cannot open|libgsthailopython\.so.{0,80}libpython'):
        return Finding('wrong-python', 85, 'The Hailo GStreamer Python plugin was built for another Python version', 'It looks for a libpython that this system does not have.',
                       [look('python3 --version; dpkg -l | grep -i hailo')] + reinstall(f), f.lines('libpython'), forum(10136))
    return None


# ---- model files -----------------------------------------------------------------------------------------------------

@rule
def hef_arch(f):
    m = f.has(r'HEF format is not compatible with device\. Device arch: (\w+), HEF (?:arch|compatible for): ([\w, ]+)')
    if not m and 93 not in f.status:
        return None
    a, b = m.groups() if m else ('your chip', 'another chip')
    return Finding('hef-wrong-chip', 97, f'The model file is for {b.strip()}, the chip is {a}', 'A HEF only runs on the chip it was compiled for.',
                   [look('hailortcli parse-hef <model.hef>'), note(f'Download the file for {a} from the Model Zoo, or compile again with the matching --hw-arch.')],
                   f.lines('HEF format|NOT_COMPATIBLE'), forum(4917))


@rule
def hef_version(f):
    m = f.has(r'Minimum runtime version for which this HEF was compiled for \(([\d.]+)\) is higher than library version \(([\d.]+)\)')
    if m:
        return Finding('hef-too-new', 98, f'The model needs HailoRT {m.group(1)} or newer, and {m.group(2)} is installed', 'The library says so itself.',
                       [note('Use the model file published for your version, or update driver, library and wheel together.')], f.lines('Minimum runtime'))
    m = f.has(r'Unsupported hef version (\d{4,})')
    if m:
        return Finding('not-a-hef', 92, f'This file is not a HEF, whatever its name says: no HEF has the version {m.group(1)}', 'HailoRT read the first bytes of another kind of file. One user had given --output-har-path a name that ends in .hef, so the compiler wrote a HAR archive over the real HEF.',
                       [look('file <model.hef>; head -c 200 <model.hef> | strings | head'), note('A HAR (tar archive)? Give --output-har-path a name that ends in .har and compile again, or take the HEF out of it with: hailo har extract <file>'),
                        note('A web page or a Git LFS pointer? Then the download went wrong.')], f.lines('hef version'), forum(18073))
    if 92 in f.status or f.has(r'Unsupported hef version|HEF version does not match|unsupported extensions|hef version is not supported'):
        return Finding('hef-too-new', 91, 'The model file was made for a newer HailoRT than the one installed',
                       'Compiler and runtime are released together. An older runtime cannot read a newer HEF.',
                       [look('hailortcli --version'), note('Pairs that belong together: Dataflow Compiler 3.30 and HailoRT 4.20, 3.31 and 4.21, 3.32 and 4.22, 3.33 and 4.23. For Hailo-10H: compiler 5.x and the same HailoRT 5.x.'),
                        note('Compile with the matching compiler, take the file from the matching Model Zoo tag, or update the runtime. If the versions already match, compare the file sizes: the copy may be incomplete.')],
                       f.lines(r'hef'), forum(1738, 12898, 13704, 19036))
    if f.has(r'HEF file length does not match'):
        return Finding('hef-incomplete', 84, 'The model file does not have the length that its own header names', 'Either the download or the copy stopped early, or the file was made for another HailoRT version.',
                       [look('ls -l <model.hef>; hailortcli parse-hef <model.hef>'), note('Download it again, from the Model Zoo tag of your HailoRT version. Compiled it yourself? Use the Dataflow Compiler version that belongs to your HailoRT, and compile again. Same message with a fresh file? Then the example itself may be out of date.')], f.lines('length'), ['https://github.com/hailo-ai/Hailo-Application-Code-Examples/issues/294'])
    big = f.family == '10' and f.library and (5, 0, 0) <= ver(f.library) < (5, 5, 0) and f.has(r'instruct|qwen|gemma|llama|mistral|\bv?lm\b')
    if big and (91 in f.status or 4 in f.status and f.has(r'\b(?:creat|load|open|init)\w*')):
        return Finding('hef-too-big-for-version', 74 if 91 in f.status else 66, f'HailoRT {f.library} may be too old for this large language model file',
                       'On a UGen300, one user could not load language models of 3 to 7 GB with 5.3.0 ("corrupted", or a timeout while the model was created). The files were intact, and the same files loaded with 5.5.0.',
                       [look('ls -l <model.hef>; md5sum <model.hef>   # compare with the size and checksum of the download page before you load it again'),
                        note(f'File complete? Then move driver, firmware, HailoRT and the Python wheel together to 5.5.0 or newer, from {DEVZONE}'), note('File not complete? Download it again, for the same HailoRT version.')],
                       f.lines('CORRUPTED|TIMEOUT|hef'), ['https://github.com/duan78/ugen300-lab/blob/main/docs/HAILORT-5.5.0-UPGRADE.md'], 'known')
    if 91 in f.status:
        return Finding('hef-version', 68, 'HailoRT cannot read this model file', 'The download is incomplete, or the file belongs to another HailoRT version.',
                       [look('ls -l <model.hef>; hailortcli parse-hef <model.hef>'), note('Download it again from the Model Zoo tag that matches your HailoRT version.')], f.lines('CORRUPTED|hef'), forum(18171))
    return None


@rule
def llm_hef(f):
    if f.has(r'Failed to create (?:LLM|VLM)') and 4 in f.status:
        return Finding('hef-version', 86, 'The language model file does not belong to this HailoRT version',
                       'GenAI models are loaded by the program on the chip. A file made for another 5.x version ends in a timeout, without a clear message.',
                       [look('hailortcli --version'), note('Take the HEF from the address with your version number: https://dev-public.hailo.ai/v<version>/blob/<model>.hef. Not there? Then the model is not available for that version.')],
                       f.lines('create LLM|create VLM'), forum(19030))
    return None
